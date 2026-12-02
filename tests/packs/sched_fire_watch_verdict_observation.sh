#!/usr/bin/env bash
# =============================================================================
# sched_fire_watch_verdict_observation.sh
# END-TO-END CERTIFICATION of the PP1 zero-watcher VERDICT — ONE observation
# AFTER the terminal event actually arrives, on a REAL daemon (no mocks of the
# daemon), with the DAEMON'S OWN LOG as the witness.
# =============================================================================
#
# THE DEFECT BEING CERTIFIED
#   The PP1 zero-watcher verdict was FALSE for a DELIVERED work: a DELIVERED
#   work still produced the line
#       "PP1 zero-watcher terminal fire ... the terminal report is NOT being
#        delivered"
#   because the SECOND terminal carrier for the same work finds ZERO watchers
#   (the exactly-once CAS claim already consumed the row — delivery HAPPENED).
#   The M1 lane made both carrier sites consult a process-local delivered-work
#   registry; the observer-outbox twin now emits a distinct INFO record (no
#   pinned PP1 phrase) for a duplicate carrier.
#
# WHAT THIS PACK CERTIFIES (the VERDICT, not the arrival)
#   LEG A — a DELIVERED work produces NO PP1 warn, and its [JOB_EVENT] WAS
#           delivered (the daemon log carries the delivered envelope).
#   LEG B — a genuinely UNWATCHED work produces EXACTLY ONE PP1 warn. The TWO
#           carrier sites (the notifier site in work_notifier.py and the
#           observer-outbox twin in job_feedback_observer.py) must AGREE: a
#           single work must not yield two lines. TWO lines for the same work
#           = FAIL.
#
# EXPECTED OUTCOME ON THE CURRENT TIP (10d983cd3)
#   LEG A is expected GREEN (the delivered-work registry suppresses the twin).
#   LEG B is expected to FAIL with TWO lines — the twin consults the
#   delivered-work registry (silent for a DELIVERED work) but NOT the
#   notifier's per-work dedupe set, so a genuinely unwatched work warns at BOTH
#   sites. That is the EXPECTED pre-revision result and proves the assertion
#   has teeth. DO NOT weaken the "EXACTLY ONE" assertion to make the pack
#   green. A parallel module (M1) revises the twin to go SILENT when the
#   notifier already decided.
#
# ARM MECHANISM — EXPLICIT NOTE
#   For LEG A the `job_watchers` row is inserted DIRECTLY on the DEV-SHAPED
#   database (job_id, instance_id, watch_events = the 5 terminal states). The
#   ARM MECHANISM (the schedule-fire creator watch) is UPSTREAM of the verdict
#   and is already live-proven (v0.32.3, job 6642780f; pinned by the sibling
#   pack sched_fire_watch_pg_acceptance). This pack certifies the VERDICT the
#   carriers emit when the terminal event arrives — the arm's write mechanism
#   is deliberately out of scope here.
#   The creator instance is a DIFFERENT ROOT (parent_id NULL) created via
#   POST /api/instances — OUTSIDE the job's own instance tree (the get_watchers
#   lookup is job_id-scoped with no tree filter; out-of-tree is the live shape).
#
# THE DAEMON
#   Real daemon from THIS tree (uvicorn daemon.api:app, cwd = the worktree,
#   PYTHONPATH=$PWD, canonical venv because the worktree carries NO .venv).
#   The tree-resolution guard asserts daemon.__file__ resolves INSIDE this
#   tree and FAILS otherwise. Mock LLM: tests/mock_llm_server.py FIRST, then
#   the daemon points at it (OPENAI_API_KEY=dummy, OPENAI_BASE_URL=...,2,
#   OPENAI_MODEL=mock-model) — see dev_with_mock.sh.
#
# DATABASE — DEV-SHAPED ONLY, NEVER PROD
#   POSTGRES_HOST/PORT/DB/USER/PASSWORD are resolved from the dev checkout's
#   .env (/home/nea/ensemble-src/.env -> 127.0.0.1:5432 ensemble_dev
#   ensemble_dev_app). The resolved DB NAME is refused (fail closed) if it is
#   prod-like: ensemble_prod / ensemble_live / ensemble_demo.
#   Target selection:
#     - default: `ensemble_dev_scratch` — the house's own scratch DB used by
#       scripts/upgrade/boot_smoke.sh and scripts/bench_boot_warm_startup.py;
#       NEVER `ensemble_dev` directly. The shared `ensemble_dev` DB carries a
#       FOREIGN live daemon's queue (a leftover dev lane polls it), so a job
#       created there could be claimed by a process we do not own and the
#       one-shot observation could not be attributed to THIS tree. A flock
#       (/tmp/ens-sfw-verdict-observation-scratch.lock, the boot_smoke.sh
#       idiom) serializes this pack against any sibling scratch-lane boot.
#     - ESCAPE: ENSEMBLE_SFW_VERDICT_DB=<dev-shaped db> (operator opt-in),
#       still refused if prod-like.
#     - FALLBACK: if ensemble_dev_scratch is missing/unreachable, refuse
#       (fail closed, exit non-zero) — never fall back to ensemble_dev.
#
# FENCES (all mandatory)
#   * ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 — PINNED EXPLICITLY (the boot
#     sweep must never touch live processes; `env -u` would STRIP the ambient
#     guard and let the sweep kill live procs).
#   * ENSEMBLE_SELF_ENV=dev, ENSEMBLE_AUTH_ENABLED=false.
#   * `env -u POSTGRES_*` is a SILENT NO-OP (bash does not glob env names) —
#     per-variable scrub is used; NO `#` comment ever sits inside a
#     backslash-continued command.
#   * DATA_DIR / ENSEMBLE_DATA_DIR / PERSISTENCE_DB_PATH / DAEMON_LOG_DIR are a
#     mktemp tree (never a live-shaped HOME path). The daemon's own log at
#     $DATA_DIR/logs/ensemble.log is the WITNESS (the file handler defaults to
#     DEBUG, so the `[watch-deliver]` envelope line is captured).
#   * Free high ports only (mock band 14000-15999, daemon band 18000-19999),
#     probed via a bind test. Kill ONLY our recorded PIDs (mock LLM + daemon)
#     on exit — never `pkill` a generic pattern.
#   * Waits up to 180 s for daemon health (boot SLO commentary: ≤120 s is the
#     Emperor-set target; a slow boot is tolerated, a NEVER-healthy boot is a
#     FAIL, not a skip). A skip is a FAIL everywhere in this pack.
#
# WITNESS
#   Before printing the verdict the pack echoes every matching daemon-log line
#   for BOTH legs (that log IS the journal the front door asks for).
#
# Run:  cd <worktree> && bash tests/packs/sched_fire_watch_verdict_observation.sh
# =============================================================================

