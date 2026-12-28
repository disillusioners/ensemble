"""S1 — the SELECTION resolver: serve the ACTIVE HEAD, not the cohort arm.

WHAT THIS MODULE IS
-------------------
The ONE resolver that decides WHICH row a serving path delivers for a
skill name.  It is called by exactly three serving boundaries (the
S1 spec §1.4 "one resolver, three call sites" rule):

* **P1** ``daemon/services/skill_clone_service.py``
  ``clone_on_miss_sync`` — the live explicit-path resolver;
* **P2** ``daemon/services/skill_injection_service.py``
  ``_resolve_servable_sibling`` — the "freshest SERVABLE row";
* **P6** ``daemon/services/context_messages.py``
  ``_build_auto_load_block`` — the auto-load RENDER boundary (a
  SECOND serve boundary that bypasses P1/P2).

THE CURE, IN ONE SENTENCE
--------------------------
When the row the serving path would deliver is **BEHIND** the ACTIVE
head of the same name, deliver the head instead — and only for skills
in the destructive-class registry.

THE ALGORITHM (S1 spec §0, R0–R10)
----------------------------------
::

    R0  Resolve the family's servable rows in the serving scope,
        ordered (generation DESC, created_at DESC, id ASC).
        served := rows[0].
    R1  head_same  := highest-generation servable row with
        status='active' in the serving scope.
        head_sys   := same, in the __system_default__ scope — the
        CANONICAL head scope.
        head_other := same, in ANY other project — NEVER selected.
    R2  head := the higher-generation of head_same / head_sys.
        (TIES RESOLVE TO head_same — the serving scope wins a tie;
        see the NOTE below.)
    R3  scope_class := SAME_SCOPE | SYSTEM_DEFAULT | OTHER_PROJECT |
        NO_HEAD.
    R4  direction := compare served vs head by sha256(content) +
        generation: IDENTICAL | FORWARD | BACKWARD | DIVERGENT.
    R5  If the skill is NOT in the destructive-class registry -> S1
        does not change selection (warn-only).
    R6  If scope_class == OTHER_PROJECT -> REFUSE (typed).
    R7  If scope_class == NO_HEAD -> ruling B (§7).
    R8  If direction == BACKWARD or IDENTICAL -> SERVE THE HEAD.
    R9  If direction == FORWARD / DIVERGENT -> ruling A (§6).
    R10 Never refuse on `status == 'ab_testing'` as such; never strand
        a name; never serve another project's body.

TWO READINGS OF THE SPEC (both reported to the owner)
------------------------------------------------------
1. **The generation tie.**  The spec's §0 summary says "head_sys wins
   ties"; its §2 R2 says "Ties (equal generation) resolve to
   head_same — the serving scope wins a tie; it is the narrower
   change", and its §12 G5 records the tie ruling as OPEN with "The
   spec chooses the serving scope (R2)".  This module follows §2 R2
   (the serving scope wins a tie), because §2 is the normative
   section and G5 names §2 as the spec's choice.
2. **The scope class of the ELECTED head.**  The spec's R3 table
   conditions ``SAME_SCOPE`` on "head_same exists", while its §9.4
   (the worked example) classifies a family that HAS a head_same as
   ``SYSTEM_DEFAULT`` because ``head_sys`` WON the election.  This
   module classifies by the **elected head's** scope — the reading
   §9.4 uses and the only one consistent with R2 (if head_sys wins,
   the scope class is the scope the head actually lives in).

RULING A (R9) — PRESERVE THE COHORT ARM
---------------------------------------
Every measured family that has a head is FORWARD (the served arm's
generation is strictly greater than the head's), and the pinned cases
are LIVE cohorts.  A uniform flip would therefore serve an OLDER body
in every case — the cure would manufacture the defect.  A FORWARD /
DIVERGENT arm is PRESERVED, with the typed warning
``head_preferred_cohort_forward``.

RULING B (R7) — ORDERED: (iii) -> (i), PLUS A NARROW CARVE-OUT
----------------------------------------------------------------
::

    B1  If head_sys exists -> serve head_sys (canonical scope).
    B2  Else if scope_class == OTHER_PROJECT -> REFUSE
        (destructive_head_scope_isolation_break).
    B3  Else (NO_HEAD) -> SERVE THE SERVED ROW with a loud typed
        warning (head_unavailable_no_scope_head).  Never strand a
        name.
    B4  EXCEPTION (destructive class only): if the skill is in the
        destructive registry AND no head exists ANYWHERE AND the
        marker spec cannot confirm the served body's protection
        markers -> REFUSE (destructive_head_unavailable).  If the
        marker spec IS available and confirms the served body, serve
        it with the warning (B3) as usual.

THIS MODULE IS A LEAF
---------------------
Import-time inert: nothing is read from disk or the store until a
resolution actually runs, and the marker spec is read LAZILY and
CACHED (like ``daemon/services/skill_load_head_guard.py``'s own
marker loader).  It NEVER raises out of a serving path: the typed
refusals are raised by :func:`resolve_head_preferred_row` and are
caught by :func:`resolve_for_serving`, which the call sites use; any
other internal failure degrades to "serve what the caller had".

THE CLASS REGISTRY IS NOT HERE
------------------------------
The skill -> ``class_key`` map lives in
:mod:`daemon.services.skill_class_registry` — the ONE enumeration
surface.  This module READS it; it holds no copy of the table and no
prose list of skill names.
"""

from __future__ import annotations

import hashlib
import json
import logging
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional, Sequence

from .skill_class_registry import (
    destructive_class_keys,
    is_destructive_class_skill,
)
from .skill_deactivation_manifest import is_excluded_from_injection
from .skill_lane_refusal import SkillLaneRefused
from .skill_load_head_guard import system_default_project_id
from .skill_load_head_guard import (
    is_shared_head_candidate as guard_is_shared_head_candidate,
)

logger = logging.getLogger(__name__)


# ================================================================
# THE VOCABULARY
# ================================================================

#: The head lives in the CALLER's own scope.
SCOPE_SAME_SCOPE: str = "SAME_SCOPE"

