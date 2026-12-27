// =====================================================================================
// 10 requêtes Cypher documentées — projet FraudGraph
// Format : chaque requête commence par "// @Qn titre"; les paramètres sont en $nom.
// Seuils (montants, durées) : voir docs/ ; adaptables car ils ne sont que des constantes.
// =====================================================================================

// @Q1 Cycles de virements (aller-retour de fonds)
// Objectif : comptes appartenant à un cycle chronologique de 3 à 5 virements >= 10 000 MAD,
// chaque montant valant 85 à 100 % du précédent, bouclés en moins de 7 jours.
MATCH path = (a:Account)-[rels:TRANSFER*3..5]->(a)
WHERE all(r IN rels WHERE r.amount >= 10000)
  AND all(i IN range(0, size(rels) - 2)
          WHERE rels[i + 1].ts > rels[i].ts
            AND rels[i + 1].amount <= rels[i].amount
            AND rels[i + 1].amount >= 0.85 * rels[i].amount)
  AND rels[-1].ts <= rels[0].ts + duration({days: 7})
WITH [n IN nodes(path)[0..-1] | n.account_id] AS ids
WHERE all(i IN range(0, size(ids) - 1) WHERE NOT ids[i] IN ids[i + 1..])
UNWIND ids AS account_id
RETURN account_id, count(*) AS cycles
ORDER BY cycles DESC;

// @Q2 Comptes intermédiaires (pass-through)
// Objectif : comptes qui retransmettent 90 à 100 % d'un virement reçu en moins de 2 h.
MATCH (src:Account)-[i:TRANSFER]->(m:Account)-[o:TRANSFER]->(dst:Account)
WHERE i.amount >= 5000 AND o.amount >= 5000
  AND o.ts > i.ts AND o.ts <= i.ts + duration({hours: 2})
  AND o.amount <= i.amount AND o.amount >= 0.9 * i.amount
  AND src <> dst
RETURN m.account_id AS account_id, count(*) AS passthrough_count, sum(o.amount) AS montant_retransmis
ORDER BY passthrough_count DESC;

// @Q3 Chaînes de transferts rapides (couches successives de blanchiment)
// Objectif : chemins de 3 à 5 virements >= 30 000 MAD, chaque saut moins de 2 h après le précédent,
// avec conservation du montant (90 à 100 %). Retourne début, fin et comptes intermédiaires.
MATCH path = (s:Account)-[rels:TRANSFER*3..5]->(e:Account)
WHERE all(r IN rels WHERE r.amount >= 30000)
  AND all(i IN range(0, size(rels) - 2)
          WHERE rels[i + 1].ts > rels[i].ts
            AND rels[i + 1].ts <= rels[i].ts + duration({hours: 2})
            AND rels[i + 1].amount <= rels[i].amount
            AND rels[i + 1].amount >= 0.9 * rels[i].amount)
WITH path, nodes(path) AS ns, rels
WHERE all(i IN range(0, size(ns) - 1) WHERE NOT ns[i] IN ns[i + 1..])
RETURN ns[0].account_id AS debut, ns[-1].account_id AS fin,
       [n IN ns[1..-1] | n.account_id] AS intermediaires, size(rels) AS sauts,
       round(rels[0].amount) AS montant_initial
ORDER BY sauts DESC, montant_initial DESC;

// @Q4 Appareils partagés entre clients différents
// Objectif : un même appareil utilisé par des comptes de plusieurs clients.
MATCH (d:Device)<-[:USES_DEVICE]-(a:Account)<-[:OWNS]-(c:Customer)
WITH d, collect(DISTINCT a.account_id) AS comptes, collect(DISTINCT c.customer_id) AS clients
WHERE size(clients) >= 3
RETURN d.device_id AS appareil, size(clients) AS nb_clients, comptes
ORDER BY nb_clients DESC;

// @Q5 Comptes partageant à la fois un appareil ET une IP (motif en losange)
// Objectif : identifiants techniques croisés, plus discriminants qu'un identifiant seul.
MATCH (a:Account)-[:USES_DEVICE]->(d:Device)<-[:USES_DEVICE]-(b:Account),
      (a)-[:USED_IP]->(i:IPAddress)<-[:USED_IP]-(b)
WHERE a.account_id < b.account_id
OPTIONAL MATCH (ca:Customer)-[:OWNS]->(a), (cb:Customer)-[:OWNS]->(b)
WITH a, b, d, i, ca <> cb AS clients_differents
WHERE clients_differents
RETURN d.device_id AS appareil, i.ip AS ip, collect(DISTINCT a.account_id) + collect(DISTINCT b.account_id) AS comptes
LIMIT 25;

