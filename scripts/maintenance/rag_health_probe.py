#!/usr/bin/env python3
"""``rag_health_probe`` — the OUT-OF-DAEMON RAG-dependency health probe.

WHY THIS EXISTS (the 2026-12-21 outage)
========================================
On 2026-12-21 the LightRAG host (``rag.mtri.app``) was DOWN for 4 h 10 min
(05:59:29Z -> 10:10:13Z).  The daemon's boot auto-test
(``RAG_IS_REQUIRED`` -> ``auto_test_rag()`` -> HTTP 500) refused to come up,
so the daemon crash-looped (336 failed boots) and was DOWN for essentially
the WHOLE window.  A probe that lives INSIDE the daemon therefore never
fired: there was no daemon to run it, and the outage surfaced only when a
promote ceremony failed and the rollback had to be driven by hand.

THIS RUNNER lives OUTSIDE the daemon.  A user-bus systemd TIMER invokes it
once a minute, so it keeps running while the daemon is dead.  Over that
exact 4 h 10 min window it would have fired ~250 cycles (~250 requests),
crossed the 3-consecutive-failure threshold about 3 MINUTES in, and pushed
an ``alert`` through the DAEMON-INDEPENDENT delivery path (its own
SQLAlchemy engine — no Manager, no daemon event loop, no daemon process):
the outage would have been announced within ~3 minutes instead of ~4 h 10 m.

REQUEST RATE: exactly ONE request per cycle, one cycle per interval
(60 s default)  =>  60 requests/hour  =  40 health GETs + 20 fidelity POSTs
(the fidelity POST is 1 cycle in 3; the other two cycles are the health
GET).  Delivery attempts happen ONLY on an alert/recovery transition, so
the steady-state cost against the RAG host is the 60 requests/hour above.

COVERAGE HONESTY (read before arming the timer):
  * the USER bus keeps running while the DAEMON is dead — that is the point
    of this placement;
  * but the USER bus dies with the user session: no login -> no user bus ->
    no timer -> no probe.  The SYSTEM bus is the operator's alternative (a
    system-level timer survives the session; the unit header says so);
  * the probe is READ-ONLY against the RAG host: one health GET and the
    auto-test POST.  It never mutates anything.

WHAT THIS IS NOT: it changes NOTHING in the daemon.  No boot gate, no
``RAG_IS_REQUIRED``, no start-up path, no ``daemon/**`` file is touched or
read for anything but configuration parsing.  It only READS the RAG host and
writes its own state file.

HOW IT IS WIRED
===============
  * ``daemon.rag.health_probe``      — the probe core (sibling module
    ``rag-probe-core``): the state machine, the two probes, the payloads.
  * ``daemon.services.rag_health_delivery`` — the delivery surfaces
    (sibling module ``rag-probe-delivery``): where an alert/recovery
    notice actually lands.
  * the capture seam — ``--capture-only`` writes the runner-level record to
    ``--capture-file`` (default ``/tmp/rag-health-capture.jsonl``) and
    exports ``RAG_HEALTH_CAPTURE_FILE`` so the delivery module's own
    per-surface capture lines land in the SAME file.  NOTHING is sent.
  * ``daemon.rag.config.RAGConfig.from_env()`` — the ONE source of truth
    for parsing the RAG configuration (never re-parsed here).
  * ``daemon.rag.health_probe_ownership`` — the SHARED ownership protocol
    (the lease, the cross-process state lock and the pending/deferred-clear
    semantics).  This runner IMPORTS those helpers; it never re-implements
    them (the daemon leg imports the same module — one protocol, one file).

THE OWNERSHIP PROTOCOL (shared with the in-daemon leg — §5.3)
===========================================================
Both legs share ONE latch file (one ``alert_active``) so a transition
latched by one leg suppresses the other.  Two separate latch files would
re-alert the same outage after a takeover.

  1. **LEASE — FAIL-OPEN.**  ``owner_lease_active()`` reads the daemon's
     heartbeat sidecar.  Only a healthy, fresh owner stands this leg
     down; any doubt (missing/corrupt sidecar, a dead pid, a stale
     heartbeat beyond the hard bound) means NO OWNER ⇒ this leg PROBES.
     The receipt carries the regime: ``owner_lease`` (stood down),
     ``lease_unreadable``, ``lease_stale`` or ``owner_dead``.
  2. **LOCK.**  ``state_lock()`` is an exclusive, NON-BLOCKING
     ``fcntl.flock`` around load → probe → evaluate → save.  The peer
     holds it ⇒ this cycle is SKIPPED (``reason="busy"``, exit 0).  The
     lock is RELEASED for the delivery window (delivery can take seconds;
     holding it would stall the peer).
     **DEGRADED (NP1):** if the lock FILE cannot be OPENED, the lock is
     UNAVAILABLE — not merely busy — and the cycle still runs WITHOUT the
     cross-process protection.  The deferred-clear is then REFUSED (never
     an unlocked write: that would re-open the lost-alert direction), so
     under a PERMANENT degradation the pending can never clear and the
     notice re-delivers on EVERY cycle (the in-process room cap does not
     bind this leg).  The cure is OBSERVABILITY, not a cleared marker: the
     receipt carries the distinct ``lock_degraded`` reason (every cycle)
     and the stderr WARNING is RATE-LIMITED.
  3. **PENDING NOTICE + the deferred-clear marker.**  The transition edge
     sets ``pending_notice``/``pending_since`` (a whole-second epoch
     INT) in the SAME save that records the edge.  A pending that was
     already DELIVERED carries the marker
     ``pending_clear_deferred = "<kind>:<pending_since>"``; the gate
     ``pending_awaits_clear()`` COMPARES the marker with the file's
     pending, so a dangling marker can never suppress the alert channel
     (a non-matching marker is cleared by ``clear_stale_marker`` — the
     file is self-healing).  After a successful delivery the writer
     RE-takes the lock, RE-loads the state and clears the pending ONLY
     IF it still matches the delivered payload (the N1a predicate,
     ``clear_delivered_pending``).  The re-lock is retried for a BOUNDED
     wait (the peer holds it across its own HTTP request).  **If the lock
     cannot be taken within that budget the durable stamp is SKIPPED —
     NEVER an unlocked write:** the pending survives without a marker and
     the next process re-delivers it ONCE after the grace (a bounded
     duplicate).  An unlocked write could instead clobber the peer's
     concurrent update — and that update is a fresh alert edge: a LOST
     alert, which is not an acceptable trade.
  4. **AT-LEAST-ONCE.**  One alert EDGE per outage; a delivery may repeat
     when it failed (retry is intended behaviour), bounded by the grace
     window (``RAG_HEALTH_PENDING_GRACE_SECONDS``, default 300 s) and the
     lease.

  This runner NEVER writes the owner heartbeat: the sidecar says
  ``owner="daemon"`` and this leg is NOT the owner.  Writing it would
  make this leg stand ITSELF down.

ENV ALLOWLIST (what reaches the process environment)
====================================================
``_apply_env`` copies ONLY this allowlist from the env file into
``os.environ`` (the env file wins; the ambient value is the fallback):

  * the four ``LIGHTRAG_*`` names (host, api key, workspace, timeout) —
    ``RAGConfig.from_env()`` is the ONE parser;
  * ``SYSTEM_ENCRYPTION_KEY`` — ``daemon.services.rag_health_delivery``
    decrypts the LIVE Fernet ``source_configs.credentials`` with
    ``CredentialManager``; a missing key makes
    ``is_encryption_available()`` False, the Fernet blob falls through to
    ``json.loads`` (which raises and is swallowed), and the ari-seat leg
    ALWAYS reports "no bot_token" — one of the two surfaces dead;
  * EVERY variable of the ``ENSEMBLE_NOTIFY_USER_*`` family (matched by
    prefix, never a hardcoded subset) — ``notify_user._resolve_bounds``
    reads them, so a missing family makes the documented kill-switch
    (``ENSEMBLE_NOTIFY_USER_ENABLED=false``) INERT for the probe.

Nothing else is copied (e.g. ``POSTGRES_*`` is read from the env dict by
``_build_engine`` directly and never exported).  No value is ever logged.

EXIT CODES
==========
  0  a cycle completed AND either no notice was due, at least one surface
     delivered it, or capture-only captured it (a detected outage is a
     SUCCESSFUL probe, not a tool failure)
  1  unexpected internal error (e.g. a sibling module is not deployed yet)
  2  usage error (argparse)
  3  configuration error — no ``LIGHTRAG_HOST`` in the env file and no
     ``--host``
  4  a notice was DUE (alert/recovery), capture is OFF, and NO surface
     delivered it — a dead surface is VISIBLE in the journal instead of
     silently exiting 0
  5  ``--check-surfaces``: at least ONE delivery surface did NOT resolve
     (the read-only operator precheck — nothing was sent either way)
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any

# ---------------------------------------------------------------------------
# Repo layout — the repo root is the parent of this script's ``scripts/`` dir.
# It goes on sys.path so ``daemon.*`` imports resolve against THIS checkout
# (the script must run outside any installed/frozen layout).
# ---------------------------------------------------------------------------
HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

EXIT_OK = 0
EXIT_INTERNAL = 1
EXIT_USAGE = 2
EXIT_CONFIG = 3
#: A notice was DUE, capture is OFF, and NO surface delivered it.
EXIT_UNDELIVERED = 4
#: ``--check-surfaces``: at least ONE surface did not resolve.
EXIT_SURFACES = 5

#: The env-file names ``_apply_env`` copies into ``os.environ`` (see the
#: module docstring).  ``ENSEMBLE_NOTIFY_USER_`` is a PREFIX: the whole
#: family is applied, never a hardcoded subset.
ENV_ALLOWLIST = (
    "LIGHTRAG_HOST",
    "LIGHTRAG_API_KEY",
    "LIGHTRAG_WORKSPACE",
    "LIGHTRAG_TIMEOUT",
    "SYSTEM_ENCRYPTION_KEY",
)
ENV_ALLOWLIST_PREFIXES = ("ENSEMBLE_NOTIFY_USER_",)

#: The probe interval floor is ``interval - 10% jitter``: a cycle whose last
#: probe is MORE RECENT than this is skipped (the receipt says ``skipped``).
JITTER_FRACTION = 0.10

#: Default capture sink for ``--capture-only`` (JSONL, one record per line).
DEFAULT_CAPTURE_FILE = "/tmp/rag-health-capture.jsonl"

#: Hard cap on the sanitised ``reason`` carried in the receipt.
MAX_REASON_CHARS = 300

#: The capture/pending/grace constants now live in the shared ownership
#: module (H1 hoist).  This runner resolves them through the ownership
#: handle at use sites (no top-level daemon import — the stale-tree guard).

#: The post-delivery RE-LOCK retry.  The peer holds the flock across its
#: own load -> probe -> evaluate -> save — i.e. across an HTTP request —
#: so the re-lock is polled rather than attempted once.
#:
#: The budget is BOUNDED and the wait is far inside the unit's
#: ``TimeoutStartSec=180``: when the lock cannot be taken within it the
#: durable stamp is SKIPPED (never an unlocked write) and the pending
#: survives — one bounded duplicate after the grace.
RELOCK_RETRY_INTERVAL_SECONDS = 0.2
RELOCK_RETRY_TOTAL_WAIT_SECONDS = 10.0

# The core's own defaults are the source of truth for the CLI defaults; the
# literals below are the documented fallbacks (they match the frozen
# contract: threshold 3, fidelity every 3 cycles, interval 60 s).
try:  # pragma: no cover — the sibling module may not be merged yet
    from daemon.rag.health_probe import (  # noqa: E402
        DEFAULT_FAILURE_THRESHOLD as _CORE_FAILURE_THRESHOLD,
        DEFAULT_FIDELITY_EVERY_N as _CORE_FIDELITY_EVERY_N,
        DEFAULT_PROBE_INTERVAL_SECONDS as _CORE_PROBE_INTERVAL_SECONDS,
    )
except Exception:  # noqa: BLE001 — any import problem falls back to the literals
    _CORE_FAILURE_THRESHOLD = 3
    _CORE_FIDELITY_EVERY_N = 3
    _CORE_PROBE_INTERVAL_SECONDS = 60


class _ConfigError(RuntimeError):
    """Configuration is unusable (missing host, unreadable env file, ...)."""


class _MissingDependency(RuntimeError):
    """A sibling module this runner codes against is not deployed yet."""


class _DeliveryError(RuntimeError):
    """The alert/recovery notice could not be delivered (the cycle failed)."""


# ---------------------------------------------------------------------------
# Helpers — timestamps, sanitisation, capture sink
# ---------------------------------------------------------------------------
def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _parse_ts(value: Any) -> datetime | None:
    """Parse a timestamp that may be an ISO string, an epoch number, or None."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if isinstance(value, (int, float)):
        try:
            return datetime.fromtimestamp(float(value), tz=timezone.utc)
        except (OverflowError, OSError, ValueError):
            return None
    text = str(value).strip()
    if not text:
        return None
    try:
        return datetime.fromtimestamp(float(text), tz=timezone.utc)
    except (ValueError, OverflowError, OSError):
        pass
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _strip_userinfo(url: str) -> str:
    """Drop any ``user:password@`` userinfo from a URL (never print a secret)."""
    return re.sub(r"(?i)\b([a-z][a-z0-9+.-]*://)[^/\s:@]+:[^/\s@]+@", r"\1***@", url)


