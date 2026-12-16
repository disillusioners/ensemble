"""Generic SYSTEM-OWNED schedule ROW-CLASS chokepoint.

THE CLASS RULE (A1)
-------------------
A schedule row (a ``source_configs`` row of ``source_type="scheduler"``)
belongs to one of exactly two OWNER CLASSES:

* ``"system"`` — a DAEMON-OWNED row.  TWO independent signals mark it and
  EITHER suffices:

  1. ``row.system_owned is True`` — the protection column minted by the
     disk-watchdog commission (2026-12-13); and
  2. ``row.config["system_key"]`` is a non-empty string — the stable
     SYSTEM IDENTITY the boot seeder matches rows by (never the human
     label, which an operator can rename).

* ``"agent"`` — everything else (minted through the agent tool or the REST
  interface by an agent or an operator).

WHY A CHOKEPOINT MODULE (A1)
----------------------------
Before this module the system-row refusal lived in three ad-hoc places
(the cancel tool's inline check, the PUT route's guard, the sources PUT
guard) with a single untyped ``SystemOwnedScheduleError``.  That shape
cannot answer "WHICH verb was refused, and why" — a caller only sees one
opaque string.  This module is the ONE classification + refusal
chokepoint: every surface (agent tools, REST routers, service paths)
consults :func:`assert_row_mutable` and the refusal is a TYPED exception
(:class:`SystemScheduleRefused`) carrying a CLOSED-VOCABULARY reason code
(one per refused verb family, below).  Routers map the exception to HTTP
403 carrying the code; tools map it to the house ``ERROR: ...`` echo
carrying the code.  NO surface invents its own refusal.

CLOSED VOCABULARY — one reason code per refused verb family
-----------------------------------------------------------
========================================  ==========================================
verb family                               reason code
========================================  ==========================================
create-as-system                          ``SYSTEM_SCHEDULE_CREATE_AS_SYSTEM``
update (message/label/when/cron/tz/prio)  ``SYSTEM_SCHEDULE_UPDATE``
condition-edit                            ``SYSTEM_SCHEDULE_CONDITION_EDIT``
pause                                     ``SYSTEM_SCHEDULE_PAUSE``
resume                                    ``SYSTEM_SCHEDULE_RESUME``
stop                                      ``SYSTEM_SCHEDULE_STOP``
start                                     ``SYSTEM_SCHEDULE_START``
cancel                                    ``SYSTEM_SCHEDULE_CANCEL``
delete                                    ``SYSTEM_SCHEDULE_DELETE``
enable-disable-toggle                     ``SYSTEM_SCHEDULE_ENABLE_DISABLE``
config-replace                            ``SYSTEM_SCHEDULE_CONFIG_REPLACE``
run-now (fence refusals — A4)             ``SYSTEM_SCHEDULE_RUN_NOW_*`` (see below)
========================================  ==========================================

The run-now family carries the fence refusal taxonomy (typed refusals for
EVERY fence refusal — the run-now verb cannot bypass the evaluator):

* ``SYSTEM_SCHEDULE_RUN_NOW_LANE_IN_FLIGHT`` — a cleanup lane is already in
  flight (rule 3 census / the in-process dispatch lock);
* ``SYSTEM_SCHEDULE_RUN_NOW_LANE_WINDOW`` — rule 6: one lane per 24 h per
  population (a lane was already dispatched inside the window);
* ``SYSTEM_SCHEDULE_RUN_NOW_BACKOFF`` — the post-void backoff is live;
* ``SYSTEM_SCHEDULE_RUN_NOW_NOT_AUTHORISED`` — the evaluator authorises
  nothing (no sustained breach);
* ``SYSTEM_SCHEDULE_RUN_NOW_CONFIG_DEGRADED`` — the owner config is
  degraded (fail-closed);
* ``SYSTEM_SCHEDULE_RUN_NOW_NOT_PERMITTED`` — the caller may not ask
  (the owner's runtime gate, mirroring ``disk_watchdog_run_now``);
* ``SYSTEM_SCHEDULE_RUN_NOW_UNAVAILABLE`` — the owning service is not
  armed;
* ``SYSTEM_SCHEDULE_RUN_NOW_FENCE_REFUSED`` — any other fence refusal.

OPERATOR OVERRIDE
-----------------
The single explicit operator override is the daemon env
``ENSEMBLE_SYSTEM_OWNED_WRITE_OVERRIDE``, read PER CALL from the process
environment (``os.environ.get``) by the host operator; it is deliberately
NOT a request parameter and is not reachable from any agent tool.
"""

