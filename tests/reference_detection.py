"""Implémentation de RÉFÉRENCE (sans base de données) de la détection.

Rôle : valider la logique métier sur le jeu de données et fournir des résultats attendus
pour recouper ceux obtenus avec Neo4j. Les définitions ci-dessous sont les mêmes que celles
des requêtes Cypher (cypher/queries.cypher). Usage : python tests/reference_detection.py
"""
import itertools
import json
import sys
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path

import networkx as nx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from config import DATA_DIR, REFERENCE_DATE
from evaluation import evaluate
from scoring import ALERT_THRESHOLD, score_account

P = lambda s: datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ")


def load():
    rd = lambda n: json.loads((DATA_DIR / n).read_text(encoding="utf-8"))
    return rd("customers.json"), rd("accounts.json"), rd("transactions.json")


def cycles_accounts(txs):
    """Q1 : cycles chronologiques simples de 3 à 5 virements >= 10 000 MAD, montants décroissants (85-100 %), < 7 jours."""
    edges = defaultdict(list)
    g = nx.DiGraph()
    for t in txs:
        if t["status"] == "completed" and t["amount"] >= 10000:
            edges[(t["from_account"], t["to_account"])].append(t)
            g.add_edge(t["from_account"], t["to_account"])
    found = set()
    for cyc in nx.simple_cycles(g, length_bound=5):
        if len(cyc) < 3:
            continue
        for r in range(len(cyc)):
            seq = cyc[r:] + cyc[:r]
            pairs = [(seq[i], seq[(i + 1) % len(seq)]) for i in range(len(seq))]
            for combo in itertools.product(*[edges[p] for p in pairs]):
                ok = all(P(combo[i + 1]["timestamp"]) > P(combo[i]["timestamp"])
                         and 0.85 * combo[i]["amount"] <= combo[i + 1]["amount"] <= combo[i]["amount"]
                         for i in range(len(combo) - 1))
                span = P(combo[-1]["timestamp"]) - P(combo[0]["timestamp"])
                if ok and span <= timedelta(days=7):
                    found.update(seq)
    return found


def passthrough_counts(txs):
    """Q2 : reçu puis retransmis (90-100 %) en moins de 2 h, montants >= 5 000 MAD."""
    ins, outs = defaultdict(list), defaultdict(list)
    for t in txs:
        if t["status"] == "completed" and t["amount"] >= 5000:
            outs[t["from_account"]].append(t)
            ins[t["to_account"]].append(t)
    cnt = defaultdict(int)
    for m, lst in ins.items():
        for i in lst:
            for o in outs.get(m, []):
                dt = P(o["timestamp"]) - P(i["timestamp"])
                if (timedelta(0) < dt <= timedelta(hours=2) and 0.9 * i["amount"] <= o["amount"] <= i["amount"]
                        and i["from_account"] != o["to_account"]):
                    cnt[m] += 1
    return cnt


def chain_ends(txs):
    """Q3 : chaînes de 3 à 5 virements >= 30 000 MAD, chaque saut < 2 h après le précédent, montant 90-100 %."""
    out = defaultdict(list)
    for t in txs:
        if t["status"] == "completed" and t["amount"] >= 30000:
            out[t["from_account"]].append(t)
    ends = defaultdict(int)

    def dfs(path_nodes, last, depth):
        if depth >= 3:
            ends[path_nodes[-1]] += 1
        if depth == 5:
            return
        for nxt in out.get(path_nodes[-1], []):
            if nxt["to_account"] in path_nodes:
                continue
            if (P(nxt["timestamp"]) > P(last["timestamp"]) and P(nxt["timestamp"]) <= P(last["timestamp"]) + timedelta(hours=2)
                    and 0.9 * last["amount"] <= nxt["amount"] <= last["amount"]):
                dfs(path_nodes + [nxt["to_account"]], nxt, depth + 1)

    for starts in list(out.values()):
        for t in starts:
            dfs([t["from_account"], t["to_account"]], t, 1)
    return ends


def compute_features(customers, accounts, txs):
    acc_cust = {a["account_id"]: a["customer_id"] for a in accounts}
    by_dev, by_ip = defaultdict(set), defaultdict(set)
    for a in accounts:
        for d in a["devices"]:
            by_dev[d["device_id"]].add(a["account_id"])
        for i in a["ips"]:
            by_ip[i["ip"]].add(a["account_id"])
    by_adr = defaultdict(set)
    for c in customers:
        by_adr[c["address"]["address_id"]].add(c["customer_id"])
    cyc = cycles_accounts(txs)
    pas = passthrough_counts(txs)
    ends = chain_ends(txs)
    s_in, s_out = defaultdict(int), defaultdict(int)
    for t in txs:
        if t["status"] == "completed" and 9000 <= t["amount"] < 10000:
            s_in[t["to_account"]] += 1
            s_out[t["from_account"]] += 1
    ref = P(REFERENCE_DATE + "T00:00:00Z")
    feats = {}
    for a in accounts:
        aid, cid = a["account_id"], a["customer_id"]
        sd = {o for d in a["devices"] for o in by_dev[d["device_id"]] if acc_cust[o] != cid}
        si = {o for i in a["ips"] for o in by_ip[i["ip"]] if acc_cust[o] != cid}
        adr = next(c["address"]["address_id"] for c in customers if c["customer_id"] == cid) if False else None
        feats[aid] = {
            "in_cycle": aid in cyc, "passthrough_count": pas.get(aid, 0), "chain_end_count": ends.get(aid, 0),
            "shared_device_others": len(sd), "shared_ip_others": len(si),
            "structuring_in": s_in.get(aid, 0), "structuring_out": s_out.get(aid, 0),
            "account_age_days": (ref - P(a["opened_at"])).days,
        }
    cust_adr = {c["customer_id"]: c["address"]["address_id"] for c in customers}
    for a in accounts:
        cid = a["customer_id"]
        feats[a["account_id"]]["shared_address_others"] = len(by_adr[cust_adr[cid]]) - 1
    return feats


def main():
    customers, accounts, txs = load()
    feats = compute_features(customers, accounts, txs)
    scores, levels = {}, {}
    for aid, f in feats.items():
        s, reasons = score_account(f)
        if s >= ALERT_THRESHOLD:
            scores[aid] = s
    res = evaluate(scores, [a["account_id"] for a in accounts])
    print(json.dumps(res["overall"], indent=1))
    print(json.dumps(res["by_typology"], indent=1))
    print("faux positifs:", res["false_positives"])
    print("P@k:", res["rank_rule_score"])
    return feats, scores, res


if __name__ == "__main__":
    main()
