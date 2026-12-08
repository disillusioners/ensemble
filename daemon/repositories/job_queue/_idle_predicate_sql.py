"""Shared SQL-text bodies for the job-side idle predicates (defer + background).

Single source for the busy-set SQL consumed by
``JobRepository.has_active_non_deferred_work`` and
``JobRepository.has_active_non_background_work``. Those two predicates
together serve five gate/maintenance sites — Gate A
(``JobProcessor._defer_idle_check`` / ``_background_idle_check``), Gate B
(the defer + background branches of
``JobQueueService._select_next_eligible_job``), and the
``MaintenanceService._is_idle`` probe — so centralizing the bodies makes
five-site agreement a construction property instead of a discipline
requirement. ``tests/job_queue/test_defer_gate_post_settle_window.py::
test_sql_body_shared_constant`` guards the wiring (drift paranoia).

A sixth, READ-ONLY consumer joined (defer-blocked transparency surface,
2026-09-04, docs §8.5): the witness-selecting body
(:func:`defer_busy_witness_statement`) is DERIVED from the defer gate
body constants by unwrapping ``EXISTS`` — the enumeration cannot drift
from the gate it mirrors because there is only one copy of the
predicate text in this module.

A seventh consumer joined (task-side idle-gate parity, 2026-12-08): the
TASK-side idle-witness predicate (:func:`task_idle_witness_body`) — the
"does this task block an idle gate?" definition consumed by the atomic
claim path (``TaskRepository.claim_pending_task`` — the folded DEFER and
BACKGROUND gates) AND by the two standalone task-side admission probes
(:meth:`TaskRepository.has_active_non_deferred_work` /
:meth:`TaskRepository.has_active_non_background_work`) AND by the two
recency-bounded TASK witness bodies below. The claim path used to carry
an INLINE COPY of that predicate which was STRICTER than the probes, so
the code comment asserting the two "cannot disagree" was false as
written. They are now ONE definition, rendered from this module.

An eighth consumer joined (background-admission threshold,
bg-claim-gate-parity, 2026-12-08): the THRESHOLD-COUNT wrapper
(:func:`task_idle_witness_count_body`) — ``SELECT COUNT(*)<body>`` over
the SAME task-side witness definition. The BACKGROUND admission gate
compares that count against a managed bound instead of testing a
boolean, and the per-decision receipt re-reads the SAME population.
Neither count carries a recency window or a row cap (the threshold
count is the PLAIN shared population).

**THE ONE HELPER, THREE CONSUMERS (M2 — TRUE as of the
queue-admission leg).** :func:`task_idle_witness_count_body` is the
ONLY definition of the threshold population, and it is consumed by ALL
THREE BACKGROUND admission gates:

  * the CLAIM gate renders it DIRECTLY into the claim statement's
    WHERE clause (``daemon/repositories/task/repository.py`` —
    ``claim_pending_task``);
  * the QUEUE-admission gates render it through
    :func:`background_witness_count_statement`, which is the SAME
    helper with the SAME alias set (``t3`` / ``i3``) — so the
    standalone count's SQL text is byte-identical to the claim path's.

Until the queue-admission leg landed there was exactly ONE production
consumer (the claim path) while this module's docstring already spoke
of "both gates" — a false contract. The queue-admission leg is the
commit that makes it true, and this docstring is updated in the SAME
commit so the invariant and the code land together. THE INVARIANT IS
NOT WEAKENED: no gate may carry its own count, and no gate may mint a
second bound, a second population or a second witness definition.

**I3 clarifying line (defer-gate post-settle window fix, 2026-09-03):**
a settled mirror of a non-terminal instance counts as live for the
defer/background gate, terminal for everything else.

The busy-set's truthmaker is ``Instance.status`` — a deliberate
mission-model coupling: instance liveness IS mission liveness (the
Mission projection's read-model semantics), so the gate blocks exactly
while a mission is live, even though Fix B (``e53d0519``) settles the
message mirror to ``admission_state='done'`` at T0 while the parent
instance is still non-terminal. The pre-Fix-B legacy clause (active rows
whose instance is absent or non-terminal) is retained unchanged for
pre-Fix-B rows and queue-stage rows.

**PG parameter-type hardening (hotfix 2026-09-04):** the previous
incarnations of the defer busy body collapsed the two scopes
(project-scoped / system-wide) into one body that bound ``:project_id``
under a ``:project_id IS NULL OR j.project_id = :project_id`` scope
switch. The bare ``:project_id IS NULL`` predicate passed to PostgreSQL
without a type context, producing ``psycopg.errors.AmbiguousParameter:
could not determine data type of parameter $1`` on the project-scoped
PG path; SQLite tolerates the typed-vs-untyped NULL and the PG-parity
leg had been SKIPPED (unprovisioned PG test DB) so the breakage
shipped. The fix UN-COLLAPSES the body into two SQL bodies — a
project-scoped form with a plain ``j.project_id = :project_id``
equality (a STRING-bound parameter, no NULL trick) and a system-wide
form with NO project parameter at all — and the helper layer selects
between them on ``project_id``. With no NULL-typed parameter binding on
either dialect, the ambiguity class is impossible by construction.

**WS1 — requester-instance carve-out (defer self-witness gate carve-out,
2026-09-06):** a deferred message sent to a COMPLETED instance REVIVES
it (F7 revive). The revived instance's non-terminal status + its OWN
settled message mirrors would hold the defer busy-gate against ITSELF
(the ``instance_id IS NOT NULL`` mirror clause matches the candidate's
own mirrors) — the held defer task becomes the instance's only work,
no turn ever runs, no exit; every reaper is shielded. The carve-out
adds ``AND j.instance_id != :requester_instance_id`` to the MIRROR
clause ONLY (legacy clause stays UNTOUCHED — a live foreground turn
yields an ACTIVE job which still witnesses correctly). The
``:requester_instance_id`` bind is a STRING (never NULL); the bind is
only added when the caller passes a requester instance (system-scope
and legacy callers see the no-carve-out body, semantics identical to
the pre-WS1 shape). Two-body split preserved: four defer bodies total
(no-carve-out project + system; carve-out project + system) sharing the
disjunction structure and the ``_unwrap_exists_body`` derivation. The
defer-blocked witness surface is system-wide and continues to use the
no-carve-out variant — the carve-out is per-candidate.

Both bodies are plain ``text()``-compatible strings, fully
parameter-bound: the status / queue-type sets ride ``expanding``
bindparams declared by the statement helpers below (never f-string
value interpolation — no injection surface, and one bind plan for both
SQLite and PostgreSQL). The two bodies share the busy-set clause text
via composition (legacy + mirror clause fragments, composed into the
project-scoped and system-wide bodies at module load time).
"""

from __future__ import annotations

import logging
import os
import re
from datetime import datetime, timedelta, timezone
from typing import Final, Mapping

from sqlalchemy import bindparam, text
from sqlalchemy.sql.elements import TextClause

from daemon.constants import TERMINAL_INSTANCE_STATUSES

logger = logging.getLogger(__name__)

#: Instance statuses that mean "the mission behind this job is over".
#: A job whose instance holds any OTHER status (``running``,
#: ``waiting_children``, ``idle``, ``paused``, ...) keeps the
#: defer/background gates shut. ``paused`` is deliberately NOT terminal
#: (W2 invariant, ``7ecf09e2``): pause is suspended-but-occupying, not
#: idle. Feeds the expanding ``:terminal_statuses`` bind; order is
#: irrelevant.
#:
#: Single-sourced from ``daemon.constants.TERMINAL_INSTANCE_STATUSES`` —
#: importing ``daemon.constants`` is the sanctioned exception here
#: because (a) that module is dependency-free by design (it imports
#: nothing) and (b) the two-set desync is a silent-divergence trap
#: (drift-guard test cross-asserts equality with the canonical constant
#: in ``tests/job_queue/test_defer_gate_post_settle_window.py``). The
#: tuple form (vs the canonical ``frozenset``) is what the SQLAlchemy
#: ``expanding`` bindparam expects — ordering is irrelevant for
#: ``NOT IN`` semantics.
JOB_TERMINAL_STATUSES: tuple[str, ...] = tuple(sorted(TERMINAL_INSTANCE_STATUSES))

#: The defer gate's own lane. Excluding it is what makes defer
#: self-deadlock structurally impossible: the defer candidate's own row
#: sits on the defer queue and therefore can never witness against
#: itself.
QUEUE_TYPE_DEFER = "defer"

#: The background gate's own lane (same self-deadlock rationale).
QUEUE_TYPE_BACKGROUND = "background"

#: ``excluded_queue_types`` bind for the defer busy-set.
DEFER_EXCLUDED_QUEUE_TYPES = (QUEUE_TYPE_DEFER,)

#: ``excluded_queue_types`` bind for the background busy-set.
#:
#: Deliberately excludes ONLY ``background`` — NOT ``defer``. Defer work
#: IS non-background work (the 2026-07-23 defer-leak fix): a background
#: queue must starve while defer lanes hold queued/active work, and the
#: mirror clause below cannot see a queued defer job that has no
#: instance yet. Excluding ``defer`` here would reintroduce the leak
#: pinned by ``tests/job_queue/test_defer_idle_gate_phase2.py::
#: test_defer_queue_job_counts_as_non_background``.
BACKGROUND_EXCLUDED_QUEUE_TYPES = (QUEUE_TYPE_BACKGROUND,)

# ── Shared busy-set clause fragments (composition) ─────────────────────────
# These two clauses are the SEMANTIC core of every busy body. They are
# written as plain strings (no f-string interpolation) so they can be
# spliced into the two project-scoped/system-wide bodies below via
# ``str.replace`` without re-escaping braces or risking any drift
# between the three bodies' busy-set definitions.

