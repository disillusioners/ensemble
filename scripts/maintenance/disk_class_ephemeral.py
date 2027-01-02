#!/usr/bin/env python3
"""``disk_class_ephemeral`` — the ``.ephemeral/`` janitor class (MEASURE-ONLY v1).

WHY THIS MODULE EXISTS: the ephemeral-split commission routed regenerable
agent artifacts into a per-repository ``.ephemeral/`` tree.  Growth is
UNBOUNDED while the class is unruled, so the tree needs a janitor — but the
the ruling authority owns the byte budget, and until that ruling lands the class ships
MEASURE-ONLY: ``--apply`` REFUSES (rc=2) while ``byte_budget == 0``.

WHAT IT IS: a PEER of the sibling disk machinery
(``disk_class_budget.py``, ``disk_reclaim_eligibility.py``,
``disk_velocity.py``, ``disk_inflight_detector.py``) that runs in the
maintenance lane and needs no daemon state.  It authors NO budget values and
NO thresholds of its own — the sibling table is the ONE spec:

  * the class is the RESERVED ``ephemeral-dir`` row of ``BUDGET_TABLE``,
    EDITED IN PLACE by the registration patch (never a second key);
  * the per-subtree allocation is DERIVED at runtime:
    ``share_i = floor(B / n)`` over the observed ``.ephemeral/<agent>/``
    subtrees, remainder = class headroom (never allocated);
  * the age signal is the sibling's ``max_descendant_mtime`` for the
    subtree (a root mtime is CLOBBERED) and the unit's own ``st_btime``
    with the mtime fallback RECORDED in the receipt;
  * every floor is an ALIAS of a sibling constant: the 6 h universal floor
    is ``disk_reclaim_eligibility.DEFAULT_STALE_AFTER_S``, the 24 h class
    threshold is ``disk_inflight_detector.RECENT_LANE_WINDOW_HOURS``, the
    scratch keep-3 is ``pytest_scratch.DEFAULT_KEEP``.

THE FIVE LEGS (all consumed, none reimplemented — the sibling decides):

  1. OWNERSHIP   ``evaluate_lane_ownership`` over
                 ``lane_ownerships_from_kv_rows`` with
                 ``census_read_is_complete``.  LIVE ⇒ blocker; UNKNOWN ⇒
                 refusal; NOT_OWNED ⇒ permissive only on a COMPLETE census.
                 The census-acquisition convention is the sibling's own
                 (``retire_stage_trees.sh``): ``--census <file>`` or
                 ``$ENSEMBLE_WT_CENSUS``, a JSON object of ``wt.active.*`` /
                 ``wt.claim.*`` rows; a MISSING/UNREADABLE/EMPTY census is an
                 INCOMPLETE read.
  2. LIVENESS    the OWNER's live-ness via the in-flight detector constants
                 (``ENGAGED_INSTANCE_STATES`` / ``DEFAULT_IDLE_GRACE_S`` /
                 ``RECENT_LANE_WINDOW_HOURS``) plus the unit's creator-PID
                 marker (the ``pytest_scratch`` precedent: an unmarked dir
                 is NEVER deleted).  ``evaluate_liveness()`` is applied to
                 the OWNER when the census row carries a PID — never to the
                 residue unit itself (structurally UNKNOWN ⇒ permanent
                 no-op).
  3. UNPUSHED    ``evaluate_unpushed_commits`` — the per-tree count is
                 evaluated FOR REAL on the CONTAINING checkout
                 (``git rev-list --count origin/latest..HEAD``).
  4. CLEANLINESS the trackedness probe: ``git ls-files`` (tracked ⇒
                 blocker "durable content misfiled") + ``git check-ignore``
                 (not ignored ⇒ blocker).
  5. REGISTRATION ``resolve_registration`` — every in-checkout unit reads
                 REGISTERED_DESCENDANT ⇒ blocked.  THE ONE LOCAL OVERRIDE:
                 only the registration blocker, only under the SIX recorded
                 conditions, and NEVER for a registered NON-CANONICAL
                 worktree (the giter's ``git worktree remove`` owns that
                 tree's lifetime).

TAP AND PUMP: the tap is the OWNER's TERMINAL event (a census lane whose
state is closed/done/retired/merged/released — a QUIET owner is not
terminal).  This pass is the pump — a bounded safety net that may reclaim
ONLY when the tap fired AND the class is over budget AND every leg passes.
NEVER on age/size alone; never a quiet owner; never an untapped unit; never
a tracked file or any ``.agents/`` path; never write to git; never the
``.ephemeral/`` ROOT; never an agent dir; never to satisfy a percentage;
never a registered non-canonical worktree's ``.ephemeral/``.

EVENTS: exactly ONE kind, ``run-residue`` (a CONSUME kind in the sibling's
vocabulary), emitted ONLY when the reclaimed delta > 0 — a measure-only pass
emits NOTHING.  ``bytes_total`` is REQUIRED and EXPLICIT on every event: the
consumer defaults an ABSENT field to 10 GiB (``disk_velocity``
``VELOCITY_EVENT_DEFAULTS["run-residue"]``) against a ≈6.95 GiB floor, so
omitting the field trips the floor.  ``bytes_total`` = the DELTA actually
reclaimed in THIS pass (never a cumulative figure — the sibling consumes the
kind as one-shot consumption).  Transport = read the WHOLE event file
(``read_event_records``), append the record, rewrite ATOMICALLY (the
``write_state`` convention: temp file in the same directory + ``os.replace``)
under an exclusive ``fcntl.flock`` on ``<events-file>.lock`` — NEVER a
byte-append (the reader parses the whole file as JSON).

OI-11: a MEASURE pass proceeds with ownership UNKNOWN (it is never a no-op);
exit 3 (census-incomplete) is the APPLY path only.

EXIT CODES: 0 pass completed · 2 usage/interlock refusal (``--apply`` while
``byte_budget == 0``) · 3 census-incomplete (APPLY only) · 4 a selected
candidate BECAME unsafe at removal time (pass continues) · 5 removal failed.
"""

from __future__ import annotations

import argparse
import fcntl
import importlib.util
import json
import os
import subprocess
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Mapping, Optional, Sequence

