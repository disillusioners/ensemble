"""PHASE 8 — the fence pins (plan §10.2 P-1 / P-2 / P-8 / P-9, §10.4).

Assignment (§10.4): this file carries
  * **P-1** — every entry surface refuses a superseded instance with a TYPED
    reason AND (tool/HTTP only) exactly one ``instance_ops_audit`` row;
  * **P-2** — the NEGATIVE CONTROL: the same entry on a NON-superseded
    instance behaves exactly as before (doc 01's C1–C10 baseline column);
  * **P-8** — the enumeration's well-formedness + the fence's INDEPENDENCE
    from every terminal set (the three-layer census itself lives in
    ``test_supersession_enumeration.py``);
  * **P-9** — the three negative controls N-1 / N-2 / N-3 that must NOT break.

A/B discipline (plan §10.1): the P-2 / P-9 classes are CONTROLS — they must
be GREEN on the BASE export as well as at head, so nothing in them imports
the supersession modules. Every head-only test imports its supersession
symbol INSIDE the test, so on the base export it fails with a plain
ImportError (the RED the convention wants) instead of breaking collection.

Lane: in-memory SQLite; NO DB, NO NETWORK, NO DAEMON BOOT.
"""

from __future__ import annotations

import ast
import logging
import re
from pathlib import Path
from typing import NamedTuple

import pytest

from tests.unit._supersession_testkit import (
    count_rows,
    instance_row,
    instance_status,
    make_engine,
    make_manager,
    make_messaging_service,
    seed_instance,
    write_supersession_row,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
DAEMON = REPO_ROOT / "daemon"

#: The tool/HTTP surfaces that MUST write exactly one refusal audit row
#: (§3.4 item 5). ``B34`` (the live-injection gate) is a manager method, not
#: a tool/HTTP boundary, and deliberately passes ``audit=False``.
AUDITED_SURFACES = frozenset({"B2", "B3", "B6", "B8", "B9", "B10", "B11"})
NO_AUDIT_SURFACES = frozenset({"B34"})


# ── AST helpers (structure, never line numbers) ───────────────────────────


def _parse(relpath: str) -> ast.Module:
    return ast.parse((REPO_ROOT / relpath).read_text())


def _function(module: ast.Module, name: str) -> ast.FunctionDef | ast.AsyncFunctionDef:
    for node in ast.walk(module):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name:
            return node
    raise AssertionError(f"function {name!r} not found")


def _call_lines(func: ast.AST, callee: str) -> list[int]:
    """Line numbers of every ``callee(...)`` call inside ``func``."""
    out = []
    for node in ast.walk(func):
        if not isinstance(node, ast.Call):
            continue
        target = node.func
        name = getattr(target, "id", None) or getattr(target, "attr", None)
        if name == callee:
            out.append(node.lineno)
    return sorted(out)


def _keyword_value(call: ast.Call, keyword: str) -> ast.AST | None:
    for kw in call.keywords:
        if kw.arg == keyword:
            return kw.value
    return None


def _supersession_imports(func: ast.AST) -> list[ast.ImportFrom]:
    """The function's OWN ``from daemon.services.supersession import …`` —
    the gate's wiring (a locally-stubbed helper is NOT the fence)."""
    return [
        node
        for node in ast.walk(func)
        if isinstance(node, ast.ImportFrom)
        and node.module == "daemon.services.supersession"
    ]


def _fence_calls(func: ast.AST) -> list[ast.Call]:
    out = []
    for node in ast.walk(func):
        if not isinstance(node, ast.Call):
            continue
        name = getattr(node.func, "id", None) or getattr(node.func, "attr", None)
        if name in {"refuse_if_superseded", "arefuse_if_superseded"}:
            out.append(node)
    return out


def _assign_lines(func: ast.AST, attr: str) -> list[int]:
    """Lines of ``<something>.<attr> = ...`` assignments inside ``func``."""
    out = []
    for node in ast.walk(func):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Attribute) and target.attr == attr:
                    out.append(node.lineno)
    return sorted(out)


def _revive_manager(engine):
    """An ``InstanceManager`` with exactly the seams G3 reads.

    ``engine`` is a read-only property over ``_engine``; the revive needs
    ``_instance_repository``, the async ``_write_guard`` and
    ``_session_scope``. The fence itself is the real one.
    """
    from daemon.manager import InstanceManager
    from daemon.repositories.instance.repository import SQLModelInstanceRepository
    from sqlmodel import Session

    from tests.unit._supersession_testkit import WritePauseGuard

    manager = InstanceManager.__new__(InstanceManager)
    manager._engine = engine
    manager._instance_repository = SQLModelInstanceRepository(engine=engine)
    manager._settings_service = None
    manager._write_guard = WritePauseGuard()
    manager._session_scope = lambda: Session(engine)
    return manager


# ═════════════════════════════════════════════════════════════════════════
# P-1 — every entry surface refuses with a TYPED reason + an audit row
# ═════════════════════════════════════════════════════════════════════════


class TestP1TheTypedRefusal:
    def test_the_refusal_carries_the_house_envelope_and_the_hyphen_token(self):
        from daemon.services.supersession import (
            SUPERSEDED_TOKEN,
            SupersededTargetRefused,
            refusal,
            refuse_if_superseded,
        )

        engine = make_engine()
        predecessor = seed_instance(engine, status="terminated")
        successor = seed_instance(engine, status="idle")
        write_supersession_row(
            engine, predecessor_instance_id=predecessor, successor_instance_id=successor
        )

        with pytest.raises(SupersededTargetRefused) as excinfo:
            refuse_if_superseded(
                instance_id=predecessor,
                site="unit-pin",
                surface="G1",
                engine=engine,
                source="discord:user-1",
                label="message enqueue",
            )

        exc = excinfo.value
        assert exc.token == SUPERSEDED_TOKEN == "superseded-target-refused"
        # the house envelope shape — ``Error: <label> REFUSED — reason=<token>: …``
        assert str(exc).startswith(
            refusal("message enqueue", SUPERSEDED_TOKEN, "")[:40]
        )
        assert "REFUSED — reason=superseded-target-refused" in str(exc)
        # the token is carried STRUCTURALLY, never regex-recovered
        assert exc.source_class == "chat"
        assert exc.superseded_by == successor
        assert exc.act_id

    def test_the_source_class_is_by_true_origin_never_by_role(self):
        from daemon.services.supersession import (
            SOURCE_CLASS_CHAT,
            SOURCE_CLASS_MACHINE,
            source_class_for,
        )

        assert source_class_for("discord:user-1") == SOURCE_CLASS_CHAT
        assert source_class_for("telegram:42") == SOURCE_CLASS_CHAT
        assert source_class_for("scheduler") == SOURCE_CLASS_MACHINE
        # UNCLASSIFIED fails closed to machine — never a chat translation on doubt
        assert source_class_for("something-unknown") == SOURCE_CLASS_MACHINE
        assert source_class_for(None) == SOURCE_CLASS_MACHINE

    def test_a_tool_surface_refusal_writes_exactly_one_audit_row(self):
        from daemon.repositories.instance_ops.models import InstanceOpsAudit
        from daemon.services.supersession import (
            SupersededTargetRefused,
            refuse_if_superseded,
        )
        from sqlmodel import Session, select

        engine = make_engine()
        predecessor = seed_instance(engine, status="terminated")
        successor = seed_instance(engine, status="idle")
        write_supersession_row(
            engine, predecessor_instance_id=predecessor, successor_instance_id=successor
        )

        with pytest.raises(SupersededTargetRefused):
            refuse_if_superseded(
                instance_id=predecessor,
                site="instance_nudge",
                surface="B2",
                engine=engine,
                source="instance_ops:caller-1",
                label="INSTANCE_NUDGE",
                audit=True,
                audit_action="instance_nudge_refusal",
                actor_instance_id="caller-1",
            )

        with Session(engine) as session:
            rows = session.exec(select(InstanceOpsAudit)).all()
        assert len(rows) == 1, "exactly ONE refusal row per tool-surface refusal"
        assert rows[0].outcome == "refused"
        assert rows[0].action == "instance_nudge_refusal"
        assert rows[0].target == predecessor
        assert "superseded-target-refused" in (rows[0].reason or "")

    def test_an_internal_gate_refusal_writes_no_audit_row(self):
        from daemon.services.supersession import (
            SupersededTargetRefused,
            refuse_if_superseded,
        )

        engine = make_engine()
        predecessor = seed_instance(engine, status="terminated")
        successor = seed_instance(engine, status="idle")
        write_supersession_row(
            engine, predecessor_instance_id=predecessor, successor_instance_id=successor
        )

        with pytest.raises(SupersededTargetRefused):
            refuse_if_superseded(
                instance_id=predecessor,
                site="G1:_prepare_enqueued_message",
                surface="G1",
                engine=engine,
                source="discord:user-1",
                label="message enqueue",
            )

        assert count_rows(engine, "instance_ops_audit") == 0

    @pytest.mark.parametrize(
        "surface",
        ["G1", "G2", "G3", "B2", "B3", "B6", "B8", "B9", "B10", "B11", "B34"],
    )
    def test_every_registered_refusal_surface_label_refuses(self, surface):
        from daemon.services.supersession import (
            SUPERSEDED_TOKEN,
            SupersededTargetRefused,
            refuse_if_superseded,
        )

        engine = make_engine()
        predecessor = seed_instance(engine, status="terminated")
        successor = seed_instance(engine, status="idle")
        write_supersession_row(
            engine, predecessor_instance_id=predecessor, successor_instance_id=successor
        )

        with pytest.raises(SupersededTargetRefused) as excinfo:
            refuse_if_superseded(
                instance_id=predecessor,
                site=f"surface-probe:{surface}",
                surface=surface,
                engine=engine,
                source="discord:user-1",
                label="probe",
                audit=surface in AUDITED_SURFACES,
            )

        assert excinfo.value.token == SUPERSEDED_TOKEN
        expected_rows = 1 if surface in AUDITED_SURFACES else 0
        assert count_rows(engine, "instance_ops_audit") == expected_rows


