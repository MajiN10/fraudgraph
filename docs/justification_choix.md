# Justification des choix : relationnel, MongoDB, Neo4j

| Besoin du projet | Relationnel (SQL) | MongoDB | Neo4j | Choix |
|---|---|---|---|---|
| Profil client avec attributs variables (société, KYC) | colonnes nulles ou tables annexes + jointures | un document, schéma flexible | inutile | **MongoDB** |
| Transactions à fort volume, attributs variables par canal | `ALTER TABLE` à chaque nouveau canal | insertion directe, index composé, agrégations | trop coûteux de tout stocker en graphe | **MongoDB** |
| Alertes avec explication (liste de raisons) | table fille + jointure | tableau imbriqué, une lecture | — | **MongoDB** |
| Statistiques (volumes, tranches de montants, tops) | `GROUP BY` : très bien | `$group`, `$facet`, `$bucket` | possible mais pas son rôle | **MongoDB** |
| Cycles de virements (A→B→C→A) | `JOIN` récursif, 1 auto-jointure de plus par saut, plan difficile à écrire et lent | `$graphLookup` limité, cycles pénibles | `MATCH (a)-[:TRANSFER*3..5]->(a)` | **Neo4j** |
| Comptes intermédiaires, chaînes rapides | auto-jointures multiples | agrégations lourdes | motif `(a)->(m)->(b)` + filtres temporels | **Neo4j** |
| Identifiants techniques partagés (appareil, IP, adresse) | jointures en étoile sur plusieurs tables | croisement manuel d'index | deux sauts via un nœud partagé | **Neo4j** |
| Réseaux, centralité, communautés | hors portée | hors portée | parcours natif + PageRank/Louvain | **Neo4j (+ Python)** |
| Transactions ACID multi-tables | oui | oui sur un document | oui | peu déterminant ici |

**Pourquoi les deux bases et pas une seule.** MongoDB est la source de vérité des données riches et volumineuses ; Neo4j n'en garde que le squelette relationnel utile à la détection (identifiants, liens, montants, dates). Le script de synchronisation (`MERGE`) reconstruit le graphe à volonté à partir de MongoDB, et les alertes calculées dans Neo4j reviennent dans MongoDB où l'analyste les gère (statuts, historique).
