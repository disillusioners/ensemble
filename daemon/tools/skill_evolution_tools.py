"""Skill evolution tools for the skill-keeper agent.

Internal tools that wrap :class:`SkillEvolutionService` methods. The
service is implemented in ``daemon/services/skill_evolution_service.py``;
when it is attached to the manager as ``_skill_evolution_service`` the
tools dispatch straight through. If the service is absent the tools
return a "not yet connected" stub message — the skill-keeper agent
sees a tool response (not a stack trace) and can keep planning. These
tools are reserved for the skill-keeper agent; NOT for regular agents.

Architecture
------------

* **Closure injection** — ``create_skill_evolution_tools(manager,
  current_instance_id)`` mirrors the closure pattern used by
  :mod:`daemon.tools.todo_tools` and :mod:`daemon.tools.chart_tools`.
  Both arguments are captured in the tool closures; the tools never
  touch instance state directly.
* **Async wrappers** — the 5 tool functions are declared
  ``async def`` and ``await`` :func:`_invoke_service`. The
  helper handles both sync and async service methods uniformly
  via ``hasattr(result, "__await__")`` detection, so a single
  set of tools covers any future service shape.
* **Soft-fail** — when the manager has no
  ``_skill_evolution_service`` attribute (e.g. during early
  Phase 2 init or in tests that disable the service) the tools
  return a "⏳ not yet connected" stub message rather than
  raising. Once the service lands the tools dispatch transparently.

Tools produced
--------------

* ``skill_analyze`` — Tier 2 static analysis wrapper
  (``SkillEvolutionService.analyze_skill``).
* ``skill_evolve`` — Tier 3 evolution wrapper
  (``SkillEvolutionService.evolve_skill``).
* ``skill_resolve_ab`` — A/B test resolution wrapper
  (``SkillEvolutionService.check_ab_test_resolution``).
* ``skill_get_metrics`` — metrics retrieval wrapper
  (``SkillEvolutionService.get_skill_metrics``).
* ``skill_execute_capture`` — CAPTURED flow wrapper
  (``SkillEvolutionService.capture_skill``).
"""

import json
import logging
from typing import TYPE_CHECKING


from daemon.services.project_skill_source.model import is_pf_address
import daemon.services.skill_capture_observability as observability
from daemon.services.skill_evolution_service import EvolutionEditRejected
from daemon.services.skill_job_dispatcher import (
    SKILL_CAPTURE_KILL_SWITCH_ENV,
    SkillGenerationAllocationExhausted,
    SkillGenerationHelperMissing,
    _resolve_capture_enabled,
)

from ._schema_registry import tool
from ._tool_registry import register_tool_category

if TYPE_CHECKING:
    from daemon.manager import InstanceManager

logger = logging.getLogger(__name__)

CATEGORY_NAME = "Skill Evolution"
CATEGORY_DOC = """\
Internal tools for the skill-keeper agent to analyze, evolve, and
manage skill A/B tests. These tools are NOT for regular agents.

- skill_analyze — Tier 2 static analysis wrapper.
- skill_evolve — Tier 3 evolution wrapper.
- skill_resolve_ab — A/B test resolution wrapper.
- skill_get_metrics — Metrics retrieval wrapper.
- skill_execute_capture — CAPTURED flow wrapper.
"""

#: A14 (architect, MUST, 2026-10-31 — P7 hole closure): one-line
#: refusal for every id-accepting evolution surface handed a ``pf:``
#: address. The skill-keeper lane is currently OFF, but on
#: re-enable these tools would run evolution machinery against file
#: skills — exactly what P7 forbids. Mirrors the ``skill_fix`` tool
#: refusal (``daemon/tools/skill_tools.py``).
PF_REFUSAL_TEMPLATE = (
    "File-backed skills evolve via git PRs against `.agents/<ns>/skills/` — "
    "{action} does not apply to `pf:` addresses (P7)."
)


def _pf_refusal(action: str) -> str:
    return f"⛔ {PF_REFUSAL_TEMPLATE.format(action=action)}"


