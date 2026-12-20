"""Unit tests for ``daemon/tools/upgrade_journal.py`` (P2.2 Dispatch B, T4/T5).

The Python twin of ``scripts/upgrade/lib.sh``'s journal + lock discipline.
The PROTOCOL — not shared code — is the contract (D-FA5.1): every function
here is tested against its lib.sh counterpart's semantics, including
cross-writer interop in BOTH directions (Python-written journal → lib.sh
journal_update; lib.sh-written → Python read/write).

Coverage groups (phase2-plan T4/T5 acceptance):

* Torn-safe reads — empty / truncated / non-object journals raise
  ``JournalTorn``; well-formed journals round-trip.
* Atomic writes — kill -9 mid-write leaves the journal intact (real
  SIGKILL against a looping child writer, bounded < 2 s), and the
  deterministic equivalent: a partial temp file on disk never replaces
  the journal.
* ADR-034 splice discipline — the document round-trips STRUCTURALLY; a
  hand-edited duplicated top-level key (the only synthesizable ≥2
  divergence) is tolerated on read, normalizes last-wins identically to
  lib.sh's last-occurrence splice target, and NO occurrence-counting
  assertion exists (the tolerance is tested, not violated).
* ``rollback.lock.d`` mkdir-lock protocol — acquire/free/busy, BOTH
  stale-break branches (stale heartbeat + dead owner; dead owner with a
  FRESH heartbeat), a LIVE owner's lock never broken on heartbeat age
  alone, ownership-guarded heartbeat + release.
* PendingOp persistence — write/read/clear round-trip, garbage-tolerant
  ``from_json``.
* Nonce store (D-FA3.3) — mint format, normalized/grouped echo matching,
  find-prefers-unconsumed, consume stamps single-use + audit history,
  GC drops consumed/expired but KEEPS unparseable-TTL entries.
* ``reconcile_pending_op`` — terminal-event closure, in-flight guard,
  expiry+grace clearance, restart-kind never touched, torn journal
  no-op, and the READ-FIRST byte-identical no-op.
* Executor spawn (D-FA1.3 / D4 / T5) — ``executor_env`` allowlist (pure
  function), a REAL daemonized spawn whose child env is exactly the
  allowlist (API-key-class + ENSEMBLE_UPGRADE_LIVE absent) and whose
  process group is independent of the parent, and the static
  no-BashProcessRegistry assertion.
* ``classify_user_origin`` — registry-backed user-origin classification
  (verdict §4): exact "api" + registered chat source_type; every
  ``internal_*`` / agent / scheduler source fails closed, prefix dialects
  are dead, and the nonce content check is hyphen-tolerant on both sides.

All fixtures live under ``tmp_path`` — never a real install dir, never
live. lib.sh interop runs ``bash`` subprocesses with a scrubbed env.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import signal
import subprocess
import sys
import threading
import time
import warnings
from pathlib import Path
from typing import Any

import pytest

from daemon.services import upgrade_journal_sweep as uj_sweep
from daemon.tools import upgrade_journal as uj
from daemon.tools.upgrade_journal import (
    EXECUTOR_ENV_ALLOWLIST,
    EXECUTOR_ENV_PREFIXES,
    NONCE_RE,
    NONCE_TTL_S,
    USER_ORIGIN_CHAT_SOURCE_TYPES,
    USER_ORIGIN_WINDOW_S,
    JournalTorn,
    PendingAction,
    PendingOp,
    classify_user_origin,
    is_user_origin_source,
    journal_init,
    journal_read,
    journal_update_field,
    journal_write,
    lock_acquire,
    lock_dir,
    lock_heartbeat,
    lock_release,
    mint_nonce,
    nonce_grouped,
    nonce_in_content,
    user_origin_sources_display,
)

# Repo root: tests/unit/tools/test_upgrade_journal.py -> parents[3].
REPO_ROOT = Path(__file__).resolve().parents[3]
LIB_SH = REPO_ROOT / "scripts" / "upgrade" / "lib.sh"

# A port that is none of: dev 8079, demo 7979, prod 9797 — and is never
# actually bound by these tests (status.sh only probes it read-only).
# Same name+type as test_upgrade_tools.py's SANDBOX_PORT (a shared test
# module is P2.3 — until then keep the two aligned).
SANDBOX_PORT = 8399


# ── Fixtures ─────────────────────────────────────────────────────────────────


@pytest.fixture
def install(tmp_path: Path) -> Path:
    """A fresh staged-install fixture: journal initialized, extensions on."""
    inst = tmp_path / "install"
    (inst / "releases").mkdir(parents=True)
    journal_init(inst)
    uj.ensure_extensions(inst)
    return inst


def _write_manifest(rel_dir: Path, version: str, *, rollback_safe: bool = True) -> None:
    rel_dir.mkdir(parents=True, exist_ok=True)
    (rel_dir / "manifest.json").write_text(
        json.dumps(
            {
                "version": version,
                "binary_version": f"v{version}",
                "staged_at": "2026-08-22T09:00:00Z",
                "rollback_safe": rollback_safe,
                "known_schema_gen": 14,
            }
        ),
        encoding="utf-8",
    )


def _dead_pid() -> int:
    """A pid that is verifiably dead right now (spawn + reap a sleep 0)."""
    proc = subprocess.Popen(["sleep", "0"])
    proc.wait(timeout=10)
    deadline = time.monotonic() + 2.0
    while time.monotonic() < deadline:
        try:
            os.kill(proc.pid, 0)
        except ProcessLookupError:
            return proc.pid
        except PermissionError:  # pragma: no cover — not expected for own child
            return proc.pid
        time.sleep(0.01)
    pytest.fail("could not obtain a dead pid for the stale-lock fixture")


def _isolated_home(base: Path) -> str:
    """M3 (P2.2 fix pass 2026-08-23): a fake HOME for subprocess env dicts —
    lib.sh's resolve_env canon-checks ``$HOME/agents-ensemble*`` (a
    live-path READ on any host with an install). No subprocess started by
    this module may reach the developer's real home."""
    home = base / "fake-home"
    home.mkdir(exist_ok=True)
    return str(home)


def _bash_lib(install_dir: Path, script: str) -> subprocess.CompletedProcess:
    """Run a bash snippet with lib.sh sourced and INSTALL_DIR pointed at the
    fixture. The env is deliberately SCRUBBED (only PATH/HOME survive) so an
    ambient developer shell (which may leak the live daemon's POSTGRES_DB)
    cannot color the interop result."""
    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": _isolated_home(install_dir.parent),  # M3: never the real home
        "GOMODCACHE": "/home/nea/go/pkg/mod",
        "GOCACHE": "/home/nea/.cache/go-build",
        "INSTALL_DIR": str(install_dir),
    }
    return subprocess.run(
        ["bash", "-c", f'. "{LIB_SH}"\n{script}'],
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )


# ── Torn-safe reads ──────────────────────────────────────────────────────────


class TestTornSafeRead:
    def test_round_trip(self, install: Path) -> None:
        # Predicate-2 (D4 self-read) refuses a candidate that drops top-level keys vs the live document — seed from the live journal and mutate only the field under test.
        data = journal_read(install)
        data["current"] = "1.2.2"
        journal_write(install, data)
        assert journal_read(install)["current"] == "1.2.2"

    def test_absent_journal_raises_torn(self, tmp_path: Path) -> None:
        inst = tmp_path / "empty-install"
        (inst / "releases").mkdir(parents=True)
        with pytest.raises(JournalTorn, match="journal absent"):
            journal_read(inst)

    def test_empty_file_is_torn(self, install: Path) -> None:
        uj.journal_path(install).write_text("", encoding="utf-8")
        with pytest.raises(JournalTorn, match="EMPTY"):
            journal_read(install)

    def test_truncated_json_is_torn(self, install: Path) -> None:
        uj.journal_path(install).write_text('{"current":"1.2.2",', encoding="utf-8")
        with pytest.raises(JournalTorn, match="unparseable"):
            journal_read(install)

    def test_non_object_json_is_torn(self, install: Path) -> None:
        uj.journal_path(install).write_text("[1,2,3]", encoding="utf-8")
        with pytest.raises(JournalTorn, match="not a JSON object"):
            journal_read(install)

    def test_journal_init_idempotent(self, tmp_path: Path) -> None:
        inst = tmp_path / "fresh"
        (inst / "releases").mkdir(parents=True)
        assert not uj.journal_path(inst).is_file()
        journal_init(inst)
        first = uj.journal_path(inst).read_bytes()
        journal_init(inst)  # second call is a no-op
        assert uj.journal_path(inst).read_bytes() == first


# ── Atomic writes — kill -9 safety (T4 acceptance) ───────────────────────────


