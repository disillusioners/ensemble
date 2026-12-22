"""``rag_health_delivery`` — the DELIVERY half of the RAG health probe.

The probe INSTRUMENT decides; this module DELIVERS. It puts ONE prose
message on EXACTLY TWO front-door surfaces:

1. the **ari seat chat** — the house ``notify_user`` surface (the May
   voice), and
2. **ONE** post in the **system ari room** (the ``ari_room`` system
   room — the house's system-author board surface).

WHY IT RUNS OUT OF DAEMON
-------------------------
This module is invoked by a systemd USER-BUS TIMER while the DAEMON MAY
BE DEAD. That is the whole point: on 2026-12-21 the daemon was down for
4h10m (336 crash loops) and the RAG host outage stayed invisible until
a promote failed — an IN-DAEMON probe would have been blind exactly when
it mattered. So this module may NOT depend on a running ``Manager``, a
running daemon event loop, or a live Discord gateway.

NEVER RAISES
------------
Every public path returns a typed outcome (:class:`DeliveryOutcome`); a
broken database, a dead Discord, a missing room — each is a typed
outcome, never an exception. A probe that raises would take its own
timer down with it.

THE REACH QUESTION — ANSWERED
-----------------------------
``notify_user._notify_user_impl`` needs a LIVE source adapter
(``manager.source_registry.get(source_id)``) and the house Discord
adapter's ``send()`` refuses unless the adapter status is ``RUNNING``.
The adapter's status only becomes ``RUNNING`` inside
``DiscordAdapter.start()`` — and ``start()`` IS the gateway: it builds a
``discord.Client`` and spawns ``client.start(token)`` (the websocket
gateway handshake). ``DiscordAdapter._route_outgoing()`` raises
``RuntimeError("Discord client not initialized")`` when ``self._client``
is ``None``, and the client only ever exists inside ``start()``. There
is therefore **NO headless (no-gateway) send through the house Discord
adapter**: the gateway is the adapter's send path, not an optional
extra.

This module therefore ships the BOUNDED-DIVERGENCE FALLBACK:

* **EVERY DURABLE GATE of ``notify_user`` is honoured** — the
  kill-switch (N9), the size gate (D6), the D1 binding resolution
  (verbatim: ``notify_user._resolve_bound_chat_source``), the
  source-registered / chat-type / enabled gates, the fail-closed ledger
  (N2), the commit-before-count rolling-hour cap (C3/M) and the >=60s
  per-instance interval proxy — all read from the SAME ``notify_audit``
  ledger, with the SAME repository methods, the SAME outcome vocabulary
  and the SAME target hash (``notify_user._target_hash``);
* **THE GATE SEQUENCE ITSELF IS A COPY, NOT A REUSE** — the helpers,
  the constants, the resolver and the ledger repository are the house's
  (imported, never re-implemented), but the ORDERED WALK through the
  gates is spelled out again here, because the real
  ``_notify_user_impl`` needs a live adapter, which is unavailable out
  of daemon. See THE GATE SEQUENCE IS A FAITHFUL COPY below — the
  honest statement is "reuses the building blocks, reimplements the
  sequence";
* **ONLY THE TRANSPORT CHANGES**: the chat text goes out over Discord's
  REST API (``POST /channels/{id}/messages``) using the SAME
  ``source_configs`` row (bot token + the channel/DM target) the adapter
  would have used — instead of through the adapter's gateway client.

THE GATE SEQUENCE IS A FAITHFUL COPY
------------------------------------
This module REUSES ``notify_user``'s HELPERS, CONSTANTS, RESOLVER and
LEDGER REPOSITORY. It REIMPLEMENTS the GATE SEQUENCE — the ordered walk
through the gates is spelled out again here. Both statements are true at
once, and the second one is the honest one: the building blocks are the
house's, the ORDER is a COPY. Nothing in this module may be read as
"the pipeline is reused".

The copy exists because the real ``notify_user._notify_user_impl``
cannot be called out of daemon: it needs a LIVE source adapter
(``manager.source_registry.get(source_id)``) whose ``send()`` refuses
unless the adapter status is ``RUNNING`` — a status that only ever
exists inside ``DiscordAdapter.start()`` (the gateway handshake). With
no daemon there is no adapter, so there is no ``_notify_user_impl`` to
call, and the sequence has to be spelled out here.

THE GATE ORDER — IN ORDER (the copy of ``notify_user``'s own order:
``notify_user._notify_user_impl`` → ``notify_user._resolve_gate_and_send``):

1. the layer-3 ari-only access gate
   (``notify_user.NOTIFY_AUTHORIZED_AGENT``) — vacuous in this copy
   (there is no caller agent; the ledger is attributed to ari — see the
   ATTRIBUTION divergence below);
2. the N9 kill-switch (``ENSEMBLE_NOTIFY_USER_ENABLED``) — the outermost
   gate; its refusal never depends on ledger health;
3. the D6 size gate (1..``max_chars``) — pure, before any resolution or
   dispatch;
4. the N4 orphan sweep (``audit_repo.sweep_stale_accepted``) — cheap and
   defensive, BEFORE the gates, EXACTLY as ``notify_user`` does it (the
   first statement of ``_resolve_gate_and_send``);
5. the D1 resolution (``notify_user._resolve_bound_chat_source``, called
   verbatim — nothing here re-implements it);
6. the source gates — registered (the ``source_configs`` row), chat type
   (``notify_user.USER_ORIGIN_CHAT_SOURCE_TYPES``), enabled
   (``source_configs.enabled``);
7. the transport-availability gate — THE divergence point: only a
   ``discord`` source has a headless transport at all;
8. the >=60s per-instance interval proxy — the enforceable stand-in for
   the N=1-per-turn identity (a turn is not visible out of daemon);
9. the C3/M commit-before-count rolling-hour budget (the write-ahead row
   is committed BEFORE the count);
10. the transport — the Discord REST API plus the single transient retry.

WHAT IS REUSED (imported, never re-implemented): the constants
(``NOTIFY_CODE_*``, ``USER_ORIGIN_CHAT_SOURCE_TYPES``,
``NOTIFY_AUTHORIZED_AGENT``), the resolver
(``notify_user._resolve_bound_chat_source``), the target hash
(``notify_user._target_hash``), the body digest
(``notify_user._body_digest``), the sweep threshold
(``notify_user._orphan_sweep_seconds``), the bounds
(``notify_user._resolve_bounds``) and the ledger repository
(``NotifyAuditRepository`` — the SAME rows, the SAME methods, the SAME
outcome vocabulary).

WHAT THE COPY DOES NOT CARRY (stated, so "faithful" is not read as
"identical"): the adapter gates (the registry lookup, the ``RUNNING``
status check and the circuit breaker — they need a live adapter; see
below) and the B2 per-destination serialisation lock
(``notify_user._destination_lock``) — this module runs ONE notice per
timer tick, out of daemon, so there is no second concurrent leg to
serialise against; the ledger's commit-before-count is honoured.

THE GATES THAT ARE STRUCTURALLY UNAVAILABLE OUTSIDE A DAEMON TURN
-----------------------------------------------------------------
* the **adapter-status gate** (``adapter.status == RUNNING``) — DELIBERATELY
  not honoured: it is the very gate that makes an in-daemon probe blind
  while the daemon is down;
* the adapter's **circuit breaker** — it lives on the live adapter
  instance (in-memory); there is no adapter here to carry it;
* the **N=1-per-TURN** identity — a turn is not visible out here. The
  house's enforceable proxy (the >=60s per-instance interval) IS
  honoured, against the resolved ari seat instance;
* the room_post TOOL's **membership gate** and its **per-turn post
  budget** — both are TOOL-level (they need a caller instance and a
  turn); out of daemon there is neither, so the room post carries the
  house's SYSTEM-AUTHOR identity (``cf.``
  ``daemon/services/disk_watchdog/human_alert.py``'s
  ``BOARD_AUTHOR = "system:disk-watchdog"`` and
  ``daemon/services/disk_watchdog/alerts.py``'s ``ROOM_AUTHOR_NAME``),
  and the probe's own timer cadence is the outer bound.

THE KILL-SWITCH'S SCOPE (stated, so nobody is surprised)
--------------------------------------------------------
``ENSEMBLE_NOTIFY_USER_ENABLED=false`` is the notify_user TOOL's
kill-switch: it gates the **ari-seat (chat) leg only**. The ari room is
the house's ALWAYS surface (the board-always doctrine — "the board is
the ALWAYS surface; notify is the MAY voice"), so the room leg is NOT
gated by the notify switch; it is the durable evidence that something
happened. An operator who wants BOTH legs silent must stop the probe
itself.

THE EXACT DIVERGENCES (stated, not hidden)
-------------------------------------------
1. **Transport**: the Discord REST API (``httpx``) instead of the adapter's
   ``discord.py`` gateway client. Consequences: the adapter's outbound
   markdown formatting, its LLM-artifact-tag stripping and its
   >2000-char chunk-split are NOT applied — the body is delivered
   VERBATIM (which is exactly what the capture seam records, so the
   captured bytes are the delivered bytes). A message longer than
   Discord's 2000-char cap is REFUSED here (the adapter would split
   it); the house size gate (``max_chars``) normally keeps us under it.
2. The **archived-thread fallback** (the adapter routes to the parent
   channel) is done on the REST 404 rather than by a gateway thread
   manager.
3. **No source type other than ``discord``** has a headless transport
   here — a telegram/slack/whatsapp binding degrades to a typed
   "unavailable" outcome. No new transport pattern is invented.
4. The credential read NEVER raises. The live ``source_configs`` row
   holds a FERNET blob keyed by ``SYSTEM_ENCRYPTION_KEY`` (the
   production shape); a row written by a keyless daemon holds plain
   JSON. This module decrypts the Fernet blob when the key is
   available, falls back to a plain parse (the keyless daemon's row),
   and — when neither yields a credential object — degrades to a TYPED
   failure ("the credentials could not be read"). It never pretends to
   have read a credential it could not read (the house registry raises
   in that case).
5. **ATTRIBUTION: a system send is ledgered under the ari agent id.**
   The ledger rows carry ``agent_id =
   notify_user.NOTIFY_AUTHORIZED_AGENT`` ("ari") and the ari-seat
   instance id, because ``notify_user``'s layer-3 gate is ari-ONLY — a
   system send cannot claim another agent id without being refused, and
   this module may not change that gate. So a SYSTEM alert is ledgered
   as an ari turn. An operator distinguishes the two by the NOTICE
   BODY (the probe's own prose — "RAG dependency DOWN/UP") and by the
   CAPTURE SEAM (``RAG_HEALTH_CAPTURE_FILE``) — NOT by the ledger's
   ``agent_id``.

THE CAPTURE SEAM
----------------
``capture_only=True`` (or the env var ``RAG_HEALTH_CAPTURE_ONLY=1``)
makes the module NEVER send: it writes the message it WOULD have sent
to ``RAG_HEALTH_CAPTURE_FILE`` (default
``/tmp/rag-health-capture.jsonl``) — ONE JSON line per surface — and
returns ``delivered=False`` / ``captured=True``. The captured message is
byte-identical to what a live send carries (the transport posts the
message verbatim).

NOTHING IS IMPORTED FROM THE PROBE INSTRUMENT: the message arrives as a
plain string, so this module has no dependency on the instrument module
(``daemon.rag.health_probe``) at all.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from daemon.rag import health_probe_ownership as ownership

logger = logging.getLogger(__name__)

# ── the delivery contract ───────────────────────────────────────────────

#: The ari seat chat (the house ``notify_user`` surface).
SURFACE_ARI_SEAT = "ari-seat"

#: The system ari room (ONE post).
SURFACE_ARI_ROOM = "ari-room"

#: The two surfaces, in delivery order.
SURFACES: tuple[str, ...] = (SURFACE_ARI_SEAT, SURFACE_ARI_ROOM)

#: The notice kinds (the caller's vocabulary).
NOTICE_KIND_ALERT = "alert"
NOTICE_KIND_RECOVERY = "recovery"
NOTICE_KINDS: tuple[str, ...] = (NOTICE_KIND_ALERT, NOTICE_KIND_RECOVERY)

# ── the room-leg rate cap + the test-room override (E9 / j) ─────────────

#: The ROOM-POST cap (E9): at most this many room posts per hour.
#: It is an IN-PROCESS counter, so it binds LEG A (the long-lived daemon
#: process). LEG B is ONE PROCESS PER CYCLE and is therefore NOT
#: cap-bounded — its effective room-post rate is <= 1 post per cycle
#: while a pending is outstanding; there the duplicate-preventers are
#: the lease, the pending-clearing write and the grace window (E9/N2).
MAX_ROOM_POSTS_PER_HOUR = 4

#: The test-room override (j / §5.4): when this env names a room, the
#: room leg posts to THAT room instead of the active system ari room —
#: the rig's real-send leg uses it so a proof NEVER touches the
#: production room.
RAG_HEALTH_TEST_ROOM_ID_ENV = "RAG_HEALTH_TEST_ROOM_ID"

#: The in-process room-post timestamps (the cap's state).
_ROOM_POST_TIMES: list[float] = []

#: The cap's lock (the counter is touched from the event loop and from
#: threads; the bound is approximate by design).
_ROOM_POST_LOCK = threading.Lock()


def _room_post_allowed(now: float) -> bool:
    """Is one more room post allowed in the current hour window?"""
    with _ROOM_POST_LOCK:
        cutoff = now - 3600.0
        while _ROOM_POST_TIMES and _ROOM_POST_TIMES[0] <= cutoff:
            _ROOM_POST_TIMES.pop(0)
        return len(_ROOM_POST_TIMES) < MAX_ROOM_POSTS_PER_HOUR


def _record_room_post(now: float) -> None:
    """Record one delivered room post against the hourly cap."""
    with _ROOM_POST_LOCK:
        _ROOM_POST_TIMES.append(now)


# ── the capture seam ────────────────────────────────────────────────────

#: The capture flag (env or argument).
CAPTURE_ONLY_ENV = ownership.CAPTURE_ONLY_ENV

#: The capture file (env).
CAPTURE_FILE_ENV = "RAG_HEALTH_CAPTURE_FILE"

#: The default capture file.
DEFAULT_CAPTURE_FILE = "/tmp/rag-health-capture.jsonl"

# ── the room post's system-author identity (house convention) ───────────

#: The room post's author name (the lane names itself).
ROOM_AUTHOR_NAME = "rag-health-probe"

#: The room post's synthetic author instance id (the house's system-row
#: identity shape — cf. ``disk_watchdog.alerts.ALERT_INSTANCE_ID``).
ROOM_AUTHOR_INSTANCE_ID = "00000000-0000-0000-0000-r4gh34lthpr0b"

# ── the transport budget ────────────────────────────────────────────────

#: The REST call budget (seconds) — a courtesy, never a stall.
REST_TIMEOUT_S = 8.0

#: The single transient retry's backoff window (the house D10 shape).
RETRY_BACKOFF_MIN_S = 1.0
RETRY_BACKOFF_MAX_S = 2.0

#: The Discord REST user agent (Discord requires one).
REST_USER_AGENT = "ensemble-rag-health-probe/1.0"


@dataclass(frozen=True)
class DeliveryOutcome:
    """The typed outcome of ONE surface's delivery.

    Attributes:
        surface: ``"ari-seat"`` or ``"ari-room"``.
        delivered: True ONLY when the message really went out (a false
            claim of delivery is a FAIL — a degraded leg says so).
        captured: True when the capture seam recorded the message
            instead of sending it.
        detail: A short, SANITIZED reason (never a secret, never a raw
            destination — the house stores the destination hash only).
        message: The message that was (or would have been) carried.
    """

    surface: str
    delivered: bool
    captured: bool
    detail: str
    message: str


# ── small helpers ───────────────────────────────────────────────────────


def _now_iso() -> str:
    """The naive-UTC-now ISO stamp (the house ledger's posture)."""
    return datetime.now(timezone.utc).isoformat()


def _truthy(value: Any) -> bool:
    """Is this env value a truthy flag?"""
    return str(value or "").strip().lower() in {"1", "true", "yes", "on"}


def _capture_requested(capture_only: bool) -> bool:
    """The capture seam's request (argument OR env var)."""
    if capture_only:
        return True
    return _truthy(os.environ.get(CAPTURE_ONLY_ENV))


def _capture_path() -> str:
    """The capture file path (env var or the house default)."""
    return os.environ.get(CAPTURE_FILE_ENV) or DEFAULT_CAPTURE_FILE


def _normalise_notice_kind(notice_kind: Any) -> str:
    """The notice kind, folded into the two-member vocabulary."""
    text = str(notice_kind or "").strip().lower()
    return text if text in NOTICE_KINDS else NOTICE_KIND_ALERT


def _append_capture_line(
    *, surface: str, notice_kind: str, message: str
) -> str:
    """Append ONE capture line (the seam's write). Returns a detail.

    The file is created 0600 (the house's scratch-file hygiene) and the
    line carries the message VERBATIM — the captured bytes are the bytes
    a live send would carry.
    """
    path = _capture_path()
    payload = {
        "surface": surface,
        "notice_kind": notice_kind,
        "message": message,
        "captured_at": _now_iso(),
    }
    line = json.dumps(payload, ensure_ascii=False) + "\n"
    try:
        fd = os.open(
            path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600
        )
    except OSError as exc:
        logger.warning(
            "[rag-health] the capture file could not be opened: %s",
            type(exc).__name__,
        )
        return f"capture failed: {type(exc).__name__}"
    try:
        with os.fdopen(fd, "a", encoding="utf-8") as handle:
            handle.write(line)
    except OSError as exc:
        logger.warning(
            "[rag-health] the capture line could not be written: %s",
            type(exc).__name__,
        )
        return f"capture failed: {type(exc).__name__}"
    return f"captured (not sent) to {path}"


# ── the repositories (built the way the manager builds them) ───────────


def _instance_repo(engine: Any) -> Any:
    """The instance repository (the manager's own factory path)."""
    from daemon.repositories.factory import create_instance_repository

    return create_instance_repository(engine=engine, create_tables=False)


def _source_repo(engine: Any) -> Any:
    """The source repository (the manager's own factory path)."""
    from daemon.repositories.factory import create_source_repository

    return create_source_repository(engine=engine, create_tables=False)


def _audit_repo(engine: Any) -> Any:
    """The notify_audit ledger (the tool's own repository)."""
    from daemon.repositories.notify_audit.repository import (
        NotifyAuditRepository,
    )

    return NotifyAuditRepository(engine)


# ── the ledger helpers (the house write discipline) ────────────────────


async def _ledger_refusal(
    audit_repo: Any,
    *,
    refusal_reason: str,
    agent_id: str,
    instance_id: str,
    source_id: str | None,
    target_hash: str | None,
    body_length: int,
    body_sha256: str,
    detail: str,
    timeout_seconds: float,
) -> bool:
    """Best-effort refusal row (the tool's own discipline: ledger first).

    A refusal row NEVER consumes budget — it is the security signal.
    """
    if audit_repo is None:
        return False
    try:
        await asyncio.wait_for(
            asyncio.to_thread(
                audit_repo.write_refusal,
                agent_id=agent_id,
                instance_id=instance_id,
                source_id=source_id,
                target_hash=target_hash,
                refusal_reason=refusal_reason,
                body_length=body_length,
                body_sha256=body_sha256,
                detail=detail,
            ),
            timeout=max(0.25, float(timeout_seconds)),
        )
        return True
    except asyncio.TimeoutError:
        logger.warning(
            "[rag-health] the refusal ledger write TIMED OUT (%s)",
            refusal_reason,
        )
        return False
    except Exception as exc:  # noqa: BLE001 — refusals are best-effort
        logger.warning(
            "[rag-health] the refusal ledger write failed (%s): %s",
            refusal_reason,
            type(exc).__name__,
        )
        return False


async def _settle(
    audit_repo: Any,
    row_id: str,
    outcome: str,
    *,
    error_code: str | None = None,
    refusal_reason: str | None = None,
    detail: str | None = None,
) -> None:
    """Best-effort terminal update of the OWN write-ahead row.

    A failure here leaves the row standing as ``accepted`` — the
    conservative direction (it counts toward the cap until the N4 sweep).
    """
    try:
        await asyncio.to_thread(
            audit_repo.update_outcome,
            row_id,
            outcome,
            error_code=error_code,
            refusal_reason=refusal_reason,
            detail=detail,
        )
    except Exception as exc:  # noqa: BLE001 — logged, never raised
        logger.warning(
            "[rag-health] the ledger settle to %s failed: %s",
            outcome,
            type(exc).__name__,
        )


# ── the ari seat resolution (the notify tool's own resolver) ───────────


def _candidate_rows(instance_repo: Any) -> list[Any]:
    """The candidate chat instances (the house precedent's read).

    The chat-typed instance list, ordered by effective recency, with the
    ``ari`` rows FIRST (the ari seat is the seat we notify as).

    Raises: an unreadable instance list is a DATABASE failure, not an
    empty result — the caller must not read it as "no binding".
    """
    listed = instance_repo.list(
        source="chat", limit=50, order="activity"
    )
    rows = listed[0] if isinstance(listed, tuple) else listed
    rows = list(rows or [])
    ari_rows = [
        row
        for row in rows
        if str(getattr(row, "agent_id", "") or "") == "ari"
    ]
    other_rows = [
        row
        for row in rows
        if str(getattr(row, "agent_id", "") or "") != "ari"
    ]
    return ari_rows + other_rows


async def _resolve_ari_seat(
    notify_user: Any, instance_repo: Any
) -> tuple[tuple[str, str, str] | None, str]:
    """``((instance_id, source_id, external_user_id), error_detail)``.

    The resolution is the notify tool's OWN resolver, verbatim
    (``notify_user._resolve_bound_chat_source`` — the parent walk, the
    ``_SOURCE_ID_RE`` grammar, the ``_UNBOUND_SOURCE_IDS`` exclusion and
    the external-id length cap). Nothing here re-implements it.

    The second element is a READ failure detail (an unreadable database
    is NOT "no binding") — it is empty when the resolution simply found
    nothing.
    """
    try:
        rows = await asyncio.to_thread(_candidate_rows, instance_repo)
    except Exception as exc:  # noqa: BLE001 — a DB failure is not "empty"
        logger.warning(
            "[rag-health] the chat instance list failed: %s: %s",
            type(exc).__name__,
            exc,
        )
        return None, (
            f"the chat instance list could not be read "
            f"({type(exc).__name__})"
        )
    for row in rows:
        instance_id = str(getattr(row, "instance_id", "") or "")
        if not instance_id:
            continue
        try:
            resolved = await notify_user._resolve_bound_chat_source(
                instance_repo, instance_id
            )
        except Exception as exc:  # noqa: BLE001 — an unreadable row is not fatal
            logger.warning(
                "[rag-health] the binding resolution failed: %s: %s",
                type(exc).__name__,
                exc,
            )
            resolved = None
        if resolved:
            source_id, external_user_id = resolved
            return (instance_id, str(source_id), str(external_user_id)), ""
    return None, ""


# ── the transport (Discord REST — the ONE divergence) ──────────────────


async def _http_request(
    *,
    method: str,
    url: str,
    headers: dict[str, str],
    json_body: dict[str, Any] | None,
    timeout_s: float,
) -> tuple[int, str]:
    """ONE HTTP call — the transport seam (monkeypatchable in tests).

    Returns ``(status_code, body_text)``. A transport failure RAISES
    (the caller decides transient vs definite).
    """
    import httpx

    async with httpx.AsyncClient(timeout=timeout_s) as client:
        response = await client.request(
            method, url, headers=headers, json=json_body
        )
        return int(response.status_code), str(response.text)[:512]


def _retry_after(body: str) -> float:
    """The ``retry_after`` hint of a 429 body (bounded)."""
    try:
        data = json.loads(body or "{}")
        value = float(data.get("retry_after") or 1.0)
    except (TypeError, ValueError):
        return 1.0
    return max(0.5, min(5.0, value))


def _decrypt_credentials(raw: Any) -> tuple[dict[str, Any], str]:
    """The source row's credentials (the house decrypt path).

    Returns ``(credentials, detail)``. ``detail`` is EMPTY on success
    and a SHORT, SANITIZED reason otherwise — never the raw blob, never
    a secret.

    The PRODUCTION shape is a FERNET blob keyed by
    ``SYSTEM_ENCRYPTION_KEY`` (the registry's ``CredentialManager``); a
    row written by a keyless daemon is plain JSON. Both are honoured.
    A row that can be NEITHER read (no key, a wrong key, an unreadable
    blob) degrades to a typed reason — it never pretends to have read a
    credential it could not read, and it never raises.
    """
    from daemon.sources.credentials import CredentialManager

    text = raw if isinstance(raw, str) else ""
    if not text:
        return {}, ""

    manager = None
    manager_error = ""
    try:
        manager = CredentialManager()
    except Exception as exc:  # noqa: BLE001 — a bad key is not fatal here
        manager_error = type(exc).__name__
        logger.warning(
            "[rag-health] the credential manager could not be built: %s",
            manager_error,
        )

    decrypt_error = ""
    if manager is not None and manager.is_encryption_available():
        try:
            value = manager.decrypt(text)
        except Exception as exc:  # noqa: BLE001 — the plain fallback
            decrypt_error = type(exc).__name__
            logger.warning(
                "[rag-health] the credential decrypt failed (%s) — trying "
                "a plain parse",
                decrypt_error,
            )
        else:
            if isinstance(value, dict):
                return value, ""
            decrypt_error = "the decrypted payload is not a JSON object"

    # The plain-JSON fallback (the keyless daemon's row).
    try:
        value = json.loads(text)
    except (TypeError, ValueError):
        # NOT plain JSON — the row holds an ENCRYPTED blob.
        if decrypt_error:
            reason = (
                "the source row's credentials could not be read "
                f"({decrypt_error})"
            )
        elif manager_error:
            reason = (
                "the source row's credentials could not be read (the "
                f"credential manager could not be built: {manager_error})"
            )
        else:
            reason = (
                "the source row's credentials are an ENCRYPTED blob and no "
                "encryption key is available (SYSTEM_ENCRYPTION_KEY is unset)"
            )
        return {}, reason
    if isinstance(value, dict):
        return value, ""
    return {}, "the source row's credentials are not a JSON object"


async def _resolve_rest_target(
    *,
    token: str,
    source_repo: Any,
    source_id: str,
    external_user_id: str,
) -> tuple[str, str | None, str]:
    """``(channel_id, parent_channel_id, detail)`` for the REST send.

    * A DM target (``dm:{user_id}``) opens a DM channel over REST (the
      adapter's DM route, headless).
    * A channel/thread target resolves through the SAME instance mapping
      the adapter consults (``source_repo.get_instance_mapping``) and
      carries the mapping's ``discord`` metadata (channel/thread/parent).
    """
    from daemon.sources.adapters.discord.constants import DISCORD_API_BASE

    headers = {
        "Authorization": f"Bot {token}",
        "User-Agent": REST_USER_AGENT,
        "Content-Type": "application/json",
    }
    if external_user_id.startswith("dm:"):
        user_id = external_user_id[3:]
        try:
            status, body = await _http_request(
                method="POST",
                url=f"{DISCORD_API_BASE}/users/@me/channels",
                headers=headers,
                json_body={"recipient_id": user_id},
                timeout_s=REST_TIMEOUT_S,
            )
        except Exception as exc:  # noqa: BLE001 — the caller decides
            logger.warning(
                "[rag-health] the DM channel open raised: %s",
                type(exc).__name__,
            )
            return "", None, f"the DM channel open failed ({type(exc).__name__})"
        if status not in (200, 201):
            return (
                "",
                None,
                f"the DM channel open returned HTTP {status}",
            )
        try:
            channel_id = str(json.loads(body or "{}").get("id") or "")
        except (TypeError, ValueError):
            return "", None, "the DM channel open returned an unreadable body"
        if not channel_id:
            return "", None, "the DM channel open returned no channel id"
        return channel_id, None, "dm"

    try:
        mapping = await asyncio.to_thread(
            source_repo.get_instance_mapping, source_id, external_user_id
        )
    except Exception as exc:  # noqa: BLE001 — no mapping is no target
        logger.warning(
            "[rag-health] the instance mapping read failed: %s: %s",
            type(exc).__name__,
            exc,
        )
        return "", None, f"the instance mapping read failed ({type(exc).__name__})"
    if mapping is None:
        return "", None, "no instance mapping for the channel target"
    meta = getattr(mapping, "mapping_metadata", None) or {}
    discord_meta = meta.get("discord") if isinstance(meta, dict) else None
    if not isinstance(discord_meta, dict):
        return "", None, "the instance mapping carries no discord metadata"
    thread_id = discord_meta.get("thread_id")
    channel_id = str(thread_id or discord_meta.get("channel_id") or "")
    parent = str(discord_meta.get("parent_channel_id") or "") or None
    if not channel_id:
        return "", None, "the instance mapping carries no channel id"
    return channel_id, parent, ("thread" if thread_id else "channel")


async def _discord_rest_send(
    *,
    token: str,
    source_repo: Any,
    source_id: str,
    external_user_id: str,
    message: str,
    deadline: float,
) -> tuple[bool, str]:
    """Send the message over Discord's REST API.

    Returns ``(delivered, detail)``. The transient-failure shape mirrors
    the house D10 rule: ONE transient retry, with the backoff computed
    from the REMAINING budget; a definite failure (4xx) is never retried.
    """
    from daemon.sources.adapters.discord.constants import (
        DISCORD_API_BASE,
        DISCORD_ID_PATTERN,
        DISCORD_MAX_MESSAGE_LENGTH,
    )

    if not re.match(DISCORD_ID_PATTERN, external_user_id or ""):
        return False, "the destination is not a canonical discord id"
    if len(message) > DISCORD_MAX_MESSAGE_LENGTH:
        # The adapter would SPLIT an over-long body; the headless
        # transport does not (the divergence is stated in the docstring).
        return (
            False,
            "the message exceeds discord's %d-char cap (the gateway "
            "adapter would split it; this transport does not)"
            % DISCORD_MAX_MESSAGE_LENGTH,
        )

    channel_id, parent, target_detail = await _resolve_rest_target(
        token=token,
        source_repo=source_repo,
        source_id=source_id,
        external_user_id=external_user_id,
    )
    if not channel_id:
        return False, target_detail

    headers = {
        "Authorization": f"Bot {token}",
        "User-Agent": REST_USER_AGENT,
        "Content-Type": "application/json",
    }
    attempts = 0
    last_status = 0
    while attempts < 3:
        attempts += 1
        remaining = deadline - time.monotonic()
        if remaining <= 0.25:
            return False, "the send budget was exhausted before the REST call"
        try:
            status, body = await _http_request(
                method="POST",
                url=f"{DISCORD_API_BASE}/channels/{channel_id}/messages",
                headers=headers,
                json_body={"content": message},
                timeout_s=max(0.25, min(REST_TIMEOUT_S, remaining)),
            )
        except Exception as exc:  # noqa: BLE001 — transient by contract
            logger.warning(
                "[rag-health] the discord REST call raised: %s",
                type(exc).__name__,
            )
            status, body = 599, ""
        last_status = status
        if status in (200, 201):
            return True, f"delivered over the discord REST API (HTTP {status})"
        if status == 404 and parent and parent != channel_id:
            # The archived-thread fallback (the adapter routes to the
            # parent channel; headlessly the 404 is the signal).
            channel_id = parent
            parent = None
            continue
        if status == 429:
            backoff = _retry_after(body)
        elif status >= 500:
            backoff = RETRY_BACKOFF_MIN_S
        else:
            return False, f"the discord REST call returned HTTP {status}"
        remaining = deadline - time.monotonic()
        wait_s = max(
            RETRY_BACKOFF_MIN_S,
            min(RETRY_BACKOFF_MAX_S, remaining / 2, backoff),
        )
        if remaining <= wait_s + 0.25:
            return (
                False,
                "the discord REST call returned HTTP %d (the retry budget "
                "is exhausted)" % last_status,
            )
        await asyncio.sleep(wait_s)
    return (
        False,
        "the discord REST call returned HTTP %d after %d attempt(s)"
        % (last_status, attempts),
    )


# ── the ari seat leg (the notify gates + the REST transport) ───────────


async def _ari_seat_pipeline(
    *,
    notify_user: Any,
    bounds: dict[str, Any],
    message: str,
    engine: Any,
    row_holder: dict[str, str],
) -> DeliveryOutcome:
    """The ordered ari-seat pipeline (a COPY of the house order).

    This is a FAITHFUL COPY of ``notify_user``'s gate SEQUENCE — see the
    module docstring, THE GATE SEQUENCE IS A FAITHFUL COPY: the
    kill-switch, then the size gate, then the N4 orphan sweep (BEFORE
    the gates, exactly as ``notify_user`` does it), then the resolution,
    then the source gates, then the transport-availability gate (the
    divergence point), then the interval proxy, then the ledger gates
    (commit-before-count), then the transport.
    """
    from daemon.repositories.notify_audit.models import (
        OUTCOME_DELIVERY_FAILED,
        OUTCOME_DISPATCHED,
        OUTCOME_RATE_LIMITED,
    )

    timeout_seconds = float(bounds.get("timeout_seconds", 10.0))
    max_chars = int(bounds.get("max_chars", 2000))
    max_per_hour = int(bounds.get("max_per_hour", 6))
    min_interval = float(bounds.get("min_interval_seconds", 60))
    agent_id = notify_user.NOTIFY_AUTHORIZED_AGENT
    body_length, body_sha256 = notify_user._body_digest(message)

    try:
        audit_repo = _audit_repo(engine)
        instance_repo = _instance_repo(engine)
        source_repo = _source_repo(engine)
    except Exception as exc:  # noqa: BLE001 — the DB is the gate
        logger.warning(
            "[rag-health] the repositories could not be built: %s: %s",
            type(exc).__name__,
            exc,
        )
        return DeliveryOutcome(
            SURFACE_ARI_SEAT,
            False,
            False,
            "unavailable: the repositories could not be built "
            f"({type(exc).__name__})",
            message,
        )

    # ── N9 kill-switch (the outermost gate) ──────────────────────────
    if not bounds.get("enabled", True):
        await _ledger_refusal(
            audit_repo,
            refusal_reason=notify_user.NOTIFY_CODE_DISABLED,
            agent_id=agent_id,
            instance_id="",
            source_id=None,
            target_hash=None,
            body_length=body_length,
            body_sha256=body_sha256,
            detail="the ENSEMBLE_NOTIFY_USER_ENABLED kill-switch is off",
            timeout_seconds=timeout_seconds,
        )
        return DeliveryOutcome(
            SURFACE_ARI_SEAT,
            False,
            False,
            f"refused: {notify_user.NOTIFY_CODE_DISABLED} — the notify "
            "kill-switch is off",
            message,
        )

    # ── D6 size gate (pure, before any resolution or dispatch) ───────
    if not message or len(message) > max_chars:
        await _ledger_refusal(
            audit_repo,
            refusal_reason=notify_user.NOTIFY_CODE_SIZE_EXCEEDED,
            agent_id=agent_id,
            instance_id="",
            source_id=None,
            target_hash=None,
            body_length=body_length,
            body_sha256=body_sha256,
            detail=f"the message is {len(message)} chars (cap {max_chars})",
            timeout_seconds=timeout_seconds,
        )
        return DeliveryOutcome(
            SURFACE_ARI_SEAT,
            False,
            False,
            f"refused: {notify_user.NOTIFY_CODE_SIZE_EXCEEDED} — the "
            f"message is {len(message)} chars (cap {max_chars})",
            message,
        )

    # ── N4 orphan sweep (defensive, BEFORE the gates) ───────────────
    # notify_user's ORDER: the sweep is the FIRST statement inside
    # ``_resolve_gate_and_send`` (``notify_user.py``) — cheap and
    # defensive, BEFORE the resolution and BEFORE the source gates (a
    # crash orphan reads as unknown; only rows STILL STANDING as
    # ``accepted`` are swept). The copy keeps that position exactly.
    try:
        await asyncio.to_thread(
            audit_repo.sweep_stale_accepted,
            older_than_seconds=notify_user._orphan_sweep_seconds(bounds),
        )
    except Exception as exc:  # noqa: BLE001 — the sweep is a backstop
        logger.warning(
            "[rag-health] the orphan sweep failed: %s", type(exc).__name__
        )

    # ── D1 resolution (the notify tool's own resolver, verbatim) ─────
    seat, seat_error = await _resolve_ari_seat(notify_user, instance_repo)
    if seat is None:
        # A DATABASE failure is NOT "no binding" — it fails closed on a
        # different code (the gate could not be read).
        code = (
            notify_user.NOTIFY_CODE_AUDIT_UNAVAILABLE
            if seat_error
            else notify_user.NOTIFY_CODE_NO_BOUND_CHAT_SOURCE
        )
        detail = seat_error or "no chat binding for the ari seat"
        await _ledger_refusal(
            audit_repo,
            refusal_reason=code,
            agent_id=agent_id,
            instance_id="",
            source_id=None,
            target_hash=None,
            body_length=body_length,
            body_sha256=body_sha256,
            detail=detail,
            timeout_seconds=timeout_seconds,
        )
        return DeliveryOutcome(
            SURFACE_ARI_SEAT,
            False,
            False,
            f"refused: {code} — {detail}",
            message,
        )
    instance_id, source_id, external_user_id = seat
    target_hash = notify_user._target_hash(source_id, external_user_id)

    # ── the source gates (the same order as the tool) ───────────────
    try:
        source_row = await asyncio.to_thread(
            source_repo.get_source_config, source_id
        )
    except Exception as exc:  # noqa: BLE001 — an unreadable row is no row
        logger.warning(
            "[rag-health] the source row read failed: %s: %s",
            type(exc).__name__,
            exc,
        )
        source_row = None
    if source_row is None:
        await _ledger_refusal(
            audit_repo,
            refusal_reason=notify_user.NOTIFY_CODE_SOURCE_NOT_REGISTERED,
            agent_id=agent_id,
            instance_id=instance_id,
            source_id=source_id,
            target_hash=target_hash,
            body_length=body_length,
            body_sha256=body_sha256,
            detail=f"no source_configs row for {source_id}",
            timeout_seconds=timeout_seconds,
        )
        return DeliveryOutcome(
            SURFACE_ARI_SEAT,
            False,
            False,
            f"refused: {notify_user.NOTIFY_CODE_SOURCE_NOT_REGISTERED} — "
            f"the source {source_id} is not registered",
            message,
        )

    source_type = str(getattr(source_row, "source_type", "") or "")
    if source_type not in notify_user.USER_ORIGIN_CHAT_SOURCE_TYPES:
        await _ledger_refusal(
            audit_repo,
            refusal_reason=notify_user.NOTIFY_CODE_SOURCE_NOT_CHAT_TYPE,
            agent_id=agent_id,
            instance_id=instance_id,
            source_id=source_id,
            target_hash=target_hash,
            body_length=body_length,
            body_sha256=body_sha256,
            detail=f"source_type={source_type} is not a human chat channel",
            timeout_seconds=timeout_seconds,
        )
        return DeliveryOutcome(
            SURFACE_ARI_SEAT,
            False,
            False,
            f"refused: {notify_user.NOTIFY_CODE_SOURCE_NOT_CHAT_TYPE} — "
            f"the source type {source_type!r} has no headless transport",
            message,
        )

    if getattr(source_row, "enabled", True) is False:
        await _ledger_refusal(
            audit_repo,
            refusal_reason=notify_user.NOTIFY_CODE_SOURCE_DISABLED,
            agent_id=agent_id,
            instance_id=instance_id,
            source_id=source_id,
            target_hash=target_hash,
            body_length=body_length,
            body_sha256=body_sha256,
            detail="source_configs.enabled=False",
            timeout_seconds=timeout_seconds,
        )
        return DeliveryOutcome(
            SURFACE_ARI_SEAT,
            False,
            False,
            f"refused: {notify_user.NOTIFY_CODE_SOURCE_DISABLED} — the "
            f"source {source_id} is disabled",
            message,
        )

    # ── the transport-availability gate (the divergence point) ──────
    # The tool's analogue is "the adapter exists and is RUNNING". Here
    # the adapter can never run (no daemon, no gateway) — only a
    # DISCORD source has a headless transport at all.
    if source_type != "discord":
        await _ledger_refusal(
            audit_repo,
            refusal_reason=notify_user.NOTIFY_CODE_SOURCE_NOT_REGISTERED,
            agent_id=agent_id,
            instance_id=instance_id,
            source_id=source_id,
            target_hash=target_hash,
            body_length=body_length,
            body_sha256=body_sha256,
            detail=(
                f"no headless transport for source_type={source_type} "
                "(only discord has one)"
            ),
            timeout_seconds=timeout_seconds,
        )
        return DeliveryOutcome(
            SURFACE_ARI_SEAT,
            False,
            False,
            f"refused: {notify_user.NOTIFY_CODE_SOURCE_NOT_REGISTERED} — "
            f"no headless transport for source_type={source_type!r}",
            message,
        )

    # ── the interval gate (the N=1-per-turn proxy, fail-closed) ──────
    try:
        last_iso = await asyncio.to_thread(
            audit_repo.last_accepted_class_created_at,
            instance_id=instance_id,
        )
    except Exception as exc:  # noqa: BLE001 — N2 fail-closed
        logger.error(
            "[rag-health] the interval read failed: %s: %s",
            type(exc).__name__,
            exc,
        )
        return DeliveryOutcome(
            SURFACE_ARI_SEAT,
            False,
            False,
            f"refused: {notify_user.NOTIFY_CODE_AUDIT_UNAVAILABLE} — the "
            "interval gate could not be read",
            message,
        )
    now = datetime.now(timezone.utc)
    if last_iso:
        try:
            elapsed = (now - datetime.fromisoformat(last_iso)).total_seconds()
        except (TypeError, ValueError):
            await _ledger_refusal(
                audit_repo,
                refusal_reason=notify_user.NOTIFY_CODE_RATE_LIMITED,
                agent_id=agent_id,
                instance_id=instance_id,
                source_id=source_id,
                target_hash=target_hash,
                body_length=body_length,
                body_sha256=body_sha256,
                detail="the interval baseline stamp is unparseable",
                timeout_seconds=timeout_seconds,
            )
            return DeliveryOutcome(
                SURFACE_ARI_SEAT,
                False,
                False,
                f"refused: {notify_user.NOTIFY_CODE_RATE_LIMITED} — the "
                "interval baseline stamp is unparseable",
                message,
            )
        wait_s = min_interval - elapsed
        if wait_s > 0:
            await _ledger_refusal(
                audit_repo,
                refusal_reason=notify_user.NOTIFY_CODE_RATE_LIMITED,
                agent_id=agent_id,
                instance_id=instance_id,
                source_id=source_id,
                target_hash=target_hash,
                body_length=body_length,
                body_sha256=body_sha256,
                detail=f"interval gate: {wait_s:.0f}s until the next send",
                timeout_seconds=timeout_seconds,
            )
            return DeliveryOutcome(
                SURFACE_ARI_SEAT,
                False,
                False,
                f"refused: {notify_user.NOTIFY_CODE_RATE_LIMITED} — the "
                f"interval gate waits {wait_s:.0f}s",
                message,
            )

    # ── C3 commit-before-count (the write-ahead budget row) ─────────
    try:
        row_id = await asyncio.to_thread(
            audit_repo.insert_accepted,
            agent_id=agent_id,
            instance_id=instance_id,
            source_id=source_id,
            target_hash=target_hash,
            body_length=body_length,
            body_sha256=body_sha256,
        )
    except Exception as exc:  # noqa: BLE001 — N2 fail-closed
        logger.error(
            "[rag-health] the write-ahead insert failed: %s: %s",
            type(exc).__name__,
            exc,
        )
        return DeliveryOutcome(
            SURFACE_ARI_SEAT,
            False,
            False,
            f"refused: {notify_user.NOTIFY_CODE_AUDIT_UNAVAILABLE} — the "
            "budget row could not be committed",
            message,
        )
    row_holder["row_id"] = row_id

    cutoff = (
        datetime.now(timezone.utc) - timedelta(hours=1)
    ).isoformat()
    try:
        accepted = await asyncio.to_thread(
            audit_repo.count_accepted_for_target,
            target_hash=target_hash,
            since_iso=cutoff,
        )
    except Exception as exc:  # noqa: BLE001 — N2 fail-closed
        logger.error(
            "[rag-health] the budget count failed: %s: %s",
            type(exc).__name__,
            exc,
        )
        await _settle(audit_repo, row_id, OUTCOME_RATE_LIMITED)
        return DeliveryOutcome(
            SURFACE_ARI_SEAT,
            False,
            False,
            f"refused: {notify_user.NOTIFY_CODE_AUDIT_UNAVAILABLE} — the "
            "hourly count could not be read",
            message,
        )
    if accepted > max_per_hour:
        await _settle(
            audit_repo,
            row_id,
            OUTCOME_RATE_LIMITED,
            refusal_reason=notify_user.NOTIFY_CODE_RATE_LIMITED,
            detail=(
                f"hourly cap: {accepted} accepted rows in the window "
                f"(cap {max_per_hour})"
            ),
        )
        return DeliveryOutcome(
            SURFACE_ARI_SEAT,
            False,
            False,
            f"refused: {notify_user.NOTIFY_CODE_RATE_LIMITED} — the "
            f"destination already received {accepted} notices in the last "
            f"hour (cap {max_per_hour})",
            message,
        )

    # ── the transport (the ONLY divergence) ─────────────────────────
    try:
        credentials, credential_detail = _decrypt_credentials(
            getattr(source_row, "credentials", None)
        )
    except Exception as exc:  # noqa: BLE001 — no credentials, no send
        logger.warning(
            "[rag-health] the credentials could not be read: %s",
            type(exc).__name__,
        )
        credentials, credential_detail = {}, (
            "the source row's credentials could not be read "
            f"({type(exc).__name__})"
        )
    token = str(credentials.get("bot_token") or "")
    if not token:
        # The reason is HONEST: an UNREADABLE (encrypted) credential row
        # is NOT the same thing as a row without a bot token.
        reason = credential_detail or "the source row carries no bot_token"
        await _settle(
            audit_repo,
            row_id,
            OUTCOME_DELIVERY_FAILED,
            error_code=notify_user.NOTIFY_CODE_DISPATCH_FAILED,
            detail=reason,
        )
        return DeliveryOutcome(
            SURFACE_ARI_SEAT,
            False,
            False,
            f"failed: {reason}",
            message,
        )

    deadline = time.monotonic() + timeout_seconds
    delivered, detail = await _discord_rest_send(
        token=token,
        source_repo=source_repo,
        source_id=source_id,
        external_user_id=external_user_id,
        message=message,
        deadline=deadline,
    )
    if delivered:
        await _settle(
            audit_repo,
            row_id,
            OUTCOME_DISPATCHED,
            detail="delivered over the discord REST API",
        )
        return DeliveryOutcome(
            SURFACE_ARI_SEAT, True, False, detail, message
        )
    await _settle(
        audit_repo,
        row_id,
        OUTCOME_DELIVERY_FAILED,
        error_code=notify_user.NOTIFY_CODE_DISPATCH_FAILED,
        detail=detail[:512],
    )
    return DeliveryOutcome(
        SURFACE_ARI_SEAT, False, False, f"failed: {detail}", message
    )


async def _deliver_ari_seat(
    *, message: str, engine: Any | None
) -> DeliveryOutcome:
    """The ari-seat leg (the chat surface). Never raises."""
    if engine is None:
        return DeliveryOutcome(
            SURFACE_ARI_SEAT,
            False,
            False,
            "unavailable: no database engine (the ledger-backed chat "
            "surface degrades)",
            message,
        )
    try:
        from daemon.tools import notify_user
    except Exception as exc:  # noqa: BLE001 — the tool is the gate
        logger.warning(
            "[rag-health] the notify tool could not be imported: %s: %s",
            type(exc).__name__,
            exc,
        )
        return DeliveryOutcome(
            SURFACE_ARI_SEAT,
            False,
            False,
            "unavailable: the notify tool could not be imported "
            f"({type(exc).__name__})",
            message,
        )
    try:
        bounds = notify_user._resolve_bounds(None)
    except Exception as exc:  # noqa: BLE001 — the knobs are the gate
        logger.warning(
            "[rag-health] the notify bounds could not be resolved: %s: %s",
            type(exc).__name__,
            exc,
        )
        return DeliveryOutcome(
            SURFACE_ARI_SEAT,
            False,
            False,
            "unavailable: the notify bounds could not be resolved "
            f"({type(exc).__name__})",
            message,
        )
    timeout = float(bounds.get("timeout_seconds", 10.0))
    row_holder: dict[str, str] = {}
    try:
        return await asyncio.wait_for(
            _ari_seat_pipeline(
                notify_user=notify_user,
                bounds=bounds,
                message=message,
                engine=engine,
                row_holder=row_holder,
            ),
            timeout=timeout,
        )
    except asyncio.TimeoutError:
        # The POST may have landed: delivery UNKNOWN, never retried.
        row_id = row_holder.get("row_id")
        if row_id:
            try:
                from daemon.repositories.notify_audit.models import (
                    OUTCOME_DELIVERY_UNKNOWN,
                )

                await _settle(
                    audit_repo=_audit_repo(engine),
                    row_id=row_id,
                    outcome=OUTCOME_DELIVERY_UNKNOWN,
                    error_code=notify_user.NOTIFY_CODE_DISPATCH_TIMEOUT,
                    detail=(
                        f"the dispatch exceeded the {timeout:.0f}s bound"
                    ),
                )
            except Exception as exc:  # noqa: BLE001 — the sweep re-marks it
                logger.warning(
                    "[rag-health] the timeout settle failed: %s",
                    type(exc).__name__,
                )
        return DeliveryOutcome(
            SURFACE_ARI_SEAT,
            False,
            False,
            "delivery status UNKNOWN — the send exceeded the "
            f"{timeout:.0f}s bound ({notify_user.NOTIFY_CODE_DISPATCH_TIMEOUT})",
            message,
        )
    except Exception as exc:  # noqa: BLE001 — never raise out of the leg
        logger.warning(
            "[rag-health] the ari-seat leg failed: %s: %s",
            type(exc).__name__,
            exc,
        )
        return DeliveryOutcome(
            SURFACE_ARI_SEAT,
            False,
            False,
            f"failed: {type(exc).__name__}",
            message,
        )


# ── the ari room leg (the system room post) ───────────────────────────


async def _deliver_ari_room(
    *, message: str, engine: Any | None
) -> DeliveryOutcome:
    """The ari-room leg (ONE post in the system ari room). Never raises.

    The room_post TOOL's membership gate and its per-turn post budget are
    TOOL-level (they need a caller instance and a turn) — out of daemon
    there is neither, so the post carries the house's system-author
    identity instead.
    """
    if engine is None:
        return DeliveryOutcome(
            SURFACE_ARI_ROOM,
            False,
            False,
            "unavailable: no database engine (the room surface degrades)",
            message,
        )
    # ── the hourly room-post cap (E9) ────────────────────────────────
    # Checked BEFORE the room lookup: a capped cycle costs no DB round
    # trip and posts nothing. The cap binds Leg A (this long-lived
    # process); Leg B is one process per cycle and is NOT cap-bounded.
    if not _room_post_allowed(time.monotonic()):
        return DeliveryOutcome(
            SURFACE_ARI_ROOM,
            False,
            False,
            f"rate-limited: the room-post cap (MAX_ROOM_POSTS_PER_HOUR="
            f"{MAX_ROOM_POSTS_PER_HOUR}) is exhausted — the room leg is "
            "skipped this cycle",
            message,
        )
    try:
        from daemon.repositories.room.models import RoomMessageKind
        from daemon.repositories.room.service import RoomChatService
        from daemon.services.joined_room_context import (
            SYSTEM_ROOM_KIND_ARI,
        )
    except Exception as exc:  # noqa: BLE001 — the service is the gate
        logger.warning(
            "[rag-health] the room service could not be imported: %s: %s",
            type(exc).__name__,
            exc,
        )
        return DeliveryOutcome(
            SURFACE_ARI_ROOM,
            False,
            False,
            "unavailable: the room service could not be imported "
            f"({type(exc).__name__})",
            message,
        )
    try:
        service = RoomChatService(engine)
        repo = getattr(service, "_repo", None)
        if repo is None:
            return DeliveryOutcome(
                SURFACE_ARI_ROOM,
                False,
                False,
                "unavailable: the room repository is unavailable",
                message,
            )
        test_room_id = os.environ.get(RAG_HEALTH_TEST_ROOM_ID_ENV, "").strip()
        if test_room_id:
            # The TEST-room override (j / §5.4): post to THIS room
            # instead of the active system ari room — the rig's
            # real-send leg uses it so a proof never touches production.
            logger.warning(
                "[rag-health] %s is set — the room leg is posting to the "
                "TEST room %s, NOT the production system ari room",
                RAG_HEALTH_TEST_ROOM_ID_ENV,
                test_room_id,
            )
            room_id = test_room_id
        else:
            # Production room: refuse a non-capture run that has no
            # explicit allow, so a misconfigured runner cannot post to
            # the live system ari room by accident.
            if not _truthy(
                os.environ.get("RAG_HEALTH_ALLOW_PROD_ROOM")
            ) and not _truthy(os.environ.get(CAPTURE_ONLY_ENV)):
                return DeliveryOutcome(
                    SURFACE_ARI_ROOM,
                    False,
                    False,
                    "refused: resolving to the production system ari room "
                    "requires RAG_HEALTH_ALLOW_PROD_ROOM=1 (or capture mode)",
                    message,
                )
            room = await asyncio.to_thread(
                repo.find_active_system_room_by_kind, SYSTEM_ROOM_KIND_ARI
            )
            if not room:
                return DeliveryOutcome(
                    SURFACE_ARI_ROOM,
                    False,
                    False,
                    "unavailable: no active system ari room (the room leg "
                    "degrades)",
                    message,
                )
            room_id = str(room.get("room_id") or room.get("id") or "")
            if not room_id:
                return DeliveryOutcome(
                    SURFACE_ARI_ROOM,
                    False,
                    False,
                    "unavailable: the system ari room carries no room id",
                    message,
                )
        result = await service.append_message(
            room_id=room_id,
            author_instance_id=ROOM_AUTHOR_INSTANCE_ID,
            author_name=ROOM_AUTHOR_NAME,
            text_body=message,
            kind=RoomMessageKind.MESSAGE.value,
        )
        _record_room_post(time.monotonic())
        seq = result.get("seq") if isinstance(result, dict) else None
        return DeliveryOutcome(
            SURFACE_ARI_ROOM,
            True,
            False,
            f"posted to the system ari room (seq {seq})",
            message,
        )
    except Exception as exc:  # noqa: BLE001 — never raise out of the leg
        logger.warning(
            "[rag-health] the ari-room leg failed: %s: %s",
            type(exc).__name__,
            exc,
        )
        return DeliveryOutcome(
            SURFACE_ARI_ROOM,
            False,
            False,
            f"failed: {type(exc).__name__}",
            message,
        )


# ── the public entry point ─────────────────────────────────────────────


async def deliver_rag_health_notice(
    *,
    message: str,
    notice_kind: str,
    engine: Any | None = None,
    capture_only: bool = False,
) -> list[DeliveryOutcome]:
    """Deliver ONE prose message to EXACTLY TWO front-door surfaces.

    Args:
        message: The prose message (1..``max_chars`` — the house size
            gate applies to the chat leg).
        notice_kind: ``"alert"`` or ``"recovery"`` (the caller's
            vocabulary; an unknown value folds to ``"alert"``).
        engine: The SQLAlchemy engine the CALLER built (from the daemon
            ``.env`` ``DATABASE_URL``). ``None`` degrades the DB-backed
            surfaces (typed "unavailable" outcomes) and never raises.
        capture_only: The capture seam — the module NEVER sends; it
            records the message it WOULD have sent.

    Returns:
        One :class:`DeliveryOutcome` per surface — ``ari-seat`` first,
        then ``ari-room``. The function NEVER raises.
    """
    body = message if isinstance(message, str) else str(message or "")
    kind = _normalise_notice_kind(notice_kind)
    try:
        if _capture_requested(capture_only):
            outcomes: list[DeliveryOutcome] = []
            for surface in SURFACES:
                detail = await asyncio.to_thread(
                    _append_capture_line,
                    surface=surface,
                    notice_kind=kind,
                    message=body,
                )
                outcomes.append(
                    DeliveryOutcome(
                        surface=surface,
                        delivered=False,
                        captured=True,
                        detail=detail,
                        message=body,
                    )
                )
            return outcomes
        seat = await _deliver_ari_seat(message=body, engine=engine)
        room = await _deliver_ari_room(message=body, engine=engine)
        return [seat, room]
    except Exception as exc:  # noqa: BLE001 — never raise out of the module
        logger.warning(
            "[rag-health] the delivery failed: %s: %s",
            type(exc).__name__,
            exc,
        )
        return [
            DeliveryOutcome(
                surface=surface,
                delivered=False,
                captured=False,
                detail=f"internal error: {type(exc).__name__}",
                message=body,
            )
            for surface in SURFACES
        ]
