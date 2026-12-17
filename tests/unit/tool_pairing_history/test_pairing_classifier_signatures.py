"""Unit tests for the P3 normalized pairing-signature family (M10/M10B/M11/M30/M36/M39 + A2)."""

import hashlib
import os
import re
import subprocess
import sys

import pytest

from daemon.llm_error_classifier import (
    ToolPairingInvalidError,
    _extract_provider_message,
    _matches_pairing_family,
    _matches_pairing_invalid,
    _normalize_pairing_text,
)


def test_normalize_pairing_text_basics():
    assert _normalize_pairing_text("Tool_Call_ID") == "tool call id"
    assert _normalize_pairing_text("a   b") == "a b"
    assert _normalize_pairing_text("’‘´") == "'''".replace("'", "'")


class TestPairingSignatureFamily:
    # M10
    def test_duplicate_tool_call_id_signature_matches(self):
        assert _matches_pairing_family("duplicate tool_call id: ") is not None
        assert _matches_pairing_family("duplicate tool call id: call_x") is not None

    def test_tool_result_tool_id_signature_matches(self):
        assert _matches_pairing_family("tool result's tool id() not found") is not None
        assert _matches_pairing_family("tool_result's tool_id not found") is not None

    def test_tool_call_id_is_invalid_signature_matches(self):
        assert _matches_pairing_family("tool call id is invalid") is not None
        assert _matches_pairing_family("tool call id was missing") is not None
        assert _matches_pairing_family("invalid tool call id") is not None

    def test_must_be_followed_by_family_matches(self):
        assert _matches_pairing_family(
            "tool calls must be followed by tool messages"
        ) is not None
        assert _matches_pairing_family("unanswered tool call") is not None

    def test_rejects_duplicated_tool_call(self):
        assert _matches_pairing_family("duplicated tool call") is None

    def test_rejects_duplicate_function_name(self):
        assert _matches_pairing_family("duplicate function name") is None

    def test_rejects_tool_result_id(self):
        assert _matches_pairing_family("tool result id") is None

    def test_rejects_tool_call_arguments_are_invalid(self):
        assert _matches_pairing_family("tool call arguments are invalid") is None

    # M10B
    def test_family_does_not_match_usage_limit_bodies(self):
        bodies = [
            "Rate limit exceeded, please retry after 60 seconds",
            "You have exceeded your quota for the day",
            "usage limit reached",
            "insufficient_quota",
        ]
        for b in bodies:
            assert _matches_pairing_family(b) is None, b

    def test_family_not_substring_of_bad_params_shape(self):
        # config bad-params shape-ish text
        shape = "invalid params, missing required field 'messages'"
        assert _matches_pairing_family(shape) is None

    # M11
    def test_canonical_signature_wins_over_new_signatures(self):
        msg = (
            "tool call result does not follow tool call AND duplicate tool call id: x"
        )
        # pinned first on raw
        pinned = _matches_pairing_invalid(msg)
        assert pinned == "tool call result does not follow tool call"
        assert pinned is not None

        # M11 fix iteration — the REPORTED signature: for a body carrying
        # BOTH the canonical phrase and a family phrase, the classifier's
        # channel block must report the CANONICAL signature. Reordering
        # the two matcher passes (family first) flips the reported
        # signature to the family label ⇒ the stated RED.
        import openai
        from unittest.mock import MagicMock

        from langchain_core.messages import HumanMessage

        from daemon.llm_error_classifier import classify_llm_errors

        class _BothPhrasesFake:
            def invoke(self, messages, **kwargs):
                req = MagicMock()
                raise openai.APIError(
                    message=msg,
                    request=req,
                    body={"error": {"message": msg, "code": 2013}},
                )

        wrapped = classify_llm_errors(_BothPhrasesFake())
        with pytest.raises(ToolPairingInvalidError) as exc_info:
            wrapped.invoke([HumanMessage(content="hi")])
        assert exc_info.value.signature == (
            "tool call result does not follow tool call"
        ), (
            "M11: the canonical body must report the CANONICAL signature, "
            f"got the family rule {exc_info.value.signature!r}"
        )

    # M36
    def test_four_pinned_literals_are_byte_identical(self):
        from daemon.llm_error_classifier import ToolPairingInvalidError

        expected = (
            "tool call result does not follow tool call",
            "messages with role 'tool' must be a response to a preceeding message with 'tool_calls'",
            'messages with role "tool" must be a response to a preceeding message with "tool_calls"',
            "invalid parameter: messages with role 'tool'",
        )
        assert ToolPairingInvalidError.SIGNATURES == expected
        # canonical body still reports canonical
        assert _matches_pairing_invalid(
            "openai: invalid params, tool call result does not follow tool call (2013)"
        ) == "tool call result does not follow tool call"

    # M39
    def test_message_extraction_ladder_never_raises(self):
        class E(Exception):
            def __init__(self, body=None):
                super().__init__("boom")
                self.body = body
                self.code = None

        # str(e) path
        e1 = E()
        assert _extract_provider_message(e1) == "boom"
        # envelope body path
        e2 = E(body={"error": {"message": "tool call result does not follow tool call"}})
        assert _extract_provider_message(e2) == "tool call result does not follow tool call"
        # Mapping.get("message") path
        e3 = E(body={"message": "duplicate tool call id: x"})
        assert _extract_provider_message(e3) == "duplicate tool call id: x"
        # None body
        e4 = E(body=None)
        assert _extract_provider_message(e4) == "boom"
        # non-mapping body
        e5 = E(body="not a mapping")
        assert _extract_provider_message(e5) == "boom"
        # missing key
        e6 = E(body={})
        assert _extract_provider_message(e6) == "boom"
        # empty body string
        e7 = E(body={"error": {"message": ""}})
        assert _extract_provider_message(e7) == "boom"

    def test_channel_block_precedence_over_usage_limit_and_transient(self):
        # Source-order assertion: pairing block appears after usage-limit
        # check and transient wrapper in the bare APIError branch.
        path = os.path.join(
            os.path.dirname(__file__), "..", "..", "..", "daemon", "llm_error_classifier.py"
        )
        # resolve relative to repo root instead
        repo = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
        src = open(os.path.join(repo, "daemon", "llm_error_classifier.py")).read()
        i_usage = src.find("_matches_usage_limit(str(e))")
        i_wrapper = src.find("classify_transient_apierror_body(e)")
        i_pairing = src.find("F28 (P3): pairing check")
        assert i_usage != -1 and i_wrapper != -1 and i_pairing != -1
        assert i_usage < i_wrapper < i_pairing

    # A2 pin
    def test_classifier_config_import_cycle_free_both_orders(self):
        repo = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
        env = dict(os.environ)
        env["ENSEMBLE_SELF_ENV"] = "dev"
        env["PYTHONPATH"] = repo
        for order in ("classifier_first", "config_first"):
            if order == "classifier_first":
                code = "import daemon.llm_error_classifier; import daemon.config; print('OK')"
            else:
                code = "import daemon.config; import daemon.llm_error_classifier; print('OK')"
            r = subprocess.run(
                [sys.executable, "-c", code],
                cwd=repo,
                env=env,
                capture_output=True,
                text=True,
            )
            assert r.returncode == 0, (order, r.stderr)


