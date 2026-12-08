-- FoodBridge Phase 2 one-time MySQL setup.
--
-- Run this as a MySQL administrator (root) in MySQL Workbench or the mysql
-- client. Replace <GENERATED_APP_PASSWORD> with the password from the local
-- .env file. Never commit the filled-in version of this file.
--
-- The application uses foodbridge_app, not root. The grant set is limited to
-- schema work and normal CRUD; it is not a MySQL administrator account.

CREATE DATABASE IF NOT EXISTS foodbridge
  CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;

CREATE DATABASE IF NOT EXISTS foodbridge_test
  CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;

CREATE USER IF NOT EXISTS 'foodbridge_app'@'localhost'
  IDENTIFIED BY '<GENERATED_APP_PASSWORD>';
ALTER USER 'foodbridge_app'@'localhost'
  IDENTIFIED BY '<GENERATED_APP_PASSWORD>';

CREATE USER IF NOT EXISTS 'foodbridge_app'@'127.0.0.1'
  IDENTIFIED BY '<GENERATED_APP_PASSWORD>';
ALTER USER 'foodbridge_app'@'127.0.0.1'
  IDENTIFIED BY '<GENERATED_APP_PASSWORD>';

GRANT SELECT, INSERT, UPDATE, DELETE, CREATE, ALTER, INDEX, DROP, REFERENCES
  ON foodbridge.* TO 'foodbridge_app'@'localhost';
GRANT SELECT, INSERT, UPDATE, DELETE, CREATE, ALTER, INDEX, DROP, REFERENCES
  ON foodbridge.* TO 'foodbridge_app'@'127.0.0.1';

GRANT SELECT, INSERT, UPDATE, DELETE, CREATE, ALTER, INDEX, DROP, REFERENCES
  ON foodbridge_test.* TO 'foodbridge_app'@'localhost';
GRANT SELECT, INSERT, UPDATE, DELETE, CREATE, ALTER, INDEX, DROP, REFERENCES
  ON foodbridge_test.* TO 'foodbridge_app'@'127.0.0.1';

FLUSH PRIVILEGES;
