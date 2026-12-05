#!/bin/bash
# Env-scrub wrapper for running ensemble-src test suites.
#
# Required pattern (per the 2 prior live-probe incidents — most recently
# 2026-09-26): POSTGRES_* / POSTGRES_URL / DATABASE_URL_POSTGRES must
# NEVER reach a test invocation. Bare ``source`` under /bin/sh silently
# no-ops the unset; this wrapper is a standalone bash process and
# echo-verifies ZERO survivors before any subprocess is spawned.
#
# Usage:  ./scripts/run_tests_scrubbed.sh <pytest-args...>
#
# Examples:
#   ./scripts/run_tests_scrubbed.sh <test-file-or-args>
#   ./scripts/run_tests_scrubbed.sh <test-file-or-args> -k <expr>
#
# Hard-coded here (NOT opt-in via env): we always scrub, never carry
# ambient POSTGRES_* through. The bash unset is built-in; the verify
# gate fails LOUD if any unset didn't take.

set -euo pipefail

# The repo root, resolved from THIS SCRIPT's own location (never from the
# cwd): the canonical PG test-credential helper lives at
# tests/helpers/pg_test_credentials.sh relative to it, and the pre-flight
# below resolves the named test paths against it — the runner cd's to the
# repo root before it exec's pytest, so pytest's relative paths resolve
# against the same root.
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"

# 0. ENSEMBLE_SELF_ENV entry gate (house-safety blind spot, 2026-10-21
#    + 2026-11-11 gap). Daemon child shells on this host inherit an ambient
#    ENSEMBLE_SELF_ENV=live value; letting it reach a test invocation makes
#    downstream session fences (e.g. tests/test_prompt_cache_invalidation.py)
#    abort mid-run via pytest.exit, while the summary still prints and looks
#    complete (~30% of collected tests never run). Fail CLOSED here — refuse,
#    never silently scrub — so the condition surfaces before any pytest child
#    is spawned and before any unset family runs. The sanctioned explicit
#    prefix is ENSEMBLE_SELF_ENV=dev; unset / dev / demo / sandbox pass
#    through unchanged. Anything else (live / prod / garbage / wrong case)
#    is refused with exit 78 (EX_CONFIG), mirroring the leak-gate convention
#    at the bottom of this script.
case "${ENSEMBLE_SELF_ENV:-}" in
    ""|dev|demo|sandbox)
        ;;
    *)
    echo "ENV-SCRUB FAILURE: ambient ENSEMBLE_SELF_ENV='${ENSEMBLE_SELF_ENV}'" >&2
    echo "unset ENSEMBLE_SELF_ENV or run with ENSEMBLE_SELF_ENV=dev" >&2
    exit 78  # EX_CONFIG — mirrors lib.sh exit-78 convention
    ;;
esac

