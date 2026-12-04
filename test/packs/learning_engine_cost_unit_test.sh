#!/usr/bin/env bash
# Phase 3 — THE COST-SPINE GATE PACK (T3.8).
#
# ONE registered run that makes EVERY Phase 3 gate (G3.1..G3.10)
# falsifiable: one leg per gate (each printing its gate id), a REAL
# mutation leg per gate family (15 legs, each mutating a COPY inside
# the farm and proving the COPY was the one imported), the
# authoritative pytest leg (run TWICE — the two node counts must
# AGREE), the farm baseline leg (the farm's equivalence is MEASURED,
# not assumed) WITH the farm-ROOT REFUSAL's escape probe (a mutator
# aimed at an ESCAPING target must be REFUSED and the worktree's own
# file must be byte-identical afterwards), the naive-PYTHONPATH
# control (a wrong import resolution is DETECTED), the change-set
# containment check (with teeth), the PACKS.md registration assertion,
# the bare-invocation self-check and the secret-free scan over the
# pack's FULL captured output.
#
# N2: this pack deliberately omits `set -e` — the mutation legs capture
# EXPECTED non-zero RCs (a mutation leg that stays GREEN is a FAILURE of
# that leg, not a reason to abort the script). `set -u` stays.
set -u

PACK_NAME="learning_engine_cost_unit_test"
PACK_START=$SECONDS
echo "=== Test Pack: ${PACK_NAME} ==="

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/../.." && pwd)"
cd "$PROJECT_DIR" || { echo "RESULT: FAIL (cannot cd)"; exit 1; }

# B9 (headline): portable selection — env override > tree-local .venv.
# House shape: NO python3 fallback — a bare invocation FATAL-aborts with
# ONE remedy line BEFORE any leg runs (a silent python3 fallback produces
# obscure import failures instead of an actionable message).
if [ -n "${ENSEMBLE_PYTEST_BIN:-}" ] && [ -x "${ENSEMBLE_PYTEST_BIN}" ]; then
    PYTHON_BIN="$ENSEMBLE_PYTEST_BIN"
elif [ -x "$PROJECT_DIR/.venv/bin/python" ]; then
    PYTHON_BIN="$PROJECT_DIR/.venv/bin/python"
else
    echo "FATAL: no pytest interpreter — set ENSEMBLE_PYTEST_BIN=<canonical-venv>/bin/python or install $PROJECT_DIR/.venv" >&2
    exit 2
fi

# T-B1: fail LOUDLY with the REMEDY before any leg runs
if ! "$PYTHON_BIN" -c "import pytest, sqlalchemy" >/dev/null 2>&1; then
    echo "FATAL: $PYTHON_BIN lacks pytest/sqlalchemy — set ENSEMBLE_PYTEST_BIN=<canonical-venv>/bin/python (or install a tree-local .venv)" >&2
    exit 2
fi

# Every temporary artefact lives under ONE mktemp root, removed by the
# EXIT trap — a run leaves no residue behind.
#
# B3 (Phase-3 review blocker): the RUN LOG is the one artefact that must
# OUTLIVE the run — it is the evidence a verifier certifies, and the
# pre-B3 bytes destroyed it on EVERY exit (the trap removed $TMPM with
# the captured output inside; a certification attempt that died at a
# leg left NO surviving log at all). Before the trap removes the temp
# root it now COPIES the captured log to a stable path OUTSIDE the
# worktree (a retained file inside the tree would pollute the
# containment set and the packs dir). The copy is named
#   <pack sha256[:8]>-<UTC timestamp>-rc<rc>.log
# so the retained bytes name the exact bytes that produced them; the
# newest 5 logs of THIS pack are kept, older ones are pruned. This runs
# on EVERY exit path: rc 0, rc 1, and the killed-mid-run cases —
# TERM/INT/HUP are mapped to exits so the EXIT trap (and therefore the
# retention) still fires; an outer `timeout 600` kill lands here as
# rc 124 with the PARTIAL log retained (no verdict is invented for it).
TMPM="$(mktemp -d)"
RUNLOG_DIR="${P3_PACK_RUNLOG_DIR:-/home/nea/ensemble-p3-runlogs}"
PACK_SHA8="$(sha256sum "$SCRIPT_DIR/$(basename "${BASH_SOURCE[0]}")" 2>/dev/null | cut -c1-8)"
PACK_SHA8="${PACK_SHA8:-noshahash}"
cleanup() {
    local rc=$?
    # Force the asynchronous capture to drain BEFORE copying: the log
    # lags the output (Leg 32 documents the same lag and its sentinel).
    # Closing the capture's write ends makes `tee` see EOF, drain and
    # flush; the sentinel (echoed as the run's LAST line) is the drain
    # proof. A run killed mid-run never wrote the sentinel — the poll
    # then times out at ~2s and the PARTIAL log is retained anyway
    # (that is the case the retention exists for).
    exec 1>&- 2>&- 2>/dev/null
    local waited=0
    while [ "$waited" -lt 40 ]; do
        if grep -Fq "PACK_RUNLOG_SENTINEL_$$" "$PACK_LOG" 2>/dev/null; then
            break
        fi
        waited=$((waited + 1))
        sleep 0.05
    done
    exec 1>&9 2>&9
    if [ -s "$PACK_LOG" ]; then
        # House rule (F7 harness lesson): captured artefacts are written
        # PRIVATE — umask 077 scopes the retention dir/file to the
        # invoking user. The pack's own secret-scan leg proves the
        # captured bytes carry no key material.
        umask 077
        mkdir -p "$RUNLOG_DIR" 2>/dev/null
        local retain="$RUNLOG_DIR/${PACK_SHA8}-$(date -u +%Y%m%dT%H%M%SZ)-rc${rc}.log"
        # Atomic publish: copy to a dot-temp in the SAME dir, then rename,
        # so a half-written file can never masquerade as a retained log.
        if cp -f "$PACK_LOG" "$RUNLOG_DIR/.retain.$$.tmp" 2>/dev/null \
            && mv -f "$RUNLOG_DIR/.retain.$$.tmp" "$retain" 2>/dev/null \
            && [ -s "$retain" ]; then
            echo "PACK_RUNLOG_RETAINED: $retain (rc=$rc)"
            # Retention is bounded: keep the newest 5 logs of THIS pack
            # (its own sha8 prefix), prune older ones.
            command ls -1t "$RUNLOG_DIR/${PACK_SHA8}"-*.log 2>/dev/null \
                | tail -n +6 \
                | while IFS= read -r old; do rm -f -- "$old"; done
        else
            rm -f "$RUNLOG_DIR/.retain.$$.tmp" 2>/dev/null
            echo "PACK_RUNLOG_RETAIN: FAILED (rc=$rc) — the run log could NOT be retained at $RUNLOG_DIR"
        fi
        # If the capture was severed before the verdict reached the log
        # (Leg 32's force-drain fallback), the verdict still existed —
        # it went to the terminal only. Reconstruct it into the RETAINED
        # copy, explicitly labelled, from the run's own counters. A run
        # killed BEFORE the summary never reaches this branch
        # (SUMMARY_REACHED is unset), so a partial log is never given a
        # verdict it did not earn.
        if [ "${SUMMARY_REACHED:-0}" = "1" ] && ! grep -q '^RESULT:' "$retain" 2>/dev/null; then
            {
                echo "--- [B3 recovery] the capture was severed before the verdict reached the log;"
                echo "--- [B3 recovery] the verdict below is reconstructed from the run's counters at exit."
                echo "PASS=${PASSED} FAIL=${FAIL} SKIP=${SKIP}"
                if [ "$FAIL" -eq 0 ]; then
                    echo "RESULT: PASS"
                else
                    echo "RESULT: FAIL ($FAIL failures)"
                fi
            } >>"$retain"
            echo "PACK_RUNLOG_RECOVERY: the verdict was reconstructed (labelled) into $retain — the capture was severed before the summary"
        fi
    else
        echo "PACK_RUNLOG_RETAIN: FAILED (rc=$rc) — the captured run log is missing or empty"
    fi
    # The EXIT trap still removes the temp root — the retention is a
    # COPY out, not a reprieve for $TMPM.
    rm -rf "$TMPM"
}
trap cleanup EXIT
trap 'exit 124' TERM
trap 'exit 130' INT
trap 'exit 129' HUP

# SCRATCH HYGIENE: every pytest session in this pack writes its base temp
# UNDER the pack's OWN mktemp root (the one the EXIT trap removes), so the
# pack adds ZERO roots to the shared /tmp/pytest-of-nea. pytest CREATES the
# basetemp itself (its parent, $TMPM, already exists). ONE shared value:
# pytest wipes the basetemp at the START of every session, so the pack's
# peak scratch footprint is ONE session, not thirty.
PYTEST_BASETEMP="$TMPM/pytest"

# The pack's OWN output is captured so the secret-free leg can grep it
# for the fixture's distinctive fake-key substring (which must be ABSENT).
#
# fd 9 preserves the ORIGINAL stdout: the final scan may close the
# capture's write ends to force `tee` to drain, then restores fd 1/2 from
# fd 9 so the verdict still reaches the terminal.
PACK_LOG="$TMPM/pack_output.txt"
exec 9>&1
exec > >(tee "$PACK_LOG") 2>&1

FAIL=0
SKIP=0
PASSED=0
pass() { echo "  PASS: $1"; PASSED=$((PASSED + 1)); }
fail() { echo "  FAIL: $1"; FAIL=$((FAIL + 1)); }
# a SKIP is surfaced in the final verdict — never a silent PASS and never
# counted as a green containment check.
skip() { echo "  SKIP: $1"; SKIP=$((SKIP + 1)); }
note() { echo "  NOTE: $1"; }

# N2 crash guard: distinguish an EXPECTED assertion RED (the leg's own
# assertion failing on the mutated behaviour) from a HARNESS CRASH
# (ImportError / ModuleNotFoundError / SyntaxError / NameError — i.e. the
# mutated module did not even load). The guard FAILS the leg on a harness
# crash and accepts the expected assertion RED.
guard_crash() {
    local out="$1" leg="$2"
    if grep -qE "ModuleNotFoundError|ImportError|SyntaxError|NameError" "$out"; then
        fail "$leg harness crash (import/syntax/name) - not a valid RED"
        return 1
    fi
    return 0
}

# N2: per-variable POSTGRES_* scrub for every hermetic leg. NEVER
# `env -u POSTGRES_*` — bash does not glob env names, so that idiom
# silently unsets NOTHING.
PGSCRUB=(env -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_HOST -u POSTGRES_PORT -u POSTGRES_URL -u DATABASE_URL -u PGHOST -u PGPORT -u PGDATABASE -u PGUSER -u PGPASSWORD)

# The commit Phase 3 started from (the containment base).
LANE_BASE=07ca3dc40e55c781215a03dd4b197e28c11653ad

# The Phase-2 commit (the PRE-Phase-3 tree) — the pre-existence proof
# for the foreign-lane pin the adjudication file carries.
PHASE2_COMMIT=07ca3dc40e55c781215a03dd4b197e28c11653ad

# The EIGHT Phase-3 test files under tests/unit/services/learning_engine/
# (the gate-to-file map names seven of them; test_m1_sites.py carries
# G3.2's "exactly ELEVEN sites and exactly ELEVEN labels, one-to-one"
# pin, so it is in scope too).
LE_DIR="tests/unit/services/learning_engine"
P3_TESTS=(
    "$LE_DIR/test_m1_ledger.py"
    "$LE_DIR/test_m1_hot_path.py"
    "$LE_DIR/test_m1_sink.py"
    "$LE_DIR/test_m1_shutdown.py"
    "$LE_DIR/test_m1_sites.py"
    "$LE_DIR/test_lane_rollup.py"
    "$LE_DIR/test_threshold.py"
    "$LE_DIR/test_cost_publish.py"
)

# The authoritative scope = the eight Phase-3 files + G3.9's settings
# resolution file (the pin the gate names). The adjudication file is NOT
# in the authoritative scope: it carries a FOREIGN lane's containment pin
# that is RED on this branch for a reason that predates Phase 3 (see the
# G3.7 leg, which proves the pre-existence).
AUTH_SCOPE=(
    "${P3_TESTS[@]}"
    "tests/test_settings_resolution.py"
)

# ---------------------------------------------------------------------------
# The FARM: REAL COPIES of the Phase-3 subject modules plus SYMLINKS for
# the rest of `daemon/`. The mutated copy therefore shadows the
# worktree's — and the leg PROVES it (see the proof plugin).
#
# The farm is built ONCE; each leg restores the PRISTINE copies into it
# and then mutates those copies, so the per-leg cost is a small copy
# rather than a fresh symlink farm.
#
# The farm SYMLINKS every NON-target `daemon/` entry, so the LAYOUT
# alone is NOT the guarantee: EVERY mutator resolves its target with
# os.path.realpath and REFUSES (loud, non-zero) any target that does
# not resolve INSIDE the farm root (farm_refuse_escape).  That refusal
# is the STRUCTURAL guard - a future target added carelessly still
# cannot write through a symlink into the worktree.
# ---------------------------------------------------------------------------
cat >"$TMPM/build_farm.py" <<'PYEOF'
"""Build the FARM: REAL COPIES of the Phase-3 subject modules plus
SYMLINKS for the rest of ``daemon/``.

Usage:  build_farm.py <farm_dir> <project_dir> <target> [<target> ...]

A ``target`` is a path relative to ``daemon/``.  A target that names a
DIRECTORY is copied whole; a target that names a FILE is copied as one
REAL file.  Every ancestor directory of a target is materialised as a
REAL directory (so the copy is reachable) and every other entry under
``daemon/`` is a SYMLINK to the worktree's entry.

ISOLATION (the 2026-12-04 incident) rests on TWO independent parts:

(1) LAYOUT - a DIRECTORY target is copied WHOLE, so every file under it
    is a REAL file in the farm.  A farm that symlinked the files INSIDE
    a declared directory let a mutator write THROUGH the symlink into
    the worktree (the incident corrupted the worktree's own
    daemon/repositories/llm_token_ledger/models.py).  Every DECLARED
    mutation target is therefore a real file inside the farm.

(2) THE GUARD - the structural one.  Every mutator resolves its target
    with os.path.realpath and REFUSES (loud, non-zero) any target that
    does not resolve INSIDE the farm root.  A target that is not a
    declared one - or a declared one that a future change turns into a
    symlink - still cannot write through into the worktree.

This farm symlinks every NON-target entry of ``daemon/`` (api.py,
graph.py, compaction.py, manager.py, config.py, tools/, migrations/,
...).  That layout is safe ONLY because of (2): the GUARD, not the
layout, is what makes a farm mutation unreachable to the worktree.

``daemon/services/__init__.py`` is a STUB inside the farm (the real one
costs seconds of import time PER pytest invocation).
"""