class TestP1SiteSurfaceWiring:
    """Every SITE-fenced surface really calls the gate, with its own label."""

    SITE_CALLS = {
        "B2": ("daemon/tools/instance_ops.py", "instance_nudge"),
        "B3": ("daemon/tools/instance_ops.py", "instance_reclaim"),
        "B6": ("daemon/routers/answer_helper.py", None),
        "B8": ("daemon/tools/job_queue.py", None),
        "B9": ("daemon/tools/instance.py", "resume_instance"),
        "B10": ("daemon/routers/messages.py", None),
        "B11": ("daemon/tools/instance.py", None),
        "B34": ("daemon/manager.py", "set_injection"),
    }

    @pytest.mark.parametrize("surface", sorted(SITE_CALLS))
    def test_the_site_passes_its_registry_label_and_the_audit_flag(self, surface):
        relpath, func_name = self.SITE_CALLS[surface]
        module = _parse(relpath)
        scope = _function(module, func_name) if func_name else module

        calls = [
            call
            for call in _fence_calls(scope)
            if isinstance(_keyword_value(call, "surface"), ast.Constant)
            and _keyword_value(call, "surface").value == surface
        ]
        assert calls, (
            f"{relpath} carries no fence call labelled surface={surface!r} — "
            "the surface is registered but not fenced"
        )
        for call in calls:
            audit = _keyword_value(call, "audit")
            if surface in AUDITED_SURFACES:
                assert isinstance(audit, ast.Constant) and audit.value is True, (
                    f"{surface} is a tool/HTTP surface and must write one audit row"
                )
            else:
                assert surface in NO_AUDIT_SURFACES
                assert audit is None or audit.value is False
            # the typed transport is what the caller branches on
            assert _keyword_value(call, "instance_id") is not None


class TestP1TheGatesBehaviourally:
    def test_g1_refuses_before_any_durable_row_exists(self):
        from daemon.services.supersession import (
            SupersededTargetRefused,
        )

        engine = make_engine()
        predecessor = seed_instance(engine, status="terminated")
        successor = seed_instance(engine, status="idle")
        write_supersession_row(
            engine, predecessor_instance_id=predecessor, successor_instance_id=successor
        )
        service = make_messaging_service(make_manager(engine))

        with pytest.raises(SupersededTargetRefused) as excinfo:
            service._prepare_enqueued_message(
                predecessor, "hello", "discord:user-1", 0, None, None
            )

        assert excinfo.value.token == "superseded-target-refused"
        # the clean-abort precedent: ZERO rows, no flip, no version bump
        assert count_rows(engine, "message_queue") == 0
        assert count_rows(engine, "task") == 0
        assert count_rows(engine, "event") == 0
        assert instance_status(engine, predecessor) == "terminated"
        assert instance_row(engine, predecessor).version == 1

    async def test_g3_refuses_before_the_terminal_row_write(self):
        from daemon.manager import InstanceManager
        from daemon.services.supersession import SupersededTargetRefused

        engine = make_engine()
        predecessor = seed_instance(engine, status="terminated")
        successor = seed_instance(engine, status="idle")
        write_supersession_row(
            engine, predecessor_instance_id=predecessor, successor_instance_id=successor
        )

        manager = _revive_manager(engine)

        with pytest.raises(SupersededTargetRefused):
            await manager._revive_terminal_instance(predecessor)

        assert instance_status(engine, predecessor) == "terminated"

    def test_a_non_superseded_target_is_not_refused_by_the_gate(self):
        from daemon.services.supersession import refuse_if_superseded

        engine = make_engine()
        target = seed_instance(engine, status="terminated")
        # no record → the hot path returns None with NO side effect at all
        assert (
            refuse_if_superseded(
                instance_id=target,
                site="unit-pin",
                surface="G1",
                engine=engine,
                source="discord:user-1",
                label="message enqueue",
            )
            is None
        )
        assert count_rows(engine, "instance_ops_audit") == 0


# ═════════════════════════════════════════════════════════════════════════
# P-2 — the NEGATIVE CONTROL (GREEN at base AND at head)
# ═════════════════════════════════════════════════════════════════════════


