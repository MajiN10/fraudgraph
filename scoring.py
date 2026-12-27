"""Score de risque explicable.

Les *caractéristiques* (features) sont calculées par Neo4j (requêtes Cypher) ;
ce module les transforme en un score 0-100 et en une liste de raisons lisibles.
Chaque point du score est donc traçable jusqu'à une règle et un motif du graphe.
"""

ALERT_THRESHOLD = 20
LEVELS = [(60, "critique"), (35, "élevé"), (20, "moyen")]

RULES = {
    "CYCLE": "Compte sur un cycle de virements (aller-retour de fonds)",
    "PASS_THROUGH": "Compte intermédiaire : reçoit puis retransmet presque tout en moins de 2 h",
    "CHAIN_END": "Fin d'une chaîne de transferts rapides (retrait / sortie probable)",
    "SHARED_DEVICE": "Appareil partagé avec d'autres clients",
    "SHARED_IP": "Adresse IP partagée avec d'autres clients",
    "SHARED_ADDRESS": "Adresse postale partagée par plusieurs clients",
    "STRUCTURING_IN": "Nombreux virements reçus juste sous le seuil de 10 000 MAD",
    "STRUCTURING_OUT": "Virements émis répétés juste sous le seuil de 10 000 MAD",
    "NEW_ACCOUNT": "Compte récent (< 180 jours) combiné à d'autres signaux",
}


def level_of(score):
    for limit, name in LEVELS:
        if score >= limit:
            return name
    return "faible"


def score_account(f):
    """f : dict de caractéristiques -> (score, [raisons])."""
    reasons = []

    def add(rule, points, detail):
        reasons.append({"rule": rule, "points": points, "detail": detail})

    if f.get("in_cycle"):
        add("CYCLE", 30, "le compte appartient à un cycle chronologique de 3 à 5 virements")
    n = f.get("passthrough_count", 0)
    if n >= 1:
        add("PASS_THROUGH", min(25, 15 + 2 * n), f"{n} opération(s) reçue(s) puis retransmise(s) en moins de 2 h")
    n = f.get("chain_end_count", 0)
    if n >= 1:
        add("CHAIN_END", 15, f"destinataire final de {n} chaîne(s) de transferts rapides")
    n = f.get("shared_device_others", 0)
    if n >= 2:
        add("SHARED_DEVICE", 20, f"appareil commun avec {n} autres comptes de clients différents")
    elif n == 1:
        add("SHARED_DEVICE", 8, "appareil commun avec 1 autre compte (cas possiblement légitime)")
    n = f.get("shared_ip_others", 0)
    if n >= 2:
        add("SHARED_IP", 10, f"adresse IP commune avec {n} autres comptes de clients différents")
    elif n == 1:
        add("SHARED_IP", 4, "adresse IP commune avec 1 autre compte (cas possiblement légitime)")
    n = f.get("shared_address_others", 0)
    if n >= 2:
        add("SHARED_ADDRESS", 5, f"adresse postale partagée avec {n} autres clients")
    n = f.get("structuring_in", 0)
    if n >= 5:
        add("STRUCTURING_IN", 25, f"{n} virements reçus entre 9 000 et 9 999 MAD")
    n = f.get("structuring_out", 0)
    if n >= 2:
        add("STRUCTURING_OUT", 15, f"{n} virements émis entre 9 000 et 9 999 MAD")
    if reasons and f.get("account_age_days") is not None and f["account_age_days"] < 180:
        add("NEW_ACCOUNT", 5, f"compte ouvert il y a {max(f['account_age_days'], 0)} jours")

    score = min(100, sum(r["points"] for r in reasons))
    return score, reasons
