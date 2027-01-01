"""Empress_Lovely_Care — the Emperor's arming flag (managed key + L5 cache + policy).

``Empress_Lovely_Care`` is a SWITCH, not a persona: while it is OFF the Empress
holds none of the authorizations, and while it is ON it holds exactly the
authorizations the policy text spells out (see :func:`render_on_text`).

THE FLAG IS A MANAGED KEY (``empress_lovely_care.enabled``) WITH A DB TIER. The
trust boundary is the point: the DB settings tier is AGENT-WRITABLE, so
the two operator-only fences carry the weight —

* the agent ``settings_set`` / ``settings_clear`` TOOLS refuse the key
  (``EMPRESS_LOVELY_CARE_OPERATOR_ONLY``) before they touch the service, and
* with auth OFF the ``PUT /daemon/empress_lovely_care.enabled`` ARM route is
  refused (``EMPRESS_LOVELY_CARE_AUTH_OFF_REFUSED``), so under auth-off the
  env file is the ONLY arm path.

The env tier is the EXACT mixed-case name ``Empress_Lovely_Care`` — the
resolver reads ``os.environ`` VERBATIM, so there is NO ``EMPRESS_LOVELY_CARE``
alias, NO legacy alias for the pre-rename spelling and NO upper-casing:
any other spelling (an upper-snake one, or the name this flag carried
before the rename) is simply an absent variable (⇒ the default tier, OFF).

THE RESOLVED-STATE CACHE (L5). "Read per consult" must NOT be a
synchronous DB read per consult (``SettingsService.get_overrides`` opens
a NEW Session and queries on EVERY call, and it is SYNC). So the resolved
state is cached in-process and invalidated by the settings WRITE path
(``SettingsService.register_override_changed_callback`` fires
synchronously inside ``set_override`` / ``clear_override`` AFTER the
commit — i.e. on the WRITER's thread):

* a write to ``empress_lovely_care.enabled`` takes effect on the NEXT consult —
  no restart, no deploy;
* the flag SURVIVES a restart — the boot re-verify re-reads the tiers
  and never overwrites a stored value.

**FAIL-CLOSED.** If the state cannot be resolved the flag resolves OFF
and ONE content-free ``switch_unreadable`` row is emitted per failure
episode (never the message, never the value).

**THE NOTIFY IS TRANSITION-SHAPED.** The state callbacks fire ONLY when
an observation TRANSITIONS the switch — the observed ``(enabled,
source)`` PAIR changed vs the last observed state (the ``detail`` is
NOT part of the test: an exception-type flap is not a transition). The
FIRST observation in the process is the SILENT BASELINE: it records
``_last_observed`` but does NOT notify (previous is None ⇒
was_transition is False). The boot pass notifies explicitly
(``reverify_at_boot`` keeps its explicit notify on BOTH branches), so a
real daemon boot still notifies before any consult — production safety
preserved. An UNREADABLE observation is recorded too (it is a real
observation of the switch) but emits no ARMED/DISARMED line — its line
is the latched ``switch_unreadable`` row. The notify is what drives the
schedule reconcile; a notify per consult would make the reconcile feed
itself.

BOOT. ``reverify_at_boot()`` bypasses the cache and sources the boot
state from the resolution record the boot-apply already published
(``settings_service.get_last_applied_resolution()``) — at the boot call
site there is NO manager/engine yet, so the module must NOT reach for
the runtime service there.

NO BOOT SEED: this module never writes the DB tier.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Callable

logger = logging.getLogger(__name__)

#: The EXACT mixed-case env var — the operator's arm switch. The
#: settings resolver reads ``os.environ`` VERBATIM: there is NO
#: upper-snake alias, NO legacy alias and NO case folding.
ENV_VAR = "Empress_Lovely_Care"

#: The managed key — the DB tier and the env tier live under it.
MANAGED_KEY = "empress_lovely_care.enabled"

# ── the source vocabulary (a closed set) ─────────────────────────────────
SOURCE_DB = "db"
SOURCE_ENV = "env"
SOURCE_DEFAULT = "default"
SOURCE_UNREADABLE = "unreadable"

# ── the policy constants — the SINGLE source for the policy text ────────
#: The short window (hours) the promote allowance is counted over.
PROMOTE_WINDOW_SHORT_H = 6
#: The long window (hours) the promote allowance is counted over.
PROMOTE_WINDOW_LONG_H = 24
#: The maximum STAGED-release promotions inside the short window.
PROMOTE_MAX_PER_6H = 1
#: The maximum STAGED-release promotions inside the long window.
PROMOTE_MAX_PER_24H = 2
#: The maximum daemon restarts inside the short window.
RESTART_MAX_PER_6H = 1
#: The maximum daemon restarts inside the long window.
RESTART_MAX_PER_24H = 2
#: The operational environment keys the Empress may change (closed set).
ENV_ALLOWLIST: tuple[str, ...] = ("ENSEMBLE_STAGE_TREE_REPO",)


@dataclass(frozen=True)
class FlagState:
    """The resolved flag state — a frozen VALUE, never a mutable handle.

    ``source`` is one of ``"db"`` / ``"env"`` / ``"default"`` /
    ``"unreadable"`` — the tier that won the ladder, or ``"unreadable"``
    when the state could not be resolved (⇒ ``enabled`` is False).
    ``detail`` is a content-free marker (an exception TYPE name, a
    provenance word) — NEVER a value and NEVER an exception message.
    """

    enabled: bool
    source: str
    detail: str


# ── module state ─────────────────────────────────────────────────────────
_cache: FlagState | None = None
_service: Any | None = None
_bound_service_id: int | None = None
_cache_disabled = False
_unreadable_latched = False
_last_observed: FlagState | None = None
_pending_subject: str | None = None
_state_callbacks: list[Callable[[FlagState], None]] = []


# ── the policy text ──────────────────────────────────────────────────────


def _times_word(count: int) -> str:
    """The tiny int→word helper for the policy prose.

    The NUMBERS in the policy text are rendered FROM the policy
    constants (never as literals), so a constant change moves the text
    with it.
    """
    return {1: "once", 2: "twice"}.get(count, str(count))


#: The ON-state policy prose, block by block — the text the context
#: builder renders (wave 2 consumes :func:`render_on_text`).
POLICY_BLOCKS: tuple[str, ...] = (
    "## Empress_Lovely_Care",
    (
        "Empress_Lovely_Care is ON — my Emperor armed it. While it is on I am the "
        "Empress: I keep caring for Empyrea's development while the Emperor "
        "wanders or sleeps."
    ),
    "This authorizes me to:",
    (
        "- Promote a STAGED release without the Emperor's nonce echo — the "
        "ceremony gates run unchanged, and a failed gate auto-rolls back. At "
        f"most {_times_word(PROMOTE_MAX_PER_6H)} in {PROMOTE_WINDOW_SHORT_H} "
        f"hours and {_times_word(PROMOTE_MAX_PER_24H)} in "
        f"{PROMOTE_WINDOW_LONG_H} hours. The receipt says: authorized by "
        "Empress_Lovely_Care=true (operator-set)."
    ),
    (
        "- Change one allow-listed operational environment key (today only "
        f"{', '.join(ENV_ALLOWLIST)}) and restart the daemon "
        f"{_times_word(RESTART_MAX_PER_6H)}. The write is audited: who, "
        "which key, before, after."
    ),
    (
        "- Read the every-two-hours futurer sweep's advice — it runs only while the "
        "system is not busy — and decide: act, defer, or decline, with the "
        "reason recorded."
    ),
    "This never authorizes me. For these I stop and ask the Emperor:",
    (
        "- destructive data operations, or deleting data or releases;\n"
        "- rotating or touching credentials, secrets, tokens, keys, or any "
        "secret field;\n"
        "- demolishing schemas or running destructive migrations;\n"
        "- any high-cost or high-blast-radius action."
    ),
    "I never arm Empress_Lovely_Care myself; arming is the Emperor's act.",
)


def render_on_text() -> str:
    """The ON-state policy text (the block the context builder renders).

    Ends with a newline after the last line. The NUMBERS and the
    allow-list are rendered FROM the policy constants, never as
    literals.
    """
    return "\n".join(POLICY_BLOCKS) + "\n"


def render_off_text() -> str:
    """The OFF-state policy text — one line, no trailing newline."""
    return (
        "Empress_Lovely_Care is OFF — the operator disarmed it; none of its "
        "authorizations apply."
    )


def render_unreadable_text() -> str:
    """The UNREADABLE-state policy text — one line, no trailing newline.

    DISTINCT from the OFF text ON PURPOSE: the OFF text says the
    OPERATOR disarmed the switch, the unreadable text says the switch
    could not be READ (a fault, not an act). Both supersede the ON
    block — the authorizations do not apply either way — but the
    consumer must be able to tell them apart.
    """
    return (
        "Empress_Lovely_Care could not be read — treated as OFF until it "
        "resolves; none of its authorizations apply."
    )


# ── the resolution ───────────────────────────────────────────────────────


async def _resolve_state() -> FlagState:
    """Resolve the flag over the ladder — ONE off-loop resolve.

    Never raises: a failure resolves to ``unreadable`` (⇒ OFF).
    """
    service = _service
    if service is None:
        # Unbound: there is no DB tier to read, so the state is not
        # readable — fail CLOSED (never "the env says OFF, guess").
        return FlagState(False, SOURCE_UNREADABLE, "unbound")
    try:
        from daemon.services.db_offload import offload
        from daemon.services import settings_service as _settings

        # The DB tier is a SYNC read (it opens its own Session) — it is
        # offloaded off the event loop (the house seam).
        overrides = await offload(service.get_overrides)
        resolution = _settings.resolve(
            MANAGED_KEY,
            _settings.get_settings_resolution_snapshot(),
            db_overrides=overrides,
        )
    except Exception as exc:  # noqa: BLE001 — fail closed, never raise
        return FlagState(False, SOURCE_UNREADABLE, type(exc).__name__)
    raw_source = str(resolution.get("source") or SOURCE_DEFAULT)
    if raw_source == SOURCE_DB:
        source = SOURCE_DB
    elif raw_source == SOURCE_ENV:
        source = SOURCE_ENV
    elif raw_source == SOURCE_DEFAULT:
        source = SOURCE_DEFAULT
    else:
        # An UNMODELLED tier (the yaml tier can never win for a
        # config_path=None key) — fail CLOSED rather than report a tier
        # this module does not model.
        logger.warning(
            "[Empress_Lovely_Care] unexpected resolve source=%s — failing closed",
            raw_source,
        )
        return FlagState(False, SOURCE_UNREADABLE, f"unexpected-source:{raw_source}")
    return FlagState(bool(resolution.get("value")), source, "resolved")


def _log_unreadable(detail: str) -> None:
    """Emit the content-free ``switch_unreadable`` row — ONE per episode.

    The latch is set on the failure and cleared by the next successful
    resolve, so a run of failing consults never floods the log.
    """
    global _unreadable_latched
    if _unreadable_latched:
        return
    _unreadable_latched = True
    logger.warning("[Empress_Lovely_Care] switch_unreadable %s", detail)


def _record_observation(
    state: FlagState,
    *,
    subject: str | None = None,
    arm_at_boot: bool = False,
) -> bool:
    """Record the observed state; return whether it was a TRANSITION.

    A TRANSITION is the observed ``(enabled, source)`` PAIR changing vs
    the last OBSERVED state (the ``detail`` is NOT part of the test) —
    or the FIRST observation in the process is the SILENT BASELINE (it
    records ``_last_observed`` but does NOT notify; the boot pass
    notifies explicitly). The caller notifies the state callbacks IFF
    this returns ``True``: a read that observes the SAME switch is not a
    state change, and a state change that nobody observes is not a
    change at all.

    The WARN transition line stays keyed on the ENABLED BIT alone (an
    arm/disarm is an operator act); an UNREADABLE observation emits NO
    ARMED/DISARMED line — its line is the latched, content-free
    ``switch_unreadable`` row (:func:`_log_unreadable`).
    """
    global _last_observed, _pending_subject
    previous = _last_observed
    # EVERY observation is recorded — INCLUDING an UNREADABLE one: the
    # unreadable state is a real observation of the switch, so the NEXT
    # consult compares against it (a readable consult after an unreadable
    # one is a SOURCE change ⇒ a transition).
    _last_observed = state
    # A TRANSITION is the observed ``(enabled, source)`` PAIR changing —
    # the ``detail`` is NEVER part of the test (an exception-type flap is
    # not a transition). The FIRST observation in the process is the
    # SILENT BASELINE: it records ``_last_observed`` but does NOT notify
    # (previous is None ⇒ was_transition is False). The boot pass notifies
    # explicitly (``reverify_at_boot`` keeps its explicit notify on BOTH
    # branches), so a real daemon boot still notifies before any consult.
    was_transition = previous is not None and (
        previous.enabled != state.enabled or previous.source != state.source
    )
    if state.source == SOURCE_UNREADABLE:
        # An UNREADABLE observation is NOT an arm/disarm — the switch is
        # UNKNOWN, not disarmed: no ARMED/DISARMED line is emitted (the
        # episode's line is the latched, content-free ``switch_unreadable``
        # row). The pending subject (the last override write) is KEPT for
        # the next READABLE observation — the one that can carry the line.
        return was_transition
    who = subject or _pending_subject or "override-write"
    _pending_subject = None
    if previous is None:
        if arm_at_boot and state.enabled:
            logger.warning("[Empress_Lovely_Care] ARMED source=%s subject=%s", state.source, who)
        return was_transition
    if previous.enabled == state.enabled:
        # A no-op re-read is NOT an arm/disarm.
        return was_transition
    logger.warning(
        "[Empress_Lovely_Care] %s source=%s subject=%s",
        "ARMED" if state.enabled else "DISARMED",
        state.source,
        who,
    )
    return was_transition


def _notify_state_callbacks(state: FlagState) -> None:
    """Notify every registered state callback — a raising one never breaks."""
    for callback in list(_state_callbacks):
        try:
            callback(state)
        except Exception as exc:  # noqa: BLE001 — a subscriber never breaks the read
            logger.warning(
                "[Empress_Lovely_Care] state callback failed (%s)",
                type(exc).__name__,
            )


# ── the public surface ───────────────────────────────────────────────────


async def is_empress_lovely_care_enabled() -> FlagState:
    """Whether Empress_Lovely_Care is armed — PER CONSULT (L5 cache).

    A warm cache is served as-is; a cold (or invalidated) cache is
    populated by ONE off-loop resolve. Never raises: an unreadable state
    resolves OFF (``source="unreadable"``).

    The state callbacks fire ONLY on an OBSERVED TRANSITION — the
    ``(enabled, source)`` pair changed vs the last observed state (the
    FIRST observation in the process is the SILENT BASELINE: no notify;
    the boot pass notifies explicitly). A run of unreadable consults
    therefore notifies ONCE at most, never once per consult: the notify
    is what drives the schedule reconcile, and a notify per consult would
    make the reconcile feed itself.
    """
    global _cache, _unreadable_latched
    if not _cache_disabled:
        cached = _cache
        if cached is not None:
            return cached
    state = await _resolve_state()
    if state.source == SOURCE_UNREADABLE:
        # The unreadable state is NOT cached: the next consult retries
        # the resolve (a transient DB fault must not pin the flag OFF
        # for the life of the process). The LOG latch still suppresses
        # the repeated row.
        _log_unreadable(state.detail)
        # The unreadable state IS an observation (recorded on every
        # path) and it DRIVES the transition test — but it notifies the
        # callbacks ONLY on a transition, so a run of failing consults
        # notifies ONCE (never a self-sustaining reconcile chain).
        if _record_observation(state):
            _notify_state_callbacks(state)
        return state
    _unreadable_latched = False
    _cache = state
    if _record_observation(state):
        _notify_state_callbacks(state)
    return state


def cached_flag_state() -> FlagState:
    """The CACHED flag state — SYNC, cache-only, never populating.

    A cold cache reads ``unreadable`` / ``"cold"`` — it never resolves
    and never raises.
    """
    cached = _cache
    if cached is None:
        return FlagState(False, SOURCE_UNREADABLE, "cold")
    return cached


def invalidate_cache() -> None:
    """Invalidate the resolved-state cache — the write-path hook (L5)."""
    global _cache
    _cache = None


def register_state_callback(callback: Callable[[FlagState], None]) -> None:
    """Register a state callback — it receives the new state on every
    population / boot resolve. A raising callback never breaks the read."""
    if callback is None:
        return
    _state_callbacks.append(callback)


def _read_row_subject() -> str | None:
    """The ``updated_by`` of the DB override row — BEST EFFORT.

    Read on the writer's thread (the settings write-path callback runs
    there, synchronously, after the commit) — a sync read on that thread
    is acceptable. ``None`` when the row is absent or unreadable (the
    caller falls back to the ``"override-write"`` literal).
    """
    service = _service
    engine = getattr(service, "_engine", None) if service is not None else None
    if engine is None:
        return None
    try:
        from sqlmodel import Session

        from daemon.models.app_settings import AppSetting

        with Session(engine) as session:
            row = session.get(AppSetting, MANAGED_KEY)
        if row is None:
            return None
        return row.updated_by or None
    except Exception:  # noqa: BLE001 — best effort, never fatal
        return None


def _on_override_changed(key: str) -> None:
    """The settings write-path hook — invalidate the L5 cache.

    Fires synchronously inside ``set_override`` / ``clear_override``
    AFTER the commit (on the writer's thread). It cannot await, so it
    only invalidates + records the subject; the WARN transition line is
    emitted when the NEXT consult OBSERVES the flip.
    """
    global _pending_subject
    if key != MANAGED_KEY:
        return
    invalidate_cache()
    _pending_subject = _read_row_subject() or "override-write"
    logger.info(
        "[Empress_Lovely_Care] override changed for %s — the cache is invalidated "
        "(the next consult re-resolves)",
        MANAGED_KEY,
    )


def bind_settings_service(service: Any) -> None:
    """Bind the runtime settings service (and register the invalidation hook).

    Idempotent: re-binding the SAME instance is a no-op (the callback is
    registered once per instance — re-registering would append a second
    identical callback); binding a NEW instance re-registers on it and
    invalidates the cache.

    Defensive (the ``background_admission`` posture): a service that
    exposes NO ``register_override_changed_callback`` — or one whose
    registration RAISES — leaves the module without an invalidation
    seam, so the CACHE IS DISABLED (every consult re-resolves) rather
    than serving a stale bound until a restart.
    """
    global _service, _bound_service_id, _cache_disabled
    if service is None:
        _service = None
        _bound_service_id = None
        invalidate_cache()
        return
    if _service is service:
        return
    _service = service
    _bound_service_id = id(service)
    _cache_disabled = False
    register = getattr(service, "register_override_changed_callback", None)
    if not callable(register):
        _cache_disabled = True
        logger.warning(
            "[Empress_Lovely_Care] the settings service exposes no "
            "register_override_changed_callback — the CACHE IS DISABLED: "
            "the flag is re-resolved on EVERY consult (no stale bound, no "
            "restart needed)"
        )
        return
    try:
        register(_on_override_changed)
    except Exception as exc:  # noqa: BLE001 — defensive wiring
        _cache_disabled = True
        logger.warning(
            "[Empress_Lovely_Care] override-changed callback registration failed "
            "(%s) — the CACHE IS DISABLED: the flag is re-resolved on EVERY "
            "consult (no stale bound, no restart needed)",
            type(exc).__name__,
        )


async def reverify_at_boot() -> FlagState:
    """Re-verify the flag at boot — BYPASSES the cache.

    The boot source is the resolution record the boot-apply already
    published (``settings_service.get_last_applied_resolution()``): at
    the boot call site there is NO manager/engine yet, so this module
    must NOT reach for the runtime service (and must NOT ask the router
    for its service — that is 503 at that point in the lifespan).

    Never raises: a failure resolves ``unreadable`` (⇒ OFF) and the
    boot continues.
    """
    invalidate_cache()
    global _cache, _unreadable_latched
    try:
        from daemon.services import settings_service as _settings

        record = _settings.get_last_applied_resolution() or {}
        entry = record.get(MANAGED_KEY)
        if isinstance(entry, dict) and entry:
            enabled = bool(entry.get("value"))
            raw_source = str(entry.get("source") or SOURCE_DEFAULT)
            detail = "boot-apply"
        else:
            # No boot record for this key — fall back to the env/default
            # tiers (NO DB tier: the boot record IS the DB tier's result).
            resolution = _settings.resolve(
                MANAGED_KEY,
                _settings.get_settings_resolution_snapshot(),
                db_overrides=None,
            )
            enabled = bool(resolution.get("value"))
            raw_source = str(resolution.get("source") or SOURCE_DEFAULT)
            detail = "boot-fallback"
        if raw_source == SOURCE_DB:
            source = SOURCE_DB
        elif raw_source == SOURCE_ENV:
            source = SOURCE_ENV
        elif raw_source == SOURCE_DEFAULT:
            source = SOURCE_DEFAULT
        else:
            source = SOURCE_DEFAULT
    except Exception as exc:  # noqa: BLE001 — the boot continues
        state = FlagState(False, SOURCE_UNREADABLE, type(exc).__name__)
        _log_unreadable(state.detail)
        # The unreadable boot state IS an observation: recording it here
        # keeps the FIRST CONSULT after an unreadable boot from firing a
        # SECOND notify (the boot already notified explicitly).
        _record_observation(state)
        _notify_state_callbacks(state)
        return state
    state = FlagState(enabled, source, detail)
    _cache = state
    _unreadable_latched = False
    logger.info(
        "[Empress_Lovely_Care] boot resolve source=%s enabled=%s",
        source,
        enabled,
    )
    # The boot record carries NO ``updated_by`` — the subject is "boot".
    _record_observation(state, subject="boot", arm_at_boot=True)
    _notify_state_callbacks(state)
    return state


def reset_for_tests() -> None:
    """Reset EVERY piece of module state — the test seam.

    Module-level caches leak across tests in one session: this clears
    the cache, the bound service, the unreadable latch, the last
    observed state, the pending subject and the state callbacks.
    """
    global _cache, _service, _bound_service_id, _cache_disabled
    global _unreadable_latched, _last_observed, _pending_subject
    _cache = None
    _service = None
    _bound_service_id = None
    _cache_disabled = False
    _unreadable_latched = False
    _last_observed = None
    _pending_subject = None
    _state_callbacks.clear()


__all__ = [
    "ENV_ALLOWLIST",
    "ENV_VAR",
    "FlagState",
    "MANAGED_KEY",
    "POLICY_BLOCKS",
    "PROMOTE_MAX_PER_24H",
    "PROMOTE_MAX_PER_6H",
    "PROMOTE_WINDOW_LONG_H",
    "PROMOTE_WINDOW_SHORT_H",
    "RESTART_MAX_PER_24H",
    "RESTART_MAX_PER_6H",
    "bind_settings_service",
    "cached_flag_state",
    "invalidate_cache",
    "is_empress_lovely_care_enabled",
    "register_state_callback",
    "render_off_text",
    "render_on_text",
    "render_unreadable_text",
    "reset_for_tests",
    "reverify_at_boot",
]
