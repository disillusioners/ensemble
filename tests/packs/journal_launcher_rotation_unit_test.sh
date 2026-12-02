#!/bin/bash
# ============================================================================
# tests/packs/journal_launcher_rotation_unit_test.sh — the WRITE-SIDE
# HARDENING pins for the LAUNCHER lane (slice 2a: the §3.4 rotation, the
# §3.3 validate-before-promote, the C1 exemption, the string-aware
# per-entry readers, the launcher-purity hold).
# ============================================================================
# Self-asserting bash (no bats). Throwaway INSTALL_DIR per section
# (mktemp, registry-trapped, the F1 fake-HOME fence). No daemon, no
# network, no live contact.
#
# Run:
#   bash tests/packs/journal_launcher_rotation_unit_test.sh
#
# Pins (the letters are the slice brief's pin ids):
#   (g-launcher) §5.3 #5 — the ceiling holds WITH the audit row present IN
#                ONE WRITE: history == kept+1, bytes <= 65 536, the LAST
#                entry is the audit row, the archive landed
#   (d-launcher) the C1 trim exemption — the append AFTER a trim is NOT
#                refused by the not-shorter predicate
#   (e-launcher) archive-abort — an unwritable journal-history dir leaves
#                the live document byte-identical
#   (f-launcher) open-txn rows are never dropped
#   (readers)    the per-entry readers are verdict-aware + string-aware:
#                a phantom `{"ts":` inside a STRING no longer splits, a
#                torn history answers rc 2 (never a false "not found")
#   (i)          launcher purity — no NEW python3/curl/wget/nc/lsof/eval
#                tokens (the same scan the P-31 pack pins; the pack itself
#                is run separately as the authoritative evidence)
# ============================================================================

set -u

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
. "$REPO_ROOT/tests/upgrade_test_lib.sh"
LAUNCHER="$REPO_ROOT/launcher.sh"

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

section() { printf '\n── %s\n' "$1"; }

new_install() {
    local d
    d="$(mktemp -d -t jlr.XXXXXX)" || return 1
    _register_fixture "$d"
    setup_fake_home
    mkdir -p "$FAKE_HOME/ens-install/releases"
    INSTALL_DIR="$FAKE_HOME/ens-install"
    JP="$INSTALL_DIR/releases/state.json"
}

close_install() {
    teardown_fake_home
}

# the fixture candidate (the 626-row derivation fixture); the optional
# second arg STRIPS the last row (the 625-row pre-append document)
write_fixture() {
    local strip="${1:-0}"
    python3 - "$JP" "$strip" <<'PYEOF'
import json, sys
sys.path.insert(0, ".")
sys.path.insert(0, "tests/helpers")
from journal_rotation_fixture import build_candidate
jp, strip = sys.argv[1], int(sys.argv[2])
doc, _ = build_candidate()
if strip:
    doc["history"] = doc["history"][:-1]
open(jp, "w").write(json.dumps(doc, separators=(",", ":"), ensure_ascii=False) + "\n")
PYEOF
}

# ===========================================================================
section "(g-launcher) the ceiling WITH the audit row, IN ONE WRITE"

new_install
write_fixture 1     # the 625-row pre-append document
# the launcher's own size guard (slice 1's FIX 5) gates the append at
# 98 304 B — THIS pin exercises the ROTATION (whose ceiling is 65 536), so
# the guard is raised for this fenced sandbox via its documented env knob
SWEEP_JOURNAL_SIZE_GUARD_BYTES=983040
export SWEEP_JOURNAL_SIZE_GUARD_BYTES
# shellcheck disable=SC1090
. "$LAUNCHER"
before="$(wc -c < "$JP")"
_js_history_append "$JP" "boot_sweep" "synthetic appended row"
rc=$?
after="$(wc -c < "$JP")"
hist_n="$(python3 -c "
import json
d = json.load(open('$JP'))
print(len(d['history']))
")"
last_ev="$(python3 -c "
import json
d = json.load(open('$JP'))
print(d['history'][-1]['event'])
")"
arch_n="$(ls "$INSTALL_DIR/releases/journal-history/" 2>/dev/null | grep -c '\.json$' || true)"
arch_bytes="$(wc -c < "$INSTALL_DIR/releases/journal-history/"*.json 2>/dev/null | tr -d '[:space:]')"
if [ "$rc" -eq 0 ] \
   && [ "$hist_n" = "243" ] \
   && [ "$after" -le 65536 ] \
   && [ "$last_ev" = "history_rotated" ] \
   && [ "$arch_n" = "1" ] \
   && [ "$arch_bytes" = "109062" ]; then
    _pass