from __future__ import annotations

import os
import shutil
import sys

STUB = '''"""FARM STUB - the mutation legs' ``daemon.services`` package initializer.

The real ``daemon/services/__init__.py`` imports the worker pool, the
instance lifecycle, the messaging bridge and ~40 exported symbols -
seconds of import time PER pytest invocation.  The farm's equivalence is
not assumed: the pack runs a BASELINE leg on the pristine farm and
requires the targeted nodes GREEN there.  The worktree's own
``daemon/services/__init__.py`` is untouched.
"""

__all__ = []
'''


def main() -> int:
    if len(sys.argv) < 3:
        print("usage: build_farm.py <farm_dir> <project_dir> <target>...", file=sys.stderr)
        return 2
    farm = os.path.abspath(sys.argv[1])
    project = os.path.abspath(sys.argv[2])
    targets = [t.strip("/") for t in sys.argv[3:] if t.strip("/")]

    src_root = os.path.join(project, "daemon")
    dst_root = os.path.join(farm, "daemon")

    real_dirs = set()
    real_files = set()
    for target in targets:
        parts = target.split("/")
        for index in range(1, len(parts)):
            real_dirs.add("/".join(parts[:index]))
        if os.path.isdir(os.path.join(src_root, target)):
            real_dirs.add(target)
        else:
            real_files.add(target)

    if os.path.exists(farm):
        shutil.rmtree(farm)
    os.makedirs(dst_root)

    def copy_file(src, dst):
        shutil.copy2(src, dst)

    def copy_tree(src, dst):
        os.makedirs(dst, exist_ok=True)
        for name in sorted(os.listdir(src)):
            if name == "__pycache__":
                continue
            s = os.path.join(src, name)
            d = os.path.join(dst, name)
            if os.path.isdir(s):
                copy_tree(s, d)
            else:
                copy_file(s, d)

    def walk(rel):
        src_dir = os.path.join(src_root, rel) if rel else src_root
        dst_dir = os.path.join(dst_root, rel) if rel else dst_root
        os.makedirs(dst_dir, exist_ok=True)
        for name in sorted(os.listdir(src_dir)):
            if name == "__pycache__":
                continue
            child_rel = "%s/%s" % (rel, name) if rel else name
            src = os.path.join(src_dir, name)
            dst = os.path.join(dst_dir, name)
            if os.path.isdir(src) and not os.path.islink(src):
                if child_rel in real_dirs:
                    # A declared DIRECTORY target is COPIED WHOLE: every
                    # file under it is a REAL file in the farm.  Recursing
                    # here and symlinking the files is what let a mutator
                    # write THROUGH a farm symlink into the worktree (the
                    # 2026-12-04 incident).
                    copy_tree(src, dst)
                else:
                    os.symlink(src, dst)
            elif child_rel in real_files:
                copy_file(src, dst)
            else:
                os.symlink(src, dst)

    walk("")

    services_init = os.path.join(dst_root, "services", "__init__.py")
    if os.path.isdir(os.path.dirname(services_init)):
        if os.path.islink(services_init):
            os.unlink(services_init)
        with open(services_init, "w", encoding="utf-8") as handle:
            handle.write(STUB)

    print("FARM_BUILT: %s" % farm)
    for target in sorted(real_dirs | real_files):
        print("FARM_REAL: daemon/%s" % target)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
PYEOF

# Restore the PRISTINE copies into the farm.
#
# `cp -rL` (DEREFERENCE), never a bare `cp -r`: `cp -r` PRESERVES a
# symlink it finds inside the SOURCE tree, so a symlink inside a
# declared target would be copied INTO the farm AS a symlink - silently
# reopening the hole the farm-root refusal closes.  `-L` copies the
# CONTENT, so the farm's copy is always a real file.  The single-file
# copies carry `-L` for the same reason (a plain `cp` already
# dereferences a command-line symlink; `-L` says so explicitly).
restore_package() {
    local farm="$1"
    rm -rf "$farm/daemon/services/learning_engine"
    cp -rL "$PROJECT_DIR"/daemon/services/learning_engine "$farm/daemon/services/learning_engine" || return 1
    rm -rf "$farm/daemon/services/learning_engine/__pycache__"
    rm -rf "$farm/daemon/repositories/llm_token_ledger"
    cp -rL "$PROJECT_DIR"/daemon/repositories/llm_token_ledger "$farm/daemon/repositories/llm_token_ledger" || return 1
    rm -rf "$farm/daemon/repositories/llm_token_ledger/__pycache__"
    cp -L "$PROJECT_DIR"/daemon/services/metrics_query/wiring/learning_engine_cost.py "$farm/daemon/services/metrics_query/wiring/learning_engine_cost.py" || return 1
    cp -L "$PROJECT_DIR"/daemon/services/metrics_query/wiring/adjudication.py "$farm/daemon/services/metrics_query/wiring/adjudication.py" || return 1
    cp -L "$PROJECT_DIR"/daemon/services/engine/metrics.py "$farm/daemon/services/engine/metrics.py" || return 1
    cp -L "$PROJECT_DIR"/daemon/services/settings_service.py "$farm/daemon/services/settings_service.py" || return 1
    return 0
}

# ---------------------------------------------------------------------------
# The FARM-ROOT REFUSAL (the structural guard).
#
# EVERY mutator passes its target through this guard BEFORE it writes.  The
# target is resolved with os.path.realpath and REFUSED - loudly, with a
# non-zero rc - unless it resolves INSIDE the farm root.  A target that
# escapes the farm (through a symlink, or through any future target added
# carelessly) is therefore REFUSED, so a farm mutation can never reach the
# worktree.  The guard does NOT depend on the farm's layout being right.
# ---------------------------------------------------------------------------
farm_refuse_escape() {
    local farm="$1"
    local target="$2"
    "$PYTHON_BIN" - "$farm" "$target" <<'PYEOF'
import os
import sys

farm, target = sys.argv[1], sys.argv[2]
farm_real = os.path.realpath(farm)
target_real = os.path.realpath(target)
if target_real != farm_real and not target_real.startswith(farm_real + os.sep):
    sys.stderr.write(
        "FARM GUARD: REFUSING to write outside the farm root: %s -> %s (farm root: %s)\n"
        % (target, target_real, farm_real))
    raise SystemExit(3)
PYEOF
}

# The in-process proof plugin. It imports the module under mutation INSIDE
# the pytest process and records where it resolved — in a FILE (immune to
# pytest's stdout capture) and on stdout. Without this, a mutation leg can
# silently test the UNMUTATED module (pytest's collection root shadows
# PYTHONPATH) — the leg then proves nothing.
cat >"$TMPM/prove_plugin.py" <<'PYEOF'
"""In-process proof that the MUTATED copy was the one imported."""
import os

EXPECTED = os.environ.get("LE_MUT_EXPECTED_PREFIX", "")
MODE = os.environ.get("LE_MUT_MODE", "module")
PROOF_FILE = os.environ.get("LE_MUT_PROOF_FILE", "")
LINES = []


def _emit(line):
    LINES.append(line)
    print(line)
    if PROOF_FILE:
        try:
            with open(PROOF_FILE, "w", encoding="utf-8") as handle:
                handle.write("\n".join(LINES) + "\n")
        except OSError:
            pass


def _under(path, prefix):
    try:
        real = os.path.realpath(str(path))
        root = os.path.realpath(str(prefix))
        return real == root or real.startswith(root + os.sep)
    except Exception:
        return False


try:
    if MODE == "module":
        import importlib

        module = importlib.import_module(os.environ["LE_MUT_MODULE"])
        path = getattr(module, "__file__", "") or ""
        _emit("MUTATED_COPY_FILE: %s" % os.path.realpath(path))
        _emit("MUTATED_COPY_PROOF: %s" % ("OK" if _under(path, EXPECTED) else "FAIL"))
except Exception as exc:  # noqa: BLE001 - the proof reports, it never hides
    _emit("MUTATED_COPY_PROOF: FAIL (import error: %s)" % type(exc).__name__)
PYEOF

# ---------------------------------------------------------------------------
# The mutators: ONE deterministic edit per leg, applied to the farm's COPY
# of the module. Each asserts its anchor is present (a missing anchor is a
# harness error, never a silent no-op). Every mutation is MINIMAL and
# TARGETED — the leaf of the cited arm, never an above-branch guard.
# ---------------------------------------------------------------------------
mutate_g3_1_table_name() {
    farm_refuse_escape "$1" "$1/daemon/repositories/llm_token_ledger/models.py" || return $?
    "$PYTHON_BIN" - "$1/daemon/repositories/llm_token_ledger/models.py" <<'PYEOF'
import sys
path = sys.argv[1]
text = open(path, encoding="utf-8").read()
old = "    __tablename__ = M1_TABLE_NAME"
new = '    __tablename__ = "llm_token_ledger_MUTATED"'
if old not in text:
    raise SystemExit("anchor not found: %r" % old)
open(path, "w", encoding="utf-8").write(text.replace(old, new, 1))
PYEOF
}

mutate_g3_1_columns() {
    farm_refuse_escape "$1" "$1/daemon/services/learning_engine/m1_schema.py" || return $?
    "$PYTHON_BIN" - "$1/daemon/services/learning_engine/m1_schema.py" <<'PYEOF'
import sys
path = sys.argv[1]
text = open(path, encoding="utf-8").read()
old = '    "model",\n    "input_tokens",'
new = '    "model_MUTATED",\n    "input_tokens",'
if old not in text:
    raise SystemExit("anchor not found: %r" % old)
open(path, "w", encoding="utf-8").write(text.replace(old, new, 1))
PYEOF
}

mutate_g3_2_unknown_site() {
    farm_refuse_escape "$1" "$1/daemon/services/learning_engine/m1_sink.py" || return $?
    "$PYTHON_BIN" - "$1/daemon/services/learning_engine/m1_sink.py" <<'PYEOF'
import sys
path = sys.argv[1]
text = open(path, encoding="utf-8").read()
old = "        if site not in SITE_LABELS:"
new = "        if False:  # MUTATED: the closed-vocabulary check is disabled"
if old not in text:
    raise SystemExit("anchor not found: %r" % old)
open(path, "w", encoding="utf-8").write(text.replace(old, new, 1))
PYEOF
}

mutate_g3_2_requeue() {
    farm_refuse_escape "$1" "$1/daemon/services/learning_engine/m1_sink.py" || return $?
    "$PYTHON_BIN" - "$1/daemon/services/learning_engine/m1_sink.py" <<'PYEOF'
import sys
path = sys.argv[1]
text = open(path, encoding="utf-8").read()
old = "        if retries >= 1:"
new = "        if False:  # MUTATED: re-enqueue forever (the ONE bound is dropped)"
if old not in text:
    raise SystemExit("anchor not found: %r" % old)
open(path, "w", encoding="utf-8").write(text.replace(old, new, 1))
PYEOF
}

mutate_g3_2_final_flush() {
    farm_refuse_escape "$1" "$1/daemon/services/learning_engine/m1_sink.py" || return $?
    "$PYTHON_BIN" - "$1/daemon/services/learning_engine/m1_sink.py" <<'PYEOF'
import sys
path = sys.argv[1]
text = open(path, encoding="utf-8").read()
old = "    buffered = _drain_queue(q)"
new = "    buffered = []  # MUTATED: the final flush takes nothing"
if old not in text:
    raise SystemExit("anchor not found: %r" % old)
open(path, "w", encoding="utf-8").write(text.replace(old, new, 1))
PYEOF
}

mutate_b1_2_refold_extras() {
    farm_refuse_escape "$1" "$1/daemon/services/learning_engine/m1_sink.py" || return $?
    "$PYTHON_BIN" - "$1/daemon/services/learning_engine/m1_sink.py" <<'PYEOF'
import sys
path = sys.argv[1]
text = open(path, encoding="utf-8").read()
old = "        return sum(_counters.get(label, 0) for label in DROP_LABELS)"
new = "        return sum(_counters.get(label, 0) for label in (*DROP_LABELS, SINK_ERROR_LABEL, UNKNOWN_SITE_LABEL))"
if old not in text:
    raise SystemExit("anchor not found: %r" % old)
open(path, "w", encoding="utf-8").write(text.replace(old, new, 1))
PYEOF
}

# B1.3 — the SHARP requirement: a fold THROUGH A POLICY LABEL. B1.2 folds
# the two DECLARED EXTRAS and is BLIND to this shape: the late arrival
# goes back under ``drainer_dead`` — a POLICY label that counts the ROWS
# a dead drainer was holding — so the call is counted as a lost row and
# ``drop_total()`` sums a call as a row loss (the masking defect). The
# sibling's own node names this revert: restoring ``_count("drainer_dead",
# 1)`` in the ``_stopped`` branch must RED it with ``drainer_dead ==
# before + 1`` and ``drop_total() == before_drop + 1``.
mutate_b1_3_policy_label_refold() {
    farm_refuse_escape "$1" "$1/daemon/services/learning_engine/m1_sink.py" || return $?
    "$PYTHON_BIN" - "$1/daemon/services/learning_engine/m1_sink.py" <<'PYEOF'
import sys
path = sys.argv[1]
text = open(path, encoding="utf-8").read()
old = "        _count(LATE_ARRIVAL_LABEL)"
new = '        _count("drainer_dead", 1)'
if old not in text:
    raise SystemExit("anchor not found: %r" % old)
open(path, "w", encoding="utf-8").write(text.replace(old, new, 1))
PYEOF
}