# 1. Scrub every variant the project warns about, plus the bare libpq
#    connection variables. Unset is a no-op when the var is absent, so
#    this is safe to run unconditionally.
unset POSTGRES_HOST
unset POSTGRES_DB
unset POSTGRES_USER
unset POSTGRES_PASSWORD
unset POSTGRES_PORT
unset POSTGRES_URL
unset DATABASE_URL_POSTGRES
# Bare libpq connection-selection/auth vars (W2, 2026-09-28):
# ENUMERATED, deliberately NOT a `^PG` wildcard — PGDATA / PG_CONFIG-
# style vars used by tooling must not false-positive-kill the wrapper,
# while the names below are exactly the ones libpq consults when it
# builds a DEFAULT connection (the live-probe hazard: a DSN-less
# libpq/asyncpg connect silently targets whatever these say). No repo
# test legitimately consumes ambient values — the PG test harness reads
# PG_TEST_* only (tests/helpers/checkpoint_prune_pg.py:22-27).
unset PGHOST PGPORT PGDATABASE PGUSER PGPASSWORD PGPASSFILE
unset PGSSLMODE PGSERVICE PGSERVICEFILE
# Plane workspace hygiene (2026-11, dev-lane): an unset-or-'nea' Plane
# workspace selection resolves to the PROD Plane workspace, so a test
# child armed with ambient sync config can mirror E2E projects into
# PROD. Scrub exactly the two vars the REST sync path REQUIRES for
# availability (PLANE_MCP_WORKSPACE_SLUG + PLANE_BASE_URL) — unsetting
# them structurally disables sync in test children. Plane credentials
# are deliberately NOT scrubbed: the same user-scoped key legitimately
# serves prod and e2e workspaces, so key handling is not the mechanism.
# Sync on/off flags are left alone too — workspace selection is the
# whole invariant. The leak gate below checks exactly these two names.
unset PLANE_MCP_WORKSPACE_SLUG PLANE_BASE_URL
# Bare PORT hygiene (H4, tidier round 3, 2026-11-11). Several SHELL packs
# source scripts/upgrade/launcher.sh (tests/test_release_journal.sh:1641,
# tests/test_launcher.sh:513 do `( . "$REPO_ROOT/launcher.sh"; INSTALL_DIR=…
# _journal_sweep )`). launcher.sh reads ${PORT:-} for its livez/port probes,
# so an AMBIENT PORT inherited from a daemon shell points those read-only
# probes at the LIVE daemon — the pack then passes (or fails) for the wrong
# reason. Unset it here so EVERY pack that runs through this wrapper gets the
# hygiene at once (the class, not the instances). Children that need a port
# must set their OWN fixture-scoped value.
unset PORT

# 2. Echo-verify ZERO survivors — FAMILY-WIDE, not enumerated (W2,
#    2026-09-28). The old loop re-listed the 7 known names, so any NEW
#    POSTGRES_* spelling (e.g. POSTGRES_FOO) leaked through the gate
#    silently. Now: ANY POSTGRES_* name still in the environment fails,
#    plus legacy DATABASE_URL_POSTGRES (not covered by the POSTGRES_
#    prefix) and the enumerated libpq set above.
#
#    Walk NAMES only (via `compgen -v`, a pure bash builtin — no GNU/
#    BSD divergence, immune to multi-line env values where continuation
#    lines previously parsed as fabricated NAME= records). `compgen -v`
#    also lists readonly/bashed internals (BASH_VERSINFO etc.), so the
#    test below filters to ONLY the target families. Names are echoed,
#    never values — a leaked var may hold credentials.
#
#    `set -u` safety: `${!v+x}` is the "exists-or-not" form; under
#    `set -u` the indirect expansion is safe because `+` does not
#    error on an unset parameter (per bash(1) §Parameter Expansion).
LEAKED=""
while IFS= read -r v; do
    case "$v" in
        POSTGRES_*)                                              LEAKED+="$v"$'\n' ;;
        DATABASE_URL_POSTGRES)                                   LEAKED+="$v"$'\n' ;;
        PGHOST|PGPORT|PGDATABASE|PGUSER|PGPASSWORD|PGPASSFILE)   LEAKED+="$v"$'\n' ;;
        PGSSLMODE|PGSERVICE|PGSERVICEFILE)                       LEAKED+="$v"$'\n' ;;
        PLANE_MCP_WORKSPACE_SLUG|PLANE_BASE_URL)                 LEAKED+="$v"$'\n' ;;
        PORT)                                                    LEAKED+="$v"$'\n' ;;
    esac
done < <(compgen -v)
# Drop any candidate that became unset between compgen -v enumeration
# and this check (defensive — nothing else in this script unsets these,
# but the brief mandates the guard).
drop=""
while IFS= read -r v; do
    [ -n "$v" ] || continue
    if [ -z "${!v+x}" ]; then
        drop+="$v"$'\n'
    fi
done < <(printf '%s\n' "$LEAKED")
if [ -n "$drop" ]; then
    while IFS= read -r v; do
        [ -n "$v" ] || continue
        LEAKED="${LEAKED//$v$'\n'/}"
    done < <(printf '%s\n' "$drop")
