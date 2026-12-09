"""Shared fixtures for ``send_message`` routing tests.

Three test files duplicate the same 17-patch factory-helper stack and
the same ``create_instance_tools`` invocation pattern (with per-file
deltas):

  * ``tests/unit/tools/test_instance_tools.py`` (~1680 lines, 18 classes)
  * ``tests/tools/test_send_message_status_guard.py`` (~416 lines)
  * ``tests/tools/test_send_message_task_repo_guard.py`` (~291 lines)

The 17-patch list and the tool-builder are byte-identical across all
three; the manager baseline is shared with per-file deltas (extra
``get_injection_count`` mock in the unit-tools file; ``_task_repo``
parameter and minimal ``get_instance_info`` shape in the
task-repo-guard file).

Importable from all three test trees via the ``tests.helpers`` package —
no ``sys.path`` manipulation needed (pytest adds the repo root to
``sys.path`` during test discovery, and ``tests/helpers/__init__.py``
declares the package; this matches the existing pattern used by
``tests.helpers.pause_report_orphan_scenarios`` and
``tests.helpers.fake_instance_repo``).
"""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch


# Defaults shared by all three suites — the parent instance id and agent
# id passed to ``create_instance_tools`` when building the
# ``send_message`` tool closure.
_PARENT_INSTANCE_ID = "parent-instance"
_AGENT_ID = "developer"


def patch_heavy_helpers():
    """Return a stack of ``unittest.mock.patch`` context managers that
    disable the heavy ``create_instance_tools`` factory helpers (RAG,
    knowledge, MCP, project, job, mother, DB, infra, context,
    chart) so only the instance-management tools (spawn / send /
    terminate / list / get) are built.

    NOTE: ``_check_team_membership`` is patched at the test-method level
    (the ``with patch(...)`` block wraps the coroutine) so the team
    membership gate stays open for the full call duration — anything
    patched here is torn down BEFORE ``send_message.coroutine`` runs.

    M3 — ``create_chart_tools`` is now part of the shared patch stack
    (was previously only patched by individual spawn-tool test files
    that needed a no-chart side-effect; the consolidated fixture must
    mirror the full factory-helper set so test-tool extraction
    via ``create_instance_tools`` yields the same tool surface across
    send_message / spawn_instance / etc.).
    """
    return [
        patch("daemon.tools.instance.is_rag_enabled", return_value=False),
        patch("daemon.tools.instance.create_rag_tools", return_value=[]),
        patch("daemon.tools.instance.create_knowledge_tools", return_value=[]),
        patch("daemon.tools.instance.create_inner_soul_tool", return_value=MagicMock()),
        patch("daemon.tools.instance.create_access_memory_tool", return_value=MagicMock()),
        patch("daemon.tools.instance.create_project_tools", return_value=[]),
        patch("daemon.tools.instance.create_job_tools_if_available", return_value=[]),
        patch("daemon.tools.instance.create_help_tool", return_value=MagicMock()),
        patch("daemon.tools.instance.create_critical_notes_tools", return_value=[]),
        patch("daemon.tools.instance.create_project_history_tools", return_value=[]),
        patch("daemon.tools.instance.create_db_tools", return_value=[]),
        patch("daemon.tools.instance.create_infra_tools", return_value=[]),
        patch("daemon.tools.instance.create_context_tools", return_value=[]),
        patch("daemon.tools.instance.create_chart_tools", return_value=[]),
        patch("daemon.tools.instance._load_mcp_tools", return_value=[]),
        patch("daemon.tools.instance.scan_tools_for_full_docs"),
        patch("daemon.tools.instance._apply_tool_filter", side_effect=lambda tools, *a, **kw: tools),
    ]


