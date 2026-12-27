# Requêtes MongoDB documentées (8 + 1 bonus)

Définies dans `mongo_queries.py`, exécutées par `scripts/05_mongo_queries.py`. Les dates sont des `ISODate` côté base.

## M1 — Historique d'un compte sur une période

**Objectif.** Retrouver les virements émis par un compte entre deux dates, du plus récent au plus ancien.

**Collection** : `transactions` — **type** : `find`

```javascript
db.transactions.find({"from_account": "ACC00001", "timestamp": {"$gte": "ISODate(\"2026-10-01\")", "$lt": "ISODate(\"2026-11-01\")"}}).sort({"timestamp": -1}).limit(20)
```

**Lecture métier.** Requête de base d'un analyste. Elle utilise l'index composé idx_from_ts (voir la mesure explain).

## M2 — Clients premium d'une ville

**Objectif.** Lister les clients d'un segment dans une ville, avec uniquement les champs utiles.

**Collection** : `customers` — **type** : `find`

```javascript
db.customers.find({"segment": "premium", "address.city": "Casablanca"}, {"_id": 0, "customer_id": 1, "first_name": 1, "last_name": 1, "kyc.level": 1}).limit(20)
```

**Lecture métier.** Accès par attributs imbriqués (address.city), couvert par l'index composé idx_segment_city.

## M3 — Comptes actifs ouverts récemment

**Objectif.** Isoler les comptes récents, population plus exposée au risque de comptes « mules ».

**Collection** : `accounts` — **type** : `find`

```javascript
db.accounts.find({"status": "active", "opened_at": {"$gte": "ISODate(\"2026-08-01\")"}}, {"_id": 0, "account_id": 1, "customer_id": 1, "opened_at": 1}).sort({"opened_at": -1})
```

**Lecture métier.** Le filtre sur la date d'ouverture met en évidence la proportion de comptes récents parmi les alertes.

## M4 — Comptes utilisant plusieurs appareils

**Objectif.** Repérer les comptes associés à au moins deux appareils (tableaux imbriqués).

**Collection** : `accounts` — **type** : `find`

```javascript
db.accounts.find({"devices.1": {"$exists": true}}, {"_id": 0, "account_id": 1, "devices.device_id": 1})
```

**Lecture métier.** L'opérateur $exists sur l'indice 1 du tableau teste la taille ≥ 2 sans pipeline.

## M5 — Volumes par canal ($match, $group, $sort)

**Objectif.** Mesurer nombre, montant total, moyen et maximal des virements par canal.

**Collection** : `transactions` — **type** : `aggregate`

```javascript
db.transactions.aggregate([
  {
    "$match": {
      "status": "completed"
    }
  },
  {
    "$group": {
      "_id": "$channel",
      "nb": {
        "$sum": 1
      },
      "total": {
        "$sum": "$amount"
      },
      "moyenne": {
        "$avg": "$amount"
      },
      "max": {
        "$max": "$amount"
      }
    }
  },
  {
    "$sort": {
      "total": -1
    }
  }
])
```

**Lecture métier.** Donne le profil normal de chaque canal, référence pour détecter un canal anormalement utilisé.

## M6 — Top 10 émetteurs avec identité du client ($group, $lookup, $unwind)

**Objectif.** Classer les comptes émetteurs par montant total et retrouver leur client propriétaire.

**Collection** : `transactions` — **type** : `aggregate`

