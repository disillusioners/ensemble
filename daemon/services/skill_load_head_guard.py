"""SEAM 2 — the EXPLICIT-LOAD STALE-BODY GUARD (WARN MODE).

WHAT THIS MODULE IS
-------------------
A REPORT-ONLY observer for the EXPLICIT skill-load path (the
``<meta>`` / ``load_skill`` carrier). It answers exactly one
question, every time an explicit load resolves a body:

    "is the body I am about to serve the SCOPE-LOCAL SERVABLE HEAD
     of this skill name?"

It ANSWERS — it never acts. It never refuses a load, never raises
into the load path, never writes to the store, and never mutates the
row it observes. The one thing it does is emit an operator-visible
``logger.warning`` line with a stable ``event`` name, and bump an
in-process counter.

THE DEFECT THIS OBSERVES
-------------------------
The explicit-load carrier (``SkillInjectionService.inject_explicit_skill``)
resolves a skill BY NAME and — through
``SkillCloneService.clone_on_miss_sync`` — pins ``generation=0``:
the resolved row is the ``generation=0`` clone whatever its lifecycle
state. When a name has EVOLVED (a higher generation carrying a newer
body), the explicit path keeps serving the ``generation=0`` body and
nothing in the serving path says so. The agent reads an out-of-date
policy as if it were current (anomaly ``a119fba9``).

THE COMPARISON BASE — SCOPE-LOCAL SERVABLE HEAD
-----------------------------------------------
The reference body is the **SCOPE-LOCAL SERVABLE HEAD**: the row with
the MAXIMUM ``generation`` among the rows that carry the SAME
``(project_id, name)`` AND pass the ONE servable predicate
(:func:`daemon.repositories.skill.repository.is_servable_skill`).

TWO TRAPS THIS BASE IS BUILT TO AVOID

1. **CROSS-SCOPE (the 94-family trap).** The head is resolved from the
   rows of ONE ``(project_id, name)`` family — never from a
   cross-scope lister. ``skills.name`` is NON-UNIQUE by design (one
   ``generation=0`` clone per project; the constraint is
   ``uq_skills_project_name_gen = UNIQUE(project_id, name, generation)``),
   so a "head" taken from another scope is a DIFFERENT PROJECT'S
   skill, not a newer revision of this one. ``resolve_head_for_name``
   (the auto-load guard's base) is CROSS-SCOPE by construction; it is
   deliberately NOT reused here. The scope check below is enforced
   DEFENSIVELY as well, so a cross-scope head can never be reported
   even if the row source changes.

2. **SERVABLE, NOT MAX (the 6-family trap).** The head is the maximum
   generation among the SERVABLE rows. In six families the highest
   in-scope generation is NOT servable while a lower servable sibling
   is the one actually served — ``max(generation)`` would report those
   as mismatches when they are correct. Selecting among the servable
   rows only is what makes the verdict right.

THE COMPARISON IS BY GENERATION *AND* BODY DIGEST
-------------------------------------------------
A mismatch is:

* a **different generation** (``generation_mismatch``), OR
* the **same generation but a different body digest**
  (``digest_mismatch``).

The first shape is what the DB can produce (one row per generation,
by the unique constraint) and it is the shape the version channel is
BLIND to when the two rows carry the SAME ``version:``:
``compare_versions("1.2.0", "1.2.0") >= 0`` ⇒
``reason="not_behind_head"`` ⇒ SILENT, while the body is a fraction
of the head's. 32 of the 37 measured real mismatches carry NO
parseable ``version:`` frontmatter at all — invisible to ANY
version-based resolver. The digest comparison is therefore mandatory,
not a refinement: it is the backstop that reports a body difference
the version channel cannot see.

TWO CONDITIONS THAT ARE NEVER REPORTED AS STALENESS

* ``head_unresolvable`` — no scope-local servable head could be
  established (no servable sibling candidate, or the lookup failed).
  A corpus fact, not a mismatch.
* ``unversioned`` — the served body carries no parseable ``version:``
  frontmatter (512 of 676 served bodies — 75.7%). A corpus fact, not
  a mismatch by itself; it is surfaced as its own FIELD on the report
  (``served_unversioned``) so a reader can see that the version
  channel was unavailable for this verdict.

THE DESTRUCTIVE-CAPABILITY REGISTRY — CLASS-LEVEL, NOT PROSE
--------------------------------------------------------------
The destructive classification is NOT a hand-maintained prose list of
skill names. It is anchored to the CLASS-LEVEL REGISTRY THAT ALREADY
EXISTS IN CODE:

``scripts/maintenance/disk_class_budget.py``
    * ``:317`` ``BUDGET_TABLE`` — one ``BudgetEntry`` per disk class.
    * ``:253`` ``BudgetEntry`` — ``class_key`` / ``measured_bytes`` /
      ``byte_budget`` / ``measured_label`` / ``guard`` / ``needs`` /
      ``provenance`` / ``executability``.
    * ``:220`` ``EXECUTABLE_NOW``, ``:222`` ``NEEDS_ONE_TIME_STEP``,
      ``:223`` ``NOT_EXECUTABLE`` — the CLOSED executability
      vocabulary; ``:223`` ``VALID_EXECUTABILITIES``; ``:507``
      ``CLASS_KEYS``; ``:513`` ``entry_for()``.
    * ``:194`` ``NO_OWNERSHIP_CLASSES`` — the three class keys
      ``{"journald-vacuum-keep-1GiB", "user-caches",
      "tmp-first-level-unattended"}`` (the classes with no
      lane-ownership concept; ``tmp-first-level-unattended`` is the
      ONE scoped exception, ``:35``).
    * ``:35`` / ``:188`` — the scoped-exception prose: ``/tmp`` ONLY,
      never generalised to ``/home``, ``/var`` or the worktree forest.

``scripts/maintenance/disk_class_tmp_unattended.py``
    * ``:190`` ``CLASS_KEY = "tmp-first-level-unattended"`` — the
      companion janitor for that class; ``:748`` the default dry-run.

WHAT IS MISSING — AND IS MINE TO ADD
-------------------------------------
The class registry does NOT know which SKILL acts on which class:
``skills`` carries no destructiveness metadata column (21 columns,
none relevant) and no schedule row names a skill. The map
:data:`DESTRUCTIVE_SKILL_CLASS_EXECUTES` /
:data:`DESTRUCTIVE_SKILL_CLASS_DELEGATING` is that missing piece —
explicit, auditable, and SMALL, with every entry's source named in
the comment beside it.

The class registry is READ, NEVER COPIED. The executability of a
mapped class is resolved at runtime from
``scripts/maintenance/disk_class_budget.py`` itself
(:func:`load_disk_class_registry`), which is a LAZY, CACHED,
FAIL-SOFT read: when the registry cannot be reached, the report says
``unresolved-by-seam`` rather than inventing a value. No class
constant is re-declared in this module.

THE HIERARCHY PROBLEM IS REPORTED, NOT PAPERED OVER
----------------------------------------------------
``daemon/`` importing ``scripts/maintenance/`` is a LAYERING
violation: ``scripts/`` is not a Python package (no ``__init__.py``),
so the import resolves only as a NAMESPACE package, and the registry
file lives OUTSIDE the ``daemon`` package in the install layout.
The house precedent for resolving a sibling script tree from the
daemon is ``daemon/tools/upgrade_tools.py:2337``
(``Path(__file__).resolve().parents[2] / "scripts" / "upgrade"``) —
the same resolution this module uses. The PROPOSED MINIMAL SEAM is to
extract the class table into a dependency-free module that BOTH the
script and the daemon import, so the class keys stop being reachable
through two unrelated import paths. Until that lands, this module
keeps the seam EXPLICIT: a missing registry is reported as
``unresolved-by-seam``, never as a guess.

THE CLASSIFICATION IS MOSTLY MISSING, AND THAT IS THE POINT
------------------------------------------------------------
**462 of 676 served bodies (68%) carry NO destructiveness
classification at all.** That is exactly why WARN is the default and
REFUSE is the exception here: a registry that covered 68% of the
corpus could not be trusted to refuse, but a registry that named the
destructive families could still tell an operator WHICH reports
matter most.

THE COUNTER-EVIDENCE — WHY THE MAP IS EXPLICIT AND SMALL
---------------------------------------------------------
A NAME/PROSE MATCH IS NOT A CLASSIFICATION. The blast-radius leg of
the census found six regex-only "destructive" hits that are FALSE
POSITIVES — ``code-refactor`` ("remove duplication"),
``health-check`` ("read-only diagnostic" — the body says "I never
mutate state"), ``opendesign.generate-pipeline``
("regenerate-on-truncation"), and three more. That is exactly why
the map below is EXPLICIT and SMALL, and why the UNCLASSIFIED group
is reported rather than adjudicated.

HARD FENCES
-----------
* The guard NEVER raises out of the injection seam. Any internal
  failure degrades to a logged note and an ``error`` outcome.
* The guard NEVER changes which row is served, never blocks a load,
  never writes to the store, and never mutates the observed row.
* The guard NEVER compares across project scopes.
* The guard NEVER elects a non-servable row as the reference body.
* The guard NEVER refuses — not even for a destructive class.
"""