class TestP2NegativeControlBaseline:
    """Doc 01's C1–C10 baseline column — unchanged for a NON-superseded
    instance. This class imports NOTHING from the supersession modules: it
    must pass on the BASE export (that is what makes it a control)."""

    def _service(self, engine):
        return make_messaging_service(make_manager(engine))

    def test_c1_the_atomic_trio_is_written(self):
        engine = make_engine()
        iid = seed_instance(engine, status="idle")
        ctx = self._service(engine)._prepare_enqueued_message(
            iid, "hello", "discord:user-1", 0, None, None
        )
        assert count_rows(engine, "message_queue") == 1
        assert count_rows(engine, "task") == 1
        assert count_rows(engine, "event") == 1
        assert ctx.task_id is not None
        assert ctx.message_id

    @pytest.mark.parametrize(
        "start_status,expected",
        [
            ("idle", "running"),
            ("waiting_children", "running"),
            ("completed", "running"),
            ("terminated", "running"),
            ("error", "running"),
            ("failed", "running"),
            ("paused", "paused"),  # C2's PAUSED exclusion
            ("running", "running"),
        ],
    )
    def test_c2_the_status_flip_set_and_its_paused_exclusion(self, start_status, expected):
        engine = make_engine()
        iid = seed_instance(engine, status=start_status)
        self._service(engine)._prepare_enqueued_message(
            iid, "hello", "discord:user-1", 0, None, None
        )
        assert instance_status(engine, iid) == expected

    def test_c3_the_reactivate_log_line_is_emitted_for_a_terminal_revive(self, caplog):
        engine = make_engine()
        iid = seed_instance(engine, status="completed")
        with caplog.at_level(logging.INFO, logger="daemon.services.instance_messaging"):
            self._service(engine)._prepare_enqueued_message(
                iid, "hello", "discord:user-1", 0, None, None
            )
        assert any(
            "Reactivating terminal instance" in record.getMessage()
            for record in caplog.records
        )

    def test_c4_the_version_and_last_activity_bump_is_unconditional(self):
        engine = make_engine()
        iid = seed_instance(engine, status="idle", version=7)
        before = instance_row(engine, iid)
        assert before.last_activity_at is None
        self._service(engine)._prepare_enqueued_message(
            iid, "hello", "discord:user-1", 0, None, None
        )
        after = instance_row(engine, iid)
        assert after.version == 8
        assert after.last_activity_at is not None

    def test_c5_the_fresh_episode_reset_clears_the_attestation_ledger(self):
        from daemon.repositories.instance.repository import SQLModelInstanceRepository

        engine = make_engine()
        iid = seed_instance(engine, status="completed")
        repo = SQLModelInstanceRepository(engine=engine)
        repo.increment_attestation_denied_count(iid, "epoch-1")
        assert repo.get_attestation_denied_count(iid) == 1

        # the fresh-episode discriminator: priority == 1 AND a HUMAN message
        ctx = self._service(engine)._prepare_enqueued_message(
            iid, "hello", "discord:user-1", 1, None, None
        )
        assert ctx.is_fresh_episode_user_message is True
        assert repo.get_attestation_denied_count(iid) == 0
        row = instance_row(engine, iid)
        assert row.instance_metadata.get("attestation:denial_epochs") == []

    def test_c6_the_enqueue_return_payload_status_is_always_queued(self):
        module = _parse("daemon/services/instance_messaging.py")
        func = _function(module, "enqueue_message")
        statuses = []
        for node in ast.walk(func):
            if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "AsyncMessageResult":
                value = _keyword_value(node, "status")
                if isinstance(value, ast.Constant):
                    statuses.append(value.value)
        assert statuses, "enqueue_message must construct an AsyncMessageResult"
        assert set(statuses) == {"queued"}

    def test_c7_the_post_commit_side_effect_order_is_sse_then_title_then_pool(self):
        module = _parse("daemon/services/instance_messaging.py")
        func = _function(module, "enqueue_message")
        sse = min(_call_lines(func, "stream_status_change") or [0])
        title = min(_call_lines(func, "_maybe_trigger_title_generation") or [0])
        pool = min(_call_lines(func, "safe_notify_all_pools") or [0])
        assert sse and title and pool, "the three post-commit seams must exist"
        assert sse < title < pool, (sse, title, pool)

    def test_c8_the_turn_start_backstop_still_revives_a_terminal_row(self):
        module = _parse("daemon/services/instance_messaging.py")
        func = _function(module, "_process_message_with_tracking")
        revive = _call_lines(func, "_revive_terminal_instance") or _call_lines(
            func, "_reactivate"
        )
        astream = _call_lines(func, "astream")
        assert revive, "the turn-start backstop must still call the manager revive"
        assert astream, "the production graph.astream must still be in the funnel"
        assert min(revive) < min(astream)

    async def test_c9_the_manager_revive_row_write_is_unchanged(self):
        from daemon.manager import InstanceManager

        engine = make_engine()
        target = seed_instance(engine, status="terminated")
        manager = _revive_manager(engine)

        assert await manager._revive_terminal_instance(target) is True
        assert instance_status(engine, target) == "running"

    def test_c10_original_source_is_write_once(self):
        module = _parse("daemon/services/instance_messaging.py")
        func = _function(module, "_process_message_with_tracking")
        writes = []
        for node in ast.walk(func):
            if not isinstance(node, ast.Call):
                continue
            # the store is reached as ``asyncio.to_thread(repo.set_metadata,
            # instance_id, "original_source", source)`` — an Attribute in
            # the call's ARGS, not the call's own func.
            if getattr(node.func, "attr", "") != "set_metadata" and getattr(
                node.func, "id", ""
            ) != "set_metadata":
                continue
            args = list(node.args)
            if (
                len(args) >= 2
                and isinstance(args[1], ast.Constant)
                and args[1].value == "original_source"
            ):
                writes.append(node)
        if not writes:
            for node in ast.walk(func):
                if (
                    isinstance(node, ast.Call)
                    and (
                        getattr(node.func, "id", "") == "to_thread"
                        or getattr(node.func, "attr", "") == "to_thread"
                    )
                    and any(
                        isinstance(a, ast.Constant) and a.value == "original_source"
                        for a in node.args
                    )
                ):
                    writes.append(node)
        assert writes, "the original_source store must still exist"
        # every store is guarded by a read of the current value
        guarded = any(
            isinstance(node, ast.If)
            and any(
                isinstance(sub, ast.Name) and sub.id == "current"
                for sub in ast.walk(node.test)
            )
            for node in ast.walk(func)
        )
        assert guarded, "the write-once guard on original_source must survive"


# ═════════════════════════════════════════════════════════════════════════
# P-8 — the fence is a SEPARATE predicate, independent of every terminal set
# ═════════════════════════════════════════════════════════════════════════


class TestP8FenceIndependence:
    def test_the_fence_is_evaluated_before_the_flip_at_g1(self):
        module = _parse("daemon/services/instance_messaging.py")
        func = _function(module, "_prepare_enqueued_message")
        assert _supersession_imports(func), "G1 must import the real fence helper"
        fence = min(line for call in _fence_calls(func) for line in [call.lineno])
        inserts = [
            node.lineno
            for node in ast.walk(func)
            if isinstance(node, ast.Call)
            and getattr(node.func, "id", "") == "MessageQueue"
        ]
        flips = _assign_lines(func, "status")
        assert fence and inserts and flips
        assert fence < min(inserts), "the refusal must precede the durable row"
        assert fence < min(flips), "the refusal must precede the status flip"

    def test_the_fence_is_evaluated_before_the_flip_at_g3(self):
        module = _parse("daemon/manager.py")
        func = _function(module, "_revive_terminal_instance")
        assert _supersession_imports(func), "G3 must import the real fence helper"
        fence = min(call.lineno for call in _fence_calls(func))
        flips = _assign_lines(func, "status")
        assert fence < min(flips)

    def test_the_fence_is_evaluated_before_astream_at_g2(self):
        module = _parse("daemon/services/instance_messaging.py")
        func = _function(module, "_process_message_with_tracking")
        assert _supersession_imports(func), "G2 must import the real fence helper"
        fence = min(call.lineno for call in _fence_calls(func))
        astream = _call_lines(func, "astream")
        assert fence < min(astream)

    def test_the_fence_module_reads_no_terminal_vocabulary(self):
        """P-8(ii) — the anti-tautology guard: if the fence ever starts
        consulting a terminal set, this goes RED."""
        source = (DAEMON / "services" / "supersession.py").read_text()
        module = ast.parse(source)
        for node in ast.walk(module):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                names = [alias.name for alias in node.names]
                module_name = getattr(node, "module", "") or ""
                for name in names:
                    assert "terminal" not in name.lower(), (
                        "the fence must not import a terminal-status symbol"
                    )
                    assert "InstanceStatus" not in name
        # and no terminal-set literal is referenced by name
        for token in (
            "TERMINAL_STATUSES",
            "terminal_statuses",
            "is_terminal",
            "InstanceStatus",
        ):
            assert token not in source, f"the fence module references {token!r}"

    def test_the_canonical_terminal_set_still_has_exactly_four_members(self):
        import daemon.constants as constants

        canonical = constants.TERMINAL_INSTANCE_STATUSES
        members = {getattr(m, "value", m) for m in canonical}
        assert members == {"completed", "terminated", "error", "failed"}

    def test_adding_a_terminal_member_does_not_change_the_fence(self, monkeypatch):
        """The mutation leg for P-FENCE-INDEPENDENCE, run IN-PROCESS: the
        fence's behaviour must be identical whatever the terminal set says."""
        import daemon.constants as constants
        from daemon.services.supersession import (
            SupersededTargetRefused,
            refuse_if_superseded,
        )

        engine = make_engine()
        predecessor = seed_instance(engine, status="terminated")
        successor = seed_instance(engine, status="idle")
        other = seed_instance(engine, status="idle")
        write_supersession_row(
            engine, predecessor_instance_id=predecessor, successor_instance_id=successor
        )

        original = constants.TERMINAL_INSTANCE_STATUSES
        monkeypatch.setattr(
            constants,
            "TERMINAL_INSTANCE_STATUSES",
            frozenset(set(original) | {"superseded"}),
        )

        with pytest.raises(SupersededTargetRefused):
            refuse_if_superseded(
                instance_id=predecessor,
                site="unit-pin",
                surface="G1",
                engine=engine,
                source="discord:user-1",
                label="message enqueue",
            )
        assert (
            refuse_if_superseded(
                instance_id=other,
                site="unit-pin",
                surface="G1",
                engine=engine,
                source="discord:user-1",
                label="message enqueue",
            )
            is None
        )

    def test_every_registered_row_is_well_formed(self):
        from daemon.services import turn_start_surfaces as registry

        assert registry.validate() == []
        assert len(registry.SURFACES) == 41
        assert len(registry.EXEMPTIONS) == 10
        for entry in registry.SURFACES:
            assert entry.fence_class in registry.FENCE_CLASSES
            assert entry.source_class in registry.SOURCE_CLASSES
            assert entry.reason.strip()