#: Legacy clause (DEFER) — a non-deleted JobItem is busy iff its
#: ``admission_state`` is ``active`` AND its instance is either absent
#: (``j.instance_id IS NULL``) or non-terminal (``i.status NOT IN
#: :terminal_statuses``).
_LEGACY_CLAUSE: Final[str] = (
    "(j.admission_state = 'active'"
    " AND (j.instance_id IS NULL"
    " OR i.status NOT IN :terminal_statuses))"
)

#: Legacy clause (BACKGROUND) — same as the defer legacy clause BUT
#: counts BOTH ``queued`` AND ``active`` admission states per the §4.1
#: asymmetry: the background queue must starve on both rows because a
#: ``queued`` non-background job with no instance yet would otherwise
#: leak past the gate — see the Fix-2B deadlock carve-out in the
#: background body below. Keeping the two legacy clauses as separate
#: constants prevents a future refactor from collapsing them into a
#: shared ``OR`` and silently breaking the asymmetry pinned by
#: ``tests/job_queue/test_idle_gate_deadlock_fix.py``
#: (``TestJobSideBackgroundPredicateExclusion``).
_BACKGROUND_LEGACY_CLAUSE: Final[str] = (
    "(j.admission_state IN ('queued', 'active')"
    " AND (j.instance_id IS NULL"
    " OR i.status NOT IN :terminal_statuses))"
)

#: Post-Fix-B mirror clause — a settled message mirror of a non-terminal
#: instance is busy iff ``job_type='message'``, ``admission_state='done'``,
#: ``instance_id IS NOT NULL``, and the linked instance is non-terminal.
#: Identical on both gates.
_MIRROR_CLAUSE: Final[str] = (
    "(j.job_type = 'message'"
    " AND j.admission_state = 'done'"
    " AND j.instance_id IS NOT NULL"
    " AND i.status NOT IN :terminal_statuses)"
)

#: Post-Fix-B mirror clause WITH the WS1 requester-instance carve-out.
#: Used when the caller passes a non-None ``requester_instance_id`` —
#: the candidate's own settled mirrors do NOT witness against the
#: candidate (the defer self-witness incident: a deferred message sent
#: to a COMPLETED instance REVIVES it, the revived instance's non-
#: terminal status + its own settled mirrors would otherwise hold the
#: gate against itself forever — no turn ever runs, no exit; every
#: reaper is shielded).
#:
#: The legacy clause is UNTOUCHED — a live foreground turn yields an
#: ACTIVE job which still witnesses correctly via the legacy clause
#: (``admission_state='active'`` + non-terminal instance). The carve-out
#: only suppresses the SELF-witness via the post-Fix-B settled-mirror
#: clause; other-instance mirrors continue to witness.
#:
#: The ``requester_instance_id`` bindparam is a STRING when used
#: (never NULL — the bind is added by the statement helper ONLY when
#: the caller passes a requester instance; when it is None the
#: caller falls back to the no-carve-out body, semantics identical to
#: pre-WS1). This avoids the NULL-typed ``!=`` bind trap that would
#: otherwise drop every mirror row (NULL-comparison evaluates to NULL).
_MIRROR_CLAUSE_WITH_CARVEOUT: Final[str] = (
    "(j.job_type = 'message'"
    " AND j.admission_state = 'done'"
    " AND j.instance_id IS NOT NULL"
    " AND j.instance_id != :requester_instance_id"
    " AND i.status NOT IN :terminal_statuses)"
)

#: The defer busy-set disjunction (defer legacy OR mirror). Shared by
#: both no-carve-out defer bodies (project-scoped + system-wide) —
#: splicing this (rather than re-stating the two clauses inline) makes
#: it impossible for the no-carve-out bodies' semantics to drift apart.
_DEFER_BUSY_DISJUNCTION: Final[str] = (
    "(\n"
    "      " + _LEGACY_CLAUSE + "\n"
    "      OR\n"
    "      " + _MIRROR_CLAUSE + "\n"
    " )"
)

#: The defer busy-set disjunction WITH the WS1 requester-instance
#: carve-out (defer legacy OR carve-out mirror). Shared by both
#: carve-out defer bodies (project-scoped + system-wide). The legacy
#: clause is identical to the no-carve-out disjunction; only the
#: mirror clause adds ``j.instance_id != :requester_instance_id``.
_DEFER_BUSY_DISJUNCTION_WITH_CARVEOUT: Final[str] = (
    "(\n"
    "      " + _LEGACY_CLAUSE + "\n"
    "      OR\n"
    "      " + _MIRROR_CLAUSE_WITH_CARVEOUT + "\n"
    " )"
)

#: The background busy-set disjunction (background legacy OR mirror).
#: Spliced into the background body only — the two disjunctions are
#: intentionally separated to make the §4.1 asymmetry a construction
#: property.
_BACKGROUND_BUSY_DISJUNCTION: Final[str] = (
    "(\n"
    "      " + _BACKGROUND_LEGACY_CLAUSE + "\n"
    "      OR\n"
    "      " + _MIRROR_CLAUSE + "\n"
    " )"
)

# ── Defer busy-set bodies (project-scoped AND system-wide) ─────────────────

#: Defer busy-set body (project-scoped — plain :project_id equality, NO
#: NULL trick).
#:
#: Busy iff ANY non-deleted JobItem on a non-defer queue satisfies the
#: legacy clause (``active`` + instance absent-or-non-terminal) OR the
#: post-Fix-B clause (``message`` mirror ``done`` whose instance is
#: non-terminal). Used by Gate A defer (``_defer_idle_check``), Gate B
#: defer (``_select_next_eligible_job`` defer branch), and any other
#: project-scoped defer consumer. A STRING-typed ``:project_id`` bind —
#: PG infers the type from the comparison column; SQLite is type-tolerant
#: regardless. The bare ``IS NULL`` shape that produced the
#: ``AmbiguousParameter`` PG incident is gone by construction.
JOB_DEFER_BUSY_BODY_PROJECT: Final[str] = (
    "SELECT EXISTS ("
    " SELECT 1 FROM job_queue_items j"
    " LEFT JOIN job_queues q ON j.queue_id = q.queue_id"
    " LEFT JOIN instances i ON j.instance_id = i.instance_id"
    " WHERE j.project_id = :project_id"
    " AND j.deleted_at IS NULL"
    " AND (q.queue_type IS NULL"
    "      OR q.queue_type NOT IN :excluded_queue_types)"
    " AND " + _DEFER_BUSY_DISJUNCTION
    + ")"
).replace("\n", " ")

#: Defer busy-set body (system-wide — NO project parameter at all).
#:
#: Same busy-set semantics as the project-scoped body; no project filter
#: (a ``:project_id`` parameter is not bound at all — no PG type-context
#: ambiguity possible). Used by the maintenance ``_is_idle`` probe and
#: any other system-wide defer consumer. NULL ``i.status`` (dangling
#: ``instance_id``) evaluates to NULL under ``NOT IN`` and the row is
#: dropped — identical to the previous ``!=`` chain's three-valued
#: behavior.
JOB_DEFER_BUSY_BODY_SYSTEM: Final[str] = (
    "SELECT EXISTS ("
    " SELECT 1 FROM job_queue_items j"
    " LEFT JOIN job_queues q ON j.queue_id = q.queue_id"
    " LEFT JOIN instances i ON j.instance_id = i.instance_id"
    " WHERE j.deleted_at IS NULL"
    " AND (q.queue_type IS NULL"
    "      OR q.queue_type NOT IN :excluded_queue_types)"
    " AND " + _DEFER_BUSY_DISJUNCTION
    + ")"
).replace("\n", " ")

#: Defer busy-set body (project-scoped, WS1 requester-instance carve-out).
#:
#: Same structure as :data:`JOB_DEFER_BUSY_BODY_PROJECT` but uses the
#: WS1 carve-out disjunction (mirror clause adds
#: ``j.instance_id != :requester_instance_id``). The ``:requester_instance_id``
#: bindparam is a STRING when bound (never NULL — the caller only adds
#: the bind when a requester instance is in scope, otherwise the
#: no-carve-out body is selected). Used by Gate A defer
#: (``_defer_idle_check``) and Gate B defer
#: (``_select_next_eligible_job``) when the candidate's instance_id is
#: in scope.
JOB_DEFER_BUSY_BODY_PROJECT_WITH_CARVEOUT: Final[str] = (
    "SELECT EXISTS ("
    " SELECT 1 FROM job_queue_items j"
    " LEFT JOIN job_queues q ON j.queue_id = q.queue_id"
    " LEFT JOIN instances i ON j.instance_id = i.instance_id"
    " WHERE j.project_id = :project_id"
    " AND j.deleted_at IS NULL"
    " AND (q.queue_type IS NULL"
    "      OR q.queue_type NOT IN :excluded_queue_types)"
    " AND " + _DEFER_BUSY_DISJUNCTION_WITH_CARVEOUT
    + ")"
).replace("\n", " ")

#: Defer busy-set body (system-wide, WS1 requester-instance carve-out).
#:
#: Same structure as :data:`JOB_DEFER_BUSY_BODY_SYSTEM` but uses the
#: WS1 carve-out disjunction (mirror clause adds
#: ``j.instance_id != :requester_instance_id``). Used by system-wide
#: defer consumers that pass a requester instance.
JOB_DEFER_BUSY_BODY_SYSTEM_WITH_CARVEOUT: Final[str] = (
    "SELECT EXISTS ("
    " SELECT 1 FROM job_queue_items j"
    " LEFT JOIN job_queues q ON j.queue_id = q.queue_id"
    " LEFT JOIN instances i ON j.instance_id = i.instance_id"
    " WHERE j.deleted_at IS NULL"
    " AND (q.queue_type IS NULL"
    "      OR q.queue_type NOT IN :excluded_queue_types)"
    " AND " + _DEFER_BUSY_DISJUNCTION_WITH_CARVEOUT
    + ")"
).replace("\n", " ")

