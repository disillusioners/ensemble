# ENSEMBLE-32: platform-fixture rationale — see docs/runbooks/ram-guard-and-unit-bounds.md "Test-platform census"
"""(C-1/C-6) — the cancel arm's STOP CONFIRMATION comes from the RELEASE ALONE.

**THE DEFECT (C-1).**  ``daemon/tools/bash.py``'s cancel arm read::

    _stopped = bool(_release_armed(_armed)) or _stopped

``_terminate_armed`` → ``kill_unit`` returns True when ``systemctl kill``
returns rc==0 — that is **A SIGNAL SENT**, not a stop-CONFIRMED.  Only
``_release_armed`` → ``cleanup_unit`` → ``systemctl stop`` **CONFIRMS** the
stop (the unit's cgroup is empty ⇒ its payload is dead).  The ``or`` let a
kill-REQUEST stand in for a stop-CONFIRMATION, so the guard's liveness
gates were bypassed and the paper came back while the payload may still
have been draining — the MIRROR IMAGE of the stranding bug this lane
exists to kill.

**WHAT THIS PINS — two DISCRIMINATING legs on the SAME code path.**

* **(i) WITHHOLD ONLY THE STOP CONFIRMATION.**  The unit-stop call still
  happens and reports the kill as DELIVERED, but the RELEASE does not
  confirm.  The paper's DISPOSITION must be **HELD**: the guard refuses
  the record as a live watch and **the refusal is RECORDED** (zero
  releases, one recorded refusal, the confirmation carried into the
  release is ``False``).
* **(ii) THE STOP DOES CONFIRM.**  The paper returns **IN THE SAME CALL**:
  the guard RELEASES the record and there are **ZERO refusals**.

The legs are DISCRIMINATING, not decorative: under the pre-fix ``or``,
leg (i) RELEASES the paper (the kill-request stood in for the
confirmation) and this pin FAILS.  The carrier's own negative control
(withhold BOTH the stop call and the confirmation) does NOT discriminate —
it passes under the buggy code too; hence this file.

**MUTATION PROOF (the house rule).**  The module under test is resolved
with ``importlib.import_module`` — NOT a bare ``import daemon.tools.bash
as b`` (that form has bitten this repo before: a mutation applied to the
wrong object is silently discarded and the suite reports a FALSE GREEN).
Every interception here is **COUNTED** and the count is asserted ``> 0``,
so a stub that was never reached cannot masquerade as a proof.  The
secondary AST pin re-derives the same invariant from the SOURCE (the
release confirmation is never OR-ed with anything) — the behavioural legs
above remain the PRIMARY proof.

**THE AST PIN IS A SECONDARY, NARROWER LAYER (iteration 002, step 3c).**
It re-derives the SHAPE of the invariant, not its behaviour: an
``IfExp`` / ``if`` reintroduction of the OR-ed confirmation **EVADES**
it (no ``BoolOp`` node is created).  It must never be read as a general
guard — the behavioural legs above are the proof, and this layer only
survives a refactor of their assertions.

**THE TREE.**  The module under test is asserted to live in the SAME tree
as ``daemon`` and as ``daemon.services.ram_guard.spawn`` — a wrong-CWD
run resolves ``sys.path[0]`` (the CWD) BEFORE ``PYTHONPATH`` and would
silently import the MAIN tree.
"""

from __future__ import annotations

import ast
import asyncio
import importlib
from pathlib import Path

import pytest

from daemon.services.ram_guard import set_ram_guard
from tests.tools.test_bash_ram_guard import (
    _CgroupUnitEnforcer,
    _FakeBashRegistry,
    _RecordingGuard,
    _make_record,
)

#: The module under test — resolved through ``importlib`` ON PURPOSE.
bash_module = importlib.import_module("daemon.tools.bash")

INSTANCE = "inst-c6-cancel-confirmation"


class _Interception:
    """The interception counters — the proof that the stub was IN FORCE.

    A stub that was never called leaves every counter at 0; the pin
    asserts the counters are ``> 0`` so a silently-discarded mutation can
    never pass as a proof.
    """

    def __init__(self) -> None:
        self.terminate_calls: list[tuple] = []
        self.release_calls: list[tuple] = []

    def terminate(self, handle, *, force: bool = True) -> bool:
        """The kill REQUEST — it returns True (``systemctl kill`` rc 0).

        The return value is a SIGNAL-SENT fact, NEVER a stop-confirmation
        (that is the whole point of C-1).
        """
        self.terminate_calls.append((handle, bool(force)))
        return True

    def release(self, handle) -> bool:
        """The STOP CONFIRMATION — whatever the leg asks for."""
        self.release_calls.append((handle,))
        return bool(self.release_confirms)

    #: The release's answer for this leg.
    release_confirms: bool = False


