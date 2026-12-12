"""kg1-tokencap — the token estimator's AGGREGATE PAYLOAD BUDGET.

What is under test
------------------
``daemon/loader.py::estimate_messages_tokens`` handed the WHOLE payload to
the tiktoken encoder on every call, so a pathological message could make the
event loop encode megabytes before every LLM call
(``daemon/graph.py::_maybe_precall_compact_95`` counts the full LLM-bound
payload). The BUDGET bounds the AGGREGATE text handed to the encoder across
the WHOLE message list of one payload estimate — NOT each message
separately.

Why AGGREGATE (and not per text): the existing
``ENSEMBLE_TOKEN_COUNT_THRESHOLD`` is applied PER CALL inside
``estimate_tokens``, and every call sees ONE message's text — so a
per-text cap would repeat exactly that defect and could never engage for a
many-message history. The aggregate is what the encoder actually eats.

The NAMED behaviour (the contract this file pins)
-------------------------------------------------
``aggregate-budget-prefix-plus-byte-remainder``
    * BELOW the budget: NOTHING changes — every piece is counted by the same
      per-call estimator as before, so the payload total is BYTE-IDENTICAL to
      today's uncapped implementation (same integer per message, same total);
    * AT the budget: the whole payload is still counted exactly (the
      remainder is empty);
    * ABOVE the budget: the pieces that FIT are counted exactly; the first
      piece that does not fit contributes count(affordable prefix) +
      byte-bound(its rest); every LATER piece contributes its byte bound
      alone. The byte bound is the UTF-8 byte length — at most ONE token per
      BYTE, a PROVABLE upper bound (``daemon/_token_encoder.py``'
      ``conservative_token_bound``: a cl100k token covers at least one byte,
      so ``tokens <= byte_length`` holds for every UTF-8 input). The total is
      therefore an OVER-estimate — NEVER an under-estimate.

The PAYLOAD-LEVEL NEGATIVE CONTROL
-----------------------------------
A multi-message payload UNDER the budget must produce the SAME integer per
message and the SAME total as the uncapped path. The reference is NOT a
re-implementation: it is the SAME function with the budget knob disabled
(``ENSEMBLE_TOKEN_ESTIMATE_PAYLOAD_CAP=0``), i.e. the pre-cap code path.

The per-call counting sites (``daemon/loader.py::estimate_tokens`` and the
block / tool-arg estimators) keep their semantics UNCHANGED — the budget is
on the aggregate of a payload estimate
(``TestPerCallSitesUnchanged``).

COMPACTION DIRECTION
--------------------
An over-estimate makes the 95 % pre-call gate fire EARLIER, never later —
the capped total is therefore never SMALLER than the uncapped total for the
same payload (``TestPayloadBudget::test_over_budget_total_is_an_over_estimate``).
"""

from __future__ import annotations

import os
from contextlib import contextmanager
from unittest.mock import patch

import pytest
import tiktoken

from daemon.loader import (
    _TOKEN_CHUNK_SIZE_DEFAULT,
    _TOKEN_CHUNK_THRESHOLD_DEFAULT,
    _TOKEN_ESTIMATE_CAPPED_MODE,
    _TOKEN_ESTIMATE_PAYLOAD_CAP_DEFAULT,
    _TOKEN_ESTIMATE_PAYLOAD_CAP_ENV,
    estimate_messages_tokens,
    estimate_tokens,
)

_ENCODER = tiktoken.get_encoding("cl100k_base")


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


@contextmanager
def _budget_disabled():
    """Run the block with the aggregate budget DISABLED — today's path."""
    with patch.dict(os.environ, {_TOKEN_ESTIMATE_PAYLOAD_CAP_ENV: "0"}):
        yield


def _uncapped_estimate_messages_tokens(messages: list) -> int:
    """TODAY's total for ``messages`` — the SAME function, budget disabled."""
    with _budget_disabled():
        return estimate_messages_tokens(messages)


def _uncapped_estimate_tokens(text: str) -> int:
    """TODAY's count for ``text`` — the SAME function, budget disabled."""
    with _budget_disabled():
        return estimate_tokens(text)


