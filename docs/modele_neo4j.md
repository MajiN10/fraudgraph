# Modèle Neo4j — 5 types de nœuds, 5 types de relations

```
(:Customer)-[:OWNS]->(:Account)-[:TRANSFER {tx_id, amount, ts, channel}]->(:Account)
(:Customer)-[:LIVES_AT]->(:Address)
(:Account)-[:USES_DEVICE {first_seen}]->(:Device)
(:Account)-[:USED_IP {first_seen}]->(:IPAddress)
```

| Nœud | Propriétés | Contrainte |
|---|---|---|
| Customer | customer_id, name, cin, segment | `customer_id` unique ; index `cin` |
| Account | account_id, iban, type, status, opened_at | `account_id` unique, `iban` unique |
| Device | device_id, os | `device_id` unique |
| IPAddress | ip | `ip` unique |
| Address | address_id, street, city | `address_id` unique |

**Choix de modélisation.**
- Un virement est une **relation** (et non un nœud) : les chemins et les cycles se parcourent directement ; chaque virement a son `tx_id` (clé du MERGE, donc rejouable).
- Appareils, IP et adresses sont des **nœuds** : c'est ce qui permet de relier deux comptes qui n'ont aucun virement entre eux (identifiant technique partagé), ce qu'aucune requête sur une collection de transactions ne montre simplement.
- Seules les transactions `completed` sont synchronisées (un virement rejeté ne déplace pas d'argent).
