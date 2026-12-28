# Démo de Taha, version 2 : code, exemple, résultats (≈ 7 min)

Trois parties : **A. le code essentiel** (≈ 2 min 30), **B. un exemple simple en direct** (≈ 3 min), **C. les résultats** (≈ 1 min 30).
Règle d'or : un fichier reste à l'écran 30 secondes au maximum, et chaque passage de code est suivi de son effet dans l'application.

## Avant de commencer (hors caméra)

1. Docker Desktop lancé, `docker compose start`, Streamlit lancé, panneau de gauche : **MongoDB et Neo4j connectés**.
2. Compteurs de départ : 1 500 transactions, 251 comptes, 186 clients, 82 alertes. (Sinon : remise à zéro du script précédent.)
3. **Crée à l'avance (hors caméra) les 3 clients Demo** : Demo Un (CIN DM000001, Fès), Demo Deux (DM000002, Fès), Demo Trois (DM000003, Oujda). Leurs identifiants seront C0187, C0188, C0189. Les comptes, eux, seront créés en direct. Pense à ce que le compteur « Clients » affiche alors 189.
4. VS Code : police agrandie (Ctrl + « + » trois fois), 6 onglets ouverts dans cet ordre, chacun **déjà positionné sur le bon passage** :
   `mongo_schemas.py` (ligne 9) · `scripts/03_sync_neo4j.py` (ligne 55) · `cypher/queries.cypher` (ligne 10) · `scoring.py` (ligne 40) · `crud.py` (ligne 191) · terminal.
5. Navigateur : onglet Streamlit (`localhost:8501`) et onglet Neo4j Browser (`localhost:7474`) ouverts.
6. Dans un fichier texte à part, les commandes prêtes à copier : voir la fin de ce document.

---

## A. Le code essentiel (≈ 2 min 30)

**A1 · `mongo_schemas.py`, ligne 9 environ : le schéma des clients (25 s)**
« Voici le modèle MongoDB. Chaque collection a un schéma `$jsonSchema` qui refuse les documents invalides, et des index uniques, par exemple sur le CIN. La flexibilité de MongoDB sert ici : un client peut avoir des attributs variables, mais les champs essentiels sont contrôlés. »

**A2 · `scripts/03_sync_neo4j.py`, ligne 55 environ : un `MERGE` (25 s)**
« Voici la synchronisation vers Neo4j. Chaque nœud est créé avec `MERGE` : s'il existe déjà, il est retrouvé, sinon il est créé. On peut donc relancer ce script sans créer de doublons. MongoDB reste la source de vérité, Neo4j est reconstruisible. »

**A3 · `cypher/queries.cypher`, ligne 10 : la requête Q1, les cycles (35 s)**
« Voici la détection d'un cycle de virements : un chemin de trois à cinq virements qui revient à son point de départ. Chaque virement est au moins égal à 85 % du précédent, et la boucle se fait en moins de sept jours. Cette requête serait lourde en SQL, avec des auto-jointures récursives ; ici c'est un seul motif de graphe. »

**A4 · `scoring.py`, ligne 40 : le score expliqué (30 s)**
« Les résultats de ces requêtes alimentent un score à règles. Par exemple : si un appareil est partagé avec au moins deux autres clients, 20 points ; une IP partagée, 10 points. Chaque règle écrit sa raison, donc l'analyste voit pourquoi le compte est signalé. Les niveaux : critique à partir de 60, élevé à partir de 35, moyen à partir de 20. »

**A5 · `crud.py`, ligne 191 : la création d'un compte (35 s)**
« Enfin le CRUD. Pour créer un compte, on vérifie les données, on écrit d'abord dans MongoDB, puis on met à jour le graphe Neo4j avec les mêmes `MERGE` (ligne 51, la fonction `_graph`). L'application indique ensuite si le graphe est synchronisé. Voyons cela en direct. »

---

## B. Un exemple simple en direct (≈ 3 min)

*Scénario : trois clients différents utilisent le même appareil et la même adresse IP.*