fi
if [ -n "$LEAKED" ]; then
    echo "ENV-SCRUB FAILURE: leaked connection vars still set:" >&2
    printf '%s\n' "$LEAKED" | sed 's/^/  /' >&2
    echo "Refusing to run tests with leaked POSTGRES_*/libpq/Plane-workspace vars." >&2
    exit 78  # EX_CONFIG — mirrors lib.sh exit-78 convention
fi

# 2b. LOUD PRE-FLIGHT for the PostgreSQL legs (2026-12-05).
#
#    The PG_TEST_* family is the SANCTIONED namespace the PG test harness
#    reads (tests/postgres/conftest.py: PG_TEST_HOST/PORT/DB/USER/
#    PASSWORD). It is deliberately NOT scrubbed above — scrubbing it would
#    make every PG leg fail — and this script NEVER sets PG_TEST_PASSWORD:
#    the runner has no credential source, and embedding a value here is
#    exactly the violation this sweep removes.
#
#    The gap this closes: WITHOUT the var, a PG-leg invocation does not
#    fail ONE clear way — dozens of legs each ERROR at setup with a wall
#    of confusing failures, and the real cause (a missing env var) is
#    invisible in the noise. So: when the requested invocation SELECTS a
#    PostgreSQL leg (the `postgres` marker, a path under tests/postgres/,
#    or a named file that resolves the canonical credential — the scope is
#    enumerated exactly below) and PG_TEST_PASSWORD is unset, print the
#    ONE canonical message ONCE and exit 78 (EX_CONFIG — the convention
#    this script already uses for its other refusals).
#
#    A plain non-PG pytest run with the var unset MUST still work exactly
#    as before: the repo's default addopts already deselect the postgres
#    marker (`-m 'not integration and not postgres and ...'`), so the
#    pre-flight stays silent for it.
#
#    THE MESSAGE IS NOT INLINED HERE. It is the ONE canonical string of
#    the CANONICAL HELPER — the shell twin of
#    tests/helpers/pg_test_credentials.py — which is SOURCED below. That
#    twin is the single source of truth for BOTH the message and the mask;
#    a second inline copy here would fork the contract inside this lane's
#    own diff and could drift silently.
#
#    SELECTION DETECTION — the ACTUAL scope, stated exactly (the previous
#    comment OVERSTATED it: it read as if every PG-reaching leg in the
#    tree were detected, which was never true):
#      (1) any argument that is a path under tests/postgres/;
#      (2) a marker expression (`-m <expr>` / `-m=<expr>`) that MENTIONS
#          postgres and does not DESELECT it (`not postgres`);
#      (3) an explicitly named FILE that RESOLVES THE CANONICAL PG
#          CREDENTIAL — it references the canonical helper
#          (tests/helpers/pg_test_credentials.py, or its accessors
#          pg_test_password / pg_test_dsn). This is what catches the
#          UNMARKED PG-reaching legs, which live OUTSIDE tests/postgres/
#          and carry no `-m postgres` expression:
#          tests/unit/test_anomaly_cluster_assignment.py,
#          tests/unit/test_anomaly_report_models.py,
#          tests/unit/metrics/test_metrics_family_w4.py,
#          tests/e2e/test_p2_8_list_instances_consumer_pin.py.
#
#    WHAT IT DELIBERATELY DOES NOT COVER: a DIRECTORY argument (`tests/`,
#    `tests/unit/`) or a bare `pytest`. The pre-flight does NOT walk the
#    tree to hunt for PG-reaching legs, because a false refusal would
#    break an ordinary non-PG run — `pytest tests/unit/` with the var
#    unset MUST keep working exactly as before. Name the PG leg BY PATH
#    and the pre-flight sees it; a whole-tree run still reaches the PG
#    legs (and still produces the setup-error wall) — that is the KNOWN,
#    DISCLOSED limit of this scope, not an oversight.
PG_TEST_CREDENTIALS_HELPER="$REPO_ROOT/tests/helpers/pg_test_credentials.sh"
if [ ! -f "$PG_TEST_CREDENTIALS_HELPER" ]; then
    echo "ENV-SCRUB FAILURE: the canonical PG test-credential helper is missing:" >&2
    echo "  $PG_TEST_CREDENTIALS_HELPER" >&2
    exit 78  # EX_CONFIG — mirrors lib.sh exit-78 convention
