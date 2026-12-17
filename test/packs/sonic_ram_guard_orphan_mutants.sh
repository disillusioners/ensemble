#!/bin/bash
# sonic_ram_guard_orphan_mutants.sh — the SENSITIVITY pack for the ram-guard
# orphan-reclaim commission (ram-guard-orphan-reservations, tip 2aeeb9197).
#
# A green leg that cannot distinguish broken from working is not a pass.
# This pack proves the orphan-retire tests DISCRIMINATE:
#   leg 1  positive control  — the scoped 159-node suite GREEN with the mutant
#                              plugin loaded but INERT (the harness itself
#                              changes no behavior);
#   leg 2  mutant TTL        — the orphan TTL backstop DISABLED: its ONLY
#                              retire path (sweep Phase 3a) requires the
#                              liveness-clear gate to answer "no live payload",
#                              so _ttl_liveness_clear is forced to keep the
#                              paper forever ⇒ exactly the 2 TTL backstop
#                              nodes go RED.  (The CONSTANT mutation
#                              RAM_GUARD_ORPHAN_TTL_TICKS:=huge is NOT usable:
#                              the re-pinned leaks node re-imports the constant
#                              at CALL time and would drive range(huge) — an
#                              unbounded loop, observed as a pytest-timeout
#                              kill during pack bring-up.)
#   leg 3  mutant PROVEN-GONE— RAM_GUARD_PROVEN_GONE_TICKS := 10**9 (the
#                              tick-rate leg disabled) ⇒ exactly the 5 nodes
#                              that expect proven-gone retirement go RED;
#   leg 4  mutant DOUBLE     — _retire_record re-releases after clearing
#                              reservation_returned (the exactly-once guard
#                              broken) ⇒ every node that COUNTS release_grant
#                              calls goes RED (3: the orphan-race counter, the
#                              C2 raise-retry counter, the lock-interleaving
#                              per-iteration counter). release_grant is
#                              idempotent by ID, so every fleet==0 assertion
#                              elsewhere stays green.
#   leg 5  pre-existing pin  — the L4 refusal-envelope byte pin RED, the
#                              documented PRE-EXISTING failure (diff-empty
#                              errors.py/budget.py/pin over f7149382f..2aeeb9197;
#                              drift dated to ancestor e542593ae 2026-12-15,
#                              pin dated 9e2ab6965 2026-12-11). Attributed, not
#                              counted against the change.
#
# The mutants are RUNTIME MONKEYPATCHES (a pytest plugin generated into the
# gitignored .pytest-scratch) — ZERO tracked files are touched, nothing to
# restore, nothing to leak.
#
# Fences carried in-script (house pack style):
#   - the DB env is scrubbed PER VARIABLE (never `env -u POSTGRES_*` — bash
#     does not glob env names, the glob form is a silent no-op);
#   - ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 pinned EXPLICITLY (never
#     `env -u` on it — that strips the ambient guard and the boot sweep then
#     classifies LIVE processes as orphans and kills them);
#   - PYTHONDONTWRITEBYTECODE=1, ENSEMBLE_SELF_ENV=dev;
#   - the scratch root is INSIDE the repo's gitignored .pytest-scratch and is
#     PRUNED at pack end (front-door disk steer);
#   - a realpath import guard (import daemon must resolve under THIS tree);
#   - the dual-layer timeout: the caller wraps the pack in `timeout 300`; each
#     leg is internally capped at 240 s;
#   - GREEN-AT-ZERO IS A FAILURE: every leg must exercise the full 159-node
#     suite (or the 8-node pin file), and each mutant leg must red EXACTLY its
#     expected node set — a mutant that reds nothing, or reds the wrong nodes,
#     fails the pack.
#
# Interpreter: $REPO_ROOT/.venv/bin/python (this lane's tree symlinks the
# canonical venv); override with SONIC_PACK_PYTHON; FAIL LOUD otherwise.

set -uo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$REPO_ROOT"

PY="${SONIC_PACK_PYTHON:-$REPO_ROOT/.venv/bin/python}"
if [ ! -x "$PY" ]; then
    echo "ENV-SCRUB FAILURE: no interpreter at $PY (set SONIC_PACK_PYTHON)" >&2
    exit 78
fi

# ── per-variable DB scrub (never the glob form) ──────────────────────────────
unset POSTGRES_HOST
unset POSTGRES_DB
unset POSTGRES_USER
unset POSTGRES_PASSWORD
unset POSTGRES_PORT
unset DATABASE_URL_POSTGRES
export ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0
export PYTHONDONTWRITEBYTECODE=1
export ENSEMBLE_SELF_ENV=dev

