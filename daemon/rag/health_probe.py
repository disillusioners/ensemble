"""``daemon.rag.health_probe`` — the DETECTOR half of the RAG dependency health probe.

WHY THIS EXISTS
---------------
The daemon's BOOT gate (``daemon.rag.config.auto_test_rag``, called from the
``daemon/api.py`` lifespan) probes the RAG (LightRAG) dependency exactly ONCE,
at start-up.  With ``RAG_IS_REQUIRED=true`` a failed probe makes the daemon
REFUSE TO START.  On 2026-12-21 that produced 336 failed boots and a 4h10m
outage: nobody learned that RAG was down until a restart failed.

This module is the DETECTOR half: a periodic, READ-ONLY probe of the same
dependency with DURABLE, edge-triggered state so an outage is announced once
(an alert) and closed once (a recovery) — even across daemon restarts.

FENCES (binding)
----------------
* This module NEVER changes the boot gate, ``RAG_IS_REQUIRED``,
  ``daemon/rag/config.py`` or any daemon start-up path.  It is a pure core:
  probe -> fold into state -> build a payload.  Something else runs it.
* READ-ONLY against the RAG host: a ``GET /health`` and the EXACT auto-test
  ``POST /query/data``.  No corpus/document queries, no other writes.
* The fidelity probe REUSES ``daemon.rag.config._attempt_auto_test`` AS-IS so
  the request body/headers/timeout can never drift from the boot gate's own
  test.  That matters: the auto-test body is ``mode="naive"`` — the graph
  retrieval modes (``mix``/``local``/``global``/``hybrid``) answer HTTP 500
  (the v0.32.1 hotfix), so a hand-rolled copy using ``"mix"`` would report a
  HEALTHY RAG as broken.
* Importing a private helper across modules is the HOUSE PRECEDENT
  (``daemon/services/disk_watchdog/human_alert.py`` imports
  ``notify_user._target_hash``, ``notify_user._SOURCE_ID_RE``,
  ``notify_user._audit_repo_for``).

THE STATE MACHINE (edge-triggered, two INDEPENDENT streaks)
------------------------------------------------------------
The cheap health check and the fidelity check keep SEPARATE counters: a
healthy health-probe resets ONLY the health streak, a healthy fidelity-probe
resets ONLY the fidelity streak.  The ALERT fires when EITHER streak reaches
the threshold.

* one alert per outage: the streak may keep climbing while ``alert_active``
  stays true, but NO second alert fires (no alarm storm);
* recovery: an OK outcome while ``alert_active`` is true transitions to
  ``"recovery"`` ONLY when BOTH streaks are healthy (a partial outage does
  not recover and does not re-alert);
* a single failure never transitions (``last_transition`` stays ``""``).

The state is DURABLE because the probe must work with the daemon DEAD: an
ATOMIC JSON file (tmp file + fsync + ``os.replace``) at
``$XDG_STATE_HOME/ensemble/rag-health-state.json``, falling back to
``~/.local/state/ensemble/rag-health-state.json`` (house precedent:
``scripts/maintenance/disk_inflight_detector.py`` writes
``disk-inflight-state.json`` there).  NOT a DB row.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import tempfile
import time
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Sequence

import httpx

from .config import (
    AUTO_TEST_TIMEOUT,
    RAGConfig,
    _attempt_auto_test,
    _sanitize_workspace,
)

logger = logging.getLogger(__name__)


# ── the public contract (three sibling modules code against these) ──────

#: The cadence the runner SHOULD use between probe cycles (seconds).
DEFAULT_PROBE_INTERVAL_SECONDS = 60

#: Consecutive failures on ONE streak before the alert fires.
DEFAULT_FAILURE_THRESHOLD = 3

#: Run the fidelity (auto-test) probe every N-th health cycle.
DEFAULT_FIDELITY_EVERY_N = 3

#: The durable state file name.
DEFAULT_STATE_FILENAME = "rag-health-state.json"


# ── internal constants ─────────────────────────────────────────────────

#: The dependency name carried in every payload.
DEPENDENCY_NAME = "lightrag"

#: The health GET's own timeout — the endpoint is cheap.
DEFAULT_HEALTH_TIMEOUT_SECONDS = 10.0

#: The cap on the redacted detail/message carried by a failure reason.
MAX_REASON_DETAIL_CHARS = 120

#: The cap on an alert/recovery payload body (the notify_user body cap).
MAX_PAYLOAD_CHARS = 2000

#: Grace added around the REUSED auto-test so its OWN httpx timeout
#: (``AUTO_TEST_TIMEOUT``) fires FIRST and returns its clean reason string
#: instead of an asyncio cancellation.
_FIDELITY_GRACE_SECONDS = 5.0

#: The redaction marker.
_REDACTED = "[REDACTED]"

#: ``scheme://user:pass@host`` — the userinfo is dropped whole.
_URL_USERINFO_RE = re.compile(r"(?i)\b([a-z][a-z0-9+.\-]*://)([^/\s@]+)@")

#: ``key: value`` / ``key=value`` for sensitive keys.
_SENSITIVE_KV_RE = re.compile(
    r"(?i)(?<![\w-])("
    r"api[_-]?key|apikey|x-api-key|authorization|auth[_-]?token|access[_-]?token|"
    r"password|passwd|secret|token|bearer"
    r")(\s*[:=]\s*)(\")?([^\s\";,}]+)"
)

#: A bare ``Bearer <token>`` / ``Basic <token>``.
_BEARER_RE = re.compile(r"(?i)\b(bearer|basic)\s+([A-Za-z0-9._\-+/=]{6,})")

#: A credential-SHAPED token (``sk-...``), redacted even when the exact
#: secret is unknown to the caller (e.g. ``evaluate`` folding a raw reason).
_CREDENTIAL_TOKEN_RE = re.compile(r"\b(sk-[A-Za-z0-9\-_]{6,})")

#: HTTP status shapes, in priority order.
_HTTP_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?i)lightrag error (\d{3})(?:\s*:\s*)?(.*)"),
    re.compile(r"(?i)\bhttp(?: status)?[ :]+(\d{3})(?:\s*:\s*)?(.*)"),
    re.compile(r"(?i)\bstatus(?: code)?[ :]+(\d{3})(?:\s*:\s*)?(.*)"),
)

#: Transport shapes, in priority order: (pattern, classification).
_TRANSPORT_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"(?i)^(timeout after\b.*)$"), "Timeout"),
    (re.compile(r"(?i)^connection refused[:\s]*(.*)$"), "ConnectError"),
    (re.compile(r"(?i)^server disconnected[:\s]*(.*)$"), "RemoteProtocolError"),
)

#: A generic ``SomeError: message`` transport shape.
_EXCEPTION_TYPE_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*(?:Error|Exception|Timeout))(?::\s*(.*))?$")


# ── the data shapes ─────────────────────────────────────────────────────


@dataclass(frozen=True)
class RagProbeOutcome:
    """One probe result.

    ``check`` is ``"health"`` (the cheap GET) or ``"fidelity"`` (the reused
    auto-test).  ``reason`` is EMPTY-ish for a success and a SHORT,
    SECRET-FREE classification for a failure.
    """

    check: str
    ok: bool
    reason: str
    checked_at: str
    latency_ms: int


@dataclass
class RagHealthState:
    """The durable probe state — two independent streaks, edge-triggered."""

    cycles: int = 0
    health_consecutive_failures: int = 0
    fidelity_consecutive_failures: int = 0
    health_first_failure_at: str = ""
    fidelity_first_failure_at: str = ""
    last_failure_at: str = ""
    last_failure_reason: str = ""
    last_probe_at: str = ""
    alert_active: bool = False
    alert_fired_at: str = ""
    recovery_at: str = ""
    last_transition: str = ""  # "" | "alert" | "recovery"
    # ── the PENDING-NOTICE protocol (E8 adopted in-lane, §5.3 item 6) ──
    #: The notice awaiting delivery across a crash window:
    #: ``"alert" | "recovery" | ""`` (empty = none). Set AT THE SAME
    #: SAVE that records the transition edge; cleared by the delivery
    #: writer in the post-delivery re-lock/re-load step (N1a) ONLY IF
    #: the re-loaded pending still matches the payload just delivered.
    pending_notice: str = ""
    #: Whole-second EPOCH (INT — NOT float, NOT str) of the moment the
    #: pending was set; the grace-window reference (N1b). WHY INT (N-04,
    #: leader ruling 2026-12-21): the shared loader coerces numerically
    #: ONLY ``bool`` defaults and ``int`` defaults; every OTHER default —
    #: ``float`` included — falls to the ``str(value)`` branch, so a float
    #: field would RELOAD AS A STRING and ``now - pending_since`` would
    #: raise TypeError, silently skipping the clearing write (the pending
    #: would become immortal). The loader is NOT edited for this.
    #: (Cited by SYMBOL on purpose: the loader's ``isinstance(default, bool)``
    #: branch, its ``isinstance(default, int)`` branch and the
    #: ``str(value)`` fallback — line numbers rot on every edit.)
    pending_since: int = 0
    #: F-05 DEFERRED-CLEAR MARKER (a MECHANISM, not a record) — the
    #: DELIVERED payload as ``"<kind>:<pending_since>"`` ("" = none),
    #: written ONLY under the state lock. Meaning: "this pending was
    #: already delivered; it awaits only its clear". The next locked
    #: cycle clears the pending WITHOUT re-delivering it, and NO leg
    #: re-delivers a pending carrying it (the helpers live in
    #: ``daemon/rag/health_probe_ownership.py``: ``pending_awaits_clear``,
    #: ``pending_delivered_payload``, ``mark_pending_delivered``,
    #: ``clear_delivered_pending``). Declared STR (never float/dict): the
    #: shared loader's ``str(value)`` branch round-trips it exactly, and
    #: a float would reload as a STRING anyway (the exact N-04 trap this
    #: avoids). A marker that fails to parse is treated as ABSENT
    #: (fail-safe: a bounded duplicate, never a stuck pending).
    pending_clear_deferred: str = ""


# The dataclass fields are only known after the class body — fill it in now.
_STATE_FIELDS = tuple(RagHealthState.__dataclass_fields__.keys())


# ── small helpers ──────────────────────────────────────────────────────


def _now_iso() -> str:
    """The house timestamp posture: naive-UTC ISO-8601, second precision."""
    return datetime.now(timezone.utc).replace(tzinfo=None).isoformat(timespec="seconds")


def _elapsed_ms(started: float) -> int:
    """Milliseconds since ``started`` (a monotonic clock reading)."""
    return max(0, int((time.monotonic() - started) * 1000))


def _collapse_ws(text: str) -> str:
    """Collapse every whitespace run (incl. newlines) into single spaces."""
    return " ".join(str(text or "").split())


def _probe_headers(config: RAGConfig) -> dict[str, str]:
    """The headers the auto-test sends (workspace + API key)."""
    headers: dict[str, str] = {}
    if config.workspace:
        headers["LIGHTRAG-WORKSPACE"] = _sanitize_workspace(config.workspace)
    if config.api_key:
        headers["X-API-Key"] = config.api_key
    return headers


def _config_secrets(config: RAGConfig) -> tuple[str, ...]:
    """The secret values that must never reach a stored reason."""
    secrets: list[str] = []
    if config.api_key:
        secrets.append(str(config.api_key))
    return tuple(secrets)


# ── the state file ─────────────────────────────────────────────────────


def default_state_path() -> str:
    """``$XDG_STATE_HOME/ensemble/rag-health-state.json``.

    Falls back to ``~/.local/state/ensemble/rag-health-state.json`` when
    ``XDG_STATE_HOME`` is unset (house precedent:
    ``scripts/maintenance/disk_inflight_detector.py``).
    """
    xdg = os.environ.get("XDG_STATE_HOME")
    base = xdg if xdg else os.path.join(os.path.expanduser("~"), ".local", "state")
    return os.path.join(base, "ensemble", DEFAULT_STATE_FILENAME)


def load_state(path: str | Path) -> RagHealthState:
    """Load the durable state.

    A MISSING file (first run) and an UNREADABLE/CORRUPT file both yield the
    defaults: the probe must not crash the caller, and a corrupt state must
    not keep the alert armed forever.  Both cases are logged.
    """
    target = Path(path)
    try:
        raw = target.read_text(encoding="utf-8")
    except FileNotFoundError:
        return RagHealthState()
    except OSError as exc:  # noqa: BLE001 — a read failure is never fatal
        logger.warning(
            "[rag-health] state read failed (%s: %s) — defaults",
            type(exc).__name__,
            exc,
        )
        return RagHealthState()

    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        logger.warning("[rag-health] state file corrupt (%s) — defaults", target)
        return RagHealthState()
    if not isinstance(data, dict):
        logger.warning("[rag-health] state file is not an object (%s) — defaults", target)
        return RagHealthState()

    kwargs: dict[str, Any] = {}
    for field_name in _STATE_FIELDS:
        if field_name not in data:
            continue
        value = data[field_name]
        default = RagHealthState.__dataclass_fields__[field_name].default
        if isinstance(default, bool):
            kwargs[field_name] = _as_bool(value)
        elif isinstance(default, int):
            try:
                kwargs[field_name] = int(value)
            except (TypeError, ValueError):
                continue
        else:
            kwargs[field_name] = "" if value is None else str(value)
    return RagHealthState(**kwargs)


def _as_bool(value: Any) -> bool:
    """A tolerant bool coercion (``"false"`` is False, not True)."""
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes", "on")
    return bool(value)


def save_state_atomic(path: str | Path, state: RagHealthState) -> None:
    """Write the state file ATOMICALLY: tmp file + fsync + ``os.replace``.

    The tmp file is created in the TARGET directory (same filesystem) so the
    rename is atomic; the directory is fsynced too, so the rename survives a
    crash.  A failure removes the tmp file and re-raises.
    """
    target = Path(path)
    directory = target.parent
    directory.mkdir(parents=True, exist_ok=True)

    payload = json.dumps(asdict(state), indent=2, sort_keys=True, ensure_ascii=False)
    fd, tmp_name = tempfile.mkstemp(prefix=target.name + ".", suffix=".tmp", dir=str(directory))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, target)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise

    # Best-effort: fsync the directory so the rename itself is durable.
    try:
        dir_fd = os.open(str(directory), os.O_RDONLY)
        try:
            os.fsync(dir_fd)
        finally:
            os.close(dir_fd)
    except OSError:  # noqa: BLE001 — not every filesystem allows this
        pass


# ── sanitisation ───────────────────────────────────────────────────────


def sanitize_reason(raw: str, secrets: Sequence[str] = ()) -> str:
    """Reduce a raw failure reason to a SHORT, SECRET-FREE classification.

    The result NEVER carries: the API key (or any other supplied secret),
    an ``authorization``/``bearer`` value, URL userinfo, a raw response body,
    or anything longer than :data:`MAX_REASON_DETAIL_CHARS` of detail.

    An HTTP error becomes ``"HTTP <code>: <redacted, truncated detail>"``; a
    transport error becomes ``"<ExceptionType>: <redacted, truncated message>"``.
    """
    text = _collapse_ws(raw)
    if not text:
        return ""

    text = _redact_secrets(text, secrets)
    text = _redact_bearer(text)
    text = _redact_sensitive_pairs(text)
    text = _redact_url_userinfo(text)
    text = _redact_credential_shapes(text)

    code, detail = _split_http(text)
    if code:
        return f"HTTP {code}: {_trim_detail(detail)}" if _trim_detail(detail) else f"HTTP {code}"

    kind, message = _split_transport(text)
    if kind:
        trimmed = _collapse_ws(message).strip()
        if len(trimmed) > MAX_REASON_DETAIL_CHARS:
            trimmed = trimmed[: MAX_REASON_DETAIL_CHARS - 3].rstrip() + "..."
        return f"{kind}: {trimmed}" if trimmed else kind

    return _trim_detail(text)


def _redact_secrets(text: str, secrets: Sequence[str]) -> str:
    """Replace every literal occurrence of a known secret."""
    for secret in secrets or ():
        if secret is None:
            continue
        value = str(secret)
        if len(value) < 4:  # too short to be a credential — would mangle prose
            continue
        text = text.replace(value, _REDACTED)
    return text


def _redact_bearer(text: str) -> str:
    """``Bearer <token>`` -> ``Bearer [REDACTED]``."""
    return _BEARER_RE.sub(lambda m: f"{m.group(1)} {_REDACTED}", text)


def _redact_sensitive_pairs(text: str) -> str:
    """``api_key=<value>`` / ``Authorization: <value>`` -> redacted value."""
    return _SENSITIVE_KV_RE.sub(
        lambda m: f"{m.group(1)}{m.group(2)}{m.group(3) or ''}{_REDACTED}",
        text,
    )


def _redact_url_userinfo(text: str) -> str:
    """``scheme://user:pass@host`` -> ``scheme://[REDACTED]@host``."""
    return _URL_USERINFO_RE.sub(lambda m: f"{m.group(1)}{_REDACTED}@", text)


