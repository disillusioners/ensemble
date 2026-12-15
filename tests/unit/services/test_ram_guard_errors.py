"""Substrate tier — the envelope producer and the event-payload allow-list
(test-plan §3.1, cases B2/B4-equivalents and the §4.3 negative space).

The key sets are pinned EXACTLY and ORDERED (§15 B2 / B3) and the
negative space is enforced AT THE PRODUCER (§4.3 / T17).
"""

from __future__ import annotations

import json
from datetime import datetime

from daemon.services.ram_guard.ceiling import RAM_GUARD_CEILING_FLOOR_BYTES
from daemon.services.ram_guard.errors import (
    ENVELOPE_KEYS,
    EVENT_ONLY_KEYS,
    EVENT_PAYLOAD_KEYS,
    MESSAGE_TEMPLATE,
    RAM_LIMIT_EXCEEDED_CODE,
    _epoch_to_iso,
    build_ram_envelope_payload,
    build_ram_event_payload,
    format_ram_envelope,
)
from daemon.services.ram_guard.verdict import SpawnRecord

MIB = 1024 * 1024


def make_record(**overrides) -> SpawnRecord:
    kwargs = dict(
        tracking_id="t-1",
        instance_id="i-1",
        lane="bash",
        pid=100,
        pgid=500,
        start_time_jiffies=4242,
        ceiling_bytes=3072 * MIB,
        poll_interval_ms=200,
        grace_ms=250,
    )
    kwargs.update(overrides)
    record = SpawnRecord(**kwargs)
    record.state = "KILLED"
    record.reason = "killed:ladder"
    record.metric = "summed_rss_bytes"
    record.trigger_metric = "summed_rss_bytes"
    record.trigger = "rss_threshold"
    record.observed_peak_bytes = 4096 * MIB
    record.peak_is_lower_bound = True
    record.under_report_bound_bytes = 128 * MIB
    record.confirmed_pss_bytes = 3500 * MIB
    record.tree_complete = True
    record.members_total = 9
    record.members_killable = 8
    record.members_unreachable = 1
    record.unreadable_pids = (101, 102)
    record.gone_pids = (103,)
    record.breach_at = 111.0
    record.killed_at = 112.0
    return record


# ── B2 — the envelope key set ──────────────────────────────────────────────


def test_envelope_key_set_is_the_exact_ordered_list():
    """§15 B2 — the envelope key set, ordered, exact.

    **v0.32.49 (the measured-anchored ledger, §5.1):** the 30-key set
    grows to 36 — the six budget-truth keys are inserted AFTER
    ``budget`` and BEFORE ``capability`` (the 2026-12-08 D4 group stays
    contiguous; the 3-key prefix and the message tail stay in place).
    Order-preserved append/insert; nothing was removed.

    **C2 (the refusal's holder view):** 36 → 38 — ``holders_total`` and
    ``holders`` are inserted AFTER ``capability`` and BEFORE ``message``
    (the message stays LAST).
    """
    assert ENVELOPE_KEYS == (
        "ok",
        "code",
        "surface",
        "reason",
        "limit_bytes",
        "rearm_threshold_bytes",
        "observed_peak_bytes",
        "peak_is_lower_bound",
        "poll_interval_ms",
        "metric",
        "trigger_metric",
        "confirmed_pss_bytes",
        "under_report_bound_bytes",
        "pid",
        "pgid",
        "tree_complete",
        "members_total",
        "members_killable",
        "members_unreachable",
        "grace_ms",
        "killed_at",
        "ram_breach_observed",
        "coincident_timeout",
        "timeout_seconds",
        # ── The 2026-12-08 tool-level keys (the 25 above keep their
        # relative order; the MESSAGE stays last — the house shape) ──
        "containment",
        "unit",
        "ceiling_source",
        "budget",
        # ── The measured-anchored truth keys (v0.32.49) ──
        "ts",
        "ts_iso",
        "reservation_bytes",
        "measured_bytes",
        "admission_floor_bytes",
        "budget_kind",
        "capability",
        # ── C2 — the refusal's HOLDER view (the TOP holders by paper) ──
        "holders_total",
        "holders",
        "message",
    )
    assert len(ENVELOPE_KEYS) == 38


