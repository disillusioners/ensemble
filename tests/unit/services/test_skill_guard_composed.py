"""Composed (end-to-end) test for the explicit-load head guard (SEAM 2).

This file composes the TWO halves that were previously tested in
isolation:

* the S1 head-preferred resolver (in ``SkillCloneService``), which may
  UPGRADE a stale ``generation=0`` clone to the real head;
* the seam guard (``check_explicit_load_head``), which observes the
  served body against its scope-local servable head.

The arc's whole point is the BACKWARD case: a stale clone gets upgraded
to the real head, and the stale body must be DETECTED (not silently
served).  The guard's ``refusal`` stays about the *served* body only,
so an upgraded (fresh) body is never refused for a stale pre-selection.

Tests here go through ``inject_explicit_skill`` with the CLONE SERVICE
WIRED (``make_service`` alone does not put S1 in the chain).
"""

from __future__ import annotations

import importlib.util
import logging
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

# Reuse the helpers from the guard's own test file (read-only; we do
# NOT edit that file).  Loading it as a module only defines helpers;
# it does not run its tests.
_GUARD_TEST_PATH = (
    Path(__file__).resolve().parents[2]
    / "unit"
    / "services"
    / "test_skill_load_head_guard.py"
)
_spec = importlib.util.spec_from_file_location(
    "_skill_load_head_guard_helpers", _GUARD_TEST_PATH
)
_guard_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_guard_mod)

make_skill = _guard_mod.make_skill
FakeSkillRepo = _guard_mod.FakeSkillRepo
make_service = _guard_mod.make_service
PROJECT = _guard_mod.PROJECT
OUTCOME_MATCH = _guard_mod.OUTCOME_MATCH
SKILL_STALE_DESTRUCTIVE_HEAD = _guard_mod.SKILL_STALE_DESTRUCTIVE_HEAD
get_head_mismatch_total = _guard_mod.get_head_mismatch_total
reset_head_mismatch_total = _guard_mod.reset_head_mismatch_total
HeadGuardReport = _guard_mod.HeadGuardReport

from daemon.services.skill_clone_service import SkillCloneService
from daemon.services import skill_injection_service as injection_module
from daemon.services.skill_injection_service import SkillInjectionService
from daemon.services.skill_load_head_guard import (
    check_explicit_load_head,
    system_default_project_id,
)

SYSTEM_DEFAULT = system_default_project_id()


class _Bank:
    """Duck-typed SkillBankRepository double (no template)."""

    def get_by_name_and_agent(self, name, agent_id):
        return None

    def get_by_name_any_agent(self, name):
        return None

    def get_auto_load_by_agent(self, agent_id):
        return []


@pytest.fixture(autouse=True)
def _reset_counters():
    reset_head_mismatch_total()
    _guard_mod.reset_stale_destructive_refusal_total()
    yield
    reset_head_mismatch_total()
    _guard_mod.reset_stale_destructive_refusal_total()


def _make_clone_service(repo):
    return SkillCloneService(
        skill_repo=repo, skill_bank_repo=_Bank(), embedding_service=None
    )


# ============================================================
# Seam wiring (self-testable in this tree)
# ============================================================


