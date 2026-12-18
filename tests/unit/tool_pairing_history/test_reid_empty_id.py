"""P1 unit suite — empty ``tool_call`` id hardening (S1 + L1/L1b + gated H2).

Lane: ``feature/tool-pairing-empty-id`` (P1's mutation rows M1, M1b, M2, M3,
M3B, M6, M14, M15, M19, M20, M21, M32, M33, M34, M38, M40, M41, M42, M43,
M44, M45 — ``test-plan.md`` §2).

This file is NEW on purpose: ``test_full_history_heal.py`` and
``test_tool_pairing_original_symptom.py`` stay byte-identical (T-16 corpus).

WHAT IS UNDER TEST
------------------
An empty (``""``/``None``) provider-declared ``tool_call`` id is a REAL wire
declaration that today is invisible to the pairing machinery: the extractor
skips it (truthiness contract), the probe therefore reports CLEAN on a
phantom-only history, and the gateway 2013-rejects because the call has no
answer. P1 makes the machinery SEE it and give it a provider-shaped,
deterministic, answerable identity:

  * ``_iter_falsy_id_entries`` — the visibility primitive (companion to the
    UNCHANGED ``_tc_id_from_entry``);
  * probe legs **L1** (falsy id in ``tool_calls`` OR ``invalid_tool_calls``)
    and **L1b** (any ``ToolMessage`` with a falsy ``tool_call_id``);
  * the **S1 pre-step** inside ``validate_and_heal_messages``: mint
    ``call_`` + 24 hex from ``sha256(f"{msg.id}|{ordinal}")``, assign on the
    SAME ``AIMessage`` object (never ``model_copy``), never move an entry
    between fields, record the FINAL ids in the D3 forensic marker
    ``additional_kwargs["tool_pairing_reid"]``;
  * ordered answer resolution: (i) pair an adjacent real ``ToolMessage``
    carrying a falsy ``tool_call_id``, (ii) MOVE an existing answer found
    anywhere (move-not-mint, ACROSS passes via the marker), (iii) else the
    existing missing-computation mints the ``partner-synth`` stub;
  * the stray-TM rule: a stray falsy-id ``ToolMessage`` is (x) re-id'd onto
    an unanswered re-id-provenance id and moved adjacent, else (y) dropped
    from the payload (payload-only — NEVER a persisted ``RemoveMessage``);
  * gated **H2** (order-preserving union dedupe).

Every leg sits behind SW1 ``ENSEMBLE_TOOL_PAIRING_REID_EMPTY_IDS`` (boot-time
cached getter in ``daemon/config.py``). The autouse fixture below pins it ON;
M14 exercises BOTH states through the cached getter (the sanctioned
switch-flip mechanism — monkeypatching the cached no-arg getter).

MUTATION NOTE (for P4): each test's docstring names the guard it pins and
what its mutation row must produce.
"""

from __future__ import annotations

import uuid

import pytest
from langchain_core.messages import (
    AIMessage,
    HumanMessage,
    ToolMessage,
)