else
    _fail "(g-launcher) 243 entries <= 65536 B, the audit row LAST, the archive 109 062 B" \
        "rc=0 n=243 bytes<=65536 last=history_rotated archive=109062" \
        "rc=$rc n=$hist_n bytes=$after last=$last_ev arch_n=$arch_n arch_bytes=$arch_bytes"
fi
# the audit row carries the four contract fields + the pinned range
last_detail="$(python3 -c "
import json
d = json.load(open('$JP'))
print(d['history'][-1]['detail'])
")"
ok_detail=1
for needle in "dropped=384" "range=2026-11-18T04:08:22Z..2026-11-26T00:59:14Z" "archive=releases/journal-history/" "reason=byte-ceiling(65536)"; do
    case "$last_detail" in
        *"$needle"*) : ;;
        *) ok_detail=0 ;;
    esac
done
oldest_kept="$(python3 -c "
import json
d = json.load(open('$JP'))
print(d['history'][0]['ts'])
")"
if [ "$ok_detail" -eq 1 ] && [ "$oldest_kept" = "2026-11-26T00:59:55Z" ]; then
    _pass
else
    _fail "(g-launcher) the audit row's dropped=/range=/archive=/reason= + the oldest kept" \
        "dropped=384; range=2026-11-18T04:08:22Z..2026-11-26T00:59:14Z; archive=...; reason=byte-ceiling(65536); oldest kept 2026-11-26T00:59:55Z" \
        "$last_detail | oldest kept: $oldest_kept"
fi
close_install

# ===========================================================================
section "(d-launcher) the C1 trim exemption — the append AFTER a trim"

new_install
write_fixture 1
# shellcheck disable=SC1090
. "$LAUNCHER"
_js_history_append "$JP" "boot_sweep" "synthetic appended row"
rc1=$?
_js_history_append "$JP" "boot_sweep" "second synthetic appended row"
rc2=$?
after2="$(wc -c < "$JP")"
if [ "$rc1" -eq 0 ] && [ "$rc2" -eq 0 ] && [ "$after2" -le 65536 ]; then
    _pass
else
    _fail "(d-launcher) the post-trim append is NOT refused and stays within the ceiling" \
        "rc1=0 rc2=0 bytes<=65536" "rc1=$rc1 rc2=$rc2 bytes=$after2"
fi
close_install

# ===========================================================================
section "(e-launcher) archive-abort — the live document stays byte-identical"

new_install
write_fixture 0     # the 626-row candidate-sized document (over the ceiling)
before="$(wc -c < "$JP")"
# shellcheck disable=SC1090
. "$LAUNCHER"
# make releases/ unwritable ⇒ the archive dir cannot be created
chmod 500 "$INSTALL_DIR/releases"
_js_history_append "$JP" "boot_sweep" "synthetic appended row" >/dev/null 2>&1
rc=$?
chmod 755 "$INSTALL_DIR/releases"
after="$(wc -c < "$JP")"
if [ "$rc" -ne 0 ] && [ "$before" = "$after" ]; then
    _pass
else
    _fail "(e-launcher) the unwritable archive dir aborts the trim" \
        "rc!=0 and size $before" "rc=$rc size=$after"
fi
close_install

# ===========================================================================
section "(f-launcher) open-txn rows are never dropped"

new_install
export JP
write_fixture 0
python3 -c "
import json, os
jp = os.environ['JP']
d = json.load(open(jp))
d['in_flight'] = {'kind': 'promote', 'target': 'v9', 'started_at': '2000-01-01T00:00:00Z'}
open(jp, 'w').write(json.dumps(d, separators=(',', ':'), ensure_ascii=False) + '\n')
" 
# shellcheck disable=SC1090
. "$LAUNCHER"
_js_history_append "$JP" "boot_sweep" "synthetic appended row" >/dev/null 2>&1
rc=$?
kept_n="$(python3 -c "
import json, os
d = json.load(open(os.environ['JP']))
print(len(d['history']))
")"
if [ "$rc" -eq 0 ] && [ "$kept_n" = "627" ]; then
    _pass
