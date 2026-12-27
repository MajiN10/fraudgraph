"""Détection : caractéristiques Neo4j -> score explicable -> alertes MongoDB.

Utilisé par scripts/04_detect_and_alert.py et par le tableau de bord (bouton « Relancer l'analyse »).
"""
import uuid
from datetime import datetime

from pymongo import UpdateOne

from config import REFERENCE_DATE
from neo4j_utils import load_queries, run_query
from scoring import ALERT_THRESHOLD, level_of, score_account


def compute_features(session):
    Q = load_queries()
    cyc = {r["account_id"] for r in run_query(session, Q["Q1"]["cypher"])}
    pas = {r["account_id"]: r["passthrough_count"] for r in run_query(session, Q["Q2"]["cypher"])}
    ends = {}
    for r in run_query(session, Q["Q3"]["cypher"]):
        ends[r["fin"]] = ends.get(r["fin"], 0) + 1
    rows = run_query(session, Q["Q10"]["cypher"], cycle_accounts=sorted(cyc), passthrough=pas, chain_ends=ends,
                     reference_date=REFERENCE_DATE + "T00:00:00Z")
    return {r["account_id"]: r for r in rows}


def write_alerts(db, feats):
    """Calcule les scores, met à jour les alertes (une par compte). Retourne (run_id, nb_alertes, nb_supprimées)."""
    run_id = datetime.utcnow().strftime("run-%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:4]
    now = datetime.utcnow()
    ops, kept = [], []
    for aid, f in feats.items():
        score, reasons = score_account(f)
        if score >= ALERT_THRESHOLD:
            kept.append(aid)
            ops.append(UpdateOne(
                {"account_id": aid},
                {"$set": {"score": score, "level": level_of(score), "reasons": reasons, "run_id": run_id,
                          "features": {k: v for k, v in f.items() if k != "account_id"}},
                 "$setOnInsert": {"status": "nouvelle", "created_at": now}}, upsert=True))
    if ops:
        db.alerts.bulk_write(ops, ordered=False)
    removed = db.alerts.delete_many({"account_id": {"$nin": kept}, "status": "nouvelle"}).deleted_count
    return run_id, len(kept), removed


def run_detection(db, driver):
    with driver.session() as s:
        feats = compute_features(s)
    run_id, n, removed = write_alerts(db, feats)
    return {"run_id": run_id, "accounts": len(feats), "alerts": n, "removed": removed}
