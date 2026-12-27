"""Tableau de bord Streamlit : alertes classées, explication du score, graphe d'un compte, mesures.

Lancer :  streamlit run app/dashboard.py
"""
import json
import sys
from pathlib import Path

import networkx as nx
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from pymongo import MongoClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from config import MONGO_DB, MONGO_URI, RESULTS_DIR
from crud import (ACCOUNT_STATUS, ACCOUNT_TYPES, ALERT_STATUS, CHANNELS, SEGMENTS, TX_STATUS, Crud, CrudError)
from detection import run_detection
from neo4j_utils import driver, run_query

st.set_page_config(page_title="FraudGraph", layout="wide")
LEVEL_COLOR = {"critique": "#c0392b", "élevé": "#e67e22", "moyen": "#f1c40f"}
NODE_COLOR = {"Account": "#2e86de", "Device": "#8e44ad", "IPAddress": "#16a085", "Customer": "#7f8c8d", "Address": "#95a5a6"}


@st.cache_resource
def mongo():
    return MongoClient(MONGO_URI)[MONGO_DB]


@st.cache_resource
def neo():
    return driver()


@st.cache_resource
def crud_service():
    """Service CRUD ; fonctionne même si Neo4j est arrêté (la synchronisation est alors « ignorée »)."""
    try:
        drv = driver()
    except Exception:
        drv = None
    return Crud(MongoClient(MONGO_URI)[MONGO_DB], drv)


def load_json(name):
    p = RESULTS_DIR / name
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def neighbourhood(account_id, depth):
    q = f"""MATCH p = (a:Account {{account_id: $id}})-[:TRANSFER|USES_DEVICE|USED_IP*1..{depth}]-(x)
            WITH p LIMIT 400
            UNWIND relationships(p) AS r
            RETURN DISTINCT startNode(r) AS s, endNode(r) AS e, type(r) AS t, r.amount AS amount"""
    with neo().session() as s:
        return [(r["s"], r["e"], r["t"], r["amount"]) for r in s.run(q, id=account_id)]


def draw_graph(account_id, depth):
    rows = neighbourhood(account_id, depth)
    g = nx.Graph()
    g.add_node(account_id, label="Account", text=account_id)
    for s_, e_, t, amount in rows:
        for n in (s_, e_):
            lab = list(n.labels)[0]
            key = n.get("account_id") or n.get("device_id") or n.get("ip")
            g.add_node(key, label=lab, text=key)
        a = s_.get("account_id") or s_.get("device_id") or s_.get("ip")
        b = e_.get("account_id") or e_.get("device_id") or e_.get("ip")
        g.add_edge(a, b, type=t, amount=amount)
    pos = nx.spring_layout(g, seed=7, k=0.6)
    ex, ey = [], []
    for a, b in g.edges():
        ex += [pos[a][0], pos[b][0], None]
        ey += [pos[a][1], pos[b][1], None]
    fig = go.Figure(go.Scatter(x=ex, y=ey, mode="lines", line=dict(width=1, color="#bbb"), hoverinfo="none"))
    for lab, col in NODE_COLOR.items():
        ns = [n for n, d in g.nodes(data=True) if d["label"] == lab]
        if ns:
            fig.add_trace(go.Scatter(x=[pos[n][0] for n in ns], y=[pos[n][1] for n in ns], mode="markers+text",
                                     text=[n if n == account_id else "" for n in ns], textposition="top center", name=lab,
                                     marker=dict(size=[22 if n == account_id else 11 for n in ns], color=col),
                                     hovertext=ns, hoverinfo="text"))
    fig.update_layout(height=560, margin=dict(l=0, r=0, t=10, b=0), xaxis=dict(visible=False), yaxis=dict(visible=False),
                      legend=dict(orientation="h"))
    return fig, g


st.title("FraudGraph — détection de réseaux de fraude bancaire")
tab1, tab2, tab3, tab5, tab4 = st.tabs(["Vue d'ensemble", "Alertes classées", "Graphe d'un compte", "Gestion des données (CRUD)",
                                        "Mesures et évaluation"])

db = mongo()
svc = crud_service()
with st.sidebar:
    st.markdown("**État des bases**")
    st.write("MongoDB : connecté")
    st.write("Neo4j : " + ("connecté" if svc.driver else "indisponible (CRUD sans synchronisation du graphe)"))
    if st.button("Relancer l'analyse de fraude", disabled=svc.driver is None,
                 help="Recalcule les caractéristiques dans Neo4j, les scores et les alertes (MongoDB)."):
        with st.spinner("Analyse en cours..."):
            r = run_detection(db, svc.driver)
        st.success(f"{r['accounts']} comptes analysés, {r['alerts']} alertes, {r['removed']} obsolètes supprimées")
