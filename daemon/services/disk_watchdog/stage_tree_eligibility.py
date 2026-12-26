"""``disk_watchdog.stage_tree_eligibility`` — THE ONE eligibility call.

WHAT THIS MODULE IS
===================
One function answers, per class member, the question the DISK WATCHDOG's
own trigger must ask before it claims that work is due: is this tree
RETIRE-ELIGIBLE (drainable), KEPT, or REFUSED — and WHY.

    eligibility(repo_root, *, install_root=None, now=None, force=False)
        -> EligibilityReport

THE DECISION IS NOT RE-DERIVED HERE. This module runs the decision core
of the DOCUMENTED close-gate command — ``scripts/maintenance/
worktree_retire.py`` (``--dry-run --json --no-fetch``) — IN-PROCESS:
the same functions (``make_context`` + ``evaluate``), the same context
(the release journal, the worktree registry, the occupancy census), the
same ladder, the same verdict vocabulary. The module loads the repo's
OWN tracked script and calls its OWN functions; it never forks the gate,
never re-implements an axis and never weakens a refusal.

THE DIVERGENCE THIS CLOSES (measured 2026-12-26 on the live host)
=================================================================
Two DIFFERENT scripts were answering "is this stage tree retirable?":

* the lane's entry point ran ``scripts/maintenance/retire_stage_trees.sh``'s
  embedded journal-derived ladder — its answer was RETIRE=0 (the
  ``successor-unproven`` / ``staged-release`` keep roles);
* the DOCUMENTED command (``worktree_retire.py``) answered RETIRE=2
  (``.139`` and ``.141`` RETIRE, ``.143``-.147`` REPORT/keep-role).

Two implementations of ONE class WILL drift — the planner says so itself.
This module makes the DOCUMENTED command's answer the ONE answer: the
census AND the lane leg read it (the leg's own wiring is a separate
increment; the call it must use is THIS one).

THE VERDICT VOCABULARY (the gate's own, mapped)
================================================
* ``retire``  — the gate says RETIRE (drainable: the close gate's ladder
  cleared every axis).
* ``keep``    — the gate says REPORT (a keep role: current / rollback /
  staged-unpromoted / in-pipeline — the tree stays).
* ``refuse``  — the gate says BLOCK (a named refusal: dirty, unpushed,
  d4-protect, successor-unproven, occupancy held, ...).

A class member the gate's STAGE ladder does not decide (the documented
command's stage class is the NAME GLOB ``*wt-stage-*``, while the
census' class is the CONTENT predicate — the two diverge BY DESIGN and
the divergence is recorded, never repaired) is reported as ``keep``
with the reason that names the divergence. It is NEVER counted as
drainable: a general-worktree verdict is NOT a stage-tree close-gate
verdict.

THE PERFORMANCE CONSTRAINT (a REQUIREMENT)
==========================================
The gate's classify costs ~220 s on the live host (the documented
command's own dry run measured 313 s) while the census runs on the 60 s
sample tick. So:

* ``eligibility()`` is the ONE call — it classifies when the cache is
  stale (or when ``force=True``) and caches the verdict;
* ``eligibility_cached()`` is the READ-ONLY accessor the per-tick path
  uses: it NEVER classifies, NEVER blocks the tick, and on a stale or
  missing cache it returns the last known value (or an empty report
  with an error) while the refresh runs OUT OF BAND in a daemon thread.

THE CACHE CADENCE — 6 h (``TTL_S``). WHY: the decision's inputs (the
release journal's current/previous release and the worktree registry)
change on the order of RELEASES, not minutes; six hours bounds the
staleness of a "drainable" verdict to a QUARTER of the 24 h retention
floor the tree must clear, and it caps the classify duty at ~4 runs a
day instead of 1440. A tree that turns drainable is picked up within
6 h; the lane's OWN close gate re-decides immediately before any
removal, so the staleness can never authorise a removal — it only
decides whether the lane is worth waking.

FAIL CLOSED: an unavailable eligibility yields an EMPTY verdict set (no
drainable tree) plus an error — never a guess, never a silent zero.
"""

from __future__ import annotations

import fnmatch
import importlib.util
import logging
import os
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

logger = logging.getLogger(__name__)

#: The three verdicts — the house's own vocabulary.
RETIRE = "retire"
KEEP = "keep"
REFUSE = "refuse"

#: The documented close-gate command's decision core (relative to the repo
#: root). This is the repo's OWN tracked script — the very bytes the
#: operator's shell would run.
PLANNER_REL = "scripts/maintenance/worktree_retire.py"

#: The documented command's default install root (the release journal +
#: the release directories live there).
DEFAULT_INSTALL_ROOT = "/home/nea/agents-ensemble"

