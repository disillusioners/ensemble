"""Unit tests for the graph recursion-ceiling error lane.

WHY this file exists
--------------------
``langgraph.errors.GraphRecursionError`` is raised by the LangGraph Pregel
loop when a turn exhausts ``recursion_limit`` (the agent's step budget for
one turn). It subclasses ``RuntimeError``, so BEFORE this lane it was
classified as the opaque ``runtime_error`` and the parent was told
"something went wrong" instead of "this turn hit the step ceiling" — the
parent then revived the child into the SAME wall.

This file pins FOUR things:

1. The new branch is REACHABLE and WINS over the generic ``RuntimeError``
   branch (``message_processing_errors.py``).
2. The parent's report ACTUALLY CARRIES the distinct type, the ``warning``
   severity, and the type-specific guidance — driven through the REAL
   ``ErrorReportingService._send_error_report`` construction path, NOT a
   re-implementation of it.
3. Every pre-existing classification is unchanged (a regression in another
   branch would otherwise be invisible).
4. The module imports (and still classifies) even when
   ``langgraph.errors.GraphRecursionError`` is unavailable — the defensive
   import plus the class-name/module-name fallback.

THE CATCH SITE (reachability receipt)
--------------------------------------
``GraphRecursionError`` reaches ``_classify_error_type`` through the live
dispatcher chain. Each hop is cited by SYMBOL, never by line number: a line
number rots on the next edit to any of these files, a symbol does not.

* ``daemon/services/instance_messaging.py`` — the ``async for event in
  graph.astream(graph_input, config, ...)`` loop raises it; the enclosing
  ``except Exception as e:`` logs and **re-raises** (it does not swallow it).
* ``daemon/services/message_processing_pipeline.py`` — Stage 2 runs the
  work_fn OUTSIDE the pipeline's own ``try`` (the ``try:`` that opens the
  Stages 3-6 post-processing block), so the exception propagates out of
  ``pipeline.execute`` to the dispatcher.
* ``daemon/services/task_processor.py`` — the ``except Exception as e:`` arm
  that calls ``handle_message_processing_error``.
* ``daemon/services/message_processing_errors.py`` — the
  ``error_type = _classify_error_type(error)`` call inside
  ``handle_message_processing_error`` — THE CALLER.

The typed branch is therefore LIVE, not dead code, and
``test_parent_receives_the_distinct_type_from_a_real_recursion_error``
drives that exact funnel end-to-end.

NOTE ON THE REAL LANGGRAPH CLASS
--------------------------------
``tests/conftest.py`` mocks ``langgraph.*`` globally with an EMPTY
``__path__``, so ``langgraph.errors`` is not importable under pytest. These
tests therefore use the repo-sanctioned mock-eviction binding gate
(``evict_langgraph_mocks`` → real import → ``restore_langgraph_mocks``; see
``tests/helpers/checkpoint_prune_pg.py``) to bind the REAL production
exception class. The module under test imported ``langgraph.errors`` at
collection time while the mock was in place, so its guarded import
degraded to ``None`` and the class-name/module-name FALLBACK carried the
classification — both detectors are exercised below.
"""

from __future__ import annotations

import importlib.util
import sys
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from daemon.services.error_reporting import (
    CRITICAL_ERROR_TYPES,
    RECOVERY_GUIDANCE_HINT,
    TYPE_SPECIFIC_GUIDANCE,
    TURN_BUDGET_EXHAUSTED_GUIDANCE,
    ErrorReportingService,
)
from daemon.services.message_processing_errors import (
    _classify_error_type,
    _is_graph_recursion_error,
)

# ---------------------------------------------------------------------------
# Fixtures / helpers
# ---------------------------------------------------------------------------

CHILD_ID = "child-recursion-0001"
PARENT_ID = "parent-recursion-0001"


