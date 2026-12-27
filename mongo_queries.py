"""Les 8 requêtes MongoDB demandées (+1 bonus), dont 3 pipelines d'agrégation avancés.

Chaque requête est un dict : id, titre, objectif, type, collection, construction (spec) et lecture métier.
"""
from datetime import datetime


def queries(account_id="ACC00001", d1=datetime(2026, 10, 1), d2=datetime(2026, 11, 1)):
    return [
        {"id": "M1", "kind": "find", "collection": "transactions",
         "title": "Historique d'un compte sur une période",
         "goal": "Retrouver les virements émis par un compte entre deux dates, du plus récent au plus ancien.",
         "filter": {"from_account": account_id, "timestamp": {"$gte": d1, "$lt": d2}},
         "sort": [("timestamp", -1)], "limit": 20,
         "reading": "Requête de base d'un analyste. Elle utilise l'index composé idx_from_ts (voir la mesure explain)."},
        {"id": "M2", "kind": "find", "collection": "customers",
         "title": "Clients premium d'une ville",
         "goal": "Lister les clients d'un segment dans une ville, avec uniquement les champs utiles.",
         "filter": {"segment": "premium", "address.city": "Casablanca"},
         "projection": {"_id": 0, "customer_id": 1, "first_name": 1, "last_name": 1, "kyc.level": 1}, "limit": 20,
         "reading": "Accès par attributs imbriqués (address.city), couvert par l'index composé idx_segment_city."},
        {"id": "M3", "kind": "find", "collection": "accounts",
         "title": "Comptes actifs ouverts récemment",
         "goal": "Isoler les comptes récents, population plus exposée au risque de comptes « mules ».",
         "filter": {"status": "active", "opened_at": {"$gte": datetime(2026, 8, 1)}},
         "sort": [("opened_at", -1)], "projection": {"_id": 0, "account_id": 1, "customer_id": 1, "opened_at": 1},
         "reading": "Le filtre sur la date d'ouverture met en évidence la proportion de comptes récents parmi les alertes."},
        {"id": "M4", "kind": "find", "collection": "accounts",
         "title": "Comptes utilisant plusieurs appareils",
         "goal": "Repérer les comptes associés à au moins deux appareils (tableaux imbriqués).",
         "filter": {"devices.1": {"$exists": True}},
         "projection": {"_id": 0, "account_id": 1, "devices.device_id": 1},
         "reading": "L'opérateur $exists sur l'indice 1 du tableau teste la taille ≥ 2 sans pipeline."},
        {"id": "M5", "kind": "aggregate", "collection": "transactions",
         "title": "Volumes par canal ($match, $group, $sort)",
         "goal": "Mesurer nombre, montant total, moyen et maximal des virements par canal.",
         "pipeline": [
             {"$match": {"status": "completed"}},
             {"$group": {"_id": "$channel", "nb": {"$sum": 1}, "total": {"$sum": "$amount"},
                         "moyenne": {"$avg": "$amount"}, "max": {"$max": "$amount"}}},
             {"$sort": {"total": -1}}],
         "reading": "Donne le profil normal de chaque canal, référence pour détecter un canal anormalement utilisé."},
        {"id": "M6", "kind": "aggregate", "collection": "transactions",
         "title": "Top 10 émetteurs avec identité du client ($group, $lookup, $unwind)",
         "goal": "Classer les comptes émetteurs par montant total et retrouver leur client propriétaire.",
         "pipeline": [
             {"$match": {"status": "completed"}},
             {"$group": {"_id": "$from_account", "nb": {"$sum": 1}, "total": {"$sum": "$amount"}, "max": {"$max": "$amount"}}},
             {"$sort": {"total": -1}}, {"$limit": 10},
             {"$lookup": {"from": "accounts", "localField": "_id", "foreignField": "account_id", "as": "compte"}},
             {"$unwind": "$compte"},
             {"$lookup": {"from": "customers", "localField": "compte.customer_id", "foreignField": "customer_id", "as": "client"}},
             {"$unwind": "$client"},
             {"$project": {"_id": 0, "account_id": "$_id", "client": {"$concat": ["$client.first_name", " ", "$client.last_name"]},
                           "ville": "$client.address.city", "ouvert_le": "$compte.opened_at", "nb": 1, "total": {"$round": ["$total", 2]}}}],
         "reading": "Jointure documentaire : justifie le $lookup pour enrichir, mais le lien entre comptes reste l'affaire de Neo4j."},
        {"id": "M7", "kind": "aggregate", "collection": "transactions",
         "title": "Tableau de bord en une passe ($facet, $bucket)",
         "goal": "Produire en un seul appel la répartition des montants, la répartition par statut et les bénéficiaires de virements juste sous 10 000 MAD.",
         "pipeline": [{"$facet": {
             "tranches": [{"$bucket": {"groupBy": "$amount", "boundaries": [0, 1000, 5000, 9000, 10000, 50000, 1000000],
                                      "default": "autre", "output": {"nb": {"$sum": 1}, "total": {"$sum": "$amount"}}}}],
             "par_statut": [{"$group": {"_id": "$status", "nb": {"$sum": 1}}}, {"$sort": {"nb": -1}}],
             "sous_seuil": [{"$match": {"status": "completed", "amount": {"$gte": 9000, "$lt": 10000}}},
                            {"$group": {"_id": "$to_account", "nb": {"$sum": 1}, "emetteurs": {"$addToSet": "$from_account"}}},
                            {"$match": {"nb": {"$gte": 5}}},
                            {"$project": {"nb": 1, "nb_emetteurs": {"$size": "$emetteurs"}}}, {"$sort": {"nb": -1}}]}}],
         "reading": "La tranche 9 000-10 000 est anormalement peuplée par rapport à la distribution : signe de fractionnement (structuring)."},
        {"id": "M8", "kind": "find", "collection": "alerts",
         "title": "Alertes critiques classées par score",
         "goal": "Afficher à l'analyste les alertes les plus graves en premier, avec leurs raisons.",
         "filter": {"level": {"$in": ["critique", "élevé"]}, "status": "nouvelle"},
         "sort": [("score", -1)], "limit": 10, "projection": {"_id": 0, "account_id": 1, "score": 1, "level": 1, "reasons.rule": 1},
         "reading": "Lecture directe du résultat produit par Neo4j (score explicable), stocké côté documents."},
        {"id": "M9", "kind": "aggregate", "collection": "alerts",
         "title": "(Bonus) Règles les plus déclenchées ($unwind sur les raisons)",
         "goal": "Compter combien d'alertes chaque règle de risque a déclenchées et les points moyens apportés.",
         "pipeline": [{"$unwind": "$reasons"},
                      {"$group": {"_id": "$reasons.rule", "alertes": {"$sum": 1}, "points_moyens": {"$avg": "$reasons.points"}}},
                      {"$sort": {"alertes": -1}}],
         "reading": "Aide à régler les règles : une règle qui ne se déclenche jamais, ou trop souvent, est à revoir."},
    ]


def run(db, q):
    coll = db[q["collection"]]
    if q["kind"] == "find":
        cur = coll.find(q["filter"], q.get("projection"))
        if q.get("sort"):
            cur = cur.sort(q["sort"])
        if q.get("limit"):
            cur = cur.limit(q["limit"])
        return list(cur)
    return list(coll.aggregate(q["pipeline"]))