#: The head lives in the ``__system_default__`` scope — the CANONICAL
#: head scope.  A flip TO it is legitimate, never contamination.
SCOPE_SYSTEM_DEFAULT: str = "SYSTEM_DEFAULT"

#: The only head lives in ANOTHER project — a cross-scope ISOLATION
#: BREAK.  The body is never served.
SCOPE_OTHER_PROJECT: str = "OTHER_PROJECT"

#: No head anywhere.  The name is never stranded (ruling B).
SCOPE_NO_HEAD: str = "NO_HEAD"

#: The served row and the head carry the SAME body digest.
DIRECTION_IDENTICAL: str = "IDENTICAL"

#: The served row is NEWER than the head (generation).
DIRECTION_FORWARD: str = "FORWARD"

#: The served row is OLDER than the head (generation) — THE DEFECT.
DIRECTION_BACKWARD: str = "BACKWARD"

#: Same generation, different body digest.
DIRECTION_DIVERGENT: str = "DIVERGENT"

#: There is no head to compare against.
DIRECTION_NONE: str = "NONE"

#: Deliver the elected head (the cure).
ACTION_SERVE_HEAD: str = "SERVE_HEAD"

#: Deliver the row the serving path would have delivered (unchanged).
ACTION_SERVE_SERVED: str = "SERVE_SERVED"

#: Deliver NOTHING — the typed refusal stands.
ACTION_REFUSE: str = "REFUSE"

#: The agent-visible envelope prefix.  The house shape is
#: ``"ERROR: skill load failed: "`` for EVERY envelope — including
#: the warnings and the informational ones — so an existing parser
#: still recognises the shape; the STABLE TOKEN inside the
#: parentheses is what makes the KIND machine-readable.
ENVELOPE_PREFIX: str = "ERROR: skill load failed: "

#: The stable token for "the served row was replaced by the head".
REASON_HEAD_PREFERRED: str = "head_preferred"

#: The stable token for "the cohort arm is preserved".
REASON_COHORT_FORWARD: str = "head_preferred_cohort_forward"

#: The stable token for "no head could be established anywhere".
REASON_NO_SCOPE_HEAD: str = "head_unavailable_no_scope_head"

#: The stable token for "the served row was replaced by the canonical
#: scope's head".
REASON_SCOPE_SWITCHED: str = "head_scope_switched_to_system_default"

#: The stable token for "the marker spec could not be resolved".
REASON_MARKER_SPEC_UNAVAILABLE: str = "marker_spec_unavailable"

#: The stable token for "the only head is another project's body".
REASON_ISOLATION_BREAK: str = "destructive_head_scope_isolation_break"

#: The stable token for "no head anywhere and the marker spec cannot
#: confirm the served body".
REASON_HEAD_UNAVAILABLE: str = "destructive_head_unavailable"

#: The stable token for "the skill is not in the destructive-class
#: registry, so S1 does not change the selection".
REASON_NOT_IN_REGISTRY: str = "not_in_destructive_class_registry"


# ================================================================
# THE TYPED SHAPES (spec §5.2)
# ================================================================


class SkillHeadSelectionRefused(SkillLaneRefused):
    """Base for every S1 refusal. ``reason`` is the stable token.

    The token is readable OFF THE CLASS (it is a class attribute), so
    a caller matches on the concept, never on a literal it copied.
    """

    reason: str = "skill_head_selection_refused"


class DestructiveHeadScopeIsolationBreak(SkillHeadSelectionRefused):
    """The only head is ANOTHER PROJECT's body — serving it is refused."""

    reason: str = REASON_ISOLATION_BREAK


class DestructiveHeadUnavailable(SkillHeadSelectionRefused):
    """No head anywhere and the marker spec cannot confirm the body."""

    reason: str = REASON_HEAD_UNAVAILABLE


class DestructiveMarkerSpecUnavailable(SkillHeadSelectionRefused):
    """The checked-in marker spec could not be resolved."""

    reason: str = REASON_MARKER_SPEC_UNAVAILABLE


@dataclass(frozen=True)
class SkillHeadSelectionWarning:
    """A non-fatal, counted S1 signal — a VALUE OBJECT, not an exception.

    Attributes:
        reason: The stable token (the machine-readable kind).
        detail: The human text (also ``str(warning)``).
    """

    reason: str
    detail: str

    def __str__(self) -> str:  # pragma: no cover - trivial
        return self.detail


@dataclass(frozen=True)
class HeadResolution:
    """The outcome of ONE head resolution.

    Attributes:
        row: THE ROW TO DELIVER.  ``None`` when the resolution is a
            refusal (the caller delivers nothing) or when there was no
            servable row at all.
        head_row: The elected head — the servable ``status='active'``
            row in a legitimate scope.  ``None`` when no such row
            exists.
        served_row: The row the serving path WOULD have delivered
            without S1.  ``None`` when there was none.
        scope_class: ``SAME_SCOPE`` / ``SYSTEM_DEFAULT`` /
            ``OTHER_PROJECT`` / ``NO_HEAD``.
        direction: ``IDENTICAL`` / ``FORWARD`` / ``BACKWARD`` /
            ``DIVERGENT`` / ``NONE``.
        reason: The stable token of the outcome.
        action: ``SERVE_HEAD`` / ``SERVE_SERVED`` / ``REFUSE``.
        warning: The warning value object, when one was emitted.
        refusal: The typed refusal, when the resolution refuses.
        class_keys: The destructive class keys the skill maps to (the
            registry is the ONLY source; never a prose list).
        marker_present: How many of the skill's protection markers the
            DELIVERED body carries — ``None`` when the marker spec was
            not resolvable (NEVER a fabricated count).
        marker_total: How many markers the spec declares for the skill
            — ``None`` when the spec was not resolvable.
    """

    row: Any = None
    head_row: Any = None
    served_row: Any = None
    scope_class: str = SCOPE_NO_HEAD
    direction: str = DIRECTION_NONE
    reason: str = ""
    action: str = ACTION_SERVE_SERVED
    warning: Optional[SkillHeadSelectionWarning] = None
    refusal: Optional[SkillHeadSelectionRefused] = None
    class_keys: tuple[str, ...] = ()
    marker_present: Optional[int] = None
    marker_total: Optional[int] = None
    scope_switched: bool = False