@pytest.mark.asyncio
async def test_seam_captures_pre_selection_body_and_hands_it_to_guard(monkeypatch):
    """SEAM WIRING — the pre-selection body (the stale clone) is
    CAPTURED before the servable gate / S1 resolution substitutes it
    and HANDED TO THE GUARD via ``pre_selection_body``.

    Self-testable in this tree: a spy around the guard call records
    the kwargs, so the wiring is verified regardless of whether the
    guard itself accepts the new kwarg yet.
    """
    stale = make_skill(
        skill_id="gen0", name="lane-disk-sweep", generation=0,
        content="# stale body\n", project_id=PROJECT,
    )
    head = make_skill(
        skill_id="gen3", name="lane-disk-sweep", generation=3,
        content="# fresh body\n", project_id=PROJECT,
    )
    repo = FakeSkillRepo({"lane-disk-sweep": [stale, head]})
    clone = _make_clone_service(repo)
    service = make_service(skill_repo=repo)
    service.set_clone_service(clone)

    captured: dict[str, Any] = {}

    async def spy(**kwargs):
        captured.update(kwargs)
        return HeadGuardReport(
            outcome=OUTCOME_MATCH,
            skill_name=kwargs.get("skill_name", ""),
            load_class=kwargs.get("load_class", ""),
        )

    monkeypatch.setattr(injection_module, "check_explicit_load_head", spy)

    text, ids = await service.inject_explicit_skill(
        skill_name="lane-disk-sweep",
        project_id=PROJECT,
        instance_id="i",
        message_id="m",
        agent_id="worker",
    )

    # The wiring: pre_selection_body was captured and handed over.
    assert "pre_selection_body" in captured, (
        "the seam did not pass pre_selection_body to the guard"
    )
    assert captured["pre_selection_body"] is not None
    assert getattr(captured["pre_selection_body"], "id", None) == "gen0", (
        "pre_selection_body is not the stale clone captured before "
        "resolution"
    )
    # served handed to the guard is the (upgraded) fresh body.
    assert getattr(captured["served"], "id", None) == "gen3", (
        "the guard was not observed on the upgraded (fresh) body"
    )
    # Fresh body delivered.
    assert text is not None and "# fresh body" in text
    assert ids == ["gen3"]


# ============================================================
# End-to-end (pending the sibling's merge)
# ============================================================


@pytest.mark.asyncio
async def test_composed_stale_clone_upgraded_fresh_delivered_detection_recorded():
    """END-TO-END — a stale ``generation=0`` clone that S1 upgrades to
    the real head: the fresh body is delivered, and the stale-body
    detection is recorded.

    This test goes END-TO-END through ``inject_explicit_skill`` with
    the CLONE SERVICE WIRED.  That is the point of the file: the
    guard's own end-to-end tests build the service with
    ``make_service(skill_repo=repo)``, which never puts S1 in the
    chain, and the S1 tests call the resolver directly — so NEITHER
    half alone can observe the case the arc was written for.

    THE SCENARIO: a stale ``generation=0`` clone that the S1
    head-preferred resolver upgrades to the real head.  The FRESH body
    is what gets delivered (``ids == ["gen3"]``), and the stale-body
    detection is recorded (``get_head_mismatch_total() >= 1``).

    WHAT MAKES THE DETECTION POSSIBLE: ONLY because the seam CAPTURES
    the pre-selection body (the row the name resolution started from,
    before the servable gate / S1 resolution substituted it) and hands
    it to the guard as ``pre_selection_body``.  The guard compares that
    body against the SAME elected head and emits its own DETECTION
    line for it.  Break that capture — or drop the ``pre_selection_body``
    plumbing in ``_observe_explicit_body`` — and this row goes RED:
    the served body IS the head, so nothing else observes the
    staleness.

    THE COUNTER COUNTS LOADS, NOT OBSERVATIONS: one explicit load
    bumps ``get_head_mismatch_total()`` AT MOST ONCE (the served
    verdict and the pre-selection verdict can describe ONE physical
    staleness), so ``>= 1`` — not ``== 1`` — is the correct assertion
    here.  In THIS scenario the pre-selection observation is the ONLY
    evidence: the served body IS the head, so the served verdict is not
    a mismatch and the pre-selection emit is the one that fires.

    Do NOT weaken or delete this test.
    """
    stale = make_skill(
        skill_id="gen0", name="lane-disk-sweep", generation=0,
        content="# stale body\n", project_id=PROJECT,
    )
    head = make_skill(
        skill_id="gen3", name="lane-disk-sweep", generation=3,
        content="# fresh body\n", project_id=PROJECT,
    )
    repo = FakeSkillRepo({"lane-disk-sweep": [stale, head]})
    clone = _make_clone_service(repo)
    service = make_service(skill_repo=repo)
    service.set_clone_service(clone)

    text, ids = await service.inject_explicit_skill(
        skill_name="lane-disk-sweep",
        project_id=PROJECT,
        instance_id="i",
        message_id="m",
        agent_id="worker",
    )

    # Fresh body delivered.
    assert text is not None and "# fresh body" in text
    assert "# stale body" not in (text or "")
    assert ids == ["gen3"]

    # Stale-body detection recorded (pre-selection body mismatch).
    assert get_head_mismatch_total() >= 1, (
        "stale pre-selection body was not detected"
    )
