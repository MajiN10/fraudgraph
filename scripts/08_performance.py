"""Mesures de performance AVANT / APRÈS index : explain("executionStats") côté MongoDB, PROFILE côté Neo4j.

Procédure pour chaque cas : supprimer l'index -> mesurer -> créer l'index -> mesurer.
Les résultats sont écrits dans results/performance.json (affichés dans le tableau de bord).
"""
import json
import sys
from datetime import datetime
from pathlib import Path

from pymongo import MongoClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from config import MONGO_DB, MONGO_URI, RESULTS_DIR
from mongo_schemas import INDEXES
from neo4j_utils import driver


# ----------------------------------------------------------------------------- MongoDB
def stages(plan, acc=None):
    acc = [] if acc is None else acc
    if isinstance(plan, dict):
        if "stage" in plan:
            acc.append(plan["stage"])
        for v in plan.values():
            stages(v, acc)
    elif isinstance(plan, list):
        for v in plan:
            stages(v, acc)
    return acc


def explain_find(db, coll, flt, sort=None):
    cmd = {"find": coll, "filter": flt}
    if sort:
        cmd["sort"] = dict(sort)
    out = db.command({"explain": cmd, "verbosity": "executionStats"})
    st = out["executionStats"]
    return {"plan": " > ".join(dict.fromkeys(stages(out["queryPlanner"]["winningPlan"]))),
            "docs_examined": st["totalDocsExamined"], "keys_examined": st["totalKeysExamined"],
            "returned": st["nReturned"], "ms": st["executionTimeMillis"]}


def mongo_cases(db):
    busiest = list(db.transactions.aggregate([{"$group": {"_id": "$from_account", "n": {"$sum": 1}}},
                                              {"$sort": {"n": -1}}, {"$limit": 1}]))[0]["_id"]
    return [
        {"name": "M1 — transactions d'un compte sur une période", "collection": "transactions", "index": "idx_from_ts",
         "filter": {"from_account": busiest, "timestamp": {"$gte": datetime(2026, 10, 1), "$lt": datetime(2026, 11, 1)}},
         "sort": [("timestamp", -1)]},
        {"name": "M2 — clients premium d'une ville", "collection": "customers", "index": "idx_segment_city",
         "filter": {"segment": "premium", "address.city": "Casablanca"}, "sort": None},
    ]


def measure_mongo(db):
    rows = []
    for case in mongo_cases(db):
        spec = next(i for i in INDEXES if i[0] == case["collection"] and i[2]["name"] == case["index"])
        db[case["collection"]].drop_index(case["index"])
        before = explain_find(db, case["collection"], case["filter"], case["sort"])
        db[case["collection"]].create_index(spec[1], **spec[2])
        after = explain_find(db, case["collection"], case["filter"], case["sort"])
        rows.append({"engine": "MongoDB", "case": case["name"], "index": case["index"], "before": before, "after": after})
    return rows


# ----------------------------------------------------------------------------- Neo4j
def db_hits(p):
    return (p.get("dbHits", 0) or 0) + sum(db_hits(c) for c in p.get("children", []))


def operators(p, acc=None):
    acc = [] if acc is None else acc
    acc.append(p["operatorType"].split("@")[0])
    for c in p.get("children", []):
        operators(c, acc)
    return acc


def profile(session, cypher):
    session.run(cypher).consume()                     # préchauffage (cache de plans)
    summ = session.run("PROFILE " + cypher).consume()
    p = summ.profile
    return {"plan": " > ".join(dict.fromkeys(reversed(operators(p)))), "db_hits": db_hits(p), "rows": p.get("rows"),
            "ms": summ.result_available_after + (summ.result_consumed_after or 0)}


NEO_CASES = [
    {"name": "C1 — virements entre 9 000 et 10 000 MAD", "index": "transfer_amount",
     "create": "CREATE INDEX transfer_amount IF NOT EXISTS FOR ()-[t:TRANSFER]-() ON (t.amount)",
     "query": "MATCH (:Account)-[t:TRANSFER]->(:Account) WHERE t.amount >= 9000 AND t.amount < 10000 RETURN count(t) AS n"},
    {"name": "C2 — comptes ouverts depuis le 1er août 2026", "index": "account_opened",
     "create": "CREATE INDEX account_opened IF NOT EXISTS FOR (a:Account) ON (a.opened_at)",
     "query": "MATCH (a:Account) WHERE a.opened_at >= datetime('2026-08-01T00:00:00Z') RETURN count(a) AS n"},
]


def measure_neo4j(drv):
    rows = []
    with drv.session() as s:
        for c in NEO_CASES:
            s.run(f"DROP INDEX {c['index']} IF EXISTS").consume()
            before = profile(s, c["query"])
            s.run(c["create"]).consume()
            s.run("CALL db.awaitIndexes(300)").consume()
            after = profile(s, c["query"])
            rows.append({"engine": "Neo4j", "case": c["name"], "index": c["index"], "before": before, "after": after})
    return rows


def main():
    db = MongoClient(MONGO_URI)[MONGO_DB]
    drv = driver()
    results = measure_mongo(db) + measure_neo4j(drv)
    drv.close()
    (RESULTS_DIR / "performance.json").write_text(json.dumps(results, indent=1, ensure_ascii=False), encoding="utf-8")
    for r in results:
        b, a = r["before"], r["after"]
        key = "docs_examined" if r["engine"] == "MongoDB" else "db_hits"
        print(f"\n[{r['engine']}] {r['case']}  (index : {r['index']})")
        print(f"   avant : {b['plan']:50s} {key}={b[key]:<6} {b['ms']} ms")
        print(f"   après : {a['plan']:50s} {key}={a[key]:<6} {a['ms']} ms")


if __name__ == "__main__":
    main()