#: Background busy-set body (system-wide — NO project clause).
#:
#: Same two busy clauses as the defer body with two differences per the
#: §4.1 asymmetry: no project filter (the background queue waits for
#: the whole system), and the legacy clause counts ``queued`` rows too,
#: subject to the Fix-2B deadlock carve-out (2026-08-10): a ``queued``
#: JobItem whose linked Task is still ``pending`` is UNCLAIMABLE
#: (queue-awareness guard) and must not hold the gate, or the
#: background queue wedges forever.
JOB_BACKGROUND_BUSY_BODY: Final[str] = (
    "SELECT EXISTS ("
    " SELECT 1 FROM job_queue_items j"
    " LEFT JOIN job_queues q ON j.queue_id = q.queue_id"
    " LEFT JOIN instances i ON j.instance_id = i.instance_id"
    " LEFT JOIN task t ON t.work_id = j.job_id"
    " WHERE j.deleted_at IS NULL"
    " AND (q.queue_type IS NULL"
    "      OR q.queue_type NOT IN :excluded_queue_types)"
    " AND " + _BACKGROUND_BUSY_DISJUNCTION
    + " AND (j.admission_state != 'queued'"
    "      OR t.status IS NULL"
    "      OR t.status != 'pending'))"
).replace("\n", " ")


def _declare_expanding_binds(body: str) -> TextClause:
    """Attach the expanding bindparams shared by both busy bodies.

    Declared here (not at the call sites) so the parameter contract
    cannot drift from the body text.
    """
    return text(body).bindparams(
        bindparam("terminal_statuses", expanding=True),
        bindparam("excluded_queue_types", expanding=True),
    )


def _declare_expanding_binds_project(body: str) -> TextClause:
    """Like :func:`_declare_expanding_binds` but for the project-scoped
    defer body (whose bindparams include ``:project_id``).

    Kept as a separate helper so the bindparam declarations cannot drift
    between the two defer bodies — the project-scoped body needs the
    plain ``:project_id`` declaration (no expanding IN-list), the
    system-wide body does not.
    """
    return text(body).bindparams(
        bindparam("project_id"),
        bindparam("terminal_statuses", expanding=True),
        bindparam("excluded_queue_types", expanding=True),
    )


def _declare_expanding_binds_with_carveout(body: str) -> TextClause:
    """Like :func:`_declare_expanding_binds` but for the WS1
    requester-instance carve-out system-wide body (whose bindparams
    include ``:requester_instance_id``).
    """
    return text(body).bindparams(
        bindparam("requester_instance_id"),
        bindparam("terminal_statuses", expanding=True),
        bindparam("excluded_queue_types", expanding=True),
    )


def _declare_expanding_binds_project_with_carveout(body: str) -> TextClause:
    """Like :func:`_declare_expanding_binds_project` but for the WS1
    requester-instance carve-out project-scoped body (whose bindparams
    include ``:project_id`` AND ``:requester_instance_id``).
    """
    return text(body).bindparams(
        bindparam("project_id"),
        bindparam("requester_instance_id"),
        bindparam("terminal_statuses", expanding=True),
        bindparam("excluded_queue_types", expanding=True),
    )


def defer_busy_statement(
    project_id: str | None,
    requester_instance_id: str | None = None,
) -> TextClause:
    """Return the defer busy-set body as an executable TextClause.

    Selects the project-scoped body when ``project_id`` is not None
    and the system-wide body when it is ``None``. The two-body split
    keeps a bare ``IS NULL`` parameter comparison off every code path
    on both dialects — the PG ``AmbiguousParameter`` incident is
    impossible by construction.

    Selects the WS1 requester-instance carve-out body variant when
    ``requester_instance_id`` is not None (the candidate's own settled
    mirrors are excluded from the busy-set), and the no-carve-out body
    when it is ``None``. System-scope and legacy callers see the
    no-carve-out shape (semantics identical to pre-WS1). The carve-out
    variant adds ``:requester_instance_id`` to the bindparam contract;
    the bind is a STRING (never NULL) — the NULL-typed ``!=`` bind
    trap is impossible by construction because the bind is only
    declared when the caller passes a requester instance.
    """
    has_carveout = requester_instance_id is not None
    if has_carveout:
        body = (
            JOB_DEFER_BUSY_BODY_PROJECT_WITH_CARVEOUT
            if project_id is not None
            else JOB_DEFER_BUSY_BODY_SYSTEM_WITH_CARVEOUT
        )
        if project_id is not None:
            return _declare_expanding_binds_project_with_carveout(body)
        return _declare_expanding_binds_with_carveout(body)
    body = (
        JOB_DEFER_BUSY_BODY_PROJECT
        if project_id is not None
        else JOB_DEFER_BUSY_BODY_SYSTEM
    )
    if project_id is not None:
        return _declare_expanding_binds_project(body)
    return _declare_expanding_binds(body)


def defer_busy_binds(
    project_id: str | None,
    requester_instance_id: str | None = None,
) -> dict[str, object]:
    """Bind values for :func:`defer_busy_statement`.

    ``project_id=None`` selects the system-wide scope (maintenance
    ``_is_idle``); a set project selects the project scope (Gate A/B
    defer lanes).

    ``requester_instance_id`` adds the WS1 requester-instance carve-out
    bind when set (selects the carve-out body variant in
    :func:`defer_busy_statement`). The value is bound as a STRING (never
    NULL) — when omitted, no carve-out bind is added and the no-carve-
    out body is used. System-scope and legacy callers see the pre-WS1
    bind contract.
    """
    binds: dict[str, object] = {
        "terminal_statuses": list(JOB_TERMINAL_STATUSES),
        "excluded_queue_types": list(DEFER_EXCLUDED_QUEUE_TYPES),
    }
    if project_id is not None:
        binds["project_id"] = project_id
    if requester_instance_id is not None:
        binds["requester_instance_id"] = requester_instance_id
    return binds


def background_busy_statement() -> TextClause:
    """Return the background busy-set body as an executable TextClause."""
    return _declare_expanding_binds(JOB_BACKGROUND_BUSY_BODY)


def background_busy_binds() -> dict[str, object]:
    """Bind values for :func:`background_busy_statement` (system-wide)."""
    return {
        "terminal_statuses": list(JOB_TERMINAL_STATUSES),
        "excluded_queue_types": list(BACKGROUND_EXCLUDED_QUEUE_TYPES),
    }


# ── Defer busy-set WITNESS body (enumeration, read-only surfaces) ──────────
# The defer-blocked transparency surface (``GET /api/queues/defer-blocked``,
# ``daemon/routers/queues.py`` + ``daemon/services/defer_block_resolver.py``,
# docs/job-task-system.md §8.5) must ENUMERATE the busy-set witnesses —
# not merely learn that the set is non-empty — and it must enumerate them
# with the SAME predicate composition the gate evaluates, or the warning
# can drift from the gate it mirrors (the exact defect this module exists
# to make impossible).
#
# The witness body is therefore DERIVED from the gate body constants by
# unwrapping the ``SELECT EXISTS ( SELECT 1 … )`` wrapper at module load
# time: the FROM/JOIN/WHERE busy-set text is byte-shared with the gate —
# there is no second copy of the predicate anywhere in this module. Any
# future edit to a gate body automatically flows into the witness body;
# a refactor that reshapes the wrapper makes :func:`_unwrap_exists_body`
# raise at IMPORT time (loud failure, not silent drift). Behavioral
# equivalence (gate decision == witnesses non-empty across fixtures) is
# pinned by ``tests/unit/routers/test_defer_blocked_api.py``.

#: Fixed select list for the witness body. A module-private literal —
#: no external input ever reaches this string (no injection surface).
_WITNESS_SELECT_LIST: Final[str] = (
    " j.job_id AS job_id,"
    " j.instance_id AS instance_id,"
    " j.agent_id AS job_agent_id,"
    " j.created_at AS job_created_at,"
    " i.status AS instance_status,"
    " i.agent_id AS instance_agent_id,"
    " i.paused_at AS instance_paused_at,"
    " i.last_activity_at AS instance_last_activity_at,"
    " i.updated_at AS instance_updated_at,"
    " i.created_at AS instance_created_at"
)

#: The exact prefix the EXISTS-wrapper unwrap expects. Kept as a named
#: constant so a wrapper reshape fails with a readable message.
_GATE_BODY_WITNESS_PREFIX: Final[str] = "SELECT EXISTS ( SELECT 1"