# B2 — the 5 s JOIN bound is falsifiable. The live-tracking bound alone
# cannot redden (``elapsed`` scales WITH the mutated constant), so the
# tripwire is the DESIGNED-BUDGET pin: ``QUIESCE_TIMEOUT_S (1.0) +
# JOIN_TIMEOUT_S (5.0) == 6.0`` BY DESIGN. Doubling the join bound to
# 10.0 must RED that pin with ``(1.0, 10.0)``.
mutate_b2_join_timeout_doubled() {
    farm_refuse_escape "$1" "$1/daemon/services/learning_engine/m1_sink.py" || return $?
    "$PYTHON_BIN" - "$1/daemon/services/learning_engine/m1_sink.py" <<'PYEOF'
import sys
path = sys.argv[1]
text = open(path, encoding="utf-8").read()
old = "JOIN_TIMEOUT_S = 5.0"
new = "JOIN_TIMEOUT_S = 10.0"
if old not in text:
    raise SystemExit("anchor not found: %r" % old)
open(path, "w", encoding="utf-8").write(text.replace(old, new, 1))
PYEOF
}

mutate_w8_completeness_pin() {
    farm_refuse_escape "$1" "$1/daemon/services/learning_engine/m1_schema.py" || return $?
    "$PYTHON_BIN" - "$1/daemon/services/learning_engine/m1_schema.py" <<'PYEOF'
import sys
path = sys.argv[1]
lines = open(path, encoding="utf-8").read().splitlines(keepends=True)
out = []
removed = 0
for line in lines:
    if removed == 0 and line.strip() == '"dispatch",':
        removed = 1
        continue
    out.append(line)
if removed != 1:
    raise SystemExit("anchor not found: dispatch label line")
open(path, "w", encoding="utf-8").write("".join(out))
PYEOF
}


mutate_g3_3_coverage() {
    farm_refuse_escape "$1" "$1/daemon/services/learning_engine/lane_rollup.py" || return $?
    "$PYTHON_BIN" - "$1/daemon/services/learning_engine/lane_rollup.py" <<'PYEOF'
import sys
path = sys.argv[1]
text = open(path, encoding="utf-8").read()
old = 'COVERAGE_LOWER_BOUND = "LOWER BOUND"'
new = 'COVERAGE_LOWER_BOUND = "complete"'
if old not in text:
    raise SystemExit("anchor not found: %r" % old)
open(path, "w", encoding="utf-8").write(text.replace(old, new, 1))
PYEOF
}

mutate_g3_3_sum() {
    farm_refuse_escape "$1" "$1/daemon/services/learning_engine/lane_rollup.py" || return $?
    "$PYTHON_BIN" - "$1/daemon/services/learning_engine/lane_rollup.py" <<'PYEOF'
import sys
path = sys.argv[1]
text = open(path, encoding="utf-8").read()
old = '    " SUM(l.total_tokens) AS tokens,"'
new = '    " SUM(l.input_tokens) AS tokens,"'
if old not in text:
    raise SystemExit("anchor not found: %r" % old)
open(path, "w", encoding="utf-8").write(text.replace(old, new, 1))
PYEOF
}

mutate_g3_4_edge() {
    farm_refuse_escape "$1" "$1/daemon/services/learning_engine/lane_rollup.py" || return $?
    "$PYTHON_BIN" - "$1/daemon/services/learning_engine/lane_rollup.py" <<'PYEOF'
import sys
path = sys.argv[1]
text = open(path, encoding="utf-8").read()
old = '    " SELECT c.id FROM instances c JOIN lane ON c.parent_id = lane.id"'
new = '    " SELECT c.id FROM instances c JOIN lane ON c.id = lane.id"'
if old not in text:
    raise SystemExit("anchor not found: %r" % old)
open(path, "w", encoding="utf-8").write(text.replace(old, new, 1))
PYEOF
}

mutate_g3_5_predicate() {
    farm_refuse_escape "$1" "$1/daemon/services/learning_engine/threshold.py" || return $?
    "$PYTHON_BIN" - "$1/daemon/services/learning_engine/threshold.py" <<'PYEOF'
import sys
path = sys.argv[1]
text = open(path, encoding="utf-8").read()
old = "    return (threshold > 0) and (batch_tokens >= threshold)"
new = "    return (threshold >= 0) and (batch_tokens >= threshold)  # MUTATED"
if old not in text:
    raise SystemExit("anchor not found: %r" % old)
open(path, "w", encoding="utf-8").write(text.replace(old, new, 1))
PYEOF
}

mutate_g3_5_cap_reason() {
    farm_refuse_escape "$1" "$1/daemon/services/learning_engine/threshold.py" || return $?
    "$PYTHON_BIN" - "$1/daemon/services/learning_engine/threshold.py" <<'PYEOF'
import sys
path = sys.argv[1]
text = open(path, encoding="utf-8").read()
old = 'REASON_GROUP_CAP = "group_exceeds_batch_cap"'
new = 'REASON_GROUP_CAP = "group_exceeds_batch_cap_MUTATED"'
if old not in text:
    raise SystemExit("anchor not found: %r" % old)
open(path, "w", encoding="utf-8").write(text.replace(old, new, 1))
PYEOF
}

mutate_g3_6_gate_read() {
    farm_refuse_escape "$1" "$1/daemon/services/metrics_query/wiring/learning_engine_cost.py" || return $?
    "$PYTHON_BIN" - "$1/daemon/services/metrics_query/wiring/learning_engine_cost.py" <<'PYEOF'
import sys
path = sys.argv[1]
text = open(path, encoding="utf-8").read()
old = (
    "    sources = current_sources()\n"
    "    if not sources.dsn:\n"
    "        return\n"
)
new = (
    "    from daemon.services.metrics_gate import metrics_enabled\n"
    "    if not metrics_enabled():\n"
    "        return  # MUTATED: the adapter grew a gate read (G3.6 forbids it)\n"
    "    sources = current_sources()\n"
    "    if not sources.dsn:\n"
    "        return\n"
)
if old not in text:
    raise SystemExit("anchor not found: the adapter's source resolution")
open(path, "w", encoding="utf-8").write(text.replace(old, new, 1))
PYEOF
}

mutate_g3_7_census() {
    farm_refuse_escape "$1" "$1/daemon/services/metrics_query/wiring/adjudication.py" || return $?
    "$PYTHON_BIN" - "$1/daemon/services/metrics_query/wiring/adjudication.py" <<'PYEOF'
import sys
path = sys.argv[1]
text = open(path, encoding="utf-8").read()
old = (
    '    "learning_engine_cost": (\n'
    '        "IN",\n'
    '        "llm_token_ledger (the M1 token ledger) + "\n'
    '        "daemon/services/metrics_query/wiring/learning_engine_cost.py::"\n'
    '        "adapt_learning_engine_cost (the PULL adapter over "\n'
    '        "daemon/services/learning_engine/lane_rollup.py)",\n'
    '    ),\n'
)
if old not in text:
    raise SystemExit("anchor not found: the learning_engine_cost verdict row")
open(path, "w", encoding="utf-8").write(text.replace(old, "", 1))
PYEOF
}

mutate_g3_8_cut_set() {
    farm_refuse_escape "$1" "$1/daemon/services/learning_engine/lane_rollup.py" || return $?
    "$PYTHON_BIN" - "$1/daemon/services/learning_engine/lane_rollup.py" <<'PYEOF'
import sys
path = sys.argv[1]
text = open(path, encoding="utf-8").read()
old = (
    '        out[str(site)] = {\n'
    '            "ledger_rows": _as_int(row.get("ledger_rows")),'
)
new = (
    '        out[str(site)] = {\n'
    '            "rows_cut_by_budget": 0,\n'
    '            "ledger_rows": _as_int(row.get("ledger_rows")),'
)
if old not in text:
    raise SystemExit("anchor not found: the per-site totals mapping")
open(path, "w", encoding="utf-8").write(text.replace(old, new, 1))
PYEOF
}

mutate_g3_9_key() {
    farm_refuse_escape "$1" "$1/daemon/services/settings_service.py" || return $?
    "$PYTHON_BIN" - "$1/daemon/services/settings_service.py" <<'PYEOF'
import sys
path = sys.argv[1]
lines = open(path, encoding="utf-8").read().splitlines(keepends=True)
anchor = '    "limits.learning_engine_token_budget_per_batch": ManagedKeySpec('
start = -1
for index, line in enumerate(lines):
    if line.rstrip("\n") == anchor:
        start = index
        break
if start < 0:
    raise SystemExit("anchor not found: the MANAGED_KEYS entry for the threshold key")
end = -1
for index in range(start + 1, len(lines)):
    if lines[index].rstrip("\n") == "    ),":
        end = index
        break
if end < 0:
    raise SystemExit("anchor not found: the MANAGED_KEYS entry's closing line")
del lines[start:end + 1]
open(path, "w", encoding="utf-8").write("".join(lines))
PYEOF
}

mutate_g3_10_comment() {
    farm_refuse_escape "$1" "$1/daemon/services/engine/metrics.py" || return $?
    "$PYTHON_BIN" - "$1/daemon/services/engine/metrics.py" <<'PYEOF'
import sys
path = sys.argv[1]
text = open(path, encoding="utf-8").read()
old = "This module registers no family."
new = "This module registers no family. P6 owns the family ceremony."
if old not in text:
    raise SystemExit("anchor not found: %r" % old)
open(path, "w", encoding="utf-8").write(text.replace(old, new, 1))
PYEOF
}

# ---------------------------------------------------------------------------
# The mutation leg: restore the PRISTINE copy into the farm, mutate ONE
# file, run ONLY the targeted node(s), PROVE the mutated copy was
# imported, and require a genuine RED (pytest rc == 1 with an "N failed"
# summary).
# ---------------------------------------------------------------------------
run_mutation_leg() {
    local leg="$1" gate="$2" module="$3" node="$4" mutator="$5" desc="$6"
    local confcut="${7:-$FARM_CONFCUT}"
    local farm="$FARM"
    local out="$TMPM/$leg.out"
    local proof="$TMPM/$leg.proof"
    echo "--- mutation leg $leg ($gate): $desc ---"
    rm -f "$proof"
    if ! restore_package "$farm"; then
        fail "$leg: the pristine package could not be restored into the farm"
        return
    fi
    if ! "$mutator" "$farm"; then
        fail "$leg: the mutation edit did not apply (anchor missing)"
        return
    fi
    local rc=0
    (
        cd "$farm" || exit 97
        "${PGSCRUB[@]}" \
            PYTHONPATH="$TMPM:$farm:$PROJECT_DIR" \
            PYTHONDONTWRITEBYTECODE=1 \
            LE_MUT_MODE=module \
            LE_MUT_MODULE="$module" \
            LE_MUT_EXPECTED_PREFIX="$farm" \
            LE_MUT_PROOF_FILE="$proof" \
            timeout 180 "$PYTHON_BIN" -m pytest \
                "$PROJECT_DIR/$node" \
                --override-ini="addopts=" --tb=line -q \
                -p no:cacheprovider --import-mode=importlib \
                --confcutdir="$confcut" \
                -p prove_plugin --basetemp="$PYTEST_BASETEMP"
    ) >"$out" 2>&1
    rc=$?
    if ! grep -q "MUTATED_COPY_PROOF: OK" "$proof" 2>/dev/null; then
        fail "$leg: the MUTATED copy was NOT the one imported (proof failed)"
        grep -E "MUTATED_COPY_(FILE|PROOF)" "$out" 2>/dev/null | sed 's/^/    /'
        return
    fi
    grep -E "MUTATED_COPY_FILE:" "$proof" | sed 's/^/    /'
    if ! guard_crash "$out" "$leg"; then
        return
    fi
    if [ "$rc" -ne 1 ]; then
        fail "$leg: expected a genuine RED (pytest rc=1), got rc=$rc"
        tail -5 "$out" | sed 's/^/    /'
        return
    fi
    if ! grep -qE "[0-9]+ failed" "$out"; then
        fail "$leg: rc=1 but no 'N failed' summary - not a valid RED"
        tail -5 "$out" | sed 's/^/    /'
        return
    fi
    RED_COUNT="$(grep -oE "[0-9]+ failed" "$out" | head -1 | grep -oE "[0-9]+" | head -1)"
    pass "$leg ($gate): ${RED_COUNT} node(s) went RED on the MUTATED copy (rc=1)"
}

# A helper that runs a set of pytest nodes against the WORKTREE (the
# authoritative legs) and reports the node count + rc.
run_nodes() {
    local outfile="$1"
    shift
    local rc=0
    (
        cd "$PROJECT_DIR" || exit 97
        "${PGSCRUB[@]}" PYTHONDONTWRITEBYTECODE=1 \
            timeout 300 "$PYTHON_BIN" -m pytest "$@" \
            --override-ini="addopts=" --tb=short -q -p no:cacheprovider --basetemp="$PYTEST_BASETEMP"
    ) >"$outfile" 2>&1
    rc=$?
    return $rc
}