@pytest.fixture(scope="module")
def real_langgraph_errors():
    """Bind the REAL ``langgraph.errors`` module via the sanctioned gate.

    ``tests/conftest.py`` mocks ``langgraph.*`` globally (empty
    ``__path__``), so ``langgraph.errors`` cannot be imported under pytest.
    This fixture uses the repo-standard mock-eviction gate to bind the REAL
    production module, then restores the mocks for the rest of the session.
    """
    from tests.helpers.checkpoint_prune_pg import (
        evict_langgraph_mocks,
        restore_langgraph_mocks,
    )

    saved = evict_langgraph_mocks()
    try:
        from langgraph.errors import GraphRecursionError

        yield SimpleNamespace(
            GraphRecursionError=GraphRecursionError,
        )
    finally:
        restore_langgraph_mocks(saved)


def _make_recursion_error(real_langgraph_errors) -> Exception:
    """Build a REAL ``GraphRecursionError`` with a real LangGraph message."""
    return real_langgraph_errors.GraphRecursionError(
        "Recursion limit of 300 reached without hitting a stop condition. "
        "You can increase the limit by setting the `recursion_limit` config key."
    )


def _make_manager() -> MagicMock:
    """Mock InstanceManager for the error-report happy path.

    Mirrors ``tests/unit/test_error_report_recovery_hint.py`` so the real
    ``_send_error_report`` path can be driven with no DB and no LLM calls.
    """
    manager = MagicMock(name="InstanceManager")

    child_meta = MagicMock(name="child_meta")
    child_meta.parent_id = PARENT_ID
    child_meta.agent_name = "tester"
    child_meta.agent_dir = "/tmp/agents/tester"
    manager._instance_repository.get = MagicMock(return_value=child_meta)

    manager._queue_repository.list = MagicMock(return_value=[])

    manager.enqueue_message = AsyncMock(
        return_value=MagicMock(message_id="report-msg-0001")
    )
    manager._live_hub = None

    return manager


def _make_stub_session() -> MagicMock:
    """Mock session yielded by the patched ``WriteGuardSession``."""
    child = MagicMock(name="child_instance")
    child.instance_id = CHILD_ID
    child.agent_id = "tester"
    child.parent_id = PARENT_ID
    child.status = "running"
    child.instance_metadata = {}

    parent = MagicMock(name="parent_instance")
    parent.instance_id = PARENT_ID
    parent.agent_id = "leader"
    parent.parent_id = None
    parent.status = "running"
    parent.version = 1

    session = MagicMock(name="session")
    session.get = MagicMock(
        side_effect=lambda cls, iid: {
            CHILD_ID: child,
            PARENT_ID: parent,
        }.get(iid)
    )
    session.execute = MagicMock(return_value=MagicMock(name="exec_result"))
    session.expire = MagicMock()
    session.commit = MagicMock()
    session.add = MagicMock()
    return session


async def _send_error_report_and_get_message(
    *,
    error: str = "boom",
    error_type: str = "execution_error",
) -> str:
    """Run the REAL ``_send_error_report`` and return the enqueued content.

    Drives the full async path (dedup -> metadata -> sync DB half via
    ``asyncio.to_thread`` -> bus hook -> CompletionRegistry -> enqueue) with
    every external dependency stubbed, then asserts exactly one enqueue
    happened and returns the ``message`` kwarg sent to the parent.

    This is the ACTUAL report-construction path (``error_reporting.py``),
    not a re-implementation of it.
    """
    manager = _make_manager()
    service = ErrorReportingService(manager=manager, events_service=None)

    stub_session = _make_stub_session()
    wgs = MagicMock(name="WriteGuardSession")
    wgs.__enter__ = MagicMock(return_value=stub_session)
    wgs.__exit__ = MagicMock(return_value=False)

    stub_bus = MagicMock(name="DependencyBus")
    stub_bus.count_pending_for_target_sync = MagicMock(return_value=0)
    stub_bus.count_fulfillable_pending_for_target_sync = MagicMock(return_value=0)

    with patch(
        "daemon.services.dependency_bus.get_dependency_bus",
        return_value=stub_bus,
    ):
        with patch(
            "daemon.services.error_reporting.WriteGuardSession",
            return_value=wgs,
        ):
            with patch(
                "daemon.services.error_reporting.Session",
                return_value=MagicMock(name="raw_session"),
            ):
                with patch(
                    "daemon.services.completion_registry"
                    ".get_completion_registry",
                    return_value=MagicMock(name="CompletionRegistry"),
                ):
                    await service._send_error_report(
                        instance_id=CHILD_ID,
                        error=error,
                        error_type=error_type,
                        message_id=None,
                    )

    assert manager.enqueue_message.await_count == 1, (
        "expected exactly one error-report enqueue to the parent"
    )
    return manager.enqueue_message.await_args.kwargs["message"]


