"""Petits utilitaires Neo4j : connexion, lecture du fichier .cypher, exécution."""
import re

from neo4j import GraphDatabase

from config import NEO4J_PASSWORD, NEO4J_URI, NEO4J_USER, ROOT


def driver():
    d = GraphDatabase.driver(NEO4J_URI, auth=(NEO4J_USER, NEO4J_PASSWORD),
                              notifications_min_severity="OFF")   # masque les avertissements de dépréciation
    d.verify_connectivity()
    return d


def load_queries(path=None):
    """Retourne {'Q1': {'title':..., 'doc':..., 'cypher':...}, ...} depuis queries.cypher."""
    text = (path or ROOT / "cypher" / "queries.cypher").read_text(encoding="utf-8")
    out = {}
    for block in re.split(r"(?m)^// @(?=Q\d+)", text)[1:]:
        head, _, rest = block.partition("\n")
        qid, _, title = head.partition(" ")
        doc, cypher = [], []
        for line in rest.splitlines():
            (doc if line.startswith("//") and not cypher else cypher).append(line)
        out[qid] = {"title": title.strip(), "doc": "\n".join(l[3:] for l in doc).strip(),
                    "cypher": "\n".join(cypher).strip().rstrip(";")}
    return out


def run_query(session, cypher, **params):
    return [r.data() for r in session.run(cypher, **params)]
