#!/bin/sh
set -e

# Run Alembic migrations against PostgreSQL before starting the API.
cd /app
alembic upgrade head

cd /app/backend
exec python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
