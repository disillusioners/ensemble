"""kg1-fix2-lease-orphan (2026-12-12): the journal-lock half of the
off-loop wake compensation — the LEASE stamp, the OWN-ACQUISITION
tracking and the ORPHANED shielded acquire.

THREE DEFECTS, ONE FILE (``daemon/tools/upgrade_journal.py``):

(1) LEASE STAMP — the wake record carried NO lease, so the sweep's
    recovery leg could not tell "a delivery is in flight" from "a
    delivery was stranded".  ``PendingWake.delivering_at`` is stamped by
    the SAME journal write that sets ``status = "delivering"`` and
    CLEARED by the same write that returns the record to ``pending``.

(2) OWN-ACQUISITION TRACKING — ``_wake_cancel_complete`` ran the CAS
    body when the lock's OWNER FILE equalled our pid.  A pid is NOT an
    ownership proof INSIDE ONE PROCESS: a DIFFERENT in-process operation
    holds the lock with OUR pid — and the CAS body's ``finally`` then
    RELEASED ANOTHER OPERATION'S LOCK.  The per-operation OWNERSHIP
    HANDLE (``_WakeLockHandle``) replaces the pid inference.

(3) ORPHANED SHIELDED ACQUIRE — ``_wake_cancel_complete`` awaited a
    bare ``asyncio.shield(...)``: a second cancellation left that
    acquire running; if it later acquired the lock, nobody released it
    (only the CAS body's ``finally`` releases) → the lock sat owned by a
    LIVE pid → ``lock_acquire``'s stale-break can NEVER fire (it needs
    a DEAD owner) → the journal lock was WEDGED for the daemon's
    lifetime (every wake marking pays 30 s per tick; the
    upgrade/pending_op path is blocked).

THE PROOFS:

* (1) the lease rides the SAME journal write as the status change, and
  the rollback clears it;
* (2) a cancel while ANOTHER in-process operation holds the lock leaves
  THAT operation's lock held (and the record untouched);
* (3) a cancel during the shielded acquire leaves NO orphan-held lock —
  proven against a REAL FOREIGN pid (a live subprocess), the shape the
  previous suite never covered (``owner_pid=os.getpid()`` is NOT a
  foreign pid — it is THIS process's own pid).

FENCES: scratch ``tmp_path`` installs only — never a live install dir,
the live journal or any DB.  The wait budgets are shortened through the
twins' own ``wait_s`` / ``poll_s`` arguments (never the protocol).
"""
from __future__ import annotations

import asyncio
import inspect
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from daemon.tools import upgrade_journal as uj
from daemon.tools.upgrade_journal import (
    PENDING_WAKE_GRACE_S,
    PendingWake,
    arm_pending_wake,
    iso_plus,
    journal_init,
    now_iso,
)

RUN_ID = "r-kg1fix2-0001"
FOREIGN_RUN_ID = "r-kg1fix2-foreign-holder"


# ── Fixtures + helpers ──────────────────────────────────────────────────────


@pytest.fixture
def install(tmp_path: Path) -> Path:
    """Fresh staged-install fixture (scratch only — never a live dir)."""
    inst = tmp_path / "install"
    (inst / "releases").mkdir(parents=True)
    journal_init(inst)
    uj.ensure_extensions(inst)
    return inst


def _arm_pending(install_dir: Path, run_id: str = RUN_ID) -> None:
    """Arm a PENDING wake (the record the wake-CAS transitions act on)."""
    arm_pending_wake(
        install_dir,
        PendingWake(
            run_id=run_id,
            kind="promote",
            env="demo",
            arming_instance_id="i-kg1fix2",
            arming_agent_id="ari",
            source="discord:kg1fix2",
            message_id="m-kg1fix2-1",
            message_metadata={},
            target_version="1.2.3",
            mode=None,
            armed_at=now_iso(),
            expires_at=iso_plus(now_iso(), 3600),
            abandon_after=iso_plus(now_iso(), 3600 + PENDING_WAKE_GRACE_S),
            status="pending",
        ),
    )


# ── (1) the LEASE stamp ─────────────────────────────────────────────────────