# ---------------------------------------------------------------------------
# Sibling loading — the family is flat files, not a package.  Same convention
# as the detector's velocity loader: search the tree this file lives in
# first, then the installed tree.  A sibling that will not load is a HARD
# refusal (the janitor must never guess a budget or re-declare a verdict) —
# the ONE recorded exception is the outside-the-family pytest_scratch
# precedent (see ``SCRATCH_PRECEDENT_UNAVAILABLE`` below).
# ---------------------------------------------------------------------------
HERE = os.path.dirname(os.path.abspath(__file__))
_PARENT = os.path.dirname(HERE)
#: The installed-layout fallback ROOT for sibling lookup (the installed
#: ``scripts/`` dir); the maintenance fallback derives from it.  Overridable
#: from the environment (``ENSEMBLE_JANITOR_SIBLING_FALLBACK_DIR``) so a
#: STAGED-LAYOUT probe can neutralize the installed tree — point it at a
#: nonexistent dir — and never resolve a sibling from the live install.
#: Unset (or empty) = today's bytes: the live install path.
#: Test seam for the staged-payload probes; unset/empty = the live install
#: literal; not an operator knob — setting it redirects sibling loading.
INSTALLED_SCRIPTS_DIR = (
    os.environ.get("ENSEMBLE_JANITOR_SIBLING_FALLBACK_DIR")
    or "/home/nea/agents-ensemble/current/scripts"
)
INSTALLED_MAINTENANCE_DIR = os.path.join(INSTALLED_SCRIPTS_DIR, "maintenance")

# The family's ONE typed refusal is DECLARED by the root sibling
# (``disk_class_budget.SiblingUnavailable``) and re-exported here.  Until the
# root has loaded there is no typed refusal to raise, so a MISSING ROOT is the
# plain ``RuntimeError``; the name is rebound to the ONE class object right
# after the root loads and every later raise shares that identity — a
# cross-module ``except SiblingUnavailable`` in a sibling janitor catches it.
SiblingUnavailable = RuntimeError


def _loaded_sibling(path: str) -> Any:
    """The family module ALREADY loaded from ``path`` (resolved), or ``None``.

    ONE module object PER FILE: a sibling that this janitor — or another
    janitor's own import — has already executed is REUSED, never re-executed.
    That is what makes class IDENTITY survive across the family (the root
    sibling's ``SiblingUnavailable`` is the same object everywhere).
    """
    target = os.path.realpath(path)
    for module in list(sys.modules.values()):
        if getattr(module, "__disk_sibling_file__", None) == target:
            return module
    return None


def _load_sibling(name: str, search_dirs: Sequence[str]) -> Any:
    for base in search_dirs:
        path = os.path.join(base, name + ".py")
        if not os.path.isfile(path):
            continue
        cached = _loaded_sibling(path)
        if cached is not None:
            return cached
        spec = importlib.util.spec_from_file_location(f"ephemeral_janitor.{name}", path)
        if spec is None or spec.loader is None:
            continue
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        try:
            spec.loader.exec_module(module)
        except BaseException:
            sys.modules.pop(spec.name, None)  # a half-executed sibling is never reused
            raise
        module.__disk_sibling_file__ = os.path.realpath(path)
        return module
    raise SiblingUnavailable(
        f"sibling {name}.py not found in {list(search_dirs)} — the janitor "
        "refuses to run without its siblings (no re-declared vocabulary)"
    )


_budget = _load_sibling("disk_class_budget", (HERE, INSTALLED_MAINTENANCE_DIR))
SiblingUnavailable = _budget.SiblingUnavailable  # the family's ONE class object
_elig = _load_sibling("disk_reclaim_eligibility", (HERE, INSTALLED_MAINTENANCE_DIR))
_velocity = _load_sibling("disk_velocity", (HERE, INSTALLED_MAINTENANCE_DIR))
_detector = _load_sibling("disk_inflight_detector", (HERE, INSTALLED_MAINTENANCE_DIR))
# The scratch keep-3 + creator-PID-marker precedent lives OUTSIDE the
# maintenance family (scripts/pytest_scratch.py) — same search convention.
# It IS a declared member of the shipped set (executor_family_paths) and a
# staged payload carries it.  The DEGRADE below is only a fail-closed guard
# for a layout that LACKS it — RECORDED (``SCRATCH_PRECEDENT_UNAVAILABLE`` →
# report key + stderr), never silent and never a re-declared constant: without
# the precedent's marker vocabulary NO unit can be recognised as marked, so
# every unit reads as UNMARKED ("an unmarked dir is NEVER deleted" — liveness
# UNKNOWN ⇒ never reclaimable) and ``--apply`` refuses rc=2.  The four
# maintenance-family siblings above stay HARD refusals.
SCRATCH_PRECEDENT_UNAVAILABLE: Optional[str] = None
try:
    _scratch = _load_sibling("pytest_scratch", (_PARENT, INSTALLED_SCRIPTS_DIR))
except SiblingUnavailable as _scratch_exc:
    _scratch = None
    SCRATCH_PRECEDENT_UNAVAILABLE = str(_scratch_exc)
    sys.stderr.write(
        "[disk_class_ephemeral] DEGRADED: the pytest_scratch precedent is "
        f"unavailable — {SCRATCH_PRECEDENT_UNAVAILABLE}; the creator-PID "
        "vocabulary is unknown, so every unit reads as UNMARKED (never "
        "reclaimable) and --apply refuses\n"
    )

# ---------------------------------------------------------------------------
# The class — the sibling's ONE spec, consumed (never re-authored)
# ---------------------------------------------------------------------------
CLASS_KEY = "ephemeral-dir"
EPHEMERAL_SEGMENT = ".ephemeral"
#: The creator-PID marker name — the ``pytest_scratch`` precedent's own name
#: (``None`` when the precedent is unavailable: every unit is unmarked).
CREATOR_PID_MARKER = _scratch.SESSION_PID_FILENAME if _scratch is not None else None
#: Strict-PID shape — the precedent's own regex (never a hand-rolled one).
CREATOR_PID_RE = _scratch.PID_RE if _scratch is not None else None
DEFAULT_UPSTREAM_REF = "origin/latest"

# Floor aliases — house constants, named not line-pinned.
UNIVERSAL_FLOOR_S = float(_elig.DEFAULT_STALE_AFTER_S)  # 6 h
CLASS_AGE_THRESHOLD_S = int(_detector.RECENT_LANE_WINDOW_HOURS) * 3600  # 24 h
SCRATCH_KEEP = int(_scratch.DEFAULT_KEEP) if _scratch is not None else None  # keep-3 scratch count (None = degraded)
EXPECTED_POLICY_VERSION = _budget.EXPECTED_POLICY_VERSION
OWNER_ENGAGED_STATES = frozenset(_detector.ENGAGED_INSTANCE_STATES)
OWNER_IDLE_GRACE_S = int(_detector.DEFAULT_IDLE_GRACE_S)
OWNER_RECENT_WINDOW_HOURS = int(_detector.RECENT_LANE_WINDOW_HOURS)
EVENT_KIND = _velocity.EVENT_KIND_RUN_RESIDUE  # "run-residue" — the ONE kind