def _sanitise(text: Any, secret: str | None = None) -> str:
    """Sanitise a free-text reason: no key, no credential, no newline flood."""
    value = "" if text is None else str(text)
    if secret:
        value = value.replace(secret, "***")
    value = re.sub(
        r"(?i)\b((?:x-)?api[-_ ]?key|authorization|bearer)\b(\s*[:=]\s*|\s+)\S+",
        r"\1=***",
        value,
    )
    value = _strip_userinfo(value)
    value = " ".join(value.split())
    if len(value) > MAX_REASON_CHARS:
        value = value[: MAX_REASON_CHARS - 3] + "..."
    return value


def _append_capture(path: str, record: dict[str, Any]) -> None:
    """Append one JSONL record to the capture sink (mode 0600 on creation).

    Returns WITHOUT raising on an ``OSError`` (a capture-sink failure must
    never crash the probe) and emits a sanitized warning instead — mirroring
    the daemon leg's degraded handling.
    """
    target = Path(path)
    try:
        if target.parent and str(target.parent):
            target.parent.mkdir(parents=True, exist_ok=True)
        line = json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n"
        fd = os.open(
            str(target),
            os.O_WRONLY | os.O_CREAT | os.O_APPEND,
            0o600,
        )
        with os.fdopen(fd, "a", encoding="utf-8") as handle:
            handle.write(line)
    except OSError as exc:
        print(
            f"rag-health-probe: WARNING — capture sink write failed "
            f"({type(exc).__name__}): {exc}",
            file=sys.stderr,
        )


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
def _load_env(path: str) -> dict[str, str]:
    """Read the env file with the HOUSE ``.env`` semantics (no value is logged)."""
    try:
        from daemon.satellites.env_assembly import (  # noqa: PLC0415
            SatellitesEnvAssemblyError,
            load_env_file_house,
        )
    except Exception as exc:  # noqa: BLE001
        raise _MissingDependency(
            f"the house .env loader is unavailable ({type(exc).__name__})"
        ) from exc
    try:
        return dict(load_env_file_house(path))
    except SatellitesEnvAssemblyError as exc:
        raise _ConfigError(str(exc)) from exc