# ===========================================================================
# Leg 1 — the AUTHORITATIVE pytest leg: the Phase-3 test files in ONE
# invocation, TWICE, with the node count PRINTED and its SCOPE stated.
# The two counts must AGREE (house rule: a recorded command must
# reproduce its recorded count; a scoped count must state its scope).
# No frozen absolute node-count literal is pinned here: the count is
# re-recorded at each run and only the AGREEMENT is asserted.
# ===========================================================================
echo "--- Leg 1: the authoritative pytest leg (the Phase-3 scope) ---"
echo "  scope: ${#AUTH_SCOPE[@]} path(s) —"
for s in "${AUTH_SCOPE[@]}"; do echo "    $s"; done
# The authoritative leg runs the scope with -v so the per-node list is
# captured: if the two runs disagree, the differing node is named (this
# is how a non-deterministic node is surfaced rather than being silently
# absorbed into a count mismatch).
AUTH_OUT="$TMPM/leg1a.out"
AUTH_OUT2="$TMPM/leg1b.out"
AUTH_BASE1="$TMPM/pytest-leg1a"
AUTH_BASE2="$TMPM/pytest-leg1b"
(
    cd "$PROJECT_DIR" || exit 97
    "${PGSCRUB[@]}" PYTHONDONTWRITEBYTECODE=1 \
        timeout 300 "$PYTHON_BIN" -m pytest "${AUTH_SCOPE[@]}" \
        --override-ini="addopts=" --tb=no -v -p no:cacheprovider \
        --basetemp="$AUTH_BASE1"
) >"$AUTH_OUT" 2>&1 &
LEG1_PID=$!
(
    cd "$PROJECT_DIR" || exit 97
    "${PGSCRUB[@]}" PYTHONDONTWRITEBYTECODE=1 \
        timeout 300 "$PYTHON_BIN" -m pytest "${AUTH_SCOPE[@]}" \
        --override-ini="addopts=" --tb=no -v -p no:cacheprovider \
        --basetemp="$AUTH_BASE2"
) >"$AUTH_OUT2" 2>&1 &
LEG1_PID2=$!
wait "$LEG1_PID"; LEG1_RC=$?
wait "$LEG1_PID2"; LEG1B_RC=$?
LEG1_NODES="$(grep -oE "[0-9]+ passed" "$AUTH_OUT" | head -1 | grep -oE "[0-9]+" | head -1)"
LEG1_FAILED="$(grep -E "::.* (FAILED|ERROR)" "$AUTH_OUT" | sed 's/ .*//' | sort)"
echo "  Leg 1: run 1 — rc=$LEG1_RC nodes=${LEG1_NODES:-none} (scope: ${#AUTH_SCOPE[@]} path(s), above)"
if [ "$LEG1_RC" -eq 0 ] && [ -n "${LEG1_NODES:-}" ]; then
    pass "Leg 1: the Phase-3 scope is GREEN — ${LEG1_NODES} nodes"
else
    fail "Leg 1: the Phase-3 scope is RED (rc=$LEG1_RC nodes=${LEG1_NODES:-none})"
    printf '%s\n' "$LEG1_FAILED" | sed 's/^/    FAILED: /'
    tail -20 "$AUTH_OUT" | sed 's/^/    /'
fi

LEG1B_NODES="$(grep -oE "[0-9]+ passed" "$AUTH_OUT2" | head -1 | grep -oE "[0-9]+" | head -1)"
LEG1B_FAILED="$(grep -E "::.* (FAILED|ERROR)" "$AUTH_OUT2" | sed 's/ .*//' | sort)"
echo "  Leg 1: run 2 — rc=$LEG1B_RC nodes=${LEG1B_NODES:-none} (the SAME scope)"
if [ "$LEG1B_RC" -eq 0 ] && [ -n "${LEG1B_NODES:-}" ] && [ "$LEG1B_NODES" = "${LEG1_NODES:-}" ]; then
    pass "Leg 1: the node count REPRODUCES — ${LEG1_NODES} nodes on BOTH runs (the scope is above)"
else
    fail "Leg 1: the node count did NOT reproduce (${LEG1_NODES:-none} vs ${LEG1B_NODES:-none})"
    echo "  Leg 1: nodes present in run 1 but not run 2:"
    comm -23 <(grep -E "::.* PASSED" "$AUTH_OUT" | sed 's/ .*//' | sort) <(grep -E "::.* PASSED" "$AUTH_OUT2" | sed 's/ .*//' | sort) | sed 's/^/    /'
    echo "  Leg 1: nodes present in run 2 but not run 1:"
    comm -13 <(grep -E "::.* PASSED" "$AUTH_OUT" | sed 's/ .*//' | sort) <(grep -E "::.* PASSED" "$AUTH_OUT2" | sed 's/ .*//' | sort) | sed 's/^/    /'
    if [ -n "${LEG1_FAILED:-}" ]; then
        echo "  Leg 1: run 1 failures:"
        printf '%s\n' "$LEG1_FAILED" | sed 's/^/    /'
    fi
    if [ -n "${LEG1B_FAILED:-}" ]; then
        echo "  Leg 1: run 2 failures:"
        printf '%s\n' "$LEG1B_FAILED" | sed 's/^/    /'
    fi
fi

# ===========================================================================
# Leg 2 — the FARM BASELINE. Every targeted node must be GREEN on a
# PRISTINE farm: a mutation leg that "went red" because the shadow
# machinery broke would otherwise be a false positive.
# ===========================================================================
echo "--- Leg 2: the farm baseline (the targeted nodes are green on a pristine farm) ---"
FARM="$TMPM/farm"
FARM_CONFCUT="$PROJECT_DIR/tests/unit/services/learning_engine"
# Leg 2 robustness: scope the "farm build did not touch the worktree"
# comparison to the CONTENT HASHES of the paths the farm actually
# materialises (the declared real targets) instead of a whole-tree
# ``git status --porcelain -- daemon/`` snapshot, so a sibling lane
# editing an UNRELATED daemon/ file during Leg 2 cannot trip it.
farm_touched_hash() {
    for t in "${FARM_REAL_TARGETS[@]}"; do
        if [ -e "$PROJECT_DIR/daemon/$t" ]; then
            find "$PROJECT_DIR/daemon/$t" -type f -print0 2>/dev/null | sort -z | xargs -0 -r sha256sum
        fi
    done
}
# The farm's REAL-COPY targets: every DECLARED mutation target.  A
# declared DIRECTORY is copied WHOLE (every file under it is a real file
# in the farm) and a declared FILE is copied as one real file, so no
# DECLARED mutation target in the farm is a symlink.  The layout alone
# is NOT the isolation: the farm-ROOT REFUSAL (farm_refuse_escape) is
# what makes a farm mutation unable to reach the worktree - it refuses
# ANY target that resolves outside the farm root, declared or not (the
# 2026-12-04 incident).
FARM_REAL_TARGETS=(
    "services/learning_engine"
    "repositories/llm_token_ledger"
    "services/metrics_query/wiring/learning_engine_cost.py"
    "services/metrics_query/wiring/adjudication.py"
    "services/engine/metrics.py"
    "services/settings_service.py"
)
FARM_HASH_BEFORE="$(farm_touched_hash | sha256sum | cut -d' ' -f1)"
if "$PYTHON_BIN" "$TMPM/build_farm.py" "$FARM" "$PROJECT_DIR" \
    "${FARM_REAL_TARGETS[@]}" >"$TMPM/farm_build.out" 2>&1; then
    sed 's/^/  /' "$TMPM/farm_build.out"
    FARM_HASH_AFTER="$(farm_touched_hash | sha256sum | cut -d' ' -f1)"

    # --- the FARM-ISOLATION TEETH PROOF (the 2026-12-04 incident) ---------
    # The incident: a farm built WITHOUT restore_package() first, whose
    # mutation target was a SYMLINK into the worktree, and a mutator that
    # wrote THROUGH it -> the worktree's own
    # daemon/repositories/llm_token_ledger/models.py was corrupted.  This
    # proof REPRODUCES that exact sequence on a FRESHLY BUILT farm (NO
    # restore_package first) and requires the worktree's target file to be
    # BYTE-IDENTICAL afterwards.  The farm's mutation targets are REAL
    # copies, so the mutator writes into the farm and never into the
    # worktree.
    TEETH_REL="daemon/repositories/llm_token_ledger/models.py"
    TEETH_WORKTREE="$PROJECT_DIR/$TEETH_REL"
    TEETH_FARM_PATH="$FARM/$TEETH_REL"
    TEETH_WT_SHA_BEFORE="$(sha256sum "$TEETH_WORKTREE" | cut -d' ' -f1)"
    TEETH_FARM_SHA_BEFORE="$(sha256sum "$TEETH_FARM_PATH" | cut -d' ' -f1)"
    TEETH_MUT_RC=0
    mutate_g3_1_table_name "$FARM" >"$TMPM/teeth_mutation.out" 2>&1 || TEETH_MUT_RC=$?
    TEETH_WT_SHA_AFTER="$(sha256sum "$TEETH_WORKTREE" | cut -d' ' -f1)"
    TEETH_FARM_SHA_AFTER="$(sha256sum "$TEETH_FARM_PATH" | cut -d' ' -f1)"
    echo "  Leg 2 teeth: the target: $TEETH_REL"
    echo "  Leg 2 teeth:   the WORKTREE's sha256 BEFORE the fresh-farm mutation: $TEETH_WT_SHA_BEFORE"
    echo "  Leg 2 teeth:   the WORKTREE's sha256 AFTER  the fresh-farm mutation: $TEETH_WT_SHA_AFTER"
    echo "  Leg 2 teeth:   the FARM's copy sha256 before/after: $TEETH_FARM_SHA_BEFORE / $TEETH_FARM_SHA_AFTER"
    if [ "$TEETH_MUT_RC" -ne 0 ]; then
        echo "  Leg 2 teeth:   the mutator did NOT apply (rc=$TEETH_MUT_RC) - the proof is INCONCLUSIVE"
        sed 's/^/    /' "$TMPM/teeth_mutation.out"
    fi
    if [ "$TEETH_FARM_SHA_BEFORE" = "$TEETH_FARM_SHA_AFTER" ]; then
        echo "  Leg 2 teeth:   the farm's copy was NOT mutated - the proof is VACUOUS"
    fi

    # --- the STRUCTURAL guard: no declared mutation target in the farm is
    # a symlink (a symlinked target is what let the incident's mutator
    # write through into the worktree).
    FARM_TARGET_SYMLINKS=0
    for t in "${FARM_REAL_TARGETS[@]}"; do
        n="$(find "$FARM/daemon/$t" -type l 2>/dev/null | wc -l)"
        FARM_TARGET_SYMLINKS=$((FARM_TARGET_SYMLINKS + n))
    done
    echo "  Leg 2: the farm's declared mutation-target paths hold $FARM_TARGET_SYMLINKS symlinked file(s) (0 = no mutation target is a symlink)"

    # --- the ESCAPE PROBE: the farm-ROOT REFUSAL must have TEETH (the
    # layout above is only the FIRST half of the isolation).  The
    # incident's EXACT mechanism is reproduced: the farm's mutation
    # target is REPLACED by a SYMLINK into the worktree and a mutator is
    # fired at it.  The refusal must REJECT the write (non-zero rc) and
    # the worktree's own file must be BYTE-IDENTICAL afterwards.  (The
    # probe only ever aims at the farm; with the guard in place nothing
    # is written at all.)
    ESCAPE_REL="daemon/services/learning_engine/m1_sink.py"
    ESCAPE_WT="$PROJECT_DIR/$ESCAPE_REL"
    ESCAPE_FARM_TARGET="$FARM/$ESCAPE_REL"
    ESCAPE_WT_SHA_BEFORE="$(sha256sum "$ESCAPE_WT" | cut -d' ' -f1)"
    rm -f "$ESCAPE_FARM_TARGET"
    ln -s "$ESCAPE_WT" "$ESCAPE_FARM_TARGET"
    ESCAPE_RC=0
    mutate_g3_2_unknown_site "$FARM" >"$TMPM/escape_mutation.out" 2>&1 || ESCAPE_RC=$?
    ESCAPE_WT_SHA_AFTER="$(sha256sum "$ESCAPE_WT" | cut -d' ' -f1)"
    ESCAPE_REFUSED=0
    ESCAPE_WT_UNCHANGED=0
    [ "$ESCAPE_RC" -ne 0 ] && ESCAPE_REFUSED=1
    [ "$ESCAPE_WT_SHA_BEFORE" = "$ESCAPE_WT_SHA_AFTER" ] && ESCAPE_WT_UNCHANGED=1
    echo "  Leg 2 escape probe: the farm's target was replaced by a SYMLINK into the worktree:"
    echo "  Leg 2 escape probe:   the farm target now resolves to: $(readlink "$ESCAPE_FARM_TARGET")"
    echo "  Leg 2 escape probe:   the mutator rc=$ESCAPE_RC (0 = the write was NOT refused)"
    sed 's/^/    /' "$TMPM/escape_mutation.out"
    echo "  Leg 2 escape probe:   the WORKTREE's sha256 BEFORE: $ESCAPE_WT_SHA_BEFORE"
    echo "  Leg 2 escape probe:   the WORKTREE's sha256 AFTER : $ESCAPE_WT_SHA_AFTER"

    # The teeth proof mutated the farm's copy and the escape probe left a
    # symlink where a real file belongs: restore the pristine copies so
    # the baseline below runs on a PRISTINE farm (and so the probe's
    # symlink is gone).
    TEETH_RESTORE_RC=0
    restore_package "$FARM" >/dev/null 2>&1 || TEETH_RESTORE_RC=$?

    # the restore must have removed the probe's symlink: the declared
    # targets are symlink-free again
    FARM_TARGET_SYMLINKS_AFTER=0
    for t in "${FARM_REAL_TARGETS[@]}"; do
        n="$(find "$FARM/daemon/$t" -type l 2>/dev/null | wc -l)"
        FARM_TARGET_SYMLINKS_AFTER=$((FARM_TARGET_SYMLINKS_AFTER + n))
    done
    echo "  Leg 2: after the restore the farm's declared mutation-target paths hold $FARM_TARGET_SYMLINKS_AFTER symlinked file(s) (0 = the probe's symlink is gone)"

    if [ "$FARM_HASH_BEFORE" = "$FARM_HASH_AFTER" ] \
        && [ "$TEETH_WT_SHA_BEFORE" = "$TEETH_WT_SHA_AFTER" ] \
        && [ "$TEETH_MUT_RC" -eq 0 ] \
        && [ "$TEETH_RESTORE_RC" -eq 0 ] \
        && [ "$FARM_TARGET_SYMLINKS" -eq 0 ] \
        && [ "$TEETH_FARM_SHA_BEFORE" != "$TEETH_FARM_SHA_AFTER" ] \
        && [ "$ESCAPE_REFUSED" -eq 1 ] \
        && [ "$ESCAPE_WT_UNCHANGED" -eq 1 ] \
        && [ "$FARM_TARGET_SYMLINKS_AFTER" -eq 0 ]; then
        pass "Leg 2: the farm build did NOT touch the worktree's daemon/ tree (a fresh-farm mutation could NOT reach it, and an ESCAPING target was REFUSED)"
    else
        fail "Leg 2: the farm build CHANGED the worktree's daemon/ tree (or a farm mutation REACHED it, or an ESCAPING target was NOT refused)"
        echo "    farm-touched hash: before=$FARM_HASH_BEFORE after=$FARM_HASH_AFTER"
        echo "    the worktree's target sha256: before=$TEETH_WT_SHA_BEFORE after=$TEETH_WT_SHA_AFTER"
        echo "    the farm's mutation-target symlinks: $FARM_TARGET_SYMLINKS (must be 0)"
        echo "    the mutator rc: $TEETH_MUT_RC, the restore rc: $TEETH_RESTORE_RC"
        echo "    the escape probe: rc=$ESCAPE_RC (must be non-zero), the worktree's sha256 before=$ESCAPE_WT_SHA_BEFORE after=$ESCAPE_WT_SHA_AFTER (must be equal)"
    fi
    BASE_NODES=(
        "$LE_DIR/test_m1_ledger.py::test_model_metadata_creates_the_table_on_a_fresh_database"
        "$LE_DIR/test_m1_ledger.py::test_schema_vocabulary_columns_match_the_model_columns"
        "$LE_DIR/test_m1_sink.py::test_an_unknown_site_is_counted_and_dropped_and_never_raises"
        "$LE_DIR/test_m1_sink.py::test_a_failing_repository_is_re_enqueued_once_then_counted"
        "$LE_DIR/test_m1_shutdown.py::test_leg_a_the_final_flush_lands_the_buffered_rows"
        "$LE_DIR/test_lane_rollup.py::TestTheCoverageLiteral::test_every_value_block_says_exactly_lower_bound"
        "$LE_DIR/test_lane_rollup.py::TestTheRollupIsExact::test_the_cte_sum_equals_the_python_sum_for_the_root_lane"
        "$LE_DIR/test_lane_rollup.py::TestTheLineageEdge::test_a_revived_child_rolls_up_through_parent_id_without_a_hierarchy_row"
        "$LE_DIR/test_threshold.py::test_threshold_unarmed_never_asks"
        "$LE_DIR/test_threshold.py::test_oversized_group_escalates_via_cap_not_token_path"
        "$LE_DIR/test_cost_publish.py::TestZeroFlipLiveRead::test_the_knob_is_off_and_the_family_still_reads_live"
        "$LE_DIR/test_cost_publish.py::TestTheCensusPlusOne::test_the_census_moved_exactly_plus_one"
        "$LE_DIR/test_cost_publish.py::TestNoFabricatedCutSet::test_the_published_payload_carries_no_cut_set_field"
        "$LE_DIR/test_cost_publish.py::TestTheEngineModuleComment::test_the_stale_clause_is_gone_and_the_correction_is_present"
        "tests/test_settings_resolution.py::TestManagedKeysConsistency::test_every_entry_is_consistent"
    )
    BASE_ARGS=()
    for n in "${BASE_NODES[@]}"; do
        BASE_ARGS+=("$PROJECT_DIR/$n")
    done
    BASE_RC=0
    (
        cd "$FARM" || exit 97
        "${PGSCRUB[@]}" PYTHONPATH="$TMPM:$FARM:$PROJECT_DIR" PYTHONDONTWRITEBYTECODE=1 \
            timeout 300 "$PYTHON_BIN" -m pytest "${BASE_ARGS[@]}" \
            --override-ini="addopts=" --tb=line -q -p no:cacheprovider --import-mode=importlib \
            --confcutdir="$PROJECT_DIR/tests" --basetemp="$PYTEST_BASETEMP"
    ) >"$TMPM/baseline.out" 2>&1
    BASE_RC=$?
    if [ "$BASE_RC" -eq 0 ]; then
        pass "Leg 2: the ${#BASE_NODES[@]} targeted nodes are GREEN on the pristine farm"
    else
        fail "Leg 2: the pristine farm baseline is RED (rc=$BASE_RC) — the farm machinery is not sound"
        tail -20 "$TMPM/baseline.out" | sed 's/^/    /'
    fi
