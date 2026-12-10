#!/usr/bin/env sh
set -eu

if [ -z "${RENDER_DATABASE_URL:-}" ]; then
  echo "RENDER_DATABASE_URL is required (external Render Postgres connection string)" >&2
  exit 1
fi

if ! command -v pg_dump >/dev/null 2>&1; then
  echo "pg_dump is required" >&2
  exit 1
fi

mkdir -p backups
timestamp="$(date -u +%Y%m%dT%H%M%SZ)"
output="backups/pulsepoint-${timestamp}.dump"
pg_dump --format=custom --no-owner --dbname="${RENDER_DATABASE_URL}" --file="${output}"
echo "Database dump written to ${output}"