#: THE CACHE CADENCE (seconds) — six hours. See the module docstring.
TTL_S = 6 * 3600.0

#: The gate's own git timeout (seconds) for the batched commit-age read.
GIT_TIMEOUT = 30


@dataclass(frozen=True)
class EligibilityMember:
    """One class member's eligibility — the GATE's own answer."""

    path: str = ""
    verdict: str = ""  # retire | keep | refuse
    reason: str = ""
    reasons: tuple[str, ...] = field(default_factory=tuple)
    commit_age_h: Optional[float] = None
    head: str = ""
    gate_class: str = ""
    keep_role: str = ""
    held: str = ""

    @property
    def drainable(self) -> bool:
        """RETIRE-eligible — the ONLY verdict the drain-safe count counts."""
        return self.verdict == RETIRE


@dataclass(frozen=True)
class EligibilityReport:
    """The ONE call's answer — the gate's verdicts + their provenance."""

    members: tuple[EligibilityMember, ...] = field(default_factory=tuple)
    #: The registrations the gate's own census saw (so a path the gate
    #: did not decide can be told apart from a path it never knew).
    seen_paths: frozenset[str] = frozenset()
    error: str = ""
    computed_at: float = 0.0
    from_cache: bool = False
    stale: bool = False
    source: str = "worktree_retire.py"

    def by_path(self) -> dict[str, EligibilityMember]:
        """The gate's verdicts, keyed by the NORMALISED path."""
        return {_norm(m.path): m for m in self.members if m.path}

    def verdict_for(self, path: Any) -> EligibilityMember:
        """The gate's answer for ONE path — never a guess.

        * the gate's own verdict when the stage ladder decided it;
        * ``keep`` + the divergence reason when the gate saw the
          registration but its STAGE ladder does not apply to it (the
          documented command's stage class is the NAME GLOB);
        * ``refuse`` + the reason when the gate does not know the path
          at all (fail closed — an unknown tree is never drainable).
        """
        target = _norm(path)
        member = self.by_path().get(target)
        if member is not None:
            return member
        if target in self.seen_paths:
            return EligibilityMember(
                path=str(path),
                verdict=KEEP,
                reason=(
                    "not-a-stage-class-member(the documented close-gate "
                    "command's stage ladder applies to the name glob "
                    "*wt-stage-*; this registration is not in it, so the "
                    "close gate has NO stage verdict for it — a "
                    "general-worktree verdict is never a stage-tree "
                    "close-gate verdict)"
                ),
                gate_class="not-stage",
            )
        return EligibilityMember(
            path=str(path),
            verdict=REFUSE,
            reason=(
                "unknown-to-the-gate(the documented close-gate command "
                "did not register this path — fail closed, never "
                "drainable)"
            ),
            gate_class="unknown",
        )

    def drainable(self) -> tuple[EligibilityMember, ...]:
        """The RETIRE-eligible members — the ONLY drainable set."""
        return tuple(m for m in self.members if m.drainable)

    def held_back(self) -> tuple[EligibilityMember, ...]:
        """The KEEP/REFUSE members — recorded + noticed, never counted."""
        return tuple(m for m in self.members if not m.drainable)


# ── the cache ────────────────────────────────────────────────────────────

_CACHE_LOCK = threading.Lock()
_CACHE: dict[tuple[str, str], tuple[float, EligibilityReport]] = {}
_REFRESHING: set[tuple[str, str]] = set()


def clear_cache() -> None:
    """Drop the cached verdicts (the test seam; never called in prod)."""
    with _CACHE_LOCK:
        _CACHE.clear()
        _REFRESHING.clear()


def _norm(path: Any) -> str:
    """The comparable form of a path (the realpath, like the gate's)."""
    text = str(path or "")
    if not text:
        return ""
    try:
        return os.path.realpath(text)
    except Exception:  # noqa: BLE001 — a path is never worth raising over
        return text


def _now(now: Any = None) -> float:
    if now is None:
        return time.time()
    try:
        return float(now)
    except (TypeError, ValueError):
        pass
    try:
        return float(now.timestamp())
    except Exception:  # noqa: BLE001
        return time.time()


def _resolve_repo(repo_root: Any = None) -> Optional[Path]:
    """The repo root — explicit, then the env, then the cwd walk-up."""
    if repo_root:
        try:
            return Path(str(repo_root)).expanduser()
        except Exception:  # noqa: BLE001
            return None
    env_val = os.environ.get("ENSEMBLE_STAGE_TREE_REPO")
    if env_val:
        try:
            return Path(env_val).expanduser()
        except Exception:  # noqa: BLE001
            return None
    cur = Path.cwd()
    for _ in range(10):
        if (cur / ".git").exists():
            return cur
        if cur.parent == cur:
            break
        cur = cur.parent
    return None


