# FraudGraph — Détection avancée de fraude bancaire (MongoDB + Neo4j)

Projet 1 du module NoSQL et Big Data (EMSI). MongoDB stocke les données métier riches (clients, comptes, transactions, alertes) ;
Neo4j expose les relations (cycles, comptes intermédiaires, identifiants partagés) et produit un **score de risque explicable**
qui revient sous forme d'alertes dans MongoDB.

```
JSON synthétiques ──► MongoDB ──(script MERGE rejouable)──► Neo4j
                         ▲                                     │ requêtes Cypher + algorithmes
                         └──────────── alertes + scores ◄──────┘
                                         │
                              tableau de bord Streamlit
```

## 1. Prérequis
- Docker Desktop, Python 3.10+.

## 2. Installation
```bash
docker compose up -d                  # MongoDB 7 (27017) et Neo4j 5 (7474 / 7687, mot de passe : fraudpass123)
python -m venv .venv
.venv\Scripts\activate                # Windows  (Linux/macOS : source .venv/bin/activate)
pip install -r requirements.txt
```
Attendre ~30 s que Neo4j démarre (http://localhost:7474 doit répondre). Les paramètres de connexion sont dans `.env`.

## 3. Exécution
Tout d'un coup : `python run_all.py`. Ou étape par étape (une capture d'écran par étape suffit pour le rapport) :