from __future__ import annotations

import hashlib
import importlib
import importlib.util
import logging
import threading
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from ..repositories.skill.repository import is_servable_skill
from .skill_deactivation_manifest import is_excluded_from_injection
from .skill_lineage_head import parse_frontmatter_version

logger = logging.getLogger(__name__)


# ================================================================
# OUTCOME VOCABULARY — the closed set of verdicts
# ================================================================

#: The served body IS the scope-local servable head. Nothing to say.
OUTCOME_MATCH: str = "match"

#: The served body is NOT the scope-local servable head. The only
#: outcome that is a staleness verdict.
OUTCOME_MISMATCH: str = "mismatch"

#: No scope-local servable head could be established. NOT a mismatch.
OUTCOME_HEAD_UNRESOLVABLE: str = "head_unresolvable"

#: The served row and the head row are two arms of the SAME A/B group:
#: the difference is a deliberate experiment allocation, not staleness.
OUTCOME_AB_ARM_ALLOCATION: str = "ab_arm_allocation"

#: Same generation and same body digest, different row id (a re-clone
#: of an identical body). NOT a mismatch.
OUTCOME_BODY_IDENTICAL: str = "body_identical"

#: The guard's own machinery failed. The load is unaffected.
OUTCOME_ERROR: str = "error"

#: Mismatch kinds (the ``mismatch_kind`` field).
MISMATCH_GENERATION: str = "generation_mismatch"
MISMATCH_DIGEST: str = "digest_mismatch"


# ================================================================
# LOAD CLASSES — which explicit-load shape was observed
# ================================================================

#: The body came from the ``skills`` TABLE (the DB-resolved class).
LOAD_CLASS_DB_ROW: str = "db_row"

#: The body came from a ``pf:<ns>:<name>`` FILE-CANON address.
LOAD_CLASS_PF_FILE_CANON: str = "pf_file_canon"

#: The body came from the bare-name FILE-SOURCE lookup.
LOAD_CLASS_FILE_SOURCE: str = "file_source"


# ================================================================
# THE CLASS REGISTRY — READ, NEVER COPIED
# ================================================================

#: The registry file, relative to the tree root. The house precedent
#: for this resolution is ``daemon/tools/upgrade_tools.py:2337``.
_CLASS_REGISTRY_RELATIVE: tuple[str, ...] = (
    "scripts",
    "maintenance",
    "disk_class_budget.py",
)

#: The executability reported when the class registry cannot be
#: reached. NOT a value and NOT a guess — the seam is unresolved.
EXECUTABILITY_UNRESOLVED_BY_SEAM: str = "unresolved-by-seam"

#: The executability reported when the registry IS reachable but the
#: class key is not in its table — a factual statement about the
#: registry, not an invented class.
EXECUTABILITY_NOT_IN_REGISTRY: str = "not-in-registry"

