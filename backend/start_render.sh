#!/bin/sh
set -eu
alembic -c alembic-core.ini upgrade head
exec uvicorn app.private_main:create_private_app --factory --host 0.0.0.0 --port "${PORT:-10000}" --workers 1 --no-access-log --no-proxy-headers
