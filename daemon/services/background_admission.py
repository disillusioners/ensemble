"""The BACKGROUND-admission THRESHOLD bound (managed setting + cache).

RULING (front door, binding): background admission becomes
THRESHOLD-based. A background candidate is admitted when the FLEET-WIDE
count of live non-background tasks — the SAME shared witness set the
atomic claim path folds into its BACKGROUND gate
(``daemon/repositories/job_queue/_idle_predicate_sql
.task_idle_witness_body``) — is AT OR BELOW a tunable bound ``B``.

THE POPULATION, STATED PRECISELY. The count is the number of live
non-background **TASKS**: a task whose lane flag is
``is_background = false`` (defer work IS non-background work — it
counts), that JOINs an ``instances`` row (an INNER join — a task whose
instance row is missing is NOT a witness), whose linked JobItem is not
TERMINAL (``done``/``dead``, not soft-deleted), and whose status is
``running``/``paused`` — OR ``pending`` with a linked JobItem that is
not still ``queued``. A task with NO linked JobItem at all COUNTS. It
is NOT "all live work": it is this TASK-side witness set only.

JOB-ONLY WITNESSES ARE DELIBERATELY NOT COUNTED (a ``queued``/``active``
non-background JOB row with no task; a settled ``done`` message mirror
with no live task). That is a consequence of "the two gates must count
the SAME population": the QUEUE-admission gate and the CLAIM gate count
the SAME task-side witness set, so a job row can never hold the claim
gate on its own. The mitigation: the claim gate RE-CHECKS the same count
when an admitted build's task is claimed.

WHY NOT THE UNION. A job row and its task row share ``work_id``, so a
naive union DOUBLE-COUNTS every running unit (10 running tasks + their
10 active jobs = 20 ⇒ B=8 would hold everything). A ``DISTINCT
work_id`` union would fix the double-count but adds two EXPANDING
IN-list binds (``terminal_statuses``, ``excluded_queue_types``) to the
claim statement — the PG parameter-type trap this house already paid
for once (the ``AmbiguousParameter`` incident, 2026-09-04) — and that
is UNPROVABLE on PostgreSQL in this environment. The union is NOT
implemented; if it is later ruled in, it is a ONE-PLACE change in
``_idle_predicate_sql.task_idle_witness_count_body`` (both gates call
that one helper, so both inherit it).

The witness set stays FLEET-WIDE (explicitly NOT project-scoped): the
background lane waits for the WHOLE fleet, not for its own project.
``B`` is a RUNTIME SETTING (managed key
``limits.background_admission_bound``) and every admission decision
emits a receipt (the claim path's ``event=background_admission_decided``
log line) recording the count, the bound, the decision, the value in
force and its source.

``B = 0`` is the DEFAULT and is DELIBERATE: ``count <= 0`` is exactly
``NOT EXISTS`` over the same witness set, i.e. today's gate. The
deploy is therefore INERT until an operator sets a bound. ``B = 8`` is
the RECOMMENDED OPERATOR VALUE (measurement: queueing onset at a total
live count of 11; 8 leaves 2 of the 10 default-pool slots free) — but it
is NOT the default: at 8 the ~90 existing blocking assertions and the
pinned global-scope test would flip, so the default has to keep the
pre-threshold behaviour.

READ PATH. This module owns the READ side of the managed key only:

* :func:`configure` wires the runtime ``SettingsService`` (and an
  optional pool provider) into the module and registers the
  write-invalidation callback.
* :func:`resolve_background_bound` returns the cached
  :class:`BackgroundBound` (value + source + pool), resolving it on a
  cache miss through the settings SSOT resolver.

GATE-AGNOSTIC BY CONSTRUCTION. The bound is NOT claim-path-specific:
the module is the single owner of ONE managed key, ONE bound, ONE
cache and ONE provider callable. Every admission gate that consumes
the threshold calls :func:`resolve_background_bound` (or the
repository-side provider seam, which defaults to it) — so a second gate
(the QUEUE-admission leg) reuses this exact key, bound and cache
instead of minting its own. The provider returns the SAME
``(value, source, pool)`` shape to every caller.

THE CACHE IS THE LIVENESS MECHANISM. The registry declares
``requires_restart=False``, but that flag is DECLARATIVE ONLY — the
effective live-apply mechanism is this write-invalidated cache: the
settings WRITE path (``SettingsService.set_override`` /
``clear_override``) notifies the registered callback, which drops the
cached value, so the NEXT read observes the new bound WITHOUT a daemon
restart. Precedent: ``daemon/services/decision/kill.py`` (the
resolved-state cache invalidated by the settings write path) and
``daemon/services/metrics_gate.py`` (the cached managed values).

FAIL-SAFE. Any resolution error (unreadable DB tier, missing table,
malformed row, a service double that raises) resolves to the REGISTRY
DEFAULT with ``source="default"`` and logs a warning. The default (0)
is the STRICTEST bound — background work waits — so an unreadable
setting never silently LOOSENS the gate.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Callable

from daemon import constants
from daemon.services.settings_service import (
    MANAGED_KEYS,
    get_settings_resolution_snapshot,
    resolve,
)

logger = logging.getLogger(__name__)

#: The managed key that carries the admission bound.
BACKGROUND_BOUND_KEY = "limits.background_admission_bound"

#: The default pool size used when no pool provider is configured:
#: ``constants.WORKER_POOL_SIZE`` (5) + ``constants.CHAT_WORKER_POOL_SIZE``
#: (2) = 7 default claim slots. NOTE the LIVE host overrides
#: ``worker_pool_size`` to 10 via a DB ``app_settings`` row, so the live
#: fleet has 12 claim slots (10 + 2) — the receipt's ``pool`` field
#: reports the LIVE figure (the pool provider reads the boot-applied
#: config). ``limits.llm_concurrency`` (10 by default) is NOT a pool —
#: it is a daemon-wide LLM semaphore and must never be confused with
#: the claim-slot count.
def _default_pool_size() -> int:
    return constants.WORKER_POOL_SIZE + constants.CHAT_WORKER_POOL_SIZE


@dataclass(frozen=True)
class BackgroundBound:
    """The resolved admission bound in force for one decision.

    Attributes:
        value: the bound ``B`` (an int >= 0).
        source: which tier won the ladder — one of ``db`` / ``env`` /
            ``yaml`` / ``default`` (the settings resolver's own
            vocabulary).
        pool: the fleet's claim-slot count at decision time. A bound
            LARGER than the pool is still honoured (the operator's
            explicit choice wins) but the mismatch is visible in the
            receipt's ``pool`` field.
    """

    value: int
    source: str
    pool: int


# ── Module state (the cache + the wiring) ───────────────────────────────────
#
# Deliberately module-global (the precedent shape: ``decision/kill.py``
# and ``metrics_gate.py`` both own a module-level cache). The daemon is
# a single-process owner of the claim path, so a process-local cache is
# the correct scope — the SETTINGS WRITE path is what invalidates it.

_settings_service: Any | None = None
_pool_provider: Callable[[], int] | None = None
_cache: BackgroundBound | None = None
#: Identity of the service the invalidation callback was registered on
#: (so a re-``configure`` with the SAME service does not register the
#: callback twice, while a re-``configure`` with a DIFFERENT service
#: does register on the new one).
_callback_service_id: int | None = None


def _registry_default() -> int:
    """The registry default for the bound key (0 — the pre-threshold gate)."""
    spec = MANAGED_KEYS.get(BACKGROUND_BOUND_KEY)
    if spec is None:  # pragma: no cover — the key is registered
        return 0
    return int(spec.default)


def _resolve_pool() -> int:
    """The fleet's claim-slot count (the pool provider, else the default).

    Defensive: a provider that raises (or returns a nonsense value)
    degrades to the DEFAULT pool size rather than breaking the claim
    path — the pool is RECEIPT INFORMATION, not an admission input.
    """
    provider = _pool_provider
    if provider is None:
        return _default_pool_size()
    try:
        raw = provider()
    except Exception as exc:  # noqa: BLE001 — receipt info must not break claims
        logger.warning(
            "[BackgroundAdmission] pool provider failed (%s) — the "
            "receipt reports the DEFAULT pool size",
            type(exc).__name__,
        )
        return _default_pool_size()
    try:
        return int(raw)
    except (TypeError, ValueError):
        logger.warning(
            "[BackgroundAdmission] pool provider returned a non-integer "
            "(%r) — the receipt reports the DEFAULT pool size",
            raw,
        )
        return _default_pool_size()


def _on_override_changed(key: str) -> None:
    """The settings WRITE-path hook — drop the cache for THIS key only.

    A write to any other managed key must not disturb the admission
    bound's cache (the narrow-invalidation precedent of the
    decision-kill callback, which narrows to the ``decision_``
    namespace).
    """
    if key == BACKGROUND_BOUND_KEY:
        invalidate()


def configure(
    *,
    settings_service: Any | None = None,
    pool_provider: Callable[[], int] | None = None,
) -> None:
    """Wire the runtime settings service + pool provider into this module.

    Idempotent: calling it again with the same arguments is a no-op
    beyond dropping the cache. A ``None`` argument leaves the existing
    wiring untouched (it never CLEARS a configured service).

    Defensive throughout: a test double that lacks
    ``register_override_changed_callback`` (or raises in it) must never
    break the caller — the module simply resolves the registry default
    until a real service is wired.
    """
    global _settings_service, _pool_provider, _callback_service_id

    if settings_service is not None:
        _settings_service = settings_service
    if pool_provider is not None:
        _pool_provider = pool_provider

    # The write-invalidation callback — registered ONCE per service
    # object. Re-registering on the same service would append a second
    # identical callback to the service's callback list.
    service = _settings_service
    if service is not None and id(service) != _callback_service_id:
        register = getattr(service, "register_override_changed_callback", None)
        if callable(register):
            try:
                register(_on_override_changed)
            except Exception as exc:  # noqa: BLE001 — defensive wiring
                logger.warning(
                    "[BackgroundAdmission] override-changed callback "
                    "registration failed (%s) — the bound is re-resolved "
                    "per read (no cache invalidation)",
                    type(exc).__name__,
                )
            else:
                _callback_service_id = id(service)

    invalidate()


def invalidate() -> None:
    """Drop the cached bound — the NEXT read re-resolves it."""
    global _cache
    _cache = None


def reset_for_tests() -> None:
    """Clear EVERY piece of module state (cache + wiring).

    Test-only helper: restores the module to its import-time state so a
    test that configured a service or a pool provider cannot leak into
    the next test.
    """
    global _settings_service, _pool_provider, _cache, _callback_service_id
    _settings_service = None
    _pool_provider = None
    _cache = None
    _callback_service_id = None


def _resolve_uncached() -> BackgroundBound:
    """Resolve the bound WITHOUT the cache (one ladder walk)."""
    default_value = _registry_default()
    pool = _resolve_pool()

    service = _settings_service
    if service is None:
        # Unconfigured ⇒ registry default + source "default" + the
        # default pool. The module is inert until the daemon wires the
        # runtime settings service (manager.set_settings_service).
        return BackgroundBound(value=default_value, source="default", pool=pool)

    try:
        overrides = service.get_overrides()
        snapshot = get_settings_resolution_snapshot()
        resolution = resolve(BACKGROUND_BOUND_KEY, snapshot, overrides)
        value = int(resolution["value"])
        source = str(resolution["source"])
    except Exception as exc:  # noqa: BLE001 — fail-SAFE
        logger.warning(
            "[BackgroundAdmission] bound resolution failed (%s) — the "
            "STRICT registry default (%s) is in force (background work "
            "waits)",
            type(exc).__name__,
            default_value,
        )
        return BackgroundBound(value=default_value, source="default", pool=pool)

    return BackgroundBound(value=value, source=source, pool=pool)


def default_background_bound() -> BackgroundBound:
    """The STRICT registry default bound — the fail-safe posture.

    The default is ``0``: ``count <= 0`` is exactly the pre-threshold
    gate (``NOT EXISTS`` over the same witness set), so a caller that
    cannot resolve the managed key degrades to "background work waits"
    rather than to a LOOSER gate. GATE-AGNOSTIC: every admission gate
    that consumes the threshold uses THIS function for its fallback.
    """
    return BackgroundBound(
        value=_registry_default(),
        source="default",
        pool=_resolve_pool(),
    )


def resolve_background_bound() -> BackgroundBound:
    """Return the admission bound in force (cached; write-invalidated).

    The cache is the liveness mechanism for the managed key — see the
    module docstring. On a cache miss the value is resolved through the
    settings SSOT resolver (``resolve`` over the DB > env > yaml >
    default ladder) and cached until a settings WRITE to this key
    invalidates it.

    Never raises: a resolution failure degrades to the strict registry
    default (fail-SAFE).
    """
    global _cache
    if _cache is not None:
        return _cache
    bound = _resolve_uncached()
    _cache = bound
    return bound


__all__ = [
    "BACKGROUND_BOUND_KEY",
    "BackgroundBound",
    "configure",
    "default_background_bound",
    "invalidate",
    "reset_for_tests",
    "resolve_background_bound",
]