_class_registry_cache: Optional[dict[str, str]] = None
_class_registry_loaded: bool = False
_registry_lock = threading.Lock()


def _resolve_class_registry_path() -> Optional[Path]:
    """The class-registry file, resolved the way the daemon resolves
    sibling script trees (``upgrade_tools.py:2337``)."""
    try:
        root = Path(__file__).resolve().parents[2]
    except (IndexError, OSError):
        return None
    try:
        candidate = root.joinpath(*_CLASS_REGISTRY_RELATIVE)
        if candidate.is_file():
            return candidate
    except OSError:
        return None
    return None


def _import_class_registry_module() -> Optional[Any]:
    """Import the class registry module — NEVER raises.

    Two routes, in order: the path route (works in the repo AND in
    the install layout, where ``<release>/scripts/maintenance/`` sits
    beside the ``daemon`` package) and the namespace-package route
    (``scripts`` has no ``__init__.py``, so it resolves as a namespace
    package when the tree root is on ``sys.path``).
    """
    path = _resolve_class_registry_path()
    if path is not None:
        try:
            spec = importlib.util.spec_from_file_location(
                "_ensemble_disk_class_budget", path
            )
            if spec is not None and spec.loader is not None:
                module = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(module)
                return module
        except Exception:  # noqa: BLE001 — the seam degrades, never raises
            pass
    try:
        return importlib.import_module("scripts.maintenance.disk_class_budget")
    except Exception:  # noqa: BLE001 — the seam degrades, never raises
        return None


def load_disk_class_registry() -> Optional[dict[str, str]]:
    """``{class_key: executability}`` read from the class registry.

    LAZY (the first destructive report pays for it), CACHED, and
    FAIL-SOFT: ``None`` means the registry could not be reached, and
    every caller reports that as ``unresolved-by-seam`` rather than
    inventing a value. No class constant is re-declared here — this
    function READS the registry that already owns them.
    """
    global _class_registry_cache, _class_registry_loaded
    with _registry_lock:
        if _class_registry_loaded:
            return _class_registry_cache
    registry: Optional[dict[str, str]] = None
    try:
        module = _import_class_registry_module()
        table = getattr(module, "BUDGET_TABLE", None) or ()
        registry = {}
        for entry in table:
            class_key = str(getattr(entry, "class_key", "") or "")
            if not class_key:
                continue
            registry[class_key] = str(
                getattr(entry, "executability", "") or ""
            )
    except Exception:  # noqa: BLE001 — the seam degrades, never raises
        registry = None
    with _registry_lock:
        _class_registry_cache = registry
        _class_registry_loaded = True
    return registry


def class_executability(class_key: str) -> str:
    """The executability of a class, read from the class registry.

    Returns the registry's own vocabulary (``executable-now`` /
    ``needs-one-time-step`` / ``not-executable``), or:

    * ``unresolved-by-seam`` — the registry could not be reached;
    * ``not-in-registry`` — the registry WAS reached and the class key
      is not in its table (a fact about the registry, not a guess).
    """
    if not class_key:
        return EXECUTABILITY_UNRESOLVED_BY_SEAM
    registry = load_disk_class_registry()
    if registry is None:
        return EXECUTABILITY_UNRESOLVED_BY_SEAM
    value = registry.get(class_key)
    if value is None:
        return EXECUTABILITY_NOT_IN_REGISTRY
    return value


# ================================================================
# THE SKILL → DESTRUCTIVE-CLASS MAP (the missing piece)
# ================================================================

#: The project scopes in which the destructive families were measured
#: live (2026-12-23 census). The CLASS ASSIGNMENT is the same in both
#: scopes, so one entry per skill covers them both.
DESTRUCTIVE_SCOPES: frozenset[str] = frozenset(
    {"83da04de", "71931ae0"}
)

#: EXECUTES (destructive) — the skill body performs the destructive
#: act itself. The value is the class_key (or class keys) in
#: ``scripts/maintenance/disk_class_budget.py``'s ``BUDGET_TABLE``.
#:
#: SOURCE (per entry):
#:
#: ``lane-disk-sweep`` → ``tmp-first-level-unattended``
#:     ``agents/maintenancer/skills-template/lane-disk-sweep.md:273``
#:     declares "**Class key:** `tmp-first-level-unattended`"; the
#:     companion janitor is ``scripts/maintenance/
#:     disk_class_tmp_unattended.py:190`` (``CLASS_KEY``). The class's
#:     guard is the 3-day age guard + the ordered fence set, with the
#:     "SCOPED OVERRIDE — /tmp ONLY" ruling (``disk_class_budget.py``
#:     class row, and the policy body class 3).
#:
#: ``worktree-reclaim`` → ``superseded-release-stage-trees``
#:     ``scripts/maintenance/disk_reclaim_eligibility.py:10`` names
#:     ``agents/giter/skills-template/worktree-reclaim.md`` as the
#:     prose source of the eligibility rule; that module owns the D4
#:     PROTECT CLASS and the unpushed-commits test, which are exactly
#:     the class row's guard ("D4 protect class (ABSOLUTE) + unpushed
#:     commits (verify per tree: clean/dirty, pushed/unpushed,
#:     held/unheld)"); ``scripts/maintenance/worktree_retire.py`` is
#:     the worktree auto-retirement instrument that ported the
#:     keep-by-ROLE model the class row's budget encodes.
DESTRUCTIVE_SKILL_CLASS_EXECUTES: dict[str, tuple[str, ...]] = {
    "lane-disk-sweep": ("tmp-first-level-unattended",),
    "worktree-reclaim": ("superseded-release-stage-trees",),
}

