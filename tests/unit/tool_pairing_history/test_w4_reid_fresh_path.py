"""P2 unit suite — W4 fresh-path re-id at the commit boundary.

Lane: ``feature/tool-pairing-empty-id`` (P2's mutation rows M4, M4B, M5,
M22, M23, M37 — ``test-plan.md`` §2).

This file is NEW on purpose: ``test_full_history_heal.py`` and
``test_reid_empty_id.py`` (P1) stay byte-identical.

WHAT IS UNDER TEST
------------------
``daemon.tool_pairing_history.dedupe_incoming_tool_call_ids`` (the W4
producer guard, called at the agent-node commit boundary) and the
``graph.py:11736`` commit gate (F31) that admits it:

  * **F7(a)/T2.2** — a falsy (``""``/``None``) entry id on a FRESH
    response is re-id'd deterministically with the SAME provider-shaped
    scheme as the S1 pre-step: ``call_`` + 24 hex from
    ``sha256(f"{msg.id}|{ordinal}")``, ordinal counted across BOTH
    fields in wire order, anchored on the fresh response's ``.id``
    (a ``None`` message id gets a uuid4 only when a falsy entry
    exists); reassigned on the SAME ``AIMessage`` object; the entry
    never moves between fields (D9).
  * **F7(b)/T2.3** — kept ids join the collision set so a second
    same-id entry in ONE message becomes ``__dup{N}``.
  * **F7(c)/T2.4** — the sweep walks ``tool_calls`` AND
    ``invalid_tool_calls``.
  * **F7(d)/T2.4** — the early return admits a response whose only
    entries live in ``invalid_tool_calls`` (Shape A).
  * **F11/M37** — the re-id'd entry is written back to the SAME field
    it came from (today's code assigned ``tool_calls`` only).
  * **F31/M23** — the commit gate admits ``invalid_tool_calls``-only
    responses so a Shape-A fresh response is re-id'd at the commit
    boundary (not on a later dispatch). SW1 gates the relaxed term:
    with SW1 OFF the gate expression reduces to today's full line and
    the pre-existing duplicate re-id STAYS LIVE (M14 clause 4 pins the
    falsy pass-through under OFF).

Every gated leg sits behind SW1. The autouse fixture pins it ON; the
OFF legs flip the cached getter (the sanctioned switch-flip mechanism).

MUTATION NOTE (for P4): each test's docstring names the guard it pins
and what its mutation row must produce.
"""

from __future__ import annotations

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from daemon.tool_pairing_history import (
    _synthetic_tc_id,
    dedupe_incoming_tool_call_ids,
)


# ---------------------------------------------------------------------------
# Helpers / fixtures
# ---------------------------------------------------------------------------


def _tc(tc_id: str, name: str = "tool") -> dict:
    """Well-formed langchain_core tool-call entry shape."""
    return {"id": tc_id, "name": name, "args": {"x": 1}, "type": "tool_call"}


def _itc(tc_id, name: str = "tool") -> dict:
    """Malformed (invalid) tool-call entry shape."""
    return {
        "id": tc_id,
        "name": name,
        "args": "{not json",
        "type": "invalid_tool_call",
    }


@pytest.fixture(autouse=True)
def sw1_on(monkeypatch):
    """Pin SW1 ON for every test (the shipped default)."""
    import daemon.config as config_module

    monkeypatch.setattr(
        config_module,
        "get_tool_pairing_reid_empty_ids_enabled",
        lambda: True,
    )


def _sw1_off(monkeypatch):
    """Flip SW1 OFF through the cached getter (the sanctioned mechanism)."""
    import daemon.config as config_module

    monkeypatch.setattr(
        config_module,
        "get_tool_pairing_reid_empty_ids_enabled",
        lambda: False,
    )


# ---------------------------------------------------------------------------
# M4 / M4B — the falsy re-id on a fresh response, either field
# ---------------------------------------------------------------------------


