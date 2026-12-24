#!/usr/bin/env bash
# test/packs/rag_health_probe_reverify.sh
#
# RE-VERIFY pack for the RAG (LightRAG) dependency health probe + alert
# (commission: sonic-team/rag-dependency-health-probe, tip 19e0572d0).
#
# House contract: ONE "RESULT: PASS|FAIL|TIMEOUT" line per pack.
# Run as:  cd <tree-under-test> && timeout 900 bash test/packs/rag_health_probe_reverify.sh
# (the tree under test is $PWD — the script is executed FROM the tree it verifies,
#  so $PWD/daemon is the code under test, never another checkout).
#
# PHASES (the pack's true shape, 0-4):
#   0 · import guard        — `import daemon` resolves INSIDE the tree under test.
#   1 · unit suites         — the four RAG/notify suites via the house scrubbed runner.
#   2 · static safety       — the harness still REQUIRES --capture-only, asserted BEFORE it runs.
#   3 · the proof harness   — negative pre-leg (no --env-file ⇒ rc=2) + the 9-leg run against
#                             a pack-run loopback stub with a run-time fixture env file.
#   4 · evidence JSON       — the machine-readable contract (9 legs / 8 pass / LEG 9 gated).
#
# SAFETY POSTURE (read before running):
#   * The probe harness passes --capture-only on EVERY runner invocation
#     (REQUIRED_FLAGS contains capture_only; the harness PROBES the flag first and
#     refuses the runner if it is absent) -> NO notification can be delivered,
#     neither to the ari seat nor to the production ari room.
#   * Phase 2 asserts that property STATICALLY (a harness that dropped the flag
#     would fail the pack before it is ever executed).
#   * Phase 3 drives the harness against a PACK-RUN LOOPBACK STUB (127.0.0.1, a
#     TEST TARGET) instead of the live good host.  WHY: the live host
#     https://rag.mtri.app answers GET /health with 200 but REJECTS the fidelity
#     probe (the auto-test POST /query/data) with HTTP 401 "No credentials
#     provided" for the dummy API key this pack is required to use (no real
#     credential), so the good-host legs (3, 4, 7) could never pass against it
#     (measured 2026-12-23: SUMMARY pass=6 fail=2).  The stub answers GET /health
#     200 and POST /query/data 200; it carries NO production room id and NO
#     operator DM destination.  The bad-host legs are SIMULATED against the
#     closed local port http://127.0.0.1:9.  No corpus/document query, no data
#     POST to any real host.
#   * The fixture env file is created AT RUN TIME under this pack's own $TMP,
#     mode 600 (umask 077 + chmod), removed on exit by the trap.  It is NEVER the
#     live .env, never under ~/agents-ensemble, never named `.env` inside a
#     release/live tree, and carries NO real credential.  Keys (dummy values):
#       LIGHTRAG_HOST=http://127.0.0.1:<stub port>   (the ONLY key the harness REQUIRES
#                                                    empirically: without it the harness
#                                                    refuses with "no good host")
#       LIGHTRAG_API_KEY=dummy-key-not-real          (optional; goes in X-API-Key)
#       LIGHTRAG_WORKSPACE=                          (optional; empty ⇒ no workspace header)
#       LIGHTRAG_TIMEOUT=30                          (optional; RAGConfig timeout)
#       SYSTEM_ENCRYPTION_KEY=AAAA...=                (optional; a Fernet-SHAPED dummy so
#                                                    CredentialManager.is_encryption_available()
#                                                    is True for the ari-seat leg)
#       ENSEMBLE_NOTIFY_USER_ENABLED=false            (optional; the documented kill switch)
#     RAG_HEALTH_ALLOW_PROD_ROOM is NOT set (asserted) and is not needed: the
#     harness never sends.
#   * LEG 9 (the real send) is REPORTED `operator-gated, not discharged` and is
#     NOT executed by this pack.  proof_complete stays False BY DESIGN.
#   * All scratch (state files, capture files, evidence, stub, fixture env) lands
#     under one mktemp dir that is discarded by explicit path at the end.  The
#     real ~/.local/state/ensemble/rag-health-state.json is NEVER touched.
#
set -uo pipefail

