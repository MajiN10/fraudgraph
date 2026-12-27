"""Synchronisation MongoDB -> Neo4j, REJOUABLE (MERGE partout, aucun doublon).

Lit les 3 collections métier dans MongoDB, crée contraintes et index, puis charge par lots :
5 types de nœuds  : Customer, Account, Device, IPAddress, Address
5 types de liens  : OWNS, LIVES_AT, USES_DEVICE, USED_IP, TRANSFER
Seules les transactions « completed » deviennent des virements dans le graphe.
"""
import sys
from pathlib import Path

from pymongo import MongoClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from config import MONGO_DB, MONGO_URI, ROOT
from neo4j_utils import driver

BATCH = 500


def batches(rows, n=BATCH):
    for i in range(0, len(rows), n):
        yield rows[i:i + n]


def iso(d):
    return d.strftime("%Y-%m-%dT%H:%M:%SZ")


def main():
    db = MongoClient(MONGO_URI)[MONGO_DB]
    drv = driver()
    with drv.session() as s:
        for stmt in (ROOT / "cypher" / "constraints.cypher").read_text(encoding="utf-8").split(";"):
            lines = [l for l in stmt.splitlines() if not l.strip().startswith("//")]
            if "".join(lines).strip():
                s.run("\n".join(lines))

        customers = list(db.customers.find({}, {"_id": 0}))
        accounts = list(db.accounts.find({}, {"_id": 0}))
        txs = list(db.transactions.find({"status": "completed"}, {"_id": 0}))

        cust_rows = [{"customer_id": c["customer_id"], "name": f"{c['first_name']} {c['last_name']}", "cin": c["cin"],
                      "segment": c["segment"], "address_id": c["address"]["address_id"], "street": c["address"].get("street"),
                      "city": c["address"]["city"]} for c in customers]
        acc_rows = [{"account_id": a["account_id"], "iban": a["iban"], "type": a["type"], "status": a["status"],
                     "opened_at": iso(a["opened_at"]), "customer_id": a["customer_id"]} for a in accounts]
        dev_rows = [{"account_id": a["account_id"], "device_id": d["device_id"], "os": d.get("os"), "first_seen": iso(d["first_seen"])}
                    for a in accounts for d in a.get("devices", [])]
        ip_rows = [{"account_id": a["account_id"], "ip": i["ip"], "first_seen": iso(i["first_seen"])}
                   for a in accounts for i in a.get("ips", [])]
        tx_rows = [{"tx_id": t["tx_id"], "src": t["from_account"], "dst": t["to_account"], "amount": float(t["amount"]),
                    "ts": iso(t["timestamp"]), "channel": t["channel"]} for t in txs]

        for rows in batches(cust_rows):
            s.run("""UNWIND $rows AS r
                     MERGE (c:Customer {customer_id: r.customer_id})
                       SET c.name = r.name, c.cin = r.cin, c.segment = r.segment
                     MERGE (ad:Address {address_id: r.address_id})
                       SET ad.street = r.street, ad.city = r.city
                     MERGE (c)-[:LIVES_AT]->(ad)""", rows=rows)
        for rows in batches(acc_rows):
            s.run("""UNWIND $rows AS r
                     MERGE (a:Account {account_id: r.account_id})
                       SET a.iban = r.iban, a.type = r.type, a.status = r.status, a.opened_at = datetime(r.opened_at)
                     WITH a, r
                     MATCH (c:Customer {customer_id: r.customer_id})
                     MERGE (c)-[:OWNS]->(a)""", rows=rows)
        for rows in batches(dev_rows):
            s.run("""UNWIND $rows AS r
                     MATCH (a:Account {account_id: r.account_id})
                     MERGE (d:Device {device_id: r.device_id}) SET d.os = r.os
                     MERGE (a)-[u:USES_DEVICE]->(d) SET u.first_seen = datetime(r.first_seen)""", rows=rows)
        for rows in batches(ip_rows):
            s.run("""UNWIND $rows AS r
                     MATCH (a:Account {account_id: r.account_id})
                     MERGE (i:IPAddress {ip: r.ip})
                     MERGE (a)-[u:USED_IP]->(i) SET u.first_seen = datetime(r.first_seen)""", rows=rows)
        for rows in batches(tx_rows):
            s.run("""UNWIND $rows AS r
                     MATCH (a:Account {account_id: r.src}), (b:Account {account_id: r.dst})
                     MERGE (a)-[t:TRANSFER {tx_id: r.tx_id}]->(b)
                       SET t.amount = r.amount, t.ts = datetime(r.ts), t.channel = r.channel""", rows=rows)

        print("Synchronisation terminée. Contenu du graphe :")
        for rec in s.run("MATCH (n) UNWIND labels(n) AS l RETURN l AS element, count(*) AS n ORDER BY element"):
            print(f"  nœuds {rec['element']:10s} {rec['n']}")
        for rec in s.run("MATCH ()-[r]->() RETURN type(r) AS element, count(*) AS n ORDER BY element"):
            print(f"  liens {rec['element']:12s} {rec['n']}")
        total = s.run("MATCH ()-[r]->() RETURN count(r) AS n").single()["n"]
        nodes = s.run("MATCH (n) RETURN count(n) AS n").single()["n"]
        print(f"  TOTAL : {nodes} nœuds, {total} relations")
    drv.close()


if __name__ == "__main__":
    main()