def _redact_credential_shapes(text: str) -> str:
    """Redact a credential-SHAPED token (``sk-...``) whose exact value is unknown.

    The exact-secret redaction (the API key) needs the secret; this pass is
    the backstop for every other path (e.g. ``evaluate`` folding a reason
    that was not produced by a probe).
    """
    return _CREDENTIAL_TOKEN_RE.sub(_REDACTED, text)


def _split_http(text: str) -> tuple[str, str]:
    """Split an HTTP failure into ``(status_code, detail)`` (empty if none)."""
    for pattern in _HTTP_PATTERNS:
        match = pattern.search(text)
        if match:
            return match.group(1), (match.group(2) or "").strip()
    return "", ""


def _split_transport(text: str) -> tuple[str, str]:
    """Split a transport failure into ``(classification, message)``."""
    for pattern, kind in _TRANSPORT_PATTERNS:
        match = pattern.match(text)
        if match:
            return kind, (match.group(1) or "").strip()
    match = _EXCEPTION_TYPE_RE.match(text)
    if match:
        return match.group(1), (match.group(2) or "").strip()
    return "", ""


def _trim_detail(detail: str, limit: int = MAX_REASON_DETAIL_CHARS) -> str:
    """Trim a detail to ``limit`` chars, dropping a raw body entirely.

    A JSON body is NEVER carried: an object body keeps only its ``detail``
    string (when there is one), anything else becomes ``"response body
    omitted"``.
    """
    text = _collapse_ws(detail).strip()
    if not text:
        return ""
    text = _extract_detail(text)
    if len(text) > limit:
        text = text[: limit - 3].rstrip() + "..."
    return text


