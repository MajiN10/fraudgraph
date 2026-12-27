# Guide pas à pas : lancer FraudGraph avec VS Code (Windows)

Chaque étape donne la commande, le résultat attendu et quoi faire si ça échoue.
Toutes les commandes se tapent dans le **terminal de VS Code** (menu Terminal > Nouveau terminal), en **PowerShell**.

---

## Étape 0 : Prérequis (une seule fois)

| Outil | Vérification | Si absent |
|---|---|---|
| Docker Desktop | `docker --version` | l'installer, le **lancer** et attendre « Engine running » (en bas à gauche) |
| Python 3.10 ou plus | `python --version` | python.org, cocher **Add Python to PATH** à l'installation |
| VS Code + extension **Python** (Microsoft) | onglet Extensions (Ctrl+Maj+X) | installer l'extension |

Extensions utiles (facultatives) : **Docker**, **MongoDB for VS Code**, **Neo4j** (pour voir les bases depuis VS Code).

---

## Étape 1 : Ouvrir le projet

1. Dézipper `FraudGraph_projet_v2.zip` (clic droit > Extraire tout), par exemple dans `C:\Users\Administrateur\Desktop\Taha\emsi\Modules\NoSql & BigData\Projet`.
2. VS Code : **Fichier > Ouvrir le dossier…** et choisir le dossier **`fraud`** (celui qui contient `README.md`, `run_all.py`, `docker-compose.yml`).
3. Ouvrir le terminal : **Ctrl + `** . Vérifie que le chemin affiché se termine par `\fraud`.

Test : `dir` doit lister `app`, `scripts`, `cypher`, `crud.py`, `requirements.txt`…

---

## Étape 2 : Lancer MongoDB et Neo4j (Docker)

```powershell
docker compose up -d
```
Résultat attendu : les conteneurs `fraud_mongo` et `fraud_neo4j` en « Started » (le premier lancement télécharge les images, quelques minutes).

Vérifier :
```powershell
docker ps
```
Les deux conteneurs doivent être « Up ». **Attendre environ 30 secondes** que Neo4j démarre, puis ouvrir http://localhost:7474 dans le navigateur : identifiant `neo4j`, mot de passe `fraudpass123`.

| Problème | Solution |
|---|---|
| `failed to connect to the docker API` | Docker Desktop n'est pas démarré : le lancer, attendre « Engine running » |
| `port is already allocated` (27017 ou 7687) | un autre MongoDB/Neo4j tourne : l'arrêter, ou `docker ps` puis `docker stop <nom>` |
| La page 7474 ne répond pas | attendre encore 30 s, puis `docker logs fraud_neo4j` |

---

## Étape 3 : Environnement Python

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```
Résultat attendu : `(.venv)` apparaît au début de la ligne, puis « Successfully installed … ».

| Problème | Solution |
|---|---|
| « l'exécution de scripts est désactivée sur ce système » | `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`, répondre `O`, puis réactiver |
| VS Code utilise le mauvais Python | Ctrl+Maj+P > **Python: Select Interpreter** > choisir celui de `.venv` |

Le fichier `.env` (connexion aux bases) est déjà fourni avec les bonnes valeurs ; ne pas le modifier.

---

## Étape 4 : Exécuter les scripts un par un

Garder le terminal avec `(.venv)` actif. **Fais une capture d'écran du terminal après chaque script** : elles serviront de captures de secours pour la soutenance.

### 4.1 Générer les données
```powershell
python scripts/01_generate_data.py
```
Attendu : création de `data\customers.json`, `accounts.json`, `transactions.json`. (Valeurs de référence : 186 clients, 251 comptes, 1 500 transactions.)

### 4.2 Charger MongoDB
```powershell
python scripts/02_load_mongodb.py
```
Attendu : 4 collections créées avec schémas et index. Relançable sans doublons.