def _unwrap_exists_body(gate_body: str) -> str:
    """Derive a witness body from a gate body by unwrapping ``EXISTS``.

    Replaces the ``SELECT EXISTS ( SELECT 1`` prologue with the witness
    select list and strips the wrapper's closing ``)`` — the FROM/JOIN/
    WHERE tail is byte-identical to the gate's. Raises ``ValueError``
    at IMPORT time if a gate body no longer carries the expected
    wrapper shape (the loud-failure contract: a refactor that reshapes
    the wrapper must update this derivation consciously, never drift
    silently).

    BLAST-RADIUS (P0-8-BE(d), 2026-09-04): the two module-level calls
    below this function — :data:`JOB_DEFER_BUSY_WITNESS_BODY_PROJECT`
    and :data:`JOB_DEFER_BUSY_WITNESS_BODY_SYSTEM` — invoke
    :func:`_unwrap_exists_body` at module-load time, NOT lazily. A
    wrapper reshape that fires this ``ValueError`` therefore bricks
    the import of ``daemon.repositories.job_queue._idle_predicate_sql``
    itself. That module is imported transitively by every consumer of
    the shared busy-set SQL: the gate path
    (``JobRepository.has_active_non_deferred_work`` /
    ``has_active_non_background_work``),
    ``JobProcessor._defer_idle_check`` /
    ``_background_idle_check`` /
    ``_select_next_eligible_job`` defer + background branches, the
    maintenance ``_is_idle`` probe, and the defer-blocked transparency
    surface (``daemon.services.defer_block_resolver``). In practice
    the blast radius is the entire daemon entry point + every test
    that imports anything transitively from ``daemon.repositories.job_queue``
    — ``daemon.api`` /
    ``daemon.manager`` /
    ``daemon.api`` lifespan startup /
    ``daemon.routers.queues`` /
    ``daemon.services.defer_block_resolver`` + ~250 unit tests in
    ``tests/job_queue/`` + ``tests/unit/routers/test_defer_blocked_api.py``
    + ``tests/unit/job_state/test_constitution_drift.py``. The ``"loud
    failure"`` design intent is real — a wrapper reshape that breaks
    the derivation MUST be caught immediately, not at the first witness
    query — but a maintainer editing this function should know the
    failure surface spans module imports and reach for a worktree
    before testing locally. The companion sentinel that catches a
    *silent* helper bug (not a wrapper reshape) is the byte-equality
    pin in
    ``tests/unit/routers/test_defer_blocked_api.py::TestConsistencyPin::test_witness_body_byte_matches_literal_system_body``
    (and its project-scoped sibling) — that pin anchors the witness
    body to a hardcoded literal so a bug in this helper that produces
    *some* body still flips the byte-equality test rather than passing
    silently.
    """
    if not gate_body.startswith(_GATE_BODY_WITNESS_PREFIX):
        raise ValueError(
            "defer busy body no longer starts with "
            f"{_GATE_BODY_WITNESS_PREFIX!r}; the witness-body derivation "
            "in this module must be updated to match the new wrapper "
            "shape (shared-composition contract, docs §8.5)"
        )
    if not gate_body.endswith(")"):
        raise ValueError(
            "defer busy body no longer ends with the EXISTS wrapper's "
            "closing paren; the witness-body derivation in this module "
            "must be updated to match the new wrapper shape "
            "(shared-composition contract, docs §8.5)"
        )
    return (
        "SELECT" + _WITNESS_SELECT_LIST + gate_body[len(_GATE_BODY_WITNESS_PREFIX):-1]
    )


#: Defer busy-set WITNESS body (project-scoped) — :data:`JOB_DEFER_BUSY_BODY_PROJECT`
#: with ``EXISTS`` unwrapped. Same binds as the gate body.
JOB_DEFER_BUSY_WITNESS_BODY_PROJECT: Final[str] = _unwrap_exists_body(
    JOB_DEFER_BUSY_BODY_PROJECT
)

#: Defer busy-set WITNESS body (system-wide) — :data:`JOB_DEFER_BUSY_BODY_SYSTEM`
#: with ``EXISTS`` unwrapped. Same binds as the gate body.
JOB_DEFER_BUSY_WITNESS_BODY_SYSTEM: Final[str] = _unwrap_exists_body(
    JOB_DEFER_BUSY_BODY_SYSTEM
)

#: Defer busy-set WITNESS body (project-scoped, WS1 requester-instance
#: carve-out) — :data:`JOB_DEFER_BUSY_BODY_PROJECT_WITH_CARVEOUT` with
#: ``EXISTS`` unwrapped. Same binds as the gate body. Enumerates
#: witnesses EXCLUDING the candidate's own settled mirrors.
#:
#: RESERVED for future per-candidate witness enumeration (WS4
#: mission-aware cleanup); currently reached only via
#: :func:`defer_busy_witness_statement` when called with a non-None
#: ``requester_instance_id`` (no production caller does today —
#: ``defer_block_resolver`` always passes ``None``). MUST keep
#: deriving via :func:`_unwrap_exists_body` so the bind contract
#: cannot drift from the gate body it mirrors.
JOB_DEFER_BUSY_WITNESS_BODY_PROJECT_WITH_CARVEOUT: Final[str] = _unwrap_exists_body(
    JOB_DEFER_BUSY_BODY_PROJECT_WITH_CARVEOUT
)

#: Defer busy-set WITNESS body (system-wide, WS1 requester-instance
#: carve-out) — :data:`JOB_DEFER_BUSY_BODY_SYSTEM_WITH_CARVEOUT` with
#: ``EXISTS`` unwrapped. Same binds as the gate body.
#:
#: RESERVED for future per-candidate witness enumeration (WS4
#: mission-aware cleanup); currently reached only via
#: :func:`defer_busy_witness_statement` when called with a non-None
#: ``requester_instance_id`` (no production caller does today —
#: ``defer_block_resolver`` always passes ``None``). MUST keep
#: deriving via :func:`_unwrap_exists_body` so the bind contract
#: cannot drift from the gate body it mirrors.
JOB_DEFER_BUSY_WITNESS_BODY_SYSTEM_WITH_CARVEOUT: Final[str] = _unwrap_exists_body(
    JOB_DEFER_BUSY_BODY_SYSTEM_WITH_CARVEOUT
)


def defer_busy_witness_statement(
    project_id: str | None,
    requester_instance_id: str | None = None,
) -> TextClause:
    """Return the defer busy-set WITNESS body as an executable TextClause.

    The enumeration counterpart of :func:`defer_busy_statement`: instead
    of ``EXISTS(...)`` it returns one row per busy-set witness JobItem
    (joined instance columns included). Body selection and bindparam
    declaration follow the exact same two-body discipline as the gate
    (project-scoped vs system-wide on ``project_id``; no bare-NULL
    parameter comparison on either dialect).

    Selects the WS1 requester-instance carve-out witness body variant
    when ``requester_instance_id`` is not None (the candidate's own
    settled mirrors are excluded from the enumeration), and the
    no-carve-out witness body when it is ``None``. The system-wide
    defer-blocked transparency surface (``GET /api/queues/defer-blocked``)
    continues to pass ``None`` — system-wide enumeration, no candidate
    scope, the witness surface shows ALL busy witnesses including any
    self-witnessed mirror (semantics identical to pre-WS1). The
    carve-out witness body is exposed for future per-candidate witness
    enumeration (e.g. WS4 mission-aware cleanup) — those two RESERVED
    constants (:data:`JOB_DEFER_BUSY_WITNESS_BODY_PROJECT_WITH_CARVEOUT`
    and :data:`JOB_DEFER_BUSY_WITNESS_BODY_SYSTEM_WITH_CARVEOUT`) MUST
    keep deriving from their gate-body counterparts via
    :func:`_unwrap_exists_body` so their bind contract cannot drift
    from the gate they mirror.

    READ-ONLY consumers only — the statement is a bare SELECT; the
    transparency surface must never gain a write on this path (census
    contract, docs §8.5).
    """
    has_carveout = requester_instance_id is not None
    if has_carveout:
        body = (
            JOB_DEFER_BUSY_WITNESS_BODY_PROJECT_WITH_CARVEOUT
            if project_id is not None
            else JOB_DEFER_BUSY_WITNESS_BODY_SYSTEM_WITH_CARVEOUT
        )
        if project_id is not None:
            return _declare_expanding_binds_project_with_carveout(body)
        return _declare_expanding_binds_with_carveout(body)
    body = (
        JOB_DEFER_BUSY_WITNESS_BODY_PROJECT
        if project_id is not None
        else JOB_DEFER_BUSY_WITNESS_BODY_SYSTEM
    )
    if project_id is not None:
        return _declare_expanding_binds_project(body)
    return _declare_expanding_binds(body)


def defer_busy_witness_binds(
    project_id: str | None,
    requester_instance_id: str | None = None,
) -> dict[str, object]:
    """Bind values for :func:`defer_busy_witness_statement`.

    Delegates to :func:`defer_busy_binds` — the witness body is derived
    from the gate body, so the parameter contract is shared BY
    CONSTRUCTION and cannot drift.
    """
    return defer_busy_binds(project_id, requester_instance_id)

# ── Idle-gate ACTIVITY RECENCY (fix/idle-gate-recency, 2026-11-24) ─────────
#
# The two idle gates (the BACKGROUND-queue gate in
# ``JobProcessor._background_idle_check`` and the MAINTENANCE-registry gate
# in ``MaintenanceService._is_idle``) used to answer "is the nest busy?"
# with *"does a non-terminal row exist?"* — which is UNSATISFIABLE on a
# nest whose normal shape is a set of always-on sessions (every settled
# message mirror of a non-terminal instance witnesses FOREVER). Measured on
# live ``ensemble_prod``: 67 background-gate witnesses, 52 of them on two
# long-lived ari sessions; the background queue had not drained since
# 2026-11-14T17:44:35Z.
#
# The fix re-scopes the witness SET (it does not remove the gate): a witness
# only counts when the WORK ITEM ITSELF is RECENT — i.e. its creation
# timestamp is within ``W`` minutes of now. The holder instance's
# ``last_activity_at`` is deliberately NOT part of the anchor: the measured
# holders are recently active (0–70 min idle) while their witness ROWS are
# 7 h – 5.7 d old, so a holder anchor cannot discriminate and would keep
# the gate closed forever.
#
# Anchor columns (the only creation clocks the schema offers that an
# always-on session's mere existence does NOT refresh):
#   * ``job_queue_items.created_at`` — ISO-8601 string (UTC)
#   * ``task.created_at``             — timestamp
#
# The bodies below are the ENUMERATED witness shapes (one row per witness)
# for the two recency-bounded probes. The recency filter itself is applied
# in Python (see ``JobRepository.has_recent_*_work``) so that an
# unparseable timestamp can fail CLOSED (BUSY) — a string comparison in SQL
# could not distinguish "old" from "unparseable".
#
# The existing gate bodies (defer / background) are UNTOUCHED: the defer
# gate is a THIRD consumer of the shared bodies with its own witness
# surface (``GET /api/queues/defer-blocked``) derived from those constants,
# and re-scoping it is a separate change.