def _extract_detail(text: str) -> str:
    """Pull the useful detail out of a raw response body (or drop it)."""
    stripped = text.strip()
    if stripped.startswith("{"):
        try:
            parsed = json.loads(stripped)
        except (TypeError, ValueError):
            return "response body omitted"
        if isinstance(parsed, dict):
            inner = parsed.get("detail")
            if isinstance(inner, str) and inner.strip():
                return inner.strip()
        return "response body omitted"
    if stripped.startswith("[") and stripped.endswith("]"):
        return "response body omitted"
    # A non-JSON body (HTML or plain text) carries NO body content at all.
    return ""


# ── the probes ─────────────────────────────────────────────────────────


def probe_health(config: RAGConfig, *, timeout: float = 10.0) -> RagProbeOutcome:
    """The cheap primary probe: ``GET {base_url}/health``.

    READ-ONLY.  Never raises — a failure is an OUTCOME, not an exception.
    (Callers inside async code should offload it, e.g.
    ``await asyncio.to_thread(probe_health, config)``.)
    """
    checked_at = _now_iso()
    started = time.monotonic()

    if not config.is_configured:
        # No host configured -> the dependency is not in use; nothing to alert
        # about, and no streak to advance.
        return RagProbeOutcome(
            check="health",
            ok=True,
            reason="not configured",
            checked_at=checked_at,
            latency_ms=0,
        )

    headers = _probe_headers(config)
    url = f"{config.base_url}/health"
    try:
        with httpx.Client(timeout=httpx.Timeout(timeout), follow_redirects=False) as client:
            response = client.get(url, headers=headers)
            response.raise_for_status()
        return RagProbeOutcome(
            check="health",
            ok=True,
            reason="ok",
            checked_at=checked_at,
            latency_ms=_elapsed_ms(started),
        )
    except httpx.HTTPStatusError as exc:
        reason = _http_reason(exc)
    except httpx.TimeoutException:
        reason = f"timeout after {float(timeout):.1f}s"
    except httpx.ConnectError as exc:
        reason = f"ConnectError: {exc}"
    except httpx.RemoteProtocolError as exc:
        reason = f"RemoteProtocolError: {exc}"
    except Exception as exc:  # noqa: BLE001 — a probe never raises
        reason = f"{type(exc).__name__}: {exc}"

    return RagProbeOutcome(
        check="health",
        ok=False,
        reason=sanitize_reason(reason, _config_secrets(config)),
        checked_at=checked_at,
        latency_ms=_elapsed_ms(started),
    )