# ================================================================
# THE COUNTERS (spec §5.3) — house pattern, NEVER raise
# ================================================================

#: The head replaced the served row.
SKILL_HEAD_SELECTION_FLIP_TOTAL: str = "skill_head_selection_flip_total"

#: A warning was emitted (arm preserved / no head / marker spec).
SKILL_HEAD_SELECTION_WARN_TOTAL: str = "skill_head_selection_warn_total"

#: A refusal was raised.
SKILL_HEAD_SELECTION_REFUSED_TOTAL: str = "skill_head_selection_refused_total"

#: ``scope_class == OTHER_PROJECT`` — a cross-scope isolation break.
SKILL_HEAD_SELECTION_ISOLATION_BREAK_TOTAL: str = (
    "skill_head_selection_isolation_break_total"
)

_total_flip: int = 0
_total_warn: int = 0
_total_refused: int = 0
_total_isolation_break: int = 0
_lock = threading.Lock()


def _bump(counter: str, *, skill_name: str, reason: str) -> int:
    """Bump ONE lock-guarded total and log one line. NEVER raises."""
    global _total_flip, _total_warn, _total_refused, _total_isolation_break
    try:
        with _lock:
            if counter == SKILL_HEAD_SELECTION_FLIP_TOTAL:
                _total_flip += 1
                new_total = _total_flip
            elif counter == SKILL_HEAD_SELECTION_WARN_TOTAL:
                _total_warn += 1
                new_total = _total_warn
            elif counter == SKILL_HEAD_SELECTION_ISOLATION_BREAK_TOTAL:
                _total_isolation_break += 1
                new_total = _total_isolation_break
            else:
                _total_refused += 1
                new_total = _total_refused
        logger.info(
            "%s=%d skill_name=%s reason=%s",
            counter,
            new_total,
            skill_name or "-",
            reason or "-",
        )
        return new_total
    except Exception as e:  # pragma: no cover - observability never breaks
        logger.warning(
            "skill_head_selection counter %s could not be bumped: %s",
            counter,
            e,
        )
        return 0


def record_flip(
    *, skill_name: str = "", reason: str = REASON_HEAD_PREFERRED
) -> int:
    """Record one head-preferred flip (the head replaced the served row)."""
    return _bump(
        SKILL_HEAD_SELECTION_FLIP_TOTAL,
        skill_name=skill_name,
        reason=reason,
    )


def record_warn(*, skill_name: str = "", reason: str = "") -> int:
    """Record one emitted warning."""
    return _bump(
        SKILL_HEAD_SELECTION_WARN_TOTAL,
        skill_name=skill_name,
        reason=reason,
    )


def record_refused(*, skill_name: str = "", reason: str = "") -> int:
    """Record one raised refusal."""
    return _bump(
        SKILL_HEAD_SELECTION_REFUSED_TOTAL,
        skill_name=skill_name,
        reason=reason,
    )


def record_isolation_break(
    *, skill_name: str = "", reason: str = REASON_ISOLATION_BREAK
) -> int:
    """Record one cross-scope isolation break."""
    return _bump(
        SKILL_HEAD_SELECTION_ISOLATION_BREAK_TOTAL,
        skill_name=skill_name,
        reason=reason,
    )


def get_flip_total() -> int:
    """The current flip total."""
    try:
        with _lock:
            return _total_flip
    except Exception:  # pragma: no cover
        return 0


def get_warn_total() -> int:
    """The current warning total."""
    try:
        with _lock:
            return _total_warn
    except Exception:  # pragma: no cover
        return 0


def get_refused_total() -> int:
    """The current refusal total."""
    try:
        with _lock:
            return _total_refused
    except Exception:  # pragma: no cover
        return 0


def get_isolation_break_total() -> int:
    """The current isolation-break total."""
    try:
        with _lock:
            return _total_isolation_break
    except Exception:  # pragma: no cover
        return 0


def reset_totals() -> None:
    """Reset every counter (test seam). NEVER raises."""
    global _total_flip, _total_warn, _total_refused, _total_isolation_break
    try:
        with _lock:
            _total_flip = 0
            _total_warn = 0
            _total_refused = 0
            _total_isolation_break = 0
    except Exception:  # pragma: no cover
        pass


# ================================================================
# THE MARKER SPEC (spec §4.3)
# ================================================================

#: The checked-in marker spec's file name.
MARKER_SPEC_FILENAME: str = "destructive_marker_spec.json"

#: Where the marker spec may live, in probe order.  The FIRST entry is
#: the packaging lane's future slot (``scripts/maintenance/``) — a
#: file there is only allowed once the packaging lane DECLARES it in
#: ``scripts/upgrade/executor_family.sh`` (the build-time census
#: REFUSES TO STAGE an undeclared file in that directory), so the
#: daemon-side leaf beside this module is the checked-in home today.
#: When the packaging lane relocates the spec, the loader picks it up
#: with NO code change.
_MARKER_SPEC_CANDIDATES: tuple[tuple[str, ...], ...] = (
    ("scripts", "maintenance", "destructive_marker_spec.yaml"),
    ("scripts", "maintenance", "destructive_marker_spec.json"),
    ("daemon", "services", "destructive_marker_spec.json"),
)

#: The status returned when the marker spec could not be reached.
MARKER_SPEC_UNRESOLVED: str = "marker_spec_unavailable"

_marker_spec_cache: Optional[dict[str, tuple[str, ...]]] = None
_marker_spec_loaded: bool = False
_marker_spec_lock = threading.Lock()


def _repo_root() -> Optional[Path]:
    """The repository root — derived from this module's own path."""
    try:
        return Path(__file__).resolve().parents[2]
    except Exception:  # pragma: no cover - the seam degrades
        return None