def _flag(
    report: EligibilityReport, *, from_cache: bool, stale: bool
) -> EligibilityReport:
    """The same report with its cache provenance stamped on it."""
    return EligibilityReport(
        members=report.members,
        seen_paths=report.seen_paths,
        error=report.error,
        computed_at=report.computed_at,
        from_cache=from_cache,
        stale=stale,
        source=report.source,
    )


# ── the classify (the gate's own decision core, in-process) ──────────────


def _load_planner(repo: Path) -> Any:
    """Load the documented command's decision core (in-process).

    The module is the repo's OWN tracked script, loaded under a private
    name so its ``__main__`` guard never fires: importing it defines the
    gate's functions and constants and NOTHING else (no fetch, no
    receipt, no removal).
    """
    path = repo / PLANNER_REL
    if not path.is_file():
        raise FileNotFoundError(f"the close-gate command is missing: {path}")
    spec = importlib.util.spec_from_file_location(
        "daemon_disk_watchdog_worktree_retire", str(path)
    )
    if spec is None or spec.loader is None:
        raise ImportError(f"the close-gate command is unloadable: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _commit_ages(planner: Any, repo: Path, heads: list[str]) -> dict[str, float]:
    """The HEAD-commit ages — ONE batched read through the gate's own
    helper (never one call per tree)."""
    uniq = list(dict.fromkeys(h for h in heads if h))
    if not uniq:
        return {}
    try:
        rc, out, _err = planner.run(
            [
                "git",
                "-C",
                str(repo),
                "log",
                "--no-walk",
                "--format=%H %ct",
                *uniq,
            ],
            timeout=GIT_TIMEOUT,
        )
    except Exception:  # noqa: BLE001 — an unreadable age is UNKNOWN
        return {}
    if rc != 0:
        return {}
    now = time.time()
    ages: dict[str, float] = {}
    for line in out.splitlines():
        parts = line.split()
        if len(parts) >= 2:
            try:
                ages[parts[0]] = max(0.0, (now - int(parts[1])) / 3600.0)
            except ValueError:
                continue
    return ages


def _classify(repo: Path, install_root: str) -> EligibilityReport:
    """Run the documented close-gate command's decision, in-process.

    Only the gate's STAGE class is evaluated (the stage ladder is the
    close gate; the general worktree ladder is a DIFFERENT gate and its
    verdict is never a stage-tree verdict). Every registration the
    gate's own census saw is recorded, so an undecided path is told
    apart from an unknown one.
    """
    planner = _load_planner(repo)
    args = planner.build_parser().parse_args(
        ["--repo", str(repo), "--install-root", str(install_root)]
    )
    ctx = planner.make_context(args)
    # The occupancy census — the gate's own common gate. The documented
    # command takes it in its default (auto) mode; so do we.
    ctx["occupancy"] = planner.capture_occupancy(
        args.occupancy_source, args.occupancy_census
    )

    seen: set[str] = set()
    decided: list[dict] = []
    for record in ctx.get("census") or ():
        real = str(record.get("real") or "")
        if not real:
            continue
        seen.add(_norm(real))
        base = os.path.basename(real.rstrip(os.sep)) or real
        # The gate's OWN stage class (the name glob) — the gate decides
        # the stage trees; nothing else.
        if not fnmatch.fnmatch(base, str(planner.STAGE_GLOB)):
            continue
        candidate = planner.evaluate(record, ctx)
        if candidate is None:
            continue
        decided.append(candidate)

    ages = _commit_ages(planner, repo, [str(c.get("head") or "") for c in decided])

    members: list[EligibilityMember] = []
    for candidate in decided:
        raw = str(candidate.get("verdict") or "")
        if raw == str(planner.V_RETIRE):
            verdict = RETIRE
        elif raw == str(planner.V_REPORT):
            verdict = KEEP
        else:
            # BLOCK (and anything unknown) is a REFUSAL — fail closed.
            verdict = REFUSE
        reasons = tuple(str(r) for r in (candidate.get("reasons") or ()))
        held = str((candidate.get("held") or {}).get("verdict") or "")
        path = str(candidate.get("path") or "")
        head = str(candidate.get("head") or "")
        members.append(
            EligibilityMember(
                path=path,
                verdict=verdict,
                reason=",".join(reasons) if reasons else "-",
                reasons=reasons,
                commit_age_h=ages.get(head),
                head=head,
                gate_class=str(candidate.get("class") or ""),
                keep_role=str(candidate.get("keep_role") or ""),
                held=held,
            )
        )

    return EligibilityReport(
        members=tuple(members),
        seen_paths=frozenset(seen),
        error="",
        computed_at=time.time(),
        from_cache=False,
        stale=False,
        source="worktree_retire.py",
    )


# ── the ONE call ─────────────────────────────────────────────────────────


def eligibility(
    repo_root: Any = None,
    *,
    install_root: Any = None,
    now: Any = None,
    force: bool = False,
) -> EligibilityReport:
    """THE ONE eligibility call — the documented close-gate decision.

    Returns the cached verdict when it is younger than ``TTL_S``; else it
    classifies (the gate's own decision core, in-process) and caches the
    answer. ``force=True`` re-classifies regardless of the cache.

    NEVER raises: an unavailable gate yields an empty report + ``error``.
    """
    repo = _resolve_repo(repo_root)
    install = str(install_root or DEFAULT_INSTALL_ROOT)
    if repo is None:
        return EligibilityReport(error="no-repo(the eligibility needs a repo root)")
    key = (str(repo), install)
    now_ts = _now(now)
    with _CACHE_LOCK:
        entry = _CACHE.get(key)
        if entry is not None and not force and (now_ts - entry[0]) < TTL_S:
            return _flag(entry[1], from_cache=True, stale=False)
    try:
        report = _classify(repo, install)
    except Exception as exc:  # noqa: BLE001 — an unavailable gate is UNKNOWN
        logger.warning(
            "[disk-watchdog] the stage-tree eligibility classify FAILED: %s",
            exc,
            exc_info=True,
        )
        report = EligibilityReport(
            members=(),
            seen_paths=frozenset(),
            error=f"eligibility-unavailable({type(exc).__name__}: {exc})",
            computed_at=now_ts,
            from_cache=False,
            stale=False,
            source="worktree_retire.py",
        )
    with _CACHE_LOCK:
        _CACHE[key] = (now_ts, report)
    return report


def eligibility_cached(
    repo_root: Any = None,
    *,
    install_root: Any = None,
    now: Any = None,
) -> EligibilityReport:
    """READ the cached verdict — NEVER classifies, NEVER blocks the tick.

    On a fresh cache the cached report is returned as-is. On a stale or
    missing cache the LAST KNOWN value is returned (or an empty report
    with an error) and the refresh is requested OUT OF BAND (a daemon
    thread) — the per-tick path never waits for the gate.
    """
    repo = _resolve_repo(repo_root)
    install = str(install_root or DEFAULT_INSTALL_ROOT)
    if repo is None:
        return EligibilityReport(error="no-repo(the eligibility needs a repo root)")
    key = (str(repo), install)
    now_ts = _now(now)
    with _CACHE_LOCK:
        entry = _CACHE.get(key)
        report = entry[1] if entry is not None else None
        fresh = entry is not None and (now_ts - entry[0]) < TTL_S
    if fresh and report is not None:
        return _flag(report, from_cache=True, stale=False)
    _request_refresh(key, repo, install)
    if report is not None:
        return _flag(report, from_cache=True, stale=True)
    return EligibilityReport(
        members=(),
        seen_paths=frozenset(),
        error=(
            "eligibility-cache-miss(the verdict is being refreshed out of "
            "band; no tree is drainable until it lands)"
        ),
        computed_at=0.0,
        from_cache=False,
        stale=True,
        source="worktree_retire.py",
    )


def _request_refresh(key: tuple[str, str], repo: Path, install: str) -> None:
    """Ask for an OUT-OF-BAND refresh — one refresh per key at a time."""
    if not (repo / PLANNER_REL).is_file():
        # The gate is not there: there is nothing to refresh (and no
        # thread to start — a missing gate is a permanent error).
        return
    with _CACHE_LOCK:
        if key in _REFRESHING:
            return
        _REFRESHING.add(key)

    def _run() -> None:
        try:
            report = _classify(repo, install)
            with _CACHE_LOCK:
                _CACHE[key] = (time.time(), report)
        except Exception as exc:  # noqa: BLE001 — a failed refresh is UNKNOWN
            logger.warning(
                "[disk-watchdog] the stage-tree eligibility refresh FAILED: %s",
                exc,
                exc_info=True,
            )
            with _CACHE_LOCK:
                _CACHE[key] = (
                    time.time(),
                    EligibilityReport(
                        error=f"eligibility-unavailable({type(exc).__name__}: {exc})"
                    ),
                )
        finally:
            with _CACHE_LOCK:
                _REFRESHING.discard(key)

    thread = threading.Thread(
        target=_run,
        name="disk-watchdog-stage-tree-eligibility",
        daemon=True,
    )
    thread.start()