### 4.3 Synchroniser vers Neo4j
```powershell
python scripts/03_sync_neo4j.py
```
Attendu en fin de sortie (valeurs de référence calculées à l'avance, à comparer avec les tiennes) :
`Customer 186, Account 251, Device 181, IPAddress 169, Address 180` soit **967 nœuds**, et `OWNS 251, LIVES_AT 186, USES_DEVICE 264, USED_IP 255, TRANSFER 1461` soit **2 417 relations**.
**Relance-le une deuxième fois** : les totaux doivent rester identiques (preuve du MERGE sans doublon).

### 4.4 Détecter et créer les alertes
```powershell
python scripts/04_detect_and_alert.py
```
Attendu : environ **82 alertes** (1 critique, 38 élevé, 43 moyen).

### 4.5 Requêtes MongoDB
```powershell
python scripts/05_mongo_queries.py
```
Attendu : les 8 requêtes (+1 bonus) avec leurs résultats.

### 4.6 Requêtes Cypher
```powershell
python scripts/06_cypher_queries.py
```
Attendu : les 10 requêtes Cypher avec leurs résultats.

### 4.7 Algorithmes de graphes
```powershell
python scripts/07_graph_algorithms.py
```
Attendu : classement PageRank et communautés de Louvain ; fichier `results\algorithms.json`.

### 4.8 Performance avant / après index
```powershell
python scripts/08_performance.py
```
Attendu : pour chaque cas, plan avant (`COLLSCAN` côté MongoDB) et après (`IXSCAN`), avec documents examinés et temps ; fichier `results\performance.json`. **Garde ces chiffres** : ils iront dans le tableau de performance de la présentation.

### 4.9 Évaluation
```powershell
python scripts/09_evaluate.py
```
Valeurs de référence : précision ≈ 0,95, rappel ≈ 0,91, F1 ≈ 0,93 (78 vrais positifs, 4 faux positifs, 8 manqués).

### Raccourci
`python run_all.py` enchaîne les scripts 01 à 09.

### Si une requête Cypher ou un script plante
Copie **tout le message d'erreur** (les dernières lignes du terminal) et envoie-le moi. Les requêtes Cypher et les mesures de performance n'ont pas pu être testées sur de vraies bases de mon côté : une correction éventuelle sera rapide.

| Problème | Solution |
|---|---|
| `ServerSelectionTimeoutError` | MongoDB n'est pas lancé : `docker ps` |
| `ServiceUnavailable` / `Unable to retrieve routing information` | Neo4j pas encore prêt (attendre) ou arrêté |
| `AuthError` | le mot de passe Neo4j doit être `fraudpass123` (voir `.env`) ; si tu l'as déjà changé dans le navigateur, remets-le ou fais `docker compose down -v` puis `docker compose up -d` |

---

## Étape 5 : Lancer l'application (tableau de bord + CRUD)

```powershell
streamlit run app/dashboard.py
```
Le navigateur s'ouvre sur http://localhost:8501 (sinon ouvrir l'adresse à la main). Le panneau de gauche doit afficher **MongoDB : connecté** et **Neo4j : connecté**.

Onglets :
1. **Vue d'ensemble** : compteurs, montants par canal, répartition des montants (la tranche 9 000–10 000 est anormale).
2. **Alertes classées** : liste par score, explication règle par règle.
3. **Graphe d'un compte** : saisir un compte d'alerte (ex. `ACC00173`), cliquer « Afficher le graphe ».
4. **Gestion des données (CRUD)** : clients, comptes, transactions, alertes.
5. **Mesures et évaluation**.

### Test du CRUD (à faire une fois avant la soutenance)
Dans l'onglet **Gestion des données (CRUD)** :

1. **Clients > Créer** : prénom, nom, CIN `TT000001`, ville, segment. Message vert : « graphe Neo4j : synchronisé ».
2. **Comptes > Créer** : choisir ce client, type courant, appareil `DEV-DEMO`, IP `10.10.10.10`. Faire un deuxième compte avec le même appareil.
3. **Transactions > Créer** : un virement de 9 500 MAD entre les deux comptes.
4. **Lire** : retrouver le client (recherche), le compte (recherche `DEV-DEMO`), la transaction (filtre « 9 000 – 10 000 »).
5. **Modifier** : changer la ville du client, bloquer un compte, changer le montant du virement.
6. **Panneau de gauche > Relancer l'analyse de fraude**, puis onglet **Alertes** : voir si les comptes démo apparaissent.
7. **Supprimer** : tenter de supprimer le client (refus attendu tant qu'il a des comptes), puis cocher « cascade » et confirmer. Le graphe et les compteurs reviennent à l'état de départ.

Vérification côté graphe, dans Neo4j Browser (http://localhost:7474) :
```cypher
MATCH (a:Account {account_id: 'ACC00252'})-[r]-(x) RETURN a, r, x
```
(remplacer par le numéro du compte créé).

---

## Étape 6 : Captures de secours à préparer

- Terminal après chaque script (4.1 à 4.9), avec les totaux de 4.3 et la 2e exécution.
- Neo4j Browser : `MATCH (n) RETURN n LIMIT 150` et un cycle (Q1 de `cypher\queries.cypher`).
- Dashboard : chacun des 5 onglets, plus le CRUD avec le message « synchronisé ».
- `results\performance.json` (avant / après index).

Range-les dans un dossier `captures_secours`.

---

## Étape 7 : Arrêter et reprendre

```powershell
docker compose stop        # arrêter en gardant les données
docker compose start       # reprendre plus tard (pas besoin de relancer les scripts)
docker compose down -v     # tout effacer (puis refaire les étapes 2 et 4)
```
Pour quitter l'environnement Python : `deactivate`. Pour fermer Streamlit : Ctrl + C dans le terminal.

---

## Résumé de dépannage

| Symptôme | Cause probable | Action |
|---|---|---|
| `docker` introuvable ou erreur d'API | Docker Desktop fermé | le lancer |
| Erreur de connexion MongoDB ou Neo4j | conteneurs arrêtés ou Neo4j pas prêt | `docker ps`, attendre 30 s |
| `ModuleNotFoundError` | environnement non activé | `.venv\Scripts\activate` puis `pip install -r requirements.txt` |
| Graphe vide dans le dashboard | script 03 non exécuté | `python scripts/03_sync_neo4j.py` |
| Chiffres différents des valeurs de référence | normal pour les temps ; anormal pour les décomptes | m'envoyer la sortie des scripts 03 et 04 |
