"""Pin the Shared Meta KV render budget's REAL shed policy.

btcost-r2-m7-review-fix D3: the budget block in
:func:`daemon.services.context_messages.build_shared_meta_kv_message` used
to carry a dead sort (a value-length ordering immediately overwritten by
``sorted(..., reverse=True)``). The EFFECTIVE policy is, and was,
**DESCENDING KEY-NAME order**: the greatest key name is shed first until
the escaped body fits ``KV_RENDER_SECTION_CAP_CHARS``, and the number of
shed keys is counted in the synthetic tail key
``KV_RENDER_OMITTED_TAIL_KEY`` (``_omitted_kv_keys``).

These pins lock that policy so the dead sort cannot come back silently.
Hermetic and fast: no DB, no network, no registry warm-up.
"""

from __future__ import annotations

import json
import logging
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from daemon.services.context_block import escape_for_context_block
from daemon.services.context_messages import (
    KV_RENDER_KEY_CAP_CHARS,
    KV_RENDER_OMITTED_TAIL_KEY,
    KV_RENDER_SECTION_CAP_CHARS,
    build_shared_meta_kv_message,
)


# Keys whose names descend ``kv_zz`` > ``kv_mm`` > ``kv_aa``; each value is
# over the per-key cap so the capped payload is large enough to overflow the
# section cap.
_SEED = {
    "kv_aa": "a" * (KV_RENDER_KEY_CAP_CHARS + 500),
    "kv_mm": "m" * (KV_RENDER_KEY_CAP_CHARS + 500),
    "kv_zz": "z" * (KV_RENDER_KEY_CAP_CHARS + 500),
}


def _rendered_body(msg) -> dict:
    """Parse the emitted block body back into the rendered KV dict."""
    content = msg.content
    body = content.split("\n\n", 1)[1]
    return json.loads(
        body.replace("\\u0026", "&").replace("\\u003c", "<").replace("\\u003e", ">")
    )


def _rendered_key_names(msg) -> set[str]:
    # Key names survive verbatim in the compact JSON (only the values are
    # capped), so a name-presence scan is exact.
    return {k for k in _SEED if f'"{k}":' in msg.content}


def test_seed_really_overflows_the_section_cap() -> None:
    """Non-vacuous fixture: the escaped compact body exceeds the cap."""
    full = json.dumps(_SEED, sort_keys=True, separators=(",", ":"))
    assert len(escape_for_context_block(full)) > KV_RENDER_SECTION_CAP_CHARS


def test_shed_order_is_descending_key_name() -> None:
    """The keys that disappear are exactly the greatest key names first."""
    msg = build_shared_meta_kv_message(dict(_SEED), stable_id="kv:shed-order")
    assert msg is not None

    rendered = _rendered_key_names(msg)
    shed = set(_SEED) - rendered

    # At least one key was shed, and the survivor set is a PREFIX of the
    # ascending order (i.e. shedding walked descending).
    assert shed, "fixture must force the section cap to shed at least one key"
    expected_shed = set(sorted(_SEED, reverse=True)[: len(shed)])
    assert shed == expected_shed, (
        "shed keys must be the greatest key names first "
        f"(descending order); got {sorted(shed)}, expected {sorted(expected_shed)}"
    )


def test_tail_key_counts_the_shed_keys() -> None:
    """``_omitted_kv_keys`` carries the exact count of shed keys."""
    msg = build_shared_meta_kv_message(dict(_SEED), stable_id="kv:shed-count")
    assert msg is not None

    parsed = _rendered_body(msg)
    shed = set(_SEED) - _rendered_key_names(msg)

    assert KV_RENDER_OMITTED_TAIL_KEY in parsed
    assert parsed[KV_RENDER_OMITTED_TAIL_KEY] == len(shed)
    assert parsed[KV_RENDER_OMITTED_TAIL_KEY] >= 1


def test_warning_names_the_real_policy(caplog) -> None:
    """The WARNING names the cap, the count and the descending-key-name order."""
    with caplog.at_level(logging.WARNING):
        msg = build_shared_meta_kv_message(dict(_SEED), stable_id="kv:shed-warn")
    assert msg is not None

    warnings = [
        r.getMessage()
        for r in caplog.records
        if "shared_meta_kv escaped body exceeds" in r.getMessage()
    ]
    assert len(warnings) == 1
    warning = warnings[0]
    assert str(KV_RENDER_SECTION_CAP_CHARS) in warning
    assert "descending key-name order" in warning
    assert "lowest-priority" not in warning
    dropped = int(re.search(r"dropped (\d+) key", warning).group(1))
    assert dropped == len(set(_SEED) - _rendered_key_names(msg))
