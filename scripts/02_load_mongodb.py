"""Crée les collections (schémas $jsonSchema), les index, puis importe les fichiers JSON.

Rejouable : l'import est un upsert sur l'identifiant métier (aucun doublon si on relance).
"""
import json
import sys
from datetime import datetime
from pathlib import Path

from pymongo import MongoClient, ReplaceOne

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from config import DATA_DIR, MONGO_DB, MONGO_URI
from mongo_schemas import DATE_FIELDS, INDEXES, SCHEMAS

BUSINESS_KEY = {"customers": "customer_id", "accounts": "account_id", "transactions": "tx_id"}


def to_date(v):
    return datetime.strptime(v, "%Y-%m-%dT%H:%M:%SZ")


def convert(doc, paths):
    for path in paths:
        parts = path.split(".")
        _apply(doc, parts)
    return doc


def _apply(node, parts):
    key, rest = parts[0], parts[1:]
    if isinstance(node, list):
        for item in node:
            _apply(item, parts)
        return
    if not isinstance(node, dict) or key not in node:
        return
    if rest:
        _apply(node[key], rest)
    elif isinstance(node[key], str):
        node[key] = to_date(node[key])


def main():
    db = MongoClient(MONGO_URI)[MONGO_DB]
    existing = set(db.list_collection_names())
    for name, validator in SCHEMAS.items():
        if name in existing:
            db.command("collMod", name, validator=validator, validationLevel="strict", validationAction="error")
        else:
            db.create_collection(name, validator=validator, validationLevel="strict", validationAction="error")
    for coll, keys, opts in INDEXES:
        db[coll].create_index(keys, **opts)
    print("Collections et index prêts :", ", ".join(SCHEMAS))

    for coll, key in BUSINESS_KEY.items():
        docs = json.loads((DATA_DIR / f"{coll}.json").read_text(encoding="utf-8"))
        ops = [ReplaceOne({key: d[key]}, convert(d, DATE_FIELDS[coll]), upsert=True) for d in docs]
        res = db[coll].bulk_write(ops, ordered=False)
        print(f"{coll:13s}: {len(docs)} documents lus | insérés={res.upserted_count} remplacés={res.modified_count} "
              f"| total en base={db[coll].count_documents({})}")


if __name__ == "__main__":
    main()
