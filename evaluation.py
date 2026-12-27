"""Fonctions d'évaluation partagées (vérité terrain vs comptes signalés)."""
import json

from config import DATA_DIR


def load_truth():
    gt = json.loads((DATA_DIR / "ground_truth.json").read_text(encoding="utf-8"))
    return gt["accounts"]          # {account_id: [typologies]}


def prf(flagged, truth_ids, universe):
    flagged, truth_ids = set(flagged), set(truth_ids)
    tp = len(flagged & truth_ids)
    fp = len(flagged - truth_ids)
    fn = len(truth_ids - flagged)
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * p * r / (p + r) if p + r else 0.0
    return {"flagged": len(flagged), "tp": tp, "fp": fp, "fn": fn,
            "precision": round(p, 3), "recall": round(r, 3), "f1": round(f1, 3)}


def precision_at_k(ranking, truth_ids, ks=(10, 20, 50)):
    truth_ids = set(truth_ids)
    return {f"P@{k}": round(sum(1 for a in ranking[:k] if a in truth_ids) / k, 3) for k in ks}


def recall_by_typology(flagged, truth):
    flagged = set(flagged)
    out = {}
    for typo in sorted({t for ts in truth.values() for t in ts}):
        members = [a for a, ts in truth.items() if typo in ts]
        out[typo] = {"accounts": len(members), "detected": sum(1 for a in members if a in flagged),
                     "recall": round(sum(1 for a in members if a in flagged) / len(members), 3)}
    return out


def evaluate(scores, universe, rankings=None):
    """scores : {account_id: score} (comptes alertés = score >= seuil, géré par l'appelant)."""
    truth = load_truth()
    flagged = [a for a, s in scores.items() if s > 0]
    res = {"overall": prf(flagged, truth.keys(), universe),
           "by_typology": recall_by_typology(flagged, truth),
           "false_positives": sorted(set(flagged) - set(truth))}
    ranking = sorted(scores, key=lambda a: -scores[a])
    res["rank_rule_score"] = precision_at_k(ranking, truth.keys())
    if rankings:
        for name, r in rankings.items():
            res[f"rank_{name}"] = precision_at_k(r, truth.keys())
    return res
