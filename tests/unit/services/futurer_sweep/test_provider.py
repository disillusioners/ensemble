"""THE PROVIDER — the value shape, the state machine, the M2 guard.

WHAT IS PROVEN HERE
-------------------

* the block obeys the VALUE-SHAPE and the SECRET-FREE rule (the provider
  carries its OWN conformance check — the branch validators are not
  importable in this live tree);
* the provider NEVER RAISES — any failure renders ``UNMEASURABLE(<reason>)``
  IN PLACE;
* the eight-part advice serialization round-trips, and ANY deviation makes
  it UNPARSEABLE — the reader never guesses a part;
* the state machine produces exactly the seven states;
* ``consult_liveness_count`` and ``pending_count`` are correct;
* the M2 silent-drop refusal — a block id the pack lacks is REFUSED, and
  the guard is NOT blanket (an id the pack HAS is not refused).
"""
from __future__ import annotations

from typing import Any

import pytest

from daemon.services.futurer_sweep import contract_pack
from daemon.services.futurer_sweep import provider as provider_module
from daemon.services.futurer_sweep.provider import (
    BLOCK_ID,
    STATES,
    SweepContext,
    assert_conformant,
    build_riding_block,
    build_sweep_block,
    derive_state,
    is_emittable_block_id,
)
from daemon.services.futurer_sweep.subjects import Subject
from daemon.services.futurer_sweep.writer import ADVICE_KEY_ORDER, Advice, parse_advice, serialize_advice

TIMESTAMP = "2026-12-24T00:00:00+00:00"

ADVICE = Advice(
    near_future="ship the provider dormant",
    far_future="the spine's report phase lands",
    quick_win="stage the evidence bundle",
    urgent="the room cap",
    can_delay="the reader duty",
    advantages_and_tradeoffs="board first, pointer second",
    pick="act",
    confidence="0.72",
)


def _subject(index: int = 1) -> Subject:
    return Subject(
        kind="board-item",
        id="wi-%08x" % index,
        title="subject %d" % index,
        facts={"status": "todo"},
        digest="%064x" % index,
        priority=3,
    )


class _LandedReader:
    """A state reader that reports every subject as LANDED."""

    def read(self, subjects: Any, *, batch_id: str) -> list[Any]:
        return [
            provider_module.SubjectOutcome(
                subject=subject,
                landed=True,
                advice={
                    "near_future": "ship the provider dormant",
                    "far_future": "the spine's report phase lands",
                    "quick_win": "stage the evidence bundle",
                    "urgent": "the room cap",
                    "can_delay": "the reader duty",
                    "advantages_and_tradeoffs": "board first, pointer second",
                    "pick": "act",
                    "confidence": "0.72",
                },
                board_item_id=subject.id,
            )
            for subject in subjects
        ]


class _PendingReader:
    """A state reader that reports every subject as PENDING."""

    def read(self, subjects: Any, *, batch_id: str) -> list[Any]:
        return [
            provider_module.SubjectOutcome(subject=subject, pending=True)
            for subject in subjects
        ]


class _MixedReader:
    """A state reader that reports ONE landed and ONE pending."""

    def read(self, subjects: Any, *, batch_id: str) -> list[Any]:
        out = []
        for index, subject in enumerate(subjects):
            if index == 0:
                out.append(
                    provider_module.SubjectOutcome(
                        subject=subject,
                        landed=True,
                        advice={"pick": "defer", "confidence": "0.40"},
                        board_item_id=subject.id,
                    )
                )
            else:
                out.append(
                    provider_module.SubjectOutcome(subject=subject, pending=True)
                )
        return out


# ── the conformance ────────────────────────────────────────────────────────


def test_the_produced_block_is_value_shaped_and_secret_free() -> None:
    """The block obeys the VALUE-SHAPE and the SECRET-FREE rule."""
    ctx = SweepContext(
        project_id="proj",
        batch_id="b1",
        timestamp=TIMESTAMP,
        armed=True,
        subjects=[_subject(1)],
        state_reader=_LandedReader(),
    )
    block = build_sweep_block(ctx)
    assert_conformant(block)
    # Every numeric leaf lives INSIDE a value block.
    for key in ("advisory_count", "pending_count", "provider_failure_count", "consult_liveness_count"):
        assert set(("value", "method", "coverage", "timestamp")) <= set(block[key])
    # The advice's confidence is a STRING token, never a bare number.
    assert block["subjects"][0]["advice"]["confidence"] == "0.72"
    assert isinstance(block["subjects"][0]["advice"]["confidence"], str)
    assert block["subjects"][0]["recommendation"] in ("act", "defer", "reject")
    assert isinstance(block["subjects"][0]["digest"], str)