class TestW4FalsyReidFreshResponse:
    """M4 / M4B — the falsy branch (``:949-954`` at HEAD) re-ids instead
    of passing through, in EITHER field, on the SAME object.

    Mutations: M4 (restore the pass-through) ⇒ RED "Entry keeps ``""``";
    M4B (restrict the sweep to ``tool_calls``) ⇒ RED "Invalid-field entry
    keeps its falsy id".
    """

    def test_w4_reids_empty_id_in_fresh_response(self):
        fresh = AIMessage(content="", id="fresh-1", tool_calls=[_tc("")])
        out, count = dedupe_incoming_tool_call_ids(fresh, [])
        assert count == 1
        assert out is fresh  # SAME object (D9 — never model_copy)
        assert fresh.tool_calls[0]["id"] == _synthetic_tc_id("fresh-1", 0)
        # Field preserved: the entry stayed in ``tool_calls`` and the
        # OTHER field is untouched.
        assert fresh.tool_calls[0]["name"] == "tool"
        assert fresh.tool_calls[0]["args"] == {"x": 1}
        assert fresh.invalid_tool_calls == []

    def test_w4_reids_empty_id_in_invalid_tool_calls(self):
        fresh = AIMessage(
            content="",
            id="fresh-inv",
            tool_calls=[],
            invalid_tool_calls=[_itc("")],
        )
        out, count = dedupe_incoming_tool_call_ids(fresh, [])
        assert count == 1
        assert out is fresh
        # The INVALID-field entry was re-id'd (F7(c) sweep extension).
        assert fresh.invalid_tool_calls[0]["id"] == _synthetic_tc_id(
            "fresh-inv", 0
        )
        # Field preserved: nothing moved into ``tool_calls``.
        assert fresh.tool_calls == []

    def test_w4_mint_is_deterministic_and_collision_free(self):
        """The SAME (msg.id, ordinal) re-derives the SAME id, and the mint
        avoids a committed collision by bumping the salt deterministically."""
        committed = [
            HumanMessage(content="hi"),
            ToolMessage(
                content="prior", tool_call_id=_synthetic_tc_id("fresh-c", 0)
            ),
        ]
        fresh = AIMessage(content="", id="fresh-c", tool_calls=[_tc("")])
        _, count = dedupe_incoming_tool_call_ids(fresh, committed)
        assert count == 1
        # salt=0 collides with the committed answer's carried id ⇒ the
        # deterministic bump landed on salt=1.
        assert fresh.tool_calls[0]["id"] == _synthetic_tc_id("fresh-c", 0, salt=1)

    def test_w4_none_message_id_gets_uuid4_only_when_falsy_present(self):
        """The uuid4 mint is confined to the falsy-entry branch: a healthy
        ``None``-id response never acquires an id (A-M5)."""
        healthy = AIMessage(content="just text", id=None, tool_calls=[_tc("call_ok")])
        _, count = dedupe_incoming_tool_call_ids(healthy, [])
        assert count == 0
        assert healthy.id is None

        phantom = AIMessage(content="", id=None, tool_calls=[_tc("")])
        _, count2 = dedupe_incoming_tool_call_ids(phantom, [])
        assert count2 == 1
        import uuid as _uuid

        _uuid.UUID(phantom.id)  # a valid uuid4 was minted
        assert phantom.tool_calls[0]["id"] == _synthetic_tc_id(phantom.id, 0)


# ---------------------------------------------------------------------------
# M5 — the kept-id hole (within-message duplicate ids)
# ---------------------------------------------------------------------------


class TestW4KeptIdHole:
    """M5 — kept ids join ``existing_ids`` so the SECOND same-id entry in
    ONE message becomes ``__dup1`` instead of passing through.

    Mutation: M5 (revert the ``existing_ids.add``) ⇒ RED "Both entries
    keep ``call_x``".
    """

    def test_w4_dedupes_within_message_duplicate_ids(self):
        fresh = AIMessage(
            content="", id="fresh-dup", tool_calls=[_tc("call_x"), _tc("call_x")]
        )
        _, count = dedupe_incoming_tool_call_ids(fresh, [])
        ids = [tc["id"] for tc in fresh.tool_calls]
        assert ids == ["call_x", "call_x__dup1"]
        assert count == 1

    def test_w4_duplicate_branch_still_fires_for_committed_ids(self):
        """The pre-existing duplicate guard (an id already answered in the
        committed history) is unchanged: ``__dup{N}`` naming, ungated."""
        from langchain_core.messages import ToolMessage

        committed = [
            ToolMessage(content="done", tool_call_id="call_x", id="tm-x")
        ]
        fresh = AIMessage(
            content="", id="fresh-regen", tool_calls=[_tc("call_x")]
        )
        _, count = dedupe_incoming_tool_call_ids(fresh, committed)
        assert count == 1
        assert fresh.tool_calls[0]["id"] == "call_x__dup1"