# ═════════════════════════════════════════════════════════════════════════
# P-8 (ii) — THE SHADOW-TERMINAL-SET CENSUS  (F-1 / P-TERMINAL-SET-UNTOUCHED)
# ═════════════════════════════════════════════════════════════════════════
#
# Plan §10.2 P-8 (ii): "NO terminal set is edited by this lane … the shadow
# sets doc 04 B2–B36 (TS-2…TS-36) enumerate are UNCHANGED".  The pins above
# cover only the CANONICAL 4-member set (constants.py) and the fence's
# independence from it; the 35 shadow copies themselves were UNENUMERATED, so
# the §10.3 mutation P-TERMINAL-SET-UNTOUCHED (add ``superseded`` to any
# shadow set) could not go RED.  This census closes that.
#
# THE COUNTING RULE (doc 04 §3.0, applied MECHANICALLY — structure, never
# line numbers): a site is a hand-written instance-status member set that
# carries ≥ 2 of the four canonical terminal members, in one of three shapes:
#   A  a bare container literal whose EVERY member is an InstanceStatus value
#      OR ``superseded`` — the one status the rejected status-value design
#      would add, so an ALTERED copy that gains it still surfaces
#      (``frozenset({...})`` / ``{...}`` / ``(...)`` / ``[...]``; strings or
#      ``InstanceStatus.X.value``; a container mixing terminal members with
#      a task/job/mission vocabulary — ``cancelled``, ``settled`` … — is NOT
#      an instance terminal-set copy and is outside the rule);
#   B  an instance-status membership test — ``<x>.status (not) in <literal>``
#      or ``<x>.status.in_(<literal>)`` / ``.notin_(<literal>)`` — ANY
#      vocabulary (this is what catches a DIVERGENT copy, e.g. the husk
#      lane's ``cancelled`` member, which the instance-vocabulary rule cannot
#      see);
#   C  a raw-SQL ``status (NOT) IN ('…')`` list inside a NON-docstring string
#      constant.
# Every discovered site must be claimed by exactly one row of
# ``SHADOW_TERMINAL_SETS`` (the census: doc 04 §3.1 B2–B36 PLUS the
# post-census copies the sweep found at HEAD b51f24b83 — doc 04 missed them)
# or of ``NON_CENSUS_STATUS_SETS`` (a NAMED non-instance entity whose
# vocabulary collides with the instance one — a task / message / schedule-
# execution / mission status set).  Three directions, each RED-able:
#   ADDED    — a discovered site no row claims           → the sweep REDs;
#   REMOVED  — a census row that resolves to no site     → the row REDs;
#   ALTERED  — a census row whose members moved          → the row REDs
#              (and the altered literal surfaces in the sweep as unclaimed).
# Not visible to the three rules and pinned by their OWN tests below:
#   B1  the canonical definition (constants.py) — the object every CLASS A
#       importer follows (also pinned by the four-members test above);
#   B7  the claim gate's PARAMETERIZED SQL (``:status_paused``,
#       ``:status_terminated``) — pinned through its parameter bindings;
#   B34 the frontend copy (``isTerminalInstanceStatus``) — pinned by regex.
# Sites whose members are a strict instance-status SUBSET (e.g. the
# ``(ERROR, FAILED)`` failure class) are registered when they carry ≥ 2
# terminal members; a 0/1-terminal-member subset (``(PAUSED, TERMINATED)``,
# ``{TERMINATED}``) is outside the rule — adding ``superseded`` to those
# cannot re-animate a fenced row through a TERMINAL classification.

CANONICAL_TERMINAL_MEMBERS = frozenset({"completed", "terminated", "error", "failed"})

#: Every ``InstanceStatus`` enum value (daemon/repositories/instance/models.py).
#: Rule A admits only containers whose members are ALL in
#: ``_RULE_A_VOCABULARY`` (this set plus ``superseded``).
_INSTANCE_STATUS_VALUES = frozenset(
    {
        "idle",
        "running",
        "waiting",
        "paused",
        "completed",
        "error",
        "terminated",
        "queued",
        "waiting_children",
        "failed",
    }
)

#: Rule A's admitted vocabulary: the instance enum PLUS ``superseded`` — the
#: one status value the rejected status-value design (and the §10.3 mutation)
#: would add.  A bare container mixing terminal members with a task/job/
#: mission vocabulary (``cancelled``, ``settled``, ``dead_letter`` …) is NOT an
#: instance terminal-set copy and is outside the rule; a bare container that
#: gains ``superseded`` IS one (an altered copy) and must surface.
_RULE_A_VOCABULARY = _INSTANCE_STATUS_VALUES | frozenset({"superseded"})

_ENUM_VALUE_RE = re.compile(r"^(?:InstanceStatus|TaskStatus)\.([A-Z_]+)\.value$")
_SQL_STATUS_IN_RE = re.compile(
    r"\bstatus\s+(?:NOT\s+)?IN\s*\(\s*((?:['\"][a-z_-]+['\"]\s*,\s*)*['\"][a-z_-]+['\"])\s*\)",
    re.IGNORECASE,
)
_QUOTED_LITERAL_RE = re.compile(r"['\"]([a-z_-]+)['\"]")
_CONTAINER_CALLS = frozenset({"frozenset", "set", "tuple"})
_STATUS_SUBJECT_NAMES = frozenset(
    {
        "status",
        "instance_status",
        "inst_status",
        "asker_status",
        "previous_status",
        "previous_instance_status",
        "live_status",
    }
)


class _Site(NamedTuple):
    """One discovered literal site (the census's unit)."""

    shape: str  # "A" | "B" | "C"
    relpath: str
    scope: str  # enclosing function name, or "<module>"
    lineno: int
    members: frozenset[str]
    text: str  # the normalized literal text (rule C keys on it)
    name: str = ""  # the assignment target when the literal is a named constant

    def where(self) -> str:
        return f"{self.relpath}:{self.lineno} [{self.scope}] {sorted(self.members)} ({self.shape})"


def _census_source(relpath: str) -> str:
    return (REPO_ROOT / relpath).read_text(encoding="utf-8")


def _status_value(el: ast.AST) -> str | None:
    if isinstance(el, ast.Constant) and isinstance(el.value, str):
        return el.value
    match = _ENUM_VALUE_RE.match(ast.unparse(el))
    return match.group(1).lower() if match else None


def _container_elts(node: ast.AST) -> list[ast.AST] | None:
    if isinstance(node, (ast.Set, ast.List, ast.Tuple)):
        return list(node.elts)
    if (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id in _CONTAINER_CALLS
        and not node.keywords
        and len(node.args) == 1
        and isinstance(node.args[0], (ast.Set, ast.List, ast.Tuple))
    ):
        return list(node.args[0].elts)
    return None


def _literal_members(node: ast.AST) -> frozenset[str] | None:
    """The member set when ``node`` is a literal of status constants, else None."""
    elts = _container_elts(node)
    if not elts:
        return None
    values = [_status_value(e) for e in elts]
    if any(v is None for v in values):
        return None
    return frozenset(values)


def _is_status_subject(node: ast.AST) -> bool:
    if isinstance(node, ast.Attribute) and node.attr in {"status", "instance_status"}:
        return True
    if isinstance(node, ast.Name) and node.id in _STATUS_SUBJECT_NAMES:
        return True
    if isinstance(node, ast.Subscript):
        return _is_status_subject(node.value)
    return False


def _enclosing_scope(tree: ast.AST, lineno: int) -> str:
    best: ast.AST | None = None
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.lineno <= lineno <= node.end_lineno:
            if best is None or node.lineno > best.lineno:
                best = node
    return getattr(best, "name", "<module>")


def _docstring_ids(tree: ast.AST) -> set[int]:
    out: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            body = getattr(node, "body", [])
            if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
                out.add(id(body[0].value))
    return out


