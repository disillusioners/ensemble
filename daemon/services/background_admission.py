"""The BACKGROUND-admission THRESHOLD bound (managed setting + cache).

RULING (front door, binding): background admission becomes
THRESHOLD-based. A background candidate is admitted when the FLEET-WIDE
count of RECENT non-background WORK ITEMS — the SAME shared witness set the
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

WITNESSES ARE NOT SLOTS. The count is a count of TASK WITNESSES, not
of occupied claim slots: a ``pending`` task with no linked JobItem
counts as a witness yet occupies NO slot. The receipt's ``pool`` field
is a CLAIM-SLOT count (default 7 = 5 worker-pool + 2 chat-worker-pool
slots; the live host overrides the worker pool to 10, so the live
fleet has 12 slots) and is NOT ``limits.llm_concurrency`` (10 by
default — a daemon-wide LLM semaphore, not a pool). The bound is
calibrated in WITNESSES; the pool is calibrated in SLOTS; the two
numbers must never be conflated in one string.

THE POPULATION IS THE RECENCY-WINDOWED JOB+TASK UNION (R4, CORRECTED
2026-12-08). An earlier revision of this docstring stated that JOB-ONLY
witnesses (a ``queued``/``active`` non-background JOB row with no task)
are DELIBERATELY NOT counted and that "the union is NOT implemented".
Both statements are FALSE as shipped — the review confirmed it. R4
OVERTURNED the task-only population: the live count is the recency-
windowed JOB-side witnesses UNION the TASK-side witnesses, DE-DUPLICATED
by work item (a running unit is both a job row and a task row sharing
``work_id``, so it counts ONCE). The union's two EXPANDING binds are
declared on the claim statement with care for the PG ``AmbiguousParameter``
class (the 2026-09-04 trap); see the PG-leg note at the end of this
docstring.

THE POPULATION IS IMPLEMENTED TWICE — semantic agreement, NOT shared
construction:

  * the CLAIM gate folds the SQL UNION count
    (``_idle_predicate_sql.background_witness_union_count_sql``) into
    its statement's WHERE clause;
  * the two QUEUE gates read a PYTHON enumeration set-UNION
    (``JobRepository.count_recent_non_background_work_items``) that
    renders NO SQL count.

They agree BELOW the enumeration cap (``IDLE_WITNESS_LIMIT``) and
diverge ABOVE it in the FAIL-CLOSED direction (the Python side returns
``None`` ⇒ HOLD), so the gates cannot disagree about the BOUNDARY — but
this is NOT one shared construction. A future change to the population
must keep BOTH in step; the agreement test proves the agreement, not a
shared definition.

``_idle_predicate_sql.task_idle_witness_count_body``,
``background_witness_count_statement`` and
``background_witness_count_binds`` are GONE — deleted in
bg-claim-gate-parity commit 10 (2026-12-09), once the test oracle no
longer needed them; they had ZERO production call sites (the TASK-ONLY
cut they served was superseded by R4). The live definition is
``_idle_predicate_sql.background_witness_union_count_sql``.

The witness set stays FLEET-WIDE (explicitly NOT project-scoped): the
background lane waits for the WHOLE fleet, not for its own project.
``B`` is a RUNTIME SETTING (managed key
``limits.background_admission_bound``) and every admission decision
emits a receipt (the ``event=background_admission_decided`` log line)
recording the count, the bound, the decision, the value in force, its
source and the gate that decided.

``B = 0`` is the DEFAULT and is DELIBERATE: ``count <= 0`` is exactly
``NOT EXISTS`` over the same witness set, i.e. today's gate. The
deploy is therefore INERT until an operator sets a bound. ``B = 8`` is
the RECOMMENDED OPERATOR VALUE (measurement: queueing onset at a total
live count of 11; 8 leaves 2 of the default-pool slots free) — but it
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

THE QUEUE-ADMISSION LEG (bg-claim-gate-parity, commit 6). The bound
is consumed by THREE gates, and the module is the ONE place that
decides how a count is read, how a decision is derived and how a
receipt is written:

* the CLAIM gate (``TaskRepository.claim_pending_task``) folds the
  count into the claim's own WHERE clause — an ATOMIC statement, so
  there is no TOCTOU window there;
* Gate A (``JobProcessor._background_admission_verdict``) and Gate B
  (``JobQueueService._select_next_eligible_job``) read the count
  STANDALONE, because the job side admits through a MULTI-STEP Python
  flow (pause → slot/lock → FIFO → instance spawn) that cannot be
  folded into one statement.

The two queue gates previously consulted DIFFERENT probes — Gate A the
recency-bounded enumeration, Gate B the unbounded job-side + task-side
booleans — so they could disagree. They now call the SAME helpers
here (:func:`read_witness_count`, :func:`witness_repositories`,
:func:`evaluate_background_admission`,
:func:`emit_admission_receipt`) over the SAME population, so the
two-gate drift is a construction property rather than a discipline
requirement.

THE RECEIPT. One flat house-idiom log line per decision, with the
fields IN ONE ORDER at all three gates::

    event=background_admission_decided count=%s bound=%s pool=%s decision=%s source=%s gate=%s

The queue gates append the IDENTITY of what was decided::

    ... source=%s gate=%s job_id=%s project_id=%s

The trailing ``gate=`` names the deciding gate (``claim`` /
``queue_a`` / ``queue_b``) so the three-gate agreement is observable
in production logs. The log line IS the receipt — there is deliberately
NO Prometheus metric.

THE RECEIPT'S RULES (M1). The ``decision`` field is DERIVED FROM THE
BRANCH the gate actually took (an admitted background job ⇒ ``admit``;
a gate-held one ⇒ ``hold``), never re-derived from the count at the
receipt site. The receipt is emitted AFTER the branch, so it can never
describe a state the gate did not take. Only the BACKGROUND lane emits
one — an ordinary job never produces a background receipt: the CLAIM
gate additionally requires that an ELIGIBLE PENDING BACKGROUND candidate
EXISTED (a report-only identity probe — commit 9, 2026-12-09, B6: it
returns the candidate's ``work_id`` + project, not a boolean, so the
receipt can NAME what it decided) AND that the claim took nothing, so
an ordinary-only fleet emits NOTHING (commit 7, 2026-12-08 — without the
guard, every unsuccessful ordinary claim at ``B = 0`` emitted a false
HOLD WARNING, drowning the lane's only persisted evidence of a real
hold). The HOLD branch is logged at WARNING: a background hold is a
real, currently invisible starvation signal (it is what explains
``active_jobs: 0`` against a non-empty pending queue). The ``count``
field cites the value the gate COMPARED — at the queue gates the count
is read ONCE at evaluation time and that same value is compared and
cited; at the CLAIM gate the count is a SAME-TRANSACTION RE-READ (the
claim's RETURNING yields task columns only, so the count is a second
statement on the same connection) — a DISCLOSED, LEADER-ACCEPTED
approximation, NOT tracked as a follow-up.

THE CLAIM GATE'S HOLD IS BRANCH-DERIVED (B7, commit 9, 2026-12-09). The
claim gate's HOLD does NOT re-compare ``count > bound``: at the reviewed
HEAD it did, which made the decision PARTLY count-derived and the
comment claiming "never re-derived from the count here" FALSE (a
comment claiming a property the code does not have is the same class of
defect as a false docstring). The conjunct is GONE: the HOLD means "a
background candidate was waiting and the claim did not admit it", and
the cited count is the re-read — it may sit at or BELOW the bound. The
threshold was a POSSIBLE blocker, never a proven per-gate one.

THE RECEIPT CARRIES IDENTITY (B6, commit 9, 2026-12-09). All three
gates append ``job_id=`` and ``project_id=`` — the queue gates name the
queue job; the CLAIM gate names the CLAIMED task (ADMIT) or the
BLOCKED background candidate (HOLD). A receipt that cannot name what it
decided is an assertion, not evidence.

``B = 0`` AND THE POPULATION (corrected for R4). The pre-threshold gate
was a boolean over the DEFINITION OF THE DAY; ``B = 0`` makes the
comparison ``count <= 0``, i.e. "NOT EXISTS over the R4 union witness
set". That is NOT byte-identical to the old boolean gate, and the
direction is stated rather than glossed:

  * RECENCY — the R4 count IS recency-windowed (Gate A's 2026-11-24
    cure). Older task witnesses AGE OUT, so at ``B = 0`` they no longer
    hold the gate. (The earlier text here said "dropping the recency
    filter WIDENS the population" — that described the SUPERSEDED
    unbounded count and is now backwards.)
  * JOB-ONLY WITNESSES — the R4 union COUNTS them; the old task-only
    boolean did not, so a queued/active non-background JobItem with no
    task now holds the gate where before it did not. THIS IS THE
    STRICTER DIRECTION, and it applies to the CLAIM gate in particular
    (B3, commit 9: at ``B = 0`` the claim gate changed BOTH ways —
    LOOSER on the recency axis, STRICTER on the job-only axis; the
    stricter direction was UNDISCLOSED until this correction, and it is
    now pinned by a test).
  * So ``B = 0`` is NOT "identical to today" at any gate. The
    aggregate direction is not claimed; the deploy stays INERT because
    ``0`` is the registry default and the operator opts in.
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
#: reports the BOOT-APPLIED figure (the pool provider reads the
#: boot-applied config): the pool is FROZEN AT BOOT, not a live
#: measurement (commit 10, 2026-12-09 — item 8).
#: ``limits.llm_concurrency`` (10 by default) is NOT a pool —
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
        pool: the fleet's claim-slot count. BOOT-FROZEN (commit 10,
            item 8): it comes from the pool provider, which the manager
            wires to the BOOT-APPLIED config, so it reflects the pool
            as it was at boot — not a live measurement. A bound LARGER
            than the pool is still honoured (the operator's explicit
            choice wins) but the mismatch is visible in the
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
#: F-CACHE-3 — True when the invalidation callback could NOT be
#: registered on the wired service. The cache is then DISABLED: every
#: read re-resolves through the ladder, so a DB override is observed
#: on the NEXT read even though no write-path callback exists. Serving
#: the cached value here would pin a STALE bound until a daemon restart
#: — the exact defect this flag closes.
_cache_disabled: bool = False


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

    F-CACHE-3 (2026-12-08). A service whose
    ``register_override_changed_callback`` is MISSING or RAISES must
    never leave the module serving a STALE cached bound: with no
    invalidation callback a cached value would pin until a daemon
    restart. In that case the cache is DISABLED (every read
    re-resolves through the ladder) and the degraded mode is named in
    the warning. The module still never breaks the caller — a broken
    service simply degrades to uncached resolution (or, for a service
    that also raises on ``get_overrides``, the strict registry default),
    never to a stale bound.
    """
    global _settings_service, _pool_provider, _callback_service_id
    global _cache_disabled

    if settings_service is not None:
        _settings_service = settings_service
    if pool_provider is not None:
        _pool_provider = pool_provider

    # A re-configure with a service whose callback is already
    # registered restores the cache: the invalidation seam is present,
    # so the stale-bound hazard does not exist.
    _cache_disabled = False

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
                # F-CACHE-3: no invalidation seam ⇒ the cache MUST be
                # disabled. Serving it would pin a stale bound until a
                # restart — the module would claim "re-resolved per
                # read" while doing the opposite.
                _cache_disabled = True
                logger.warning(
                    "[BackgroundAdmission] override-changed callback "
                    "registration failed (%s) — the CACHE IS DISABLED: "
                    "the bound is re-resolved on EVERY read (no stale "
                    "bound, no restart needed)",
                    type(exc).__name__,
                )
            else:
                _callback_service_id = id(service)
        else:
            # F-CACHE-3: a service that exposes NO registration seam has
            # no way to invalidate a cached bound ⇒ disable the cache.
            _cache_disabled = True
            logger.warning(
                "[BackgroundAdmission] service exposes no "
                "register_override_changed_callback — the CACHE IS "
                "DISABLED: the bound is re-resolved on EVERY read (no "
                "stale bound, no restart needed)"
            )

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
    global _cache_disabled
    _settings_service = None
    _pool_provider = None
    _cache = None
    _callback_service_id = None
    _cache_disabled = False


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

    F-CACHE-3: when the invalidation callback could not be registered
    (:func:`configure`), the cache is DISABLED — every call resolves
    uncached, so a DB override is observed on the next read even though
    no write-path notification exists. Caching in that mode would serve
    a stale bound until a restart.
    """
    global _cache
    if _cache_disabled:
        return _resolve_uncached()
    if _cache is not None:
        return _cache
    bound = _resolve_uncached()
    _cache = bound
    return bound


# ── The QUEUE-admission leg's shared machinery (commit 6) ──────────────────
#
# The CLAIM gate folds the threshold into ONE atomic statement, so it
# needs none of the helpers below. The QUEUE-admission gates (Gate A in
# ``JobProcessor._background_admission_verdict`` / Gate B in
# ``JobQueueService._select_next_eligible_job``) admit a job through a
# MULTI-STEP Python flow — pause, slot / lock, FIFO, instance spawn —
# so it cannot fold the count into a single WHERE clause. It therefore
# needs a STANDALONE count read plus a decision plus a receipt.
#
# The helpers below are the ONE place that logic lives, so the two
# queue gates cannot drift from each other (the pre-existing two-gate
# drift — Gate A recency-bounded, Gate B unbounded — is exactly the
# class this lane removes).


def read_witness_count(repo: Any) -> int | None:
    """Read the fleet-wide threshold population from a repository.

    The repository must expose ``count_non_background_witnesses()``
    (``JobRepository`` and ``TaskRepository`` both do — the SAME shared
    implementation, so the count is interchangeable between them).

    Returns ``None`` when the count CANNOT BE DETERMINED (the
    enumeration overflowed its cap, an anchor was unreadable, or the
    read failed). ``None`` is NOT a count — it means "unknown", and the
    caller MUST map it to HOLD. A returned ``0`` would mean "the fleet
    is idle" and would silently OPEN the gate.

    RAISES only when the repository does not expose the method at all
    (a unit-test double / partial init) — the caller maps that to HOLD
    too.
    """
    method = getattr(repo, "count_non_background_witnesses", None)
    if not callable(method):
        raise AttributeError(
            "repository does not expose count_non_background_witnesses()"
        )
    raw = method()
    return None if raw is None else int(raw)


def looks_like_mock(obj: Any) -> bool:
    """The house mock fingerprint (``unittest.mock`` duck-typing).

    A ``MagicMock`` answers EVERY attribute access, so a mock repository
    would "provide" ``count_non_background_witnesses()`` and hand back a
    non-integer. The mock check keeps the gates honest about which
    repository they read from.
    """
    return hasattr(obj, "_mock_name") and hasattr(obj, "_mock_methods")


def witness_repositories(*repos: Any) -> list:
    """The repositories that can read the threshold population.

    Preference order is the CALLER's order (the task-side repository
    first, then the job-side repository). Mocks and repositories without
    the count method are dropped, and duplicates are collapsed by
    identity.

    THE POPULATION IS NOT "TASK-SIDE" (bg-claim-gate-parity, commit 9,
    2026-12-09 — the B2 docstring correction). The earlier wording here
    ("the population IS task-side") was FALSE as shipped: the live
    population is the RECENCY-WINDOWED JOB+TASK UNION, de-duplicated by
    work item (R4). The TASK-side repository is merely PREFERRED — it
    exposes the shared counting helper — while the JOB-side repository
    computes the SAME union through the SAME shared function, so the
    fallback is a WIRING fallback, not a different population.

    THE POPULATION IS DEFINED ONCE CONCEPTUALLY AND RENDERED TWICE BY
    DOCTRINE — never by choice:

    * the CLAIM gate folds the count into ONE SQL statement (its
      anti-starvation invariant: the decision is made inside the
      statement, so there is NO TOCTOU window);
    * the two QUEUE gates are PYTHON PROBE-THEN-ACT (the job side admits
      through a multi-step flow — pause → slot/lock → FIFO → instance
      spawn — that cannot be folded into one statement), so their TOCTOU
      gap is real and is bounded by the claim gate's re-check.

    The two renderings AGREE semantically, and that agreement is pinned
    by ``TestThreeGateAgreement``
    (``tests/job_queue/test_background_queue_admission_threshold.py``)
    against an INDEPENDENT oracle — the oracle is hand-computed from
    the fixture, not re-rendered from the implementation's own body.

    THE POINT: BOTH QUEUE GATES call this with the SAME order, so they
    resolve the SAME source. If one gate accepted a mock and the other
    did not, the two gates would read DIFFERENT populations — the
    exact two-gate disagreement this lane removes.
    """
    selected: list = []
    for repo in repos:
        if repo is None or looks_like_mock(repo):
            continue
        if not hasattr(repo, "count_non_background_witnesses"):
            continue
        if any(existing is repo for existing in selected):
            continue
        selected.append(repo)
    return selected


@dataclass(frozen=True)
class BackgroundVerdict:
    """The outcome of ONE BACKGROUND admission evaluation.

    Attributes:
        count: the fleet-wide count of RECENT non-background WORK ITEMS
            (the recency-windowed JOB+TASK union, de-duplicated by work
            item) — the value the gate COMPARED against the bound.
        bound: the admission bound in force for this evaluation.
        hold: True when the gate holds the candidate (the count is
            above the bound).
        decision: ``hold`` or ``admit`` — DERIVED FROM ``hold`` (the
            branch's outcome), never re-derived from the count at the
            receipt site. The receipt cites the OUTCOME, so it can
            never describe a state the gate did not actually take.
        unavailable: True when the count could not be read. The gate
            then HOLDS (fail-closed) and the count is reported as
            ``None`` — a receipt citing a fabricated number would be
            worse than no receipt.
    """

    count: int | None
    bound: BackgroundBound
    hold: bool
    decision: str
    unavailable: bool = False


def evaluate_background_admission(
    *,
    count: int,
    bound: BackgroundBound,
) -> BackgroundVerdict:
    """Turn ONE count + bound into the gate's verdict.

    The ONE comparison every BACKGROUND admission gate uses: the bound
    is honoured AS WRITTEN — never clamped, never interpolated into
    SQL.

    The resulting ``decision`` is the BRANCH's outcome. The receipt
    site passes it through verbatim (it does NOT recompute
    ``count <= bound`` there) — that is what makes the receipt
    describe what the gate actually DID rather than what the count
    would imply.
    """
    hold = int(count) > int(bound.value)
    return BackgroundVerdict(
        count=int(count),
        bound=bound,
        hold=hold,
        decision="hold" if hold else "admit",
    )


def emit_admission_receipt(
    logger: Any,
    *,
    count: int | None,
    bound: BackgroundBound | None = None,
    decision: str,
    gate: str,
    job_id: str | None = None,
    project_id: str | None = None,
    level: int = logging.INFO,
) -> None:
    """Emit the per-decision BACKGROUND admission receipt.

    ONE flat house-idiom log line (a single ``event=<name>`` message
    with lazy ``%``-args — never an f-string), fields IN THIS ORDER::

        event=background_admission_decided count=%s bound=%s pool=%s decision=%s source=%s gate=%s

    and, for the QUEUE gates (which carry the identity of the thing
    that was decided), two trailing identity fields::

        ... source=%s gate=%s job_id=%s project_id=%s

    THE DEFER-LANE SHAPE. The DEFER gate (``gate="defer"``) is NOT
    threshold-based — there is no count and no bound — so the emitter is
    called with ``bound=None`` and ``count=None``, which renders::

        event=background_admission_defer_decided decision=%s gate=%s job_id=%s project_id=%s

    Only the ``admit`` verdict is derivable from the row/branch (a
    deferred job the gate admitted). A defer HOLD cannot be attributed
    without a probe, so the defer gate emits NOTHING on a hold — see
    ``JobQueueService._select_next_eligible_job``.

    * ``count`` — the fleet-wide count of RECENT non-background WORK ITEMS
      (the shared witness population). THIS IS THE VALUE THE GATE
      COMPARED against the bound (at the queue gates the count is read
      once, at evaluation time, and that same value is compared and
      cited). It is a count of TASK WITNESSES — NOT of occupied claim
      slots: a pending task with no JobItem counts as a witness yet
      occupies no slot.
    * ``bound`` — the admission bound in force.
    * ``pool`` — the fleet's CLAIM-SLOT count (the default is 7 = 5
      worker-pool + 2 chat-worker-pool slots; the live host overrides
      the worker pool to 10, so the live fleet has 12 slots). It is a
      SLOT count, NOT a witness count, and NOT
      ``limits.llm_concurrency`` (10 by default — that is a
      daemon-wide LLM semaphore, not a pool). The two numbers must
      never be conflated: the bound is calibrated in WITNESSES, the
      pool is calibrated in SLOTS.
      THE POOL IS BOOT-FROZEN (commit 10, 2026-12-09 — item 8): it is
      read from the pool provider, which the manager wires to the
      BOOT-APPLIED config — so the value in the receipt is the pool as
      it was at boot, NOT a live measurement. It is CONTEXT (what the
      bound is calibrated against), never an admission input. The BOUND
      is live; the pool is not.
    * ``decision`` — ``admit`` or ``hold``, DERIVED FROM THE BRANCH
      the gate actually took (never re-derived from the count here).
    * ``source`` — the tier the bound came from (``db`` / ``env`` /
      ``yaml`` / ``default``).
    * ``gate`` — WHICH gate decided (``claim`` / ``queue_a`` /
      ``queue_b``). The trailing field makes the three-gate agreement
      observable in production logs: the same bound and the same
      boundary at every gate. (The population is IMPLEMENTED TWICE —
      the claim gate folds an SQL union count, the queue gates a Python
      enumeration set-union — so the agreement is SEMANTIC, below the
      enumeration cap; above it the Python side returns ``None`` ⇒ HOLD,
      the fail-closed direction.)
    * ``job_id`` / ``project_id`` — the IDENTITY of the thing that was
      decided (the queue job id and its project). Emitted only when
      supplied.

    The LEVEL is the caller's choice: a HOLD is a real, currently
    invisible starvation signal (the background queue is not draining
    and nothing says why), so the queue gates log the hold branch at
    WARNING and the admit branch at INFO.

    The logger is passed in (never resolved here) so the receipt keeps
    the IDENTITY of the module that decided — the CLAIM gate's receipt
    stays on ``daemon.repositories.task.repository`` and each queue
    gate's receipt stays on its own service module.
    """
    if bound is None:
        # The DEFER-lane shape (no count, no bound) — see the docstring.
        if job_id is None and project_id is None:
            logger.log(
                level,
                "event=background_admission_defer_decided decision=%s gate=%s",
                decision,
                gate,
            )
            return
        logger.log(
            level,
            "event=background_admission_defer_decided decision=%s gate=%s "
            "job_id=%s project_id=%s",
            decision,
            gate,
            job_id,
            project_id,
        )
        return
    if job_id is None and project_id is None:
        logger.log(
            level,
            "event=background_admission_decided count=%s bound=%s pool=%s "
            "decision=%s source=%s gate=%s",
            count,
            bound.value,
            bound.pool,
            decision,
            bound.source,
            gate,
        )
        return
    logger.log(
        level,
        "event=background_admission_decided count=%s bound=%s pool=%s "
        "decision=%s source=%s gate=%s job_id=%s project_id=%s",
        count,
        bound.value,
        bound.pool,
        decision,
        bound.source,
        gate,
        job_id,
        project_id,
    )


__all__ = [
    "BACKGROUND_BOUND_KEY",
    "BackgroundBound",
    "BackgroundVerdict",
    "configure",
    "default_background_bound",
    "emit_admission_receipt",
    "evaluate_background_admission",
    "invalidate",
    "looks_like_mock",
    "read_witness_count",
    "reset_for_tests",
    "resolve_background_bound",
    "witness_repositories",
]
