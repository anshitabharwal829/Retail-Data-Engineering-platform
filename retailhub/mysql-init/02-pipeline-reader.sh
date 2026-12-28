#!/bin/bash
# The data pipeline's database user: it can read the shop's tables and nothing else.
# Runs by itself when MySQL first creates its data volume. On an existing volume, run it once:
#   docker compose exec mysql bash /docker-entrypoint-initdb.d/02-pipeline-reader.sh
# Running it again sets the password from .env again (to change it) and changes nothing else.
set -euo pipefail
user="${PIPELINE_DB_USER:-pipeline_reader}"
if [ -z "${PIPELINE_DB_PASSWORD:-}" ]; then
  echo "PIPELINE_DB_PASSWORD is not set: skipping the pipeline's read-only user" >&2
  exit 0
fi
MYSQL_PWD="$MYSQL_ROOT_PASSWORD" mysql -uroot <<SQL
CREATE USER IF NOT EXISTS '${user}'@'%' IDENTIFIED BY '${PIPELINE_DB_PASSWORD}';
ALTER USER '${user}'@'%' IDENTIFIED BY '${PIPELINE_DB_PASSWORD}';
GRANT SELECT ON \`${MYSQL_DATABASE}\`.* TO '${user}'@'%';
FLUSH PRIVILEGES;
SQL
echo "Read-only user '${user}' can SELECT on ${MYSQL_DATABASE}.*"
