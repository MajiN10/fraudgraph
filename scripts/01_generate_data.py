"""Génère le jeu de données SYNTHÉTIQUE (reproductible, graine fixe).

Sorties dans data/ :
  customers.json, accounts.json, transactions.json   -> importés dans MongoDB
  ground_truth.json                                   -> vérité terrain, utilisée UNIQUEMENT
                                                         pour l'évaluation (jamais chargée en base)

Quatre typologies de fraude sont injectées dans un bruit de transactions légitimes :
  CYCLE      aller-retour de fonds entre 4-5 comptes
  MULE       chaîne source -> mules -> sortie (comptes intermédiaires)
  SHARED_ID  réseaux de comptes partageant appareil / IP / adresse
  STRUCT     fractionnement de virements sous le seuil de 10 000 MAD (smurfing)
"""
import json
import random
import sys
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from config import DATA_DIR

SEED = 2026
random.seed(SEED)
N_TX = 1500
START = datetime(2026, 9, 1)
END = datetime(2026, 11, 30, 23, 59)

FIRST = ["Sara", "Youssef", "Salma", "Omar", "Imane", "Mehdi", "Hajar", "Amine", "Khadija", "Reda", "Nadia",
         "Anas", "Meryem", "Karim", "Zineb", "Hamza", "Soukaina", "Ayoub", "Loubna", "Walid", "Fatima", "Bilal"]
LAST = ["Alaoui", "Bennani", "Idrissi", "Tazi", "El Fassi", "Berrada", "Chraibi", "Lahlou", "Mansouri", "Naciri",
        "Ouazzani", "Skalli", "Benjelloun", "Zniber", "Amrani", "Haddad", "Kettani", "Squalli", "Rifai", "Filali"]
CITIES = [("Casablanca", "20000"), ("Rabat", "10000"), ("Marrakech", "40000"), ("Fès", "30000"), ("Tanger", "90000"),
          ("Agadir", "80000"), ("Oujda", "60000"), ("Kénitra", "14000"), ("Tétouan", "93000"), ("Meknès", "50000")]
STREETS = ["Av. Hassan II", "Bd Mohammed V", "Rue des FAR", "Av. Allal Ben Abdellah", "Rue Ibn Sina",
           "Bd Zerktouni", "Rue Al Massira", "Av. des Nations Unies", "Rue Oued Fès", "Bd Anfa"]
CHANNELS = ["mobile", "web", "atm", "branch"]
OS = ["Android", "iOS", "Windows", "macOS"]

_used = set()


def uniq(fn):
    while True:
        v = fn()
        if v not in _used:
            _used.add(v)
            return v


def iso(d):
    return d.strftime("%Y-%m-%dT%H:%M:%SZ")


def rand_dt(a=START, b=END):
    return a + timedelta(seconds=random.randint(0, int((b - a).total_seconds())))


# ------------------------------------------------------------------ référentiels
addresses = {}


def new_address():
    aid = f"ADR{len(addresses) + 1:03d}"
    city, cp = random.choice(CITIES)
    addresses[aid] = {"address_id": aid, "street": f"{random.randint(1, 180)} {random.choice(STREETS)}",
                      "city": city, "postal_code": cp}
    return aid


devices = {}


def new_device():
    did = f"DEV{len(devices) + 1:03d}"
    devices[did] = {"device_id": did, "os": random.choice(OS)}
    return did


ips = []


def new_ip():
    ip = uniq(lambda: f"105.{random.randint(64, 190)}.{random.randint(0, 255)}.{random.randint(1, 254)}")
    ips.append(ip)
    return ip


customers, accounts = {}, {}
truth = {}          # account_id -> [typologies]
rings = []          # description des structures injectées


def new_customer(created, address_id=None, segment=None):
    cid = f"C{len(customers) + 1:04d}"
    first, last = random.choice(FIRST), random.choice(LAST)
    seg = segment or random.choices(["retail", "premium", "business"], [0.7, 0.2, 0.1])[0]
    c = {
        "customer_id": cid, "first_name": first, "last_name": last,
        "cin": uniq(lambda: random.choice("ABCDEFGHJKLMNPRSTUVWXYZ") + random.choice("ABCDEFGHJKLMNPRSTUVWXYZ")
                    + f"{random.randint(100000, 999999)}"),
        "date_of_birth": iso(datetime(random.randint(1960, 2003), random.randint(1, 12), random.randint(1, 28))),
        "email": f"{first}.{last}{random.randint(1, 999)}@mail.ma".lower().replace(" ", ""),
        "phone": f"+2126{random.randint(10000000, 99999999)}",
        "segment": seg,
        "kyc": {"level": random.choice(["basic", "standard", "enhanced"]), "verified_at": iso(created),
                "documents": random.sample(["cin", "passeport", "justificatif_domicile", "bulletin_paie"], k=random.randint(1, 3))},
        "address": None, "created_at": iso(created),
    }
    if seg == "business":     # attributs variables : document hétérogène
        c["company"] = {"ice": f"00{random.randint(10**12, 10**13 - 1)}", "activity": random.choice(["commerce", "BTP", "services", "import-export"])}
    aid = address_id or new_address()
    c["address"] = dict(addresses[aid])
    customers[cid] = c
    return cid


