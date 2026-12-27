"""Détection : exécute les requêtes Cypher, calcule le score explicable, écrit les alertes dans MongoDB.

Rejouable : une alerte par compte (index unique), mise à jour à chaque exécution.
Les alertes déjà traitées par un analyste (statut différent de « nouvelle ») sont conservées.
"""
import sys
from pathlib import Path

from pymongo import MongoClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from config import MONGO_DB, MONGO_URI
from detection import run_detection
from neo4j_utils import driver
from scoring import ALERT_THRESHOLD


def main():
    drv = driver()
    db = MongoClient(MONGO_URI)[MONGO_DB]
    r = run_detection(db, drv)
    drv.close()
    by_level = {}
    for a in db.alerts.find({}, {"level": 1}):
        by_level[a["level"]] = by_level.get(a["level"], 0) + 1
    print(f"{r['run_id']} : {r['accounts']} comptes analysés, {r['alerts']} alertes (seuil {ALERT_THRESHOLD}), "
          f"{r['removed']} alertes obsolètes supprimées")
    print("répartition :", by_level)


if __name__ == "__main__":
    main()