def test_rearm_threshold_sits_immediately_after_limit_bytes():
    """``rearm_threshold_bytes`` sits immediately after ``limit_bytes``."""
    keys = list(ENVELOPE_KEYS)
    assert keys.index("rearm_threshold_bytes") == keys.index("limit_bytes") + 1


def test_envelope_payload_keys_match_the_pinned_set():
    """The producer emits EXACTLY the pinned key set, in order."""
    payload = build_ram_envelope_payload(make_record())
    assert tuple(payload.keys()) == ENVELOPE_KEYS


def test_surface_strings_are_pinned_char_for_char():
    """arch §2 DQ6 (and plan-overview.md:481) — the surface vocabulary.

    The contract pins ``surface="bash.exec"|"proc.exec"`` — the proc
    lane's surface is ``proc.exec``, NOT a tool-name variant.  This
    assertion was MISSING in the first round, which is how a
    ``"proc.run"`` deviation shipped.
    """
    from daemon.services.ram_guard.errors import SURFACE_BY_LANE

    assert SURFACE_BY_LANE == {
        "bash": "bash.exec",
        "proc": "proc.exec",
    }
    bash = build_ram_envelope_payload(make_record(lane="bash"))
    proc = build_ram_envelope_payload(make_record(lane="proc"))
    assert bash["surface"] == "bash.exec"
    assert proc["surface"] == "proc.exec"
    # The envelope's surface is what the bash return string carries.
    raw = format_ram_envelope(make_record(lane="proc"))
    assert '"surface": "proc.exec"' in raw
    assert "proc.run" not in raw


def test_envelope_three_key_prefix_is_byte_identical_to_the_house_shape():
    """The 3-key house prefix is byte-identical to ``_format_secret_envelope``."""
    raw = format_ram_envelope(make_record())
    assert raw.startswith('{"ok": false, "code": "%s", "surface": "bash.exec"' % RAM_LIMIT_EXCEEDED_CODE)
    parsed = json.loads(raw)
    assert list(parsed.keys())[:3] == ["ok", "code", "surface"]


def test_envelope_numerics_precede_message():
    """The numerics precede ``message`` in the envelope."""
    keys = list(ENVELOPE_KEYS)
    assert keys.index("message") == len(keys) - 1
    for numeric in (
        "limit_bytes",
        "rearm_threshold_bytes",
        "observed_peak_bytes",
        "poll_interval_ms",
        "confirmed_pss_bytes",
        "under_report_bound_bytes",
        "pid",
        "pgid",
        "members_total",
        "members_killable",
        "members_unreachable",
        "grace_ms",
    ):
        assert keys.index(numeric) < keys.index("message")


# ── B3 — the event payload key set ─────────────────────────────────────────


def test_event_payload_key_set_is_the_envelope_plus_exactly_four():
    """§15 B3 — the envelope key set + exactly four event-only keys.

    The 2026-12-08 tool-level fix appended a FIFTH event-only key (the
    work/job reference) so a kill can be attributed to the work that
    caused it; the four original keys and their order are unchanged.
    """
    assert EVENT_ONLY_KEYS == (
        "trigger",
        "state",
        "tracking_id",
        "breach_at",
        "job_ref",
    )
    assert EVENT_PAYLOAD_KEYS == ENVELOPE_KEYS + EVENT_ONLY_KEYS
    assert len(EVENT_PAYLOAD_KEYS) == len(ENVELOPE_KEYS) + 5


def test_event_payload_is_produced_in_the_pinned_order():
    """The event payload projects the listed keys, in that order."""
    payload = build_ram_event_payload(make_record())
    assert tuple(payload.keys()) == EVENT_PAYLOAD_KEYS
    assert payload["trigger"] == "rss_threshold"
    assert payload["state"] == "KILLED"
    assert payload["tracking_id"] == "t-1"
    assert payload["breach_at"] == 111.0