def _read_marker_spec_file(path: Path) -> Optional[dict[str, tuple[str, ...]]]:
    """Read ONE marker-spec file. ``None`` when it cannot be parsed."""
    try:
        raw = path.read_text(encoding="utf-8")
    except Exception:  # noqa: BLE001 — the seam degrades, never raises
        return None
    try:
        data = json.loads(raw)
    except Exception:  # noqa: BLE001 — an unreadable spec is unresolved
        return None
    if not isinstance(data, dict):
        return None
    skills = data.get("skills")
    if not isinstance(skills, dict):
        return None
    out: dict[str, tuple[str, ...]] = {}
    for name, markers in skills.items():
        if not isinstance(name, str) or not isinstance(markers, list):
            continue
        out[name] = tuple(str(m) for m in markers)
    return out


def load_destructive_marker_spec() -> Optional[dict[str, tuple[str, ...]]]:
    """The checked-in marker spec — LAZY, CACHED, FAIL-SOFT.

    Returns the ``{skill name: (marker, ...)}`` map, or ``None`` when
    the spec cannot be resolved from a checked-in source.  ``None``
    means "the marker count is UNKNOWN" — never "0 markers missing"
    and never "the body is safe".
    """
    global _marker_spec_cache, _marker_spec_loaded
    with _marker_spec_lock:
        if _marker_spec_loaded:
            return _marker_spec_cache
    root = _repo_root()
    spec: Optional[dict[str, tuple[str, ...]]] = None
    if root is not None:
        for parts in _MARKER_SPEC_CANDIDATES:
            candidate = root.joinpath(*parts)
            if not candidate.is_file():
                continue
            spec = _read_marker_spec_file(candidate)
            if spec is not None:
                break
    with _marker_spec_lock:
        _marker_spec_cache = spec
        _marker_spec_loaded = True
    if spec is None:
        logger.warning(
            "[SkillHeadSelection] the destructive marker spec could not "
            "be resolved from a checked-in source — the marker count is "
            "UNKNOWN (reason=%s; never fabricates a count).",
            REASON_MARKER_SPEC_UNAVAILABLE,
        )
    return spec


def reset_marker_spec_cache() -> None:
    """Forget the cached marker spec (test seam). NEVER raises."""
    global _marker_spec_cache, _marker_spec_loaded
    try:
        with _marker_spec_lock:
            _marker_spec_cache = None
            _marker_spec_loaded = False
    except Exception:  # pragma: no cover
        pass


def marker_presence(
    name: str, body: Optional[str]
) -> Optional[tuple[int, int]]:
    """How many of the skill's protection markers the body carries.

    Returns ``(present, total)``, or ``None`` when the marker spec
    could not be resolved OR carries no entry for this skill — in
    both cases the marker count is UNKNOWN.  It NEVER returns a
    fabricated ``0``.
    """
    spec = load_destructive_marker_spec()
    if not spec:
        return None
    markers = spec.get(name)
    if not markers:
        return None
    text = body or ""
    present = sum(1 for marker in markers if marker in text)
    return (present, len(markers))


def marker_spec_status(name: str) -> str:
    """``resolved`` / ``not-applicable`` / ``marker_spec_unavailable``.

    F7 — the marker-spec token is UNIFIED with the guard half's
    (:data:`daemon.services.skill_load_head_guard.
    PROTECTION_MARKERS_STATUS_UNRESOLVED`): ONE spelling for the ONE
    condition. The B4 branch still compares on
    :data:`MARKER_SPEC_UNRESOLVED`, whose VALUE is now the unified
    token.
    """
    spec = load_destructive_marker_spec()
    if not spec:
        return MARKER_SPEC_UNRESOLVED
    if name in spec:
        return "resolved"
    return "not-applicable"


# ================================================================
# THE ENVELOPES (spec §5.2)
# ================================================================


def _scope_label(project_id: Optional[str]) -> str:
    """A human label for a scope id."""
    return project_id or "-"


def _row_id(row: Any) -> str:
    """The row's id as text (never an exception)."""
    try:
        return str(getattr(row, "id", "") or "")
    except Exception:  # pragma: no cover
        return ""


def _row_generation(row: Any) -> int:
    """The row's generation as an int (never an exception)."""
    try:
        value = getattr(row, "generation", 0)
        return int(value) if value is not None else 0
    except Exception:  # pragma: no cover
        return 0


def _row_content(row: Any) -> str:
    """The row's body as text (never an exception)."""
    try:
        return str(getattr(row, "content", "") or "")
    except Exception:  # pragma: no cover
        return ""


def _row_group(row: Any) -> str:
    """The row's A/B group id (never an exception)."""
    try:
        return str(getattr(row, "ab_test_group", "") or "")
    except Exception:  # pragma: no cover
        return ""


def _is_ab_arm(row: Any) -> bool:
    """True iff the row is an A/B arm (status ``ab_testing``)."""
    try:
        return getattr(row, "status", "") == "ab_testing"
    except Exception:  # pragma: no cover
        return False


def _served_description(row: Any) -> str:
    """How the served row is NAMED in an envelope (no group, no generation)."""
    if row is None:
        return "no row"
    if _is_ab_arm(row):
        return f"A/B cohort arm '{_row_id(row)}'"
    return f"row '{_row_id(row)}'"


def _group_text(row: Any) -> str:
    """The A/B group of the row — ``""`` when it carries none."""
    group = _row_group(row)
    return f"group '{group}'" if group else ""


def isolation_break_envelope(
    *,
    name: str,
    serving_scope: Optional[str],
    other_scope: Optional[str],
    class_keys: Sequence[str] = (),
) -> str:
    """The agent-visible envelope for a cross-scope isolation break."""
    keys = ",".join(class_keys) or "-"
    return (
        f"{ENVELOPE_PREFIX}'{name}' has no head in its own scope "
        f"({_scope_label(serving_scope)}) or in __system_default__; "
        f"the only ACTIVE head is in another project "
        f"({_scope_label(other_scope)}), and serving another project's "
        f"body is refused (reason={REASON_ISOLATION_BREAK}; "
        f"fail-closed; class_keys={keys})."
    )


