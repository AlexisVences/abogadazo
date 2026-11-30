#!/bin/sh
# Run database migrations before the new version starts taking traffic.
# Cloud Run: the deploy workflow runs it as a job (sh scripts/predeploy.sh) with the production DATABASE_URL secret.
# Neon: use the DIRECT (non-pooled) connection string here; see docs/deployment.md.
# The first migration runs CREATE EXTENSION (vector, pg_trgm, unaccent); the role must be allowed to (Neon's default
# owner role is). Migrations are idempotent: running this twice is harmless.
set -eu
cd "$(dirname "$0")/.."
: "${DATABASE_URL:?DATABASE_URL is not set}"
exec alembic upgrade head