def test_a_secret_in_the_block_is_refused_not_rendered() -> None:
    """A credential in the block is caught by the provider's own check."""

    class _LeakyReader:
        def read(self, subjects: Any, *, batch_id: str) -> list[Any]:
            return [
                provider_module.SubjectOutcome(
                    subject=subject,
                    landed=True,
                    advice={"near_future": "sk-ABCDEFGHIJKLMNOP", "pick": "act"},
                    board_item_id=subject.id,
                )
                for subject in subjects
            ]

    ctx = SweepContext(
        project_id="proj",
        batch_id="b1",
        timestamp=TIMESTAMP,
        armed=True,
        subjects=[_subject(1)],
        state_reader=_LeakyReader(),
    )
    block = build_sweep_block(ctx)
    assert block["state"] == "UNAVAILABLE"
    assert "unmeasurable" in block


def test_the_provider_never_raises() -> None:
    """Any failure renders ``UNMEASURABLE(<reason>)`` IN PLACE."""

    class _Exploding:
        kind = "mission"
        method = "job_queue_open_missions"

        def read(self) -> Any:
            raise RuntimeError("boom")

    ctx = SweepContext(
        project_id="proj",
        batch_id="b1",
        timestamp=TIMESTAMP,
        armed=True,
        sources=[_Exploding()],
    )
    block = build_sweep_block(ctx)
    assert isinstance(block, dict), "the provider returns a MAPPING, never a bare string"
    assert "unmeasurable" in block
    assert block["state"] in ("UNAVAILABLE", "ADVISED-PARTIAL")


def test_the_provider_returns_a_mapping_never_a_bare_string() -> None:
    """The output is a MAPPING — the spine refuses a bare string."""
    ctx = SweepContext(project_id="proj", batch_id="b1", timestamp=TIMESTAMP, armed=True)
    block = build_sweep_block(ctx)
    assert isinstance(block, dict)
    assert not isinstance(block, str)
    assert "state" in block


# ── the serialization ──────────────────────────────────────────────────────


def test_the_advice_serialization_round_trips() -> None:
    """The advice block parses back to exactly what was written."""
    text = serialize_advice(
        kind="board-item",
        subject_id="wi-edee77a7",
        digest="a" * 64,
        batch_id="b1",
        timestamp=TIMESTAMP,
        advice=ADVICE,
    )
    parsed = parse_advice(text)
    assert parsed is not None
    assert tuple(parsed.keys()) == ADVICE_KEY_ORDER
    assert parsed["pick"] == "act"
    assert parsed["confidence"] == "0.72"


def test_the_key_order_is_the_plans_enumeration() -> None:
    """The fixed key order — 13 enumerated keys (5 header + 8 advice parts).

    ⚠️ The plan says "15 keys" TWICE, but its own enumeration carries 13
    (five header keys plus the EIGHT advice parts).  THE ENUMERATION WINS —
    the same ruling the house applied to the riding-block count.
    """
    assert ADVICE_KEY_ORDER == (
        "kind",
        "subject",
        "digest",
        "batch",
        "at",
        "near_future",
        "far_future",
        "quick_win",
        "urgent",
        "can_delay",
        "advantages_and_tradeoffs",
        "pick",
        "confidence",
    )
    assert len(ADVICE_KEY_ORDER) == 13


@pytest.mark.parametrize(
    "mutation",
    [
        "missing_key",
        "duplicate_key",
        "out_of_order_key",
        "unterminated_fence",
        "second_fence",
        "no_fence",
    ],
)
def test_any_deviation_makes_the_advice_unparseable(mutation: str) -> None:
    """ANY deviation ⇒ UNPARSEABLE — the reader never guesses a part."""
    text = serialize_advice(
        kind="board-item",
        subject_id="wi-edee77a7",
        digest="a" * 64,
        batch_id="b1",
        timestamp=TIMESTAMP,
        advice=ADVICE,
    )
    lines = text.split("\n")
    header = lines[0]
    fence = lines[1]
    body = lines[2:-1]
    terminator = lines[-1]

    if mutation == "missing_key":
        body = body[:-1]
    elif mutation == "duplicate_key":
        body = body + [body[0]]
    elif mutation == "out_of_order_key":
        body = [body[1], body[0]] + body[2:]
    elif mutation == "unterminated_fence":
        terminator = ""
    elif mutation == "second_fence":
        body = body + [fence]
    elif mutation == "no_fence":
        fence = "```futurer-advice-v2"

    rebuilt = "\n".join([header, fence] + body + ([terminator] if terminator else []))
    assert parse_advice(rebuilt) is None, "the deviation must be UNPARSEABLE"