else
    fail "Leg 2: the farm could not be built"
    sed 's/^/    /' "$TMPM/farm_build.out"
fi

# ===========================================================================
# Leg 3 — the NAIVE-PYTHONPATH CONTROL. A WRONG import resolution (the
# worktree's copy) must be DETECTED by the proof mechanism. The farm is
# mutated, but the farm is NOT on PYTHONPATH: the node must stay GREEN
# (the mutation had no effect) AND the proof must say FAIL (the wrong
# copy was imported).
# ===========================================================================
echo "--- Leg 3: the naive-PYTHONPATH control (a wrong import resolution is DETECTED) ---"
if restore_package "$FARM"; then
    if mutate_g3_2_unknown_site "$FARM"; then
        NAIVE_OUT="$TMPM/naive.out"
        NAIVE_PROOF="$TMPM/naive.proof"
        rm -f "$NAIVE_PROOF"
        (
            cd "$PROJECT_DIR" || exit 97
            "${PGSCRUB[@]}" \
                PYTHONPATH="$TMPM:$PROJECT_DIR" \
                PYTHONDONTWRITEBYTECODE=1 \
                LE_MUT_MODE=module \
                LE_MUT_MODULE="daemon.services.learning_engine.m1_sink" \
                LE_MUT_EXPECTED_PREFIX="$FARM" \
                LE_MUT_PROOF_FILE="$NAIVE_PROOF" \
                timeout 180 "$PYTHON_BIN" -m pytest \
                    "$PROJECT_DIR/$LE_DIR/test_m1_sink.py::test_an_unknown_site_is_counted_and_dropped_and_never_raises" \
                    --override-ini="addopts=" --tb=line -q \
                    -p no:cacheprovider --import-mode=importlib \
                    --confcutdir="$FARM_CONFCUT" \
                    -p prove_plugin --basetemp="$PYTEST_BASETEMP"
        ) >"$NAIVE_OUT" 2>&1
        NAIVE_RC=$?
        grep -E "MUTATED_COPY_(FILE|PROOF)" "$NAIVE_OUT" 2>/dev/null | sed 's/^/    /'
        if grep -q "MUTATED_COPY_PROOF: FAIL" "$NAIVE_PROOF" 2>/dev/null \
           && ! grep -q "MUTATED_COPY_PROOF: OK" "$NAIVE_PROOF" 2>/dev/null; then
            pass "Leg 3: the WRONG import resolution (the worktree copy) was DETECTED — the proof says FAIL"
        else
            fail "Leg 3: the wrong import resolution was NOT detected (the proof did not say FAIL)"
        fi
        if [ "$NAIVE_RC" -eq 0 ]; then
            pass "Leg 3: the naive run stayed GREEN — the mutation never reached the worktree's copy"
        else
            fail "Leg 3: the naive run was RED (rc=$NAIVE_RC) — the farm's copy leaked into the worktree"
            tail -5 "$NAIVE_OUT" | sed 's/^/    /'
        fi
    else
        fail "Leg 3: the mutation edit did not apply (anchor missing)"
    fi
else
    fail "Leg 3: the pristine package could not be restored into the farm"
fi

# ===========================================================================
# Legs 4..13 — ONE leg per gate (G3.1 .. G3.10). Each leg prints its gate
# id and drives the EXISTING Phase-3 nodes that back that gate.
# ===========================================================================
echo "--- Leg 4 (G3.1): the M1 table under the house migration rule ---"
G31_NODES=(
    "$LE_DIR/test_m1_ledger.py::test_migration_file_exists_with_a_unique_timestamp_prefix"
    "$LE_DIR/test_migration_names_the_table_and_every_contract_column"
)
G31_NODES=(
    "$LE_DIR/test_m1_ledger.py::test_migration_file_exists_with_a_unique_timestamp_prefix"
    "$LE_DIR/test_m1_ledger.py::test_migration_names_the_table_and_every_contract_column"
    "$LE_DIR/test_m1_ledger.py::test_migration_declares_the_index_with_the_pinned_name"
    "$LE_DIR/test_m1_ledger.py::test_migration_is_idempotent_text"
    "$LE_DIR/test_m1_ledger.py::test_migration_applies_twice_on_a_scratch_sqlite"
    "$LE_DIR/test_m1_ledger.py::test_model_metadata_creates_the_table_on_a_fresh_database"
    "$LE_DIR/test_m1_ledger.py::test_manager_registers_the_model_before_create_all"
    "$LE_DIR/test_m1_ledger.py::test_postgres_mirror_creates_the_table_idempotently"
    "$LE_DIR/test_m1_ledger.py::test_postgres_mirror_creates_the_index_idempotently"
)
G31_ARGS=()
for n in "${G31_NODES[@]}"; do G31_ARGS+=("$PROJECT_DIR/$n"); done
G31_OUT="$TMPM/g3_1.out"
run_nodes "$G31_OUT" "${G31_ARGS[@]}"
G31_RC=$?
G31_N="$(grep -oE "[0-9]+ passed" "$G31_OUT" | head -1 | grep -oE "[0-9]+" | head -1)"
echo "  G3.1: ${#G31_NODES[@]} node(s), rc=$G31_RC nodes=${G31_N:-none}"
if [ "$G31_RC" -eq 0 ]; then
    pass "G3.1: the M1 table is under the house migration rule (${G31_N} nodes green)"
else
    fail "G3.1: the M1 migration-rule nodes are RED (rc=$G31_RC)"
    tail -15 "$G31_OUT" | sed 's/^/    /'
fi

echo "--- Leg 5 (G3.2): the sink costs the hot path nothing measurable (the in-process A/B + the mock lane) ---"
G32_NODES=(
    "$LE_DIR/test_m1_hot_path.py::test_the_enabled_sink_stays_under_the_absolute_p99_ceiling"
    "$LE_DIR/test_m1_hot_path.py::test_the_mock_lane_holds_the_same_comparison"
    "$LE_DIR/test_m1_hot_path.py::test_the_mock_lane_rows_land_in_the_database"
    "$LE_DIR/test_m1_hot_path.py::test_a_forced_row_builder_failure_propagates_nothing_and_counts_once"
    "$LE_DIR/test_m1_sink.py::test_an_unknown_site_is_counted_and_dropped_and_never_raises"
    "$LE_DIR/test_m1_sink.py::test_a_full_buffer_drops_the_row_and_counts_buffer_full"
    "$LE_DIR/test_m1_sink.py::test_a_forced_failure_inside_the_helper_is_contained_and_counted"
    "$LE_DIR/test_m1_sink.py::test_a_failing_repository_is_re_enqueued_once_then_counted"
    "$LE_DIR/test_m1_sink.py::test_a_dead_drainer_is_counted_and_lazily_resurrected"
    "$LE_DIR/test_m1_shutdown.py::test_leg_a_the_final_flush_lands_the_buffered_rows"
    "$LE_DIR/test_m1_shutdown.py::test_leg_b_a_failing_final_flush_counts_db_error"
    "$LE_DIR/test_m1_shutdown.py::test_leg_c_a_stuck_drainer_is_bounded_and_counted"
    "$LE_DIR/test_m1_sites.py::test_the_vocabulary_is_the_plans_eleven_labels_in_order"
    "$LE_DIR/test_m1_sites.py::test_exactly_eleven_sink_sites_exist_across_the_four_production_files"
    "$LE_DIR/test_m1_sites.py::test_the_eleven_labels_are_one_to_one_with_the_eleven_sites"
)
G32_ARGS=()
for n in "${G32_NODES[@]}"; do G32_ARGS+=("$PROJECT_DIR/$n"); done
G32_OUT="$TMPM/g3_2.out"
run_nodes "$G32_OUT" "${G32_ARGS[@]}"
G32_RC=$?
G32_N="$(grep -oE "[0-9]+ passed" "$G32_OUT" | head -1 | grep -oE "[0-9]+" | head -1)"
echo "  G3.2: ${#G32_NODES[@]} node(s), rc=$G32_RC nodes=${G32_N:-none}"
grep -E "\[M1 hot-path\]" "$G32_OUT" | sed 's/^/    /'
if [ "$G32_RC" -eq 0 ]; then
    pass "G3.2: the hot-path A/B, the mock lane and the eleven-sites pin are GREEN (${G32_N} nodes)"
else
    fail "G3.2: the sink's hot-path nodes are RED (rc=$G32_RC)"
    tail -15 "$G32_OUT" | sed 's/^/    /'
fi

echo "--- Leg 6 (G3.3): the rollup is exact on a fixture (and every row says LOWER BOUND) ---"
G33_NODES=(
    "$LE_DIR/test_lane_rollup.py::TestTheRollupIsExact::test_the_cte_sum_equals_the_python_sum_for_the_root_lane"
    "$LE_DIR/test_lane_rollup.py::TestTheRollupIsExact::test_the_cte_sum_is_exact_for_a_mid_tree_lane_and_a_leaf"
    "$LE_DIR/test_lane_rollup.py::TestTheRollupIsExact::test_rollup_all_lanes_agrees_with_the_per_lane_reads"
    "$LE_DIR/test_lane_rollup.py::TestTheCoverageLiteral::test_every_value_block_says_exactly_lower_bound"
    "$LE_DIR/test_lane_rollup.py::TestTheCoverageLiteral::test_the_coverage_text_names_the_exclusion_not_a_gap"
)
G33_ARGS=()
for n in "${G33_NODES[@]}"; do G33_ARGS+=("$PROJECT_DIR/$n"); done
G33_OUT="$TMPM/g3_3.out"
run_nodes "$G33_OUT" "${G33_ARGS[@]}"
G33_RC=$?
G33_N="$(grep -oE "[0-9]+ passed" "$G33_OUT" | head -1 | grep -oE "[0-9]+" | head -1)"
echo "  G3.3: ${#G33_NODES[@]} node(s), rc=$G33_RC nodes=${G33_N:-none}"
if [ "$G33_RC" -eq 0 ]; then
    pass "G3.3: the rollup is exact and every value block says LOWER BOUND (${G33_N} nodes)"
