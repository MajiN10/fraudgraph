"""Évaluation : compare les alertes (MongoDB) à la vérité terrain du générateur.

Trois approches comparées :
  - score à règles (Neo4j + scoring.py)        -> précision / rappel / P@k
  - PageRank pondéré (centralité)               -> P@k
  - règles + propagation par communauté Louvain -> précision / rappel après extension
Écrit results/evaluation.json.
"""
import json
import sys
from pathlib import Path

from pymongo import MongoClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from config import DATA_DIR, MONGO_DB, MONGO_URI, RESULTS_DIR
from evaluation import evaluate, load_truth, prf, recall_by_typology
from graph_algos import (extend_by_community, links_from_accounts, louvain_communities, pagerank_scores,
                         rate_communities)


def full_evaluation(alert_scores, accounts, transfers):
    universe = [a["account_id"] for a in accounts]
    pr = pagerank_scores(transfers)
    pr_rank = sorted(universe, key=lambda a: -pr.get(a, 0))
    res = evaluate(alert_scores, universe, rankings={"pagerank": pr_rank})
    truth = load_truth()
    comms = rate_communities(louvain_communities(transfers, links_from_accounts(accounts)), alert_scores)
    extended = set(alert_scores) | extend_by_community(comms)
    res["rules_plus_community"] = {**prf(extended, truth.keys(), universe),
                                   "by_typology": recall_by_typology(extended, truth)}
    # niveau « réseau » : chaque structure injectée est-elle retrouvée par une communauté de Louvain ? (Jaccard >= 0.5)
    gt = json.loads((DATA_DIR / "ground_truth.json").read_text(encoding="utf-8"))
    all_comms = [set(c) for c in louvain_communities(transfers, links_from_accounts(accounts))]
    rings = []
    for st in gt["structures"]:
        members = set(st["accounts"])
        best = max((len(members & c) / len(members | c) for c in all_comms), default=0)
        rings.append({"type": st["type"], "size": len(members), "best_jaccard": round(best, 2), "recovered": best >= 0.5})
    res["rings"] = {"total": len(rings), "recovered": sum(r["recovered"] for r in rings),
                    "detail": rings}
    res["n_accounts"] = len(universe)
    return res


def main():
    db = MongoClient(MONGO_URI)[MONGO_DB]
    alert_scores = {a["account_id"]: a["score"] for a in db.alerts.find({}, {"account_id": 1, "score": 1})}
    accounts = list(db.accounts.find({}, {"_id": 0}))
    transfers = [(t["from_account"], t["to_account"], float(t["amount"]))
                 for t in db.transactions.find({"status": "completed"})]
    res = full_evaluation(alert_scores, accounts, transfers)
    (RESULTS_DIR / "evaluation.json").write_text(json.dumps(res, indent=1, ensure_ascii=False), encoding="utf-8")
    o = res["overall"]
    print(f"Score à règles : {o['flagged']} alertes | précision={o['precision']} rappel={o['recall']} F1={o['f1']}")
    for t, v in res["by_typology"].items():
        print(f"   {t:10s} rappel={v['recall']} ({v['detected']}/{v['accounts']})")
    print("P@k règles   :", res["rank_rule_score"])
    print("P@k PageRank :", res["rank_pagerank"])
    e = res["rules_plus_community"]
    print(f"Règles + communautés : précision={e['precision']} rappel={e['recall']} F1={e['f1']}")
    print(f"Réseaux injectés retrouvés par Louvain : {res['rings']['recovered']}/{res['rings']['total']}")
    print("Faux positifs :", ", ".join(res["false_positives"]) or "aucun")


if __name__ == "__main__":
    main()
