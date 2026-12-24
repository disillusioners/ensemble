"""THE READER CONTRACT — one serialization, two readers (plan §4.6).

THE CONTRACT
------------
The eight advice parts ride the board note inside a machine-parseable
fenced block.  TWO readers exist:

* the writer's own ``parse_advice`` (the idempotency read), and
* the GRANT LANE's reader — ``daemon.tools.futurer_history`` — the
  futurer's own-history read.

They must agree.  When they do not, the futurer reads back its OWN
advice in a different form than it wrote it — a value that carried a
newline comes back as a literal ``\\n``, and the reader reports a part
the writer never wrote.

WHAT IS PROVEN HERE
-------------------
* the grant lane's parser round-trips the writer's ``serialize_advice``
  output — the ORIGINAL values, unescaped;
* the grant lane's parser UNESCAPES its values (``\\n`` → newline);
* the fence header and the terminator are matched EXACTLY — an indented
  fence is not a fence;
* a deviation still makes the advice UNPARSEABLE (the reader never
  guesses a part).
"""
from __future__ import annotations

from daemon.services.futurer_sweep.writer import Advice, parse_advice, serialize_advice
from daemon.tools.futurer_history import parse_advice_block

TIMESTAMP = "2026-12-24T00:00:00+00:00"


def _advice(**overrides: str) -> Advice:
    base = {
        "near_future": "ship the provider dormant",
        "far_future": "the spine's report phase lands",
        "quick_win": "stage the evidence bundle",
        "urgent": "the room cap",
        "can_delay": "the reader duty",
        "advantages_and_tradeoffs": "board first, pointer second",
        "pick": "act",
        "confidence": "0.72",
    }
    base.update(overrides)
    return Advice(**base)


def _serialize(advice: Advice) -> str:
    return serialize_advice(
        kind="board-item",
        subject_id="wi-edee77a7",
        digest="a" * 64,
        batch_id="b1",
        timestamp=TIMESTAMP,
        advice=advice,
    )


def test_the_grant_lane_parser_round_trips_the_writers_serialization() -> None:
    """⚠️ THE ROUND-TRIP (F8): the two readers AGREE.

    Mutation-meaningful: restore the grant lane's old parser (the
    ``strip()`` fence match and NO unescaping) and this test goes RED —
    the escaped value comes back as ``line one\\nline two`` instead of
    the newline the writer wrote.
    """
    advice = _advice(near_future="line one\nline two", quick_win="a\\b")
    text = _serialize(advice)

    parsed = parse_advice_block(text)
    assert parsed is not None, "the grant lane's reader could not parse the block"
    assert parsed["near_future"] == "line one\nline two", repr(parsed["near_future"])
    assert parsed["quick_win"] == "a\\b", repr(parsed["quick_win"])
    assert parsed["pick"] == "act"
    assert parsed["confidence"] == "0.72"

    # The writer's own reader agrees, value for value.
    writer_parsed = parse_advice(text)
    assert writer_parsed == parsed, "the two readers disagree"


def test_the_grant_lane_parser_unescapes_every_value() -> None:
    """The values are UNESCAPED — never reported in their escaped form."""
    advice = _advice(
        near_future="carriage\rreturn",
        far_future="tab\tand\\backslash",
    )
    parsed = parse_advice_block(_serialize(advice))
    assert parsed is not None
    assert parsed["near_future"] == "carriage\rreturn", repr(parsed["near_future"])
    assert parsed["far_future"] == "tab\tand\\backslash", repr(parsed["far_future"])


def test_the_grant_lane_parser_requires_the_exact_fence_line() -> None:
    """An INDENTED fence is not a fence — the reader never guesses.

    Mutation-meaningful: restore the ``line.strip() == ADVICE_FENCE``
    match and this test goes RED (the indented block parses).
    """
    text = _serialize(_advice())
    lines = text.split("\n")
    fence_index = lines.index("```futurer-advice-v1")
    lines[fence_index] = "  ```futurer-advice-v1"
    indented = "\n".join(lines)
    assert parse_advice_block(indented) is None


def test_the_grant_lane_parser_still_refuses_a_malformed_block() -> None:
    """ANY deviation ⇒ UNPARSEABLE — the reader never guesses a part."""
    text = _serialize(_advice())
    lines = text.split("\n")

    missing = list(lines)
    missing.pop(-3)
    assert parse_advice_block("\n".join(missing)) is None

    duplicate = list(lines)
    duplicate.insert(-1, lines[2])
    assert parse_advice_block("\n".join(duplicate)) is None

    unterminated = list(lines)
    unterminated.pop(-1)
    assert parse_advice_block("\n".join(unterminated)) is None
