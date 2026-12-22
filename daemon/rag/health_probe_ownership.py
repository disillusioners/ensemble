"""The RAG health-probe OWNERSHIP protocol (§5.3) — the lease, the
heartbeat sidecar and the cross-process state lock shared by BOTH legs.

Leg A (the in-daemon ``rag_health_probe`` maintenance job) and Leg B
(the out-of-daemon timer runner) share ONE latch file (one
``alert_active``) and ONE delivery channel. This module is the small
contract that keeps them from double-alerting the same outage:

- ``resolve_state_path`` — MANDATORY single resolution point (A11):
  env ``RAG_HEALTH_STATE_FILE`` → else ``health_probe.default_state_path()``.
  A split path splits the latch and double-alerts every outage (F3) —
  the runbook requires the operator to set the env identically for the
  daemon env and the timer unit.
- ``write_owner_heartbeat`` — the daemon's sidecar heartbeat, written
  after EACH state save. No release-on-shutdown write (useless under
  SIGKILL); a DEAD pid is the release signal.
- ``owner_lease_active`` — the FAIL-OPEN lease reader (B7/A11): any
  missing, corrupt, unparseable, non-numeric or bad-age sidecar reads
  as NO OWNER ⇒ the peer probes. Reasons are carried for the receipt.
- ``state_lock`` — the exclusive NON-BLOCKING ``fcntl.flock`` around
  load → probe → save (the loser skips the cycle). Released for the
  delivery window (the peer's duplicate prevention there is the grace
  window, NOT the lock). Non-POSIX/tests fall back to a documented
  no-op.
"""

from __future__ import annotations

import json
import logging
import math
import os
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from daemon.rag import health_probe

logger = logging.getLogger(__name__)

#: The single state-path resolution env (A11) — set IDENTICALLY for the
#: daemon env and the timer unit, or the latch splits (F3).
STATE_FILE_ENV = "RAG_HEALTH_STATE_FILE"

#: The sidecar heartbeat suffix (written next to the state file).
#: The sidecar is a SEPARATE file with its OWN schema and its OWN types
#: (its ``ts`` is an epoch FLOAT) — it never travels through the shared
#: loader and is never a source for ``pending_since`` (R4).
OWNER_SIDECAR_SUFFIX = ".owner.json"

#: The flock file name (same directory as the state file, §5.3 item 4).
LOCK_FILENAME = "rag-health-state.lock"

#: The SOFT lease age (seconds): a heartbeat older than this stands down
#: ONLY while the owning pid is still alive.
OWNER_LEASE_SECONDS = 180

#: The HARD stale bound (A12 — supersedes the earlier 900 s figure, which
#: created a 15-minute blind window): a wedged-but-alive daemon cannot
#: silence the peer for longer than this.
RAG_HEALTH_OWNER_HARD_STALE_SECONDS = 300

#: Clock-skew clamp (A11): a NEGATIVE age (a heartbeat timestamped in the
#: reader's future) within this bound is clamped to 0 (tolerated skew);
#: beyond it the sidecar is treated as unreadable (no owner). Positive
#: ages — the normal case — are never clamped by this bound.
OWNER_LEASE_AGE_CLAMP_SECONDS = 5


def resolve_state_path() -> str:
    """The single resolution point for the shared latch file (A11)."""
    raw = os.environ.get(STATE_FILE_ENV)
    if raw is not None and raw.strip():
        return raw.strip()
    return health_probe.default_state_path()


def owner_sidecar_path(state_path: str) -> Path:
    """The heartbeat sidecar path derived from the resolved state path."""
    return Path(state_path).with_suffix(OWNER_SIDECAR_SUFFIX)


def state_lock_path(state_path: str) -> Path:
    """The flock file path (same directory as the state file)."""
    return Path(state_path).parent / LOCK_FILENAME


def write_owner_heartbeat(state_path: str) -> None:
    """Write the daemon's ownership heartbeat (§5.3 item 2).

    Shape: ``{"owner": "daemon", "pid": <pid>, "ts": <epoch float>}``
    (epoch FLOAT on purpose — the core's ``_now_iso`` is naive UTC while
    the runner is tz-aware; a numeric epoch needs no tz agreement).

    SEPARATION (R4) — this sidecar is NOT a :class:`RagHealthState`
    file: it has its own schema, its own path and its own types. Its
    ``ts`` NEVER travels through ``health_probe.load_state`` (whose
    numeric coercion would turn a float into a STRING) and is NEVER a
    source for ``pending_since`` (the state field is an INT whole-second
    epoch). The two files are read and written by different code.

    LOUD on failure (A11): logs ERROR here AND re-raises so the caller
    can record the ``lease_degraded`` signal — the lease then reads as
    absent and Leg B probes (fail-open), which is the safe direction.
    """
    sidecar = owner_sidecar_path(state_path)
    payload = json.dumps(
        {"owner": "daemon", "pid": os.getpid(), "ts": time.time()},
        sort_keys=True,
    )
    tmp_path = sidecar.with_suffix(sidecar.suffix + ".tmp")
    try:
        sidecar.parent.mkdir(parents=True, exist_ok=True)
        with open(tmp_path, "w", encoding="utf-8") as handle:
            handle.write(payload)
        os.replace(tmp_path, sidecar)
    except OSError as exc:
        logger.error(
            "[rag-health] owner heartbeat WRITE failed (%s: %s) — the "
            "lease will read as absent and Leg B will probe (fail-open)",
            type(exc).__name__,
            exc,
        )
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise


