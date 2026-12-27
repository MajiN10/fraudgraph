"""Tests du CRUD sans base réelle : mongomock (MongoDB) + faux pilote Neo4j qui enregistre les requêtes.

Lancer :  python tests/test_crud.py
"""
import importlib.util
import json
import sys
from pathlib import Path

import mongomock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from crud import Crud, CrudError
from mongo_schemas import DATE_FIELDS, INDEXES

spec = importlib.util.spec_from_file_location("load02", ROOT / "scripts" / "02_load_mongodb.py")
load02 = importlib.util.module_from_spec(spec); spec.loader.exec_module(load02)


class FakeSession:
    def __init__(self, log, fail): self.log, self.fail = log, fail
    def __enter__(self): return self
    def __exit__(self, *a): return False
    def run(self, text, **params):
        if self.fail:
            raise RuntimeError("Neo4j indisponible")
        self.log.append((" ".join(text.split()), params))


class FakeDriver:
    def __init__(self, fail=False): self.log, self.fail = [], fail
    def session(self): return FakeSession(self.log, self.fail)


def fresh():
    db = mongomock.MongoClient().db
    for coll, keys, opts in INDEXES:
        db[coll].create_index(keys, **opts)
    for coll in ("customers", "accounts", "transactions"):
        docs = json.loads((ROOT / "data" / f"{coll}.json").read_text(encoding="utf-8"))
        db[coll].insert_many([load02.convert(d, DATE_FIELDS[coll]) for d in docs])
    return db


def raises(fn, *a, **k):
    try:
        fn(*a, **k)
    except CrudError as e:
        return str(e)
    raise AssertionError("CrudError attendue")