# ---------------------------------------------------------------------------
# (a) + (b) The classification branch
# ---------------------------------------------------------------------------


class TestRecursionErrorClassification:
    """A graph recursion-ceiling exhaustion gets its OWN error type."""

    def test_classifies_to_turn_budget_exhausted(self, real_langgraph_errors):
        """(a) A real GraphRecursionError classifies to the new type."""
        assert _classify_error_type(_make_recursion_error(real_langgraph_errors)) == (
            "turn_budget_exhausted"
        )

    def test_does_not_classify_as_runtime_error(self, real_langgraph_errors):
        """(a) NEGATIVE: the new branch did not leave it on the old lane."""
        result = _classify_error_type(_make_recursion_error(real_langgraph_errors))
        assert result != "runtime_error", (
            "the recursion-ceiling error must NOT land on the opaque "
            f"runtime_error lane, got {result!r}"
        )

    def test_plain_runtime_error_still_classifies_to_runtime_error(self):
        """(a) NEGATIVE: the new branch did not swallow the RuntimeError class.

        A plain ``RuntimeError`` (and every ``RuntimeError`` subclass that
        is NOT a recursion-ceiling exhaustion) must still reach the generic
        ``runtime_error`` branch.
        """
        assert _classify_error_type(RuntimeError("boom")) == "runtime_error"

    def test_branch_wins_over_the_generic_runtime_error_branch(
        self, real_langgraph_errors
    ):
        """(b) The new branch is ordered BEFORE the generic RuntimeError one.

        ``GraphRecursionError`` IS a ``RuntimeError`` subclass (MRO:
        GraphRecursionError -> RecursionError -> RuntimeError -> Exception),
        so ordering is the ONLY thing that decides which branch wins. This
        proves the subclass instance takes the new lane.
        """
        GraphRecursionError = real_langgraph_errors.GraphRecursionError

        assert issubclass(GraphRecursionError, RuntimeError), (
            "precondition: GraphRecursionError must be a RuntimeError "
            "subclass, otherwise this test proves nothing"
        )

        error = _make_recursion_error(real_langgraph_errors)
        assert isinstance(error, RuntimeError)
        assert _classify_error_type(error) == "turn_budget_exhausted"
        assert _classify_error_type(error) != "runtime_error"

    def test_matcher_is_narrow(self, real_langgraph_errors):
        """The matcher only accepts a langgraph GraphRecursionError."""
        assert (
            _is_graph_recursion_error(_make_recursion_error(real_langgraph_errors))
            is True
        )

        # A same-named class OUTSIDE langgraph must NOT match.
        class GraphRecursionError:  # noqa: N801 - deliberate look-alike
            pass

        assert _is_graph_recursion_error(GraphRecursionError()) is False

        # A plain RuntimeError must NOT match.
        assert _is_graph_recursion_error(RuntimeError("boom")) is False

    def test_isinstance_detector_also_matches(
        self, real_langgraph_errors, monkeypatch
    ):
        """The isinstance detector matches when the class IS importable.

        The module under test imported ``langgraph.errors`` while the
        conftest mock was installed, so its guarded import degraded to
        ``None`` and the FALLBACK carried the classification (proven by the
        tests above). Binding the real class proves the isinstance detector
        agrees with the fallback — the two detectors must not disagree.
        """
        import daemon.services.message_processing_errors as module_under_test

        monkeypatch.setattr(
            module_under_test,
            "_GraphRecursionError",
            real_langgraph_errors.GraphRecursionError,
        )

        error = _make_recursion_error(real_langgraph_errors)
        assert module_under_test._is_graph_recursion_error(error) is True
        assert module_under_test._classify_error_type(error) == (
            "turn_budget_exhausted"
        )