from __future__ import annotations

import logging
import os
from typing import Any

logger = logging.getLogger(__name__)

#: The operator-only override env (read PER CALL from the process
#: environment; never a request parameter — a request-shaped flag would be
#: reachable by any caller with bash access to the API).
SYSTEM_OWNED_WRITE_OVERRIDE_ENV = "ENSEMBLE_SYSTEM_OWNED_WRITE_OVERRIDE"

_TRUTHY = {"1", "true", "yes", "on"}

#: The two owner classes (closed vocabulary).
OWNER_SYSTEM = "system"
OWNER_AGENT = "agent"

#: The ``config`` key carrying the stable SYSTEM IDENTITY (never a label).
SYSTEM_KEY_CONFIG_FIELD = "system_key"

# ── verb families (closed vocabulary) ──────────────────────────────────
VERB_CREATE_AS_SYSTEM = "create-as-system"
VERB_UPDATE = "update"
VERB_CONDITION_EDIT = "condition-edit"
VERB_PAUSE = "pause"
VERB_RESUME = "resume"
VERB_STOP = "stop"
VERB_START = "start"
VERB_CANCEL = "cancel"
VERB_DELETE = "delete"
VERB_ENABLE_DISABLE = "enable-disable-toggle"
VERB_CONFIG_REPLACE = "config-replace"
VERB_RUN_NOW = "run-now"

# ── reason codes — one per refused verb family ─────────────────────────
CODE_CREATE_AS_SYSTEM = "SYSTEM_SCHEDULE_CREATE_AS_SYSTEM"
CODE_UPDATE = "SYSTEM_SCHEDULE_UPDATE"
CODE_CONDITION_EDIT = "SYSTEM_SCHEDULE_CONDITION_EDIT"
CODE_PAUSE = "SYSTEM_SCHEDULE_PAUSE"
CODE_RESUME = "SYSTEM_SCHEDULE_RESUME"
CODE_STOP = "SYSTEM_SCHEDULE_STOP"
CODE_START = "SYSTEM_SCHEDULE_START"
CODE_CANCEL = "SYSTEM_SCHEDULE_CANCEL"
CODE_DELETE = "SYSTEM_SCHEDULE_DELETE"
CODE_ENABLE_DISABLE = "SYSTEM_SCHEDULE_ENABLE_DISABLE"
CODE_CONFIG_REPLACE = "SYSTEM_SCHEDULE_CONFIG_REPLACE"

#: The run-now fence-refusal taxonomy (A4) — one code per refusal shape.
CODE_RUN_NOW_FENCE_REFUSED = "SYSTEM_SCHEDULE_RUN_NOW_FENCE_REFUSED"
CODE_RUN_NOW_LANE_IN_FLIGHT = "SYSTEM_SCHEDULE_RUN_NOW_LANE_IN_FLIGHT"
CODE_RUN_NOW_LANE_WINDOW = "SYSTEM_SCHEDULE_RUN_NOW_LANE_WINDOW"
CODE_RUN_NOW_BACKOFF = "SYSTEM_SCHEDULE_RUN_NOW_BACKOFF"
CODE_RUN_NOW_NOT_AUTHORISED = "SYSTEM_SCHEDULE_RUN_NOW_NOT_AUTHORISED"
CODE_RUN_NOW_CONFIG_DEGRADED = "SYSTEM_SCHEDULE_RUN_NOW_CONFIG_DEGRADED"
CODE_RUN_NOW_NOT_PERMITTED = "SYSTEM_SCHEDULE_RUN_NOW_NOT_PERMITTED"
CODE_RUN_NOW_UNAVAILABLE = "SYSTEM_SCHEDULE_RUN_NOW_UNAVAILABLE"