set -uo pipefail

# ── fence: auth / self-env / boot sweep (EXPLICIT — never `env -u`) ─────────
export ENSEMBLE_AUTH_ENABLED=false
export ENSEMBLE_SELF_ENV=dev
export ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0
export PYTHONDONTWRITEBYTECODE=1
# Guard against an ambient DSN override surviving a per-var scrub miss.
unset DATABASE_URL DATABASE_URL_POSTGRES POSTGRES_URL

TREE="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd -P)"
cd "$TREE" || { echo "RESULT: FAIL — cannot cd tree $TREE"; exit 1; }

CANONICAL_VENV_PY="${PYTHON_BIN:-/home/nea/ensemble-src/.venv/bin/python}"
DEV_DOTENV="${SFW_DEV_DOTENV:-/home/nea/ensemble-src/.env}"

RUNDIR="$(mktemp -d /tmp/sfw-verdict-obs.XXXXXX)" || { echo "RESULT: FAIL — mktemp failed"; exit 1; }
DATA_DIR="$RUNDIR/data"
DAEMON_LOG_DIR="$DATA_DIR/logs"
DAEMON_LOG="$DAEMON_LOG_DIR/ensemble.log"      # the daemon's OWN log (the witness)
DAEMON_STDOUT="$RUNDIR/daemon.stdout"          # uvicorn console capture (diagnostics)
MOCK_LOG="$RUNDIR/mock_llm.log"
MOCK_PID=""
DAEMON_PID=""
TAILHOLD_PID=""
LOCKFD_OPEN=0

PASS=0
FAILS=0
FAIL_MSGS=()
ok()  { PASS=$((PASS+1));  echo "  [ok]   $*"; }
bad() { FAILS=$((FAILS+1)); FAIL_MSGS+=("$*"); echo "  [FAIL] $*"; }
note(){ echo "  [info] $*"; }