# ---------------------------------------------------------------------------
# (f) DEGRADED EXCEPTION ATTRIBUTES — the classifier must NEVER crash
# ---------------------------------------------------------------------------


class TestDegradedExceptionAttributes:
    """A hostile/degraded ``__module__`` must not crash the classifier.

    ``exc_type.__module__`` is not guaranteed to be a string: a class
    built with ``type("X", (RuntimeError,), {"__module__": None})`` carries
    ``None``. The matcher used to call ``exc_type.__module__.split(".")``
    unconditionally, so such an exception raised ``AttributeError`` INSIDE
    ``_classify_error_type``.

    THAT IS NOT A COSMETIC BUG. ``_classify_error_type`` is called at
    ``handle_message_processing_error`` BEFORE the first ``try:`` block, so
    the ``AttributeError`` escaped the whole error handler and the PARENT
    REPORT WAS NEVER SENT — the exact failure this lane exists to fix,
    reintroduced by the guard that was meant to prevent it. A defensive
    helper that crashes and suppresses the report is worse than no helper.
    """

    @staticmethod
    def _none_module_recursion_error() -> Exception:
        """An exception whose class carries ``__module__ = None``."""
        return type(
            "GraphRecursionError",
            (RuntimeError,),
            {"__module__": None},
        )("Recursion limit of 300 reached")

    def test_classification_does_not_raise_on_a_none_module(self):
        """(f) The classifier returns a lane instead of raising."""
        error = self._none_module_recursion_error()

        # Must not raise AttributeError.
        result = _classify_error_type(error)

        # ``__module__ is None`` means the class does NOT live under
        # ``langgraph.*``, so the narrow matcher must NOT match it: it
        # falls through to the generic RuntimeError lane.
        assert result == "runtime_error", (
            f"expected the generic runtime_error lane, got {result!r}"
        )

    @pytest.mark.asyncio
    async def test_parent_report_is_not_suppressed_by_a_none_module(self):
        """(f) The parent still receives the report."""
        from daemon.services.message_processing_errors import (
            handle_message_processing_error,
        )

        manager = _make_manager()
        # Neutralise the other two side-effects (DB event, lifecycle
        # publish) so only the parent-report side-effect is observed.
        manager._event_bus = None
        manager._event_repo = None
        manager._publish_instance_lifecycle_event = None
        send_error_report = AsyncMock()
        manager._send_error_report = send_error_report

        await handle_message_processing_error(
            instance_manager=manager,
            instance_id=CHILD_ID,
            error=self._none_module_recursion_error(),
            message_id="msg-none-module-1",
        )

        send_error_report.assert_awaited_once()
        kwargs = send_error_report.await_args.kwargs
        assert kwargs["error_type"] == "runtime_error", (
            "the parent must still be told what happened, got "
            f"{kwargs['error_type']!r}"
        )
        assert kwargs["instance_id"] == CHILD_ID


# ---------------------------------------------------------------------------
# (d) Every pre-existing classification is unchanged
# ---------------------------------------------------------------------------