TREE="${TREE:-$PWD}"
cd "$TREE" || { echo "RESULT: FAIL (cannot cd to tree under test: $TREE)"; exit 1; }

PY="${ENSEMBLE_VENV_PYTHON:-/home/nea/ensemble-src/.venv/bin/python}"
[ -x "$PY" ] || PY="$(command -v python3 || true)"
[ -n "$PY" ] || { echo "RESULT: FAIL (no python interpreter)"; exit 1; }

UNIT_TIMEOUT="${UNIT_TIMEOUT_S:-300}"
PROOF_TIMEOUT="${PROOF_TIMEOUT_S:-480}"
MIN_UNIT_NODES="${MIN_UNIT_NODES:-235}"          # FLOOR: the suite may GROW
TMP="$(mktemp -d "${TMPDIR:-/tmp}/rag-health-reverify-XXXXXX")"
VENV_LINK_CREATED=""
STUB_PID=""
cleanup() {                                   # explicit paths, never `git clean`
  if [ -n "$STUB_PID" ]; then kill "$STUB_PID" 2>/dev/null || true; wait "$STUB_PID" 2>/dev/null || true; fi
  rm -rf "$TMP"
  if [ -n "$VENV_LINK_CREATED" ]; then rm -f "$VENV_LINK_CREATED"; fi
  return 0
}
trap cleanup EXIT

fail() { echo "RESULT: FAIL ($1)"; exit 1; }

# ---------------------------------------------------------------- phase 0: import guard
# `import daemon` MUST resolve inside THIS tree (realpath-exact, not a prefix
# test — a sibling sharing the prefix is NOT a hit).
RESOLVED="$(PYTHONPATH="$TREE" "$PY" -c 'import daemon, os; print(os.path.realpath(os.path.join(os.path.dirname(daemon.__file__), "..")))' 2>/dev/null || true)"
[ -n "$RESOLVED" ] || fail "phase 0: import guard — 'import daemon' failed"
[ "$RESOLVED" = "$(realpath "$TREE")" ] || fail "phase 0: import guard — daemon resolved to '$RESOLVED', expected '$(realpath "$TREE")'"
echo "phase 0: import guard OK ($RESOLVED)"

# ---------------------------------------------------------------- phase 1: unit suites
# House canonical scrubbed runner as the LAST layer (per-variable POSTGRES_*
# scrub + echo-verify; the `env -u POSTGRES_*` GLOB form is a silent NO-OP).
export ENSEMBLE_SELF_ENV="${ENSEMBLE_SELF_ENV:-dev}"
# The house runner execs `.venv/bin/pytest` RELATIVE TO THE TREE and honours no
# override knob. A scratch worktree usually carries NO .venv (it is gitignored
# and lives in the canonical checkout) -> the venv-less-worktree fallback: link
# the shared venv for the duration of the pack. `.venv/` is an IGNORED path, so
# G2 CLEAN is unaffected, and the link is removed by explicit path at exit.
if [ ! -x "$TREE/.venv/bin/pytest" ]; then
  SHARED_VENV="${SHARED_VENV:-/home/nea/ensemble-src/.venv}"
  if [ -x "$SHARED_VENV/bin/pytest" ]; then
    ln -s "$SHARED_VENV" "$TREE/.venv"
    VENV_LINK_CREATED="$TREE/.venv"
    echo "phase 1: venv-less worktree — linked $TREE/.venv -> $SHARED_VENV (ignored path; removed at exit)"
  else
    fail "phase 1: no .venv/bin/pytest in the tree under test and no shared venv at $SHARED_VENV"
  fi
fi
UNIT_LOG="$TMP/unit.log"
if [ ! -x "$TREE/scripts/run_tests_scrubbed.sh" ]; then
  fail "phase 1: house runner scripts/run_tests_scrubbed.sh not found in the tree under test"