def test_event_payload_never_copies_a_key_off_the_list():
    """A key that is not on the list is NEVER copied.

    The bus persists ``data`` UNSANITIZED — the allow-list MUST be
    enforced at the producer.
    """
    record = make_record()
    record.members = (100, 101, 102)
    payload = build_ram_event_payload(record)
    for forbidden in (
        "members",
        "unreadable_pids",
        "gone_pids",
        "instance_id",
        "lane",
        "start_time_jiffies",
        "samples",
        "enumeration_failures",
        "rearm_count",
        "confirm_count",
        "last_confirm_rss_bytes",
        "sample_totals",
        "claim_token",
        "group_member_count",
    ):
        assert forbidden not in payload


def test_event_payload_is_a_fresh_mapping_each_call():
    """No code path may mutate the returned dict before it reaches the bus."""
    record = make_record()
    first = build_ram_event_payload(record)
    first["state"] = "MUTATED"
    second = build_ram_event_payload(record)
    assert second["state"] == "KILLED"


# ── The negative space (T17 / §4.3) ────────────────────────────────────────


def test_negative_space_is_enforced_at_the_producer():
    """No argv, env, output, secret ids, per-member lists or paths.

    The producer's allow-list is the enforcement point: every published
    value is a number, a boolean, ``None`` or the fixed message text.
    """
    record = make_record()
    record.reason = "killed:ladder"
    payload = build_ram_event_payload(record)
    for key, value in payload.items():
        if key == "message":
            assert isinstance(value, str)
            continue
        if key == "budget":
            # The budget BLOCK is numbers only (the fleet/lane limits,
            # the reservations, the remaining bytes) — never a path, a
            # command or an identifier.
            assert isinstance(value, dict)
            for budget_key, budget_value in value.items():
                assert isinstance(budget_key, str)
                assert budget_value is None or isinstance(
                    budget_value, (int, float, bool)
                ), (budget_key, budget_value)
            continue
        assert value is None or isinstance(value, (int, float, bool, str)), (key, value)
    # The only strings are the fixed vocabulary — never a path, a
    # command or a repr.
    strings = {k: v for k, v in payload.items() if isinstance(v, str)}
    #
    # THE RE-CUT (2026-12-08): the tool-level envelope added three
    # vocabulary strings (``containment`` / ``ceiling_source`` /
    # ``capability``).  The allow-list is EXTENDED, and each new string
    # is pinned to its OWN closed vocabulary below — so the negative
    # space still holds (a path or a command can never appear in any of
    # them).  THE MEASURED-ANCHORED LEDGER (v0.32.49) adds two more:
    # ``budget_kind`` (a closed three-word vocabulary) and ``ts_iso``
    # (an ISO-8601 UTC instant — pinned to its SHAPE below).
    assert set(strings) <= {
        "code",
        "surface",
        "reason",
        "metric",
        "trigger_metric",
        "state",
        "tracking_id",
        "trigger",
        "message",
        "containment",
        "ceiling_source",
        "capability",
        "ts_iso",
        "budget_kind",
        # ── C2 — the refusal's HOLDER view ──
        # One rendered token (ids + numbers, comma-separated): the shape
        # checks below police it like every other string in the envelope.
        "holders",
    }
    assert payload["containment"] in (
        "",
        "service",
        "tracked",
        "unavailable",
        "none",
    ), payload["containment"]
    assert payload["ceiling_source"] in (
        "",
        "mem-available",
        "floor-fallback",
        "explicit",
        "fleet-budget",
    ), payload["ceiling_source"]
    assert payload["budget_kind"] in (
        "",
        "measured",
        "projection",
        "inconsistent",
    ), payload["budget_kind"]
    # ``ts_iso`` is a closed SHAPE: an ISO-8601 UTC instant ending in Z.
    ts_iso = payload["ts_iso"]
    assert isinstance(ts_iso, str) and ts_iso.endswith("Z")
    assert "T" in ts_iso and " " not in ts_iso, ts_iso
    datetime.strptime(ts_iso, "%Y-%m-%dT%H:%M:%S.%fZ")
    assert payload["capability"] == "" or (
        "platform=" in payload["capability"]
        and "unavailable" in payload["capability"]
    ), payload["capability"]
    for key, value in strings.items():
        if key == "message":
            continue
        assert "/" not in value
        assert "Traceback" not in value
        assert " " not in value  # a single token — a flag, a path or a
        # secret would carry whitespace or a separator