fi
# shellcheck source=tests/helpers/pg_test_credentials.sh
. "$PG_TEST_CREDENTIALS_HELPER"

# A NAMED FILE that resolves the CANONICAL PG credential. The canonical
# helper is the ONE place the credential is resolved, so a file that
# references it needs PG_TEST_PASSWORD in the environment. The pattern is
# case-SENSITIVE on purpose: the canonical accessor is `pg_test_password`
# (lower case), while a file that only NAMES the env var
# (`PG_TEST_PASSWORD`) does not resolve a credential by itself.
pg_file_resolves_pg_credential() {
    local path="$1"
    [ -f "$path" ] || return 1
    grep -qE 'pg_test_credentials|pg_test_password|pg_test_dsn' -- "$path" 2>/dev/null || return 1
    return 0
}

pg_leg_selected() {
    local prev="" arg expr candidate
    for arg in "$@"; do
        case "$arg" in
            tests/postgres|tests/postgres/*)
                return 0
                ;;
        esac
        expr=""
        if [ "$prev" = "-m" ]; then
            expr="$arg"
        else
            case "$arg" in
                -m=*) expr="${arg#-m=}" ;;
            esac
        fi
        if [ -n "$expr" ]; then
            case "$expr" in
                *not*postgres*) : ;;
                *postgres*) return 0 ;;
            esac
        fi
        # (3) an explicitly named FILE that resolves the canonical PG
        #     credential. A pytest nodeid (`path::test_name`) is stripped
        #     to its path; a DIRECTORY is NOT inspected (see the scope
        #     note above).
        case "$arg" in
            -*) : ;;
            *)
                candidate="${arg%%::*}"
                case "$candidate" in
                    /*) : ;;
                    *) candidate="$REPO_ROOT/$candidate" ;;
                esac
                if pg_file_resolves_pg_credential "$candidate"; then
                    return 0
                fi
                ;;
        esac
        prev="$arg"
    done
    return 1
}

if [ -z "${PG_TEST_PASSWORD:-}" ] && pg_leg_selected "$@"; then
    echo "$PG_TEST_PASSWORD_MISSING_MESSAGE" >&2
    exit 78  # EX_CONFIG — mirrors lib.sh exit-78 convention
fi

# 3. Run the venv pytest with the supplied args. The cwd must stay
#    inside the repo so pytest discovers pyproject.toml.
cd "$REPO_ROOT"

# Stale pytest-lock sweep (disk-levers-stage module A, 2026-12-03).
#
# pytest guards each numbered tmp dir with <root>/pytest-<n>/.lock whose
# content is exactly str(pid) written with NO newline via O_EXCL
# (_pytest/pathlib.py:246 create_cleanup_lock, :255-256 the pid write,
# :69-70 get_lock_path -> the lock lives INSIDE the numbered dir). The
# lock is removed by an atexit hook (pathlib.py:263
# register_cleanup_lock_removal), so a SIGKILLed run leaks its lock and
# pins its numbered dir indefinitely. pytest's own retention pruner
# NEVER reads that PID: ensure_deletable (pathlib.py:310-336) judges a
# lock dead purely by MTIME age (LOCK_TIMEOUT = 60*60*24*3 = 3 days,
# pathlib.py:46), and cleanup_candidates (pathlib.py:344-354) prunes
# toward keep-3 (tmpdir.py reads tmp_path_retention_count at :89 /
# policy at :95; defaults "3" at :228 and "all" at :238). A pile of
# killed runs therefore blocks keep-3 pruning for 3 days per leak.
#
# This sweep, immediately before exec: for each numbered dir carrying a
# lock whose PID is provably DEAD, remove ONLY that .lock file. pytest's
# own keep-3 retention then prunes the leaked run roots at session exit
# (make_numbered_dir_with_cleanup, pathlib.py:377-402, registers the
# prune via atexit :398). We NEVER delete a directory, NEVER touch
# garbage-*, pytest-current, or any other entry. A lock whose content is
# not strictly a decimal PID is treated as foreign/corrupt and skipped
# (pytest writes exactly str(pid), no newline; first-token parsing would
# accept garbage, so the WHOLE trimmed content must match ^[1-9][0-9]*$).
# Liveness is proven via /proc/<pid> EXISTENCE (not kill -0): kill -0
# conflates EPERM (live but not ours, e.g. PID 1) with ESRCH (gone) and
# would delete live locks (tester F2). /proc/<pid> is present for any
# live process regardless of owner, so present => alive => skip; absent
# => provably gone. With no procfs, liveness cannot be proven => skip
# (conservative). A recycled live PID => /proc/<pid> present => skip.
# A dead-PID lock is additionally skipped when ANY live process still
# holds the dir as cwd or exe via /proc (bounded one pass, error-tolerant;
# this can only ADD a skip, never authorise a deletion). The sweep runs
# under set -euo pipefail, prints NOTHING on a
# clean run, one short stderr line per removal, one warning line on an
# error, and NEVER aborts the run or changes the exit code.
pytest_sweep_stale_locks() {
    local root="${PYTEST_STALE_LOCK_ROOT:-/tmp/pytest-of-nea}"
    local dir base lock pid entry link target
    local in_use=0
    local -a dirs=()
    [ -d "$root" ] || return 0
    [ -r "$root" ] || return 0
    local nullglob_restore
    nullglob_restore="$(shopt -p nullglob)" || true
    shopt -s nullglob
    dirs=( "$root"/pytest-* )
    eval "$nullglob_restore"
    for dir in "${dirs[@]}"; do
        base="${dir##*/}"
        [ -d "$dir" ] || continue
        [[ "$base" =~ ^pytest-[0-9]+$ ]] || continue
        [ -L "$dir" ] && continue
        lock="$dir/.lock"
        [ -f "$lock" ] || continue
        [ -r "$lock" ] || continue
        pid="$(cat -- "$lock" 2>/dev/null)" || true
        while [ -n "$pid" ] && [[ "$pid" == *[[:space:]] ]]; do
            pid="${pid%?}"
        done
        [[ "$pid" =~ ^[1-9][0-9]*$ ]] || continue
        # Primary, provable liveness: /proc/<pid> existence. Absent => gone.
        if [ -d /proc/self ]; then
            if [ -d "/proc/$pid" ]; then
                continue
            fi
        else
            # No procfs => cannot prove death => conservative skip.
            continue
        fi
        in_use=0
        for entry in /proc/[0-9]*; do
            [ -d "$entry" ] || continue
            for link in "$entry/cwd" "$entry/exe"; do
                target="$(readlink -- "$link" 2>/dev/null)" || true
                if [ -n "$target" ] && { [ "$target" = "$dir" ] || [[ "$target" == "$dir"/* ]]; }; then
                    in_use=1
                fi
            done
            [ "$in_use" -eq 0 ] || break
        done
        [ "$in_use" -eq 0 ] || continue
        if rm -f -- "$lock" 2>/dev/null; then
            echo "pytest-stale-lock: removed dead-PID lock $lock (pid $pid)" >&2
        else
            echo "pytest-stale-lock: WARNING: failed to remove $lock, continuing" >&2
        fi
    done
    return 0
}
pytest_sweep_stale_locks || echo "pytest-stale-lock: WARNING: sweep aborted early, continuing" >&2

exec .venv/bin/pytest "$@"