| # | Commande | Rôle |
|---|---|---|
| 1 | `python scripts/01_generate_data.py` | génère `data/*.json` (graine fixe) et la vérité terrain |
| 2 | `python scripts/02_load_mongodb.py` | schémas `$jsonSchema`, index uniques et composés, import (upsert) |
| 3 | `python scripts/03_sync_neo4j.py` | contraintes, index, synchronisation MERGE (relançable sans doublons) |
| 4 | `python scripts/04_detect_and_alert.py` | Cypher Q1/Q2/Q3/Q10 → score explicable → alertes dans MongoDB |
| 5 | `python scripts/05_mongo_queries.py` | 8 requêtes MongoDB (+1 bonus), 3 pipelines d'agrégation |
| 6 | `python scripts/06_cypher_queries.py` | les 10 requêtes Cypher documentées |
| 7 | `python scripts/07_graph_algorithms.py` | PageRank pondéré, communautés de Louvain |
| 8 | `python scripts/08_performance.py` | `explain("executionStats")` et `PROFILE` avant/après index |
| 9 | `python scripts/09_evaluate.py` | précision, rappel, P@k, réseaux retrouvés, faux positifs |
| – | `streamlit run app/dashboard.py` | tableau de bord (http://localhost:8501) |

Les requêtes Cypher peuvent aussi être collées dans Neo4j Browser (`cypher/queries.cypher`), Q8 et Q9 avec `:param account_id => 'ACC00225'`.

## 4. Contenu et exigences couvertes
| Exigence | Où |
|---|---|
| Justification relationnel / documents / graphe | `docs/justification_choix.md` |
| MongoDB : 4 collections, `$jsonSchema` | `mongo_schemas.py`, `docs/modele_mongodb.md` |
| Neo4j : 5 nœuds, 5 relations | `docs/modele_neo4j.md`, `scripts/03_sync_neo4j.py` |
| Volume ≥ 1 000 docs / 500 nœuds / 1 500 relations | 2 019 documents après alertes · 967 nœuds · 2 417 relations |
| Intégrité (unicité, index, contraintes) | `mongo_schemas.py` (INDEXES), `cypher/constraints.cypher` |
| Données JSON synthétiques | `data/`, générées par `01_generate_data.py` |
| Synchronisation rejouable (MERGE) | `scripts/03_sync_neo4j.py` |
| 8 requêtes MongoDB dont 3 pipelines | `mongo_queries.py`, `docs/requetes_mongodb.md` |
| 10 requêtes Cypher (longueur variable, motifs complexes) | `cypher/queries.cypher` |
| 2 algorithmes de graphes | `graph_algos.py` (PageRank, Louvain) ; variante GDS : `cypher/gds_alternative.cypher` |
| explain / PROFILE avant-après index | `scripts/08_performance.py` → `results/performance.json` |
| Application Python sur les deux bases, interface | `scripts/`, `app/dashboard.py` |
| Évaluation et limites | `scripts/09_evaluate.py`, ci-dessous |

## 5. Données synthétiques et fraudes injectées
186 clients, 251 comptes, 1 500 transactions sur 3 mois (du 1er septembre au 30 novembre 2026), dont 210 appartiennent à quatre typologies :

| Typologie | Comptes | Signal recherché |
|---|---|---|
| `CYCLE` : aller-retour de fonds | 18 (4 réseaux) | cycle chronologique de 3 à 5 virements, montants décroissants |
| `MULE` : chaîne source → mules → sortie | 20 (5 chaînes) | comptes qui retransmettent en < 2 h, chaînes rapides |
| `SHARED_ID` : réseaux de comptes liés | 21 (3 réseaux) | même appareil / même IP / même adresse |
| `STRUCT` : fractionnement sous 10 000 MAD | 27 (3 réseaux) | rafales de virements entre 9 000 et 9 999 MAD |

Deux réseaux « prudents » (un cycle espacé de plusieurs jours, une chaîne à 3-5 h par saut) échappent volontairement aux seuils, et des foyers légitimes partagent appareil et IP : ils servent à l'analyse des limites. La vérité terrain (`data/ground_truth.json`) n'est **jamais** chargée dans les bases ; elle ne sert qu'à l'évaluation.

## 6. Valeurs attendues (recoupement)
Calculées par une implémentation Python de référence qui n'utilise aucune base (`python tests/reference_detection.py`).
Après `03_sync_neo4j.py`, `results/expected_graph_counts.json` doit correspondre à :
- nœuds : Customer 186, Account 251, Device 181, IPAddress 169, Address 180 (total 967)
- relations : OWNS 251, LIVES_AT 186, USES_DEVICE 264, USED_IP 255, TRANSFER 1 461 (total 2 417)

Après `04_detect_and_alert.py` : 82 alertes (1 critique, 38 élevées, 43 moyennes). Après `09_evaluate.py` : précision 0,951, rappel 0,907, F1 0,929 ; P@10 = P@20 = 1,0 pour le score à règles contre 0,0 pour PageRank ; 15 réseaux injectés sur 15 retrouvés par Louvain.
Si vos chiffres diffèrent, c'est que l'implémentation Cypher et la référence divergent : comparer d'abord `results/expected_graph_counts.json`, puis le nombre de comptes dans Q1, Q2, Q3.

## 7. Résultats et limites
- **Score à règles** : excellent classement (les 20 premiers sont tous frauduleux) ; rappel 90,7 %. Les 8 comptes manqués appartiennent aux deux réseaux « prudents » : les règles sont des seuils, un fraudeur qui les connaît les contourne.
- **PageRank** seul est inutilisable pour classer la fraude (les comptes les plus centraux sont des comptes légitimes très actifs) ; il sert à comprendre la structure, pas à alerter.
- **Louvain** retrouve les 15 réseaux, y compris les deux « prudents » que les règles manquent : le regroupement par communautés est complémentaire (il désigne des réseaux, pas des comptes). Réserve : sur des données synthétiques les réseaux injectés sont bien isolés ; sur un vrai graphe bancaire, beaucoup plus dense, les communautés seraient moins nettes.
- **Faux positifs** : 4 comptes de foyers légitimes partageant appareil et IP, classés au niveau « moyen » ; la règle à deux niveaux (1 autre compte = 8 points, au moins 2 = 20 points) limite leur poids.
- **Limites** : jeu synthétique (le rappel est optimiste), seuils fixés à la main, pas d'apprentissage ; extension possible vers un modèle supervisé (bonus) ou GDS.

## 8. Arborescence
```
config.py  scoring.py  evaluation.py  graph_algos.py  mongo_schemas.py  mongo_queries.py  neo4j_utils.py
scripts/   01…09 (pipeline)        cypher/   constraints, queries, gds_alternative
app/       dashboard.py            docs/     modèles, justification, requêtes
data/      JSON générés            tests/    reference_detection.py (référence sans base)
results/   sorties JSON des scripts (performance, évaluation, algorithmes)
```

## CRUD complet (application)

Onglet « Gestion des données (CRUD) » du tableau de bord (`streamlit run app/dashboard.py`) :

| Entité | Créer | Lire | Modifier | Supprimer |
|---|---|---|---|---|
| Clients | formulaire (CIN unique) | recherche + filtre segment | identité, segment, adresse | refusée si comptes, sinon cascade |
| Comptes | formulaire (client existant, appareils, IP) | recherche compte / IBAN / appareil / IP | type, statut, solde, appareils, IP | refusée si transactions, sinon cascade |
| Transactions | formulaire (comptes existants, montant > 0) | filtres compte / statut / montant | montant, canal, statut | avec confirmation |
| Alertes | créées par l'analyse | liste classée par score | statut de traitement | avec confirmation |

Principe : **MongoDB est la source de vérité** ; chaque opération met aussi à jour **Neo4j** (mêmes `MERGE` que le script de synchronisation, nettoyage des appareils/IP/adresses orphelins). Si Neo4j est arrêté, MongoDB est écrit et l'interface l'indique ; `scripts/03_sync_neo4j.py` (rejouable) rattrape. Le bouton « Relancer l'analyse de fraude » (panneau de gauche) recalcule scores et alertes après des modifications.

Code : `crud.py` (service, testable sans base), `detection.py` (analyse partagée avec `scripts/04`). Test : `python tests/test_crud.py` (mongomock + faux pilote Neo4j).