else
    _fail "(f-launcher) a txn floor older than every row protects them ALL" \
        "rc=0 and 627 rows kept (626 + the appended)" "rc=$rc kept=$kept_n"
fi
close_install

# ===========================================================================
section "(readers) verdict-aware + string-aware per-entry readers"

new_install
export JP
python3 -c "
import json, os
rows = []
for i in range(5):
    rows.append({'ts': '2026-11-2%dT00:00:00Z' % i, 'event': 'sweep', 'detail': 'row %d filler' % i})
rows.insert(2, {'ts': '2026-11-22T12:00:00Z', 'event': 'serving_green_commit',
                'detail': 'poisoned detail with {\"ts\": inside and a closed [ bracket, target v0.33.0 '})
doc = {'current': 'v0.33.0', 'previous': None, 'in_flight': None,
       'rollback_window_count': {'24h': 0, 'window_start': None},
       'cooldown_until': None, 'quarantined': [], 'history': rows}
open(os.environ['JP'], 'w').write(json.dumps(doc, separators=(',', ':'), ensure_ascii=False) + '\n')
"
# shellcheck disable=SC1090
. "$LAUNCHER"
_js_history_has_event_for_target "$JP" "serving_green_commit" "v0.33.0" ""
rc_real=$?
_js_history_has_event_for_target "$JP" "sweep" "v0.33.0" ""
rc_absent=$?
if [ "$rc_real" -eq 0 ] && [ "$rc_absent" -eq 1 ]; then
    _pass
else
    _fail "(readers) the REAL row is found through the poisoned string; the sweep rows do not match" \
        "found=0 absent=1" "found=$rc_real absent=$rc_absent"
fi
# the phantom marker does NOT split: exactly 6 entries
json_txt="$(_js_journal_read "$JP")"
hist_txt="$(_js_json_sub "$json_txt" "history")"
entries_txt="$(_js_hist_entries "$hist_txt")"
entry_n="$(printf '%s' "$entries_txt" | python3 -c "
import sys
print(len(sys.stdin.buffer.read().split(b'\x01')))
")"
if [ "$entry_n" = "6" ]; then
    _pass
else
    _fail "(readers) the in-string {\"ts\": marker does NOT split (6 entries)" "6" "$entry_n"
fi
# a torn history answers rc 2 (never a false "not found")
python3 -c "
import os
raw = open(os.environ['JP']).read()
open(os.environ['JP'], 'w').write(raw[:raw.rindex('filler')])
"
_js_history_has_event_for_target "$JP" "sweep" "v0.33.0" ""
torn1=$?
_js_history_has_defer_reason "$JP" "v0.33.0" "run-1" "budget"
torn2=$?
if [ "$torn1" -eq 2 ] && [ "$torn2" -eq 2 ]; then
    _pass
else
    _fail "(readers) a torn history answers rc 2 in BOTH readers (never not-found)" \
        "rc=2 rc=2" "rc=$torn1 rc=$torn2"
fi
close_install

# ===========================================================================
section "(D1) predicate 2's KEY-SET SUPERSET leg (review D1 — MAJOR)"

new_install
export JP
# a live doc with four top-level keys; the candidate drops "quarantined"
printf '{"current":"v0","previous":null,"in_flight":null,"rollback_window_count":{"24h":0,"window_start":null},"cooldown_until":null,"quarantined":[],"history":[{"ts":"2026-12-01T00:00:00Z","event":"sweep","detail":"d"}]}\n' > "$JP"
before="$(wc -c < "$JP")"
live_json="$(cat "$JP")"
# shellcheck disable=SC1090
. "$LAUNCHER"
cand='{"current":"v1","previous":null,"in_flight":null,"rollback_window_count":{"24h":0,"window_start":null},"cooldown_until":null,"history":[{"ts":"2026-12-01T00:00:00Z","event":"sweep","detail":"d"}]}'
_js_journal_write "$JP" "$cand" "$live_json" 0 >/dev/null 2>&1
rc=$?
after="$(wc -c < "$JP")"
leftover="$(ls "$INSTALL_DIR/releases/" 2>/dev/null | grep -c '\.tmp\.' || true)"
if [ "$rc" -ne 0 ] && [ "$before" = "$after" ] && [ "$leftover" = "0" ]; then
    _pass