def head_unavailable_envelope(
    *,
    name: str,
    served_row: Any,
    class_keys: Sequence[str] = (),
) -> str:
    """The agent-visible envelope for "no head and no verified body"."""
    keys = ",".join(class_keys) or "-"
    return (
        f"{ENVELOPE_PREFIX}'{name}' is a declared destructive class "
        f"({keys}) and no ACTIVE head exists in its scope or in "
        f"__system_default__; serving the cohort arm '{_row_id(served_row)}' "
        f"would run a destructive lane with an unverified body "
        f"(reason={REASON_HEAD_UNAVAILABLE}; fail-closed)."
    )


def no_scope_head_envelope(
    *,
    name: str,
    served_row: Any,
    serving_scope: Optional[str],
    other_scope: Optional[str] = None,
) -> str:
    """The agent-visible envelope for "no head could be established"."""
    group = _group_text(served_row)
    detail = f" ({group})" if group else ""
    tail = ""
    if other_scope:
        tail = (
            f" (the only ACTIVE head is in another project, "
            f"{_scope_label(other_scope)}, and is never served)"
        )
    return (
        f"{ENVELOPE_PREFIX}'{name}' is served from "
        f"{_served_description(served_row)}{detail}; no ACTIVE head exists "
        f"in {_scope_label(serving_scope)} or in __system_default__, so the "
        f"arm continues to be served{tail} "
        f"(reason={REASON_NO_SCOPE_HEAD}; warn-only, not a refusal)."
    )


def cohort_forward_envelope(
    *,
    name: str,
    served_row: Any,
    head_row: Any,
) -> str:
    """The agent-visible envelope for a preserved forward cohort."""
    group = _group_text(served_row)
    inner = ", ".join(part for part in (group,) if part)
    if inner:
        inner = f"{inner}, generation {_row_generation(served_row)}"
    else:
        inner = f"generation {_row_generation(served_row)}"
    return (
        f"{ENVELOPE_PREFIX}'{name}' is served from "
        f"{_served_description(served_row)} ({inner}) which is NEWER than "
        f"the ACTIVE head '{_row_id(head_row)}' (generation "
        f"{_row_generation(head_row)}); the cohort is running forward, so "
        f"the arm is preserved (reason={REASON_COHORT_FORWARD}; warn-only, "
        f"not a refusal)."
    )


def scope_switched_envelope(
    *,
    name: str,
    served_row: Any,
    head_row: Any,
    byte_identical: bool,
) -> str:
    """The agent-visible envelope for a switch to the canonical scope."""
    tail = (
        "byte-identical body, canonical scope"
        if byte_identical
        else "the canonical scope's newer body, canonical scope"
    )
    return (
        f"{ENVELOPE_PREFIX}'{name}' was served from '{_row_id(served_row)}' "
        f"(generation {_row_generation(served_row)}, project "
        f"{_scope_label(getattr(served_row, 'project_id', None))}); the "
        f"ACTIVE head '{_row_id(head_row)}' (generation "
        f"{_row_generation(head_row)}, __system_default__) is now served — "
        f"{tail} (reason={REASON_SCOPE_SWITCHED}; informational)."
    )


def marker_spec_unavailable_envelope(
    *, name: str, class_keys: Sequence[str] = ()
) -> str:
    """The agent-visible envelope for an unresolvable marker spec."""
    keys = ",".join(class_keys) or "-"
    return (
        f"{ENVELOPE_PREFIX}the marker spec for '{name}' (class {keys}) "
        f"could not be resolved from a checked-in source; the marker "
        f"count is UNKNOWN and no safety claim is made "
        f"(reason={REASON_MARKER_SPEC_UNAVAILABLE}; never fabricates a "
        f"marker count)."
    )


# ================================================================
# THE RESOLVER
# ================================================================


def _as_int(value: Any, default: int = 0) -> int:
    """An int from any value (never an exception)."""
    try:
        if value is None:
            return default
        return int(value)
    except Exception:  # pragma: no cover
        return default


def _as_text(value: Any) -> str:
    """Text from any value (never an exception)."""
    try:
        return "" if value is None else str(value)
    except Exception:  # pragma: no cover
        return ""


def _project_of(row: Any) -> Optional[str]:
    """The row's owning scope."""
    try:
        value = getattr(row, "project_id", None)
        return value if value is None else str(value)
    except Exception:  # pragma: no cover
        return None


def _is_servable(row: Any) -> bool:
    """Servable AND not a declared-disposition artifact.

    The ONE servable predicate is
    :func:`daemon.repositories.skill.repository.is_servable_skill`; the
    declared-disposition filter is the companion the explicit-load
    guard already applies (``is_excluded_from_injection``): a
    tooling artifact is never injected, so it can never be the
    reference body either.
    """
    try:
        from ..repositories.skill.repository import is_servable_skill

        if not is_servable_skill(row):
            return False
    except Exception:  # pragma: no cover - the seam degrades
        return False
    try:
        if is_excluded_from_injection(row):
            return False
    except Exception:  # pragma: no cover - the seam degrades
        return False
    return True


def _order_key(row: Any) -> tuple[int, str, str]:
    """The ORDER the repository uses: generation DESC, created_at DESC,
    id ASC."""
    return (
        -_as_int(getattr(row, "generation", 0)),
        _as_text(getattr(row, "created_at", "")),
        _as_text(getattr(row, "id", "")),
    )


def _body_digest(row: Any) -> str:
    """The sha256 of the row's body — the identity channel S1 uses.

    NEVER the ``version:`` frontmatter string: the spec forbids
    identifying a body by its version (that channel is blind to two
    rows that carry the same version string).
    """
    try:
        return hashlib.sha256(_row_content(row).encode("utf-8")).hexdigest()
    except Exception:  # pragma: no cover
        return ""