#: DELEGATING (destructive) — the skill body DECIDES; the destructive
#: act happens in another lane.
#:
#: SOURCE:
#:
#: ``resource-threshold-response`` → ``tmp-first-level-unattended`` +
#: ``superseded-release-stage-trees``
#:     This body IS the POLICY side of the class table (the class
#:     registry names it: ``disk_class_budget.py:13`` and
#:     ``:131`` ``DEFAULT_POLICY_PATH``); its class table (policy
#:     body lines 316-326) carries every class key and every
#:     executability token. Its own POINTERS section delegates the
#:     destructive acts: ``worktree-reclaim`` — "deletion authority"
#:     → ``superseded-release-stage-trees``; ``lane-disk-sweep`` —
#:     "deletes scratch; the fence is the authority" →
#:     ``tmp-first-level-unattended``.
DESTRUCTIVE_SKILL_CLASS_DELEGATING: dict[str, tuple[str, ...]] = {
    "resource-threshold-response": (
        "tmp-first-level-unattended",
        "superseded-release-stage-trees",
    ),
}

#: UNCLASSIFIED — pending adjudication. Destructive BY NAME, with no
#: ``skill-set.yaml`` declaration at the tip. These are REPORTED
#: distinctly and are NEVER placed in a refusal set.
#:
#: SOURCE: the 2026-12-23 census of the served skill corpus (the
#: destructive-by-name candidates with no declaration to adjudicate
#: them against).
#:
#: COUNTER-EVIDENCE (why this group stays a REPORT and is never
#: promoted to a refusal): the blast-radius leg of the same census
#: found SIX regex-only "destructive" hits that are FALSE POSITIVES
#: — ``code-refactor`` ("remove duplication"), ``health-check``
#: ("read-only diagnostic" — the body says "I never mutate state"),
#: ``opendesign.generate-pipeline`` ("regenerate-on-truncation") and
#: three more. A NAME/PROSE MATCH IS NOT A CLASSIFICATION: that is
#: why the map above is explicit and small, and why this group is
#: reported without adjudication.
DESTRUCTIVE_CAPABILITY_UNCLASSIFIED: frozenset[str] = frozenset(
    {
        "bounded-tmp-credential-sweep",
        "compute-only-reclaim-allowlist-lane",
        "evidence-preserving-scratch-prune-with-credential-sweep",
        "post-fold-residue-sweep",
        "read-only-seal-baseline-sweep",
        "retention-surface-audit-for-leaked-credentials",
        "bulk-tree-removal-registry-set-difference-proof",
        "bounded-semantic-branch-deletion-review",
        "branch-delete-safety-residual-metric",
        "git-object-content-retention-verification",
        "planning-artifact-final-gate-secrets-sweep",
        "Blueprint Anchor Verification Sweep",
        "Plan Missed-Items Data-Flow Sweep",
        "fold-ledger-regression-sweep-with-introduction-bisect",
        "reviewer-number-reconciliation-by-payload-shape-sweep",
        "ensure-core-await-sweep-ast",
        "Mechanism-removal counter-mutation and blind-spot matrix",
        "ab-partition-sweep-two-shot-signflip",
    }
)

#: UNKNOWN-WITH-IDIOMS — a skill that carries destructive-sounding
#: PROCEDURES but maps to NO class in the class registry. It is not
#: in the UNCLASSIFIED group either: it is not a disk class at all.
#:
#: SOURCE: ``install-opendesign`` is the capability resolver's
#: installer skill (``daemon/services/capability_resolver.py`` names
#: it as the installer for a missing capability); it carries the
#: install IDIOMS (node/nvm bootstrap, clone/build, durable run) and
#: no disk class. It is reported as unknown — NEVER refused, and
#: NEVER invented a class for.
DESTRUCTIVE_CAPABILITY_UNKNOWN_WITH_IDIOMS: frozenset[str] = frozenset(
    {"install-opendesign"}
)

#: The classification tokens carried by a report.
DESTRUCTIVE_CLASSIFICATION_EXECUTES: str = "executes"
DESTRUCTIVE_CLASSIFICATION_DELEGATING: str = "delegating"
DESTRUCTIVE_CLASSIFICATION_UNCLASSIFIED: str = "unclassified"
DESTRUCTIVE_CLASSIFICATION_UNKNOWN_WITH_IDIOMS: str = "unknown-with-idioms"

#: The PROTECTION MARKERS of a destructive skill: literal strings whose
#: presence in a body means the protection contract is intact. They are
#: checked by pure substring test against the SERVED body, so a body
#: that has lost its fence vocabulary reports the missing markers BY
#: NAME.
#:
#: SOURCE (per entry — every marker is present in the canonical body
#: named beside it, so a CANONICAL body reports ZERO missing markers):
#:
#: ``lane-disk-sweep``
#:     ``agents/maintenancer/skills-template/lane-disk-sweep.md`` —
#:     the ``disk_sweep_fence.sh`` clause vocabulary the skill body
#:     pins against the fence, plus its "registration fence" and
#:     "protected set" language, plus the class key it declares.
#: ``worktree-reclaim``
#:     ``agents/giter/skills-template/worktree-reclaim.md`` — the same
#:     fence clause vocabulary, plus the ``kind=worktree-reclaim``
#:     token the lane detector matches on.
#: ``resource-threshold-response``
#:     ``agents/ari/skills-template/resource-threshold-response.md`` —
#:     the two executor names it delegates to, plus the fence and the
#:     protected-set language.
DESTRUCTIVE_PROTECTION_MARKERS: dict[str, tuple[str, ...]] = {
    "lane-disk-sweep": (
        "tmp-first-level-unattended",
        "REFUSED_PROTECTED",
        "REFUSED_ENUMERATION_ERROR",
        "REFUSED_LINKED_WORKTREE",
        "REFUSED_REGISTERED_WORKTREE",
        "FENCE_OK",
        "disk_sweep_fence.sh",
        "registration fence",
        "protected set",
    ),
    "worktree-reclaim": (
        "REFUSED_PROTECTED",
        "REFUSED_ENUMERATION_ERROR",
        "REFUSED_LINKED_WORKTREE",
        "REFUSED_REGISTERED_WORKTREE",
        "FENCE_OK",
        "disk_sweep_fence.sh",
        "registration fence",
        "protected set",
        "kind=worktree-reclaim",
    ),
    "resource-threshold-response": (
        "lane-disk-sweep",
        "worktree-reclaim",
        "fence",
        "protected",
    ),
}