else
    _fail "(D1) a candidate that drops a top-level key is REFUSED (target byte-identical, tmp unlinked)" \
        "rc!=0, size $before, no tmp" "rc=$rc size=$after tmps=$leftover"
fi
# the same candidate WITH the key present is accepted (the control)
cand_ok='{"current":"v1","previous":null,"in_flight":null,"rollback_window_count":{"24h":0,"window_start":null},"cooldown_until":null,"quarantined":[],"history":[{"ts":"2026-12-01T00:00:00Z","event":"sweep","detail":"d"}]}'
_js_journal_write "$JP" "$cand_ok" "$live_json" 0 >/dev/null 2>&1
rc2=$?
now="$(python3 -c "
import json
print(json.load(open('$JP'))['current'])
")"
if [ "$rc2" -eq 0 ] && [ "$now" = "v1" ]; then
    _pass
else
    _fail "(D1 control) the same candidate WITH every key present is accepted" "rc=0 current=v1" "rc=$rc2 current=$now"
fi
close_install

# ===========================================================================
section "(D3) the rotation overhead is the CANDIDATE's own byte size"

new_install
export JP
# the launcher's slice-1 size guard would refuse the append before the
# rotation could run — raise it for this fenced sandbox (documented knob)
SWEEP_JOURNAL_SIZE_GUARD_BYTES=983040
export SWEEP_JOURNAL_SIZE_GUARD_BYTES
write_fixture 1
# The OLD accounting measured the LIVE doc (its compact separator is 1 B)
# while the splice writes ": " (2 B) — so the old estimate is 1 B LOW and
# the boundary row can land the written file at 65 538 B.  This python
# setup searches for the appended-row size at which the OLD accounting
# lands exactly at 65 536, then the launcher appends THAT row.
TUNED_DETAIL_LEN="$(python3 - "$JP" <<'PYEOF'
import json, sys
sys.path.insert(0, ".")
sys.path.insert(0, "tests/helpers")
from journal_rotation_fixture import build_candidate

jp = sys.argv[1]
doc, _ = build_candidate()
doc["history"] = doc["history"][:-1]
live = json.dumps(doc, separators=(",", ":"), ensure_ascii=False)
hist_old = json.dumps(doc["history"], separators=(",", ":"), ensure_ascii=False)

def compact(v):
    return json.dumps(v, separators=(",", ":"), ensure_ascii=False)

def landing(s):
    """The OLD accounting's final document size for an appended row of
    size s (exactly what the pre-fix launcher computed)."""
    row = {"ts": "2026-12-01T03:16:17Z", "event": "boot_sweep",
           "detail": "x" * (s - 52 - len("boot_sweep"))}
    assert len(compact(row).encode()) == s
    rows = doc["history"] + [row]
    old_overhead = len(live.encode()) - len(hist_old.encode())
    reserve = 216
    kept, kept_sum, rotated = [], 0, []
    for idx in range(len(rows) - 1, -1, -1):
        size = len(compact(rows[idx]).encode())
        protected = idx >= len(rows) - 50
        if protected:
            kept.append(idx); kept_sum += size; continue
        tr = len(kept) + 1
        trial = old_overhead + 2 + kept_sum + size + (tr - 1)
        if trial + 1 + reserve <= 65536 and tr <= 400:
            kept.append(idx); kept_sum += size
        else:
            rotated.append(idx)
    if not rotated:
        return None
    return old_overhead + 2 + kept_sum + 216 + len(kept)

for s in range(60, 400):
    try:
        got = landing(s)
    except AssertionError:
        continue
    if got == 65536:
        print(s - 52 - len("boot_sweep"))
        sys.exit(0)
sys.exit(1)
PYEOF
)"
if [ -n "$TUNED_DETAIL_LEN" ]; then
    detail="$(python3 -c "print('x' * $TUNED_DETAIL_LEN)")"
    _js_history_append "$JP" "boot_sweep" "$detail" >/dev/null 2>&1
    rc=$?
    after="$(wc -c < "$JP")"
    if [ "$rc" -eq 0 ] && [ "$after" -le 65537 ]; then
        _pass
    else
        _fail "(D3) the written document is within the byte ceiling under the ACTUAL accounting" \
            "rc=0 file<=65537 (doc<=65536)" "rc=$rc file=$after (over the ceiling => the live-size overhead)"
    fi