def make_send_message_manager(*, status: str) -> MagicMock:
    """Build a mock manager wired for ``send_message`` with a given status.

    Sets the union of attributes used by all three consuming test files.
    Per-file deltas (``get_injection_count`` mock; ``_task_repo``
    parameter; minimal ``get_instance_info`` shape) live in the per-file
    wrapper.

    The returned manager exposes:
      * ``get_instance`` (async) — succeeds so ``_resolve_instance_id`` passes.
      * ``find_near_instance`` — returns no fuzzy matches.
      * ``get_instance_info`` — returns ``{"status": status, "agent_id": "developer"}``.
      * ``get_queue_stats`` (async) — empty counts (idle queue).
      * ``enqueue_message`` (async) — succeeds (the enqueue path).
      * ``enqueue_message_job`` (sync) — kept for straggling reads, NOT
        called by ``send_message`` (the JobItem-mirror path is reserved
        for external/public entry points).
      * ``set_injection`` (sync) — succeeds (the injection path; Phase 1
        RUNNING / WAITING_CHILDREN targets route through here).
      * ``get_agent_tool_revive_count`` / ``note_agent_tool_revive``
        (sync) — quick-win #7 revive-once guard, backed by a REAL
        per-manager dict (an ERROR / FAILED revive is granted and
        consumes the budget; once consumed, the next agent-tool revive
        is refused; COMPLETED / TERMINATED revives neither consume nor
        refuse) with MagicMock call tracking.
      * Plus infra attributes the production code touches in the
        post-enqueue path: ``_instance_repository``, ``engine``,
        ``write_guard``, ``_live_hub``.
    """
    manager = MagicMock()

    async def _get_instance(instance_id):
        return MagicMock(instance_id=instance_id)

    manager.get_instance = _get_instance
    manager.find_near_instance = MagicMock(return_value=[])
    manager.get_instance_info = MagicMock(
        return_value={"status": status, "agent_id": _AGENT_ID}
    )
    manager.get_queue_stats = AsyncMock(
        return_value={"pending_count": 0, "processing_count": 0}
    )
    manager.enqueue_message = AsyncMock(
        return_value=MagicMock(message_id="msg-abc-123")
    )
    manager.enqueue_message_job = MagicMock(
        return_value=MagicMock(message_id="msg-abc-123")
    )
    manager.set_injection = MagicMock(
        return_value={"content": "stub", "timestamp": "2026-08-26T00:00:00Z"}
    )
    # DEFECT A (dispatch-lane stranding fix, 2026-09-14): the injection
    # lane is guarded by a live-graph check at the send_message call
    # site. Default ``True`` keeps every pre-existing routing test
    # pinning the injection behavior for a genuinely-running (live
    # graph) target; the graphless tests override this to ``False``.
    manager.has_live_graph_task = MagicMock(return_value=True)
    manager._instance_repository = MagicMock()
    manager._instance_repository.get = MagicMock(return_value=None)
    manager.engine = MagicMock()
    manager.write_guard = MagicMock()
    manager._live_hub = MagicMock()

    # Quick-win #7 (revive-once guard, scoped — feature/fix-revive-guard-scope
    # 2026-09-05): REAL in-memory counter wired behind the two manager
    # methods the agent-tool ``send_message`` terminal-revive branch
    # consults. Fresh dict per manager (fresh per test) mirrors the
    # production ``InstanceManager`` lifetime: only revives whose prior
    # status is ERROR / FAILED consume the budget — COMPLETED /
    # TERMINATED revives are granted without incrementing. The
    # ``MagicMock`` wrappers keep call tracking so tests can assert
    # increment/no-increment per path.
    revive_counts: dict[str, int] = {}

    def _note_revive(instance_id: str, prior_status: str | None = None) -> int:
        # SCOPE: only ERROR / FAILED prior statuses consume the budget;
        # COMPLETED / TERMINATED do not. ``None`` is NOT in the
        # non-consuming set — it falls through and CONSUMES, mirroring
        # production's fail-closed fallback for the defensive default.
        # Mirrors ``InstanceManager.note_agent_tool_revive`` exactly.
        from daemon.repositories.instance.models import InstanceStatus

        if prior_status is not None and prior_status not in (
            InstanceStatus.ERROR.value,
            InstanceStatus.FAILED.value,
        ):
            return revive_counts.get(instance_id, 0)
        revive_counts[instance_id] = revive_counts.get(instance_id, 0) + 1
        return revive_counts[instance_id]

    manager.get_agent_tool_revive_count = MagicMock(
        side_effect=lambda iid: revive_counts.get(iid, 0)
    )
    manager.note_agent_tool_revive = MagicMock(side_effect=_note_revive)
    # compare_tools builder HARD-REQUIRES config.llm.allowed_models to be a
    # real list (VisionModelNotAllowedError otherwise) — mirror _make_manager.
    manager.config.llm.allowed_models = ["agentic", "coding", "vision"]
    return manager


def get_send_message_tool(manager: MagicMock):
    """Build the instance tools and return the ``send_message`` tool object.

    The tool object exposes a ``.coroutine`` attribute that is the actual
    async function decorated by ``@tool``. Invoking it directly bypasses
    Pydantic schema validation (callers already know their inputs are
    valid).

    The factory-helper patches are torn down BEFORE
    ``send_message.coroutine`` runs, so anything the production code
    reads at call-time must NOT be patched here — patch it at the
    test-method level via ``with patch(...)``.
    """
    from daemon.tools.instance import create_instance_tools

    patches = patch_heavy_helpers()
    for p in patches:
        p.start()
    try:
        tools = create_instance_tools(
            manager, _PARENT_INSTANCE_ID, _AGENT_ID
        )
    finally:
        for p in reversed(patches):
            p.stop()

    for t in tools:
        if getattr(t, "name", None) == "send_message":
            return t
    raise RuntimeError(
        "send_message tool not found in create_instance_tools output; "
        f"got {[getattr(t, 'name', None) for t in tools]}"
    )