def _env_allowlisted(name: str) -> bool:
    """True when ``name`` is one of the copies ``_apply_env`` makes."""
    return name in ENV_ALLOWLIST or name.startswith(ENV_ALLOWLIST_PREFIXES)


def _apply_env(env: dict[str, str]) -> None:
    """Copy the ALLOWLISTED configuration into ``os.environ`` (``.env`` wins;
    ambient is the fallback).

    The allowlist is what the downstream consumers actually read:
    ``RAGConfig.from_env()`` (the four ``LIGHTRAG_*`` names),
    ``CredentialManager`` (``SYSTEM_ENCRYPTION_KEY``) and
    ``notify_user._resolve_bounds`` (the ``ENSEMBLE_NOTIFY_USER_*`` family).
    Anything else in the env file is NOT exported.  No value is logged.
    """
    for name, value in env.items():
        if value and _env_allowlisted(name):
            os.environ[name] = value


def _build_engine(env: dict[str, str]) -> Any | None:
    """Build the SQLAlchemy engine — ONLY when a delivery is actually needed.

    ``DATABASE_URL`` is the primary source; the live ``.env`` carries the
    ``POSTGRES_*`` family instead, so that is the documented fallback.  A
    failure here degrades to ``None`` (the delivery module then runs its
    non-DB surfaces) — it NEVER aborts the probe.
    """
    try:
        from sqlalchemy import create_engine  # noqa: PLC0415
        from sqlalchemy.engine import URL  # noqa: PLC0415
    except Exception:  # noqa: BLE001
        return None

    dsn = (env.get("DATABASE_URL") or "").strip()
    if dsn:
        # psycopg3 is the project's driver; the bare "postgresql" scheme
        # would resolve to psycopg2 (not installed).
        if dsn.startswith("postgresql://"):
            dsn = "postgresql+psycopg://" + dsn[len("postgresql://") :]
        try:
            return create_engine(dsn, pool_pre_ping=True)
        except Exception:  # noqa: BLE001
            return None

    host = (env.get("POSTGRES_HOST") or "").strip()
    database = (env.get("POSTGRES_DB") or "").strip()
    if not host or not database:
        return None
    port_raw = (env.get("POSTGRES_PORT") or "5432").strip()
    try:
        port = int(port_raw)
    except ValueError:
        port = 5432
    try:
        url = URL.create(
            "postgresql+psycopg",
            username=(env.get("POSTGRES_USER") or "").strip() or None,
            password=(env.get("POSTGRES_PASSWORD") or "").strip() or None,
            host=host,
            port=port,
            database=database,
        )
        return create_engine(url, pool_pre_ping=True)
    except Exception:  # noqa: BLE001
        return None


def _resolve_config(host_override: str | None, env: dict[str, str]) -> Any:
    """Resolve the RAG configuration through ``RAGConfig.from_env()``."""
    from daemon.rag.config import RAGConfig  # noqa: PLC0415

    _apply_env(env)
    if host_override:
        # The BAD-host mutation-proof seam: --host wins over the env file.
        os.environ["LIGHTRAG_HOST"] = host_override
    return RAGConfig.from_env()


def _load_core() -> SimpleNamespace:
    """Import the two sibling modules this runner codes against."""
    try:
        from daemon.rag import health_probe  # noqa: PLC0415
        from daemon.services import rag_health_delivery  # noqa: PLC0415
    except ImportError as exc:
        raise _MissingDependency(
            "the RAG health-probe core/delivery modules are not deployed "
            f"({type(exc).__name__}: {exc})"
        ) from exc
    return SimpleNamespace(health_probe=health_probe, delivery=rag_health_delivery)


def _load_ownership() -> Any:
    """Import the SHARED ownership module (the lease, the lock, the pending).

    IMPORTED, never re-implemented: the daemon leg
    (``daemon/services/rag_health_job.py``) imports the SAME module, so
    both legs speak ONE protocol.  The module is resolved through the
    ``REPO_ROOT`` this script put on ``sys.path`` — the moved runner MUST
    import the core/delivery/ownership from ITS OWN tree (A16), so the
    resolved file is checked against it (a stale tree would split the
    latch and double-alert).
    """
    try:
        from daemon.rag import health_probe_ownership  # noqa: PLC0415
    except ImportError as exc:
        raise _MissingDependency(
            "the shared RAG health-probe ownership module is not deployed "
            f"({type(exc).__name__}: {exc})"
        ) from exc
    module_file = getattr(health_probe_ownership, "__file__", "") or ""
    try:
        resolved = Path(module_file).resolve()
        expected = REPO_ROOT.resolve()
    except OSError:  # pragma: no cover — an unresolvable path is not fatal
        return health_probe_ownership
    if not str(resolved).startswith(str(expected) + os.sep):
        raise _MissingDependency(
            "the shared ownership module resolves OUTSIDE this tree "
            f"({resolved}) — the runner would use a stale core and split "
            f"the shared latch (expected it under {expected})"
        )
    return health_probe_ownership