def test_secret_redaction_helper():
    from daemon.llm_error_classifier import _redact_secret_shaped_tokens

    out = _redact_secret_shaped_tokens("key=sk-abcdefghijklmnopqrstuvwxyz payload")
    assert "sk-abcdefghijklmnopqrstuvwxyz" not in out


def test_secret_redaction_covers_underscored_prefixes():
    """Y4 — N3's ``\\b`` anchor could not fire after ``_``.

    ``_`` is a WORD character, so ``\\b`` never matched between the
    ``_`` and the keyword: ``api_key_abcdefgh123456`` shipped
    UNREDACTED. The negative lookbehind fixes it — while an embedded
    keyword inside an innocuous word stays untouched.

    MUTATION (matrix row M57): restore the ``\\b`` anchor ⇒ RED: the
    secret-shaped token survives.
    """
    from daemon.llm_error_classifier import _redact_secret_shaped_tokens

    out = _redact_secret_shaped_tokens("api_key_abcdefgh123456")
    assert "abcdefgh123456" not in out, (
        f"a secret-shaped token must be redacted; got {out!r}"
    )
    assert "[REDACTED]" in out

    # The N3 twin: a keyword embedded in an innocuous word must NOT be
    # redacted (the ``monkey…`` → ``key…`` false positive stays closed).
    untouched = _redact_secret_shaped_tokens("monkeybusiness1234")
    assert "monkeybusiness1234" in untouched, (
        f"an innocuous word must not be redacted; got {untouched!r}"
    )
    assert "[REDACTED]" not in untouched


def test_secret_redaction_covers_hyphenated_values():
    """Y4 — the hyphenated value form (``sk-live-…``) is redacted too."""
    from daemon.llm_error_classifier import _redact_secret_shaped_tokens

    out = _redact_secret_shaped_tokens("sk-live-abcdefghijklmnop")
    assert "abcdefghijklmnop" not in out, (
        f"a hyphenated secret must be redacted; got {out!r}"
    )
    assert "[REDACTED]" in out