class _SpyEncoder:
    """Wraps the real encoder and records how many CHARACTERS it receives."""

    def __init__(self, real) -> None:
        self._real = real
        self.chars = 0
        self.calls = 0

    def encode_ordinary(self, text: str):
        self.chars += len(text)
        self.calls += 1
        return self._real.encode_ordinary(text)


@pytest.fixture
def spy_encoder(monkeypatch):
    """Patch ``tiktoken.get_encoding`` so the loader gets a counting spy."""
    real = tiktoken.get_encoding("cl100k_base")
    spy = _SpyEncoder(real)
    monkeypatch.setattr(tiktoken, "get_encoding", lambda name: spy)
    return spy


@pytest.fixture(autouse=True)
def _clean_budget_env(monkeypatch):
    """Every test starts from the DEFAULT budget (no ambient knob)."""
    monkeypatch.delenv(_TOKEN_ESTIMATE_PAYLOAD_CAP_ENV, raising=False)


# ---------------------------------------------------------------------------
# corpora
# ---------------------------------------------------------------------------

_SENTENCE = "The quick brown fox jumps over the lazy dog. "


def _prose(n: int) -> str:
    return (_SENTENCE * (n // len(_SENTENCE) + 1))[:n]


def _markdown(n: int) -> str:
    out, i = "", 0
    while len(out) < n:
        out += (
            f"## Section {i}\n\n- item {i} with `code` and **bold**\n"
            f"- item {i + 1} with a [link](https://example.invalid/{i})\n\n"
            "```python\ndef f():\n    return 1\n```\n\n"
        )
        i += 1
    return out[:n]


def _code(n: int) -> str:
    body = "def handler(request, context):\n    return {'ok': True}\n"
    out, i = "", 0
    while len(out) < n:
        out += body.replace("handler", f"handler_{i}")
        i += 1
    return out[:n]


def _unicode(n: int) -> str:
    return ("漢字テスト 日本語のテキスト 👍🚀 " * (n // 24 + 1))[:n]


def _whitespace(n: int) -> str:
    return ("word\n\n\t  word\r\n" * (n // 14 + 1))[:n]


def _base64ish(n: int) -> str:
    alpha = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"
    return (alpha * (n // len(alpha) + 1))[:n]


class _Msg:
    """A minimal stand-in for a LangChain message (duck-typed)."""

    def __init__(self, content, name=None, tool_calls=None, additional_kwargs=None):
        self.content = content
        self.name = name
        self.tool_calls = tool_calls
        self.additional_kwargs = additional_kwargs or {}


#: A RICH multi-message payload (content, blocks, tool calls, names,
#: reasoning) — the payload-level negative control runs over this.
def _rich_payload() -> list:
    return [
        _Msg(_prose(2_000)),
        _Msg(_markdown(3_000), name="tool_helper"),
        _Msg(_code(4_000), tool_calls=[{"args": {"a": 1}, "name": "search"}]),
        _Msg([{"type": "text", "text": _prose(500)}]),
        _Msg(_unicode(1_000), additional_kwargs={"reasoning_content": _prose(700)}),
        _Msg(""),
    ]


# ---------------------------------------------------------------------------
# the knob
# ---------------------------------------------------------------------------


class TestKnob:
    """``ENSEMBLE_TOKEN_ESTIMATE_PAYLOAD_CAP`` — one knob, one default."""

    def test_default_when_absent(self, monkeypatch):
        monkeypatch.delenv(_TOKEN_ESTIMATE_PAYLOAD_CAP_ENV, raising=False)
        from daemon.loader import _token_estimate_payload_cap

        assert _token_estimate_payload_cap() == _TOKEN_ESTIMATE_PAYLOAD_CAP_DEFAULT
        assert _TOKEN_ESTIMATE_PAYLOAD_CAP_DEFAULT == 4_194_304  # 4 MiB of chars

    def test_explicit_value_is_honoured(self, monkeypatch):
        from daemon.loader import _token_estimate_payload_cap

        monkeypatch.setenv(_TOKEN_ESTIMATE_PAYLOAD_CAP_ENV, "4096")
        assert _token_estimate_payload_cap() == 4096

    @pytest.mark.parametrize("value", ["0", "off", "none", "false", "no", "OFF"])
    def test_off_values_disable_the_budget(self, monkeypatch, value):
        from daemon.loader import _token_estimate_payload_cap

        monkeypatch.setenv(_TOKEN_ESTIMATE_PAYLOAD_CAP_ENV, value)
        assert _token_estimate_payload_cap() is None

    def test_negative_disables_the_budget(self, monkeypatch):
        from daemon.loader import _token_estimate_payload_cap

        monkeypatch.setenv(_TOKEN_ESTIMATE_PAYLOAD_CAP_ENV, "-1")
        assert _token_estimate_payload_cap() is None

    def test_garbage_falls_back_to_the_default(self, monkeypatch):
        from daemon.loader import _token_estimate_payload_cap

        monkeypatch.setenv(_TOKEN_ESTIMATE_PAYLOAD_CAP_ENV, "not-a-number")
        assert _token_estimate_payload_cap() == _TOKEN_ESTIMATE_PAYLOAD_CAP_DEFAULT

    def test_capped_behaviour_is_named(self):
        """The behaviour has a NAME a caller can read."""
        assert _TOKEN_ESTIMATE_CAPPED_MODE == (
            "aggregate-budget-prefix-plus-byte-remainder"
        )


# ---------------------------------------------------------------------------
# the per-call counting sites keep their semantics
# ---------------------------------------------------------------------------


class TestPerCallSitesUnchanged:
    """``estimate_tokens`` and the block / tool-arg estimators are NOT
    capped: the budget is on the aggregate of a payload estimate."""

    def test_estimate_tokens_is_todays_implementation(self):
        """Below the chunk threshold: today's exact encode. Above it:
        today's chunked sum."""
        below = _prose(1_000)
        assert estimate_tokens(below) == len(_ENCODER.encode_ordinary(below))

        above = _prose(_TOKEN_CHUNK_THRESHOLD_DEFAULT + 1_000)
        expected = sum(
            len(_ENCODER.encode_ordinary(chunk))
            for chunk in _chunk_ref(above, _TOKEN_CHUNK_SIZE_DEFAULT)
        )
        assert estimate_tokens(above) == expected

    def test_a_single_huge_text_is_not_capped_by_the_payload_budget(
        self, monkeypatch
    ):
        """The budget is an AGGREGATE budget: a single text handed straight
        to ``estimate_tokens`` is counted exactly as today (the per-call
        site is unchanged)."""
        monkeypatch.setenv(_TOKEN_ESTIMATE_PAYLOAD_CAP_ENV, "1024")
        text = _prose(50_000)
        assert estimate_tokens(text) == _uncapped_estimate_tokens(text)

    def test_exact_kill_switch_still_restores_the_exact_path(self, monkeypatch):
        """``ENSEMBLE_TOKEN_COUNT_EXACT=1`` keeps its meaning."""
        monkeypatch.setenv("ENSEMBLE_TOKEN_COUNT_EXACT", "1")
        text = _prose(_TOKEN_CHUNK_THRESHOLD_DEFAULT + 500)
        assert estimate_tokens(text) == len(_ENCODER.encode_ordinary(text))

    def test_chunk_knob_still_shapes_the_count(self, monkeypatch):
        """``ENSEMBLE_TOKEN_COUNT_CHUNK`` still shapes the count."""
        monkeypatch.setenv("ENSEMBLE_TOKEN_COUNT_CHUNK", "64")
        monkeypatch.setenv("ENSEMBLE_TOKEN_COUNT_THRESHOLD", "32")
        text = _prose(4_000)
        expected = sum(
            len(_ENCODER.encode_ordinary(chunk)) for chunk in _chunk_ref(text, 64)
        )
        assert estimate_tokens(text) == expected


def _chunk_ref(text: str, chunk_size: int):
    """Today's chunker (``daemon.loader._iter_count_chunks``)."""
    from daemon.loader import _iter_count_chunks

    return list(_iter_count_chunks(text, chunk_size))


# ---------------------------------------------------------------------------
# THE PAYLOAD-LEVEL NEGATIVE CONTROL
# ---------------------------------------------------------------------------


class TestPayloadLevelNegativeControl:
    def test_payload_below_budget_is_byte_identical(self, monkeypatch):
        """A MULTI-MESSAGE payload under the budget produces the SAME total
        as the uncapped path."""
        monkeypatch.setenv(_TOKEN_ESTIMATE_PAYLOAD_CAP_ENV, "100000")
        messages = _rich_payload()
        assert estimate_messages_tokens(messages) == (
            _uncapped_estimate_messages_tokens(messages)
        )

    def test_same_integer_per_message_and_same_total(self, monkeypatch):
        """The per-message integers are unchanged too, and the payload total
        is their sum."""
        monkeypatch.setenv(_TOKEN_ESTIMATE_PAYLOAD_CAP_ENV, "100000")
        messages = _rich_payload()
        per_message = [estimate_messages_tokens([m]) for m in messages]
        per_message_uncapped = [
            _uncapped_estimate_messages_tokens([m]) for m in messages
        ]
        assert per_message == per_message_uncapped
        assert sum(per_message) == estimate_messages_tokens(messages)

    def test_default_budget_leaves_the_largest_legitimate_payload_untouched(self):
        """BLAST-RADIUS PIN: the default budget must not touch the largest
        legitimate payload the estimator sees in production — the
        compaction summarization prompt (the pinned extreme in
        ``tests/unit/test_compaction.py`` is a 350K-token prompt =
        1_922_548 characters). With the default budget the count is
        byte-identical to the uncapped one, so the adaptive summarization
        timeout is unchanged."""
        payload = _prose(1_922_548)
        assert len(payload) < _TOKEN_ESTIMATE_PAYLOAD_CAP_DEFAULT
        messages = [_Msg(payload)]
        assert estimate_messages_tokens(messages) == (
            _uncapped_estimate_messages_tokens(messages)
        )

    def test_empty_payload_is_zero(self):
        assert estimate_messages_tokens([]) == 0


# ---------------------------------------------------------------------------
# the aggregate budget at/above the boundary
# ---------------------------------------------------------------------------


class TestPayloadBudget:
    def _expected(self, messages, budget):
        """The DOCUMENTED arithmetic, walked over the payload:
        count(pieces that fit) exactly + count(affordable prefix) exactly +
        UTF-8 byte length of everything beyond the budget."""
        from daemon._token_encoder import conservative_token_bound

        remaining = budget
        total = 0
        for msg in messages:
            content = msg.content
            if len(content) <= remaining:
                total += estimate_tokens(content)
                remaining -= len(content)
            else:
                prefix = content[:remaining]
                total += estimate_tokens(prefix) if prefix else 0
                total += conservative_token_bound(content[remaining:])
                remaining = 0
            total += 4  # the unchanged per-message overhead
        return total

    def test_budget_boundary_arithmetic(self, monkeypatch):
        """BELOW the budget: today's count. AT the budget: today's count.
        ABOVE it: the documented prefix + byte-remainder arithmetic."""
        body = _prose(2_000)
        messages = [_Msg(body) for _ in range(10)]  # 20_000 chars

        monkeypatch.setenv(_TOKEN_ESTIMATE_PAYLOAD_CAP_ENV, "40000")
        assert estimate_messages_tokens(messages) == self._expected(messages, 40_000)
        assert estimate_messages_tokens(messages) == (
            _uncapped_estimate_messages_tokens(messages)
        )

        monkeypatch.setenv(_TOKEN_ESTIMATE_PAYLOAD_CAP_ENV, "20000")
        # exactly AT the budget: the whole payload is counted exactly
        assert estimate_messages_tokens(messages) == self._expected(messages, 20_000)
        assert estimate_messages_tokens(messages) == (
            _uncapped_estimate_messages_tokens(messages)
        )

        monkeypatch.setenv(_TOKEN_ESTIMATE_PAYLOAD_CAP_ENV, "8000")
        assert estimate_messages_tokens(messages) == self._expected(messages, 8_000)

    def test_over_budget_total_is_an_over_estimate(self, monkeypatch):
        """The total is a conservative OVER-estimate: never smaller than
        today's count, so the compaction 95 % gate fires EARLIER, never
        later."""
        monkeypatch.setenv(_TOKEN_ESTIMATE_PAYLOAD_CAP_ENV, "8000")
        messages = [_Msg(_prose(2_000)) for _ in range(10)]
        capped = estimate_messages_tokens(messages)
        uncapped = _uncapped_estimate_messages_tokens(messages)
        assert capped >= uncapped, (capped, uncapped)
        # the byte bound dominates: the capped count is far above the truth
        assert capped > uncapped

    def test_unicode_payload_over_budget_is_an_over_estimate(self, monkeypatch):
        """The byte bound is computed on BYTES, so a multibyte payload is
        bounded too (bytes > chars)."""
        monkeypatch.setenv(_TOKEN_ESTIMATE_PAYLOAD_CAP_ENV, "8000")
        messages = [_Msg(_unicode(2_000)) for _ in range(10)]
        capped = estimate_messages_tokens(messages)
        uncapped = _uncapped_estimate_messages_tokens(messages)
        assert capped >= uncapped

    def test_more_content_never_yields_a_smaller_estimate(self, monkeypatch):
        """MONOTONE: adding content never lowers the estimate.

        NOTE the scope of the claim: it is about ADDING content. Re-ordering
        the SAME content can move the estimate by a token or two (the piece
        boundaries move, and BPE merges cannot cross them) — that is today's
        behaviour too, not something the budget introduces.
        """
        monkeypatch.setenv(_TOKEN_ESTIMATE_PAYLOAD_CAP_ENV, "8000")
        base = [_Msg(_prose(2_000)) for _ in range(10)]
        base_estimate = estimate_messages_tokens(base)

        # (a) append a message
        previous = base_estimate
        for extra in (1, 100, 5_000, 50_000):
            grown = base + [_Msg(_prose(extra))]
            now = estimate_messages_tokens(grown)
            assert now >= previous, (extra, now, previous)
            previous = now

        # (b) grow a message in the MIDDLE (the budget is consumed earlier,
        #     the later messages fall back to the byte bound)
        middle = list(base)
        middle[5] = _Msg(_prose(50_000))
        assert estimate_messages_tokens(middle) >= base_estimate

        # (c) grow the FIRST message (the budget is spent on it)
        first = list(base)
        first[0] = _Msg(_prose(50_000))
        assert estimate_messages_tokens(first) >= base_estimate

        # (d) grow the LAST message in place
        last = list(base)
        last[-1] = _Msg(_prose(50_000))
        assert estimate_messages_tokens(last) >= base_estimate

    def test_special_token_warning_still_covers_the_whole_payload(
        self, monkeypatch, caplog
    ):
        """The budget bounds the ENCODER's input, not the diagnostic: a cl100k
        special token in a piece that is NOT encoded still produces the
        transport-safe fingerprint WARNING."""
        import logging

        monkeypatch.setenv(_TOKEN_ESTIMATE_PAYLOAD_CAP_ENV, "64")
        special = "<|" + "endoftext" + "|>"  # built in pieces on purpose
        messages = [_Msg("a" * 200), _Msg(special)]
        caplog.set_level(logging.WARNING, logger="daemon.loader")
        estimate_messages_tokens(messages)
        warns = [
            r for r in caplog.records if "cl100k_special" in r.getMessage()
        ]
        assert warns, "the special-token warning must not hide behind the budget"


# ---------------------------------------------------------------------------
# STRUCTURAL: the encoder never sees more than the budget per payload
# ---------------------------------------------------------------------------


class TestEncoderInputBound:
    def test_encoder_receives_at_most_the_budget(self, monkeypatch, spy_encoder):
        monkeypatch.setenv(_TOKEN_ESTIMATE_PAYLOAD_CAP_ENV, "4096")
        messages = [_Msg(_prose(2_000)) for _ in range(20)]
        estimate_messages_tokens(messages)
        assert spy_encoder.chars <= 4096

    def test_encoder_receives_everything_below_the_budget(self, spy_encoder):
        messages = [_Msg(_prose(2_000)) for _ in range(3)]
        estimate_messages_tokens(messages)
        assert spy_encoder.chars == 6_000

    def test_the_budget_spans_the_whole_list_not_each_message(
        self, monkeypatch, spy_encoder
    ):
        """The budget is AGGREGATE: 20 messages of 2 KB under a 4 KB budget
        still hand only 4 KB to the encoder."""
        monkeypatch.setenv(_TOKEN_ESTIMATE_PAYLOAD_CAP_ENV, "4096")
        messages = [_Msg(_prose(2_000)) for _ in range(20)]
        estimate_messages_tokens(messages)
        assert spy_encoder.chars == 4096
