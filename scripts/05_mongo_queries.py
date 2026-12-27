"""Exécute et affiche les requêtes MongoDB documentées (mongo_queries.py)."""
import json
import sys
from pathlib import Path

from pymongo import MongoClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from config import MONGO_DB, MONGO_URI, RESULTS_DIR
from mongo_queries import queries, run


def busiest_account(db):
    top = list(db.transactions.aggregate([{"$group": {"_id": "$from_account", "n": {"$sum": 1}}}, {"$sort": {"n": -1}}, {"$limit": 1}]))
    return top[0]["_id"]


def main():
    db = MongoClient(MONGO_URI)[MONGO_DB]
    acc = busiest_account(db)
    out = {}
    for q in queries(account_id=acc):
        rows = run(db, q)
        print(f"\n=== {q['id']} — {q['title']}\n{q['goal']}\nrésultats : {len(rows)}")
        for r in rows[:5]:
            print("  ", json.dumps(r, default=str, ensure_ascii=False)[:230])
        out[q["id"]] = {"title": q["title"], "count": len(rows)}
    (RESULTS_DIR / "mongo_queries.json").write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
