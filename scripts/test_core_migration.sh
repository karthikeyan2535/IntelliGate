#!/usr/bin/env bash
# Throwaway PostgreSQL migration round-trip for Linux/WSL; requires root.
set -euo pipefail
if [ "$(id -u)" -ne 0 ]; then
  echo 'Run as root on a disposable Linux test environment' >&2
  exit 1
fi
apt-get update -qq
DEBIAN_FRONTEND=noninteractive apt-get install -y -qq postgresql python3-venv >/dev/null
python3 -m venv /tmp/intelligate-migration-venv
/tmp/intelligate-migration-venv/bin/pip -q install sqlalchemy==2.0.36 alembic==1.14.0 asyncpg==0.30.0 pydantic-settings==2.6.1
service postgresql start >/dev/null
runuser -u postgres -- createdb intelligate_private_test
cd "$(dirname "$0")/../backend"
db_url='postgresql+asyncpg://postgres@/intelligate_private_test?host=/var/run/postgresql'
runuser -u postgres -- env "DATABASE_URL=$db_url" /tmp/intelligate-migration-venv/bin/alembic -c alembic-core.ini upgrade head
runuser -u postgres -- psql -d intelligate_private_test -Atc "select version_num from alembic_version" | grep -Fx '001_core'
runuser -u postgres -- psql -d intelligate_private_test -Atc "select count(*) from information_schema.tables where table_schema='public' and table_name like 'coding_%'" | grep -Fx '5'
runuser -u postgres -- env "DATABASE_URL=$db_url" /tmp/intelligate-migration-venv/bin/alembic -c alembic-core.ini downgrade base
runuser -u postgres -- env "DATABASE_URL=$db_url" /tmp/intelligate-migration-venv/bin/alembic -c alembic-core.ini upgrade head
echo 'PASS: PostgreSQL core migration upgrade, downgrade, upgrade'