def new_account(cid, opened, devs, ip_list, typo=None):
    acc_id = f"ACC{len(accounts) + 1:05d}"
    accounts[acc_id] = {
        "account_id": acc_id,
        "iban": "MA64" + "0000" + f"{len(accounts) + 1:020d}",
        "customer_id": cid,
        "type": random.choice(["courant", "courant", "epargne", "pro"]),
        "opened_at": iso(opened), "status": "active", "currency": "MAD",
        "balance": round(random.uniform(200, 80000), 2),
        "devices": [{"device_id": d, "os": devices[d]["os"], "first_seen": iso(opened + timedelta(days=random.randint(0, 5)))} for d in devs],
        "ips": [{"ip": ip, "first_seen": iso(opened + timedelta(days=random.randint(0, 5)))} for ip in ip_list],
    }
    if typo:
        truth.setdefault(acc_id, []).append(typo)
    return acc_id


def recent_open():
    return rand_dt(datetime(2026, 8, 15), datetime(2026, 10, 20))


# ------------------------------------------------------------------ comptes légitimes
normal_accounts = []
for _ in range(100):
    cid = new_customer(rand_dt(datetime(2021, 1, 1), datetime(2025, 12, 1)))
    dev, ip = new_device(), new_ip()          # un appareil et une IP par client (partagés par ses comptes)
    for _k in range(random.choice([1, 1, 2, 2, 2])):
        a = new_account(cid, rand_dt(datetime(2021, 1, 1), datetime(2025, 12, 1)), [dev], [ip])
        normal_accounts.append(a)

for a in random.sample(normal_accounts, 14):           # changement de téléphone : un 2e appareil
    d2 = new_device()
    accounts[a]["devices"].append({"device_id": d2, "os": devices[d2]["os"], "first_seen": accounts[a]["opened_at"]})

# Cas légitimes ambigus (faux positifs potentiels) : familles et bureaux partageant appareil / IP
for _ in range(6):                         # couples : même appareil ET même IP (foyer)
    a, b = random.sample(normal_accounts, 2)
    if accounts[a]["customer_id"] != accounts[b]["customer_id"]:
        accounts[b]["devices"] = [dict(accounts[a]["devices"][0])]
        accounts[b]["ips"] = [dict(accounts[a]["ips"][0])]
office_ip = new_ip()                       # un wifi de bureau : 4 comptes partagent une IP
for a in random.sample(normal_accounts, 4):
    accounts[a]["ips"].append({"ip": office_ip, "first_seen": accounts[a]["opened_at"]})

# ------------------------------------------------------------------ structures frauduleuses
fraud_tx = []
tx_counter = [0]


def add_tx(src, dst, amount, ts, channel=None, status="completed"):
    tx_counter[0] += 1
    ch = channel or random.choice(CHANNELS)
    src_acc = accounts[src]
    meta = {}
    if ch == "mobile":
        d = src_acc["devices"][0]
        meta = {"device_id": d["device_id"], "ip": src_acc["ips"][0]["ip"], "app_version": random.choice(["4.2.1", "4.3.0", "5.0.2"])}
    elif ch == "web":
        meta = {"ip": src_acc["ips"][0]["ip"], "browser": random.choice(["Chrome", "Firefox", "Safari", "Edge"])}
    elif ch == "atm":
        meta = {"atm_id": f"ATM{random.randint(1, 60):03d}"}
    else:
        meta = {"agency": f"AG{random.randint(1, 25):02d}", "teller_id": f"T{random.randint(100, 999)}"}
    return {"from_account": src, "to_account": dst, "amount": round(amount, 2), "currency": "MAD",
            "timestamp": iso(ts), "channel": ch, "status": status, "metadata": meta}


def fraud_account(typo, own_dev=True, ip_list=None, dev_list=None, address_id=None, opened=None):
    cid = new_customer(opened or recent_open(), address_id=address_id)
    devs = dev_list if dev_list is not None else [new_device()]
    ipl = ip_list if ip_list is not None else [new_ip()]
    return new_account(cid, opened or recent_open(), devs, ipl, typo)


# 1) CYCLES : 4 réseaux d'aller-retour de fonds
for ring_no, size in enumerate((4, 4, 5, 5)):
    slow = ring_no == 3          # réseau "prudent" : sauts espacés de 2 à 3 jours (échappe à la fenêtre de 7 jours)
    members = [fraud_account("CYCLE") for _ in range(size)]
    rings.append({"type": "CYCLE", "accounts": members})
    t0 = rand_dt(datetime(2026, 10, 1), datetime(2026, 11, 10))
    for rnd in range(2):
        amount = random.uniform(40000, 90000)
        t = t0 + timedelta(days=2 * rnd)
        for i in range(size):
            fraud_tx.append(add_tx(members[i], members[(i + 1) % size], amount, t))
            amount *= random.uniform(0.985, 0.995)
            t += timedelta(days=random.uniform(2, 3)) if slow else timedelta(hours=random.uniform(1, 6))