def _is_head_candidate(
    row: Any,
    skill_repo: Any = None,
    ab_test_repo: Any = None,
) -> bool:
    """True iff the row may be elected a HEAD.

    F1 — THE SHARED ELECTION. This is a thin DELEGATION to the guard
    half's :func:`daemon.services.skill_load_head_guard.
    is_shared_head_candidate` — the ONE rule set, ONE home: servable +
    not a declared disposition + the P5 open-A/B belt, plus THIS
    resolver's ``status == 'active'`` rule (an A/B ARM is legitimate
    live state, never the ratified head). The resolver half calls it
    with ``active_only=True``; the guard half with ``False``. Neither
    half carries its own copy of the rules any more, and there is no
    import cycle (the resolver already imports the guard half; the
    guard half never imports this module).

    A head is a SERVABLE, NON-``ab_testing`` row with
    ``status='active'``.  An A/B arm is NEVER a head: the arm is
    legitimate live state, and the head is the ratified body. The P5
    belt (open A/B shadow) applies when BOTH repos are given — the
    same both-repos-required rule the guard half applies; a half-wired
    seam skips the belt rather than guessing.
    """
    return guard_is_shared_head_candidate(
        row,
        skill_repo=skill_repo,
        ab_test_repo=ab_test_repo,
        active_only=True,
    )


def gather_family_rows(
    repo: Any, name: str, project_id: Optional[str]
) -> list[Any]:
    """Every row carrying ``name`` — CROSS-SCOPE only when the registry
    says the name needs it (F5).

    THE F5 GATE. ``list_by_name_all_scopes(name)`` — the cross-scope
    lister — used to run BEFORE the destructive-class registry gate, so
    the P6 auto-load site paid a cross-scope query PER AUTO-LOAD SKILL,
    FOR EVERY SKILL, ON EVERY MESSAGE. The gather is now gated on the
    ONE enumeration surface
    (:func:`daemon.services.skill_class_registry.is_destructive_class_skill`):

    * a name IN the destructive registry gathers across every scope
      (the S1 algorithm needs the whole family to elect a head and to
      detect a cross-scope isolation break);
    * a name NOT in the registry gathers SCOPE-LOCAL only
      (``list_by_name(project_id, name)``) — no cross-scope query is
      issued for it, ever.

    THE STATED COST OF THE GATE (not papered over): a NON-registry
    skill loses its CROSS-SCOPE classification entirely. Concretely:
    the resolver can no longer warn ``head_unavailable_no_scope_head``
    with an ``other_scope`` tail, nor classify
    ``OTHER_PROJECT``, for a skill outside the registry — the
    cross-scope switch warning for a non-registry skill is GONE. That
    is warn-only observability (S1 never changes the selection of a
    non-registry skill), and the explicit-load guard's own cross-scope
    reporting (which does not go through this gather) still covers the
    destructive names that matter. A repository that does not expose
    ``list_by_name_all_scopes`` still falls back to the scope-local
    lister as before.
    """
    rows: list[Any] = []
    if repo is None:
        return rows
    if is_destructive_class_skill(name):
        lister = getattr(repo, "list_by_name_all_scopes", None)
        if callable(lister):
            try:
                rows = list(lister(name) or [])
            except Exception:  # noqa: BLE001 — the seam degrades
                rows = []
    if not rows:
        scoped = getattr(repo, "list_by_name", None)
        if callable(scoped):
            try:
                rows = list(scoped(project_id, name) or [])
            except Exception:  # noqa: BLE001 — the seam degrades
                rows = []
    return rows


