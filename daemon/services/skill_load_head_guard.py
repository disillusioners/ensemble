"""SEAM 2 — the EXPLICIT-LOAD STALE-BODY GUARD (WARN MODE + TYPED REFUSAL).

WHAT THIS MODULE IS
-------------------
A guard for the EXPLICIT skill-load path (the ``<meta>`` /
``load_skill`` carrier). It answers exactly one question, every time an
explicit load resolves a body:

    "is the body I am about to serve the SERVABLE HEAD of this skill
     name, in a LEGITIMATE scope?"

It answers with a TYPED VERDICT, and it acts on ONE narrow case:

* **WARN** (the default) — the served body is not the head. The guard
  emits an operator-visible line with a stable ``event`` name and bumps
  an in-process counter. The load continues UNCHANGED.
* **REFUSE** (the exception) — the served body is a STALE mismatch AND
  the skill name is in the EXPLICIT destructive registry
  (:data:`DESTRUCTIVE_SKILL_CLASS_EXECUTES` /
  :data:`DESTRUCTIVE_SKILL_CLASS_DELEGATING`). The explicit load is
  REFUSED with a typed token (:data:`SKILL_STALE_DESTRUCTIVE_HEAD`)
  instead of injecting the stale body.

The refusal is NARROW ON PURPOSE. 462 of 676 served bodies (68%) carry
NO destructiveness classification at all, so REFUSE-BY-DEFAULT is not
implementable on this corpus; REFUSE is confined to the explicit
registry and WARN stays the default everywhere else.

Every internal failure degrades to a logged note and an ``error``
outcome — the guard NEVER raises into the load path, never writes to
the store, and never mutates the row it observes.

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

THE COMPARISON BASE — THE SERVABLE HEAD IN A LEGITIMATE SCOPE
-------------------------------------------------------------
The reference body is the **SERVABLE HEAD IN A LEGITIMATE SCOPE**: the
row with the MAXIMUM ``generation`` among the rows that carry the same
NAME, live in a LEGITIMATE scope, and pass the ONE servable predicate
(:func:`daemon.repositories.skill.repository.is_servable_skill`).

THE THREE-CLASS SCOPE RULE (⑥)
------------------------------
A scope is CLASSIFIED, and there are exactly THREE classes:

``same-scope``
    The head lives in the CALLER's own scope. The ordinary case.

``system-default``
    The head lives in the ``__system_default__`` scope
    (``daemon/constants.py`` ``SYSTEM_DEFAULT_PROJECT_NAME`` =
    ``"__system_default__"``; the scope id is derived from the repo's
    own constant — see :func:`system_default_project_id`). The
    evolution pipeline writes a name's newer generations into that
    scope while the serving path materializes the ``generation=0`` row
    inside the project being talked to, so a ``__system_default__``
    head is a LEGITIMATE head and the served body IS stale against it.
    It is a REPORTED mismatch, with the head's scope named.

``other-project``
    The head lives in ANOTHER project. That is a CROSS-SCOPE ISOLATION
    BREAK: the row is NEVER elected as the reference body, NEVER
    treated as a version comparison, and NEVER silently dropped — it
    is flagged DISTINCTLY (its own reason token
    ``cross_scope_isolation`` and its own log event
    ``skill_explicit_load_cross_scope_isolation``).

Every mismatch report carries the classification (``head_scope_class``).

TWO TRAPS THIS BASE IS BUILT TO AVOID

1. **CROSS-SCOPE (the 94-family trap).** ``skills.name`` is
   NON-UNIQUE by design (one ``generation=0`` clone per project; the
   constraint is
   ``uq_skills_project_name_gen = UNIQUE(project_id, name, generation)``),
   so a "head" taken from another project is a DIFFERENT PROJECT'S
   skill, not a newer revision of this one. ``resolve_head_for_name``
   (the auto-load guard's base) is CROSS-SCOPE by construction; it is
   deliberately NOT reused here. A non-``__system_default__`` other
   project is never elected as the reference body — it is only ever
   REPORTED, loudly.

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

* ``head_unresolvable`` — no servable head could be established in a
  LEGITIMATE scope (no servable sibling candidate, or the lookup
  failed). A corpus fact, not a mismatch.
* ``cross_scope_isolation`` — the newest revision of the name lives in
  ANOTHER project. That row is never elected as the reference body and
  never enters a version comparison; the verdict is its OWN outcome,
  with its own reason token and its own log event.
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
the census found six regex-only "destructive" hits that are
FALSE POSITIVES — ``code-refactor`` ("remove duplication"),
``health-check`` ("read-only diagnostic" — the body says "I never
mutate state"), ``opendesign.generate-pipeline``
("regenerate-on-truncation"), and three more. That is exactly why
the map below is EXPLICIT and SMALL, and why the UNCLASSIFIED group
is reported rather than adjudicated.

The map itself (and its provenance notes) now lives in
``daemon/services/skill_class_registry.py`` — the ONE enumeration
surface, imported by this module and by the selection resolver.

THE PROTECTION MARKERS ARE A CHECKED-IN FILE (④b)
-------------------------------------------------
The PROTECTION MARKERS of a destructive body — the literal strings
whose presence means the protection contract is intact — are NOT held
in this module. They live in ONE checked-in spec file:

    ``daemon/services/skill_load_head_guard_markers.json``

which this module READS at runtime through
:func:`load_protection_markers` — the same LAZY, CACHED, FAIL-SOFT
pattern as the class registry (:func:`load_disk_class_registry`). When
the spec file cannot be reached, the report says the markers are
``marker_spec_unavailable``: never a guess, never an invented count, and
never a second copy of the strings inside the daemon module.

WHY THE SPEC FILE IS NOT BESIDE THE CLASS REGISTRY
--------------------------------------------------
The natural home is ``scripts/maintenance/`` (beside
``disk_class_budget.py``), but that directory is governed by a STRICT
census: ``scripts/upgrade/executor_family.sh``
(:func:`executor_family_verify_working_tree_census`, the
``scripts/maintenance/`` leg) refuses every regular file that is NOT a
declared member of ``executor_family_paths()`` — so an undeclared file
there makes the RELEASE BUILD refuse to stage. Registering the file is
the packaging lane's mutation, not this lane's. The spec therefore
lives in the nearest INERT checked-in home — a sibling of this module —
and the loader ALSO accepts the ``scripts/maintenance/`` slot so the
packaging lane can relocate it later with no daemon change.

HARD FENCES
-----------
* The guard NEVER raises out of the injection seam. Any internal
  failure degrades to a logged note and an ``error`` outcome.
* The guard NEVER writes to the store and NEVER mutates the observed
  row.
* The guard NEVER elects a non-servable row as the reference body.
* The guard NEVER elects a row from ANOTHER project as the reference
  body — an other-project row is reported, never compared against.
* The guard REFUSES only for the EXPLICIT destructive registry
  (:data:`DESTRUCTIVE_SKILL_CLASS_EXECUTES` /
  :data:`DESTRUCTIVE_SKILL_CLASS_DELEGATING`) on the DB-row load
  class. Every other stale body is WARNED, never refused.
"""

from __future__ import annotations

import asyncio
import hashlib
import importlib
import importlib.util
import json
import logging
import sys
import threading
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field, replace as _dc_replace
from pathlib import Path
from typing import Any, Optional