#: verb family -> its ONE refusal code (the closed vocabulary).
VERB_REASON_CODES: dict[str, str] = {
    VERB_CREATE_AS_SYSTEM: CODE_CREATE_AS_SYSTEM,
    VERB_UPDATE: CODE_UPDATE,
    VERB_CONDITION_EDIT: CODE_CONDITION_EDIT,
    VERB_PAUSE: CODE_PAUSE,
    VERB_RESUME: CODE_RESUME,
    VERB_STOP: CODE_STOP,
    VERB_START: CODE_START,
    VERB_CANCEL: CODE_CANCEL,
    VERB_DELETE: CODE_DELETE,
    VERB_ENABLE_DISABLE: CODE_ENABLE_DISABLE,
    VERB_CONFIG_REPLACE: CODE_CONFIG_REPLACE,
    VERB_RUN_NOW: CODE_RUN_NOW_FENCE_REFUSED,
}

#: Every code this module can raise (the closed vocabulary, as a set).
RUN_NOW_REASON_CODES: frozenset[str] = frozenset(
    {
        CODE_RUN_NOW_FENCE_REFUSED,
        CODE_RUN_NOW_LANE_IN_FLIGHT,
        CODE_RUN_NOW_LANE_WINDOW,
        CODE_RUN_NOW_BACKOFF,
        CODE_RUN_NOW_NOT_AUTHORISED,
        CODE_RUN_NOW_CONFIG_DEGRADED,
        CODE_RUN_NOW_NOT_PERMITTED,
        CODE_RUN_NOW_UNAVAILABLE,
    }
)

REFUSAL_CODES: frozenset[str] = frozenset(
    set(VERB_REASON_CODES.values()) | set(RUN_NOW_REASON_CODES)
)

#: Per-verb phrase used in the human-readable refusal message.
_VERB_PHRASES: dict[str, str] = {
    VERB_CANCEL: "NOT agent-cancellable",
    VERB_CREATE_AS_SYSTEM: "NOT mintable through the agent interface",
}


def system_owned_write_override_enabled() -> bool:
    """True only when the operator armed the override.

    Read PER CALL from the process environment (``os.environ.get``) — the
    value is not cached at daemon start.
    """
    raw = os.environ.get(SYSTEM_OWNED_WRITE_OVERRIDE_ENV)
    if raw is None:
        return False
    return raw.strip().lower() in _TRUTHY


# ---------------------------------------------------------------------------
# The classifier
# ---------------------------------------------------------------------------


def system_key_of(row: object) -> str | None:
    """The row's SYSTEM identity (a non-empty string) or ``None``.

    TWO read shapes, config first:
    * ``row.config["system_key"]`` — the stored column shape (a real
      ``source_configs`` row);
    * ``row.system_key`` — the SERIALIZED shape: a ``ScheduleDetail``
      (or a tool fallback object) carries the key as an ATTRIBUTE with
      no ``config`` dict.  Reading it keeps the tool pre-gate's loud
      refusal working for a key-only row (A1/FIX-10).

    Strict: only a REAL non-blank string is the identity — a MagicMock's
    truthy attribute or a whitespace-only value is not.
    """
    config = getattr(row, "config", None)
    if isinstance(config, dict):
        value = config.get(SYSTEM_KEY_CONFIG_FIELD)
        if isinstance(value, str) and value.strip():
            return value.strip()
    attr = getattr(row, SYSTEM_KEY_CONFIG_FIELD, None)
    if isinstance(attr, str) and attr.strip():
        return attr.strip()
    return None


def is_system_owned_flag(row: object) -> bool:
    """Strict ``is True`` on the protection column (a truthy mock is not)."""
    return getattr(row, "system_owned", None) is True