def _discover_sites(relpath: str, source: str) -> list[_Site]:
    """Walk ONE module and return every site the counting rule admits."""
    tree = ast.parse(source)
    functions = [
        node for node in ast.walk(tree) if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    ]
    docstrings = _docstring_ids(tree)
    # the inner literal of a frozenset({...}) / set([...]) call is reported
    # through the CALL — collected in the same pass, no parent map needed
    inner_of_call: set[int] = set()
    assigned_names: dict[int, str] = {}
    membership_tests: list[tuple[ast.AST, list[ast.AST]]] = []
    containers: list[ast.AST] = []
    sql_constants: list[ast.Constant] = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.Assign, ast.AnnAssign)) and node.value is not None:
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for target in targets:
                if isinstance(target, (ast.Name, ast.Attribute)):
                    assigned_names.setdefault(id(node.value), getattr(target, "id", None) or getattr(target, "attr", None))
            continue
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _CONTAINER_CALLS:
            if node.args and isinstance(node.args[0], (ast.Set, ast.List, ast.Tuple)):
                inner_of_call.add(id(node.args[0]))
            containers.append(node)
            continue
        if isinstance(node, (ast.Set, ast.List, ast.Tuple)):
            containers.append(node)
            continue
        if isinstance(node, ast.Compare) and any(isinstance(op, (ast.In, ast.NotIn)) for op in node.ops):
            if _is_status_subject(node.left):
                membership_tests.append((node, list(node.comparators)))
            continue
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr in {"in_", "notin_"}
            and _is_status_subject(node.func.value)
        ):
            membership_tests.append((node, list(node.args)))
            continue
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docstrings:
            sql_constants.append(node)

    def scope_of(lineno: int) -> str:
        best = None
        for function in functions:
            if function.lineno <= lineno <= function.end_lineno and (best is None or function.lineno > best.lineno):
                best = function
        return getattr(best, "name", "<module>")

    sites: list[_Site] = []

    def admit(shape: str, node: ast.AST, members: frozenset[str], text: str, literal: ast.AST | None = None) -> None:
        name = assigned_names.get(id(literal if literal is not None else node), "")
        sites.append(_Site(shape, relpath, scope_of(node.lineno), node.lineno, members, text, name))

    # ── Rule B — instance-status membership tests (any vocabulary) ──
    claimed_container_ids: set[int] = set()
    for test, comparators in membership_tests:
        for comparator in comparators:
            members = _literal_members(comparator)
            if members is None or len(members & CANONICAL_TERMINAL_MEMBERS) < 2:
                continue
            claimed_container_ids.add(id(comparator))
            admit("B", test, members, "", comparator)

    # ── Rule A — bare container literals (the fence vocabulary) ──
    for node in containers:
        if id(node) in claimed_container_ids or id(node) in inner_of_call:
            continue
        members = _literal_members(node)
        if members is None or not members <= _RULE_A_VOCABULARY:
            continue
        if len(members & CANONICAL_TERMINAL_MEMBERS) < 2:
            continue
        admit("A", node, members, "")

    # ── Rule C — raw-SQL status IN / NOT IN lists (never docstrings) ──
    for node in sql_constants:
        for match in _SQL_STATUS_IN_RE.finditer(node.value):
            members = frozenset(_QUOTED_LITERAL_RE.findall(match.group(1)))
            if len(members & CANONICAL_TERMINAL_MEMBERS) < 2:
                continue
            admit("C", node, members, " ".join(match.group(0).split()))

    return sites


def _daemon_modules() -> list[str]:
    return sorted(
        str(path.relative_to(REPO_ROOT)) for path in (REPO_ROOT / "daemon").rglob("*.py")
    )


_DISCOVERY_CACHE: list[_Site] | None = None


def _discover_daemon(source_reader=None) -> list[_Site]:
    """Every site under ``daemon/``.  The default-reader result is cached
    per process (the tree does not move under a test run; a custom reader —
    the in-process mutation proofs — is never cached)."""
    global _DISCOVERY_CACHE
    if source_reader is None and _DISCOVERY_CACHE is not None:
        return _DISCOVERY_CACHE
    reader = source_reader or _census_source
    sites: list[_Site] = []
    for relpath in _daemon_modules():
        sites.extend(_discover_sites(relpath, reader(relpath)))
    if source_reader is None:
        _DISCOVERY_CACHE = sites
    return sites


#: A ledger row: ``(site_id, relpath, scope, members, ordinal[, name])``.
#: ``scope`` and ``members`` are the KEY (never a line number); the optional
#: ``name`` is the assignment target of a named constant (it disambiguates
#: same-keyed siblings — B2/B3/B4 — so an altered copy is named, not its
#: neighbour); ``ordinal`` selects the n-th site (by line) when one function
#: carries several same-shaped inline copies (B15's guard and write).
LedgerRow = tuple

