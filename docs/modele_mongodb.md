# Modèle MongoDB — 4 collections

| Collection | Rôle | Imbrication / référence | Clés et index |
|---|---|---|---|
| `customers` | profil client (KYC, adresse, société si client pro) | **imbriqués** : `address`, `kyc`, `company` (attributs variables selon le segment) | `customer_id` unique, `cin` unique, composé `(segment, address.city)` |
| `accounts` | comptes bancaires | **imbriqués** : `devices[]` et `ips[]` (toujours lus avec le compte) ; **référence** `customer_id` | `account_id` unique, `iban` unique, `customer_id` |
| `transactions` | virements (volume élevé, forte croissance) | **références** `from_account`, `to_account` (document immuable, jamais imbriqué dans un compte) ; `metadata` à structure variable selon le canal | `tx_id` unique, composés `(from_account, timestamp)` et `(to_account, timestamp)` |
| `alerts` | alertes produites par la détection | `reasons[]` imbriqué (explication du score), référence `account_id` | `account_id` unique (une alerte par compte), `score` |

**Pourquoi imbriquer ou référencer.**
- Une adresse, un niveau KYC, les appareils d'un compte sont toujours consultés avec leur propriétaire et ne changent pas de vie propre : imbrication (une lecture, pas de jointure).
- Les transactions sont nombreuses, écrites une seule fois et interrogées par compte ou par période : un tableau de transactions imbriqué dans le compte grossirait sans limite (document > 16 Mo à terme). Référence + index composé.
- `metadata` varie selon le canal (mobile : appareil + IP ; web : navigateur ; agence : guichet ; GAB : identifiant du distributeur) : c'est le cas d'usage typique du schéma flexible, impossible sans colonnes nulles en relationnel.

**Intégrité.** Schémas `$jsonSchema` en `validationLevel: strict` (types, énumérations, motifs d'identifiants, montants ≥ 0). Voir `mongo_schemas.py`.