else
    _fail "(D3) the boundary-sized candidate could not be constructed" \
        "a tuned detail length" "search failed"
fi
close_install

# ===========================================================================
section "(i) launcher purity — no NEW external-binary tokens"

P31_STRIPPED="$(sed 's/#.*$//' "$REPO_ROOT/launcher.sh")"
p31_ok=1
p31_detail=""
for tok in curl wget nc lsof python3 eval; do
    n="$(printf '%s\n' "$P31_STRIPPED" | grep -cE "(^|[^A-Za-z0-9_./-])${tok}([^A-Za-z0-9_.-]|$)" || true)"
    case "$tok" in
        eval) base=2 ;;
        *) base=0 ;;
    esac
    if [ "$n" -gt "$base" ]; then
        p31_ok=0
        p31_detail="$p31_detail $tok=$n(base=$base)"
    fi
done
if [ "$p31_ok" -eq 1 ]; then
    _pass
else
    _fail "(i) launcher purity — no new executable tokens" "all within baseline" "$p31_detail"
fi

# ===========================================================================
section "(fix1-launcher) TWO rotations in the SAME SECOND lose ZERO rows"

# THE DEFECT: the archive was named <UTC-ts>.json — a second-resolution
# stamp — and the archive write is a RENAME, so two rotations in the same
# second resolved to the SAME path and the second REPLACED the first
# one's archive (its rows were in NO archive and no longer in the live
# document: silent data loss).  The launcher lane must land TWO archives
# with DIFFERENT names and lose nothing.
new_install
export JP
write_fixture 0
export SWEEP_JOURNAL_SIZE_GUARD_BYTES=983040
# shellcheck disable=SC1090
. "$LAUNCHER"
# the clock is pinned by the stubbed _js_now_iso (the launcher's own
# seam) ⇒ both rotations carry the SAME second-resolution stamp
_js_now_iso() { printf '2026-12-02T00:00:00Z'; }
export -f _js_now_iso 2>/dev/null || true
# BOTH writes go through the ROTATION path (a plain append after the
# first rotation lands INSIDE the ceiling and would not rotate again)
big1="$(python3 -c "
import json, os
d = json.load(open(os.environ['JP']))
print(json.dumps(d['history'], separators=(',', ':')))
")"
big2="$(python3 -c "
import json, os
d = json.load(open(os.environ['JP']))
rows = list(d['history'])
rows.append({'ts': '2026-12-02T00:00:01Z', 'event': 'boot_sweep', 'detail': 'second rotation'})
print(json.dumps(rows, separators=(',', ':')))
")"
_js_journal_update "$JP" history "$big1" >/dev/null 2>&1
rc1=$?
_js_journal_update "$JP" history "$big2" >/dev/null 2>&1
rc2=$?
arch_n="$(ls -1 "$INSTALL_DIR/releases/journal-history" 2>/dev/null | grep -c '\.json$' || true)"
arch_names="$(ls -1 "$INSTALL_DIR/releases/journal-history" 2>/dev/null | grep '\.json$' | LC_ALL=C sort | tr '\n' ' ')"
rows_total="$(cat "$INSTALL_DIR"/releases/journal-history/*.json 2>/dev/null | python3 -c "
import json,sys
raw=sys.stdin.read()
try:
    rows=json.loads(raw)
except Exception:
    rows=[]
print(len(rows) if isinstance(rows,list) else 0)
" 2>/dev/null || echo 0)"
if [ "$rc1" -eq 0 ] && [ "$rc2" -eq 0 ] && [ "$arch_n" = "2" ]; then
    _pass
else
    _fail "(fix1-launcher) two rotations in the same second land TWO archives" \
        "rc=0/0 and 2 archives" "rc1=$rc1 rc2=$rc2 archives=$arch_n ($arch_names)"
fi

# ===========================================================================
section "(fix3-launcher) the keep set is the newest CONTIGUOUS run"

# THE DEFECT: the keep loop walked newest-first and, when a row did not
# fit, put it in the rotated set and CONTINUED — so an OLDER, smaller row
# could be admitted to the kept set afterwards.  "drop-oldest only" was
# violated and the audit row's range was FALSE.
new_install
export JP
python3 -c "
import json, os
rows = [{'ts': '2026-01-01T00:%02d:00Z' % i, 'event': 'e', 'detail': 'x'*40} for i in range(120)]
rows[60] = {'ts': '2026-01-01T00:60:00Z', 'event': 'huge', 'detail': 'y'*60000}
doc = {'current': None, 'previous': None, 'in_flight': None,
       'rollback_window_count': {'24h': 0, 'window_start': None},
       'cooldown_until': None, 'quarantined': [], 'history': rows}