with tab1:
    n_tx, n_acc, n_cust, n_alert = (db.transactions.count_documents({}), db.accounts.count_documents({}),
                                    db.customers.count_documents({}), db.alerts.count_documents({}))
    c = st.columns(4)
    c[0].metric("Transactions", n_tx); c[1].metric("Comptes", n_acc); c[2].metric("Clients", n_cust); c[3].metric("Alertes", n_alert)
    left, right = st.columns(2)
    ch = pd.DataFrame(db.transactions.aggregate([{"$match": {"status": "completed"}},
                      {"$group": {"_id": "$channel", "total": {"$sum": "$amount"}, "nb": {"$sum": 1}}}, {"$sort": {"total": -1}}]))
    if not ch.empty:
        left.subheader("Montant par canal (MAD)"); left.bar_chart(ch.set_index("_id")["total"])
    lv = pd.DataFrame(db.alerts.aggregate([{"$group": {"_id": "$level", "nb": {"$sum": 1}}}]))
    if not lv.empty:
        right.subheader("Alertes par niveau"); right.bar_chart(lv.set_index("_id")["nb"])
    facet = list(db.transactions.aggregate([{"$match": {"status": "completed"}}, {"$bucket": {
        "groupBy": "$amount", "boundaries": [0, 1000, 5000, 9000, 10000, 50000, 1000000], "default": "autre",
        "output": {"nb": {"$sum": 1}}}}]))
    st.subheader("Répartition des montants : la tranche 9 000–10 000 est anormalement peuplée")
    bornes = [0, 1000, 5000, 9000, 10000, 50000, 1000000]
    larg = {b: bornes[i + 1] - b for i, b in enumerate(bornes[:-1])}
    lignes = []
    for i, b in enumerate(bornes[:-1]):
        nb = next((f["nb"] for f in facet if f["_id"] == b), 0)
        fin = "+" if bornes[i + 1] >= 1000000 else f"{bornes[i + 1]:,}".replace(",", " ")
        lignes.append({"tranche": f"{i + 1} · {b:,}–{fin}".replace(",", " ") if fin != "+" else f"{i + 1} · {b:,}+".replace(",", " "),
                       "par 1 000 MAD": round(nb * 1000 / larg[b], 1)})
    st.bar_chart(pd.DataFrame(lignes).set_index("tranche")["par 1 000 MAD"])
    st.caption("Nombre de transactions par tranche de 1 000 MAD : on compare des tranches de largeurs différentes à densité égale.")

with tab2:
    alerts = list(db.alerts.find({}, {"_id": 0}).sort("score", -1))
    if not alerts:
        st.info("Aucune alerte : lancer scripts/04_detect_and_alert.py")
    else:
        lv_sel = st.multiselect("Niveaux", list(LEVEL_COLOR), default=list(LEVEL_COLOR))
        df = pd.DataFrame([{"compte": a["account_id"], "score": a["score"], "niveau": a["level"], "statut": a["status"],
                            "règles": ", ".join(r["rule"] for r in a["reasons"])} for a in alerts if a["level"] in lv_sel])
        st.dataframe(df, width="stretch", hide_index=True)
        pick = st.selectbox("Expliquer l'alerte du compte", df["compte"].tolist() if not df.empty else [])
        if pick:
            a = next(x for x in alerts if x["account_id"] == pick)
            st.markdown(f"**Score {a['score']}/100 — niveau {a['level']}**")
            st.table(pd.DataFrame(a["reasons"])[["rule", "points", "detail"]])
            new = st.selectbox("Statut de l'alerte", ["nouvelle", "en_revue", "confirmee", "faux_positif"],
                               index=["nouvelle", "en_revue", "confirmee", "faux_positif"].index(a["status"]))
            if new != a["status"] and st.button("Enregistrer le statut"):
                db.alerts.update_one({"account_id": pick}, {"$set": {"status": new}})
                st.success("Statut mis à jour dans MongoDB")