#: The registration-override reason code (the receipt carries it verbatim).
REGISTRATION_OVERRIDE_REASON = "local-override:registration-only-six-conditions"
#: The clause the receipt records for every overridden unit.
REGISTRATION_OVERRIDE_CLAUSE = (
    "sibling fence REGISTERED_DESCENDANT overridden for an in-canonical-"
    "checkout .ephemeral/ unit: (1) verdict exactly REGISTERED_DESCENDANT; "
    "(2) unit under a .ephemeral/ segment; (3) git check-ignore says "
    "ignored; (4) git ls-files says untracked; (5) unit not itself a "
    "registered path; (6) no other blocker and no unknown. NEVER for a "
    "registered non-canonical worktree (git worktree remove owns it)."
)


def ephemeral_entry() -> Any:
    """The class row — read at RUNTIME from the sibling's table (never a copy)."""
    entry = _budget.entry_for(CLASS_KEY)
    if entry is None:
        raise SiblingUnavailable(
            f"class row {CLASS_KEY!r} missing from the sibling BUDGET_TABLE"
        )
    return entry


# ---------------------------------------------------------------------------
# Derived allocation — equal share, remainder = class headroom
# ---------------------------------------------------------------------------
def compute_subtree_shares(byte_budget: int, subtree_count: int) -> tuple[int, int]:
    """``(share, headroom)`` — ``share_i = floor(B / n)``, remainder kept.

    The remainder is CLASS HEADROOM: never allocated, never spread back over
    the subtrees (no proportional reallocation).
    """
    n = int(subtree_count)
    b = max(0, int(byte_budget))
    if n <= 0:
        return (0, b)
    share = b // n
    return (share, b - share * n)


def agent_subtrees(root: str) -> list[str]:
    """The observed ``.ephemeral/<agent>/`` subtrees (immediate child dirs)."""
    try:
        return sorted(
            os.path.join(root, name)
            for name in os.listdir(root)
            if os.path.isdir(os.path.join(root, name))
        )
    except OSError:
        return []


def _tree_bytes(path: str) -> int:
    total = 0
    for dirpath, _dirnames, filenames in os.walk(path, onerror=lambda exc: None):
        for name in filenames:
            try:
                total += os.lstat(os.path.join(dirpath, name)).st_size
            except OSError:
                continue
    return total


def measured_subtree_bytes(root: str) -> dict[str, int]:
    """Per-agent-subtree measured bytes (the janitor's own measurement)."""
    return {sub: _tree_bytes(sub) for sub in agent_subtrees(root)}


# ---------------------------------------------------------------------------
# Age — subtree via max_descendant_mtime, unit via st_btime (fallback recorded)
# ---------------------------------------------------------------------------
def unit_age_seconds(unit: str, now: float) -> tuple[Optional[float], str]:
    """``(age_seconds | None, basis)`` for ONE reclaim unit.

    First choice is the unit's own ``st_birthtime``; when the filesystem does
    not supply one, the fallback is the newest DESCENDANT mtime (the
    sibling's ``max_descendant_mtime`` — never a bare unit mtime when the
    unit is a directory, because directory mtimes are clobbered by
    content churn).  The basis is RECORDED either way so a receipt never
    shows an age without saying how it was read.
    """
    try:
        st = os.lstat(unit)
    except OSError:
        return None, "unreadable"
    btime = getattr(st, "st_birthtime", None)
    if btime:
        return max(0.0, now - float(btime)), "st_btime"
    if not os.path.isdir(unit):
        # a FILE unit: os.walk yields nothing over it — its own mtime IS the
        # newest descendant mtime.
        return max(0.0, now - float(st.st_mtime)), "mtime-fallback:file-mtime"
    newest, _path = _elig.max_descendant_mtime(unit)
    if newest is None:
        return None, "mtime-unreadable"
    return max(0.0, now - float(newest)), "mtime-fallback:max-descendant-mtime"


# ---------------------------------------------------------------------------
# Reclaim units — the DEEPEST classified leaf (never the root, never the agent dir)
# ---------------------------------------------------------------------------
def iter_units(subtree: str) -> list[str]:
    """The reclaim units under ONE agent subtree: files + empty leaf dirs.

    A unit is the deepest classified leaf: every FILE is a unit; a DIRECTORY
    is a unit only when nothing below it is reclaimable content any more
    (i.e. it holds only empty dirs).  The agent dir itself and the
    ``.ephemeral/`` root are never units.
    """
    units: list[str] = []
    empty_dirs: list[str] = []
    for dirpath, dirnames, filenames in os.walk(subtree, onerror=lambda exc: None):
        dirnames.sort()
        for name in filenames:
            units.append(os.path.join(dirpath, name))
        if not filenames and not dirnames and dirpath != subtree:
            empty_dirs.append(dirpath)
    units.extend(sorted(empty_dirs, reverse=True))
    return units


# ---------------------------------------------------------------------------
# Census acquisition — the sibling's own convention (retire_stage_trees.sh)
# ---------------------------------------------------------------------------
def read_census_rows(census_path: Optional[str]) -> tuple[Optional[dict], Optional[str]]:
    """Load the ``wt.active.*`` / ``wt.claim.*`` census rows (JSON object).

    A MISSING/UNREADABLE/EMPTY/NOT-OBJECT census is an INCOMPLETE read —
    the same ruling as the sibling script: an empty census read is not
    proof that nothing is claimed.  Returns ``(rows|None, reason|None)``.
    """
    if not census_path:
        return None, "no-census-source"
    try:
        with open(census_path, encoding="utf-8") as handle:
            loaded = json.load(handle)
    except FileNotFoundError:
        return None, "census-missing"
    except Exception as exc:  # noqa: BLE001 - unreadable is unreadable
        return None, f"census-unreadable:{type(exc).__name__}"
    if not isinstance(loaded, dict):
        return None, "census-not-a-json-object"
    return loaded, None


