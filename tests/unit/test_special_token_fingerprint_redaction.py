"""Diagnostic-twin regression: special tokens are fingerprinted, never mangled.

The operator requirement: read the log line and know WHICH special token
matched WITHOUT the raw token ever appearing. The raw ``<|...|>`` token does
not survive transport (an HTML strip deletes it, rendering EMPTY), so the fix
emits a fingerprint before any strip.

Controls are bidirectional:
  * (c/c') the exact tiktoken ValueError string, through EACH of the three
    ``_truncate_error`` helpers, yields a NON-EMPTY fingerprint and contains
    NO ``<``, NO ``>`` and NO raw token literal;
  * (d') a CLEAN HTML string still strips to the same output as today;
  * (e)  a clean payload produces NO fingerprint / NO warning (no spurious
    firing).
"""

from __future__ import annotations

import logging

import pytest
import tiktoken

from daemon._special_token_fingerprint import (
    find_special_tokens,
    fingerprint_special_tokens,
)
from daemon.loader import estimate_tokens
import daemon.loader as _loader_mod

# Three production manglers (each historically ran re.sub(r"<[^>]+>", "")).
from daemon.llm_error_classifier import _truncate_error as _trunc_err_classifier
from daemon.services.message_processing_errors import (
    _truncate_error as _trunc_err_msgproc,
)
from daemon.services.worker_pool import _truncate_error as _trunc_err_worker

_ENC = tiktoken.get_encoding("cl100k_base")

# Endoftext fingerprint prefix (sha256 of b"<|endoftext|>") is an authority.
_ENDOFTEXT_SHA = "3d0c1cf596181258"


def _real_tiktoken_error_string() -> str:
    """The EXACT multi-line ValueError text tiktoken raises (captured live)."""
    try:
        _ENC.encode("x <|endoftext|> y")
    except ValueError as exc:  # noqa: PERF203 — the raise IS the capture
        return str(exc)
    raise AssertionError("expected tiktoken to raise on a special token")


_ERR = _real_tiktoken_error_string()

# Each helper: (id, callable taking the raw error string). The classifier
# helper accepts Exception|str; pass a ValueError to match its real callers.
_HELPERS = [
    ("worker_pool", lambda s: _trunc_err_worker(s)),
    ("message_processing_errors", lambda s: _trunc_err_msgproc(s)),
    ("llm_error_classifier", lambda s: _trunc_err_classifier(ValueError(s))),
]


@pytest.fixture(autouse=True)
def _reset_estimate_warn_throttle():
    # Base-safe: absent on the pre-fix tree (bite-demo runs reach assertions).
    state = getattr(_loader_mod, "_special_token_warn_last", None)
    if state is not None:
        state.clear()
    yield


@pytest.mark.parametrize("name,fn", _HELPERS, ids=[h[0] for h in _HELPERS])
def test_truncate_error_fingerprints_token(name, fn):
    """(c') Each mangler: fingerprint present, no raw token, no angle brackets."""
    out = fn(_ERR)
    assert out, f"{name}: output must be non-empty"
    assert "cl100k_special" in out, f"{name}: missing fingerprint: {out!r}"
    assert _ENDOFTEXT_SHA in out, f"{name}: missing sha prefix: {out!r}"
    # The raw token literal MUST NOT survive, and no angle brackets either.
    assert "<|endoftext|>" not in out, f"{name}: raw token leaked: {out!r}"
    assert "<" not in out, f"{name}: '<' leaked: {out!r}"
    assert ">" not in out, f"{name}: '>' leaked: {out!r}"


@pytest.mark.parametrize("name,fn", _HELPERS, ids=[h[0] for h in _HELPERS])
def test_truncate_error_clean_html_unchanged(name, fn):
    """(d') A clean HTML error still strips exactly as today ('bold error')."""
    assert fn("<b>bold</b> error") == "bold error", name


def test_fingerprint_has_no_brackets_and_identifies_token():
    fp = fingerprint_special_tokens("a <|endoftext|> b")
    assert "cl100k_special idx=1 len=13 sha256=" + _ENDOFTEXT_SHA in fp
    assert "<" not in fp and ">" not in fp


def test_no_fingerprint_when_clean_negative_control():
    """(e) Clean text: no fingerprint, no find() hits, estimate() no warning."""
    assert fingerprint_special_tokens("plain text, no tokens here") == (
        "plain text, no tokens here"
    )
    assert find_special_tokens("plain text, no tokens here") == []


def test_estimate_emits_fingerprint_warning_not_raw_token(caplog):
    """(c) The estimate path logs a transport-safe fingerprint at WARNING."""
    caplog.set_level(logging.WARNING, logger="daemon.loader")
    n = estimate_tokens("hello <|endoftext|> world")
    assert n > 0
    msgs = [r.getMessage() for r in caplog.records if r.levelno >= logging.WARNING]
    hits = [m for m in msgs if "cl100k_special" in m]
    assert hits, f"no fingerprint WARNING emitted; got {msgs!r}"
    line = hits[0]
    assert _ENDOFTEXT_SHA in line
    assert "<|endoftext|>" not in line
    assert "<" not in line and ">" not in line


def test_estimate_clean_payload_no_warning_negative_control(caplog):
    """(e) A clean payload emits NO special-token warning (no spurious fire)."""
    caplog.set_level(logging.WARNING, logger="daemon.loader")
    estimate_tokens("The quick brown fox jumps over the lazy dog. " * 20)
    assert not [r for r in caplog.records if "cl100k_special" in r.getMessage()]