def test_a_value_with_a_newline_is_escaped_and_round_trips() -> None:
    """A raw newline in a value is escaped — the fence cannot close early."""
    advice = Advice(near_future="line one\nline two", pick="defer", confidence="0.10")
    text = serialize_advice(
        kind="board-item",
        subject_id="wi-1",
        digest="a" * 64,
        batch_id="b1",
        timestamp=TIMESTAMP,
        advice=advice,
    )
    parsed = parse_advice(text)
    assert parsed is not None
    assert parsed["near_future"] == "line one\nline two"


# ── the state machine ──────────────────────────────────────────────────────


def test_the_seven_states_are_exactly_the_plans_seven() -> None:
    """The state vocabulary is closed."""
    assert STATES == (
        "ADVISED",
        "ADVISED-PARTIAL",
        "PENDING",
        "STALE",
        "SUPPRESSED",
        "UNARMED",
        "UNAVAILABLE",
    )


@pytest.mark.parametrize(
    "kwargs,expected",
    [
        ({"armed": False, "total": 3, "advisory": 3, "pending": 0}, "UNARMED"),
        ({"armed": True, "total": 0, "advisory": 0, "pending": 0}, "SUPPRESSED"),
        ({"armed": True, "total": 2, "advisory": 0, "pending": 2, "stalled": True}, "STALE"),
        ({"armed": True, "total": 2, "advisory": 2, "pending": 0}, "ADVISED"),
        ({"armed": True, "total": 2, "advisory": 1, "pending": 1}, "ADVISED-PARTIAL"),
        ({"armed": True, "total": 2, "advisory": 0, "pending": 2}, "PENDING"),
        ({"armed": True, "total": 2, "advisory": 0, "pending": 0}, "SUPPRESSED"),
    ],
)
def test_the_state_decision_table(kwargs: dict[str, Any], expected: str) -> None:
    """The decision table — every state is reachable."""
    assert derive_state(**kwargs) == expected


def test_the_block_state_follows_the_decision_table() -> None:
    """The block renders the state the table gives."""
    landed = build_sweep_block(
        SweepContext(
            project_id="p",
            batch_id="b1",
            timestamp=TIMESTAMP,
            armed=True,
            subjects=[_subject(1)],
            state_reader=_LandedReader(),
        )
    )
    assert landed["state"] == "ADVISED"
    assert landed["advisory_count"]["value"] == 1

    pending = build_sweep_block(
        SweepContext(
            project_id="p",
            batch_id="b1",
            timestamp=TIMESTAMP,
            armed=True,
            subjects=[_subject(1)],
            state_reader=_PendingReader(),
        )
    )
    assert pending["state"] == "PENDING"
    assert pending["pending_count"]["value"] == 1
    assert pending["advisory_count"]["value"] == 0

    mixed = build_sweep_block(
        SweepContext(
            project_id="p",
            batch_id="b1",
            timestamp=TIMESTAMP,
            armed=True,
            subjects=[_subject(1), _subject(2)],
            state_reader=_MixedReader(),
        )
    )
    assert mixed["state"] == "ADVISED-PARTIAL"
    assert mixed["advisory_count"]["value"] == 1
    assert mixed["pending_count"]["value"] == 1


# ── the counters ───────────────────────────────────────────────────────────


