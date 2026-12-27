"""Algorithmes de graphes (NetworkX) : PageRank pondéré et communautés de Louvain."""
import math

import networkx as nx


def links_from_accounts(accounts):
    """Paires de comptes partageant au moins un appareil ou une adresse IP."""
    holders = {}
    for a in accounts:
        for d in a.get("devices", []):
            holders.setdefault(("D", d["device_id"]), set()).add(a["account_id"])
        for i in a.get("ips", []):
            holders.setdefault(("I", i["ip"]), set()).add(a["account_id"])
    pairs = set()
    for members in holders.values():
        ms = sorted(members)
        for x in range(len(ms)):
            for y in range(x + 1, len(ms)):
                pairs.add((ms[x], ms[y]))
    return sorted(pairs)


def pagerank_scores(transfers):
    """PageRank sur le graphe dirigé des virements, arêtes pondérées par le montant cumulé."""
    g = nx.DiGraph()
    for s, d, amt in transfers:
        g.add_edge(s, d, weight=g[s][d]["weight"] + amt if g.has_edge(s, d) else amt)
    return nx.pagerank(g, alpha=0.85, weight="weight")


def louvain_communities(transfers, links, seed=42):
    """Communautés sur un graphe non orienté : virements (poids log du montant) + identifiants partagés (poids 8)."""
    u = nx.Graph()
    for s, d, amt in transfers:
        w = math.log1p(amt)
        u.add_edge(s, d, weight=u[s][d]["weight"] + w if u.has_edge(s, d) else w)
    for a, b in links:
        u.add_edge(a, b, weight=(u[a][b]["weight"] if u.has_edge(a, b) else 0) + 8.0)
    return [sorted(c) for c in nx.community.louvain_communities(u, weight="weight", seed=seed)]


def rate_communities(comms, alert_scores, min_size=3):
    out = []
    for i, c in enumerate(comms):
        flagged = [a for a in c if a in alert_scores]
        out.append({"community": i, "size": len(c), "alerts": len(flagged),
                    "share_alerts": round(len(flagged) / len(c), 2),
                    "mean_score": round(sum(alert_scores.get(a, 0) for a in c) / len(c), 1), "members": c})
    out = [x for x in out if x["size"] >= min_size]
    return sorted(out, key=lambda x: (-x["share_alerts"], -x["mean_score"]))


def extend_by_community(rated, min_share=0.5):
    """Propagation « par association » : tous les membres des communautés dont >= 50 % des comptes sont alertés."""
    ext = set()
    for c in rated:
        if c["share_alerts"] >= min_share:
            ext.update(c["members"])
    return ext