# ---------------------------------------------------------------------------
# The ownership clock + the grace window
# ---------------------------------------------------------------------------
def _now_epoch_seconds() -> int:
    """Delegating wrapper over the shared ownership protocol (H1 hoist)."""
    return _load_ownership()._now_epoch_seconds()


def _pending_since_int(state: Any) -> int:
    """Delegating wrapper over the shared ownership protocol (H1 hoist)."""
    return _load_ownership()._pending_since_int(state)


def _pending_grace_seconds() -> float:
    """Delegating wrapper over the shared ownership protocol (H1 hoist)."""
    return _load_ownership()._pending_grace_seconds()


def _truthy(value: Any) -> bool:
    """Is this env value a truthy flag? (the house spelling)"""
    return str(value or "").strip().lower() in {"1", "true", "yes", "on"}


# ---------------------------------------------------------------------------
# The cycle
# ---------------------------------------------------------------------------
#: The transition selector and the 1-in-N check selector live in the CORE
#: (``daemon.rag.health_probe``) — moved there verbatim (fold-in g) so
#: both legs pick the SAME check for the SAME cycle number.  This runner
#: CALLS them; it never re-implements them.


def _receipt(
    *,
    skipped: bool,
    transition: str,
    check: str,
    host: str,
    checked_at: str,
    state: Any,
    state_file: str,
    reason: str,
    delivered: list[dict[str, Any]],
) -> dict[str, Any]:
    return {
        "ok": True,
        "skipped": skipped,
        "transition": transition,
        "check": check,
        "host": host,
        "checked_at": checked_at,
        "consecutive": {
            "health": int(getattr(state, "health_consecutive_failures", 0) or 0),
            "fidelity": int(getattr(state, "fidelity_consecutive_failures", 0) or 0),
        },
        "reason": reason,
        "alert_active": bool(getattr(state, "alert_active", False)),
        "state_file": state_file,
        "delivered": delivered,
    }