class TestPreExistingClassificationsUnchanged:
    """A future edit cannot silently reorder the branches.

    These pin the classifications reachable cheaply without constructing
    provider-specific exception objects. If any of these moved, the new
    branch would have been spliced into the wrong place.
    """

    def test_value_error_is_invalid_data(self):
        assert _classify_error_type(ValueError("nope")) == "invalid_data"

    def test_key_error_is_instance_not_found(self):
        assert _classify_error_type(KeyError("missing")) == "instance_not_found"

    def test_runtime_error_is_runtime_error(self):
        assert _classify_error_type(RuntimeError("boom")) == "runtime_error"

    def test_default_is_execution_error(self):
        assert _classify_error_type(Exception("mystery")) == "execution_error"

    def test_empty_error_is_execution_error(self):
        """An empty/None-ish exception keeps its current result."""
        assert _classify_error_type(Exception("")) == "execution_error"
        assert _classify_error_type(Exception()) == "execution_error"

    def test_context_length_error_is_context_length_exceeded(self):
        """A name-matched exception keeps its lane (branch-order pin)."""
        from daemon.llm_error_classifier import ContextLengthExceededError

        assert _classify_error_type(ContextLengthExceededError("too long")) == (
            "context_length_exceeded"
        )

    def test_openai_api_status_error_keeps_its_lane(self):
        """An API status error keeps its lane (branch-order pin)."""
        import httpx
        import openai

        request = httpx.Request("POST", "http://example.invalid")
        response = httpx.Response(413, request=request)
        error = openai.APIStatusError(
            "too large", response=response, body=None
        )

        assert _classify_error_type(error) == "payload_too_large"


# ---------------------------------------------------------------------------
# (c) THE PARENT RECEIVED IT — the receipt that matters
# ---------------------------------------------------------------------------