#: Default recency window (minutes) for "recent meaningful activity".
#:
#: 30 minutes is the default because it (a) spans a normal agent turn's
#: dispatch→settle gap — a settled mirror receipt is fresh for 30 min, so a
#: LIVE mission keeps both gates closed; (b) is 2x the maintenance check
#: interval (15 min), giving one check of hysteresis; and (c) yields real
#: open windows on a 24/7 nest — measured over the last 24 h: 8 quiet
#: stretches longer than 30 min (the longest 113.6 min) against a p50
#: inter-arrival gap of 0.4 min.
DEFAULT_IDLE_ACTIVITY_WINDOW_MINUTES: Final[int] = 30

#: Env switch for the recency window (read PER EVALUATION, env-direct).
#:
#: * a positive integer ⇒ the recency window in minutes;
#: * ``0`` ⇒ the recency bound is DISABLED and the gates fall back to the
#:   pre-2026-11-24 UNBOUNDED witness set (the kill-switch);
#: * an unparseable or negative value ⇒ the DEFAULT window (never
#:   "disabled" — an ambiguous knob must never silently open a gate).
ENV_IDLE_ACTIVITY_WINDOW_MINUTES: Final[str] = "ENSEMBLE_IDLE_GATE_ACTIVITY_WINDOW_MINUTES"

#: Sentinel window value meaning "no recency bound" (legacy semantics).
IDLE_ACTIVITY_WINDOW_LEGACY: Final[int] = 0

#: Maximum number of witness rows a recency probe will materialise.
#:
#: The probes bind ``IDLE_WITNESS_LIMIT + 1`` so that an OVERFLOW is
#: detectable (the extra row is the overflow marker). Overflow ⇒ the probe
#: treats the system as BUSY (fail-closed): a witness set too large to
#: enumerate cannot be proven idle.
IDLE_WITNESS_LIMIT: Final[int] = 5000


def resolve_idle_activity_window_minutes(
    environ: Mapping[str, str] | None = None,
) -> int:
    """Resolve the idle-gate recency window (minutes).

    Read PER EVALUATION from the process environment so an operator can
    retune (or disable, with ``0``) the bound without a daemon restart.

    Fail-safe posture: an absent, unparseable or negative value resolves to
    :data:`DEFAULT_IDLE_ACTIVITY_WINDOW_MINUTES`. A broken knob must never
    silently DISABLE the recency bound (that would re-open the starvation);
    only the explicit ``0`` disables it.
    """
    source = environ if environ is not None else os.environ
    raw = source.get(ENV_IDLE_ACTIVITY_WINDOW_MINUTES)
    if raw is None or not str(raw).strip():
        return DEFAULT_IDLE_ACTIVITY_WINDOW_MINUTES
    try:
        value = int(str(raw).strip())
    except (TypeError, ValueError):
        logger.warning(
            "idle-gate activity window %r is not an integer — using the "
            "default of %d minutes (the recency bound stays ON)",
            raw,
            DEFAULT_IDLE_ACTIVITY_WINDOW_MINUTES,
        )
        return DEFAULT_IDLE_ACTIVITY_WINDOW_MINUTES
    if value < 0:
        logger.warning(
            "idle-gate activity window %r is negative — using the default "
            "of %d minutes (the recency bound stays ON)",
            raw,
            DEFAULT_IDLE_ACTIVITY_WINDOW_MINUTES,
        )
        return DEFAULT_IDLE_ACTIVITY_WINDOW_MINUTES
    return value


# ── Task-side idle witness predicate (shared definition) ─────────────────────
#
# ONE definition of the task-side "does this task block an idle gate?"
# predicate. It is consumed by BOTH:
#
#   * the atomic claim path (``TaskRepository.claim_pending_task`` — the
#     folded DEFER gate and the folded BACKGROUND gate), and
#   * the standalone admission probes
#     (``TaskRepository.has_active_non_deferred_work`` /
#     ``has_active_non_background_work``).
#
# The probes are the reference semantics (FIX 2A, 2026-08-10, plus the
# Phase-2 defensive exclusions of 2026-08-11). The claim path carried an
# INLINE COPY of the predicate that lacked BOTH exclusions, so the two
# copies COULD DISAGREE — the code comment asserting that they cannot
# disagree was false as written. This change restores the documented
# invariant and collapses the copies onto ONE shared definition so the
# drift cannot recur.
#
# The LATENT class the inline copy created: a task that never reached
# admission (its linked JobItem is still ``queued``) or whose linked
# JobItem already finished (``done``/``dead``) counted as a blocker in
# the claim path but NOT in the probe. Such a task — anywhere in the
# house — would starve background work in ALL projects. This is a
# LATENT correctness/fidelity class, NOT a measured live backlog: the
# exclusion classes were empty against the live population at census
# time, so the change is population-neutral there. It removes the class,
# not a measured pile of blockers.
#
# The predicate is rendered as SQL TEXT (not invoked as a method) so the
# claim path stays a SINGLE atomic statement. Calling the probe as a
# method instead would split "probe" and "claim" into two round-trips and
# open a TOCTOU window between them — precisely the window the folded
# (in-statement) gate design exists to close.
#
# TRADE-OFF NOTE (deliberate): the shared artefact is a SQL TEXT fragment,
# not a Python callable evaluated by the database. That keeps the claim
# atomic; the cost is that the fragment is text-composed (validated by
# regex below, never f-string-interpolated VALUES).

#: Aliases / column names are developer constants, never user input.
#: Validated by regex so the "no injection surface" claim is true BY
#: CONSTRUCTION (not by convention).
_TASK_IDLE_IDENTIFIER_RE: Final[re.Pattern[str]] = re.compile(
    r"^[A-Za-z_][A-Za-z0-9_]*$"
)

#: Bind names are ``:name`` — validated the same way.
_TASK_IDLE_BIND_RE: Final[re.Pattern[str]] = re.compile(
    r"^:[A-Za-z_][A-Za-z0-9_]*$"
)

#: The optional project-scope conjunct is a SQL fragment assembled from
#: developer constants. Restricted to a conservative character class so a
#: stray quote / semicolon / comment marker can never reach the
#: statement.
_TASK_IDLE_SCOPE_RE: Final[re.Pattern[str]] = re.compile(
    r"^[A-Za-z0-9_:.(),=><\s]*$"
)


def task_idle_witness_body(
    *,
    task_alias: str,
    instance_alias: str,
    flag_column: str,
    flag_bind: str,
    scope_sql: str = "",
) -> str:
    """Render the shared task-side idle-witness predicate body.

    The body is the ``FROM ... WHERE ...`` tail of a witness subquery: it
    selects the task rows that BLOCK an idle gate. Spliced into a caller
    as ``SELECT 1<body>`` (an ``EXISTS`` probe) or as
    ``SELECT <select-list><body>`` (a witness enumeration).

    Semantics (the reference definition — the probes carried it first):

        A non-background [resp. non-deferred] task blocks a background
        [resp. deferred] claim iff its status is ``running`` or ``paused``
        and it has NO linked JobItem that is already terminal
        (``done``/``dead``); OR its status is ``pending`` and it has NO
        linked JobItem that is either still ``queued`` or already terminal
        (``done``/``dead``). A task with NO linked JobItem at all counts in
        every branch.

    The ``instances`` join is an INNER join in every consumer — a task
    whose ``instances`` row is missing is NOT a witness. The join filters
    on instance EXISTENCE only (``i.status`` is never referenced), so it
    is not a divergence axis between the claim path and the probes.

    Args:
        task_alias: table alias for ``task`` in the consumer (e.g. ``"t3"``).
        instance_alias: table alias for ``instances`` (e.g. ``"i3"``).
        flag_column: the boolean column that separates the two lanes
            (``"is_background"`` / ``"is_deferred"``).
        flag_bind: the named bind carrying the OTHER lane's value
            (``":is_background_false"`` / ``":is_deferred_false"``).
        scope_sql: optional trailing project-scope conjunct. Empty means
            system-wide scope. The DEFER gate's scope is project-scoped
            (unchanged); the BACKGROUND gate's scope is deliberately
            system-wide (the documented asymmetry).

    Returns:
        The rendered SQL body (a plain string — no braces, so it is safe
        to splice into an f-string-based ``text()`` call).

    Raises:
        ValueError: if an identifier / bind / scope fragment fails
            validation (loud failure at module load, never a silent
            malformed statement).
    """
    if not _TASK_IDLE_IDENTIFIER_RE.match(task_alias):
        raise ValueError(f"invalid task_alias {task_alias!r}")
    if not _TASK_IDLE_IDENTIFIER_RE.match(instance_alias):
        raise ValueError(f"invalid instance_alias {instance_alias!r}")
    if not _TASK_IDLE_IDENTIFIER_RE.match(flag_column):
        raise ValueError(f"invalid flag_column {flag_column!r}")
    if not _TASK_IDLE_BIND_RE.match(flag_bind):
        raise ValueError(f"invalid flag_bind {flag_bind!r}")
    if not _TASK_IDLE_SCOPE_RE.match(scope_sql):
        raise ValueError(f"invalid scope_sql {scope_sql!r}")
    t = task_alias
    i = instance_alias
    return (
        f" FROM task {t}"
        f" JOIN instances {i} ON {t}.instance_id = {i}.instance_id"
        f" WHERE {t}.{flag_column} = {flag_bind}"
        f" AND NOT EXISTS ("
        f"      SELECT 1 FROM job_queue_items _qi"
        f"      WHERE _qi.job_id = {t}.work_id"
        f"        AND _qi.admission_state IN (:qi_done, :qi_dead)"
        f"        AND _qi.deleted_at IS NULL)"
        f" AND ( {t}.status IN (:status_running, :status_paused)"
        f"       OR ({t}.status = :status_pending"
        f"           AND NOT EXISTS ("
        f"              SELECT 1 FROM job_queue_items _qi"
        f"              WHERE _qi.job_id = {t}.work_id"
        f"                AND _qi.admission_state = :qi_queued"
        f"                AND _qi.deleted_at IS NULL)) )"
        f"{scope_sql}"
    )