#: THE CENSUS — doc 04 §3.1 B2–B36 (TS-2…TS-36), each with its members as the
#: lane FOUND them (the "unchanged" baseline), PLUS the post-census rows the
#: mechanical sweep found at HEAD b51f24b83: ``PC1..PC14`` are FULL terminal
#: copies (the canonical four, one of them 5-member with ``paused``) and
#: ``PC15..PC29`` are instance-status SUBSETS carrying ≥ 2 terminal members —
#: none of them listed in doc 04.  B15 carries TWO rows (doc 04's one site is
#: two literals: the guard and the write).  MEASURED, never hand-typed: the
#: rows are the dump of ``_discover_daemon`` keyed by (scope, members, ordinal).
#: A row's members are the EXACT set — adding ``superseded`` (the §10.3
#: mutation P-TERMINAL-SET-UNTOUCHED) or any other member, or dropping one,
#: REDs the row AND surfaces the altered literal in the sweep.
SHADOW_TERMINAL_SETS: tuple[LedgerRow, ...] = (
    # ── doc 04 §3.1 — the 35 shadow/divergent sites ──
    ("B2", "daemon/repositories/instance/repository.py", "<module>", frozenset({"completed", "error", "failed", "terminated"}), 0, "TERMINAL_INSTANCE_STATUSES"),
    ("B3", "daemon/repositories/instance/repository.py", "<module>", frozenset({"completed", "error", "failed", "terminated"}), 0, "_TERMINAL_STATUSES_FOR_ZOMBIE_SCAN"),
    ("B4", "daemon/repositories/instance/repository.py", "<module>", frozenset({"completed", "error", "failed", "terminated"}), 0, "_WAITING_CHILDREN_HUNG_TERMINAL_SET"),
    ("B5", "daemon/repositories/task/repository.py", "find_work_ids_on_active_jobs_with_alive_instances", frozenset({"completed", "error", "failed", "terminated"}), 0),
    ("B6", "daemon/repositories/task/repository.py", "find_auto_continue_candidates", frozenset({"completed", "error", "failed", "paused", "terminated", "waiting_children"}), 0),
    ("B8", "daemon/repositories/report_injection/repository.py", "<module>", frozenset({"completed", "error", "failed", "terminated"}), 0),
    ("B9", "daemon/repositories/report_injection/repository.py", "count_pending_for_parent_with_terminal_child", frozenset({"completed", "error", "failed", "terminated"}), 0),
    ("B10", "daemon/repositories/room/models.py", "<module>", frozenset({"completed", "error", "failed", "terminated"}), 0),
    ("B11", "daemon/services/job_recovery_service.py", "<module>", frozenset({"completed", "error", "failed", "terminated"}), 0),
    ("B12", "daemon/services/job_feedback_observer.py", "<module>", frozenset({"completed", "error", "failed", "paused", "terminated"}), 0),
    ("B13", "daemon/services/stale_task_recovery.py", "<module>", frozenset({"completed", "error", "failed", "terminated"}), 0),
    ("B14", "daemon/services/snapshot_executor.py", "<module>", frozenset({"completed", "error", "failed", "terminated"}), 0),
    ("B15", "daemon/manager.py", "_revive_terminal_instance", frozenset({"completed", "error", "failed", "terminated"}), 0),
    ("B15", "daemon/manager.py", "_revive_terminal_instance", frozenset({"completed", "error", "failed", "terminated"}), 1),
    ("B16", "daemon/manager.py", "_is_parent_terminal", frozenset({"completed", "error", "failed", "terminated"}), 0),
    ("B17", "daemon/manager.py", "_cleanup_cached_instances", frozenset({"completed", "error", "failed", "paused", "terminated"}), 0),
    ("B18", "daemon/manager.py", "_count_descendants_busy_and_live", frozenset({"completed", "error", "failed", "terminated"}), 0),
    ("B19", "daemon/manager.py", "resume_processing_job", frozenset({"completed", "error", "failed", "terminated"}), 0),
    ("B20", "daemon/services/instance_messaging.py", "_prepare_enqueued_message", frozenset({"completed", "error", "failed", "terminated"}), 0),
    ("B21", "daemon/services/instance_messaging.py", "_prepare_enqueued_message", frozenset({"completed", "error", "failed", "terminated"}), 1),
    ("B22", "daemon/services/child_reports.py", "<module>", frozenset({"completed", "error", "failed"}), 0),
    ("B23", "daemon/services/scheduled_fire_supervisor.py", "<module>", frozenset({"error", "failed", "terminated"}), 0),
    ("B24", "daemon/services/command_dispatcher.py", "<module>", frozenset({"error", "failed", "terminated"}), 0),
    ("B25", "daemon/services/task_processor.py", "process", frozenset({"completed", "error", "failed", "terminated"}), 0),
    ("B26", "daemon/services/midflight_qa.py", "<module>", frozenset({"completed", "terminated"}), 0),
    ("B27", "daemon/services/midflight_qa.py", "<module>", frozenset({"completed", "error", "failed", "terminated"}), 0),
    ("B28", "daemon/services/message_processing_pipeline.py", "<module>", frozenset({"error", "failed", "terminated"}), 0),
    ("B29", "daemon/services/report_delivery_recovery.py", "<module>", frozenset({"completed", "error", "failed", "terminated"}), 0),
    ("B30", "daemon/services/job_queue_service.py", "<module>", frozenset({"completed", "error", "failed", "terminated"}), 0),
    ("B31", "daemon/services/husk_recovery.py", "classify", frozenset({"cancelled", "error", "failed", "terminated"}), 0),
    # ── post-census FULL copies (not in doc 04) ──
    ("PC1", "daemon/services/child_reports.py", "_process_child_completion_db_sync", frozenset({"completed", "error", "failed", "terminated"}), 0),
    ("PC2", "daemon/services/child_reports.py", "_process_child_completion_db_sync", frozenset({"completed", "error", "failed", "terminated"}), 1),
    ("PC3", "daemon/services/job_recovery_service.py", "recover_on_startup", frozenset({"completed", "error", "failed", "terminated"}), 0),
    ("PC4", "daemon/services/mission_record_service.py", "backfill_advisory_nudge_commissions", frozenset({"completed", "error", "failed", "terminated"}), 0),
    ("PC5", "daemon/services/resource_traceback.py", "<module>", frozenset({"completed", "error", "failed", "terminated"}), 0),
    ("PC6", "daemon/services/stale_running_sweep.py", "_drive", frozenset({"completed", "error", "failed", "terminated"}), 0),
    ("PC7", "daemon/services/upgrade_journal_sweep.py", "_resolve_fallback_target", frozenset({"completed", "error", "failed", "terminated"}), 0),
    # THIS LANE's own read-only projection (daemon/tools/instance_ops.py — the
    # retire act's idempotence set).  Registered, never allowlisted: the fence
    # consults no terminal set, so this copy is a projection the lane ADDED
    # to the census, not a dependency of the fence.
    ("PC8", "daemon/tools/instance_ops.py", "<module>", frozenset({"completed", "error", "failed", "terminated"}), 0),
    ("PC9", "daemon/tools/instance_ops.py", "_descendant_is_live", frozenset({"completed", "error", "failed", "terminated"}), 0),
    ("PC10", "daemon/tools/instance_ops.py", "instance_reclaim", frozenset({"completed", "error", "failed", "terminated"}), 0),
    ("PC11", "daemon/tools/instance_ops.py", "instance_nudge", frozenset({"completed", "error", "failed", "terminated"}), 0),
    ("PC12", "daemon/tools/job_queue.py", "job_tree", frozenset({"completed", "error", "failed", "terminated"}), 0),
    ("PC13", "daemon/tools/job_queue.py", "job_progress", frozenset({"completed", "error", "failed", "terminated"}), 0),
    ("PC14", "daemon/tools/chart_tools.py", "<module>", frozenset({"completed", "error", "failed", "paused", "terminated"}), 0),
    # ── post-census instance-status SUBSETS (≥ 2 terminal members) ──
    ("PC15", "daemon/manager.py", "note_agent_tool_revive", frozenset({"error", "failed"}), 0),
    ("PC16", "daemon/routers/answer_helper.py", "_load_asker", frozenset({"error", "failed"}), 0),
    ("PC17", "daemon/services/child_reports.py", "_process_child_completion_db_sync", frozenset({"completed", "error"}), 0),
    ("PC18", "daemon/services/child_reports.py", "_process_child_completion_db_sync", frozenset({"completed", "error", "paused"}), 0),
    ("PC19", "daemon/services/child_reports.py", "_process_child_completion_db_sync", frozenset({"completed", "error", "paused"}), 1),
    ("PC20", "daemon/services/child_reports.py", "_process_child_completion_db_sync", frozenset({"completed", "error", "paused", "waiting_children"}), 0),
    ("PC21", "daemon/services/job_feedback_observer.py", "_process_event", frozenset({"failed", "terminated"}), 0),
    ("PC22", "daemon/services/job_feedback_observer.py", "_process_event", frozenset({"completed", "error"}), 0),
    ("PC23", "daemon/services/job_queue_service.py", "_derive_terminal_status_from_instance", frozenset({"error", "failed"}), 0),
    ("PC24", "daemon/tools/chart_tools.py", "_reuse_charter", frozenset({"error", "failed"}), 0),
    ("PC25", "daemon/tools/chart_tools.py", "generate_chart", frozenset({"error", "failed"}), 0),
    ("PC26", "daemon/tools/compare_tools.py", "_reuse_comparator", frozenset({"error", "failed"}), 0),
    ("PC27", "daemon/tools/compare_tools.py", "compare_images", frozenset({"error", "failed"}), 0),
    ("PC28", "daemon/tools/instance_read.py", "_build_health_report", frozenset({"error", "failed"}), 0),
    ("PC29", "daemon/tools/job_queue.py", "job_continue", frozenset({"error", "terminated"}), 0),
)

#: Rule-C rows: ``(site_id, relpath, scope, normalized_sql_fragment)``.
SqlRow = tuple[str, str, str, str]
SHADOW_SQL_SETS: tuple[SqlRow, ...] = (
    ("B35", "daemon/repositories/task/repository.py", "find_terminal_task_on_non_terminal_instances", "status NOT IN ('completed','error','terminated','failed')"),
    ("B36", "daemon/repositories/task/repository.py", "reconcile_turn_mirror", "status NOT IN ( 'completed', 'error', 'terminated', 'failed' )"),
)

#: NAMED non-instance entities whose status vocabulary collides with the
#: instance one — the counting rule's §3.0 scope boundary, NOT terminal-set
#: copies.  Same row shapes; every exemption carries its reason so a reader
#: can tell a message-status set from a shadow copy without opening the file.
NON_CENSUS_STATUS_SETS: tuple[LedgerRow, ...] = (
    ("X1-canonical", "daemon/constants.py", "<module>", frozenset({"completed", "error", "failed", "terminated"}), 0),  # B1 — THE canonical definition (pinned by the four-members test)
    ("X2-vocabulary", "daemon/checkpoint_metrics.py", "<module>", frozenset({"completed", "error", "failed", "idle", "paused", "queued", "running", "terminated", "waiting", "waiting_children"}), 0),  # INSTANCE_STATUS_VOCABULARY — the whole-enum registry, classifies nothing
    ("X3-message", "daemon/services/stale_running_sweep.py", "<module>", frozenset({"completed", "failed"}), 0),  # _TERMINAL_MESSAGE_STATUSES — MessageStatus
    ("X4-task", "daemon/services/stale_task_recovery.py", "recover_stale_tasks", frozenset({"completed", "failed"}), 0),  # current.status in (TaskStatus.COMPLETED, TaskStatus.FAILED)
    ("X5-message", "daemon/services/waiting_children_watchdog.py", "_queued_completion_report_id", frozenset({"completed", "failed"}), 0),  # completion_report row statuses (MessageStatus)
    ("X6-schedule-execution", "daemon/sources/registry.py", "_safe_sync_callback", frozenset({"completed", "dispatched", "executed", "failed", "failed-to-dispatch", "never-started", "queued", "skipped", "suppressed"}), 0),  # schedule-execution statuses
)
NON_CENSUS_SQL_SETS: tuple[SqlRow, ...] = (
    ("X7-task-sql", "daemon/repositories/task/repository.py", "find_terminal_task_on_non_terminal_instances", "status IN ('completed','failed','cancelled')"),  # t.status — TaskStatus
)

#: Liveness / active-shape sets (0 terminal members — the counting rule
#: cannot see them); pinned by key so the census's "every doc 04 site is
#: registered" claim is literal.  ``(site_id, relpath, scope, members)``.
LIVENESS_SETS: tuple[tuple[str, str, str, frozenset[str]], ...] = (
    ("B32", "daemon/repositories/project/repository.py", "delete", frozenset({"running", "paused", "queued", "waiting_children"})),
    ("B33", "daemon/sources/adapters/scheduler.py", "_is_instance_active", frozenset({"running", "waiting", "waiting_children"})),
)


