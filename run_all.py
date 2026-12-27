"""Enchaîne tout le pipeline : python run_all.py   (bases MongoDB et Neo4j démarrées)"""
import subprocess
import sys
from pathlib import Path

STEPS = ["01_generate_data", "02_load_mongodb", "03_sync_neo4j", "04_detect_and_alert", "05_mongo_queries",
         "06_cypher_queries", "07_graph_algorithms", "08_performance", "09_evaluate"]

for step in STEPS:
    print(f"\n{'=' * 70}\n>>> {step}\n{'=' * 70}")
    code = subprocess.call([sys.executable, str(Path(__file__).parent / "scripts" / f"{step}.py")])
    if code:
        sys.exit(f"Échec à l'étape {step} (code {code})")
print("\nPipeline terminé. Tableau de bord : streamlit run app/dashboard.py")