with tab3:
    default = alerts[0]["account_id"] if alerts else "ACC00001"
    acc = st.text_input("Identifiant de compte", default)
    depth = st.slider("Profondeur du voisinage (sauts)", 1, 3, 2)
    if st.button("Afficher le graphe"):
        try:
            fig, g = draw_graph(acc, depth)
            st.plotly_chart(fig, width="stretch")
            st.caption(f"{g.number_of_nodes()} nœuds, {g.number_of_edges()} relations autour de {acc}")
        except Exception as e:           # connexion Neo4j absente, compte inconnu...
            st.error(f"Impossible d'afficher le graphe : {e}")

def report(res):
    st.success(f"Opération réussie : {res['id']} · graphe Neo4j : {res['graph']}")
    if res["graph"].startswith("erreur"):
        st.warning("MongoDB est à jour ; relancez scripts/03_sync_neo4j.py pour resynchroniser le graphe (script rejouable).")


def attempt(fn, *a, **k):
    try:
        report(fn(*a, **k))
    except CrudError as e:
        st.error(str(e))
    except Exception as e:
        st.error(f"Erreur : {e}")


def table(rows, cols):
    st.dataframe(pd.DataFrame(rows)[cols] if rows else pd.DataFrame(columns=cols), width="stretch", hide_index=True)