# ================================================================
# THE COUNTER — house pattern (lock-guarded total, never raises)
# ================================================================

#: The counter name — an explicit load served a body that is NOT the
#: scope-local servable head.
SKILL_EXPLICIT_LOAD_HEAD_MISMATCH_TOTAL: str = (
    "skill_explicit_load_head_mismatch_total"
)

_total_head_mismatch: int = 0
_lock = threading.Lock()


def record_head_mismatch(
    *,
    skill_id: Optional[str] = None,
    skill_name: Optional[str] = None,
    reason: Optional[str] = None,
) -> int:
    """Record one explicit load that served a non-head body.

    Never raises — observability must never break the injection path.
    """
    global _total_head_mismatch
    try:
        with _lock:
            _total_head_mismatch += 1
            new_total = _total_head_mismatch
    except Exception:  # pragma: no cover — belt and braces
        return 0
    try:
        logger.info(
            "%s=%d skill_id=%s skill_name=%s reason=%s",
            SKILL_EXPLICIT_LOAD_HEAD_MISMATCH_TOTAL,
            new_total,
            (skill_id or "-")[:8],
            skill_name or "-",
            reason or "-",
        )
    except Exception:  # pragma: no cover — belt and braces
        pass
    return new_total


def get_head_mismatch_total() -> int:
    """Current tripwire total (test / observability read)."""
    with _lock:
        return _total_head_mismatch


def reset_head_mismatch_total() -> None:
    """Reset the tripwire total (test-only helper)."""
    global _total_head_mismatch
    with _lock:
        _total_head_mismatch = 0


# ================================================================
# THE REPORT — what the guard saw
# ================================================================


@dataclass(frozen=True)
class ScopeLocalHead:
    """The scope-local servable head of one ``(project_id, name)`` family.

    Attributes:
        skill_id: The head row's primary key.
        name: The skill name.
        project_id: The head row's OWNING SCOPE — always equal to the
            scope the head was resolved in (the cross-scope guard
            refuses any other value).
        generation: The head row's generation number.
        version: The head body's parseable ``version:`` frontmatter
            value, or ``None`` when the body carries none.
        digest: sha256 of the head body.
        ab_test_group: The head row's A/B group (``""`` when none).
    """

    skill_id: str
    name: str
    project_id: Optional[str]
    generation: int
    version: Optional[str]
    digest: str
    ab_test_group: str = ""


@dataclass(frozen=True)
class HeadGuardReport:
    """What the guard observed on ONE explicit load.

    Attributes:
        outcome: One of the ``OUTCOME_*`` constants.
        mismatch_kind: ``generation_mismatch`` / ``digest_mismatch``
            when the outcome is a mismatch, else ``None``.
        skill_name: The bare skill name (the ``pf:<ns>:`` prefix is
            stripped — a namespace is not part of the family's key).
        load_class: Which explicit-load shape was observed.
        scope_project_id: The scope the comparison was made IN.
        served_skill_id: The served body's id (a DB uuid, or a
            ``pf-<sha16>`` pseudo-id for a file canon).
        served_version: The served body's parseable ``version:``, or
            ``None``.
        served_generation: The served body's generation.
        served_digest: sha256 of the served body.
        served_unversioned: True when the served body carries NO
            parseable ``version:`` frontmatter — a corpus fact, NOT a
            mismatch by itself.
        head_skill_id: The head row's id, or ``None`` when no head
            could be established.
        head_version: The head body's parseable ``version:``, or
            ``None``.
        head_generation: The head row's generation, or ``None``.
        head_digest: sha256 of the head body, or ``None``.
        head_project_id: THE HEAD'S SCOPE — reported on EVERY mismatch
            line so a cross-scope head can never be mistaken for an
            in-scope one.
        generation_delta: ``head_generation - served_generation``
            (``None`` when there is no head).
        digest_match: True/False when both digests are known, else
            ``None``.
        destructive_classification: ``executes`` / ``delegating`` /
            ``unclassified`` / ``unknown-with-idioms`` / ``None``.
        class_keys: The destructive class keys the skill maps to (the
            skill → class map; empty when the skill maps to none).
        executabilities: The executability of each mapped class key,
            read from the class registry (``unresolved-by-seam`` when
            the registry could not be reached).
        missing_protection_markers: The protection markers the served
            body does NOT carry (destructive-capability skills only).
        ab_arm_allocation: True when the served row and the head row
            are two arms of the SAME A/B group — a deliberate
            experiment allocation, never reported as staleness.
        detail: A short human-readable note (never a body excerpt).
    """

    outcome: str
    mismatch_kind: Optional[str] = None
    skill_name: str = ""
    load_class: str = ""
    scope_project_id: Optional[str] = None
    served_skill_id: Optional[str] = None
    served_version: Optional[str] = None
    served_generation: Optional[int] = None
    served_digest: Optional[str] = None
    served_unversioned: bool = False
    head_skill_id: Optional[str] = None
    head_version: Optional[str] = None
    head_generation: Optional[int] = None
    head_digest: Optional[str] = None
    head_project_id: Optional[str] = None
    generation_delta: Optional[int] = None
    digest_match: Optional[bool] = None
    destructive_classification: Optional[str] = None
    class_keys: tuple[str, ...] = field(default=())
    executabilities: tuple[str, ...] = field(default=())
    missing_protection_markers: tuple[str, ...] = field(default=())
    ab_arm_allocation: bool = False
    detail: str = ""


# ================================================================
# PURE HELPERS
# ================================================================


def body_digest(content: Any) -> str:
    """sha256 of a skill body — the digest the comparison is made on.

    The digest is over the RAW body bytes (the same string the formatter
    renders), so it is independent of the frontmatter's parseability:
    an unversioned body still has a stable digest.
    """
    text = content if isinstance(content, str) else ""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _as_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _as_text(value: Any) -> str:
    return str(value) if value is not None else ""


