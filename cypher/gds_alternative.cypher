// Variante facultative avec Neo4j Graph Data Science (plugin « graph-data-science » à installer).
// Même résultat conceptuel que scripts/07_graph_algorithms.py (NetworkX), exécuté dans la base.
CALL gds.graph.project('transferts', 'Account', {TRANSFER: {properties: 'amount'}});
CALL gds.pageRank.stream('transferts', {relationshipWeightProperty: 'amount', dampingFactor: 0.85})
YIELD nodeId, score RETURN gds.util.asNode(nodeId).account_id AS compte, score ORDER BY score DESC LIMIT 10;
CALL gds.graph.project('transferts_nu', 'Account', {TRANSFER: {orientation: 'UNDIRECTED', properties: 'amount'}});
CALL gds.louvain.stream('transferts_nu', {relationshipWeightProperty: 'amount'})
YIELD nodeId, communityId
RETURN communityId, count(*) AS taille, collect(gds.util.asNode(nodeId).account_id)[..8] AS exemples
ORDER BY taille DESC LIMIT 10;
CALL gds.graph.drop('transferts'); CALL gds.graph.drop('transferts_nu');