def _module_tree(module) -> Path:
    """The tree ROOT of an imported module (``<root>/daemon/<...>``).

    The ``daemon`` PACKAGE directory is the anchor — the depth of the
    module below it varies (``daemon/__init__.py`` vs
    ``daemon/tools/bash.py``), so the anchor is found by NAME.
    """
    path = Path(module.__file__).resolve()
    for parent in path.parents:
        if parent.name == "daemon":
            return parent.parent
    raise AssertionError(f"not a daemon-tree module: {path}")


class TestTheModuleUnderTestIsTheRightTree:
    """The CWD trap (house rule (a)) — the wrong tree must be detectable."""

    def test_the_module_under_test_is_the_same_tree_as_the_guard(self):
        daemon_module = importlib.import_module("daemon")
        guard_module = importlib.import_module("daemon.services.ram_guard.spawn")
        assert _module_tree(bash_module) == _module_tree(daemon_module)
        assert _module_tree(guard_module) == _module_tree(daemon_module)
        # The modern tree carries the ram_guard package; the stale tree
        # does not — so its presence is a tree-freshness witness.
        assert (
            _module_tree(bash_module)
            / "daemon"
            / "services"
            / "ram_guard"
            / "spawn.py"
        ).is_file()


def _release_confirmation_boolops() -> list[ast.AST]:
    """Every ``BoolOp`` in ``bash.py`` that involves the release call.

    The C-1 invariant, re-derived from the SOURCE: the stop confirmation
    is the release's answer ALONE — it is never OR-ed (or AND-ed) with the
    kill request's return value.
    """
    source = Path(bash_module.__file__).read_text(encoding="utf-8")
    tree = ast.parse(source)
    found: list[ast.AST] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.BoolOp):
            continue
        for child in ast.walk(node):
            if (
                isinstance(child, ast.Call)
                and isinstance(child.func, ast.Name)
                and child.func.id == "_release_armed"
            ):
                found.append(node)
                break
    return found


class TestTheConfirmationIsDerivedFromTheReleaseAlone:
    """The secondary (source-level) half of the C-1 invariant."""

    def test_the_release_confirmation_is_never_combined_with_another_source(self):
        assert _release_confirmation_boolops() == []


