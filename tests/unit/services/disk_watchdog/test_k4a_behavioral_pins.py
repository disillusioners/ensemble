"""K4(a) BEHAVIORAL pins: no dispatch without an evaluator-issued verdict.

THE DAEMON EVALUATOR IS THE ONLY AUTHORISER of a reclaim dispatch;
``dispatch_reclaim_lane`` refuses absent / forged / stale / not-sustained
verdicts, and a valid verdict dispatches through the daemon's own
JobQueueService (the JobProcessor's queue) with a rule-6 anchor.
"""

from __future__ import annotations

import importlib
from dataclasses import replace

import pytest

from daemon.services.disk_watchdog.actuation import Actuator
from daemon.services.disk_watchdog.config import WatchdogConfig
from daemon.services.disk_watchdog.evaluator import (
    KIND_DISK_CLEANUP,
    KIND_WORKTREE_RECLAIM,
    Evaluator,
)
from daemon.services.disk_watchdog.fences import (
    Fences,
    extract_kind_token,
)

from .conftest import FakeJobQueueService, make_sample


def _cfg():
    from .conftest import watchdog_config

    return watchdog_config()


def _sustained_verdict(ev: Evaluator):
    return ev.evaluate(
        [
            make_sample(used_ratio=0.99, offset_s=0.0),
            make_sample(used_ratio=0.99, offset_s=300.0),
        ]
    )


def _dispatch(act, verdict, **kwargs):
    """Run the (async) authorised dispatch entry to completion."""
    import asyncio

    return asyncio.run(act.dispatch_reclaim_lane(verdict, **kwargs))


def _actuator(engine, job_service, *, evaluator=None, fences=None):
    ev = evaluator or Evaluator(_cfg())
    return Actuator(
        engine,
        _cfg(),
        evaluator=ev,
        fences=fences or Fences(engine, _cfg()),
        job_queue_service_provider=lambda: job_service,
        agent_exists=lambda _a: True,
        skill_head_guard_required=False,
    )


def test_dispatch_refuses_absent_verdict(engine, synthetic_host_facts):
    # HOST-INDEPENDENT (H1): the host facts are SYNTHETIC - the AMBIENT
    # host never decides whether this dispatch is refused.
    _fences_mod, _protected = synthetic_host_facts

    jobs = FakeJobQueueService()
    act = _actuator(engine, jobs)
    result = _dispatch(act, None)
    assert result.dispatched is False
    assert "ONLY AUTHORISER" in result.refused_reason
    assert jobs.calls == []


def test_dispatch_refuses_forged_verdict(engine, synthetic_host_facts):
    # HOST-INDEPENDENT (H1): the host facts are SYNTHETIC - the AMBIENT
    # host never decides whether this dispatch is refused.
    _fences_mod, _protected = synthetic_host_facts

    jobs = FakeJobQueueService()
    ev = Evaluator(_cfg())
    verdict = _sustained_verdict(ev)
    forged = replace(verdict, token="fabricated-token")
    act = _actuator(engine, jobs, evaluator=ev)
    result = _dispatch(act, forged)
    assert result.dispatched is False
    assert "not a live evaluator mint" in result.refused_reason
    assert jobs.calls == []


def test_dispatch_refuses_not_sustained(engine, synthetic_host_facts):
    # HOST-INDEPENDENT (H1): without the synthetic host facts this pin
    # could pass for the WRONG reason (the host-facts refusal), not
    # because the verdict was not sustained.
    _fences_mod, _protected = synthetic_host_facts
    jobs = FakeJobQueueService()
    ev = Evaluator(_cfg())
    spike = ev.evaluate([make_sample(used_ratio=0.99, offset_s=0.0)])
    act = _actuator(engine, jobs, evaluator=ev)
    result = _dispatch(act, spike)
    assert result.dispatched is False
    assert jobs.calls == []


def test_dispatch_refuses_stale_verdict(engine, synthetic_host_facts):
    # HOST-INDEPENDENT (H1): without the synthetic host facts this pin
    # could pass for the WRONG reason (the host-facts refusal), not
    # because the verdict was stale.
    _fences_mod, _protected = synthetic_host_facts
    jobs = FakeJobQueueService()
    ev = Evaluator(_cfg())
    verdict = _sustained_verdict(ev)
    ev._clock = lambda: verdict.issued_at_epoch + 10_000.0
    act = _actuator(engine, jobs, evaluator=ev)
    result = _dispatch(act, verdict)
    assert result.dispatched is False
    assert jobs.calls == []


def test_dispatch_refuses_when_fences_refuse(engine, synthetic_host_facts):
    # HOST-INDEPENDENT (H1): the host facts are SYNTHETIC - the AMBIENT
    # host never decides whether this dispatch is refused.
    _fences_mod, _protected = synthetic_host_facts

    jobs = FakeJobQueueService()
    ev = Evaluator(_cfg())
    verdict = _sustained_verdict(ev)
    fences = Fences(engine, _cfg())
    fences.record_anchor(KIND_DISK_CLEANUP, "job-existing")  # rule 6 bars it
    act = _actuator(engine, jobs, evaluator=ev, fences=fences)
    result = _dispatch(act, verdict)
    assert result.dispatched is False
    assert "rule 6" in result.refused_reason
    assert jobs.calls == []