async def probe_fidelity(config: RAGConfig, *, timeout: float | None = None) -> RagProbeOutcome:
    """The fidelity probe — the EXACT auto-test POST, REUSED.

    ``daemon.rag.config._attempt_auto_test`` is called AS-IS, so the request
    body (``mode="naive"``), the headers and the timeout can never drift from
    the boot gate's own test.  The ``timeout`` argument is a caller-side
    WALL-CLOCK cap around that reused call; it defaults to
    ``daemon.rag.config.AUTO_TEST_TIMEOUT`` (the reused call's own timeout).
    """
    checked_at = _now_iso()
    started = time.monotonic()

    if not config.is_configured:
        return RagProbeOutcome(
            check="fidelity",
            ok=True,
            reason="not configured",
            checked_at=checked_at,
            latency_ms=0,
        )

    effective = float(timeout) if timeout is not None else float(AUTO_TEST_TIMEOUT)
    try:
        reason = await asyncio.wait_for(
            _attempt_auto_test(config),
            timeout=effective + _FIDELITY_GRACE_SECONDS,
        )
    except asyncio.TimeoutError:
        reason = f"timeout after {effective:.1f}s"
    except Exception as exc:  # noqa: BLE001 — a probe never raises
        reason = f"{type(exc).__name__}: {exc}"

    if reason is None:
        return RagProbeOutcome(
            check="fidelity",
            ok=True,
            reason="ok",
            checked_at=checked_at,
            latency_ms=_elapsed_ms(started),
        )

    return RagProbeOutcome(
        check="fidelity",
        ok=False,
        reason=sanitize_reason(reason, _config_secrets(config)),
        checked_at=checked_at,
        latency_ms=_elapsed_ms(started),
    )


