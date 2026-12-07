"""Regression: ``estimate_tokens`` must never raise on cl100k special tokens.

Control in BOTH directions:
  * a payload CONTAINING a special token must NOT raise and yields a sane
    count (the harm-stopper);
  * a CLEAN payload must yield a count IDENTICAL to the pre-fix
    ``encoder.encode()`` result — no silent drift in the token estimate.
"""

from __future__ import annotations

import pytest
import tiktoken

from daemon.loader import estimate_tokens

_ENC = tiktoken.get_encoding("cl100k_base")

_TOKEN = "<|endoftext|>"

# Representative REAL payloads (deliberately not a trivial string). All are
# well below the 16 KiB chunking threshold, so the exact (non-chunked) path
# is the one under test here.
_CLEAN_PAYLOADS = [
    ("prose", "The quick brown fox jumps over the lazy dog. " * 40),
    ("json", '{"id": 42, "items": [{"k": "v"}], "nested": {"flag": true}} ' * 20),
    ("code", "def f(x):\n    return x * 2\n\nfor i in range(10):\n    print(f(i))\n" * 20),
    ("base64", "QUJDREVGR0hJSktMTU5PUFFSU1RVVldYWVo=" * 15),
    ("unicode", "h\u00e9llo w\u00f6rld \u2014 \u65e5\u672c\u8a9e\u306e\u30c6\u30ad\u30b9\u30c8 \u2014 \U0001F600\U0001F680 " * 10),
]


def test_special_token_payload_does_not_raise():
    """(a) A payload containing a special token does not raise; sane count."""
    payload = f"hello {_TOKEN} world"
    n = estimate_tokens(payload)  # MUST NOT raise
    assert isinstance(n, int)
    assert n > 0
    # The special token is counted as ordinary text (encode_ordinary basis).
    assert n == len(_ENC.encode_ordinary(payload))


@pytest.mark.parametrize(
    "name,payload", _CLEAN_PAYLOADS, ids=[p[0] for p in _CLEAN_PAYLOADS]
)
def test_clean_payload_no_drift(name, payload):
    """(b) A clean payload counts IDENTICALLY to today's encoder.encode()."""
    assert estimate_tokens(payload) == len(_ENC.encode(payload)), name