else
    fail "G3.3: the rollup's exactness/coverage nodes are RED (rc=$G33_RC)"
    tail -15 "$G33_OUT" | sed 's/^/    /'
fi

echo "--- Leg 7 (G3.4): the rollup never touches instance_hierarchy (+ the revival fixture) ---"
G34_NODES=(
    "$LE_DIR/test_lane_rollup.py::TestTheLineageEdge::test_the_module_source_has_zero_references_to_the_forbidden_table"
    "$LE_DIR/test_lane_rollup.py::TestTheLineageEdge::test_a_revived_child_rolls_up_through_parent_id_without_a_hierarchy_row"
    "$LE_DIR/test_lane_rollup.py::TestTheLineageEdge::test_the_rollup_needs_no_hierarchy_table_at_all"
)
G34_ARGS=()
for n in "${G34_NODES[@]}"; do G34_ARGS+=("$PROJECT_DIR/$n"); done
G34_OUT="$TMPM/g3_4.out"
run_nodes "$G34_OUT" "${G34_ARGS[@]}"
G34_RC=$?
G34_N="$(grep -oE "[0-9]+ passed" "$G34_OUT" | head -1 | grep -oE "[0-9]+" | head -1)"
echo "  G3.4: ${#G34_NODES[@]} node(s), rc=$G34_RC nodes=${G34_N:-none}"
if [ "$G34_RC" -eq 0 ]; then
    pass "G3.4: the lineage edge is instances.parent_id and the revival fixture rolls up (${G34_N} nodes)"
else
    fail "G3.4: the lineage-edge nodes are RED (rc=$G34_RC)"
    tail -15 "$G34_OUT" | sed 's/^/    /'
fi

echo "--- Leg 8 (G3.5): the threshold's five cases (+ the CG-11 rider) ---"
G35_NODES=(
    "$LE_DIR/test_threshold.py::test_threshold_unarmed_never_asks"
    "$LE_DIR/test_threshold.py::test_threshold_under_budget_implements"
    "$LE_DIR/test_threshold.py::test_threshold_at_or_above_budget_escalates"
    "$LE_DIR/test_threshold.py::test_threshold_overrun_completes_and_publishes"
    "$LE_DIR/test_threshold.py::test_oversized_group_escalates_via_cap_not_token_path"
    "$LE_DIR/test_threshold.py::test_cg11_escalated_batch_tokens_are_not_charged_to_the_next_batch"
    "$LE_DIR/test_threshold.py::TestThePredicate::test_the_predicate_is_the_two_conjuncts"
)
G35_ARGS=()
for n in "${G35_NODES[@]}"; do G35_ARGS+=("$PROJECT_DIR/$n"); done
G35_OUT="$TMPM/g3_5.out"
run_nodes "$G35_OUT" "${G35_ARGS[@]}"
G35_RC=$?
G35_N="$(grep -oE "[0-9]+ passed" "$G35_OUT" | head -1 | grep -oE "[0-9]+" | head -1)"
echo "  G3.5: ${#G35_NODES[@]} node(s), rc=$G35_RC nodes=${G35_N:-none}"
if [ "$G35_RC" -eq 0 ]; then
    pass "G3.5: the five threshold branches + CG-11 are GREEN (${G35_N} nodes)"
else
    fail "G3.5: the threshold nodes are RED (rc=$G35_RC)"
    tail -15 "$G35_OUT" | sed 's/^/    /'
fi

echo "--- Leg 9 (G3.6): the publish path reads live with ZERO settings changes ---"
G36_NODES=(
    "$LE_DIR/test_cost_publish.py::TestZeroFlipLiveRead::test_the_knob_is_off_and_the_family_still_reads_live"
    "$LE_DIR/test_cost_publish.py::TestZeroFlipLiveRead::test_no_census_tick_fired_and_no_override_row_was_written"
)
G36_ARGS=()
for n in "${G36_NODES[@]}"; do G36_ARGS+=("$PROJECT_DIR/$n"); done
G36_OUT="$TMPM/g3_6.out"
run_nodes "$G36_OUT" "${G36_ARGS[@]}"
G36_RC=$?
G36_N="$(grep -oE "[0-9]+ passed" "$G36_OUT" | head -1 | grep -oE "[0-9]+" | head -1)"
echo "  G3.6: ${#G36_NODES[@]} node(s), rc=$G36_RC nodes=${G36_N:-none}"
if [ "$G36_RC" -eq 0 ]; then
    pass "G3.6: the family reads live with the knob OFF and no census tick fired (${G36_N} nodes)"
else
    fail "G3.6: the zero-flip live-read nodes are RED (rc=$G36_RC)"
    tail -15 "$G36_OUT" | sed 's/^/    /'
fi

echo "--- Leg 10 (G3.7): the census moves exactly +1 (+ the adjudication file's census pins) ---"
G37_NODES=(
    "$LE_DIR/test_cost_publish.py::TestTheCensusPlusOne::test_the_census_moved_exactly_plus_one"
    "$LE_DIR/test_cost_publish.py::TestTheCensusPlusOne::test_the_roster_row_is_the_only_roster_delta"
    "tests/unit/metrics/test_metrics_family_adjudication.py::TestTheAdjudicationTable::test_every_catalog_family_carries_exactly_one_verdict"
    "tests/unit/metrics/test_metrics_family_adjudication.py::TestTheAdjudicationTable::test_the_registered_families_match_the_verdicts"
    "tests/unit/metrics/test_metrics_family_adjudication.py::TestTheLearningEngineCostFamily::test_the_family_is_rostered_with_a_step_role"
)
G37_ARGS=()
for n in "${G37_NODES[@]}"; do G37_ARGS+=("$PROJECT_DIR/$n"); done
G37_OUT="$TMPM/g3_7.out"
run_nodes "$G37_OUT" "${G37_ARGS[@]}"
G37_RC=$?
G37_N="$(grep -oE "[0-9]+ passed" "$G37_OUT" | head -1 | grep -oE "[0-9]+" | head -1)"
echo "  G3.7: ${#G37_NODES[@]} node(s), rc=$G37_RC nodes=${G37_N:-none}"
if [ "$G37_RC" -eq 0 ]; then
    pass "G3.7: the census moved exactly +1 and the adjudication census pins are GREEN (${G37_N} nodes)"
else
    fail "G3.7: the census +1 nodes are RED (rc=$G37_RC)"
    tail -15 "$G37_OUT" | sed 's/^/    /'
fi

# --- the adjudication file's WHOLE-FILE state, with the pre-existence proof.
echo "  G3.7: the adjudication file's whole-file state (a FOREIGN lane's containment pin is RED on this branch)"
ADJ_OUT="$TMPM/g3_7_adjudication.out"
run_nodes "$ADJ_OUT" "$PROJECT_DIR/tests/unit/metrics/test_metrics_family_adjudication.py"
ADJ_RC=$?
ADJ_FAILS="$(grep -E "^FAILED " "$ADJ_OUT" | sed 's/^FAILED //' | sed 's/ - .*//' | sort)"
ADJ_NFAIL="$(printf '%s\n' "$ADJ_FAILS" | grep -c . || true)"
echo "  G3.7: the adjudication file — rc=$ADJ_RC failing node(s)=$ADJ_NFAIL"
if [ -n "${ADJ_FAILS:-}" ]; then
    printf '%s\n' "$ADJ_FAILS" | sed 's/^/    FAILED: /'
fi
PRE_OUT="$TMPM/g3_7_preexistence.out"
(
    cd "$PROJECT_DIR" || exit 97
    "${PGSCRUB[@]}" PYTHONPATH="$PROJECT_DIR" PYTHONDONTWRITEBYTECODE=1 \
        timeout 120 "$PYTHON_BIN" - "$PHASE2_COMMIT" <<'PYEOF'
import importlib.util
import subprocess
import sys

phase2 = sys.argv[1]
spec = importlib.util.spec_from_file_location(
    "adj_probe", "tests/unit/metrics/test_metrics_family_adjudication.py"
)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


def daemon_paths(rev):
    out = subprocess.run(
        ["git", "diff", "--name-only", mod.LANE_BASE, rev, "--", "daemon/"],
        capture_output=True,
        text=True,
        check=False,
    ).stdout.split()
    return [p for p in out if p.startswith("daemon/") and not p.startswith(mod.WIRING_ROOT)]


for label, rev in (("PRE(phase-2 commit)", phase2), ("CUR(working tree)", "HEAD")):
    paths = daemon_paths(rev)
    try:
        mod._assert_no_new_daemon_offenders(
            paths, mod.ALLOWED_DAEMON_DIFF, mod.PRE_EXISTING_DAEMON_OFFENDERS
        )
        print("G3_7_PREEXIST_%s: NO_OFFENDERS (green)" % label)
    except AssertionError:
        print("G3_7_PREEXIST_%s: RED (the same assertion fails WITHOUT any Phase-3 edit)" % label)
PYEOF
) >"$PRE_OUT" 2>&1
PRE_RC=$?
sed 's/^/    /' "$PRE_OUT"
if grep -q "G3_7_PREEXIST_PRE(phase-2 commit): RED" "$PRE_OUT"; then
    note "G3.7: the adjudication file's red is PRE-EXISTING — the SAME assertion is red at the Phase-2 commit $PHASE2_COMMIT (before any Phase-3 edit). It is a FOREIGN lane's daemon-diff containment pin (the metrics-query lane's own allowlist), NOT a Phase-3 defect."
else
    fail "G3.7: the adjudication file's red could NOT be proven pre-existing (the Phase-2 tree is green) — Phase 3 may have caused it"
fi
if [ "${ADJ_NFAIL:-0}" -eq 0 ]; then
    note "G3.7: the adjudication file is wholly GREEN on this tree"
elif [ "${ADJ_NFAIL:-0}" -eq 1 ] && printf '%s\n' "$ADJ_FAILS" | grep -q "TestNoProducerInstrumentation::test_the_daemon_diff_is_confined_to_the_allowed_files"; then
    note "G3.7: the adjudication file's ONLY red is the FOREIGN lane's containment pin (named above) — proven pre-existing, so it is NOT counted as a Phase-3 failure"
else
    fail "G3.7: the adjudication file carries ${ADJ_NFAIL:-0} failing node(s) beyond the known pre-existing foreign pin"
    printf '%s\n' "$ADJ_FAILS" | sed 's/^/    /'
fi

echo "--- Leg 11 (G3.8): no fabricated cut-set ---"
G38_NODES=(
    "$LE_DIR/test_cost_publish.py::TestNoFabricatedCutSet::test_the_published_payload_carries_no_cut_set_field"
    "$LE_DIR/test_cost_publish.py::TestNoFabricatedCutSet::test_an_empty_ledger_renders_unmeasurable_and_publishes_nothing"
    "$LE_DIR/test_cost_publish.py::TestNoFabricatedCutSet::test_a_usage_missing_only_site_is_absent_never_zero"
)
G38_ARGS=()
for n in "${G38_NODES[@]}"; do G38_ARGS+=("$PROJECT_DIR/$n"); done
G38_OUT="$TMPM/g3_8.out"
run_nodes "$G38_OUT" "${G38_ARGS[@]}"
G38_RC=$?
G38_N="$(grep -oE "[0-9]+ passed" "$G38_OUT" | head -1 | grep -oE "[0-9]+" | head -1)"
echo "  G3.8: ${#G38_NODES[@]} node(s), rc=$G38_RC nodes=${G38_N:-none}"
if [ "$G38_RC" -eq 0 ]; then
    pass "G3.8: no fabricated cut-set and UNMEASURABLE (never 0) on an empty ledger (${G38_N} nodes)"
else
    fail "G3.8: the no-cut-set nodes are RED (rc=$G38_RC)"
    tail -15 "$G38_OUT" | sed 's/^/    /'
fi

echo "--- Leg 12 (G3.9): the pin moves 26->27 and the AST guard stays green ---"
G39_NODES=(
    "$LE_DIR/test_threshold.py::TestTheKeyRegistration::test_the_registry_entry_is_shaped_on_the_sibling"
    "$LE_DIR/test_threshold.py::TestTheKeyRegistration::test_the_registry_default_mirrors_the_field_default"
    "$LE_DIR/test_threshold.py::TestTheKeyRegistration::test_the_field_description_is_the_plan_docstring_verbatim"
    "$LE_DIR/test_threshold.py::TestTheProseCensus::test_the_three_sites_state_the_real_count"
    "$LE_DIR/test_threshold.py::TestTheProseCensus::test_the_stale_present_tense_claims_are_gone"
    "tests/test_settings_resolution.py::TestManagedKeysConsistency::test_every_entry_is_consistent"
    "tests/test_daemon_settings_api.py::TestManagedKeyRegistryInvariants::test_managed_keys_literal_has_no_duplicate_string_keys"
    "tests/test_daemon_settings_api.py::TestManagedKeyRegistryInvariants::test_managed_keys_literal_count_matches_runtime_len"
)
G39_ARGS=()
for n in "${G39_NODES[@]}"; do G39_ARGS+=("$PROJECT_DIR/$n"); done
G39_OUT="$TMPM/g3_9.out"
run_nodes "$G39_OUT" "${G39_ARGS[@]}"
G39_RC=$?
G39_N="$(grep -oE "[0-9]+ passed" "$G39_OUT" | head -1 | grep -oE "[0-9]+" | head -1)"
echo "  G3.9: ${#G39_NODES[@]} node(s), rc=$G39_RC nodes=${G39_N:-none}"
if [ "$G39_RC" -eq 0 ]; then
    pass "G3.9: the MANAGED_KEYS pin is 27 with the new key and the AST guard is green (${G39_N} nodes)"
else
    fail "G3.9: the pin/AST-guard nodes are RED (rc=$G39_RC)"
    tail -15 "$G39_OUT" | sed 's/^/    /'