def _http_reason(exc: httpx.HTTPStatusError) -> str:
    """Render an HTTP failure the way the auto-test renders it."""
    status = exc.response.status_code
    detail = ""
    try:
        payload = exc.response.json()
    except Exception:  # noqa: BLE001 — the body may not be JSON
        payload = None
    if isinstance(payload, dict):
        inner = payload.get("detail")
        if isinstance(inner, str):
            detail = inner
    if not detail:
        try:
            # Non-JSON body: carry NO body content (F6). Content type is
            # optional and not included here; only the status is kept.
            detail = ""
        except Exception:  # noqa: BLE001
            detail = ""
    return f"LightRAG error {status}: {detail}" if detail else f"LightRAG error {status}"


# ── the state machine ──────────────────────────────────────────────────


def evaluate(
    state: RagHealthState,
    outcomes: Sequence[RagProbeOutcome],
    *,
    threshold: int = DEFAULT_FAILURE_THRESHOLD,
) -> RagHealthState:
    """Fold the outcomes into a NEW state.

    NEVER mutates the argument; ``cycles`` grows by 1 per call.  The health
    streak and the fidelity streak are INDEPENDENT: a healthy health-probe
    resets ONLY the health streak and vice versa.  The alert fires when
    EITHER streak reaches ``threshold`` and no alert is active; while an
    alert is active the streak keeps climbing but NO second alert fires.  An
    OK outcome while an alert is active transitions to ``"recovery"`` ONLY
    when BOTH streaks are healthy (a partial outage does not recover and
    does not re-alert).
    """
    new_state = replace(state)
    new_state.cycles = int(state.cycles or 0) + 1
    limit = max(1, int(threshold))

    for outcome in outcomes or ():
        stamp = outcome.checked_at or _now_iso()
        new_state.last_probe_at = stamp
        kind = _outcome_kind(outcome.check)

        if outcome.ok:
            if kind == "fidelity":
                new_state.fidelity_consecutive_failures = 0
            else:
                new_state.health_consecutive_failures = 0
            if (new_state.alert_active
                    and new_state.health_consecutive_failures == 0
                    and new_state.fidelity_consecutive_failures == 0):
                _apply_recovery(new_state, stamp)
            continue

        # — a failure —
        if kind == "fidelity":
            if new_state.fidelity_consecutive_failures == 0:
                # a NEW streak starts here
                new_state.fidelity_first_failure_at = stamp
            new_state.fidelity_consecutive_failures += 1
        else:
            if new_state.health_consecutive_failures == 0:
                new_state.health_first_failure_at = stamp
            new_state.health_consecutive_failures += 1

        new_state.last_failure_at = stamp
        new_state.last_failure_reason = sanitize_reason(outcome.reason or "")

        if not new_state.alert_active and (
            new_state.health_consecutive_failures >= limit
            or new_state.fidelity_consecutive_failures >= limit
        ):
            new_state.alert_active = True
            new_state.alert_fired_at = stamp
            new_state.last_transition = "alert"

    return new_state