from ..constants import SYSTEM_DEFAULT_PROJECT_NAME
from ..repositories.skill.repository import is_servable_skill
from .skill_class_registry import (
    DESTRUCTIVE_CAPABILITY_UNCLASSIFIED,
    DESTRUCTIVE_CAPABILITY_UNKNOWN_WITH_IDIOMS,
    DESTRUCTIVE_CLASSIFICATION_DELEGATING,
    DESTRUCTIVE_CLASSIFICATION_EXECUTES,
    DESTRUCTIVE_CLASSIFICATION_UNCLASSIFIED,
    DESTRUCTIVE_CLASSIFICATION_UNKNOWN_WITH_IDIOMS,
    DESTRUCTIVE_SKILL_CLASS_DELEGATING,
    DESTRUCTIVE_SKILL_CLASS_EXECUTES,
    classify_destructive_capability,
    destructive_class_keys,
)
from .skill_deactivation import is_open_ab_shadowed
from .skill_deactivation_manifest import is_excluded_from_injection
from .skill_lineage_head import parse_frontmatter_version

logger = logging.getLogger(__name__)


# ================================================================
# OUTCOME VOCABULARY — the closed set of verdicts
# ================================================================

#: The served body IS the servable head. Nothing to say.
OUTCOME_MATCH: str = "match"

#: The served body is NOT the servable head. The only outcome that
#: is a staleness verdict.
OUTCOME_MISMATCH: str = "mismatch"

#: No servable head could be established in a legitimate scope. NOT a
#: mismatch.
OUTCOME_HEAD_UNRESOLVABLE: str = "head_unresolvable"

#: The newest revision of the name lives in ANOTHER project — a
#: CROSS-SCOPE ISOLATION BREAK. That row is never elected as the
#: reference body and never enters a version comparison; the verdict is
#: its OWN outcome with its OWN reason token and log event.
OUTCOME_CROSS_SCOPE_ISOLATION: str = "cross_scope_isolation"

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
# THE HEAD-SCOPE CLASSIFICATION (⑥) — exactly three values
# ================================================================

#: The head lives in the CALLER's own scope. The ordinary case.
HEAD_SCOPE_SAME_SCOPE: str = "same-scope"

#: The head lives in the ``__system_default__`` scope — a LEGITIMATE
#: head (the evolution pipeline writes a name's newer generations
#: there). The served body IS stale against it, and the head's scope is
#: named on the report.
HEAD_SCOPE_SYSTEM_DEFAULT: str = "system-default"

#: The head lives in ANOTHER project — a CROSS-SCOPE ISOLATION BREAK.
#: The row is never elected as the reference body and never treated as
#: a version comparison; it is flagged DISTINCTLY (its own reason token
#: and its own log event).
HEAD_SCOPE_OTHER_PROJECT: str = "other-project"

#: The reason token carried by a cross-scope isolation report. It is
#: DISTINCT from the mismatch kinds on purpose: a cross-scope row is
#: never a version comparison.
REASON_CROSS_SCOPE_ISOLATION: str = "cross_scope_isolation"


def system_default_project_id() -> str:
    """The ``__system_default__`` scope id — from the REPO's constants.

    The scope NAME is the repo's own constant
    (``daemon/constants.py`` ``SYSTEM_DEFAULT_PROJECT_NAME`` =
    ``"__system_default__"``). The scope ID is taken from the repo's
    runtime constant ``daemon.constants.SYSTEM_DEFAULT_PROJECT_ID``
    when the daemon has resolved it at startup, and is otherwise
    DERIVED with the SAME deterministic uuid5 the project repository
    uses (``daemon/repositories/project/repository.py``
    ``ensure_system_default_project``). Both resolve to
    ``71931ae0-0f25-5fbf-853b-2a78cc978d7e`` — the same value the
    repo names at ``daemon/services/blueprint_scan_service.py:40``
    (``_SYSTEM_DEFAULT_PID``) and ``daemon/manager.py:5409``.

    No fresh literal is introduced here.
    """
    try:
        from .. import constants as daemon_constants

        runtime_id = getattr(
            daemon_constants, "SYSTEM_DEFAULT_PROJECT_ID", None
        )
        if isinstance(runtime_id, str) and runtime_id.strip():
            return runtime_id.strip()
    except Exception:  # noqa: BLE001 — the seam degrades, never raises
        pass
    return str(uuid.uuid5(uuid.NAMESPACE_DNS, SYSTEM_DEFAULT_PROJECT_NAME))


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

#: The registry file's name inside the ``scripts/maintenance/``
#: directory.
_CLASS_REGISTRY_FILENAME: str = "disk_class_budget.py"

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
    for directory in _maintenance_dir_candidates():
        try:
            candidate = directory / _CLASS_REGISTRY_FILENAME
        except OSError:
            continue
        try:
            if candidate.is_file():
                return candidate
        except OSError:
            continue
    return None


def _maintenance_dir_candidates() -> list[Path]:
    """The candidate ``scripts/maintenance/`` directories, in order.

    * the repo/checkout tree — ``Path(__file__).resolve().parents[2]``
      (the house precedent, ``daemon/tools/upgrade_tools.py:2337``);
    * the FROZEN install layout — the release directory that holds the
      frozen binary (``Path(sys.executable).parent``), because a frozen
      daemon's ``__file__`` resolves INSIDE the ``_MEIPASS`` extraction
      dir, which carries no ``scripts/`` tree (the same fact
      ``upgrade_tools.py`` states). The release payload DOES carry
      ``scripts/maintenance/``.

    Never raises — a resolution failure yields an empty list and the
    caller degrades to ``unresolved-by-seam``.
    """
    candidates: list[Path] = []
    try:
        candidates.append(Path(__file__).resolve().parents[2])
    except (IndexError, OSError):
        pass
    try:
        if getattr(sys, "frozen", False):
            candidates.append(Path(sys.executable).resolve().parent)
    except (IndexError, OSError, AttributeError):
        pass
    out: list[Path] = []
    for root in candidates:
        try:
            out.append(root.joinpath("scripts", "maintenance"))
        except OSError:
            continue
    return out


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
# THE PROTECTION-MARKER SPEC — A CHECKED-IN FILE, READ NEVER COPIED
# ================================================================

#: The marker spec file, relative to THIS module's directory. It is the
#: SINGLE SOURCE of the protection-marker strings: this module holds no
#: copy of them.
_MARKER_SPEC_FILENAME: str = "skill_load_head_guard_markers.json"

#: The marker spec file in the ``scripts/maintenance/`` slot (beside
#: the class registry). That directory is governed by a STRICT census
#: (``scripts/upgrade/executor_family.sh``), so the file is NOT
#: registered there by this lane — the loader still accepts the slot so
#: the packaging lane can relocate it with no daemon change.
_MARKER_SPEC_SCRIPTS_FILENAME: str = "disk_class_protection_markers.json"

#: The status reported when the marker spec IS reachable.
PROTECTION_MARKERS_STATUS_RESOLVED: str = "resolved"

