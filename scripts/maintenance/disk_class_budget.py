#!/usr/bin/env python3
"""Per-class disk budget table and evaluation (disk-auto-mgmt M5).

WHY THIS EXISTS
---------------
The Emperor's standing order: disk cleanup runs AUTOMATICALLY on polling +
event, not via human/agent monitoring over time.  A per-class BYTE budget is
what makes a reclaimable class self-limiting BETWEEN threshold crossings: a
class that is over its budget is an ACTION even when the disk is far from 90 %.

This module OWNS the machine-side budget table (the enforced numbers).  The
POLICY side of the same table lives in
``agents/ari/skills-template/resource-threshold-response.md`` (v1.3.3, written
by a sibling module).  The drift tripwire in
``tests/unit/test_disk_class_budget.py`` parses that file when present and
compares its class-key set to :data:`BUDGET_TABLE`.

DESIGN RULES
------------
* The percentage is a CEILING; the ACTION selects on BYTES.  A class over
  budget is selected even when the disk is well under 90 %.  The two
  selection criteria are kept SEPARATE (see :class:`SelectionResult`) and are
  never folded into one opaque boolean.
* ``UNKNOWN`` (unmeasured / unreadable measured bytes) is NEVER "safe to
  act": it never reads as "within" and is never silently selected as
  within-budget.
* Class keys are stable identifiers consumed by the detector and the policy
  body.  Do not rename without updating both sides.
* /tmp is REFUSED_ENUMERATION_ERROR BY CONSTRUCTION in the fence scope, so
  the two /tmp-resident classes (``shakedown-fleet-tmp`` and
  ``tmp-test-clones``) are designed AGAINST that reality: their measured
  figures come from out-of-band observation, never from a live /tmp
  enumeration by this module.  This module MEASURES and DECIDES only; it
  removes nothing (no host cleanup, no deletions, no /tmp sweeps).
  ``tmp-first-level-unattended`` is the ONE scoped exception: an
  Empire-scoped override (Emperor ruling 2026-12-10) permits FIRST-LEVEL
  /tmp enumeration for that class alone, and only under its age guard +
  ordered fence set — never a general /tmp enumeration, never a recursion.
* ext4 has no reflink and hardlinks write through — never proposed here.
* Root mtimes are clobbered — btime / max-descendant-mtime only (not used
  here; noted for callers).
* A manifest is a VOCABULARY — read the header row before summing; status
  lives in column 27; each path appears twice; an unfiltered byte-sum
  double-counts (not used here; noted for callers).
* Cite bytes with the row's OWN timestamp, never a human-readable "last read"
  label.  Never quote a percentage as a ratio.

UNMEASURED sentinel
-------------------
Classes with no measured figure yet carry ``measured_bytes=None`` and
``measured_label="UNMEASURED"``.  They evaluate to ``UNKNOWN``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple, Union

__all__ = [
    "UNMEASURED",
    "GIB",
    "MIB",
    "KIB",
    "BudgetStatus",
    "BudgetEntry",
    "SelectionResult",
    "BUDGET_TABLE",
    "BUDGET",
    "BUDGET_TABLE_BY_KEY",
    "BUDGET_TABLE_DICT",
    "CLASS_KEYS",
    "CLASSES",
    "EXPECTED_POLICY_VERSION",
    "DEFAULT_POLICY_PATH",
    "entry_for",
    "evaluate",
    "evaluate_budget",
    "evaluate_class",
    "evaluate_class_budget",
    "classify",
    "classify_bytes",
    "over_budget_entries",
    "disk_over_threshold",
    "select_for_action",
    "select_over_budget",
    "select_classes",
    "budget_aware_selection",
    "NOT_APPLICABLE",
    "NO_OWNERSHIP_CLASSES",
    "LANE_OWNED_CLASSES",
    "resolve_ownership",
    "EXECUTABLE_NOW",
    "NEEDS_ONE_TIME_STEP",
    "NOT_EXECUTABLE",
    "VALID_EXECUTABILITIES",
    "EXECUTABILITY_ORDER",
    "executability_rank",
    "rank_executability",
    "executability_priority",
    "rank_by_executability",
    "sort_by_executability",
    "parse_policy_executability",
    "policy_executability",
    "OWNERSHIP_LIVE_LANE",
    "OWNERSHIP_DEAD_LANE",
    "OWNERSHIP_UNKNOWN",
    "OWNERSHIP_NOT_OWNED",
    "parse_frontmatter_version",
    "read_policy_version",
    "policy_frontmatter_version",
    "parse_policy_budget_table",
    "parse_policy_byte_budgets",
    "parse_policy_measured_sizes",
    "parse_budget_table_from_policy",
    "policy_budget_class_keys",
    "extract_policy_class_keys",
    "SiblingUnavailable",
]

GIB = 1024 ** 3
MIB = 1024 ** 2
KIB = 1024

UNMEASURED = "UNMEASURED"

EXPECTED_POLICY_VERSION = "1.3.3"

_REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_POLICY_PATH = _REPO_ROOT / "agents" / "ari" / "skills-template" / "resource-threshold-response.md"


# ---------------------------------------------------------------------------
# THE SKILL -> class_key MAP (imported, NEVER copied here)
# ---------------------------------------------------------------------------
# The skill lane's destructive-class registry lives in
# ``daemon/services/skill_class_registry.py`` — ONE definition, read by
# the daemon-side selection resolver AND by the explicit-load guard.
# ``daemon/`` must NOT import from ``scripts/`` (a new layering edge),
# so the shared leaf lives on the ``daemon/`` side and THIS module
# imports it.  That direction is allowed: ``scripts/`` may import
# ``daemon/``.
#
# The leaf is loaded BY FILE PATH so this maintenance script stays
# STANDALONE — importing the ``daemon`` package would pull the whole
# services stack (and its config/DB dependencies) into a disk-budget
# script.  The leaf is a pure-data module (stdlib-only, no imports of
# its own), so loading it by path is safe.  When the daemon runtime
# has ALREADY imported it, that same module object is reused — the two
# consumers never see two different maps.
def _load_skill_class_registry() -> Any:
    """Load ``daemon/services/skill_class_registry.py`` — or ``None``."""
    import importlib.util
    import sys as _sys

    existing = _sys.modules.get("daemon.services.skill_class_registry")
    if existing is not None:
        return existing
    path = _REPO_ROOT / "daemon" / "services" / "skill_class_registry.py"
    try:
        if not path.is_file():
            return None
        spec = importlib.util.spec_from_file_location(
            "_ens_skill_class_registry", path
        )
        if spec is None or spec.loader is None:
            return None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    except Exception:
        return None


_SKILL_CLASS_REGISTRY = _load_skill_class_registry()

#: True when the shared skill -> class_key leaf was reachable.
SKILL_CLASS_REGISTRY_LOADED: bool = _SKILL_CLASS_REGISTRY is not None

#: THE skill -> class_key map (the ONE enumeration surface).
SKILL_CLASS_MAP: Dict[str, Tuple[str, ...]] = dict(
    getattr(_SKILL_CLASS_REGISTRY, "SKILL_CLASS_MAP", {}) or {}
)

#: The names in the destructive class registry (DERIVED from the map).
DESTRUCTIVE_SKILL_NAMES: frozenset = frozenset(
    getattr(_SKILL_CLASS_REGISTRY, "destructive_skill_names", lambda: frozenset())()
)


# ---------------------------------------------------------------------------
# The family's ONE typed refusal.
#
# This module is the ROOT sibling: every ``disk_class_*`` janitor loads it
# first, unconditionally, so it is the one place a class declared here is
# reachable by all of them.  Each janitor RE-EXPORTS this class object
# (``SiblingUnavailable = _budget.SiblingUnavailable``) and its loader raises
# it — so an optional-sibling guard in one janitor
# (``except SiblingUnavailable: ...``) catches the raise that originates
# INSIDE another janitor's import.  Two unrelated classes of the same name
# (one per janitor file) made that guard dead code: the staged payload of
# 2026-12-17 crashed ``disk_class_tmp_unattended`` at import with the
# ephemeral janitor's own ``SiblingUnavailable`` flying past the guard.
# The identity is pinned by tests/unit/scripts/maintenance.
# ---------------------------------------------------------------------------
class SiblingUnavailable(RuntimeError):
    """A sibling maintenance module could not be located or loaded."""


# ---------------------------------------------------------------------------
# Ownership verdict vocabulary — imported from the sibling module so the two
# cannot drift.  Fall back to local constants when the sibling is not present
# (e.g. this worktree before the merge lands); the values are kept in sync
# with disk_reclaim_eligibility.py.
# ---------------------------------------------------------------------------
_OWNERSHIP_IMPORTED = False
try:
    import importlib.util as _iu
    _sib = Path(__file__).resolve().parent / "disk_reclaim_eligibility.py"
    if _sib.exists():
        _spec = _iu.spec_from_file_location("disk_reclaim_eligibility", _sib)
        if _spec and _spec.loader:
            _mod = _iu.module_from_spec(_spec)
            _spec.loader.exec_module(_mod)
            OWNERSHIP_LIVE_LANE = _mod.OWNERSHIP_LIVE_LANE
            OWNERSHIP_DEAD_LANE = _mod.OWNERSHIP_DEAD_LANE
            OWNERSHIP_UNKNOWN = _mod.OWNERSHIP_UNKNOWN
            OWNERSHIP_NOT_OWNED = _mod.OWNERSHIP_NOT_OWNED
            _OWNERSHIP_IMPORTED = True
except Exception:  # pragma: no cover - defensive
    _OWNERSHIP_IMPORTED = False

if not _OWNERSHIP_IMPORTED:
    OWNERSHIP_LIVE_LANE = "OWNED_BY_LIVE_LANE"
    OWNERSHIP_DEAD_LANE = "OWNED_BY_DEAD_LANE"
    OWNERSHIP_UNKNOWN = "OWNERSHIP_UNKNOWN"
    OWNERSHIP_NOT_OWNED = "NOT_OWNED"

# Local addition: the sibling module has no NOT_APPLICABLE concept, so this
# verdict is declared here.  Classes with no lane-ownership concept
# (journald, user caches) are explicitly cleared via this verdict.
NOT_APPLICABLE = "NOT_APPLICABLE"

# Classes that have no lane-ownership concept: explicitly cleared (permissive).
# ``tmp-first-level-unattended`` is here because it has NO lane-ownership
# concept — it is an Empire-scoped override, not a lane's working state.  A
# LANE-OWNED class with no supplied verdict fails closed to OWNERSHIP_UNKNOWN
# (see ``resolve_ownership`` below) and would silently DISABLE the class;
# that is the WRONG outcome for an Emperor-authorized override, so the class
# is cleared explicitly instead.
NO_OWNERSHIP_CLASSES = frozenset(
    {"journald-vacuum-keep-1GiB", "user-caches", "tmp-first-level-unattended"}
)


def resolve_ownership(class_key: str, ownership_verdicts=None) -> str:
    """Resolve the ownership verdict for a class.

    A SUPPLIED verdict always governs -- including for classes in
    ``NO_OWNERSHIP_CLASSES`` (the caller's evidence wins over the default).
    Only when NO verdict is supplied for a class may the ``NOT_APPLICABLE``
    default apply (for classes with no lane-ownership concept).  Lane-owned
    classes with no supplied verdict fail closed to ``OWNERSHIP_UNKNOWN``.
    """
    if ownership_verdicts and class_key in ownership_verdicts:
        return ownership_verdicts[class_key]
    if class_key in NO_OWNERSHIP_CLASSES:
        return NOT_APPLICABLE
    return OWNERSHIP_UNKNOWN


# ---------------------------------------------------------------------------
# Executability dimension (disk-auto-mgmt M5, re-dispatch item B).
# Three-value closed vocabulary.  Ranking: executable-now (0) first, then
# needs-one-time-step (1), then not-executable (2).
# ---------------------------------------------------------------------------
EXECUTABLE_NOW = "executable-now"
NEEDS_ONE_TIME_STEP = "needs-one-time-step"
NOT_EXECUTABLE = "not-executable"
VALID_EXECUTABILITIES = frozenset({EXECUTABLE_NOW, NEEDS_ONE_TIME_STEP, NOT_EXECUTABLE})
EXECUTABILITY_ORDER = {EXECUTABLE_NOW: 0, NEEDS_ONE_TIME_STEP: 1, NOT_EXECUTABLE: 2}


def executability_rank(value: Any) -> int:
    """Return the ranking integer for an executability value (lower = first)."""
    if value not in EXECUTABILITY_ORDER:
        raise ValueError(f"invalid executability: {value!r}")
    return EXECUTABILITY_ORDER[value]


# aliases
rank_executability = executability_rank
executability_priority = executability_rank
rank_by_executability = executability_rank


def sort_by_executability(entries: Sequence[BudgetEntry]) -> List[BudgetEntry]:
    """Return entries sorted by executability rank (executable-now first)."""
    return sorted(entries, key=lambda e: executability_rank(e.executability))


class BudgetStatus(str, Enum):
    """Tri-state per-class budget verdict."""

    WITHIN = "WITHIN"
    OVER = "OVER"
    UNKNOWN = "UNKNOWN"


@dataclass
class BudgetEntry:
    """One row of the per-class budget table."""

    class_key: str
    measured_bytes: Optional[int]
    byte_budget: int
    measured_label: str = ""
    guard: str = ""
    needs: str = ""
    provenance: str = ""
    measured: bool = True
    executability: str = NOT_EXECUTABLE

    def __post_init__(self) -> None:
        if self.executability not in VALID_EXECUTABILITIES:
            raise ValueError(f"invalid executability: {self.executability!r}")
        if self.measured_bytes is None:
            self.measured = False
            if not self.measured_label:
                self.measured_label = UNMEASURED
        else:
            if not self.measured_label:
                self.measured_label = f"{self.measured_bytes} B"

    def __getitem__(self, key: str) -> Any:
        if not hasattr(self, key):
            raise KeyError(key)
        return getattr(self, key)

    def get(self, key: str, default: Any = None) -> Any:
        return getattr(self, key, default)


@dataclass
class SelectionResult:
    """Budget-aware selection outcome.

    ``by_budget`` and ``by_threshold`` are kept separate on purpose: the
    percentage is a CEILING, the action selects on BYTES.  A class over budget
    is selected even when the disk is well under the threshold.

    Ownership is an INDEPENDENT gate: ``refused_by_ownership`` lists classes
    refused because their ownership verdict was OWNERSHIP_LIVE_LANE or
    OWNERSHIP_UNKNOWN.  ``ownership_evaluated`` is False when no ownership
    evidence was supplied (fail-closed: nothing is selected).
    """

    selected: List[str] = field(default_factory=list)
    by_budget: List[str] = field(default_factory=list)
    by_threshold: List[str] = field(default_factory=list)
    refused_by_ownership: List[str] = field(default_factory=list)
    disk_usage_percent: float = 0.0
    threshold_percent: float = 90.0
    disk_over_threshold: bool = False
    ownership_evaluated: bool = False


# ---------------------------------------------------------------------------
# The machine-side budget table (enforced numbers).
# Measured 2026-12-05; cite bytes with the row's own timestamp. Approximate
# GiB figures are converted with 1 GiB = 1024^3 bytes and flagged in
# provenance; classes with no measured figure carry UNMEASURED.
# ---------------------------------------------------------------------------
BUDGET_TABLE: List[BudgetEntry] = [
    BudgetEntry(
        class_key="journald-vacuum-keep-1GiB",
        measured_bytes=4_664_066_048,
        byte_budget=1 * GIB,
        measured_label="4,664,066,048 B (measured 2026-12-05)",
        guard="none — outside every fence class",
        needs="one-time step — set SystemMaxUse=1G in /etc/systemd/journald.conf and restart systemd-journald; until then the 1 GiB budget is NOT enforced (SystemMaxUse/MaxRetentionSec are commented out)",
        executability=NEEDS_ONE_TIME_STEP,
        provenance="journald vacuum keep=1GiB; measured 4,664,066,048 B (du -sb over "
        "/var/log/journal, 100 files); journalctl --disk-usage reports 3.7G (both "
        "recorded; exact byte total used for comparison in one unit). Recurring YIELD "
        "~2.7 GiB recorded in provenance, NOT in measured_bytes. Risk ~nil (system "
        "logs — no lane work, no worktree, no evidence, no secret class). Implemented "
        "as a class with a SIZE BUDGET, never as a manual command. "
        "Growth: recurring (vacuum keeps 1 GiB).",
    ),
    BudgetEntry(
        class_key="orphaned-run-dir-scratch",
        measured_bytes=int(10 * GIB),
        byte_budget=0,
        measured_label="~9.5-10 GiB (measured 2026-12-05)",
        guard="none (no such class exists)",
        needs="Emperor + lane owner",
        executability=NOT_EXECUTABLE,
        provenance="orphaned run-dir scratch; measured ~9.5-10 GiB on 2026-12-05; "
        "no fence class exists, so any bytes are over budget; needs Emperor + lane owner.",
    ),
    BudgetEntry(
        class_key="shakedown-fleet-tmp",
        measured_bytes=1_761_275_904,
        byte_budget=1 * GIB,
        measured_label="1,761,275,904 B (measured 2026-12-05)",
        guard="48h recency floor — OVERRIDDEN for this class (Emperor ruling 2026-12-05)",
        needs="none — authorized",
        executability=EXECUTABLE_NOW,
        provenance="shakedown fleet tmp; measured 1,761,275,904 B on 2026-12-05 "
        "(925 dirs, one uniform fleet.db each, no holder, no git, no secret, no "
        "evidence reference, no live pytest). The leak pattern is "
        "tempfile.mkdtemp(prefix=...) with no teardown — 38 such sites across tests/, "
        "of which only the shakedown-fleet instance is measured. Budget sized for the "
        "WHOLE pattern. Growth: ~0.4 GiB/h. "
        "/tmp is REFUSED_ENUMERATION_ERROR by construction, so this figure is "
        "out-of-band, not a live /tmp enumeration.",
    ),
    BudgetEntry(
        class_key="superseded-release-stage-trees",
        measured_bytes=17_792_544_033,
        byte_budget=2_688_968_489,
        measured_label="17,792,544,033 B (15 trees) (measured 2026-12-05)",
        guard="D4 protect class (ABSOLUTE) + unpushed commits (verify per tree: "
        "clean/dirty, pushed/unpushed, held/unheld)",
        needs="none — class released from G3 (Emperor ruling 2026-12-05)",
        executability=EXECUTABLE_NOW,
        provenance="superseded release stage trees; measured 17,792,544,033 B on "
        "2026-12-05 (15 trees). Released from G3. Budget = keep set = current release "
        "tree (v0.32.25, 1,345,352,231 B) + rollback target tree (v0.32.23, "
        "1,343,616,258 B) = 2,688,968,489 B. KEEP (never reclaimable by this class): "
        "the current release's tree and the rollback target's tree. Growth: ~1.07 GiB "
        "per promote — the class REGROWS (v0.32.25's promote added a tree while "
        "superseding v0.32.24's); a one-time reclaim is undone in ~13 promotes.",
    ),
    BudgetEntry(
        class_key="tmp-first-level-unattended",
        measured_bytes=0,
        byte_budget=0,
        measured_label="0 B eligible (measured 2026-12-10T09:08:39Z: 199 "
        "first-level /tmp dirs, 63 older than 3d, every one fenced — 51 "
        ".git-marked, 8 dot-dirs, 3 system-private, 1 with a recent descendant)",
        guard="AGE GUARD IS THE BOUND (first-level /tmp directory untouched for "
        "> 3*86400 s, descendant-inclusive recency); ordered fences: dot / "
        "systemd-private / systemd-tmpfiles / snap-private-tmp / snap. / "
        "hsperfdata / registered-worktree / registered-worktree-ancestor / "
        "in-use / .git-marker / symlink / not-a-directory / mount-point / "
        "nested-git / secret-bearing / held-by-name; SCOPED OVERRIDE — /tmp "
        "ONLY; never generalised to /home, /var or the worktree forest",
        needs="none — authorized (Emperor ruling 2026-12-10: aggressive cleanup "
        "inside /tmp is permitted because /tmp is temporary and recoverable)",
        executability=EXECUTABLE_NOW,
        provenance="tmp first-level unattended dirs; measured 2026-12-10T09:08:39Z: "
        "199 first-level /tmp dirs, 63 older than 3d, every one fenced (51 "
        ".git-marked, 8 dot-dirs, 3 system-private, 1 with a recent descendant) — "
        "so ZERO bytes are eligible TODAY and measured_bytes is honestly 0. "
        "Emperor ruling 2026-12-10, verbatim fragment: 'any first level sub dir "
        "in tmp not touched in 3days, just remove it'. CORRECTION: .git-marked "
        "/tmp dirs are open-source repos under investigation (QnA / "
        "external-experience mining) and are NOT scratch — hence the .git-marker "
        "and nested-git fences. byte_budget=0 here does NOT mean measure-only. "
        "Unlike the ephemeral-dir sibling, the AGE GUARD is this class's bound "
        "and the selective rule is the ordered fence set; the module's apply "
        "gate is the fence+age selection, never an over-budget test. Growth: "
        "bounded by 3 days of accumulation once wired.",
    ),
    BudgetEntry(
        class_key="pytest-scratch-residue",
        measured_bytes=704_530_663,
        byte_budget=int(0.5 * GIB),
        measured_label="704,530,663 B (measured 2026-12-05)",
        guard="live-commission + evidence protect",
        needs="lane owner",
        executability=NOT_EXECUTABLE,
        provenance="pytest scratch residue; exact 704,530,663 B on 2026-12-05; "
        "guard live-commission + evidence protect; needs lane owner.",
    ),
    BudgetEntry(
        class_key="user-caches",
        measured_bytes=4_607_347_866,
        byte_budget=0,
        measured_label="4,607,347,866 B (measured 2026-12-05)",
        guard="never fenced — the fence decides (Emperor ruling 2026-12-05)",
        needs="one-time step — run the fence over them; the fence's verdict sets the budget",
        executability=NEEDS_ONE_TIME_STEP,
        provenance="user caches; measured 4,607,347,866 B on 2026-12-05 "
        "(~/.cache 2,739,277,577 + ~/.npm 1,289,367,252 + /var/cache 578,703,037). "
        "Budget 0 = fail-closed for an unfenced class: the Emperor ruled 'run the fence "
        "over them first and let the fence decide' — the fence's verdict sets the real "
        "budget. ~/.local/share (1,728,574,879 B) is a SEPARATE, more careful class "
        "(xdg-state-share), deliberately NOT folded in. Growth: recurring cache churn.",
    ),
    BudgetEntry(
        class_key="xdg-state-share",
        measured_bytes=1_728_574_879,
        byte_budget=0,
        measured_label="1,728,574,879 B (measured 2026-12-05)",
        guard="may hold state — a more careful class, deliberately NOT folded into "
        "user-caches",
        needs="ruling — treat as state until proven otherwise",
        executability=NOT_EXECUTABLE,
        provenance="~/.local/share; measured 1,728,574,879 B on 2026-12-05. May hold "
        "state; separate, more careful class. Not folded into user-caches. "
        "Growth: unknown (state, not cache).",
    ),
    BudgetEntry(
        class_key="ephemeral-dir",
        measured_bytes=None,
        byte_budget=0,
        measured_label="UNMEASURED",
        guard="never reclaim a live lane's subtree (ownership OWNED_BY_LIVE_LANE / "
        "marker-PID live / owner-not-tapped => REFUSED); a TRACKED file under "
        ".ephemeral/ => REFUSED; the D4 protect class stands; any UNKNOWN leg "
        "=> REFUSED_UNKNOWN (no deletion)",
        needs="byte budget pending the ruling authority's class decision for the .ephemeral/ "
        "class — byte_budget stays 0 until then (the sibling's own unruled-class "
        "precedent, disk_class_budget.py:421-422); owned by the .ephemeral/ "
        "commission (5f863964)",
        executability=NOT_EXECUTABLE,
        provenance="Reserved class name EDITED IN PLACE by the .ephemeral/ "
        "commission (5f863964): ONE class row, ONE byte budget. The per-subtree "
        "allocation and the age policy live in "
        "scripts/maintenance/disk_class_ephemeral.py (equal share derived at "
        "runtime from byte_budget and the observed agent-subtree count; the "
        "remainder is class headroom; age = st_btime / max_descendant_mtime, never "
        "a root mtime; floor 6h, class threshold 24h, scratch keep-3 — all aliases "
        "of sibling constants). Reclaim unit = the deepest classified leaf; the "
        "owner's terminal event is the tap; the pump is a bounded safety net; "
        "--apply refuses while byte_budget == 0 (measure-only until ruled). "
        "No second budget table is authored here. Growth: not applicable "
        "(unmeasured).",
    ),
    BudgetEntry(
        class_key="tmp-test-clones",
        measured_bytes=24_588_687_769,
        byte_budget=2 * GIB,
        measured_label="24,588,687,769 B (36 dirs) (measured 2026-12-05)",
        guard="registration fence (22 refused), 9 with Tier-1/Tier-2 secret hits",
        needs="owning lanes",
        executability=NOT_EXECUTABLE,
        provenance="tmp test clones; measured ~22.9 GiB on 2026-12-05 (36 dirs); "
        "guard registration fence (22 refused), 9 with Tier-1/Tier-2 secret hits; "
        "/tmp is REFUSED_ENUMERATION_ERROR by construction, so this figure is "
        "out-of-band, not a live /tmp enumeration; needs owning lanes.",
    ),
    BudgetEntry(
        class_key="leak-detection",
        measured_bytes=None,
        byte_budget=0,
        measured_label=UNMEASURED,
        guard="n/a (unmeasured)",
        needs="TBD",
        executability=NOT_EXECUTABLE,
        provenance="leak detection; no measured figure yet (recorded HONESTLY as "
        "UNMEASURED); budget not yet defined; needs class ruling before enforcement.",
    ),
]

# aliases / alternate views
BUDGET = BUDGET_TABLE
LANE_OWNED_CLASSES = frozenset(
    c for c in (e.class_key for e in BUDGET_TABLE) if c not in NO_OWNERSHIP_CLASSES
)
CLASS_KEYS: List[str] = [e.class_key for e in BUDGET_TABLE]
CLASSES = CLASS_KEYS
BUDGET_TABLE_BY_KEY: Dict[str, BudgetEntry] = {e.class_key: e for e in BUDGET_TABLE}
BUDGET_TABLE_DICT = BUDGET_TABLE_BY_KEY


def entry_for(class_key: str) -> Optional[BudgetEntry]:
    return BUDGET_TABLE_BY_KEY.get(class_key)


def skill_class_map_class_keys() -> List[str]:
    """Every ``class_key`` the shared skill -> class map names.

    These are the keys the daemon-side selection resolver treats as
    destructive classes.  They MUST be members of THIS module's
    ``BUDGET_TABLE`` — the ``class_key`` vocabulary has exactly one
    owner, and a key that is not in the table is a drift bug (not a
    new class).
    """
    out: List[str] = []
    for keys in SKILL_CLASS_MAP.values():
        for key in keys:
            if key not in out:
                out.append(key)
    return out


def skill_class_map_unknown_keys() -> List[str]:
    """The skill -> class map's keys that are NOT in ``BUDGET_TABLE``.

    Empty is the healthy state.  A non-empty result means the shared
    map names a class this registry does not declare — the drift
    tripwire, asserted by ``tests/unit/services/
    test_skill_class_registry.py``.
    """
    return [k for k in skill_class_map_class_keys() if k not in BUDGET_TABLE_BY_KEY]


# ---------------------------------------------------------------------------
# Evaluation
# ---------------------------------------------------------------------------
def evaluate(
    measured_bytes: Any,
    byte_budget: Any = None,
    entry: Optional[BudgetEntry] = None,
) -> BudgetStatus:
    """Evaluate a measured byte figure against a byte budget.

    ``measured_bytes`` of ``None`` or an unreadable value => ``UNKNOWN``
    (never silently "within").  ``byte_budget`` may be supplied directly or
    via ``entry``.
    """
    if measured_bytes is None:
        return BudgetStatus.UNKNOWN
    try:
        mb = int(measured_bytes)
    except (TypeError, ValueError):
        return BudgetStatus.UNKNOWN
    if isinstance(measured_bytes, bool):
        return BudgetStatus.UNKNOWN
    if mb < 0:
        return BudgetStatus.UNKNOWN

    if byte_budget is None and entry is not None:
        byte_budget = entry.byte_budget
    if byte_budget is None:
        return BudgetStatus.UNKNOWN
    try:
        bb = int(byte_budget)
    except (TypeError, ValueError):
        return BudgetStatus.UNKNOWN
    if bb < 0:
        return BudgetStatus.UNKNOWN

    if mb <= bb:
        return BudgetStatus.WITHIN
    return BudgetStatus.OVER


def evaluate_class(class_key: str, measured_bytes: Any) -> BudgetStatus:
    entry = entry_for(class_key)
    if entry is None:
        return BudgetStatus.UNKNOWN
    return evaluate(measured_bytes, entry.byte_budget)


# aliases
evaluate_budget = evaluate
evaluate_class_budget = evaluate_class
classify = evaluate
classify_bytes = evaluate


def over_budget_entries(
    entries: Optional[Sequence[BudgetEntry]] = None,
    measured_overrides: Optional[Mapping[str, Any]] = None,
) -> List[BudgetEntry]:
    """Return entries whose measured bytes exceed their byte budget."""
    entries = entries if entries is not None else BUDGET_TABLE
    overrides = measured_overrides or {}
    out: List[BudgetEntry] = []
    for e in entries:
        mb = overrides.get(e.class_key, e.measured_bytes)
        if evaluate(mb, e.byte_budget) == BudgetStatus.OVER:
            out.append(e)
    return out


def disk_over_threshold(disk_usage_percent: Any, threshold_percent: float = 90.0) -> bool:
    """Whether the disk-usage percentage has reached the ceiling."""
    try:
        return float(disk_usage_percent) >= float(threshold_percent)
    except (TypeError, ValueError):
        return False


def select_for_action(
    entries: Optional[Sequence[BudgetEntry]] = None,
    disk_usage_percent: Any = 0.0,
    threshold_percent: float = 90.0,
    measured_overrides: Optional[Mapping[str, Any]] = None,
    ownership_verdicts: Optional[Mapping[str, str]] = None,
) -> SelectionResult:
    """Budget-aware selection.

    The percentage is a CEILING; the action selects on BYTES.  A class over
    budget is selected even when the disk is well under the threshold.  The
    two criteria (per-class bytes, disk percentage) are reported separately
    in :class:`SelectionResult` and never collapsed into a single boolean.

    Ownership is an INDEPENDENT gate (Emperor's rule: the owner's lifecycle
    is the tap).  ``ownership_verdicts`` maps class_key -> verdict string.
    Classes whose verdict is ``OWNERSHIP_LIVE_LANE`` or ``OWNERSHIP_UNKNOWN``
    are REFUSED and listed in ``refused_by_ownership``.  With no ownership
    evidence supplied (``None``), selection FAILS CLOSED: nothing is selected
    and ``ownership_evaluated`` is False.
    """
    entries = list(entries) if entries is not None else list(BUDGET_TABLE)
    overrides = measured_overrides or {}
    by_budget: List[str] = []
    for e in entries:
        mb = overrides.get(e.class_key, e.measured_bytes)
        if evaluate(mb, e.byte_budget) == BudgetStatus.OVER:
            by_budget.append(e.class_key)

    disk_over = disk_over_threshold(disk_usage_percent, threshold_percent)
    by_threshold: List[str] = [e.class_key for e in entries] if disk_over else []

    # candidate set = over-budget classes + (all classes if disk over ceiling)
    candidates: List[str] = []
    seen_cand: set = set()
    for k in by_budget + by_threshold:
        if k not in seen_cand:
            seen_cand.add(k)
            candidates.append(k)

    ownership_evaluated = ownership_verdicts is not None
    refused_by_ownership: List[str] = []
    selected: List[str] = []
    if not ownership_evaluated:
        # fail closed: no ownership evidence -> nothing selected
        return SelectionResult(
            selected=[],
            by_budget=by_budget,
            by_threshold=by_threshold,
            refused_by_ownership=[],
            disk_usage_percent=float(disk_usage_percent) if _is_number(disk_usage_percent) else 0.0,
            threshold_percent=float(threshold_percent),
            disk_over_threshold=disk_over,
            ownership_evaluated=False,
        )

    for k in candidates:
        verdict = resolve_ownership(k, ownership_verdicts)
        if verdict in (OWNERSHIP_LIVE_LANE, OWNERSHIP_UNKNOWN):
            refused_by_ownership.append(k)
        else:
            selected.append(k)

    # de-dup selected preserving order
    deduped: List[str] = []
    seen_sel: set = set()
    for k in selected:
        if k not in seen_sel:
            seen_sel.add(k)
            deduped.append(k)

    return SelectionResult(
        selected=deduped,
        by_budget=by_budget,
        by_threshold=by_threshold,
        refused_by_ownership=refused_by_ownership,
        disk_usage_percent=float(disk_usage_percent) if _is_number(disk_usage_percent) else 0.0,
        threshold_percent=float(threshold_percent),
        disk_over_threshold=disk_over,
        ownership_evaluated=True,
    )


def _is_number(v: Any) -> bool:
    try:
        float(v)
        return not isinstance(v, bool)
    except (TypeError, ValueError):
        return False


def select_over_budget(
    entries: Optional[Sequence[BudgetEntry]] = None,
    measured_overrides: Optional[Mapping[str, Any]] = None,
) -> List[str]:
    return [e.class_key for e in over_budget_entries(entries, measured_overrides)]


def select_classes(*args: Any, **kwargs: Any) -> SelectionResult:
    return select_for_action(*args, **kwargs)


def budget_aware_selection(*args: Any, **kwargs: Any) -> SelectionResult:
    return select_for_action(*args, **kwargs)


# ---------------------------------------------------------------------------
# Policy-side parsing (drift tripwire support)
# ---------------------------------------------------------------------------
def parse_frontmatter_version(text: str) -> Optional[str]:
    return parse_frontmatter_version_text(text)


def parse_frontmatter_version_text(text: str) -> Optional[str]:
    if not text.startswith("---"):
        return None
    end = text.find("\n---", 3)
    if end == -1:
        return None
    fm = text[3:end]
    for line in fm.splitlines():
        if ":" in line:
            key, val = line.split(":", 1)
            if key.strip().lower() in ("version", "ver", "revision"):
                return val.strip().strip('"').strip("'")
    return None


# public alias names used by tests
read_policy_version = parse_frontmatter_version
policy_frontmatter_version = parse_frontmatter_version


def _extract_tables(text: str) -> List[Tuple[List[str], List[List[str]]]]:
    """Extract markdown tables as (header_cells, [row_cells, ...])."""
    tables: List[Tuple[List[str], List[List[str]]]] = []
    lines = text.splitlines()
    i = 0
    n = len(lines)
    while i < n:
        line = lines[i].strip()
        if line.startswith("|") and "|" in line[1:]:
            # collect contiguous table block
            block: List[str] = []
            j = i
            while j < n and lines[j].strip().startswith("|"):
                block.append(lines[j].strip())
                j += 1
            if len(block) >= 2:
                header = [c.strip() for c in block[0].strip("|").split("|")]
                rows: List[List[str]] = []
                for row_line in block[1:]:
                    cells = [c.strip() for c in row_line.strip("|").split("|")]
                    # skip separator rows
                    if all(set(c.strip()) <= set("-: ") and "-" in c for c in cells if c.strip()):
                        continue
                    rows.append(cells)
                tables.append((header, rows))
            i = j
        else:
            i += 1
    return tables


def _class_column_index(header: Sequence[str]) -> Optional[int]:
    for idx, cell in enumerate(header):
        low = cell.lower()
        if "class" in low or "key" in low or "category" in low or "name" in low:
            return idx
    # fall back: a table that looks like a budget table gets first column
    low_header = " ".join(c.lower() for c in header)
    if any(tok in low_header for tok in ("budget", "measured", "provenance", "guard")):
        return 0
    return None


def parse_policy_budget_table(path: Union[str, Path]) -> List[str]:
    """Parse class keys out of the policy file's budget table.

    Returns the list of class keys found.  Returns ``[]`` if the file is
    missing or has no parseable budget table.
    """
    p = Path(path)
    if not p.exists():
        return []
    text = p.read_text(encoding="utf-8")
    keys: List[str] = []
    seen: set = set()
    for header, rows in _extract_tables(text):
        idx = _class_column_index(header)
        if idx is None:
            continue
        for row in rows:
            if len(row) <= idx:
                continue
            cell = row[idx].strip().strip("`").strip()
            if not cell:
                continue
            if cell.lower() in {"class", "class key", "key", "class_key"}:
                continue
            # skip separator-ish
            if set(cell) <= set("-: "):
                continue
            if cell not in seen:
                seen.add(cell)
                keys.append(cell)
    return keys




def _find_column_index(header: Sequence[str], *needles: str) -> Optional[int]:
    """Return the index of the first header cell containing any needle."""
    for idx, cell in enumerate(header):
        low = cell.lower()
        if any(n in low for n in needles):
            return idx
    return None


def parse_policy_byte_budgets(path: Union[str, Path]) -> Dict[str, Optional[int]]:
    """Parse the policy body's 'Byte budget' column into a slug -> int map.

    Returns ``{}`` if the file is missing or has no parseable budget table.
    A cell that cannot be parsed as an integer (e.g. UNMEASURED) maps to
    ``None``.
    """
    p = Path(path)
    if not p.exists():
        return {}
    text = p.read_text(encoding="utf-8")
    result: Dict[str, Optional[int]] = {}
    for header, rows in _extract_tables(text):
        key_idx = _class_column_index(header)
        if key_idx is None:
            continue
        budget_idx = _find_column_index(header, "budget")
        if budget_idx is None:
            # fall back: column after measured size if present
            measured_idx = _find_column_index(header, "measured")
            if measured_idx is not None and measured_idx + 1 < len(header):
                budget_idx = measured_idx + 1
            else:
                continue
        for row in rows:
            if len(row) <= max(key_idx, budget_idx):
                continue
            cell = row[key_idx].strip().strip("`").strip()
            if not cell or cell.lower() in {"class", "class key", "key", "class_key"}:
                continue
            if set(cell) <= set("-: "):
                continue
            raw = row[budget_idx].strip().strip("`").strip().replace(",", "")
            try:
                val: Optional[int] = int(raw)
            except (TypeError, ValueError):
                val = None
            result[cell] = val
    return result


def parse_policy_measured_sizes(path: Union[str, Path]) -> Dict[str, Optional[int]]:
    """Parse the policy body's 'Measured size' column into a slug -> int map.

    Non-integer cells (e.g. UNMEASURED) map to ``None``.
    """
    p = Path(path)
    if not p.exists():
        return {}
    text = p.read_text(encoding="utf-8")
    result: Dict[str, Optional[int]] = {}
    for header, rows in _extract_tables(text):
        key_idx = _class_column_index(header)
        if key_idx is None:
            continue
        meas_idx = _find_column_index(header, "measured")
        if meas_idx is None:
            meas_idx = _find_column_index(header, "size")
        if meas_idx is None:
            continue
        for row in rows:
            if len(row) <= max(key_idx, meas_idx):
                continue
            cell = row[key_idx].strip().strip("`").strip()
            if not cell or cell.lower() in {"class", "class key", "key", "class_key"}:
                continue
            if set(cell) <= set("-: "):
                continue
            raw = row[meas_idx].strip().strip("`").strip().replace(",", "")
            try:
                val: Optional[int] = int(raw)
            except (TypeError, ValueError):
                val = None
            result[cell] = val
    return result

def parse_policy_executability(path: Union[str, Path]) -> Dict[str, str]:
    """Parse the policy body's 'Executability' column into a slug -> value map.

    Returns ``{}`` if the file is missing or has no table carrying an
    'Executability' column (skip explicitly in that case).
    """
    p = Path(path)
    if not p.exists():
        return {}
    text = p.read_text(encoding="utf-8")
    result: Dict[str, str] = {}
    for header, rows in _extract_tables(text):
        key_idx = _class_column_index(header)
        if key_idx is None:
            continue
        exec_idx = _find_column_index(header, "executability")
        if exec_idx is None:
            continue
        for row in rows:
            if len(row) <= max(key_idx, exec_idx):
                continue
            cell = row[key_idx].strip().strip("`").strip()
            if not cell or cell.lower() in {"class", "class key", "key", "class_key"}:
                continue
            if set(cell) <= set("-: "):
                continue
            val = row[exec_idx].strip().strip("`").strip()
            result[cell] = val
    return result


# aliases
parse_budget_table_from_policy = parse_policy_budget_table
policy_byte_budgets = parse_policy_byte_budgets
policy_measured_sizes = parse_policy_measured_sizes
policy_executability = parse_policy_executability
policy_budget_class_keys = parse_policy_budget_table
extract_policy_class_keys = parse_policy_budget_table