def _outcome_kind(check: str) -> str:
    """Map an outcome's ``check`` onto its streak bucket."""
    name = str(check or "").strip().lower()
    return "fidelity" if name.startswith("fidelity") else "health"


def _apply_recovery(state: RagHealthState, stamp: str) -> None:
    """The recovery transition: disarm + stamp.

    Streaks are already 0 by construction (recovery fires only when BOTH
    streaks are healthy); this function does NOT reset a still-failing
    streak.
    """
    assert state.health_consecutive_failures == 0, "recovery requires health streak 0"
    assert state.fidelity_consecutive_failures == 0, "recovery requires fidelity streak 0"
    state.alert_active = False
    state.recovery_at = stamp
    state.last_transition = "recovery"


# ── the transition edge + the 1-in-N selector (§2.5: MOVED HERE
#    VERBATIM from the Leg-B runner so BOTH legs share one definition;
#    the runner imports these from this module in its own fold-in) ─────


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


def select_check(cycles: int, fidelity_every: int) -> str:
    """The 1-in-N fidelity selection — ONE request per cycle.

    The fidelity POST runs on 1 cycle in N, the health GET on the
    others (2 health GETs + 1 fidelity POST per 3 cycles at the
    default ``fidelity_every=3``). Moved verbatim from the runner's
    inline selection (the runner's ``state``/``args`` plumbing stays
    in the caller) so both legs pick the SAME check for the SAME
    cycle number (the shared state file's ``cycles`` is the counter).
    """
    fidelity_every = max(1, int(fidelity_every))
    check = (
        "fidelity"
        if (cycles % fidelity_every) == (fidelity_every - 1)
        else "health"
    )
    return check