class TestLeaseStamp:
    """The wake record must carry the lease the recovery leg reads."""

    def test_delivering_stamps_the_lease_on_the_same_write(
        self, install: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """``status = "delivering"`` and the lease stamp land in ONE
        journal write — the lease can never describe a state the record
        is not in."""
        _arm_pending(install)
        writes: list[dict[str, Any]] = []
        real_write = uj.journal_write

        def _spy(install_dir: Path, data: dict[str, Any], **kwargs: Any) -> None:
            writes.append(json.loads(json.dumps(data)))
            real_write(install_dir, data, **kwargs)

        monkeypatch.setattr(uj, "journal_write", _spy)

        cas = uj.mark_wake_delivering(install, RUN_ID)
        assert cas is not None, "the delivering CAS did not run"
        assert cas.status == "delivering"

        stamped = [
            w
            for w in writes
            if (w.get("pending_wakes") or {}).get(RUN_ID, {}).get("status")
            == "delivering"
        ]
        assert len(stamped) == 1, (
            "the delivering transition must ride exactly ONE journal write "
            f"(saw {len(stamped)})"
        )
        lease = stamped[0]["pending_wakes"][RUN_ID].get("delivering_at")
        assert isinstance(lease, str) and lease, (
            "the delivering record carries NO lease stamp — the sweep's "
            "recovery leg cannot tell an in-flight delivery from a "
            "stranded one"
        )
        assert uj.parse_iso_utc(lease) is not None, (
            f"the lease stamp is not an ISO-8601 timestamp: {lease!r}"
        )
        # The record as read back carries the SAME lease.
        rec = uj.list_pending_wakes(install)[0]
        assert rec.delivering_at == lease

    def test_rollback_clears_the_lease_on_the_same_write(
        self, install: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The rollback (``delivering → pending``) RELEASES the lease on
        the same write that flips the status back."""
        _arm_pending(install)
        assert uj.mark_wake_delivering(install, RUN_ID) is not None
        assert uj.list_pending_wakes(install)[0].delivering_at, (
            "no lease to release — the delivering CAS never stamped one"
        )

        writes: list[dict[str, Any]] = []
        real_write = uj.journal_write

        def _spy(install_dir: Path, data: dict[str, Any], **kwargs: Any) -> None:
            writes.append(json.loads(json.dumps(data)))
            real_write(install_dir, data, **kwargs)

        monkeypatch.setattr(uj, "journal_write", _spy)
        uj.mark_wake_pending(install, RUN_ID)

        rolled = [
            w
            for w in writes
            if (w.get("pending_wakes") or {}).get(RUN_ID, {}).get("status")
            == "pending"
        ]
        assert len(rolled) == 1, (
            f"the rollback must ride exactly ONE journal write (saw {len(rolled)})"
        )
        assert rolled[0]["pending_wakes"][RUN_ID].get("delivering_at") is None, (
            "the rollback left the lease stamp behind — a re-pended record "
            "would look like a live in-flight delivery"
        )
        rec = uj.list_pending_wakes(install)[0]
        assert rec.status == "pending"
        assert rec.delivering_at is None

    def test_lease_constant_is_pinned(self) -> None:
        """The lease budget is PINNED: the consumer module reads it via
        ``getattr(uj, "WAKE_DELIVERING_LEASE_S", 120.0)``."""
        assert uj.WAKE_DELIVERING_LEASE_S == 120.0


# ── (2) own-acquisition tracking ────────────────────────────────────────────


class TestOwnAcquisitionTracking:
    """The cancel-completion must never touch ANOTHER operation's lock."""

    async def test_cancel_does_not_release_another_in_process_lock(
        self, install: Path
    ) -> None:
        """A DIFFERENT in-process operation holds the lock (the owner file
        carries OUR pid — a pid is not an ownership proof inside one
        process).  After the cancellation that operation's lock must
        STILL BE HELD and the record must be untouched.

        Pre-fix, the ``owner == our_pid`` inference ran the CAS body,
        whose ``finally`` RELEASED the other operation's lock."""
        _arm_pending(install)
        cas = uj.mark_wake_delivering(install, RUN_ID)
        assert cas is not None and cas.status == "delivering"

        # Another operation of THIS process takes the lock.
        acquired, busy = uj.lock_acquire(
            install, FOREIGN_RUN_ID, owner_pid=os.getpid()
        )
        assert acquired, f"could not seed the in-process holder ({busy})"

        task = asyncio.create_task(
            uj.mark_wake_pending_async(install, RUN_ID, wait_s=1.0, poll_s=0.02)
        )
        try:
            await asyncio.sleep(0.15)
            assert not task.done(), "the rollback finished before the cancel"
            task.cancel()
            try:
                await asyncio.wait_for(task, timeout=20)
            except asyncio.CancelledError:
                pass
        finally:
            if not task.done():
                task.cancel()
                try:
                    await task
                except (asyncio.CancelledError, Exception):  # noqa: BLE001
                    pass

        lock = uj.lock_dir(install)
        assert lock.is_dir(), (
            "the cancel-completion RELEASED another in-process operation's "
            "lock — the owner pid matched ours, but WE never acquired it"
        )
        assert (lock / "owner").read_text(encoding="utf-8").strip() == str(
            os.getpid()
        ), "the surviving lock is not the one the other operation took"
        recs = uj.list_pending_wakes(install)
        assert len(recs) == 1
        assert recs[0].status == "delivering", (
            f"the rollback body ran under another operation's lock "
            f"(status={recs[0].status!r}; expected 'delivering')"
        )

    async def test_cancel_completion_still_completes_the_body(
        self, install: Path
    ) -> None:
        """The cancel-time completion must NOT be weakened: when the lock
        is FREE at the cancellation point, the completion ACQUIRES it
        itself and runs the rollback body — the record ends ``pending``,
        never stranded in ``delivering`` (the "no wake lost" contract).

        (The independent pack ``kg1_cancel_during_wait_unit_test`` pins
        the same contract from the public API only.)"""
        _arm_pending(install)
        cas = uj.mark_wake_delivering(install, RUN_ID)
        assert cas is not None and cas.status == "delivering"

        acquired, busy = uj.lock_acquire(
            install, FOREIGN_RUN_ID, owner_pid=os.getpid()
        )
        assert acquired, f"could not seed the holder ({busy})"

        task = asyncio.create_task(
            uj.mark_wake_pending_async(install, RUN_ID, wait_s=5.0, poll_s=0.02)
        )
        try:
            await asyncio.sleep(0.15)
            assert not task.done(), "the rollback finished before the cancel"
            task.cancel()
            # The holder releases the lock SYNCHRONOUSLY — before the
            # event loop resumes the cancelled task — so the cancel-time
            # completion finds it free and must take it itself.
            assert uj.lock_release(install) is True
            try:
                await asyncio.wait_for(task, timeout=20)
            except asyncio.CancelledError:
                pass
        finally:
            if not task.done():
                task.cancel()
                try:
                    await task
                except (asyncio.CancelledError, Exception):  # noqa: BLE001
                    pass

        recs = uj.list_pending_wakes(install)
        assert len(recs) == 1
        assert recs[0].status == "pending", (
            f"record stranded in {recs[0].status!r}; expected 'pending'"
        )


# ── (3) the ORPHANED shielded acquire ───────────────────────────────────────


_FOREIGN_HOLDER_SCRIPT = """
import importlib.util
import sys
from pathlib import Path

repo_root = sys.argv[1]
install_dir = Path(sys.argv[2])
run_id = sys.argv[3]
sys.path.insert(0, repo_root)
# Load the journal module BY FILE PATH: the ``daemon.tools`` package
# __init__ pulls the whole tool registry in (seconds of import time) and
# the child only needs the lock primitive.
_spec = importlib.util.spec_from_file_location(
    "uj_child",
    str(Path(repo_root) / "daemon" / "tools" / "upgrade_journal.py"),
)
uj = importlib.util.module_from_spec(_spec)
# Register BEFORE exec: ``@dataclass`` resolves ``sys.modules[cls.__module__]``.
sys.modules["uj_child"] = uj
_spec.loader.exec_module(uj)

# The owner pid is THIS (child) process — a REAL, ALIVE, FOREIGN pid:
# the stale-break legs can never fire, so the lock stays genuinely
# contended until the parent tells the child to exit.
acquired, busy = uj.lock_acquire(install_dir, run_id)
sys.stdout.write("READY\\n" if acquired else "BUSY\\n")
sys.stdout.flush()
sys.stdin.read()
try:
    uj.lock_release(install_dir)
except Exception:
    pass
"""


def _start_foreign_holder(install_dir: Path) -> subprocess.Popen:
    """Spawn a REAL subprocess that holds the journal lock in another
    run's name until it is told to exit."""
    repo_root = Path(uj.__file__).resolve().parents[2]
    env = dict(os.environ)
    env["PYTHONPATH"] = str(repo_root)
    proc = subprocess.Popen(
        [
            sys.executable,
            "-c",
            _FOREIGN_HOLDER_SCRIPT,
            str(repo_root),
            str(install_dir),
            FOREIGN_RUN_ID,
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=env,
    )
    line = proc.stdout.readline().strip() if proc.stdout else ""
    assert line == "READY", (
        "the foreign holder did not take the journal lock "
        f"(said {line!r}; stderr={proc.stderr.read() if proc.stderr else ''!r})"
    )
    return proc


def _stop_foreign_holder(proc: subprocess.Popen) -> None:
    """Tell the foreign holder to exit (it releases the lock on exit)."""
    if proc.poll() is not None:
        return
    try:
        if proc.stdin is not None:
            proc.stdin.close()
    except Exception:  # noqa: BLE001
        pass
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            pass


def _make_handle() -> Any:
    """The per-operation ownership handle (absent on the PRE-FIX tree)."""
    cls = getattr(uj, "_WakeLockHandle", None)
    return cls() if cls is not None else None


async def _call_cancel_complete(
    install_dir: Path,
    run_id: str,
    body: Any,
    handle: Any,
) -> None:
    """Call the private cancel-completion helper.

    The ``handle`` kwarg exists only on the FIXED tree — the call is
    shape-adaptive so the SAME test file runs (and FAILS) on the pre-fix
    tree instead of erroring out on an unexpected keyword."""
    kwargs: dict[str, Any] = {}
    if "handle" in inspect.signature(uj._wake_cancel_complete).parameters:
        kwargs["handle"] = handle
    await uj._wake_cancel_complete(install_dir, run_id, body, **kwargs)


class TestOrphanedAcquire:
    """A cancelled acquire must never leave the journal lock held."""

    async def test_orphan_acquire_releases_the_journal_lock(
        self, install: Path
    ) -> None:
        """Cancel during the shielded acquire ⇒ the acquire is ORPHANED.

        If the orphan later acquires the lock and nobody releases it, the
        lock sits owned by a LIVE pid ⇒ ``lock_acquire``'s stale-break
        can never fire (it needs a DEAD owner) ⇒ the journal lock is
        WEDGED for the daemon's lifetime.  The fix releases the lock
        from the orphan's done-callback.

        The foreign holder is a REAL subprocess (a genuinely foreign,
        alive pid) — the shape the previous suite never covered."""
        holder = _start_foreign_holder(install)
        body_ran: list[bool] = []
        try:
            task = asyncio.create_task(
                _call_cancel_complete(
                    install,
                    RUN_ID,
                    lambda: body_ran.append(True),
                    _make_handle(),
                )
            )
            await asyncio.sleep(0.2)
            assert not task.done(), "the cancel-completion finished too early"
            # THE CANCELLATION: the shielded acquire is abandoned.
            task.cancel()
            try:
                await asyncio.wait_for(task, timeout=20)
            except asyncio.CancelledError:
                pass

            # The foreign holder exits ⇒ its lock is released ⇒ the
            # ORPHANED acquire (still running in the background) takes
            # the lock.
            _stop_foreign_holder(holder)
            await asyncio.sleep(1.0)

            assert body_ran == [], (
                "the CAS body must not run after the cancellation"
            )
            lock = uj.lock_dir(install)
            assert not lock.is_dir(), (
                "the journal lock is STILL HELD after the cancel — the "
                "orphaned acquire took it and nobody released it (a LIVE "
                "owner pid means the stale-break can never fire: the lock "
                "is wedged for the daemon's lifetime)"
            )
        finally:
            _stop_foreign_holder(holder)
            # Never leave a lock behind in the scratch install.
            uj.lock_release(install)
