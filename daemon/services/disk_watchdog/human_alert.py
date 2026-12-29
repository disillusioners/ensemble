"""``disk_watchdog.human_alert`` — the CRITICAL human alert (R4).

The daemon-side human channel for a critical disk breach: at most ONE
alert per six hours per population, routed to the user's bound chat
when one exists and falling back to a board card when it does not.

Contract (binding for the service that calls this module):

* **Never raises.** Every public entry point swallows its failures and
  returns a dict — a broken alert path must never take the watchdog
  tick down with it.
* **Never writes the alert row.** The service records the alert from
  the dict this module returns; the NOTICE ledger (the durable rate
  limit) is written HERE, because only this module knows whether
  something was actually delivered.
* **Never imports the service module** (a services → services import
  cycle would be import-hostile). The service is a duck-typed
  argument — ``engine`` / ``manager`` / ``config`` / ``fences``.
* **The six-hour limit is DURABLE** — it is read from the notice
  ledger, so a daemon restart does not re-alert.
* **The alert fires independently of the reclaim backoff** — the
  human is told about a critical disk even while the automatic lane is
  barred (that is exactly when the human must be able to act).
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import time
from datetime import datetime, timedelta, timezone
from typing import Any

from . import storage
from .alerts import derive_measurement_age

logger = logging.getLogger(__name__)

#: The notice kind (the durable ledger's service-owned vocabulary).
ALERT_KIND = "critical_human"

#: The durable rate limit (seconds) — one human alert per six hours.
ALERT_INTERVAL_S = 21600.0

#: The board tag (the fallback surface) and its system author id.
BOARD_TAG = "disk-critical-alert"
BOARD_AUTHOR = "system:disk-watchdog"

#: The chat-send bound (seconds) — the send is a courtesy, never a
#: stall: a hung adapter falls through to the board.
CHAT_SEND_TIMEOUT_S = 10.0


# ── the clock (module level so a test can advance it) ──────────────────


def _now_dt() -> datetime:
    """The naive-UTC now (the ledger's timestamp posture)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _parse_iso(value: Any) -> datetime | None:
    """Parse an ISO stamp into a naive-UTC datetime (None if unusable)."""
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo:
        parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
    return parsed


def _human_bytes(value: Any) -> str:
    """A byte count as a short human string."""
    try:
        size = float(value or 0)
    except (TypeError, ValueError):
        return "unknown"
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if abs(size) < 1024.0 or unit == "TiB":
            return f"{size:.1f} {unit}"
        size /= 1024.0
    return f"{size:.1f} TiB"


def _now_epoch() -> float:
    """The wall-clock now (module level so a test can freeze it)."""
    return time.time()


def _reading_age_fragment(verdict: Any, *, cfg: Any = None) -> str:
    """The reading's AGE fragment — the age travels WITH the reading.

    A measurement's AGE IS PART OF THE FACT (the house rule): a bare
    ``93.0% used`` could be seconds old or hours old, so the reader
    must be told HOW OLD the reading is.  The age is derived AT RENDER
    TIME from the verdict's ABSOLUTE stamp (``sampled_at``) — never
    from a pre-computed age (an age is stale by definition).

    The fragment is the SHARED vocabulary (``.alerts`` — the module that
    owns the measurement language), so every surface says the SAME
    thing about the SAME reading:

    * ``(sampled 37s ago)`` — inside the staleness bound;
    * ``(STALE — sampled 4210s ago)`` — past the bound;
    * ``(STALE — sampled age unknown)`` — the age cannot be derived
      (no stamp / an unparseable stamp / a stamp from the future) or
      the bound itself is unknown — fail-closed: an unknown age NEVER
      reads as current.

    A verdict object that carries NO stamp FIELD at all is not a
    verdict this module can age (it predates the field — a foreign
    stub, never a verdict the evaluator minted): it renders the
    historical bytes.  Every REAL verdict carries the field, so every
    real reading is aged.
    """
    if not hasattr(verdict, "sampled_at"):
        return ""
    fragment, _stale = derive_measurement_age(
        getattr(verdict, "sampled_at", None),
        now_epoch=_now_epoch(),
        cfg=cfg,
    )
    return fragment


def _verdict_measurement(verdict: Any) -> tuple[float | None, int | None]:
    """The verdict's MEASURED fields — carried through, NEVER laundered.

    ``used_ratio`` / ``avail_bytes`` are MEASUREMENTS. A verdict that
    carries none (the evaluator could not read the filesystem) keeps
    that ABSENCE: a 0.0/0 pair is the SHAPE of a clean reading, never
    a failed one — so ``None`` stays ``None`` and the alert says
    "NOT MEASURED" instead of "0.0% used" / "0B free".

    A value that is present but unparseable counts as ABSENT.
    """
    used_ratio = getattr(verdict, "used_ratio", None)
    if used_ratio is not None:
        try:
            used_ratio = float(used_ratio)
        except (TypeError, ValueError):
            used_ratio = None
    avail_bytes = getattr(verdict, "avail_bytes", None)
    if avail_bytes is not None:
        try:
            avail_bytes = int(avail_bytes)
        except (TypeError, ValueError):
            avail_bytes = None
    return used_ratio, avail_bytes


def _measurement_line(
    level: str,
    used_ratio: float | None,
    avail_bytes: int | None,
    *,
    age_fragment: str = "",
) -> str:
    """The alert's MEASURED line — the ABSENCE is stated explicitly.

    A verdict with NO measurement NEVER prints "0.0% used" nor "0B
    free": it says NOT MEASURED. The MEASURED rendering is the
    historical one, byte for byte, PLUS the reading's AGE fragment (the
    age travels with the reading — a bare number could be hours old).
    """
    if used_ratio is None and avail_bytes is None:
        return (
            f"level: {level} — NOT MEASURED (the evaluator could not "
            f"read the filesystem)."
        )
    ratio_text = (
        f"{used_ratio * 100:.1f}% used"
        if used_ratio is not None
        else "used_ratio NOT MEASURED"
    )
    avail_text = (
        f"{_human_bytes(avail_bytes)} free"
        if avail_bytes is not None
        else "avail NOT MEASURED"
    )
    age_suffix = f" {age_fragment}" if age_fragment else ""
    return f"level: {level} — {ratio_text} ({avail_text}){age_suffix}."


# ── the chat binding (destination resolution) ──────────────────────────


def _chat_source_types() -> frozenset[str]:
    """The chat-typed source kinds (the notify tool's own set)."""
    try:
        from daemon.tools import notify_user

        types = getattr(notify_user, "USER_ORIGIN_CHAT_SOURCE_TYPES", None)
        if types:
            return frozenset(str(item) for item in types)
    except Exception:  # noqa: BLE001 — the fallback keeps the lane alive
        logger.warning(
            "[disk-watchdog] chat source types unavailable — using the "
            "built-in set",
            exc_info=True,
        )
    return frozenset({"telegram", "slack", "discord", "whatsapp"})


def _parse_original_source(raw: Any) -> tuple[str, str] | None:
    """``source_id:external_user_id`` — parsed with the notify tool's
    OWN validation (the same rules, so a binding accepted here is a
    binding the notify path accepts)."""
    if not raw:
        return None
    text = str(raw)
    if ":" not in text:
        return None
    source_id, external_user_id = text.split(":", 1)
    try:
        from daemon.tools import notify_user
    except Exception:  # noqa: BLE001 — the local rules mirror the tool's
        notify_user = None
    if notify_user is not None:
        pattern = getattr(notify_user, "_SOURCE_ID_RE", None)
        if pattern is not None and not pattern.match(source_id or ""):
            return None
        max_len = int(getattr(notify_user, "_EXTERNAL_USER_ID_MAX", 256))
        if not external_user_id or len(external_user_id) > max_len:
            return None
        unbound = getattr(notify_user, "_UNBOUND_SOURCE_IDS", frozenset())
        if source_id in unbound or source_id.startswith("internal_"):
            return None
        return source_id, external_user_id
    if not source_id or not external_user_id:
        return None
    if len(external_user_id) > 256:
        return None
    return source_id, external_user_id


def _target_hash(source_id: str, external_user_id: str) -> str:
    """The destination hash (the notify tool's own hash — the raw
    destination is never stored)."""
    try:
        from daemon.tools import notify_user

        return str(notify_user._target_hash(source_id, external_user_id))
    except Exception:  # noqa: BLE001 — the local hash mirrors the tool's
        return hashlib.sha256(
            f"{source_id}:{external_user_id}".encode("utf-8")
        ).hexdigest()


def _source_is_usable(manager: Any, source_id: str) -> bool:
    """Is the source REGISTERED, chat-typed, enabled and RUNNING?"""
    source_repo = getattr(manager, "_source_repository", None)
    if source_repo is None:
        return False
    try:
        row = source_repo.get_source_config(source_id)
    except Exception:  # noqa: BLE001 — an unreadable source is unusable
        logger.warning(
            "[disk-watchdog] source row read failed for %r", source_id,
            exc_info=True,
        )
        return False
    if row is None:
        return False
    if str(getattr(row, "source_type", "") or "") not in _chat_source_types():
        return False
    if getattr(row, "enabled", True) is False:
        return False
    registry = getattr(manager, "source_registry", None)
    if registry is None:
        return False
    try:
        adapter = registry.get(source_id)
    except Exception:  # noqa: BLE001 — no adapter is no binding
        logger.warning(
            "[disk-watchdog] adapter lookup failed for %r", source_id,
            exc_info=True,
        )
        return False
    if adapter is None:
        return False
    status = getattr(adapter, "status", None)
    value = getattr(status, "value", status)
    return str(value or "").lower() == "running"


def _binding_from_row(manager: Any, row: Any) -> dict | None:
    """The binding carried by ONE chat instance row (or None)."""
    instance_id = str(getattr(row, "instance_id", "") or "")
    if not instance_id:
        return None
    meta = getattr(row, "instance_metadata", None) or {}
    raw = meta.get("original_source") if isinstance(meta, dict) else None
    parsed = _parse_original_source(raw)
    if parsed is None:
        return None
    source_id, external_user_id = parsed
    if not _source_is_usable(manager, source_id):
        return None
    return {
        "instance_id": instance_id,
        "source_id": source_id,
        "target_hash": _target_hash(source_id, external_user_id),
        "external_user_id": external_user_id,
    }


def resolve_user_chat_binding(manager: Any) -> dict | None:
    """The user's bound chat destination (or None).

    The first candidate wins: a chat-typed instance whose
    ``instance_metadata["original_source"]`` parses as
    ``source_id:external_user_id`` (the SAME parse the notify tool
    applies), whose source row is registered, chat-typed and enabled,
    and whose adapter is RUNNING.

    Returns ``{"instance_id", "source_id", "target_hash",
    "external_user_id"}`` or None.
    """
    try:
        instance_repo = getattr(manager, "_instance_repository", None)
        if instance_repo is None:
            return None
        listed = instance_repo.list(
            source="chat", limit=50, order="activity"
        )
        rows = listed[0] if isinstance(listed, tuple) else listed
        for row in rows or []:
            binding = _binding_from_row(manager, row)
            if binding is not None:
                return binding
        return None
    except Exception as exc:  # noqa: BLE001 — never raise out of a read
        logger.warning(
            "[disk-watchdog] chat binding resolution failed: %s: %s",
            type(exc).__name__,
            exc,
        )
        return None


# ── the content ─────────────────────────────────────────────────────────


def _population(service: Any) -> str:
    """The fenced population (``host:{mount}``)."""
    try:
        fences = getattr(service, "fences", None)
        if fences is not None:
            return str(fences.population())
    except Exception:  # noqa: BLE001 — the population is cosmetic here
        logger.warning(
            "[disk-watchdog] population read failed", exc_info=True
        )
    return ""


def _evaluator_action(
    service: Any, verdict: Any, mode_result: dict | None
) -> str:
    """What the evaluator DID (dispatching / refused / unknown).

    ``mode_result`` (the dispatch outcome the service already has) is
    preferred; otherwise the decision is DERIVED READ-ONLY from the
    fences' ``pre_dispatch`` under the critical mode — that check
    writes nothing.
    """
    if isinstance(mode_result, dict):
        if mode_result.get("dispatched"):
            return "the metric path is dispatching a reclaim lane now"
        refusal = (
            mode_result.get("refused")
            or mode_result.get("refused_reason")
            or mode_result.get("reason")
        )
        if refusal:
            return f"refused: {refusal}"
    try:
        fences = getattr(service, "fences", None)
        if fences is None:
            return "unknown"
        decision = fences.pre_dispatch(
            str(getattr(verdict, "kind", "") or ""), mode="auto-critical"
        )
    except Exception as exc:  # noqa: BLE001 — the honest unknown
        logger.warning(
            "[disk-watchdog] critical alert fence read failed: %s: %s",
            type(exc).__name__,
            exc,
        )
        return f"unknown (the fence read failed: {type(exc).__name__})"
    if decision is None:
        return "unknown"
    if getattr(decision, "admissible", False):
        return "the metric path is dispatching a reclaim lane now"
    reason = str(getattr(decision, "reason_text", "") or "").strip()
    return f"refused: {reason}" if reason else "refused"


def _backoff_line(service: Any) -> str:
    """The automatic-dispatch backoff line (empty when the gate is open)."""
    try:
        from . import lane_state

        population = _population(service)
        state = lane_state.read_state(
            getattr(service, "engine", None), population
        )
        if not lane_state.gate_reason(state):
            return ""
        backoff_until, spacing_until = lane_state.effective_deadline(state)
        until = (
            backoff_until
            or spacing_until
            or str(getattr(state, "next_auto_dispatch_at", "") or "")
        )
        return f"automatic dispatch in backoff until {until}"
    except Exception:  # noqa: BLE001 — the line is informational
        logger.warning(
            "[disk-watchdog] critical alert lane-state read failed",
            exc_info=True,
        )
        return ""


def _build_content(
    service: Any, verdict: Any, mode_result: dict | None
) -> str:
    """The alert body: level, rate, what the evaluator did, the ask."""
    used_ratio, avail_bytes = _verdict_measurement(verdict)
    level = str(getattr(verdict, "level", "") or "critical")
    # THE AGE RIDES THE READING: a measured line says HOW OLD the
    # reading is (derived at render time from the verdict's ABSOLUTE
    # stamp).  A verdict with NO stamp renders the loud unknown-age
    # wording (never a bare number, never "current"); a verdict with NO
    # MEASUREMENT prints no number at all (nothing to age).
    age_fragment = ""
    if used_ratio is not None or avail_bytes is not None:
        age_fragment = _reading_age_fragment(
            verdict, cfg=getattr(service, "config", None)
        )
    lines = [
        "disk CRITICAL — the host filesystem is nearly full.",
        _measurement_line(
            level, used_ratio, avail_bytes, age_fragment=age_fragment
        ),
        f"what the evaluator did: "
        f"{_evaluator_action(service, verdict, mode_result)}",
    ]
    backoff = _backoff_line(service)
    if backoff:
        lines.append(backoff)
    lines.append(
        "Run disk_watchdog_run_now (manual) if you want a lane now — "
        "manual bypasses the 24h rule and the backoff (one lane in "
        "flight still applies)."
    )
    return "\n".join(lines)


# ── the two surfaces (chat first, board as the fallback) ───────────────


async def _send_chat(
    service: Any, binding: dict, content: str
) -> tuple[bool, str]:
    """The chat send through the notify pipeline (bounded)."""
    try:
        from daemon.tools import notify_user
    except Exception as exc:  # noqa: BLE001 — the board is the fallback
        return False, f"the notify tool is unavailable: {type(exc).__name__}"
    manager = getattr(service, "manager", None)
    try:
        audit_repo = notify_user._audit_repo_for(manager)
    except Exception:  # noqa: BLE001 — the ledger is the tool's own
        audit_repo = None
    try:
        outcome = await asyncio.wait_for(
            notify_user._notify_user_impl(
                manager=manager,
                audit_repo=audit_repo,
                current_instance_id=str(binding.get("instance_id", "") or ""),
                agent_id=notify_user.NOTIFY_AUTHORIZED_AGENT,
                message=content,
            ),
            timeout=CHAT_SEND_TIMEOUT_S,
        )
    except asyncio.TimeoutError:
        return False, "the chat send exceeded its 10s bound"
    except Exception as exc:  # noqa: BLE001 — the board is the fallback
        return False, f"{type(exc).__name__}: {exc}"
    if isinstance(outcome, dict) and outcome.get("ok"):
        return True, "delivered"
    if isinstance(outcome, str):
        return False, outcome[:400]
    return False, f"unexpected send outcome: {outcome!r}"[:400]


def _board_service(manager: Any) -> Any:
    """The manager's board service (or None — a degraded board)."""
    if manager is None:
        return None
    for attribute in ("_board_service", "board_service"):
        board = getattr(manager, attribute, None)
        if board is not None:
            return board
    return None


def _post_board(service: Any, content: str) -> tuple[bool, str]:
    """The board fallback (deduped against OPEN items carrying the tag)."""
    board = _board_service(getattr(service, "manager", None))
    if board is None:
        return False, "no board service"
    try:
        existing = board.list_items(status="open", tag=BOARD_TAG, limit=50)
    except Exception as exc:  # noqa: BLE001 — the write is the fallback
        logger.warning(
            "[disk-watchdog] board open-item read failed: %s: %s",
            type(exc).__name__,
            exc,
        )
        existing = None
    items: list[Any] = []
    if isinstance(existing, dict):
        items = list(existing.get("items") or [])
    elif isinstance(existing, list):
        items = list(existing)
    if items:
        return True, "an open card already carries the tag"
    try:
        board.create_item(
            title="disk CRITICAL — reclaim lane needed",
            body_md=content,
            tags=[BOARD_TAG],
            created_by_instance=BOARD_AUTHOR,
        )
    except Exception as exc:  # noqa: BLE001 — the board is best-effort
        return False, f"the board write failed: {type(exc).__name__}: {exc}"
    return True, "card created"


def _insert_notice(
    service: Any,
    population: str,
    binding: dict | None,
    channel: str,
    notified_at: str,
    verdict: Any,
    content: str,
) -> None:
    """The durable notice row (the six-hour rate limit's ledger)."""
    try:
        from daemon.models.disk_watchdog import DiskWatchdogNotice

        chosen = binding or {}
        # NO LAUNDERING: a verdict with no measurement carries None
        # into the notice payload (JSON-safe) — a 0.0 would read as a
        # CLEAN reading in the durable ledger.
        used_ratio, _avail_bytes = _verdict_measurement(verdict)
        row = DiskWatchdogNotice(
            kind=ALERT_KIND,
            population=population,
            subject=str(chosen.get("source_id", "") or ""),
            notified_at=notified_at,
            outcome=channel,
            payload={
                "channel": channel,
                "source_id": str(chosen.get("source_id", "") or ""),
                "target_hash": str(chosen.get("target_hash", "") or ""),
                "instance_id": str(chosen.get("instance_id", "") or ""),
                "level": str(getattr(verdict, "level", "") or ""),
                "used_ratio": used_ratio,
                # THE READING'S ABSOLUTE STAMP: the durable ledger keeps
                # the STAMP (the age is derived from it at render time —
                # an age is stale by definition).
                "sampled_at": getattr(verdict, "sampled_at", None),
                "content": content[:2000],
            },
        )
        storage.insert_notice(getattr(service, "engine", None), row)
    except Exception as exc:  # noqa: BLE001 — the ledger write is best-effort
        logger.warning(
            "[disk-watchdog] critical alert notice write failed: %s: %s",
            type(exc).__name__,
            exc,
        )


# ── the public entry point ─────────────────────────────────────────────


async def emit_critical_alert(
    service: Any, verdict: Any, mode_result: dict | None = None
) -> dict:
    """Emit the critical human alert (at most one per six hours).

    Returns ``{"sent", "channel", "reason", "notified_at",
    "next_eligible_at"}``. ``channel`` is ``"chat"``, ``"board"`` or
    ``"none"``. The function NEVER raises.
    """
    result: dict[str, Any] = {
        "sent": False,
        "channel": "none",
        "reason": "",
        "notified_at": "",
        "next_eligible_at": "",
    }
    try:
        engine = getattr(service, "engine", None)
        population = _population(service)
        now = _now_dt()
        try:
            latest = storage.latest_notice(
                engine, kind=ALERT_KIND, population=population
            )
        except Exception as exc:  # noqa: BLE001 — the ALERT path fails OPEN
            logger.warning(
                "[disk-watchdog] critical alert: the notice ledger read "
                "failed: %s: %s — alerting anyway",
                type(exc).__name__,
                exc,
            )
            latest = None
        if latest is not None:
            notified = _parse_iso(getattr(latest, "notified_at", ""))
            if notified is not None and (
                (now - notified).total_seconds() < ALERT_INTERVAL_S
            ):
                result["reason"] = "rate-limited (6h)"
                result["notified_at"] = str(
                    getattr(latest, "notified_at", "") or ""
                )
                result["next_eligible_at"] = (
                    notified + timedelta(seconds=ALERT_INTERVAL_S)
                ).isoformat()
                return result

        content = _build_content(service, verdict, mode_result)
        binding = resolve_user_chat_binding(getattr(service, "manager", None))
        channel = "none"
        reason = ""
        if binding is not None:
            delivered, detail = await _send_chat(service, binding, content)
            if delivered:
                channel = "chat"
                reason = "sent to the bound chat"
            else:
                reason = f"the chat send failed: {detail}"
                logger.warning(
                    "[disk-watchdog] critical alert chat send failed: %s",
                    detail,
                )
        else:
            reason = "no chat binding"
        if channel == "none":
            created, detail = _post_board(service, content)
            if created:
                channel = "board"
                reason = f"{reason}; {detail}".strip("; ")
            else:
                reason = f"{reason}; the board fallback failed: {detail}"
        if channel != "none":
            notified_at = storage.now_iso()
            _insert_notice(
                service, population, binding, channel, notified_at, verdict,
                content,
            )
            result["sent"] = True
            result["channel"] = channel
            result["reason"] = reason
            result["notified_at"] = notified_at
            result["next_eligible_at"] = (
                _parse_iso(notified_at) or now
            ) + timedelta(seconds=ALERT_INTERVAL_S)
            result["next_eligible_at"] = result[
                "next_eligible_at"
            ].isoformat()
        else:
            result["reason"] = reason
        return result
    except Exception as exc:  # noqa: BLE001 — never raise out of the lane
        logger.warning(
            "[disk-watchdog] critical alert failed: %s: %s",
            type(exc).__name__,
            exc,
            exc_info=True,
        )
        result["reason"] = f"error: {type(exc).__name__}: {exc}"
        return result