def test_message_template_is_the_pinned_clause():
    """§15 B10 — the message clause, verbatim."""
    assert MESSAGE_TEMPLATE == (
        "The enforced trigger threshold was {threshold_mib} MiB (the resolved "
        "ceiling is {limit_mib} MiB); when the summed-RSS metric over-counts "
        "shared pages the threshold is re-armed above the ceiling and the kill "
        "decision is always made on the shared-page total."
    )


def test_message_interpolates_numbers_only():
    """The message carries numeric interpolation only — no argv path."""
    record = make_record()
    message = build_ram_envelope_payload(record)["message"]
    assert "3072 MiB" in message  # the resolved ceiling
    assert "MiB" in message
    assert "{" not in message and "}" not in message


def test_message_reports_the_rearmed_threshold_when_armed():
    """The enforced threshold is the RE-ARMED one when armed."""
    record = make_record()
    record.rearm_threshold_bytes = 3072 * MIB + 32 * MIB
    message = build_ram_envelope_payload(record)["message"]
    assert "3104 MiB" in message
    assert "3072 MiB" in message


def test_envelope_reports_the_resolved_ceiling_as_limit_bytes():
    """``limit_bytes`` is the RESOLVED ceiling (derived or explicit)."""
    record = make_record(ceiling_bytes=8367 * MIB)
    payload = build_ram_envelope_payload(record)
    assert payload["limit_bytes"] == 8367 * MIB
    # The re-arm threshold is 0 (never None) when unarmed.
    assert payload["rearm_threshold_bytes"] == 0

def test_default_ram_breach_observed_false():
    import inspect
    from daemon.services.ram_guard.errors import build_ram_envelope_payload, format_ram_envelope
    assert inspect.signature(build_ram_envelope_payload).parameters['ram_breach_observed'].default is False
    assert inspect.signature(format_ram_envelope).parameters['ram_breach_observed'].default is False

def test_killed_envelope_carries_ram_breach_observed_true():
    """Kill path (bash.py:1685/:1792, errors.py:221) passes True explicitly."""
    rec = make_record()
    # caller passes True as the kill path does (bash.py:1685/:1792,
    # errors.py:221). Each assertion proves only what its line states:
    #   - with ram_breach_observed=True the payload carries True;
    #   - with no caller arg the default (False) is used.
    # The proc surface is pinned separately in
    # test_ram_guard_breachless_refusal.py and test_proc_ram_guard.py.
    payload = build_ram_envelope_payload(rec, ram_breach_observed=True)
    assert payload["ram_breach_observed"] is True
    default_payload = build_ram_envelope_payload(rec)
    assert default_payload["ram_breach_observed"] is False


# ── The measured-anchored truth keys (v0.32.49, §5.1/§5.2) ─────────────────


def test_kill_envelope_carries_the_measured_anchored_truth_keys():
    """The kill envelope's ts / ts_iso / reservation / measured / floor / kind."""
    record = make_record()
    record.killed_at = 112.0
    record.reservation_bytes = 556 * MIB  # the ledger's derived paper
    payload = build_ram_envelope_payload(record)
    assert payload["ts"] == 112.0  # the breach time, not the build time
    assert payload["ts_iso"] == _epoch_to_iso(112.0)
    assert payload["reservation_bytes"] == 556 * MIB
    assert payload["measured_bytes"] == 4096 * MIB  # the observed peak
    assert payload["budget_kind"] == "measured"


def test_kill_envelope_ts_falls_back_to_breach_at_then_build_time():
    record = make_record()
    record.killed_at = None
    record.breach_at = 111.0
    payload = build_ram_envelope_payload(record)
    assert payload["ts"] == 111.0
    # Neither time on the record ⇒ the build time (a real float).
    record.breach_at = None
    payload2 = build_ram_envelope_payload(record)
    assert isinstance(payload2["ts"], float) and payload2["ts"] > 0