def _resolve_rows(
    *,
    name: str,
    project_id: Optional[str],
    rows: Sequence[Any],
    served: Any,
    skill_repo: Any = None,
    ab_test_repo: Any = None,
) -> HeadResolution:
    """The R0–R10 algorithm over an already-gathered row set.

    F1 — the head election runs through the SHARED candidate predicate
    (:func:`daemon.services.skill_load_head_guard.is_shared_head_candidate`
    via :func:`_is_head_candidate`), so the resolver half and the guard
    half elect the reference head by the SAME rule set — including the
    P5 open-A/B belt, which applies when BOTH repos are given (the
    same both-repos-required rule the guard half applies; a half-wired
    seam skips the belt rather than guessing).
    """
    system_default = system_default_project_id()
    ordered = sorted(rows or (), key=_order_key)

    in_scope = [r for r in ordered if _project_of(r) == project_id]
    sys_scope = [r for r in ordered if _project_of(r) == system_default]
    other_scope = [
        r
        for r in ordered
        if _project_of(r) not in (project_id, system_default)
    ]

    servable_in_scope = [r for r in in_scope if _is_servable(r)]
    served_row = served if served is not None else (
        servable_in_scope[0] if servable_in_scope else None
    )

    head_same = next(
        (
            r
            for r in in_scope
            if _is_head_candidate(r, skill_repo, ab_test_repo)
        ),
        None,
    )
    head_sys = next(
        (
            r
            for r in sys_scope
            if _is_head_candidate(r, skill_repo, ab_test_repo)
        ),
        None,
    )
    head_other = next(
        (
            r
            for r in other_scope
            if _is_head_candidate(r, skill_repo, ab_test_repo)
        ),
        None,
    )

    # R2 — the higher generation wins; a TIE resolves to the serving
    # scope (the narrower change).
    scope_class = SCOPE_NO_HEAD
    head: Any = None
    if head_same is not None and (
        head_sys is None
        or _as_int(getattr(head_same, "generation", 0))
        >= _as_int(getattr(head_sys, "generation", 0))
    ):
        head = head_same
        scope_class = SCOPE_SAME_SCOPE
    elif head_sys is not None:
        head = head_sys
        scope_class = SCOPE_SYSTEM_DEFAULT
    elif head_other is not None:
        scope_class = SCOPE_OTHER_PROJECT
    else:
        scope_class = SCOPE_NO_HEAD

    # R4 — the direction, by body digest + generation.  NEVER by the
    # version string.
    direction = DIRECTION_NONE
    if head is not None and served_row is not None:
        if _body_digest(served_row) == _body_digest(head):
            direction = DIRECTION_IDENTICAL
        elif _as_int(getattr(served_row, "generation", 0)) > _as_int(
            getattr(head, "generation", 0)
        ):
            direction = DIRECTION_FORWARD
        elif _as_int(getattr(served_row, "generation", 0)) < _as_int(
            getattr(head, "generation", 0)
        ):
            direction = DIRECTION_BACKWARD
        else:
            direction = DIRECTION_DIVERGENT

    class_keys = destructive_class_keys(name)
    in_registry = is_destructive_class_skill(name)

    # ── nothing to deliver ───────────────────────────────────────
    if served_row is None:
        return HeadResolution(
            row=None,
            head_row=head,
            served_row=None,
            scope_class=scope_class,
            direction=direction,
            reason="no_servable_row",
            action=ACTION_SERVE_SERVED,
            class_keys=class_keys,
        )

    # ── R5 — the destructive-class gate ───────────────────────────
    # A skill that is NOT in the registry keeps the selection it had.
    # S1 still CLASSIFIES it (and warns where the spec says it must),
    # but it never changes WHICH row is delivered.
    if not in_registry:
        warning: Optional[SkillHeadSelectionWarning] = None
        if scope_class in (SCOPE_NO_HEAD, SCOPE_OTHER_PROJECT):
            detail = no_scope_head_envelope(
                name=name,
                served_row=served_row,
                serving_scope=project_id,
                other_scope=(
                    _project_of(head_other) if head_other is not None else None
                ),
            )
            warning = SkillHeadSelectionWarning(
                reason=REASON_NO_SCOPE_HEAD, detail=detail
            )
        elif direction in (DIRECTION_FORWARD, DIRECTION_DIVERGENT):
            detail = cohort_forward_envelope(
                name=name,
                served_row=served_row,
                head_row=head,
            )
            warning = SkillHeadSelectionWarning(
                reason=REASON_COHORT_FORWARD, detail=detail
            )
        if warning is not None:
            record_warn(skill_name=name, reason=warning.reason)
            logger.warning("[SkillHeadSelection] %s", warning.detail)
        return HeadResolution(
            row=served_row,
            head_row=head,
            served_row=served_row,
            scope_class=scope_class,
            direction=direction,
            reason=REASON_NOT_IN_REGISTRY,
            action=ACTION_SERVE_SERVED,
            warning=warning,
            class_keys=class_keys,
        )

    # ── R6 — the only head is ANOTHER PROJECT's body ─────────────
    if scope_class == SCOPE_OTHER_PROJECT:
        record_isolation_break(skill_name=name, reason=REASON_ISOLATION_BREAK)
        record_refused(skill_name=name, reason=REASON_ISOLATION_BREAK)
        raise DestructiveHeadScopeIsolationBreak(
            detail=isolation_break_envelope(
                name=name,
                serving_scope=project_id,
                other_scope=(
                    _project_of(head_other) if head_other is not None else None
                ),
                class_keys=class_keys,
            )
        )

    # ── R7 — no head anywhere -> ruling B ─────────────────────────
    if scope_class == SCOPE_NO_HEAD:
        # B4 — the narrow carve-out.  It fires ONLY when the marker
        # contract can be evaluated and the served body FAILS it:
        #
        #   * the marker spec FILE cannot be resolved -> the count is
        #     UNKNOWN, the spec cannot confirm the body, and the
        #     destructive path refuses (fail-closed);
        #   * the spec resolved and declares a marker set for this
        #     skill, and the served body does NOT carry it -> refuse,
        #     naming the missing markers;
        #   * the spec resolved but declares NO marker set for this
        #     skill -> the skill has no declared protection contract,
        #     so there is no contract to violate.  Refusing there
        #     would STRAND A NAME on a technicality, which R10.2
        #     forbids; the row is served with the B3 warning.
        status = marker_spec_status(name)
        if status == MARKER_SPEC_UNRESOLVED:
            unavailable = marker_spec_unavailable_envelope(
                name=name, class_keys=class_keys
            )
            record_warn(
                skill_name=name, reason=REASON_MARKER_SPEC_UNAVAILABLE
            )
            logger.warning("[SkillHeadSelection] %s", unavailable)
            record_refused(skill_name=name, reason=REASON_HEAD_UNAVAILABLE)
            raise DestructiveHeadUnavailable(
                detail=(
                    head_unavailable_envelope(
                        name=name,
                        served_row=served_row,
                        class_keys=class_keys,
                    )
                    + " "
                    + unavailable
                )
            )
        presence = marker_presence(name, _row_content(served_row))
        if presence is not None:
            present, total = presence
            if present < total:
                # B4 — the spec resolved and it does NOT confirm the
                # served body: the destructive lane would run with an
                # unverified body.  The MISSING markers are named,
                # never counted as "0 missing".
                missing = [
                    marker
                    for marker in (load_destructive_marker_spec() or {}).get(
                        name, ()
                    )
                    if marker not in _row_content(served_row)
                ]
                record_refused(
                    skill_name=name, reason=REASON_HEAD_UNAVAILABLE
                )
                raise DestructiveHeadUnavailable(
                    detail=(
                        head_unavailable_envelope(
                            name=name,
                            served_row=served_row,
                            class_keys=class_keys,
                        )
                        + " Missing protection markers: "
                        + (", ".join(missing) or "-")
                    )
                )
        else:
            present = total = None
        detail = no_scope_head_envelope(
            name=name,
            served_row=served_row,
            serving_scope=project_id,
        )
        warning = SkillHeadSelectionWarning(
            reason=REASON_NO_SCOPE_HEAD, detail=detail
        )
        record_warn(skill_name=name, reason=warning.reason)
        logger.warning("[SkillHeadSelection] %s", warning.detail)
        return HeadResolution(
            row=served_row,
            head_row=None,
            served_row=served_row,
            scope_class=scope_class,
            direction=direction,
            reason=REASON_NO_SCOPE_HEAD,
            action=ACTION_SERVE_SERVED,
            warning=warning,
            class_keys=class_keys,
            marker_present=present,
            marker_total=total,
        )

    # ── R8 / R9 — a head exists ───────────────────────────────────
    if direction in (DIRECTION_BACKWARD, DIRECTION_IDENTICAL):
        # R8 — THE CURE: deliver the head.
        record_flip(skill_name=name, reason=REASON_HEAD_PREFERRED)
        scope_switched = scope_class == SCOPE_SYSTEM_DEFAULT and (
            _project_of(served_row) != _project_of(head)
        )
        warning = None
        if scope_switched:
            detail = scope_switched_envelope(
                name=name,
                served_row=served_row,
                head_row=head,
                byte_identical=(
                    _body_digest(served_row) == _body_digest(head)
                ),
            )
            warning = SkillHeadSelectionWarning(
                reason=REASON_SCOPE_SWITCHED, detail=detail
            )
            record_warn(skill_name=name, reason=warning.reason)
            logger.info("[SkillHeadSelection] %s", warning.detail)
        presence = marker_presence(name, _row_content(head))
        logger.info(
            "[SkillHeadSelection] served the ACTIVE head for '%s': "
            "served_id=%s generation=%s -> head_id=%s generation=%s "
            "scope=%s scope_class=%s direction=%s markers=%s/%s",
            name,
            _row_id(served_row),
            _row_generation(served_row),
            _row_id(head),
            _row_generation(head),
            project_id,
            scope_class,
            direction,
            presence[0] if presence else "UNKNOWN",
            presence[1] if presence else "UNKNOWN",
        )
        return HeadResolution(
            row=head,
            head_row=head,
            served_row=served_row,
            scope_class=scope_class,
            direction=direction,
            reason=REASON_HEAD_PREFERRED,
            action=ACTION_SERVE_HEAD,
            warning=warning,
            class_keys=class_keys,
            marker_present=presence[0] if presence else None,
            marker_total=presence[1] if presence else None,
            scope_switched=scope_switched,
        )

    # R9 — ruling A: the cohort is running forward; the arm is kept.
    detail = cohort_forward_envelope(
        name=name,
        served_row=served_row,
        head_row=head,
    )
    warning = SkillHeadSelectionWarning(reason=REASON_COHORT_FORWARD, detail=detail)
    record_warn(skill_name=name, reason=warning.reason)
    logger.warning("[SkillHeadSelection] %s", warning.detail)
    return HeadResolution(
        row=served_row,
        head_row=head,
        served_row=served_row,
        scope_class=scope_class,
        direction=direction,
        reason=REASON_COHORT_FORWARD,
        action=ACTION_SERVE_SERVED,
        warning=warning,
        class_keys=class_keys,
    )