# 2) CHAÎNES DE MULES : source (victime) -> mules -> sortie
for chain_no, k in enumerate((3, 3, 4, 2, 3)):
    slow = chain_no == 3         # chaîne "prudente" : 3 à 5 h entre deux sauts (échappe à la fenêtre de 2 h)
    source = random.choice(normal_accounts)
    mules = [fraud_account("MULE") for _ in range(k)]
    cashout = fraud_account("MULE")
    chain = [source] + mules + [cashout]
    rings.append({"type": "MULE", "accounts": mules + [cashout], "source": source})
    for rep in range(3):
        amount = random.uniform(60000, 150000)
        t = rand_dt(datetime(2026, 10, 5), datetime(2026, 11, 25))
        for i in range(len(chain) - 1):
            fraud_tx.append(add_tx(chain[i], chain[i + 1], amount, t))
            amount *= random.uniform(0.95, 0.985)
            t += timedelta(hours=random.uniform(3, 5)) if slow else timedelta(minutes=random.randint(10, 80))

# 3) IDENTIFIANTS PARTAGÉS : réseaux de comptes ouverts avec le même appareil / la même IP
for ring_id, size in enumerate((7, 6, 8)):
    dev, ip = new_device(), new_ip()
    adr = new_address() if ring_id == 0 else None   # le réseau 0 partage aussi une adresse
    opened = recent_open()
    members = [fraud_account("SHARED_ID", dev_list=[dev], ip_list=[ip], address_id=adr,
                             opened=opened + timedelta(days=random.randint(0, 6))) for _ in range(size)]
    rings.append({"type": "SHARED_ID", "accounts": members, "device": dev, "ip": ip})
    collector = members[0]
    for m in members[1:]:
        for _ in range(random.randint(2, 4)):
            fraud_tx.append(add_tx(m, collector, random.uniform(3000, 8000), rand_dt(datetime(2026, 10, 10), datetime(2026, 11, 28))))

# 4) STRUCTURING : fractionnement sous le seuil de 10 000 MAD
for n_tx in (18, 22, 16):
    collector = fraud_account("STRUCT")
    smurfs = [fraud_account("STRUCT") for _ in range(8)]
    rings.append({"type": "STRUCT", "accounts": [collector] + smurfs})
    t0 = rand_dt(datetime(2026, 10, 15), datetime(2026, 11, 20))
    for i in range(n_tx):
        fraud_tx.append(add_tx(smurfs[i % 8], collector, random.uniform(9000, 9900),
                               t0 + timedelta(hours=random.uniform(0, 72))))

# ------------------------------------------------------------------ transactions légitimes (bruit)
n_normal = N_TX - len(fraud_tx)
normal_tx = []
for _ in range(n_normal):
    a, b = random.sample(normal_accounts, 2)
    amount = random.lognormvariate(6.6, 1.1)           # médiane ~ 735 MAD
    if random.random() < 0.04:                          # quelques gros virements légitimes
        amount = random.uniform(10000, 30000)
    status = random.choices(["completed", "rejected"], [0.97, 0.03])[0]
    normal_tx.append(add_tx(a, b, min(amount, 45000), rand_dt(), status=status))

txs = fraud_tx + normal_tx
txs.sort(key=lambda t: t["timestamp"])
txs = [{"tx_id": f"TX{i:06d}", **t} for i, t in enumerate(txs, 1)]

# ------------------------------------------------------------------ écriture
DATA_DIR.mkdir(exist_ok=True)


def dump(name, obj):
    (DATA_DIR / name).write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")


dump("customers.json", list(customers.values()))
dump("accounts.json", list(accounts.values()))
dump("transactions.json", txs)
dump("ground_truth.json", {"seed": SEED, "accounts": truth, "structures": rings})

n_dev = len({d["device_id"] for a in accounts.values() for d in a["devices"]})
n_ip = len({i["ip"] for a in accounts.values() for i in a["ips"]})
n_adr = len({c["address"]["address_id"] for c in customers.values()})
n_nodes = len(customers) + len(accounts) + n_dev + n_ip + n_adr
completed = sum(1 for t in txs if t["status"] == "completed")
n_rel = len(accounts) + len(customers) + sum(len(a["devices"]) + len(a["ips"]) for a in accounts.values()) + completed
print(f"clients={len(customers)} comptes={len(accounts)} transactions={len(txs)} (terminées={completed})")
print(f"appareils={n_dev} ip={n_ip} adresses={n_adr}")
print(f"=> nœuds Neo4j ≈ {n_nodes}   relations Neo4j ≈ {n_rel}")
print(f"comptes frauduleux (vérité terrain) = {len(truth)} ; transactions frauduleuses = {len(fraud_tx)}")