def test_valid_verdict_dispatches_and_anchors(engine, synthetic_host_facts):
    # HOST-INDEPENDENT (H1): the host facts are SYNTHETIC - the AMBIENT
    # host never decides whether this dispatch is admitted.
    _fences_mod, _protected = synthetic_host_facts

    jobs = FakeJobQueueService()
    ev = Evaluator(_cfg())
    verdict = _sustained_verdict(ev)
    act = _actuator(engine, jobs, evaluator=ev)
    result = _dispatch(act, verdict)
    assert result.dispatched is True
    assert result.agent_id == "maintenancer"
    assert jobs.calls[0]["source"] == "disk_watchdog"
    assert jobs.calls[0]["job_type"] == "task"
    assert result.anchor_id is not None
    # One-shot: the token is burned — a replay is refused.
    assert _dispatch(act, verdict).dispatched is False


@pytest.fixture()
def synthetic_host_facts(tmp_path, monkeypatch):
    """A SYNTHETIC host-facts record (FIX ROUND 1b - item 15).

    The commission's protected path comes from THIS record - never from a
    Mac literal and never from an ambient ``DISK_SWEEP_FENCE_HOST``. The
    env is monkeypatch-scoped (nothing leaks) and the fences module is
    reloaded on the ambient env in the teardown, so the session's module
    state is unchanged.
    """
    facts = tmp_path / "synthetic.facts"
    protected = tmp_path / "protected-archive"
    protected.mkdir()
    facts.write_text(
        "host testhost\nprotected testhost %s\nroot testhost %s\n"
        % (protected, tmp_path)
    )
    monkeypatch.setenv("DISK_SWEEP_FENCE_HOST", "testhost")
    monkeypatch.setenv("DISK_SWEEP_FENCE_HOST_FACTS", str(facts))
    import daemon.services.disk_watchdog.fences as fences_mod

    importlib.reload(fences_mod)
    try:
        yield fences_mod, protected
    finally:
        monkeypatch.undo()
        importlib.reload(fences_mod)


def test_commission_ends_with_bare_kind_token(engine, synthetic_host_facts):
    fences_mod, protected = synthetic_host_facts

    jobs = FakeJobQueueService()
    ev = Evaluator(_cfg())
    verdict = _sustained_verdict(ev)
    act = _actuator(engine, jobs, evaluator=ev)
    message = act.build_commission(verdict, KIND_DISK_CLEANUP)
    assert fences_mod.FENCE_TEXT in message
    assert "48h" in message
    # HOST-INDEPENDENT (item 15): the SYNTHETIC protected path is the one
    # injected - the pin no longer rides a Mac literal, and it is not
    # vacuous: the path really occurs in the commission.
    assert str(protected) in message
    # Tail invariant holds on EVERY host: FENCE_TEXT ends with a newline,
    # so the bare kind token remains the final non-empty line.
    assert message.rstrip().splitlines()[-1] == "kind=disk-cleanup"
    assert extract_kind_token(message) == KIND_DISK_CLEANUP


def test_worktree_reclaim_targets_giter(engine, synthetic_host_facts):
    """FIX-ROUND 1 (nit 7): the token is BOUND to (kind, population).

    A plain ``replace(verdict, kind=...)`` keeps the disk-cleanup-BOUND
    token and is now REFUSED — a different-kind dispatch needs a token
    the evaluator minted FOR that kind (it is the only authoriser)."""
    # HOST-INDEPENDENT (H1): the host facts are SYNTHETIC - the AMBIENT
    # host never decides whether this dispatch is admitted.
    _fences_mod, _protected = synthetic_host_facts

    jobs = FakeJobQueueService()
    ev = Evaluator(_cfg())
    verdict = _sustained_verdict(ev)
    act = _actuator(engine, jobs, evaluator=ev)

    # 1. Re-targeting the disk-cleanup token at worktree-reclaim ⇒
    #    REFUSED (binding mismatch, before any fence/agent work).
    refused = _dispatch(act, 
        replace(verdict, kind=KIND_WORKTREE_RECLAIM)
    )
    assert refused.dispatched is False
    assert "not a live evaluator mint" in refused.refused_reason
    assert jobs.calls == []

    # 2. A worktree-reclaim lane dispatches only with a token BOUND to
    #    worktree-reclaim (minted by the evaluator for that kind) —
    #    the giter routing is still proven, not silenced.
    bound = ev._mint(
        kind=KIND_WORKTREE_RECLAIM,
        population=verdict.population,
        used_ratio=verdict.used_ratio,
        issued_at=verdict.issued_at_epoch,
    )
    wt_verdict = replace(verdict, kind=KIND_WORKTREE_RECLAIM, token=bound)
    result = _dispatch(act, wt_verdict)
    assert result.dispatched is True
    assert result.agent_id == "giter"
    assert jobs.calls[0]["message"].rstrip().endswith("kind=worktree-reclaim")


def test_dispatch_failure_leaves_no_live_anchor(engine, synthetic_host_facts):
    """A dispatch exception leaves NO live anchor (the void contract)."""
    # HOST-INDEPENDENT (H1): without the synthetic host facts this pin
    # passes for the WRONG reason - the dispatch is refused by the
    # host-facts gate and never reaches the queue, so the void contract
    # is never exercised at all.
    _fences_mod, _protected = synthetic_host_facts
    from daemon.services.disk_watchdog.fences import Fences

    class _BoomQueue:
        async def enqueue(self, **_k):
            raise RuntimeError("queue down")

    ev = Evaluator(_cfg())
    verdict = _sustained_verdict(ev)
    fences = Fences(engine, _cfg())
    act = _actuator(engine, _BoomQueue(), evaluator=ev, fences=fences)
    result = _dispatch(act, verdict)
    assert result.dispatched is False
    # The rule-6 window is still open (no live anchor survived).
    ok, _, _ = fences.check_lane_window(KIND_DISK_CLEANUP)
    assert ok is True