def resolve_head_preferred_row(
    name: str,
    project_id: Optional[str],
    repo: Any = None,
    *,
    rows: Optional[Sequence[Any]] = None,
    served: Any = None,
    ab_test_repo: Any = None,
) -> HeadResolution:
    """Resolve WHICH row the serving path should deliver for ``name``.

    Args:
        name: The bare family key.
        project_id: The serving scope.
        repo: The skill repository (duck-typed: ``list_by_name_all_scopes``
            / ``list_by_name``).  Ignored when ``rows`` is given.
        rows: The already-gathered rows for the name (every scope).
        served: The row the serving path WOULD deliver.  ``None`` ⇒ the
            resolver derives it (the freshest servable row in the
            serving scope).
        ab_test_repo: The ``SkillABTestRepository`` — enables the P5
            open-A/B belt in the SHARED head election (F1). The belt
            needs BOTH repos (this one and ``repo``); a half-wired seam
            skips the belt rather than guessing. ``None`` (the default)
            keeps the pre-F1 behaviour, so the public signature stays
            compatible for every existing caller.

    Returns:
        The :class:`HeadResolution`.

    Raises:
        SkillHeadSelectionRefused: the typed refusal (R6 / B4).  The
            serving-path callers use :func:`resolve_for_serving`, which
            catches it and NEVER lets it escape into a serving path.
    """
    if rows is None:
        rows = gather_family_rows(repo, name, project_id)
    return _resolve_rows(
        name=name,
        project_id=project_id,
        rows=rows,
        served=served,
        skill_repo=repo,
        ab_test_repo=ab_test_repo,
    )


def resolve_for_serving(
    name: str,
    project_id: Optional[str],
    repo: Any = None,
    *,
    rows: Optional[Sequence[Any]] = None,
    served: Any = None,
    ab_test_repo: Any = None,
) -> HeadResolution:
    """The NEVER-RAISING entry point the serving paths call.

    Same algorithm as :func:`resolve_head_preferred_row`, but the
    typed refusal is carried on the resolution (``resolution.refusal``)
    instead of being raised, and ANY internal failure degrades to
    "serve what the caller had" — the serving path is never broken
    by the selection guard.

    The public signature stays backward-compatible: ``ab_test_repo`` is
    a NEW keyword-only parameter (F1 — it enables the P5 open-A/B belt
    in the shared head election) that every existing caller may omit.
    """
    try:
        return resolve_head_preferred_row(
            name,
            project_id,
            repo,
            rows=rows,
            served=served,
            ab_test_repo=ab_test_repo,
        )
    except SkillHeadSelectionRefused as refusal:
        logger.warning(
            "[SkillHeadSelection] REFUSING '%s': %s",
            name,
            refusal.detail,
        )
        # Preserve the scope_class that the refusal was raised for.
        if refusal.reason == REASON_ISOLATION_BREAK:
            _scope = SCOPE_OTHER_PROJECT
        elif refusal.reason == REASON_HEAD_UNAVAILABLE:
            _scope = SCOPE_NO_HEAD
        else:
            _scope = SCOPE_NO_HEAD
        return HeadResolution(
            row=None,
            served_row=served,
            scope_class=_scope,
            reason=refusal.reason,
            action=ACTION_REFUSE,
            refusal=refusal,
            class_keys=destructive_class_keys(name),
        )
    except Exception as e:  # noqa: BLE001 — the seam degrades, never raises
        logger.warning(
            "[SkillHeadSelection] the head resolution for '%s' failed "
            "(%s) — serving the row the caller had (fail-soft).",
            name,
            e,
        )
        return HeadResolution(
            row=served,
            served_row=served,
            reason="resolution_error",
            action=ACTION_SERVE_SERVED,
            class_keys=destructive_class_keys(name),
        )


def resolution_envelope(resolution: HeadResolution) -> Optional[str]:
    """The agent-visible envelope for a resolution — ``None`` when quiet."""
    if resolution is None:
        return None
    if resolution.refusal is not None:
        return resolution.refusal.detail
    if resolution.warning is not None:
        return resolution.warning.detail
    return None