fi
timeout "$UNIT_TIMEOUT" bash "$TREE/scripts/run_tests_scrubbed.sh" \
  tests/unit/rag/ \
  tests/unit/services/test_rag_health_delivery.py \
  tests/unit/scripts/test_rag_health_probe_env.py \
  tests/unit/test_notify_user_tool.py \
  -q > "$UNIT_LOG" 2>&1
UNIT_RC=$?
tail -3 "$UNIT_LOG"
[ "$UNIT_RC" -eq 0 ] || fail "phase 1: unit suite rc=$UNIT_RC (log: $UNIT_LOG)"
UNIT_SUMMARY="$(grep -Eo '[0-9]+ passed' "$UNIT_LOG" | tail -1 | grep -Eo '[0-9]+' || true)"
[ -n "$UNIT_SUMMARY" ] || fail "phase 1: no 'N passed' token in the unit summary"
[ "$UNIT_SUMMARY" -ge "$MIN_UNIT_NODES" ] || fail "phase 1: only $UNIT_SUMMARY unit nodes passed (floor $MIN_UNIT_NODES)"
grep -Eq '[0-9]+ (failed|error)' "$UNIT_LOG" && fail "phase 1: unit summary reports failures/errors"
echo "phase 1: unit suites OK ($UNIT_SUMMARY passed, floor $MIN_UNIT_NODES)"

# ---------------------------------------------------------------- phase 2: static safety assertion
# A harness that lost --capture-only could PAGE THE REAL USER. Assert it statically,
# BEFORE executing it.
PROOF_SCRIPT="$TREE/tests/manual/rag-health-probe/rag_health_probe_proof.py"
[ -f "$PROOF_SCRIPT" ] || fail "phase 2: proof harness not found at $PROOF_SCRIPT"
grep -Eq 'REQUIRED_FLAGS\s*=.*capture_only' "$PROOF_SCRIPT" \
  || fail "phase 2: proof harness no longer requires --capture-only (delivery safety)"
grep -Eq '"capture_only":\s*\("--capture-only",\)' "$PROOF_SCRIPT" \
  || fail "phase 2: proof harness no longer passes --capture-only on every invocation"
echo "phase 2: capture-only delivery safety asserted"

# ---------------------------------------------------------------- phase 3: the proof harness (9 legs)
# Start a pack-run loopback stub (TEST TARGET) answering GET /health 200 and
# POST /query/data 200.  No production room id, no operator DM destination.
STUB_PY="$TMP/stub.py"
cat > "$STUB_PY" <<'PYEOF'
import http.server, socketserver, sys
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.split('?')[0] == '/health':
            body = b'{"status":"healthy"}'
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:
            self.send_response(404); self.end_headers()
    def do_POST(self):
        n = int(self.headers.get('Content-Length', 0) or 0)
        if n: self.rfile.read(n)
        body = b'{}'
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def log_message(self, *a):
        pass
socketserver.ThreadingTCPServer.allow_reuse_address = True
pf = sys.argv[1]
httpd = socketserver.ThreadingTCPServer(('127.0.0.1', 0), H)
with open(pf, 'w') as f:
    f.write(str(httpd.server_address[1]))
    f.flush()
httpd.serve_forever()
PYEOF
PORT_FILE="$TMP/port.txt"
rm -f "$PORT_FILE"
"$PY" "$STUB_PY" "$PORT_FILE" &
STUB_PID=$!
for i in $(seq 1 100); do [ -s "$PORT_FILE" ] && break; sleep 0.1; done
[ -s "$PORT_FILE" ] || fail "phase 3: loopback stub did not start"
STUB_PORT="$(cat "$PORT_FILE")"
echo "phase 3: loopback stub (TEST TARGET) listening on 127.0.0.1:$STUB_PORT (pid $STUB_PID)"
echo "phase 3: posture = LOOPBACK STUB, not the live host: the live host rejects the dummy-key fidelity POST (HTTP 401), so legs 3/4/7 cannot pass against it; the stub carries no prod room id and no DM destination"