@dataclass
class CensusGate:
    """The ownership census read, in the sibling's vocabulary."""

    rows: Optional[dict]
    ownerships: tuple
    complete: bool
    reason: Optional[str] = None

    @classmethod
    def acquire(cls, census_path: Optional[str]) -> "CensusGate":
        rows, reason = read_census_rows(census_path)
        if rows is None:
            return cls(rows=None, ownerships=(), complete=False, reason=reason)
        complete = bool(_elig.census_read_is_complete(rows))
        if complete:
            return cls(
                rows=rows,
                ownerships=_elig.lane_ownerships_from_kv_rows(rows),
                complete=True,
                reason=None,
            )
        return cls(rows=rows, ownerships=(), complete=False, reason="census-empty")


# ---------------------------------------------------------------------------
# Real-world probes (git) — injectable so the decision tests stay hermetic
# ---------------------------------------------------------------------------
GitRunner = Callable[[Sequence[str], str], tuple[int, str]]


def _default_git_runner(args: Sequence[str], cwd: str) -> tuple[int, str]:
    try:
        proc = subprocess.run(
            ["git", *args],
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return (128, "")
    return (proc.returncode, proc.stdout)


def tracked_probe(unit: str, repo_root: str, runner: Optional[GitRunner] = None) -> Optional[bool]:
    """True when git TRACKS the unit (durable content misfiled ⇒ never reclaim).

    ``None`` when the probe could not run (the caller must treat that as
    unknown ⇒ refuse).
    """
    run = runner or _default_git_runner
    rel = os.path.relpath(unit, repo_root)
    rc, _out = run(["ls-files", "--error-unmatch", "--", rel], repo_root)
    if rc == 0:
        return True
    if rc == 1:
        return False
    return None  # 128: not a repo / git failed ⇒ unknown


def ignored_probe(unit: str, repo_root: str, runner: Optional[GitRunner] = None) -> Optional[bool]:
    """True when git IGNORES the unit (the ``/.ephemeral/`` rule holds)."""
    run = runner or _default_git_runner
    rel = os.path.relpath(unit, repo_root)
    rc, _out = run(["check-ignore", "--", rel], repo_root)
    if rc == 0:
        return True
    if rc == 1:
        return False
    return None


def unpushed_probe(
    repo_root: str,
    upstream_ref: str = DEFAULT_UPSTREAM_REF,
    runner: Optional[GitRunner] = None,
) -> Optional[int]:
    """The PER-TREE unpushed count — evaluated FOR REAL in the containing tree."""
    run = runner or _default_git_runner
    rc, out = run(["rev-list", "--count", f"{upstream_ref}..HEAD"], repo_root)
    if rc != 0:
        return None
    try:
        return int(out.strip())
    except ValueError:
        return None


def registered_worktree_paths(repo_root: str, runner: Optional[GitRunner] = None) -> list[str]:
    """The registered-worktree set — ``git worktree list --porcelain`` (EXACT)."""
    run = runner or _default_git_runner
    rc, out = run(["worktree", "list", "--porcelain"], repo_root)
    if rc != 0:
        return []
    paths: list[str] = []
    for line in out.splitlines():
        if line.startswith("worktree "):
            paths.append(line[len("worktree "):].strip())
    return paths


# ---------------------------------------------------------------------------
# Liveness — the OWNER's live-ness (detector vocabulary) + the creator marker
# ---------------------------------------------------------------------------
def _marker_chain(unit: str, subtree: Optional[str] = None) -> list[str]:
    """The dirs whose creator-PID marker governs ``unit``, nearest first.

    The ``pytest_scratch`` precedent marks a SESSION DIR; a file unit is
    governed by its own container's marker.  The chain is the unit itself
    (when a dir), then its containers UP TO AND INCLUDING the agent subtree
    — never above it (a marker at the ``.ephemeral/`` root would mark
    everything, which is not a marker, it is a hole).
    """
    candidates: list[str] = []
    cur = os.path.abspath(unit)
    if os.path.isdir(cur):
        candidates.append(cur)
    stop = os.path.abspath(subtree) if subtree else None
    parent = os.path.dirname(cur)
    while True:
        candidates.append(parent)
        if stop is None or parent == stop or not parent.startswith(stop + os.sep):
            break
        parent = os.path.dirname(parent)
    seen: set[str] = set()
    return [c for c in candidates if not (c in seen or seen.add(c))]


def read_creator_pid_marker(unit: str, subtree: Optional[str] = None) -> Optional[int]:
    """Parse the unit's creator-PID marker (the ``pytest_scratch`` precedent).

    The marker may sit ON the unit (a directory) or on any container within
    the unit's agent subtree.  ``None`` unless the WHOLE marker content is a
    strict PID — and ``None`` means foreign/corrupt/MISSING: an unmarked
    unit is never deleted.  DEGRADED (precedent unavailable): the marker
    vocabulary is unknown, so NO unit can be recognised as marked — every
    unit is unmarked.
    """
    if CREATOR_PID_MARKER is None or CREATOR_PID_RE is None:
        return None
    for base in _marker_chain(unit, subtree):
        marker = os.path.join(base, CREATOR_PID_MARKER)
        try:
            with open(marker, encoding="utf-8", errors="replace") as handle:
                raw = handle.read()
        except OSError:
            continue
        raw = raw.strip()
        if not CREATOR_PID_RE.match(raw):
            continue
        return int(raw)
    return None


def _pid_alive(pid: int) -> bool:
    """``/proc/<pid>`` existence.  No procfs ⇒ treat everything as live."""
    if not os.path.isdir("/proc/self"):
        return True  # conservative
    return os.path.isdir(f"/proc/{pid}")


def evaluate_ephemeral_liveness(
    unit: str,
    *,
    owner_state: Optional[str],
    owner_pid: Optional[int],
    creator_pid: Optional[int],
    now: float,
    process_table: Any,
    lane_last_activity: Optional[float] = None,
) -> tuple[Any, dict]:
    """The liveness leg for ONE unit.  Returns ``(LivenessDecision, legs)``.

    The verdict is ALIVE when ANY leg says alive (an engaged owner, a live
    creator PID, a live owner PID, lane activity inside the recent window);
    UNKNOWN when a leg cannot be evaluated — including the UNMARKED unit,
    which is structurally unknown and therefore NEVER reclaimable;
    DEAD only when every evaluable leg agrees dead.
    """
    legs: dict[str, str] = {}
    reasons: list[str] = []

    if creator_pid is None:
        legs["creator_pid_marker"] = _elig.LIVENESS_UNKNOWN
        reasons.append("creator-pid-marker-absent:unmarked_unit_never_reclaimed")
    elif _pid_alive(creator_pid):
        legs["creator_pid_marker"] = _elig.LIVENESS_ALIVE
        reasons.append(f"creator-pid-{creator_pid}-alive")
    else:
        legs["creator_pid_marker"] = _elig.LIVENESS_DEAD

    if owner_state is not None:
        state = str(owner_state).strip().lower()
        if state in OWNER_ENGAGED_STATES:
            legs["owner_state"] = _elig.LIVENESS_ALIVE
            reasons.append(f"owner-engaged:{state}")
        elif state in {"dead", "closed", "done", "retired", "merged", "released"}:
            legs["owner_state"] = _elig.LIVENESS_DEAD
        else:
            legs["owner_state"] = _elig.LIVENESS_UNKNOWN
            reasons.append(f"owner-state-unmappable:{state}")

    if owner_pid is not None:
        owner_decision = _elig.evaluate_liveness(
            _elig.LivenessEvidence(
                run_id=os.path.basename(unit),
                recorded_pid=owner_pid,
                process_table=process_table,
                now=now,
                stale_after_s=UNIVERSAL_FLOOR_S,
            )
        )
        legs["owner_pid"] = owner_decision.verdict
        if owner_decision.alive:
            reasons.append("owner-pid-alive")
    else:
        legs["owner_pid"] = "not_evidenced"

    if lane_last_activity is not None:
        if (now - lane_last_activity) <= CLASS_AGE_THRESHOLD_S:
            legs["lane_recent_activity"] = _elig.LIVENESS_ALIVE
            reasons.append("lane-activity-within-recent-window")
        else:
            legs["lane_recent_activity"] = _elig.LIVENESS_DEAD

    alive = _elig.LIVENESS_ALIVE in legs.values()
    unknown = _elig.LIVENESS_UNKNOWN in legs.values()
    if alive:
        verdict = _elig.LIVENESS_ALIVE
    elif unknown:
        verdict = _elig.LIVENESS_UNKNOWN
    else:
        verdict = _elig.LIVENESS_DEAD
    return (
        _elig.LivenessDecision(verdict=verdict, legs=legs, reasons=tuple(reasons)),
        legs,
    )


# ---------------------------------------------------------------------------
# The five legs for ONE unit — the sibling decides, we map + receipt
# ---------------------------------------------------------------------------
@dataclass
class UnitCandidate:
    """One reclaim unit with its measurement."""

    path: str
    subtree: str
    bytes: int
    age_s: Optional[float] = None
    age_basis: str = ""


@dataclass
class Probes:
    """The real-world probes, injectable for hermetic tests."""

    repo_root: str
    runner: Optional[GitRunner] = None
    process_table: Any = None
    upstream_ref: str = DEFAULT_UPSTREAM_REF

    def __post_init__(self) -> None:
        if self.process_table is None:
            self.process_table = _elig.read_process_table(exclude_pids={os.getpid()})


@dataclass
class UnitReceipt:
    """One unit's full receipt: every raw verdict + the measurement."""

    candidate: UnitCandidate
    ownership_verdict: str
    ownership_reason: str = ""
    liveness_verdict: str = ""
    liveness_legs: dict = field(default_factory=dict)
    unpushed_verdict: str = ""
    tracked: Optional[bool] = None
    ignored: Optional[bool] = None
    registration_verdict: str = ""
    registration_raw_verdict: str = ""
    override_applied: bool = False
    override_reason: str = ""
    override_clause: str = ""
    decision_verdict: str = ""
    blockers: tuple = ()
    unknowns: tuple = ()
    notes: tuple = ()


def evaluate_unit_legs(cand: UnitCandidate, gate: CensusGate, probes: Probes, *, now: float, hold_contents=None) -> tuple[Any, UnitReceipt]:
    """Run the FIVE legs for one unit and let the sibling decide.

    Returns ``(ReclaimDecision, UnitReceipt)``.  The sibling's
    ``decide_reclaim_eligibility`` is THE decision function; this module
    only maps our candidates into its vocabulary (plus the ONE recorded
    registration override).
    """
    rel_under_ephemeral = f"{os.sep}{EPHEMERAL_SEGMENT}{os.sep}" in cand.path + os.sep

    # ── leg 1 OWNERSHIP ────────────────────────────────────────────────────
    ownership = _elig.evaluate_lane_ownership(
        cand.path, gate.ownerships, census_complete=gate.complete
    )

    # ── leg 2 LIVENESS ─────────────────────────────────────────────────────
    owner_state, owner_pid, lane_activity = _owner_evidence(cand.path, gate)
    creator_pid = read_creator_pid_marker(cand.path, cand.subtree)
    liveness, legs = evaluate_ephemeral_liveness(
        cand.path,
        owner_state=owner_state,
        owner_pid=owner_pid,
        creator_pid=creator_pid,
        now=now,
        process_table=probes.process_table,
        lane_last_activity=lane_activity,
    )

    # ── leg 3 UNPUSHED (for real, on the containing checkout) ─────────────
    count = unpushed_probe(probes.repo_root, probes.upstream_ref, probes.runner)
    unpushed = _elig.evaluate_unpushed_commits(
        _elig.UnpushedEvidence(
            tree_path=probes.repo_root,
            upstream_ref=probes.upstream_ref,
            per_tree_count=count,
        )
    )

    # ── leg 4 CLEANLINESS = the trackedness probe ─────────────────────────
    tracked = tracked_probe(cand.path, probes.repo_root, probes.runner)
    ignored = ignored_probe(cand.path, probes.repo_root, probes.runner)
    clean: Optional[bool] = None
    if tracked is False and ignored is True:
        clean = True
    elif tracked is None or ignored is None:
        clean = None  # unreadable probe ⇒ unknown ⇒ refuse
    else:
        clean = False  # tracked (misfiled durable) or not ignored ⇒ dirty

    # ── leg 5 REGISTRATION ─────────────────────────────────────────────────
    registered = registered_worktree_paths(probes.repo_root, probes.runner)
    registration = _elig.resolve_registration(cand.path, registered)

    # ── the D4 protect class — CONSUMED, vacuous for our units by ruling ──
    # design §5.3: ".ephemeral/ holds no commits, so the D4 leg is vacuous
    # for our files — but the UNPUSHED leg still applies to the containing
    # checkout, and the protect class STANDS."  The evidence we hand the
    # sibling: an .ephemeral/ unit is NOT a commit-bearing tree — it is
    # regenerable evidence by the manifest's regenerability test, and a
    # TRACKED misfile never reaches this point because leg 4 refuses it
    # first.  content_exists_elsewhere=True / uncovered_commits=0 ⇒ the
    # sibling derives D4_ELSEWHERE ⇒ a permissive NOTE (never a refusal).
    d4 = _elig.evaluate_d4_reachability(
        _elig.D4Evidence(
            tree_path=cand.path,
            content_exists_elsewhere=True,
            uncovered_commits=0,
            command="ephemeral-class:regenerable-evidence-no-commits",
        )
    )

    decision = _elig.decide_reclaim_eligibility(
        cand.path,
        registration=registration,
        liveness=liveness,
        ownership=ownership,
        unpushed=unpushed,
        d4=d4,
        clean=clean,
        hold_contents=hold_contents,
    )

    receipt = UnitReceipt(
        candidate=cand,
        ownership_verdict=ownership.verdict,
        ownership_reason=ownership.reason,
        liveness_verdict=liveness.verdict,
        liveness_legs=dict(legs),
        unpushed_verdict=unpushed.verdict,
        tracked=tracked,
        ignored=ignored,
        registration_verdict=registration.verdict,
        registration_raw_verdict=registration.verdict,
        decision_verdict=decision.verdict,
        blockers=decision.blockers,
        unknowns=decision.unknowns,
        notes=decision.notes,
    )

    # ── THE ONE LOCAL OVERRIDE: registration-only, six recorded conditions ─
    if (
        registration.verdict == _elig.REGISTRATION_DESCENDANT
        and rel_under_ephemeral
        and ignored is True
        and tracked is False
        and cand.path not in set(registered)
        and list(decision.blockers)
        == [f"registration:{registration.verdict}:{registration.reason}"]
        and not decision.unknowns
        and _containing_registered_path(cand.path, registered) == _canonical_root(probes.repo_root)
    ):
        relaxed_registration = _elig.RegistrationResolution(
            requested=cand.path,
            normalised=cand.path,
            verdict=_elig.REGISTRATION_UNREGISTERED,
            reason=REGISTRATION_OVERRIDE_REASON,
        )
        decision = _elig.decide_reclaim_eligibility(
            cand.path,
            registration=relaxed_registration,
            liveness=liveness,
            ownership=ownership,
            unpushed=unpushed,
            d4=d4,
            clean=clean,
            hold_contents=hold_contents,
        )
        receipt.override_applied = decision.reclaimable
        receipt.override_reason = REGISTRATION_OVERRIDE_REASON
        receipt.override_clause = REGISTRATION_OVERRIDE_CLAUSE
        receipt.registration_verdict = relaxed_registration.verdict
        receipt.decision_verdict = decision.verdict
        receipt.blockers = decision.blockers
        receipt.unknowns = decision.unknowns
        receipt.notes = decision.notes

    return decision, receipt


def _containing_registered_path(unit: str, registered: Sequence[str]) -> Optional[str]:
    """The registered path that CONTAINS the unit (the registration ancestor)."""
    best: Optional[str] = None
    for reg in registered:
        try:
            common = os.path.commonpath([os.path.abspath(reg), os.path.abspath(unit)])
        except ValueError:
            continue
        if common == os.path.abspath(reg):
            if best is None or len(os.path.abspath(reg)) > len(os.path.abspath(best)):
                best = reg
    return best


def _canonical_root(repo_root: str) -> str:
    """The canonical checkout — the containing repo's toplevel, normalised."""
    return os.path.abspath(repo_root)


def _owner_evidence(unit: str, gate: CensusGate) -> tuple[Optional[str], Optional[int], Optional[float]]:
    """The owning lane's ``(owner_state, owner_pid, last_activity)`` for a unit.

    Matched against the census ownerships (the lane whose worktree path
    contains the unit).  ``census_source`` rows may carry a richer ``state``
    (the detector's instance-state vocabulary) and a ``heartbeat_at``-style
    activity timestamp.
    """
    if gate.rows:
        for _key, row in sorted(gate.rows.items()):
            if not isinstance(row, Mapping):
                continue
            path = row.get("path")
            if not isinstance(path, str) or not path:
                continue
            try:
                common = os.path.commonpath([os.path.abspath(path), os.path.abspath(unit)])
            except ValueError:
                continue
            if common == os.path.abspath(path):
                state = row.get("owner_state") or row.get("state")
                pid = row.get("owner_pid")
                activity = row.get("last_activity") or row.get("heartbeat_at")
                activity_s: Optional[float] = None
                if isinstance(activity, (int, float)):
                    activity_s = float(activity)
                elif isinstance(activity, str):
                    parsed = _parse_ts(activity)
                    if parsed is not None:
                        activity_s = parsed
                return (
                    str(state) if state is not None else None,
                    int(pid) if isinstance(pid, int) else None,
                    activity_s,
                )
    return None, None, None


def _parse_ts(text: str) -> Optional[float]:
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp()
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------------------
# Events — ONE kind, delta-only, read-modify-write under flock
# ---------------------------------------------------------------------------
def append_event_record(events_path: str, record: dict) -> list[str]:
    """Append ONE event record via read-modify-write under an exclusive lock.

    The reader (``read_event_records``) parses the WHOLE file as JSON, so a
    byte-level append CORRUPTS it.  The transport is: flock
    ``<events-file>.lock`` exclusively → read whole → append the record →
    rewrite atomically (the ``write_state`` convention: temp file in the
    same directory + ``os.replace``) → release.
    """
    lock_path = events_path + ".lock"
    lock_dir = os.path.dirname(os.path.abspath(lock_path)) or "."
    os.makedirs(lock_dir, exist_ok=True)
    warnings: list[str] = []
    with open(lock_path, "a+", encoding="utf-8") as lock_fh:
        fcntl.flock(lock_fh.fileno(), fcntl.LOCK_EX)
        try:
            records, warn = _detector.read_event_records(events_path, state_path="")
            warnings.extend(warn)
            records.append(record)
            _detector.write_state(events_path, {"events": records})
        finally:
            fcntl.flock(lock_fh.fileno(), fcntl.LOCK_UN)
    return warnings


def build_reclaim_event(delta_bytes: int, detail: str, *, now: Optional[datetime] = None) -> dict:
    """The ONE event this class emits: ``run-residue``, delta EXPLICIT.

    ``bytes_total`` is REQUIRED and EXPLICIT — the sibling consumer defaults
    an ABSENT field to 10 GiB, which would trip its floor against a real
    delta.  Emitted ONLY when ``delta_bytes > 0`` (the caller enforces).
    """
    event = _velocity.DiskEvent(
        kind=EVENT_KIND,
        bytes_total=int(delta_bytes),
        bytes_per_hour=0.0,
        observed_at=now or datetime.now(timezone.utc),
        detail=detail,
    )
    return event.as_dict()


# ---------------------------------------------------------------------------
# The pass — measure (always) / apply (interlocked)
# ---------------------------------------------------------------------------
EXIT_OK = 0
EXIT_USAGE_REFUSED = 2
EXIT_CENSUS_INCOMPLETE = 3
EXIT_BECAME_UNSAFE = 4
EXIT_REMOVAL_FAILED = 5

REMOVAL_SAFE = "removed"
REMOVAL_BECAME_UNSAFE = "became-unsafe"
REMOVAL_FAILED = "removal-failed"


def _remover(path: str) -> None:
    """Remove ONE unit — file or empty dir tree (shutil-free: os only)."""
    if os.path.islink(path) or os.path.isfile(path):
        os.unlink(path)
        return
    for dirpath, dirnames, filenames in os.walk(path, topdown=False, onerror=lambda exc: None):
        for name in filenames:
            try:
                os.unlink(os.path.join(dirpath, name))
            except OSError:
                pass
        for name in dirnames:
            try:
                os.rmdir(os.path.join(dirpath, name))
            except OSError:
                pass
    os.rmdir(path)


def run_pass(
    root: str,
    *,
    census_path: Optional[str] = None,
    events_path: Optional[str] = None,
    apply: bool = False,
    now: Optional[float] = None,
    probes: Optional[Probes] = None,
    remover: Callable[[str], None] = _remover,
) -> tuple[int, dict]:
    """One janitor pass over ``root`` (the ``.ephemeral/`` tree).

    MEASURE (default) always proceeds — OI-11: with an incomplete census the
    pass measures with ownership UNKNOWN and exits 0.  ``--apply`` first
    checks the census (incomplete ⇒ rc=3, nothing removed) and the interlock
    (``byte_budget == 0`` ⇒ rc=2, nothing removed), then re-checks every
    selected candidate at removal time (a candidate that became unsafe ⇒
    rc=4, the pass continues; a failed removal ⇒ rc=5).
    """
    now = now if now is not None else datetime.now(timezone.utc).timestamp()
    entry = ephemeral_entry()
    byte_budget = int(entry.byte_budget)
    gate = CensusGate.acquire(census_path)
    probes = probes or Probes(repo_root=os.path.dirname(os.path.abspath(root)) or ".")

    report: dict[str, Any] = {
        "class_key": CLASS_KEY,
        "root": root,
        "byte_budget": byte_budget,
        "measured_label": entry.measured_label,
        "mode": "apply" if apply else "measure",
        "census_complete": gate.complete,
        "census_reason": gate.reason,
        # None unless the pytest_scratch precedent is absent (e.g. an
        # incomplete / pre-closure payload): then the RECORDED degrade
        # reason — never a silent swallow.
        "scratch_precedent_unavailable": SCRATCH_PRECEDENT_UNAVAILABLE,
        "allocation": {},
        "candidates": [],
        "selected": [],
        "removed": [],
        "became_unsafe": [],
        "removal_failed": [],
        "events_emitted": 0,
        "bytes_reclaimed": 0,
    }

    if not os.path.isdir(root):
        report["error"] = f"root-not-a-directory:{root}"
        return (EXIT_USAGE_REFUSED, report)
    if os.path.basename(os.path.abspath(root.rstrip(os.sep))) != EPHEMERAL_SEGMENT:
        # STRUCTURAL fence: the janitor only ever runs over a `.ephemeral/`
        # root — never an `.agents/` tree, never an arbitrary directory.
        report["error"] = "not-an-ephemeral-root:the-janitor-never-touches-anything-else"
        return (EXIT_USAGE_REFUSED, report)

    # NEVER the root itself, never an agent dir: units are deepest leaves.
    subtree_sizes = measured_subtree_bytes(root)
    subtrees = agent_subtrees(root)
    share, headroom = compute_subtree_shares(byte_budget, len(subtrees))
    measured_total = sum(subtree_sizes.values())
    over_budget = _budget.evaluate(measured_total, byte_budget) == _budget.BudgetStatus.OVER
    excess = max(0, measured_total - byte_budget)
    report["allocation"] = {
        "subtree_count": len(subtrees),
        "share_per_subtree": share,
        "class_headroom": headroom,
        "measured_total": measured_total,
        "over_budget": over_budget,
        "excess_bytes": excess,
        "universal_floor_s": UNIVERSAL_FLOOR_S,
        "class_age_threshold_s": CLASS_AGE_THRESHOLD_S,
        "scratch_keep": SCRATCH_KEEP,
    }

    # ── candidates: every unit in every agent subtree, measured ────────────
    candidates: list[UnitCandidate] = []
    for sub in subtrees:
        for unit in iter_units(sub):
            size = os.lstat(unit).st_size if os.path.isfile(unit) and not os.path.islink(unit) else 0
            try:
                size = sum(
                    os.lstat(os.path.join(dp, f)).st_size
                    for dp, _dn, fn in os.walk(unit, onerror=lambda exc: None)
                    for f in fn
                ) if os.path.isdir(unit) else size
            except OSError:
                pass
            age, basis = unit_age_seconds(unit, now)
            candidates.append(
                UnitCandidate(
                    path=unit,
                    subtree=sub,
                    bytes=size,
                    age_s=age,
                    age_basis=basis,
                )
            )

    hold_contents = _elig.collect_hold_contents(_elig.collect_hold_files([], []))

    decisions: dict[str, Any] = {}
    for cand in candidates:
        decision, receipt = evaluate_unit_legs(cand, gate, probes, now=now, hold_contents=hold_contents)
        decisions[cand.path] = (decision, receipt)
        report["candidates"].append(_receipt_to_dict(receipt))

    if not apply:
        # OI-11: a measure pass NEVER stops on an incomplete census and NEVER
        # emits an event.  Exit 0.
        return (EXIT_OK, report)

    # ── APPLY gates, in order ───────────────────────────────────────────────
    if SCRATCH_PRECEDENT_UNAVAILABLE is not None:
        # DEGRADED pass — the creator-PID vocabulary is unknown, so every unit
        # is unmarked and nothing is reclaimable; refuse, never pretend.
        report["refusal"] = "scratch-precedent-unavailable:apply-refused-nothing-removed"
        return (EXIT_USAGE_REFUSED, report)
    if byte_budget == 0:
        # v1 MEASURE-ONLY interlock — the ruling authority owns the number.
        report["refusal"] = "byte-budget-zero:measure-only-until-the-class-ruling"
        return (EXIT_USAGE_REFUSED, report)
    if not gate.complete:
        report["refusal"] = "census-incomplete:apply-refused-nothing-removed"
        return (EXIT_CENSUS_INCOMPLETE, report)
    if not over_budget:
        report["refusal"] = "class-within-budget:bound-is-the-class-excess-only"
        return (EXIT_OK, report)

    # ── selection: the sibling selects on bytes, bounded by the EXCESS ────
    sized = [
        _elig.CandidateSize(
            path=cand.path,
            bytes=cand.bytes,
            eligible=bool(decisions[cand.path][0].reclaimable),
            note=decisions[cand.path][0].verdict,
        )
        for cand in candidates
    ]
    plan = _elig.select_by_bytes(sized, byte_target_bytes=excess)
    # ORDER: oldest-first by unit age over the set the sibling selected
    # (the sibling's own order is largest-first for the budget; the janitor's
    # removal ORDER is the tap-compatible oldest-first).  A unit whose age is
    # unknown sorts LAST — it never outranks a measured age.
    age_by_path = {
        cand.path: (cand.age_s if cand.age_s is not None else float("inf"))
        for cand in candidates
    }

    def _age_key(c: Any) -> tuple:
        age = age_by_path.get(c.path, float("inf"))
        if age == float("inf"):
            return (1, 0.0, c.path)
        return (0, -age, c.path)

    ordered = sorted(plan.selected, key=_age_key)
    report["selected"] = [c.path for c in ordered]
    report["selected_bytes"] = plan.selected_bytes

    # ── removal with a RECHECK before each removal (rc=4, continue) ────────
    became_unsafe = False
    removal_failed = False
    for cand_size in ordered:
        cand = next(c for c in candidates if c.path == cand_size.path)
        decision, _receipt = evaluate_unit_legs(cand, gate, probes, now=now)
        if not decision.reclaimable:
            became_unsafe = True
            report["became_unsafe"].append(
                {"path": cand.path, "verdict": decision.verdict,
                 "blockers": list(decision.blockers), "unknowns": list(decision.unknowns)}
            )
            continue
        try:
            remover(cand.path)
            report["removed"].append(cand.path)
            report["bytes_reclaimed"] += cand_size.bytes
        except OSError as exc:
            removal_failed = True
            report["removal_failed"].append({"path": cand.path, "error": type(exc).__name__})

    delta = int(report["bytes_reclaimed"])
    if delta > 0 and events_path:
        record = build_reclaim_event(delta, f"ephemeral-dir janitor pass over {root}", now=datetime.now(timezone.utc))
        append_event_record(events_path, record)
        report["events_emitted"] = 1

    if became_unsafe:
        return (EXIT_BECAME_UNSAFE, report)
    if removal_failed:
        return (EXIT_REMOVAL_FAILED, report)
    return (EXIT_OK, report)


def _receipt_to_dict(receipt: UnitReceipt) -> dict:
    cand = receipt.candidate
    return {
        "path": cand.path,
        "subtree": cand.subtree,
        "bytes": cand.bytes,
        "age_s": cand.age_s,
        "age_basis": cand.age_basis,
        "ownership": receipt.ownership_verdict,
        "ownership_reason": receipt.ownership_reason,
        "liveness": receipt.liveness_verdict,
        "liveness_legs": receipt.liveness_legs,
        "unpushed": receipt.unpushed_verdict,
        "tracked": receipt.tracked,
        "ignored": receipt.ignored,
        "registration_raw": receipt.registration_raw_verdict,
        "registration": receipt.registration_verdict,
        "override_applied": receipt.override_applied,
        "override_reason": receipt.override_reason,
        "override_clause": receipt.override_clause,
        "decision": receipt.decision_verdict,
        "blockers": list(receipt.blockers),
        "unknowns": list(receipt.unknowns),
        "notes": list(receipt.notes),
    }


# ---------------------------------------------------------------------------
# CLI — invocation-agnostic, like the sibling envelopes
# ---------------------------------------------------------------------------
def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="disk_class_ephemeral",
        description="The .ephemeral/ janitor class — MEASURE-ONLY v1 (--apply refuses while byte_budget == 0).",
    )
    parser.add_argument("root", help="the .ephemeral/ tree to measure")
    parser.add_argument("--census", default=None,
                        help="census file (JSON object of wt.active.*/wt.claim.* rows); "
                             "default $ENSEMBLE_WT_CENSUS (the sibling convention)")
    parser.add_argument("--events", default=None,
                        help="the sibling event-input file (run-residue is appended there on a reclaiming apply)")
    parser.add_argument("--repo-root", default=None,
                        help="the containing checkout (default: the root's parent)")
    parser.add_argument("--apply", action="store_true",
                        help="attempt reclamation (refuses rc=2 while byte_budget == 0)")
    parser.add_argument("--json", action="store_true", dest="json_out", help="JSON report")
    args = parser.parse_args(argv)

    census_path = args.census or os.environ.get("ENSEMBLE_WT_CENSUS")
    probes = Probes(repo_root=os.path.abspath(args.repo_root or os.path.dirname(os.path.abspath(args.root))))
    rc, report = run_pass(
        args.root,
        census_path=census_path,
        events_path=args.events,
        apply=args.apply,
        probes=probes,
    )
    if args.json_out:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        alloc = report.get("allocation", {})
        print(
            f"[{report.get('mode')}] class={report.get('class_key')} "
            f"budget={report.get('byte_budget')} measured={alloc.get('measured_total')} "
            f"over_budget={alloc.get('over_budget')} excess={alloc.get('excess_bytes')} "
            f"census_complete={report.get('census_complete')} "
            f"candidates={len(report.get('candidates', []))} "
            f"removed={len(report.get('removed', []))}"
        )
        if report.get("refusal"):
            print(f"refusal: {report['refusal']}")
    return rc


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