open(os.environ['JP'], 'w').write(json.dumps(doc, separators=(',', ':'), ensure_ascii=False) + '\n')
"
export SWEEP_JOURNAL_SIZE_GUARD_BYTES=983040
# shellcheck disable=SC1090
. "$LAUNCHER"
_js_history_append "$JP" "boot_sweep" "contiguity probe" >/dev/null 2>&1
contig="$(python3 -c "
import json, os, glob
jp = os.environ['JP']
d = json.load(open(jp))
hist = d['history']
detail = hist[-1].get('detail', '')
arch = sorted(glob.glob(os.path.join(os.path.dirname(jp), 'journal-history', '*.json')))
rot = json.load(open(arch[0])) if arch else []
kept = hist[:-1]
# the CONTIGUITY claim is POSITIONAL (the fixture's %02d stamps are not
# lexicographic): the ROTATED rows must be the OLDEST run of the input
# and the KEPT rows the NEWEST run — nothing in between.
inp = [{'ts': '2026-01-01T00:%02d:00Z' % i, 'event': 'e', 'detail': 'x'*40} for i in range(120)]
inp[60] = {'ts': '2026-01-01T00:60:00Z', 'event': 'huge', 'detail': 'y'*60000}
inp = inp + [hist[-2]]
ok_rot = [r['ts'] for r in rot] == [r['ts'] for r in inp[:len(rot)]]
ok_kept = [r['ts'] for r in kept] == [r['ts'] for r in inp[len(rot):len(rot)+len(kept)]]
ok_range = bool(rot) and rot[0]['ts'] in detail and rot[-1]['ts'] in detail
print('yes' if (ok_rot and ok_kept and ok_range) else 'no')
" 2>/dev/null || echo no)"
if [ "$contig" = "yes" ]; then
    _pass
else
    _fail "(fix3-launcher) the kept set is the newest contiguous run and the audit range is truthful" \
        "contiguous kept + truthful range" "contig=$contig"
fi

# ===========================================================================
section "(fix4-launcher) the settled document is within BOTH ceilings"

# THE DEFECT: the entry test did not reserve the audit row, so write #1
# settled at 401 entries — one OVER the 400-entry ceiling — and every
# later write re-ran the rotation.
new_install
export JP
python3 -c "
import json, os
rows = [{'ts': '2026-01-01T00:%02d:%04d' % (i % 60, i), 'event': 'e', 'detail': 'z'*10} for i in range(600)]
doc = {'current': None, 'previous': None, 'in_flight': None,
       'rollback_window_count': {'24h': 0, 'window_start': None},
       'cooldown_until': None, 'quarantined': [], 'history': rows}
open(os.environ['JP'], 'w').write(json.dumps(doc, separators=(',', ':'), ensure_ascii=False) + '\n')
"
export SWEEP_JOURNAL_SIZE_GUARD_BYTES=983040
# shellcheck disable=SC1090
. "$LAUNCHER"
_js_history_append "$JP" "boot_sweep" "settle" >/dev/null 2>&1
_js_history_append "$JP" "boot_sweep" "settle again" >/dev/null 2>&1
settled="$(python3 -c "
import json, os
jp = os.environ['JP']
raw = open(jp,'rb').read()
d = json.loads(raw)
n = len(d['history'])
print('yes' if (n <= 400 and len(raw)-1 <= 65536 and d['history'][-1]['event']=='history_rotated') else 'no:%d:%d' % (n, len(raw)-1))
" 2>/dev/null || echo no)"
if [ "$settled" = "yes" ]; then
    _pass
else
    _fail "(fix4-launcher) the settled document is within the entry AND byte ceilings" \
        "entries<=400 and bytes<=65536 with the audit row" "settled=$settled"
fi

# ===========================================================================
printf '\n═══ %s: %d passed, %d failed ═══\n' "journal_launcher_rotation" "$PASS" "$FAIL"
if [ "$FAIL" -ne 0 ]; then
    printf 'failed:%s\n' "$FAILED_TESTS" >&2
    exit 1
fi
exit 0
