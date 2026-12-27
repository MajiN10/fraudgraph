"""Deux algorithmes de graphes (NetworkX) appliqués au graphe Neo4j, puis comparaison avec le score à règles.

 1. PageRank pondéré par les montants   : repère les comptes « collecteurs » de flux (centralité).
 2. Louvain (détection de communautés)  : regroupe virements + identifiants partagés, puis note chaque communauté.
Résultats écrits dans results/algorithms.json (affichés dans le tableau de bord).
"""
import json
import sys
from pathlib import Path

from pymongo import MongoClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from config import MONGO_DB, MONGO_URI, RESULTS_DIR
from graph_algos import louvain_communities, pagerank_scores, rate_communities
from neo4j_utils import driver, run_query


def main():
    drv = driver()
    with drv.session() as s:
        transfers = [(r["s"], r["d"], r["amt"]) for r in run_query(
            s, "MATCH (a:Account)-[t:TRANSFER]->(b:Account) RETURN a.account_id AS s, b.account_id AS d, t.amount AS amt")]
        links = [(r["a"], r["b"]) for r in run_query(
            s, """MATCH (a:Account)-[:USES_DEVICE|USED_IP]->()<-[:USES_DEVICE|USED_IP]-(b:Account)
                  WHERE a.account_id < b.account_id RETURN DISTINCT a.account_id AS a, b.account_id AS b""")]
    drv.close()
    db = MongoClient(MONGO_URI)[MONGO_DB]
    alert_scores = {a["account_id"]: a["score"] for a in db.alerts.find({}, {"account_id": 1, "score": 1})}

    pr = pagerank_scores(transfers)
    top_pr = sorted(pr, key=pr.get, reverse=True)[:15]
    comms = rate_communities(louvain_communities(transfers, links), alert_scores)
    res = {"pagerank_top": [{"account_id": a, "pagerank": round(pr[a], 5), "score": alert_scores.get(a, 0)} for a in top_pr],
           "communities": comms[:15], "n_communities": len(comms)}
    (RESULTS_DIR / "algorithms.json").write_text(json.dumps(res, indent=1, ensure_ascii=False), encoding="utf-8")
    print("PageRank — top 10 :")
    for r in res["pagerank_top"][:10]:
        print(f"  {r['account_id']}  pr={r['pagerank']:.4f}  score_risque={r['score']}")
    print(f"\nLouvain : {len(comms)} communautés (taille >= 3). Les plus suspectes :")
    for c in comms[:6]:
        print(f"  #{c['community']:<3} taille={c['size']:<3} alertes={c['alerts']:<3} part={c['share_alerts']}  score moyen={c['mean_score']}")


if __name__ == "__main__":
    main()
