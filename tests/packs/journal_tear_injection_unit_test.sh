#!/bin/bash
# ============================================================================
# tests/packs/journal_tear_injection_unit_test.sh — SLICE 2b NEW pack
# (upgrade-journal-tearproof plan §5.1 crash-injection + §5.2 the tear-class
# matrix + §5.3 pins 1/2/4)
#
# WHAT THIS PACK PINS:
#
#   §5.1 CRASH INJECTION — a ~2KB synthetic journal:
#     * EVERY byte offset of the candidate, in the python lane, IN-PROCESS
#       (ONE interpreter): (i) every proper PREFIX of the candidate is
#       DETECTABLE — journal_verdict_for_bytes(payload[:N]) answers
#       truncated | unbalanced, never ok / ok-with-trailing-bytes /
#       unavailable (a partial write can never read as a whole document);
#       (ii) crash point (a) — the write STOPS at N before the rename ⇒
#       the target is BYTE-IDENTICAL to the pre-write state, the orphan
#       tmp left behind is HARMLESS (every reader's verdict unchanged);
#       (iii) crash point (b) — the full write + rename ⇒ the target is
#       the COMPLETE new document, never a mix.
#     * the SHELL + LAUNCHER lanes at a DOCUMENTED sample (every 16th
#       offset + every history-entry boundary), the sample size asserted.
#     * ≥ 20 REAL SIGKILL legs — a child monkeypatches os.replace (or the
#       post-rename fsync seam) to `os.kill(os.getpid(), SIGKILL)`; the
#       target stays the previous good journal (crash point a) or lands as
#       the complete new document (crash point b).
#
#   §5.2 THE TEAR-CLASS MATRIX — every class T1–T8, emitted by
#   tests/helpers/journal_fixture_corpus.py (--emit-class … --all), judged
#   by ALL THREE lanes (shell journal_verdict / daemon
#   journal_verdict_for_bytes / launcher _js_journal_verdict) against the
#   ONE AGREED TOKEN table (reused verbatim from slice 1's
#   journal_tear_class_verdict_unit_test.sh — never re-derived from the
#   lanes under test).
#
#   §5.3 PINS — 1 (never partially written), 2 (orphan tmp is harmless),
#   4 (validate-before-promote: a torn candidate is REFUSED, the previous
#   journal stays byte-identical) — in the python AND the shell lanes.
#
# DISCRIMINATION NOTE (the RED proof): the crash-atomicity legs (rename)
# are GREEN on BOTH the slice-1 (9252be0a9) and post-2a trees BY
# CONSTRUCTION — temp+rename has been atomic all along. The legs that
# DISCRIMINATE the write-side hardening are the validate-before-promote
# pins (a torn candidate LANDS on the slice-1 writer) and the
# fsync-order pin. The pack's RED run on a scratch extraction of
# 9252be0a9 must be RED exactly on those legs — the pack labels each
# discriminating leg with `DISCRIMINATING` below.
#
# FENCE (plan §4 G5/G4): every fixture is a mktemp throwaway install under
# /tmp; FAKE_HOME + the escape guard; ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0
# pinned explicitly; the SIGKILL legs kill ONLY their own child (the child
# is a dedicated python process, never the pack's own process group).
#
# Run:   timeout 600 env -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD \
#            -u POSTGRES_HOST -u POSTGRES_PORT -u ENSEMBLE_SELF_ENV \
#            ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 \
#            bash tests/packs/journal_tear_injection_unit_test.sh
# ============================================================================

set -u

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
. "$REPO_ROOT/tests/upgrade_test_lib.sh"

LIBSH="$REPO_ROOT/scripts/upgrade/lib.sh"
LAUNCHER="$REPO_ROOT/launcher.sh"
GEN="$REPO_ROOT/tests/helpers/journal_fixture_corpus.py"

if [ -x "$REPO_ROOT/.venv/bin/python" ]; then
    PYVENV="$REPO_ROOT/.venv/bin/python"
elif [ -x /home/nea/ensemble-src/.venv/bin/python ]; then
    PYVENV="/home/nea/ensemble-src/.venv/bin/python"
else
    echo "FATAL: no .venv found (worktree or canonical main)" >&2
    exit 1
fi

PASS=0
FAIL=0
FAILED_TESTS=""

