#!/usr/bin/env bash
# tests/helpers/pg_test_credentials.sh — the canonical PostgreSQL TEST
# credential helper (the shell twin of pg_test_credentials.py).
#
# ONE helper for every PostgreSQL test lane in this repo.  The password
# is read from the ENVIRONMENT (PG_TEST_PASSWORD) and there is NO
# committed default: a scratch-database password used to be committed in
# the shell packs, which turned a local test credential into a tracked
# secret.  No credential VALUE changed — only the committed COPY of it
# is gone.
#
# THE CONTRACT (byte-identical to the Python helper):
#
#   * the env var name is PG_TEST_PASSWORD;
#   * `pg_test_password` prints the value on stdout;
#   * when the variable is unset/empty the ONE canonical message goes to
#     STDERR and the function returns 78 (EX_CONFIG — the house
#     config-refuse code, e.g. scripts/run_tests_scrubbed.sh).
#
# The message below MUST stay byte-identical to the Python helper's
# PG_TEST_PASSWORD_MISSING_MESSAGE (tests/helpers/pg_test_credentials.py)
# — the two are the same contract, one per language.
#
# USAGE:
#   . "$REPO_ROOT/tests/helpers/pg_test_credentials.sh"
#   PG_PASSWORD="$(pg_test_password)" || exit $?     # 78 when unset
#
# `set -u` safe: the `${VAR:-}` form never trips the unset-variable
# error, and this file only DEFINES things (it never runs a command at
# source time).

# The env var that carries the PostgreSQL test password.
PG_TEST_PASSWORD_ENV="PG_TEST_PASSWORD"

# THE error message — one string, at every site, shell AND python.
PG_TEST_PASSWORD_MISSING_MESSAGE="PG_TEST_PASSWORD is not set — required to run the PostgreSQL legs (export the password for PG_TEST_USER; the SQLite legs run without it)"

# pg_test_password — print the PG test password from the environment.
#
# Prints the value of $PG_TEST_PASSWORD on stdout (one line).  When the
# variable is unset or empty: the canonical message goes to stderr and
# the function returns 78 (EX_CONFIG).  There is NO fallback value.
pg_test_password() {
    local pw="${PG_TEST_PASSWORD:-}"
    if [ -z "$pw" ]; then
        printf '%s\n' "$PG_TEST_PASSWORD_MISSING_MESSAGE" >&2
        return 78
    fi
    printf '%s\n' "$pw"
}
