"""The ari metrics-read GRANT discriminator — the resolved surface, end to end.

The grant (2027-01-01, op-instruments release cut, module B) widens the
``metrics-read`` audience from the R8 ops trio to include ``ari``. This
module is the SHARPENED acceptance the commission demanded: "resolved" is
NOT "working".

It proves BOTH layers on BOTH sides, through the REAL surfaces:

POSITIVE (the real discriminator — a real answer, not a substrate refusal):

* a FRESHLY SPAWNED ``ari`` — the REAL ``create_instance_tools`` build over
  the REAL ``agents/ari/meta.json`` allow list, filtered by the REAL
  ``_apply_tool_filter`` — RESOLVES the three ``metrics-read`` tools
  (layer 1: the category allow-list entry admits the caller), and
* the tool CALL returns a REAL PAYLOAD of metric data from a FIXTURE
  provider mounted as the manager's ``metrics_query_provider`` —
  ``read_status.registry_read_ok is True`` and the fixture family is in
  the answer.  A ``metrics-unavailable`` refusal would prove only that the
  gate ADMITTED the caller (an unmounted provider); this module refuses
  that weaker proxy as sole positive evidence.

NEGATIVE, PER LAYER (both layers stay LOAD-BEARING):

* (i) CATEGORY LAYER — an agent OUTSIDE the set (``coder``) does not even
  RESOLVE the tools: the names are absent from its resolved spawn surface
  and ``## Metrics`` is absent from its rendered tools doc;
* (ii) IN-BODY LAYER — that SAME agent, when the tool is HANDED to it
  anyway (the LITERAL-TOOL-NAME bypass), is still refused, the refusal
  token is the AUTHORIZATION token (``not-authorized``) — asserted BY
  TOKEN — and it is DISTINGUISHABLE from the substrate refusal
  (``metrics-unavailable`` is NOT in the body): the provider is never
  read, so the in-body layer is provably not decorative.

HOUSE KNOWLEDGE (recorded, not re-derived): the in-body ``agent_id`` gate
is the SECOND, UNBYPASSABLE gate — ``.agents/approver/metrics-agent-tools-tracking.md:60``
("two unbypassable gates (category + in-body agent_id)") and POK slug
``privileged-category-body-gate-second-layer`` (tester, 2026-12-22).

SAFETY FENCE: no HOME-derived or live-shaped path is ever resolved by
this file — every read is a repo-relative source read or an in-memory
fixture.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest

from daemon.tools.metrics_read import (
    TOKEN_NOT_AUTHORIZED,
    TOKEN_UNAVAILABLE,
    create_metrics_read_tools,
)

REPO_ROOT = Path(__file__).resolve().parents[3]

METRICS_TOOL_NAMES: frozenset[str] = frozenset({
    "metrics_families",
    "metrics_snapshot",
    "metrics_history",
})

#: The genuinely-outside agent for the negative legs.  It must NOT be in
#: the granted audience — ``coder`` is a bench agent that carries neither
#: the category nor the body-gate membership.
OUTSIDE_AGENT = "coder"


# ── the fixture substrate ──────────────────────────────────────────────────


class FixtureProvider:
    """A duck-typed ``metrics_query_provider`` that ANSWERS with data.

    The same shape the tool bodies read per call: ``families()`` /
    ``snapshot(...)`` / ``history(...)``.  It RECORDS every read so the
    negative legs can prove a refusal never touched the substrate.
    """

    def __init__(self) -> None:
        self.reads: list[str] = []
        self.registry_read_ok = True

    def families(self) -> list[dict[str, Any]]:
        self.reads.append("families")
        return [
            {
                "id": "job_queue",
                "role": "stat",
                "source_idiom": "registry",
                "durability": "process",
                "live_series_count": 1,
                "cardinality_contribution": 1,
                "availability": {"state": "live"},
                "names": [
                    {
                        "name": "ensemble_job_queue_depth",
                        "kind": "gauge",
                        "cardinality_class": "none",
                        "labels": None,
                        "monotonic": False,
                        "chart_role": "line",
                        "buckets": None,
                        "help": "the job queue depth",
                    }
                ],
            }
        ]

    def snapshot(self, *, family=None, name_prefix=None) -> list[dict[str, Any]]:
        self.reads.append("snapshot")
        return [
            {
                "name": "ensemble_job_queue_depth",
                "family": "job_queue",
                "value": 3,
                "labels": None,
            }
        ]

    def history(self, **kwargs) -> list[dict[str, Any]]:
        self.reads.append("history")
        return []


def _spawn_manager(provider: Any) -> MagicMock:
    """The manager handle the spawn path hands the factories.

    The house double (``test_ari_user_ruling_allow_sets._manager``): a
    plain ``MagicMock`` satisfies the factory's read-only attribute
    pokes, with TWO deliberate real attributes — the mounted
    ``metrics_query_provider`` (the FIXTURE substrate) and the two
    ``None`` service handles the factory probes.
    """
    manager = MagicMock(name="InstanceManager")
    manager.config.daemon.port = 0
    manager.config.llm.allowed_models = []
    manager._secret_service = None
    manager._instance_repository = None
    manager.metrics_query_provider = provider
    return manager


@pytest.fixture(autouse=True)
async def _bind_the_offload_seam_to_this_loop():
    """Bind the off-loop seam to THIS test's event loop.

    The metrics bodies off-load via ``db_offload``; the seam captures its
    loop ONCE, so every async test re-binds it (the house pattern from
    the tool pack).
    """
    from daemon.services import db_offload

    db_offload.configure(loop=asyncio.get_running_loop())
    yield


def _spawn_resolved_tools(agent_id: str, provider: Any) -> dict[str, Any]:
    """The REAL spawn path: build → filter → the agent's resolved surface."""
    from daemon.tools.instance import _apply_tool_filter, create_instance_tools

    manager = _spawn_manager(provider)
    tools = create_instance_tools(manager, f"inst-{agent_id}", agent_id)
    resolved = _apply_tool_filter(tools, agent_id)
    return {getattr(t, "name", "?"): t for t in resolved}