# ---------------------------------------------------------------------------
# M22 — the early return admits an invalid-only response (B1)
# ---------------------------------------------------------------------------


class TestW4EarlyReturn:
    """M22 — with SW1 ON a response whose ONLY entries live in
    ``invalid_tool_calls`` (Shape A) reaches the sweep body; with SW1 OFF
    today's ``tool_calls``-only early return stands.

    Mutation: M22 (restore the ``tool_calls``-only early return) ⇒ RED
    "Shape A never reaches the body".
    """

    def test_w4_early_return_admits_invalid_only_response(self):
        fresh = AIMessage(
            content="",
            id="fresh-shape-a",
            tool_calls=[],
            invalid_tool_calls=[_itc("")],
        )
        _, count = dedupe_incoming_tool_call_ids(fresh, [])
        assert count == 1
        assert fresh.invalid_tool_calls[0]["id"] == _synthetic_tc_id(
            "fresh-shape-a", 0
        )

    def test_w4_early_return_still_fires_on_fully_empty_response(self):
        fresh = AIMessage(content="", id="fresh-empty")
        _, count = dedupe_incoming_tool_call_ids(fresh, [])
        assert count == 0
        assert fresh.tool_calls == []
        assert fresh.invalid_tool_calls == []

    def test_w4_off_early_return_keeps_today_behaviour(self, monkeypatch):
        _sw1_off(monkeypatch)
        fresh = AIMessage(
            content="",
            id="fresh-off-a",
            tool_calls=[],
            invalid_tool_calls=[_itc("")],
        )
        _, count = dedupe_incoming_tool_call_ids(fresh, [])
        # OFF: today's early return — a Shape-A response never reaches
        # the body and its falsy id ships unchanged (M14 clause 4).
        assert count == 0
        assert fresh.invalid_tool_calls[0]["id"] == ""


# ---------------------------------------------------------------------------
# M37 — the SAME-FIELD write-back (F11)
# ---------------------------------------------------------------------------


class TestW4SameFieldWriteBack:
    """M37 — each re-id'd entry is written back to the field it came
    from; today's code assigned ``.tool_calls`` only, so an entry re-id'd
    in ``invalid_tool_calls`` would never reach the wire.

    Mutation: M37 (write the re-id'd entry back to a field OTHER than the
    one it came from) ⇒ RED "The ``invalid_tool_calls`` entry is re-id'd
    but never written back ⇒ the falsy id still ships".
    """

    def test_w4_writes_back_to_the_same_field(self):
        fresh = AIMessage(
            content="",
            id="fresh-wb",
            tool_calls=[_tc("")],
            invalid_tool_calls=[_itc("")],
        )
        _, count = dedupe_incoming_tool_call_ids(fresh, [])
        assert count == 2
        # ordinal 0 = the tool_calls entry; ordinal 1 = the invalid entry
        # (combined wire order — the SAME convention as the S1 pre-step).
        assert fresh.tool_calls[0]["id"] == _synthetic_tc_id("fresh-wb", 0)
        assert fresh.invalid_tool_calls[0]["id"] == _synthetic_tc_id(
            "fresh-wb", 1
        )

    def test_w4_invalid_only_write_back_reaches_the_wire_field(self):
        fresh = AIMessage(
            content="",
            id="fresh-wb-inv",
            tool_calls=[],
            invalid_tool_calls=[_itc(""), _itc("")],
        )
        _, count = dedupe_incoming_tool_call_ids(fresh, [])
        assert count == 2
        assert fresh.invalid_tool_calls[0]["id"] == _synthetic_tc_id(
            "fresh-wb-inv", 0
        )
        assert fresh.invalid_tool_calls[1]["id"] == _synthetic_tc_id(
            "fresh-wb-inv", 1
        )
        assert fresh.tool_calls == []