#: B2 (Phase-1 plan §6 B2, DS-14) — the honest refusal envelope the
#: inline Tier-3 path returns when the evolution lane is OFF. It has
#: the SAME SHAPE as the ``skill_fix`` refusal
#: (``daemon/tools/skill_tools.py``): it states that NO job was
#: created and that this message is the only record of the request.
#: It NEVER claims success — a fake success here would be a silent
#: admission of the very mutation the gate exists to refuse.
LANE_REFUSAL_TEMPLATE = (
    "⛔ NOT executed: the skill-evolution lane is disabled ({reason}). "
    "NO skill-keeper job was created and no skill was modified — "
    "this message is the only record of the request."
)


def _lane_refusal(reason: str) -> str:
    """Render the honest refusal envelope for a disabled evolution lane."""
    return LANE_REFUSAL_TEMPLATE.format(reason=reason)


def _evolution_lane_refusal_reason(manager) -> str | None:
    """Return why the Tier-3 lane is closed, or ``None`` when it is open.

    SINGLE RESOLUTION POINT (DS-14): the lane state is consulted
    through ``InstanceManager.is_skill_evolution_lane_enabled`` — the
    accessor the job dispatcher, the metric-scan fallback and the job
    processor's execution-time check all use. This function does NOT
    read the kill-switch itself: a second resolution path is how the
    switch semantics drift.

    FAIL-CLOSED (architecture-recommendation amendment #8, D1 F3
    posture): an ABSENT accessor or a RAISING probe REFUSES. A
    confinement control must fail in the refuse direction, never
    silently admit.

    Args:
        manager: The :class:`InstanceManager` instance (or any object
            exposing the accessor).

    Returns:
        ``None`` when the lane is enabled, else a human-readable
        refusal reason.
    """
    lane_probe = getattr(manager, "is_skill_evolution_lane_enabled", None)
    if not callable(lane_probe):
        return "lane state accessor absent (fail-closed)"
    try:
        if bool(lane_probe()):
            return None
    except Exception as probe_err:  # noqa: BLE001 — fail-closed on purpose
        return f"lane state probe failed ({probe_err}) (fail-closed)"
    return (
        "kill-switch ENSEMBLE_SKILL_EVOLUTION_ENABLED off / "
        "evolution_lane_enabled=False"
    )