# ── POSITIVE: the freshly spawned ari gets REAL answers ───────────────────


class TestTheGrantedAriResolvedSurface:
    def test_a_freshly_spawned_ari_resolves_all_three_metrics_tools(self) -> None:
        """LAYER 1 POSITIVE — the category allow-list entry admits ari.

        The REAL meta.json allow list, the REAL factory build and the
        REAL privileged-strip filter: the three ``metrics-read`` tool
        names are IN the freshly spawned ari's resolved surface.
        """
        provider = FixtureProvider()
        resolved = _spawn_resolved_tools("ari", provider)
        for tool_name in sorted(METRICS_TOOL_NAMES):
            assert tool_name in resolved, (
                f"a freshly spawned ari must resolve {tool_name} — the "
                "metrics-read allow entry admits it (layer 1)"
            )

    async def test_the_spawned_ari_call_returns_real_metric_data(self) -> None:
        """THE REAL DISCRIMINATOR — a real payload, not a refusal.

        ``resolved`` is NOT ``working``: the spawned ari INVOKES the tool
        against the mounted FIXTURE provider and gets REAL metric data
        (``registry_read_ok is True`` + the fixture family in the
        answer).  The substrate refusal (``metrics-unavailable``) would
        prove only admission; this leg proves an ANSWER.
        """
        provider = FixtureProvider()
        resolved = _spawn_resolved_tools("ari", provider)
        raw = await resolved["metrics_families"].ainvoke({})
        assert TOKEN_UNAVAILABLE not in raw, (
            "the substrate refusal is NOT a real answer — the fixture "
            "provider is mounted, so ari must get data, not a refusal"
        )
        payload = json.loads(raw)
        assert payload["tool"] == "metrics_families"
        assert payload["matched_count"] == 1
        assert payload["returned_count"] == 1
        assert payload["families"][0]["id"] == "job_queue", (
            "the REAL fixture family must be in the answer — this is "
            "metric data, not an envelope about missing data"
        )
        assert payload["read_status"]["registry_read_ok"] is True

    async def test_the_spawned_ari_snapshot_returns_real_values(self) -> None:
        """The SECOND tool answers with data too — the snapshot leg."""
        provider = FixtureProvider()
        resolved = _spawn_resolved_tools("ari", provider)
        raw = await resolved["metrics_snapshot"].ainvoke({})
        assert TOKEN_UNAVAILABLE not in raw
        payload = json.loads(raw)
        assert payload["tool"] == "metrics_snapshot"
        assert payload["series"][0]["name"] == "ensemble_job_queue_depth"
        assert payload["series"][0]["value"] == 3


