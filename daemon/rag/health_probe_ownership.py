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
- ``claim_lock_degraded_warning`` — the RATE-LIMITED degraded-lock
  WARNING (NP1). Its IN-PROCESS limiter is MONOTONIC (a wall-clock step
  can never move it); its CROSS-PROCESS channel (the ``<state>.lock-degraded``
  sidecar) carries the stamp INSIDE the file and fails LOUD on a backwards
  clock step; ``0`` means "ALWAYS WARN", never silent (F14).
"""

from __future__ import annotations

import json
import logging
import math
import os
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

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

# ── the RECEIPT-REASON vocabulary (shared by BOTH legs — one protocol) ──
# The reasons are a CONTRACT: the operator's journal reads Leg B's receipt
# ``reason`` field, and the daemon leg's log lines speak the same tokens.
# They are DEFINED HERE so the two legs can never drift into two spellings
# of one condition.
#
# NOTE: the tokens this module RETURNS are still spelled as literals in the
# functions below (the pack's mutation legs anchor on those exact source
# lines) — these constants are the shared vocabulary the LEGS import.
REASON_OWNER_LEASE = "owner_lease"
REASON_LEASE_UNREADABLE = "lease_unreadable"
REASON_LEASE_STALE = "lease_stale"
REASON_OWNER_DEAD = "owner_dead"
REASON_LEASE_DEGRADED = "lease_degraded"
#: The peer holds the state lock (the cycle is skipped — a TRANSIENT state).
REASON_LOCK_BUSY = "busy"
#: NP1 — the state lock FILE could not be opened: the lock is DEGRADED (no
#: cross-process protection at all).  DISTINCT from ``busy`` (the peer holds
#: it — the peer would be able to open it) and from ``lease_degraded`` (the
#: heartbeat could not be WRITTEN).
REASON_LOCK_DEGRADED = "lock_degraded"
#: The post-delivery re-lock failed, so the pending was NOT cleared (F-05).
REASON_PENDING_CLEAR_DEFERRED = "pending_clear_deferred"

# ── NP1: the DEGRADED-lock observability ───────────────────────────────
#: The rate limit of the degraded-lock WARNING (seconds): a PERMANENTLY
#: degraded lock would otherwise print one line per cycle (every 60 s)
#: forever; a sustained degradation must be OPERATOR-VISIBLE without
#: flooding the journal.
LOCK_DEGRADED_WARN_INTERVAL_SECONDS = 300.0

#: The env override for the rate limit ("0" = NO LIMIT ⇒ ALWAYS WARN —
#: NEVER silent; the failure-direction reasoning lives in
#: :func:`lock_degraded_warning_interval`).
LOCK_DEGRADED_WARN_INTERVAL_ENV = "RAG_HEALTH_LOCK_DEGRADED_WARN_SECONDS"

#: The sidecar that carries the last-warning stamp ACROSS processes: the
#: runner leg is one process PER CYCLE, so an in-process limiter alone
#: would fire on EVERY cycle.  The stamp lives INSIDE the file (a JSON
#: payload), never in its mtime — another process has to read it, and an
#: mtime is a filesystem property, not a value the file carries (F14).
LOCK_DEGRADED_SIDECAR_SUFFIX = ".lock-degraded"

#: The in-process fallback stamp (used when the sidecar cannot be written —
#: e.g. the very directory whose lock file could not be opened).  It is a
#: MONOTONIC reading: a wall-clock step can never move it (F14).
_LAST_LOCK_DEGRADED_WARN: dict[str, float] = {}

# ── the DEFERRED-CLEAR protocol (F-05 / N1 / N2 / N5) ──────────────────
# The marker ``RagHealthState.pending_clear_deferred`` is a STR carrying
# the DELIVERED payload as ``"<kind>:<pending_since>"`` ("" = none). It is
# written ONLY under the state lock, and it means: "this pending was
# already delivered; it awaits only its clear". A reader recovers the
# delivered ``(kind, since)`` pair from it, so BOTH the suppression and
# the clear are predicated on the file's pending STILL MATCHING that pair
# (a peer's fresh pending is never cleared un-delivered, and a dangling
# marker never suppresses it: the gate COMPARES, and a non-matching
# marker is cleared as stale). Declared STR (never float): the shared
# loader's ``str`` branch round-trips it exactly.
PENDING_MARKER_SEPARATOR = ":"

#: The marker kinds (the pending-notice vocabulary).
_MARKER_KINDS = ("alert", "recovery")


def pending_delivered_payload(state: Any) -> tuple[str, int] | None:
    """The delivered ``(kind, pending_since)`` pair the marker carries.

    Returns ``None`` when the marker is absent, empty, unparseable or of
    an unknown kind. An unparseable marker is treated as ABSENT on
    purpose: the fail-safe direction is a bounded duplicate delivery
    (the caps), never a stuck pending that is neither delivered nor
    cleared (a LOST alert).
    """
    marker = getattr(state, "pending_clear_deferred", "") or ""
    if not isinstance(marker, str) or not marker:
        return None
    kind, separator, since_text = marker.partition(PENDING_MARKER_SEPARATOR)
    if not separator or kind not in _MARKER_KINDS:
        return None
    try:
        return kind, int(since_text)
    except (TypeError, ValueError):
        return None


def pending_awaits_clear(state: Any) -> bool:
    """THE DELIVERY-GATE PREDICATE: is this pending awaiting only its clear?

    ``True`` ⇒ the pending was already delivered and NO leg may
    re-deliver it; the next locked cycle clears it instead.

    THE GATE COMPARES (F1, iteration 3 fix): ``True`` ONLY when the
    marker's payload EQUALS the file's current pending
    ``(kind, pending_since)``. Mere marker PRESENCE must never
    suppress delivery: a dangling marker (its pending was replaced or
    already cleared) would otherwise permanently kill the alert
    channel for that state file.

    FAIL-SAFE: an unparseable marker (e.g. the legacy bool build's
    ``True``, which reloads as the string ``"True"``) is treated as
    ABSENT ⇒ it does NOT suppress delivery (a bounded duplicate is the
    correct failure mode; a stuck pending is not).
    """
    payload = pending_delivered_payload(state)
    if payload is None:
        return False
    kind, since = payload
    if (getattr(state, "pending_notice", "") or "") != kind:
        return False
    try:
        current_since = int(getattr(state, "pending_since", 0) or 0)
    except (TypeError, ValueError):
        return False
    return current_since == int(since)


def clear_stale_marker(state: Any) -> bool:
    """Clear a marker whose payload does NOT match the file's pending.

    The pending the marker referred to is GONE (replaced by a new edge,
    or already cleared), so the marker is meaningless and must not
    survive: the invariant is **the state file never retains a marker
    that does not match its pending** (self-healing). The fresh pending
    is then delivered normally.

    An UNPARSEABLE marker is stale by definition (it cannot match a
    pending) and is cleared too.

    Returns ``True`` when a marker was cleared (the caller must save),
    ``False`` when there was nothing to clear or it still matches.
    """
    marker = getattr(state, "pending_clear_deferred", "") or ""
    if not marker:
        return False
    if pending_awaits_clear(state):
        return False
    state.pending_clear_deferred = ""
    return True


def mark_pending_delivered(state: Any, *, kind: str, since: int) -> None:
    """Stamp the marker with the DELIVERED payload (call UNDER the lock).

    Mutates ``state`` only; the caller saves it atomically while still
    holding the lock (an unlocked state write would race the peer).
    """
    state.pending_clear_deferred = f"{kind}{PENDING_MARKER_SEPARATOR}{int(since)}"


def clear_delivered_pending(
    state: Any, payload: tuple[str, int]
) -> bool:
    """Clear the pending ONLY if the file's pending still matches.

    The N1a match predicate, shared by BOTH clear paths (the
    post-delivery clear and the deferred-clear retry): the pending's
    kind AND its ``pending_since`` must equal the DELIVERED payload. A
    peer's fresh pending (a new edge replaced it) is therefore never
    cleared un-delivered.

    Returns ``True`` when the clear happened (the caller must save),
    ``False`` when the pending was replaced (nothing was mutated).
    """
    kind, since = payload
    if (getattr(state, "pending_notice", "") or "") != kind:
        return False
    try:
        current_since = int(getattr(state, "pending_since", 0) or 0)
    except (TypeError, ValueError):
        return False
    if current_since != int(since):
        return False
    state.pending_notice = ""
    state.pending_since = 0
    state.pending_clear_deferred = ""
    return True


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
def state_lock(state_path: str) -> Iterator[bool | None]:
    """Exclusive NON-BLOCKING flock around load → probe → save (§5.3 item 4).

    Yields ``True`` when the lock was ACQUIRED (the caller runs its
    cycle), ``False`` when the peer holds it (the caller SKIPS the
    cycle — Leg B receipts ``reason="busy"``, Leg A logs and waits for
    its next tick), and ``None`` when the lock FILE could not be opened
    (DEGRADED — the lock is unavailable; the caller proceeds without
    cross-process protection, and the deferred-clear MUST be refused).
    The lock is held only around the state mutation — it is RELEASED
    for the delivery window by construction of this context manager.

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
            "proceeding WITHOUT the cross-process lock (degraded)",
            type(exc).__name__,
            exc,
        )
        yield None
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