class TestParentReceivesTheDistinctType:
    """The parent's report carries the distinct type, severity and guidance.

    These drive the ACTUAL ``ErrorReportingService._send_error_report``
    construction path (``error_reporting.py``) — not a re-implementation.
    """

    @pytest.mark.asyncio
    async def test_report_carries_type_severity_and_guidance(self):
        """(c) The enqueued parent report carries all three signals."""
        message = await _send_error_report_and_get_message(
            error="Recursion limit of 300 reached without hitting a stop condition.",
            error_type="turn_budget_exhausted",
        )

        # 1. the distinct error type
        assert "**Error Type:** turn_budget_exhausted" in message
        # 2. the warning severity (NOT critical)
        assert "**Severity:** warning" in message
        assert "**Severity:** critical" not in message
        # 3. the type-specific guidance line
        assert TURN_BUDGET_EXHAUSTED_GUIDANCE in message
        assert "[TURN BUDGET EXHAUSTED]" in message

    @pytest.mark.asyncio
    async def test_report_guidance_says_narrower_scope_or_bigger_budget(self):
        """The guidance states the recovery that actually works."""
        message = await _send_error_report_and_get_message(
            error="Recursion limit of 300 reached without hitting a stop condition.",
            error_type="turn_budget_exhausted",
        )

        guidance = TYPE_SPECIFIC_GUIDANCE["turn_budget_exhausted"]
        lowered = guidance.lower()
        assert "narrower scope" in lowered
        assert "larger step budget" in lowered
        # It must NOT tell the parent to revive into the same wall.
        assert "revive" not in lowered

    @pytest.mark.asyncio
    async def test_new_type_does_not_carry_the_generic_recovery_ladder(self):
        """The generic revive-once ladder is replaced, not contradicted.

        The generic hint says "revive AT MOST ONCE, then spawn a replacement"
        — for a step-budget cut a revive re-enters the same wall, so the
        type-specific block REPLACES it rather than contradicting it.
        """
        message = await _send_error_report_and_get_message(
            error="Recursion limit of 300 reached without hitting a stop condition.",
            error_type="turn_budget_exhausted",
        )

        assert RECOVERY_GUIDANCE_HINT not in message
        assert "Try revive" not in message

    @pytest.mark.asyncio
    async def test_guidance_states_the_terminal_fact(self):
        """(c) The guidance says the instance is TERMINAL and will not resume.

        The type-specific block REPLACES the generic hint, and the generic
        hint was the only place that told the parent the instance is
        terminal. Without that in-band fact a parent can read "continue
        with a NARROWER scope" as *wait for the cut turn to continue*
        rather than *re-dispatch*. On this path the instance IS made
        terminal (``handle_message_processing_error`` publishes
        ``status="error"``), so the sentence is TRUE.

        The word "revive" must stay ABSENT (a revive re-enters the same
        wall) — the terminal sentence uses "re-dispatch" instead.
        """
        message = await _send_error_report_and_get_message(
            error="Recursion limit of 300 reached without hitting a stop condition.",
            error_type="turn_budget_exhausted",
        )

        guidance = TYPE_SPECIFIC_GUIDANCE["turn_budget_exhausted"].lower()
        assert "status is error" in guidance, (
            "the guidance must state the instance's terminal status, got "
            f"{guidance!r}"
        )
        assert "will not resume on its own" in guidance
        assert "revive" not in guidance
        # The report carries the same guidance the parent will read.
        assert "status is error" in message.lower()

    @pytest.mark.asyncio
    async def test_existing_types_still_carry_the_generic_hint(self):
        """NEGATIVE: no existing type's report changed."""
        message = await _send_error_report_and_get_message(
            error="LLM call failed with status 400",
            error_type="execution_error",
        )

        assert RECOVERY_GUIDANCE_HINT in message
        assert message.endswith(RECOVERY_GUIDANCE_HINT)
        assert TURN_BUDGET_EXHAUSTED_GUIDANCE not in message

    @pytest.mark.asyncio
    async def test_severity_rule_yields_warning_for_the_new_type(self):
        """The severity rule is ``critical`` iff the type is CRITICAL."""
        assert "turn_budget_exhausted" not in CRITICAL_ERROR_TYPES, (
            "a budget cut is a deliberate terminus, not a fault — it must "
            "stay OUT of CRITICAL_ERROR_TYPES so severity stays warning"
        )
        severity = (
            "critical"
            if "turn_budget_exhausted" in CRITICAL_ERROR_TYPES
            else "warning"
        )
        assert severity == "warning"

    @pytest.mark.asyncio
    async def test_parent_receives_the_distinct_type_from_a_real_recursion_error(
        self, real_langgraph_errors
    ):
        """THE RECEIPT: the live funnel hands the parent the distinct type.

        Drives ``handle_message_processing_error`` — the exact function the
        dispatcher's ``except Exception`` arm calls — with a REAL
        ``GraphRecursionError``, and asserts the parent's error report was
        requested with ``error_type="turn_budget_exhausted"``. This is the
        end-to-end proof that the classification branch is LIVE (reachable
        from the dispatcher's catch site) and that the parent's report
        carries the distinct type.
        """
        from daemon.services.message_processing_errors import (
            handle_message_processing_error,
        )

        manager = _make_manager()
        # Neutralise the other two side-effects (DB event, lifecycle
        # publish) so only the parent-report side-effect is observed.
        manager._event_bus = None
        manager._event_repo = None
        manager._publish_instance_lifecycle_event = None
        send_error_report = AsyncMock()
        manager._send_error_report = send_error_report

        await handle_message_processing_error(
            instance_manager=manager,
            instance_id=CHILD_ID,
            error=_make_recursion_error(real_langgraph_errors),
            message_id="msg-recursion-1",
        )

        send_error_report.assert_awaited_once()
        kwargs = send_error_report.await_args.kwargs
        assert kwargs["error_type"] == "turn_budget_exhausted", (
            "the parent must be told the turn hit the step ceiling, got "
            f"{kwargs['error_type']!r}"
        )
        # The parent's report path is the one that renders the type.
        assert kwargs["instance_id"] == CHILD_ID


# ---------------------------------------------------------------------------
# (e) Module import safety
# ---------------------------------------------------------------------------