// @Q6 Adresses postales partagées par plusieurs clients
// Objectif : domiciliations « boîte aux lettres » utilisées par plusieurs identités.
MATCH (c:Customer)-[:LIVES_AT]->(ad:Address)
WITH ad, collect(c.customer_id) AS clients
WHERE size(clients) >= 2
RETURN ad.address_id AS adresse, ad.city AS ville, size(clients) AS nb_clients, clients
ORDER BY nb_clients DESC;

// @Q7 Fractionnement sous le seuil (structuring)
// Objectif : comptes recevant au moins 5 virements entre 9 000 et 9 999 MAD d'émetteurs distincts.
MATCH (s:Account)-[t:TRANSFER]->(c:Account)
WHERE t.amount >= 9000 AND t.amount < 10000
WITH c, count(t) AS nb, count(DISTINCT s) AS emetteurs, sum(t.amount) AS total, min(t.ts) AS debut, max(t.ts) AS fin
WHERE nb >= 5
RETURN c.account_id AS compte, nb, emetteurs, round(total) AS total, duration.between(debut, fin).days AS jours
ORDER BY nb DESC;

// @Q8 Voisinage d'un compte suspect (parcours à 1 à 2 sauts, tous types de liens)
// Objectif : montrer à l'analyste tout ce qui entoure un compte. Paramètre : $account_id
MATCH (a:Account {account_id: $account_id})
OPTIONAL MATCH p = (a)-[:TRANSFER|USES_DEVICE|USED_IP*1..2]-(x)
WITH a, collect(DISTINCT x) AS voisins
UNWIND voisins AS v
RETURN labels(v)[0] AS type, count(*) AS nombre
ORDER BY nombre DESC;

// @Q9 Réseau de comptes liés par identifiants techniques (parcours de longueur variable)
// Objectif : partir d'un compte et retrouver tous ceux atteignables via appareil/IP partagés (jusqu'à 3 rebonds).
// Paramètre : $account_id
MATCH (a:Account {account_id: $account_id})
OPTIONAL MATCH (a)-[:USES_DEVICE|USED_IP]->()<-[:USES_DEVICE|USED_IP]-(b:Account)
WHERE b <> a
WITH a, count(DISTINCT b) AS voisins_directs
OPTIONAL MATCH (a)-[:USES_DEVICE|USED_IP*2..6]-(b2:Account)
WHERE b2 <> a
RETURN a.account_id AS depart, voisins_directs, count(DISTINCT b2) AS comptes_dans_le_reseau;

// @Q10 Score de risque explicable (agrégation de toutes les caractéristiques)
// Objectif : calculer les caractéristiques de chaque compte (le score est ensuite produit par scoring.py).
// Paramètres : $cycle_accounts, $chain_ends (liste de comptes), $passthrough (map compte -> nombre)
MATCH (a:Account)<-[:OWNS]-(owner:Customer)
CALL (a, owner) {
  OPTIONAL MATCH (a)-[:USES_DEVICE]->(:Device)<-[:USES_DEVICE]-(o:Account)
  WHERE NOT (owner)-[:OWNS]->(o)
  RETURN count(DISTINCT o) AS shared_device_others
}
CALL (a, owner) {
  OPTIONAL MATCH (a)-[:USED_IP]->(:IPAddress)<-[:USED_IP]-(o:Account)
  WHERE NOT (owner)-[:OWNS]->(o)
  RETURN count(DISTINCT o) AS shared_ip_others
}
CALL (owner) {
  OPTIONAL MATCH (owner)-[:LIVES_AT]->(:Address)<-[:LIVES_AT]-(o:Customer)
  WHERE o <> owner
  RETURN count(DISTINCT o) AS shared_address_others
}
CALL (a) {
  OPTIONAL MATCH (:Account)-[t:TRANSFER]->(a)
  WHERE t.amount >= 9000 AND t.amount < 10000
  RETURN count(t) AS structuring_in
}
CALL (a) {
  OPTIONAL MATCH (a)-[t:TRANSFER]->(:Account)
  WHERE t.amount >= 9000 AND t.amount < 10000
  RETURN count(t) AS structuring_out
}
RETURN a.account_id AS account_id,
       a.account_id IN $cycle_accounts AS in_cycle,
       coalesce($passthrough[a.account_id], 0) AS passthrough_count,
       coalesce($chain_ends[a.account_id], 0) AS chain_end_count,
       shared_device_others, shared_ip_others, shared_address_others, structuring_in, structuring_out,
       duration.inDays(a.opened_at, datetime($reference_date)).days AS account_age_days;