with tab5:
    st.caption("MongoDB est la source de vérité ; chaque opération met aussi à jour le graphe Neo4j. "
               "Après des modifications, utilisez « Relancer l'analyse de fraude » dans le panneau de gauche.")
    t_cust, t_acc, t_tx, t_alert = st.tabs(["Clients", "Comptes", "Transactions", "Alertes"])

    # ---------------------------------------------------------------- clients
    with t_cust:
        act = st.radio("Action", ["Lire", "Créer", "Modifier", "Supprimer"], horizontal=True, key="cust_act")
        if act == "Lire":
            c1, c2 = st.columns([3, 1])
            txt = c1.text_input("Recherche (identifiant, nom, CIN, ville)", key="cust_q")
            seg = c2.selectbox("Segment", [""] + SEGMENTS, key="cust_seg")
            rows = svc.list_customers(text=txt or None, segment=seg or None)
            table([{**r, "ville": r["address"]["city"]} for r in rows],
                  ["customer_id", "first_name", "last_name", "cin", "segment", "ville"])
            st.caption(f"{len(rows)} client(s) affiché(s)")
        elif act == "Créer":
            with st.form("cust_create", clear_on_submit=True):
                a, b = st.columns(2)
                fn, ln = a.text_input("Prénom"), b.text_input("Nom")
                cin, seg = a.text_input("CIN"), b.selectbox("Segment", SEGMENTS)
                city, street = a.text_input("Ville"), b.text_input("Adresse")
                mail, phone = a.text_input("E-mail"), b.text_input("Téléphone")
                addr = st.text_input("Identifiant d'adresse existant (optionnel, pour partager une adresse)")
                if st.form_submit_button("Créer le client"):
                    attempt(svc.create_customer, {"first_name": fn, "last_name": ln, "cin": cin, "segment": seg, "city": city,
                                                  "street": street, "email": mail, "phone": phone, "address_id": addr or None})
        else:
            ids = [c["customer_id"] for c in svc.list_customers(limit=1000)]
            cid = st.selectbox("Client", ids, key="cust_pick")
            cur = svc.get_customer(cid) if cid else None
            if cur and act == "Modifier":
                with st.form("cust_update"):
                    a, b = st.columns(2)
                    fn, ln = a.text_input("Prénom", cur["first_name"]), b.text_input("Nom", cur["last_name"])
                    seg = a.selectbox("Segment", SEGMENTS, index=SEGMENTS.index(cur["segment"]))
                    city, street = b.text_input("Ville", cur["address"]["city"]), a.text_input("Adresse", cur["address"].get("street", ""))
                    if st.form_submit_button("Enregistrer les modifications"):
                        attempt(svc.update_customer, cid, {"first_name": fn, "last_name": ln, "segment": seg, "city": city, "street": street})
            elif cur:
                n_acc = len(svc.list_accounts(customer_id=cid))
                st.warning(f"{cur['first_name']} {cur['last_name']} possède {n_acc} compte(s).")
                casc = st.checkbox("Supprimer aussi ses comptes et leurs transactions (cascade)", key="cust_casc")
                ok = st.checkbox("Je confirme la suppression", key="cust_ok")
                if st.button("Supprimer le client", disabled=not ok):
                    attempt(svc.delete_customer, cid, cascade=casc)

    # ---------------------------------------------------------------- comptes
    with t_acc:
        act = st.radio("Action", ["Lire", "Créer", "Modifier", "Supprimer"], horizontal=True, key="acc_act")
        if act == "Lire":
            c1, c2 = st.columns([3, 1])
            txt = c1.text_input("Recherche (compte, IBAN, client, appareil, IP)", key="acc_q")
            stt = c2.selectbox("Statut", [""] + ACCOUNT_STATUS, key="acc_st")
            rows = svc.list_accounts(text=txt or None, status=stt or None)
            table([{**r, "appareils": ", ".join(d["device_id"] for d in r.get("devices", [])),
                    "ip": ", ".join(i["ip"] for i in r.get("ips", []))} for r in rows],
                  ["account_id", "customer_id", "type", "status", "balance", "appareils", "ip"])
            st.caption(f"{len(rows)} compte(s) affiché(s)")
        elif act == "Créer":
            with st.form("acc_create", clear_on_submit=True):
                a, b = st.columns(2)
                cid = a.selectbox("Client propriétaire", [c["customer_id"] for c in svc.list_customers(limit=1000)])
                typ = b.selectbox("Type", ACCOUNT_TYPES)
                bal = a.number_input("Solde initial (MAD)", min_value=0.0, value=0.0)
                dev = b.text_input("Appareils (identifiants séparés par des virgules)")
                ips = a.text_input("Adresses IP (séparées par des virgules)")
                if st.form_submit_button("Créer le compte"):
                    attempt(svc.create_account, {"customer_id": cid, "type": typ, "balance": bal,
                                                 "devices": [x.strip() for x in dev.split(",") if x.strip()],
                                                 "ips": [x.strip() for x in ips.split(",") if x.strip()]})
        else:
            aid = st.selectbox("Compte", [a["account_id"] for a in svc.list_accounts(limit=1000)], key="acc_pick")
            cur = svc.get_account(aid) if aid else None
            if cur and act == "Modifier":
                with st.form("acc_update"):
                    a, b = st.columns(2)
                    typ = a.selectbox("Type", ACCOUNT_TYPES, index=ACCOUNT_TYPES.index(cur["type"]))
                    stt = b.selectbox("Statut", ACCOUNT_STATUS, index=ACCOUNT_STATUS.index(cur["status"]))
                    bal = a.number_input("Solde (MAD)", min_value=0.0, value=float(cur.get("balance", 0)))
                    dev = b.text_input("Appareils", ", ".join(d["device_id"] for d in cur.get("devices", [])))
                    ips = a.text_input("Adresses IP", ", ".join(i["ip"] for i in cur.get("ips", [])))
                    if st.form_submit_button("Enregistrer les modifications"):
                        attempt(svc.update_account, aid, {"type": typ, "status": stt, "balance": bal,
                                                          "devices": [x.strip() for x in dev.split(",") if x.strip()],
                                                          "ips": [x.strip() for x in ips.split(",") if x.strip()]})
            elif cur:
                n_tx = len(svc.list_transactions(account=aid, limit=100000))
                st.warning(f"Le compte {aid} a {n_tx} transaction(s).")
                casc = st.checkbox("Supprimer aussi ses transactions (cascade)", key="acc_casc")
                ok = st.checkbox("Je confirme la suppression", key="acc_ok")
                if st.button("Supprimer le compte", disabled=not ok):
                    attempt(svc.delete_account, aid, cascade=casc)

    # ---------------------------------------------------------------- transactions
    with t_tx:
        act = st.radio("Action", ["Lire", "Créer", "Modifier", "Supprimer"], horizontal=True, key="tx_act")
        if act == "Lire":
            c1, c2, c3 = st.columns(3)
            acc = c1.text_input("Compte (émetteur ou bénéficiaire)", key="tx_acc")
            stt = c2.selectbox("Statut", [""] + TX_STATUS, key="tx_st")
            band = c3.selectbox("Montant", ["tous", "9 000 – 10 000 (zone de fractionnement)", "≥ 10 000"], key="tx_band")
            lo, hi = {"tous": (None, None), "≥ 10 000": (10000, None)}.get(band, (9000, 10000))
            rows = svc.list_transactions(account=acc or None, status=stt or None, min_amount=lo, max_amount=hi, limit=300)
            table(rows, ["tx_id", "from_account", "to_account", "amount", "channel", "status", "timestamp"])
            st.caption(f"{len(rows)} transaction(s) affichée(s) (300 maximum)")
        elif act == "Créer":
            accs = [a["account_id"] for a in svc.list_accounts(limit=1000)]
            with st.form("tx_create", clear_on_submit=True):
                a, b = st.columns(2)
                src, dst = a.selectbox("Compte émetteur", accs), b.selectbox("Compte bénéficiaire", accs, index=min(1, len(accs) - 1))
                amt = a.number_input("Montant (MAD)", min_value=0.0, value=1000.0, step=100.0)
                ch, stt = b.selectbox("Canal", CHANNELS), a.selectbox("Statut", TX_STATUS)
                if st.form_submit_button("Créer la transaction"):
                    attempt(svc.create_transaction, {"from_account": src, "to_account": dst, "amount": amt, "channel": ch, "status": stt})
        else:
            tid = st.text_input("Identifiant de la transaction (ex. TX000001)", key="tx_pick").strip()
            cur = svc.get_transaction(tid) if tid else None
            if tid and not cur:
                st.info("Transaction introuvable.")
            if cur:
                st.json({**cur, "timestamp": str(cur["timestamp"])})
            if cur and act == "Modifier":
                with st.form("tx_update"):
                    a, b = st.columns(2)
                    amt = a.number_input("Montant (MAD)", min_value=0.01, value=float(cur["amount"]))
                    ch = b.selectbox("Canal", CHANNELS, index=CHANNELS.index(cur["channel"]))
                    stt = a.selectbox("Statut", TX_STATUS, index=TX_STATUS.index(cur["status"]))
                    if st.form_submit_button("Enregistrer les modifications"):
                        attempt(svc.update_transaction, tid, {"amount": amt, "channel": ch, "status": stt})
            elif cur:
                ok = st.checkbox("Je confirme la suppression", key="tx_ok")
                if st.button("Supprimer la transaction", disabled=not ok):
                    attempt(svc.delete_transaction, tid)

    # ---------------------------------------------------------------- alertes
    with t_alert:
        st.caption("Les alertes sont créées par l'analyse ; l'analyste les lit, les traite (statut) ou les supprime.")
        rows = svc.list_alerts()
        table([{**r, "règles": ", ".join(x["rule"] for x in r["reasons"])} for r in rows],
              ["account_id", "score", "level", "status", "règles"])
        if rows:
            aid = st.selectbox("Alerte du compte", [r["account_id"] for r in rows], key="al_pick")
            cur = next(r for r in rows if r["account_id"] == aid)
            c1, c2 = st.columns(2)
            new = c1.selectbox("Statut", ALERT_STATUS, index=ALERT_STATUS.index(cur["status"]), key="al_st")
            if c1.button("Enregistrer le statut"):
                attempt(svc.set_alert_status, aid, new)
            ok = c2.checkbox("Je confirme la suppression de l'alerte", key="al_ok")
            if c2.button("Supprimer l'alerte", disabled=not ok):
                attempt(svc.delete_alert, aid)