fi

echo "--- Leg 13 (G3.10): the stale engine-module comment is CORRECTED, not quoted ---"
G310_NODES=(
    "$LE_DIR/test_cost_publish.py::TestTheEngineModuleComment::test_the_stale_clause_is_gone_and_the_correction_is_present"
)
G310_ARGS=()
for n in "${G310_NODES[@]}"; do G310_ARGS+=("$PROJECT_DIR/$n"); done
G310_OUT="$TMPM/g3_10.out"
run_nodes "$G310_OUT" "${G310_ARGS[@]}"
G310_RC=$?
G310_N="$(grep -oE "[0-9]+ passed" "$G310_OUT" | head -1 | grep -oE "[0-9]+" | head -1)"
echo "  G3.10: ${#G310_NODES[@]} node(s), rc=$G310_RC nodes=${G310_N:-none}"
if [ "$G310_RC" -eq 0 ]; then
    pass "G3.10: the stale 'P6 owns' clause is gone and P3 owns the single +1 (${G310_N} node(s))"
else
    fail "G3.10: the engine-comment node is RED (rc=$G310_RC)"
    tail -15 "$G310_OUT" | sed 's/^/    /'
fi

# ===========================================================================
# Legs 14..28 — the MUTATION legs, ONE (or more) per gate family. Each
# mutates the farm's COPY, proves the copy was the one imported and
# requires a genuine RED.
# ===========================================================================
run_mutation_leg "mutation_g3_1_table_name" "G3.1" \
    "daemon.repositories.llm_token_ledger.models" \
    "$LE_DIR/test_m1_ledger.py::test_model_metadata_creates_the_table_on_a_fresh_database" \
    mutate_g3_1_table_name \
    "the M1 model's table name drifts from the pinned contract (a FRESH database loses the table)" \
    "$FARM_CONFCUT"

run_mutation_leg "mutation_g3_1_columns" "G3.1" \
    "daemon.services.learning_engine.m1_schema" \
    "$LE_DIR/test_m1_ledger.py::test_schema_vocabulary_columns_match_the_model_columns" \
    mutate_g3_1_columns \
    "the M1 column vocabulary drifts from the model's column set (the migration rule's three surfaces disagree)" \
    "$FARM_CONFCUT"

run_mutation_leg "mutation_g3_2_unknown_site" "G3.2" \
    "daemon.services.learning_engine.m1_sink" \
    "$LE_DIR/test_m1_sink.py::test_an_unknown_site_is_counted_and_dropped_and_never_raises" \
    mutate_g3_2_unknown_site \
    "the sink accepts a site outside the closed vocabulary (the counted drop disappears)" \
    "$FARM_CONFCUT"

run_mutation_leg "mutation_g3_2_requeue" "G3.2" \
    "daemon.services.learning_engine.m1_sink" \
    "$LE_DIR/test_m1_sink.py::test_a_failing_repository_is_re_enqueued_once_then_counted" \
    mutate_g3_2_requeue \
    "the ONE bounded re-enqueue is loosened (a row is re-enqueued twice)" \
    "$FARM_CONFCUT"

run_mutation_leg "mutation_g3_2_final_flush" "G3.2" \
    "daemon.services.learning_engine.m1_sink" \
    "$LE_DIR/test_m1_shutdown.py::test_leg_a_the_final_flush_lands_the_buffered_rows" \
    mutate_g3_2_final_flush \
    "the shutdown's FINAL FLUSH takes nothing (buffered rows are lost without a counted drop)" \
    "$FARM_CONFCUT"

run_mutation_leg "mutation_b1_2_refold_extras" "B1.2" \
    "daemon.services.learning_engine.m1_sink" \
    "$LE_DIR/test_m1_shutdown.py::test_leg_lost_row_plus_spurious_extra_raises" \
    mutate_b1_2_refold_extras \
    "the drop term re-folds the two DECLARED EXTRAS (sink_error/unknown_site) so the lost-row+extra invariant goes GREEN (the fix is load-bearing)" \
    "$FARM_CONFCUT"

run_mutation_leg "mutation_b1_3_policy_label_refold" "B1.3" \
    "daemon.services.learning_engine.m1_sink" \
    "$LE_DIR/test_m1_shutdown.py::test_window4_late_arrival_counted_not_resurrected" \
    mutate_b1_3_policy_label_refold \
    "a post-stop late arrival is re-folded into the POLICY label drainer_dead (a CALL counted as a lost ROW) — the fold-through-a-POLICY-label blindness the B1.2 extras fold cannot see" \
    "$FARM_CONFCUT"

run_mutation_leg "mutation_b2_join_timeout_doubled" "B2" \
    "daemon.services.learning_engine.m1_sink" \
    "$LE_DIR/test_m1_shutdown.py::test_leg_c_a_stuck_drainer_is_bounded_and_counted" \
    mutate_b2_join_timeout_doubled \
    "the join bound is doubled (JOIN_TIMEOUT_S 5.0 -> 10.0) so the DESIGNED-BUDGET tripwire (QUIESCE_TIMEOUT_S + JOIN_TIMEOUT_S == 6.0) REDs" \
    "$FARM_CONFCUT"

run_mutation_leg "mutation_w8_completeness_pin" "W8" \
    "daemon.services.learning_engine.m1_schema" \
    "$LE_DIR/test_m1_sites.py::test_every_site_names_a_label_from_the_closed_vocabulary" \
    mutate_w8_completeness_pin \
    "the closed vocabulary loses a label (dispatch) so a production site has no label — the completeness pin bites" \
    "$FARM_CONFCUT"

run_mutation_leg "mutation_g3_3_coverage" "G3.3" \
    "daemon.services.learning_engine.lane_rollup" \
    "$LE_DIR/test_lane_rollup.py::TestTheCoverageLiteral::test_every_value_block_says_exactly_lower_bound" \
    mutate_g3_3_coverage \
    "the coverage literal says 'complete' (a rollup row reads as a total)" \
    "$FARM_CONFCUT"

run_mutation_leg "mutation_g3_3_sum" "G3.3" \
    "daemon.services.learning_engine.lane_rollup" \
    "$LE_DIR/test_lane_rollup.py::TestTheRollupIsExact::test_the_cte_sum_equals_the_python_sum_for_the_root_lane" \
    mutate_g3_3_sum \
    "the CTE sums input_tokens instead of total_tokens (the rollup is no longer exact)" \
    "$FARM_CONFCUT"

run_mutation_leg "mutation_g3_4_edge" "G3.4" \
    "daemon.services.learning_engine.lane_rollup" \
    "$LE_DIR/test_lane_rollup.py::TestTheLineageEdge::test_a_revived_child_rolls_up_through_parent_id_without_a_hierarchy_row" \
    mutate_g3_4_edge \
    "the recursive CTE walks the WRONG edge (a revived child's tokens never reach its parent)" \
    "$FARM_CONFCUT"

run_mutation_leg "mutation_g3_5_predicate" "G3.5" \
    "daemon.services.learning_engine.threshold" \
    "$LE_DIR/test_threshold.py::test_threshold_unarmed_never_asks" \
    mutate_g3_5_predicate \
    "the predicate's armed conjunct is loosened (an UNARMED knob escalates)" \
    "$FARM_CONFCUT"

run_mutation_leg "mutation_g3_5_cap_reason" "G3.5" \
    "daemon.services.learning_engine.threshold" \
    "$LE_DIR/test_threshold.py::test_oversized_group_escalates_via_cap_not_token_path" \
    mutate_g3_5_cap_reason \
    "the oversized-group reason drifts (the two escalation reasons stop being distinguishable)" \
    "$FARM_CONFCUT"

run_mutation_leg "mutation_g3_6_gate_read" "G3.6" \
    "daemon.services.metrics_query.wiring.learning_engine_cost" \
    "$LE_DIR/test_cost_publish.py::TestZeroFlipLiveRead::test_the_knob_is_off_and_the_family_still_reads_live" \
    mutate_g3_6_gate_read \
    "the pull adapter grows a metrics-gate read (the family goes dark with the knob OFF)" \
    "$FARM_CONFCUT"

run_mutation_leg "mutation_g3_7_census" "G3.7" \
    "daemon.services.metrics_query.wiring.adjudication" \
    "$LE_DIR/test_cost_publish.py::TestTheCensusPlusOne::test_the_census_moved_exactly_plus_one" \
    mutate_g3_7_census \
    "the census loses the learning_engine_cost verdict row (the +1 is lost)" \
    "$FARM_CONFCUT"

run_mutation_leg "mutation_g3_8_cut_set" "G3.8" \
    "daemon.services.learning_engine.lane_rollup" \
    "$LE_DIR/test_cost_publish.py::TestNoFabricatedCutSet::test_the_published_payload_carries_no_cut_set_field" \
    mutate_g3_8_cut_set \
    "the per-site totals gain a fabricated 'rows_cut_by_budget' field" \
    "$FARM_CONFCUT"

run_mutation_leg "mutation_g3_9_key" "G3.9" \
    "daemon.services.settings_service" \
    "tests/test_settings_resolution.py::TestManagedKeysConsistency::test_every_entry_is_consistent" \
    mutate_g3_9_key \
    "the MANAGED_KEYS registry loses the threshold key (the 27-pin breaks)" \
    "$PROJECT_DIR/tests"

run_mutation_leg "mutation_g3_10_comment" "G3.10" \
    "daemon.services.engine.metrics" \
    "$LE_DIR/test_cost_publish.py::TestTheEngineModuleComment::test_the_stale_clause_is_gone_and_the_correction_is_present" \
    mutate_g3_10_comment \
    "the engine module's stale 'P6 owns' clause comes back" \
    "$FARM_CONFCUT"

# Leg 29 — the CONTAINMENT check over the DECLARED change set. The base
# is the Phase-3 lane base (HEAD at $LANE_BASE). The declared set names
# EVERY path EXPLICITLY — never a glob, never an exclusion.
# ===========================================================================
echo "--- Leg 29: containment (Phase 3's DECLARED change set) ---"
DECLARED_CHANGE_SET=(
    "daemon/api.py"
    "daemon/compaction.py"
    "daemon/config.py"
    "daemon/graph.py"
    "daemon/manager.py"
    "daemon/migrations/versions/20261203_224715_create_llm_token_ledger.sql"
    "daemon/repositories/llm_token_ledger/__init__.py"
    "daemon/repositories/llm_token_ledger/models.py"
    "daemon/repositories/llm_token_ledger/repository.py"
    "daemon/services/engine/metrics.py"
    "daemon/services/learning_engine/lane_rollup.py"
    "daemon/services/learning_engine/m1_schema.py"
    "daemon/services/learning_engine/m1_sink.py"
    "daemon/services/learning_engine/threshold.py"
    "daemon/services/metrics_query/roster.py"
    "daemon/services/metrics_query/wiring/__init__.py"
    "daemon/services/metrics_query/wiring/adjudication.py"
    "daemon/services/metrics_query/wiring/learning_engine_cost.py"
    "daemon/services/settings_service.py"
    "daemon/services/skill_search_service.py"
    "daemon/services/symptom_repair_engine.py"
    "test/packs/learning_engine_cost_unit_test.sh"
    "tests/test_settings_resolution.py"
    "tests/unit/metrics/test_metrics_family_adjudication.py"
    "tests/unit/metrics/test_metrics_query_provider.py"
    "tests/unit/services/learning_engine/test_cost_publish.py"
    "tests/unit/services/learning_engine/test_lane_rollup.py"
    "tests/unit/services/learning_engine/test_m1_hot_path.py"
    "tests/unit/services/learning_engine/test_m1_ledger.py"
    "tests/unit/services/learning_engine/test_m1_shutdown.py"
    "tests/unit/services/learning_engine/test_m1_sink.py"
    "tests/unit/services/learning_engine/test_m1_sites.py"
    "tests/unit/services/learning_engine/test_report_contract_plan_audit.py"
    "tests/unit/services/learning_engine/test_threshold.py"
    ".agents/tester/PACKS.md"
    # The three PLANNING instruments (corrected by the planner in this
    # working tree) and the tester lane's Phase-3 RESULTS file.  Named
    # EXPLICITLY, like every other path: no glob, no exclusion, no
    # directory shorthand (the Phase-2 precedent: 21 -> 24).
    ".agents/shared/planning/learning-engine/architecture-recommendation.md"
    ".agents/shared/planning/learning-engine/decisions.md"
    ".agents/shared/planning/learning-engine/phase3-plan.md"
    ".agents/tester/RESULTS/2026-12-04-learning-engine-phase3-cost.md"
    # The PLANNER'S plan-set re-sync (P27, 2026-12-04) — the 66-site
    # citation re-sync changed the BYTES of every plan document, and
    # nine of them were NOT previously changed at all, so their PATHS
    # entered the changed set. Named EXPLICITLY, like every other
    # path: no glob, no exclusion, no directory shorthand.
    ".agents/shared/planning/learning-engine/_revision-2-addendum.md"
    ".agents/shared/planning/learning-engine/_revision-3-errata.md"
    ".agents/shared/planning/learning-engine/consolidation-map.md"
    ".agents/shared/planning/learning-engine/dark-switch-registry.md"
    ".agents/shared/planning/learning-engine/house-rules.md"
    ".agents/shared/planning/learning-engine/phase1-plan.md"
    ".agents/shared/planning/learning-engine/phase2-plan.md"
    ".agents/shared/planning/learning-engine/phase5-plan.md"
    ".agents/shared/planning/learning-engine/plan-overview.md"

)

contains_declared() {
    local token="$1"
    local d
    for d in "${DECLARED_CHANGE_SET[@]}"; do
        [ "$d" = "$token" ] && return 0
    done
    return 1
}

# The check is a PURE function of the list it is handed: it prints the
# FOREIGN paths and returns non-zero when one is outside the declared set.
containment_check() {
    local list="$1" foreign="" p
    while IFS= read -r p; do
        [ -z "$p" ] && continue
        if contains_declared "$p"; then
            :
        else
            foreign="$foreign $p"
        fi
    done <"$list"
    if [ -n "$foreign" ]; then
        echo "  containment: FOREIGN paths (outside the declared change set):"
        for p in $foreign; do echo "    $p"; done
        return 1
    fi
    return 0
}