#: The status reported when the marker spec CANNOT be reached. NOT a
#: value and NOT a guess — the spec is unavailable.
#:
#: ONE SPELLING for the ONE condition. The canonical token in this
#: codebase is ``marker_spec_unavailable`` — the same token the
#: selection resolver carries as
#: ``skill_head_selection.REASON_MARKER_SPEC_UNAVAILABLE`` — and the
#: status field and the missing-markers sentinel below name the SAME
#: physical condition, so they must NOT carry two spellings of it.
PROTECTION_MARKERS_STATUS_UNRESOLVED: str = "marker_spec_unavailable"

#: Alias reason tokens for the unavailable marker spec (exact string
#: required by the stale-skill-body lane). All resolve to the same value.
REASON_MARKER_SPEC_UNAVAILABLE: str = "marker_spec_unavailable"
MARKER_SPEC_UNAVAILABLE: str = "marker_spec_unavailable"
MARKER_SPEC_UNAVAILABLE_REASON: str = "marker_spec_unavailable"

#: The status reported for a skill the spec carries no entry for (the
#: skill is not a destructive-capability family).
PROTECTION_MARKERS_STATUS_NOT_APPLICABLE: str = "not-applicable"

#: The sentinel returned by :func:`missing_protection_markers` when the
#: spec file cannot be reached. It says "unknown", never a count.
#: Same ONE spelling as :data:`PROTECTION_MARKERS_STATUS_UNRESOLVED`.
PROTECTION_MARKERS_UNRESOLVED_BY_SEAM: str = "marker_spec_unavailable"

_marker_spec_cache: Optional[dict[str, tuple[str, ...]]] = None
_marker_spec_loaded: bool = False
_marker_spec_lock = threading.Lock()


def _marker_spec_candidates() -> list[Path]:
    """The candidate marker-spec paths, in order.

    1. the sibling of THIS module (the checked-in spec this lane owns);
    2. the ``scripts/maintenance/`` slot (beside the class registry) —
       in the checkout AND in the frozen release layout.

    Never raises.
    """
    candidates: list[Path] = []
    try:
        candidates.append(
            Path(__file__).resolve().parent / _MARKER_SPEC_FILENAME
        )
    except (IndexError, OSError):
        pass
    for directory in _maintenance_dir_candidates():
        try:
            candidates.append(directory / _MARKER_SPEC_SCRIPTS_FILENAME)
        except OSError:
            continue
    return candidates