1. **(20 s) Vue d'ensemble** : « Point de départ : 1 500 transactions, 251 comptes, 186 clients ; les alertes sont à 82. »
   *Onglet Vue d'ensemble, montrer les compteurs.* (Les clients sont à 189 si tu as créé les 3 clients Demo avant.)
2. **(60 s) Création de 3 comptes** : *CRUD > Comptes > Créer*, trois fois, en changeant « Client propriétaire » : **C0187**, puis **C0188**, puis **C0189**. Type courant, solde 20000, appareil `DEV-DEMO`, IP `10.10.10.10`.
   « Je crée trois comptes pour trois clients différents, avec le même appareil et la même IP. L'application indique à chaque fois que le graphe est synchronisé. »
3. **(15 s) Recherche** : *CRUD > Comptes > Lire*, taper `DEV-DEMO` : les 3 comptes apparaissent.
4. **(25 s) Relancer l'analyse** : bouton du panneau de gauche. « Neo4j recalcule les caractéristiques et le score est mis à jour. » Le message doit indiquer 254 comptes analysés et 85 alertes.
5. **(40 s) Résultat** : *Alertes classées*, descendre jusqu'à ACC00252 (35, niveau élevé), le choisir dans « Expliquer l'alerte du compte ».
   « 35 sur 100, niveau élevé : appareil partagé avec deux autres clients, vingt points ; IP partagée, dix points ; compte récent, cinq points. Chaque point est justifié. »
6. **(20 s) Nettoyage** : *CRUD > Clients > Supprimer*, client Demo Un, **sans** cascade : l'application refuse. « Elle protège la cohérence : le client a un compte. » Puis avec cascade et confirmation : « Le client et son compte sont supprimés, le graphe est synchronisé. » (Les autres clients Demo peuvent être supprimés hors caméra.)

---

## C. Les résultats (≈ 1 min 30)

1. **(40 s) Terminal** : `python scripts/09_evaluate.py`
   « Voici l'évaluation sur les fraudes injectées. Précision 95 %, rappel 91 %, F1 93 %. Par typologie : les identifiants partagés et le fractionnement à 100 %, les cycles à 72 %, les mules à 85 %. Louvain retrouve les 15 réseaux injectés. »
   Vérifier à l'écran : **82 alertes, précision 0.951**. Si ce n'est pas le cas, les comptes démo n'ont pas été nettoyés ou l'analyse n'a pas été relancée.
2. **(30 s) Neo4j Browser** : `MATCH p=(a:Account)-[:TRANSFER]->(b:Account) RETURN p LIMIT 60`
   « Côté graphe, on voit les réseaux de virements : des comptes très connectés au centre de petits groupes. »
3. **(20 s) Limites, une phrase** : « Ces chiffres sont optimistes : les données sont synthétiques et les fraudes ont été injectées par nous. Un fraudeur qui connaît les seuils peut contourner les règles, et il n'y a pas de transaction commune entre les deux bases. Merci. »

---

## Commandes à copier (fichier texte à part)

```
docker compose start
.venv\Scripts\activate
streamlit run app/dashboard.py
python scripts/03_sync_neo4j.py
python scripts/09_evaluate.py
```
```cypher
MATCH p=(a:Account)-[:TRANSFER]->(b:Account) RETURN p LIMIT 60
```

## Si quelque chose plante

- **Neo4j « indisponible »** dans le panneau de gauche : redémarrer Streamlit (Ctrl + C, puis `streamlit run app/dashboard.py`).
- **Un message d'erreur en direct** : dire « je passe à la capture de secours » et ouvrir le dossier `screenshots`. Les captures 04, 05, 06, 07, 08 et 09 couvrent la partie B et C.
- **Une saisie rejetée** : lire le message à voix haute, puis corriger, c'est le comportement normal de la validation.

## Minutage et partage de la parole

Cette démo dure environ 7 minutes. Pour rester dans les 15 minutes, Aymane doit tenir **8 minutes** pour les diapositives 1 à 10 (au lieu de 9 environ prévues). Si la répétition dépasse, coupe A1 (le schéma MongoDB) et A2 (le `MERGE`) à 15 secondes chacun.