# ── the import guard: `import daemon` must resolve under THIS tree ──────────
IMPORT_GUARD="$("$PY" -c "import daemon, os; print(os.path.realpath(os.path.dirname(daemon.__file__)))")"
if [ "$IMPORT_GUARD" != "$(realpath "$REPO_ROOT/daemon")" ]; then
    echo "IMPORT GUARD FAILURE: daemon resolved to $IMPORT_GUARD, not this tree" >&2
    exit 78
fi

SCRATCH="$REPO_ROOT/.pytest-scratch/sonic-orphan-mutants-$$"
mkdir -p "$SCRATCH"
trap 'rm -rf "$SCRATCH"' EXIT

# ── the mutant plugin (generated; pytest_collection_finish runs AFTER the
#    test modules imported their own copies of the constants, so the tests
#    keep the pristine loop bounds while the guard's call-time reads see the
#    mutated values) ────────────────────────────────────────────────────────
cat > "$SCRATCH/sonic_orphan_mutant_plugin.py" <<'PYEOF'
import os

_MUT = os.environ.get("SONIC_MUTANT", "none")


def pytest_collection_finish(session):
    # LAZY import: -p plugins load BEFORE the rootdir conftest inserts the
    # tree into sys.path, so the guard module is imported here (inside the
    # hook) instead of at plugin-module import time.  NOTE the hookspec
    # signature: pytest_collection_finish(session) — a `config` arg is
    # REFUSED at registration (PluginValidationError).
    import daemon.services.ram_guard.guard as guard

    if _MUT == "ttl":
        # the orphan TTL backstop disabled — its ONLY retire path (the
        # sweep's Phase 3a) requires this gate to answer "no live payload",
        # so forcing it False keeps the paper forever.  BOUNDED by design:
        # a constant mutation (RAM_GUARD_ORPHAN_TTL_TICKS := huge) would be
        # re-imported at CALL time by the re-pinned leaks node and inflate
        # its own tick loop to range(huge) — an unbounded loop.
        guard.RamGuard._ttl_liveness_clear = lambda self, record: False
    elif _MUT == "provengone":
        # the PROVEN-GONE tick-rate leg disabled — the orphan net's fast leg
        # can never accumulate its two consecutive observations.
        guard.RAM_GUARD_PROVEN_GONE_TICKS = 10 ** 9
    elif _MUT == "double":
        # the exactly-once guard broken: every retire re-releases after
        # clearing the flag (release_grant stays idempotent by ID, so only a
        # CALL-COUNTING observer can see the double release).
        original = guard.RamGuard._retire_record

        def _double_release(self, tracking_id, record):
            original(self, tracking_id, record)
            record.reservation_returned = False
            self._release_reservation_once(record)

        guard.RamGuard._retire_record = _double_release
    # _MUT == "none" -> the plugin is INERT (the positive control).
PYEOF

SCOPED="tests/unit/services/test_ram_guard_orphan_retire.py tests/unit/services/test_ram_guard_reservation_leaks.py tests/unit/services/test_ram_guard_reservation_ledger.py tests/unit/services/test_ram_guard_fix_cycle_c1.py tests/unit/services/test_ram_guard_guard.py"

# the mutant plugin is loaded EXPLICITLY (-p) and importable via PYTHONPATH.
export PYTHONPATH="$SCRATCH${PYTHONPATH:+:$PYTHONPATH}"
MUTANT_ARGS="-p sonic_orphan_mutant_plugin"

# ── expected red sets (exact node ids) ───────────────────────────────────────
cat > "$SCRATCH/expect-none.txt" <<'EOF'
EOF
cat > "$SCRATCH/expect-ttl.txt" <<'EOF'
tests/unit/services/test_ram_guard_orphan_retire.py::test_the_ttl_backstop_reclaims_a_dir_present_record_too
tests/unit/services/test_ram_guard_orphan_retire.py::test_the_ttl_backstop_reclaims_a_record_the_evidence_leg_cannot_prove_gone
EOF
cat > "$SCRATCH/expect-provengone.txt" <<'EOF'
tests/unit/services/test_ram_guard_orphan_retire.py::test_the_fast_exit_unit_is_retired_within_three_ticks
tests/unit/services/test_ram_guard_orphan_retire.py::test_the_orphan_shape_the_holders_ledger_shows_is_the_one_we_reclaim
tests/unit/services/test_ram_guard_orphan_retire.py::test_the_paper_is_returned_exactly_once_when_the_lane_races_the_leg
tests/unit/services/test_ram_guard_orphan_retire.py::test_the_proven_gone_retire_works_with_the_fence_off
tests/unit/services/test_ram_guard_reservation_leaks.py::TestTheUnitVanishRetirement::test_the_fence_off_gate_keeps_the_paper_and_the_record
EOF
cat > "$SCRATCH/expect-double.txt" <<'EOF'
tests/unit/services/test_ram_guard_orphan_retire.py::test_the_paper_is_returned_exactly_once_when_the_lane_races_the_leg
tests/unit/services/test_ram_guard_reservation_leaks.py::TestTheReleaseOrderDiscipline::test_a_raising_release_keeps_the_paper_and_a_retry_returns_it_once
tests/unit/services/test_ram_guard_reservation_leaks.py::TestTheRetireLockInterleaving::test_release_racing_the_tick_returns_the_paper_exactly_once
EOF

