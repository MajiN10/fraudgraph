"""CRUD complet (clients, comptes, transactions, alertes) : MongoDB est la source de vérité,
Neo4j est mis à jour au fil de l'eau avec les mêmes MERGE que le script de synchronisation.

Chaque opération retourne un dict {"ok", "id", "graph"} :
  graph = "synchronisé"  -> le graphe est à jour
          "ignoré"       -> pas de connexion Neo4j (le script 03_sync_neo4j.py rattrapera, il est rejouable)
          "erreur : ..." -> MongoDB est écrit, la mise à jour du graphe a échoué (même remède)
"""
from datetime import datetime

from pymongo.errors import DuplicateKeyError

SEGMENTS = ["retail", "premium", "business"]
ACCOUNT_TYPES = ["courant", "epargne", "pro"]
ACCOUNT_STATUS = ["active", "blocked", "closed"]
CHANNELS = ["mobile", "web", "atm", "branch"]
TX_STATUS = ["completed", "rejected", "reversed"]
ALERT_STATUS = ["nouvelle", "en_revue", "confirmee", "faux_positif"]


class CrudError(Exception):
    """Erreur métier lisible (validation, référence manquante, doublon, suppression refusée)."""


def _iso(d):
    return d.strftime("%Y-%m-%dT%H:%M:%SZ")


def _require(data, fields):
    missing = [f for f in fields if data.get(f) in (None, "")]
    if missing:
        raise CrudError("Champs obligatoires manquants : " + ", ".join(missing))


def _enum(value, allowed, name):
    if value not in allowed:
        raise CrudError(f"{name} invalide « {value} » (valeurs permises : {', '.join(allowed)})")