def task_idle_witness_exists(
    *,
    task_alias: str,
    instance_alias: str,
    flag_column: str,
    flag_bind: str,
    scope_sql: str = "",
) -> str:
    """``SELECT EXISTS ( SELECT 1<body> )`` around the shared predicate.

    The admission-probe shape (one statement, one round-trip).
    """
    return (
        "SELECT EXISTS ( SELECT 1"
        + task_idle_witness_body(
            task_alias=task_alias,
            instance_alias=instance_alias,
            flag_column=flag_column,
            flag_bind=flag_bind,
            scope_sql=scope_sql,
        )
        + ")"
    )


def task_idle_witness_count_body(
    *,
    task_alias: str,
    instance_alias: str,
    flag_column: str,
    flag_bind: str,
    scope_sql: str = "",
) -> str:
    """``SELECT COUNT(*)<body>`` around the shared task-side predicate.

    The THRESHOLD-COUNT shape (bg-claim-gate-parity, 2026-12-08): the
    admission gate at the CLAIM path compares the FLEET-WIDE count of
    this shared witness population against a managed bound, and the
    per-decision RECEIPT re-reads the SAME population. Both consumers
    splice THIS helper — never an inline literal — so the count the
    receipt cites is the count the gate compared (one definition, one
    population, one text).

    THREE CONSUMERS, ONE HELPER (M2). Since the queue-admission leg
    landed, this helper is rendered by ALL THREE BACKGROUND admission
    gates:

    * the CLAIM gate splices it DIRECTLY into the claim statement's
      WHERE clause (the DECISION is made inside the statement — the
      count is never read in Python to gate the claim);
    * the two QUEUE gates splice it through
      :func:`background_witness_count_statement` (the SAME helper, the
      SAME alias set — so the standalone count's SQL text is
      byte-identical to the claim path's);
    * the CLAIM gate's receipt re-reads it for the receipt's count.

    No gate may carry its own count, and no gate may mint a second
    bound, a second population or a second witness definition. (Before
    the queue-admission leg there was exactly ONE production consumer
    while this docstring spoke of "both gates" — a false contract,
    corrected in the same commit that made it true.)

    THE POPULATION, STATED PRECISELY. The count is the number of live
    non-background **TASKS**:

    * the lane flag is ``is_background = false`` (defer work IS
      non-background work — it counts);
    * the task JOINs an ``instances`` row (an INNER join — a task whose
      instance row is missing is NOT a witness);
    * its linked JobItem is not TERMINAL (``done``/``dead``, not
      soft-deleted) — an orphan does not count;
    * and its status is ``running``/``paused`` — OR ``pending`` with a
      linked JobItem that is not still ``queued`` (a never-admitted
      pending task is unclaimable and must not count).

    A task with NO linked JobItem at all COUNTS (in every branch).

    It is NOT "all live work": it is this TASK-side witness set only.

    WHAT IS DELIBERATELY NOT IN THE COUNT — JOB-ONLY WITNESSES. A
    ``queued``/``active`` non-background JOB row with no task, and a
    settled (``done``) message mirror with no live task, are NOT
    counted. This is a deliberate consequence of "the two gates must
    count the SAME population": the QUEUE-admission gate and the CLAIM
    gate count the SAME task-side witness set, so a job row can never
    hold the claim gate on its own. The mitigation: the claim gate
    RE-CHECKS the same count when an admitted build's task is claimed
    (the receipt's count is a fresh re-read at claim time).

    WHY NOT THE UNION (job rows + task rows). A job row and its task
    row share ``work_id``, so a naive union DOUBLE-COUNTS every
    running unit (10 running tasks + their 10 active jobs = 20 ⇒ B=8
    would hold everything). A ``DISTINCT work_id`` union would fix the
    double-count but adds two EXPANDING IN-list binds
    (``terminal_statuses``, ``excluded_queue_types``) to the claim
    statement — the PG parameter-type trap this house already paid for
    once (the ``AmbiguousParameter`` incident, 2026-09-04) — and that
    is UNPROVABLE on PostgreSQL in this environment. The union is
    therefore NOT implemented; if the leader later rules the job-side
    witnesses into the count, it is a ONE-PLACE change (see below).

    ONE-PLACE RULE. This function is the ONLY definition of the
    threshold population. The CLAIM gate and the QUEUE-admission gate
    both call it, so ruling the job-side witnesses into the count later
    is a change HERE ONLY — one fragment appended to the composed body —
    and both gates inherit it. Neither gate may carry its own count.

    NO RECENCY PREDICATE AND NO WITNESS CAP. The recency window
    (``ENSEMBLE_IDLE_GATE_ACTIVITY_WINDOW_MINUTES``, default 30) and the
    ``IDLE_WITNESS_LIMIT`` row cap belong to the RECENCY-BOUNDED
    ENUMERATION surfaces (``idle_job_witness_*`` /
    ``idle_task_witness_*``) — the recency filter is applied in Python
    there so an unparseable timestamp can fail CLOSED. The THRESHOLD
    COUNT is the PLAIN shared witness population at every gate: it
    carries no window filter and no row cap. Capping it would be
    fail-OPEN (a capped count under-reports a busy fleet and admits
    background work early) — the strict direction is the safe one.

    The body is UNCORRELATED with any outer candidate: it references
    only its own aliases (``t``/``i``/``_qi``). Callers that splice it
    into a candidate-scoped statement therefore evaluate ONE
    fleet-wide population per statement, not one per candidate row.

    Args:
        task_alias: table alias for ``task`` in the consumer.
        instance_alias: table alias for ``instances`` in the consumer.
        flag_column: the boolean column that separates the two lanes.
        flag_bind: the named bind carrying the OTHER lane's value.
        scope_sql: optional trailing scope conjunct (empty = the
            fleet-wide scope the BACKGROUND lane uses).

    Returns:
        The rendered ``SELECT COUNT(*)...`` text (a plain string — no
        braces, safe to splice into an f-string-based ``text()`` call).
    """
    return (
        "SELECT COUNT(*)"
        + task_idle_witness_body(
            task_alias=task_alias,
            instance_alias=instance_alias,
            flag_column=flag_column,
            flag_bind=flag_bind,
            scope_sql=scope_sql,
        )
    )


def background_witness_count_statement() -> TextClause:
    """The STANDALONE fleet-wide threshold COUNT over the shared body.

    The queue-admission leg (bg-claim-gate-parity, commit 5) reads the
    threshold population OUTSIDE any candidate statement — the job
    side admits a job through a multi-step Python flow (pause, slot /
    lock, FIFO, instance spawn), not a single SQL statement, so the
    count cannot be folded into a WHERE clause the way the CLAIM gate
    folds it. This helper is that standalone read.

    IT RENDERS THE SAME TEXT THE CLAIM GATE COMPARES AGAINST: the
    alias set is deliberately ``t3`` / ``i3`` (the claim gate's own
    aliases) so the SQL string is BYTE-IDENTICAL to the claim path's
    ``SELECT COUNT(*)<body>`` — the two gates therefore cannot differ
    in what they count, not even in the table aliases.

    NO recency predicate, NO row cap, NO project scope — see
    :func:`task_idle_witness_count_body` for the full population
    statement. The count is the PLAIN shared population at every gate.
    """
    return text(
        task_idle_witness_count_body(
            task_alias="t3",
            instance_alias="i3",
            flag_column="is_background",
            flag_bind=":is_background_false",
            scope_sql="",
        )
    )


def background_witness_count_binds() -> dict[str, object]:
    """Bind values for :func:`background_witness_count_statement`.

    Taken from the SHARED :func:`task_idle_witness_binds` helper (the
    canonical enums), so the standalone count's vocabulary cannot drift
    from the claim path's.
    """
    return task_idle_witness_binds(
        flag_bind=":is_background_false",
        flag_value=False,
    )


#: The JOB-side half of the THRESHOLD union (R4, commit 6).
#:
#: Derived from the SAME shared busy-set clause the recency-bounded
#: JOB enumeration uses (:data:`_BACKGROUND_BUSY_DISJUNCTION`) and the
#: SAME Fix-2B carve-out, so the union's job side cannot drift from the
#: enumeration Gate A uses.
#:
#: TWO DELIBERATE DIFFERENCES from the enumeration body
#: (:data:`IDLE_JOB_WITNESS_BODY_BACKGROUND`):
#:
#: 1. the select list is the ID ONLY (``wid``) — a UNION needs one
#:    column per side, and the de-duplication key IS the work-item id;
#: 2. there is NO ``LIMIT`` — a capped COUNT under-reports the
#:    population and would be fail-OPEN.
JOB_WITNESS_UNION_BODY: Final[str] = (
    "SELECT j.job_id AS wid"
    " FROM job_queue_items j"
    " LEFT JOIN job_queues q ON j.queue_id = q.queue_id"
    " LEFT JOIN instances i ON j.instance_id = i.instance_id"
    " LEFT JOIN task t ON t.work_id = j.job_id"
    " WHERE j.deleted_at IS NULL"
    " AND (q.queue_type IS NULL"
    "      OR q.queue_type NOT IN :excluded_queue_types)"
    " AND " + _BACKGROUND_BUSY_DISJUNCTION
    + " AND (j.admission_state != 'queued'"
    "      OR t.status IS NULL"
    "      OR t.status != 'pending')"
).replace("\n", " ")