async def _run_cycle(
    args: argparse.Namespace,
    core: SimpleNamespace,
    ownership: Any,
    config: Any,
    env: dict[str, str],
) -> dict[str, Any]:
    """Run EXACTLY ONE probe cycle and return the receipt.

    THE ORDER (the shared ownership protocol — §5.3):
        lease → LOCK → load → probe → evaluate → save → UNLOCK
        → deliver → RE-lock → re-load → clear (N1a)

    The lease and the lock can END the cycle without a request
    (``owner_lease`` / ``busy``); the delivery window happens OUTSIDE
    the lock; the pending is cleared ONLY if the re-loaded pending still
    matches the delivered payload.
    """
    health_probe = core.health_probe
    delivery = core.delivery

    # ── the state path (the ONE resolution point, A11) ─────────────
    # ``--state-file`` wins; otherwise the shared resolution (the env
    # ``RAG_HEALTH_STATE_FILE`` → else the core's default path).  Both
    # legs MUST resolve the SAME path or the latch splits (F3).
    state_file = args.state_file or ownership.resolve_state_path()

    host = _strip_userinfo(getattr(config, "base_url", "") or "")
    secret = getattr(config, "api_key", None) or None
    now = datetime.now(timezone.utc)

    # ── the LEASE (FAIL-OPEN — any doubt means NO OWNER ⇒ probe) ──
    lease_active, lease_reason = ownership.owner_lease_active(state_file)
    if lease_active:
        # The daemon owns the latch: stand down — no request, no state
        # write.  The receipt is the only trace (the journal).
        state = health_probe.load_state(state_file)
        return _receipt(
            skipped=True,
            transition="none",
            check="none",
            host=host,
            checked_at=now.isoformat(),
            state=state,
            state_file=state_file,
            reason=ownership.REASON_OWNER_LEASE,
            delivered=[],
        )

    # The capture seam: the flag OR the env (the SAME env the daemon leg
    # reads — a SILENT DEAD ALERT on both legs; the operator is warned).
    capture_only = bool(args.capture_only) or _truthy(
        os.environ.get(ownership.CAPTURE_ONLY_ENV)
    )

    # NP1 — the DEGRADED-lock flag: the state lock FILE could not be opened,
    # so this cycle ran WITHOUT the cross-process lock (the deferred-clear is
    # REFUSED and the pending can re-deliver on every cycle).  It rides the
    # receipt's ``reason`` — the machine-readable, every-cycle channel.
    lock_degraded = False

    with ownership.state_lock(state_file) as acquired:
        if acquired is False:
            # The peer holds the lock — skip the cycle (§5.3 item 4).
            state = health_probe.load_state(state_file)
            return _receipt(
                skipped=True,
                transition="none",
                check="none",
                host=host,
                checked_at=now.isoformat(),
                state=state,
                state_file=state_file,
                reason=ownership.REASON_LOCK_BUSY,
                delivered=[],
            )
        if acquired is None:
            # NP1 — the lock FILE could not be opened: the lock is DEGRADED
            # (NO cross-process protection).  The cycle still runs (the state
            # write is atomic) but the deferred-clear is REFUSED — so the
            # pending can NEVER clear and the notice RE-DELIVERS on every
            # cycle (the in-process room cap does not bind this leg).  The
            # cure is OBSERVABILITY, not a cleared marker: the distinct
            # ``lock_degraded`` reason in the receipt plus a RATE-LIMITED
            # WARNING on stderr.  NEVER an unlocked write (that would
            # re-open the lost-alert direction).
            lock_degraded = True
            if ownership.claim_lock_degraded_warning(state_file):
                print(
                    "rag-health-probe: lock_degraded: the state lock is "
                    "UNAVAILABLE (the lock FILE could not be opened) — this "
                    "cycle runs WITHOUT the cross-process lock; the "
                    "deferred-clear is REFUSED, so a pending can re-deliver "
                    "on every cycle",
                    file=sys.stderr,
                )

        state = health_probe.load_state(state_file)

        # ── the DEFERRED-CLEAR marker (F-05) ───────────────────────
        # A pending carrying the marker was ALREADY DELIVERED: clear it
        # WITHOUT re-delivering it, but ONLY if it still MATCHES the
        # delivered payload (the N1a predicate).  A marker that does not
        # match is STALE — it is cleared, so a dangling marker can never
        # suppress the alert channel (the file is self-healing).
        marker_payload = ownership.pending_delivered_payload(state)
        if marker_payload is not None and acquired is True:
            if ownership.clear_delivered_pending(state, marker_payload):
                health_probe.save_state_atomic(state_file, state)
            elif ownership.clear_stale_marker(state):
                health_probe.save_state_atomic(state_file, state)

        # the min-gap guard (UNCHANGED — the probe's own floor)
        last_probe = _parse_ts(getattr(state, "last_probe_at", None))
        if last_probe is not None:
            elapsed = (now - last_probe).total_seconds()
            min_gap = max(0.0, float(args.interval) * (1.0 - JITTER_FRACTION))
            if elapsed < min_gap:
                reason = (
                    f"skipped: last probe {elapsed:.1f}s ago "
                    f"(min gap {min_gap:.1f}s)"
                )
                if lock_degraded:
                    # NP1 — the degradation rides EVERY receipt of a degraded
                    # cycle (this one skipped on the probe's own floor), so
                    # the operator sees it in the journal either way.
                    reason = f"{ownership.REASON_LOCK_DEGRADED}: {reason}"
                return _receipt(
                    skipped=True,
                    transition="none",
                    check="none",
                    host=host,
                    checked_at=now.isoformat(),
                    state=state,
                    state_file=state_file,
                    reason=reason,
                    delivered=[],
                )

        # ONE request per cycle: the fidelity POST on 1 cycle in N, the
        # health GET on the others (2 health GETs + 1 fidelity POST per 3
        # cycles).  The selector is the CORE's — both legs pick the SAME
        # check for the SAME cycle number (the shared state's counter).
        cycles = int(getattr(state, "cycles", 0) or 0)
        check = health_probe.select_check(cycles, int(args.fidelity_every))
        if check == "fidelity":
            outcome = await health_probe.probe_fidelity(config)
        else:
            outcome = health_probe.probe_health(config)

        new_state = health_probe.evaluate(
            state, [outcome], threshold=int(args.threshold)
        )
        transition = health_probe._detect_transition(state, new_state)

        # E8 — the pending notice is set AT THE SAME SAVE that records the
        # transition edge (a death between the save and the delivery would
        # lose the CURRENT alert otherwise).  ``pending_since`` is a
        # whole-second epoch INT (N-04 — a float would reload as a STRING
        # and kill the grace comparison).
        if transition in ("alert", "recovery"):
            new_state.pending_notice = transition
            new_state.pending_since = _now_epoch_seconds()

        parent = Path(state_file).parent
        if str(parent):
            parent.mkdir(parents=True, exist_ok=True)
        health_probe.save_state_atomic(state_file, new_state)

    # ── DELIVERY (outside the lock — §5.3 item 4) ─────────────────
    pending = getattr(new_state, "pending_notice", "") or ""
    pending_since = _pending_since_int(new_state)
    pending_age = max(0, _now_epoch_seconds() - pending_since)
    grace = _pending_grace_seconds()
    # The gate COMPARES the deferred-clear marker with the file's pending:
    # a pending that was already delivered is NEVER re-delivered.  An
    # INHERITED pending (one this leg did not create) is re-delivered only
    # OUTSIDE the grace window — the writer's delivery window is protected
    # and the duplicates are bounded.
    should_deliver = (
        bool(pending)
        and not ownership.pending_awaits_clear(new_state)
        and (
            transition in ("alert", "recovery")
            or pending_age >= grace
        )
    )
    delivered: list[dict[str, Any]] = []
    delivered_payload: tuple[str, int] | None = None
    ok_to_clear = False
    if should_deliver:
        if pending == "alert":
            message = health_probe.build_alert_payload(
                new_state, host=host, threshold=int(args.threshold)
            )
        else:
            message = health_probe.build_recovery_payload(new_state, host=host)
        delivered_payload = (pending, int(new_state.pending_since or 0))
        if capture_only:
            # The runner-level capture record (this CLI owns --capture-file).
            # The delivery module's OWN capture seam writes one line per
            # surface; the env var below points that seam at the SAME file so
            # the operator sees every capture record in one place.
            os.environ["RAG_HEALTH_CAPTURE_FILE"] = args.capture_file
            _append_capture(
                args.capture_file,
                {
                    "record": "runner-transition",
                    "captured_at": _now_iso(),
                    "notice_kind": pending,
                    "host": host,
                    "check": check,
                    "state_file": state_file,
                    "payload": _sanitise(message, secret),
                },
            )
        engine = _build_engine(env)
        try:
            outcomes = await delivery.deliver_rag_health_notice(
                message=message,
                notice_kind=pending,
                engine=engine,
                capture_only=capture_only,
            )
        except Exception as exc:  # noqa: BLE001
            # The state was already saved (crash-safe order: save, then
            # notify — a crash between the two must not re-fire a duplicate
            # alert), so this transition IS consumed.  ``deliver_rag_health_
            # notice`` is documented NEVER to raise, so an exception here is
            # an unexpected internal error (exit 1) — an UNDELIVERED notice
            # is the normal return path below (exit 4), not this branch.
            raise _DeliveryError(
                f"delivery of the {pending} notice failed: "
                f"{type(exc).__name__}: {exc}"
            ) from exc
        for delivery_outcome in outcomes:
            delivered.append(
                {
                    "surface": str(getattr(delivery_outcome, "surface", "unknown")),
                    "delivered": bool(getattr(delivery_outcome, "delivered", False)),
                    "captured": bool(getattr(delivery_outcome, "captured", False)),
                }
            )
        # N3 — the clear predicate is ``delivered=True`` OR
        # ``captured=True`` (capture is the evidence sink).  A FAILED
        # delivery leaves the pending set: the retry is intended
        # behaviour, not a storm (N1c).
        ok_to_clear = any(
            bool(getattr(outcome_row, "delivered", False))
            or bool(getattr(outcome_row, "captured", False))
            for outcome_row in outcomes or ()
        )

    # ── RE-LOCK → RE-LOAD → CLEAR IF IT STILL MATCHES (N1a/F-05) ───
    # The re-lock is retried with a BOUNDED wait: the peer holds the flock
    # across its own load -> probe -> evaluate -> save, i.e. across an HTTP
    # request — so a single non-blocking attempt is not enough.  When the
    # lock cannot be taken within the budget the durable stamp is SKIPPED
    # (NEVER an unlocked write): the pending survives without a marker and
    # the next process re-delivers it ONCE after the grace — a bounded
    # duplicate, which is the acceptable trade (a lost peer edge is not).
    deferred = False
    relock_degraded = False
    relock_waited = 0.0
    if delivered_payload is not None and ok_to_clear:
        cleared, relock_waited, relock_degraded = await _relock_and_clear(
            state_file, delivered_payload, ownership, health_probe
        )
        deferred = not cleared
        if cleared:
            print(
                "rag-health-probe: the post-delivery re-lock succeeded "
                f"(waited {relock_waited:.1f}s) — the delivered pending was "
                "cleared under the lock",
                file=sys.stderr,
            )
        elif relock_degraded:
            # NP1 — the lock is UNAVAILABLE, not busy: the clear can NEVER
            # succeed while the degradation lasts, so the pending will
            # RE-DELIVER on every cycle after the grace (the in-process room
            # cap does not bind this leg).  The cure is OBSERVABILITY: the
            # distinct ``lock_degraded`` reason in the receipt plus a
            # RATE-LIMITED WARNING here.  NEVER an unlocked write.
            if ownership.claim_lock_degraded_warning(state_file):
                print(
                    "rag-health-probe: lock_degraded: the post-delivery "
                    "re-lock could not take the UNAVAILABLE state lock (the "
                    f"lock FILE could not be opened; waited {relock_waited:.1f}s)"
                    " — the durable stamp was SKIPPED (no unlocked write): the "
                    "pending survives and is re-delivered on every cycle after "
                    "the grace",
                    file=sys.stderr,
                )
        else:
            print(
                "rag-health-probe: the post-delivery re-lock stayed busy for "
                f"{relock_waited:.1f}s — the durable stamp was SKIPPED (no "
                "unlocked write): the pending survives and the next process "
                "re-delivers it once after the grace",
                file=sys.stderr,
            )

    reason = _cycle_reason(
        str(getattr(outcome, "reason", "") or ""), lease_reason
    )
    if delivered_payload is not None and not ok_to_clear:
        reason = f"delivery failed: {reason}"
    if relock_degraded:
        # NP1 — the state lock is UNAVAILABLE (DEGRADED), not merely busy:
        # the clear can NEVER succeed while the degradation lasts, so the
        # pending RE-DELIVERS on every cycle after the grace — the bounded
        # duplicate has become an UNBOUNDED one, and the in-process room cap
        # does not bind this leg.  The cure is OBSERVABILITY, not a cleared
        # marker: this distinct reason plus a RATE-LIMITED WARNING.  NEVER an
        # unlocked write (that would re-open the lost-alert direction).
        reason = (
            f"{ownership.REASON_LOCK_DEGRADED}: the post-delivery re-lock "
            "could not take the UNAVAILABLE state lock (the lock FILE could "
            "not be opened) — the durable stamp was SKIPPED (no unlocked "
            "write); the pending survives and is re-delivered on every cycle "
            "after the grace"
        )
    elif deferred:
        reason = (
            f"{ownership.REASON_PENDING_CLEAR_DEFERRED}: the state lock "
            f"stayed busy for {relock_waited:.1f}s — the durable stamp was "
            "SKIPPED (no unlocked write); the pending survives and is "
            "re-delivered once after the grace"
        )
    elif lock_degraded:
        reason = (
            f"{ownership.REASON_LOCK_DEGRADED}: the state lock FILE could not "
            "be opened — this cycle ran WITHOUT the cross-process lock; the "
            f"deferred-clear is REFUSED ({reason})"
        )
    return _receipt(
        skipped=False,
        transition=transition,
        check=check,
        host=host,
        checked_at=str(getattr(outcome, "checked_at", "") or now.isoformat()),
        state=new_state,
        state_file=state_file,
        reason=_sanitise(reason, secret),
        delivered=delivered,
    )