# Create the fixture env file AT RUN TIME under $TMP, mode 600, umask 077.
FIXTURE_ENV="$TMP/fixture.env"
(
  umask 077
  cat > "$FIXTURE_ENV" <<EOF
LIGHTRAG_HOST=http://127.0.0.1:$STUB_PORT
LIGHTRAG_API_KEY=dummy-key-not-real
LIGHTRAG_WORKSPACE=
LIGHTRAG_TIMEOUT=30
SYSTEM_ENCRYPTION_KEY=AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=
ENSEMBLE_NOTIFY_USER_ENABLED=false
EOF
  chmod 600 "$FIXTURE_ENV"
)
[ -f "$FIXTURE_ENV" ] || fail "phase 3: fixture env file not created"
MODE="$(stat -c '%a' "$FIXTURE_ENV")"
[ "$MODE" = "600" ] || fail "phase 3: fixture env mode is $MODE, expected 600"
# Ensure no prod-room arming in the fixture.
grep -q "RAG_HEALTH_ALLOW_PROD_ROOM" "$FIXTURE_ENV" && fail "phase 3: fixture arms RAG_HEALTH_ALLOW_PROD_ROOM (forbidden)"
echo "phase 3: fixture env created at $FIXTURE_ENV (mode 600, no real credential, no prod room)"

# Negative pre-leg: the harness REQUIRES --env-file; invoking WITHOUT it refuses rc=2.
EVIDENCE_NEG="$TMP/evidence-neg"
NEG_LOG="$TMP/neg.log"
timeout "$PROOF_TIMEOUT" "$PY" "$PROOF_SCRIPT" --evidence-dir "$EVIDENCE_NEG" > "$NEG_LOG" 2>&1
NEG_RC=$?
echo "phase 3: negative pre-leg (no --env-file) rc=$NEG_RC"
[ "$NEG_RC" -eq 2 ] || fail "phase 3: negative pre-leg expected rc=2 (usage error), got rc=$NEG_RC"
[ ! -e "$EVIDENCE_NEG/mutation-proof.json" ] || fail "phase 3: negative pre-leg wrote evidence (it must refuse before running)"

# Main proof run against the fixture.
EVIDENCE_DIR="$TMP/evidence"
PROOF_LOG="$TMP/proof.log"
timeout "$PROOF_TIMEOUT" "$PY" "$PROOF_SCRIPT" --env-file "$FIXTURE_ENV" --evidence-dir "$EVIDENCE_DIR" > "$PROOF_LOG" 2>&1
PROOF_RC=$?
cat "$PROOF_LOG"
[ "$PROOF_RC" -eq 0 ] || fail "phase 3: proof harness rc=$PROOF_RC"
# CONTRACT RECONCILIATION (test-side, 2026-12-23): the pre-fix row asserted the
# PRE-LEG-9 contract (7 leg lines, pass=7, proof_complete=True, 97 checks).
# The harness at origin/latest runs NINE legs; LEG 9 (the real send) is
# OPERATOR-GATED: exit-neutral BY DESIGN, loudly reported, and proof_complete
# stays False while it is undischarged ("the gate must never close on LEG 1-8
# alone").  The pack asserts the REAL shape and keeps every safety property;
# the no-send property is asserted, never weakened, and LEG 9 is never run.
LEG_LINES="$(grep -cE 'LEG [0-9].*->' "$PROOF_LOG" || true)"
[ "$LEG_LINES" -eq 9 ] || fail "phase 3: expected 9 leg lines, saw $LEG_LINES"
PASS_LINES="$(grep -cE 'LEG [0-9].*-> PASS' "$PROOF_LOG" || true)"
[ "$PASS_LINES" -eq 8 ] || fail "phase 3: expected 8 PASS leg lines (LEG 1-8), saw $PASS_LINES"
GATED_LINES="$(grep -cE 'LEG [0-9].*-> OPERATOR_GATED' "$PROOF_LOG" || true)"
[ "$GATED_LINES" -eq 1 ] || fail "phase 3: expected exactly 1 OPERATOR_GATED leg line (LEG 9), saw $GATED_LINES"
grep -q 'OPERATOR-GATED' "$PROOF_LOG" || fail "phase 3: missing loud OPERATOR-GATED line"
grep -Eq 'SUMMARY pass=8 fail=0 not_proven=0 safety=PASS proof_complete=False' "$PROOF_LOG" \
  || fail "phase 3: SUMMARY line is not pass=8 fail=0 not_proven=0 safety=PASS proof_complete=False"
