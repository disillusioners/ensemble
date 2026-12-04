#!/bin/bash
# Helper script to run E2E migration tests against a PostgreSQL instance.
#
# By default this script uses docker compose to spin up a throwaway
# PostgreSQL 16 instance via docker-compose.test.yml, runs the E2E
# migration tests, and tears the container down at the end.
#
# If a local PostgreSQL is already running (with database "ensemble_test"
# and a user that can CREATE/DROP tables), set SKIP_DOCKER=1 to skip
# the docker step and run the tests against the existing instance.
#
# Usage:
#   ./scripts/test-migration.sh                    # docker compose (default)
#   SKIP_DOCKER=1 ./scripts/test-migration.sh      # use existing local PG
#   POSTGRES_USER=me ./scripts/test-migration.sh   # override user (default: $USER)

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$REPO_ROOT"

POSTGRES_USER=${POSTGRES_USER:-${USER:-ensemble}}
POSTGRES_PASSWORD=${POSTGRES_PASSWORD:-test_password}
POSTGRES_DB=${POSTGRES_DB:-ensemble_test}
POSTGRES_HOST=${POSTGRES_HOST:-localhost}
POSTGRES_PORT=${POSTGRES_PORT:-5432}

if [ "${SKIP_DOCKER:-0}" != "1" ]; then
  echo "[test-migration] Starting PostgreSQL via docker compose..."
  # The compose stack provisions the container with $PG_TEST_PASSWORD (the
  # canonical, repo-wide credential contract) — so the container's password
  # and the client's password MUST be the SAME value, otherwise the two
  # sides diverge.  ONE value is resolved here and handed to both sides: an
  # explicitly exported PG_TEST_PASSWORD wins, otherwise this script's own
  # throwaway value is used (the docker path always used it).
  POSTGRES_PASSWORD=test_password
  export PG_TEST_PASSWORD="${PG_TEST_PASSWORD:-${POSTGRES_PASSWORD:-test_password}}"
  POSTGRES_PASSWORD="$PG_TEST_PASSWORD"
  docker compose -f docker-compose.test.yml up -d --wait
  trap 'docker compose -f docker-compose.test.yml down -v' EXIT
  # When docker compose provisions the DB, the password is the exported
  # PG_TEST_PASSWORD above — the client below uses the SAME value.
else
  # No container to provision here: the existing instance has its own
  # password.  Export it under the canonical name so the client-side
  # POSTGRES_PASSWORD and the canonical PG_TEST_PASSWORD carry the SAME
  # value here too.
  export PG_TEST_PASSWORD="${PG_TEST_PASSWORD:-${POSTGRES_PASSWORD:-test_password}}"
  POSTGRES_PASSWORD="$PG_TEST_PASSWORD"
fi

export POSTGRES_HOST
export POSTGRES_PORT
export POSTGRES_DB
export POSTGRES_USER
export POSTGRES_PASSWORD

echo "[test-migration] Running E2E migration tests..."
python -m pytest tests/e2e/test_migration_e2e.py -v --tb=short

echo "[test-migration] Done."