# ---------------------------------------------------------------------------
# OFF-state contract — the duplicate guard stays live, falsy passes through
# ---------------------------------------------------------------------------


class TestW4OffState:
    """With SW1 OFF the gated branches are inert (M14 clause 4) while the
    PRE-EXISTING duplicate re-id stays live — which is exactly why the
    F31 gate gates the relaxed term rather than the whole gate."""

    def test_sw1_off_falsy_passthrough_and_duplicate_guard_live(
        self, monkeypatch
    ):
        _sw1_off(monkeypatch)
        falsy = AIMessage(content="", id="off-falsy", tool_calls=[_tc("")])
        _, count_falsy = dedupe_incoming_tool_call_ids(falsy, [])
        assert count_falsy == 0
        assert falsy.tool_calls[0]["id"] == ""

        from langchain_core.messages import ToolMessage

        committed = [
            ToolMessage(content="done", tool_call_id="call_x", id="tm-x")
        ]
        regen = AIMessage(content="", id="off-dup", tool_calls=[_tc("call_x")])
        _, count_dup = dedupe_incoming_tool_call_ids(regen, committed)
        assert count_dup == 1
        assert regen.tool_calls[0]["id"] == "call_x__dup1"

    def test_w4_off_invalid_field_untouched(self, monkeypatch):
        """W1 pin — with SW1 OFF the sweep is the BASE ``tool_calls``-only
        walk: an ``invalid_tool_calls`` entry whose id is ALREADY COMMITTED
        ships UNCHANGED (no ``__dup{N}`` rename, no write-back, count 0).
        The invalid-field sweep extension is SW1-gated (§6.1 row F7(c)
        claims gated); today the rename + same-field write-back run under
        SW1=0 — an undisclosed OFF deviation this pin closes.

        Mutation M47 (drop the SW1 gate on the invalid-field branch) ⇒
        RED: the committed invalid-field id is renamed ``__dup1`` and
        ``reid_count != 0`` with the switch OFF.
        """
        _sw1_off(monkeypatch)
        committed = [
            ToolMessage(content="done", tool_call_id="call_x", id="tm-x")
        ]
        fresh = AIMessage(
            content="",
            id="off-inv-field",
            tool_calls=[_tc("call_ok")],
            invalid_tool_calls=[_itc("call_x")],
        )
        _, count = dedupe_incoming_tool_call_ids(fresh, committed)
        # OFF: the invalid field is not walked at all — no rename, no
        # write-back, nothing counted.
        assert count == 0
        assert fresh.invalid_tool_calls[0]["id"] == "call_x"
        assert fresh.tool_calls[0]["id"] == "call_ok"


# ---------------------------------------------------------------------------
# W4 (warning) — the fresh path writes the D3 marker
# ---------------------------------------------------------------------------