with tab4:
    perf, ev, alg = load_json("performance.json"), load_json("evaluation.json"), load_json("algorithms.json")
    st.subheader("Performance avant / après index")
    if perf:
        st.dataframe(pd.DataFrame([{"moteur": r["engine"], "cas": r["case"], "plan avant": r["before"]["plan"],
                                    "plan après": r["after"]["plan"],
                                    "avant (docs/hits)": r["before"].get("docs_examined", r["before"].get("db_hits")),
                                    "après (docs/hits)": r["after"].get("docs_examined", r["after"].get("db_hits"))} for r in perf]),
                     width="stretch", hide_index=True)
    else:
        st.info("Lancer scripts/08_performance.py")
    st.subheader("Évaluation (vérité terrain synthétique)")
    if ev:
        o = ev["overall"]
        c = st.columns(3); c[0].metric("Précision", o["precision"]); c[1].metric("Rappel", o["recall"]); c[2].metric("F1", o["f1"])
        st.write("Rappel par typologie :", {k: v["recall"] for k, v in ev["by_typology"].items()})
        st.write("P@k règles :", ev["rank_rule_score"], "| P@k PageRank :", ev["rank_pagerank"])
        st.write(f"Réseaux injectés retrouvés par Louvain : {ev['rings']['recovered']}/{ev['rings']['total']}")
    else:
        st.info("Lancer scripts/09_evaluate.py")
    if alg:
        st.subheader("PageRank — comptes les plus centraux")
        st.dataframe(pd.DataFrame(alg["pagerank_top"]), hide_index=True)