def is_system_row(row: object) -> bool:
    """True when ``row`` belongs to the SYSTEM owner class.

    EITHER signal suffices: the ``system_owned`` flag OR a non-null
    ``config["system_key"]``.  ``None`` and non-dict ``config`` read as
    agent-owned.
    """
    if row is None:
        return False
    return is_system_owned_flag(row) or system_key_of(row) is not None


def owner_class(row: object) -> str:
    """``"system"`` | ``"agent"`` — the closed owner-class vocabulary."""
    return OWNER_SYSTEM if is_system_row(row) else OWNER_AGENT


# ---------------------------------------------------------------------------
# The typed refusal
# ---------------------------------------------------------------------------


class SystemOwnedScheduleError(ValueError):
    """Base refusal for a system-owned schedule write (back-compat name).

    Historically the ONE untyped refusal class.  It is kept as the BASE of
    :class:`SystemScheduleRefused` so every existing ``except
    SystemOwnedScheduleError`` site (routers, tools, tests) keeps catching
    the typed refusal unchanged.
    """


def _display_name(row: object) -> str:
    name = getattr(row, "name", None)
    if not name:
        name = getattr(row, "label", None)
    return str(name) if name else "?"


def build_refusal_message(
    row: object,
    *,
    code: str,
    verb: str,
    operation: str | None = None,
) -> str:
    """The loud, Emperor-named refusal text (shared by every surface)."""
    system_key = system_key_of(row)
    phrase = _VERB_PHRASES.get(verb, "NOT agent-mutable")
    op_text = operation or verb
    key_text = f", system_key={system_key}" if system_key else ""
    return (
        f"REFUSED — schedule {_display_name(row)!r} "
        f"(source_id={getattr(row, 'source_id', '?')}{key_text}) is "
        f"SYSTEM-OWNED (protected) [{code}]: operation={op_text} is not "
        f"permitted for system-owned schedules — they are {phrase} "
        "(Emperor's ruling, system-disk-metric-alert commission "
        "2026-12-13; the disk-watchdog hourly backstop is the motivating "
        "protected row). Operator override: start the daemon with "
        f"{SYSTEM_OWNED_WRITE_OVERRIDE_ENV}=1."
    )


class SystemScheduleRefused(SystemOwnedScheduleError):
    """A TYPED system-owned-schedule refusal (closed-vocabulary code).

    Attributes:
        code: the reason code (one of :data:`REFUSAL_CODES`).
        verb: the refused verb family (one of the ``VERB_*`` constants).
        system_key: the row's ``config["system_key"]`` when it had one.
        source_id: the row's id (echo for receipts).
    """

    def __init__(
        self,
        code: str,
        verb: str,
        *,
        system_key: str | None = None,
        source_id: str | None = None,
        message: str | None = None,
    ) -> None:
        self.code = code
        self.verb = verb
        self.system_key = system_key
        self.source_id = source_id
        super().__init__(
            message
            or (
                f"REFUSED [{code}] — operation={verb} is not permitted "
                "for a system-owned schedule"
            )
        )


def refusal_code_for(verb: str) -> str:
    """The ONE reason code for a refused verb family."""
    return VERB_REASON_CODES.get(verb, CODE_UPDATE)


# ---------------------------------------------------------------------------
# The assertions (the chokepoint)
# ---------------------------------------------------------------------------


def assert_row_mutable(
    row: object,
    *,
    verb: str,
    operation: str | None = None,
    code: str | None = None,
) -> None:
    """REFUSE a mutating verb against a SYSTEM row (the chokepoint).

    No-ops for an agent-owned row (``None`` included).  Raises
    :class:`SystemScheduleRefused` (a :class:`SystemOwnedScheduleError`, a
    ``ValueError``) carrying ``code`` — the caller-supplied code
    (run-now fence taxonomy) or the verb family's single code.

    The operator override (:func:`system_owned_write_override_enabled`)
    turns the refusal into a WARNING + allow — the ONE documented escape.
    """
    if not is_system_row(row):
        return
    if system_owned_write_override_enabled():
        logger.warning(
            "SYSTEM-OWNED schedule write ALLOWED by operator override "
            "(%s): operation=%s source_id=%s",
            SYSTEM_OWNED_WRITE_OVERRIDE_ENV,
            operation or verb,
            getattr(row, "source_id", "?"),
        )
        return
    reason = code or refusal_code_for(verb)
    raise SystemScheduleRefused(
        reason,
        verb,
        system_key=system_key_of(row),
        source_id=getattr(row, "source_id", None),
        message=build_refusal_message(
            row, code=reason, verb=verb, operation=operation
        ),
    )


