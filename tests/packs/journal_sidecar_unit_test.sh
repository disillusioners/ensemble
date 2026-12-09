#!/bin/bash
# ============================================================================
# tests/packs/journal_sidecar_unit_test.sh — SLICE 2b NEW pack
# (upgrade-journal-tearproof §3.5.1b the sidecar, §3.5.1c the closable-state
# invariant, §3.5.1d the quarantine-consistency rules; plan §5.3 pins 7/12/13)
#
# WHAT THIS PACK PINS (the SLICE 2B SHARED CONTRACT — the packs assert
# EXACTLY this):
#
#   PYTHON LANE (daemon/tools/upgrade_journal.py, the canonical venv run
#   FROM THE WORKTREE CWD — the guard leg pins daemon.__file__ under the
#   worktree):
#     round-trip · absence ⇒ None · torn ⇒ SidecarTorn AND
#     isinstance(JournalTorn) · schema-strict refusal leaves the previous
#     sidecar byte-identical · clear idempotent · bounded quarantined
#     (cap 64, drop-oldest) · staleness age/run_id/pointer (+ the reason) ·
#     the journal-write refresh hook (only-when-differs, never creates,
#     heartbeat publishes nothing) · the closure reconcile on the next
#     successful write (ONE out_of_band_close row, write-once, sidecar
#     cleared) · the CLOSER's torn branch (flipped+unhealthy ⇒
#     closed_out_of_band requested=rollback with the journal BYTE-UNCHANGED;
#     green ⇒ none; unobserved ⇒ none; unflipped ⇒ verdict=unflipped;
#     absent/torn/foreign/age-stale/unknown-quarantine ⇒ halt_for_human) ·
#     the under-lock re-read failure path records the already-decided
#     disposition out-of-band.
#
#   SHELL LANE (scripts/upgrade/lib.sh sourced in a FAKE_HOME throwaway
#   install): publish/clear/read rc 0/1/2 · journal_sidecar_field
#   (`quarantined` space-joined) · journal_is_quarantined_or_unknown
#   rc 0/1/3 · the publish sites fire IN ORDER (S2 journal_open_txn →
#   S1+S3 journal_mark_captured_previous → S5 journal_quarantine →
#   S6 journal_close_txn clears) · the refresh hook republishes only when
#   the set differs · journal_archive_facts (newest archive ⇒ facts, none
#   ⇒ rc 1) · the rollback.sh degraded legs (torn journal + a valid sidecar
#   ⇒ the target-supply gate does NOT refuse — the sidecar supplies the
#   target and the _log names the path).
#
# FENCE (plan §4 G5): every fixture is a mktemp throwaway install under
# /tmp with a FAKE_HOME + the escape guard; POSTGRES_* is scrubbed
# per-variable at INVOCATION (the PACKS.md fence, never inside the pack);
# ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 is pinned explicitly; the live
# install is NEVER touched (an escape-guard asserts it before any write).
#
# Run:   timeout 600 env -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD \
#            -u POSTGRES_HOST -u POSTGRES_PORT -u ENSEMBLE_SELF_ENV \
#            ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 \
#            bash tests/packs/journal_sidecar_unit_test.sh
# ============================================================================

set -u

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
. "$REPO_ROOT/tests/upgrade_test_lib.sh"

LIBSH="$REPO_ROOT/scripts/upgrade/lib.sh"
ROLLBACK="$REPO_ROOT/scripts/upgrade/rollback.sh"

# ── the PYVENV rule (slice 2b): the worktree's own .venv first, else the
# canonical main venv — run FROM THE WORKTREE CWD, with the guard leg.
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

# ── F1 fake-HOME fence + the escape guard ─────────────────────────────────
setup_fake_home
preflight_guard

# a NEW throwaway install per section (registered; the registry trap cleans)
new_install() {
    local d
    d="$(mktemp -d /tmp/jside-scratch.XXXXXX)" || return 1
    _register_fixture "$d"
    mkdir -p "$d/install/releases"
    INSTALL_DIR="$d/install"
    REL="$INSTALL_DIR/releases"
    JP="$REL/state.json"
    SC="$REL/rollback.facts.json"
    printf '{"current":null,"previous":null,"in_flight":null,"rollback_window_count":{"24h":0,"window_start":null},"cooldown_until":null,"quarantined":[],"history":[]}\n' > "$JP"
}

