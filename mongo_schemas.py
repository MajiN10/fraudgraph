"""Schémas $jsonSchema et index MongoDB (4 collections)."""
from pymongo import ASCENDING, DESCENDING

STR = {"bsonType": "string"}
DATE = {"bsonType": "date"}
NUM = {"bsonType": ["double", "int", "long", "decimal"]}

SCHEMAS = {
    "customers": {"$jsonSchema": {
        "bsonType": "object",
        "required": ["customer_id", "first_name", "last_name", "cin", "segment", "address", "created_at"],
        "properties": {
            "customer_id": {"bsonType": "string", "pattern": "^C[0-9]{4}$"},
            "first_name": STR, "last_name": STR, "cin": STR, "email": STR, "phone": STR,
            "date_of_birth": DATE, "created_at": DATE,
            "segment": {"enum": ["retail", "premium", "business"]},
            "kyc": {"bsonType": "object", "properties": {
                "level": {"enum": ["basic", "standard", "enhanced"]}, "verified_at": DATE,
                "documents": {"bsonType": "array", "items": STR}}},
            "address": {"bsonType": "object", "required": ["address_id", "city"],
                        "properties": {"address_id": STR, "street": STR, "city": STR, "postal_code": STR}},
            "company": {"bsonType": "object", "properties": {"ice": STR, "activity": STR}},
        }}},
    "accounts": {"$jsonSchema": {
        "bsonType": "object",
        "required": ["account_id", "iban", "customer_id", "type", "opened_at", "status", "currency"],
        "properties": {
            "account_id": {"bsonType": "string", "pattern": "^ACC[0-9]{5}$"},
            "iban": {"bsonType": "string", "pattern": "^MA[0-9]{26}$"},
            "customer_id": STR,
            "type": {"enum": ["courant", "epargne", "pro"]},
            "status": {"enum": ["active", "blocked", "closed"]},
            "currency": {"enum": ["MAD"]}, "balance": NUM, "opened_at": DATE,
            "devices": {"bsonType": "array", "items": {"bsonType": "object", "required": ["device_id"],
                        "properties": {"device_id": STR, "os": STR, "first_seen": DATE}}},
            "ips": {"bsonType": "array", "items": {"bsonType": "object", "required": ["ip"],
                    "properties": {"ip": STR, "first_seen": DATE}}},
        }}},
    "transactions": {"$jsonSchema": {
        "bsonType": "object",
        "required": ["tx_id", "from_account", "to_account", "amount", "currency", "timestamp", "channel", "status"],
        "properties": {
            "tx_id": {"bsonType": "string", "pattern": "^TX[0-9]{6}$"},
            "from_account": STR, "to_account": STR,
            "amount": {"bsonType": ["double", "int", "long", "decimal"], "minimum": 0},
            "currency": {"enum": ["MAD"]}, "timestamp": DATE,
            "channel": {"enum": ["mobile", "web", "atm", "branch"]},
            "status": {"enum": ["completed", "rejected", "reversed"]},
            "metadata": {"bsonType": "object"},     # attributs variables selon le canal
        }}},
    "alerts": {"$jsonSchema": {
        "bsonType": "object",
        "required": ["account_id", "score", "level", "reasons", "status", "created_at"],
        "properties": {
            "account_id": STR, "run_id": STR,
            "score": {"bsonType": ["int", "long", "double"], "minimum": 0, "maximum": 100},
            "level": {"enum": ["critique", "élevé", "moyen"]},
            "status": {"enum": ["nouvelle", "en_revue", "confirmee", "faux_positif"]},
            "created_at": DATE,
            "reasons": {"bsonType": "array", "minItems": 1, "items": {
                "bsonType": "object", "required": ["rule", "points", "detail"],
                "properties": {"rule": STR, "points": {"bsonType": ["int", "long", "double"]}, "detail": STR}}},
        }}},
}

# (collection, clés, options)
INDEXES = [
    ("customers", [("customer_id", ASCENDING)], {"unique": True, "name": "uq_customer_id"}),
    ("customers", [("cin", ASCENDING)], {"unique": True, "name": "uq_cin"}),
    ("customers", [("segment", ASCENDING), ("address.city", ASCENDING)], {"name": "idx_segment_city"}),
    ("accounts", [("account_id", ASCENDING)], {"unique": True, "name": "uq_account_id"}),
    ("accounts", [("iban", ASCENDING)], {"unique": True, "name": "uq_iban"}),
    ("accounts", [("customer_id", ASCENDING)], {"name": "idx_account_customer"}),
    ("transactions", [("tx_id", ASCENDING)], {"unique": True, "name": "uq_tx_id"}),
    ("transactions", [("from_account", ASCENDING), ("timestamp", DESCENDING)], {"name": "idx_from_ts"}),
    ("transactions", [("to_account", ASCENDING), ("timestamp", DESCENDING)], {"name": "idx_to_ts"}),
    ("alerts", [("account_id", ASCENDING)], {"unique": True, "name": "uq_alert_account"}),
    ("alerts", [("score", DESCENDING)], {"name": "idx_alert_score"}),
]

# champs ISO à convertir en dates BSON à l'import
DATE_FIELDS = {
    "customers": ["date_of_birth", "created_at", "kyc.verified_at"],
    "accounts": ["opened_at", "devices.first_seen", "ips.first_seen"],
    "transactions": ["timestamp"],
}