async def _invoke_service(manager, service_name, method_name, *args, **kwargs):
    """Call a method on a manager-attached service.

    Looks up ``manager.<service_name>``; if absent, returns a
    "not yet connected" stub message. If the service exists but
    lacks the requested method, returns a "method not found"
    message. On any exception during the call, returns an
    ``ERROR: ...`` string. Never raises — the skill-keeper agent
    loop must always see a tool response.

    Args:
        manager: The :class:`InstanceManager` instance. May expose
            ``_skill_evolution_service`` (Phase 5) — if absent the
            helper returns the "not yet connected" stub message.
        service_name: Name of the manager attribute holding the
            service, e.g. ``"_skill_evolution_service"``.
        method_name: Name of the service method to invoke, e.g.
            ``"analyze_skill"`` or ``"evolve_skill"``.
        *args: Positional arguments forwarded to the service method.
        **kwargs: Keyword arguments forwarded to the service method.

    Returns:
        - The JSON-serialized result string on success.
        - A "⏳ <service_name> not yet initialized…" stub message
          when the service attribute is missing or ``None``.
        - A "⚠️ <service_name>.<method_name> not found." message
          when the service exists but lacks the method.
        - An ``ERROR: ...`` string when the service method raises.
    """
    service = getattr(manager, service_name, None)
    if service is None:
        # Echo a short hint back to the caller (truncated first
        # positional arg) so the agent loop can correlate the stub
        # with the operation that triggered it.
        hint = ""
        if args:
            try:
                hint = str(args[0])[:10]
            except Exception:
                hint = ""
        if hint:
            return (
                f"\u23f3 {service_name} not yet initialized. "
                f"(hint: {hint})"
            )
        return (
            f"\u23f3 {service_name} not yet initialized."
        )
    method = getattr(service, method_name, None)
    if method is None:
        return f"\u26a0\ufe0f {service_name}.{method_name} not found."
    try:
        result = method(*args, **kwargs)
        if hasattr(result, "__await__"):
            result = await result
        return json.dumps(result, default=str, indent=2)
    except EvolutionEditRejected as e:
        # F6 (2026-11-26): a REFUSED surgical evolution (every op
        # rejected, no description change) must reach the agent as
        # STRUCTURED data — not as free text inside an ERROR string.
        # The exception carries the per-op rejection reasons and its
        # own JSON-safe envelope (same edit-contract keys as a
        # success), so the caller can tell a COMPLETE evolution from a
        # PARTIAL one from a REFUSED one by the returned shape ALONE.
        # F6 follow-up (M2): the refusal is also LOGGED here at the TOOL
        # boundary, with the SAME house marker as the service-side line,
        # so a refused:/REFUSED-style count sees both halves. Log-only:
        # the structured envelope returned below is byte-for-byte the
        # same as before (payload is e.to_payload(), just bound once).
        payload = e.to_payload()
        logger.warning(
            "[SkillEvolution] surgical evolution REFUSED "
            "(reason=%s) skill=%s edits_rejected=%d",
            payload.get("reason", "no_applicable_edits"),
            args[0] if args else None,
            e.edits_rejected,
        )
        return json.dumps(payload, default=str, indent=2)
    except SkillGenerationAllocationExhausted as e:
        # Typed generation-allocation refusal: the corrective FIX
        # could not claim a generation slot after its bounded retry
        # (Part 1+2 of the 2026-12-03 fix). Before this branch the
        # exception fell through to the generic handler below and
        # reached the keeper as an ``ERROR: ... failed: <raw driver
        # text>`` string — unstructured, unnameable. Render
        # ``to_payload()`` instead: the stable ``reason`` token
        # (``generation_allocation_exhausted``) travels as DATA, and a
        # caller can branch on the returned shape ALONE.
        payload = e.to_payload()
        logger.warning(
            "[SkillEvolution] generation allocation EXHAUSTED "
            "(reason=%s) project=%s name=%s attempts=%d",
            payload.get("reason"),
            payload.get("project_id"),
            payload.get("name"),
            payload.get("attempts", 0),
        )
        return json.dumps(payload, default=str, indent=2)
    except SkillGenerationHelperMissing as e:
        # W2 (2026-12-03): typed fail-closed refusal — the repository
        # exposes no callable ``next_generation`` helper. Before this
        # branch the bare RuntimeError reached the generic handler
        # below and was flattened into an ``ERROR: ... failed: ...``
        # prose string. Render ``to_payload()`` instead: the stable
        # ``reason`` token (``generation_helper_missing``) travels as
        # DATA, consistent with the typed surface above. (The class is
        # ALSO a RuntimeError by house precedent — cannot continue ⇒
        # refuse as ``RuntimeError``; no external contract is claimed.)
        payload = e.to_payload()
        logger.warning(
            "[SkillEvolution] generation helper MISSING "
            "(reason=%s) project=%s name=%s",
            payload.get("reason"),
            payload.get("project_id"),
            payload.get("name"),
        )
        return json.dumps(payload, default=str, indent=2)
    except Exception as e:
        return f"ERROR: {service_name}.{method_name} failed: {e}"