def assert_not_creating_system_row(config: object, *, verb: str = VERB_CREATE_AS_SYSTEM) -> None:
    """REFUSE minting a system row through the create interface.

    The create surface never legitimately carries a ``system_key`` — only
    the daemon-side seeder mints system rows.  A create payload/route that
    would persist ``config["system_key"]`` is refused (defense in depth;
    the sources REST create already answers the same rule with
    ``SYSTEM_KEY_RESERVED``).
    """
    if isinstance(config, dict) and config.get(SYSTEM_KEY_CONFIG_FIELD):
        raise SystemScheduleRefused(
            CODE_CREATE_AS_SYSTEM,
            verb,
            system_key=str(config.get(SYSTEM_KEY_CONFIG_FIELD)),
            message=(
                "REFUSED [SYSTEM_SCHEDULE_CREATE_AS_SYSTEM]: "
                f"config.{SYSTEM_KEY_CONFIG_FIELD} is the SYSTEM identity of "
                "a daemon-minted row — it cannot be set through the agent "
                f"interface (Emperor's ruling, system-disk-metric-alert "
                "commission 2026-12-13)."
            ),
        )


#: The protection COLUMN as it can ride a free-form config dict.  A generic
#: config write must never set it (the column is a daemon-side write only).
SYSTEM_OWNED_CONFIG_FIELD = "system_owned"

#: The historical sources-route literal kept as the ``legacy_code`` alias.
LEGACY_SYSTEM_KEY_RESERVED = "SYSTEM_KEY_RESERVED"


def assert_config_not_promoting_system(
    incoming_config: object,
    stored_key: str | None,
    *,
    surface: str = "",
) -> None:
    """REFUSE a config write that would PROMOTE a row into the SYSTEM class.

    B1 (system-schedule-row-class fix pass): both free-form config PUT
    routes (``PUT /api/schedules/{id}`` and ``PUT /api/sources/{id}``)
    replace/merge the JSON config column with NO key filter, so an incoming
    ``config.system_key`` could turn an ordinary agent row into a SYSTEM row
    from the next read on — after which every verb refuses it AND the GC
    exempts it (unremovable in-app).  This helper is the ONE shared gate;
    both routes call it BEFORE any merge.

    Rule (binding):
    * an incoming ``system_key`` that is not ``None`` and DIFFERS from the
      stored value → REFUSED, primary code
      ``SYSTEM_SCHEDULE_CREATE_AS_SYSTEM`` (one vocabulary across the
      schedule class), ``legacy_code`` ``SYSTEM_KEY_RESERVED`` (the
      sources route's historical literal stays as the alias);
    * an IDENTICAL value PASSES (GET → PUT round-trips keep working);
    * ``None`` / absent PASSES (nothing is being promoted).

    It NEVER mutates the incoming dict (the caller pops the flag column
    separately, via :func:`strip_reserved_config_keys`).
    """
    if not isinstance(incoming_config, dict):
        return
    incoming_key = incoming_config.get(SYSTEM_KEY_CONFIG_FIELD)
    if incoming_key is None or incoming_key == stored_key:
        return
    raise SystemScheduleRefused(
        CODE_CREATE_AS_SYSTEM,
        VERB_CREATE_AS_SYSTEM,
        system_key=str(incoming_key),
        message=(
            "REFUSED [SYSTEM_SCHEDULE_CREATE_AS_SYSTEM]: "
            f"config.{SYSTEM_KEY_CONFIG_FIELD} is the SYSTEM identity of a "
            "daemon-minted row — a config write cannot set or change it "
            f"(incoming={incoming_key!r}, stored={stored_key!r}"
            + (f", surface={surface}" if surface else "")
            + "). Operator path: none through the API; the daemon seeder "
            "owns the identity (Emperor's ruling, system-disk-metric-alert "
            "commission 2026-12-13)."
        ),
    )


