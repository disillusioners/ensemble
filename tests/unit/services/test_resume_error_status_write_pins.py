"""Manager dead-write pins — resume-error status write (liveness-instrument-truth P3-6b).

Pins (§5.3): PIN-MGR-DEADWRITE-CAS-TRANSITION, PIN-MGR-CAS-ALLOWED-FROM,
PIN-MGR-CAS-TRANSITION-NONE, PIN-MGR-NO-UPDATE-INSTANCE,
PIN-MGR-NO-SILENT-SWALLOW, PIN-MGR-P11-MARKER.

Harness: a fake ``InstanceManager`` built via ``object.__new__`` with the
minimal attributes needed to drive ``_resume_processing_background`` into
its resume-failure ``except`` block (the execution gate raises). The
instance repository is a fake exposing ONLY ``transition_status_if``
(recording the call) and NOT ``update_instance`` / ``update_status`` — so
the base tree's dead ``update_instance`` call raises ``AttributeError`` and
is swallowed silently (base RED), while the head tree's CAS call records
the call and exercises the text-free ERROR / WARNING paths.

Receipts (measured 2026-11-28, base 3b71dd0c3, head = lane working tree):
  * HEAD: all pins green.
  * BASE: CAS-TRANSITION / ALLOWED-FROM / TRANSITION-NONE RED behaviourally
    (0 transition calls, no text-free ERROR log); NO-UPDATE-INSTANCE RED
    (1 hit); NO-SILENT-SWALLOW RED (1 hit in the block); P11-MARKER RED
    (unmarked hunk flagged).
  * MUTATION (throwaway scratch copy at HEAD): CAS-TRANSITION — drop the
    CAS guard (write update_status unconditionally) ⇒ RED; ALLOWED-FROM —
    (i) widen allowed_from to every status ⇒ RED, (ii) add "waiting_children"
    ⇒ RED, (iii) narrow the tuple to () ⇒ RED; TRANSITION-NONE — make the
    transition return truthy ⇒ the WARNING path is skipped ⇒ RED; P11 —
    strip the marker from one hunk ⇒ RED.
"""
from __future__ import annotations

import asyncio
import inspect
import re
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

# ── Collection-time import provenance (GENERIC) ──────────────────────────────
import daemon as _daemon_pkg  # noqa: E402

_REPO_ROOT = Path(__file__).resolve().parents[3]
_DAEMON_FILE = Path(_daemon_pkg.__file__).resolve()
_PROVENANCE_LINE = (
    f"[PIN PROVENANCE] daemon.__file__={_DAEMON_FILE} repo_root={_REPO_ROOT}"
)
print(_PROVENANCE_LINE)
assert _REPO_ROOT in _DAEMON_FILE.parents, _PROVENANCE_LINE

import daemon.manager as manager_mod  # noqa: E402

_MISSING = object()


# ── Fakes ────────────────────────────────────────────────────────────────────

class FakeInstanceRepo:
    """Exposes ONLY transition_status_if (records the call)."""

    def __init__(self, *, result=None, raise_exc=None):
        self.calls = []
        self._result = result
        self._raise = raise_exc

    def transition_status_if(self, instance_id, new_status, *, allowed_from):
        self.calls.append((instance_id, new_status, allowed_from))
        if self._raise is not None:
            raise self._raise
        return self._result


class FakeTaskRepo:
    def get_by_work_id(self, work_id):
        return None

    def fail_task(self, *a, **k):
        return None

    def cancel_task(self, *a, **k):
        return None


def _make_manager(repo):
    m = object.__new__(manager_mod.InstanceManager)
    m._instance_repository = repo
    m._task_repo = FakeTaskRepo()
    gate = MagicMock()
    gate.run = AsyncMock(side_effect=RuntimeError("gate boom"))
    m._execution_gate = gate
    m._mission_record_service = None
    m._graph_tasks = {}
    reg = MagicMock()
    reg.unregister = MagicMock(return_value=None)
    m._request_registry = reg
    m._job_feedback_observer = None
    m._work_resolver = None
    m._watcher_repo = None
    return m


_INSTANCE_ID = "inst-12345678-abcd"
_INSTANCE_SHORT = _INSTANCE_ID[:8]


# ── PIN-MGR-DEADWRITE-CAS-TRANSITION ────────────────────────────────────────