def make_spawn_manager(
    *,
    allowed_models: list[str] | None = None,
    spawn_result: tuple[str, str | None] = ("new-spawn-instance-id", "agentic"),
    spawn_intelligence_tier_high_model: str = "agentic",
    **kw: Any,
) -> MagicMock:
    """Build a mock manager wired for ``spawn_instance`` (tool path).

    M4 — shared spawn-manager builder extracted from the local copies
    that used to live in:

      * ``tests/integration/test_spawn_intelligence_tier.py`` (the
        ``_make_spawn_manager`` that drives the Pin G/H/X/AA tier-path
        tests).
      * ``tests/integration/test_spawn_default_unchanged.py`` (the
        ``_make_default_unchanged_manager`` that drives the Pin T/U/V/W/Y
        default-unchanged regression; re-used with a different
        ``spawn_result`` tuple and the default-unchanged config).
      * ``tests/unit/test_append_allowed_models.py`` (the
        ``_make_manager(allowed_models=...)`` that drives the Pin M/N/O
        allowed-models tail tests; smaller surface — no
        ``spawn_intelligence_tier_high_model`` / ``spawn_result``).
      * ``tests/unit/test_spawn_instance_input.py`` (the inline
        ``MagicMock`` builder inside ``_build_spawn_instance_tool``;
        re-used with the same surface as Pin M/N/O).

    The shared builder covers all four local shapes via the
    ``**kw`` passthrough + sensible defaults. Per-call sites that need
    a richer surface (e.g. the Pin V DB read-back stubs or the Pin Y
    lifecycle-service spec) extend the returned ``MagicMock`` after
    the call — the builder returns the bare manager baseline.

    Args:
        allowed_models: Whitelist applied to ``config.llm.allowed_models``.
            Defaults to the current ``_ALLOWED_MODELS_DEFAULT`` tuple from
            ``daemon.config`` — kept by prose reference here rather than
            spelled out as a literal so the helper stays in lockstep with
            the production default. Pass an explicit list to exercise a
            strict-when-set path (remember: explicit lists are respected
            exactly, so callers overriding the default must include every
            purpose-id they want to survive the spawn-override gate).
        spawn_result: The ``(instance_id, validated_model_override)``
            tuple the SYNC facade returns. Pin G / X use the
            default; Pin AA uses ``("new-spawn-instance-id", "agentic")``.
        spawn_intelligence_tier_high_model: The boot-snapshot value the
            tool layer reads via
            ``manager.config.llm.spawn_intelligence_tier_high_model``.
            Pin X-s1 (operator remap) overrides this to ``"gpt-5"``.
        **kw: Reserved for future per-call deltas; currently inert.

    Returns:
        ``MagicMock`` manager with:
          * ``config.llm.allowed_models`` (list).
          * ``config.llm.spawn_intelligence_tier_high_model`` (str).
          * ``_lifecycle_service._format_model_fallback_notice`` (mock
            returning ``""`` — suppresses the legacy silent-fallback
            notice on the tier path per Phase 2 task 4e item 4).
          * ``spawn_instance`` (sync mock returning ``spawn_result``).
          * ``_instance_repository.get`` (returns ``None`` — no live
            DB rows in the pin path).
    """
    if allowed_models is None:
        # "vision" rides the default allow-list because the factory's
        # compare_tools builder HARD-REQUIRES a 'vision' model
        # (VisionModelNotAllowedError, arch §8 — no silent default).
        # ``img-gen`` + ``decision`` ride the default too (purpose-id
        # family; purpose-model-defaults 2026-10-17). Callers
        # overriding allowed_models must include them too.
        allowed_models = [
            "agentic",
            "coding",
            "vision",
            "img-gen",
            "decision",
        ]

    manager = MagicMock()
    manager.config = MagicMock()
    manager.config.llm = MagicMock()
    manager.config.llm.allowed_models = list(allowed_models)
    manager.config.llm.spawn_intelligence_tier_high_model = (
        spawn_intelligence_tier_high_model
    )

    # _lifecycle_service._format_model_fallback_notice: legacy
    # silent-fallback notice (D2 — only fires on the legacy ``model=``
    # path; SUPPRESSED on the tier path per Phase 2 task 4e item 4).
    manager._lifecycle_service = MagicMock()
    manager._lifecycle_service._format_model_fallback_notice = MagicMock(
        return_value=""
    )

    # The SYNC facade method. Returns (instance_id, validated_model_override).
    manager.spawn_instance = MagicMock(return_value=spawn_result)

    # The ASYNC facade (``spawn_instance_async``) — the spawn tool body
    # awaits it (f1-offloop-route: the sonic pre-flight spawn must never
    # run its sync probe on the event loop). It DELEGATES to the same sync
    # stub above, so every assertion on ``spawn_instance`` (call counts,
    # kwargs) keeps its meaning.
    manager.spawn_instance_async = AsyncMock(
        side_effect=lambda **kw: manager.spawn_instance(**kw)
    )

    # MCP preload seam (designer OD-lane fix, 2026-10-06): the tool body
    # now awaits ``ensure_mcp_preloaded`` before the sync spawn. Async
    # no-op — the preload lane itself is pinned in
    # tests/unit/test_spawn_lane_mcp_preload.py.
    manager.ensure_mcp_preloaded = AsyncMock(return_value=None)

    # Async DB-touching helpers used by the tool body.
    manager._instance_repository = MagicMock()
    manager._instance_repository.get.return_value = None

    return manager