def _cycle_reason(probe_reason: str, lease_reason: str) -> str:
    """The receipt's reason: the lease regime, then the probe's own reason.

    The lease regime is ALWAYS visible in a probing cycle's receipt: it is
    what tells the operator whether the net runs in the healthy regime
    (~60 requests/hour) or the degraded one (≤ ~120 requests/hour).
    """
    if lease_reason and lease_reason != "owner_lease":
        return f"{probe_reason} [{lease_reason}]"
    return probe_reason


async def _relock_and_clear(
    state_file: str,
    payload: tuple[str, int],
    ownership: Any,
    health_probe: Any,
) -> tuple[bool, float, bool]:
    """Re-take the state lock (BOUNDED retry) and clear the delivered pending.

    The peer holds the flock across its own load -> probe -> evaluate ->
    save, i.e. across an HTTP request, so a single non-blocking attempt is
    not enough: the lock is polled every :data:`RELOCK_RETRY_INTERVAL_SECONDS`
    for at most :data:`RELOCK_RETRY_TOTAL_WAIT_SECONDS` in total.

    **NEVER AN UNLOCKED WRITE.**  When the budget is exhausted the durable
    stamp is SKIPPED — the pending survives without a marker and the next
    process re-delivers it ONCE after the grace (F23's accepted, bounded
    damage).  An unlocked read-modify-write of the whole state file would
    instead risk CLOBBERING the peer's concurrent update — and the update
    in that window is a fresh alert/recovery edge: a LOST alert, not a
    duplicate.  A bounded duplicate is the acceptable trade; a lost alert
    is not.

    Returns ``(cleared, waited_seconds, degraded)``.  ``degraded`` is True
    when the lock FILE could not be opened (NP1 — the lock is UNAVAILABLE,
    not merely busy: the clear can NEVER succeed while the degradation
    lasts, so the pending re-delivers on every cycle and the receipt must
    say WHY).
    """
    deadline = time.monotonic() + RELOCK_RETRY_TOTAL_WAIT_SECONDS
    waited = 0.0
    degraded = False
    while True:
        with ownership.state_lock(state_file) as acquired:
            if acquired is True:
                return _clear_delivered_pending_locked(
                    state_file, payload, ownership, health_probe
                ), waited, degraded
            if acquired is None:
                # NP1 — the lock FILE is UNAVAILABLE (DEGRADED), not merely
                # busy: no peer can hold a lock it cannot open, so the retry
                # cannot succeed while the degradation lasts.  The retry
                # still runs (a transient FS error may heal) — only the
                # OUTCOME is classified, so the receipt says WHY the clear
                # did not happen.
                degraded = True
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return False, waited, degraded
        nap = min(RELOCK_RETRY_INTERVAL_SECONDS, remaining)
        await asyncio.sleep(nap)
        waited += nap