from daemon.tool_pairing_history import (
    TOOL_PAIRING_REID_MARKER,
    _extract_tool_call_ids,
    _iter_falsy_id_entries,
    _synthetic_tc_id,
    _tc_id_from_entry,
    dedupe_incoming_tool_call_ids,
    has_pairing_violations,
    validate_and_heal_messages,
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


def _tm(tc_id, content: str = "result", *, msg_id: str = "tm-1", name="tool"):
    return ToolMessage(
        content=content, tool_call_id=tc_id, name=name, id=msg_id
    )


def _stub(synthetic_id: str) -> ToolMessage:
    """A partner-synth placeholder answering ``synthetic_id``."""
    return ToolMessage(
        content="[stub]",
        tool_call_id=synthetic_id,
        name="tool",
        id=f"partner-synth-{synthetic_id}",
    )


def _answers(msgs, tc_id: str) -> list[ToolMessage]:
    return [
        m
        for m in msgs
        if isinstance(m, ToolMessage) and getattr(m, "tool_call_id", None) == tc_id
    ]


def _declared_ids(msgs) -> list[str]:
    """Every declared entry id (falsy ones included) in wire order."""
    out: list[str] = []
    for m in msgs:
        if not isinstance(m, AIMessage):
            continue
        for field in ("tool_calls", "invalid_tool_calls"):
            for entry in (getattr(m, field, None) or []):
                if isinstance(entry, dict):
                    out.append(entry.get("id"))
                else:
                    out.append(getattr(entry, "id", None))
    return out


@pytest.fixture(autouse=True)
def sw1_on(monkeypatch):
    """Pin SW1 ON for every test (the shipped default).

    The switch is a boot-time cached getter; ``_enable_empty_id_healing``
    resolves it through the ``daemon.config`` module attribute on every
    call, so patching that attribute is the sanctioned flip mechanism
    (``test-plan.md`` §5.3, mechanism 2).
    """
    import daemon.config as config_module

    monkeypatch.setattr(
        config_module, "get_tool_pairing_reid_empty_ids_enabled", lambda: True
    )


# ---------------------------------------------------------------------------
# M1 + M38 — probe legs L1 (both fields)
# ---------------------------------------------------------------------------


class TestProbeSeesEmptyId:
    """M1 / M38 — L1 flags a falsy id in ``tool_calls`` AND in
    ``invalid_tool_calls``; today both are probe-invisible.

    Mutation M1 (make L1 a no-op) ⇒ RED: probe False on a phantom-only
    history. Mutation M38 (scan ``tool_calls`` only) ⇒ RED on the invalid-
    field case.
    """

    def test_probe_flags_empty_id_entry(self):
        """L1 — the three shapes a provider/checkpoint can produce."""
        # (a) empty id in tool_calls only (langchain_openai: well-formed
        # args with an empty id parse into tool_calls).
        ai_tc_only = AIMessage(
            content="",
            id="m-tc-only",
            tool_calls=[_tc(""), _tc("call_abc")],
        )
        history_a = [
            HumanMessage(content="hi"),
            ai_tc_only,
            _tm("call_abc", msg_id="tm-abc"),
        ]
        assert has_pairing_violations(history_a) is True

        # (b) Shape A — the malformed-args flavour lands in
        # invalid_tool_calls only; the falsy entry is still a declaration.
        ai_shape_a = AIMessage(
            content="", id="m-shape-a", tool_calls=[], invalid_tool_calls=[_itc("")]
        )
        assert (
            has_pairing_violations([HumanMessage(content="hi"), ai_shape_a])
            is True
        )

        # (c) Shape B (checkpoint/hand-built) — the falsy id in BOTH fields.
        ai_shape_b = AIMessage(
            content="",
            id="m-shape-b",
            tool_calls=[_tc("")],
            invalid_tool_calls=[_itc("")],
        )
        assert (
            has_pairing_violations([HumanMessage(content="hi"), ai_shape_b])
            is True
        )

    def test_probe_flags_falsy_id_in_invalid_tool_calls(self):
        """M38 — L1 covers ``invalid_tool_calls``; without it the
        phantom-only invalid shape probes CLEAN and the heal never runs."""
        ai = AIMessage(
            content="", id="m-invalid", tool_calls=[], invalid_tool_calls=[_itc("")]
        )
        assert has_pairing_violations([HumanMessage(content="hi"), ai]) is True

        # A message whose ONLY entries are falsy produces an empty id list,
        # so the adjacency leg cannot flag it — L1 is the only signal.
        assert _extract_tool_call_ids(ai) == []

        # And a HEALTHY payload stays probe-CLEAN (no-op guarantee).
        healthy_ai = AIMessage(
            content="", id="m-ok", tool_calls=[_tc("call_ok")]
        )
        assert (
            has_pairing_violations(
                [
                    HumanMessage(content="hi"),
                    healthy_ai,
                    _tm("call_ok"),
                ]
            )
            is False
        )


# ---------------------------------------------------------------------------
# M1b — the companion visibility helper
# ---------------------------------------------------------------------------


class TestFalsyIdHelper:
    """M1b — ``_iter_falsy_id_entries`` sees ``""``, ``None`` and a MISSING
    id, counts ordinals across both fields in wire order, and never mutates.

    Mutation M1b (yield nothing) ⇒ RED: the helper output is empty.
    """

    def test_falsy_id_helper_sees_empty_and_missing_ids(self):
        ai = AIMessage(
            content="",
            id="m-helper",
            tool_calls=[
                _tc(""),  # ordinal 0 — empty
                _tc("call_ok"),  # ordinal 1 — well-formed
                _tc(None),  # ordinal 2 — None
            ],
            invalid_tool_calls=[
                {"name": "tool", "args": "{bad", "type": "invalid_tool_call"},
                _itc("call_bad"),  # ordinal 4 — well-formed invalid id
                _itc(""),  # ordinal 5 — empty, invalid field
            ],
        )
        seen = [
            (field, ordinal, _tc_id_from_entry(entry))
            for entry, field, ordinal in _iter_falsy_id_entries(ai)
        ]
        # tool_calls first, then invalid_tool_calls — the ordinal is the
        # COMBINED wire-order position (so two empty-id siblings never
        # collide and the derived ids are stable across passes).
        assert [(f, o) for f, o, _ in seen] == [
            ("tool_calls", 0),
            ("tool_calls", 2),
            ("invalid_tool_calls", 3),
            ("invalid_tool_calls", 5),
        ]
        # ``_tc_id_from_entry`` keeps its truthiness contract (D4): the
        # helper is the VISIBILITY primitive, the extractor is untouched.
        assert all(_id is None for _, _, _id in seen)

        # Non-AIMessage inputs yield nothing; the helper never mutates.
        before = list(ai.tool_calls)
        assert list(_iter_falsy_id_entries(HumanMessage(content="hi"))) == []
        assert list(_iter_falsy_id_entries(_tm("call_ok"))) == []
        assert ai.tool_calls == before


# ---------------------------------------------------------------------------
# M15 — the extractor's contract is UNCHANGED
# ---------------------------------------------------------------------------


class TestExtractorContractUnchanged:
    """M15 — ``_tc_id_from_entry`` returns ``None`` (never ``""``) for a
    falsy id; the truthiness-guarded consumers must keep working.

    Mutation M15 (return ``""``/a sentinel) ⇒ RED on the return value.
    """

    def test_tc_id_from_entry_returns_none_for_falsy_ids(self):
        assert _tc_id_from_entry({"id": ""}) is None
        assert _tc_id_from_entry({"id": None}) is None
        assert _tc_id_from_entry({"name": "tool"}) is None
        assert _tc_id_from_entry(None) is None
        # Well-formed ids pass through verbatim.
        assert _tc_id_from_entry({"id": "call_abc"}) == "call_abc"
        # A whitespace-only id is TRUTHY and out of scope — it passes
        # through unchanged (no leg flags it).
        assert _tc_id_from_entry({"id": " "}) == " "


# ---------------------------------------------------------------------------
# M2 — the S1 pre-step: re-id + (iii) stub / (i) adjacent real TM
# ---------------------------------------------------------------------------


class TestPreStepAnswersThePhantom:
    """M2 — a falsy-id entry is re-id'd and ANSWERED.

    Mutation M2 (skip the re-id sweep) ⇒ RED: the entry keeps its falsy id
    and no stub / no TM re-id happens.
    """

    def test_heal_reids_empty_id_entry_and_synthesizes_stub(self):
        ai = AIMessage(
            content="", id="m-stub", tool_calls=[_tc(""), _tc("call_abc")]
        )
        msgs = [
            HumanMessage(content="hi"),
            ai,
            _tm("call_abc", msg_id="tm-abc"),
        ]
        expected = _synthetic_tc_id("m-stub", 0)

        report = validate_and_heal_messages(msgs)

        # The declaration is provider-shaped, deterministic and non-empty.
        assert ai.tool_calls[0]["id"] == expected
        assert expected.startswith("call_") and len(expected) == 29
        # The well-formed sibling is untouched (field order preserved).
        assert ai.tool_calls[1]["id"] == "call_abc"
        # (iii) — the existing missing-computation answered it.
        assert [m.tool_call_id for m in report.synthesized] == [expected]
        assert _answers(msgs, expected) == report.synthesized
        # The persisted declaration is reported for the C2 upsert.
        assert report.rewritten_messages == [ai]
        # D3 — the marker records the FINAL minted id.
        assert ai.additional_kwargs[TOOL_PAIRING_REID_MARKER] == [expected]

    def test_heal_reids_empty_id_entry_pairs_adjacent_real_tm(self):
        """(i) — a real adjacent result must be PRESERVED, not replaced."""
        ai = AIMessage(content="", id="m-pair", tool_calls=[_tc("")])
        real_tm = _tm("", content="the real result", msg_id="tm-real")
        msgs = [HumanMessage(content="hi"), ai, real_tm]
        expected = _synthetic_tc_id("m-pair", 0)

        report = validate_and_heal_messages(msgs)

        assert ai.tool_calls[0]["id"] == expected
        # Same ToolMessage OBJECT, its tool_call_id reassigned in place.
        assert real_tm is msgs[2]
        assert real_tm.tool_call_id == expected
        assert real_tm.content == "the real result"
        # No stub was minted — the real result answers the call.
        assert report.synthesized == []
        assert report.reid_branch_tool_messages == [real_tm]
        assert _answers(msgs, expected) == [real_tm]


# ---------------------------------------------------------------------------
# M3 / M3B — determinism, idempotence, collision loop
# ---------------------------------------------------------------------------


class TestSyntheticIdDeterminism:
    """M3 — the mint is deterministic: a re-heal on the same input yields
    the SAME id (no second synthetic, no orphaned stub).

    Mutation M3 (per-call uuid4) ⇒ RED: the second heal re-ids again with a
    different id.
    """

    def test_empty_id_reid_deterministic_and_idempotent_across_heals(self):
        def build():
            return [
                HumanMessage(content="hi", id="h1"),
                AIMessage(content="", id="m-det", tool_calls=[_tc("")]),
            ]

        first = build()
        validate_and_heal_messages(first)
        first_id = first[1].tool_calls[0]["id"]

        # A NON-PERSISTED re-heal: the checkpoint never took the re-id, so
        # the next dispatch rebuilds the payload from the ORIGINAL shape.
        second = build()
        validate_and_heal_messages(second)
        second_id = second[1].tool_calls[0]["id"]

        assert first_id == second_id == _synthetic_tc_id("m-det", 0)

        # Healing an ALREADY healed payload is a no-op for the declaration.
        report = validate_and_heal_messages(first)
        assert first[1].tool_calls[0]["id"] == first_id
        assert report.rewritten_messages == []

    def test_synthetic_id_collision_is_deterministic_and_excludes_own_derived_ids(
        self,
    ):
        """M3B (A-M6) — the collision loop is deterministic AND excludes the
        ids derived from THIS message (its prior mints / its own persisted
        stub), so a re-heal never orphans the answer the first pass minted.

        Mutation M3B (remove the own-derived-id exclusion) ⇒ RED: the
        candidate looks "taken", the salt bumps, and a SECOND synthetic (and
        a second answer) is produced for one entry.
        """
        # (a) The prior pass's persisted stub answers the candidate id ⇒ the
        # exclusion makes the re-heal REUSE it (and MOVE it adjacent).
        ai = AIMessage(content="", id="m-own", tool_calls=[_tc("")])
        derived = _synthetic_tc_id("m-own", 0)
        msgs = [
            HumanMessage(content="hi"),
            ai,
            AIMessage(content="mid", id="m-later"),
            _stub(derived),
        ]
        report = validate_and_heal_messages(msgs)
        assert ai.tool_calls[0]["id"] == derived
        assert report.synthesized == []
        assert report.moved_ids == [derived]
        assert len(_answers(msgs, derived)) == 1
        assert msgs[2].tool_call_id == derived  # moved adjacent

        # (b) A GENUINE id collision (a foreign AIMessage declares the
        # candidate) bumps the salt deterministically — same id on every
        # heal, and never the colliding one.
        collided = _synthetic_tc_id("m-colid", 0)
        bumped = _synthetic_tc_id("m-colid", 0, salt=1)

        def build_collision():
            return [
                HumanMessage(content="hi"),
                AIMessage(content="", id="m-colid", tool_calls=[_tc("")]),
                AIMessage(
                    content="foreign", id="m-foreign", tool_calls=[_tc(collided)]
                ),
                _tm(collided, msg_id="tm-foreign"),
            ]

        run1 = build_collision()
        validate_and_heal_messages(run1)
        run2 = build_collision()
        validate_and_heal_messages(run2)

        assert bumped != collided
        assert run1[1].tool_calls[0]["id"] == bumped
        assert run2[1].tool_calls[0]["id"] == bumped
        # Exactly one answered id per declaration: the foreign call keeps
        # its own id, the re-id'd call keeps the bumped one.
        assert len(_answers(run1, collided)) == 1
        assert len(_answers(run1, bumped)) == 1

        # (c) The exclusion is load-bearing for ids the PRE-STEP ITSELF
        # derived (A-M6 / M3B): pass 1 minted S from the falsy entry (the
        # production D3 write recorded it) and the answer is now a REAL
        # ToolMessage — NOT a partner-synth stub — while the re-id'd ENTRY
        # did not persist. The re-heal must REUSE the salt-0 id it derived
        # itself: a SECOND synthetic for the same entry is the stated RED.
        first = [
            HumanMessage(content="hi", id="h-own2"),
            AIMessage(content="", id="m-own2", tool_calls=[_tc("")]),
        ]
        report1 = validate_and_heal_messages(first)
        derived_own = first[1].tool_calls[0]["id"]
        assert derived_own == _synthetic_tc_id("m-own2", 0)
        assert first[1].additional_kwargs[TOOL_PAIRING_REID_MARKER] == [
            derived_own
        ]

        # Dispatch 2: the persisted shape — the marker rode the message
        # (what persistence preserves), the ENTRY is falsy again (the
        # re-id did not persist), and the answer is a real TM far from
        # the issuer (so only the own-derived-id exclusion can rescue the
        # salt-0 candidate; the partner-synth carrier leg cannot).
        ai_own2 = AIMessage(
            content="",
            id="m-own2",
            tool_calls=[_tc("")],
            additional_kwargs={
                TOOL_PAIRING_REID_MARKER: list(
                    first[1].additional_kwargs[TOOL_PAIRING_REID_MARKER]
                )
            },
        )
        real_own2 = _tm(derived_own, content="real result", msg_id="tm-own2")
        msgs_own2 = [
            HumanMessage(content="hi", id="h-own2"),
            ai_own2,
            AIMessage(content="mid", id="m-own2-mid"),
            real_own2,
        ]
        report2 = validate_and_heal_messages(msgs_own2)
        assert ai_own2.tool_calls[0]["id"] == derived_own, (
            "M3B: a second synthetic was minted for an id the pre-step "
            f"itself derived: {ai_own2.tool_calls[0]['id']!r} != {derived_own!r}"
        )
        assert report2.synthesized == [], (
            "M3B: the first answer was orphaned — a second synthetic "
            "(stub) was minted for the same entry"
        )
        assert report2.moved_ids == [derived_own]
        assert len(_answers(msgs_own2, derived_own)) == 1
        assert msgs_own2[2] is real_own2  # moved adjacent


# ---------------------------------------------------------------------------
# M6 — gated H2 union dedupe
# ---------------------------------------------------------------------------


class TestUnionDedupe:
    """M6 — H2 (gated): the union returned by ``_extract_tool_call_ids`` is
    order-preserving-deduped, so the Shape-B duplicate declaration stops
    producing two stubs. The falsy-id skip REMAINS (the ``:1217`` pin).

    Mutation M6 (revert the dedupe) ⇒ RED: ``["call_abc", "call_abc"]``.
    """

    def test_extract_tool_call_ids_dedupes_duplicate_ids_in_union(self, monkeypatch):
        ai = AIMessage(
            content="",
            id="m-dup",
            tool_calls=[_tc("call_abc")],
            invalid_tool_calls=[_itc("call_abc")],
        )
        assert _extract_tool_call_ids(ai) == ["call_abc"]

        # Shape-B end-to-end: ONE stub, not two.
        msgs = [HumanMessage(content="hi"), ai]
        report = validate_and_heal_messages(msgs)
        assert [m.tool_call_id for m in report.synthesized] == ["call_abc"]

        # SW1 OFF ⇒ today's union (the duplicate survives).
        import daemon.config as config_module

        monkeypatch.setattr(
            config_module,
            "get_tool_pairing_reid_empty_ids_enabled",
            lambda: False,
        )
        assert _extract_tool_call_ids(ai) == ["call_abc", "call_abc"]


# ---------------------------------------------------------------------------
# M14 — SW1 kill-switch (both states asserted, non-vacuity explicit)
# ---------------------------------------------------------------------------


class TestKillSwitch:
    """M14 — with SW1 OFF every P1 behaviour disappears (today's blindness);
    with SW1 ON it fires. SW2 stays ambient (its clause is M27's).

    Non-vacuity: the same test id is executed in BOTH states — the OFF
    verdicts are today's behaviour, the ON verdicts differ.
    """

    def _phantom_history(self):
        # A phantom-only history: the AIMessage declares exactly one call and
        # its id is empty. With SW1 OFF the extractor yields NO ids, so the
        # adjacency leg has nothing to check and the probe reports CLEAN
        # (today's blindness). With SW1 ON, L1 flags it.
        ai = AIMessage(content="", id="m-ks", tool_calls=[_tc("")])
        return [HumanMessage(content="hi"), ai]

    def test_kill_switch_restores_legacy_blindness(self, monkeypatch):
        import daemon.config as config_module

        # ---- leg 1: SW1 OFF ⇒ today's behaviour ----
        monkeypatch.setattr(
            config_module,
            "get_tool_pairing_reid_empty_ids_enabled",
            lambda: False,
        )
        off_msgs = self._phantom_history()
        off_ai = off_msgs[1]

        # (1) probe reports CLEAN on a phantom-only history.
        assert has_pairing_violations(self._phantom_history()) is False

        # (2) no synthetic minted, (3) no TM moved, nothing rewritten.
        off_report = validate_and_heal_messages(off_msgs)
        assert off_ai.tool_calls[0]["id"] == ""
        assert off_report.synthesized == []
        assert off_report.moved_ids == []
        assert off_report.rewritten_messages == []
        assert off_report.reid_branch_tool_messages == []
        assert off_report.dropped_stray_ids == []
        assert TOOL_PAIRING_REID_MARKER not in off_ai.additional_kwargs

        # (4) W4 leaves a falsy id untouched (its re-id is P2's, gated).
        kept, reid_count = dedupe_incoming_tool_call_ids(
            AIMessage(content="", id="fresh-off", tool_calls=[_tc("")]), []
        )
        assert reid_count == 0
        assert kept.tool_calls[0]["id"] == ""

        # ---- leg 2: SW1 ON ⇒ the gated behaviours fire ----
        monkeypatch.setattr(
            config_module,
            "get_tool_pairing_reid_empty_ids_enabled",
            lambda: True,
        )
        on_msgs = self._phantom_history()
        on_ai = on_msgs[1]
        assert has_pairing_violations(self._phantom_history()) is True
        on_report = validate_and_heal_messages(on_msgs)
        derived = _synthetic_tc_id("m-ks", 0)
        assert on_ai.tool_calls[0]["id"] == derived
        assert [m.tool_call_id for m in on_report.synthesized] == [derived]
        assert on_report.rewritten_messages == [on_ai]

        # ---- non-vacuity: the two states are observably different ----
        assert off_ai.tool_calls[0]["id"] != on_ai.tool_calls[0]["id"]
        assert off_report.synthesized != on_report.synthesized


# ---------------------------------------------------------------------------
# M19 / M32 — same object, field preservation
# ---------------------------------------------------------------------------


class TestSameObjectAndFieldPreservation:
    """M19 / M32 — the re-id happens on the SAME ``AIMessage`` object (no
    ``model_copy``, no removal sentinel) and an entry NEVER moves between
    ``tool_calls`` and ``invalid_tool_calls``.

    Mutations: M19 (substitute a ``model_copy``) ⇒ RED on identity; M32
    (move a re-id'd entry across fields) ⇒ RED on field membership.
    """

    def test_reid_preserves_message_object_identity(self):
        ai = AIMessage(content="", id="m-ident", tool_calls=[_tc("")])
        original_entries = ai.tool_calls
        msgs = [HumanMessage(content="hi", id="h-ident"), ai]

        report = validate_and_heal_messages(msgs)

        # Same message object, same position in the payload.
        assert msgs[1] is ai
        assert report.rewritten_messages == [ai]
        # New list, new entry dict — the ARRAY is rebuilt, the message is
        # not copied (a copy would trip the identity-based removal and emit
        # a RemoveMessage sentinel for the persisted message).
        assert ai.tool_calls is not original_entries
        assert ai.tool_calls[0] is not original_entries[0]
        assert report.removed_message_ids == []
        assert ai.id == "m-ident"

    def test_reid_entry_never_moves_between_fields(self):
        ai = AIMessage(
            content="",
            id="m-fields",
            tool_calls=[_tc("", name="from_tool_calls")],
            invalid_tool_calls=[_itc("", name="from_invalid")],
        )
        msgs = [HumanMessage(content="hi"), ai]

        validate_and_heal_messages(msgs)

        assert len(ai.tool_calls) == 1
        assert len(ai.invalid_tool_calls) == 1
        assert ai.tool_calls[0]["name"] == "from_tool_calls"
        assert ai.invalid_tool_calls[0]["name"] == "from_invalid"
        # Ordinals are assigned across BOTH fields in wire order.
        assert ai.tool_calls[0]["id"] == _synthetic_tc_id("m-fields", 0)
        assert ai.invalid_tool_calls[0]["id"] == _synthetic_tc_id("m-fields", 1)
        # The invalid-field entry keeps its malformed probe payload.
        assert ai.invalid_tool_calls[0]["args"] == "{not json"


# ---------------------------------------------------------------------------
# M20 — uuid4 confinement + the re-heal steady state (split by position)
# ---------------------------------------------------------------------------


class TestUuid4ConfinementAndSteadyState:
    """M20 (A-M5, re-scoped; (iii) split by phantom position per B1).

    Mutation M20 (assign a uuid4 to every ``None``-id message, pre-pass) ⇒
    RED: a healthy ``None``-id message acquires an id.
    """

    def test_uuid4_confined_to_falsy_entry_branch(self):
        # ---- (i) a HEALTHY None-id message gets no id ----
        healthy = AIMessage(content="just text", id=None)
        msgs = [HumanMessage(content="hi"), healthy]
        report = validate_and_heal_messages(msgs)
        assert healthy.id is None
        assert report.rewritten_messages == []

        # ---- (ii) a falsy-ENTRY None-id message gets a uuid4 AND rides
        # the report (so add_messages upserts instead of appending) ----
        phantom = AIMessage(content="", id=None, tool_calls=[_tc("")])
        msgs2 = [HumanMessage(content="hi"), phantom]
        report2 = validate_and_heal_messages(msgs2)
        assert isinstance(phantom.id, str)
        uuid.UUID(phantom.id)  # valid uuid4 shape
        assert report2.rewritten_messages == [phantom]
        derived = _synthetic_tc_id(phantom.id, 0)
        assert phantom.tool_calls[0]["id"] == derived

        # ---- (iii-a) MID-HISTORY, PERSISTED ⇒ second heal is MOVE-ONLY ----
        synthetic = _synthetic_tc_id("m-mid", 0)
        persisted_ai = AIMessage(
            content="",
            id="m-mid",
            tool_calls=[_tc(synthetic)],
            additional_kwargs={TOOL_PAIRING_REID_MARKER: [synthetic]},
        )
        real_answer = _tm(synthetic, content="answer", msg_id="tm-real-ans")
        mid_history = [
            HumanMessage(content="hi"),
            persisted_ai,
            AIMessage(content="later", id="m-later"),
            real_answer,
        ]
        mid_report = validate_and_heal_messages(mid_history)
        assert mid_report.moved_ids == [synthetic]
        assert mid_report.rewritten_messages == []
        assert mid_report.synthesized == []
        assert _answers(mid_history, synthetic) == [real_answer]
        # The move made it ADJACENT (immediacy, not just count-pairing).
        assert mid_history[2] is real_answer

        # ---- (iii-b) TAIL-ADJACENT, PERSISTED ⇒ probe CLEAN, no heal ----
        tail_adjacent = [
            HumanMessage(content="hi"),
            AIMessage(
                content="",
                id="m-tail",
                tool_calls=[_tc(_synthetic_tc_id("m-tail", 0))],
                additional_kwargs={
                    TOOL_PAIRING_REID_MARKER: [_synthetic_tc_id("m-tail", 0)]
                },
            ),
            _tm(_synthetic_tc_id("m-tail", 0), msg_id="tm-tail"),
        ]
        assert has_pairing_violations(tail_adjacent) is False
        tail_report = validate_and_heal_messages(tail_adjacent)
        assert tail_report.synthesized == []
        assert tail_report.moved_ids == []
        assert tail_report.rewritten_messages == []

        # ---- (iii-c) NON-PERSISTED re-heal ⇒ rewritten NON-empty, same S ----
        def build_non_persisted():
            return [
                HumanMessage(content="hi", id="h-np"),
                AIMessage(content="", id="m-np", tool_calls=[_tc("")]),
            ]

        np1 = build_non_persisted()
        np_report1 = validate_and_heal_messages(np1)
        np2 = build_non_persisted()
        np_report2 = validate_and_heal_messages(np2)
        assert np_report1.rewritten_messages != []
        assert np_report2.rewritten_messages != []
        assert np1[1].tool_calls[0]["id"] == np2[1].tool_calls[0]["id"]

        # ---- (iv) negative: no partner-synth stray with an UNDECLARED
        # tool_call_id survives two dispatches ----
        for _ in range(2):
            validate_and_heal_messages(msgs2)
        declared = set(_declared_ids(msgs2))
        for m in msgs2:
            if isinstance(m, ToolMessage) and str(m.id or "").startswith(
                "partner-synth-"
            ):
                assert m.tool_call_id in declared


# ---------------------------------------------------------------------------
# M21 / M34 / M40 / M43 / M44 — move-not-mint
# ---------------------------------------------------------------------------


class TestMoveNotMint:
    """M21 / M34 / M40 — an existing answer is MOVED, never duplicated: the
    wire invariant is exactly one result per declared id, across passes.

    Mutations: M21 (always mint) ⇒ RED two TMs for one id; M34 (scope the
    move to this pass's ids) ⇒ RED second stub at dispatch 2; M40 (mutate
    ``messages`` before ``:460``/``:464``) ⇒ RED the source TM survives.
    """

    def test_move_not_mint_yields_exactly_one_result_per_id(self):
        synthetic = _synthetic_tc_id("m-move", 0)
        real_answer = _tm(synthetic, content="the answer", msg_id="tm-move")
        ai = AIMessage(
            content="",
            id="m-move",
            tool_calls=[_tc(synthetic)],
            additional_kwargs={TOOL_PAIRING_REID_MARKER: [synthetic]},
        )
        msgs = [
            HumanMessage(content="hi"),
            ai,
            AIMessage(content="later", id="m-later-2"),
            real_answer,
        ]

        report = validate_and_heal_messages(msgs)

        assert report.moved_ids == [synthetic]
        assert report.synthesized == []
        # Arity over the WHOLE payload: exactly one result per declared id.
        for declared in _declared_ids(msgs):
            assert len(_answers(msgs, declared)) == 1, declared
        # The source TM was re-appended (same object) and NOT duplicated.
        assert real_answer in msgs
        assert sum(1 for m in msgs if m is real_answer) == 1

    def test_move_not_mint_holds_across_dispatches(self):
        """The dispatch-2 PERSISTED shape: the re-id persisted, the answer
        sits at the channel end (mid-history) ⇒ a second stub must NOT be
        minted."""
        synthetic = _synthetic_tc_id("m-disp2", 0)
        persisted_ai = AIMessage(
            content="",
            id="m-disp2",
            tool_calls=[_tc(synthetic)],
            additional_kwargs={TOOL_PAIRING_REID_MARKER: [synthetic]},
        )
        persisted_answer = _stub(synthetic)
        msgs = [
            HumanMessage(content="hi"),
            persisted_ai,
            AIMessage(content="later", id="m-later-3"),
            persisted_answer,
        ]

        report = validate_and_heal_messages(msgs)

        assert report.synthesized == []
        assert report.moved_ids == [synthetic]
        assert _answers(msgs, synthetic) == [persisted_answer]
        assert report.rewritten_messages == []

    def test_no_two_tool_messages_for_one_id_after_a_move(self):
        """F1 — the moved source is suppressed at its ORIGINAL position; the
        list length/positions used by the walk (``n``, adjacency) are the
        ORIGINAL ones.

        M40 fix iteration: the ARITY COUNT (exactly one ToolMessage per
        declared id across the whole payload) is the FIRST assertion —
        under the mutation (the move applied by mutating ``messages``
        before the Phase-1 rebuild consumes the original-list ``n`` /
        ``next_non_tool_after``) the stale block scan misses the relocated
        answer and a stub is minted besides it ⇒ ``two TMs for one id``,
        not a length mismatch.
        """
        synthetic = _synthetic_tc_id("m-sup", 0)
        moved = _tm(synthetic, content="moved", msg_id="tm-sup")
        ai = AIMessage(
            content="",
            id="m-sup",
            tool_calls=[_tc(synthetic)],
            additional_kwargs={TOOL_PAIRING_REID_MARKER: [synthetic]},
        )
        msgs = [
            HumanMessage(content="hi"),
            ai,
            AIMessage(content="mid", id="m-mid-sup"),
            moved,
            HumanMessage(content="tail"),
        ]
        before_len = len(msgs)

        report = validate_and_heal_messages(msgs)

        # THE GUARD (M40): count ToolMessages per declared id — exactly
        # one result per declared id across the WHOLE payload. Under the
        # mutation the moved source survives (un-suppressed) next to a
        # freshly minted stub ⇒ TWO TMs for one id.
        for declared in _declared_ids(msgs):
            assert len(_answers(msgs, declared)) == 1, (
                f"two TMs for one id after a move: {declared}"
            )
        assert sum(1 for m in msgs if m is moved) == 1
        # Then the structural claims: a move adds/removes nothing and the
        # moved object landed adjacent.
        assert len(msgs) == before_len
        assert msgs[1] is ai and msgs[2] is moved  # moved adjacent
        assert _answers(msgs, synthetic) == [moved]
        assert report.moved_ids == [synthetic]

    def test_marker_write_dropped_second_stub_at_dispatch_2(self):
        """M43 — the D3 marker WRITE is load-bearing: without the
        provenance, dispatch 2 cannot find the existing answer and mints a
        second one.

        M43 fix iteration: the fixture NO LONGER pre-seeds
        ``additional_kwargs["tool_pairing_reid"]`` — the marker must come
        from the PRODUCTION write at dispatch 1, so dropping the write is
        observable at dispatch 2 (a second stub is minted).
        """
        # Dispatch 1: production mints S, writes the D3 marker, and the
        # Phase-1 missing-computation mints the stub. The fixture supplies
        # NO marker value.
        dispatch_1 = [
            HumanMessage(content="hi", id="h-marker"),
            AIMessage(content="", id="m-marker", tool_calls=[_tc("")]),
        ]
        first_report = validate_and_heal_messages(dispatch_1)
        synthetic = dispatch_1[1].tool_calls[0]["id"]
        assert synthetic == _synthetic_tc_id("m-marker", 0)
        assert [m.tool_call_id for m in first_report.synthesized] == [synthetic]

        # Dispatch 2: the PERSISTED mid-history shape — the dispatch-1
        # answer (stub) sits at the channel END (add_messages appended it),
        # NOT adjacent. The provenance that lets the heal MOVE it instead
        # of minting is the marker the production WRITE recorded.
        dispatch_2 = [
            dispatch_1[0],
            dispatch_1[1],
            AIMessage(content="later", id="m-later-4"),
            dispatch_1[2],
        ]
        second_report = validate_and_heal_messages(dispatch_2)

        # THE GUARD (M43): dispatch 2 must NOT mint a second stub — the
        # marker (from the production write) routes the move-not-mint.
        assert second_report.synthesized == [], (
            "M43: dispatch 2 minted a SECOND stub — the D3 marker write "
            "was dropped, so the cross-pass move-not-mint has no "
            "provenance to read (1 declared / 2 answered)"
        )
        assert second_report.moved_ids == [synthetic]
        assert len(_answers(dispatch_2, synthetic)) == 1, (
            "M43: 1 declared / 2 answered after the marker write was dropped"
        )
        # The marker content IS the production write (final minted id).
        assert dispatch_1[1].additional_kwargs.get(
            TOOL_PAIRING_REID_MARKER
        ) == [synthetic], (
            "M43: the D3 marker must carry the production-written FINAL id"
        )

    def test_pre_salt_id_recorded_idempotence_regression(self):
        """M44 — the marker records the FINAL (post-salt) minted id.

        M44 fix iteration: the fixture NO LONGER supplies the marker
        value. Dispatch 1 runs the production collision loop (the salt
        bumps past a foreign declaration) and the D3 marker must carry
        the FINAL id, so a repeated heal re-uses the SAME id — recording
        the PRE-SALT id mints a different id on the repeat (the stated
        idempotence / collision regression).
        """
        collided = _synthetic_tc_id("m-salt", 0)
        bumped = _synthetic_tc_id("m-salt", 0, salt=1)
        assert collided != bumped

        def build(marker_ids):
            kwargs = (
                {TOOL_PAIRING_REID_MARKER: list(marker_ids)}
                if marker_ids
                else {}
            )
            return [
                HumanMessage(content="hi", id="h-salt"),
                AIMessage(
                    content="",
                    id="m-salt",
                    tool_calls=[_tc("")],
                    additional_kwargs=dict(kwargs),
                ),
                AIMessage(
                    content="foreign",
                    id="m-salt-foreign",
                    tool_calls=[_tc(collided)],
                ),
                _tm(collided, content="answer", msg_id="tm-salt"),
            ]

        # Dispatch 1: production mints the FINAL (post-salt) id and
        # writes the marker. The fixture supplies NO marker value.
        dispatch_1 = build([])
        first_report = validate_and_heal_messages(dispatch_1)
        final_id = dispatch_1[1].tool_calls[0]["id"]
        assert final_id == bumped, (
            f"M44: the salt must bump past the foreign declaration, "
            f"got {final_id!r}"
        )
        assert [m.tool_call_id for m in first_report.synthesized] == [bumped]

        # Dispatch 2: the SAME input re-heals carrying the dispatch-1
        # production marker (what persistence preserves) with the falsy
        # ENTRY shape (the re-id did not persist) — the mint must REUSE
        # the FINAL id, never the pre-salt one.
        dispatch_2 = build(
            dispatch_1[1].additional_kwargs[TOOL_PAIRING_REID_MARKER]
        )
        validate_and_heal_messages(dispatch_2)

        assert dispatch_2[1].tool_calls[0]["id"] == final_id, (
            "M44: a repeated heal minted a DIFFERENT (pre-salt) id: "
            f"{dispatch_2[1].tool_calls[0]['id']!r} != {final_id!r}"
        )
        assert len(_answers(dispatch_2, final_id)) == 1
        # The foreign declaration keeps exactly its own answer.
        assert len(_answers(dispatch_2, collided)) == 1
        # The D3 marker carries the FINAL post-salt id (not the pre-salt).
        assert dispatch_1[1].additional_kwargs.get(
            TOOL_PAIRING_REID_MARKER
        ) == [final_id], (
            "M44: the D3 marker must record the FINAL (post-salt) id, "
            f"got {dispatch_1[1].additional_kwargs.get(TOOL_PAIRING_REID_MARKER)!r}"
        )


# ---------------------------------------------------------------------------
# M33 — the pre-step runs BEFORE the Phase-1 walk
# ---------------------------------------------------------------------------


class TestPreStepOrdering:
    """M33 — the re-id must happen BEFORE ``_extract_tool_call_ids`` runs in
    the Phase-1 walk, otherwise the walk sees no ids and mints no stub.

    Mutation M33 (relocate the pre-step after the walk) ⇒ RED: no stub.
    """

    def test_pre_step_runs_before_phase_1_walk(self):
        ai = AIMessage(content="", id="m-order", tool_calls=[_tc("")])
        msgs = [HumanMessage(content="hi"), ai]
        derived = _synthetic_tc_id("m-order", 0)

        report = validate_and_heal_messages(msgs)

        assert ai.tool_calls[0]["id"] == derived
        assert [m.tool_call_id for m in report.synthesized] == [derived]
        # The stub sits IMMEDIATELY after the issuer (immediacy).
        assert msgs[2] is report.synthesized[0]


# ---------------------------------------------------------------------------
# M41 / M42 — the L1b stray-TM rule (x)/(y)
# ---------------------------------------------------------------------------


class TestStrayToolMessage:
    """M41 / M42 — a stray ``ToolMessage`` with a falsy ``tool_call_id`` is
    (x) re-id'd onto an unanswered re-id-provenance id and moved adjacent,
    else (y) dropped from the payload (payload-only).

    Mutations: M41 (revert (x)) ⇒ RED a falsy ``tool_call_id`` ships; M42
    (revert the (y) drop) ⇒ RED the stray survives the heal.
    """

    def test_l1b_revert_x_falsy_tm_ships(self):
        """M41 — the (x) stray-TM leg: a stray falsy ``ToolMessage`` that
        NO adjacent block can absorb is re-id'd onto the UNANSWERED
        re-id-provenance id and moved adjacent.

        M41 fix iteration: the OLD fixture placed the stray DIRECTLY after
        the issuer, so the (i) adjacency leg absorbed it and the (x) leg
        was never exercised (the revert stayed GREEN). The stray now sits
        AFTER a later non-tool message and the provenance id comes from
        the PRODUCTION mint (no marker pre-seed): the (x) leg is the only
        absorber. Under the revert the stray stays falsy and SHIPS.
        """
        ai = AIMessage(content="", id="m-x", tool_calls=[_tc("")])
        stray = _tm("", content="crash-resume result", msg_id="tm-stray-x")
        # The stray is NOT in the issuer's adjacent block (a HumanMessage
        # bounds the block) and no other answer exists anywhere — the (x)
        # leg is the ONLY way this stray gets an answerable identity.
        msgs = [
            HumanMessage(content="hi"),
            ai,
            HumanMessage(content="mid-turn turn boundary"),
            stray,
        ]
        derived = _synthetic_tc_id("m-x", 0)

        report = validate_and_heal_messages(msgs)

        # THE GUARD (M41): the (x) leg re-id'd the stray onto the
        # unanswered re-id-provenance id and carried it.
        assert stray.tool_call_id == derived, (
            "M41: the (x) leg must re-id the stray onto the unanswered "
            f"re-id-provenance id, got {stray.tool_call_id!r}"
        )
        assert report.reid_branch_tool_messages == [stray], (
            "M41: the re-id'd stray must be carried in "
            "reid_branch_tool_messages"
        )
        assert report.synthesized == []
        assert report.moved_ids == [derived]
        # No falsy tool_call_id anywhere in the outgoing payload — under
        # the revert the stray SHIPS falsy on every dispatch.
        for m in msgs:
            if isinstance(m, ToolMessage):
                assert m.tool_call_id, (
                    "M41: a falsy-id ToolMessage reached the outgoing "
                    f"payload (id={getattr(m, 'id', None)!r})"
                )
        assert has_pairing_violations(msgs) is False
        assert ai.tool_calls[0]["id"] == derived
        assert _answers(msgs, derived) == [stray]

    def test_l1b_revert_y_stray_survives(self):
        # An ANSWERED call elsewhere, so no re-id-provenance id is
        # unanswered — nothing can absorb the stray ⇒ (y) drop.
        ai = AIMessage(content="", id="m-y", tool_calls=[_tc("call_ok")])
        stray = _tm("", content="junk", msg_id="tm-stray-y")
        msgs = [
            HumanMessage(content="hi"),
            ai,
            _tm("call_ok", msg_id="tm-ok"),
            stray,
        ]

        report = validate_and_heal_messages(msgs)

        assert msgs.count(stray) == 0
        assert report.dropped_stray_ids == ["tm-stray-y"]
        # PAYLOAD-ONLY: never a persisted RemoveMessage sentinel (W1).
        assert "tm-stray-y" not in report.removed_message_ids
        assert has_pairing_violations(msgs) is False
        # Perpetual re-heal is expected and harmless.
        again = validate_and_heal_messages(msgs)
        assert again.dropped_stray_ids == []
        assert again.removed_message_ids == []


# ---------------------------------------------------------------------------
# M45 — a carried TM with no message id gets a uuid4
# ---------------------------------------------------------------------------


class TestCarriedToolMessageIdentity:
    """M45 — the (i)-branch TM hop upserts by message ``.id``: a carried TM
    whose ``.id is None`` MUST get a uuid4, or ``add_messages`` APPENDS it
    at the channel end (1 declared / 2 answered).

    Mutation M45 (carry it as-is) ⇒ RED: the carried TM stays id-less.
    """

    def test_carried_tm_none_id_gets_uuid4(self):
        ai = AIMessage(content="", id="m-carried", tool_calls=[_tc("")])
        carried = ToolMessage(
            content="real result", tool_call_id="", name="tool", id=None
        )
        msgs = [HumanMessage(content="hi"), ai, carried]
        derived = _synthetic_tc_id("m-carried", 0)

        report = validate_and_heal_messages(msgs)

        assert carried.tool_call_id == derived
        assert isinstance(carried.id, str) and carried.id
        uuid.UUID(carried.id)  # a real uuid4, not a synthetic label
        # Same object — the hop upserts THIS row in place.
        assert carried is msgs[2]
        assert report.reid_branch_tool_messages == [carried]
        assert report.removed_message_ids == []