# ── the payloads ───────────────────────────────────────────────────────


def build_alert_payload(state: RagHealthState, *, host: str, threshold: int) -> str:
    """The ALERT body — plain prose, capped at :data:`MAX_PAYLOAD_CHARS`."""
    health_streak = int(state.health_consecutive_failures or 0)
    fidelity_streak = int(state.fidelity_consecutive_failures or 0)
    count = max(health_streak, fidelity_streak)
    if health_streak >= fidelity_streak:
        streak_started = state.health_first_failure_at
        streak_kind = "health"
    else:
        streak_started = state.fidelity_first_failure_at
        streak_kind = "fidelity"

    lines = [
        f"RAG dependency alert: {DEPENDENCY_NAME} is failing its health checks.",
        f"Dependency: {DEPENDENCY_NAME}",
        f"Host: {host or 'unknown'}",
        f"Consecutive failures: {count} (threshold {int(threshold)})",
        f"Streak started: {streak_started or 'unknown'} ({streak_kind} check)",
        f"First failure: {state.health_first_failure_at or state.fidelity_first_failure_at or 'unknown'}",
        f"Last failure: {state.last_failure_at or 'unknown'}",
        f"Last failure reason: {state.last_failure_reason or 'unknown'}",
        f"Health streak: {health_streak} (since {state.health_first_failure_at or 'unknown'})",
        f"Fidelity streak: {fidelity_streak} (since {state.fidelity_first_failure_at or 'unknown'})",
        f"Alert fired at: {state.alert_fired_at or 'unknown'}",
        (
            "Action: the RAG (LightRAG) backend is unreachable or unhealthy, so "
            "RAG-backed features fail until it recovers. The daemon boot gate "
            "will also refuse to start while the dependency is down."
        ),
    ]
    return _cap_payload("\n".join(lines))