def bare_skill_name(skill_name: Any) -> str:
    """The BARE family key of a skill name.

    A ``pf:<namespace>:<name>`` address names a FILE canon whose family
    key is the bare ``<name>`` — the namespace is a file-path
    component, not part of the ``skills`` family key. Every DB lookup
    for the head uses THIS value.
    """
    text = _as_text(skill_name)
    if text.startswith("pf:"):
        rest = text[len("pf:"):]
        if rest.count(":") == 1:
            _namespace, _sep, name = rest.partition(":")
            if name.strip():
                return name.strip()
    return text


def _served_version(served: Any, content: Any) -> Optional[str]:
    """The version of a served body — frontmatter first, then the attribute.

    A DB row carries its version in the body's frontmatter; a file canon
    carries it in its manifest (``ProjectFileSkill.version``). Both are
    read; neither is required.
    """
    version = parse_frontmatter_version(content)
    if version:
        return version
    attribute = getattr(served, "version", None)
    if isinstance(attribute, str) and attribute.strip():
        return attribute.strip()
    return None


def _head_beats(
    candidate: tuple[int, str, str],
    incumbent: tuple[int, str, str],
) -> bool:
    """True when ``candidate`` outranks ``incumbent`` as the family head.

    ``generation`` DESC, then ``created_at`` DESC, then ``id`` ASC — the
    deterministic tie-break the repository's own ``list_by_name``
    ordering uses, so the head is the SAME row whichever way the rows
    arrive.
    """
    if candidate[0] != incumbent[0]:
        return candidate[0] > incumbent[0]
    if candidate[1] != incumbent[1]:
        return candidate[1] > incumbent[1]
    return candidate[2] < incumbent[2]


def resolve_scope_local_servable_head(
    rows: Any,
    *,
    project_id: Optional[str],
    name: str,
) -> Optional[ScopeLocalHead]:
    """The SCOPE-LOCAL SERVABLE HEAD of ``(project_id, name)``.

    Args:
        rows: The candidate rows — the rows of ONE ``(project_id,
            name)`` family. Any order; the resolution is deterministic
            regardless of the order the rows arrive in.
        project_id: The scope the head must live in. A row whose own
            ``project_id`` differs is NEVER a candidate — this is the
            cross-scope immunity, enforced structurally AND defensively.
        name: The bare family key.

    Returns:
        The :class:`ScopeLocalHead`, or ``None`` when no row in scope
        is servable (the ``head_unresolvable`` case).
    """
    best_row: Any = None
    best_key: Optional[tuple[int, str, str]] = None

    for row in rows or ():
        if row is None:
            continue
        row_name = _as_text(getattr(row, "name", ""))
        if row_name != name:
            continue
        # CROSS-SCOPE IMMUNITY — structural. The head must live in the
        # SAME scope as the served body; another project's row is a
        # different project's skill, never a newer revision.
        if getattr(row, "project_id", None) != project_id:
            continue
        # SERVABLE, NOT MAX — only a servable row may be the head. In
        # six families the highest in-scope generation is not servable
        # while a lower servable sibling is the one served.
        if not is_servable_skill(row):
            continue
        # A DECLARED-DISPOSITION row is a tooling artifact, not a skill
        # body: it is never injected, so it can never be the reference
        # body either.
        if is_excluded_from_injection(row):
            continue
        key = (
            _as_int(getattr(row, "generation", 0)),
            _as_text(getattr(row, "created_at", "")),
            _as_text(getattr(row, "id", "")),
        )
        if best_key is None or _head_beats(key, best_key):
            best_row = row
            best_key = key

    if best_row is None or best_key is None:
        return None

    content = getattr(best_row, "content", None)
    return ScopeLocalHead(
        skill_id=_as_text(getattr(best_row, "id", "")),
        name=_as_text(getattr(best_row, "name", "")),
        project_id=getattr(best_row, "project_id", None),
        generation=best_key[0],
        version=_served_version(best_row, content),
        digest=body_digest(content),
        ab_test_group=_as_text(getattr(best_row, "ab_test_group", "")),
    )


def classify_destructive_capability(name: Any) -> Optional[str]:
    """The destructive-capability classification of a skill name.

    Returns ``"executes"``, ``"delegating"``, ``"unclassified"``,
    ``"unknown-with-idioms"`` or ``None``. The classification comes from
    the EXPLICIT registries in this module — never inferred from the
    body text at runtime.
    """
    text = _as_text(name)
    if text in DESTRUCTIVE_SKILL_CLASS_EXECUTES:
        return DESTRUCTIVE_CLASSIFICATION_EXECUTES
    if text in DESTRUCTIVE_SKILL_CLASS_DELEGATING:
        return DESTRUCTIVE_CLASSIFICATION_DELEGATING
    if text in DESTRUCTIVE_CAPABILITY_UNCLASSIFIED:
        return DESTRUCTIVE_CLASSIFICATION_UNCLASSIFIED
    if text in DESTRUCTIVE_CAPABILITY_UNKNOWN_WITH_IDIOMS:
        return DESTRUCTIVE_CLASSIFICATION_UNKNOWN_WITH_IDIOMS
    return None


def destructive_class_keys(name: Any) -> tuple[str, ...]:
    """The destructive class keys a skill maps to (the skill → class map).

    Empty when the skill maps to no class — including the UNCLASSIFIED
    and UNKNOWN-WITH-IDIOMS families, which have NO class key by
    construction.
    """
    text = _as_text(name)
    keys = DESTRUCTIVE_SKILL_CLASS_EXECUTES.get(text) or ()
    if keys:
        return keys
    return DESTRUCTIVE_SKILL_CLASS_DELEGATING.get(text) or ()


def missing_protection_markers(name: Any, content: Any) -> tuple[str, ...]:
    """The protection markers a destructive body does NOT carry.

    Pure substring test against the served body. A body that has lost
    its fence vocabulary (the exact shape a stale body has) reports the
    missing markers BY NAME, so an operator sees which protection the
    served copy is missing rather than only that it differs.
    """
    markers = DESTRUCTIVE_PROTECTION_MARKERS.get(_as_text(name)) or ()
    if not markers:
        return ()
    body = content if isinstance(content, str) else ""
    return tuple(marker for marker in markers if marker not in body)