#: The TASK-side half of the THRESHOLD union (R4, commit 6).
#:
#: Derived from the SHARED task-side idle-witness definition
#: (:func:`task_idle_witness_body`) — the SAME body the claim path's
#: BACKGROUND gate folds in and the standalone probes use — so the
#: union's task side cannot drift from the gate it mirrors.
#:
#: As on the job side: the ID ONLY, and NO ``LIMIT`` (a capped count
#: is fail-OPEN).
#: The bind names the UNION's task-side body uses.
#:
#: The union is rendered INTO the claim statement, whose OWN binds
#: already carry ``:status_running`` / ``:status_pending`` (the TASK
#: vocabulary) and ``:status_paused`` (an INSTANCE status — the very
#: same string today, but a DIFFERENT meaning). Sharing the names
#: would be a latent drift axis, so the union's binds are RENAMED with
#: a ``w_`` prefix. The rename is applied to the RENDERED body text,
#: so the predicate's SEMANTICS stay shared (one definition) while
#: the parameter namespace stays disjoint.
UNION_BIND_RENAMES: Final[tuple[tuple[str, str], ...]] = (
    (":status_running", ":w_status_running"),
    (":status_paused", ":w_status_paused"),
    (":status_pending", ":w_status_pending"),
    (":qi_queued", ":w_qi_queued"),
    (":qi_done", ":w_qi_done"),
    (":qi_dead", ":w_qi_dead"),
    (":is_background_false", ":w_is_background_false"),
)

TASK_WITNESS_UNION_BODY: Final[str] = (
    "SELECT t.work_id AS wid"
    + task_idle_witness_body(
        task_alias="t",
        instance_alias="i",
        flag_column="is_background",
        flag_bind=":is_background_false",
    )
).replace("\n", " ")

for _old_name, _new_name in UNION_BIND_RENAMES:
    TASK_WITNESS_UNION_BODY = TASK_WITNESS_UNION_BODY.replace(
        _old_name, _new_name
    )


def background_witness_union_count_sql(*, windowed: bool) -> str:
    """The THRESHOLD COUNT over the RECENCY-WINDOWED JOB+TASK witness set.

    THE POPULATION (R4, commit 6). ONE population, THREE gates:

    * the JOB-side witnesses — the background busy-set (the background
      lane excluded so it cannot block itself, the Fix-2B deadlock
      carve-out preserved) — anchored on ``job_queue_items.created_at``;
    * the TASK-side witnesses — the shared task-side idle-witness
      definition — anchored on ``task.created_at``;
    * DE-DUPLICATED BY WORK ITEM. A running unit appears as BOTH a job
      row and a task row (the same ``work_id``), so a naive SUM would
      double-count every running unit (10 running tasks + their 10
      active jobs = 20 ⇒ a bound of 8 would hold EVERYTHING, while the
      bound was calibrated on 11 live TASKS). The ``UNION`` (NOT
      ``UNION ALL``) collapses the two sides onto one work-item id.

    WHY THE RECENCY WINDOW (R4). Gate A's recency window IS the
    2026-11-24 starvation cure (measured then: 52 of 67 witnesses were
    two always-on ari sessions; the background queue had not drained
    since 2026-11-14). An unbounded task-only count at the default
    bound would silently REMOVE that cure and make Gate A STRICTER
    than today — a regression. So the count is the recency-windowed
    witness set Gate A uses today, at ALL THREE gates.

    THE WINDOW VARIANT IS CHOSEN IN PYTHON (the house's two-body
    split). ``windowed=False`` renders the body with NO recency
    conjunct at all — NEVER a NULL-typed ``:p IS NULL`` bind (the PG
    ``AmbiguousParameter`` trap).

    NO CAP. The enumeration surfaces cap at ``IDLE_WITNESS_LIMIT`` and
    treat the overflow as BUSY (fail closed). A capped COUNT would
    UNDER-report the population ⇒ fail-OPEN, so the count is exact and
    the cap's fail-closed overflow rule stays with the Python
    enumeration surfaces (the queue gates), which hold on overflow.

    THE RESIDUAL (disclosed). The recency filter is applied IN SQL
    here, so an UNPARSEABLE ``created_at`` compares lexically and can
    fail OPEN, where the house's Python filter fails CLOSED. The
    timestamp formats are verified: ``task.created_at`` is a naive-UTC
    datetime (the house's DC-A fix — TZ-independent digits) and
    ``job_queue_items.created_at`` is a TEXT column carrying the
    house's ISO-8601 ``+00:00`` string, byte-comparable with the
    cutoffs below.
    """
    job_window = " AND j.created_at >= :job_window_start" if windowed else ""
    task_window = " AND t.created_at >= :task_window_start" if windowed else ""
    return (
        "SELECT COUNT(*) FROM ("
        + JOB_WITNESS_UNION_BODY
        + job_window
        + " UNION "
        + TASK_WITNESS_UNION_BODY
        + task_window
        + ") _bw"
    )


def background_witness_union_count_binds(*, windowed: bool) -> dict:
    """Bind values for :func:`background_witness_union_count_sql`.

    The two cutoffs are rendered in the format each column actually
    stores:

    * ``job_window_start`` — a TEXT cutoff in the house's ISO-8601
      ``+00:00`` form (``job_queue_items.created_at`` is a TEXT
      column) ⇒ a byte-comparable string comparison;
    * ``task_window_start`` — a NAIVE-UTC ``datetime``
      (``task.created_at`` is a DATETIME/TIMESTAMP column holding UTC
      digits) ⇒ the dialect's own conversion, TZ-independent.

    The windowed variant omits the cutoff binds entirely (no NULL-typed
    bind — the house's two-body split).
    """
    # The status / admission vocabulary is taken from the canonical
    # enums, imported DEFERRED (inside the helper) for the same
    # reason :func:`task_idle_witness_binds` does it: this module is a
    # LEAF and must not import the task/job model packages at module
    # load time (the circular-import trap).
    from daemon.repositories.job_queue.models import AdmissionState
    from daemon.repositories.task.models import TaskStatus

    binds: dict[str, object] = {
        "terminal_statuses": list(JOB_TERMINAL_STATUSES),
        "excluded_queue_types": list(BACKGROUND_EXCLUDED_QUEUE_TYPES),
        "w_status_running": TaskStatus.RUNNING.value,
        "w_status_paused": TaskStatus.PAUSED.value,
        "w_status_pending": TaskStatus.PENDING.value,
        "w_qi_queued": AdmissionState.QUEUED.value,
        "w_qi_done": AdmissionState.DONE.value,
        "w_qi_dead": AdmissionState.DEAD.value,
        "w_is_background_false": False,
    }
    if windowed:
        window = resolve_idle_activity_window_minutes()
        cutoff = datetime.now(timezone.utc) - timedelta(minutes=window)
        binds["job_window_start"] = cutoff.isoformat()
        binds["task_window_start"] = cutoff.replace(tzinfo=None)
    return binds


def background_witness_union_count_statement(*, windowed: bool) -> TextClause:
    """The union count statement with its EXPANDING binds declared.

    The job-side body uses the two IN-list binds
    (``terminal_statuses``, ``excluded_queue_types``). They are declared
    HERE (the house's ``_declare_expanding_binds`` pattern) so the
    parameter contract cannot drift from the body text — and they are
    declared on the CONSUMING statement too (the claim path), which is
    what SQLAlchemy's ``expanding=True`` requires. The house already
    ships this pattern on the defer/background busy bodies, so it is
    dialect-neutral by construction.
    """
    return text(background_witness_union_count_sql(windowed=windowed)).bindparams(
        bindparam("terminal_statuses", expanding=True),
        bindparam("excluded_queue_types", expanding=True),
    )


def task_idle_witness_binds(
    *,
    flag_bind: str,
    flag_value: object,
    project_id: str | None = None,
) -> dict[str, object]:
    """Bind values for the shared task-side idle-witness predicate.

    The status / admission vocabulary is taken from the canonical enums
    (``TaskStatus`` / ``AdmissionState``) so the predicate cannot drift
    from the enums the rest of the house speaks.

    The enums are imported INSIDE the helper (deferred import) on
    purpose: this module is a LEAF (it imports only ``daemon.constants``
    and SQLAlchemy at module load). Importing
    ``daemon.repositories.task.models`` at module level would drag the
    ``daemon.repositories.task`` package ``__init__`` — and with it the
    task repository, which imports THIS module — into a cycle. The
    deferred import resolves at call time, long after the module graph is
    settled. Same pattern as
    ``daemon/repositories/task/models.py``'s own deferred
    ``daemon.services.timestamps`` import.

    Args:
        flag_bind: the named bind carrying the OTHER lane's value
            (``":is_background_false"`` / ``":is_deferred_false"``).
        flag_value: the value bound to it (``False`` for both lanes).
        project_id: when not None, a ``project_id`` bind is added — the
            project-scoped probe variant.

    Returns:
        The bind dict (status + admission-state vocabulary + the flag
        bind + optionally ``project_id``).
    """
    from daemon.repositories.job_queue.models import AdmissionState
    from daemon.repositories.task.models import TaskStatus

    if not _TASK_IDLE_BIND_RE.match(flag_bind):
        raise ValueError(f"invalid flag_bind {flag_bind!r}")
    binds: dict[str, object] = {
        "status_running": TaskStatus.RUNNING.value,
        "status_paused": TaskStatus.PAUSED.value,
        "status_pending": TaskStatus.PENDING.value,
        "qi_queued": AdmissionState.QUEUED.value,
        "qi_done": AdmissionState.DONE.value,
        "qi_dead": AdmissionState.DEAD.value,
        flag_bind[1:]: flag_value,
    }
    if project_id is not None:
        binds["project_id"] = project_id
    return binds