def _pid_alive(pid: int) -> bool:
    """``os.kill(pid, 0)`` liveness — EPERM means alive, not dead."""
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def owner_lease_active(state_path: str) -> tuple[bool, str]:
    """Read the lease. FAIL-OPEN (B7): any doubt ⇒ no owner ⇒ probe.

    Returns ``(active, reason)``:

    - ``(True, "owner_lease")``  — a daemon owner stands the peer down.
    - ``(False, "lease_unreadable")`` — sidecar missing/corrupt/bad age.
    - ``(False, "lease_stale")`` — alive pid but beyond the hard-stale bound.
    - ``(False, "owner_dead")``  — the owning pid is not alive (takeover).

    Stand-down rule (§5.3 item 3): ``owner == "daemon"`` AND
    (``age < OWNER_LEASE_SECONDS`` OR (pid alive AND
    ``age < RAG_HEALTH_OWNER_HARD_STALE_SECONDS``)).
    """
    sidecar = owner_sidecar_path(state_path)
    try:
        raw = sidecar.read_text(encoding="utf-8")
    except (OSError, ValueError):
        return False, "lease_unreadable"
    try:
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise TypeError("sidecar is not an object")
        owner = str(data.get("owner") or "")
        pid = int(data.get("pid") or 0)
        ts = float(data.get("ts"))
    except (TypeError, ValueError):
        return False, "lease_unreadable"

    if owner != "daemon" or pid <= 0:
        return False, "lease_unreadable"

    age = time.time() - ts
    if not math.isfinite(age):
        return False, "lease_unreadable"
    if age < 0:
        if age < -OWNER_LEASE_AGE_CLAMP_SECONDS:
            # A heartbeat far in the reader's future: corrupt/tampered,
            # not tolerable skew (A11) — no owner (fail-open).
            return False, "lease_unreadable"
        age = 0.0  # tolerated clock skew — clamp, treat as fresh

    if age < OWNER_LEASE_SECONDS:
        return True, "owner_lease"
    if age < RAG_HEALTH_OWNER_HARD_STALE_SECONDS and _pid_alive(pid):
        return True, "owner_lease"
    if not _pid_alive(pid):
        return False, "owner_dead"
    return False, "lease_stale"


@contextmanager
def state_lock(state_path: str) -> Iterator[bool]:
    """Exclusive NON-BLOCKING flock around load → probe → save (§5.3 item 4).

    Yields ``True`` when the lock was ACQUIRED (the caller runs its
    cycle) and ``False`` when the peer holds it (the caller SKIPS the
    cycle — Leg B receipts ``reason="busy"``, Leg A logs and waits for
    its next tick). The lock is held only around the state mutation —
    it is RELEASED for the delivery window by construction of this
    context manager.

    Fallbacks (documented, non-POSIX/tests): when ``fcntl`` is
    unavailable the lock is a no-op (yields ``True``); when the lock
    FILE cannot be opened the lock degrades to a no-op with a WARNING
    (the state write itself is atomic and will surface any real
    directory problem).
    """
    try:
        import fcntl  # noqa: PLC0415 — POSIX-only; imported lazily
    except ImportError:  # pragma: no cover — non-POSIX
        yield True
        return

    lock_path = state_lock_path(state_path)
    fd: int | None = None
    acquired = False
    try:
        fd = os.open(str(lock_path), os.O_CREAT | os.O_RDWR, 0o600)
    except OSError as exc:  # noqa: BLE001 — degrade to no-lock, warn
        logger.warning(
            "[rag-health] state lock file unavailable (%s: %s) — "
            "proceeding WITHOUT the cross-process lock",
            type(exc).__name__,
            exc,
        )
        yield True
        return
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            acquired = True
        except OSError:
            acquired = False  # busy — the peer holds the lock
        yield acquired
    finally:
        if acquired:
            try:
                fcntl.flock(fd, fcntl.LOCK_UN)
            except OSError:  # pragma: no cover — best-effort release
                pass
        os.close(fd)