# ================================================================
# THE COMPARISON
# ================================================================


def compare_served_to_head(
    *,
    served: Any,
    head: Optional[ScopeLocalHead],
    skill_name: str,
    project_id: Optional[str],
    load_class: str,
) -> HeadGuardReport:
    """Compare the SERVED body against the scope-local servable head.

    No store access, no logging. The verdict is a
    :class:`HeadGuardReport`; the caller decides what to do with it (the
    seam only reports). The ONE external read is the CACHED, FAIL-SOFT
    class-registry lookup behind the executability values — it never
    raises and never blocks.
    """
    content = getattr(served, "content", None)
    served_id = _as_text(getattr(served, "id", "")) or None
    served_generation = _as_int(getattr(served, "generation", 0))
    served_digest = body_digest(content)
    served_version = _served_version(served, content)
    classification = classify_destructive_capability(skill_name)
    class_keys = destructive_class_keys(skill_name)
    executabilities = tuple(class_executability(key) for key in class_keys)
    missing_markers = (
        missing_protection_markers(skill_name, content)
        if classification
        in (
            DESTRUCTIVE_CLASSIFICATION_EXECUTES,
            DESTRUCTIVE_CLASSIFICATION_DELEGATING,
        )
        else ()
    )

    common = dict(
        skill_name=skill_name,
        load_class=load_class,
        scope_project_id=project_id,
        served_skill_id=served_id,
        served_version=served_version,
        served_generation=served_generation,
        served_digest=served_digest,
        served_unversioned=served_version is None,
        destructive_classification=classification,
        class_keys=class_keys,
        executabilities=executabilities,
        missing_protection_markers=missing_markers,
    )

    if head is None:
        return HeadGuardReport(
            outcome=OUTCOME_HEAD_UNRESOLVABLE,
            head_project_id=None,
            detail=(
                "no scope-local servable head could be established for "
                "this name in this scope"
            ),
            **common,
        )

    digest_match = served_digest == head.digest
    generation_delta = head.generation - served_generation
    served_ab = _as_text(getattr(served, "ab_test_group", ""))
    ab_allocation = bool(served_ab) and served_ab == head.ab_test_group

    common.update(
        head_skill_id=head.skill_id or None,
        head_version=head.version,
        head_generation=head.generation,
        head_digest=head.digest,
        head_project_id=head.project_id,
        generation_delta=generation_delta,
        digest_match=digest_match,
        ab_arm_allocation=ab_allocation,
    )

    if served_id and served_id == head.skill_id:
        return HeadGuardReport(
            outcome=OUTCOME_MATCH,
            detail="served body IS the scope-local servable head",
            **common,
        )

    if ab_allocation:
        return HeadGuardReport(
            outcome=OUTCOME_AB_ARM_ALLOCATION,
            detail=(
                "served row and head row are two arms of the SAME A/B "
                "group - a deliberate experiment allocation, not staleness"
            ),
            **common,
        )

    if generation_delta != 0:
        return HeadGuardReport(
            outcome=OUTCOME_MISMATCH,
            mismatch_kind=MISMATCH_GENERATION,
            detail=(
                "served generation is not the scope-local servable head's "
                "generation"
            ),
            **common,
        )

    if not digest_match:
        return HeadGuardReport(
            outcome=OUTCOME_MISMATCH,
            mismatch_kind=MISMATCH_DIGEST,
            detail=(
                "same generation, different body digest - the served body "
                "is not the scope-local servable head's body"
            ),
            **common,
        )

    return HeadGuardReport(
        outcome=OUTCOME_BODY_IDENTICAL,
        detail=(
            "same generation and same body digest under a different row id "
            "- an identical body, not a stale one"
        ),
        **common,
    )


# ================================================================
# THE SEAM ENTRY POINT — warn mode, never raises
# ================================================================


async def check_explicit_load_head(
    *,
    served: Any,
    skill_name: str,
    project_id: Optional[str],
    load_class: str,
    rows_provider: Callable[[str, Optional[str]], Awaitable[Any]],
) -> HeadGuardReport:
    """Observe one explicit load against its scope-local servable head.

    WARN MODE: this function REFUSES NOTHING. It resolves the
    scope-local servable head, compares the served body against it,
    emits at most one operator-visible line, and returns the report.
    It never raises into the load path — an internal failure degrades
    to a logged note and an ``error`` outcome.

    Args:
        served: The body actually served (a ``Skill`` row or a
            ``ProjectFileSkill``) — duck-typed on ``id`` / ``name`` /
            ``content`` / ``generation`` / ``project_id``.
        skill_name: The name the caller asked for (may be a ``pf:``
            address).
        project_id: The scope the load happened in.
        load_class: Which explicit-load shape was observed.
        rows_provider: ``async (name, project_id) -> rows`` — the
            SCOPE-LOCAL row lister. The provider is called with the
            bare family key and the scope, so the rows and the head
            check can never disagree about which scope they are in.

    Returns:
        The :class:`HeadGuardReport`.
    """
    try:
        name = bare_skill_name(skill_name)
        scope = getattr(served, "project_id", None)
        if scope is None:
            scope = project_id
        rows = await rows_provider(name, scope)
        head = resolve_scope_local_servable_head(
            rows, project_id=scope, name=name
        )
        report = compare_served_to_head(
            served=served,
            head=head,
            skill_name=name,
            project_id=scope,
            load_class=load_class,
        )
    except Exception as exc:  # noqa: BLE001 — never break the load
        logger.warning(
            "[SkillLoadHeadGuard] the head guard failed for name=%s "
            "(the load is unaffected; reason=guard_failure)",
            _as_text(skill_name),
            exc_info=True,
        )
        return HeadGuardReport(
            outcome=OUTCOME_ERROR,
            skill_name=_as_text(skill_name),
            load_class=load_class,
            scope_project_id=project_id,
            detail="the guard failed; the load is unaffected",
        )

    _emit(report)
    return report