# ── Recency-bounded witness bodies ───────────────────────────────────────

#: Select list for the recency-bounded JOB witnesses. A module-private
#: literal — no external input ever reaches this string (no injection
#: surface).
_IDLE_JOB_WITNESS_SELECT: Final[str] = (
    " j.job_id AS job_id,"
    " j.created_at AS created_at,"
    " j.admission_state AS admission_state,"
    " j.job_type AS job_type,"
    " j.instance_id AS instance_id,"
    " i.status AS instance_status"
)

#: Recency-bounded JOB witness body — BACKGROUND scope (the background
#: queue's own lane is excluded so it cannot block itself; the Fix-2B
#: deadlock carve-out is preserved VERBATIM: a ``queued`` job row whose
#: linked Task is still ``pending`` is UNCLAIMABLE and must not hold the
#: gate).
#:
#: The busy-set disjunction is the SAME shared clause composition the
#: unbounded background body uses (:data:`_BACKGROUND_BUSY_DISJUNCTION`) —
#: the legacy clause (queued/active job row whose instance is absent or
#: non-terminal) OR the post-Fix-B settled-mirror clause (``message`` /
#: ``done`` whose instance is non-terminal).
IDLE_JOB_WITNESS_BODY_BACKGROUND: Final[str] = (
    "SELECT" + _IDLE_JOB_WITNESS_SELECT +
    " FROM job_queue_items j"
    " LEFT JOIN job_queues q ON j.queue_id = q.queue_id"
    " LEFT JOIN instances i ON j.instance_id = i.instance_id"
    " LEFT JOIN task t ON t.work_id = j.job_id"
    " WHERE j.deleted_at IS NULL"
    " AND (q.queue_type IS NULL"
    "      OR q.queue_type NOT IN :excluded_queue_types)"
    " AND " + _BACKGROUND_BUSY_DISJUNCTION
    + " AND (j.admission_state != 'queued'"
    "      OR t.status IS NULL"
    "      OR t.status != 'pending')"
    " LIMIT :witness_limit"
)

#: Recency-bounded JOB witness body — MAINTENANCE scope (ANY queue type:
#: the maintenance sweeps contend with the whole nest, so the background
#: lane's own rows count as activity too — exactly as the pre-2026-11-24
#: maintenance probe did via ``list_all_pending`` + ``find_processing_jobs``).
#:
#: No Fix-2B carve-out here: the maintenance probe never had one (a queued
#: job row IS pending work for a sweep to defer behind).
IDLE_JOB_WITNESS_BODY_ALL_QUEUES: Final[str] = (
    "SELECT" + _IDLE_JOB_WITNESS_SELECT +
    " FROM job_queue_items j"
    " LEFT JOIN instances i ON j.instance_id = i.instance_id"
    " WHERE j.deleted_at IS NULL"
    " AND ( (j.admission_state IN ('queued', 'active')"
    "        AND (j.instance_id IS NULL"
    "             OR i.status NOT IN :terminal_statuses))"
    "       OR (j.job_type = 'message'"
    "           AND j.admission_state = 'done'"
    "           AND j.instance_id IS NOT NULL"
    "           AND i.status NOT IN :terminal_statuses) )"
    " LIMIT :witness_limit"
)

#: Select list for the recency-bounded TASK witnesses.
_IDLE_TASK_WITNESS_SELECT: Final[str] = (
    " t.work_id AS work_id,"
    " t.created_at AS created_at,"
    " t.status AS status,"
    " t.instance_id AS instance_id,"
    " i.status AS instance_status"
)

#: Recency-bounded TASK witness body — BACKGROUND scope.
#:
#: The shape is the mirror of ``TaskRepository.has_active_non_background_work``:
#: a RUNNING/PAUSED non-background task, or a PENDING non-background task
#: whose linked JobItem is NOT still ``queued`` (the Fix-2A deadlock
#: exclusion — a PENDING task whose JobItem is still queued is UNCLAIMABLE
#: and must not hold the gate), with the Phase-2 defensive exclusion of
#: tasks whose linked JobItem is already terminal (``done``/``dead``).
#:
#: DERIVED from the shared task-side predicate
#: (:func:`task_idle_witness_body`) — the SAME definition the atomic claim
#: path and the standalone probes consume — so the recency-bounded witness
#: body cannot drift from the gate it mirrors either.
#:
#: The ``instances`` join is an INNER join (a task with no instance row is
#: not a witness) — identical to the task repository's predicate.
IDLE_TASK_WITNESS_BODY_BACKGROUND: Final[str] = (
    "SELECT" + _IDLE_TASK_WITNESS_SELECT
    + task_idle_witness_body(
        task_alias="t",
        instance_alias="i",
        flag_column="is_background",
        flag_bind=":is_background_false",
    )
    + " LIMIT :witness_limit"
)

#: Recency-bounded TASK witness body — MAINTENANCE scope.
#:
#: The mirror of ``TaskRepository.has_active_non_deferred_work`` (system-wide
#: probe): the DEFER flag is what the maintenance probe excludes (a
#: deferred task is not contention for the sweeps), and the same Fix-2A +
#: Phase-2 defensive exclusions apply. DERIVED from the same shared
#: definition as the BACKGROUND body above.
IDLE_TASK_WITNESS_BODY_ALL_QUEUES: Final[str] = (
    "SELECT" + _IDLE_TASK_WITNESS_SELECT
    + task_idle_witness_body(
        task_alias="t",
        instance_alias="i",
        flag_column="is_deferred",
        flag_bind=":is_deferred_false",
    )
    + " LIMIT :witness_limit"
)


def _declare_idle_witness_binds(body: str) -> TextClause:
    """Attach the bindparams shared by the recency-bounded JOB bodies.

    The ALL-QUEUES (maintenance) body has no queue filter, so it does not
    declare ``:excluded_queue_types`` — declaring an unused bindparam would
    make it REQUIRED at execution time.
    """
    return text(body).bindparams(
        bindparam("terminal_statuses", expanding=True),
        bindparam("witness_limit"),
    )


def _declare_idle_witness_binds_background(body: str) -> TextClause:
    """Like :func:`_declare_idle_witness_binds` plus the queue exclusion."""
    return text(body).bindparams(
        bindparam("terminal_statuses", expanding=True),
        bindparam("excluded_queue_types", expanding=True),
        bindparam("witness_limit"),
    )


def _declare_idle_task_witness_binds(body: str) -> TextClause:
    """Attach the bindparams shared by the recency-bounded TASK bodies."""
    return text(body).bindparams(
        bindparam("witness_limit"),
        bindparam("status_running"),
        bindparam("status_paused"),
        bindparam("status_pending"),
        bindparam("qi_queued"),
        bindparam("qi_done"),
        bindparam("qi_dead"),
    )


def idle_job_witness_statement_background() -> TextClause:
    """Recency-bounded JOB witnesses — BACKGROUND scope."""
    return _declare_idle_witness_binds_background(IDLE_JOB_WITNESS_BODY_BACKGROUND)


def idle_job_witness_binds_background() -> dict[str, object]:
    """Bind values for :func:`idle_job_witness_statement_background`."""
    return {
        "terminal_statuses": list(JOB_TERMINAL_STATUSES),
        "excluded_queue_types": list(BACKGROUND_EXCLUDED_QUEUE_TYPES),
        "witness_limit": IDLE_WITNESS_LIMIT + 1,
    }


def idle_job_witness_statement_all_queues() -> TextClause:
    """Recency-bounded JOB witnesses — MAINTENANCE scope (any queue)."""
    return _declare_idle_witness_binds(IDLE_JOB_WITNESS_BODY_ALL_QUEUES)


def idle_job_witness_binds_all_queues() -> dict[str, object]:
    """Bind values for :func:`idle_job_witness_statement_all_queues`."""
    return {
        "terminal_statuses": list(JOB_TERMINAL_STATUSES),
        "witness_limit": IDLE_WITNESS_LIMIT + 1,
    }


def idle_task_witness_statement_background() -> TextClause:
    """Recency-bounded TASK witnesses — BACKGROUND scope."""
    return _declare_idle_task_witness_binds(IDLE_TASK_WITNESS_BODY_BACKGROUND)


def idle_task_witness_binds_background() -> dict[str, object]:
    """Bind values for :func:`idle_task_witness_statement_background`.

    The status / admission vocabulary is taken from the SHARED
    :func:`task_idle_witness_binds` helper (canonical enums), so the
    recency-bounded witness binds cannot drift from the claim path's
    gate binds.
    """
    binds = task_idle_witness_binds(
        flag_bind=":is_background_false",
        flag_value=False,
    )
    binds["witness_limit"] = IDLE_WITNESS_LIMIT + 1
    return binds


def idle_task_witness_statement_all_queues() -> TextClause:
    """Recency-bounded TASK witnesses — MAINTENANCE scope."""
    return _declare_idle_task_witness_binds(IDLE_TASK_WITNESS_BODY_ALL_QUEUES)


def idle_task_witness_binds_all_queues() -> dict[str, object]:
    """Bind values for :func:`idle_task_witness_statement_all_queues`.

    Same SHARED vocabulary helper as the BACKGROUND variant (canonical
    enums, not hand-written literals).
    """
    binds = task_idle_witness_binds(
        flag_bind=":is_deferred_false",
        flag_value=False,
    )
    binds["witness_limit"] = IDLE_WITNESS_LIMIT + 1
    return binds
