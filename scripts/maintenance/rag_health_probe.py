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
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import sys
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
    """Append one JSONL record to the capture sink (mode 0600 on creation)."""
    target = Path(path)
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


# ---------------------------------------------------------------------------
# The cycle
# ---------------------------------------------------------------------------
def _detect_transition(previous: Any, current: Any) -> str:
    """Derive the transition: ``none`` | ``alert`` | ``recovery``.

    The alert-active EDGE is the primary signal (it is exactly the
    threshold crossing); the recorded ``last_transition`` is the fallback
    for a core that reports transitions differently.
    """
    was_active = bool(getattr(previous, "alert_active", False))
    now_active = bool(getattr(current, "alert_active", False))
    if not was_active and now_active:
        return "alert"
    if was_active and not now_active:
        return "recovery"
    recorded = getattr(current, "last_transition", None)
    if recorded in ("alert", "recovery") and recorded != getattr(
        previous, "last_transition", None
    ):
        return str(recorded)
    return "none"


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
    config: Any,
    env: dict[str, str],
) -> dict[str, Any]:
    """Run EXACTLY ONE probe cycle and return the receipt."""
    health_probe = core.health_probe
    delivery = core.delivery

    state_file = args.state_file or health_probe.default_state_path()
    state = health_probe.load_state(state_file)

    host = _strip_userinfo(getattr(config, "base_url", "") or "")
    secret = getattr(config, "api_key", None) or None

    now = datetime.now(timezone.utc)
    last_probe = _parse_ts(getattr(state, "last_probe_at", None))
    if last_probe is not None:
        elapsed = (now - last_probe).total_seconds()
        min_gap = max(0.0, float(args.interval) * (1.0 - JITTER_FRACTION))
        if elapsed < min_gap:
            reason = (
                f"skipped: last probe {elapsed:.1f}s ago "
                f"(min gap {min_gap:.1f}s)"
            )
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

    # ONE request per cycle: the fidelity POST on 1 cycle in N, the health
    # GET on the others (2 health GETs + 1 fidelity POST per 3 cycles).
    cycles = int(getattr(state, "cycles", 0) or 0)
    fidelity_every = max(1, int(args.fidelity_every))
    check = (
        "fidelity"
        if (cycles % fidelity_every) == (fidelity_every - 1)
        else "health"
    )
    if check == "fidelity":
        outcome = await health_probe.probe_fidelity(config)
    else:
        outcome = health_probe.probe_health(config)

    new_state = health_probe.evaluate(state, [outcome], threshold=int(args.threshold))
    parent = Path(state_file).parent
    if str(parent):
        parent.mkdir(parents=True, exist_ok=True)
    health_probe.save_state_atomic(state_file, new_state)

    transition = _detect_transition(state, new_state)
    delivered: list[dict[str, Any]] = []

    if transition in ("alert", "recovery"):
        if transition == "alert":
            message = health_probe.build_alert_payload(
                new_state, host=host, threshold=int(args.threshold)
            )
        else:
            message = health_probe.build_recovery_payload(new_state, host=host)
        if args.capture_only:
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
                    "notice_kind": transition,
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
                notice_kind=transition,
                engine=engine,
                capture_only=bool(args.capture_only),
            )
        except Exception as exc:  # noqa: BLE001
            # The state was already saved (crash-safe order: save, then
            # notify — a crash between the two must not re-fire a duplicate
            # alert), so this transition IS consumed.  ``deliver_rag_health_
            # notice`` is documented NEVER to raise, so an exception here is
            # an unexpected internal error (exit 1) — an UNDELIVERED notice
            # is the normal return path below (exit 4), not this branch.
            raise _DeliveryError(
                f"delivery of the {transition} notice failed: "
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

    reason = _sanitise(getattr(outcome, "reason", ""), secret)
    return _receipt(
        skipped=False,
        transition=transition,
        check=check,
        host=host,
        checked_at=str(getattr(outcome, "checked_at", "") or now.isoformat()),
        state=new_state,
        state_file=state_file,
        reason=reason,
        delivered=delivered,
    )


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
            "NO surface delivered it."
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
        default=str(REPO_ROOT / ".env"),
        help="env file to read the allowlisted configuration from "
        "(LIGHTRAG_*, SYSTEM_ENCRYPTION_KEY, ENSEMBLE_NOTIFY_USER_*; "
        "DATABASE_URL / POSTGRES_* feed the delivery engine) (default: %(default)s)",
    )
    parser.add_argument(
        "--state-file",
        default=None,
        help="durable probe state file (default: the core's default_state_path())",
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
        "--json",
        action="store_true",
        help="print ONLY the machine-readable receipt",
    )
    return parser.parse_args(argv)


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
        env = _load_env(args.env_file)
    except _ConfigError as exc:
        print(f"rag-health-probe: {exc}", file=sys.stderr)
        return EXIT_CONFIG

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
        receipt = asyncio.run(_run_cycle(args, core, config, env))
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


if __name__ == "__main__":
    raise SystemExit(main())