class TestW4FreshPathD3Marker:
    """W4 — ``dedupe_incoming_tool_call_ids`` records the FINAL minted ids
    on the D3 forensic marker (``additional_kwargs["tool_pairing_reid"]``)
    after a successful same-field write-back. Without the write, a
    fresh-path synthetic is invisible to the next pass's provenance read
    (``_read_reid_marker_ids``) and the cross-pass move-not-mint (D39)
    cannot see it — a fresh-path synthetic loses provenance.

    Mutation M48 (drop the marker write) ⇒ RED: the fresh-path synthetic
    carries no ``tool_pairing_reid`` provenance (``[] != [minted ids]``).
    """

    def test_w4_fresh_path_writes_d3_marker_with_final_ids(self):
        from daemon.tool_pairing_history import (
            TOOL_PAIRING_REID_MARKER,
            _read_reid_marker_ids,
        )

        fresh = AIMessage(
            content="",
            id="fresh-marker",
            tool_calls=[_tc("")],
            invalid_tool_calls=[_itc("")],
        )
        _, count = dedupe_incoming_tool_call_ids(fresh, [])
        assert count == 2
        expected = [
            _synthetic_tc_id("fresh-marker", 0),
            _synthetic_tc_id("fresh-marker", 1),
        ]
        assert _read_reid_marker_ids(fresh) == expected
        assert fresh.additional_kwargs[TOOL_PAIRING_REID_MARKER] == expected

    def test_w4_marker_records_the_post_salt_final_ids(self):
        """The marker records the FINAL (post-salt) minted ids — the same
        id the entry actually carries on the wire."""
        from daemon.tool_pairing_history import _read_reid_marker_ids

        committed = [
            ToolMessage(
                content="prior", tool_call_id=_synthetic_tc_id("fresh-s", 0)
            )
        ]
        fresh = AIMessage(content="", id="fresh-s", tool_calls=[_tc("")])
        _, count = dedupe_incoming_tool_call_ids(fresh, committed)
        assert count == 1
        assert fresh.tool_calls[0]["id"] == _synthetic_tc_id("fresh-s", 0, salt=1)
        assert _read_reid_marker_ids(fresh) == [
            _synthetic_tc_id("fresh-s", 0, salt=1)
        ]

    def test_w4_no_marker_when_nothing_minted(self):
        from daemon.tool_pairing_history import TOOL_PAIRING_REID_MARKER

        healthy = AIMessage(
            content="", id="fresh-healthy", tool_calls=[_tc("call_ok")]
        )
        _, count = dedupe_incoming_tool_call_ids(healthy, [])
        assert count == 0
        assert TOOL_PAIRING_REID_MARKER not in healthy.additional_kwargs


# ---------------------------------------------------------------------------
# M23 — the commit gate admits an invalid-only response (B1, graph.py:11736)
# ---------------------------------------------------------------------------


class TestCommitGateAdmitsInvalidOnly:
    """M23 — F31: ``graph.py:11736`` admits ``tool_calls or
    invalid_tool_calls`` so a Shape-A fresh response is re-id'd AT the
    commit boundary (first dispatch), not on a later one. The
    ``isinstance`` guard is NOT relaxed. With SW1 OFF the gate expression
    reduces to today's full line.

    Mutation: M23 (restore the HEAD gate — undo the relaxation) ⇒ RED
    "A Shape-A response is not re-id'd at the commit boundary".
    """

    @pytest.mark.asyncio
    async def test_commit_gate_admits_invalid_only_response(self):
        from unittest.mock import MagicMock

        from daemon.graph import create_agent_node

        shape_a = AIMessage(
            content="I tried to call a tool",
            id="resp-shape-a",
            tool_calls=[],
            invalid_tool_calls=[_itc("")],
        )
        fake = MagicMock()
        fake.invoke = MagicMock(return_value=shape_a)
        config = {"configurable": {"thread_id": "test-m23-gate"}}
        node = create_agent_node(
            fake,
            system_prompt="You are helpful.",
            compactor=None,
            graph_ref=[None],
            config=config,
            llm_config={"model": "gpt-4o"},
        )
        result = await node({"messages": [HumanMessage(content="hi")]})
        emitted = result["messages"][-1]
        # The response was re-id'd at the commit boundary — FIRST dispatch.
        assert emitted.invalid_tool_calls[0]["id"] == _synthetic_tc_id(
            "resp-shape-a", 0
        )

    @pytest.mark.asyncio
    async def test_commit_gate_off_keeps_today_gate(self, monkeypatch):
        """SW1 OFF ⇒ the gate expression is literally today's full line:
        the Shape-A response is NOT admitted and ships its falsy id."""
        from unittest.mock import MagicMock

        from daemon.graph import create_agent_node

        _sw1_off(monkeypatch)
        shape_a = AIMessage(
            content="I tried to call a tool",
            id="resp-shape-a-off",
            tool_calls=[],
            invalid_tool_calls=[_itc("")],
        )
        fake = MagicMock()
        fake.invoke = MagicMock(return_value=shape_a)
        config = {"configurable": {"thread_id": "test-m23-gate-off"}}
        node = create_agent_node(
            fake,
            system_prompt="You are helpful.",
            compactor=None,
            graph_ref=[None],
            config=config,
            llm_config={"model": "gpt-4o"},
        )
        result = await node({"messages": [HumanMessage(content="hi")]})
        emitted = result["messages"][-1]
        assert emitted.invalid_tool_calls[0]["id"] == ""
