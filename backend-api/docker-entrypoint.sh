#!/bin/sh
set -eu

PORT="${API_PORT:-8000}"

echo "PulsePoint database startup initialization"
python - <<'PY'
from app.main import app
print("PulsePoint database tables initialized")
PY

echo "Starting backend-api on port ${PORT} with uvicorn workers=1"
exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT}" --workers 1
