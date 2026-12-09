#!/bin/bash
# SEC-23: la aplicación usa un rol sin privilegios de superusuario.
# CREATEDB solo se otorga en desarrollo/CI (para crear la base de pruebas).
set -euo pipefail
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname postgres <<-SQL
  CREATE ROLE ${APP_DB_USER} LOGIN PASSWORD '${APP_DB_PASSWORD}' NOSUPERUSER NOCREATEROLE ${APP_DB_EXTRA:-};
  CREATE DATABASE ${APP_DB_NAME} OWNER ${APP_DB_USER};
SQL
