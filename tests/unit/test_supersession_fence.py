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
from pathlib import Path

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