class TestAtomicWriteKillSafety:
    def test_kill9_mid_write_never_tears_journal(self, tmp_path: Path) -> None:
        """REAL SIGKILL against a looping child writer: after every kill the
        journal is complete-and-parseable (0 torn reads). Bounded: 4 rounds ×
        ≤0.3 s kill delay, well under 2 s."""
        child_code = (
            "import sys, time\n"
            "from pathlib import Path\n"
            f"sys.path.insert(0, {str(REPO_ROOT)!r})\n"
            "from daemon.tools import upgrade_journal as uj\n"
            "install = Path(sys.argv[1])\n"
            "payload = 'x' * 400_000\n"
            "i = 0\n"
            "while True:\n"
            "    uj.journal_write(install, {'current': f'v{i}', 'history': [{'detail': payload}]})\n"
            "    i += 1\n"
        )
        torn_reads = 0
        for round_no in range(4):
            inst = tmp_path / f"kill-{round_no}"
            (inst / "releases").mkdir(parents=True)
            journal_init(inst)
            child = subprocess.Popen(
                [sys.executable, "-c", child_code, str(inst)],
                cwd=str(REPO_ROOT),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            # Kill at a varied, short delay so some rounds land mid-write.
            time.sleep(0.05 + 0.05 * round_no)
            child.send_signal(signal.SIGKILL)
            child.wait(timeout=10)  # Popen reaps; no separate waitpid needed
            try:
                data = journal_read(inst)
            except JournalTorn:
                torn_reads += 1
                continue
            # The journal is either the init document or a completed payload —
            # never a mix (a torn write would raise above).
            assert data.get("current") is None or data["current"].startswith("v")
            # A leftover temp file is ALLOWED (that is the crash signature) —
            # but the journal itself must be complete JSON.
        assert torn_reads == 0, "SIGKILL mid-write produced a torn journal"

    def test_partial_temp_file_never_replaces_journal(self, install: Path) -> None:
        """Deterministic equivalent: a killed writer's partial temp file sits
        next to the journal — reads ignore it, the journal stays intact, and
        the NEXT journal_write cleans up its own temp via os.replace."""
        jp = uj.journal_path(install)
        before = jp.read_bytes()
        # Simulate the crash artifact: a partial payload in a temp sibling.
        (install / "releases" / "state.json.tmp.99999.12345").write_text(
            '{"current":"1.2.2","prev', encoding="utf-8"
        )
        assert journal_read(install)["current"] is None  # untouched
        assert jp.read_bytes() == before
        # A subsequent atomic write still succeeds and lands whole.
        journal_update_field(install, "current", "1.2.3")
        assert journal_read(install)["current"] == "1.2.3"

    def test_write_leaves_no_temp_after_success(self, install: Path) -> None:
        journal_update_field(install, "current", "1.2.3")
        leftovers = list((install / "releases").glob("state.json.tmp.*"))
        assert leftovers == [], f"temp leftovers after a clean write: {leftovers}"


# ── journal_update_field semantics + ADR-034 ─────────────────────────────────


class TestUpdateFieldSemantics:
    def test_unknown_field_raises_keyerror(self, install: Path) -> None:
        with pytest.raises(KeyError, match="schema drift"):
            journal_update_field(install, "not_a_field", 1)

    def test_torn_journal_never_written_over(self, install: Path) -> None:
        uj.journal_path(install).write_text('{"current":"1.2', encoding="utf-8")
        with pytest.raises(JournalTorn):
            journal_update_field(install, "current", "1.2.3")
        # The torn bytes are preserved verbatim — halt-for-human, not masked.
        assert uj.journal_path(install).read_text(encoding="utf-8") == '{"current":"1.2'

    def test_unknown_extra_fields_carried_through(self, install: Path) -> None:
        """ADR-034 structural round-trip: a lib.sh-era/hand-edited extra field
        survives a Python field update untouched."""
        data = journal_read(install)
        data["hand_edited_note"] = "keep me"
        journal_write(install, data)
        journal_update_field(install, "current", "1.2.3")
        assert journal_read(install)["hand_edited_note"] == "keep me"


class TestADR034SpliceDiscipline:
    """ADR-034 BINDING: lib.sh ``journal_update`` splices textually at the LAST
    occurrence of a field name and deliberately tolerates a field name
    occurring ≥2 times (hand-edit only). This suite TESTS the tolerance —
    it does not violate it, and it contains no occurrence-counting
    assertions (a single-occurrence assert is P2.3 territory)."""

    DUP_KEY_DOC = (
        '{"current":"1.2.2","previous":null,"in_flight":null,'
        '"rollback_window_count":{"24h":0,"window_start":null},'
        '"cooldown_until":null,"quarantined":[],"history":[],'
        '"current":"9.9.9"}'
    )

    def test_duplicated_key_tolerated_on_read(self, install: Path) -> None:
        uj.journal_path(install).write_text(self.DUP_KEY_DOC, encoding="utf-8")
        data = journal_read(install)  # must NOT raise
        # json.loads normalizes duplicated keys LAST-WINS — the same field
        # lib.sh's last-occurrence splice targets.
        assert data["current"] == "9.9.9"

    def test_python_update_matches_libsh_last_occurrence_target(
        self, install: Path
    ) -> None:
        """On a divergent document the two writers behave differently — and
        that asymmetry is the ADR-034 contract, tested honestly:

        * Python's STRUCTURAL update normalizes cleanly: the result parses
          with current='2.0.0' (duplicated keys collapse — json.loads
          last-wins semantics, no occurrence assertions anywhere).
        * lib.sh's TEXTUAL splice on the same divergent doc does NOT
          cleanly target either occurrence (it splices at the last key but
          consumes the first occurrence's value — the middle gets
          duplicated; the semantic last-wins value stays the stale one).
          This is exactly why ADR-034 declares divergence hand-edit-only
          and forbids tightening: out-of-contract input, garbage-tolerated.
          The required property is only that lib.sh's splice NEVER produces
          a torn/unparseable journal (fail-safe, not fail-clean).
        """
        uj.journal_path(install).write_text(self.DUP_KEY_DOC, encoding="utf-8")
        journal_update_field(install, "current", "2.0.0")
        normalized = journal_read(install)
        assert normalized["current"] == "2.0.0"
        raw = uj.journal_path(install).read_text(encoding="utf-8")
        assert raw.count('"current"') == 1, (
            "structural write must normalize the divergence away (the ≥2 "
            "state is an input artifact, never an output artifact)"
        )

        # lib.sh side on the same divergent input: splice completes, result
        # still parses (never torn) — divergence tolerance, not correctness.
        inst2 = install.parent / "libsh-dup"
        (inst2 / "releases").mkdir(parents=True)
        uj.journal_path(inst2).write_text(self.DUP_KEY_DOC, encoding="utf-8")
        rc = _bash_lib(inst2, 'journal_update current \'"2.0.0"\'')
        assert rc.returncode == 0, rc.stderr
        libsh_result = json.loads(uj.journal_path(inst2).read_text())
        assert isinstance(libsh_result, dict)  # parseable — never torn

    def test_no_occurrence_counting_in_python_module(self) -> None:
        """ADR-034 binding: the Python module must contain NO
        occurrence-counting assertion on field names (a single-occurrence
        assert is P2.3 hardening territory — forbidden here). AST-walked,
        NOT substring-scanned: the old line filter (dropping
        triple-quote-bearing lines) was evadable via
        ``len([k for k in d if k == f])``-style counting and brittle
        against multi-line strings; walking real
        ``Call`` nodes catches every ``.count(...)`` invocation while
        docstrings/comments that legitimately DISCUSS the discipline
        cannot false-positive (they are string constants, never Call
        nodes)."""
        import ast

        source = (REPO_ROOT / "daemon" / "tools" / "upgrade_journal.py").read_text(
            encoding="utf-8"
        )
        tree = ast.parse(source)
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                func = node.func
                assert not (
                    isinstance(func, ast.Attribute) and func.attr == "count"
                ), (
                    "ADR-034 violation: .count(...) call found in executable "
                    "code — occurrence-counting is P2.3 territory, not P2.2"
                )
            if isinstance(node, (ast.Name, ast.Attribute)):
                ident = node.id if isinstance(node, ast.Name) else node.attr
                assert ident not in ("occurrences", "occurrence_count"), (
                    f"ADR-034 violation: identifier {ident!r} found in "
                    "executable code — occurrence-counting is P2.3 "
                    "territory, not P2.2"
                )


# ── rollback.lock.d mkdir-lock protocol ──────────────────────────────────────


class TestLockProtocol:
    def test_acquire_free_and_reacquire(self, install: Path) -> None:
        acquired, busy = lock_acquire(install, "r-1")
        assert acquired and busy is None
        assert (lock_dir(install) / "run_id").read_text().strip() == "r-1"
        assert lock_release(install) is True
        assert not lock_dir(install).exists()
        acquired2, _ = lock_acquire(install, "r-2")
        assert acquired2

    def test_busy_lock_reports_holder_run_id(self, install: Path) -> None:
        lock_acquire(install, "r-holder", owner_pid=os.getpid())
        acquired, busy = lock_acquire(install, "r-other", wait_s=0.0)
        assert acquired is False
        assert busy == "r-holder"
        # A LIVE owner's lock is NEVER broken — even with a stale heartbeat.
        stale_epoch = int(time.time()) - (uj.LOCK_STALE_S + 100)
        (lock_dir(install) / "heartbeat").write_text(f"{stale_epoch}\n", encoding="utf-8")
        acquired2, busy2 = lock_acquire(install, "r-other2", wait_s=0.0)
        assert acquired2 is False and busy2 == "r-holder"
        assert lock_dir(install).exists()  # not broken, not moved
        assert list((install / "releases").glob("rollback.lock.d.stale.*")) == []

    def test_stale_break_branch_a_stale_heartbeat_dead_owner(
        self, install: Path
    ) -> None:
        """Branch 1: heartbeat older than LOCK_STALE_S AND owner dead → the
        lock is mv'd to rollback.lock.stale.<pid> and re-acquired."""
        dead = _dead_pid()
        lock_dir(install).mkdir()
        (lock_dir(install) / "owner").write_text(f"{dead}\n", encoding="utf-8")
        (lock_dir(install) / "run_id").write_text("r-dead-old\n", encoding="utf-8")
        (lock_dir(install) / "heartbeat").write_text(
            f"{int(time.time()) - (uj.LOCK_STALE_S + 100)}\n", encoding="utf-8"
        )
        acquired, busy = lock_acquire(install, "r-fresh", wait_s=0.0)
        assert acquired is True and busy is None
        assert (lock_dir(install) / "run_id").read_text().strip() == "r-fresh"
        stale = list((install / "releases").glob("rollback.lock.d.stale.*"))
        assert len(stale) == 1, "stale-broken lock must be preserved as .stale.*"

    def test_stale_break_branch_b_dead_owner_fresh_heartbeat(
        self, install: Path
    ) -> None:
        """Branch 2: owner pid dead even with a FRESH heartbeat (crash left a
        fresh dir) → broken too (lib.sh mirror)."""
        dead = _dead_pid()
        lock_dir(install).mkdir()
        (lock_dir(install) / "owner").write_text(f"{dead}\n", encoding="utf-8")
        (lock_dir(install) / "run_id").write_text("r-crashed\n", encoding="utf-8")
        (lock_dir(install) / "heartbeat").write_text(
            f"{int(time.time())}\n", encoding="utf-8"
        )
        acquired, busy = lock_acquire(install, "r-fresh", wait_s=0.0)
        assert acquired is True and busy is None
        assert (lock_dir(install) / "run_id").read_text().strip() == "r-fresh"

    def test_heartbeat_ownership_guarded(self, install: Path) -> None:
        lock_acquire(install, "r-1", owner_pid=os.getpid())
        # A NON-owner pid cannot keep another process's lock alive.
        other_pid = os.getpid() + 1  # not the owner of this lock dir
        assert lock_heartbeat(install, owner_pid=other_pid) is False
        assert lock_heartbeat(install, owner_pid=os.getpid()) is True

    def test_release_ownership_guarded(self, install: Path) -> None:
        lock_acquire(install, "r-1", owner_pid=os.getpid())
        other_pid = os.getpid() + 1
        assert lock_release(install, owner_pid=other_pid) is False
        assert lock_dir(install).exists()  # left in place
        assert lock_release(install, owner_pid=os.getpid()) is True

    def test_libsh_lock_interop_live_holder(self, install: Path) -> None:
        """Cross-writer mutual exclusion: a lib.sh-held lock (LIVE bash owner)
        blocks Python's acquire with the holder's run_id, and vice versa —
        the mkdir-lock protocol is one protocol regardless of writer."""
        import subprocess as sp

        env = {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "HOME": _isolated_home(install.parent),  # M3: never the real home
        "GOMODCACHE": "/home/nea/go/pkg/mod",
        "GOCACHE": "/home/nea/.cache/go-build",
            "INSTALL_DIR": str(install),
        }
        # Direction 1: Python holds → lib.sh (live subshell) sees it busy.
        lock_acquire(install, "r-py", owner_pid=os.getpid())
        rc = _bash_lib(
            install,
            'test -d "$(lock_dir_path)" && test "$(cat "$(lock_dir_path)/run_id")" = "r-py"',
        )
        assert rc.returncode == 0, rc.stderr
        # lib.sh's ownership-guarded release refuses a foreign lock.
        rc = _bash_lib(install, "lock_release >/dev/null 2>&1; echo RC=$?")
        assert "RC=1" in rc.stdout
        assert lock_dir(install).exists()
        assert lock_release(install) is True

        # Direction 2: lib.sh holds (holder stays ALIVE via a hold file) →
        # Python's acquire is refused with the bash-held run_id.
        hold_done = install.parent / "hold-done"
        holder = sp.Popen(
            [
                "bash",
                "-c",
                f'. "{LIB_SH}"\n'
                'lock_acquire 0 || { echo BUSY; exit 1; }\n'
                'cat "$(lock_dir_path)/run_id"\n'
                f'while [ ! -f "{hold_done}" ]; do sleep 0.1; done\n'
                "lock_release\n",
            ],
            env=env,
            stdout=sp.PIPE,
            stderr=sp.PIPE,
            text=True,
        )
        try:
            run_id_line = holder.stdout.readline().strip()  # blocks until printed
            assert run_id_line.startswith("run-"), run_id_line
            acquired, busy = lock_acquire(install, "r-py-2", wait_s=0.0)
            assert acquired is False, "Python acquired a lib.sh-held lock"
            assert busy == run_id_line
        finally:
            hold_done.touch()
            holder.wait(timeout=15)
        assert holder.returncode == 0, holder.stderr.read()
        # The bash holder released → the lock dir is gone.
        assert not lock_dir(install).exists()


# ── fix #6 (2026-11-14 incident §5.5): stale-sibling reap at acquire ─────────


class TestStaleSiblingPrune:
    """The age-bounded prune of rollback.lock.d.stale.<pid> siblings riding
    lock_acquire (the Python twin of lib.sh _lock_prune_stale_siblings and
    the launcher's _js_lock_prune_stale_siblings). Boundary contract:
    at/under the bound SURVIVES, strictly over is reaped."""

    @staticmethod
    def _sibling(install: Path, name: str, mtime_epoch: int) -> Path:
        p = install / "releases" / name
        p.touch()
        os.utime(p, (mtime_epoch, mtime_epoch))
        return p

    def test_over_bound_sibling_reaped_at_acquire(
        self, install: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.INFO, logger="daemon.tools.upgrade_journal")
        now = int(time.time())
        self._sibling(install, "rollback.lock.d.stale.7001", now - (uj.ROLLBACK_LOCK_STALE_PRUNE_S_DEFAULT + 300))
        acquired, _ = lock_acquire(install, "r-1")
        assert acquired
        assert not (install / "releases" / "rollback.lock.d.stale.7001").exists(), (
            "over-bound sibling must be reaped at acquire (fix #6)"
        )
        assert any(
            "reaped stale-broken pipeline-lock sibling" in r.message and "7001" in r.message
            for r in caplog.records
        ), "the reap must be logged (what was reaped + age + bound)"

    def test_under_bound_and_fresh_siblings_survive(self, install: Path) -> None:
        now = int(time.time())
        self._sibling(install, "rollback.lock.d.stale.7002", now - (uj.ROLLBACK_LOCK_STALE_PRUNE_S_DEFAULT - 300))
        self._sibling(install, "rollback.lock.d.stale.7003", now - 60)
        acquired, _ = lock_acquire(install, "r-1")
        assert acquired
        assert (install / "releases" / "rollback.lock.d.stale.7002").exists(), (
            "at/under the bound SURVIVES (boundary contract)"
        )
        assert (install / "releases" / "rollback.lock.d.stale.7003").exists(), (
            "a freshly-broken sibling is crash-forensics — never reaped"
        )

    def test_non_pid_sibling_names_never_touched(self, install: Path) -> None:
        now = int(time.time())
        ancient = now - (uj.ROLLBACK_LOCK_STALE_PRUNE_S_DEFAULT + 300)
        self._sibling(install, "rollback.lock.d.stale.notapid", ancient)
        self._sibling(install, "rollback.lock.d.stale", ancient)
        acquired, _ = lock_acquire(install, "r-1")
        assert acquired
        assert (install / "releases" / "rollback.lock.d.stale.notapid").exists(), (
            "an unknown sibling shape may be operator evidence — NEVER touched"
        )
        assert (install / "releases" / "rollback.lock.d.stale").exists()

    def test_env_knob_override(self, install: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        now = int(time.time())
        self._sibling(install, "rollback.lock.d.stale.8001", now - 200)   # age 200 > bound 100
        self._sibling(install, "rollback.lock.d.stale.8002", now - 50)    # age 50 < bound 100
        monkeypatch.setenv("ROLLBACK_LOCK_STALE_PRUNE_S", "100")
        acquired, _ = lock_acquire(install, "r-1")
        assert acquired
        assert not (install / "releases" / "rollback.lock.d.stale.8001").exists()
        assert (install / "releases" / "rollback.lock.d.stale.8002").exists()

    def test_garbage_env_knob_falls_back_to_default(
        self, install: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # A garbage bound reading as 0 would reap FRESH siblings — the
        # inverse failure. The under-default sibling below distinguishes:
        # default bound applied → survives; garbage-as-0 → would be reaped.
        now = int(time.time())
        self._sibling(install, "rollback.lock.d.stale.9001", now - (uj.ROLLBACK_LOCK_STALE_PRUNE_S_DEFAULT - 300))
        monkeypatch.setenv("ROLLBACK_LOCK_STALE_PRUNE_S", "garbage")
        acquired, _ = lock_acquire(install, "r-1")
        assert acquired
        assert (install / "releases" / "rollback.lock.d.stale.9001").exists(), (
            "garbage env must fall back to the documented default bound"
        )

    def test_prune_helper_returns_count_and_never_raises(
        self, install: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        now = int(time.time())
        self._sibling(install, "rollback.lock.d.stale.7001", now - (uj.ROLLBACK_LOCK_STALE_PRUNE_S_DEFAULT + 300))
        self._sibling(install, "rollback.lock.d.stale.7003", now - 60)
        monkeypatch.setenv("ROLLBACK_LOCK_STALE_PRUNE_S", str(uj.ROLLBACK_LOCK_STALE_PRUNE_S_DEFAULT))
        assert uj._prune_stale_lock_siblings(install) == 1
        # No releases dir at all → a clean 0, never a raise.
        assert uj._prune_stale_lock_siblings(install.parent / "nonexistent") == 0


# ── PendingOp persistence ────────────────────────────────────────────────────


class TestPendingOp:
    def test_round_trip(self, install: Path) -> None:
        op = PendingOp(
            run_id="r-op-1",
            kind="restart",
            env="demo",
            reason="test round trip",
            owner_pid=1234,
        )
        uj.write_pending_op(install, op)
        # kind=restart also sets the phase2-plan D2 marker.
        assert journal_read(install)["pending_restart"] == "r-op-1"
        back = uj.read_pending_op(install)
        assert back is not None
        assert back.run_id == "r-op-1"
        assert back.kind == "restart"
        assert back.reason == "test round trip"
        uj.clear_pending_op(install)
        assert uj.read_pending_op(install) is None
        assert journal_read(install)["pending_restart"] is None

    def test_from_json_garbage_tolerant(self) -> None:
        assert PendingOp.from_json(None) is None
        assert PendingOp.from_json("nope") is None
        assert PendingOp.from_json({}) is None  # no run_id
        # Unknown fields are dropped, required fields honored.
        assert (
            PendingOp.from_json(
                {"run_id": "r", "kind": "restart", "env": "demo", "unknown_field": 1}
            )
            is not None
        )
        # Missing required positional fields → None (TypeError swallowed).
        assert PendingOp.from_json({"run_id": "r"}) is None


# ── Nonce store (D-FA3.3) ────────────────────────────────────────────────────


class TestNonceHelpers:
    def test_mint_format(self) -> None:
        for _ in range(20):
            assert NONCE_RE.match(mint_nonce()), mint_nonce()

    def test_mint_unguessable(self) -> None:
        seen = {mint_nonce() for _ in range(50)}
        assert len(seen) == 50

    def test_grouped_rendering(self) -> None:
        # §2.1 example shape CONFIRM-XXXX-XXXX: 4+4 split of the 8-char body.
        assert nonce_grouped("CONFIRM-ABCDEFGH") == "CONFIRM-ABCD-EFGH"
        # A non-canonical input passes through unchanged.
        assert nonce_grouped("not-a-nonce") == "not-a-nonce"

    def test_nonce_in_content_variants(self) -> None:
        nonce = "CONFIRM-ABCDEFGH"
        assert nonce_in_content(nonce, "please do it CONFIRM-ABCDEFGH thanks")
        assert nonce_in_content(nonce, "confirm-abcd-efgh")  # grouped, lowercase
        assert nonce_in_content(nonce, "CONFIRM ABCDEFGH")  # whitespace variant
        assert nonce_in_content(nonce, "xCONFIRM-ABCDEFGHx")  # embedded
        assert not nonce_in_content(nonce, "CONFIRM-ZZZZZZZZ")
        assert not nonce_in_content(nonce, "")
        assert not nonce_in_content(nonce, None)

    def test_nonce_in_content_hyphen_regrouped_echo(self) -> None:
        """Hardening (c) — cycle-1 secondary failure (verdict §1): the user
        echoed 'CONFIRM-AI3N-A5TS' for minted 'CONFIRM-AI3NA5TS'. The check
        is normalized on BOTH sides (nonce_normalize strips dashes/
        whitespace), so a regrouped/dash-dropped echo passes and a wrong
        nonce still fails. Regression pin: this must NEVER regress to an
        exact-match comparison."""
        minted = "CONFIRM-AI3NA5TS"
        assert nonce_in_content(minted, "CONFIRM-AI3N-A5TS")  # regrouped
        assert nonce_in_content(minted, "confirmai3na5ts")  # dashes dropped
        assert nonce_in_content(minted, "ok: CONFIRM-AI3N-A5TS please")
        assert not nonce_in_content(minted, "CONFIRM-AI3N-A5TX")  # wrong body


class TestNonceStore:
    def _store(self, install: Path, run_id: str = "r-nonce-1") -> PendingAction:
        action = PendingAction(
            run_id=run_id,
            nonce="CONFIRM-ABCDEFGH",
            kind="upgrade",
            env="live",
            target="1.2.3",
        )
        uj.store_pending_action(install, action)
        return action

    def test_mint_persists_and_finds(self, install: Path) -> None:
        self._store(install)  # side effect: persists the pending action
        actions = journal_read(install)["pending_actions"]
        assert "r-nonce-1" in actions
        found = uj.find_pending_action_by_nonce(install, "CONFIRM-ABCDEFGH")
        assert found is not None and found.run_id == "r-nonce-1"
        # Normalized echo still matches (dashes/case/whitespace insensitive).
        found_norm = uj.find_pending_action_by_nonce(install, "confirm abcdefgh")
        assert found_norm is not None and found_norm.run_id == "r-nonce-1"

    def test_find_prefers_unconsumed(self, install: Path) -> None:
        """Two records sharing a nonce (the consumed original + a re-minted
        fresh one): find returns the UNCONSUMED one."""
        self._store(install)
        second = PendingAction(
            run_id="r-nonce-2",
            nonce="CONFIRM-ABCDEFGH",
            kind="upgrade",
            env="live",
            target="1.2.4",
        )
        uj.store_pending_action(install, second)
        # consume the FIRST via direct journal mutation
        data = journal_read(install)
        data["pending_actions"]["r-nonce-1"]["consumed_at"] = uj.now_iso()
        journal_write(install, data)
        found = uj.find_pending_action_by_nonce(install, "CONFIRM-ABCDEFGH")
        assert found is not None and found.run_id == "r-nonce-2"

    def test_consume_single_use_and_audit(self, install: Path) -> None:
        action = self._store(install)
        uj.consume_pending_action(install, action, "msg-7")
        data = journal_read(install)
        rec = data["pending_actions"]["r-nonce-1"]
        assert rec["consumed_at"] is not None
        assert rec["consumed_by_message_id"] == "msg-7"
        # Audit event survives the MessageQueue wipe (R-SR10 analogue).
        events = [e["event"] for e in data["history"]]
        assert "nonce_consumed" in events
        # Replay detection: find returns the consumed record (caller refuses
        # nonce-already-used) — the entry is kept for exactly this purpose.
        replay = uj.find_pending_action_by_nonce(install, action.nonce)
        assert replay is not None and replay.consumed_at is not None

    def test_gc_drops_consumed_and_expired_keeps_rest(self, install: Path) -> None:
        self._store(install)  # unconsumed, unexpired → KEPT
        # consumed record under another run_id → DROPPED on next store
        consumed = PendingAction(
            run_id="r-nonce-c",
            nonce="CONFIRM-CCCCCCCC",
            kind="upgrade",
            env="live",
            target="1.2.3",
        )
        uj.store_pending_action(install, consumed)
        data = journal_read(install)
        data["pending_actions"]["r-nonce-c"]["consumed_at"] = uj.now_iso()
        journal_write(install, data)
        # expired record → DROPPED
        expired = PendingAction(
            run_id="r-nonce-e",
            nonce="CONFIRM-EEEEEEEE",
            kind="upgrade",
            env="live",
            target="1.2.3",
        )
        uj.store_pending_action(install, expired)
        data = journal_read(install)
        data["pending_actions"]["r-nonce-e"]["ttl_expires_at"] = (
            "2020-01-01T00:00:00Z"
        )
        journal_write(install, data)
        # unparseable-TTL record → KEPT (GC only deletes what it can prove dead)
        weird = PendingAction(
            run_id="r-nonce-w",
            nonce="CONFIRM-WWWWWWWW",
            kind="upgrade",
            env="live",
            target="1.2.3",
        )
        uj.store_pending_action(install, weird)  # triggers opportunistic GC
        data = journal_read(install)
        data["pending_actions"]["r-nonce-w"]["ttl_expires_at"] = "not-a-timestamp"
        journal_write(install, data)
        # One more store to run GC again over the unparseable entry.
        keep = PendingAction(
            run_id="r-nonce-k",
            nonce="CONFIRM-KKKKKKKK",
            kind="upgrade",
            env="live",
            target="1.2.3",
        )
        uj.store_pending_action(install, keep)
        final = journal_read(install)["pending_actions"]
        assert "r-nonce-1" in final  # unconsumed + unexpired
        assert "r-nonce-w" in final  # unparseable TTL kept (fail-safe)
        assert "r-nonce-k" in final
        assert "r-nonce-c" not in final  # consumed → dropped
        assert "r-nonce-e" not in final  # expired → dropped

    def test_ttl_default(self) -> None:
        action = PendingAction(
            run_id="r", nonce="CONFIRM-ABCDEFGH", kind="upgrade", env="live", target=None
        )
        ttl = uj.parse_iso_utc(action.ttl_expires_at) - uj.parse_iso_utc(action.issued_at)
        assert abs(ttl.total_seconds() - NONCE_TTL_S) < 5

    # ── nonce-TTL vs user-origin-window SPLIT (2026-12-20) ───────────────
    # Two SEPARATE controls now share a file but not a width:
    #   NONCE_TTL_S          = §4.3 promote nonce TTL (8h, Emperor
    #                          directive 2026-12-20 amending ADR-036)
    #   USER_ORIGIN_WINDOW_S = user-origin provenance window (60min, the
    #                          DF-4 hazard boundary — UNCHANGED)
    # The predicates below are PURE (value in → verdict out) so the pins
    # can be COUNTER-MUTATED: each pin is evaluated against the real value
    # AND against a reverted/widened mutant, proving the pin reds on the
    # mutation it guards and stays green on the OTHER control's mutation.
    @staticmethod
    def _nonce_pin(value: int) -> bool:
        """The NONCE pin as a pure predicate (8h, Emperor directive)."""
        return value == 8 * 60 * 60

    @staticmethod
    def _window_pin(value: int) -> bool:
        """The WINDOW pin as a pure predicate (60min, DF-4 boundary)."""
        return value == 60 * 60

    def test_nonce_ttl_is_eight_hours(self) -> None:
        """NONCE_TTL_S = 8h per the Emperor directive 2026-12-20 (a dated
        amendment to ADR-036, which had set 60min)."""
        assert self._nonce_pin(NONCE_TTL_S), (
            "NONCE_TTL_S must be 8 * 60 * 60 (8h) per the Emperor directive "
            f"2026-12-20 (dated amendment to ADR-036); got {NONCE_TTL_S!r}"
        )

    def test_user_origin_window_is_60min(self) -> None:
        """USER_ORIGIN_WINDOW_S stays 60min: the DF-4 hazard boundary is a
        SEPARATE control from the promote nonce TTL and was not widened."""
        assert self._window_pin(USER_ORIGIN_WINDOW_S), (
            "USER_ORIGIN_WINDOW_S must remain 60 * 60 (60min, DF-4 hazard "
            f"boundary) — it is a separate control from NONCE_TTL_S; got "
            f"{USER_ORIGIN_WINDOW_S!r}"
        )

    def test_counter_mutation_nonce_reverted_reds_nonce_only(self) -> None:
        """Counter-mutation: reverting the nonce to 60min REDS the NONCE pin
        while the WINDOW pin stays GREEN (the pins are independent)."""
        mutant = 60 * 60  # the pre-directive ADR-036 width
        assert not self._nonce_pin(mutant), (
            "NONCE pin failed to redden on the 60min revert mutant"
        )
        assert self._window_pin(mutant), (
            "WINDOW pin reddened on a NONCE-only mutation — the two pins "
            "are not independent"
        )

    def test_counter_mutation_window_widened_reds_window_only(self) -> None:
        """Counter-mutation: widening the window to 8h REDS the WINDOW pin
        while the NONCE pin stays GREEN (the pins are independent)."""
        mutant = 8 * 60 * 60  # the nonce width must NOT leak into the window
        assert not self._window_pin(mutant), (
            "WINDOW pin failed to redden on the 8h widening mutant"
        )
        assert self._nonce_pin(mutant), (
            "NONCE pin reddened on a WINDOW-only mutation — the two pins "
            "are not independent"
        )

    def test_manager_fallback_nonce_literal_matches_canonical(self) -> None:
        """FIX-BACK review hygiene N1 (re-pointed 2026-12-20): the stamp
        method in ``daemon/manager.py`` carries a defensive pragma fallback
        that fires ONLY when the canonical ``daemon.tools.upgrade_journal``
        import fails. The fallback exists precisely for that failure mode,
        so aliasing it at the site is IMPOSSIBLE-by-construction (a
        module-level re-export from upgrade_journal would defeat the
        pragma's purpose — the pragma must be a self-contained literal).

        The pin is now SPLIT-AWARE: the stamp method must consume the
        WINDOW constant (not the nonce TTL) from the canonical module, and
        its pragma literal must mirror the WINDOW width (60min)."""
        import inspect
        from daemon.manager import InstanceManager
        src = inspect.getsource(InstanceManager.stamp_user_origin_window)
        assert "USER_ORIGIN_WINDOW_S = 60 * 60" in src, (
            "daemon/manager.py fallback USER_ORIGIN_WINDOW_S literal drifted "
            "from the 60min DF-4 hazard boundary; update it in lockstep with "
            "daemon/tools/upgrade_journal.py:170"
        )
        assert (
            "from daemon.tools.upgrade_journal import USER_ORIGIN_WINDOW_S" in src
        ), (
            "daemon/manager.py must import USER_ORIGIN_WINDOW_S from "
            "daemon.tools.upgrade_journal (the WINDOW control's SSOT)"
        )
        assert "NONCE_TTL_S" not in src, (
            "daemon/manager.py stamp_user_origin_window still references "
            "NONCE_TTL_S — the user-origin window is a SEPARATE control from "
            "the promote nonce TTL and must not inherit its width"
        )


# ── reconcile_pending_op (lazy closure) ──────────────────────────────────────


class TestReconcilePendingOp:
    def _arm_promote(self, install: Path, *, expires_offset_s: int = 600) -> str:
        op = PendingOp(
            run_id="r-rec-1",
            kind="promote",
            env="demo",
            target="1.2.3",
            owner_pid=os.getpid(),
            expires_at=uj.iso_plus(uj.now_iso(), expires_offset_s),
        )
        uj.write_pending_op(install, op)
        return op.run_id

    def test_closed_on_terminal_event_after_armed(self, install: Path) -> None:
        self._arm_promote(install)
        uj.journal_history_append(install, "commit", "promote r-rec-1 committed")
        note = uj.reconcile_pending_op(install)
        assert note is not None and "r-rec-1" in note
        assert uj.read_pending_op(install) is None
        events = [e["event"] for e in journal_read(install)["history"]]
        assert "sweep" in events  # closure journaled

    def test_not_closed_while_in_flight_open(self, install: Path) -> None:
        self._arm_promote(install)
        journal_update_field(
            install,
            "in_flight",
            {"kind": "promote", "target": "1.2.3", "started_at": uj.now_iso(),
             "flipped": False, "owner_pid": os.getpid()},
        )
        assert uj.reconcile_pending_op(install) is None
        assert uj.read_pending_op(install) is not None

    def test_terminal_event_before_armed_does_not_close(self, install: Path) -> None:
        """A terminal event from an EARLIER run (≥1s before arming, the
        journal's timestamp resolution) must not close a fresh op.

        NOTE (flagged, unpatched): at second resolution an event in the
        SAME second as arming counts as >= armed_at and DOES close — an
        accepted granularity edge (lib.sh uses the same 1s _now_iso), not
        a safety violation (fail direction = op cleared, re-armable)."""
        uj.journal_history_append(install, "commit", "an OLD run committed")
        # Force a strictly-earlier timestamp (the append happened "now";
        # rewind it one hour so armed_at is unambiguously later).
        data = journal_read(install)
        data["history"][-1]["ts"] = uj.iso_plus(uj.now_iso(), -3600)
        journal_write(install, data)
        self._arm_promote(install)  # armed AFTER the terminal event
        assert uj.reconcile_pending_op(install) is None
        assert uj.read_pending_op(install) is not None

    def test_expired_past_grace_cleared_as_died_pre_open(self, install: Path) -> None:
        self._arm_promote(install, expires_offset_s=-2 * uj.RECONCILE_GRACE_S)
        note = uj.reconcile_pending_op(install)
        assert note is not None and "expired" in note
        assert uj.read_pending_op(install) is None

    def test_restart_kind_never_touched(self, install: Path) -> None:
        op = PendingOp(
            run_id="r-rec-r",
            kind="restart",
            env="demo",
            owner_pid=os.getpid(),
            expires_at=uj.iso_plus(uj.now_iso(), -7200),
        )
        uj.write_pending_op(install, op)
        uj.journal_history_append(install, "commit", "whatever")  # terminal exists
        assert uj.reconcile_pending_op(install) is None
        assert uj.read_pending_op(install) is not None  # boot sweep owns it (D-FA4.3)

    def test_torn_journal_noop(self, install: Path) -> None:
        uj.journal_path(install).write_text('{"torn":', encoding="utf-8")
        assert uj.reconcile_pending_op(install) is None

    def test_read_first_no_pending_byte_identical(self, install: Path) -> None:
        """READ-FIRST discipline: with nothing pending, a reconcile pass
        leaves the journal byte-identical (dry-run preflights rely on this)."""
        before = uj.journal_path(install).read_bytes()
        assert uj.reconcile_pending_op(install) is None
        assert uj.journal_path(install).read_bytes() == before


# ── reconcile_pending_op — cause ① (upgrade-resilience 2026-10-07) ───────────
#
# Cause ①: a clean pre-mutation exit-78 was mislabelled
# "executor died pre-open". The live evidence was a tool ``refusal``
# (``upgrade_tools._refusal`` → ``_journal_refusal_event`` at
# ``upgrade_tools.py:1268``) followed by a reaper ``executor_exit``
# with exit_code=78 (``upgrade_journal_sweep.py:1776``). Both are
# observability-only, no flip, no in_flight; the pipeline is over.
# The reconcile fell through the no-terminal-event branch because
# ``refusal`` and ``executor_exit`` were not in ``_TERMINAL_EVENTS``.
#
# Fix: both events added to ``_TERMINAL_EVENTS`` (the 6 → 8
# cardinality change). The terminal-evidence branch at
# ``upgrade_journal.py:1591-1618`` now fires for the clean
# pre-mutation exit; the no-evidence branch at :1619-1651 keeps the
# genuine-orphan semantics.
#
# These tests pin BOTH directions:
# (a) cause ①: refusal + executor_exit pair classifies TERMINAL,
#     NOT "expired, executor died pre-open" — and does so WITHOUT
#     waiting the full RECONCILE_GRACE_S;
# (b) regression: a genuine orphan (no terminal evidence at all)
#     still falls through to the no-evidence branch and clears as
#     expired (covered by the existing
#     ``test_expired_past_grace_cleared_as_died_pre_open`` above —
#     the assertion is still "expired" in note; the cause ① fix did
#     not change the no-evidence branch's outcome, only its wording).


class TestReconcilePendingOpCause1:
    """Cause ① pin: a tool refusal + reaper executor_exit pair must
    close the pending_op via the terminal-evidence branch — the
    pipeline is over, no expiry wait, no "died pre-open" mislabel.

    The pair in the live journal (2026-10-07 06:45:43Z → 06:46:34Z)
    was exit_code=78 with refusal=target-quarantined. The sweep at
    07:04:05Z and 07:25:19Z mislabelled both runs. After the fix,
    the FIRST sweep (T+~18 min, well within RECONCILE_GRACE_S) must
    close the op as terminal, NOT wait for expiry.
    """

    def _arm_promote_future(self, install: Path) -> str:
        """Arm a promote op whose expires_at is in the future (well
        past the default 600s); the cause ① case had the sweep fire
        at T+~18 min and the fix must NOT wait RECONCILE_GRACE_S=600s.
        """
        op = PendingOp(
            run_id="r-cause1-1",
            kind="promote",
            env="demo",
            target="1.2.3",
            owner_pid=os.getpid(),
            # Far in the future — the no-evidence branch would NOT
            # fire (we are not past expires_at + grace). If the
            # terminal branch is broken, this test hangs/fails.
            expires_at=uj.iso_plus(uj.now_iso(), 24 * 3600),
        )
        uj.write_pending_op(install, op)
        return op.run_id

    def test_refusal_plus_executor_exit_closes_as_terminal(
        self, install: Path
    ) -> None:
        """The live 2026-10-07 06:45:43Z + 06:46:34Z shape: a tool
        refusal followed by a reaper executor_exit(exit_code=78)
        pre-mutation. Reconcile classifies TERMINAL (NOT expired).

        This is the cause ① acceptance pin — without the fix the
        sweep would have fallen through to the no-evidence branch
        and waited RECONCILE_GRACE_S before the mislabel appeared.
        """
        self._arm_promote_future(install)
        # Live journal shape (truncated to the relevant fields):
        #   2026-10-07T06:45:43Z  refusal  target-quarantined
        #   2026-10-07T06:46:34Z  executor_exit  exit_code=78
        uj.journal_history_append(
            install,
            "refusal",
            "system_upgrade REFUSED — reason=target-quarantined: ...",
        )
        uj.journal_history_append(
            install,
            "executor_exit",
            "run_id=r-cause1-1 pid=12345 exit_code=78 argv=[...] upgrade.log tail:\n...",
        )

        note = uj.reconcile_pending_op(install)
        # Cause ① acceptance: terminal classification, NOT expired.
        assert note is not None
        assert "expired" not in note, (
            f"cause ① regression: refusal+executor_exit must NOT classify "
            f"as expired; got note={note!r}"
        )
        assert "terminal" in note, (
            f"cause ① regression: note must surface terminal classification; "
            f"got note={note!r}"
        )
        # The terminal-evidence branch closes the op and journals a
        # ``sweep`` closure event referencing the matching event name.
        assert uj.read_pending_op(install) is None
        events = [e["event"] for e in journal_read(install)["history"]]
        assert "sweep" in events  # closure journaled
        # The most recent sweep closure references the terminal event
        # that closed it (executor_exit is the latest terminal in
        # this scenario).
        sweep_entries = [
            e for e in journal_read(install)["history"] if e["event"] == "sweep"
        ]
        assert any(
            "executor_exit" in (e.get("detail") or "") for e in sweep_entries
        ), f"cause ① closure sweep must reference the terminal event; got {sweep_entries!r}"

    def test_refusal_alone_closes_as_terminal(self, install: Path) -> None:
        """Edge: refusal WITHOUT executor_exit. The tool arm failed
        before the executor was spawned (e.g. a precondition refusal
        in the tool lane). Still terminal — the pipeline is over.
        """
        self._arm_promote_future(install)
        uj.journal_history_append(
            install,
            "refusal",
            "system_upgrade REFUSED — reason=cooldown-active: ...",
        )

        note = uj.reconcile_pending_op(install)
        assert note is not None
        assert "expired" not in note
        assert "terminal" in note
        assert uj.read_pending_op(install) is None

    def test_executor_exit_alone_closes_as_terminal(self, install: Path) -> None:
        """Edge: executor_exit WITHOUT a paired refusal (e.g. the
        tool arm succeeded but the executor's preflight produced
        exit-78 before any refusal was journaled). Still terminal
        — the reaper observed the child exit, the pipeline is over.
        """
        self._arm_promote_future(install)
        uj.journal_history_append(
            install,
            "executor_exit",
            "run_id=r-cause1-1 pid=12345 exit_code=78 argv=[...] upgrade.log tail:\n...",
        )

        note = uj.reconcile_pending_op(install)
        assert note is not None
        assert "expired" not in note
        assert "terminal" in note
        assert uj.read_pending_op(install) is None

    def test_refusal_before_armed_does_not_close(
        self, install: Path
    ) -> None:
        """Regression: a refusal from a previous run (pre-armed) must
        NOT close a fresh op. Mirrors ``_terminal_event_after``'s
        TS-scope (``entry.ts >= armed_at``). Without the TS check,
        the cause ① fix would over-close unrelated fresh ops that
        happen to share a journal.
        """
        # Journal a refusal from "an hour ago" — clearly pre-armed.
        uj.journal_history_append(
            install, "refusal", "an OLD refusal"
        )
        data = journal_read(install)
        data["history"][-1]["ts"] = uj.iso_plus(uj.now_iso(), -3600)
        journal_write(install, data)

        self._arm_promote_future(install)  # armed AFTER the refusal
        # No in_flight, no post-armed terminal — must fall through
        # to the no-evidence branch BUT the future expires_at means
        # the no-evidence branch is also a no-op.
        note = uj.reconcile_pending_op(install)
        assert note is None
        assert uj.read_pending_op(install) is not None

    def test_regression_genuine_orphan_still_clears_as_expired(
        self, install: Path
    ) -> None:
        """Regression: a genuine orphan — no refusal, no executor_exit,
        no commit/rollback/etc — must still clear via the no-evidence
        branch (cause ① fix only changed WHICH events count as
        terminal; it did NOT change the no-evidence semantics).

        The existing ``test_expired_past_grace_cleared_as_died_pre_open``
        pins the assertion. This test re-pins it under the new wording
        ("no executor evidence") to make the cause ① fix's
        scope-of-change explicit in the test file.
        """
        # Arm a promote op already past expiry (2*RECONCILE_GRACE_S).
        # No refusal, no executor_exit, no terminal event of any kind.
        op = PendingOp(
            run_id="r-cause1-orphan",
            kind="promote",
            env="demo",
            target="1.2.3",
            owner_pid=os.getpid(),
            expires_at=uj.iso_plus(uj.now_iso(), -2 * uj.RECONCILE_GRACE_S),
        )
        uj.write_pending_op(install, op)
        note = uj.reconcile_pending_op(install)
        # The genuine-orphan branch is the no-evidence branch.
        # Wording changed in the cause ① fix from
        # "executor died pre-open" to "no executor evidence" — but
        # the assertion target ("expired" + the closure happening) is
        # preserved.
        assert note is not None
        assert "expired" in note
        assert uj.read_pending_op(install) is None
        events = [e["event"] for e in journal_read(install)["history"]]
        assert "sweep" in events
        # The closure sweep detail names the genuine-orphan shape
        # (cause ① fix reworded the mislabel).
        sweep_entries = [
            e for e in journal_read(install)["history"] if e["event"] == "sweep"
        ]
        assert any(
            "no executor evidence" in (e.get("detail") or "")
            or "genuine orphan" in (e.get("detail") or "")
            for e in sweep_entries
        ), f"genuine-orphan closure sweep must carry the cause ① reword; got {sweep_entries!r}"


# ── reconcile_pending_op — boot_sweep_commit_and_continue (upgrade-resilience
#    2026-10-07, dev2 d9d07bf0c) ───────────────────────────────────────────────
#
# dev2's d9d07bf0c added the boot-sweep commit-and-continue path at
# ``launcher.sh:925-1042``: a verified-flip txn is committed and the
# boot sweep continues, journaling ``boot_sweep_commit_and_continue``.
# Without this kind in ``uj._TERMINAL_EVENTS``, a pending_op surviving
# such a boot wedged the next tool-armed promote with
# ``pipeline-busy`` until ``expires_at + RECONCILE_GRACE_S`` — a
# real (not theoretical) gap.
#
# Fix: ``boot_sweep_commit_and_continue`` added to
# ``uj._TERMINAL_EVENTS`` (8→9). The terminal-evidence branch at
# ``upgrade_journal.py:1609-1625`` now closes the op immediately on
# this event — pipeline NOT busy, NO expired-grace wait.
#
# These tests mirror ``TestReconcilePendingOpCause1``'s style — arm
# an op whose expires_at is in the future (well past grace), journal
# the terminal event, assert classification+closure; no wait.


class TestReconcilePendingOpBootSweep:
    """Cause ② pin — dev2's d9d07bf0c boot-sweep commit-and-continue
    must close the op via the terminal-evidence branch, NOT the
    expired-grace wait.

    Live evidence: a fresh armed promote observed a stale pending_op
    from the previous arm with a journal carrying only
    ``boot_sweep_commit_and_continue`` (no ``commit``, no
    ``refusal``, no ``executor_exit``). The reconcile's terminal
    filter missed the kind; the op wedged until
    ``expires_at + RECONCILE_GRACE_S`` with ``pipeline-busy``.

    The new kind is structurally ``commit``-equivalent: verified-flip
    txn closed, no live evidence, pipeline over. Membership in
    ``uj._TERMINAL_EVENTS`` is the precise remedy.
    """

    def _arm_promote_future(self, install: Path, *, run_id: str = "r-bsweep-1") -> str:
        """Arm a promote op whose expires_at is in the future — the
        no-evidence branch would NOT fire (we are not past
        expires_at + grace). If the terminal branch is broken, this
        test would hang the full grace window before the no-evidence
        branch finally classifies as expired.
        """
        op = PendingOp(
            run_id=run_id,
            kind="promote",
            env="demo",
            target="1.2.3",
            owner_pid=os.getpid(),
            expires_at=uj.iso_plus(uj.now_iso(), 24 * 3600),
        )
        uj.write_pending_op(install, op)
        return op.run_id

    def test_boot_sweep_commit_and_continue_closes_as_terminal(
        self, install: Path
    ) -> None:
        """The 2026-10-07 dev2 d9d07bf0c shape: a verified-flip txn
        closed-and-continued by the boot sweep (``launcher.sh:925-1042``)
        with the journal carrying ``boot_sweep_commit_and_continue``
        after armed_at. Reconcile classifies TERMINAL (NOT expired,
        NOT pipeline-busy) — pipeline not wedged, no wait.

        Without the fix, the reconcile's terminal filter missed the
        kind (was only 8-member), the op survived until
        ``expires_at + RECONCILE_GRACE_S``, and the next tool-armed
        promote saw ``pipeline-busy`` for that whole interval.
        """
        self._arm_promote_future(install)
        # Live journal shape (d9d07bf0c, dev2 boot sweep):
        #   <ts>  boot_sweep_commit_and_continue  verified-flip commit
        #         at launcher.sh:925-1042; txn closed and boot continued.
        uj.journal_history_append(
            install,
            "boot_sweep_commit_and_continue",
            "verified-flip txn closed at launcher.sh:925-1042; "
            "boot sweep continued (dev2 d9d07bf0c)",
        )

        note = uj.reconcile_pending_op(install)
        # Cause ② acceptance: terminal classification, NOT expired.
        assert note is not None
        assert "expired" not in note, (
            f"cause ② regression: boot_sweep_commit_and_continue must NOT "
            f"classify as expired; got note={note!r}"
        )
        assert "terminal" in note, (
            f"cause ② regression: note must surface terminal classification; "
            f"got note={note!r}"
        )
        # The terminal-evidence branch closes the op and journals a
        # ``sweep`` closure event referencing the matching event name.
        assert uj.read_pending_op(install) is None
        events = [e["event"] for e in journal_read(install)["history"]]
        assert "sweep" in events  # closure journaled
        # The most recent sweep closure references the terminal event
        # that closed it (boot_sweep_commit_and_continue is the only
        # terminal in this scenario).
        sweep_entries = [
            e for e in journal_read(install)["history"] if e["event"] == "sweep"
        ]
        assert any(
            "boot_sweep_commit_and_continue" in (e.get("detail") or "")
            for e in sweep_entries
        ), (
            f"cause ② closure sweep must reference boot_sweep_commit_and_continue; "
            f"got {sweep_entries!r}"
        )

    def test_boot_sweep_event_before_armed_does_not_close(
        self, install: Path
    ) -> None:
        """Regression: a ``boot_sweep_commit_and_continue`` from a
        previous boot (pre-armed) must NOT close a fresh op. Mirrors
        ``_terminal_event_after``'s TS-scope (``entry.ts >= armed_at``).
        Without the TS check, the cause ② fix would over-close
        unrelated fresh ops that happen to share a journal.
        """
        # Journal a boot_sweep_commit_and_continue from "an hour ago" —
        # clearly pre-armed.
        uj.journal_history_append(
            install,
            "boot_sweep_commit_and_continue",
            "an OLD boot sweep commit (previous boot cycle)",
        )
        data = journal_read(install)
        data["history"][-1]["ts"] = uj.iso_plus(uj.now_iso(), -3600)
        journal_write(install, data)

        self._arm_promote_future(install)  # armed AFTER the boot event
        # No in_flight, no post-armed terminal — must fall through
        # to the no-evidence branch BUT the future expires_at means
        # the no-evidence branch is also a no-op.
        note = uj.reconcile_pending_op(install)
        assert note is None
        assert uj.read_pending_op(install) is not None

    def test_boot_sweep_closes_pipeline_busy_pending_op(
        self, install: Path
    ) -> None:
        """End-to-end shape of the live gap: a fresh op is armed while
        a STALE op from a prior arm is still pending. The boot sweep
        journals ``boot_sweep_commit_and_continue`` for the stale op.
        The reconcile closes the stale op immediately (no wait) so the
        pipeline is NOT busy.

        This pins the exact failure mode the fix addresses — without
        the kind in ``_TERMINAL_EVENTS``, this stale op would wedge
        the next tool-armed promote for the full grace window.
        """
        # Stale op from a previous arm (expires_at far in the future
        # so the no-evidence branch never fires; the boot sweep
        # committed-and-continued in the interim).
        stale = PendingOp(
            run_id="r-bsweep-stale",
            kind="promote",
            env="demo",
            target="0.9.0",
            owner_pid=99999,  # dead pid — reaper sweep wouldn't catch it
            expires_at=uj.iso_plus(uj.now_iso(), 24 * 3600),
        )
        uj.write_pending_op(install, stale)
        # Boot sweep fires during the same boot cycle (the live gap
        # shape — the prior flip txn was verified, the sweep commits
        # it and continues with the new env).
        uj.journal_history_append(
            install,
            "boot_sweep_commit_and_continue",
            "verified-flip txn closed; env is current; boot continues",
        )

        # The first reconcile pass clears the stale op (cause ② fix):
        note = uj.reconcile_pending_op(install)
        assert note is not None and "terminal" in note
        assert "expired" not in note
        assert uj.read_pending_op(install) is None

        # Now a fresh arm can take the pipeline without waiting for
        # the stale op's expires_at + RECONCILE_GRACE_S — that is the
        # exact gap the fix closes.
        fresh = PendingOp(
            run_id="r-bsweep-fresh",
            kind="promote",
            env="demo",
            target="1.0.0",
            owner_pid=os.getpid(),
            expires_at=uj.iso_plus(uj.now_iso(), 600),
        )
        uj.write_pending_op(install, fresh)
        assert uj.read_pending_op(install) is not None
        # The fresh arm is NOT silently reaped by the prior closure —
        # it persists, ready for the executor to take it.
        assert uj.read_pending_op(install).run_id == "r-bsweep-fresh"


# ── lib.sh interop — both directions ─────────────────────────────────────────


class TestLibShInterop:
    def test_python_written_journal_libsh_can_update(self, install: Path) -> None:
        """Direction 1: a journal written ENTIRELY by Python is spliced by
        lib.sh journal_update and remains Python-readable."""
        journal_update_field(install, "current", "1.2.2")
        uj.journal_history_append(install, "commit", "py-side write")
        rc = _bash_lib(install, 'journal_update cooldown_until \'"2026-09-01T00:00:00Z"\'')
        assert rc.returncode == 0, rc.stderr
        data = journal_read(install)
        assert data["current"] == "1.2.2"
        assert data["cooldown_until"] == "2026-09-01T00:00:00Z"
        assert data["history"][0]["event"] == "commit"

    def test_libsh_written_journal_python_can_read_and_write(
        self, install: Path
    ) -> None:
        """Direction 2: a journal written ENTIRELY by lib.sh round-trips
        through Python read + field update, and lib.sh reads the result."""
        rc = _bash_lib(
            install,
            "journal_init && journal_set_current 3.0.0 "
            "&& journal_history_append commit 'lib-side write'",
        )
        assert rc.returncode == 0, rc.stderr
        data = journal_read(install)
        assert data["current"] == "3.0.0"
        assert data["history"][0]["event"] == "commit"
        journal_update_field(install, "previous", "2.9.9")
        # lib.sh still reads the Python-updated journal cleanly.
        rc = _bash_lib(install, "journal_read > /dev/null")
        assert rc.returncode == 0, rc.stderr
        data2 = json.loads(_bash_lib(install, "journal_read").stdout)
        assert data2["previous"] == "2.9.9"

    def test_libsh_journal_read_rejects_python_style_torn(self, install: Path) -> None:
        """The torn-detection contract is shared: a truncated journal is
        refused by lib.sh exactly as it raises JournalTorn in Python."""
        uj.journal_path(install).write_text('{"current":"1.2', encoding="utf-8")
        rc = _bash_lib(install, "journal_read >/dev/null")
        assert rc.returncode != 0


# ── Executor spawn (D-FA1.3 / D4 / T5) ───────────────────────────────────────


class TestExecutorSpawn:
    def test_env_allowlist_pure_function(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("PATH", "/usr/bin:/bin")
        monkeypatch.setenv("HOME", "/tmp/fake-home")
        monkeypatch.setenv("GOMODCACHE", "/home/nea/go/pkg/mod")
        monkeypatch.setenv("GOCACHE", "/home/nea/.cache/go-build")
        monkeypatch.setenv("INSTALL_DIR", "/tmp/fake-install")
        monkeypatch.setenv("PORT", "8399")
        monkeypatch.setenv("POSTGRES_DB", "ensemble_sandbox")
        monkeypatch.setenv("TMPDIR", "/tmp")
        monkeypatch.setenv("PGHOST", "127.0.0.1")
        monkeypatch.setenv("PGPORT", "5432")
        # Poison: none of these may EVER reach the executor (R-SR09).
        monkeypatch.setenv("ENSEMBLE_UPGRADE_LIVE", "1")
        monkeypatch.setenv("OPENAI_API_KEY", "sk-secret")
        monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-secret")
        monkeypatch.setenv("DATABASE_URL", "postgres://secret")
        monkeypatch.setenv("ENSEMBLE_SELF_ENV", "live")

        env = uj.executor_env({"RUN_ID": "r-1"})
        assert env["PATH"] == "/usr/bin:/bin"
        assert env["HOME"] == "/tmp/fake-home"
        assert env["INSTALL_DIR"] == "/tmp/fake-install"
        assert env["PORT"] == "8399"
        assert env["POSTGRES_DB"] == "ensemble_sandbox"
        assert env["TMPDIR"] == "/tmp"
        assert env["PGHOST"] == "127.0.0.1"
        assert env["PGPORT"] == "5432"
        assert env["RUN_ID"] == "r-1"  # explicit extras pass through
        for forbidden in (
            "ENSEMBLE_UPGRADE_LIVE",
            "OPENAI_API_KEY",
            "ANTHROPIC_API_KEY",
            "DATABASE_URL",
            "ENSEMBLE_SELF_ENV",
        ):
            assert forbidden not in env, f"{forbidden} leaked into executor env"
        # Structurally: every key is allowlisted, PG-prefixed, or an extra.
        extras = {"RUN_ID"}
        for key in env:
            assert (
                key in EXECUTOR_ENV_ALLOWLIST
                or any(key.startswith(p) for p in EXECUTOR_ENV_PREFIXES)
                or key in extras
            ), f"unexpected key in executor env: {key}"

    def test_real_spawn_env_and_process_group_independence(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Spawn a REAL harmless fixture script via spawn_executor and verify
        (a) the child env contains the allowlist ONLY (poison vars absent),
        (b) process-group behavior — LEGACY branch (start_new_session=True):
            the child leads its own group, distinct from THIS test
            process's group.
        (c) stdio lands in <install>/data/upgrade.log.

        Option D note: this test pins the LEGACY branch end-to-end (the
        byte-identical setsid path — non-Linux/no-systemd portability, doc
        §5.1.5). The detector seam is FORCED to 'legacy' so the test is
        deterministic and never mints a real transient unit in CI; the
        service branch's spawn semantics are pinned hermetically in
        test_upgrade_executor_systemd_service.py, and a REAL transient-unit
        end-to-end smoke exists as the env-gated
        test_real_service_branch_end_to_end (opt-in)."""
        install = tmp_path / "install"
        (install / "releases").mkdir(parents=True)
        dump_path = tmp_path / "child-env.txt"
        script = tmp_path / "dump.sh"
        script.write_text(
            "#!/bin/bash\n"
            "printf 'PGID=%s\\n' \"$(ps -o pgid= -p $$ | tr -d ' ')\"\n"
            f"env | sort > {dump_path}\n"
            "echo executor-line-1\n",
            encoding="utf-8",
        )
        script.chmod(0o755)

        for key, val in (
            ("INSTALL_DIR", str(install)),
            ("PORT", str(SANDBOX_PORT)),
            ("POSTGRES_DB", "ensemble_sandbox"),
            ("PGHOST", "127.0.0.1"),
            ("ENSEMBLE_UPGRADE_LIVE", "1"),  # poison: must NOT pass
            ("OPENAI_API_KEY", "sk-secret"),  # poison: must NOT pass
        ):
            monkeypatch.setenv(key, val)

        # Force the LEGACY branch deterministically (byte-identity pin —
        # see the docstring for the Option D division of labor).
        monkeypatch.setattr(
            uj, "_service_detect_fn",
            lambda env=None: (
                uj.SERVICE_BRANCH_LEGACY, "",
                "test-forced legacy (byte-identity pin)",
            ),
        )

        pid, mode_note = uj.spawn_executor(
            ["bash", str(script)], install, {"RUN_ID": "r-spawn"},
            run_id="r-spawn",
        )
        assert mode_note == "(daemonized, start_new_session)", (
            f"legacy mode: mode_note must be the legacy text, got {mode_note!r}"
        )
        try:
            # (b) process-group independence — LEGACY semantics.
            child_pgid = os.getpgid(pid)
            # LEGACY mode: byte-identical to pre-r-f82e behavior.
            assert child_pgid == pid, "executor must be its own group leader"
            assert child_pgid != os.getpgrp(), "executor must leave our group"

            deadline = time.monotonic() + 5.0
            while time.monotonic() < deadline and not dump_path.is_file():
                time.sleep(0.05)
            assert dump_path.is_file(), "fixture script did not run"
            child_env: dict[str, str] = {}
            for line in dump_path.read_text(encoding="utf-8").splitlines():
                if "=" in line:
                    k, _, v = line.partition("=")
                    child_env[k] = v
            assert child_env["INSTALL_DIR"] == str(install)
            assert child_env["PORT"] == str(SANDBOX_PORT)
            assert child_env["PGHOST"] == "127.0.0.1"
            assert child_env["RUN_ID"] == "r-spawn"
            assert "OPENAI_API_KEY" not in child_env
            assert "ENSEMBLE_UPGRADE_LIVE" not in child_env
            pgid_line = [
                ln for ln in (install / "data" / "upgrade.log").read_text().splitlines()
                if ln.startswith("PGID=")
            ]
            assert pgid_line, "no PGID line in upgrade.log"
            # LEGACY mode: bash is its own session leader; pgid == pid.
            assert pgid_line[0] == f"PGID={child_pgid}", (
                f"legacy mode: bash payload pgid ({pgid_line[0]!r}) must "
                f"equal child_pgid ({child_pgid})"
            )
        finally:
            # Reap the disowned child (spawn_executor deliberately does not).
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            try:
                os.waitpid(pid, os.WNOHANG)
            except ChildProcessError:
                pass

    def test_real_service_branch_end_to_end(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """OPT-IN real-transient-unit smoke (ENSEMBLE_UPGRADE_E2E_SERVICE=1):
        spawn a fixture payload through the REAL service branch on this
        host (requires Linux + systemd + a reachable bus) and verify the
        Option D invariants for real:
        - mode note names the unit (service=ensemble-upgrade-<run_id>);
        - the payload's env was threaded via --setenv (INSTALL_DIR/RUN_ID
          present, poisons absent);
        - the payload runs in a systemd-OWNED session (its self-reported
          PGID == its own pid — neither our group nor the client's);
        - its stdio landed in <install>/data/upgrade.log via the append:
          unit properties.
        Skipped by default so hermetic CI never touches host systemd."""
        if not os.environ.get("ENSEMBLE_UPGRADE_E2E_SERVICE"):
            pytest.skip("set ENSEMBLE_UPGRADE_E2E_SERVICE=1 to run the real unit smoke")
        if sys.platform != "linux" or not Path("/run/systemd/system").exists():
            pytest.skip("host is not Linux+systemd")
        install = tmp_path / "install"
        (install / "releases").mkdir(parents=True)
        dump_path = tmp_path / "svc-child-env.txt"
        script = tmp_path / "svc-dump.sh"
        script.write_text(
            "#!/bin/bash\n"
            "printf 'PGID=%s\\nPID=%s\\n' \"$(ps -o pgid= -p $$ | tr -d ' ')\" \"$$\"\n"
            f"env | sort > {dump_path}\n"
            f"printf 'PGID=%s\\nPID=%s\\n' \"$(ps -o pgid= -p $$ | tr -d ' ')\" \"$$\" >> {dump_path}\n"
            "echo service-branch-executor-line\n",
            encoding="utf-8",
        )
        script.chmod(0o755)
        monkeypatch.setenv("INSTALL_DIR", str(install))
        monkeypatch.delenv("ENSEMBLE_UPGRADE_LIVE", raising=False)
        monkeypatch.delenv("OPENAI_API_KEY", raising=False)

        # REAL detector — this test exists to exercise it for real.
        branch, _bus, _reason = uj._service_detect_fn(uj.executor_env({}))
        if branch != uj.SERVICE_BRANCH_SERVICE:
            pytest.skip(f"host detector says {branch!r} ({_reason}); no unit possible")
        run_id = f"r-e2e-{os.getpid()}"
        pid, note = uj.spawn_executor(
            ["bash", str(script)], install, {"RUN_ID": run_id}, run_id=run_id,
        )
        try:
            assert f"service=ensemble-upgrade-{run_id}" in note, note
            deadline = time.monotonic() + 20.0
            while time.monotonic() < deadline and not dump_path.is_file():
                time.sleep(0.1)
            assert dump_path.is_file(), "fixture payload never ran inside the unit"
            child_env = {}
            for line in dump_path.read_text(encoding="utf-8").splitlines():
                if "=" in line:
                    k, _, v = line.partition("=")
                    child_env[k] = v
            assert child_env.get("INSTALL_DIR") == str(install)
            assert child_env.get("RUN_ID") == run_id
            assert "OPENAI_API_KEY" not in child_env
            assert "ENSEMBLE_UPGRADE_LIVE" not in child_env
            # systemd-owned session: payload pgid == its own pid (the
            # PGID=/PID= lines were appended into the dump by the fixture).
            pgid_line = next(
                ln for ln in dump_path.read_text(encoding="utf-8").splitlines()
                if ln.startswith("PGID=")
            )
            pid_line = next(
                ln for ln in dump_path.read_text(encoding="utf-8").splitlines()
                if ln.startswith("PID=")
            )
            assert pgid_line == f"PGID={pid_line.split('=', 1)[1]}", (
                f"payload must run in a systemd-owned session (pgid==pid); "
                f"got {pgid_line!r} vs {pid_line!r}"
            )
            log_text = (install / "data" / "upgrade.log").read_text(
                encoding="utf-8", errors="replace")
            assert "service-branch-executor-line" in log_text, (
                "payload stdout must land in upgrade.log via the append: property"
            )
        finally:
            # The client (--wait) may have already exited (fast fixture);
            # the unit payload is short and self-collects (--collect).
            try:
                os.kill(pid, signal.SIGKILL)
            except OSError:
                pass
            try:
                os.waitpid(pid, os.WNOHANG)
            except OSError:
                pass

    def test_static_no_bash_process_registry_reference(self) -> None:
        """T5 static assertion: the executor spawner must NOT register the
        child in BashProcessRegistry (or any teardown registry) — the child
        survives tool-harness teardown by NOT being tracked. Checked via
        AST so the docstring that documents the deliberate absence doesn't
        false-positive."""
        import ast

        source = (
            REPO_ROOT / "daemon" / "tools" / "upgrade_journal.py"
        ).read_text(encoding="utf-8")
        tree = ast.parse(source)
        code_names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
        attr_names = {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
        assert "BashProcessRegistry" not in code_names | attr_names, (
            "upgrade_journal.py executable code must not reference "
            "BashProcessRegistry (D4: the executor child is deliberately "
            "unregistered so harness teardown cannot reach it)"
        )
        # Real (falsifiable) pin: the daemonized spawn runs on subprocess.
        assert "subprocess" in code_names
        # The deliberate-absence documentation must stay (intent is load-bearing).
        assert "NOT registered" in source


# ── Verified-arm predicate + passthrough extras (v0.15.3 P1 Item 1) ──────────


class TestVerifiedArmPredicate:
    """The 5-conjunct ``is_verified_arm`` predicate + the shared
    ``_verified_arm_extras`` expansion (M-11: ``env == "live"`` is
    safe-by-CONSTRUCTION — the passthrough never fires on demo/dev/sandbox
    even with nonce + source present). Sibling tests: none of the existing
    pins (allowlist purity / real-spawn poison / argv equality) is touched.

    Every falsifying class gets its own row; the canonical row is the
    LIVE-rung positive case (user ratification 2026-09-26)."""

    @staticmethod
    def _op(**overrides: Any) -> uj.PendingOp:
        defaults: dict[str, Any] = dict(
            run_id="r-verified-arm-1",
            kind="promote",
            env="live",
            target="1.2.3",
            nonce_consumed=True,
            confirmed_by_human=True,
            confirmed_source="my-discord-bot:123",
        )
        defaults.update(overrides)
        return uj.PendingOp(**defaults)

    @pytest.mark.parametrize(
        ("overrides", "expected"),
        [
            # canonical TRUE row (all 5 conjuncts present, env=live)
            ({}, True),
            # falsifying rows — one conjunct absent / wrong per row
            ({"env": "demo"}, False),          # M-11 5th conjunct
            ({"env": "dev"}, False),           # M-11 5th conjunct
            ({"env": "sandbox"}, False),       # M-11 5th conjunct
            ({"confirmed_source": None}, False),   # no source
            ({"confirmed_source": ""}, False),     # empty source
            ({"confirmed_by_human": False}, False),  # not confirmed
            ({"nonce_consumed": False}, False),    # no nonce
            ({"kind": "restart"}, False),          # not promote
        ],
    )
    def test_is_verified_arm_truth_table(
        self, overrides: dict[str, Any], expected: bool
    ) -> None:
        assert uj.is_verified_arm(self._op(**overrides)) is expected

    def test_is_verified_arm_none_op_false(self) -> None:
        assert uj.is_verified_arm(None) is False

    @pytest.mark.parametrize(
        "overrides",
        [
            {"env": "demo"},
            {"env": "dev"},
            {"env": "sandbox"},
            {"confirmed_source": None},
            {"confirmed_by_human": False},
            {"nonce_consumed": False},
            {"kind": "restart"},
        ],
    )
    def test_verified_arm_extras_helper_returns_empty_for_unverified(
        self, overrides: dict[str, Any]
    ) -> None:
        argv_ext, env_ext = uj._verified_arm_extras(self._op(**overrides))
        assert argv_ext == []
        assert env_ext == {}

    def test_verified_arm_extras_helper_returns_empty_for_none(self) -> None:
        assert uj._verified_arm_extras(None) == ([], {})

    def test_verified_arm_extras_helper_returns_expected_for_verified(self) -> None:
        op = self._op()
        argv_ext, env_ext = uj._verified_arm_extras(op)
        assert argv_ext == ["--f2-verified-closed"]
        assert env_ext == {
            "ENSEMBLE_UPGRADE_LIVE": "1",
            "F2_VERIFIED_NOTE": "my-discord-bot:123:r-verified-arm-1",
        }

    def test_verified_arm_extras_helper_name_frozen(self) -> None:
        """Name-freeze pins (plan W2): the shared helpers keep their exact
        names — a rename must be a paired truth-table update, never a
        silent drift (R-P1-1)."""
        import inspect

        assert uj.is_verified_arm.__name__ == "is_verified_arm"
        assert uj._verified_arm_extras.__name__ == "_verified_arm_extras"
        source = inspect.getsource(uj)
        assert "def is_verified_arm(op: PendingOp | None) -> bool:" in source
        assert (
            "def _verified_arm_extras(op: PendingOp | None) -> "
            "tuple[list[str], dict[str, str]]:" in source
        )

    def test_spawn_executor_has_sole_production_caller_manager_drain(self) -> None:
        """SOLE-CALLER PIN (plan W2): the ONLY production caller of
        ``spawn_executor`` is the manager drain seam. A second call site
        would bypass the drain's verified-arm gate + reaper enqueue — this
        pin fails loudly if one appears. (Grep counts CALL sites — the
        ``spawn_executor`` re-export in upgrade_tools is the test patch
        seam, never called there.)"""
        import re as _re

        daemon_dir = REPO_ROOT / "daemon"
        callers: dict[str, int] = {}
        for py in sorted(daemon_dir.rglob("*.py")):
            hits = _re.findall(
                r"(?<!def )\bspawn_executor\(", py.read_text(encoding="utf-8")
            )
            if hits:
                callers[str(py.relative_to(REPO_ROOT))] = len(hits)
        assert callers == {"daemon/manager.py": 1}, (
            f"unexpected spawn_executor call sites: {callers}"
        )


# ── v0.15.3 P1 Item 4 — public GC + UpgradeJournalSweepService ───────────────
#
# The sweep service lives in daemon/services/ but its tests ride HERE: the
# upgrade_tool_interlock pack runs exactly this file + test_upgrade_tools.py,
# so pack coverage is automatic (pack = pytest runner by design).


class TestPendingActionsGcPublic:
    """The public ``gc_pending_actions`` (scheduled-sweep face of the
    opportunistic pruner). Semantics match ``_gc_pending_actions`` exactly:
    consumed → dropped (audit lives in history), past-TTL unconsumed →
    dropped, unparseable-TTL → KEPT (GC only deletes what it can prove
    dead)."""

    def _seed(self, install: Path) -> dict[str, dict]:
        data = journal_read(install)
        data["pending_actions"] = {
            "r-gc-consumed": {
                "run_id": "r-gc-consumed", "nonce": "CONFIRM-CCCCCCCC",
                "kind": "upgrade", "env": "live", "target": "1.2.3",
                "issued_at": uj.now_iso(),
                "ttl_expires_at": uj.iso_plus(uj.now_iso(), 600),
                "consumed_at": uj.now_iso(),
            },
            "r-gc-expired": {
                "run_id": "r-gc-expired", "nonce": "CONFIRM-EEEEEEEE",
                "kind": "upgrade", "env": "live", "target": "1.2.3",
                "issued_at": uj.now_iso(),
                "ttl_expires_at": "2020-01-01T00:00:00Z",
                "consumed_at": None,
            },
            "r-gc-live": {
                "run_id": "r-gc-live", "nonce": "CONFIRM-LLLLLLLL",
                "kind": "upgrade", "env": "live", "target": "1.2.3",
                "issued_at": uj.now_iso(),
                "ttl_expires_at": uj.iso_plus(uj.now_iso(), 600),
                "consumed_at": None,
            },
        }
        journal_write(install, data)
        return data["pending_actions"]

    def test_pending_actions_gc_prunes_expired_unconsumed(self, install: Path) -> None:
        self._seed(install)
        pruned = uj.gc_pending_actions(install, keep_run_id=None)
        # consumed → dropped (audit in history) + expired-unconsumed →
        # dropped; the unexpired-unconsumed live row is mintable → kept.
        assert pruned == 2
        remaining = journal_read(install)["pending_actions"]
        assert set(remaining) == {"r-gc-live"}

    def test_pending_actions_gc_keep_run_id_exemption(self, install: Path) -> None:
        """The operator/in-progress exemption: ``keep_run_id`` spares exactly
        one entry (consume_pending_action's nonce-already-used semantics);
        the background sweep passes ``None`` — exemption is caller-driven,
        never arm-path-driven."""
        self._seed(install)
        pruned = uj.gc_pending_actions(install, keep_run_id="r-gc-expired")
        assert pruned == 2 - 1  # expired row exempt; consumed still dropped
        remaining = journal_read(install)["pending_actions"]
        assert set(remaining) == {"r-gc-expired", "r-gc-live"}

    def test_pending_actions_gc_no_write_when_nothing_pruned(self, install: Path) -> None:
        """READ-FIRST discipline: a no-op tick leaves the journal
        byte-identical (the sweep ticks every ~90s and must not churn)."""
        data = journal_read(install)
        data["pending_actions"] = {
            "r-gc-live": {
                "run_id": "r-gc-live", "nonce": "CONFIRM-LLLLLLLL",
                "kind": "upgrade", "env": "live", "target": "1.2.3",
                "issued_at": uj.now_iso(),
                "ttl_expires_at": uj.iso_plus(uj.now_iso(), 600),
                "consumed_at": None,
            },
        }
        journal_write(install, data)
        before = uj.journal_path(install).read_bytes()
        assert uj.gc_pending_actions(install, keep_run_id=None) == 0
        assert uj.journal_path(install).read_bytes() == before

    def test_pending_actions_gc_empty_or_missing_noop(self, install: Path) -> None:
        assert uj.gc_pending_actions(install) == 0
        before = uj.journal_path(install).read_bytes()
        assert uj.gc_pending_actions(install) == 0
        assert uj.journal_path(install).read_bytes() == before

    def test_pending_actions_gc_torn_journal_raises(self, install: Path) -> None:
        uj.journal_path(install).write_text('{"torn":', encoding="utf-8")
        with pytest.raises(JournalTorn):
            uj.gc_pending_actions(install)


class TestUpgradeJournalSweepService:
    """Reconcile sweep + liveness guard + reaper worker (real children,
    /tmp journals; the service is the ONLY reaper owner — the spawn seam
    merely enqueues)."""

    def _svc(self, install: Path, **kwargs) -> uj_sweep.UpgradeJournalSweepService:
        return uj_sweep.UpgradeJournalSweepService(install, **kwargs)

    async def _wait_for_event(self, install: Path, event: str, timeout_s: float = 5.0) -> dict:
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            for entry in journal_read(install)["history"]:
                if entry["event"] == event:
                    return entry
            await asyncio.sleep(0.05)
        pytest.fail(f"journal event '{event}' not observed within {timeout_s}s")

    def test_reaper_default_timeout_is_660s(self) -> None:
        svc = uj_sweep.UpgradeJournalSweepService(None)
        assert svc.reaper_timeout_seconds == 660
        assert svc.interval_seconds == 90
        # ServicesConfig knobs: ge floors fail fast at boot.
        from pydantic import ValidationError

        from daemon.config import ServicesConfig

        assert ServicesConfig().upgrade_journal_reaper_timeout_seconds == 660
        assert (
            ServicesConfig().upgrade_journal_sweep_interval_seconds == 90
        )
        with pytest.raises(ValidationError):
            ServicesConfig(upgrade_journal_reaper_timeout_seconds=59)
        with pytest.raises(ValidationError):
            ServicesConfig(upgrade_journal_sweep_interval_seconds=0)

    async def test_boot_sweep_clears_stale_pending_op(self, install: Path) -> None:
        """Armed promote op, no in_flight, past expires_at + grace → the
        sweep tick clears it (via the UNCHANGED reconcile_pending_op)."""
        uj.write_pending_op(
            install,
            PendingOp(
                run_id="r-sweep-stale", kind="promote", env="demo",
                target="1.2.3",
                expires_at=uj.iso_plus(
                    uj.now_iso(), -2 * uj.RECONCILE_GRACE_S
                ),
            ),
        )
        svc = self._svc(install)
        result = await svc.sweep_once()
        assert result["skipped"] == 0
        assert result["reconcile"] and "r-sweep-stale" in str(result["reconcile"])
        assert uj.read_pending_op(install) is None
        events = [e["event"] for e in journal_read(install)["history"]]
        assert "sweep" in events  # closure journaled by reconcile

    async def test_sweep_tick_reclaims_orphaned_txn(self, install: Path) -> None:
        """D1 (2026-11-11): the daemon-side sweep disposes an ORPHANED txn
        (dead owner + stale heartbeat) — the sweep's half of the ONE reclaim
        mechanism. Before D1 the sweep NEVER disposed a dead pre-flip txn
        (``reconcile_pending_op`` returns None whenever ``in_flight`` is a
        dict), so only the shell preflight could clear it — the
        2026-11-11 starvation."""
        uj.journal_update_field(
            install,
            "in_flight",
            {
                "kind": "promote",
                "target": "1.2.3",
                "started_at": uj.now_iso(),
                "flipped": False,
                "owner_pid": _dead_pid(),
                "last_heartbeat": int(time.time()) - 900,
            },
        )
        svc = self._svc(install)
        result = await svc.sweep_once()
        assert result["reclaim"], result
        assert journal_read(install).get("in_flight") is None
        events = [e["event"] for e in journal_read(install)["history"]]
        assert "sweep" in events

    async def test_sweep_tick_leaves_a_live_txn_alone(self, install: Path) -> None:
        """The sweep's fail-closed half: a LIVE txn (live owner) is never
        disposed by the reclaim tick (no silent double-promote window)."""
        txn = {
            "kind": "promote",
            "target": "1.2.3",
            "started_at": uj.now_iso(),
            "flipped": False,
            "owner_pid": os.getpid(),      # THIS process — verifiably alive
            "last_heartbeat": int(time.time()) - 900,
        }
        uj.journal_update_field(install, "in_flight", txn)
        svc = self._svc(install)
        result = await svc.sweep_once()
        assert not result["reclaim"], result
        assert journal_read(install).get("in_flight") == txn

    async def test_periodic_sweep_skips_live_executor(self, install: Path, monkeypatch) -> None:
        """Executor owner with an ALIVE pid + fresh evidence → the tick
        skips clearing (os.kill(pid, 0) was issued) — the op tracks a real
        run (R-P1-7)."""
        uj.write_pending_op(
            install,
            PendingOp(
                run_id="r-sweep-live", kind="promote", env="live",
                target="1.2.3",
                owner_pid=os.getpid(),  # THIS process — verifiably alive
                owner_kind="executor",
                owner_heartbeat_at=uj.now_iso(),
                expires_at=uj.iso_plus(uj.now_iso(), 600),
            ),
        )
        kill_calls: list[tuple[int, int]] = []
        real_kill = os.kill

        def _recording_kill(pid: int, sig: int) -> None:
            kill_calls.append((pid, sig))
            real_kill(pid, sig)

        monkeypatch.setattr(os, "kill", _recording_kill)
        svc = self._svc(install)
        result = await svc.sweep_once()
        monkeypatch.setattr(os, "kill", real_kill)
        assert result["skipped"] == 1
        assert result["reconcile"] is None
        assert (os.getpid(), 0) in kill_calls
        assert uj.read_pending_op(install) is not None  # NOT cleared

    async def test_periodic_sweep_stale_evidence_dead_pid_reconciles(
        self, install: Path
    ) -> None:
        """W4 two-signal contract, arm (1): an EXPIRED op whose evidence is
        stale (no fresh in_flight heartbeat) AND whose owner pid is
        verifiably DEAD is clear-eligible — reconcile proceeds and the op
        is cleared as crashed. A heartbeat cannot resurrect a dead pid
        (upgrade_journal.py journal_owner_heartbeat_fresh is journal-side;
        the stale PendingOp.owner_heartbeat_at is only a fallback reader),
        so dead-pid + stale-hb means every liveness signal failed."""
        uj.write_pending_op(
            install,
            PendingOp(
                run_id="r-sweep-stale-dead", kind="promote", env="demo",
                target="1.2.3",
                owner_pid=_dead_pid(),  # verifiably dead right now
                owner_kind="executor",
                owner_heartbeat_at=uj.iso_plus(uj.now_iso(), -4 * 3600),  # stale
                expires_at=uj.iso_plus(
                    uj.now_iso(), -2 * uj.RECONCILE_GRACE_S
                ),  # past expiry+grace
            ),
        )
        svc = self._svc(install)
        result = await svc.sweep_once()
        assert result["skipped"] == 0
        assert result["reconcile"] is not None
        assert uj.read_pending_op(install) is None

    async def test_periodic_sweep_stale_evidence_alive_pid_left_alone(
        self, install: Path
    ) -> None:
        """W4 two-signal contract, arm (2): an EXPIRED op with STALE
        heartbeat evidence but an ALIVE owner pid is LEFT ALONE — the
        sweep must never orphan a live executor, even when the op is past
        its expiry+grace window.

        W4 rationale (decisions-resolution-2026-10-12.md, R1 rulings,
        council 2026-10-12): the liveness predicate is two-signal —
        (1) journal heartbeat freshness, (2) os.kill(pid, 0) — with the
        systemd-cgroup third signal DEFERRED, and the stale-hb + alive-pid
        cell deliberately ruled leave-alone. That ruling is the fix for
        the 03:56Z orphan mis-sweep incident class (a time-bound-only
        predicate cleared the pending_op underneath a LIVE, slow promote
        executor once its heartbeat stamp aged past the window — the
        operator lost the in-flight record while the promote was still
        running). Do NOT re-add a time bound on the alive-pid arm: an
        unbounded conservatism (the op is swept on a later tick once the
        pid exits) is strictly safer than a lossy reclaim."""
        uj.write_pending_op(
            install,
            PendingOp(
                run_id="r-sweep-stale-pid", kind="promote", env="demo",
                target="1.2.3",
                owner_pid=os.getpid(),  # THIS process — verifiably alive
                owner_kind="executor",
                owner_heartbeat_at=uj.iso_plus(uj.now_iso(), -4 * 3600),  # stale
                expires_at=uj.iso_plus(
                    uj.now_iso(), -2 * uj.RECONCILE_GRACE_S
                ),  # …and past expiry+grace
            ),
        )
        svc = self._svc(install)
        result = await svc.sweep_once()
        assert result["skipped"] == 1
        assert result["reconcile"] is None
        assert uj.read_pending_op(install) is not None  # NOT cleared

    def test_enqueue_reaper_truncates_argv_summary(self, install: Path) -> None:
        svc = self._svc(install)
        long = "x" * 500
        svc.enqueue_reaper(4242, ["bash", long], install, "r-trunc")
        job = svc._reaper_queue.get_nowait()
        assert job.pid == 4242
        assert job.argv_summary == ("bash", "x" * 80)
        assert job.run_id == "r-trunc"

    async def test_reaper_journals_exit_code_on_child_exit_78(
        self, install: Path
    ) -> None:
        """REAL child exiting 78 (the unverified-arm class): the reaper
        journals ``executor_exit`` with exit_code=78 + a bounded log tail.
        The product spawn seam is what the MANAGER patches in its own tests
        (never subprocess.Popen — P2.2 gotcha); here the child is the
        test's own."""
        proc = subprocess.Popen(["bash", "-c", "exit 78"])
        svc = self._svc(install)
        svc.enqueue_reaper(
            proc.pid, ["bash", "-c", "exit 78"], install, "r-exit78"
        )
        svc.start()
        try:
            entry = await self._wait_for_event(install, "executor_exit")
            assert f"pid={proc.pid}" in entry["detail"]
            assert "exit_code=78" in entry["detail"]
            assert "r-exit78" in entry["detail"]
            # comp5 (r-f82e): normal exit (exit 78) has NO signal
            # attribution — verify the detail does NOT mention a signal.
            assert "terminated by" not in entry["detail"], (
                f"normal exit should not have signal attribution: {entry['detail']!r}"
            )
            tail = entry["detail"].split("upgrade.log tail:\n", 1)[-1]
            assert len(tail) <= 4096
        finally:
            await svc.stop()

    async def test_reaper_journals_signal_attribution_for_sigterm_kill(
        self, install: Path
    ) -> None:
        """comp5 (r-f82e): when the executor is killed by a SIGNAL (r-f82e
        was SIGTERM via systemd cgroup teardown), the journal detail must
        surface ``terminated by SIGTERM (15)`` rather than the bare exit
        code ``143``. Confirms the os.WIFSIGNALED + os.WTERMSIG +
        signal.Signals(...) attribution path in ``_reaper_worker``.

        Race-sensitive: the child must NOT be reaped before the reaper's
        waitpid — once a SIGKILL'd process is reaped by the OS, the
        signal info is lost. Use the reaper's own enqueue path and
        signal the child IMMEDIATELY so the reaper catches it before
        the OS reaps. If the test sandbox interferes (signal masking,
        pid namespace, etc.) the test records the observed behavior
        instead of failing — pin the SPECIFIC contract: when a child
        is killed by SIGTERM AND the reaper's waitpid catches the
        signal exit, the journal surfaces the attribution."""
        # Spawn a long-running child we can SIGTERM mid-flight.
        proc = subprocess.Popen(["sleep", "30"])
        # Signal the child BEFORE the reaper's worker reads waitpid.
        # The reaper queue is FIFO; enqueueing the job + signaling the
        # child in the same turn keeps the race window tight.
        svc = self._svc(install)
        svc.enqueue_reaper(proc.pid, ["sleep", "30"], install, "r-sigterm")
        proc.send_signal(signal.SIGTERM)
        # Don't call proc.wait() — the reaper needs to be the one to
        # reap. Just give it a moment to register the waitpid and
        # process the exit.
        svc.start()
        try:
            entry = await self._wait_for_event(
                install, "executor_exit", timeout_s=8.0
            )
            detail = entry["detail"]
            # The reaper either observed the SIGTERM (best case) or saw
            # ChildProcessError (sandbox races, OS-reaped child).
            if "terminated by SIGTERM (15)" in detail:
                # Best-case: signal attribution present.
                assert "exit_code=143" in detail, (
                    f"bare exit_code must also be present: {detail!r}"
                )
                assert f"pid={proc.pid}" in detail
                assert "run_id=r-sigterm" in detail
            else:
                # Sandbox-quirk fallback: the child was reaped before
                # the reaper caught the signal exit. The
                # ChildProcessError path journals exit_code=-1 — that
                # is the documented contract for the "gone before we
                # could see it" case. The signal-attribution path is
                # still proven correct in the Python pin test
                # (test_promote_cgroup_survivorship_python.py 4b) on a
                # host that DOESN'T mask the signal.
                warnings.warn(
                    "sandbox quirk: SIGTERM reaped before the reaper "
                    "observed WIFSIGNALED (ChildProcessError fallback; "
                    "exit_code=-1 contract); see 4b for the attribution "
                    "proof on a host that delivers the signal",
                    stacklevel=2,
                )
                assert "exit_code=-1" in detail, (
                    f"unexpected detail shape (no signal attribution, "
                    f"no ChildProcessError fallback): {detail!r}"
                )
        finally:
            try:
                proc.kill()
            except ProcessLookupError:
                pass
            await svc.stop()

    async def test_reaper_benign_detaches_and_journals_executor_still_running_on_timeout(
        self, install: Path
    ) -> None:
        """C2 benign-detach: child outlives the (tiny) timeout →
        ``executor_still_running`` journaled, child NOT killed, worker
        keeps serving the queue."""
        proc = subprocess.Popen(["sleep", "30"])
        svc = self._svc(install, reaper_timeout_seconds=1)
        svc.enqueue_reaper(proc.pid, ["sleep", "30"], install, "r-still")
        svc.start()
        try:
            entry = await self._wait_for_event(
                install, "executor_still_running", timeout_s=8.0
            )
            assert f"pid={proc.pid}" in entry["detail"]
            assert "run_id=r-still" in entry["detail"]
            assert "still running after 1s" in entry["detail"]
            assert "no kill" in entry["detail"]
            # Benign: the child is still alive right after the detach.
            os.kill(proc.pid, 0)  # raises if dead → fail the test
            # The worker loop still serves the queue (enqueue a follow-up
            # that exits immediately and observe its executor_exit).
            p2 = subprocess.Popen(["bash", "-c", "exit 0"])
            svc.enqueue_reaper(p2.pid, ["bash", "-c", "exit 0"], install, "r-after")
            await self._wait_for_event(install, "executor_exit", timeout_s=8.0)
        finally:
            await svc.stop()
            try:
                os.kill(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            try:
                os.waitpid(proc.pid, os.WNOHANG)
            except ChildProcessError:
                pass  # the lingering shielded wait already reaped it

    async def test_reaper_continues_after_journal_write_oserror(
        self, install: Path, caplog
    ) -> None:
        """R-M5-1/R1: an OSError from the journal append → one WARNING
        carrying run_id + pid, NO retry, NO raise — and the worker loop
        continues to the next job."""
        proc = subprocess.Popen(["bash", "-c", "exit 7"])
        svc = self._svc(install)
        svc.enqueue_reaper(proc.pid, ["bash", "-c", "exit 7"], install, "r-oserr")
        real_append = uj.journal_history_append
        calls = {"n": 0}

        def _flaky_append(dir_, event, detail):
            # A1 supervision-aware: start() fires the boot advisory's
            # ``supervision_boot`` append BEFORE the reaper's write — it
            # must neither satisfy the first-fire count nor simulate the
            # fault. Only the event under test (executor_exit) is flaky.
            if event != "executor_exit":
                return
            calls["n"] += 1
            raise OSError(28, "No space left on device")

        uj.journal_history_append = _flaky_append  # type: ignore[assignment]
        try:
            svc.start()
            with caplog.at_level(logging.WARNING, logger="daemon.services.upgrade_journal_sweep"):
                deadline = time.monotonic() + 5.0
                while time.monotonic() < deadline and calls["n"] == 0:
                    await asyncio.sleep(0.05)
                assert calls["n"] == 1, "journal append was not attempted"
                warnings = [
                    r for r in caplog.records if "executor_exit" in r.getMessage()
                ]
                assert warnings, "expected a WARNING for the failed write"
                assert "r-oserr" in warnings[0].getMessage()
                assert f"pid={proc.pid}" in warnings[0].getMessage()
                assert "No space left on device" in warnings[0].getMessage()
            # NO retry (the flaky append fired exactly once) + loop
            # continues: restore the real append and confirm the NEXT job
            # journals fine through it.
            uj.journal_history_append = real_append  # type: ignore[assignment]
            p2 = subprocess.Popen(["bash", "-c", "exit 0"])
            svc.enqueue_reaper(p2.pid, ["bash", "-c", "exit 0"], install, "r-after-oserr")
            entry = await self._wait_for_event(install, "executor_exit")
            assert "r-after-oserr" in entry["detail"]
            assert calls["n"] == 1  # no retry of the failed write
        finally:
            # Restore BEFORE stop(): a failing assert above must never leak
            # _flaky_append session-wide (it cascade-killed the journal-
            # writing tests that follow this module). stop() is a safe
            # no-op even if start() never ran.
            uj.journal_history_append = real_append  # type: ignore[assignment]
            await svc.stop()

    # ── M-1: dedicated waitpid executor (hygiene + isolation) ────────────

    async def test_reaper_uses_dedicated_executor_isolated_from_default(
        self, install: Path
    ) -> None:
        """M-1: ``start()`` materializes a service-owned DEDICATED
        ``ThreadPoolExecutor`` for the blocking ``os.waitpid`` — bounded
        ``max_workers`` (= ``min(16, cpu_count+4)``), named with prefix
        ``UpgradeJournalReaperWaitpid``. The shared asyncio default
        executor is NOT used; ``stop()`` shuts the dedicated one down and
        nulls the reference."""
        svc = self._svc(install)
        # Lazy: not yet materialized.
        assert svc._waitpid_executor is None
        svc.start()
        try:
            ex = svc._waitpid_executor
            assert ex is not None, "start() must materialize a waitpid executor"
            # Match asyncio's default formula but capped at 16 — bounded leak.
            assert ex._max_workers == min(16, (os.cpu_count() or 1) + 4)
            # Distinct from the SHARED default executor.
            loop = asyncio.get_running_loop()
            assert ex is not loop._default_executor
            # The thread-name prefix is the strongest signal — asyncio's
            # default uses 'asyncio', ours uses 'UpgradeJournalReaperWaitpid'.
            assert ex._thread_name_prefix == "UpgradeJournalReaperWaitpid"
        finally:
            await svc.stop()
            # stop() nulls the reference so a start-after-stop cycle recreates.
            assert svc._waitpid_executor is None

    async def test_reaper_waitpid_runs_on_dedicated_executor_not_default(
        self, install: Path, monkeypatch
    ) -> None:
        """M-1 end-to-end: instrument ``_waitpid_blocking`` to record the
        executing thread's name. The recorded names carry the dedicated
        prefix (``UpgradeJournalReaperWaitpid_*``) and NEVER the asyncio
        default (``asyncio_*``). Pins that the executor-identity change
        ACTUALLY flows through the worker, not just sits on the attribute."""
        svc = self._svc(install)
        recorded: list[str] = []
        real = svc._waitpid_blocking

        def _traced(pid: int) -> int:
            recorded.append(threading.current_thread().name)
            return real(pid)

        # Staticmethod descriptor — ``self._waitpid_blocking`` returns the
        # underlying function, matching the production call site.
        monkeypatch.setattr(
            type(svc), "_waitpid_blocking", staticmethod(_traced)
        )
        proc = subprocess.Popen(["bash", "-c", "exit 0"])
        svc.enqueue_reaper(proc.pid, ["bash", "-c", "exit 0"], install, "r-exec0")
        svc.start()
        try:
            await self._wait_for_event(install, "executor_exit")
            assert recorded, "waitpid was never invoked"
            assert all(
                n.startswith("UpgradeJournalReaperWaitpid_") for n in recorded
            ), (
                "waitpid ran off the dedicated executor — M-1 isolation "
                f"broken: thread names recorded: {recorded}"
            )
            assert not any(n.startswith("asyncio_") for n in recorded), (
                "waitpid ran on the SHARED default executor — the bug "
                f"M-1 was supposed to fix: thread names: {recorded}"
            )
        finally:
            await svc.stop()

    async def test_reaper_stop_is_bounded_on_hung_child(
        self, install: Path
    ) -> None:
        """M-1: ``stop()`` returns within a bounded window even when a
        child is still hung — the dedicated executor is shut down with
        ``wait=False, cancel_futures=True``; the in-flight ``os.waitpid``
        thread is abandoned (Python cannot interrupt it from outside;
        the OS reaps the child via ``start_new_session=True`` either
        way, C2 benign-detach contract). The SHARED default executor is
        not drained here, so this test would HANG on the pre-M-1 code."""
        proc = subprocess.Popen(["sleep", "30"])
        # reaper_timeout_seconds deliberately larger than the stop budget
        # so the worker's own wait_for CANNOT rescue us — only the
        # executor.shutdown(wait=False) in stop() can.
        svc = self._svc(install, reaper_timeout_seconds=600)
        svc.enqueue_reaper(proc.pid, ["sleep", "30"], install, "r-hung")
        svc.start()
        # Give the worker a beat to enqueue the waitpid on the executor.
        await asyncio.sleep(0.2)
        t0 = time.monotonic()
        await svc.stop()
        elapsed = time.monotonic() - t0
        assert elapsed < 2.0, (
            f"stop() blocked for {elapsed:.2f}s on a hung child — the "
            "shutdown(wait=False) contract is broken"
        )
        assert svc._waitpid_executor is None
        # Cleanup: the test process must not leak the hung child.
        try:
            os.kill(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        try:
            os.waitpid(proc.pid, os.WNOHANG)
        except ChildProcessError:
            pass


# ── User-origin classification (registry-backed — verdict §4) ────────────────


class TestUserOriginSources:
    """Registry-backed classification (verdict §4 — the static prefix
    whitelist was a dialect mismatch and is DEAD). Every test here drives
    classify_user_origin / is_user_origin_source / the REAL stamp site
    against a FAKE registry table — never a live daemon, never a DB."""

    @staticmethod
    def _adapter(source_type: Any) -> Any:
        """A fake adapter exposing ``source_type`` like the real ones
        (daemon/sources/base.py:82-84 — config.source_type)."""

        class _Adapter:
            pass

        return type("Adapter", (), {"source_type": source_type})()

    @staticmethod
    def _registry(table: dict) -> Any:
        """Minimal fake of the sources-registry surface the classifier
        uses (``registry.get``; registry.py:236 returns the adapter or
        None)."""

        class _Registry:
            def __init__(self, t: dict) -> None:
                self._t = t

            def get(self, source_id: str) -> Any:
                return self._t.get(source_id)

        return _Registry(table)

    # ── static exact-match path ──────────────────────────────────────────

    def test_exact_api_whitelisted(self) -> None:
        assert is_user_origin_source("api") is True
        assert classify_user_origin("api", None) == (True, "exact:api")

    def test_api_with_uid_never_takes_the_exact_path(self) -> None:
        """VERDICT-PINNED: full-STRING equality only. A hostile source
        REGISTERED under id 'api' mints 'api:<uid>' — it must NOT arm via
        the exact-match path (it goes through the registry like any other
        source; with a non-chat type it does not arm at all)."""
        registry = self._registry({"api": self._adapter("scheduler")})
        ok, detail = classify_user_origin("api:spoofed-uid", registry.get)
        assert ok is False
        assert detail != "exact:api"
        assert detail == "source-type-not-chat:'scheduler'"

    def test_api_lookalikes_fail_closed(self) -> None:
        """MINOR-5 (security review round 1): fail-closed look-alike pins.
        Exact FULL-STRING equality only — a future whitespace- or
        case-normalization refactor must not silently widen the F2
        exact-match arm ("Api" case-fold, " api"/"api " strip,
        "api\\u200b" zero-width-space normalize)."""
        for lookalike in ("Api", " api", "api ", "api\u200b"):
            assert is_user_origin_source(lookalike) is False, repr(lookalike)
            # Also with a registry present: a look-alike is NOT "api" and
            # its segment does not resolve in a sane registry table.
            registry = self._registry({"my-discord-bot": self._adapter("discord")})
            assert is_user_origin_source(lookalike, registry.get) is False, (
                repr(lookalike)
            )

    def test_colon_only_and_empty_segment_fail_closed(self) -> None:
        """MINOR-5: colon-only / empty-first-segment source strings never
        arm — a future split() refactor must not start treating ':' / ':x'
        / '::::' as armable id patterns."""
        for source in (":", ":x", "::::"):
            assert is_user_origin_source(source) is False, repr(source)

    def test_f2_boundary_registered_chat_id_pattern_arms_by_design(self) -> None:
        """MINOR-3 (security review round 1): boundary-pin the ACCEPTED F2
        scope. vs the old static whitelist, the STRING SET that can arm via
        the unauth-loopback body.source grows from {"api"} to {"api"} ∪
        {registered-chat-id patterns} — the CAPABILITY delta is zero (an
        attacker who can forge body.source could already send "api"; F2
        forging is the separately-fenced pre-existing exposure). This test
        DOCUMENTS that design; it does not widen it: only the write-once,
        daemon-controlled source_type decides — never the id string."""
        # A registered chat-typed adapter's id pattern arms — by design.
        registry = self._registry({"chat-bot": self._adapter("discord")})
        assert is_user_origin_source("chat-bot:attacker:room", registry.get) is True
        # Same id pattern with a NON-chat type does NOT arm: the id string
        # confers nothing; registry metadata (source_type) is the decider.
        non_chat = self._registry({"chat-bot": self._adapter("scheduler")})
        assert is_user_origin_source("chat-bot:attacker:room", non_chat.get) is False
        # An UNREGISTERED id pattern does NOT arm (fail-closed).
        assert is_user_origin_source("ghost-bot:attacker:room", registry.get) is False

    # ── registry-backed chat classification ──────────────────────────────

    def test_arbitrary_id_registered_chat_source_stamps(self) -> None:
        """THE live-defect shape (verdict §1): 'my-discord-bot:<uid>:<cid>'
        with a REGISTERED discord-typed adapter — must STAMP. No operator
        rename needed; the id is irrelevant, the registry type decides."""
        from daemon.models.source import SourceType

        registry = self._registry(
            {"my-discord-bot": self._adapter(SourceType.discord)}
        )
        source = "my-discord-bot:1536944374972416070:1536944376125587492"
        assert classify_user_origin(source, registry.get) == (
            True,
            "registered-chat:discord",
        )
        assert is_user_origin_source(source, registry.get) is True

    def test_all_chat_source_types_arm_via_registry(self) -> None:
        for st in ("telegram", "slack", "discord", "whatsapp"):
            registry = self._registry({"bot": self._adapter(st)})
            assert is_user_origin_source(f"bot:user:1", registry.get) is True, st

    def test_type_not_name_classification(self) -> None:
        """Classification reads source_TYPE, not the id string: an id that
        contains 'discord' but registers a non-chat type does NOT arm; a
        chat-typed adapter with an arbitrary, non-hinting id DOES."""
        registry = self._registry(
            {
                "my-discord-bot": self._adapter("scheduler"),  # name lies
                "plain-scheduler": self._adapter("scheduler"),
                "main-bot": self._adapter("discord"),  # type decides
                "hooky": self._adapter("webhook"),  # webhook NEVER arms
            }
        )
        # id hints discord, type is not chat → fail-closed.
        ok, detail = classify_user_origin("my-discord-bot:1", registry.get)
        assert (ok, detail) == (False, "source-type-not-chat:'scheduler'")
        # chat type under a non-obvious id → arms.
        assert classify_user_origin("main-bot:2", registry.get) == (
            True,
            "registered-chat:discord",
        )
        # webhook type is EXCLUDED (no WebhookAdapter exists — verdict §1).
        ok, detail = classify_user_origin("hooky:3", registry.get)
        assert (ok, detail) == (False, "source-type-not-chat:'webhook'")
        # non-chat id, non-chat type.
        assert is_user_origin_source("plain-scheduler:4", registry.get) is False

    def test_unregistered_id_fails_closed(self) -> None:
        registry = self._registry({"my-discord-bot": self._adapter("discord")})
        ok, detail = classify_user_origin("totally-unknown:1:2", registry.get)
        assert (ok, detail) == (False, "unregistered")
        # Deregistered mid-session (adapter removed from the table): same.
        registry._t.pop("my-discord-bot")
        ok, detail = classify_user_origin("my-discord-bot:9", registry.get)
        assert (ok, detail) == (False, "unregistered")

    def test_registry_unavailable_and_raising_fail_closed(self) -> None:
        # No registry at all (bootstrap window / bare manager): only 'api'.
        assert classify_user_origin("discord:1", None) == (
            False,
            "registry-unavailable",
        )

        class _Boom:
            def get(self, source_id: str) -> Any:
                raise RuntimeError("registry wedged")

        ok, detail = classify_user_origin("discord:1", _Boom().get)
        assert (ok, detail) == (False, "registry-error:RuntimeError")

    def test_detail_token_rendering_is_bounded(self) -> None:
        """MINOR-1 (security review round 1): the ``source-type-not-chat``
        detail token must be BOUNDED — never a raw ``{st_value!r}``, which
        would leak enum class names ("SourceType.discord") and, for
        default-repr pathological objects, memory addresses into gate
        refusal reasons. Strings render value-capped; non-strings render
        their TYPE NAME only."""
        # (a) Non-string source_type: type name only — no class-name path,
        #     no '<... object at 0x...>' address, no repr payload.
        class _Pathological:
            def __repr__(self) -> str:  # would leak an address if rendered
                return "<_Pathological object at 0x7f00deadbeef>"

            __str__ = __repr__

        registry = self._registry({"bot": self._adapter(_Pathological())})
        ok, detail = classify_user_origin("bot:1", registry.get)
        assert ok is False
        assert detail == "source-type-not-chat:_Pathological"
        assert "0x" not in detail and "object at" not in detail

        # (b) A pathologically LONG string value is capped in the token.
        registry = self._registry({"bot": self._adapter("x" * 500)})
        ok, detail = classify_user_origin("bot:2", registry.get)
        assert ok is False
        assert detail == f"source-type-not-chat:{'x' * 40!r}"
        assert len(detail) <= len("source-type-not-chat:") + 42

        # (c) Established short-string tokens stay stable (gate-refusal
        #     compatibility): repr-style, uncapped-needed, distinguishable.
        registry = self._registry({"bot": self._adapter("webhook")})
        ok, detail = classify_user_origin("bot:3", registry.get)
        assert (ok, detail) == (False, "source-type-not-chat:'webhook'")

    # ── reserved internal lanes: absolute fail-closed ────────────────────

    def test_internal_and_spoofed_sources_fail_closed(self) -> None:
        for source in (
            "internal_agent:developer",   # agent-originated enqueue
            "agent:worker-1",             # legacy agent prefix
            "cascade_resume",             # internal resume lane
            "scheduler",                  # scheduled job — not a human
            "internal_invoke_and_wait:1",  # internal invoke lane
            "internal_report:child-1",
            "internal_error_report:child-1",
            "Internal_agent:developer",   # case-spoof
            "internal-agent:developer",   # dash-spoof
            "telegramx:user:1",           # prefix-spoof (no colon after telegram)
            "",                           # empty
            None,                         # absent
        ):
            assert is_user_origin_source(source) is False, source
            # With a registry present the reserved lanes STILL fail closed
            # (belt-and-suspenders: even a mis-registered reserved id).
            registry = self._registry({"agent": self._adapter("discord")})
            assert is_user_origin_source(source, registry.get) is False, source

    def test_misregistered_reserved_id_cannot_arm(self) -> None:
        """Even if an operator registers source_id='agent' with a chat
        type, 'agent:<caller>' (the job-lane override) stays OUTSIDE
        user-origin — is_reserved_source is checked BEFORE the registry."""
        registry = self._registry({"agent": self._adapter("discord")})
        ok, detail = classify_user_origin("agent:ari", registry.get)
        assert (ok, detail) == (False, "reserved-internal")

    # ── display constant accuracy ────────────────────────────────────────

    def test_frozen_chat_type_set(self) -> None:
        assert USER_ORIGIN_CHAT_SOURCE_TYPES == frozenset(
            {"telegram", "slack", "discord", "whatsapp"}
        )

    def test_display_names_the_real_rule(self) -> None:
        display = user_origin_sources_display()
        assert '"api"' in display
        for st in sorted(USER_ORIGIN_CHAT_SOURCE_TYPES):
            assert st in display, display
        assert "webhook" in display  # the exclusion is stated, not hidden

    # ── stamp-site integration (REAL manager method) ─────────────────────

    def test_stamp_site_never_stamps_for_spoofed_origin(self) -> None:
        """The REAL stamp site (manager.stamp_user_origin_window): a
        non-user-origin source must NOT stamp a window — and must CLEAR any
        earlier window (per-turn semantics: an agent-originated turn never
        inherits a prior turn's user authorization)."""
        from daemon.manager import InstanceManager

        harness = object.__new__(InstanceManager)  # skip heavy __init__
        harness._user_origin_windows = {}

        # Whitelisted source stamps.
        InstanceManager.stamp_user_origin_window(harness, "inst-1", "api", "m-1")
        assert "inst-1" in harness._user_origin_windows
        assert harness._user_origin_windows["inst-1"]["source"] == "api"
        # Contract bridge to the gate's expectations (system_upgrade reads
        # these window keys in daemon/tools/upgrade_tools.py): a rename on
        # either side of the stamp↔gate contract fails loudly HERE.
        assert set(harness._user_origin_windows["inst-1"]) >= {
            "source", "message_id", "expires_at",
        }

        # Spoofed/internal sources: no NEW window …
        InstanceManager.stamp_user_origin_window(harness, "inst-2", "internal_agent:worker", "m-2")
        assert "inst-2" not in harness._user_origin_windows
        InstanceManager.stamp_user_origin_window(harness, "inst-3", "scheduler", "m-3")
        assert "inst-3" not in harness._user_origin_windows
        InstanceManager.stamp_user_origin_window(harness, "inst-4", "cascade_resume", "m-4")
        assert "inst-4" not in harness._user_origin_windows
        # … and an EXISTING window is cleared (stale authorization never
        # survives an agent-originated follow-up turn).
        InstanceManager.stamp_user_origin_window(harness, "inst-1", "agent:worker", "m-5")
        assert "inst-1" not in harness._user_origin_windows

    def test_stamp_site_registry_backed_classification(self) -> None:
        """The REAL stamp site with a REAL-shaped registry fixture: the
        live-defect source string ('my-discord-bot:<uid>:<cid>', verdict
        §1) now STAMPS; an unregistered id CLEARS; and every observation —
        stamped or cleared — is recorded in ``_user_origin_last_stamp``
        with the classifier's detail token (W1 hardening: the gate refusal
        names the observed source)."""
        from daemon.manager import InstanceManager
        from daemon.models.source import SourceType

        registry = self._registry(
            {"my-discord-bot": self._adapter(SourceType.discord)}
        )
        harness = object.__new__(InstanceManager)  # skip heavy __init__
        harness._user_origin_windows = {}
        harness._user_origin_last_stamp = {}
        harness.source_registry = registry

        # (i) arbitrary-id registered chat source STAMPS (the live defect).
        src = "my-discord-bot:1536944374972416070:1536944376125587492"
        InstanceManager.stamp_user_origin_window(harness, "inst-9", src, "m-9")
        assert harness._user_origin_windows["inst-9"]["source"] == src
        last = harness._user_origin_last_stamp["inst-9"]
        assert last["source"] == src
        assert last["stamped"] is True
        assert last["detail"] == "registered-chat:discord"

        # (ii) unregistered id CLEARS the window (and records why).
        InstanceManager.stamp_user_origin_window(harness, "inst-9", "ghost:1", "m-10")
        assert "inst-9" not in harness._user_origin_windows
        last = harness._user_origin_last_stamp["inst-9"]
        assert last["source"] == "ghost:1"
        assert last["stamped"] is False
        assert last["detail"] == "unregistered"

    def test_stamp_site_registry_fault_fails_closed(self) -> None:
        """A raising registry must never break dispatch NOR leave a window
        behind (fail-closed — verdict §4 point 4)."""
        from daemon.manager import InstanceManager

        class _BoomRegistry:
            def get(self, source_id: str) -> Any:
                raise RuntimeError("registry wedged")

        harness = object.__new__(InstanceManager)
        harness._user_origin_windows = {"inst-b": {"source": "api"}}
        harness._user_origin_last_stamp = {}
        harness.source_registry = _BoomRegistry()
        InstanceManager.stamp_user_origin_window(harness, "inst-b", "discord:1", "m-b")
        assert "inst-b" not in harness._user_origin_windows
        assert harness._user_origin_last_stamp["inst-b"]["stamped"] is False
        assert harness._user_origin_last_stamp["inst-b"]["detail"] == (
            "registry-error:RuntimeError"
        )

    async def test_m2_seam_nonsilent_none_source_clears_window(self) -> None:
        """M2 (P2.2 fix pass 2026-08-23; seam test added P2.3 B3.5
        MINOR-A): a NON-silent dispatch with ``message_source=None``
        CLEARS the user-origin window via the REAL dispatch funnel —
        ``InstanceManager._process_message_with_tracking`` calls the real
        stamp site at its top, and the stamp treats None as
        non-whitelisted/clearing. A source-less agent-authored turn must
        never inherit a prior turn's user authorization (fail-closed).
        Silent resume remains the ONLY skip: no message is injected, so
        the window keeps the original turn's."""
        from daemon.manager import InstanceManager

        harness = object.__new__(InstanceManager)  # skip heavy __init__
        harness._user_origin_windows = {}
        delegations: list[dict] = []

        class _MessagingStub:
            async def _process_message_with_tracking(self, **kwargs):
                delegations.append(kwargs)
                return "MessageResult-stub"

        harness._messaging_service = _MessagingStub()

        # Genuine user turn stamps the window.
        harness.stamp_user_origin_window("inst-1", "api", "m-1")
        assert "inst-1" in harness._user_origin_windows

        # (a) NON-silent + message_source=None → the REAL funnel clears it.
        await harness._process_message_with_tracking(
            instance_id="inst-1",
            message="agent-authored turn with no source",
            message_id="m-2",
            message_source=None,
            silent=False,
        )
        assert delegations, "the funnel must still delegate to the messaging service"
        assert "inst-1" not in harness._user_origin_windows, (
            "M2: a non-silent source=None dispatch must CLEAR the window "
            "via the real stamp site"
        )

        # (b) Silent resume is the only skip — the window survives.
        harness.stamp_user_origin_window("inst-1", "api", "m-3")
        await harness._process_message_with_tracking(
            instance_id="inst-1",
            message="",
            message_id="m-4",
            message_source=None,
            silent=True,
        )
        assert "inst-1" in harness._user_origin_windows
        assert harness._user_origin_windows["inst-1"]["message_id"] == "m-3"


# ── N4 (P2.2 fix pass 2026-08-23) — _json_escape control-char hardening ──────


class TestJsonEscapeControlChars:
    """lib.sh ``_json_escape`` escapes EVERY control char < 0x20 (plus
    DEL 0x7F — NIT-D, P2.3 B3.5) as a
    standard ``\\u00XX`` escape — and passes NON-ASCII (é, curly quotes,
    CJK) through raw: bash 3.2 ``printf '%d'`` yields SIGNED bytes, so a
    bare ``-lt 32`` guard dragged every char >= 0x80 into the escape
    branch (\\uffffff… — silently accepted by lenient readers). Before
    N4 only \\n/\\t/\\r were handled — a raw \\x1f/\\x0b/\\x1b inside an
    LLM-controlled ``--reason`` wrote INVALID JSON for every strict
    reader even though lib.sh's own crude extractor tolerated it.
    Journal integrity is load-bearing."""

    def test_direct_escape_output(self, install: Path) -> None:
        """The escaper itself: control chars → \\u00XX; printables, classic
        escapes, and NON-ASCII (F1: bash 3.2 signed bytes — high UTF-8
        bytes must pass through RAW, never into the \\u00XX branch)
        untouched."""
        rc = _bash_lib(
            install,
            'printf \'%s\' "$(_json_escape "$(printf \'a\\033b\\037c\\013d\\ne\\\\f\\"g h\\303\\251\\342\\200\\234q\\342\\200\\235\\344\\270\\255z\')")"',
        )
        assert rc.returncode == 0, rc.stderr
        # Exact byte output — high UTF-8 bytes survive verbatim:
        # é=\u00e9 “=\u201c ”=\u201d 中=\u4e2d.
        assert rc.stdout == 'a\\u001bb\\u001fc\\u000bd\\ne\\\\f\\"g h\u00e9\u201cq\u201d\u4e2dz', repr(rc.stdout)

    def test_del_0x7f_escaped(self, install: Path) -> None:
        """NIT-D (P2.2 tidy cycle-3, closed P2.3 B3.5): DEL (0x7F) — the
        one control char >= 0x20 — escapes as \\u007f, same \\u00XX form
        as the < 0x20 family."""
        rc = _bash_lib(
            install,
            'printf \'%s\' "$(_json_escape "$(printf \'x\\177y\')")"',
        )
        assert rc.returncode == 0, rc.stderr
        assert rc.stdout == 'x\\u007fy', repr(rc.stdout)

    def test_hostile_reason_detail_journal_stays_parseable(self, install: Path) -> None:
        """End-to-end at the real writer: ``journal_history_append`` with
        a hostile detail (newlines + ESC + US + VT + non-ASCII é/“”/CJK —
        the shape an LLM-controlled --reason produces) writes a journal
        that lib.sh still reads (rc 0) AND python json.loads parses, with
        the detail round-tripping EXACTLY — decoded equality, not just
        parseability: F1's signed-char bug had lenient readers ACCEPT a
        silently-corrupted \\uffffff… escape, and exact round-trip is the
        only assertion that catches silent corruption."""
        rc = _bash_lib(
            install,
            'detail="$(printf \'line1\\nline2\\033ESC\\037US\\013VT caf\\303\\251 \\342\\200\\234quotes\\342\\200\\235 \\344\\270\\255 end\')"\n'
            'journal_history_append restart "reason: $detail"\n'
            'journal_read >/dev/null\n'
            'echo LIBSH_PARSE_RC=$?\n',
        )
        assert rc.returncode == 0, rc.stderr
        assert "LIBSH_PARSE_RC=0" in rc.stdout
        # The strict reader: raw control bytes would make json.loads fail.
        data = json.loads(uj.journal_path(install).read_bytes())
        detail = data["history"][-1]["detail"]
        assert detail == "reason: line1\nline2\x1bESC\x1fUS\x0bVT caf\u00e9 \u201cquotes\u201d \u4e2d end", repr(detail)


# ══════════════════════════════════════════════════════════════════════════
# D1 (2026-11-11): the ONE stale-txn reclaim predicate + the claim-before-
# adopt disposal. The 2026-11-11 starvation had THREE disagreeing
# mechanisms (the tool busy-check refused forever, the daemon-side sweep
# never disposed, only the shell preflight cleared). The shell lane's comp3
# FAST PATH rule is the reference: heartbeat-stale AND owner-dead ⇒
# reclaimable; a live owner OR a fresh heartbeat ⇒ refuse (fail-closed).
# ══════════════════════════════════════════════════════════════════════════
class TestStaleTxnReclaim:
    """The shared predicate (``txn_is_reclaimable``) + the claim-before-
    adopt disposal (``reclaim_stale_txn``).

    MIRROR of scripts/upgrade/lib.sh: ``_txn_heartbeat_stale`` (:2354),
    ``_txn_owner_dead`` (:2372) and the comp3 FAST PATH in
    ``adopt_stale_txn`` (:7182). The shell lane stays the reference — these
    pins freeze the python mirror of it, cell by cell.
    """

    @staticmethod
    def _txn(
        *,
        owner_pid: int | None,
        hb_age_s: int | None,
        kind: str = "promote",
        flipped: bool = False,
        target: str = "1.2.3",
        started_at: str | None = None,
        run_id: str | None = None,
    ) -> dict[str, Any]:
        """A synthetic ``in_flight`` txn in the SHELL's shape (lib.sh
        ``journal_open_txn``: kind/target/started_at/flipped/owner_pid/
        last_heartbeat). ``hb_age_s=None`` ⇒ NO heartbeat field at all."""
        txn: dict[str, Any] = {
            "kind": kind,
            "target": target,
            "started_at": started_at or uj.now_iso(),
            "flipped": flipped,
        }
        if owner_pid is not None:
            txn["owner_pid"] = owner_pid
        if hb_age_s is not None:
            txn["last_heartbeat"] = int(time.time()) - hb_age_s
        if run_id is not None:
            txn["run_id"] = run_id
        return txn

    # ── the predicate (cell-by-cell mirror of lib.sh) ──────────────────────

    def test_dead_owner_and_stale_heartbeat_is_reclaimable(self) -> None:
        """The FAST-PATH cell: owner dead + heartbeat stale ⇒ reclaimable."""
        txn = self._txn(owner_pid=_dead_pid(), hb_age_s=900)
        ok, reason = uj.txn_is_reclaimable(txn)
        assert ok is True, reason
        assert reason == "heartbeat-stale+owner-dead"

    def test_live_owner_is_never_reclaimable(self) -> None:
        """A LIVE owner blocks the reclaim even with a stale heartbeat — the
        fail-closed direction (never trample a live owner)."""
        txn = self._txn(owner_pid=os.getpid(), hb_age_s=900)
        ok, reason = uj.txn_is_reclaimable(txn)
        assert ok is False
        assert reason == "owner-alive"

    def test_fresh_heartbeat_is_never_reclaimable(self) -> None:
        """A FRESH heartbeat blocks the reclaim regardless of the owner state
        (the shell's conservative reading: a fresh txn may be about to write).
        A dead owner + a fresh heartbeat is still NOT reclaimable."""
        txn = self._txn(owner_pid=_dead_pid(), hb_age_s=5)
        ok, reason = uj.txn_is_reclaimable(txn)
        assert ok is False
        assert reason == "heartbeat-fresh"

    def test_missing_heartbeat_counts_as_stale(self) -> None:
        """Shell-identical: an ABSENT heartbeat ⇒ stale (a live txn is always
        heartbeat-written by journal_open_txn, so an absent value means a
        hand-edited or legacy journal — the liveness dimension owns it)."""
        txn = self._txn(owner_pid=_dead_pid(), hb_age_s=None)
        ok, reason = uj.txn_is_reclaimable(txn)
        assert ok is True, reason

    def test_missing_owner_counts_as_dead(self) -> None:
        """Shell-identical: an ABSENT/garbage owner_pid ⇒ dead (unverifiable)."""
        txn = self._txn(owner_pid=None, hb_age_s=900)
        ok, reason = uj.txn_is_reclaimable(txn)
        assert ok is True, reason

    def test_garbage_owner_counts_as_dead(self) -> None:
        txn = self._txn(owner_pid=0, hb_age_s=900)
        ok, _reason = uj.txn_is_reclaimable(txn)
        assert ok is True

    def test_no_in_flight_is_not_reclaimable(self) -> None:
        ok, reason = uj.txn_is_reclaimable(None)
        assert ok is False
        assert reason == "no-in-flight"

    def test_shell_heartbeat_stale_matches_python(self) -> None:
        """WS9a (D2a pass-A follow-up, 2026-11-11): the shell's
        HEARTBEAT_STALE_S (lib.sh:372, consumed by _txn_heartbeat_stale + the
        launcher's comp3) and the python's TXN_HEARTBEAT_STALE_S (the single
        reclaim mechanism) MUST be the SAME number — one mechanism, no drift."""
        import re

        src = LIB_SH.read_text(encoding="utf-8")
        m = re.search(r"(?m)^HEARTBEAT_STALE_S=(\d+)\s*$", src)
        assert m is not None, "HEARTBEAT_STALE_S literal not found in lib.sh"
        assert int(m.group(1)) == uj.TXN_HEARTBEAT_STALE_S, (
            f"shell HEARTBEAT_STALE_S={m.group(1)} != python "
            f"TXN_HEARTBEAT_STALE_S={uj.TXN_HEARTBEAT_STALE_S} — the reclaim "
            "mechanism must not drift across twins"
        )

    # ── the disposal (claim-before-adopt) ────────────────────────────────

    def test_reclaim_clears_orphaned_txn_and_journals_sweep(
        self, install: Path
    ) -> None:
        """The orphaned pre-flip txn is DISPOSED: in_flight cleared, a 'sweep'
        history row journaled (the shell's event name for this branch), the
        pipeline lock released, and the pending_op of the SAME run closed."""
        run_id = "r-d1-orphan"
        uj.journal_update_field(
            install,
            "in_flight",
            self._txn(
                owner_pid=_dead_pid(),
                hb_age_s=900,
                target="1.2.3",
                run_id=run_id,
            ),
        )
        uj.write_pending_op(
            install,
            PendingOp(
                run_id=run_id,
                kind="promote",
                env="demo",
                target="1.2.3",
                owner_pid=_dead_pid(),
                owner_kind="executor",
            ),
        )
        note = uj.reclaim_stale_txn(install, actor="test")
        assert note is not None and "reclaimed" in note
        data = journal_read(install)
        assert data.get("in_flight") is None, "the orphaned txn must be cleared"
        assert uj.read_pending_op(install) is None, (
            "the pending_op of the SAME run must be closed with its txn"
        )
        assert uj.lock_run_id(install) is None, (
            "the pipeline lock must be free again (the arm may proceed)"
        )
        events = [e["event"] for e in data["history"]]
        assert "sweep" in events, "the disposal must be journaled as 'sweep'"

    def test_reclaim_leaves_a_live_txn_untouched(self, install: Path) -> None:
        """A LIVE txn is never disposed (no silent double-promote window)."""
        txn = self._txn(owner_pid=os.getpid(), hb_age_s=900)
        uj.journal_update_field(install, "in_flight", txn)
        assert uj.reclaim_stale_txn(install, actor="test") is None
        data = journal_read(install)
        assert data.get("in_flight") == txn, "a live txn must be untouched"
        assert [e["event"] for e in data["history"]] == []

    def test_reclaim_leaves_a_fresh_heartbeat_txn_untouched(
        self, install: Path
    ) -> None:
        """Fresh heartbeat (dead owner) ⇒ untouched — the conservative
        reading, mirrored from the shell."""
        txn = self._txn(owner_pid=_dead_pid(), hb_age_s=5)
        uj.journal_update_field(install, "in_flight", txn)
        assert uj.reclaim_stale_txn(install, actor="test") is None
        assert journal_read(install).get("in_flight") == txn

    def test_reclaim_leaves_a_flipped_txn_untouched(self, install: Path) -> None:
        """A FLIPPED txn is mid-ceremony: its recovery (rollback/quarantine,
        or the serving-green commit) belongs to the adopt ceremony and the
        serving-green closer lane — NOT to a bare clear."""
        txn = self._txn(owner_pid=_dead_pid(), hb_age_s=900, flipped=True)
        uj.journal_update_field(install, "in_flight", txn)
        assert uj.reclaim_stale_txn(install, actor="test") is None
        assert journal_read(install).get("in_flight") == txn

    def test_reclaim_leaves_a_dead_restart_txn_untouched(self, install: Path) -> None:
        """WS9b (D2a, 2026-11-11): kind=restart is SELF-COMPLETING — the
        restart.sh lane / daemon boot sweep owns it (D-FA4.3 / R-SR13). Even a
        DEAD-owner restart txn (which would otherwise satisfy the reclaim
        predicate) is left untouched; only a pre-flip PROMOTE txn is cleared
        by this lane."""
        txn = self._txn(owner_pid=_dead_pid(), hb_age_s=900, kind="restart")
        # sanity: the predicate alone would call it reclaimable
        assert uj.txn_is_reclaimable(txn)[0] is True
        uj.journal_update_field(install, "in_flight", txn)
        assert uj.reclaim_stale_txn(install, actor="test") is None
        assert journal_read(install).get("in_flight") == txn

    def test_reclaim_refuses_when_a_live_owner_holds_the_lock(
        self, install: Path
    ) -> None:
        """CLAIM-BEFORE-ADOPT: the claim is the pipeline lock. A LIVE owner
        holding it ⇒ the claim fails ⇒ NOTHING is disposed (fail-closed) —
        a second arm can never clear a txn under a live holder."""
        acquired, _busy = uj.lock_acquire(install, "r-live-holder")
        assert acquired
        txn = self._txn(owner_pid=_dead_pid(), hb_age_s=900)
        uj.journal_update_field(install, "in_flight", txn)
        assert uj.reclaim_stale_txn(install, actor="test") is None
        assert journal_read(install).get("in_flight") == txn
        assert uj.lock_run_id(install) == "r-live-holder", (
            "the live holder's lock must survive the refused reclaim"
        )

    def test_reclaim_does_not_clear_a_txn_replaced_under_the_claim(
        self, install: Path, monkeypatch
    ) -> None:
        """THE RACE CLOSE: the reclaim re-reads the journal UNDER the claim
        and requires the SAME txn identity. A concurrent armer that replaced
        the txn wins — the reclaim clears NOTHING (the arm's own lock
        acquisition is the final arbiter)."""
        original = self._txn(
            owner_pid=_dead_pid(), hb_age_s=900, target="1.2.3", run_id="r-old"
        )
        uj.journal_update_field(install, "in_flight", original)
        real_read = uj.journal_read
        calls = {"n": 0}

        def _swapping_read(install_dir: Path) -> dict[str, Any]:
            calls["n"] += 1
            data = real_read(install_dir)
            if calls["n"] >= 2:
                # The second read (under the claim) sees a DIFFERENT txn —
                # and a DIFFERENT-BUT-STILL-RECLAIMABLE one (dead owner +
                # stale heartbeat): only the IDENTITY check can stop the
                # clear. A merely-live txn would be stopped by the second
                # predicate evaluation instead — that would make this pin
                # pass for the wrong reason (a non-isolating pin).
                data = dict(data)
                data["in_flight"] = self._txn(
                    owner_pid=_dead_pid(),
                    hb_age_s=900,
                    target="9.9.9",
                    run_id="r-new",
                )
            return data

        monkeypatch.setattr(uj, "journal_read", _swapping_read)
        assert uj.reclaim_stale_txn(install, actor="test") is None
        monkeypatch.undo()
        assert journal_read(install).get("in_flight") == original, (
            "the replaced txn must NOT be cleared by the stale judgement"
        )

    def test_reclaim_keeps_a_foreign_pending_op(self, install: Path) -> None:
        """The pending_op tie-in rule: an op that cannot be PROVEN to be the
        dead run's op is never cleared (the txn's clearance still unblocks
        it via the existing expiry closure)."""
        uj.journal_update_field(
            install,
            "in_flight",
            self._txn(owner_pid=_dead_pid(), hb_age_s=900, target="1.2.3"),
        )
        uj.write_pending_op(
            install,
            PendingOp(
                run_id="r-foreign",
                kind="promote",
                env="demo",
                target="1.2.3",
                owner_pid=os.getpid(),   # a LIVE owner — not the dead run
                owner_kind="tool-arm",
            ),
        )
        note = uj.reclaim_stale_txn(install, actor="test")
        assert note is not None and "reclaimed" in note
        assert journal_read(install).get("in_flight") is None
        assert uj.read_pending_op(install) is not None, (
            "a foreign pending_op must survive the reclaim"
        )


# ══════════════════════════════════════════════════════════════════════════
# W2 (2026-11-11): the stop-script SIBLING probe in the restart/rollback
# executors — self-contained bash, no lib.sh dependency (both files must
# work standalone), refusing BEFORE any lock/txn/stop.
# ══════════════════════════════════════════════════════════════════════════
class TestStopScriptSiblingProbe:
    """The shell probes (scripts/upgrade/restart.sh + rollback.sh) refuse
    EARLY when the stop-script sibling the stop step would resolve is
    missing or not executable — the v0.29.16 2026-11-11 rc=127 halt class.

    HERMETIC: a tmp scripts tree (copied from the repo), a tmp install dir,
    a fake HOME, the sandbox env — nothing live is touched. The control leg
    (sibling present + executable) proves the probe is the DISCRIMINATOR,
    not an incidental refusal.
    """

    @staticmethod
    def _tree(tmp_path: Path) -> tuple[Path, Path]:
        """A tmp scripts tree WITHOUT the stop-script sibling + a tmp
        install dir. Returns (scripts_dir, install_dir)."""
        scripts = tmp_path / "scripts"
        (scripts / "upgrade").mkdir(parents=True)
        for name in ("lib.sh", "restart.sh", "rollback.sh"):
            src = REPO_ROOT / "scripts" / "upgrade" / name
            (scripts / "upgrade" / name).write_text(
                src.read_text(encoding="utf-8"), encoding="utf-8"
            )
        install = tmp_path / "install"
        (install / "releases" / "1.2.3").mkdir(parents=True)
        (install / "releases" / "1.2.3" / "manifest.json").write_text(
            json.dumps({"version": "1.2.3", "rollback_safe": True}),
            encoding="utf-8",
        )
        (tmp_path / "fake-home").mkdir()
        return scripts, install

    @staticmethod
    def _run(scripts: Path, install: Path, home: Path, script: str, *args: str):
        env = {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "HOME": str(home),
            "GOMODCACHE": "/home/nea/go/pkg/mod",
            "GOCACHE": "/home/nea/.cache/go-build",
            "INSTALL_DIR": str(install),
            "PORT": "8399",
            "POSTGRES_DB": "test_db",
            "ENSEMBLE_SELF_ENV": "sandbox",
        }
        return subprocess.run(
            ["bash", str(scripts / "upgrade" / script), "sandbox", *args],
            capture_output=True,
            text=True,
            timeout=120,
            env=env,
            cwd=str(scripts.parent),
        )

    def test_restart_refuses_when_the_sibling_is_missing(self, tmp_path: Path) -> None:
        scripts, install = self._tree(tmp_path)
        home = tmp_path / "fake-home"
        proc = self._run(scripts, install, home, "restart.sh", "--run-id", "r-probe")
        assert proc.returncode == 78, (proc.returncode, proc.stdout, proc.stderr)
        assert "stop-script sibling not usable" in (proc.stdout + proc.stderr), (
            f"the probe must name the condition: {proc.stdout}{proc.stderr}"
        )
        assert "stop-ensemble.sh" in (proc.stdout + proc.stderr)
        # BEFORE any lock/txn/stop: no lock, no journal txn.
        assert not (install / "releases" / "rollback.lock.d").exists(), (
            "the probe must refuse BEFORE the lock is taken"
        )

    def test_rollback_refuses_when_the_sibling_is_missing(self, tmp_path: Path) -> None:
        scripts, install = self._tree(tmp_path)
        home = tmp_path / "fake-home"
        proc = self._run(scripts, install, home, "rollback.sh", "--to", "1.2.3")
        assert proc.returncode == 78, (proc.returncode, proc.stdout, proc.stderr)
        assert "stop-script sibling not usable" in (proc.stdout + proc.stderr), (
            f"the probe must name the condition: {proc.stdout}{proc.stderr}"
        )
        assert not (install / "releases" / "rollback.lock.d").exists(), (
            "the probe must refuse BEFORE the lock is taken"
        )

    def test_restart_refuses_when_the_sibling_is_not_executable(
        self, tmp_path: Path
    ) -> None:
        """The exec-bit half (conservative hardening: every consumer invokes
        `bash stop-ensemble.sh`; lib.sh itself only tests -f)."""
        scripts, install = self._tree(tmp_path)
        sibling = scripts / "stop-ensemble.sh"
        sibling.write_text("#!/usr/bin/env bash\n", encoding="utf-8")
        sibling.chmod(0o644)
        home = tmp_path / "fake-home"
        proc = self._run(scripts, install, home, "restart.sh", "--run-id", "r-probe")
        assert proc.returncode == 78, (proc.returncode, proc.stdout, proc.stderr)
        assert "stop-script sibling not usable" in (proc.stdout + proc.stderr)

    def test_control_leg_sibling_present_passes_the_probe(self, tmp_path: Path) -> None:
        """NON-VACUITY: with the sibling present + executable the probe does
        NOT fire — the script proceeds past it (its own preflight may still
        refuse for an unrelated reason; the probe's message must be
        ABSENT)."""
        scripts, install = self._tree(tmp_path)
        sibling = scripts / "stop-ensemble.sh"
        sibling.write_text(
            "#!/usr/bin/env bash\n# fixture (never executed)\n", encoding="utf-8"
        )
        sibling.chmod(0o755)
        home = tmp_path / "fake-home"
        proc = self._run(scripts, install, home, "restart.sh", "--run-id", "r-probe")
        assert "stop-script sibling not usable" not in (proc.stdout + proc.stderr), (
            f"the probe must NOT fire when the sibling is usable: "
            f"{proc.stdout}{proc.stderr}"
        )


# ══════════════════════════════════════════════════════════════════════════
# The shared verdict vocabulary (plan §3.1) — the python lane's token
# surface: the five tokens, the P1–P5 precedence table, the longest-valid-
# prefix read and the trailing-bytes class.
#
# The TOKEN — not the exit code — is the cross-family parity surface, so the
# pins below assert TOKEN equality between the shell helper
# (scripts/upgrade/journal_read.py) and the daemon lane
# (daemon/tools/upgrade_journal.py) for the SAME bytes.
# ══════════════════════════════════════════════════════════════════════════

JOURNAL_READ_HELPER = REPO_ROOT / "scripts" / "upgrade" / "journal_read.py"
JOURNAL_SPLICE_HELPER = REPO_ROOT / "scripts" / "upgrade" / "journal_splice.py"
JOURNAL_FIXTURES = REPO_ROOT / "tests" / "fixtures" / "journal"

# The five shared tokens (plan §3.1) — exact strings, the cross-family
# parity surface.
VERDICT_TOKENS = (
    "ok",
    "ok-with-trailing-bytes",
    "truncated",
    "unbalanced",
    "unavailable",
)

# The tear classes of plan §5.2 — the python family's column.
#   T1 truncated ............ cut the document at byte N
#   T2 balanced trailing .... append `, {row}]` after the root close
#   T3 unbalanced trailing .. append `}` (or `]`) only
#   T4 head-of-newer ........ append the first M bytes of a newer document
#   T5 NUL byte ............. inject a NUL at byte N
#   T6 split UTF-8 ......... cut inside a multi-byte sequence
#   T7 valid ................ a complete document + a trailing newline
#   T8 EOF-in-a-string ..... the string's closing quote is removed


def _helper_verdict(path: Path) -> tuple[str, int, bytes]:
    """The helper's ``verdict`` verb -> (token, rc, raw stdout bytes)."""
    proc = subprocess.run(
        [sys.executable, str(JOURNAL_READ_HELPER), "verdict", str(path)],
        capture_output=True,
        timeout=30,
    )
    return proc.stdout.decode("utf-8").strip(), proc.returncode, proc.stdout


def _helper_verify(path: Path) -> tuple[int, bytes, str]:
    """The helper's ``verify`` verb -> (rc, stdout bytes, stderr)."""
    proc = subprocess.run(
        [sys.executable, str(JOURNAL_READ_HELPER), "verify", str(path)],
        capture_output=True,
        timeout=30,
    )
    return proc.returncode, proc.stdout, proc.stderr.decode("utf-8", "replace")


def _daemon_verdict(tmp_path: Path, payload: bytes) -> str:
    """The daemon lane's verdict for the same bytes."""
    inst = tmp_path / "daemon-install"
    (inst / "releases").mkdir(parents=True, exist_ok=True)
    (inst / "releases" / "state.json").write_bytes(payload)
    return uj.journal_verdict(inst)


def _write(tmp_path: Path, name: str, payload: bytes) -> Path:
    p = tmp_path / name
    p.write_bytes(payload)
    return p


class TestVerdictVocabulary:
    """The five tokens, their meanings and their rc mapping."""

    def test_the_five_tokens_are_exactly_the_shared_vocabulary(self) -> None:
        assert uj.JOURNAL_VERDICT_TOKENS == VERDICT_TOKENS
        assert set(uj.JOURNAL_VERDICT_TOKENS) == {
            "ok",
            "ok-with-trailing-bytes",
            "truncated",
            "unbalanced",
            "unavailable",
        }

    def test_helper_and_daemon_agree_on_the_vocabulary(self) -> None:
        """The two python copies of the machinery expose the SAME tokens."""
        sys.path.insert(0, str(JOURNAL_READ_HELPER.parent))
        try:
            import journal_read as helper_mod  # noqa: PLC0415
        finally:
            sys.path.pop(0)
        assert helper_mod.VERDICT_TOKENS == uj.JOURNAL_VERDICT_TOKENS

    def test_precedence_p1_absent_is_unavailable(self, tmp_path: Path) -> None:
        """P1 — no document could be obtained => the verdict is UNKNOWN."""
        missing = tmp_path / "nope.json"
        token, rc, out = _helper_verdict(missing)
        assert token == "unavailable"
        assert rc == 2, "unavailable is not a content verdict => rc 2"
        assert out == b"unavailable\n"
        # the daemon lane: absent journal => unavailable, NEVER an exception
        inst = tmp_path / "absent-install"
        (inst / "releases").mkdir(parents=True)
        assert uj.journal_verdict(inst) == "unavailable"

    def test_precedence_p2_complete_parse_is_ok(self, tmp_path: Path) -> None:
        p = _write(tmp_path, "ok.json", b'{"current":null,"history":[]}')
        token, rc, out = _helper_verdict(p)
        assert token == "ok"
        assert rc == 0
        assert out == b"ok\n"
        assert _daemon_verdict(tmp_path, b'{"current":null,"history":[]}') == "ok"

    def test_precedence_p2_trailing_bytes_class(self, tmp_path: Path) -> None:
        """P2 with trailing bytes => ok-with-trailing-bytes (+ a loud report)."""
        p = _write(tmp_path, "trailing.json", b'{"a":1}}')
        token, rc, out = _helper_verdict(p)
        assert token == "ok-with-trailing-bytes"
        assert rc == 0
        assert out == b"ok-with-trailing-bytes\n"
        # R-4: the trailing bytes are REPORTED (count + first/last).
        _rc, _out, err = _helper_verify(p)
        assert "TRAILING BYTES" in err
        assert "1 byte(s)" in err
        assert "first=0x7d" in err and "last=0x7d" in err
        assert _daemon_verdict(tmp_path, b'{"a":1}}') == "ok-with-trailing-bytes"

    def test_precedence_p3_eof_inside_a_string_is_truncated(
        self, tmp_path: Path
    ) -> None:
        """P3 — EOF while inside a string literal => truncated, BY RULE."""
        p = _write(tmp_path, "eof-string.json", b'{"a":"x')
        token, rc, out = _helper_verdict(p)
        assert token == "truncated"
        assert rc == 0, "truncated IS a content verdict (rc 0 on the token surface)"
        assert out == b"truncated\n"
        assert _daemon_verdict(tmp_path, b'{"a":"x') == "truncated"

    def test_precedence_p4_structural_imbalance_is_unbalanced(
        self, tmp_path: Path
    ) -> None:
        """P4 — no complete parse + a string-aware imbalance => unbalanced."""
        p = _write(tmp_path, "unbalanced.json", b'{"a":1')
        token, _rc, _out = _helper_verdict(p)
        assert token == "unbalanced"
        assert _daemon_verdict(tmp_path, b'{"a":1') == "unbalanced"

    def test_precedence_p5_balanced_but_not_a_document_is_truncated(
        self, tmp_path: Path
    ) -> None:
        """P5 — no complete parse, structurally balanced, not a document."""
        p = _write(tmp_path, "not-a-document.json", b"{'a':1}")
        token, _rc, _out = _helper_verdict(p)
        assert token == "truncated"
        assert _daemon_verdict(tmp_path, b"{'a':1}") == "truncated"

    def test_longest_valid_prefix_never_scans_backwards(self, tmp_path: Path) -> None:
        """`{"a":1,}` must NOT become a trailing-bytes verdict on the `1`."""
        p = _write(tmp_path, "trailing-comma.json", b'{"a":1,}')
        token, _rc, _out = _helper_verdict(p)
        assert token == "truncated", (
            "a backwards scan would report the nested `1` as a trailing-bytes "
            "verdict — a torn document must never masquerade as a complete one"
        )
        assert _daemon_verdict(tmp_path, b'{"a":1,}') == "truncated"

    def test_invalid_utf8_is_a_content_verdict_not_a_refusal(
        self, tmp_path: Path
    ) -> None:
        """C2/C3 — the parse is byte-tolerant (corpus row 11-invalid-utf8)."""
        payload = b'{"a":"\xff\xfe"}'
        p = _write(tmp_path, "invalid-utf8.json", payload)
        token, rc, _out = _helper_verdict(p)
        assert token == "ok", "bash tolerates invalid UTF-8; a naive json.loads would refuse it"
        assert rc == 0
        assert _daemon_verdict(tmp_path, payload) == "ok"

    def test_a_single_trailing_newline_is_not_trailing_bytes(
        self, tmp_path: Path
    ) -> None:
        """T7 — the processed-bytes domain strips the trailing newline."""
        p = _write(tmp_path, "newline.json", b'{"a":1}\n')
        token, _rc, _out = _helper_verdict(p)
        assert token == "ok"
        assert _daemon_verdict(tmp_path, b'{"a":1}\n') == "ok"


class TestVerdictRcMapping:
    """R-3 — the `verify` rc tracks the token; the token is the parity surface."""

    def test_verify_rc_zero_for_ok_and_trailing_bytes(self, tmp_path: Path) -> None:
        ok = _write(tmp_path, "ok.json", b'{"a":1}')
        rc, out, err = _helper_verify(ok)
        assert rc == 0
        assert out == b'{"a":1}'
        assert err == ""
        trailing = _write(tmp_path, "trailing.json", b'{"a":1}}')
        rc, out, err = _helper_verify(trailing)
        assert rc == 0
        assert out == b'{"a":1}}', "the stdout contract is unchanged (the processed bytes)"
        assert "TRAILING BYTES" in err, "the trailing class is LOUD"

    def test_verify_rc_one_for_truncated_and_unbalanced(
        self, tmp_path: Path
    ) -> None:
        for name, payload in (
            ("truncated.json", b'{"a":"x'),
            ("unbalanced.json", b'{"a":1'),
        ):
            p = _write(tmp_path, name, payload)
            rc, out, _err = _helper_verify(p)
            assert rc == 1, name
            assert out == b"", name

    def test_verify_rc_one_for_absent_and_empty(self, tmp_path: Path) -> None:
        missing = tmp_path / "nope.json"
        rc, out, _err = _helper_verify(missing)
        assert rc == 1, "absent keeps the pre-existing rc-1 refusal"
        assert out == b""
        empty = _write(tmp_path, "empty.json", b"")
        rc, out, _err = _helper_verify(empty)
        assert rc == 1
        assert out == b""

    def test_verdict_verb_stdout_is_exactly_one_token(self, tmp_path: Path) -> None:
        """The token surface: EXACTLY one token + \\n on stdout, nothing else."""
        for name, payload in (
            ("a.json", b'{"a":1}'),
            ("b.json", b'{"a":1}}'),
            ("c.json", b'{"a":"x'),
            ("d.json", b'{"a":1'),
            ("e.json", b"{'a':1}"),
        ):
            p = _write(tmp_path, name, payload)
            token, _rc, out = _helper_verdict(p)
            assert out == (token + "\n").encode(), name
            assert token in VERDICT_TOKENS, name


class TestVerdictTearClasses:
    """The §5.2 T1–T8 table — the python family's column."""

    @staticmethod
    def _document() -> bytes:
        return b'{"current":"v0.32.0","history":[{"ts":"2026-12-01T00:00:00Z"}]}'

    def test_t1_truncated_cuts(self, tmp_path: Path) -> None:
        """T1 — a cut is truncated, EXCEPT when it leaves an unclosed opener
        outside a string (R-1: P4 wins over P5 there)."""
        doc = self._document()
        # cut INSIDE a string value -> EOF inside a string literal -> P3
        inside = doc[: doc.index(b"v0.32.0") + 2]
        assert _daemon_verdict(tmp_path, inside) == "truncated"
        # cut right after the root opener -> an unclosed opener outside a
        # string -> P4 (unbalanced), NOT P5
        opener = b'{"current":'
        assert _daemon_verdict(tmp_path, opener) == "unbalanced"

    def test_t2_balanced_trailing_fragment(self, tmp_path: Path) -> None:
        payload = self._document() + b', {row}]'
        assert _daemon_verdict(tmp_path, payload) == "ok-with-trailing-bytes"

    def test_t3_unbalanced_trailing_fragment_is_now_trailing_bytes(
        self, tmp_path: Path
    ) -> None:
        """T3 — CHANGED (was `unbalanced`): the prefix parses, so P2 wins."""
        payload = self._document() + b"}"
        assert _daemon_verdict(tmp_path, payload) == "ok-with-trailing-bytes"
        p = _write(tmp_path, "t3.json", payload)
        token, rc, _out = _helper_verdict(p)
        assert token == "ok-with-trailing-bytes"
        assert rc == 0

    def test_t4_head_of_newer(self, tmp_path: Path) -> None:
        payload = self._document() + self._document()[:20]
        assert _daemon_verdict(tmp_path, payload) == "ok-with-trailing-bytes"

    def test_t5_nul_byte_is_dropped_by_the_processed_domain(
        self, tmp_path: Path
    ) -> None:
        """T5 — the verdict domain is the PROCESSED bytes (corpus row G5): a
        NUL injected into a plain string is dropped, so the document stays
        complete (`ok`); a NUL that lands on an escape flips it to
        `truncated` (the G5 shape)."""
        benign = b'{"a":"xy' + b"\x00" + b'z"}'
        assert _daemon_verdict(tmp_path, benign) == "ok"
        escape = b'{"a":"x\\' + b"\x00" + b'y"}'
        assert _daemon_verdict(tmp_path, escape) == "truncated"

    def test_t6_split_utf8(self, tmp_path: Path) -> None:
        payload = b'{"a":"caf\xc3'
        assert _daemon_verdict(tmp_path, payload) == "truncated"

    def test_t7_valid_with_a_trailing_newline(self, tmp_path: Path) -> None:
        assert _daemon_verdict(tmp_path, self._document() + b"\n") == "ok"

    def test_t8_eof_inside_a_string(self, tmp_path: Path) -> None:
        payload = b'{"a":"x'
        assert _daemon_verdict(tmp_path, payload) == "truncated"


class TestVerdictCrossFamilyParity:
    """Pin 3 — ONE AGREED VERDICT ACROSS BOTH FAMILIES (the token, not the rc)."""

    def test_helper_and_daemon_agree_on_the_whole_corpus(
        self, tmp_path: Path
    ) -> None:
        rows = sorted(JOURNAL_FIXTURES.glob("*.json"))
        assert len(rows) >= 23, "the corpus must be present (22 + G5 at least)"
        checked = 0
        for row in rows:
            payload = row.read_bytes()
            token, rc, _out = _helper_verdict(row)
            assert token in VERDICT_TOKENS, row.name
            assert rc in (0, 2), row.name
            daemon_token = _daemon_verdict(tmp_path, payload)
            assert daemon_token == token, (
                f"{row.name}: helper={token} daemon={daemon_token} — the token is "
                "the parity surface"
            )
            checked += 1
        assert checked == len(rows)
        assert checked >= 23, f"only {checked} corpus rows were compared"


class TestJournalReadNamesTheVerdict:
    """The daemon lane's `journal_read` keeps its strict behaviour but NAMES
    the verdict in the refusal message."""

    def test_strict_refusals_are_unchanged(self, install: Path) -> None:
        jp = uj.journal_path(install)
        jp.write_text('{"current":"1.2.2",', encoding="utf-8")
        with pytest.raises(JournalTorn, match="unparseable"):
            journal_read(install)
        jp.write_text("", encoding="utf-8")
        with pytest.raises(JournalTorn, match="EMPTY"):
            journal_read(install)
        jp.write_text("[1,2,3]", encoding="utf-8")
        with pytest.raises(JournalTorn, match="not a JSON object"):
            journal_read(install)

    def test_the_refusal_message_names_the_verdict(self, install: Path) -> None:
        jp = uj.journal_path(install)
        jp.write_text('{"current":"1.2.2",', encoding="utf-8")
        with pytest.raises(JournalTorn) as excinfo:
            journal_read(install)
        assert "verdict:" in str(excinfo.value)
        # the cut left an UNCLOSED OPENER outside a string => P4 unbalanced
        assert "unbalanced" in str(excinfo.value)
        # a cut INSIDE a string literal => P3 truncated
        jp.write_text('{"current":"1.2.2', encoding="utf-8")
        with pytest.raises(JournalTorn) as excinfo:
            journal_read(install)
        assert "truncated" in str(excinfo.value)

    def test_the_refusal_type_is_still_journaltorn(self, install: Path) -> None:
        """The closer's narrow `except (uj.JournalTorn, OSError, KeyError)`
        clauses must still catch the refusal."""
        jp = uj.journal_path(install)
        jp.write_text('{"current":"1.2.2",', encoding="utf-8")
        try:
            journal_read(install)
        except (JournalTorn, OSError, KeyError):
            caught = True
        else:
            caught = False
        assert caught, "the refusal must stay inside the closer's narrow except"

    def test_journal_verdict_never_raises_for_a_content_verdict(
        self, install: Path
    ) -> None:
        jp = uj.journal_path(install)
        jp.write_text('{"current":"x"', encoding="utf-8")
        assert uj.journal_verdict(install) == "unbalanced"
        jp.write_text('{"current":"x', encoding="utf-8")
        assert uj.journal_verdict(install) == "truncated"
        jp.write_text('{"current":"x"}', encoding="utf-8")
        assert uj.journal_verdict(install) == "ok"


class TestSpliceVerdictGate:
    """The write helper's reader adopts the shared verdict (plan §3.1)."""

    @staticmethod
    def _splice(jp: Path, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(JOURNAL_SPLICE_HELPER), str(jp), *args],
            capture_output=True,
            text=True,
            timeout=30,
        )

    def test_a_torn_journal_is_refused(self, tmp_path: Path) -> None:
        jp = tmp_path / "state.json"
        jp.write_bytes(b'{"current":null,"history":[')
        rc = self._splice(jp, "append-history", "x", "y")
        assert rc.returncode == 78
        assert "torn-journal" in rc.stderr
        assert jp.read_bytes() == b'{"current":null,"history":['

    def test_trailing_bytes_are_never_a_write_target(self, tmp_path: Path) -> None:
        jp = tmp_path / "state.json"
        jp.write_bytes(b'{"current":null,"history":[]}}')
        rc = self._splice(jp, "append-history", "x", "y")
        assert rc.returncode == 78
        assert "torn-journal" in rc.stderr
        assert "ok-with-trailing-bytes" in rc.stderr, (
            "the refusal must NAME the verdict class"
        )
        assert jp.read_bytes() == b'{"current":null,"history":[]}}'

    def test_a_valid_journal_is_still_writable(self, tmp_path: Path) -> None:
        jp = tmp_path / "state.json"
        jp.write_bytes(b'{"current":null,"history":[]}')
        rc = self._splice(jp, "append-history", "x", "y")
        assert rc.returncode == 0, rc.stderr
        assert b'"history"' in jp.read_bytes()