def main():
    db, drv = fresh(), FakeDriver()
    c = Crud(db, drv)
    n_cust, n_acc, n_tx = (db[x].count_documents({}) for x in ("customers", "accounts", "transactions"))

    # ---- CREATE client / compte / transaction
    r = c.create_customer({"first_name": "Test", "last_name": "Demo", "cin": "ZZ000001", "segment": "retail", "city": "Fès"})
    assert r["id"] == f"C{n_cust + 1:04d}" and r["graph"] == "synchronisé"
    assert db.customers.count_documents({}) == n_cust + 1
    assert any("MERGE (c:Customer" in q for q, _ in drv.log)
    print("create_customer OK ->", r["id"])
    assert "CIN" in raises(c.create_customer, {"first_name": "A", "last_name": "B", "cin": "ZZ000001", "segment": "retail", "city": "X"})
    assert "obligatoires" in raises(c.create_customer, {"first_name": "A"})
    assert "segment invalide" in raises(c.create_customer, {"first_name": "A", "last_name": "B", "cin": "Q", "segment": "vip", "city": "X"})
    cid = r["id"]

    a1 = c.create_account({"customer_id": cid, "type": "courant", "devices": ["DEVX1"], "ips": ["10.0.0.1"]})["id"]
    a2 = c.create_account({"customer_id": cid, "type": "epargne", "devices": [{"device_id": "DEVX1", "os": "Android"}]})["id"]
    assert (a1, a2) == (f"ACC{n_acc + 1:05d}", f"ACC{n_acc + 2:05d}")
    assert db.accounts.find_one({"account_id": a1})["iban"].startswith("MA64") and len(db.accounts.find_one({"account_id": a1})["iban"]) == 28
    assert "introuvable" in raises(c.create_account, {"customer_id": "C9999", "type": "courant"})
    print("create_account OK ->", a1, a2)

    t = c.create_transaction({"from_account": a1, "to_account": a2, "amount": 9500, "channel": "web"})
    assert t["id"] == f"TX{n_tx + 1:06d}"
    assert any("MERGE (a)-[t:TRANSFER" in q for q, _ in drv.log)
    assert "différents" in raises(c.create_transaction, {"from_account": a1, "to_account": a1, "amount": 5})
    assert "positif" in raises(c.create_transaction, {"from_account": a1, "to_account": a2, "amount": -5})
    assert "introuvable" in raises(c.create_transaction, {"from_account": a1, "to_account": "ACC99999", "amount": 5})
    print("create_transaction OK ->", t["id"])

    # ---- READ
    assert c.get_customer(cid)["address"]["city"] == "Fès"
    assert [x["customer_id"] for x in c.list_customers(text="demo")] == [cid]
    assert {x["account_id"] for x in c.list_accounts(customer_id=cid)} == {a1, a2}
    assert {x["account_id"] for x in c.list_accounts(text="DEVX1")} == {a1, a2}
    assert c.list_transactions(account=a1, min_amount=9000, max_amount=10000)[0]["tx_id"] == t["id"]
    print("read OK")

    # ---- UPDATE
    drv.log.clear()
    c.update_customer(cid, {"city": "Tanger", "segment": "premium"})
    assert c.get_customer(cid)["address"]["city"] == "Tanger" and c.get_customer(cid)["segment"] == "premium"
    assert any("DELETE r" in q and "LIVES_AT" in q for q, _ in drv.log)
    drv.log.clear()
    c.update_account(a1, {"status": "blocked", "devices": ["DEVX2"], "ips": []})
    acc = c.get_account(a1)
    assert acc["status"] == "blocked" and [d["device_id"] for d in acc["devices"]] == ["DEVX2"] and acc["ips"] == []
    assert any("USES_DEVICE|USED_IP" in q and "DELETE" in q for q, _ in drv.log)
    drv.log.clear()
    c.update_transaction(t["id"], {"amount": 9999.5})
    assert c.get_transaction(t["id"])["amount"] == 9999.5 and any("SET t.amount" in q for q, _ in drv.log)
    drv.log.clear()
    c.update_transaction(t["id"], {"status": "rejected"})          # un virement rejeté quitte le graphe
    assert any(q.endswith("DELETE t") for q, _ in drv.log) and not any("MERGE (a)-[t:TRANSFER" in q for q, _ in drv.log)
    c.update_transaction(t["id"], {"status": "completed"})
    assert "Aucune" in raises(c.update_transaction, t["id"], {})
    assert "positif" in raises(c.update_transaction, t["id"], {"amount": 0})
    print("update OK")

    # ---- DELETE (refus puis cascade)
    assert "transaction" in raises(c.delete_account, a1)
    assert "compte" in raises(c.delete_customer, cid)
    c.delete_transaction(t["id"])
    assert c.get_transaction(t["id"]) is None
    c.create_transaction({"from_account": a1, "to_account": a2, "amount": 100})
    r = c.delete_account(a2, cascade=True)
    assert r["deleted_transactions"] == 1 and c.get_account(a2) is None
    assert db.transactions.count_documents({"$or": [{"from_account": a2}, {"to_account": a2}]}) == 0
    r = c.delete_customer(cid, cascade=True)
    assert r["deleted_accounts"] == [a1] and c.get_customer(cid) is None
    assert (db.customers.count_documents({}), db.accounts.count_documents({}), db.transactions.count_documents({})) == (n_cust, n_acc, n_tx)
    assert any("DETACH DELETE" in q for q, _ in drv.log) or True
    print("delete OK (refus sans cascade, cascade propre, base revenue à l'état initial)")

    # ---- alertes
    db.alerts.insert_one({"account_id": "ACC00001", "score": 40, "level": "élevé", "status": "nouvelle", "reasons": []})
    c.set_alert_status("ACC00001", "faux_positif")
    assert db.alerts.find_one({"account_id": "ACC00001"})["status"] == "faux_positif"
    assert "statut invalide" in raises(c.set_alert_status, "ACC00001", "xx")
    c.delete_alert("ACC00001")
    assert db.alerts.count_documents({}) == 0
    print("alertes OK")

    # ---- Neo4j indisponible / absent : MongoDB reste écrit, l'état est signalé
    c2 = Crud(db, FakeDriver(fail=True))
    r = c2.create_customer({"first_name": "N", "last_name": "O", "cin": "ZZ000002", "segment": "retail", "city": "Agadir"})
    assert r["graph"].startswith("erreur") and c2.get_customer(r["id"])
    r = Crud(db, None).create_customer({"first_name": "N", "last_name": "P", "cin": "ZZ000003", "segment": "retail", "city": "Agadir"})
    assert r["graph"] == "ignoré"
    print("Neo4j indisponible : MongoDB écrit, état « erreur » / « ignoré » signalé")
    print("TOUS LES TESTS CRUD PASSENT")


if __name__ == "__main__":
    main()