echo "phase 3: reconciled contract: 9 legs = 8 harness legs PASS + LEG 9 operator_gated (not discharged, exit-neutral BY DESIGN); proof_complete=False BY DESIGN; the old 7-leg/pass=7/proof_complete=True/97-checks assertions were the STALE pre-LEG-9 contract"
echo "phase 3: proof harness OK (9 legs: 8 PASS + LEG 9 operator_gated; negative pre-leg rc=$NEG_RC)"

# ---------------------------------------------------------------- phase 4: the machine-readable evidence
[ -f "$EVIDENCE_DIR/mutation-proof.json" ] || fail "phase 4: evidence JSON not written"
"$PY" - "$EVIDENCE_DIR/mutation-proof.json" <<'PYEOF' || fail "phase 4: evidence assertions failed"
import json, sys
d = json.load(open(sys.argv[1]))
s = d["summary"]
assert s["total"] == 9, s
assert s["pass"] == 8 and s["fail"] == 0 and s["not_proven"] == 0, s
assert s["safety_ok"] is True, s
assert s["proof_complete"] is False, s          # BY DESIGN: LEG 9 undischarged
assert s["harness_complete"] is True, s
assert s["operator_gated_legs"] == [9], s
assert s["harness_leg_failed"] == [] and s["harness_leg_not_proven"] == [], s
legs = d["legs"]
assert len(legs) == 9, len(legs)
by_leg = {l["leg"]: l for l in legs}
assert sorted(by_leg) == list(range(1, 10)), sorted(by_leg)
assert all(by_leg[n]["status"] == "pass" for n in range(1, 9)), {n: by_leg[n]["status"] for n in range(1, 9)}
assert by_leg[9]["status"] == "operator_gated", by_leg[9]["status"]
assert by_leg[9]["operator_gated"] is True, by_leg[9]
# check-count FLOORS per leg (measured 2026-12-23): a FLOOR like MIN_UNIT_NODES —
# the harness may GROW, but a leg that silently LOST its checks trips this.
floors = {1: 39, 2: 4, 3: 8, 4: 9, 5: 6, 6: 4, 7: 27, 8: 8, 9: 0}
for n, floor in floors.items():
    got = len(by_leg[n]["checks"])
    assert got >= floor, (n, got, floor)
checks = sum(len(l["checks"]) for l in legs)
assert checks >= 105, checks
sf = d["safety"]
assert sf["real_notification_sent"] is False, sf
assert sf["capture_only_on_every_invocation"] is True, sf
assert sf["live_state_file_touched"] is False, sf
assert sf["live_capture_file_touched"] is False, sf
assert all(p.startswith("/tmp/") for p in sf["state_and_capture_files"]), sf["state_and_capture_files"]
print(f"phase 4: evidence OK (9 legs: 8 pass + LEG 9 operator_gated, {checks} checks, no notification sent, scratch confined to /tmp)")
PYEOF

# TYPED EXIT CONTRACT (2026-12-24, front-door ruling): 0 = full PASS (LEG 9 discharged —
# an operator act, NOT reachable by this pack) · 2 = LEGs 1-8 PASS + LEG 9 OPERATOR-PENDING
# (this pack's steady state: the PROOF is incomplete, the ROW is not) · 1 = a leg FAILED
# (the fail() helper above) · 124 = TIMEOUT.
echo "RESULT: PASS (legs 1-8 pass; LEG 9 operator-pending — proof incomplete, not failed; typed exit 2 = OPERATOR-PENDING, not the harness argparse rc-2)"
echo "LEG 9 operator-gated, 0 invocations — a disclosure, not a not-proven leg; summary.not_proven=0"
exit 2