def build_recovery_payload(state: RagHealthState, *, host: str) -> str:
    """The RECOVERY body — both checks healthy again; recovery_at stamp."""
    health_streak = int(state.health_consecutive_failures or 0)
    fidelity_streak = int(state.fidelity_consecutive_failures or 0)

    lines = [
        f"RAG dependency recovered: {DEPENDENCY_NAME} is answering health checks again.",
        f"Dependency: {DEPENDENCY_NAME}",
        f"Host: {host or 'unknown'}",
        f"Recovered at: {state.recovery_at or 'unknown'}",
        f"Consecutive failures: {max(health_streak, fidelity_streak)} (both failure streaks reset on recovery)",
        f"First failure: {state.health_first_failure_at or state.fidelity_first_failure_at or 'unknown'}",
        f"Last failure: {state.last_failure_at or 'unknown'}",
        f"Last failure reason: {state.last_failure_reason or 'unknown'}",
        f"Alert fired at: {state.alert_fired_at or 'unknown'}",
        (
            "Action: the RAG (LightRAG) dependency is reachable again; the alert "
            "is cleared and a new outage will alert afresh."
        ),
    ]
    return _cap_payload("\n".join(lines))


def _cap_payload(text: str, limit: int = MAX_PAYLOAD_CHARS) -> str:
    """Cap a payload body at ``limit`` chars (never silently truncate a field)."""
    body = text.strip()
    if len(body) <= limit:
        return body
    return body[: limit - 3].rstrip() + "..."