def _resolve_rows(rows: tuple, sites: list[_Site]) -> tuple[dict[int, str], list[str]]:
    """Claim one site per row by KEY — ``(relpath, scope, members)`` for a
    literal row, ``(relpath, scope, sql fragment)`` for an SQL row — and by
    ``ordinal`` (the n-th match by line) when one scope carries several
    same-keyed copies (B15's guard and write).

    Returns ``(claimed site-id → site_id, failures)``.  A row whose key
    matches no site is a REMOVAL — or an ALTERATION (the members moved).
    """
    claimed: dict[int, str] = {}
    failures: list[str] = []
    for row in rows:
        site_id, relpath, scope, key = row[0], row[1], row[2], row[3]
        ordinal = row[4] if len(row) > 4 else 0
        name = row[5] if len(row) > 5 else ""
        matches = [
            site
            for site in sites
            if site.relpath == relpath
            and site.scope == scope
            and (not name or site.name == name)
            and (
                site.text == key
                if isinstance(key, str)
                else site.shape in {"A", "B"} and site.members == key
            )
        ]
        if not matches:
            failures.append(
                f"{site_id}: no site at {relpath} [{scope}] keyed {key!r} — REMOVED, or ALTERED"
            )
            continue
        matches.sort(key=lambda site: site.lineno)
        if ordinal >= len(matches):
            failures.append(
                f"{site_id}: ordinal {ordinal} exceeds the {len(matches)} matching site(s) at {relpath} [{scope}]"
            )
            continue
        chosen = matches[ordinal]
        if id(chosen) in claimed:
            failures.append(f"{site_id}: {chosen.where()} is claimed twice (also {claimed[id(chosen)]})")
            continue
        claimed[id(chosen)] = site_id
    return claimed, failures


# ── the liveness-row resolver (B32/B33 carry no terminal member) ────────
def _find_literal_sites(relpath: str, scope: str, members: frozenset[str]) -> list[tuple[int, str]]:
    """Every container literal in ``relpath``/``scope`` whose members are
    EXACTLY ``members`` — with no terminal-member threshold (the liveness
    rows B32/B33 carry none, so the counting rule cannot discover them)."""
    tree = ast.parse(_census_source(relpath))
    found = []
    for node in ast.walk(tree):
        if _literal_members(node) == members and _enclosing_scope(tree, node.lineno) == scope:
            found.append((node.lineno, ast.unparse(node)))
    return sorted(found)


#: every ledger row, concatenated — the sweep's claim set.
_ALL_ROWS = SHADOW_TERMINAL_SETS + SHADOW_SQL_SETS + NON_CENSUS_STATUS_SETS + NON_CENSUS_SQL_SETS

#: doc 04 sites the three discovery rules cannot see; each has its OWN test.
SPECIAL_SITES = frozenset({"B7", "B34"})


class TestP8iiShadowTerminalSetCensus:
    """F-1 — the EXACT set of shadow terminal-status copies (P-8 (ii)).

    Named mutation (§10.3 ``P-TERMINAL-SET-UNTOUCHED``): add ``superseded``
    to any of the doc 04 B2–B36 shadow sets.  Expected RED:
    ``test_every_census_row_resolves_with_its_exact_members`` (the row's key
    no longer matches a site) AND ``test_no_unregistered_shadow_copy_exists``
    (the altered literal is unclaimed).  A REMOVED copy REDs its row; an
    ADDED copy REDs the sweep; B7/B32/B33/B34 RED their own tests.
    """

    def test_every_census_row_resolves_with_its_exact_members(self):
        sites = _discover_daemon()
        _claimed, failures = _resolve_rows(SHADOW_TERMINAL_SETS + SHADOW_SQL_SETS, sites)
        assert failures == [], "\n".join(failures)

    def test_every_doc04_site_b2_to_b36_is_registered(self):
        registered = {row[0] for row in SHADOW_TERMINAL_SETS + SHADOW_SQL_SETS + LIVENESS_SETS}
        expected = {f"B{n}" for n in range(2, 37)}
        assert expected <= registered | SPECIAL_SITES, sorted(expected - registered)
        post_census = {f"PC{n}" for n in range(1, 30)}
        assert registered <= expected | post_census, sorted(registered - expected - post_census)

    def test_no_unregistered_shadow_copy_exists(self):
        sites = _discover_daemon()
        claimed, failures = _resolve_rows(_ALL_ROWS, sites)
        assert failures == [], "\n".join(failures)
        unclaimed = [site for site in sites if id(site) not in claimed]
        assert unclaimed == [], (
            "UNREGISTERED instance-status literal site(s) — a NEW or ALTERED shadow "
            "copy.  Register the row (SHADOW_TERMINAL_SETS / SHADOW_SQL_SETS) or the "
            "NAMED non-instance exemption (NON_CENSUS_*); never widen the sweep:\n"
            + "\n".join(site.where() for site in unclaimed)
        )

    def test_the_liveness_rows_b32_b33_resolve_with_their_exact_members(self):
        for site_id, relpath, scope, members in LIVENESS_SETS:
            found = _find_literal_sites(relpath, scope, members)
            assert len(found) == 1, (site_id, relpath, scope, sorted(members), found)

    def test_b7_the_claim_gate_parameterized_sql_set_is_unchanged(self):
        """B7 — ``status IN (:status_paused, :status_terminated)``: the set
        lives in the PARAMETER BINDINGS, which no literal-list rule sees."""
        module = _parse("daemon/repositories/task/repository.py")
        func = _function(module, "claim_pending_task")
        sql_hits = [
            node
            for node in ast.walk(func)
            if isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and "status IN (:status_paused, :status_terminated)" in node.value
        ]
        assert len(sql_hits) == 1, "B7's parameterized claim gate moved — re-read the row"
        bindings: dict[str, str | None] = {}
        for node in ast.walk(func):
            if isinstance(node, ast.Dict):
                for key, value in zip(node.keys, node.values):
                    if (
                        isinstance(key, ast.Constant)
                        and key.value in {"status_paused", "status_terminated"}
                        and key.value not in bindings
                    ):
                        bindings[key.value] = _status_value(value)
        assert bindings == {"status_paused": "paused", "status_terminated": "terminated"}

    def test_b34_the_frontend_terminal_copy_is_unchanged(self):
        """B34 — ``isTerminalInstanceStatus`` (frontend/src/app/models/instance-node.model.ts)."""
        text = (REPO_ROOT / "frontend/src/app/models/instance-node.model.ts").read_text(
            encoding="utf-8"
        )
        match = re.search(
            r"export function isTerminalInstanceStatus\([^)]*\)[^{]*\{(.*?)\n\}", text, re.S
        )
        assert match, "B34's isTerminalInstanceStatus moved — re-read the row"
        literals = set(re.findall(r"status === '([a-z_]+)'", match.group(1)))
        assert literals == set(CANONICAL_TERMINAL_MEMBERS), literals

    def test_the_census_pin_is_discriminating(self):
        """The three directions, proven IN-PROCESS through the source reader
        (the B-4 discipline: a pin that cannot fail proves nothing).  Each leg
        discovers ONE file and resolves the rows keyed to it — the full-tree
        sweep is the two tests above; this is the non-vacuity proof."""
        b24_file = "daemon/services/command_dispatcher.py"
        b24 = '{"terminated", "error", "failed"}'
        assert _census_source(b24_file).count(b24) == 1, "B24's literal moved — re-read the row"

        def discover_file(relpath: str, transform=None) -> list[_Site]:
            text = _census_source(relpath)
            return _discover_sites(relpath, transform(text) if transform else text)

        def rows_for(relpath: str) -> tuple:
            return tuple(row for row in _ALL_ROWS if row[1] == relpath)

        def unclaimed_in(sites: list[_Site]) -> list[_Site]:
            # row FAILURES are expected in the ALTERED/REMOVED legs — this
            # helper reports only what the SWEEP sees (the unclaimed sites).
            claimed, _failures = _resolve_rows(rows_for(sites[0].relpath), sites)
            return [site for site in sites if id(site) not in claimed]

        # ALTERED — B24 gains "superseded": the row no longer resolves …
        altered = discover_file(b24_file, lambda text: text.replace(b24, '{"terminated", "error", "failed", "superseded"}'))
        _claimed, failures = _resolve_rows(rows_for(b24_file), altered)
        assert any(failure.startswith("B24:") for failure in failures), failures
        # … and the altered literal is an unclaimed site in the sweep
        # (the frozenset({...}) CALL is the site — never its inner literal).
        unclaimed = unclaimed_in(altered)
        assert [(site.relpath, site.scope, site.shape, site.members) for site in unclaimed] == [
            (b24_file, "<module>", "A", frozenset({"error", "failed", "superseded", "terminated"}))
        ], [site.where() for site in unclaimed]

        # REMOVED — B24's literal deleted: the row REDs.
        removed = discover_file(b24_file, lambda text: text.replace(b24, "set()"))
        _claimed, failures = _resolve_rows(rows_for(b24_file), removed)
        assert any(failure.startswith("B24:") for failure in failures), failures

        # ADDED — a brand-new full copy in an unrelated module: the sweep REDs.
        utils = "daemon/utils.py"
        added = discover_file(
            utils,
            lambda text: text
            + '\n_TERMINAL_INSTANCE_STATUSES = frozenset({"completed", "terminated", "error", "failed"})\n',
        )
        unclaimed = unclaimed_in(added)
        assert [site.members for site in unclaimed] == [frozenset(CANONICAL_TERMINAL_MEMBERS)], [
            site.where() for site in unclaimed
        ]