```javascript
db.transactions.aggregate([
  {
    "$match": {
      "status": "completed"
    }
  },
  {
    "$group": {
      "_id": "$from_account",
      "nb": {
        "$sum": 1
      },
      "total": {
        "$sum": "$amount"
      },
      "max": {
        "$max": "$amount"
      }
    }
  },
  {
    "$sort": {
      "total": -1
    }
  },
  {
    "$limit": 10
  },
  {
    "$lookup": {
      "from": "accounts",
      "localField": "_id",
      "foreignField": "account_id",
      "as": "compte"
    }
  },
  {
    "$unwind": "$compte"
  },
  {
    "$lookup": {
      "from": "customers",
      "localField": "compte.customer_id",
      "foreignField": "customer_id",
      "as": "client"
    }
  },
  {
    "$unwind": "$client"
  },
  {
    "$project": {
      "_id": 0,
      "account_id": "$_id",
      "client": {
        "$concat": [
          "$client.first_name",
          " ",
          "$client.last_name"
        ]
      },
      "ville": "$client.address.city",
      "ouvert_le": "$compte.opened_at",
      "nb": 1,
      "total": {
        "$round": [
          "$total",
          2
        ]
      }
    }
  }
])
```

**Lecture métier.** Jointure documentaire : justifie le $lookup pour enrichir, mais le lien entre comptes reste l'affaire de Neo4j.

## M7 — Tableau de bord en une passe ($facet, $bucket)

**Objectif.** Produire en un seul appel la répartition des montants, la répartition par statut et les bénéficiaires de virements juste sous 10 000 MAD.

**Collection** : `transactions` — **type** : `aggregate`

```javascript
db.transactions.aggregate([
  {
    "$facet": {
      "tranches": [
        {
          "$bucket": {
            "groupBy": "$amount",
            "boundaries": [
              0,
              1000,
              5000,
              9000,
              10000,
              50000,
              1000000
            ],
            "default": "autre",
            "output": {
              "nb": {
                "$sum": 1
              },
              "total": {
                "$sum": "$amount"
              }
            }
          }
        }
      ],
      "par_statut": [
        {
          "$group": {
            "_id": "$status",
            "nb": {
              "$sum": 1
            }
          }
        },
        {
          "$sort": {
            "nb": -1
          }
        }
      ],
      "sous_seuil": [
        {
          "$match": {
            "status": "completed",
            "amount": {
              "$gte": 9000,
              "$lt": 10000
            }
          }
        },
        {
          "$group": {
            "_id": "$to_account",
            "nb": {
              "$sum": 1
            },
            "emetteurs": {
              "$addToSet": "$from_account"
            }
          }
        },
        {
          "$match": {
            "nb": {
              "$gte": 5
            }
          }
        },
        {
          "$project": {
            "nb": 1,
            "nb_emetteurs": {
              "$size": "$emetteurs"
            }
          }
        },
        {
          "$sort": {
            "nb": -1
          }
        }
      ]
    }
  }
])
```

**Lecture métier.** La tranche 9 000-10 000 est anormalement peuplée par rapport à la distribution : signe de fractionnement (structuring).

## M8 — Alertes critiques classées par score

**Objectif.** Afficher à l'analyste les alertes les plus graves en premier, avec leurs raisons.

**Collection** : `alerts` — **type** : `find`

```javascript
db.alerts.find({"level": {"$in": ["critique", "élevé"]}, "status": "nouvelle"}, {"_id": 0, "account_id": 1, "score": 1, "level": 1, "reasons.rule": 1}).sort({"score": -1}).limit(10)
```

**Lecture métier.** Lecture directe du résultat produit par Neo4j (score explicable), stocké côté documents.

## M9 — (Bonus) Règles les plus déclenchées ($unwind sur les raisons)

**Objectif.** Compter combien d'alertes chaque règle de risque a déclenchées et les points moyens apportés.

**Collection** : `alerts` — **type** : `aggregate`

```javascript
db.alerts.aggregate([
  {
    "$unwind": "$reasons"
  },
  {
    "$group": {
      "_id": "$reasons.rule",
      "alertes": {
        "$sum": 1
      },
      "points_moyens": {
        "$avg": "$reasons.points"
      }
    }
  },
  {
    "$sort": {
      "alertes": -1
    }
  }
])
```

**Lecture métier.** Aide à régler les règles : une règle qui ne se déclenche jamais, ou trop souvent, est à revoir.
