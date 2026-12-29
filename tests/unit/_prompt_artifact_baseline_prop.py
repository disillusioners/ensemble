"""SHARED prompt-artifact baseline property — the SINGLE SOURCE of the derivation.

WHY THIS FILE EXISTS
--------------------
The prompt-artifact baseline (``agents/.prompt-artifacts.sha256``) used to be
pinned by a hand-written ROW COUNT in three places.  That count was a ROSTER
artifact, never a property: every prompt-artifact add/retire moved it (it
moved 221 -> 225 -> 233 -> 237 -> 249 -> 253 on roster churn alone), so each
count pin went RED on the next roster change with NO behavioural change.

What IS a property is the SET RELATION, derived AT RUNTIME from the tree:

    the baseline's stamped PATHS  ==  the versioned-artifact PATHS derived
    from the tree by the ONE source the committed generator uses
    (``daemon/tools/prompt_artifacts.py``).

A roster add/retire leaves that relation GREEN until the baseline is
re-stamped by the generator; a DROPPED row (in the tree, not stamped) or an
EXTRA stamped row REDs it, naming the path.

This module holds that derivation ONCE, plus the COMMITTED mutation matrix
that proves the comparison is not vacuous (a dropped derived row, a removed
artifact, a malformed baseline line, reordered baseline rows — each REDs its
own diff leg).  The four sibling baseline legs import THIS file; they must
not carry private copies of the derivation.

FENCES / LOADING DISCIPLINE
---------------------------
* STDLIB ONLY.  No ``import daemon...`` (that executes ``daemon/__init__.py``
  and drags the langchain stack), no DB, no network.
* ``daemon/tools/prompt_artifacts.py`` is loaded BY FILE PATH and REGISTERED
  in ``sys.modules`` BEFORE ``exec_module`` — load-bearing: that module
  declares ``@dataclass`` classes under ``from __future__ import annotations``,
  and dataclass string-annotation resolution looks up
  ``sys.modules[cls.__module__]``; without the registration ``exec_module``
  raises ``AttributeError``.  :func:`load_prompt_artifacts_module` performs
  that registration for the caller.
* THIS module's own annotations are evaluated at runtime (no
  ``from __future__ import annotations``).  What that fact does and does
  NOT imply for the ``sys.modules`` registration is stated ONCE, in the
  canonical registration-rationale block at the end of this docstring —
  consumers POINT there rather than restating it.
* Nothing here reads the baseline to DERIVE anything: the derived side comes
  from the tree, the baseline side from the baseline file, and the two are
  compared.  The derived set is never a hand-written list.

REGISTRATION-RATIONALE-CANONICAL
--------------------------------
The ONE canonical statement of the TRUE reason a consumer loads THIS helper
by file path and registers it in ``sys.modules``.  This file is the
canonical home of that statement; every other module POINTS here — restate
this rationale nowhere else.

(1) THIS module declares NO ``from __future__ import annotations``, so its
    dataclass field annotations (``BaselineDiff``, ``MutationCase``) are
    evaluated at RUNTIME into objects — measured: a ``tuple[str, ...]``
    field's ``.type`` is a ``types.GenericAlias``, not a PEP-563 string.
    The dataclass string-annotation resolution that looks up
    ``sys.modules[cls.__module__]`` therefore NEVER applies to this
    module: there are no string annotations here for that lookup to
    resolve.

(2) MEASURED (2026-12-29, at origin/latest 511a6e770): this helper LOADS,
    and every public function BEHAVES IDENTICALLY, when loaded by file
    path WITHOUT the ``sys.modules`` registration.  The registration a
    consumer performs for THIS helper is a DEFENSIVE / CONVENTIONAL
    MIRROR of the load-bearing one in (3) — NOT a demonstrated
    requirement.

(3) The LOAD-BEARING registration is the one INSIDE this module, in
    :func:`load_prompt_artifacts_module`, for
    ``daemon/tools/prompt_artifacts.py``: that module DOES use
    ``from __future__ import annotations``, its dataclass field
    annotations ARE PEP-563 strings, and loading it WITHOUT the
    registration raises ``AttributeError`` ("'NoneType' object has no
    attribute '__dict__'").
"""

import importlib.util
import sys
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType

__all__ = [
    "AGENTS_DIR",
    "BASELINE_PATH",
    "BaselineDiff",
    "MUTATION_CASES",
    "MutationCase",
    "REPO_ROOT",
    "baseline_entries",
    "baseline_entries_from_text",
    "compare_baseline_paths",
    "compare_baseline_text",
    "derived_versioned_paths",
    "load_prompt_artifacts_module",
]

#: The repo root of THIS tree (the helper resolves its own tree, never a
#: hard-coded host path, so it works in a clone, in a worktree, in CI).
REPO_ROOT = Path(__file__).resolve().parents[2]

#: ``<repo>/agents`` — the tree the versioned-artifact paths are derived from.
AGENTS_DIR = REPO_ROOT / "agents"