# ── NP1: the DEGRADED-lock observability (the rate-limited WARNING) ────
def lock_degraded_warning_interval() -> float:
    """The degraded-lock WARNING's rate limit (seconds).

    ``0`` means **NO LIMIT — the WARNING is emitted on EVERY degraded
    cycle** (it is NEVER silent).  WHY (F14 — the FAILURE DIRECTION):
    reading ``0`` as "silent" HIDES a sustained degradation from the
    operator — the human channel — and hiding is precisely the LOST-ALERT
    direction this lane exists to prevent; reading it as "always warn"
    merely floods the journal at the cycle rate, which is a bounded,
    visible cost.  It is also the lane's own chosen direction (a duplicate
    over a lost alert).  An operator who wants quiet sets an EXPLICIT
    large period (e.g. ``86400`` = once a day) — visible and deliberate,
    never a hidden trap.

    A malformed value falls back to the DEFAULT (never to 0): a typo must
    not silently change the alerting cadence.
    """
    raw = os.environ.get(LOCK_DEGRADED_WARN_INTERVAL_ENV)
    if raw is None or not raw.strip():
        return LOCK_DEGRADED_WARN_INTERVAL_SECONDS
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return LOCK_DEGRADED_WARN_INTERVAL_SECONDS
    return max(0.0, value)