CHANGED_FILE="$TMPM/changed.txt"
{
    git status --porcelain --untracked-files=all | sed 's/^...//'
    git diff --name-only "$LANE_BASE"
} | sort -u >"$CHANGED_FILE"
NCHANGED="$(grep -c . "$CHANGED_FILE" || true)"
echo "  containment: changed paths since $LANE_BASE (committed + working tree + untracked): $NCHANGED"
echo "  containment: the DECLARED set names ${#DECLARED_CHANGE_SET[@]} path(s), each EXPLICITLY (no glob, no exclusion):"
for d in "${DECLARED_CHANGE_SET[@]}"; do echo "    $d"; done
if [ "${NCHANGED:-0}" -lt 1 ]; then
    fail "containment: the measurement did not run (0 changed paths)"
else
    pass "containment: the measurement ran ($NCHANGED changed paths)"
fi
if containment_check "$CHANGED_FILE"; then
    pass "containment: every changed path is inside the DECLARED change set"
else
    fail "containment: a FOREIGN path was modified outside the declared change set"
fi

# --- the TEETH proof: the containment check must be able to FAIL. A dry
# run against a scratch list that injects one foreign path must NAME it
# and return non-zero. Nothing is written and no real file is touched.
echo "  containment: teeth (a foreign path injected into a scratch list must be NAMED and FAIL)"
TEETH_FILE="$TMPM/teeth.txt"
{
    echo "daemon/services/learning_engine/m1_sink.py"
    echo "daemon/services/learning_engine/budgets.py"
} >"$TEETH_FILE"
TEETH_OUT="$TMPM/teeth.out"
if containment_check "$TEETH_FILE" >"$TEETH_OUT" 2>&1; then
    fail "containment teeth: the dry run with an injected foreign path PASSED — the check is vacuous"
elif grep -q "daemon/services/learning_engine/budgets.py" "$TEETH_OUT"; then
    pass "containment teeth: the injected foreign path (daemon/services/learning_engine/budgets.py) was NAMED and the check FAILED"
    sed 's/^/    /' "$TEETH_OUT"
else
    fail "containment teeth: the check failed but did NOT name the foreign path"
    sed 's/^/    /' "$TEETH_OUT"
fi

# ===========================================================================
# Leg 30 — the pack's OWN registration (T3.8: an unregistered pack is an
# unenforced gate).
# ===========================================================================
echo "--- Leg 30: PACKS.md registration ---"
if [ -f "$PROJECT_DIR/test/packs/learning_engine_cost_unit_test.sh" ] && \
   grep -q "learning_engine_cost_unit_test" "$PROJECT_DIR/.agents/tester/PACKS.md"; then
    pass "PACKS.md registers learning_engine_cost_unit_test"
else
    fail "PACKS.md does NOT register learning_engine_cost_unit_test (an unregistered pack is an unenforced gate)"
fi

# ===========================================================================
# Leg 31 — the bare invocation self-check: no interpreter ⇒ exit 2, ONE
# FATAL remedy line, ZERO legs run.
# ===========================================================================
if [ -z "${LE_PACK_NO_SELFCHECK:-}" ]; then
    echo "--- Leg 31: the bare invocation (exit 2, ONE FATAL line, ZERO legs) ---"
    if [ -x "$PROJECT_DIR/.venv/bin/python" ]; then
        note "a tree-local .venv exists — the bare invocation would NOT abort; the self-check is skipped (surfaced, never silent)"
        skip "bare-invocation self-check skipped (a tree-local .venv exists)"
    else
        SELF_OUT="$TMPM/selfcheck.out"
        env -u ENSEMBLE_PYTEST_BIN LE_PACK_NO_SELFCHECK=1 \
            bash "$SCRIPT_DIR/learning_engine_cost_unit_test.sh" >"$SELF_OUT" 2>&1
        SELF_RC=$?
        SELF_FATAL="$(grep -c '^FATAL:' "$SELF_OUT" || true)"
        SELF_LEGS="$(grep -cE '^(--- Leg|--- mutation leg|  PASS:|  FAIL:|  SKIP:)' "$SELF_OUT" || true)"
        echo "  self-check: rc=$SELF_RC fatal_lines=$SELF_FATAL leg_lines=$SELF_LEGS"
        sed 's/^/    /' "$SELF_OUT"
        if [ "$SELF_RC" -eq 2 ] && [ "${SELF_FATAL:-0}" -eq 1 ] && [ "${SELF_LEGS:-0}" -eq 0 ]; then
            pass "the bare invocation exits 2 with ONE FATAL remedy line and ZERO legs run"
        else
            fail "the bare invocation did NOT exit 2 with one FATAL line and zero legs (rc=$SELF_RC fatal=$SELF_FATAL legs=$SELF_LEGS)"
        fi
    fi
fi

# ===========================================================================
# Leg 32 — the SECRET-FREE scan over the pack's OWN captured output.
#
# The capture is an ASYNCHRONOUS process substitution (> >(tee ...)), so
# the log LAGS the output. The scan covers the WHOLE run and is made
# RELIABLE by a sentinel — the sentinel is written into the capture pipe
# and is the LAST byte in it, so its appearance in the log proves the log
# holds every byte of the pack's output up to that point. If the sentinel
# has not surfaced, the capture's write ends are CLOSED (which forces
# `tee` to see EOF, drain and flush) and the poll is repeated; a capture
# that STILL does not surface the sentinel is reported as INCONCLUSIVE —
# never as a pass.
# ===========================================================================
echo "--- Leg 32: the secret-free scan (the pack's FULL captured output) ---"
KEYFILE="$TMPM/g3_secret_key.txt"
SECRET_OUT="$TMPM/g3_secret.out"
"${PGSCRUB[@]}" PYTHONPATH="$PROJECT_DIR" PYTHONDONTWRITEBYTECODE=1 LE_PACK_KEYFILE="$KEYFILE" "$PYTHON_BIN" - <<'PYEOF' >"$SECRET_OUT" 2>&1
import hashlib
import os

key = "sk-" + ("FAKE" * 6)
with open(os.environ["LE_PACK_KEYFILE"], "w", encoding="utf-8") as handle:
    handle.write(key + "\n")
print("G3_SECRET_KEY_SHA256_12: %s" % hashlib.sha256(key.encode("utf-8")).hexdigest()[:12])
PYEOF
sed 's/^/  /' "$SECRET_OUT"
G3_SENTINEL="G3_SECRET_FINAL_SCAN_SENTINEL_$$"
printf '%s\n' "$G3_SENTINEL"
G3_DRAINED=0
G3_WAITED=0
while [ "$G3_WAITED" -lt 40 ]; do
    if grep -Fq "$G3_SENTINEL" "$PACK_LOG" 2>/dev/null; then
        G3_DRAINED=1
        break
    fi
    G3_WAITED=$((G3_WAITED + 1))
    sleep 0.05
done
if [ "$G3_DRAINED" -eq 0 ]; then
    exec 1>&- 2>&-
    G3_WAITED=0
    while [ "$G3_WAITED" -lt 40 ]; do
        if grep -Fq "$G3_SENTINEL" "$PACK_LOG" 2>/dev/null; then
            G3_DRAINED=1
            break
        fi
        G3_WAITED=$((G3_WAITED + 1))
        sleep 0.05
    done
    exec 1>&9 2>&9
fi
G3_SHA="$(grep -oE 'G3_SECRET_KEY_SHA256_12: [0-9a-f]{12}' "$SECRET_OUT" 2>/dev/null | grep -oE '[0-9a-f]{12}' | head -1)"
if [ "$G3_DRAINED" -ne 1 ]; then
    fail "the secret-free scan could NOT confirm the capture drained (the sentinel never reached the log) — the scan is INCONCLUSIVE, not a pass"
elif [ ! -s "$KEYFILE" ]; then
    fail "the secret-free scan could not read the key material ($KEYFILE is missing or empty) — the scan is INCONCLUSIVE, not a pass"
elif grep -Fq -f "$KEYFILE" "$PACK_LOG"; then
    fail "the secret leaked into the pack's FULL captured output"
    grep -Fn -f "$KEYFILE" "$PACK_LOG" | sed 's/^/    /'
else
    pass "the pack's FULL captured output (every leg) carries no secret (sha256[:12] = ${G3_SHA})"
    # --- B4 (review blocker): the FULL-SCOPE enumeration covers the WHOLE
    # temp root INCLUDING the farm clones. The farm holds a full COPY of
    # the source tree and is where every mutation leg writes, so it is
    # exactly where a leaked secret would be planted; the pre-B4 bytes
    # excluded `*/farm/*` from the find, so the clones were never scanned
    # — that exclusion was an accident of the enumeration, not a
    # decision. The scan itself is ONE recursive process over the whole
    # root (`grep -r -l -F -f` — one spawn, no per-file process):
    # lowercase -r does NOT follow symlinks, so the farm's symlinked
    # non-target `daemon/` entries are not walked back into the worktree,
    # while the farm's own real files (the mutation targets and their
    # pristine copies) are regular files and ARE scanned. The KEYFILE is
    # excluded BY PATH: it IS the needle, not part of the haystack.
    SCAN_LIST="$TMPM/scan_files.txt"
    find "$TMPM" -type f | sort | grep -vF "$KEYFILE" >"$SCAN_LIST" || true
    echo "  the full-scope scan covers $(grep -c . "$SCAN_LIST" || true) captured file(s) under the temp root — the farm clones INCLUDED (the pre-B4 bytes excluded them):"
    sed 's/^/    /' "$SCAN_LIST"
    G3_SCAN_FAIL=0
    # The UNSCANNABLE net (policy unchanged): a captured file the scan
    # could not open is NAMED and fails the leg — never skipped silently.
    while IFS= read -r scanned; do
        [ -z "$scanned" ] && continue
        if [ ! -r "$scanned" ]; then
            echo "  UNSCANNABLE (not readable): $scanned"
            fail "a captured file could NOT be scanned (named, never skipped silently): $scanned"
            G3_SCAN_FAIL=1
        fi
    done <"$SCAN_LIST"
    # The ONE-PROCESS scan: full-recursive, fixed-string, patterns read
    # from the keyfile — one spawn for the whole root, farm included.
    G3_HITS="$TMPM/scan_hits.txt"
    grep -r -l -F -f "$KEYFILE" "$TMPM" >"$G3_HITS" 2>/dev/null || true
    while IFS= read -r leaked; do
        [ -z "$leaked" ] && continue
        [ "$leaked" = "$KEYFILE" ] && continue
        fail "the secret leaked into a captured file: $leaked"
        grep -Fn -f "$KEYFILE" "$leaked" | sed 's/^/    /'
        G3_SCAN_FAIL=1
    done <"$G3_HITS"
    # --- B4 TEETH: the farm scope is PROVEN on every run, house-style
    # (the containment leg's teeth): plant the fixture's needle inside a
    # farm-clone subdirectory, require the SAME one-process scan to
    # DETECT and NAME exactly that file, remove the plant, and require
    # the scan to be clean again. A scan that cannot see the farm fails
    # here instead of passing silently.
    G3_PLANT_DIR="$FARM/daemon/services/learning_engine"
    G3_PLANT="$G3_PLANT_DIR/planted_needle.txt"
    if [ -d "$G3_PLANT_DIR" ]; then
        cp "$KEYFILE" "$G3_PLANT"
        grep -r -l -F -f "$KEYFILE" "$TMPM" >"$G3_HITS" 2>/dev/null || true
        if grep -Fqx "$G3_PLANT" "$G3_HITS"; then
            note "farm-scope teeth: the planted needle was DETECTED and NAMED: $G3_PLANT"
        else
            fail "farm-scope teeth FAILED: the needle planted in the farm clone was NOT detected and named"
            echo "  teeth scan hits (expected to contain $G3_PLANT):"
            sed 's/^/    /' "$G3_HITS"
            G3_SCAN_FAIL=1
        fi
        rm -f "$G3_PLANT"
        grep -r -l -F -f "$KEYFILE" "$TMPM" >"$G3_HITS" 2>/dev/null || true
        if grep -vF "$KEYFILE" "$G3_HITS" | grep -q .; then
            fail "farm-scope teeth residue: hits remain after the plant was removed"
            grep -vF "$KEYFILE" "$G3_HITS" | sed 's/^/    /'
            G3_SCAN_FAIL=1
        fi
    else
        fail "farm-scope teeth could not run: the farm clone is absent at scan time ($G3_PLANT_DIR missing)"
        G3_SCAN_FAIL=1
    fi
    if [ "$G3_SCAN_FAIL" -eq 0 ]; then
        pass "every captured file under the pack's temp root (farm clones INCLUDED) was scanned and carries no secret; farm-scope teeth: plant -> DETECTED and NAMED -> removed -> clean"
    fi
fi

# ===========================================================================
# The summary, then the verdict.
# ===========================================================================
echo "  wall-clock: $((SECONDS - PACK_START))s (measured by the pack)"
echo "PASS=${PASSED} FAIL=${FAIL} SKIP=${SKIP}"
if [ "$FAIL" -eq 0 ]; then
    if [ "$SKIP" -gt 0 ]; then
        echo "RESULT: PASS (with $SKIP SKIPPED leg(s) — see the SKIP lines above; a skipped leg is NOT a green containment check)"
    else
        echo "RESULT: PASS"
    fi
    RUN_RC=0
else
    echo "RESULT: FAIL ($FAIL failures)"
    RUN_RC=1
fi
# B3: the capture-drain SENTINEL — the LAST byte written into the
# asynchronous capture. Its presence in $PACK_LOG proves the log holds
# every byte the run produced up to and including the verdict (the
# EXIT-trap retention polls for exactly this line before copying the
# log out to the stable runlog path).
SUMMARY_REACHED=1
echo "PACK_RUNLOG_SENTINEL_$$"
exit "$RUN_RC"