# ── the escape guard: assert the install NEVER resolves under a live shape
guard_install() {
    local resolved
    resolved="$(cd "$INSTALL_DIR" && pwd -P)"
    case "$resolved" in
        /home/nea/agents-ensemble*|"$HOME"/agents-ensemble*|/home/nea/ensemble-src*)
            printf 'FATAL: the fixture install resolved under a LIVE-SHAPED path (%s)\n' "$resolved" >&2
            exit 1
            ;;
        /tmp/*) ;;
        *) printf 'FATAL: the fixture install escapes /tmp (%s)\n' "$resolved" >&2; exit 1 ;;
    esac
}

# ===========================================================================
section "PYVENV + daemon.__file__ guard (slice 2b)"
PY_DIVE="$(cd "$REPO_ROOT" && "$PYVENV" -c "
import sys
sys.path.insert(0, '$REPO_ROOT')
import daemon.tools.upgrade_journal as m
from pathlib import Path
root = Path('$REPO_ROOT').resolve()
f = Path(m.__file__).resolve()
print('UNDER' if f.is_relative_to(root) else 'ESCAPES')
" 2>&1 | tail -1)"
assert_eq "daemon.__file__ resolves under the worktree (canonical-venv guard)" "UNDER" "$PY_DIVE"

# ===========================================================================
section "(py) the sidecar python API — the in-pack driver"

# The driver: ONE interpreter for ALL python legs (the §5.1-style economy).
# Each leg prints exactly one line: `PASS <leg>` or `FAIL <leg> <expected> <actual>`.
DRIVER="$REPO_ROOT/tests/helpers/journal_sidecar_driver.py"
if [ ! -f "$DRIVER" ]; then
    # the driver lives adjacent to the pack ONLY as a heredoc — written into
    # the SANDBOX (never the repo) and executed from the worktree cwd.
    DRIVER="$FAKE_HOME/journal_sidecar_driver.py"
    cat > "$DRIVER" <<'DRIVER_PY'
"""The journal_sidecar_unit_test python legs — one interpreter, TAP lines.

Runs against THIS worktree's daemon (the pack runs it from the worktree
cwd with the canonical venv). Every leg prints exactly one line:
    PASS <leg-name>
    FAIL <leg-name> <expected> <actual>
"""
from __future__ import annotations

import asyncio
import atexit
import datetime as dt
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.environ["JSIDE_REPO_ROOT"])

from daemon.tools import upgrade_journal as uj  # noqa: E402

RESULTS: list[str] = []

#: The mkdtemp roots this driver created. They are reclaimed at process
#: exit (atexit) — the shell EXIT trap never sees a python-created dir.
_ROOTS: list[Path] = []


@atexit.register
def _cleanup_roots() -> None:
    for root in _ROOTS:
        shutil.rmtree(root, ignore_errors=True)


def report(name: str, ok: bool, expected: str = "-", actual: str = "-") -> None:
    RESULTS.append(f"PASS {name}" if ok else f"FAIL {name} {expected} {actual}")


def check(name: str, expected: object, actual: object) -> bool:
    ok = expected == actual
    report(name, ok, str(expected), str(actual))
    return ok


def fresh_install() -> tuple[Path, Path, Path]:
    root = Path(tempfile.mkdtemp(prefix="jside-py."))
    _ROOTS.append(root)
    install = root / "install"
    rel = install / "releases"
    rel.mkdir(parents=True)
    jp = rel / "state.json"
    jp.write_text(
        json.dumps(
            {
                "current": None,
                "previous": None,
                "in_flight": None,
                "rollback_window_count": {"24h": 0, "window_start": None},
                "cooldown_until": None,
                "quarantined": [],
                "history": [],
            },
            separators=(",", ":"),
        )
        + "\n",
        encoding="utf-8",
    )
    return install, jp, rel / uj.ROLLBACK_FACTS_NAME


def base_facts(**over) -> dict:
    facts = {
        "captured_previous": "vB",
        "displaced_version": "vC",
        "target": "vT",
        "run_id": "r-sidecar-test",
        "started_at": dt.datetime.now(tz=dt.timezone.utc).isoformat(),
        "quarantined": [],
    }
    facts.update(over)
    return {k: v for k, v in facts.items() if v is not None or k in ("captured_previous", "displaced_version")}


# ── 1. round-trip ──────────────────────────────────────────────────────────
install, _jp, sc = fresh_install()
facts = base_facts()
uj.write_rollback_facts(install, facts)
back = uj.read_rollback_facts(install)
check("py-roundtrip", facts.get("target"), (back or {}).get("target"))
check("py-roundtrip-runid", facts.get("run_id"), (back or {}).get("run_id"))

# ── 2. absence ⇒ None ─────────────────────────────────────────────────────
install2, _jp2, _sc2 = fresh_install()
check("py-absent-none", True, uj.read_rollback_facts(install2) is None)

# ── 3. torn ⇒ SidecarTorn AND isinstance(JournalTorn) ────────────────────
install3, _jp3, sc3 = fresh_install()
sc3.write_text("{not json", encoding="utf-8")
raised = None
try:
    uj.read_rollback_facts(install3)
except uj.SidecarTorn as exc:
    raised = exc
ok = raised is not None and isinstance(raised, uj.JournalTorn)
report("py-torn-sidecartorn-and-journaltorn", ok, "SidecarTorn(JournalTorn)", type(raised).__name__ if raised else "no-raise")

# ── 4. schema-strict refusal leaves the previous sidecar byte-identical ──
install4, _jp4, sc4 = fresh_install()
uj.write_rollback_facts(install4, base_facts())
before = sc4.read_bytes()
for bad_name, bad in (
    ("unknown-key", {**base_facts(), "rogue_key": 1}),
    ("bad-verdict", {**base_facts(), "closure": {"closed_at": "x", "actor": "m.f", "verdict": "bogus", "resolved_target": None, "requested": "rollback"}}),
    ("bad-requested", {**base_facts(), "closure": {"closed_at": "x", "actor": "m.f", "verdict": "green", "resolved_target": None, "requested": "hotfix"}}),
):
    refused = False
    try:
        uj.write_rollback_facts(install4, bad)
    except (ValueError, uj.SidecarTorn):
        refused = True
    if not refused:
        report(f"py-schema-strict-{bad_name}", False, "ValueError refused", "accepted")
        continue
    if sc4.read_bytes() != before:
        report(f"py-schema-strict-{bad_name}", False, "byte-identical", "sidecar mutated")
    else:
        report(f"py-schema-strict-{bad_name}", True)

# ── 5. clear idempotent ───────────────────────────────────────────────────
install5, _jp5, sc5 = fresh_install()
uj.write_rollback_facts(install5, base_facts())
uj.clear_rollback_facts(install5)
gone = not sc5.exists()
uj.clear_rollback_facts(install5)  # second clear on ABSENT — must not raise
uj.clear_rollback_facts(install5)  # third — idempotent by contract
check("py-clear-idempotent", True, gone and not sc5.exists())

# ── 6. bounded quarantined (cap 64, drop-oldest) ─────────────────────────
install6, _jp6, sc6 = fresh_install()
seventy = [f"v{i}" for i in range(70)]
uj.write_rollback_facts(install6, base_facts(quarantined=seventy))
kept = (uj.read_rollback_facts(install6) or {}).get("quarantined") or []
ok = len(kept) == 64 and kept == seventy[-64:]
report("py-quarantined-cap64-drop-oldest", ok, "64 newest kept", f"len={len(kept)} head={kept[:1]}")

# ── 7. staleness age / pointer / run_id + the reason ─────────────────────
old = (dt.datetime.now(tz=dt.timezone.utc) - dt.timedelta(hours=25)).isoformat()
check("py-stale-age-reason", "age", uj.sidecar_staleness_reason(base_facts(started_at=old)))
check("py-stale-age-bool", True, uj.sidecar_is_stale(base_facts(started_at=old)))
check(
    "py-stale-pointer-reason",
    "pointer",
    uj.sidecar_staleness_reason(base_facts(), live_target="vElsewhere"),
)
check("py-stale-pointer-bool", True, uj.sidecar_is_stale(base_facts(), live_target="vElsewhere"))
check(
    "py-stale-runid-reason",
    "run_id",
    uj.sidecar_staleness_reason(base_facts(), journal_run_id="r-other"),
)
check("py-stale-runid-bool", True, uj.sidecar_is_stale(base_facts(), journal_run_id="r-other"))
check(
    "py-fresh-none",
    "None",
    str(uj.sidecar_staleness_reason(base_facts(), live_target="vT", journal_run_id="r-sidecar-test")),
)
check(
    "py-fresh-unflipped-frame-ok",
    "None",
    str(uj.sidecar_staleness_reason(base_facts(), live_target="vB")),
)

# ── 8. the journal-write refresh hook ────────────────────────────────────
install8, jp8, sc8 = fresh_install()
uj.write_rollback_facts(install8, base_facts(quarantined=[]))
doc = uj.journal_read(install8)
doc["quarantined"] = ["vQ1", "vQ2"]
uj.journal_write(install8, doc)
got = (uj.read_rollback_facts(install8) or {}).get("quarantined")
check("py-hook-refreshes-differing-set", ["vQ1", "vQ2"], got)
# only-when-differs: a second write with the SAME set must not touch it
before_bytes = sc8.read_bytes()
doc2 = uj.journal_read(install8)
uj.journal_write(install8, doc2)
check("py-hook-only-when-differs", before_bytes, sc8.read_bytes())
# never creates
install8b, jp8b, sc8b = fresh_install()
docb = uj.journal_read(install8b)
docb["quarantined"] = ["vQ"]
uj.journal_write(install8b, docb)
check("py-hook-never-creates", True, not sc8b.exists())
# heartbeat publishes nothing (the python twin: the hook is the only
# writer-side toucher; a heartbeat-class field splice must not create one)
uj.journal_update_field(install8b, "cooldown_until", None)
check("py-heartbeat-publishes-nothing", True, not sc8b.exists())

# ── 9. the closure reconcile on the next successful write ────────────────
install9, jp9, sc9 = fresh_install()
closed = base_facts()
closed["closure"] = {
    "closed_at": dt.datetime.now(tz=dt.timezone.utc).isoformat(),
    "actor": "test.closer",
    "verdict": "green",
    "resolved_target": "vB",
    "requested": "none",
}
uj.write_rollback_facts(install9, closed)
doc9 = uj.journal_read(install9)  # in_flight is None ⇒ a DIFFERENT/absent txn
uj.journal_write(install9, doc9)
doc_after = uj.journal_read(install9)
rows = [
    e
    for e in doc_after.get("history", [])
    if isinstance(e, dict) and e.get("event") == "out_of_band_close"
]
check("py-reconcile-one-row", 1, len(rows))
check("py-reconcile-sidecar-cleared", True, not sc9.exists())
# write-once: a SECOND write must not add a second row
uj.journal_write(install9, uj.journal_read(install9))
doc_twice = uj.journal_read(install9)
rows_twice = [
    e
    for e in doc_twice.get("history", [])
    if isinstance(e, dict) and e.get("event") == "out_of_band_close"
]
check("py-reconcile-write-once", 1, len(rows_twice))
# an OPEN txn with the SAME run_id ⇒ NOT reconciled (the closer owns it)
install9b, jp9b, sc9b = fresh_install()
uj.write_rollback_facts(install9b, closed)
docb = uj.journal_read(install9b)
docb["in_flight"] = {"kind": "promote", "target": "vT", "run_id": "r-sidecar-test", "started_at": closed["started_at"]}
uj.journal_write(install9b, docb)
rows_b = [
    e
    for e in uj.journal_read(install9b).get("history", [])
    if isinstance(e, dict) and e.get("event") == "out_of_band_close"
]
check("py-reconcile-same-txn-not-reconciled", 0, len(rows_b))
check("py-reconcile-same-txn-sidecar-stays", True, sc9b.exists())

# ── 9b. a PRESENT-BUT-NULL quarantined[] is PRESERVED as JSON null
# (never coerced to []), quarantine_state answers "unknown" for it, and
# the resolver HALTS sidecar_unknown on a torn journal + such a sidecar.
# (dispatcher item 2 — RED until the python lane's fix lands; the leg
# asserts the FINAL contract shape.)
install9n, jp9n, sc9n = fresh_install()
os.symlink("releases/vT", install9n / "current")
(install9n / "releases" / "vT").mkdir(exist_ok=True)
nullq = base_facts()
nullq["quarantined"] = None  # PRESENT but null
try:
    uj.write_rollback_facts(install9n, nullq)
    back9n = uj.read_rollback_facts(install9n) or {}
    has_key = "quarantined" in back9n
    is_null = back9n.get("quarantined") is None
    report(
        "py-null-quarantined-preserved-as-null",
        has_key and is_null,
        "quarantined key present with JSON null",
        f"has_key={has_key} value={back9n.get('quarantined')!r}",
    )
    torn9n = jp9n.read_bytes()[: len(jp9n.read_bytes()) // 2]
    jp9n.write_bytes(torn9n)
    check("py-null-quarantined-quarantine-state-unknown", "unknown", uj.quarantine_state(install9n, "vT"))
except (ValueError, uj.SidecarTorn) as exc:
    # the fix is NOT landed: the writer still refuses a null quarantined[]
    report(
        "py-null-quarantined-preserved-as-null",
        False,
        "quarantined key present with JSON null",
        f"writer refused: {type(exc).__name__}: {exc}"[:120],
    )
# the resolver leg (subprocess — the CLI seam)
import subprocess  # noqa: E402

res9n = subprocess.run(
    [sys.executable, "-m", "daemon.services.rollback_target_chain",
     "--releases-dir", str(install9n / "releases"),
     "--target", "vT", "--live-link", "vT",
     "--capture", "null", "--to", "null", "--current", "null",
     "--displaced", "null", "--previous", "null",
     "--journal-readable", "0",
     "--sidecar", '{"run_id":"r-null","target":"vT","captured_previous":"vB","displaced_version":null,"started_at":"' + dt.datetime.now(tz=dt.timezone.utc).isoformat() + '","quarantined":null}',
     "--arch", "-", "--journal-quarantined", "-"],
    capture_output=True, text=True, timeout=60,
    cwd=os.environ["JSIDE_REPO_ROOT"],
)
res_line9n = (res9n.stdout or "").strip()
report(
    "py-null-quarantined-resolver-sidecar-unknown-halt",
    res_line9n == "halt sidecar_unknown",
    "halt sidecar_unknown",
    res_line9n or f"rc={res9n.returncode} err={res9n.stderr[:80]}",
)

# ── 9c. the RESOLVER's run-id legs (the dispatcher ruling, 2026-12-02) ─────
#
# THE CONTRACT: the resolver applies NO run-id rule on EITHER path.  The
# sidecar's run_id (the pipeline LOCK's id) and the archive's derived
# run_id (a history row's) are DIFFERENT namespaces — a cross-namespace
# comparison discarded EVERY real sidecar and let the archive rung pre-empt
# the sidecar rung.  The identity order is the journal-INDEPENDENT one:
# AGE → POINTER.  GC rule 3 (the sidecar's run id vs the JOURNAL's
# in_flight.run_id) stays in upgrade_journal.py's sidecar_is_stale
# (journal_run_id=) — pinned by the staleness legs above.
#
# LEG 1 (UNREADABLE): a sidecar whose run_id DIFFERS from the archive's is
# NOT discarded — the sidecar rung answers (resolve <captured> sidecar).
# (Before the ruling the sidecar was discarded as "stale" and the archive
# rung answered — the F-2 defect.)
install9r, _jp9r, _sc9r = fresh_install()
for _v in ("vB", "vT"):
    (install9r / "releases" / _v).mkdir(exist_ok=True)
    (install9r / "releases" / _v / "manifest.json").write_text(
        json.dumps({"manifest_version": "1.0.0", "binary_version": _v, "rollback_safe": True}),
        encoding="utf-8",
    )
_now9r = dt.datetime.now(tz=dt.timezone.utc).isoformat()
res9r = subprocess.run(
    [sys.executable, "-m", "daemon.services.rollback_target_chain",
     "--releases-dir", str(install9r / "releases"),
     "--target", "vT", "--live-link", "vT",
     "--capture", "null", "--to", "null", "--current", "null",
     "--displaced", "null", "--previous", "null",
     "--journal-readable", "0",
     "--sidecar", '{"run_id":"r-side","target":"vT","captured_previous":"vB","displaced_version":null,"started_at":"' + _now9r + '","quarantined":[]}',
     "--arch", '{"run_id":"r-arch","target":"vT","captured_previous":"vD","displaced_version":null,"started_at":"' + _now9r + '","quarantined":[]}',
     "--journal-quarantined", "-"],
    capture_output=True, text=True, timeout=60,
    cwd=os.environ["JSIDE_REPO_ROOT"],
)
res_line9r = (res9r.stdout or "").strip()
report(
    "py-resolver-runid-diff-unreadable-sidecar-wins",
    res_line9r == "resolve vB sidecar",
    "resolve vB sidecar",
    res_line9r or f"rc={res9r.returncode} err={res9r.stderr[:80]}",
)

# LEG 2 (READABLE): the run_id difference does NOT bypass the
# facts-consistency check — a sidecar whose captured_previous disagrees
# with the journal's capture still HALTS sidecar_conflict (before the
# ruling the run-id comparison discarded the sidecar and the conflict was
# never seen).
res9r2 = subprocess.run(
    [sys.executable, "-m", "daemon.services.rollback_target_chain",
     "--releases-dir", str(install9r / "releases"),
     "--target", "vT", "--live-link", "vT",
     "--capture", "vD", "--to", "null", "--current", "null",
     "--displaced", "null", "--previous", "null",
     "--journal-readable", "1",
     "--sidecar", '{"run_id":"r-side","target":"vT","captured_previous":"vE","displaced_version":null,"started_at":"' + _now9r + '","quarantined":[]}',
     "--arch", '{"run_id":"r-arch","target":"vT","captured_previous":"vD","displaced_version":null,"started_at":"' + _now9r + '","quarantined":[]}',
     "--journal-quarantined", "-"],
    capture_output=True, text=True, timeout=60,
    cwd=os.environ["JSIDE_REPO_ROOT"],
)
res_line9r2 = (res9r2.stdout or "").strip()
report(
    "py-resolver-runid-diff-readable-conflict-halt",
    res_line9r2 == "halt sidecar_conflict",
    "halt sidecar_conflict",
    res_line9r2 or f"rc={res9r2.returncode} err={res9r2.stderr[:80]}",
)

# ── 10-14. the CLOSER's torn branch ──────────────────────────────────────
from daemon.services.upgrade_journal_sweep import UpgradeJournalSweepService  # noqa: E402


def make_flipped_install(verdict_target: str, live: str) -> tuple[Path, Path, Path]:
    install, jp, sc = fresh_install()
    os.symlink(f"releases/{live}", install / "current")
    for v in ("vB", "vC", "vT"):
        (install / "releases" / v).mkdir(exist_ok=True)
        (install / "releases" / v / "manifest.json").write_text(
            json.dumps({"manifest_version": "1.0.0", "binary_version": v, "rollback_safe": True}),
            encoding="utf-8",
        )
    uj.write_rollback_facts(install, base_facts(captured_previous="vB", displaced_version="vC", target="vT"))
    return install, jp, sc


def tear_journal(jp: Path) -> bytes:
    before = jp.read_bytes()
    torn = before[: len(before) // 2]
    jp.write_bytes(torn)
    return torn


# (flipped + unhealthy) ⇒ closed_out_of_band, requested=rollback, journal BYTE-UNCHANGED
install_a, jp_a, sc_a = make_flipped_install("vT", "vT")  # live == target ⇒ FLIPPED
before_a = tear_journal(jp_a)
svc = UpgradeJournalSweepService(install_a, readiness_provider=None)
res_a = svc._closer_close_out_of_band(install_a, read_err=uj.JournalTorn("torn"), verdict="unhealthy")
check("py-closer-unhealthy-action", "closed_out_of_band", res_a.get("action"))
closure = (uj.read_rollback_facts(install_a) or {}).get("closure") or {}
check("py-closer-unhealthy-requested", "rollback", closure.get("requested"))
check("py-closer-unhealthy-resolved-target", "vB", closure.get("resolved_target"))
check("py-closer-journal-byte-unchanged", True, jp_a.read_bytes() == before_a)

# green ⇒ requested=none; unobserved ⇒ requested=none
install_g, jp_g, _scg = make_flipped_install("vT", "vT")
tear_journal(jp_g)
svc_g = UpgradeJournalSweepService(install_g, readiness_provider=None)
res_g = svc_g._closer_close_out_of_band(install_g, read_err=uj.JournalTorn("torn"), verdict="green")
closure_g = (uj.read_rollback_facts(install_g) or {}).get("closure") or {}
check("py-closer-green-requested", "none", closure_g.get("requested"))
check("py-closer-green-verdict", "green", closure_g.get("verdict"))
install_u, jp_u, _scu = make_flipped_install("vT", "vT")
tear_journal(jp_u)
svc_u = UpgradeJournalSweepService(install_u, readiness_provider=None)
res_u = svc_u._closer_close_out_of_band(install_u, read_err=uj.JournalTorn("torn"), verdict="unobserved")
closure_u = (uj.read_rollback_facts(install_u) or {}).get("closure") or {}
check("py-closer-unobserved-requested", "none", closure_u.get("requested"))
check("py-closer-unobserved-verdict", "unobserved", closure_u.get("verdict"))

# unflipped (live == captured_previous) ⇒ verdict=unflipped
install_n, jp_n, _scn = make_flipped_install("vT", "vB")  # live == captured_previous ⇒ UNFLIPPED
tear_journal(jp_n)
svc_n = UpgradeJournalSweepService(install_n, readiness_provider=None)
res_n = svc_n._closer_close_out_of_band(install_n, read_err=uj.JournalTorn("torn"), verdict=None)
closure_n = (uj.read_rollback_facts(install_n) or {}).get("closure") or {}
check("py-closer-unflipped-verdict", "unflipped", closure_n.get("verdict"))
check("py-closer-unflipped-requested", "none", closure_n.get("requested"))

# the halt family: absent / torn / foreign / age-stale / unknown quarantine
install_h, jp_h, _sch = fresh_install()  # NO sidecar
tear_journal(jp_h)
svc_h = UpgradeJournalSweepService(install_h, readiness_provider=None)
res_h = svc_h._closer_close_out_of_band(install_h, read_err=uj.JournalTorn("torn"))
check("py-closer-absent-halts", "halt_for_human", res_h.get("action"))
check("py-closer-absent-reason", "sidecar_missing", res_h.get("reason"))

install_t, jp_t, sc_t = fresh_install()
sc_t.write_text("{torn", encoding="utf-8")
tear_journal(jp_t)
svc_t = UpgradeJournalSweepService(install_t, readiness_provider=None)
res_t = svc_t._closer_close_out_of_band(install_t, read_err=uj.JournalTorn("torn"))
check("py-closer-torn-halts", "halt_for_human", res_t.get("action"))
check("py-closer-torn-reason", "sidecar_torn", res_t.get("reason"))

install_f, jp_f, _scf = fresh_install()
os.symlink("releases/vElsewhere", install_f / "current")
(install_f / "releases" / "vElsewhere").mkdir()
uj.write_rollback_facts(install_f, base_facts())  # live ∉ {vT,vB,vC} ⇒ foreign
tear_journal(jp_f)
svc_f = UpgradeJournalSweepService(install_f, readiness_provider=None)
res_f = svc_f._closer_close_out_of_band(install_f, read_err=uj.JournalTorn("torn"))
check("py-closer-foreign-halts", "halt_for_human", res_f.get("action"))
check("py-closer-foreign-reason", "sidecar_foreign", res_f.get("reason"))

install_s, jp_s, _scs = fresh_install()
os.symlink("releases/vT", install_s / "current")
(install_s / "releases" / "vT").mkdir()
uj.write_rollback_facts(
    install_s,
    base_facts(started_at=(dt.datetime.now(tz=dt.timezone.utc) - dt.timedelta(hours=30)).isoformat()),
)
tear_journal(jp_s)
svc_s = UpgradeJournalSweepService(install_s, readiness_provider=None)
res_s = svc_s._closer_close_out_of_band(install_s, read_err=uj.JournalTorn("torn"))
check("py-closer-age-stale-halts", "halt_for_human", res_s.get("action"))
check("py-closer-age-stale-reason", "sidecar_stale", res_s.get("reason"))

# unknown quarantine (the sidecar carries NO quarantined key) ⇒ halt
# (CONTRACT: fail closed — never record a closure that could narrow an
# unknown quarantine state).
install_k, jp_k, sc_k = fresh_install()
os.symlink("releases/vT", install_k / "current")
(install_k / "releases" / "vT").mkdir()
noq = base_facts()
noq.pop("quarantined")
try:
    uj.write_rollback_facts(install_k, noq)  # quarantined is a REQUIRED key on write
    written = True
except (ValueError, uj.SidecarTorn):
    written = False
check("py-closer-unknown-quarantine-writer-refuses-absent-key", False, written)

# ── the CLOSER's fail-closed behaviour on an UNKNOWN quarantine state ──────
# The writer's refusal above CANNOT reach the closer's unknown-quarantine
# path (the sanctioned writer never authors it) — so the leg that pins the
# closer MUST author the sidecar RAW: the schema is NOT validated on read
# (a sidecar written by ANOTHER lane's publisher, or by a hand edit, may
# omit the key), and the quarantine state is then UNKNOWN.
def write_sidecar_raw(sc: Path, facts: dict) -> None:
    """Write the sidecar WITHOUT the sanctioned writer (no schema check)."""
    sc.write_text(
        json.dumps(facts, separators=(",", ":")) + "\n", encoding="utf-8"
    )


# (a) the ``quarantined`` key is ABSENT ⇒ the closer HALTS (sidecar_unknown)
#     and records NO closure (the sidecar stays byte-identical).
install_k2, jp_k2, sc_k2 = fresh_install()
os.symlink("releases/vT", install_k2 / "current")
(install_k2 / "releases" / "vT").mkdir()
raw_absent = {k: v for k, v in base_facts().items() if k != "quarantined"}
write_sidecar_raw(sc_k2, raw_absent)
before_k2 = sc_k2.read_bytes()
tear_journal(jp_k2)
svc_k2 = UpgradeJournalSweepService(install_k2, readiness_provider=None)
res_k2 = svc_k2._closer_close_out_of_band(install_k2, read_err=uj.JournalTorn("torn"))
check("py-closer-unknown-quarantine-absent-halts", "halt_for_human", res_k2.get("action"))
check("py-closer-unknown-quarantine-absent-reason", "sidecar_unknown", res_k2.get("reason"))
check(
    "py-closer-unknown-quarantine-absent-no-closure-recorded",
    True,
    "closure" not in (uj.read_rollback_facts(install_k2) or {}),
)
check("py-closer-unknown-quarantine-absent-sidecar-unchanged", True, sc_k2.read_bytes() == before_k2)

# (b) the ``quarantined`` key is PRESENT-BUT-NULL (the shell publisher
#     renders UNKNOWN as null — the two lanes must agree on this byte
#     form) ⇒ the SAME halt, and again NO closure.
install_k3, jp_k3, sc_k3 = fresh_install()
os.symlink("releases/vT", install_k3 / "current")
(install_k3 / "releases" / "vT").mkdir()
null_q3 = base_facts()
null_q3["quarantined"] = None
uj.write_rollback_facts(install_k3, null_q3)
before_k3 = sc_k3.read_bytes()
tear_journal(jp_k3)
svc_k3 = UpgradeJournalSweepService(install_k3, readiness_provider=None)
res_k3 = svc_k3._closer_close_out_of_band(install_k3, read_err=uj.JournalTorn("torn"))
check("py-closer-unknown-quarantine-null-halts", "halt_for_human", res_k3.get("action"))
check("py-closer-unknown-quarantine-null-reason", "sidecar_unknown", res_k3.get("reason"))
check(
    "py-closer-unknown-quarantine-null-no-closure-recorded",
    True,
    "closure" not in (uj.read_rollback_facts(install_k3) or {}),
)
check("py-closer-unknown-quarantine-null-sidecar-unchanged", True, sc_k3.read_bytes() == before_k3)

# ── the under-lock re-read failure path (lock_held=True) records the
# already-decided disposition out-of-band ──
install_l, jp_l, sc_l = make_flipped_install("vT", "vT")
tear_journal(jp_l)
svc_l = UpgradeJournalSweepService(install_l, readiness_provider=None)
res_l = svc_l._closer_close_out_of_band(
    install_l, read_err=uj.JournalTorn("torn"), verdict="green", lock_held=True
)
closure_l = (uj.read_rollback_facts(install_l) or {}).get("closure") or {}
check("py-closer-lock-held-closed", "closed_out_of_band", res_l.get("action"))
check("py-closer-lock-held-closure-recorded", "green", closure_l.get("verdict"))

# ── the SWEEP's torn branch (async): the merged result tokens ────────────
install_m, jp_m, _scm = make_flipped_install("vT", "vT")
tear_journal(jp_m)
svc_m = UpgradeJournalSweepService(install_m, readiness_provider=None)
merged = asyncio.run(svc_m.sweep_serving_green_closer())
check("py-sweep-torn-action", "closed_out_of_band", merged.get("action"))
check("py-sweep-torn-reason-token", "journal_unreadable_closed_out_of_band", merged.get("reason"))

install_m2, jp_m2, _scm2 = fresh_install()  # sidecar absent
tear_journal(jp_m2)
svc_m2 = UpgradeJournalSweepService(install_m2, readiness_provider=None)
merged2 = asyncio.run(svc_m2.sweep_serving_green_closer())
check("py-sweep-torn-absent-halt", "halt_for_human", merged2.get("action"))
check("py-sweep-torn-absent-token", "journal_unreadable_halt", merged2.get("reason"))

for line in RESULTS:
    print(line)
print(f"DRIVER-DONE {len(RESULTS)}")
DRIVER_PY
fi

DRIVER_OUT="$(cd "$REPO_ROOT" && JSIDE_REPO_ROOT="$REPO_ROOT" ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 \
    timeout 300 "$PYVENV" "$DRIVER" 2>"$FAKE_HOME/driver.err")"
DRIVER_RC=$?
while IFS= read -r line; do
    case "$line" in
        PASS\ *)
            _pass
            ;;
        FAIL\ *)
            leg="$(printf '%s' "$line" | cut -d' ' -f2)"
            exp="$(printf '%s' "$line" | cut -d' ' -f3)"
            act="$(printf '%s' "$line" | cut -d' ' -f4-)"
            _fail "py: $leg" "$exp" "$act"
            ;;
        DRIVER-DONE*)
            :
            ;;
        *)
            [ -z "$line" ] && continue
            _fail "py driver stray output" "PASS/FAIL lines only" "$line"
            ;;
    esac
done <<EOF
$DRIVER_OUT
EOF
if [ "$DRIVER_RC" -ne 0 ]; then
    _fail "the python driver exited non-zero" "0" "$DRIVER_RC (stderr: $(tail -3 "$FAKE_HOME/driver.err" 2>/dev/null))"
fi
DRIVER_N="$(printf '%s\n' "$DRIVER_OUT" | grep -c '^\(PASS\|FAIL\) ' || true)"
assert_eq "the python driver produced legs (never zero)" "true" "$([ "$DRIVER_N" -gt 0 ] && echo true || echo false)"

# ===========================================================================
section "(sh) the lib.sh sidecar helpers — publish/clear/read rc 0/1/2"

new_install
guard_install
(
    export INSTALL_DIR
    # shellcheck disable=SC1090
    . "$LIBSH" >/dev/null 2>&1
    rc_read_absent=0
    journal_sidecar_read >/dev/null 2>&1 || rc_read_absent=$?
    journal_sidecar_publish '{"captured_previous":"vB","displaced_version":null,"target":"vT","run_id":"r-sh1","started_at":"2026-12-01T00:00:00Z","quarantined":[]}' \
        && rc_pub=0 || rc_pub=$?
    rc_read_ok=0
    journal_sidecar_read >/dev/null 2>&1 || rc_read_ok=$?
    printf 'not json{' > "$INSTALL_DIR/releases/rollback.facts.json"
    rc_read_torn=0
    journal_sidecar_read >/dev/null 2>&1 || rc_read_torn=$?
    journal_sidecar_clear
    rc_after_clear=0
    journal_sidecar_read >/dev/null 2>&1 || rc_after_clear=$?
    journal_sidecar_clear  # idempotent — must not fail the shell
    echo "RESULT $rc_read_absent $rc_pub $rc_read_ok $rc_read_torn $rc_after_clear"
) > "$FAKE_HOME/sh1.out" 2>/dev/null
SH1="$(grep '^RESULT ' "$FAKE_HOME/sh1.out" | cut -d' ' -f2-)"
assert_eq "journal_sidecar_read absent ⇒ rc 1 · publish ⇒ 0 · read ⇒ 0 · torn ⇒ 2 · cleared ⇒ 1" \
    "1 0 0 2 1" "$SH1"

# ===========================================================================
section "(fix2-sh) a publisher that never learned the quarantine set renders null"

# THE DEFECT (review FIX 2 — the fail-open): _journal_facts_reset
# defaulted _JF_QUARANTINED_KNOWN to 1 ("known, and empty"), so a
# publisher with NO prior sidecar and no explicit `quarantined` argument
# rendered "quarantined":[] — KNOWING the release was not quarantined
# when it had never learned the set.  The closer saw a LIST, did NOT
# halt sidecar_unknown, and could author a rollback onto a release whose
# quarantine status is unknown: the fail-OPEN direction.
#
# THE PIN: the publisher renders JSON null (UNKNOWN), and the daemon's
# closer REFUSES that shape (the closer's own pin is the
# "py-closer-unknown-quarantine-null-halts" leg in the driver below —
# the two together are the end-to-end contract).
new_install
guard_install
# a TORN journal and NO prior sidecar: the publisher can learn nothing
printf '{"current":"vC","previous":"vB","in_flight":null,"history":[]' > "$JP"
(
    export INSTALL_DIR
    # shellcheck disable=SC1090
    . "$LIBSH" >/dev/null 2>&1
    journal_sidecar_publish_update target '"vT"' run_id '"r-fix2"' \
        started_at '"2026-12-01T00:00:00Z"' >/dev/null 2>&1
    echo "RESULT $(cat "$INSTALL_DIR/releases/rollback.facts.json" 2>/dev/null)"
) > "$FAKE_HOME/sh-fix2.out" 2>/dev/null
SH_FIX2="$(grep '^RESULT ' "$FAKE_HOME/sh-fix2.out" | cut -d' ' -f2-)"
case "$SH_FIX2" in
    *'"quarantined":null'*) _pass ;;
    *) _fail "(fix2-sh) a publisher that never learned the quarantine set renders null (UNKNOWN), never []" \
        '"quarantined":null' "$SH_FIX2" ;;
esac
# the explicit argument MUST still render the KNOWN set (the normal path
# is unchanged)
new_install
guard_install
(
    export INSTALL_DIR
    # shellcheck disable=SC1090
    . "$LIBSH" >/dev/null 2>&1
    journal_sidecar_publish_update quarantined "vQ1" target '"vT"' >/dev/null 2>&1
    echo "RESULT $(cat "$INSTALL_DIR/releases/rollback.facts.json" 2>/dev/null)"
) > "$FAKE_HOME/sh-fix2b.out" 2>/dev/null
SH_FIX2B="$(grep '^RESULT ' "$FAKE_HOME/sh-fix2b.out" | cut -d' ' -f2-)"
case "$SH_FIX2B" in
    *'"quarantined":["vQ1"]'*) _pass ;;
    *) _fail "(fix2-sh) the explicit quarantined argument still renders the KNOWN set" \
        '"quarantined":["vQ1"]' "$SH_FIX2B" ;;
esac

# ===========================================================================
section "(sh) journal_sidecar_field + the space-joined quarantined list"

new_install
guard_install
(
    export INSTALL_DIR
    # shellcheck disable=SC1090
    . "$LIBSH" >/dev/null 2>&1
    journal_sidecar_publish '{"captured_previous":"vB","displaced_version":"vC","target":"vT","run_id":"r-sh2","started_at":"2026-12-01T00:00:00Z","quarantined":["vQ1","vQ2","vQ3"]}'
    tgt="$(journal_sidecar_field "$(journal_sidecar_read)" target)"
    quar="$(journal_sidecar_field "$(journal_sidecar_read)" quarantined)"
    echo "RESULT tgt=$tgt quar=$quar"
) > "$FAKE_HOME/sh2.out" 2>/dev/null
SH2_LINE="$(grep '^RESULT ' "$FAKE_HOME/sh2.out")"
case "$SH2_LINE" in
    "RESULT tgt=vT quar=vQ1 vQ2 vQ3") _pass ;;
    *) _fail "journal_sidecar_field: target + the space-joined quarantined list (one probe line)" \
        "RESULT tgt=vT quar=vQ1 vQ2 vQ3" "$SH2_LINE" ;;
esac
# the extractor returns the BARE value (the tgt= prefix is the echo
# template, never the extractor's output — dispatcher item 1)
SH2_TGT="$(INSTALL_DIR="$INSTALL_DIR" bash -c '
    . "'"$LIBSH"'" >/dev/null 2>&1
    journal_sidecar_field "$(journal_sidecar_read)" target
' 2>/dev/null)"
assert_eq "journal_sidecar_field target returns the BARE value" "vT" "$SH2_TGT"

# ===========================================================================
section "(sh) journal_is_quarantined_or_unknown — rc 0/1/3"

new_install
guard_install
(
    export INSTALL_DIR
    # shellcheck disable=SC1090
    . "$LIBSH" >/dev/null 2>&1
    # readable journal, empty set ⇒ rc 1 (not quarantined)
    journal_is_quarantined_or_unknown vQx >/dev/null 2>&1; r1=$?
    # readable journal, version present ⇒ rc 0
    journal_write "$(printf '%s' "$(cat "$JP")" | sed 's/"quarantined":\[\]/"quarantined":["vQy"]/')"
    journal_is_quarantined_or_unknown vQy >/dev/null 2>&1; r2=$?
    journal_is_quarantined_or_unknown vQz >/dev/null 2>&1; r2b=$?
    # torn journal + NO sidecar ⇒ rc 3 (UNKNOWN, fail closed)
    jbytes="$(wc -c < "$JP")"
    head -c $((jbytes / 2)) "$JP" > "$JP.cut" && mv "$JP.cut" "$JP"
    journal_is_quarantined_or_unknown vQy >/dev/null 2>&1; r3=$?
    # torn journal + a sidecar ANSWERING the quarantine ⇒ rc by the sidecar
    journal_sidecar_publish '{"captured_previous":"vB","displaced_version":null,"target":"vT","run_id":"r-sh3","started_at":"2026-12-01T00:00:00Z","quarantined":["vQy"]}'
    journal_is_quarantined_or_unknown vQy >/dev/null 2>&1; r4=$?
    journal_is_quarantined_or_unknown vQz >/dev/null 2>&1; r4b=$?
    echo "RESULT $r1 $r2 $r2b $r3 $r4 $r4b"
) > "$FAKE_HOME/sh3.out" 2>/dev/null
assert_eq "quarantine three-state: not=1 · quarantined=0 · UNKNOWN=3 (torn+absent) · sidecar answers when the journal is torn" \
    "1 0 1 3 0 1" "$(grep '^RESULT ' "$FAKE_HOME/sh3.out" | cut -d' ' -f2-)"

# ===========================================================================
section "(sh) the publish sites fire IN ORDER (S2 → S1+S3 → S5 → S6)"

new_install
guard_install
(
    export INSTALL_DIR
    # shellcheck disable=SC1090
    . "$LIBSH" >/dev/null 2>&1
    probe() { # <label> — print <label>:<sidecar-state>
        if journal_sidecar_read >/dev/null 2>&1; then
            t="$(journal_sidecar_field "$(journal_sidecar_read)" target)"
            rid="$(journal_sidecar_field "$(journal_sidecar_read)" run_id)"
            cap="$(journal_sidecar_field "$(journal_sidecar_read)" captured_previous)"
            q="$(journal_sidecar_field "$(journal_sidecar_read)" quarantined)"
            echo "$label:exists t=$t run=$rid cap=$cap q=$q"
        else
            echo "$label:absent"
        fi
    }
    label=A-after-open; probe
    journal_open_txn "promote" "vT" >/dev/null 2>&1
    label=B-after-open_txn; probe
    journal_mark_captured_previous "vB" >/dev/null 2>&1
    label=C-after-captured; probe
    journal_quarantine "vQ1" >/dev/null 2>&1
    label=D-after-quarantine; probe
    journal_close_txn >/dev/null 2>&1
    label=E-after-close; probe
) > "$FAKE_HOME/sh4.out" 2>/dev/null
SH4_A="$(grep '^A-after-open' "$FAKE_HOME/sh4.out")"
SH4_B="$(grep '^B-after-open_txn' "$FAKE_HOME/sh4.out")"
SH4_C="$(grep '^C-after-captured' "$FAKE_HOME/sh4.out")"
SH4_D="$(grep '^D-after-quarantine' "$FAKE_HOME/sh4.out")"
SH4_E="$(grep '^E-after-close' "$FAKE_HOME/sh4.out")"
assert_eq "S2: before any site the sidecar is absent" "A-after-open:absent" "$SH4_A"
case "$SH4_B" in
    *"B-after-open_txn:exists t=vT run="*) _pass ;;
    *) _fail "S2 journal_open_txn publishes target+run_id" "exists t=vT run=<id>" "$SH4_B" ;;
esac
case "$SH4_C" in
    *"C-after-captured:exists t=vT"*"cap=vB"*) _pass ;;
    *) _fail "S1+S3 journal_mark_captured_previous adds captured_previous" "cap=vB" "$SH4_C" ;;
esac
case "$SH4_D" in
    *"D-after-quarantine:exists"*"q=vQ1"*) _pass ;;
    *) _fail "S5 journal_quarantine refreshes the sidecar's set" "q=vQ1" "$SH4_D" ;;
esac
assert_eq "S6 journal_close_txn clears the sidecar (GC)" "E-after-close:absent" "$SH4_E"

# ===========================================================================
section "(sh) the refresh hook republishes ONLY when the set differs"

new_install
guard_install
(
    export INSTALL_DIR
    # shellcheck disable=SC1090
    . "$LIBSH" >/dev/null 2>&1
    journal_open_txn "promote" "vT" >/dev/null 2>&1
    journal_quarantine "vQ1" >/dev/null 2>&1
    b1="$(sha256sum "$INSTALL_DIR/releases/rollback.facts.json" 2>/dev/null | cut -d' ' -f1)"
    # an ordinary append that does NOT change the quarantine set ⇒ bytes unchanged
    journal_history_append "staged" "no quarantine change" >/dev/null 2>&1
    b2="$(sha256sum "$INSTALL_DIR/releases/rollback.facts.json" 2>/dev/null | cut -d' ' -f1)"
    # a quarantine CHANGE ⇒ the sidecar republishes
    journal_quarantine "vQ2" >/dev/null 2>&1
    b3="$(sha256sum "$INSTALL_DIR/releases/rollback.facts.json" 2>/dev/null | cut -d' ' -f1)"
    q3="$(journal_sidecar_field "$(journal_sidecar_read)" quarantined)"
    echo "RESULT b_same=$([ "$b1" = "$b2" ] && echo yes || echo no) b_diff=$([ "$b2" != "$b3" ] && echo yes || echo no) q=$q3"
) > "$FAKE_HOME/sh5.out" 2>/dev/null
SH5="$(grep '^RESULT ' "$FAKE_HOME/sh5.out" | cut -d' ' -f2-)"
case "$SH5" in
    b_same=yes\ b_diff=yes\ q=*) _pass ;;
    *) _fail "refresh hook: same set ⇒ byte-identical · changed set ⇒ republished" \
        "b_same=yes b_diff=yes q=vQ1 vQ2" "b_same/no=$SH5" ;;
esac

# ===========================================================================
section "(sh) journal_heartbeat publishes nothing"

new_install
guard_install
(
    export INSTALL_DIR
    # shellcheck disable=SC1090
    . "$LIBSH" >/dev/null 2>&1
    journal_heartbeat >/dev/null 2>&1 || true
    echo "RESULT absent=$([ ! -f "$INSTALL_DIR/releases/rollback.facts.json" ] && echo yes || echo no)"
    journal_sidecar_publish '{"captured_previous":"vB","displaced_version":null,"target":"vT","run_id":"r-hb","started_at":"2026-12-01T00:00:00Z","quarantined":[]}'
    b1="$(sha256sum "$INSTALL_DIR/releases/rollback.facts.json" | cut -d' ' -f1)"
    journal_heartbeat >/dev/null 2>&1 || true
    b2="$(sha256sum "$INSTALL_DIR/releases/rollback.facts.json" | cut -d' ' -f1)"
    echo "RESULT unchanged=$([ "$b1" = "$b2" ] && echo yes || echo no)"
) > "$FAKE_HOME/sh6.out" 2>/dev/null
assert_eq "heartbeat with NO sidecar creates nothing" "RESULT absent=yes" "$(grep -m1 '^RESULT absent' "$FAKE_HOME/sh6.out")"
assert_eq "heartbeat with a sidecar leaves it byte-identical" "RESULT unchanged=yes" "$(grep '^RESULT unchanged' "$FAKE_HOME/sh6.out")"

# ===========================================================================
section "(sh) journal_archive_facts — the newest archive ⇒ facts"

new_install
guard_install
(
    export INSTALL_DIR
    # shellcheck disable=SC1090
    . "$LIBSH" >/dev/null 2>&1
    journal_archive_facts >/dev/null 2>&1; rc_none=$?
    mkdir -p "$INSTALL_DIR/releases/journal-history"
    printf '%s\n' '[{"ts":"2026-11-30T00:00:00Z","event":"open_txn","detail":"target vOld run_id r-old"},{"ts":"2026-12-01T00:00:00Z","event":"intent_flip","detail":"target vT run_id r-arch-shell"}]' \
        > "$INSTALL_DIR/releases/journal-history/20261201T120000Z.json"
    facts="$(journal_archive_facts)" && rc_arch=0 || rc_arch=$?
    echo "RESULT rc_none=$rc_none rc_arch=$rc_arch facts=$facts"
) > "$FAKE_HOME/sh7.out" 2>/dev/null
SH7="$(grep '^RESULT ' "$FAKE_HOME/sh7.out" | cut -d' ' -f2-)"
case "$SH7" in
    *"rc_none=1 rc_arch=0 facts="*"vT"*) _pass ;;
    *) _fail "journal_archive_facts: none ⇒ rc 1 · newest archive ⇒ facts naming the target" \
        "rc_none=1 rc_arch=0 facts=..vT.." "$SH7" ;;
esac

# ===========================================================================
section "(sh) the rollback.sh degraded legs — torn journal + a valid sidecar"

new_install
guard_install
# the target release must exist and be safe
mkdir -p "$INSTALL_DIR/releases/vB"
printf '{"manifest_version":"1.0.0","binary_version":"vB","rollback_safe":true}\n' > "$INSTALL_DIR/releases/vB/manifest.json"
ln -sfn "releases/vC" "$INSTALL_DIR/current"
printf '{"current":"vC","previous":"vB","in_flight":null,"rollback_window_count":{"24h":0,"window_start":null},"cooldown_until":null,"quarantined":[],"history":[]}\n' > "$JP"
jbytes="$(wc -c < "$JP")"
head -c $((jbytes / 2)) "$JP" > "$JP.cut" && mv "$JP.cut" "$JP"
# a VALID sidecar describing THIS txn (live vC == displaced_version ⇒ unflipped frame)
printf '%s\n' '{"captured_previous":"vB","displaced_version":"vC","target":"vT","run_id":"r-deg","started_at":"'"$(date -u '+%Y-%m-%dT%H:%M:%SZ')"'","quarantined":[]}' > "$SC"
DEG_OUT="$(HOME="$INSTALL_DIR" TARGET=sandbox INSTALL_DIR="$INSTALL_DIR" PORT=19999 \
    timeout 60 bash "$ROLLBACK" sandbox 2>&1)"
DEG_RC=$?
case "$DEG_OUT" in
    *"no rollback target supplied"*)
        _fail "degraded: the sidecar supplies the target (no caller target needed)" \
            "no target-supply refusal" "refused: $(printf '%s' "$DEG_OUT" | tail -2)"
        ;;
    *) _pass ;;
esac
case "$DEG_OUT" in
    *"rollback.facts.json"*) _pass ;;
    *) _fail "degraded: the _log names the sidecar path it resolved from" \
        "*rollback.facts.json*" "$(printf '%s' "$DEG_OUT" | tail -3)" ;;
esac

# ===========================================================================
section "summary"
printf 'PASS=%s FAIL=%s\n' "$PASS" "$FAIL"
if [ "$FAIL" -gt 0 ]; then
    printf 'FAILED:%s\n' "$FAILED_TESTS"
    exit 1
fi
printf '=== ALL TESTS PASSED ===\n'
exit 0