def _lock_degraded_sidecar_path(state_path: str) -> Path | None:
    """The sidecar carrying the last-warning stamp (next to the state file)."""
    try:
        return Path(state_path).with_suffix(LOCK_DEGRADED_SIDECAR_SUFFIX)
    except ValueError:  # pragma: no cover — an exotic state-file name
        return None


def _read_lock_degraded_stamp(sidecar: Path | None) -> float | None:
    """The CROSS-PROCESS stamp, read from INSIDE the sidecar (F14).

    The stamp is a WALL-CLOCK epoch float carried in the sidecar's own
    JSON payload (``{"ts": <epoch float>}``) — **NOT the file's mtime**:
    the sidecar is read by ANOTHER process, and an mtime is a property of
    the filesystem rather than a value the file carries (a copy, a restore
    or a bare ``touch`` would move it without any warning having happened).

    Returns ``None`` when the sidecar is missing, unreadable, unparsable
    or carries no usable ``ts`` (a LEGACY empty sidecar) — the caller then
    falls back to the IN-PROCESS stamp.  A missing or unreadable stamp
    must NEVER silence the signal on its own.
    """
    if sidecar is None:
        return None
    try:
        raw = sidecar.read_text(encoding="utf-8")
    except (OSError, ValueError):
        return None
    try:
        data = json.loads(raw)
        if not isinstance(data, dict):
            return None
        ts = float(data["ts"])
    except (KeyError, TypeError, ValueError):
        return None
    if not math.isfinite(ts):
        return None
    return ts


def _write_lock_degraded_stamp(sidecar: Path | None, ts: float) -> None:
    """Write the CROSS-PROCESS stamp INSIDE the sidecar (best-effort).

    A failure is swallowed on purpose: the IN-PROCESS stamp already
    carries the rate limit for this process, and a WARNING must never
    raise (a raising warning would take the probe cycle down with it).
    The write is ATOMIC (tmp + ``os.replace``) so a reader never sees a
    half-written stamp.
    """
    if sidecar is None:
        return
    try:
        tmp_path = sidecar.with_suffix(sidecar.suffix + ".tmp")
    except ValueError:  # pragma: no cover — an exotic sidecar name
        return
    try:
        sidecar.parent.mkdir(parents=True, exist_ok=True)
        with open(tmp_path, "w", encoding="utf-8") as handle:
            handle.write(json.dumps({"ts": ts}, sort_keys=True))
        os.replace(tmp_path, sidecar)
    except OSError:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass


def claim_lock_degraded_warning(state_path: str) -> bool:
    """Claim the RATE-LIMITED degraded-lock WARNING (NP1).

    Returns ``True`` when the caller SHOULD emit the WARNING (the claim was
    recorded) and ``False`` when the rate limit suppresses it.

    WHY (NP1): under a PERMANENTLY degraded lock — the lock FILE cannot be
    opened, so there is NO cross-process protection — the deferred-clear is
    REFUSED (never an unlocked write: that would re-open the LOST-ALERT
    direction).  The pending therefore NEVER clears and the notice
    RE-DELIVERS on every cycle: the bounded duplicate becomes an UNBOUNDED
    one, and the in-process room cap does not bind the out-of-daemon leg.
    The cure is OBSERVABILITY, not a cleared marker: a distinct
    ``lock_degraded`` reason plus a WARNING that repeats at most once per
    rate-limit window, so a sustained degradation is operator-visible.

    THE CLOCK (F14 — the limiter must not be moved by a wall-clock step):
    - The **IN-PROCESS** limiter reads ``time.monotonic()``: a monotonic
      clock CANNOT be moved by a wall-clock step, so an NTP correction (or
      an operator's ``date -s``) can never silence a warning that is due.
    - The **CROSS-PROCESS** channel (the ``<state>.lock-degraded`` sidecar)
      CANNOT be monotonic BY NATURE: another process has to read it, and a
      monotonic value is meaningless outside the process that produced it.
      So the sidecar carries the stamp INSIDE it (a wall-clock epoch
      float), the comparison is against the wall clock, and a **BACKWARDS
      step (``now < last``) is treated as ELAPSED — the limiter FAILS
      LOUD**.  With that rule BOTH directions of a clock step can only make
      the limiter warn MORE, never less: a FORWARD step makes the stored
      stamp look old (⇒ warn), a BACKWARD step is read as elapsed (⇒ warn).
      A missing, unparsable or LEGACY sidecar is likewise "no stamp" ⇒ the
      in-process fallback applies (a missing stamp must never silence the
      signal on its own).

    NEVER HIDES THE DEGRADATION: the ``lock_degraded`` REASON rides EVERY
    degraded receipt (both legs set it unconditionally); this function
    rate-limits the WARNING LINE only, never the machine-readable signal.

    The rate limit is CROSS-PROCESS (the stamp lives in a tiny sidecar next
    to the state file): the runner is one process per cycle, so an
    in-process limiter alone would fire on EVERY cycle.  When the sidecar
    cannot be written the in-process stamp applies — a missing stamp must
    never silence the signal, and it must never flood it either.
    """
    interval = lock_degraded_warning_interval()
    sidecar = _lock_degraded_sidecar_path(state_path)

    # ── F14(b): `0` = NO LIMIT ⇒ ALWAYS WARN (never silent) ──
    if interval <= 0.0:
        _LAST_LOCK_DEGRADED_WARN[state_path] = time.monotonic()
        _write_lock_degraded_stamp(sidecar, time.time())
        return True

    now = time.time()                 # the CROSS-PROCESS clock (wall)
    monotonic_now = time.monotonic()  # the IN-PROCESS clock (monotonic)

    last = _read_lock_degraded_stamp(sidecar)
    if last is not None:
        elapsed = now - last
        if elapsed < 0.0:
            # A BACKWARDS clock step: treat it as ELAPSED — the limiter
            # FAILS LOUD (both clock directions may only warn MORE).
            elapsed = math.inf
        if elapsed < interval:
            return False
    else:
        # No cross-process stamp — fall back to the IN-PROCESS one, which
        # is MONOTONIC: a wall-clock step can never move it.
        last_monotonic = _LAST_LOCK_DEGRADED_WARN.get(state_path)
        if (
            last_monotonic is not None
            and (monotonic_now - last_monotonic) < interval
        ):
            return False

    _LAST_LOCK_DEGRADED_WARN[state_path] = monotonic_now
    _write_lock_degraded_stamp(sidecar, now)
    return True


# ── the shared pending/grace/capture protocol (hoisted from both legs) ──
# These six symbols used to be defined TWICE (once in the daemon leg, once
# in the runner) and had already drifted (the daemon warned on a malformed
# grace env, the runner returned the default silently). They now live HERE,
# the single shared home, and both legs import them — the daemon leg keeps
# thin delegating wrappers under the same names so existing monkeypatch
# pins keep working, and the runner routes through the ownership handle.
PENDING_GRACE_ENV = "RAG_HEALTH_PENDING_GRACE_SECONDS"
PENDING_GRACE_SECONDS_DEFAULT = 300
CAPTURE_ONLY_ENV = "RAG_HEALTH_CAPTURE_ONLY"


def _now_epoch_seconds() -> int:
    """The WHOLE-SECOND epoch clock (INT) — the grace-window clock (R3/N-04)."""
    return int(time.time())


def _pending_since_int(state: Any) -> int:
    """The pending's age reference as an INT (defensive, never raises)."""
    raw = getattr(state, "pending_since", 0)
    try:
        return int(raw or 0)
    except (TypeError, ValueError):
        return 0


def _pending_grace_seconds() -> float:
    """Read the grace window (default 300 s); malformed env ⇒ default + warning."""
    raw = os.environ.get(PENDING_GRACE_ENV)
    if raw is None or str(raw).strip() == "":
        return PENDING_GRACE_SECONDS_DEFAULT
    try:
        value = float(raw)
    except (TypeError, ValueError):
        logger.warning(
            "[rag-health] %s=%r is not a number — using the default %ss",
            PENDING_GRACE_ENV,
            raw,
            PENDING_GRACE_SECONDS_DEFAULT,
        )
        return PENDING_GRACE_SECONDS_DEFAULT
    return value if value > 0 else PENDING_GRACE_SECONDS_DEFAULT