@pytest.mark.asyncio
async def test_pin_mgr_deadwrite_cas_transition():
    """PIN-MGR-DEADWRITE-CAS-TRANSITION — F3-A.

    Base: update_instance raises AttributeError, swallowed silently ⇒ no
    flip, no log. (RED)
    Head: transition_status_if called ONCE with allowed_from IS
    RESUME_FAILURE_ALLOWED_FROM; a text-free ERROR log naming
    instance_id[:8] + the exception class; no raw exception text. (GREEN)
    """
    repo = FakeInstanceRepo(raise_exc=RuntimeError("SECRET_RAW_MSG"))
    mgr = _make_manager(repo)
    logger = MagicMock()
    with patch.object(manager_mod, "logger", logger):
        await mgr._resume_processing_background(
            _INSTANCE_ID, "msg", "mid-1", "oldjob", False, None
        )

    # called ONCE
    assert len(repo.calls) == 1, repo.calls
    iid, new_status, allowed_from = repo.calls[0]
    assert iid == _INSTANCE_ID
    assert new_status == "error"
    const = getattr(manager_mod, "RESUME_FAILURE_ALLOWED_FROM", _MISSING)
    assert allowed_from is const, (allowed_from, const)

    # text-free ERROR log naming instance_id[:8] + exception class
    error_msgs = [str(c) for c in logger.error.call_args_list]
    deadwrite_logs = [m for m in error_msgs if "transition_status_if" in m]
    assert deadwrite_logs, error_msgs
    dw = deadwrite_logs[0]
    assert _INSTANCE_SHORT in dw
    assert "RuntimeError" in dw
    assert "SECRET_RAW_MSG" not in dw


# ── PIN-MGR-CAS-ALLOWED-FROM ────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_pin_mgr_cas_allowed_from():
    """PIN-MGR-CAS-ALLOWED-FROM — D3.12.

    A row not in allowed_from ⇒ transition returns falsy ⇒ no success log,
    WARNING names the instance. Exact set asserted.
    """
    repo = FakeInstanceRepo(result=None)  # falsy ⇒ no transition
    mgr = _make_manager(repo)
    logger = MagicMock()
    with patch.object(manager_mod, "logger", logger):
        await mgr._resume_processing_background(
            _INSTANCE_ID, "msg", "mid-2", "oldjob", False, None
        )

    assert len(repo.calls) == 1
    _, _, allowed_from = repo.calls[0]
    const = getattr(manager_mod, "RESUME_FAILURE_ALLOWED_FROM", _MISSING)
    assert const == ("running",), const
    assert allowed_from is const

    # success log suppressed
    info_msgs = [str(c) for c in logger.info.call_args_list]
    assert not any("status set to ERROR" in m for m in info_msgs), info_msgs

    # WARNING names the instance + no flip
    warning_msgs = [str(c) for c in logger.warning.call_args_list]
    assert any(_INSTANCE_SHORT in m and "no flip" in m for m in warning_msgs), warning_msgs


# ── PIN-MGR-CAS-TRANSITION-NONE ─────────────────────────────────────────────

@pytest.mark.asyncio
async def test_pin_mgr_cas_transition_none():
    """PIN-MGR-CAS-TRANSITION-NONE — D3.12.

    Falsy return ⇒ success log suppressed + WARNING naming instance_id[:8]
    + "row not found / no transition — no flip".
    """
    repo = FakeInstanceRepo(result=None)
    mgr = _make_manager(repo)
    logger = MagicMock()
    with patch.object(manager_mod, "logger", logger):
        await mgr._resume_processing_background(
            _INSTANCE_ID, "msg", "mid-3", "oldjob", False, None
        )

    info_msgs = [str(c) for c in logger.info.call_args_list]
    assert not any("status set to ERROR" in m for m in info_msgs), info_msgs

    warning_msgs = [str(c) for c in logger.warning.call_args_list]
    assert any(
        _INSTANCE_SHORT in m and "no flip" in m for m in warning_msgs
    ), warning_msgs


# ── PIN-MGR-NO-UPDATE-INSTANCE ───────────────────────────────────────────────

def test_pin_mgr_no_update_instance():
    """PIN-MGR-NO-UPDATE-INSTANCE — F3-A'.

    Source grep: daemon/ has 0 hits of _instance_repository.update_instance(.
    """
    count = 0
    for p in (_REPO_ROOT / "daemon").rglob("*.py"):
        count += len(re.findall(r"_instance_repository\.update_instance\(", p.read_text()))
    assert count == 0, f"expected 0 hits, got {count}"


# ── PIN-MGR-NO-SILENT-SWALLOW ───────────────────────────────────────────────

def test_pin_mgr_no_silent_swallow():
    """PIN-MGR-NO-SILENT-SWALLOW — F3-A''.

    Source grep over the resume-failure block: no `except Exception:` +
    `pass` adjacent.
    """
    src = (_REPO_ROOT / "daemon" / "manager.py").read_text().splitlines()
    start = None
    for i, line in enumerate(src):
        if "Update instance status to ERROR" in line:
            start = i
            break
    assert start is not None, "resume-failure block not found"
    block = "\n".join(src[start : start + 25])
    assert not re.search(r"except Exception:\s*\n\s*pass", block), block
    assert "update_instance" not in block