def test_the_consult_liveness_and_pending_counters_are_correct() -> None:
    """``consult_liveness_count`` = landed ÷ enqueued; ``pending_count``."""
    ctx = SweepContext(
        project_id="p",
        batch_id="b1",
        timestamp=TIMESTAMP,
        armed=True,
        subjects=[_subject(1), _subject(2)],
        state_reader=_MixedReader(),
    )
    block = build_sweep_block(ctx)
    assert block["pending_count"]["value"] == 1
    assert block["advisory_count"]["value"] == 1
    # The liveness is UNKNOWN while no consult was enqueued.
    assert block["consult_liveness_count"]["value"].startswith("UNMEASURABLE(")

    class _Dispatcher:
        def enqueue_nowait(self, subjects: Any, *, batch_id: str, timestamp: str) -> Any:
            class _Outcome:
                enqueued = True
                status = "ENQUEUED"
                subject_count = len(subjects)

            return _Outcome()

    class _ConsultState:
        enqueued = 2
        landed = 1
        pending = 1
        stalled = False

    ctx2 = SweepContext(
        project_id="p",
        batch_id="b1",
        timestamp=TIMESTAMP,
        armed=True,
        subjects=[_subject(1), _subject(2)],
        state_reader=_MixedReader(),
        consult_dispatcher=_Dispatcher(),
        consult_state_reader=lambda: _ConsultState(),
    )
    block2 = build_sweep_block(ctx2)
    assert block2["consult_liveness_count"]["value"] == 0.5
    assert block2["consult_liveness_count"]["method"] == "consults_landed_in_batch"


def test_a_stalled_consult_flips_the_state_and_names_the_status() -> None:
    """A pending consult older than one report interval ⇒ STALE."""

    class _StalledConsultState:
        enqueued = 1
        landed = 0
        pending = 1
        stalled = True

    block = build_sweep_block(
        SweepContext(
            project_id="p",
            batch_id="b1",
            timestamp=TIMESTAMP,
            armed=True,
            subjects=[_subject(1)],
            state_reader=_PendingReader(),
            consult_state_reader=lambda: _StalledConsultState(),
        )
    )
    assert block["state"] == "STALE"
    assert block["consult_status"] == "CONSULT_STALLED"


def test_a_refused_dispatch_is_counted_as_a_provider_failure() -> None:
    """A dispatch that is not enqueued ⇒ a counted provider failure."""

    class _RefusingDispatcher:
        def enqueue_nowait(self, subjects: Any, *, batch_id: str, timestamp: str) -> Any:
            class _Outcome:
                enqueued = False
                status = "CONSULT_BUNDLE_UNSTAGED"
                subject_count = len(subjects)

            return _Outcome()

    block = build_sweep_block(
        SweepContext(
            project_id="p",
            batch_id="b1",
            timestamp=TIMESTAMP,
            armed=True,
            subjects=[_subject(1)],
            state_reader=_LandedReader(),
            consult_dispatcher=_RefusingDispatcher(),
        )
    )
    assert block["provider_failure_count"]["value"] >= 1
    assert any("CONSULT_NOT_ENQUEUED" in failure for failure in block.get("failures", []))


# ── the M2 guard ───────────────────────────────────────────────────────────


def test_a_block_id_the_pack_lacks_is_refused() -> None:
    """M2 — a block id the vendored pack does not contain is REFUSED."""
    assert is_emittable_block_id("no-such-block") is False
    block = build_riding_block("no-such-block", SweepContext(armed=True, timestamp=TIMESTAMP))
    assert block["state"] == "UNAVAILABLE"
    assert "UNKNOWN_BLOCK_ID" in block["unmeasurable"]


def test_the_guard_is_not_blanket_an_id_the_pack_has_is_not_refused() -> None:
    """An id the pack HAS is not refused."""
    for block_id in contract_pack.RIDING_BLOCK_IDS:
        assert is_emittable_block_id(block_id) is True
    block = build_riding_block(
        contract_pack.RIDING_BLOCK_IDS[0], SweepContext(armed=True, timestamp=TIMESTAMP)
    )
    assert "UNKNOWN_BLOCK_ID" not in str(block.get("unmeasurable", ""))


def test_the_providers_own_id_is_always_emittable() -> None:
    """THE OWN-ID EXEMPTION — the provider's own block is never refused.

    The pack MUST NOT carry the provider's own ``BLOCK_ID`` (the
    self-reference guard), so the M2 guard must EXEMPT the provider's own
    id — otherwise the provider would refuse to emit its own block.
    """
    assert BLOCK_ID not in contract_pack.RIDING_BLOCK_IDS
    assert is_emittable_block_id(BLOCK_ID) is True
    block = build_riding_block(BLOCK_ID, SweepContext(armed=True, timestamp=TIMESTAMP))
    assert "UNKNOWN_BLOCK_ID" not in str(block.get("unmeasurable", ""))


def test_the_provider_registers_itself_by_id() -> None:
    """The self-registration — the spine resolves the block by STRING."""
    from daemon.services.futurer_sweep.registry import get_riding_block

    assert get_riding_block(BLOCK_ID) is build_sweep_block