_pass() { PASS=$((PASS + 1)); }
_fail() {
    FAIL=$((FAIL + 1))
    FAILED_TESTS="$FAILED_TESTS
  ✗ $1"
    printf 'FAIL: %s\n' "$1" >&2
    [ $# -gt 1 ] && printf '      expected: %s\n      actual:   %s\n' "$2" "$3" >&2
}
assert_eq() {
    local name="$1" expected="$2" actual="$3"
    if [ "$expected" = "$actual" ]; then _pass; else _fail "$name" "$expected" "$actual"; fi
}
section() { printf '\n── %s\n' "$1"; }

PACK_START="$(date +%s)"

setup_fake_home
preflight_guard

FIX="$(mktemp -d /tmp/jtear-scratch.XXXXXX)"
_register_fixture "$FIX"
INSTALL_DIR="$FIX/install"
REL="$INSTALL_DIR/releases"
JP="$REL/state.json"
mkdir -p "$REL"

# the escape guard — the fixture install must never resolve live-shaped
resolved="$(cd "$INSTALL_DIR" && pwd -P)"
case "$resolved" in
    /home/nea/agents-ensemble*|"$HOME"/agents-ensemble*|/home/nea/ensemble-src*)
        printf 'FATAL: the fixture install resolved under a LIVE-SHAPED path (%s)\n' "$resolved" >&2
        exit 1
        ;;
    /tmp/*) ;;
    *) printf 'FATAL: the fixture install escapes /tmp (%s)\n' "$resolved" >&2; exit 1 ;;
esac

# ── the ~2KB synthetic journal (§5.1's SMALL journal) ─────────────────────
# journal-shaped: the seven top-level fields + a history of real rows
# (brackets inside strings included — the incident's class), compact
# separators + a trailing newline (the writers' shape).
build_doc_json() { # <n-history-rows> — stdout = the compact document
    "$PYVENV" - "$1" <<'PY'
import json, sys
n = int(sys.argv[1])
hist = []
for i in range(n):
    hist.append({
        "ts": f"2026-12-01T00:{i // 60:02d}:{i % 60:02d}Z",
        "event": "staged" if i % 3 == 0 else ("commit" if i % 3 == 1 else "boot"),
        "detail": f"row {i} [with brackets {i}] and \"quotes\" — detail {i}",
    })
doc = {
    "current": "v0.32.0",
    "previous": "v0.31.9",
    "in_flight": {"kind": "promote", "target": "v0.32.1", "run_id": "r-tear",
                   "started_at": "2026-12-01T00:00:00Z", "flipped": True,
                   "displaced_version": "v0.32.0"},
    "rollback_window_count": {"24h": 1, "window_start": "2026-12-01T00:00:00Z"},
    "cooldown_until": None,
    "quarantined": ["v0.31.7"],
    "history": hist,
}
print(json.dumps(doc, separators=(",", ":"), ensure_ascii=False))
PY
}

# ===========================================================================
section "§5.1 the every-byte-offset loop (python lane, ONE in-process interpreter)"
PAYLOAD="$(build_doc_json 12)"
printf '%s\n' "$PAYLOAD" > "$FIX/candidate.json"
# the pre-write state: a GOOD journal (history 10)
printf '%s\n' "$(build_doc_json 10)" > "$JP"
GOOD_J="$(cat "$JP")"

PY_SWEEP_OUT="$(cd "$REPO_ROOT" && JT_REPO_ROOT="$REPO_ROOT" ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 timeout 300 "$PYVENV" - \
    "$FIX/candidate.json" "$JP" <<'PY'
"""§5.1 the every-byte-offset sweep — ONE interpreter.

Prints exactly one line: `SWEEP-OK <prefix_n> <crash_a_n> <crash_b_n>` on
success, or `SWEEP-FAIL <leg> <detail>` on the first failure.
"""
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, os.environ["JT_REPO_ROOT"])
from daemon.tools.upgrade_journal import journal_verdict_for_bytes  # noqa: E402

cand_path = Path(sys.argv[1])
jp = Path(sys.argv[2])
payload = cand_path.read_bytes().rstrip(b"\n")

# ── (i) EVERY proper prefix is DETECTABLE ──
bad = None
for n in range(0, len(payload)):
    v = journal_verdict_for_bytes(payload[:n]).token
    if v in ("ok", "ok-with-trailing-bytes", "unavailable"):
        bad = f"prefix@{n} answered {v}"
        break
if bad:
    print(f"SWEEP-FAIL detectable-prefix {bad}")
    raise SystemExit(1)

pre_writes = 0
full_writes = 0
good_bytes = jp.read_bytes()

for n in range(0, len(payload) + 1):
    # ── (ii) crash point (a): the write STOPS at N before the rename.
    # Simulated by the MECHANISM itself: the tmp file (same dir) receives
    # the first N bytes and NO rename happens — a SIGKILL there cannot run
    # any cleanup handler, so the tmp is left ORPHANED.
    tmp = jp.with_name(f"{jp.name}.tmp.sweep.{n}")
    tmp.write_bytes(payload[:n])
    if jp.read_bytes() != good_bytes:
        print(f"SWEEP-FAIL crash-a-target-moved at {n}")
        tmp.unlink(missing_ok=True)
        raise SystemExit(1)
    if journal_verdict_for_bytes(jp.read_bytes()).token != "ok":
        print(f"SWEEP-FAIL crash-a-verdict-moved at {n}")
        tmp.unlink(missing_ok=True)
        raise SystemExit(1)
    tmp.unlink(missing_ok=True)
    pre_writes += 1
    # ── (iii) crash point (b): the FULL write + rename before the return.
    tmp.write_bytes(payload + b"\n")
    os.replace(tmp, jp)  # rename(2) is atomic — no partial target exists
    landed = jp.read_bytes()
    if landed != payload + b"\n":
        print(f"SWEEP-FAIL crash-b-target-not-complete at {n}")
        raise SystemExit(1)
    if journal_verdict_for_bytes(landed).token != "ok":
        print(f"SWEEP-FAIL crash-b-verdict-not-ok at {n}")
        raise SystemExit(1)
    full_writes += 1
    # restore the pre-write state for the next offset
    jp.write_bytes(good_bytes)

print(f"SWEEP-OK {pre_writes} {full_writes} {len(payload)}")
PY
)"
PY_SWEEP_RC=$?
case "$PY_SWEEP_OUT" in
    SWEEP-OK\ *)
        n_pre="$(printf '%s' "$PY_SWEEP_OUT" | awk '{print $2}')"
        n_full="$(printf '%s' "$PY_SWEEP_OUT" | awk '{print $3}')"
        n_bytes="$(printf '%s' "$PY_SWEEP_OUT" | awk '{print $4}')"
        _pass
        ;;
    *)
        _fail "§5.1 the every-byte-offset sweep (prefix-detectable + crash a/b)" \
            "SWEEP-OK <n> <n> <bytes>" "${PY_SWEEP_OUT:-rc=$PY_SWEEP_RC}"
        n_pre=0; n_full=0; n_bytes=0
        ;;
esac
assert_eq "§5.1: the crash-(a) sweep covered EVERY offset (N = 0..len)" "$((n_bytes + 1))" "$n_pre"
assert_eq "§5.1: the crash-(b) sweep covered EVERY offset (N = 0..len)" "$((n_bytes + 1))" "$n_full"
assert_eq "§5.1: the candidate is the ~2KB synthetic journal" "true" \
    "$([ "$n_bytes" -ge 1500 ] && [ "$n_bytes" -le 4000 ] && echo true || echo false)"

# ===========================================================================
section "§5.1 the shell + launcher lanes at a DOCUMENTED sample"
# every 16th offset + every history-entry boundary; the SAMPLE SIZE asserted.
# Offsets are CUTS — they must fall STRICTLY INSIDE the document (a cut at
# the document's own length is the complete document, not a tear).
PAY_LEN=$(( $(wc -c < "$FIX/candidate.json") - 1 ))   # minus the trailing newline
grep -abo '"ts":' "$FIX/candidate.json" | cut -d: -f1 > "$FIX/boundaries.txt"
{ awk -v n="$PAY_LEN" 'BEGIN{for(i=0;i<n;i+=16) print i}' ; cat "$FIX/boundaries.txt"; } \
    | sort -n -u | awk -v n="$PAY_LEN" '$1 > 0 && $1 < n' > "$FIX/sample.txt"
SAMPLE_N="$(wc -l < "$FIX/sample.txt" | tr -d ' ')"
assert_eq "§5.1: the documented sample is non-trivial (≥ (bytes/16) + the boundaries)" "true" \
    "$([ "$SAMPLE_N" -ge $((PAY_LEN / 16)) ] && echo true || echo false)"

# materialize the sampled cuts and run BOTH shell lanes over them
: > "$FIX/sample-results.tsv"
while read -r off; do
    [ "$off" -eq 0 ] && continue
    head -c "$off" "$FIX/candidate.json" > "$JP"
    sv="$(INSTALL_DIR="$INSTALL_DIR" bash -c '
        . "'"$LIBSH"'" >/dev/null 2>&1
        journal_verdict "$1" 2>/dev/null' _ "$JP")"
    lv="$(INSTALL_DIR="$INSTALL_DIR" bash -c '
        . "'"$LAUNCHER"'" >/dev/null 2>&1
        _js_journal_verdict "$1" 2>/dev/null' _ "$JP")"
    printf '%s\t%s\t%s\n' "$off" "$sv" "$lv" >> "$FIX/sample-results.tsv"
done < "$FIX/sample.txt"
printf '%s\n' "$(build_doc_json 10)" > "$JP"   # restore the good journal

BAD_SAMPLE="$(awk -F'\t' '$2 != "truncated" && $2 != "unbalanced" {print "shell@" $1 "=" $2} $3 != "truncated" && $3 != "unbalanced" {print "launcher@" $1 "=" $3}' "$FIX/sample-results.tsv")"
if [ -z "$BAD_SAMPLE" ]; then
    _pass
else
    _fail "§5.1 the sampled cuts: shell+launcher lanes answer truncated|unbalanced at EVERY sampled offset" \
        "no ok/ok-with-trailing-bytes/unavailable on any cut" "$BAD_SAMPLE"
fi
SAMPLE_RUN_N="$(wc -l < "$FIX/sample-results.tsv" | tr -d ' ')"
assert_eq "§5.1: every sampled offset actually RAN in both lanes" "$SAMPLE_N" "$SAMPLE_RUN_N"

# ===========================================================================
section "§5.1 the REAL SIGKILL legs (≥ 20 offsets, both crash points)"
# A dedicated child monkeypatches os.replace (crash point a) or the
# post-rename dir-fsync seam (crash point b) to SIGKILL itself; the parent
# asserts the target. The child is its OWN process — the pack survives.
mkdir -p "$FIX/killkids"
CHILD="$FIX/killkids/child.py"
cat > "$CHILD" <<'PY'
import json
import os
import signal
import sys
from pathlib import Path

sys.path.insert(0, os.environ["JT_REPO_ROOT"])
from daemon.tools import upgrade_journal as uj  # noqa: E402

install = Path(sys.argv[1])
n_hist = int(sys.argv[2])
point = sys.argv[3]          # "pre" (before the rename) | "post" (after it)
expect_path = Path(sys.argv[4])

# The rows are DELIBERATELY long: the live journal carries a 10-row
# history, and the write path's predicate 2 REFUSES a candidate whose
# history is SHORTER than the live one (that refusal is a different pin
# — here the child must reach the RENAME, so its candidate must be
# strictly longer).
hist = [
    {
        "ts": f"2026-12-01T01:{i // 60:02d}:{i % 60:02d}Z",
        "event": "killprobe",
        "detail": f"k {i} " + ("x" * 160),
    }
    for i in range(n_hist)
]
doc = {
    "current": "v0.32.0",
    "previous": "v0.31.9",
    "in_flight": None,
    "rollback_window_count": {"24h": 0, "window_start": None},
    "cooldown_until": None,
    "quarantined": [],
    "history": hist,
}
payload = (json.dumps(doc, separators=(",", ":"), ensure_ascii=False) + "\n").encode("utf-8")
expect_path.write_bytes(payload)

if point == "pre":
    def killed_replace(src, dst):
        os.kill(os.getpid(), signal.SIGKILL)
    os.replace = killed_replace
else:
    def killed_fsync(directory):
        os.kill(os.getpid(), signal.SIGKILL)
    uj._fsync_dir = killed_fsync

uj.journal_write(install, doc)
print("CHILD-SURVIVED")   # NEVER reached when the kill lands
PY

SIGKILL_N=0
SIGKILL_FAIL=""
for i in $(seq 1 20); do
    n=$((14 + i * 3))
    exp="$FIX/killkids/expect-$i.bin"
    timeout 30 env JT_REPO_ROOT="$REPO_ROOT" ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 \
        "$PYVENV" "$CHILD" "$INSTALL_DIR" "$n" pre "$exp" >/dev/null 2>&1
    rc=$?
    if [ "$rc" -ne 137 ]; then
        SIGKILL_FAIL="$SIGKILL_FAIL pre-$i(rc=$rc)"
        continue
    fi
    if [ "$(cat "$JP")" != "$GOOD_J" ]; then
        SIGKILL_FAIL="$SIGKILL_FAIL pre-$i(target-moved)"
        continue
    fi
    SIGKILL_N=$((SIGKILL_N + 1))
done
# crash point (b): kill AFTER the rename ⇒ the target IS the new document
for i in 1 2 3 4; do
    n=$((80 + i * 7))
    exp="$FIX/killkids/expect-post-$i.bin"
    timeout 30 env JT_REPO_ROOT="$REPO_ROOT" ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 \
        "$PYVENV" "$CHILD" "$INSTALL_DIR" "$n" post "$exp" >/dev/null 2>&1
    rc=$?
    if [ "$rc" -ne 137 ]; then
        SIGKILL_FAIL="$SIGKILL_FAIL post-$i(rc=$rc)"
        continue
    fi
    if ! cmp -s "$JP" "$exp"; then
        SIGKILL_FAIL="$SIGKILL_FAIL post-$i(target-not-complete)"
        continue
    fi
    SIGKILL_N=$((SIGKILL_N + 1))
done
assert_eq "§5.1: all 24 REAL SIGKILL legs kept the target whole (20 pre-rename + 4 post-rename)" \
    "24" "$SIGKILL_N"
[ -z "$SIGKILL_FAIL" ] || _fail "§5.1: the SIGKILL leg failures" "none" "$SIGKILL_FAIL"
printf '%s\n' "$GOOD_J" > "$JP"   # restore the good journal

# a STRUCTURALLY CLEAN candidate (plain rows — the bash fallback's §3.3
# structural gate refuses in-string brackets/quotes, the very class the
# gate exists for; the leg is about the CRASH POINT, not the candidate's
# shape)
build_doc_json_clean() { # <n-history-rows> — stdout = the compact document
    "$PYVENV" - "$1" <<'PY'
import json, sys
n = int(sys.argv[1])
hist = [
    {"ts": f"2026-12-01T00:{i // 60:02d}:{i % 60:02d}Z", "event": "killprobe", "detail": f"row {i}"}
    for i in range(n)
]
doc = {
    "current": "v0.32.0",
    "previous": "v0.31.9",
    "in_flight": None,
    "rollback_window_count": {"24h": 0, "window_start": None},
    "cooldown_until": None,
    "quarantined": [],
    "history": hist,
}
print(json.dumps(doc, separators=(",", ":"), ensure_ascii=False))
PY
}

# ── the shell lane's REAL SIGKILL (the bash fallback write path) ─────────
# The candidate carries MORE history rows than the live journal (10 rows):
# the write path's predicate 2 REFUSES a candidate whose history is
# SHORTER than the live one — that refusal is a DIFFERENT pin, and here
# the child must reach the RENAME to be killed there.
SHIM="$(mktemp -d /tmp/jtear-shim-scratch.XXXXXX)"
_register_fixture "$SHIM"
# the shim kills the WRITER (the bash that called mv), not itself: the
# writer exports its own pid (KILL_PID) before the write — a real SIGKILL
# between the write and the rename (the orphan tmp is then left behind,
# exactly as a crashed writer would).
printf '#!/bin/sh\nkill -9 "$KILL_PID"\n' > "$SHIM/mv"
chmod +x "$SHIM/mv"
for tool in wc tr mkdir dirname rm grep ls awk cat sed head; do
    ln -s "$(command -v "$tool")" "$SHIM/$tool" 2>/dev/null || true
done
SH_KILL_FAIL=""
BASH_ABS="$(command -v bash)"
for i in 1 2; do
    SH_KILL_CAND="$(build_doc_json_clean 14)"
    INSTALL_DIR="$INSTALL_DIR" PATH="$SHIM" "$BASH_ABS" -c '
        . "'"$LIBSH"'" >/dev/null 2>&1
        export KILL_PID=$$
        journal_write "$1"
    ' _ "$SH_KILL_CAND" >"$FIX/shell-kill-$i.out" 2>&1
    rc=$?
    if [ "$rc" != "137" ]; then
        printf 'DEBUG shell-kill leg%s rc=%s cand_len=%s out: %s\n' \
            "$i" "$rc" "${#SH_KILL_CAND}" \
            "$(tail -2 "$FIX/shell-kill-$i.out" | tr '\n' '|')" >&2
    fi
    if [ "$rc" -ne 137 ]; then SH_KILL_FAIL="$SH_KILL_FAIL leg$i(rc=$rc)"; continue; fi
    if [ "$(cat "$JP")" != "$GOOD_J" ]; then SH_KILL_FAIL="$SH_KILL_FAIL leg$i(target-moved)"; continue; fi
done
assert_eq "§5.1: the shell-lane REAL SIGKILL between write and rename keeps the target byte-identical (2 legs)" \
    "" "$SH_KILL_FAIL"
# the orphan tmp the SIGKILL left behind is present and HARMLESS
ORPHANS="$(ls "$REL"/state.json.tmp.* 2>/dev/null | wc -l | tr -d ' ')"
assert_eq "§5.1: the shell SIGKILL left the orphan tmp (the crash happened where simulated)" "true" \
    "$([ "${ORPHANS:-0}" -ge 1 ] && echo true || echo false)"

# ===========================================================================
section "§5.3 pin 2 — the orphan tmp is harmless (DISCRIMINATION-INDEPENDENT)"
printf 'THIS IS GARBAGE, NOT JSON — an orphan tmp' > "$REL/state.json.tmp.orphan.1.2.3"
PV="$(INSTALL_DIR="$INSTALL_DIR" bash -c '
    . "'"$LIBSH"'" >/dev/null 2>&1
    journal_verdict "$1" 2>/dev/null' _ "$JP")"
LV="$(INSTALL_DIR="$INSTALL_DIR" bash -c '
    . "'"$LAUNCHER"'" >/dev/null 2>&1
    _js_journal_verdict "$1" 2>/dev/null' _ "$JP")"
assert_eq "pin 2: the journal verdict with the garbage orphan tmp present" "ok" "$PV"
assert_eq "pin 2: the launcher verdict with the garbage orphan tmp present" "ok" "$LV"
ORPHAN_READ="$(INSTALL_DIR="$INSTALL_DIR" bash -c '
    . "'"$LIBSH"'" >/dev/null 2>&1
    journal_read >/dev/null 2>&1 && echo READABLE || echo BROKEN' )"
assert_eq "pin 2: journal_read still parses the journal (the tmp is never mistaken for it)" "READABLE" "$ORPHAN_READ"

# ===========================================================================
section "§5.3 pin 4 — validate-before-promote: a torn candidate is REFUSED (DISCRIMINATING)"
# SHELL lane: a torn CANDIDATE STRING through lib.sh journal_write ⇒
# refused + the journal byte-identical.  On the slice-1 writer this
# candidate LANDS (the validation gate does not exist yet) — the RED leg.
TORN_CANDIDATE='{"current":"v0.32.0","previous":"v0.31.9","in_flight":null,"rollback_window_count":{"24h":0,"window_start":null},"cooldown_until":null,"quarantined":[],"history":[{"ts":"2026-12-01T00:00:00Z","event":"torn","detail":"unterminated [ brace}'
before="$(printf '%s' "$GOOD_J" | sha256sum | cut -d' ' -f1)"
SH_TORN_RC="$(INSTALL_DIR="$INSTALL_DIR" bash -c '
    . "'"$LIBSH"'" >/dev/null 2>&1
    journal_write "$1" >/dev/null 2>&1
    echo $?' _ "$TORN_CANDIDATE")"
after="$(printf '%s' "$(cat "$JP")" | sha256sum | cut -d' ' -f1)"
assert_eq "pin 4 (sh): the torn candidate is REFUSED (rc ≠ 0)" "true" "$([ "$SH_TORN_RC" != "0" ] && echo true || echo false)"
assert_eq "pin 4 (sh): the journal stays BYTE-IDENTICAL after the refusal" "$before" "$after"

# PYTHON lane: the same refusal via the write path's validation gate —
# the driver monkeypatches the serializer to emit TORN bytes; on the
# slice-1 tree there is no gate ⇒ the candidate LANDS (RED there).
PY_TORN_OUT="$(cd "$REPO_ROOT" && JT_REPO_ROOT="$REPO_ROOT" ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 timeout 60 "$PYVENV" - "$INSTALL_DIR" <<'PY'
import os
import sys
from pathlib import Path

sys.path.insert(0, os.environ["JT_REPO_ROOT"])
from daemon.tools import upgrade_journal as uj

install = Path(sys.argv[1])
jp = uj.journal_path(install)
before = jp.read_bytes()
real_compact = uj._compact_json
uj._compact_json = lambda data: '{"torn candidate no closing brace'  # torn bytes
try:
    uj.journal_write(install, {"current": "vX"})
    print("PY-TORN LANDED")       # the slice-1 behaviour — RED
except uj.JournalTorn:
    if jp.read_bytes() == before:
        print("PY-TORN REFUSED")
    else:
        print("PY-TORN REFUSED-BUT-TARGET-MOVED")
except Exception as exc:  # noqa: BLE001
    print(f"PY-TORN OTHER {type(exc).__name__}")
finally:
    uj._compact_json = real_compact
PY
)"
case "$PY_TORN_OUT" in
    "PY-TORN REFUSED") _pass ;;
    *) _fail "pin 4 (py): the torn candidate is REFUSED, the target byte-identical" \
        "PY-TORN REFUSED" "$PY_TORN_OUT" ;;
esac

# ── the fsync-ORDER pin (§3.2 row 10, DISCRIMINATING on the slice-1 tree):
# fsync(tmp) BEFORE os.replace, fsync(dir) AFTER — a dynamic order pin on
# the real write path.
PY_FSYNC_OUT="$(cd "$REPO_ROOT" && JT_REPO_ROOT="$REPO_ROOT" ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 timeout 60 "$PYVENV" - "$INSTALL_DIR" <<'PY'
import os
import sys
from pathlib import Path

sys.path.insert(0, os.environ["JT_REPO_ROOT"])
from daemon.tools import upgrade_journal as uj

install = Path(sys.argv[1])
events: list[str] = []
real_fsync = os.fsync
real_replace = os.replace
real_fsync_dir = uj._fsync_dir


def spy_fsync(fd):
    try:
        name = os.path.basename(os.readlink(f"/proc/self/fd/{fd}"))
    except OSError:
        name = "?"
    events.append(f"fsync:{name}")
    return real_fsync(fd)


def spy_replace(src, dst):
    events.append("replace")
    return real_replace(src, dst)


def spy_fsync_dir(directory):
    events.append("fsync-dir")
    return real_fsync_dir(directory)


os.fsync = spy_fsync
os.replace = spy_replace
uj._fsync_dir = spy_fsync_dir
doc = uj.journal_read(install)
uj.journal_write(install, doc)
seq = [e.split(":")[0] if e.startswith("fsync-dir") else e for e in events]
file_fsync_idx = next((i for i, e in enumerate(events) if e.startswith("fsync:") and "tmp" in e), None)
replace_idx = next((i for i, e in enumerate(events) if e == "replace"), None)
dir_fsync_idx = next((i for i, e in enumerate(events) if e == "fsync-dir"), None)
if None in (file_fsync_idx, replace_idx, dir_fsync_idx):
    print(f"PY-FSYNC MISSING {events}")
elif file_fsync_idx < replace_idx < dir_fsync_idx:
    print("PY-FSYNC ORDERED")
else:
    print(f"PY-FSYNC WRONG {events}")
PY
)"
case "$PY_FSYNC_OUT" in
    "PY-FSYNC ORDERED") _pass ;;
    *) _fail "pin (a): fsync(tmp) BEFORE the rename, fsync(dir) AFTER (the real path, dynamic)" \
        "PY-FSYNC ORDERED" "$PY_FSYNC_OUT" ;;
esac

# ===========================================================================
section "§5.2 the tear-class matrix — T1–T8 across ALL THREE lanes (ONE agreed token)"
[ -f "$GEN" ] || { echo "FATAL: the tear-class generator is missing: $GEN" >&2; exit 1; }
VAR="$FIX/variants"
mkdir -p "$VAR"
: > "$FIX/inventory.tsv"
for cls in T1 T2 T3 T4 T5 T6 T7 T8; do
    "$PYVENV" "$GEN" --emit-class "$cls" --all > "$FIX/inv.$cls.tsv" 2>/dev/null \
        || { echo "FATAL: generator failed for $cls" >&2; exit 1; }
    while IFS=$'\t' read -r name sha bytes; do
        [ -n "$name" ] || continue
        printf '%s\t%s\t%s\t%s\n' "$cls" "$name" "$sha" "$bytes" >> "$FIX/inventory.tsv"
    done < "$FIX/inv.$cls.tsv"
done

# materialize every variant (the SAME knob sweep slice 1 uses)
knob_for() {
    case "$1" in
        T1|T2|T4|T5|T6) printf '%s' "${2##*-}" ;;
        T3) case "$2" in *brace*) printf '0' ;; *) printf '1' ;; esac ;;
        T7) printf '0' ;;
        T8) printf 'SWEEP' ;;
    esac
}
MATERIALISED=0
while IFS=$'\t' read -r cls name sha bytes; do
    knob="$(knob_for "$cls" "$name")"
    f="$VAR/$name.json"
    if [ "$knob" = "SWEEP" ]; then
        for k in $(seq 0 40); do
            "$PYVENV" "$GEN" --emit-class "$cls" --offset "$k" > "$f.cand" 2>/dev/null
            [ "$(sha256sum "$f.cand" | cut -d' ' -f1)" = "$sha" ] && { mv "$f.cand" "$f"; break; }
        done
    else
        "$PYVENV" "$GEN" --emit-class "$cls" --offset "$knob" > "$f" 2>/dev/null
    fi
    [ -f "$f" ] && [ "$(sha256sum "$f" | cut -d' ' -f1)" = "$sha" ] && MATERIALISED=$((MATERIALISED + 1))
done < "$FIX/inventory.tsv"
assert_eq "§5.2: every generated variant materialised (byte-exact vs the inventory)" "30" "$MATERIALISED"

# ── ONE AGREED TOKEN per variant — slice 1's expected-token table, reused
# VERBATIM (never re-derived from the lanes under test).
cat > "$FIX/expect.tsv" <<'EXPECT'
T1-at-bracket-000084	unbalanced	unbalanced	P4: the cut leaves an UNCLOSED OPENER outside a string
T1-at-quote-000009	truncated	truncated	P3: the cut leaves the string literal unterminated (EOF in a string)
T1-in-string-000003	truncated	truncated	P3: the cut is INSIDE a string literal
T1-out-of-string-000020	unbalanced	unbalanced	P4: the cut leaves an unclosed opener outside a string
T1-at-quarter-000099	truncated	truncated	P3: the cut lands inside a string literal
T1-at-half-000199	truncated	truncated	P3: the cut lands inside a string literal
T1-at-three-quarters-000298	unbalanced	unbalanced	P4: the cut leaves an unclosed opener outside a string
T2-fragment-0	ok-with-trailing-bytes	ok-with-trailing-bytes	P2: a complete JSON value parsed, trailing bytes follow (F1)
T2-fragment-1	ok-with-trailing-bytes	ok-with-trailing-bytes	P2: a complete JSON value parsed, trailing bytes follow (F1)
T2-fragment-2	ok-with-trailing-bytes	ok-with-trailing-bytes	P2: a complete JSON value parsed, trailing bytes follow (F1)
T3-stray-brace	ok-with-trailing-bytes	ok-with-trailing-bytes	P2 (plan §5.2 T3 CHANGED): the prefix parses, so P2 wins; the stray closer is trailing bytes
T3-stray-bracket	ok-with-trailing-bytes	ok-with-trailing-bytes	P2 (plan §5.2 T3 CHANGED): the prefix parses, so P2 wins; the stray closer is trailing bytes
T4-head-of-newer-000001	ok-with-trailing-bytes	ok-with-trailing-bytes	P2: a complete JSON value parsed, the head of a newer document follows
T4-head-of-newer-000016	ok-with-trailing-bytes	ok-with-trailing-bytes	P2: a complete JSON value parsed, the head of a newer document follows
T4-head-of-newer-000064	ok-with-trailing-bytes	ok-with-trailing-bytes	P2: a complete JSON value parsed, the head of a newer document follows
T4-head-of-newer-000199	ok-with-trailing-bytes	ok-with-trailing-bytes	P2: a complete JSON value parsed, the head of a newer document follows
T5-nul-at-start-000000	ok	unavailable	T5 EXEMPTION: the NUL is DROPPED by the processed-bytes domain (the document stays complete)
T5-nul-at-quarter-000099	ok	unavailable	T5 EXEMPTION: the NUL is DROPPED by the processed-bytes domain (the document stays complete)
T5-nul-at-half-000199	ok	unavailable	T5 EXEMPTION: the NUL is DROPPED by the processed-bytes domain (the document stays complete)
T5-nul-at-three-quarters-000298	ok	unavailable	T5 EXEMPTION: the NUL is DROPPED by the processed-bytes domain (the document stays complete)
T5-nul-at-last-byte-000397	ok	unavailable	T5 EXEMPTION: the NUL is DROPPED by the processed-bytes domain (the document stays complete)
T5-nul-in-string-000003	ok	unavailable	T5 EXEMPTION: the NUL is DROPPED by the processed-bytes domain (the document stays complete)
T6-split-utf8-000278	truncated	truncated	P3: the cut is inside a multi-byte sequence, inside a string literal
T6-split-utf8-000279	truncated	truncated	P3: the cut is inside a multi-byte sequence, inside a string literal
T6-split-utf8-000282	truncated	truncated	P3: the cut is inside a multi-byte sequence, inside a string literal
T7-valid	ok	ok	P2: a complete document plus a trailing newline (a newline is NOT trailing bytes)
T8-eof-in-string-000009	truncated	truncated	P3: the string's closing quote is removed -> EOF inside a string (the X1 row)
T8-eof-in-string-000019	truncated	truncated	P3: the string's closing quote is removed -> EOF inside a string (the X1 row)
T8-eof-in-string-000243	truncated	truncated	P3: the string's closing quote is removed -> EOF inside a string (the X1 row)
T8-eof-in-string-000394	truncated	truncated	P3: the string's closing quote is removed -> EOF inside a string (the X1 row)
EXPECT

# the daemon lane: ONE interpreter over ALL variants
DAEMON_OUT="$FIX/daemon-lane.tsv"
(
    cd "$REPO_ROOT" && JT_REPO_ROOT="$REPO_ROOT" ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 timeout 120 \
        "$PYVENV" - "$VAR" <<'PY'
import os
import sys
from pathlib import Path

sys.path.insert(0, os.environ["JT_REPO_ROOT"])
from daemon.tools.upgrade_journal import journal_verdict_for_bytes  # noqa: E402

vardir = Path(sys.argv[1])
for f in sorted(vardir.glob("*.json")):
    print(f"{f.stem}\t{journal_verdict_for_bytes(f.read_bytes()).token}")
PY
) > "$DAEMON_OUT" 2>/dev/null
# the shell + launcher lanes
: > "$FIX/shell-lane.tsv"
: > "$FIX/launcher-lane.tsv"
for f in "$VAR"/*.json; do
    b="$(basename "$f" .json)"
    sv="$(INSTALL_DIR="$INSTALL_DIR" bash -c '
        . "'"$LIBSH"'" >/dev/null 2>&1
        journal_verdict "$1" 2>/dev/null' _ "$f")"
    lv="$(INSTALL_DIR="$INSTALL_DIR" bash -c '
        . "'"$LAUNCHER"'" >/dev/null 2>&1
        _js_journal_verdict "$1" 2>/dev/null' _ "$f")"
    printf '%s\t%s\n' "$b" "$sv" >> "$FIX/shell-lane.tsv"
    printf '%s\t%s\n' "$b" "$lv" >> "$FIX/launcher-lane.tsv"
done

# judge: every variant × every lane against the table (a missing lane run
# is a FAIL, not a skip)
TOKEN_VIOLATIONS="$(awk -F'\t' '
    FILENAME ~ /expect/ { exp_shell[$1] = $2; exp_launch[$1] = $3; next }
    FILENAME ~ /shell-lane/ { shell[$1] = $2; next }
    FILENAME ~ /launcher-lane/ { launch[$1] = $2; next }
    FILENAME ~ /daemon-lane/ { daemon[$1] = $2; next }
    END {
        n = 0
        for (name in exp_shell) {
            n++
            if (shell[name] != exp_shell[name]) print name " SHELL=" shell[name] " WANT=" exp_shell[name]
            if (launch[name] != exp_launch[name]) print name " LAUNCHER=" launch[name] " WANT=" exp_launch[name]
            if (daemon[name] != exp_shell[name]) print name " DAEMON=" daemon[name] " WANT=" exp_shell[name]
            if (!(name in shell)) print name " SHELL-MISSING"
            if (!(name in launch)) print name " LAUNCHER-MISSING"
            if (!(name in daemon)) print name " DAEMON-MISSING"
        }
        print "JUDGED=" n
    }
' "$FIX/expect.tsv" "$FIX/shell-lane.tsv" "$FIX/launcher-lane.tsv" "$DAEMON_OUT")"
JUDGED_N="$(printf '%s\n' "$TOKEN_VIOLATIONS" | sed -n 's/^JUDGED=//p')"
VIOLATIONS_ONLY="$(printf '%s\n' "$TOKEN_VIOLATIONS" | grep -v '^JUDGED=' || true)"
if [ -z "$VIOLATIONS_ONLY" ] && [ "$JUDGED_N" -ge 30 ]; then
    _pass
else
    _fail "§5.2: ONE AGREED TOKEN across the three lanes for every T1–T8 variant (30)" \
        "0 violations, all 30 in all 3 lanes" "${VIOLATIONS_ONLY:-judged=$JUDGED_N daemon-runs=$(wc -l < "$DAEMON_OUT" | tr -d ' ')}"
fi

# ===========================================================================
section "wall clock"
PACK_END="$(date +%s)"
ELAPSED=$((PACK_END - PACK_START))
printf 'PACK WALL CLOCK: %ss (cap 600s)\n' "$ELAPSED"
assert_eq "the pack stays under the 600s cap" "true" "$([ "$ELAPSED" -lt 600 ] && echo true || echo false)"

# ===========================================================================
section "summary"
printf 'PASS=%s FAIL=%s\n' "$PASS" "$FAIL"
if [ "$FAIL" -gt 0 ]; then
    printf 'FAILED:%s\n' "$FAILED_TESTS"
    exit 1
fi
printf '=== ALL TESTS PASSED ===\n'
exit 0