def strip_reserved_config_keys(config: object) -> object:
    """Drop the daemon-only ``system_owned`` key from an incoming config.

    Returns ``config`` unchanged for a non-dict.  The protection FLAG is a
    COLUMN written only by daemon-side paths; a free-form config PUT must
    never set it (B1).  ``system_key`` is NOT stripped here — it is
    adjudicated by :func:`assert_config_not_promoting_system` (an identical
    echo must survive a GET → PUT round-trip).
    """
    if isinstance(config, dict):
        config.pop(SYSTEM_OWNED_CONFIG_FIELD, None)
    return config



def run_now_refusal_code(refused_reason: str | None) -> str:
    """Map a watchdog fence/dispatch refusal reason onto the run-now taxonomy.

    ``refused_reason`` is the free text the owning service returned (the
    ``Fences.pre_dispatch`` reason text, the dispatch-lock refusal, or the
    evaluator's "not authorised" note).  The mapping is by PREFIX family —
    the fence text families are stable ("post-void backoff", "rule 6",
    "rule 3", "dispatch lock", "not authorised", "config degraded").
    """
    text = (refused_reason or "").lower()
    if not text:
        return CODE_RUN_NOW_FENCE_REFUSED
    if "backoff" in text:
        return CODE_RUN_NOW_BACKOFF
    # Census UNKNOWN is NOT "in flight" — the fence could not READ the
    # census, so the refusal is the generic fail-closed fence refusal
    # (checked BEFORE the in-flight patterns: the unknown text names the
    # census too, but its meaning is "unreadable", not "live lane").
    if "census unknown" in text or "census unreadable" in text:
        return CODE_RUN_NOW_FENCE_REFUSED
    if "dispatch lock" in text or "already in flight" in text:
        return CODE_RUN_NOW_LANE_IN_FLIGHT
    if "rule 3" in text or "in-flight census" in text or "census" in text:
        return CODE_RUN_NOW_LANE_IN_FLIGHT
    if "rule 6" in text or "24h" in text or "24 h" in text or "one lane" in text:
        return CODE_RUN_NOW_LANE_WINDOW
    if "no sustained" in text or "not authorised" in text or "not authorized" in text:
        return CODE_RUN_NOW_NOT_AUTHORISED
    if "config degraded" in text or "degraded" in text:
        return CODE_RUN_NOW_CONFIG_DEGRADED
    return CODE_RUN_NOW_FENCE_REFUSED


__all__ = [
    "SYSTEM_OWNED_WRITE_OVERRIDE_ENV",
    "SYSTEM_KEY_CONFIG_FIELD",
    "OWNER_SYSTEM",
    "OWNER_AGENT",
    "VERB_CREATE_AS_SYSTEM",
    "VERB_UPDATE",
    "VERB_CONDITION_EDIT",
    "VERB_PAUSE",
    "VERB_RESUME",
    "VERB_STOP",
    "VERB_START",
    "VERB_CANCEL",
    "VERB_DELETE",
    "VERB_ENABLE_DISABLE",
    "VERB_CONFIG_REPLACE",
    "VERB_RUN_NOW",
    "VERB_REASON_CODES",
    "REFUSAL_CODES",
    "RUN_NOW_REASON_CODES",
    "SystemOwnedScheduleError",
    "SystemScheduleRefused",
    "system_owned_write_override_enabled",
    "system_key_of",
    "is_system_owned_flag",
    "is_system_row",
    "owner_class",
    "build_refusal_message",
    "refusal_code_for",
    "assert_row_mutable",
    "assert_not_creating_system_row",
    "run_now_refusal_code",
]