VERDICT="PASS"

run_scoped_leg() {
    local name="$1" expect_rc="$2" expect_passed="$3" expect_failed="$4"
    local rc=0
    SONIC_MUTANT="$name" timeout 240 ./scripts/run_tests_scrubbed.sh $SCOPED -q -p no:cacheprovider $MUTANT_ARGS -rf --basetemp="$SCRATCH/bt-$name" >"$SCRATCH/out-$name.log" 2>&1 || rc=$?
    if [ "$expect_rc" = "zero" ] && [ "$rc" -ne 0 ]; then
        echo "LEG $name: UNEXPECTED rc=$rc (expected green)"; VERDICT="FAIL"; return
    fi
    if [ "$expect_rc" = "nonzero" ] && [ "$rc" -eq 0 ]; then
        echo "LEG $name: rc=0 — the mutant went GREEN (no discriminating power)"; VERDICT="FAIL"; return
    fi
    grep -E '^FAILED ' "$SCRATCH/out-$name.log" | sed 's/^FAILED //' | sort > "$SCRATCH/actual-$name.txt"
    if diff -u "$SCRATCH/expect-$name.txt" "$SCRATCH/actual-$name.txt" > "$SCRATCH/diff-$name.txt"; then
        echo "LEG $name: red set EXACT (${expect_failed} failed, ${expect_passed} passed expected)"
    else
        echo "LEG $name: RED-SET MISMATCH:"; cat "$SCRATCH/diff-$name.txt"; VERDICT="FAIL"; return
    fi
    local p f
    p=$(grep -oE '[0-9]+ passed' "$SCRATCH/out-$name.log" | tail -1 | grep -oE '[0-9]+')
    f=$(grep -oE '[0-9]+ failed' "$SCRATCH/out-$name.log" | tail -1 | grep -oE '[0-9]+')
    p="${p:-0}"; f="${f:-0}"
    if [ "$p" -eq "$expect_passed" ] && [ "$f" -eq "$expect_failed" ]; then
        echo "LEG $name: counts OK (${f} failed / ${p} passed) — GREEN-AT-ZERO guard satisfied"
    else
        echo "LEG $name: COUNT MISMATCH (got ${f} failed / ${p} passed, want ${expect_failed}/${expect_passed})"; VERDICT="FAIL"
    fi
}

# ── leg 1: the positive control — plugin loaded, INERT, suite GREEN ─────────
run_scoped_leg none zero 159 0
# ── leg 2: the TTL backstop disabled ────────────────────────────────────────
run_scoped_leg ttl nonzero 157 2
# ── leg 3: the PROVEN-GONE leg disabled ─────────────────────────────────────
run_scoped_leg provengone nonzero 154 5
# ── leg 4: the exactly-once guard broken ────────────────────────────────────
run_scoped_leg double nonzero 156 3

# ── leg 5: the documented PRE-EXISTING red (the L4 refusal-envelope pin) ────
rc=0
SONIC_MUTANT=none timeout 240 ./scripts/run_tests_scrubbed.sh tests/unit/tools/test_git_refusal_envelope.py -q -p no:cacheprovider -rf --basetemp="$SCRATCH/bt-l4pin" >"$SCRATCH/out-l4pin.log" 2>&1 || rc=$?
if [ "$rc" -eq 0 ]; then
    echo "LEG l4pin: unexpectedly GREEN — the documented pre-existing red no longer reproduces (update the attribution)"; VERDICT="FAIL"
else
    if grep -q '^FAILED tests/unit/tools/test_git_refusal_envelope.py::test_l4_the_ram_guard_refusal_envelope_is_byte_unchanged' "$SCRATCH/out-l4pin.log"; then
        echo "LEG l4pin: the PRE-EXISTING red reproduced exactly (attributed: drift dated e542593ae 2026-12-15, ancestor of base; not counted against the change)"
    else
        echo "LEG l4pin: failed on an UNEXPECTED node — a NEW red in the pin file"; VERDICT="FAIL"
    fi
fi

echo "==================================="
if [ "$VERDICT" = "PASS" ]; then
    echo "RESULT: PASS — positive control green; 3 mutants red EXACTLY their expected sets; the pre-existing pin attributed"
else
    echo "RESULT: FAIL — see the leg lines above"
fi
exit 0