class TestModuleImportSafety:
    """The module imports even without ``langgraph.errors.GraphRecursionError``."""

    def test_non_import_error_during_the_import_degrades_safely(self):
        """(e) A BROKEN langgraph install must not break THIS module's import.

        The guard used to catch ``ImportError`` only, so ANY other failure
        raised while importing the class (a broken install raising e.g.
        ``RuntimeError`` during module execution) propagated out of the
        module body and broke the import of THIS module — and every error
        path in the daemon imports it. The guard now degrades on ANY
        exception and keeps ``_GraphRecursionError = None`` so the
        name+module fallback still carries the classification.
        """
        import daemon.services.message_processing_errors as live_module

        module_path = live_module.__file__
        assert module_path is not None

        class _BrokenLanggraph:
            """Module-like object whose attribute access explodes."""

            def __getattr__(self, name):
                raise RuntimeError("langgraph install is broken")

        spec = importlib.util.spec_from_file_location(
            "daemon.services.message_processing_errors_broken_import_probe",
            module_path,
        )
        assert spec is not None and spec.loader is not None
        probe = importlib.util.module_from_spec(spec)

        with patch.dict(sys.modules, {"langgraph.errors": _BrokenLanggraph()}):
            # Must NOT raise — the module still loads.
            spec.loader.exec_module(probe)

            # Degraded value kept: the fallback matcher carries the lane.
            assert probe._GraphRecursionError is None

            class GraphRecursionError(RuntimeError):  # noqa: N801
                __module__ = "langgraph.errors"

            assert probe._is_graph_recursion_error(GraphRecursionError()) is True
            assert probe._classify_error_type(GraphRecursionError()) == (
                "turn_budget_exhausted"
            )

        # The live module is untouched by the probe.
        assert live_module._classify_error_type(ValueError("nope")) == (
            "invalid_data"
        )

    def test_docstring_states_that_a_rename_defeats_both_detectors(self):
        """(e) The matcher documents the boundary it does NOT cover."""
        doc = (_is_graph_recursion_error.__doc__ or "").lower()
        assert "rename" in doc, (
            "the docstring must state that a RENAME defeats both detectors"
        )
        assert "defeats both detectors" in doc

    def test_docstring_states_the_spoofed_module_boundary(self):
        """(e) The matcher documents the spoof it accepts BY DESIGN."""
        doc = (_is_graph_recursion_error.__doc__ or "").lower()
        assert "spoof" in doc, (
            "the docstring must state that a spoofed __module__ matches"
        )
        assert "by design" in doc

    def test_module_imports_without_langgraph_graph_recursion_error(self):
        """(e) Simulate the class being unavailable — the module still imports.

        Does NOT uninstall langgraph: ``sys.modules['langgraph.errors'] = None``
        makes ``from langgraph.errors import GraphRecursionError`` raise
        ``ImportError`` for the duration of the load, exactly like a version
        bump that relocates the class would.

        A FRESH copy of the module is loaded (not a reload of the live one)
        so the module under test keeps its identity for every other test.
        """
        import daemon.services.message_processing_errors as live_module

        module_path = live_module.__file__
        assert module_path is not None

        spec = importlib.util.spec_from_file_location(
            "daemon.services.message_processing_errors_import_probe",
            module_path,
        )
        assert spec is not None and spec.loader is not None
        probe = importlib.util.module_from_spec(spec)

        with patch.dict(sys.modules, {"langgraph.errors": None}):
            spec.loader.exec_module(probe)

            # The guarded import degraded to None instead of exploding.
            assert probe._GraphRecursionError is None

            # The fallback matcher still recognises the error by name.
            class GraphRecursionError(RuntimeError):  # noqa: N801
                __module__ = "langgraph.errors"

            assert probe._is_graph_recursion_error(GraphRecursionError()) is True
            assert probe._classify_error_type(GraphRecursionError()) == (
                "turn_budget_exhausted"
            )

        # The live module is untouched by the probe.
        assert live_module._classify_error_type(ValueError("nope")) == (
            "invalid_data"
        )