def load_protection_markers() -> Optional[dict[str, tuple[str, ...]]]:
    """``{skill_name: (marker, ...)}`` read from the checked-in spec file.

    LAZY (the first destructive report pays for it), CACHED, and
    FAIL-SOFT — the same pattern as :func:`load_disk_class_registry`.
    ``None`` means the spec file could not be reached; every caller then
    reports ``marker_spec_unavailable`` rather than inventing a marker
    set.

    The daemon module holds NO copy of the marker strings: this file is
    the single source of truth for them.
    """
    global _marker_spec_cache, _marker_spec_loaded
    with _marker_spec_lock:
        if _marker_spec_loaded:
            return _marker_spec_cache
    spec: Optional[dict[str, tuple[str, ...]]] = None
    try:
        for candidate in _marker_spec_candidates():
            try:
                if not candidate.is_file():
                    continue
                payload = json.loads(candidate.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            skills = payload.get("skills") if isinstance(payload, dict) else None
            if not isinstance(skills, dict):
                continue
            spec = {
                str(name): tuple(str(marker) for marker in markers)
                for name, markers in skills.items()
                if isinstance(markers, (list, tuple))
            }
            break
    except Exception:  # noqa: BLE001 — the seam degrades, never raises
        spec = None
    with _marker_spec_lock:
        _marker_spec_cache = spec
        _marker_spec_loaded = True
    return spec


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
#: act itself.  MOVED to :mod:`daemon.services.skill_class_registry`
#: (the ONE skill -> class_key map) and IMPORTED below — this module
#: holds NO copy of the table, so the guard and the selection
#: resolver can never classify the same skill differently.
#:
#: SOURCE (per entry) — the full provenance notes moved with the map.

#: DELEGATING (destructive) — the skill body DECIDES; the destructive
#: act happens in another lane.  MOVED to
#: :mod:`daemon.services.skill_class_registry` (the ONE skill ->
#: class_key map) and IMPORTED below.

#: UNCLASSIFIED — pending adjudication. Destructive BY NAME, with no
#: ``skill-set.yaml`` declaration at the tip.  These are REPORTED
#: distinctly and are NEVER placed in a refusal set.  MOVED to
#: :mod:`daemon.services.skill_class_registry` and IMPORTED below.

#: The classification tokens carried by a report.  MOVED to
#: :mod:`daemon.services.skill_class_registry` and IMPORTED below.

#: The PROTECTION MARKERS of a destructive skill: literal strings whose
#: presence in a body means the protection contract is intact. They are
#: checked by pure substring test against the SERVED body, so a body
#: that has lost its fence vocabulary reports the missing markers BY
#: NAME.
#:
#: THE MARKER STRINGS LIVE IN A CHECKED-IN FILE, NOT IN THIS MODULE
#: (④b). The single source is
#: ``daemon/services/skill_load_head_guard_markers.json`` — read at
#: runtime by :func:`load_protection_markers` (LAZY, CACHED,
#: FAIL-SOFT). This module holds NO copy of the strings: an
#: unreachable spec is reported as ``marker_spec_unavailable``, never a
#: guess and never an invented count.
#:
#: SOURCE (per entry — every marker is present in the canonical body
#: named beside it, so a CANONICAL body reports ZERO missing markers):
#:
#: ``lane-disk-sweep``
#:     the PINNED head row ``2f735f66-efa5-48bb-8205-dab404a4ecfd``
#:     (generation 10, in the ``__system_default__`` scope
#:     ``71931ae0-0f25-5fbf-853b-2a78cc978d7e``) — the SAME canonical
#:     body ``daemon/services/destructive_marker_spec.json`` pins.
#:     That row's body is the FROZEN fixture
#:     ``tests/unit/services/fixtures/lane_disk_sweep_head_2f735f66.md``
#:     (the ``source_of_truth`` entry in the marker spec names it, and
#:     no PRODUCTION code reads that entry).  The marker set is the
#:     CANONICAL 12 — ten ``<!-- BEGIN ADDED … -->`` lead-ins plus the
#:     two UNTAGGED lead-ins "MANDATORY COLUMN" and "THE SECOND
#:     READER".  (The superseded spec carried the OLD fence-clause
#:     vocabulary instead — nine markers including
#:     ``tmp-first-level-unattended`` — and named the live template as
#:     its source; the live template no longer carries that old marker,
#:     which is why the divergent half was RED and why the two specs
#:     now converge on the canonical set instead.)
#: ``worktree-reclaim``
#:     ``agents/giter/skills-template/worktree-reclaim.md`` — the same
#:     fence clause vocabulary, plus the lane-detector token the skill
#:     body carries.
#: ``resource-threshold-response``
#:     ``agents/ari/skills-template/resource-threshold-response.md`` —
#:     the two executor names it delegates to, plus the fence and the
#:     protected-set language.


# ================================================================
# THE COUNTER — house pattern (lock-guarded total, never raises)
# ================================================================

#: The counter name — an explicit load served a body that is NOT the
#: servable head.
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
# THE REFUSAL — D1: a typed refusal for the destructive registry
# ================================================================

#: THE TYPED REFUSAL TOKEN. A stable, machine-readable token: the
#: explicit load of a STALE destructive-capability body is REFUSED with
#: this token instead of injecting the stale body. It is surfaced to the
#: caller (the refusal envelope carries it verbatim) and it is the
#: ``refusal`` field of the report.
SKILL_STALE_DESTRUCTIVE_HEAD: str = "SKILL_STALE_DESTRUCTIVE_HEAD"

#: The counter name — an explicit load was REFUSED because it would
#: have served a stale destructive-capability body.
SKILL_EXPLICIT_LOAD_STALE_DESTRUCTIVE_REFUSED_TOTAL: str = (
    "skill_explicit_load_stale_destructive_refused_total"
)

_total_stale_destructive_refused: int = 0


def record_stale_destructive_refusal(
    *,
    skill_id: Optional[str] = None,
    skill_name: Optional[str] = None,
    head_skill_id: Optional[str] = None,
    reason: Optional[str] = None,
) -> int:
    """Record ONE refused explicit load (the destructive registry).

    Mirrors :func:`record_head_mismatch` — one lock-guarded bump, one
    structured log line, never raises. Observability must never break
    the injection path.
    """
    global _total_stale_destructive_refused
    try:
        with _lock:
            _total_stale_destructive_refused += 1
            new_total = _total_stale_destructive_refused
    except Exception:  # pragma: no cover — belt and braces
        return 0
    try:
        logger.warning(
            "%s=%d skill_id=%s skill_name=%s head_id=%s reason=%s token=%s",
            SKILL_EXPLICIT_LOAD_STALE_DESTRUCTIVE_REFUSED_TOTAL,
            new_total,
            (skill_id or "-")[:8],
            skill_name or "-",
            (head_skill_id or "-")[:8],
            reason or "-",
            SKILL_STALE_DESTRUCTIVE_HEAD,
        )
    except Exception:  # pragma: no cover — belt and braces
        pass
    return new_total


def get_stale_destructive_refusal_total() -> int:
    """Current refusal total (test / observability read)."""
    with _lock:
        return _total_stale_destructive_refused


def reset_stale_destructive_refusal_total() -> None:
    """Reset the refusal total (test-only helper)."""
    global _total_stale_destructive_refused
    with _lock:
        _total_stale_destructive_refused = 0


# ================================================================
# THE REPORT — what the guard saw
# ================================================================


@dataclass(frozen=True)
class ScopeLocalHead:
    """The servable head of one skill NAME, in a LEGITIMATE scope.

    Attributes:
        skill_id: The head row's primary key.
        name: The skill name.
        project_id: The head row's OWNING SCOPE — the caller's scope
            (``same-scope``) or the ``__system_default__`` scope
            (``system-default``). A row from ANOTHER project is never
            elected, so this value is never another project's scope.
        generation: The head row's generation number.
        version: The head body's parseable ``version:`` frontmatter
            value, or ``None`` when the body carries none.
        digest: sha256 of the head body.
        ab_test_group: The head row's A/B group (``""`` when none).
        scope_class: The head's scope CLASSIFICATION —
            ``same-scope`` / ``system-default`` (``""`` when the head
            was hand-built by a caller).
        row: The elected head's RAW ROW (the object the election read
            ``generation`` / ``content`` / ``project_id`` from). The S1
            resolver half recovers the elected ROW through this field
            so both halves elect the same row without a second lookup.
    """

    skill_id: str
    name: str
    project_id: Optional[str]
    generation: int
    version: Optional[str]
    digest: str
    ab_test_group: str = ""
    scope_class: str = ""
    row: Any = None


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
            The sentinel ``marker_spec_unavailable`` when the marker
            spec file could not be reached — never a guess, never an
            invented count.
        protection_markers_status: ``resolved`` /
            ``marker_spec_unavailable`` / ``not-applicable`` — whether
            the marker spec was reachable for this skill.
        ab_arm_allocation: True when the served row and the head row
            are two arms of the SAME A/B group — a deliberate
            experiment allocation, never reported as staleness.
        head_scope_class: THE HEAD-SCOPE CLASSIFICATION (⑥) —
            ``same-scope`` / ``system-default`` / ``other-project``.
            It is on EVERY mismatch report. ``other-project`` means the
            newest revision of the name lives in ANOTHER project: a
            cross-scope isolation break, reported distinctly and never
            elected as the reference body.
        cross_scope_row_ids: The ids of the other-project rows that
            outrank the elected head (empty when there are none).
        refusal: THE TYPED REFUSAL TOKEN
            (:data:`SKILL_STALE_DESTRUCTIVE_HEAD`) when the explicit
            load must be REFUSED — a stale mismatch on the DB-row load
            class for a skill in the destructive registry. ``None``
            otherwise (the load continues, WARN-only). THE REFUSAL IS
            ABOUT ``served`` ONLY: a stale PRE-selection body never
            produces a refusal of the served body (F2).
        pre_selection_outcome: The ``OUTCOME_*`` of the SECOND
            comparison — the PRE-selection body (the body this load
            WOULD have served) against the SAME elected head (ONE
            resolution, TWO comparisons). ``""`` when the pre-selection
            body was not observed (F2: it makes the BACKWARD case
            DETECTABLE).
        pre_selection_mismatch_kind: ``generation_mismatch`` /
            ``digest_mismatch`` when the PRE-selection comparison is a
            mismatch, else ``None``.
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
    protection_markers_status: str = ""
    ab_arm_allocation: bool = False
    head_scope_class: str = ""
    cross_scope_row_ids: tuple[str, ...] = field(default=())
    refusal: Optional[str] = None
    pre_selection_outcome: str = ""
    pre_selection_mismatch_kind: Optional[str] = None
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


# ================================================================
# THE SHARED HEAD-CANDIDATE PREDICATE — ONE rule set, ONE home (F1)
# ================================================================


def is_shared_head_candidate(
    row: Any,
    *,
    name: str = "",
    skill_repo: Any = None,
    ab_test_repo: Any = None,
    active_only: bool = False,
) -> bool:
    """THE ONE head-candidate predicate — BOTH halves elect through it.

    This is the reconciliation F1 asks for: the guard half and the S1
    resolver half used to carry TWO DIFFERENT rule sets for "what may
    be the reference head".  The rule set now lives HERE, once, and
    both halves call it.  There is no third copy.

    The rule set, in evaluation order:

    1. **NAME** — the row must carry the family's bare key (an empty
       ``name`` skips the check: the resolver's rows are already
       gathered BY NAME).
    2. **SERVABLE, NOT MAX** — :func:`is_servable_skill`.  In six
       families the highest in-scope generation is not servable while
       a lower servable sibling is the one actually served; selecting
       among servable rows only is what makes the verdict right.
    3. **NOT A DECLARED DISPOSITION** — :func:`is_excluded_from_injection`.
       A tooling artifact is never injected, so it can never be the
       reference body either.
    4. **THE P5 BELT** — a row that an OPEN A/B group shadows is NOT a
       head candidate (:func:`is_open_ab_shadowed`).  Needs BOTH repos;
       a half-wired seam SKIPS the belt rather than guessing, and a
       failure INSIDE the belt degrades to "not shadowed" (the belt
       never breaks the election).
    5. **``active_only`` (the resolver's S1 rule)** — when ``True``,
       the row must carry ``status == 'active'``: an A/B ARM is
       legitimate live state, never the ratified head.

    The GUARD half calls this with ``active_only=False`` (an
    ``ab_testing`` arm may be elected as the reference the served body
    is compared against); the RESOLVER half calls it with
    ``active_only=True`` (S1: an arm is never the head it delivers).
    For the load-bearing case — a name whose rows are ACTIVE variants
    of one open A/B group — both halves apply rule 4 and therefore
    elect the SAME reference row.
    """
    if row is None:
        return False
    if name and _as_text(getattr(row, "name", "")) != name:
        return False
    if not is_servable_skill(row):
        return False
    if is_excluded_from_injection(row):
        return False
    if skill_repo is not None and ab_test_repo is not None:
        try:
            shadowed, _blocking = is_open_ab_shadowed(
                row, skill_repo, ab_test_repo
            )
        except Exception:  # noqa: BLE001 — the belt never breaks the election
            shadowed = False
        if shadowed:
            return False
    if active_only and _as_text(getattr(row, "status", "")) != "active":
        return False
    return True


@dataclass(frozen=True)
class HeadResolution:
    """The outcome of ONE head resolution.

    Attributes:
        head: The elected head — the servable row with the highest
            generation in a LEGITIMATE scope (the caller's scope or the
            ``__system_default__`` scope). ``None`` when no such row
            exists.
        scope_class: THE HEAD-SCOPE CLASSIFICATION (⑥) —
            ``same-scope`` / ``system-default`` / ``other-project``.
            ``other-project`` means the newest revision of the name
            lives in ANOTHER project: a CROSS-SCOPE ISOLATION BREAK.
            ``""`` when nothing could be classified.
        cross_scope_row_ids: The ids of the other-project rows that
            outrank the elected head. Those rows are NEVER elected and
            NEVER enter a version comparison — they are reported.
    """

    head: Optional[ScopeLocalHead] = None
    scope_class: str = ""
    cross_scope_row_ids: tuple[str, ...] = field(default=())


def _classify_scope(
    scope: Optional[str],
    caller_scope: Optional[str],
    system_default: str,
) -> str:
    """The scope CLASSIFICATION of one scope id (⑥)."""
    if scope is None:
        return ""
    if scope == caller_scope:
        return HEAD_SCOPE_SAME_SCOPE
    if scope == system_default:
        return HEAD_SCOPE_SYSTEM_DEFAULT
    return HEAD_SCOPE_OTHER_PROJECT


def resolve_head_with_scope_class(
    rows: Any,
    *,
    project_id: Optional[str],
    name: str,
    skill_repo: Any = None,
    ab_test_repo: Any = None,
    active_only: bool = False,
) -> HeadResolution:
    """Resolve the servable head of ``name`` and CLASSIFY its scope (⑥).

    THE COMPARISON BASE is the highest-generation SERVABLE row (not
    excluded from injection) among the rows that live in a LEGITIMATE
    scope:

    * the CALLER's scope (``same-scope``), and
    * the ``__system_default__`` scope (``system-default``) — the scope
      the evolution pipeline writes a name's newer generations into.

    A row from ANY OTHER project is NEVER a candidate: it is never
    elected as the reference body and never enters a version
    comparison. It is REPORTED instead — as a CROSS-SCOPE ISOLATION
    BREAK, with its own reason token and its own log event — when its
    generation is strictly higher than the elected head's (or when it
    is the only candidate and it carries a non-zero generation). A
    same-generation copy in another project is that project's own
    clone (``skills.name`` is NON-UNIQUE by design), not a break.

    Args:
        rows: The candidate rows — the rows carrying this NAME in ANY
            scope. Any order; the resolution is deterministic
            regardless of the order the rows arrive in.
        project_id: The caller's scope.
        name: The bare family key.
        skill_repo: The ``SkillRepository`` — enables the P5 belt (the
            open A/B shadow filter). ``None`` disables the belt.
        ab_test_repo: The ``SkillABTestRepository`` — enables the P5
            belt (the open A/B shadow filter). ``None`` disables the
            belt.
        active_only: The RESOLVER half's S1 rule — when ``True`` a head
            candidate must also carry ``status == 'active'`` (an A/B
            arm is never the ratified head). The guard half leaves this
            ``False``. See :func:`is_shared_head_candidate` — the ONE
            rule set both halves elect through.

    Returns:
        The :class:`HeadResolution`.
    """
    system_default = system_default_project_id()
    best_row: Any = None
    best_key: Optional[tuple[int, str, str]] = None
    best_class: str = ""
    cross_rows: list[tuple[Any, int]] = []

    for row in rows or ():
        if row is None:
            continue
        # THE SHARED CANDIDATE PREDICATE (F1) — ONE rule set, ONE home:
        # servable + not a declared disposition + the P5 belt (+ the
        # resolver's ``active`` rule when ``active_only``). Neither half
        # carries its own copy any more.
        if not is_shared_head_candidate(
            row,
            name=name,
            skill_repo=skill_repo,
            ab_test_repo=ab_test_repo,
            active_only=active_only,
        ):
            continue
        scope_class = _classify_scope(
            getattr(row, "project_id", None), project_id, system_default
        )
        generation = _as_int(getattr(row, "generation", 0))
        if scope_class == HEAD_SCOPE_OTHER_PROJECT:
            # ANOTHER PROJECT'S ROW — never a candidate, never elected,
            # never compared. It is only REPORTED.
            cross_rows.append((row, generation))
            continue
        key = (
            generation,
            _as_text(getattr(row, "created_at", "")),
            _as_text(getattr(row, "id", "")),
        )
        if best_key is None or _head_beats(key, best_key):
            best_row = row
            best_key = key
            best_class = scope_class

    head: Optional[ScopeLocalHead] = None
    if best_row is not None and best_key is not None:
        content = getattr(best_row, "content", None)
        head = ScopeLocalHead(
            skill_id=_as_text(getattr(best_row, "id", "")),
            name=_as_text(getattr(best_row, "name", "")),
            project_id=getattr(best_row, "project_id", None),
            generation=best_key[0],
            version=_served_version(best_row, content),
            digest=body_digest(content),
            ab_test_group=_as_text(getattr(best_row, "ab_test_group", "")),
            scope_class=best_class,
            row=best_row,
        )

    head_generation = best_key[0] if best_key is not None else None
    flagged: list[str] = []
    for row, generation in cross_rows:
        if head_generation is None:
            # No legitimate head: a non-zero generation in another
            # project is an evolved copy — a break. A generation-0 clone
            # is that project's own copy.
            if generation > 0:
                flagged.append(_as_text(getattr(row, "id", "")))
            continue
        if generation > head_generation:
            flagged.append(_as_text(getattr(row, "id", "")))

    if flagged:
        scope_class = HEAD_SCOPE_OTHER_PROJECT
    elif head is not None:
        scope_class = best_class
    else:
        scope_class = ""

    return HeadResolution(
        head=head,
        scope_class=scope_class,
        cross_scope_row_ids=tuple(flagged),
    )


def resolve_scope_local_servable_head(
    rows: Any,
    *,
    project_id: Optional[str],
    name: str,
) -> Optional[ScopeLocalHead]:
    """The SERVABLE HEAD of ``name`` in a LEGITIMATE scope.

    A thin wrapper over :func:`resolve_head_with_scope_class` that
    returns the elected head only. The head is the maximum-generation
    SERVABLE row among the CALLER's scope and the ``__system_default__``
    scope; a row from ANOTHER project is never elected.

    Args:
        rows: The candidate rows — the rows carrying this NAME in ANY
            scope. Any order; the resolution is deterministic
            regardless of the order the rows arrive in.
        project_id: The caller's scope.
        name: The bare family key.

    Returns:
        The :class:`ScopeLocalHead`, or ``None`` when no row in a
        legitimate scope is servable (the ``head_unresolvable`` case).
    """
    return resolve_head_with_scope_class(
        rows, project_id=project_id, name=name
    ).head



def protection_markers_status(name: Any) -> str:
    """Whether the marker spec is reachable for this skill.

    ``resolved`` — the spec file was read and carries an entry for the
    skill; ``not-applicable`` — the spec was read and carries NO entry
    for the skill (it is not a destructive-capability family);
    ``marker_spec_unavailable`` — the spec file could not be reached.
    """
    spec = load_protection_markers()
    if spec is None:
        return PROTECTION_MARKERS_STATUS_UNRESOLVED
    if _as_text(name) not in spec:
        return PROTECTION_MARKERS_STATUS_NOT_APPLICABLE
    return PROTECTION_MARKERS_STATUS_RESOLVED


def missing_protection_markers(name: Any, content: Any) -> tuple[str, ...]:
    """The protection markers a destructive body does NOT carry.

    Pure substring test against the served body. A body that has lost
    its fence vocabulary (the exact shape a stale body has) reports the
    missing markers BY NAME, so an operator sees which protection the
    served copy is missing rather than only that it differs.

    The marker strings are READ from the checked-in spec file
    (:func:`load_protection_markers`) — this module holds no copy of
    them. When the spec file cannot be reached the result is the single
    sentinel ``marker_spec_unavailable``: never a guess, never an
    invented count.
    """
    spec = load_protection_markers()
    if spec is None:
        return (PROTECTION_MARKERS_UNRESOLVED_BY_SEAM,)
    markers = spec.get(_as_text(name)) or ()
    if not markers:
        return ()
    body = content if isinstance(content, str) else ""
    return tuple(marker for marker in markers if marker not in body)


# ================================================================
# THE COMPARISON
# ================================================================


def _refusal_token(*, classification: Optional[str], load_class: str) -> Optional[str]:
    """The TYPED REFUSAL TOKEN for a stale mismatch — or ``None``.

    THE REFUSAL SET (D1) is EXACTLY the explicit registry in code:
    :data:`DESTRUCTIVE_SKILL_CLASS_EXECUTES` (the skill performs the
    destructive act) and :data:`DESTRUCTIVE_SKILL_CLASS_DELEGATING`
    (the skill delegates it). The classification is NEVER inferred from
    the body text and NEVER from a name regex.

    The refusal applies to the DB-ROW load class only: the file
    carriers (``pf:`` canon and the bare-name file source) serve a FILE
    body, not a row, and the guard's comparison there is between a file
    body and a DB row of the same name — a difference that is not "a
    stale row". Their carriers keep their existing (A15 fail-closed)
    semantics.

    Everything else — the 462-of-676 bodies that carry no
    destructiveness classification, the ``ab_testing`` arms, and every
    behind-head non-destructive body — stays WARN-only.
    """
    if load_class != LOAD_CLASS_DB_ROW:
        return None
    if classification not in (
        DESTRUCTIVE_CLASSIFICATION_EXECUTES,
        DESTRUCTIVE_CLASSIFICATION_DELEGATING,
    ):
        return None
    return SKILL_STALE_DESTRUCTIVE_HEAD


def compare_served_to_head(
    *,
    served: Any,
    head: Optional[ScopeLocalHead],
    skill_name: str,
    project_id: Optional[str],
    load_class: str,
    scope_class: str = "",
    cross_scope_row_ids: tuple[str, ...] = (),
) -> HeadGuardReport:
    """Compare the SERVED body against the servable head.

    No store access, no logging. The verdict is a
    :class:`HeadGuardReport`; the caller decides what to do with it. The
    ONE external read is the CACHED, FAIL-SOFT class-registry lookup
    behind the executability values — it never raises and never blocks.

    Args:
        served: The body actually served.
        head: The elected head (``None`` when none could be elected).
        skill_name: The bare family key.
        project_id: The caller's scope.
        load_class: Which explicit-load shape was observed.
        scope_class: The head-scope classification from the resolution
            (⑥). When empty it is DERIVED from the head's own scope.
        cross_scope_row_ids: The other-project rows that outrank the
            head (⑥).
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
    markers_status = (
        protection_markers_status(skill_name)
        if classification
        in (
            DESTRUCTIVE_CLASSIFICATION_EXECUTES,
            DESTRUCTIVE_CLASSIFICATION_DELEGATING,
        )
        else PROTECTION_MARKERS_STATUS_NOT_APPLICABLE
    )

    if not scope_class:
        scope_class = _classify_scope(
            getattr(head, "project_id", None),
            project_id,
            system_default_project_id(),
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
        protection_markers_status=markers_status,
        head_scope_class=scope_class,
        cross_scope_row_ids=tuple(cross_scope_row_ids),
    )

    if head is None:
        if scope_class == HEAD_SCOPE_OTHER_PROJECT:
            # CROSS-SCOPE ISOLATION — the newest revision of this name
            # lives in ANOTHER project. That row is never elected and
            # never enters a version comparison; the verdict is its own
            # outcome with its own reason token.
            return HeadGuardReport(
                outcome=OUTCOME_CROSS_SCOPE_ISOLATION,
                head_project_id=None,
                detail=(
                    "the newest revision of this name lives in another "
                    "project (cross-scope isolation) - it is never elected "
                    "as the reference body and never compared against"
                ),
                **common,
            )
        return HeadGuardReport(
            outcome=OUTCOME_HEAD_UNRESOLVABLE,
            head_project_id=None,
            detail=(
                "no servable head could be established for this name in a "
                "legitimate scope"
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
            detail="served body IS the servable head",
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

    # THE RULING-A GATE (the F1 reconciliation, second rule). The guard
    # refuses a STALE body — one BEHIND the head, or DIVERGENT from it
    # at the head's generation. A body NEWER than the elected head is
    # the cohort running FORWARD (S1 ruling A, "preserve the cohort
    # arm"): the resolver deliberately delivered it, so refusing it
    # would typed-refuse a body the resolver upgraded — the spurious
    # refusal F1 closes. It stays a REPORTED mismatch, never a refusal.
    forward_of_head = generation_delta < 0
    refusal_token = (
        None
        if forward_of_head
        else _refusal_token(
            classification=classification,
            load_class=load_class,
        )
    )

    if generation_delta != 0:
        return HeadGuardReport(
            outcome=OUTCOME_MISMATCH,
            mismatch_kind=MISMATCH_GENERATION,
            refusal=refusal_token,
            detail=(
                "served generation is not the servable head's generation"
            ),
            **common,
        )

    if not digest_match:
        return HeadGuardReport(
            outcome=OUTCOME_MISMATCH,
            mismatch_kind=MISMATCH_DIGEST,
            refusal=refusal_token,
            detail=(
                "same generation, different body digest - the served body "
                "is not the servable head's body"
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
# THE SEAM ENTRY POINT — warn mode + typed refusal, never raises
# ================================================================


async def check_explicit_load_head(
    *,
    served: Any,
    skill_name: str,
    project_id: Optional[str],
    load_class: str,
    rows_provider: Callable[[str, Optional[str]], Awaitable[Any]],
    skill_repo: Any = None,
    ab_test_repo: Any = None,
    pre_selection_body: Any = None,
) -> HeadGuardReport:
    """Observe one explicit load against its servable head.

    WARN MODE BY DEFAULT, TYPED REFUSAL for the destructive registry.

    This function resolves the servable head (in a LEGITIMATE scope),
    compares the served body against it, emits the operator-visible
    line(s), and returns the report. The report's ``refusal`` field
    carries the typed refusal token
    (:data:`SKILL_STALE_DESTRUCTIVE_HEAD`) when the explicit load must
    be REFUSED; the CALLER withholds the body and surfaces the refusal.

    It never raises into the load path — an internal failure degrades
    to a logged note and an ``error`` outcome, and the load continues.

    F2 — ONE resolution, TWO comparisons. When
    ``pre_selection_body`` is provided (the body this load WOULD have
    served BEFORE the selection layer picked the head — the BACKWARD
    case that motivated the arc), the guard ALSO compares it against
    the SAME elected head — the head is resolved ONCE, never twice —
    and emits its own DETECTION line + counter, so the backward case
    becomes detectable. The PRE-selection comparison NEVER produces a
    refusal: ``refusal`` stays about ``served`` ONLY. The report
    carries the second verdict in ``pre_selection_outcome`` /
    ``pre_selection_mismatch_kind``.

    THE COUNTER COUNTS LOADS, NOT OBSERVATIONS: one explicit load
    bumps ``get_head_mismatch_total()`` AT MOST ONCE. When the served
    verdict is already a mismatch, the pre-selection EMIT is
    SUPPRESSED (it is the same physical staleness observed twice — the
    seam may hand the guard the very body it served); the pre-selection
    EMIT fires exactly when the served verdict is NOT a mismatch —
    the BACKWARD case, where the pre-selection observation is the only
    evidence. The report fields stay truthful either way.

    F6 — the belt is ASYNC-SAFE. The P5 belt inside the head resolution
    reads the A/B repos (``get_by_group`` / ``get_ab_variants`` — SYNC
    DB calls). The resolution runs through ``asyncio.to_thread`` so
    those reads happen OFF the event loop, while the sync resolver
    stays callable from a sync context.

    Args:
        served: The body actually served (a ``Skill`` row or a
            ``ProjectFileSkill``) — duck-typed on ``id`` / ``name`` /
            ``content`` / ``generation`` / ``project_id``.
        skill_name: The name the caller asked for (may be a ``pf:``
            address).
        project_id: The scope the load happened in.
        load_class: Which explicit-load shape was observed.
        rows_provider: ``async (name, project_id) -> rows`` — the row
            lister for this NAME. The provider is called with the bare
            family key and the scope, so the rows and the head check can
            never disagree about which scope they are in. The rows MAY
            span scopes: the resolution classifies each row's scope
            (⑥) and never elects an other-project row.
        skill_repo: The ``SkillRepository`` — enables the P5 belt (the
            open A/B shadow filter) in the head resolution. ``None``
            disables the belt.
        ab_test_repo: The ``SkillABTestRepository`` — enables the P5 belt
            (the open A/B shadow filter) in the head resolution. ``None``
            disables the belt.
        pre_selection_body: The body this load WOULD have served before
            the selection layer picked the head (F2). ``None`` ⇒ the
            pre-selection comparison is not observed and the report's
            ``pre_selection_outcome`` stays ``""``. It may be a
            DIFFERENT row than ``served``; the elected head is the SAME
            in both comparisons.

    Returns:
        The :class:`HeadGuardReport`.
    """
    try:
        name = bare_skill_name(skill_name)
        scope = getattr(served, "project_id", None)
        if scope is None:
            scope = project_id
        rows = await rows_provider(name, scope)
        # F6 — the DB-touching part (the P5 belt's A/B reads) runs OFF
        # the event loop; the resolver itself stays SYNC-callable.
        resolution = await asyncio.to_thread(
            resolve_head_with_scope_class,
            rows,
            project_id=scope,
            name=name,
            skill_repo=skill_repo,
            ab_test_repo=ab_test_repo,
        )
        report = compare_served_to_head(
            served=served,
            head=resolution.head,
            skill_name=name,
            project_id=scope,
            load_class=load_class,
            scope_class=resolution.scope_class,
            cross_scope_row_ids=resolution.cross_scope_row_ids,
        )
        if pre_selection_body is not None:
            # F2 — the SECOND comparison against the SAME elected head
            # (ONE resolution, TWO comparisons — the head is NOT
            # resolved twice).
            pre_report = compare_served_to_head(
                served=pre_selection_body,
                head=resolution.head,
                skill_name=name,
                project_id=scope,
                load_class=load_class,
                scope_class=resolution.scope_class,
                cross_scope_row_ids=resolution.cross_scope_row_ids,
            )
            report = _dc_replace(
                report,
                pre_selection_outcome=pre_report.outcome,
                pre_selection_mismatch_kind=pre_report.mismatch_kind,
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
    _emit_pre_selection_detection(report)
    return report


def _emit_pre_selection_detection(report: HeadGuardReport) -> None:
    """The F2 DETECTION line — the BACKWARD case becomes detectable.

    The arc's motivating defect was a body that WOULD have been served
    and was stale: the guard only ever compared the body actually
    SERVED, so that backward case never fired the mismatch counter or
    the mismatch event. The pre-selection comparison (F2) observes it;
    THIS function makes it count and speak. The pre-selection verdict
    NEVER produces a refusal — ``refusal`` stays about ``served``.

    THE COUNTER COUNTS LOADS, NOT OBSERVATIONS. One explicit load may
    produce TWO observations of the SAME physical staleness: the seam
    (R2) hands the guard the very body it served as the
    pre-selection body, so the served verdict AND the pre-selection
    verdict can both be a mismatch about ONE body. The operator's
    counter must count the LOAD once. So:

    * the SERVED verdict is already a mismatch → this load is counted
      (by :func:`_emit`) and the pre-selection observation adds nothing
      to the count → the pre-selection EMIT IS SUPPRESSED (no second
      counter bump, no second event);
    * the served verdict is NOT a mismatch (the BACKWARD case: the
      resolver upgraded the body, so served == head and only the
      pre-selection body is stale) → the pre-selection observation is
      the ONLY evidence → it fires, exactly once.

    The REPORT is unaffected either way: ``pre_selection_outcome`` /
    ``pre_selection_mismatch_kind`` stay truthful — they are facts
    about the body, and they are observed either way.
    """
    try:
        if report.pre_selection_outcome != OUTCOME_MISMATCH:
            return
        # ONE LOAD COUNTS ONCE — the served verdict already counted it.
        if report.outcome == OUTCOME_MISMATCH:
            return
        record_head_mismatch(
            skill_id=report.served_skill_id,
            skill_name=report.skill_name,
            reason=report.pre_selection_mismatch_kind,
        )
        logger.warning(
            "[SkillLoadHeadGuard] the PRE-SELECTION body this load would "
            "have served is NOT the servable head (the backward case, "
            "now detected): skill=%s "
            "pre_selection_outcome=%s pre_selection_mismatch_kind=%s "
            "served_id=%s head_id=%s head_generation=%s load_class=%s "
            "(reported only - the served body's verdict is unaffected)",
            report.skill_name,
            report.pre_selection_outcome,
            report.pre_selection_mismatch_kind or "-",
            report.served_skill_id,
            report.head_skill_id or "-",
            report.head_generation if report.head_generation is not None else "-",
            report.load_class or "-",
            extra={"event": "skill_explicit_load_pre_selection_mismatch"},
        )
    except Exception:  # pragma: no cover — observability never breaks
        pass


def _emit(report: HeadGuardReport) -> None:
    """Emit the operator-visible line(s) for a report.

    House convention: ``logger.warning("<subject> …", extra={"event":
    "<stable_event>"})``. Each verdict has its OWN stable event name:
    the mismatch line, the cross-scope isolation line, and the
    destructive refusal line.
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
                "NOT the servable head: skill=%s "
                "served_id=%s served_version=%s served_generation=%s "
                "head_id=%s head_version=%s head_generation=%s "
                "generation_delta=%s digest_match=%s head_scope=%s "
                "head_scope_class=%s "
                "load_class=%s destructive=%s class_keys=%s "
                "executabilities=%s missing_markers=%s "
                "markers_status=%s",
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
                report.head_scope_class or "-",
                report.load_class,
                report.destructive_classification or "-",
                ",".join(report.class_keys) or "-",
                ",".join(report.executabilities) or "-",
                ",".join(report.missing_protection_markers) or "-",
                report.protection_markers_status or "-",
                extra={"event": "skill_explicit_load_head_mismatch"},
            )
        elif report.outcome == OUTCOME_HEAD_UNRESOLVABLE:
            logger.info(
                "[SkillLoadHeadGuard] no servable head could "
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

        # THE CROSS-SCOPE ISOLATION FLAG (⑥). It is INDEPENDENT of the
        # staleness verdict: another project's row is never elected as
        # the reference body and never enters a version comparison, but
        # it is NEVER silently dropped — it has its own reason token and
        # its own log event.
        if report.head_scope_class == HEAD_SCOPE_OTHER_PROJECT:
            logger.warning(
                "[SkillLoadHeadGuard] cross-scope isolation break: the "
                "newest revision of this name lives in ANOTHER project "
                "(reason=%s): skill=%s served_id=%s scope=%s "
                "other_project_rows=%s head_id=%s head_generation=%s "
                "outcome=%s (the other-project row is never elected and "
                "never compared against)",
                REASON_CROSS_SCOPE_ISOLATION,
                report.skill_name,
                report.served_skill_id,
                report.scope_project_id,
                ",".join(report.cross_scope_row_ids) or "-",
                report.head_skill_id or "-",
                report.head_generation
                if report.head_generation is not None
                else "-",
                report.outcome,
                extra={"event": "skill_explicit_load_cross_scope_isolation"},
            )

        # THE DESTRUCTIVE REFUSAL (D1). The explicit load is REFUSED
        # with a typed token; the stale body is NOT injected.
        if report.refusal:
            record_stale_destructive_refusal(
                skill_id=report.served_skill_id,
                skill_name=report.skill_name,
                head_skill_id=report.head_skill_id,
                reason=report.mismatch_kind,
            )
            logger.warning(
                "[SkillLoadHeadGuard] REFUSING the explicit load of a "
                "STALE destructive-capability body: skill=%s served_id=%s "
                "served_generation=%s head_id=%s head_generation=%s "
                "head_scope=%s head_scope_class=%s destructive=%s "
                "class_keys=%s executabilities=%s missing_markers=%s "
                "reason=%s token=%s",
                report.skill_name,
                report.served_skill_id,
                report.served_generation,
                report.head_skill_id,
                report.head_generation,
                report.head_project_id,
                report.head_scope_class or "-",
                report.destructive_classification or "-",
                ",".join(report.class_keys) or "-",
                ",".join(report.executabilities) or "-",
                ",".join(report.missing_protection_markers) or "-",
                report.mismatch_kind or "-",
                report.refusal,
                extra={
                    "event": "skill_explicit_load_stale_destructive_refused"
                },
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
    "DESTRUCTIVE_SCOPES",
    "DESTRUCTIVE_SKILL_CLASS_DELEGATING",
    "DESTRUCTIVE_SKILL_CLASS_EXECUTES",
    "EXECUTABILITY_NOT_IN_REGISTRY",
    "EXECUTABILITY_UNRESOLVED_BY_SEAM",
    "HEAD_SCOPE_OTHER_PROJECT",
    "HEAD_SCOPE_SAME_SCOPE",
    "HEAD_SCOPE_SYSTEM_DEFAULT",
    "HeadGuardReport",
    "HeadResolution",
    "LOAD_CLASS_DB_ROW",
    "LOAD_CLASS_FILE_SOURCE",
    "LOAD_CLASS_PF_FILE_CANON",
    "MISMATCH_DIGEST",
    "MISMATCH_GENERATION",
    "OUTCOME_AB_ARM_ALLOCATION",
    "OUTCOME_BODY_IDENTICAL",
    "OUTCOME_CROSS_SCOPE_ISOLATION",
    "OUTCOME_ERROR",
    "OUTCOME_HEAD_UNRESOLVABLE",
    "OUTCOME_MATCH",
    "OUTCOME_MISMATCH",
    "PROTECTION_MARKERS_STATUS_NOT_APPLICABLE",
    "PROTECTION_MARKERS_STATUS_RESOLVED",
    "PROTECTION_MARKERS_STATUS_UNRESOLVED",
    "PROTECTION_MARKERS_UNRESOLVED_BY_SEAM",
    "REASON_CROSS_SCOPE_ISOLATION",
    "SKILL_EXPLICIT_LOAD_HEAD_MISMATCH_TOTAL",
    "SKILL_EXPLICIT_LOAD_STALE_DESTRUCTIVE_REFUSED_TOTAL",
    "SKILL_STALE_DESTRUCTIVE_HEAD",
    "ScopeLocalHead",
    "bare_skill_name",
    "body_digest",
    "check_explicit_load_head",
    "class_executability",
    "classify_destructive_capability",
    "compare_served_to_head",
    "destructive_class_keys",
    "get_head_mismatch_total",
    "get_stale_destructive_refusal_total",
    "is_shared_head_candidate",
    "load_disk_class_registry",
    "load_protection_markers",
    "missing_protection_markers",
    "protection_markers_status",
    "record_head_mismatch",
    "record_stale_destructive_refusal",
    "reset_head_mismatch_total",
    "reset_stale_destructive_refusal_total",
    "resolve_head_with_scope_class",
    "resolve_scope_local_servable_head",
    "system_default_project_id",
]