#: ``<repo>/agents/.prompt-artifacts.sha256`` — the committed baseline.
BASELINE_PATH = AGENTS_DIR / ".prompt-artifacts.sha256"

#: The loaded daemon module (cached per process).
_PROMPT_ARTIFACTS_MODULE: ModuleType | None = None


def load_prompt_artifacts_module() -> ModuleType:
    """Load ``daemon/tools/prompt_artifacts.py`` BY FILE PATH.

    Never ``import daemon.tools.prompt_artifacts`` — that executes
    ``daemon/__init__.py`` and drags the langchain stack into a stdlib-only
    test helper.  The module is REGISTERED in ``sys.modules`` BEFORE
    ``exec_module`` (load-bearing: its ``@dataclass`` classes are declared
    under ``from __future__ import annotations`` and dataclass
    string-annotation resolution looks up ``sys.modules[cls.__module__]`` —
    without the registration ``exec_module`` raises ``AttributeError``).

    Cached: the second call returns the same module object.
    """
    global _PROMPT_ARTIFACTS_MODULE
    if _PROMPT_ARTIFACTS_MODULE is not None:
        return _PROMPT_ARTIFACTS_MODULE
    module_path = REPO_ROOT / "daemon" / "tools" / "prompt_artifacts.py"
    spec = importlib.util.spec_from_file_location(
        "_prompt_artifacts_baseline_prop_source", module_path
    )
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot build an import spec for {module_path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # register BEFORE exec_module
    spec.loader.exec_module(module)
    _PROMPT_ARTIFACTS_MODULE = module
    return module


def derived_versioned_paths(agents_root: Path | None = None) -> tuple[str, ...]:
    """The runtime-derived versioned-artifact PATHS, SORTED.

    Each entry is ``agents/<dir>/<artifact>``.  The source is the ONE source
    the committed generator uses::

        pa.compute_versioned_artifact_hashes(<agents_root>) -> {path: digest}

    and the returned tuple is ``tuple(sorted(...keys()))``.  NEVER a
    hand-written list, and it NEVER reads the baseline file — the derived
    side must stay independent of the side it is compared against.
    """
    pa = load_prompt_artifacts_module()
    root = Path(agents_root) if agents_root is not None else AGENTS_DIR
    return tuple(sorted(pa.compute_versioned_artifact_hashes(root)))


def baseline_entries_from_text(text: str) -> tuple[dict[str, str], list[str]]:
    """Parse baseline TEXT -> (entries IN FILE ORDER, malformed lines).

    Delegates to the generator's own parser (``pa.parse_baseline``), so the
    accepted shape is exactly the shape the generator emits and nothing
    else: a line is well-formed only when it is ``<64 lowercase hex>  <path>``
    with ``path`` of the form ``agents/<dir>/<artifact>``.  A malformed line
    is REPORTED, never silently dropped — a dropped line would shrink the
    baseline path set without anybody noticing.

    The entries dict preserves FILE ORDER (dict insertion order) — the
    baseline's row ORDER is part of the property, not noise.
    """
    pa = load_prompt_artifacts_module()
    return pa.parse_baseline(text)


def baseline_entries(
    baseline_path: Path | None = None,
) -> tuple[dict[str, str], list[str]]:
    """Parse the baseline FILE -> (entries IN FILE ORDER, malformed lines)."""
    path = Path(baseline_path) if baseline_path is not None else BASELINE_PATH
    return baseline_entries_from_text(path.read_text(encoding="utf-8"))


@dataclass(frozen=True)
class BaselineDiff:
    """The baseline-vs-derived difference.

    ``missing``   — a DERIVED path that is NOT stamped in the baseline.
    ``extra``     — a BASELINE path that is NOT in the derived set.
    ``malformed`` — baseline lines violating the generator's line shape.
    ``misordered``— the misordered PATHS (a tuple of path strings; empty
                    tuple when the baseline's ORDER agrees with the derived
                    order).

    All four are TUPLES: an EMPTY diff is the clean state, and every leg is
    non-empty exactly when the mutation it names is present.  ``misordered``
    is an ITERABLE of paths, never a bool — the sibling baseline legs print
    ``list(diff.misordered)`` in their failure messages.
    """

    missing: tuple[str, ...] = ()
    extra: tuple[str, ...] = ()
    malformed: tuple[str, ...] = ()
    misordered: tuple[str, ...] = ()


def _baseline_order(baseline_entries: Mapping | Iterable[str]) -> list[str]:
    """The baseline's PATHS, in FILE ORDER.

    A Mapping contributes its keys in insertion order (that IS the file
    order); any other iterable contributes its items in iteration order.
    """
    if isinstance(baseline_entries, Mapping):
        return [str(path) for path in baseline_entries.keys()]
    return [str(path) for path in baseline_entries]


def compare_baseline_paths(
    baseline_entries: Mapping | Iterable[str],
    computed_paths: Iterable[str],
) -> BaselineDiff:
    """THE comparison: the baseline's PATHS vs the derived PATHS.

    ``baseline_entries`` is either a Mapping (path -> digest, in FILE ORDER)
    or an ordered iterable of path strings; ``computed_paths`` is the
    derived, SORTED path order.

    * ``missing``  = derived paths not stamped in the baseline (sorted).
    * ``extra``    = baseline paths the tree no longer derives (sorted).
    * ``malformed``= ``()`` — this entry point takes already-parsed entries
      (use :func:`compare_baseline_text` to carry malformed lines).
    * ``misordered``= the shared paths whose relative ORDER disagrees with
      the computed order (the misordered PATHS, in baseline order; an empty
      tuple when the two orders agree).
    """
    baseline_order = _baseline_order(baseline_entries)
    computed_order = [str(path) for path in computed_paths]
    baseline_set = set(baseline_order)
    computed_set = set(computed_order)

    missing = tuple(sorted(computed_set - baseline_set))
    extra = tuple(sorted(baseline_set - computed_set))

    # ORDER faults over the SHARED paths only: a path that is merely absent
    # on one side is a missing/extra fault, never an ORDER fault.
    shared_baseline = [p for p in baseline_order if p in computed_set]
    shared_computed = [p for p in computed_order if p in baseline_set]
    computed_rank = {path: i for i, path in enumerate(shared_computed)}
    misordered = tuple(
        path
        for i, path in enumerate(shared_baseline)
        if computed_rank.get(path) != i
    )
    return BaselineDiff(
        missing=missing,
        extra=extra,
        malformed=(),
        misordered=misordered,
    )


def compare_baseline_text(
    baseline_text: str, computed_paths: Iterable[str]
) -> BaselineDiff:
    """Parse the baseline TEXT (capturing malformed lines), then compare.

    Carries the malformed lines into the returned diff — the malformed leg
    is part of the property: a line the generator would never emit silently
    shrinks the baseline's path set.
    """
    entries, malformed = baseline_entries_from_text(baseline_text)
    diff = compare_baseline_paths(entries, computed_paths)
    return BaselineDiff(
        missing=diff.missing,
        extra=diff.extra,
        malformed=tuple(malformed),
        misordered=diff.misordered,
    )


@dataclass(frozen=True)
class MutationCase:
    """One synthetic mutation of the baseline/tree pair, and the leg it REDs."""

    case_id: str
    expected_field: str  # "missing" | "extra" | "malformed" | "misordered"
    run: Callable[[], BaselineDiff]


# ---------------------------------------------------------------------------
# The COMMITTED mutation matrix — SYNTHETIC inputs only.
#
# No tree access, no network, no DB, no file reads: the matrix is hermetic
# and fast, and it is COMMITTED (not transcript evidence) so the property's
# non-vacuity is reviewable.  Each case fires EXACTLY ITS OWN leg.
# ---------------------------------------------------------------------------

_SYNTH_DIGEST = "0" * 64
_SYNTH_PATHS = (
    "agents/alpha/soul.md",
    "agents/beta/soul.md",
    "agents/gamma/soul.md",
)
_SYNTH_REMOVED_PATH = "agents/delta/soul.md"


def _synth_baseline_text(paths: Iterable[str]) -> str:
    """A baseline-shaped text for the synthetic paths (generator shape)."""
    return "".join(f"{_SYNTH_DIGEST}  {path}\n" for path in paths)


def _case_derived_row_dropped() -> BaselineDiff:
    """A derived path is MISSING from the baseline."""
    return compare_baseline_text(
        _synth_baseline_text(_SYNTH_PATHS[:2]), _SYNTH_PATHS
    )


def _case_artifact_removed() -> BaselineDiff:
    """The baseline still stamps a path the tree no longer derives (EXTRA)."""
    return compare_baseline_text(
        _synth_baseline_text((*_SYNTH_PATHS, _SYNTH_REMOVED_PATH)), _SYNTH_PATHS
    )


def _case_malformed_baseline_line() -> BaselineDiff:
    """A baseline line violates the generator's line shape."""
    malformed_line = "deadbeef  agents/zeta/soul.md"
    return compare_baseline_text(
        _synth_baseline_text(_SYNTH_PATHS) + malformed_line + "\n", _SYNTH_PATHS
    )


def _case_baseline_rows_reordered() -> BaselineDiff:
    """The baseline carries the RIGHT set in the WRONG order."""
    reordered = {
        path: _SYNTH_DIGEST
        for path in reversed(_SYNTH_PATHS)
    }
    return compare_baseline_paths(reordered, _SYNTH_PATHS)


#: The committed, non-vacuity mutation matrix.
MUTATION_CASES: tuple[MutationCase, ...] = (
    MutationCase(
        case_id="derived-row-dropped",
        expected_field="missing",
        run=_case_derived_row_dropped,
    ),
    MutationCase(
        case_id="artifact-removed",
        expected_field="extra",
        run=_case_artifact_removed,
    ),
    MutationCase(
        case_id="malformed-baseline-line",
        expected_field="malformed",
        run=_case_malformed_baseline_line,
    ),
    MutationCase(
        case_id="baseline-rows-reordered",
        expected_field="misordered",
        run=_case_baseline_rows_reordered,
    ),
)