def test_refusal_envelope_tells_the_budget_truth():
    """The §5.2 refusal shape: rearm 0, containment none, the four truth keys.

    The truth keys fill from the admission's budget block — the shape
    the bash/proc lanes already pass, with NO call-site change.
    """
    import json as _json

    from daemon.services.ram_guard.errors import build_refusal_envelope

    budget_block = {
        "fleet_limit_bytes": 6313601925,
        "fleet_reserved_bytes": 2147483648,
        "fleet_remaining_bytes": 0,
        "lane_limit_bytes": 4735201443,
        "lane_reserved_bytes": 1073741824,
        "execution_ceiling_bytes": 0,
        "fleet_measured_bytes": 0,
        "fleet_unmeasured_bytes": 2147483648,
        "admission_floor_bytes": RAM_GUARD_CEILING_FLOOR_BYTES,
        "budget_kind": "projection",
    }
    raw = build_refusal_envelope(
        "budget-reservation-saturated",
        surface="bash.exec",
        ceiling_source="fleet-budget",
        budget=budget_block,
        containment="none",
    )
    payload = _json.loads(raw)
    assert tuple(payload.keys()) == ENVELOPE_KEYS
    assert len(ENVELOPE_KEYS) == 38
    assert payload["reason"] == "budget-reservation-saturated"
    # The refusal arms NO watch — 0, never a copy of the ceiling.
    assert payload["rearm_threshold_bytes"] == 0
    # NOTHING was armed — "unavailable" stays reserved for the
    # enforcer-absent refusal (a different fact).
    assert payload["containment"] == "none"
    # The ceiling_source describes the REFUSAL.
    assert payload["ceiling_source"] == "fleet-budget"
    # The four truth keys, from the budget block.
    assert payload["reservation_bytes"] == 2147483648
    assert payload["measured_bytes"] == 0
    assert payload["admission_floor_bytes"] == RAM_GUARD_CEILING_FLOOR_BYTES
    assert payload["budget_kind"] == "projection"
    # The timestamps are present and consistent.
    assert isinstance(payload["ts"], float) and payload["ts"] > 0
    assert payload["ts_iso"] == _epoch_to_iso(payload["ts"])
    # The measured shortage shape fills its own kind.
    measured_block = dict(budget_block, budget_kind="measured",
                          fleet_measured_bytes=6 * 1024 * MIB)
    payload_m = _json.loads(
        build_refusal_envelope(
            "budget-exhausted",
            surface="proc.exec",
            ceiling_source="fleet-budget",
            budget=measured_block,
            containment="none",
        )
    )
    assert payload_m["budget_kind"] == "measured"
    assert payload_m["measured_bytes"] == 6 * 1024 * MIB


def test_pre_spawn_refusal_reasons_gains_the_saturated_reason():
    from daemon.services.ram_guard.errors import (
        PRE_SPAWN_REFUSAL_REASONS,
        is_refusal_reason,
    )

    assert "budget-reservation-saturated" in PRE_SPAWN_REFUSAL_REASONS
    assert is_refusal_reason("budget-reservation-saturated") is True
    assert is_refusal_reason("budget-exhausted") is True


def test_the_reason_vocabulary_gains_the_saturated_code():
    from daemon.services.ram_guard.reasons import (
        REASON_BUDGET_RESERVATION_SATURATED,
        REASON_SET,
        is_permanent_refusal,
        is_transient_refusal,
    )

    assert REASON_BUDGET_RESERVATION_SATURATED == "budget-reservation-saturated"
    assert REASON_SET[-1] == REASON_BUDGET_RESERVATION_SATURATED
    # An ADMISSION refusal — never a kill-lattice state.
    assert is_transient_refusal(REASON_BUDGET_RESERVATION_SATURATED) is False
    assert is_permanent_refusal(REASON_BUDGET_RESERVATION_SATURATED) is False


def test_the_ceiling_source_vocabulary_gains_the_fleet_budget_refusal():
    from daemon.services.ram_guard.errors import CEILING_SOURCE_FLEET_BUDGET

    assert CEILING_SOURCE_FLEET_BUDGET == "fleet-budget"