class Crud:
    def __init__(self, db, driver=None):
        self.db = db
        self.driver = driver

    # ------------------------------------------------------------------ utilitaires
    def _next_id(self, coll, field, prefix, width):
        last = self.db[coll].find_one({}, {field: 1}, sort=[(field, -1)])
        n = int(last[field][len(prefix):]) + 1 if last else 1
        return f"{prefix}{n:0{width}d}"

    def _graph(self, *statements):
        """Exécute des instructions Cypher [(texte, params), ...] ; retourne l'état de synchronisation."""
        if self.driver is None:
            return "ignoré"
        try:
            with self.driver.session() as s:
                for text, params in statements:
                    s.run(text, **params)
            return "synchronisé"
        except Exception as e:      # connexion perdue, contrainte Neo4j...
            return f"erreur : {e}"

    @staticmethod
    def _cleanup():
        return ("MATCH (n) WHERE (n:Device OR n:IPAddress OR n:Address) AND NOT (n)--() DELETE n", {})

    # ------------------------------------------------------------------ clients
    def _customer_graph(self, c):
        a = c["address"]
        return [
            ("MERGE (c:Customer {customer_id: $id}) SET c.name = $name, c.cin = $cin, c.segment = $segment",
             {"id": c["customer_id"], "name": f"{c['first_name']} {c['last_name']}", "cin": c["cin"], "segment": c["segment"]}),
            ("MATCH (:Customer {customer_id: $id})-[r:LIVES_AT]->(:Address) DELETE r", {"id": c["customer_id"]}),
            ("""MATCH (c:Customer {customer_id: $id})
                MERGE (ad:Address {address_id: $aid}) SET ad.street = $street, ad.city = $city
                MERGE (c)-[:LIVES_AT]->(ad)""",
             {"id": c["customer_id"], "aid": a["address_id"], "street": a.get("street"), "city": a["city"]}),
            self._cleanup(),
        ]

    def create_customer(self, data):
        _require(data, ["first_name", "last_name", "cin", "segment", "city"])
        _enum(data["segment"], SEGMENTS, "segment")
        cid = data.get("customer_id") or self._next_id("customers", "customer_id", "C", 4)
        addr_id = data.get("address_id") or self._next_id_address()
        now = datetime.utcnow().replace(microsecond=0)
        doc = {"customer_id": cid, "first_name": data["first_name"], "last_name": data["last_name"], "cin": data["cin"],
               "segment": data["segment"], "created_at": now,
               "address": {"address_id": addr_id, "street": data.get("street") or "", "city": data["city"],
                           "postal_code": data.get("postal_code") or ""}}
        for k in ("email", "phone"):
            if data.get(k):
                doc[k] = data[k]
        try:
            self.db.customers.insert_one(doc)
        except DuplicateKeyError:
            raise CrudError("Un client avec ce customer_id ou ce CIN existe déjà.")
        return {"ok": True, "id": cid, "graph": self._graph(*self._customer_graph(doc))}

    def _next_id_address(self):
        ids = [c["address"]["address_id"] for c in self.db.customers.find({}, {"address.address_id": 1})]
        n = max([int(i[3:]) for i in ids if i.startswith("ADR") and i[3:].isdigit()] or [0]) + 1
        return f"ADR{n:03d}"

    def get_customer(self, cid):
        return self.db.customers.find_one({"customer_id": cid}, {"_id": 0})

    def list_customers(self, text=None, segment=None, limit=200):
        q = {}
        if segment:
            q["segment"] = segment
        if text:
            rx = {"$regex": text, "$options": "i"}
            q["$or"] = [{"customer_id": rx}, {"first_name": rx}, {"last_name": rx}, {"cin": rx}, {"address.city": rx}]
        return list(self.db.customers.find(q, {"_id": 0}).sort("customer_id", 1).limit(limit))

    def update_customer(self, cid, fields):
        if not self.get_customer(cid):
            raise CrudError(f"Client {cid} introuvable.")
        allowed = {"first_name", "last_name", "email", "phone", "segment", "cin"}
        upd = {k: v for k, v in fields.items() if k in allowed and v not in (None, "")}
        if "segment" in upd:
            _enum(upd["segment"], SEGMENTS, "segment")
        for k, path in (("street", "address.street"), ("city", "address.city"), ("postal_code", "address.postal_code"),
                        ("address_id", "address.address_id")):
            if fields.get(k) not in (None, ""):
                upd[path] = fields[k]
        if not upd:
            raise CrudError("Aucune modification fournie.")
        try:
            self.db.customers.update_one({"customer_id": cid}, {"$set": upd})
        except DuplicateKeyError:
            raise CrudError("Ce CIN est déjà utilisé par un autre client.")
        return {"ok": True, "id": cid, "graph": self._graph(*self._customer_graph(self.get_customer(cid)))}

    def delete_customer(self, cid, cascade=False):
        if not self.get_customer(cid):
            raise CrudError(f"Client {cid} introuvable.")
        accounts = [a["account_id"] for a in self.db.accounts.find({"customer_id": cid}, {"account_id": 1})]
        if accounts and not cascade:
            raise CrudError(f"Le client possède {len(accounts)} compte(s) ({', '.join(accounts)}). "
                            "Cochez la suppression en cascade ou supprimez d'abord les comptes.")
        for aid in accounts:
            self.delete_account(aid, cascade=True)
        self.db.customers.delete_one({"customer_id": cid})
        return {"ok": True, "id": cid, "deleted_accounts": accounts,
                "graph": self._graph(("MATCH (c:Customer {customer_id: $id}) DETACH DELETE c", {"id": cid}), self._cleanup())}

    # ------------------------------------------------------------------ comptes
    def _account_graph(self, a):
        aid = a["account_id"]
        devices = [{"device_id": d["device_id"], "os": d.get("os"), "first_seen": _iso(d.get("first_seen") or a["opened_at"])}
                   for d in a.get("devices", [])]
        ips = [{"ip": i["ip"], "first_seen": _iso(i.get("first_seen") or a["opened_at"])} for i in a.get("ips", [])]
        return [
            ("""MERGE (a:Account {account_id: $id})
                SET a.iban = $iban, a.type = $type, a.status = $status, a.opened_at = datetime($opened)
                WITH a MATCH (c:Customer {customer_id: $cid}) MERGE (c)-[:OWNS]->(a)""",
             {"id": aid, "iban": a["iban"], "type": a["type"], "status": a["status"], "opened": _iso(a["opened_at"]),
              "cid": a["customer_id"]}),
            ("MATCH (:Account {account_id: $id})-[r:USES_DEVICE|USED_IP]->() DELETE r", {"id": aid}),
            ("""UNWIND $rows AS r MATCH (a:Account {account_id: $id})
                MERGE (d:Device {device_id: r.device_id}) SET d.os = r.os
                MERGE (a)-[u:USES_DEVICE]->(d) SET u.first_seen = datetime(r.first_seen)""", {"id": aid, "rows": devices}),
            ("""UNWIND $rows AS r MATCH (a:Account {account_id: $id})
                MERGE (i:IPAddress {ip: r.ip})
                MERGE (a)-[u:USED_IP]->(i) SET u.first_seen = datetime(r.first_seen)""", {"id": aid, "rows": ips}),
            self._cleanup(),
        ]

    @staticmethod
    def _clean_devices(devs, default_date):
        out = []
        for d in devs or []:
            if isinstance(d, str):
                d = {"device_id": d}
            if d.get("device_id"):
                out.append({"device_id": d["device_id"], "os": d.get("os") or "inconnu", "first_seen": d.get("first_seen") or default_date})
        return out

    @staticmethod
    def _clean_ips(ips, default_date):
        out = []
        for i in ips or []:
            if isinstance(i, str):
                i = {"ip": i}
            if i.get("ip"):
                out.append({"ip": i["ip"], "first_seen": i.get("first_seen") or default_date})
        return out

    def create_account(self, data):
        _require(data, ["customer_id", "type"])
        _enum(data["type"], ACCOUNT_TYPES, "type")
        if not self.get_customer(data["customer_id"]):
            raise CrudError(f"Client {data['customer_id']} introuvable : créez d'abord le client.")
        aid = data.get("account_id") or self._next_id("accounts", "account_id", "ACC", 5)
        now = datetime.utcnow().replace(microsecond=0)
        doc = {"account_id": aid, "iban": data.get("iban") or f"MA64{int(aid[3:]):024d}", "customer_id": data["customer_id"],
               "type": data["type"], "opened_at": now, "status": data.get("status") or "active", "currency": "MAD",
               "balance": float(data.get("balance") or 0),
               "devices": self._clean_devices(data.get("devices"), now), "ips": self._clean_ips(data.get("ips"), now)}
        _enum(doc["status"], ACCOUNT_STATUS, "status")
        try:
            self.db.accounts.insert_one(doc)
        except DuplicateKeyError:
            raise CrudError("Ce compte ou cet IBAN existe déjà.")
        return {"ok": True, "id": aid, "graph": self._graph(*self._account_graph(doc))}

    def get_account(self, aid):
        return self.db.accounts.find_one({"account_id": aid}, {"_id": 0})

    def list_accounts(self, text=None, customer_id=None, status=None, limit=200):
        q = {}
        if customer_id:
            q["customer_id"] = customer_id
        if status:
            q["status"] = status
        if text:
            rx = {"$regex": text, "$options": "i"}
            q["$or"] = [{"account_id": rx}, {"iban": rx}, {"customer_id": rx}, {"devices.device_id": rx}, {"ips.ip": rx}]
        return list(self.db.accounts.find(q, {"_id": 0}).sort("account_id", 1).limit(limit))

    def update_account(self, aid, fields):
        a = self.get_account(aid)
        if not a:
            raise CrudError(f"Compte {aid} introuvable.")
        upd = {}
        if fields.get("type"):
            _enum(fields["type"], ACCOUNT_TYPES, "type"); upd["type"] = fields["type"]
        if fields.get("status"):
            _enum(fields["status"], ACCOUNT_STATUS, "status"); upd["status"] = fields["status"]
        if fields.get("balance") not in (None, ""):
            upd["balance"] = float(fields["balance"])
        if "devices" in fields and fields["devices"] is not None:
            upd["devices"] = self._clean_devices(fields["devices"], a["opened_at"])
        if "ips" in fields and fields["ips"] is not None:
            upd["ips"] = self._clean_ips(fields["ips"], a["opened_at"])
        if not upd:
            raise CrudError("Aucune modification fournie.")
        self.db.accounts.update_one({"account_id": aid}, {"$set": upd})
        return {"ok": True, "id": aid, "graph": self._graph(*self._account_graph(self.get_account(aid)))}

    def delete_account(self, aid, cascade=False):
        if not self.get_account(aid):
            raise CrudError(f"Compte {aid} introuvable.")
        txq = {"$or": [{"from_account": aid}, {"to_account": aid}]}
        n_tx = self.db.transactions.count_documents(txq)
        if n_tx and not cascade:
            raise CrudError(f"Le compte a {n_tx} transaction(s). Cochez la suppression en cascade pour les supprimer aussi.")
        self.db.transactions.delete_many(txq)
        self.db.alerts.delete_many({"account_id": aid})
        self.db.accounts.delete_one({"account_id": aid})
        return {"ok": True, "id": aid, "deleted_transactions": n_tx,
                "graph": self._graph(("MATCH (a:Account {account_id: $id}) DETACH DELETE a", {"id": aid}), self._cleanup())}

    # ------------------------------------------------------------------ transactions
    def _tx_graph(self, t):
        if t["status"] == "completed":
            return [("""MATCH (a:Account {account_id: $src}), (b:Account {account_id: $dst})
                        MERGE (a)-[t:TRANSFER {tx_id: $id}]->(b)
                        SET t.amount = $amount, t.ts = datetime($ts), t.channel = $channel""",
                     {"src": t["from_account"], "dst": t["to_account"], "id": t["tx_id"], "amount": float(t["amount"]),
                      "ts": _iso(t["timestamp"]), "channel": t["channel"]})]
        return [("MATCH ()-[t:TRANSFER {tx_id: $id}]->() DELETE t", {"id": t["tx_id"]})]

    def create_transaction(self, data):
        _require(data, ["from_account", "to_account", "amount"])
        if data["from_account"] == data["to_account"]:
            raise CrudError("Le compte émetteur et le compte bénéficiaire doivent être différents.")
        for k in ("from_account", "to_account"):
            if not self.get_account(data[k]):
                raise CrudError(f"Compte {data[k]} introuvable.")
        amount = float(data["amount"])
        if amount <= 0:
            raise CrudError("Le montant doit être strictement positif.")
        channel, status = data.get("channel") or "mobile", data.get("status") or "completed"
        _enum(channel, CHANNELS, "canal"); _enum(status, TX_STATUS, "statut")
        tid = data.get("tx_id") or self._next_id("transactions", "tx_id", "TX", 6)
        doc = {"tx_id": tid, "from_account": data["from_account"], "to_account": data["to_account"], "amount": amount,
               "currency": "MAD", "timestamp": data.get("timestamp") or datetime.utcnow().replace(microsecond=0),
               "channel": channel, "status": status, "metadata": data.get("metadata") or {}}
        try:
            self.db.transactions.insert_one(doc)
        except DuplicateKeyError:
            raise CrudError(f"La transaction {tid} existe déjà.")
        return {"ok": True, "id": tid, "graph": self._graph(*self._tx_graph(doc))}

    def get_transaction(self, tid):
        return self.db.transactions.find_one({"tx_id": tid}, {"_id": 0})

    def list_transactions(self, account=None, status=None, channel=None, min_amount=None, max_amount=None, limit=200):
        q = {}
        if account:
            q["$or"] = [{"from_account": account}, {"to_account": account}]
        if status:
            q["status"] = status
        if channel:
            q["channel"] = channel
        if min_amount is not None or max_amount is not None:
            q["amount"] = {}
            if min_amount is not None:
                q["amount"]["$gte"] = float(min_amount)
            if max_amount is not None:
                q["amount"]["$lt"] = float(max_amount)
        return list(self.db.transactions.find(q, {"_id": 0}).sort("timestamp", -1).limit(limit))

    def update_transaction(self, tid, fields):
        if not self.get_transaction(tid):
            raise CrudError(f"Transaction {tid} introuvable.")
        upd = {}
        if fields.get("amount") not in (None, ""):
            if float(fields["amount"]) <= 0:
                raise CrudError("Le montant doit être strictement positif.")
            upd["amount"] = float(fields["amount"])
        if fields.get("channel"):
            _enum(fields["channel"], CHANNELS, "canal"); upd["channel"] = fields["channel"]
        if fields.get("status"):
            _enum(fields["status"], TX_STATUS, "statut"); upd["status"] = fields["status"]
        if fields.get("timestamp"):
            upd["timestamp"] = fields["timestamp"]
        if not upd:
            raise CrudError("Aucune modification fournie.")
        self.db.transactions.update_one({"tx_id": tid}, {"$set": upd})
        return {"ok": True, "id": tid, "graph": self._graph(*self._tx_graph(self.get_transaction(tid)))}

    def delete_transaction(self, tid):
        if not self.get_transaction(tid):
            raise CrudError(f"Transaction {tid} introuvable.")
        self.db.transactions.delete_one({"tx_id": tid})
        return {"ok": True, "id": tid, "graph": self._graph(("MATCH ()-[t:TRANSFER {tx_id: $id}]->() DELETE t", {"id": tid}))}

    # ------------------------------------------------------------------ alertes (créées par l'analyse, traitées ici)
    def list_alerts(self, level=None, status=None):
        q = {k: v for k, v in (("level", level), ("status", status)) if v}
        return list(self.db.alerts.find(q, {"_id": 0}).sort("score", -1))

    def set_alert_status(self, aid, status):
        _enum(status, ALERT_STATUS, "statut")
        if not self.db.alerts.update_one({"account_id": aid}, {"$set": {"status": status}}).matched_count:
            raise CrudError(f"Aucune alerte pour le compte {aid}.")
        return {"ok": True, "id": aid, "graph": "non concerné"}

    def delete_alert(self, aid):
        if not self.db.alerts.delete_one({"account_id": aid}).deleted_count:
            raise CrudError(f"Aucune alerte pour le compte {aid}.")
        return {"ok": True, "id": aid, "graph": "non concerné"}