class TestTheCancelArmsPaperDisposition:
    """(C-6) — the two DISCRIMINATING legs of the cancel arm."""

    @pytest.fixture(autouse=True)
    def _ram_fence(self, monkeypatch, tmp_path):
        """The house fence — asserted to HOLD, not merely applied."""
        from tests.helpers.ram_guard_fence import apply_fence, assert_fence_applied

        fake_home, auth_names = apply_fence(monkeypatch, tmp_path)
        yield
        assert_fence_applied(fake_home, auth_names)

    @pytest.fixture(autouse=True)
    def _switches_on(self, monkeypatch):
        """Both master switches default ON (absent ⇒ ON in every lane)."""
        monkeypatch.delenv("ENSEMBLE_RAM_GUARD", raising=False)
        monkeypatch.delenv("ENSEMBLE_BASH_ORPHAN_REAPER", raising=False)

    async def _run_the_cancel_arm(
        self,
        monkeypatch,
        tmp_path,
        *,
        release_confirms: bool,
    ) -> tuple[_RecordingGuard, _Interception]:
        """Cancel a contained exec; return the guard + the interceptors.

        The unit-stop call is REAL (the enforcer's ``terminate`` runs and
        the payload is killed) — only the two CONFIRMATION seams are
        intercepted, and only their RETURN VALUES differ between the legs.
        """
        unit = "ensemble-exec-c6-cancel-confirmation.service"
        cgroup_dir = tmp_path / "cgroup" / "system.slice" / unit
        cgroup_dir.mkdir(parents=True)

        guard = _RecordingGuard()
        guard.enforcer = _CgroupUnitEnforcer(cgroup_dir, unit)
        # The record the lane registers: service-contained, its unit
        # named, its group still holding the payload (samples > 0 ⇒ the
        # never-sampled early return does NOT apply).
        guard.record = _make_record(
            samples=5, unit=unit, containment="service", group_member_count=1
        )
        set_ram_guard(guard)

        intercept = _Interception()
        intercept.release_confirms = release_confirms
        monkeypatch.setattr(bash_module, "_terminate_armed", intercept.terminate)
        monkeypatch.setattr(bash_module, "_release_armed", intercept.release)

        procs_file = cgroup_dir / "cgroup.procs"

        async def _cancel_once_the_payload_runs(awaitable, *_args, **_kwargs):
            close = getattr(awaitable, "close", None)
            if close is not None:
                close()
            for _ in range(100):
                if procs_file.read_text().strip():
                    break
                await asyncio.sleep(0.05)
            assert procs_file.read_text().strip(), "payload never landed in the cgroup"
            raise asyncio.CancelledError

        monkeypatch.setattr(
            bash_module.asyncio, "wait_for", _cancel_once_the_payload_runs
        )
        registry = _FakeBashRegistry(events=guard.events)
        monkeypatch.setattr(
            bash_module, "get_bash_process_registry", lambda: registry
        )

        try:
            with pytest.raises(asyncio.CancelledError):
                await bash_module.bash.coroutine(
                    command=["sleep", "60"], instance_id=INSTANCE
                )
        finally:
            set_ram_guard(None)

        # Reap the (killed) child so liveness is not a zombie artefact.
        armed = guard.enforcer.armed[0]
        await armed.process.wait()
        return guard, intercept

    async def test_leg_1_a_withheld_stop_confirmation_holds_the_paper(
        self, monkeypatch, tmp_path
    ):
        """(i) WITHHOLD ONLY THE CONFIRMATION → the paper is HELD.

        The kill was DELIVERED (the unit-stop call happened and reported
        success) but the RELEASE did not confirm the stop.  The paper's
        DISPOSITION must therefore be HELD: the guard refuses the record
        as a live watch and the refusal is RECORDED.

        Under the pre-fix ``or _stopped`` this leg RELEASED the paper —
        the kill-request stood in for the confirmation — so the pin
        discriminates.
        """
        guard, intercept = await self._run_the_cancel_arm(
            monkeypatch, tmp_path, release_confirms=False
        )

        # ── THE INTERCEPTION WAS IN FORCE (the mutation proof) ──
        assert len(intercept.terminate_calls) > 0, (
            "the unit-stop interception was NEVER reached — the stub cannot "
            "prove anything"
        )
        assert len(intercept.release_calls) > 0, (
            "the release interception was NEVER reached — the stub cannot "
            "prove anything"
        )
        # The unit-stop call itself still happens (the unit must still be
        # stopped) — only its return value stops counting.
        assert intercept.terminate_calls[0][1] is True

        tracking_id = guard.enforcer.armed[0].tracking_id

        # ── THE PAPER'S DISPOSITION: HELD, AND THE HOLD IS RECORDED ──
        assert guard.release_calls == [tracking_id], (
            "the release leg must run exactly ONCE, in the SAME call"
        )
        assert guard.release_confirmations == [False], (
            "a withheld confirmation must reach the guard as False"
        )
        assert guard.released == [], (
            "the paper came back although the stop was NEVER confirmed"
        )
        assert guard.release_refusals == [tracking_id], (
            "the hold must be RECORDED as a refusal, not silently dropped"
        )

    async def test_leg_2_a_confirmed_stop_returns_the_paper_in_the_same_call(
        self, monkeypatch, tmp_path
    ):
        """(ii) THE STOP DOES CONFIRM → the paper returns IN THE SAME CALL."""
        guard, intercept = await self._run_the_cancel_arm(
            monkeypatch, tmp_path, release_confirms=True
        )

        # ── THE INTERCEPTION WAS IN FORCE (the mutation proof) ──
        assert len(intercept.terminate_calls) > 0, (
            "the unit-stop interception was NEVER reached — the stub cannot "
            "prove anything"
        )
        assert len(intercept.release_calls) > 0, (
            "the release interception was NEVER reached — the stub cannot "
            "prove anything"
        )

        tracking_id = guard.enforcer.armed[0].tracking_id

        # ── THE PAPER RETURNS IN THE SAME CALL ──
        assert guard.release_calls == [tracking_id], (
            "the release leg must run exactly ONCE, in the SAME call"
        )
        assert guard.release_confirmations == [True], (
            "a confirmed stop must reach the guard as True"
        )
        assert guard.released == [tracking_id], (
            "the paper did NOT come back although the stop WAS confirmed"
        )
        assert guard.release_refusals == [], (
            "a confirmed stop must produce ZERO refusals"
        )