# ── NEGATIVE (i): the category layer keeps outsiders blind ────────────────


class TestTheCategoryLayerKeepsOutsidersBlind:
    def test_an_agent_outside_the_set_does_not_resolve_the_tools(self) -> None:
        """LAYER 1 NEGATIVE — a genuinely outside agent resolves NONE of
        the three through the REAL spawn path (the privileged
        default-deny strip + the missing allow entry)."""
        provider = FixtureProvider()
        resolved = _spawn_resolved_tools(OUTSIDE_AGENT, provider)
        for tool_name in sorted(METRICS_TOOL_NAMES):
            assert tool_name not in resolved, (
                f"{OUTSIDE_AGENT} does not hold metrics-read — the tools "
                "must not even RESOLVE for it (layer 1)"
            )

    def test_the_outside_agent_tools_doc_carries_no_metrics_section(self) -> None:
        """LAYER 1 NEGATIVE, doc surface — the rendered tools doc is
        blind too: no ``## Metrics`` section for the outside agent."""
        from daemon.loader import load_tools_doc_for_agent

        doc = load_tools_doc_for_agent(OUTSIDE_AGENT)
        assert "## Metrics" not in doc
        for tool_name in sorted(METRICS_TOOL_NAMES):
            assert tool_name not in doc


# ── NEGATIVE (ii): the in-body gate is load-bearing, not decorative ───────


class TestTheBodyGateRefusesTheHandedTool:
    async def test_the_handed_tool_is_refused_by_token_not_by_crash(self) -> None:
        """LAYER 2 NEGATIVE — the LITERAL-TOOL-NAME bypass hands the tool
        to the outside agent anyway; the BODY GATE still refuses it, and
        the refusal is the AUTHORIZATION token (``not-authorized``),
        asserted BY TOKEN and DISTINGUISHABLE from the substrate refusal
        (``metrics-unavailable`` is absent — the provider is never read)."""
        provider = FixtureProvider()
        tools = create_metrics_read_tools(
            _spawn_manager(provider),
            current_instance_id="",
            agent_id=OUTSIDE_AGENT,
            agent_tag=None,
        )
        by_name = {getattr(t, "name", ""): t for t in tools}
        raw = await by_name["metrics_families"].ainvoke({})
        assert TOKEN_NOT_AUTHORIZED in raw, (
            "the in-body gate must refuse a non-holder even when the tool "
            "is handed to them — the token must be the AUTHORIZATION "
            "refusal, not the substrate refusal"
        )
        assert TOKEN_UNAVAILABLE not in raw, (
            "the substrate refusal must be DISTINGUISHABLE: an "
            "unauthorized caller must never learn whether the substrate "
            "is mounted (the D-SCOPE-4 ordering)"
        )
        assert provider.reads == [], (
            "a refusal never touches the provider — the gate fired before "
            "any substrate read"
        )

    async def test_ari_passes_the_body_gate_and_reads_the_substrate(
        self,
    ) -> None:
        """The SAME in-body gate ADMITS ari — the grant moved BOTH layers
        together, so the two spellings of the audience stay ONE set."""
        provider = FixtureProvider()
        tools = create_metrics_read_tools(
            _spawn_manager(provider),
            current_instance_id="",
            agent_id="ari",
            agent_tag=None,
        )
        by_name = {getattr(t, "name", ""): t for t in tools}
        raw = await by_name["metrics_families"].ainvoke({})
        assert TOKEN_NOT_AUTHORIZED not in raw
        payload = json.loads(raw)
        assert payload["families"][0]["id"] == "job_queue"
        assert "families" in provider.reads, (
            "ari must pass the body gate AND reach the substrate — the "
            "in-body gate admits the granted agent"
        )
