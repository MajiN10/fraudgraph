"""Exécute les 10 requêtes Cypher de cypher/queries.cypher et affiche un extrait de chaque résultat."""
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from config import REFERENCE_DATE, RESULTS_DIR
from neo4j_utils import driver, load_queries, run_query


def main():
    drv = driver()
    Q = load_queries()
    summary = {}
    with drv.session() as s:
        # compte d'exemple pour Q8/Q9 : celui qui partage un appareil ou une IP avec le plus d'autres comptes
        acc = s.run("""MATCH (a:Account)-[:USES_DEVICE|USED_IP]->()<-[:USES_DEVICE|USED_IP]-(b:Account) WHERE a <> b
                       RETURN a.account_id AS id, count(DISTINCT b) AS n ORDER BY n DESC, id LIMIT 1""").single()["id"]
        print("Compte d'exemple pour Q8/Q9 :", acc)
        params = {"account_id": acc, "cycle_accounts": [], "passthrough": {}, "chain_ends": {},
                  "reference_date": REFERENCE_DATE + "T00:00:00Z"}
        for qid, q in Q.items():
            t0 = time.time()
            rows = run_query(s, q["cypher"], **{k: v for k, v in params.items() if "$" + k in q["cypher"]})
            ms = round((time.time() - t0) * 1000)
            print(f"\n=== {qid} — {q['title']}\n{q['doc']}\n-> {len(rows)} ligne(s) en {ms} ms")
            for r in rows[:4]:
                print("   ", json.dumps(r, default=str, ensure_ascii=False)[:200])
            summary[qid] = {"title": q["title"], "rows": len(rows), "ms": ms}
    (RESULTS_DIR / "cypher_queries.json").write_text(json.dumps(summary, indent=1, ensure_ascii=False), encoding="utf-8")
    drv.close()


if __name__ == "__main__":
    main()
