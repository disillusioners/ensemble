"""AC-A1.2 / AC-A1.3 — the pure, write-once dispatch-intent stamp."""

from __future__ import annotations

import pytest

from daemon.services.dispatch_intent import (
    DISPATCH_INTENT_KEY,
    DispatchIntentConflict,
    build_intent,
    build_inbound_intent,
    intent_kind,
    key_for_inbound,
    key_for_job,
    key_for_schedule,
    key_for_slack_thread,
    key_for_spawn,
    merge_dispatch_intent,
    read_intent,
)


def test_build_intent_shape():
    stamp = build_intent("inbound-message", "mapper-inbound", "intake", "inbound:s:m", 900)
    assert stamp["v"] == 1
    assert stamp["kind"] == "inbound-message"
    assert stamp["reason"] == "mapper-inbound"
    assert stamp["by"] == "intake"
    assert stamp["key"] == "inbound:s:m"
    assert stamp["expected_within_s"] == 900
    assert stamp["minted_at"]


@pytest.mark.parametrize(
    "kind,reason", [("bad", "mapper-inbound"), ("inbound-message", "bad")]
)
def test_closed_vocabularies(kind, reason):
    with pytest.raises(ValueError):
        build_intent(kind, reason, "intake", None, 0)


def test_key_builders():
    assert key_for_inbound("discord", "123") == "inbound:discord:123"
    assert key_for_spawn("p", "c") == "spawn:p:c"
    assert key_for_schedule("s", "t") == "scheduler:s:slot:t"
    assert key_for_job("j") == "job:j"
    assert key_for_slack_thread("w", "c", "t") == "slack-thread:w:c:t"


def test_absent_stamp_reads_unknown():
    assert read_intent(None) is None
    assert read_intent({}) is None
    assert read_intent({DISPATCH_INTENT_KEY: "not-a-dict"}) is None
    assert intent_kind(None) == "unknown"
    assert intent_kind({DISPATCH_INTENT_KEY: {"kind": ""}}) == "unknown"


def test_merge_absent_intent_is_noop_copy():
    metadata = {"source_type": "discord"}
    merged = merge_dispatch_intent(metadata, None)
    assert merged == metadata
    assert merged is not metadata


def test_merge_writes_once_and_same_kind_is_noop():
    stamp = build_intent("spawn-brief", "spawn-tool", "p", "spawn:p:c", 3600)
    merged = merge_dispatch_intent({"source_type": "discord"}, stamp)
    assert merged[DISPATCH_INTENT_KEY]["kind"] == "spawn-brief"
    same_kind = build_intent("spawn-brief", "council-spawn", "p", "spawn:p:c", 3600)
    assert merge_dispatch_intent(merged, same_kind) == merged


def test_conflicting_kind_raises_without_mutating_input():
    stamp = build_intent("none-by-design", "api-spawn", "operator", None, 0)
    merged = merge_dispatch_intent({}, stamp)
    other = build_intent("inbound-message", "mapper-inbound", "intake", "k", 900)
    with pytest.raises(DispatchIntentConflict):
        merge_dispatch_intent(merged, other)
    assert merged[DISPATCH_INTENT_KEY]["kind"] == "none-by-design"


# ── F1 — identity-less inbound stamp carries no key ────────────────────


def test_f1_key_for_inbound_none_id_returns_none():
    assert key_for_inbound("s", None) is None


def test_f1_key_for_inbound_non_none_id_shape():
    assert key_for_inbound("s", "m1") == "inbound:s:m1"


def test_f1_build_inbound_intent_none_id_yields_none_key():
    stamp = build_inbound_intent(
        source_id="s",
        external_msg_id=None,
        force_new=False,
        command=None,
        scheduler_meta=None,
    )
    assert stamp["key"] is None