cleanup() {
    # Kill ONLY our recorded PIDs (never pkill a generic pattern).
    if [ -n "$TAILHOLD_PID" ] && kill -0 "$TAILHOLD_PID" 2>/dev/null; then
        kill -TERM "$TAILHOLD_PID" 2>/dev/null || true
    fi
    if [ -n "$DAEMON_PID" ] && kill -0 "$DAEMON_PID" 2>/dev/null; then
        note "teardown: SIGTERM daemon pid=$DAEMON_PID"
        kill -TERM "$DAEMON_PID" 2>/dev/null || true
        for _ in $(seq 1 30); do kill -0 "$DAEMON_PID" 2>/dev/null || break; sleep 0.5; done
        kill -0 "$DAEMON_PID" 2>/dev/null && { note "teardown: SIGKILL daemon pid=$DAEMON_PID"; kill -KILL "$DAEMON_PID" 2>/dev/null || true; }
    fi
    if [ -n "$MOCK_PID" ] && kill -0 "$MOCK_PID" 2>/dev/null; then
        note "teardown: SIGTERM mock llm pid=$MOCK_PID"
        kill -TERM "$MOCK_PID" 2>/dev/null || true
        for _ in $(seq 1 10); do kill -0 "$MOCK_PID" 2>/dev/null || break; sleep 0.5; done
        kill -0 "$MOCK_PID" 2>/dev/null && kill -KILL "$MOCK_PID" 2>/dev/null || true
    fi
    if [ -f "$RUNDIR/daemon.cmdline" ] && [ -n "$DAEMON_PID" ] && kill -0 "$DAEMON_PID" 2>/dev/null; then
        # Belt-and-braces: kill only if the pid still matches OUR uvicorn cmdline.
        if tr '\0' ' ' < "/proc/$DAEMON_PID/cmdline" 2>/dev/null | grep -q "uvicorn daemon.api:app"; then
            kill -KILL "$DAEMON_PID" 2>/dev/null || true
        fi
    fi
    if [ "$LOCKFD_OPEN" = "1" ]; then flock -u 9 2>/dev/null || true; fi
    rm -rf "$RUNDIR" 2>/dev/null || true
}
trap cleanup EXIT INT TERM

# ── port helpers ───────────────────────────────────────────────────────────
port_free() {
    "$CANONICAL_VENV_PY" - "$1" <<'PYEOF'
import socket, sys
s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
try:
    s.bind(("127.0.0.1", int(sys.argv[1])))
except OSError:
    sys.exit(1)
finally:
    s.close()
sys.exit(0)
PYEOF
}

pick_port() {
    local lo="$1" hi="$2" p
    for _ in $(seq 1 200); do
        p=$(( lo + RANDOM % (hi - lo + 1) ))
        if port_free "$p"; then echo "$p"; return 0; fi
    done
    return 1
}

jget() { # jget <json> <python-expr on d>
    "$CANONICAL_VENV_PY" -c 'import sys,json
try:
    d=json.loads(sys.argv[1])
except Exception:
    sys.exit(3)
print(eval(sys.argv[2]))' "$1" "$2" 2>/dev/null
}

echo "======================================================================"
echo "sched_fire_watch_verdict_observation — tree=$TREE"
echo "======================================================================"

# ── PHASE 0: interpreter + tree-resolution guard ───────────────────────────
echo ""
echo "== PHASE 0: interpreter + tree-resolution guard =="
if [ ! -x "$CANONICAL_VENV_PY" ]; then
    bad "interpreter not found: $CANONICAL_VENV_PY (set PYTHON_BIN=<canonical venv>/bin/python)"
    echo "RESULT: FAIL — interpreter missing"
    exit 1