def _emit(report: HeadGuardReport) -> None:
    """Emit the operator-visible line(s) for a report.

    House convention: ``logger.warning("<subject> …", extra={"event":
    "<stable_event>"})``. The event names carry NO ``refused`` token —
    this wave refuses nothing.
    """
    try:
        if report.outcome == OUTCOME_MISMATCH:
            record_head_mismatch(
                skill_id=report.served_skill_id,
                skill_name=report.skill_name,
                reason=report.mismatch_kind,
            )
            logger.warning(
                "[SkillLoadHeadGuard] explicit load served a body that is "
                "NOT the scope-local servable head: skill=%s "
                "served_id=%s served_version=%s served_generation=%s "
                "head_id=%s head_version=%s head_generation=%s "
                "generation_delta=%s digest_match=%s head_scope=%s "
                "load_class=%s destructive=%s class_keys=%s "
                "executabilities=%s missing_markers=%s",
                report.skill_name,
                report.served_skill_id,
                report.served_version or "-",
                report.served_generation,
                report.head_skill_id,
                report.head_version or "-",
                report.head_generation,
                report.generation_delta,
                report.digest_match,
                report.head_project_id,
                report.load_class,
                report.destructive_classification or "-",
                ",".join(report.class_keys) or "-",
                ",".join(report.executabilities) or "-",
                ",".join(report.missing_protection_markers) or "-",
                extra={"event": "skill_explicit_load_head_mismatch"},
            )
        elif report.outcome == OUTCOME_HEAD_UNRESOLVABLE:
            logger.info(
                "[SkillLoadHeadGuard] no scope-local servable head could "
                "be established: skill=%s scope=%s served_id=%s "
                "load_class=%s (not a mismatch)",
                report.skill_name,
                report.scope_project_id,
                report.served_skill_id,
                report.load_class,
                extra={"event": "skill_explicit_load_head_unresolvable"},
            )
        elif report.outcome == OUTCOME_AB_ARM_ALLOCATION:
            logger.info(
                "[SkillLoadHeadGuard] served row and head row are two arms "
                "of the same A/B group (a deliberate allocation, not "
                "staleness): skill=%s served_id=%s head_id=%s scope=%s",
                report.skill_name,
                report.served_skill_id,
                report.head_skill_id,
                report.scope_project_id,
                extra={"event": "skill_explicit_load_head_ab_allocation"},
            )

        # The destructive-classification note is INDEPENDENT of the
        # comparison outcome: an UNCLASSIFIED family (destructive by
        # name, no declaration to adjudicate it against) and an
        # UNKNOWN-WITH-IDIOMS family (install procedures, no disk
        # class) are reported DISTINCTLY — and never refused.
        if (
            report.outcome == OUTCOME_MISMATCH
            and report.destructive_classification
            == DESTRUCTIVE_CLASSIFICATION_UNCLASSIFIED
        ):
            logger.warning(
                "[SkillLoadHeadGuard] destructive-capability skill with "
                "NO classification (pending adjudication): skill=%s "
                "served_id=%s scope=%s (reported, not refused)",
                report.skill_name,
                report.served_skill_id,
                report.scope_project_id,
                extra={
                    "event": "skill_explicit_load_destructive_unclassified"
                },
            )
        elif (
            report.outcome == OUTCOME_MISMATCH
            and report.destructive_classification
            == DESTRUCTIVE_CLASSIFICATION_UNKNOWN_WITH_IDIOMS
        ):
            logger.warning(
                "[SkillLoadHeadGuard] destructive-idiom skill with NO "
                "class in the class registry: skill=%s served_id=%s "
                "scope=%s (reported, not refused)",
                report.skill_name,
                report.served_skill_id,
                report.scope_project_id,
                extra={
                    "event": "skill_explicit_load_destructive_unknown_with_idioms"
                },
            )
    except Exception:  # pragma: no cover — belt and braces
        pass


__all__ = [
    "DESTRUCTIVE_CAPABILITY_DELEGATING",
    "DESTRUCTIVE_CAPABILITY_EXECUTES",
    "DESTRUCTIVE_CAPABILITY_UNCLASSIFIED",
    "DESTRUCTIVE_CAPABILITY_UNKNOWN_WITH_IDIOMS",
    "DESTRUCTIVE_CLASSIFICATION_DELEGATING",
    "DESTRUCTIVE_CLASSIFICATION_EXECUTES",
    "DESTRUCTIVE_CLASSIFICATION_UNCLASSIFIED",
    "DESTRUCTIVE_CLASSIFICATION_UNKNOWN_WITH_IDIOMS",
    "DESTRUCTIVE_PROTECTION_MARKERS",
    "DESTRUCTIVE_SCOPES",
    "DESTRUCTIVE_SKILL_CLASS_DELEGATING",
    "DESTRUCTIVE_SKILL_CLASS_EXECUTES",
    "EXECUTABILITY_NOT_IN_REGISTRY",
    "EXECUTABILITY_UNRESOLVED_BY_SEAM",
    "HeadGuardReport",
    "LOAD_CLASS_DB_ROW",
    "LOAD_CLASS_FILE_SOURCE",
    "LOAD_CLASS_PF_FILE_CANON",
    "MISMATCH_DIGEST",
    "MISMATCH_GENERATION",
    "OUTCOME_AB_ARM_ALLOCATION",
    "OUTCOME_BODY_IDENTICAL",
    "OUTCOME_ERROR",
    "OUTCOME_HEAD_UNRESOLVABLE",
    "OUTCOME_MATCH",
    "OUTCOME_MISMATCH",
    "SKILL_EXPLICIT_LOAD_HEAD_MISMATCH_TOTAL",
    "ScopeLocalHead",
    "bare_skill_name",
    "body_digest",
    "check_explicit_load_head",
    "class_executability",
    "classify_destructive_capability",
    "compare_served_to_head",
    "destructive_class_keys",
    "get_head_mismatch_total",
    "load_disk_class_registry",
    "missing_protection_markers",
    "record_head_mismatch",
    "reset_head_mismatch_total",
    "resolve_scope_local_servable_head",
]