def _clear_delivered_pending_locked(
    state_file: str,
    payload: tuple[str, int],
    ownership: Any,
    health_probe: Any,
) -> bool:
    """The LOCKED post-delivery clear (N1a) + the durable marker.

    Under the lock, exactly as the daemon leg does it: stamp the delivered
    payload (the marker) and clear the pending ONLY IF it still matches the
    delivered payload (the N1a predicate).  A pending that a peer already
    replaced is NOT resurrected, and no dangling marker is left behind
    (``clear_stale_marker``).

    Returns ``True`` when the pending was cleared.
    """
    current = health_probe.load_state(state_file)
    ownership.mark_pending_delivered(
        current, kind=payload[0], since=int(payload[1])
    )
    if ownership.clear_delivered_pending(current, payload):
        health_probe.save_state_atomic(state_file, current)
        return True
    # A peer already handled it (or replaced it): do NOT resurrect a
    # pending this leg did not win, and do NOT leave a dangling marker.
    if ownership.clear_stale_marker(current):
        health_probe.save_state_atomic(state_file, current)
    return False


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="rag_health_probe.py",
        description=(
            "Run ONE out-of-daemon RAG-dependency health-probe cycle "
            "(no daemon, no Manager, no event loop of the daemon's)."
        ),
        epilog=(
            "The receipt is ALWAYS the last line of stdout; with --json, stdout "
            "carries the receipt and nothing else.\n"
            "Exit codes: 0 = a cycle completed and (no notice was due OR at least "
            "one surface delivered it OR capture-only captured it) | 1 = unexpected "
            "internal error | 2 = usage error | 3 = configuration error (no "
            "LIGHTRAG_HOST and no --host) | 4 = a notice was due, capture is OFF and "
            "NO surface delivered it | 5 = --check-surfaces: at least one surface "
            "did not resolve."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="run exactly one cycle (the runner is one-shot by construction; "
        "this flag is the explicit spelling the unit uses)",
    )
    parser.add_argument(
        "--env-file",
        required=True,
        help="env file to read the allowlisted configuration from "
        "(LIGHTRAG_*, SYSTEM_ENCRYPTION_KEY, ENSEMBLE_NOTIFY_USER_*; "
        "DATABASE_URL / POSTGRES_* feed the delivery engine)",
    )
    parser.add_argument(
        "--state-file",
        default=None,
        help="durable probe state file (default: the SHARED resolution — the "
        "env RAG_HEALTH_STATE_FILE, else the core's default_state_path()). "
        "The daemon leg MUST resolve the SAME path or the shared latch "
        "splits (F3)",
    )
    parser.add_argument(
        "--host",
        default=None,
        help="override the RAG base URL (the BAD-host mutation-proof seam; "
        "overrides LIGHTRAG_HOST from the env file)",
    )
    parser.add_argument(
        "--interval",
        type=float,
        default=float(_CORE_PROBE_INTERVAL_SECONDS),
        help="minimum gap between probes in seconds (default: %(default)s)",
    )
    parser.add_argument(
        "--threshold",
        type=int,
        default=int(_CORE_FAILURE_THRESHOLD),
        help="consecutive failures before an alert fires (default: %(default)s)",
    )
    parser.add_argument(
        "--fidelity-every",
        type=int,
        default=int(_CORE_FIDELITY_EVERY_N),
        help="run the fidelity POST every N cycles (default: %(default)s)",
    )
    parser.add_argument(
        "--capture-only",
        action="store_true",
        help="capture the payload; NEVER send it",
    )
    parser.add_argument(
        "--capture-file",
        default=DEFAULT_CAPTURE_FILE,
        help="capture sink for --capture-only (JSONL, default: %(default)s)",
    )
    parser.add_argument(
        "--check-surfaces",
        action="store_true",
        help="resolve the delivery surfaces WITHOUT sending anything (the "
        "read-only operator precheck; exit 0 = every surface resolves, "
        "exit 5 = at least one does not)",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="print ONLY the machine-readable receipt",
    )
    ns = parser.parse_args(argv)
    if ns.interval <= 0:
        parser.error("--interval must be > 0")
    if ns.threshold < 1:
        parser.error("--threshold must be >= 1")
    if ns.fidelity_every < 1:
        parser.error("--fidelity-every must be >= 1")
    if ns.state_file is not None and str(ns.state_file).strip() == "":
        parser.error("--state-file must not be empty")
    return ns


async def _check_surfaces(
    env: dict[str, str], delivery: Any
) -> tuple[bool, list[dict[str, Any]]]:
    """Resolve the delivery surfaces WITHOUT sending anything (A7).

    READ-ONLY: no Discord send, no room post, no ``notify_audit`` ledger
    row, no state-file write.  It answers the operator's question — "will
    an alert actually land?" — BEFORE the daemon is down and the alert
    has nowhere to go.

    The three checks are the ones the acceptance names: the notify
    kill-switch is not off, the seat binding resolves AND its stored
    credentials decrypt, and an active system ari room resolves.
    """
    results: list[dict[str, Any]] = []
    engine = _build_engine(env)

    # ── the ari-seat leg ──────────────────────────────────────────
    seat_ok = False
    seat_detail = ""
    notify_user = None
    bounds: dict[str, Any] = {}
    try:
        from daemon.tools import notify_user  # noqa: PLC0415
    except Exception as exc:  # noqa: BLE001
        seat_detail = (
            f"the notify tool could not be imported ({type(exc).__name__})"
        )
    if not seat_detail:
        try:
            bounds = notify_user._resolve_bounds(None)
        except Exception as exc:  # noqa: BLE001
            seat_detail = (
                f"the notify knobs could not be resolved ({type(exc).__name__})"
            )
    if not seat_detail and not bounds.get("enabled", True):
        seat_detail = (
            "the notify_user kill-switch is off "
            "(ENSEMBLE_NOTIFY_USER_ENABLED)"
        )
    if not seat_detail and engine is None:
        seat_detail = "no database engine — the seat leg cannot resolve"
    if not seat_detail:
        try:
            instance_repo = delivery._instance_repo(engine)
            binding, error = await delivery._resolve_ari_seat(
                notify_user, instance_repo
            )
        except Exception as exc:  # noqa: BLE001
            binding, error = None, (
                f"the seat resolution failed ({type(exc).__name__})"
            )
        if binding is None:
            seat_detail = error or "no chat instance is bound to a seat"
        else:
            # the credential decrypt (the house Fernet path)
            try:
                source_repo = delivery._source_repo(engine)
                source_row = await asyncio.to_thread(
                    source_repo.get_source_config, binding[1]
                )
                credentials, credential_detail = delivery._decrypt_credentials(
                    getattr(source_row, "credentials", None)
                )
            except Exception as exc:  # noqa: BLE001
                credentials, credential_detail = {}, (
                    f"the source row could not be read ({type(exc).__name__})"
                )
            if credential_detail:
                seat_detail = credential_detail
            else:
                seat_ok = True
                seat_detail = "bound and decryptable"
    results.append(
        {"surface": "ari-seat", "resolved": seat_ok, "detail": seat_detail}
    )

    # ── the ari-room leg ──────────────────────────────────────────
    room_ok = False
    room_detail = ""
    test_room_id = os.environ.get("RAG_HEALTH_TEST_ROOM_ID", "").strip()
    if engine is None:
        room_detail = "no database engine — the room leg cannot resolve"
    elif test_room_id:
        # The TEST-room override (the rig's real-send leg): the room leg
        # targets that room instead of the active system ari room.
        room_ok = True
        room_detail = "the test-room override resolves"
    else:
        try:
            from daemon.repositories.room.service import (  # noqa: PLC0415
                RoomChatService,
            )
            from daemon.services.joined_room_context import (  # noqa: PLC0415
                SYSTEM_ROOM_KIND_ARI,
            )

            service = RoomChatService(engine)
            repo = getattr(service, "_repo", None)
            if repo is None:
                room_detail = "the room repository is unavailable"
            else:
                room = await asyncio.to_thread(
                    repo.find_active_system_room_by_kind,
                    SYSTEM_ROOM_KIND_ARI,
                )
                if not room:
                    room_detail = "no active system ari room"
                else:
                    room_ok = True
                    room_detail = "the system ari room is active"
        except Exception as exc:  # noqa: BLE001
            room_detail = f"the room resolution failed ({type(exc).__name__})"
    results.append(
        {"surface": "ari-room", "resolved": room_ok, "detail": room_detail}
    )

    return (all(entry["resolved"] for entry in results), results)