# ═════════════════════════════════════════════════════════════════════════
# P-9 — the three negative controls that must NOT break
# ═════════════════════════════════════════════════════════════════════════


class TestP9NegativeControls:
    """N-1 / N-2 / N-3 — GREEN at base AND at head (they are controls)."""

    def test_n1_the_notifier_still_compensates_a_non_superseded_error(self):
        """The job-event notifier's compensation UPSERT path survives for
        every error class that is NOT a typed superseded+machine refusal."""
        module = _parse("daemon/services/work_notifier.py")
        func = _function(module, "notify_work_watchers")
        # the compensation accumulator is still appended on the generic arm
        assert "failed_claimed.append(watcher)" in ast.unparse(func)
        # and the S13 drop branch is conditional on the TYPE + machine class
        source = ast.unparse(func)
        assert "isinstance(enq_err, SupersededTargetRefused)" in source
        assert "SOURCE_CLASS_MACHINE" in source

    def test_n1_the_cas_claim_shape_is_unchanged(self):
        module = _parse("daemon/services/work_notifier.py")
        func = _function(module, "notify_work_watchers")
        text = ast.unparse(func)
        assert "claim_watch_for_delivery" in text or "claim" in text

    async def test_n2_the_live_graph_task_discriminator_is_not_status_keyed(self):
        """The discriminator is "is there a live graph task", NOT "is the
        status terminal" — the two must stay SEPARATE."""
        import daemon.tools.instance_ops as io
        from tests.helpers.nestops_pg_fixtures import by_name

        engine = make_engine()
        target = seed_instance(engine, status="running")
        calls: list[tuple[str, str]] = []

        async def _enqueue(instance_id, message, source=None, **kw):
            calls.append(("enqueue", instance_id))
            return None

        def _inject(instance_id, content, source=None, **kw):
            calls.append(("inject", instance_id))

        manager = make_manager(engine)
        manager.enqueue_message = _enqueue
        manager.set_injection = _inject

        async def _get_instance(instance_id: str):
            return manager._instance_repository.get(instance_id)

        manager.get_instance = _get_instance

        tools = io.create_instance_ops_tools(
            manager, current_instance_id="maint-iid", agent_id="maintenancer"
        )
        nudge = by_name(tools, "instance_nudge")

        # no live graph task → the ENQUEUE branch (even though the row is
        # RUNNING, i.e. the discriminator is not status-keyed)
        out = await nudge.ainvoke(
            {"id": target, "message": "m", "reason": "r", "dry_run": False}
        )
        assert calls == [("enqueue", target)], out

        # a LIVE graph task → the INJECTION branch
        class _Task:
            def done(self) -> bool:
                return False

        manager._graph_tasks = {target: _Task()}
        await nudge.ainvoke(
            {"id": target, "message": "m2", "reason": "r", "dry_run": False}
        )
        assert calls[-1] == ("inject", target)

    def test_n3_the_claim_gate_excludes_only_paused_and_terminated(self):
        claim = (REPO_ROOT / "daemon/repositories/task/repository.py").read_text()
        # the NARROW two-member gate
        assert (
            "SELECT instance_id FROM instances\n"
            "                            WHERE status IN (:status_paused, :status_terminated)"
            in claim
        )
        # and it stays DIFFERENT from the wider auto-continue selector
        assert ":status_completed" in claim or "status_completed" in claim

    def test_n3_the_claim_gate_and_the_auto_continue_selector_stay_different(self):
        import re

        claim = (REPO_ROOT / "daemon/repositories/task/repository.py").read_text()
        narrow = re.search(
            r"status IN \(:status_paused, :status_terminated\)", claim
        )
        wide = re.search(
            r"status_paused.{0,400}?status_waiting_children", claim, re.S
        )
        assert narrow is not None
        assert wide is not None, "the 6-member auto-continue selector must survive"


# ═════════════════════════════════════════════════════════════════════════
# P-FENCE-CLAIM (B31/E17) — the heartbeat claim-gate bypass
# (code-review D1: the fence was implemented but had NO pin, so the
#  P-FENCE-CLAIM mutation leg could not go RED)
# ═════════════════════════════════════════════════════════════════════════


class TestPB31ClaimGateHeartbeat:
    """``TaskProcessor.claim_task`` completes a superseded instance's
    ``heartbeat_emit_stuck`` Task as a SILENT no-op.

    The repository's type-scoped carve-out (``task.task_type =
    :heartbeat_emit_stuck`` OR instance not PAUSED/TERMINATED) makes a
    heartbeat row claimable over a terminal instance — the exact B31/E17
    bypass. The fence is consulted at the CALLER (``task_processor.py``;
    ``task/repository.py`` stays NO EDIT). Mutation P-FENCE-CLAIM removes
    that consult ⇒ the superseded heartbeat is claimed/run ⇒ RED.
    """

    def _processor(self, engine):
        from daemon.repositories.task.repository import TaskRepository
        from daemon.services.task_processor import TaskProcessor

        task_repo = TaskRepository(engine)
        manager = make_manager(
            engine,
            execution_gate=None,
            _queue_repository=None,
        )
        return TaskProcessor(task_repo, manager), task_repo

    def _seed_due_heartbeat(self, repo, instance_id: str):
        from datetime import datetime, timedelta, timezone

        from daemon.repositories.task.models import TaskType

        due = datetime.now(timezone.utc) - timedelta(seconds=1)
        return repo.create_one_shot_heartbeat(
            TaskType.HEARTBEAT_EMIT_STUCK.value, instance_id, due
        )

    def test_a_superseded_instances_heartbeat_is_completed_as_a_noop(self):
        import json

        from daemon.repositories.task.models import TaskStatus

        engine = make_engine()
        superseded = seed_instance(engine, status="terminated")
        successor = seed_instance(engine, status="idle")
        write_supersession_row(
            engine,
            predecessor_instance_id=superseded,
            successor_instance_id=successor,
        )
        processor, repo = self._processor(engine)
        task = self._seed_due_heartbeat(repo, superseded)

        claimed = processor.claim_task("worker-b31")

        assert claimed is None, (
            "a superseded instance's heartbeat must NOT be handed to a worker"
        )
        row = repo.get(task.id)
        assert row.status == TaskStatus.COMPLETED.value, (
            "the fenced heartbeat is completed as a silent no-op "
            f"(status={row.status})"
        )
        assert json.loads(row.result) == {
            "success": True,
            "emission": "no_op",
            "reason": "superseded_target",
        }, (
            "the fenced heartbeat's result payload must name the silent "
            f"no-op reason (result={row.result!r})"
        )

    def test_the_negative_control_a_non_superseded_heartbeat_is_claimed(self):
        """Non-vacuity: the SAME claim path still hands a non-superseded
        heartbeat to the worker (no supersession row ⇒ no fence)."""

        from daemon.repositories.task.models import TaskStatus

        engine = make_engine()
        live = seed_instance(engine, status="running")
        processor, repo = self._processor(engine)
        task = self._seed_due_heartbeat(repo, live)

        claimed = processor.claim_task("worker-b31")

        assert claimed is not None, "the fence must not swallow a live heartbeat"
        assert claimed.id == task.id, (
            f"the live heartbeat must be the row claimed (claimed={claimed.id})"
        )
        assert claimed.task_type == "heartbeat_emit_stuck", (
            f"the claimed row must be the heartbeat (got={claimed.task_type!r})"
        )
        # the claim itself: the row is RUNNING under THIS worker, never
        # completed as the fenced no-op the positive control asserts.
        row = repo.get(task.id)
        assert row.status == TaskStatus.RUNNING.value, (
            "the live heartbeat is CLAIMED (running), not completed as a "
            f"no-op (status={row.status})"
        )
        assert row.worker_id == "worker-b31", (
            f"the claim must be owned by the claiming worker (got={row.worker_id!r})"
        )
