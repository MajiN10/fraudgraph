// Contraintes d'unicité (créent aussi un index) et index complémentaires — rejouable (IF NOT EXISTS)
CREATE CONSTRAINT customer_id_unique IF NOT EXISTS FOR (c:Customer)  REQUIRE c.customer_id IS UNIQUE;
CREATE CONSTRAINT account_id_unique  IF NOT EXISTS FOR (a:Account)   REQUIRE a.account_id  IS UNIQUE;
CREATE CONSTRAINT account_iban_unique IF NOT EXISTS FOR (a:Account)  REQUIRE a.iban        IS UNIQUE;
CREATE CONSTRAINT device_id_unique   IF NOT EXISTS FOR (d:Device)    REQUIRE d.device_id   IS UNIQUE;
CREATE CONSTRAINT ip_unique          IF NOT EXISTS FOR (i:IPAddress) REQUIRE i.ip          IS UNIQUE;
CREATE CONSTRAINT address_id_unique  IF NOT EXISTS FOR (a:Address)   REQUIRE a.address_id  IS UNIQUE;
CREATE INDEX customer_cin IF NOT EXISTS FOR (c:Customer) ON (c.cin);