def _print_human(receipt: dict[str, Any]) -> None:
    consecutive = receipt.get("consecutive", {})
    print(
        "rag-health-probe: check={check} transition={transition} skipped={skipped} "
        "host={host} alert_active={alert} consecutive(health={h},fidelity={f}) "
        "state={state}".format(
            check=receipt.get("check"),
            transition=receipt.get("transition"),
            skipped=receipt.get("skipped"),
            host=receipt.get("host"),
            alert=receipt.get("alert_active"),
            h=consecutive.get("health"),
            f=consecutive.get("fidelity"),
            state=receipt.get("state_file"),
        )
    )
    if receipt.get("reason"):
        print(f"rag-health-probe: reason: {receipt.get('reason')}")
    for entry in receipt.get("delivered", []):
        print(
            "rag-health-probe: delivery surface={surface} delivered={delivered} "
            "captured={captured}".format(
                surface=entry.get("surface"),
                delivered=entry.get("delivered"),
                captured=entry.get("captured"),
            )
        )


def _notice_undelivered(receipt: dict[str, Any], *, capture_only: bool) -> bool:
    """The exit-4 projection: a notice was DUE, capture is OFF and NO surface
    delivered it.

    Capture-only is never "undelivered" (the notice was captured, and the
    mutation proof depends on exit 0).  The receipt keeps the per-surface
    outcomes either way; this only decides the exit code.
    """
    if capture_only:
        return False
    if receipt.get("transition") not in ("alert", "recovery"):
        return False
    outcomes = receipt.get("delivered") or []
    return not any(
        bool(entry.get("delivered")) or bool(entry.get("captured"))
        for entry in outcomes
    )


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)

    try:
        core = _load_core()
    except _MissingDependency as exc:
        print(f"rag-health-probe: {exc}", file=sys.stderr)
        return EXIT_INTERNAL

    try:
        ownership = _load_ownership()
    except _MissingDependency as exc:
        print(f"rag-health-probe: {exc}", file=sys.stderr)
        return EXIT_INTERNAL

    try:
        env = _load_env(args.env_file)
    except _ConfigError as exc:
        print(f"rag-health-probe: {exc}", file=sys.stderr)
        return EXIT_CONFIG

    # ── the READ-ONLY surface precheck (A7) ─────────────────────────
    # It runs BEFORE the config resolution: it does not probe the RAG
    # host, it does not touch the state file and it sends nothing.
    if args.check_surfaces:
        return _run_surface_check(args, core, ownership, env)

    # A capture-only leg is a SILENT DEAD ALERT (fold-in i / A10): the
    # operator must see it in the journal, not infer it from silence.
    if _truthy(os.environ.get(ownership.CAPTURE_ONLY_ENV)):
        print(
            f"rag-health-probe: WARNING — {ownership.CAPTURE_ONLY_ENV} is set: every "
            "notice is CAPTURED, never sent (no chat, no room post, no "
            "ledger row). Unset it to arm real delivery.",
            file=sys.stderr,
        )

    try:
        config = _resolve_config(args.host, env)
    except Exception as exc:  # noqa: BLE001
        print(
            f"rag-health-probe: configuration error: {type(exc).__name__}: {exc}",
            file=sys.stderr,
        )
        return EXIT_CONFIG

    if not getattr(config, "host", None):
        print(
            "rag-health-probe: configuration error: no LIGHTRAG_HOST "
            f"(env file: {args.env_file}) and no --host",
            file=sys.stderr,
        )
        return EXIT_CONFIG

    try:
        receipt = asyncio.run(_run_cycle(args, core, ownership, config, env))
    except _ConfigError as exc:
        print(f"rag-health-probe: {exc}", file=sys.stderr)
        return EXIT_CONFIG
    except _DeliveryError as exc:
        print(f"rag-health-probe: delivery error: {_sanitise(exc)}", file=sys.stderr)
        return EXIT_INTERNAL
    except Exception as exc:  # noqa: BLE001
        print(
            "rag-health-probe: internal error: "
            f"{type(exc).__name__}: {_sanitise(exc)}",
            file=sys.stderr,
        )
        return EXIT_INTERNAL

    if not args.json:
        _print_human(receipt)
    print(json.dumps(receipt, ensure_ascii=False, sort_keys=True))
    if _notice_undelivered(receipt, capture_only=bool(args.capture_only)):
        return EXIT_UNDELIVERED
    return EXIT_OK


def _run_surface_check(
    args: argparse.Namespace,
    core: SimpleNamespace,
    ownership: Any,
    env: dict[str, str],
) -> int:
    """The ``--check-surfaces`` precheck (read-only, exit 0/5).

    The receipt keeps the documented key set; in this mode ``delivered``
    is EMPTY (nothing was delivered — the precheck never sends) and the
    per-surface outcomes ride in the ``reason`` (the human output prints
    them line by line).
    """
    _apply_env(env)
    state_file = args.state_file or ownership.resolve_state_path()
    now = datetime.now(timezone.utc)
    try:
        ok, surfaces = asyncio.run(_check_surfaces(env, core.delivery))
    except Exception as exc:  # noqa: BLE001
        print(
            "rag-health-probe: surface check failed: "
            f"{type(exc).__name__}: {_sanitise(exc)}",
            file=sys.stderr,
        )
        return EXIT_INTERNAL

    summary = "; ".join(
        f"{entry['surface']}={'ok' if entry['resolved'] else 'unavailable'}"
        + (f" ({entry['detail']})" if entry["detail"] else "")
        for entry in surfaces
    )
    receipt = {
        "ok": bool(ok),
        "skipped": True,
        "transition": "none",
        "check": "none",
        "host": "",
        "checked_at": now.isoformat(),
        "consecutive": {"health": 0, "fidelity": 0},
        "reason": _sanitise(f"surfaces: {summary}"),
        "alert_active": False,
        "state_file": state_file,
        "delivered": [],
    }
    if not args.json:
        for entry in surfaces:
            print(
                "rag-health-probe: surface={surface} resolved={resolved} "
                "detail={detail}".format(
                    surface=entry["surface"],
                    resolved=entry["resolved"],
                    detail=entry["detail"],
                )
            )
    print(json.dumps(receipt, ensure_ascii=False, sort_keys=True))
    return EXIT_OK if ok else EXIT_SURFACES


if __name__ == "__main__":
    raise SystemExit(main())