fi
RESOLVED="$(PYTHONPATH="$TREE" "$CANONICAL_VENV_PY" -c 'import daemon; print(daemon.__file__)')" || true
case "$RESOLVED" in
    "$TREE"/daemon/*) ok "daemon resolves INSIDE the tree under test: $RESOLVED" ;;
    *)
        bad "daemon resolves OUTSIDE this tree: ${RESOLVED:-<import failed>} (tree=$TREE)"
        echo "RESULT: FAIL — tree-resolution guard"
        exit 1
        ;;
esac

# ── PHASE 1: DEV-SHAPED DB resolution + PROD REFUSAL (fail closed) ─────────
echo ""
echo "== PHASE 1: DEV database resolution (never prod) =="
read_dotenv_value() { # <file> <key>
    local file="$1" key="$2" line
    [ -f "$file" ] || return 0
    line="$(grep -E "^${key}=" "$file" 2>/dev/null | head -n 1 || true)"
    [ -n "$line" ] || return 0
    printf '%s' "${line#*=}"
}

DB_HOST="$(read_dotenv_value "$DEV_DOTENV" POSTGRES_HOST)"; DB_HOST="${DB_HOST:-127.0.0.1}"
DB_PORT="$(read_dotenv_value "$DEV_DOTENV" POSTGRES_PORT)"; DB_PORT="${DB_PORT:-5432}"
DB_NAME="$(read_dotenv_value "$DEV_DOTENV" POSTGRES_DB)";     DB_NAME="${DB_NAME:-ensemble_dev}"
DB_USER="$(read_dotenv_value "$DEV_DOTENV" POSTGRES_USER)";   DB_USER="${DB_USER:-ensemble_dev_app}"
DB_PASS="$(read_dotenv_value "$DEV_DOTENV" POSTGRES_PASSWORD)" # NEVER echoed

case "$DB_NAME" in
    ensemble_prod|ensemble_live|ensemble_demo)
        bad "resolved dev .env POSTGRES_DB='$DB_NAME' is PROD-LIKE — refusing (fail closed)"
        echo "RESULT: FAIL — prod-shaped database refused"
        exit 1
        ;;
esac
[ -n "$DB_PASS" ] || { bad "POSTGRES_PASSWORD not found in $DEV_DOTENV — cannot connect to the dev DB"; echo "RESULT: FAIL — dev DB credentials"; exit 1; }

TARGET_DB="${ENSEMBLE_SFW_VERDICT_DB:-ensemble_dev_scratch}"
case "$TARGET_DB" in
    ensemble_prod|ensemble_live|ensemble_demo|ensemble_dev)
        bad "target database '$TARGET_DB' is refused (prod-like, or the shared ensemble_dev which a foreign daemon may be polling)"
        echo "RESULT: FAIL — target database refused"
        exit 1
        ;;
esac
echo "  [info] dev DB server: $DB_USER@$DB_HOST:$DB_PORT  (password: not echoed)"
echo "  [info] observation target DB: $TARGET_DB"

# Serialize against sibling scratch-lane boots (boot_smoke.sh idiom).
exec 9>"/tmp/ens-sfw-verdict-observation-scratch.lock"
if ! flock -w 240 9; then
    bad "could not acquire the scratch-lane flock within 240 s (another scratch boot holds it)"
    echo "RESULT: FAIL — scratch lock"
    exit 1
fi
LOCKFD_OPEN=1
ok "scratch-lane flock acquired"

# Python PG helper: run a SQL statement / insert the watch row (psycopg3).
pgrun() { # pgrun <db> <sql>   (prints rows as JSON or 'OK')
    SFW_PG_HOST="$DB_HOST" SFW_PG_PORT="$DB_PORT" SFW_PG_DB="$1" \
    SFW_PG_USER="$DB_USER" SFW_PG_PASS="$DB_PASS" \
    "$CANONICAL_VENV_PY" - "$2" <<'PYEOF'
import json, os, sys
import psycopg
sql = sys.argv[1]
conn = psycopg.connect(
    host=os.environ["SFW_PG_HOST"], port=os.environ["SFW_PG_PORT"],
    dbname=os.environ["SFW_PG_DB"], user=os.environ["SFW_PG_USER"],
    password=os.environ["SFW_PG_PASS"], connect_timeout=10,
)
try:
    cur = conn.execute(sql)
    rows = cur.fetchall() if cur.description else []
    conn.commit()
    if rows:
        print(json.dumps(rows, default=str))
    else:
        print("OK")
finally:
    conn.close()
PYEOF
}

if ! pgrun "$TARGET_DB" "SELECT 1" >/dev/null 2>&1; then
    bad "target database '$TARGET_DB' is missing or unreachable (never falling back to ensemble_dev)"
    echo "RESULT: FAIL — scratch database unreachable"
    exit 1
fi
ok "target database reachable: $TARGET_DB"

# ── PHASE 2: ports + mock LLM FIRST ────────────────────────────────────────
echo ""
echo "== PHASE 2: mock LLM =="
MOCK_PORT="$(pick_port 14000 15999)" || { bad "no free mock-LLM port in 14000-15999"; echo "RESULT: FAIL — ports"; exit 1; }
DAEMON_PORT="$(pick_port 18000 19999)" || { bad "no free daemon port in 18000-19999"; echo "RESULT: FAIL — ports"; exit 1; }
[ "$MOCK_PORT" != "$DAEMON_PORT" ] || { bad "port collision"; echo "RESULT: FAIL — ports"; exit 1; }
echo "  [info] mock LLM port=$MOCK_PORT  daemon port=$DAEMON_PORT"

mkdir -p "$DATA_DIR" "$DAEMON_LOG_DIR"
: > "$MOCK_LOG"; : > "$DAEMON_STDOUT"
(
    cd "$TREE" || exit 1
    PYTHONPATH="$TREE" exec "$CANONICAL_VENV_PY" tests/mock_llm_server.py --port "$MOCK_PORT" \
        >> "$MOCK_LOG" 2>&1
) &
MOCK_PID=$!
echo "$MOCK_PID" > "$RUNDIR/mock.pid"

MOCK_UP=0
for _ in $(seq 1 60); do
    if curl -fsS "http://127.0.0.1:$MOCK_PORT/health" >/dev/null 2>&1; then MOCK_UP=1; break; fi
    kill -0 "$MOCK_PID" 2>/dev/null || { bad "mock LLM exited early"; tail -n 30 "$MOCK_LOG" || true; echo "RESULT: FAIL — mock LLM"; exit 1; }
    sleep 0.5
done
[ "$MOCK_UP" = "1" ] || { bad "mock LLM never became healthy (60 tries)"; tail -n 30 "$MOCK_LOG" || true; echo "RESULT: FAIL — mock LLM"; exit 1; }
ok "mock LLM healthy: http://127.0.0.1:$MOCK_PORT/v1"

# ── PHASE 3: boot the REAL daemon from the tree under test ─────────────────
echo ""
echo "== PHASE 3: real daemon boot (tree under test) =="
# Tier-1 config pre-seed: the rogue-containment guard REFUSES a first boot where
# ensemble.json is absent AND ambient POSTGRES_* are present
# (assert_db_resolution_sanctioned). A real dev data-dir carries the config, so
# stage it: database=postgres + host/port/db/user. The PASSWORD is left empty
# (env-wins at connection time — never written to disk). Mode 600, in RUNDIR.
"$CANONICAL_VENV_PY" - "$DATA_DIR/ensemble.json" "$DB_HOST" "$DB_PORT" "$TARGET_DB" "$DB_USER" "$DATA_DIR" <<'PYEOF'
import json, os, sys
path, host, port, db, user, data_dir = sys.argv[1:7]
payload = {
    "database": "postgres",
    "postgres": {"host": host, "port": int(port), "db": db, "user": user, "password": ""},
    "sqlite": {
        "instances_db": os.path.join(data_dir, "instances.db"),
        "checkpoints_db": os.path.join(data_dir, "checkpoints.db"),
    },
}
with open(path, "w", encoding="utf-8") as fh:
    json.dump(payload, fh, indent=2)
    fh.write("\n")
os.chmod(path, 0o600)
PYEOF
[ -f "$DATA_DIR/ensemble.json" ] || { bad "could not stage the tier-1 ensemble.json"; echo "RESULT: FAIL — data-dir config"; exit 1; }
ok "tier-1 ensemble.json staged (database=postgres, db=$TARGET_DB, password empty/env-wins)"

# The daemon's environment — per-variable, explicitly (never `env -u POSTGRES_*`).
# LOG_LEVEL / file level are PINNED so an ambient LOG_LEVEL=warning cannot
# silence the DEBUG `[watch-deliver]` witness surface (the ensemble.log file
# handler defaults to DEBUG; the logger gate opens to min(handlers) under the
# default band).
(
    cd "$TREE" || exit 1
    exec env \
        PYTHONPATH="$TREE" \
        DATA_DIR="$DATA_DIR" \
        ENSEMBLE_DATA_DIR="$DATA_DIR" \
        PERSISTENCE_DB_PATH="$DATA_DIR/instances.db" \
        DAEMON_LOG_DIR="$DAEMON_LOG_DIR" \
        LOG_LEVEL=info \
        LOG_LEVEL_DAEMON=info \
        ENSEMBLE_LOG_CONSOLE_LEVEL=info \
        ENSEMBLE_LOG_FILE_LEVEL=debug \
        ENSEMBLE_AUTH_ENABLED=false \
        ENSEMBLE_SELF_ENV=dev \
        ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 \
        PYTHONDONTWRITEBYTECODE=1 \
        OPENAI_API_KEY=dummy \
        OPENAI_BASE_URL="http://127.0.0.1:$MOCK_PORT/v1" \
        OPENAI_MODEL=mock-model \
        POSTGRES_HOST="$DB_HOST" \
        POSTGRES_PORT="$DB_PORT" \
        POSTGRES_DB="$TARGET_DB" \
        POSTGRES_USER="$DB_USER" \
        POSTGRES_PASSWORD="$DB_PASS" \
        "$CANONICAL_VENV_PY" -m uvicorn daemon.api:app \
            --host 127.0.0.1 --port "$DAEMON_PORT" \
            --log-level info --no-access-log --timeout-graceful-shutdown 10 \
        >> "$DAEMON_STDOUT" 2>&1
) &
DAEMON_PID=$!
echo "$DAEMON_PID" > "$RUNDIR/daemon.pid"
tr '\0' ' ' < "/proc/$DAEMON_PID/cmdline" > "$RUNDIR/daemon.cmdline" 2>/dev/null || true

HEALTH_URL="http://127.0.0.1:$DAEMON_PORT/api/health"
HEALTHY=0
for i in $(seq 1 180); do   # up to 180 s (boot SLO ≤120 s tolerated, never-healthy = FAIL)
    if curl -fsS "$HEALTH_URL" >/dev/null 2>&1; then HEALTHY=1; break; fi
    if ! kill -0 "$DAEMON_PID" 2>/dev/null; then
        bad "daemon exited during boot"
        tail -n 60 "$DAEMON_STDOUT" || true
        echo "RESULT: FAIL — daemon exited during boot"
        exit 1
    fi
    sleep 1
done
[ "$HEALTHY" = "1" ] || { bad "daemon never became healthy within 180 s"; tail -n 80 "$DAEMON_STDOUT" || true; echo "RESULT: FAIL — daemon health"; exit 1; }
ok "daemon healthy: $HEALTH_URL"

# Prove the daemon actually runs OUR tree and OUR scratch DB.
TREE_HIT="$(grep -m1 -F "$TREE" "$DAEMON_STDOUT" 2>/dev/null || true)"
[ -n "$TREE_HIT" ] && ok "daemon log references the tree under test" || note "tree path not found in boot log head (non-fatal)"
if grep -qF "Creating PostgreSQL engine" "$DAEMON_STDOUT" 2>/dev/null; then
    if grep -m1 -F "Creating PostgreSQL engine" "$DAEMON_STDOUT" | grep -qF "$TARGET_DB"; then
        ok "engine line pins the scratch DB ($TARGET_DB)"
    else
        bad "engine line does NOT pin $TARGET_DB: $(grep -m1 -F 'Creating PostgreSQL engine' "$DAEMON_STDOUT")"
    fi
else
    note "no 'Creating PostgreSQL engine' line; verifying via /api/health instead"
fi
DB_BACKEND="$(jget "$(curl -fsS "$HEALTH_URL" 2>/dev/null)" "d.get('current_database')")"
[ "$DB_BACKEND" = "postgres" ] && ok "/api/health reports current_database=postgres" || bad "/api/health current_database='$DB_BACKEND' (expected postgres)"
[ -f "$DAEMON_LOG" ] && ok "daemon's own log exists: $DAEMON_LOG" || bad "daemon's own log missing at $DAEMON_LOG (witness unavailable — FAIL, not skip)"

# Wait for the daemon's own ensemble.log to be attached (DEBUG file handler).
for _ in $(seq 1 20); do [ -s "$DAEMON_LOG" ] && break; sleep 0.5; done

# ── helpers for the legs ───────────────────────────────────────────────────
api() { # api <method> <path> [json]
    local method="$1" path="$2" body="${3:-}"
    if [ -n "$body" ]; then
        curl -fsS -X "$method" "http://127.0.0.1:$DAEMON_PORT$path" \
            -H 'Content-Type: application/json' -d "$body" 2>/dev/null
    else
        curl -fsS -X "$method" "http://127.0.0.1:$DAEMON_PORT$path" 2>/dev/null
    fi
}

create_creator() { # out-of-tree root instance
    local resp iid
    resp="$(api POST /api/instances '{"agent_id":"developer"}')" || return 1
    iid="$(jget "$resp" "d.get('instance_id','')")" || return 1
    [ -n "$iid" ] || return 1
    printf '%s' "$iid"
}

create_job() { # <tag>
    local tag="$1" resp jid
    resp="$(api POST /api/jobs "{\"agent_id\":\"developer\",\"message\":\"sfw-verdict-observation $tag: reply with the single word READY and stop.\"}")" || return 1
    jid="$(jget "$resp" "d.get('job_id','')")" || return 1
    [ -n "$jid" ] || return 1
    printf '%s' "$jid"
}

job_status() { # <job_id>
    local resp
    resp="$(api GET "/api/jobs/$1")" || { echo "?"; return 0; }
    jget "$resp" "d.get('status','?')" || echo "?"
}

# Wait for a job row to reach a terminal status (resolver-authoritative).
wait_terminal() { # <job_id> <timeout_s> -> prints final status
    local jid="$1" deadline=$(( $(date +%s) + $2 )) st
    while [ "$(date +%s)" -lt "$deadline" ]; do
        st="$(job_status "$jid")"
        case "$st" in completed|settled|failed|cancelled|dead_letter) printf '%s' "$st"; return 0 ;; esac
        kill -0 "$DAEMON_PID" 2>/dev/null || { echo "daemon-died"; return 1; }
        sleep 1
    done
    printf '%s' "$(job_status "$jid")"
    return 1
}

watch_insert() { # <job_id> <instance_id> — DIRECT row insert (arm mechanism upstream, out of scope)
    pgrun "$TARGET_DB" "INSERT INTO job_watchers (watch_id, job_id, instance_id, watch_events, created_at) VALUES (gen_random_uuid()::text, '$1', '$2', '[\"completed\",\"settled\",\"failed\",\"cancelled\",\"dead_letter\"]'::jsonb, now()) ON CONFLICT (job_id, instance_id) DO NOTHING" >/dev/null
}

watch_count() { # <job_id>
    pgrun "$TARGET_DB" "SELECT count(*) FROM job_watchers WHERE job_id = '$1'" 2>/dev/null | "$CANONICAL_VENV_PY" -c 'import sys,json;
try:
    print(json.load(sys.stdin)[0][0])
except Exception:
    print(-1)' 2>/dev/null
}

# Count distinct PP1 zero-watcher lines mentioning an 8-char prefix, deduped
# ACROSS the two log surfaces (console + ensemble.log carry the same record in
# different formats, and the message may wrap). Only `ensemble.log` (the
# daemon's own log — the witness) is counted, so each record appears once.
pp1_lines_for() { # <prefix8>
    grep -a -F "PP1 zero-watcher terminal fire" "$DAEMON_LOG" 2>/dev/null \
        | grep -a -F "work_id=$1"
}

envelope_lines_for() { # <prefix8> — the ACTUAL delivery record for this work
    # STRICT: the `[watch-deliver]` DEBUG record the notify loop emits at the
    # successful-enqueue point (work=<pfx>, body carries "[JOB_EVENT] Job <pfx>...").
    # Incidental mentions of the envelope string (e.g. context-injection queries)
    # do NOT satisfy delivery.
    grep -a -F "[watch-deliver]" "$DAEMON_LOG" 2>/dev/null \
        | grep -a -F "work=$1" \
        | grep -a -F "[JOB_EVENT] Job $1..."
}

envelope_mentions_for() { # <prefix8> — corroborating mentions (witness only)
    grep -a -F "[JOB_EVENT] Job $1..." "$DAEMON_LOG" 2>/dev/null
}

grace_settle() { # let the second carrier (~200 ms in the live shape) land + flush
    sleep "${1:-12}"
}

echo ""
echo "== PHASE 4: LEG A — DELIVERED work -> NO PP1 warn =="
# create out-of-tree creator (out of the job's instance tree)
CREATOR_ID="$(create_creator)" || { bad "could not create the out-of-tree creator instance"; CREATOR_ID=""; }
if [ -n "$CREATOR_ID" ]; then ok "creator instance (different root): ${CREATOR_ID:0:8}"; fi

LEG_A_DONE=0
LEG_A_ATTEMPT=0
for attempt in 1 2 3; do
    LEG_A_ATTEMPT=$attempt
    note "LEG A attempt $attempt"
    JOB_A="$(create_job "legA-attempt$attempt")" || { note "job create failed (API); retrying"; sleep 1; continue; }
    A_PFX="${JOB_A:0:8}"
    note "job A id=$A_PFX (full=$JOB_A)"
    # Insert the watcher IMMEDIATELY after the POST response (the terminal
    # carrier needs the mock-LLM roundtrip; retry with a fresh job if it races).
    if ! watch_insert "$JOB_A" "$CREATOR_ID"; then
        note "watch insert failed; retrying with a fresh job"
        continue
    fi
    WC="$(watch_count "$JOB_A")"
    if [ "$WC" != "1" ]; then note "watch row not visible (count=$WC); retrying"; continue; fi
    note "watch row visible (count=1) for $A_PFX"

    A_FINAL="$(wait_terminal "$JOB_A" 180)" || { bad "LEG A: job $A_PFX never reached a terminal status (last='$A_FINAL')"; continue; }
    note "job A terminal status=$A_FINAL"
    [ "$A_FINAL" = "completed" ] || [ "$A_FINAL" = "settled" ] || bad "LEG A: unexpected terminal status '$A_FINAL' (expected completed/settled)"
    grace_settle 12

    A_ENV="$(envelope_lines_for "$A_PFX")"
    if [ -z "$A_ENV" ]; then
        # Possible race: the carrier for THIS job fired before the watch row
        # was visible. Retry with a fresh job (fresh prefix ⇒ no stale lines).
        note "LEG A: no strict [watch-deliver] delivery record for $A_PFX — race suspected, retrying with a fresh job"
        continue
    fi
    A_PP1="$(pp1_lines_for "$A_PFX")"
    A_PP1_N="$(printf '%s' "$A_PP1" | grep -a -c . || true)"
    A_PP1_N="${A_PP1_N:-0}"
    [ "$A_PP1_N" = "0" ] && ok "LEG A: ZERO PP1 zero-watcher lines for delivered $A_PFX" || bad "LEG A: $A_PP1_N PP1 zero-watcher line(s) for DELIVERED work $A_PFX"
    [ -n "$A_ENV" ] && ok "LEG A: [JOB_EVENT] DELIVERED for $A_PFX (strict [watch-deliver] record present in the daemon log)" || bad "LEG A: [JOB_EVENT] NOT delivered for $A_PFX"
    # The [watch-deliver] record is emitted just BEFORE enqueue_message; a
    # FAILED enqueue would still print it (S15 compensation path). Prove the
    # enqueue itself did not fail for this work.
    if grep -a -F "[watch-deliver]" "$DAEMON_LOG" 2>/dev/null | grep -a -F "work=$A_PFX" >/dev/null \
       && ! grep -a -F "S15: notify_work_watchers enqueue failed" "$DAEMON_LOG" 2>/dev/null | grep -a -F "work_id=$A_PFX" >/dev/null; then
        ok "LEG A: enqueue SUCCEEDED for $A_PFX (no S15 enqueue-failure/compensation record)"
    elif grep -a -F "S15: notify_work_watchers enqueue failed" "$DAEMON_LOG" 2>/dev/null | grep -a -F "work_id=$A_PFX" >/dev/null; then
        bad "LEG A: enqueue FAILED for $A_PFX (S15 failure record present) — delivery NOT proven"
    else
        note "LEG A: no [watch-deliver] record for $A_PFX to pair with an S15 check"
    fi
    LEG_A_DONE=1
    break
done
[ "$LEG_A_DONE" = "1" ] || bad "LEG A: exhausted $LEG_A_ATTEMPT attempts without an attributable delivered observation"

echo ""
echo "== PHASE 5: LEG B — genuinely UNWATCHED work -> EXACTLY ONE PP1 warn =="
LEG_B_DONE=0
B_PPFX=""
for attempt in 1 2 3; do
    note "LEG B attempt $attempt"
    JOB_B="$(create_job "legB-attempt$attempt")" || { note "job create failed (API); retrying"; sleep 1; continue; }
    B_PFX="${JOB_B:0:8}"
    note "job B id=$B_PFX (full=$JOB_B) — NO watch row"
    B_FINAL="$(wait_terminal "$JOB_B" 180)" || { bad "LEG B: job $B_PFX never reached a terminal status (last='$B_FINAL')"; continue; }
    note "job B terminal status=$B_FINAL"
    [ "$B_FINAL" = "completed" ] || [ "$B_FINAL" = "settled" ] || bad "LEG B: unexpected terminal status '$B_FINAL' (expected completed/settled)"
    grace_settle 12

    B_PP1="$(pp1_lines_for "$B_PFX")"
    B_PP1_N="$(printf '%s' "$B_PP1" | grep -a -c . || true)"
    B_PP1_N="${B_PP1_N:-0}"
    if [ "$B_PP1_N" = "0" ]; then
        note "LEG B: no PP1 line for $B_PFX yet (carrier may still be settling) — retrying with a fresh job"
        continue
    fi
    B_PPFX="$B_PFX"
    if [ "$B_PP1_N" = "1" ]; then
        ok "LEG B: EXACTLY ONE PP1 zero-watcher line for unwatched $B_PFX (carriers AGREE)"
    else
        bad "LEG B: $B_PP1_N PP1 zero-watcher lines for the SAME unwatched work $B_PFX — the two carriers DISAGREE (expected exactly 1)"
    fi
    LEG_B_DONE=1
    break
done
[ "$LEG_B_DONE" = "1" ] || bad "LEG B: exhausted attempts without a PP1 observation for an unattributed work"

# ── WITNESS: echo the daemon-log lines for both legs ───────────────────────
echo ""
echo "==================== WITNESS (daemon's own log: $DAEMON_LOG) ===================="
if [ -n "${A_PFX:-}" ]; then
    echo "-- LEG A work ${A_PFX} (STRICT delivery record + any PP1 lines; expect delivery, ZERO PP1) --"
    { envelope_lines_for "$A_PFX"; pp1_lines_for "$A_PFX"; } | sed 's/^/  /' || true
    echo "-- LEG A corroborating [JOB_EVENT] mentions (context-injection queries etc.; non-strict) --"
    envelope_mentions_for "$A_PFX" | sed 's/^/  /' || true
fi
if [ -n "$B_PPFX" ]; then
    echo "-- LEG B work ${B_PPFX} (PP1 zero-watcher lines; expect EXACTLY ONE) --"
    pp1_lines_for "$B_PPFX" | sed 's/^/  /' || true
fi
echo "-- PP1 zero-watcher-notifier line shape (site 1): 'PP1 zero-watcher terminal fire: work_id=...' --"
echo "-- PP1 zero-watcher outbox  line shape (site 2): 'PP1 zero-watcher terminal fire (observer outbox): work_id=...' --"
echo "=================================================================================="

# ── VERDICT ────────────────────────────────────────────────────────────────
echo ""
echo "---- summary: PASS=$PASS FAIL=$FAILS ----"
if [ "$FAILS" -eq 0 ]; then
    echo "RESULT: PASS"
    exit 0
else
    for m in "${FAIL_MSGS[@]}"; do echo "  FAILING ASSERTION: $m"; done
    echo "RESULT: FAIL"
    exit 1
fi