# ── PIN-MGR-P11-MARKER ──────────────────────────────────────────────────────

def test_pin_mgr_p11_marker():
    """PIN-MGR-P11-MARKER — F3-F (hardened: real -U0 shapes, both legs live).

    The P11 drift guard parses ``git diff --unified=0`` text into SUB-hunks
    and flags every hunk carrying NO sanctioned-lane token on ANY content
    line — a deletion-only hunk can never carry an added marker, so the
    lane's resume-block rewrite must form -U0 hunks that each gain a
    marked line. This pin feeds the REAL captured shapes (no synthetic
    2-hunk fixture):

    * GREEN leg: the POST-fix shape (verbatim capture of
      ``git diff --unified=0 3b71dd0c3 -- daemon/manager.py`` at the
      hardened tree) — 3 sub-hunks (constants band / block comment / ONE
      contiguous CAS+logging hunk; the pure-deletion tail was folded into
      the contiguous hunk precisely so it could carry a marker) — helper
      MUST return [].
    * RED leg (PRE-fix shape rejected): the same diff BEFORE marker
      hardening — 5 sub-hunks, 3 of them unmarked (CAS-call swap, logging
      block, pure-deletion tail) — helper MUST flag exactly 3. This is
      the pin's own RED receipt: the synthetic pin could not have caught
      the real drift; this fixture does.
    * Negative control (non-vacuity): strip the token from ONE sub-hunk
      of the POST-fix shape → that exact hunk is flagged (mutant RED).
    * Token hygiene: ``liveness-instrument-truth`` IS in
      SANCTIONED_LANE_MARKERS and disjoint from every other literal.
    """
    from tests.unit.repositories.test_source_gc_repository import TestP11BootNoBehaviorChange

    t = TestP11BootNoBehaviorChange()
    assert "liveness-instrument-truth" in t.SANCTIONED_LANE_MARKERS
    existing = [m for m in t.SANCTIONED_LANE_MARKERS if m != "liveness-instrument-truth"]
    assert "liveness-instrument-truth" not in existing

    pre_fix_diff = (
        "diff --git a/daemon/manager.py b/daemon/manager.py\n"
        "index 9255a9877..45fa98200 100644\n"
        "--- a/daemon/manager.py\n"
        "+++ b/daemon/manager.py\n"
        "@@ -327,0 +328,7 @@ PROJECT_SKILL_GC_INTERVAL_HOURS: float = 24.0\n"
        "+# liveness-instrument-truth: frozen allowed_from tuple for the resume-failure\n"
        "+# CAS write (P3-4 / D3.12). Passed BY NAME to transition_status_if; a row\n"
        "+# that is not still `running` (e.g. already completed by a natural\n"
        "+# completion, or a legitimately-parked waiting_children parent) is NOT\n"
        "+# clobbered and the call reports \"no transition\" (WARNING path).\n"
        "+RESUME_FAILURE_ALLOWED_FROM = (\"running\",)\n"
        "+\n"
        "@@ -17086 +17093,2 @@ class InstanceManager:\n"
        "-                # Update instance status to ERROR\n"
        "+                # Update instance status to ERROR (CAS form — liveness-instrument-truth:\n"
        "+                # never an unconditional terminal write; bound to resume-eligible status).\n"
        "@@ -17088 +17096 @@ class InstanceManager:\n"
        "-                    self._instance_repository.update_instance(\n"
        "+                    transitioned = self._instance_repository.transition_status_if(\n"
        "@@ -17090 +17098,14 @@ class InstanceManager:\n"
        "-                        status=InstanceStatus.ERROR.value,\n"
        "+                        InstanceStatus.ERROR.value,\n"
        "+                        allowed_from=RESUME_FAILURE_ALLOWED_FROM,\n"
        "+                    )\n"
        "+                    if transitioned:\n"
        "+                        logger.info(f\"[RESUME] instance={instance_id[:8]} status set to ERROR\")\n"
        "+                    else:\n"
        "+                        logger.warning(\n"
        "+                            f\"[RESUME] instance={instance_id[:8]} row not found / no \"\n"
        "+                            f\"transition — no flip\"\n"
        "+                        )\n"
        "+                except Exception as exc:\n"
        "+                    logger.error(\n"
        "+                        f\"[RESUME] instance={instance_id[:8]} transition_status_if \"\n"
        "+                        f\"failed: {type(exc).__name__}\"\n"
        "@@ -17092,3 +17112,0 @@ class InstanceManager:\n"
        "-                    logger.info(f\"[RESUME] instance={instance_id[:8]} status set to ERROR\")\n"
        "-                except Exception:\n"
        "-                    pass\n"
    )
    post_fix_diff = (
        "diff --git a/daemon/manager.py b/daemon/manager.py\n"
        "index 9255a9877..f403fc33e 100644\n"
        "--- a/daemon/manager.py\n"
        "+++ b/daemon/manager.py\n"
        "@@ -327,0 +328,7 @@ PROJECT_SKILL_GC_INTERVAL_HOURS: float = 24.0\n"
        "+# liveness-instrument-truth: frozen allowed_from tuple for the resume-failure\n"
        "+# CAS write (P3-4 / D3.12). Passed BY NAME to transition_status_if; a row\n"
        "+# that is not still `running` (e.g. already completed by a natural\n"
        "+# completion, or a legitimately-parked waiting_children parent) is NOT\n"
        "+# clobbered and the call reports \"no transition\" (WARNING path).\n"
        "+RESUME_FAILURE_ALLOWED_FROM = (\"running\",)\n"
        "+\n"
        "@@ -17086 +17093,2 @@ class InstanceManager:\n"
        "-                # Update instance status to ERROR\n"
        "+                # Update instance status to ERROR (CAS form — liveness-instrument-truth:\n"
        "+                # never an unconditional terminal write; bound to resume-eligible status).\n"
        "@@ -17088,7 +17096,18 @@ class InstanceManager:\n"
        "-                    self._instance_repository.update_instance(\n"
        "-                        instance_id,\n"
        "-                        status=InstanceStatus.ERROR.value,\n"
        "-                    )\n"
        "-                    logger.info(f\"[RESUME] instance={instance_id[:8]} status set to ERROR\")\n"
        "-                except Exception:\n"
        "-                    pass\n"
        "+                    # liveness-instrument-truth: CAS terminal write — never an\n"
        "+                    # unconditional ERROR flip (P3-4/D3.12).\n"
        "+                    transitioned = self._instance_repository.transition_status_if(\n"
        "+                        instance_id, InstanceStatus.ERROR.value,\n"
        "+                        allowed_from=RESUME_FAILURE_ALLOWED_FROM)\n"
        "+                    # liveness-instrument-truth: CAS outcome reported, never\n"
        "+                    # assumed — a non-transition HOLDS the prior status.\n"
        "+                    if transitioned:\n"
        "+                        logger.info(f\"[RESUME] instance={instance_id[:8]} status set to ERROR\")\n"
        "+                    else:\n"
        "+                        logger.warning(\n"
        "+                            f\"[RESUME] instance={instance_id[:8]} no transition — no flip \"\n"
        "+                            f\"(row-vanished | status-not-resume-eligible)\"\n"
        "+                        )\n"
        "+                except Exception as exc:\n"
        "+                    logger.error(\n"
        "+                        f\"[RESUME] instance={instance_id[:8]} transition_status_if \"\n"
        "+                        f\"failed: {type(exc).__name__}\")\n"
    )

    # shape pins — the pin judges the REAL sub-hunk topology, not a synthetic one
    pre_hunks = sum(1 for ln in pre_fix_diff.splitlines() if ln.startswith("@@ -"))
    post_hunks = sum(1 for ln in post_fix_diff.splitlines() if ln.startswith("@@ -"))
    assert pre_hunks == 5, pre_hunks  # constants + comment + CAS swap + logging + pure-deletion
    assert post_hunks == 3, post_hunks  # constants + comment + ONE contiguous CAS/logging hunk

    # GREEN leg — every sub-hunk of the POST-fix shape carries the token
    assert t._manager_hunks_missing_sanctioned_marker_from_diff(post_fix_diff) == []

    # RED leg — the PRE-fix shape is rejected: exactly the 3 unmarked hunks flagged
    flagged_pre = t._manager_hunks_missing_sanctioned_marker_from_diff(pre_fix_diff)
    assert len(flagged_pre) == 3, flagged_pre
    for hunk in flagged_pre:
        assert not any(
            "liveness-instrument-truth" in line.lower() for line in hunk
        ), hunk

    # negative control — strip the token from ONE sub-hunk ⇒ that hunk flags
    mutated = post_fix_diff.replace("liveness-instrument-truth", "lane-token-stripped", 1)
    flagged_mutant = t._manager_hunks_missing_sanctioned_marker_from_diff(mutated)
    assert len(flagged_mutant) == 1, flagged_mutant
    assert any("lane-token-stripped" in line for line in flagged_mutant[0]), flagged_mutant