def create_skill_evolution_tools(
    manager: "InstanceManager", current_instance_id: str
) -> list:
    """Create skill evolution tools for the skill-keeper agent.

    These are internal tools that wrap :class:`SkillEvolutionService`
    methods. The service is wired to the manager as
    ``_skill_evolution_service``; when absent the tools return a
    "not yet connected" stub message.

    Args:
        manager: The :class:`InstanceManager` instance. May expose
            ``_skill_evolution_service`` (Phase 5) — if absent the
            tools return a "not yet connected" message.
        current_instance_id: The ID of the calling instance. Captured
            in the closure for context logging; the tools themselves
            do not mutate state.

    Returns:
        List of 5 tool functions in this exact order:
        ``[skill_analyze, skill_evolve, skill_resolve_ab,
        skill_get_metrics, skill_execute_capture]``.
    """

    @register_tool_category("skill-evolution")
    @tool
    async def skill_analyze(skill_id: str) -> str:
        """Run Tier 2 static analysis on a skill.

        Delegates to ``SkillEvolutionService.analyze_skill(skill_id,
        reason="", stats=None)``. Tier 2 analysis inspects a skill's
        static shape (frontmatter schema, required vs optional fields,
        example block structure, references section, etc.) and the
        runtime stats (completion_rate, consecutive_failures, recent
        feedback) to decide whether the skill should evolve, and if so
        in what direction.
        """
        # A14 (P7): file-backed skills never enter evolution machinery.
        if is_pf_address(skill_id or ""):
            return _pf_refusal("skill_analyze")
        return await _invoke_service(
            manager,
            "_skill_evolution_service",
            "analyze_skill",
            skill_id,
            reason="",
            stats=None,
        )

    skill_analyze._full_doc_ = """\
Run Tier 2 static analysis on a skill.

Delegates to ``SkillEvolutionService.analyze_skill(skill_id,
reason="", stats=None)``. Tier 2 analysis inspects a skill's
static shape (frontmatter schema, required vs optional fields,
example block structure, references section, etc.) and the
runtime stats (completion_rate, consecutive_failures, recent
feedback) and asks the cheap LLM to classify the skill as
``FIX`` / ``DERIVED`` / ``CAPTURED`` / ``NONE`` with a one-line
``direction``.

Args:
    skill_id: Stable skill identifier (e.g. ``"skill-keeper"`` or
        the frontmatter ``id`` of an ``agents/<id>/skill.md`` file).

Returns:
    JSON document with ``should_evolve`` (bool), ``evolution_type``
    (``FIX`` | ``DERIVED`` | ``CAPTURED`` | ``NONE``), ``direction``
    (str), ``analysis_summary`` (str).

While the underlying :class:`SkillEvolutionService` is not yet
wired up, this tool returns the
``"⏳ Skill evolution service not yet initialized…"``
stub message instead of raising.
"""

    @register_tool_category("skill-evolution")
    @tool
    async def skill_evolve(
        skill_id: str,
        evolution_type: str,
        direction: str,
        corrective: bool = False,
    ) -> str:
        """Run a Tier 3 evolution pass on a skill.

        Delegates to ``SkillEvolutionService.evolve_skill(skill_id,
        evolution_type, direction)``. Dispatches on ``evolution_type``:
        ``FIX`` creates a tweaked copy and starts an A/B test vs the
        original; ``DERIVED`` creates a specialized sibling; ``CAPTURED``
        wraps ``direction`` + the skill into a task-details dict and
        runs the capture flow.

        D2a (2026-11-17): ``corrective=True`` (FIX only) is the
        SANCTIONED CORRECTIVE path for a verified-defective A/B pair
        member — fix-first-then-resolve (E-6). Without it, FIX on an
        ``ab_testing`` target is still refused.
        """
        # A14 (P7): file-backed skills never enter evolution machinery.
        if is_pf_address(skill_id or ""):
            return _pf_refusal("skill_evolve")

        # B2 (Phase-1 plan §6 B2, DS-14): the inline Tier-3 path is
        # gated on the SAME lane resolution point the job-level path
        # uses. Before this gate the keeper's allow-list made
        # ``skill-evolve`` a reachable inline mutation path while BOTH
        # kill-switches were OFF. With the lane OFF the tool returns
        # the honest refusal envelope and the service is never called.
        lane_reason = _evolution_lane_refusal_reason(manager)
        if lane_reason is not None:
            return _lane_refusal(lane_reason)

        return await _invoke_service(
            manager,
            "_skill_evolution_service",
            "evolve_skill",
            skill_id,
            evolution_type,
            direction,
            corrective=corrective,
        )

    skill_evolve._full_doc_ = """\
Run a Tier 3 evolution pass on a skill.

Delegates to ``SkillEvolutionService.evolve_skill(skill_id,
evolution_type, direction, corrective=...)``. Dispatches on
``evolution_type``:

* ``FIX`` — create a tweaked copy and start an A/B test vs the
  original (guarded against nested A/B tests). With
  ``corrective=True`` (FIX only) the SANCTIONED CORRECTIVE path runs:
  fix a verified-defective A/B pair member, then resolve the pair to
  its sibling (E-6).
* ``DERIVED`` — create a specialized sibling (new name,
  generation 0, lineage to the original).
* ``CAPTURED`` — wrap ``direction`` and the skill into a
  task-details dict and run the capture flow.

Args:
    skill_id: Stable skill identifier targeted for evolution.
    evolution_type: One of ``"FIX"`` / ``"DERIVED"`` /
        ``"CAPTURED"``.
    direction: Free-form human-readable direction the evolution
        should respect — e.g. ``"add explicit error-handling
        guidance"`` or ``"favor concise bullet lists over prose"``.
    corrective: FIX only (default ``False``). ``True`` runs the
        sanctioned corrective path on a verified-defective A/B pair
        member (requires the skill to carry a live ``ab_test_group``
        with a persisted pair row).

Returns:
    JSON document describing the outcome. On every EVOLUTION path
    (FIX / DERIVED / CAPTURED) the returned shape carries the EDIT
    CONTRACT keys — ``mode`` (``"surgical"`` / ``"full_regen"`` /
    ``"captured"``), ``edits_applied``, ``edits_rejected``,
    ``edit_rejections`` (list, always present) and ``partial_apply``
    (bool) — so a caller can tell a COMPLETE evolution from a PARTIAL
    one by the returned shape ALONE. A GUARD-SKIP envelope
    (``{"skipped": True, "reason": ..., "skill_id": ...}``) is
    distinguishable BY ITS SKIP SHAPE and does NOT carry the
    edit-contract keys. Path-specific keys:

    * ``FIX`` → ``new_skill_id`` / ``old_skill_id`` / ``ab_test_group``
      / ``skipped``.
    * ``DERIVED`` → ``new_skill_id`` / ``parent_ids`` / ``skipped``.
    * ``CAPTURED`` → ``new_skill_id`` / ``skipped`` (plus
      ``skip_reason`` when skipped); the edit-contract keys are
      NEUTRAL (``mode="captured"``, zero counts) — CAPTURED runs no
      edit pipeline.

    A REFUSED surgical evolution (every edit op rejected, no
    description change) returns a STRUCTURED refusal document —
    ``ok=false`` / ``reason="no_applicable_edits"`` / the per-op
    ``edit_rejections`` + ``error`` — never bare prose.

While the underlying service is not yet wired up, this tool
returns the stub message containing ``"⏳"``.
"""

    @register_tool_category("skill-evolution")
    @tool
    async def skill_resolve_ab(
        ab_test_group: str,
        basis: str = "",
        defective_arm_id: str = "",
        reason: str = "",
    ) -> str:
        """Resolve an in-flight skill A/B test group.

        Delegates to ``SkillEvolutionService.check_ab_test_resolution(
        ab_test_group)``. Inspects the persisted test row + per-variant
        stats and decides whether to resolve, extend, or wait for more
        data.

        D2/C2/C1 (2026-11-17): with ``basis="stalled"`` or
        ``basis="defective_arm"`` the call routes to the SANCTIONED
        resolver (``resolve_ab_test_sanctioned``) — the E-6 winner
        rule for zero-traffic stalled pairs, or the retirement of a
        VERIFIED-defective arm (``defective_arm_id`` + ``reason``
        required). Never fires on traffic-bearing pairs.
        """
        # B2 fix round 1 (D3): this path is a SECOND inline mutation
        # path and it was UNGATED. The reviewer drove it with the lane
        # OFF and it DEACTIVATED a live skill arm
        # (``{"resolved": true, "reason": "threshold_met"}`` →
        # ``_skill_repo.deactivate('a')``) — so the plan's §6 B2 premise
        # ("the ONE reachable mutation path") was FALSE. It now carries
        # the SAME gate, the SAME resolution point and the SAME truthful
        # refusal envelope as ``skill_evolve``.
        lane_reason = _evolution_lane_refusal_reason(manager)
        if lane_reason is not None:
            return _lane_refusal(lane_reason)

        if basis in ("stalled", "defective_arm"):
            kwargs = {}
            if defective_arm_id:
                kwargs["defective_arm_id"] = defective_arm_id
            if reason:
                kwargs["reason"] = reason
            else:
                return json.dumps(
                    {
                        "error": (
                            "sanctioned resolution (basis="
                            f"{basis!r}) requires a reason — "
                            "auditable provenance"
                        )
                    },
                    indent=2,
                )
            return await _invoke_service(
                manager,
                "_skill_evolution_service",
                "resolve_ab_test_sanctioned",
                ab_test_group,
                basis=basis,
                **kwargs,
            )

        return await _invoke_service(
            manager,
            "_skill_evolution_service",
            "check_ab_test_resolution",
            ab_test_group,
        )

    skill_resolve_ab._full_doc_ = """\
Resolve an in-flight skill A/B test group.

Delegates to ``SkillEvolutionService.check_ab_test_resolution(
ab_test_group)``. Closes out an A/B test, computes a winner (or
declares a tie), persists the decision, and returns a structured
summary. Decision tree:

1. **Not enough data** (``comparisons < ab_sample_size``) →
   keep collecting. ``reason='needs_more_data'``.
2. **Threshold met** (``difference >= ab_min_difference``) →
   resolve by raw completion rate. ``reason='threshold_met'``.
3. **Threshold missed + ``extension_count >= max_extensions``** →
   force-resolve by raw completion rate.
   ``reason='force_resolved_max_extensions'``.
4. **Threshold missed + extensions remaining** → bump
   ``extension_count`` via the repo. ``reason='extended'``.

FORCED RESOLVE (the admin/API path, not this tool): a forced
winner (``winner_id``) is REFUSED while ``comparisons <
ab_sample_size`` — the service raises ValueError (HTTP 400 at the
router). At/above sample size a forced winner is honoured
(``reason='forced_winner'``). This tool never forces a winner.

Args:
    ab_test_group: Stable identifier of the A/B test group to
        resolve — typically a slug like ``"prompt-style-2026-07"``
        or a UUID assigned when the test was created.

Returns:
    JSON document with ``resolved`` (bool), ``winner_id`` /
    ``loser_id`` (str | None), ``reason`` (str),
    ``extension_count`` (int).

While the underlying service is not yet wired up, this tool
returns the stub message containing ``"⏳"``. Once connected,
the returned payload is the resolution record (winner,
metrics snapshot, decision timestamp).
"""

    @register_tool_category("skill-evolution")
    @tool
    async def skill_get_metrics(skill_id: str) -> str:
        """Fetch runtime metrics for a skill.

        Delegates to ``SkillEvolutionService.get_skill_metrics(
        skill_id)``. Returns the skill row, usage stats, recent usage
        count, and any open A/B test cohort — a single convenience
        round-trip for the metrics / admin UI.
        """
        # A14 (P7): file-backed skills never enter evolution machinery.
        if is_pf_address(skill_id or ""):
            return _pf_refusal("skill_get_metrics")
        return await _invoke_service(
            manager,
            "_skill_evolution_service",
            "get_skill_metrics",
            skill_id,
        )

    skill_get_metrics._full_doc_ = """\
Fetch runtime metrics for a skill.

Delegates to ``SkillEvolutionService.get_skill_metrics(skill_id)``.
Returns the aggregated runtime metrics for ``skill_id`` —
invocation counts, success / failure rates, latency percentiles,
and any open A/B test cohorts — bundled into a single document
(skill row via ``Skill.to_dict()``, stats from
``SkillMetricsService.get_skill_stats``, usage record count, and
the persisted A/B test row when present).

Args:
    skill_id: Stable skill identifier whose metrics should be
        fetched.

Returns:
    JSON document with ``skill_id``, ``found`` (bool), and —
    when found — ``skill`` (via ``Skill.to_dict()``), ``stats``,
    ``usage_recent_count``, and ``ab_test``.

While the underlying service is not yet wired up, this tool
returns the stub message containing ``"⏳"``. Once connected,
the returned payload is a JSON metrics document.
"""

    @register_tool_category("skill-evolution")
    @tool
    async def skill_execute_capture(
        instance_id: str,
        task_message: str,
        iterations: int,
        duration_seconds: int,
    ) -> str:
        """Execute the CAPTURED flow for a task.

        Constructs a ``task_details`` dict from the tool arguments and
        delegates to ``SkillEvolutionService.capture_skill(
        current_instance_id, task_details)``. The capture flow
        validates that the task succeeded with sufficient complexity,
        then asks the LLM to distill it into a reusable skill body
        with ``lineage_origin='captured'``.

        Kill-switch contract: when
        ``ENSEMBLE_SKILL_CAPTURE_ENABLED`` is unset / empty / falsy
        (default OFF), the tool returns a JSON envelope with
        ``{"skipped": true, "reason": "...", "new_skill_id": null,
        "instance_id": ..., "kill_switch_env":
        "ENSEMBLE_SKILL_CAPTURE_ENABLED"}`` and does NOT invoke
        ``_skill_evolution_service.capture_skill``. This closes the
        known bypass path around ``check_and_capture`` — the tool
        has historically been able to trigger capture even when the
        post-execution eligibility gate would have refused it (the
        metrics-service path enforces more gates, but the tool path
        does not). When the kill-switch is ON (``=1``/``true``/etc.)
        the tool behavior is byte-identical to the pre-flag codebase.

        Quality gates (2026-09-17, skill 7ae063c4 class): even with
        the kill-switch ON, the service seam now rejects captures
        with a blank/whitespace ``task_message``, ``iterations <= 0``,
        a blank ``agent_id``, or a missing ``project_id`` — the
        originating instance's ``agent_id`` / ``project_id`` are
        resolved from the instance row and stamped into
        ``task_details`` (captures are project-scoped by default;
        global requires an explicit share action). A post-LLM content
        gate additionally rejects self-referential meta-skills,
        truncated descriptions, and un-parsed bodies. Refusals return
        the standard envelope with ``skipped: true`` and a
        machine-readable ``skip_reason``; nothing is inserted.
        """
        # ── Kill-switch gate ─────────────────────────────────────
        # Closes the bypass path around ``check_and_capture``: the
        # tool path historically skipped the metrics-service gates
        # and could trigger capture even when the post-execution
        # eligibility check would have refused it. We short-circuit
        # BEFORE constructing task_details / dispatching to the
        # service — the service records nothing, no job is enqueued,
        # no LLM is invoked.
        if not _resolve_capture_enabled():
            # Resolve originating agent_id from the instance row if available
            # (same instance-row read pattern as the post-gate block below).
            agent_id = None
            try:
                inst_repo = getattr(manager, "_instance_repository", None)
                if inst_repo is not None:
                    origin_row = inst_repo.get(instance_id)
                    if origin_row is not None:
                        agent_id = getattr(origin_row, "agent_id", None)
            except Exception:
                agent_id = None

            # C2 tools-lane seam (observability completion): count and record
            # the capture-lane-off ADMISSION refusal before building the envelope.
            # Never raises into the tool lane.
            # C3 (2026-11-17): mint the run id BEFORE the gate so the
            # refused-admission record never carries a silent
            # ``run_id=None`` (minted-before-the-gate contract, same as
            # the dispatcher's ``enqueue_capture``).
            try:
                observability.record_capture_lane_disabled_refusal(
                    agent_id=agent_id,
                    task_message=task_message,
                    prompt_source="skill_execute_capture",
                    run_id=observability.new_run_id(),
                )
            except Exception as exc:  # pragma: no cover — tool lane containment
                logger.warning(
                    "[SkillEvolution] capture-lane-off refusal record failed (%s: %s) — "
                    "the tool refusal is unaffected",
                    type(exc).__name__, exc,
                )

            envelope = {
                "skipped": True,
                "reason": (
                    f"skill capture disabled (env "
                    f"{SKILL_CAPTURE_KILL_SWITCH_ENV}=disabled); "
                    f"no skill_capture job will be enqueued and no "
                    f"record will be written"
                ),
                "new_skill_id": None,
                "instance_id": instance_id,
                "kill_switch_env": SKILL_CAPTURE_KILL_SWITCH_ENV,
            }
            return json.dumps(envelope, default=str, indent=2)

        # ``current_instance_id`` is captured in the closure; the
        # caller-supplied ``instance_id`` is forwarded into the
        # task_details dict for lineage/audit purposes.
        task_details = {
            "instance_id": instance_id,
            "task_message": task_message,
            "iterations": iterations,
            "duration_seconds": duration_seconds,
        }

        # Stamp ownership scope from the ORIGINATING instance row.
        # Historically this tool dropped ``agent_id`` / ``project_id``
        # from task_details, so every tool-driven capture landed
        # GLOBAL (project_id NULL) with BOTH dedup layers disarmed —
        # violating the project-scope-default decision (observed
        # 2026-09-17, skill 7ae063c4). The service-side P0 gate now
        # refuses scope-less captures, so a failed lookup here fails
        # CLOSED (skipped capture) rather than inserting a global
        # row. Same instance-row metadata read pattern as
        # ``daemon/tools/instance.py::_get_instance_project_id``.
        try:
            origin_row = manager._instance_repository.get(instance_id)
        except Exception as exc:
            logger.warning(
                "[SkillEvolution] skill_execute_capture could not read "
                f"instance row for {instance_id!r} ({exc!s}); leaving "
                "agent_id/project_id unset — the service P0 gate will "
                "refuse a scope-less capture."
            )
            origin_row = None
        if origin_row is not None:
            origin_agent_id = getattr(origin_row, "agent_id", None)
            origin_project_id = getattr(origin_row, "project_id", None)
            if origin_agent_id:
                task_details["agent_id"] = origin_agent_id
            if origin_project_id:
                task_details["project_id"] = origin_project_id
        return await _invoke_service(
            manager,
            "_skill_evolution_service",
            "capture_skill",
            current_instance_id,
            task_details,
        )

    skill_execute_capture._full_doc_ = """\
Execute the CAPTURED flow for a task.

Constructs a ``task_details`` dict from the tool arguments (plus
``agent_id`` / ``project_id`` resolved from the originating instance
row — captures are project-scoped by default) and delegates to
``SkillEvolutionService.capture_skill(
current_instance_id, task_details)``. The capture flow distills the
task into a reusable skill body with ``lineage_origin='captured'``.

Input gates (no LLM spend): blank ``task_message``, ``iterations <=
0``, blank ``agent_id``, or missing ``project_id`` →
``{"skipped": true, "skip_reason": ...}``, nothing inserted. A
post-LLM content gate likewise rejects self-referential meta-skills
(bodies describing the capture procedure itself), truncated
descriptions, and bodies containing literal escape sequences.

Args:
    instance_id: The originating instance ID (the agent that ran
        the task). Forwarded into the task_details dict for
        lineage/audit purposes; the closure-supplied
        ``current_instance_id`` is what is passed as the first
        argument to ``capture_skill``.
    task_message: Free-form description of the task to capture —
        natural-language intent that the LLM will distill into a
        reusable skill body. Blank/whitespace-only is rejected
        before any LLM call.
    iterations: Loop iterations the agent took on this task.
        ``<= 0`` is rejected before any LLM call.
    duration_seconds: Wall-clock runtime in seconds.

Returns:
    JSON document with ``new_skill_id`` and ``skipped`` (plus
    ``skip_reason`` on refusals).
"""

    return [
        skill_analyze,
        skill_evolve,
        skill_resolve_ab,
        skill_get_metrics,
        skill_execute_capture,
    ]