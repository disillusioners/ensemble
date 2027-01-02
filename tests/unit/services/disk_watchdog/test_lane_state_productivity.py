"""v0.33.21 — the void classification: "nothing happened" is the SAME
KIND OF THING as what the brake measures.

THE DEFECT (measured, anomalies 5079a01b / 83fb5f6a / 74658687 /
547c4f3b). A reclaim lane that removed 2,010 paths, 657,358,848 B gross
and 41,964 inodes was booked ``no-op`` with ``last_reclaimed_bytes=0``:
the old rule called a lane a void whenever its reclaim sat below
``noop_threshold_bytes`` (1 GiB). The void streak grew 3 → 4, the
consecutive-void cap engaged, and the house's only automated reclaim
lever locked ITSELF out for five hours — over a lane that WORKED. A
byte floor is not a measure of "did anything happen": the brake
measures RECLAIMED BYTES and REAL ACTIONS, so its definition of
"nothing happened" has to live in the same currency.

THE RULE (pinned here). A lane is PRODUCTIVE iff it reclaimed
SOMETHING: a byte figure is PRESENT, the figure is above ZERO, AND a
real action ran (a non-empty action list that is not the sentinel
``["none"]``). A lane that reclaimed NOTHING (no figure, or zero bytes)
— or that ran no real action — is the void (``"no-op"``). A real but
SUB-1 GiB reclaim IS productive. The byte floor is NOT the gate.

THE FROZEN CONTRACT (another module changes these in parallel): the
SIGNATURE of :func:`classify_outcome` and the OUTCOME VOCABULARY are
unchanged — ``"productive"`` / ``"no-op"`` / ``"unknown"`` (plus the
house's ``failed`` / ``self-check-stop`` / ``removed-nothing``) — and
``noop_threshold_bytes`` stays readable with its default (1 GiB) because
the daemon's own config chain parses it.

THE HOUSE ACTIVITY VOCABULARY (the S1-S6 alignment). The settle and the
reclaim-side instrument (``scripts/maintenance/worktree_retire.py``)
must mean the SAME thing by "productive". The instrument's RETIRE
reasons are written from four activity tokens — ``merged-into-latest``,
``porcelain-empty``, ``pushed`` and ``abandoned`` (aged out at 7 d; a
5-7 d tree is REPORT-only, a <5 d tree is BLOCKED) — and the classifier
RECOGNISES them as real actions. The recognition is an ALIGNMENT, NOT a
narrowing: any other real action id stays a real action, so a lane that
removed 2,010 paths under an id this module has never seen cannot book
a void again and re-engage the cap.
"""

from __future__ import annotations

from datetime import datetime, timedelta

#: The reclaim byte floor the daemon ships (1 GiB) — INERT for
#: classification since v0.33.21, kept as the knob's default.
NOOP_THRESHOLD = 1073741824

#: The MEASURED lane: 2,010 paths, 657,358,848 B gross, 41,964 inodes.
#: A real reclaim — well below the old 1 GiB floor.
MEASURED_RECLAIMED_BYTES = 657_358_848

#: A fixed naive-UTC now for the deadline arithmetic.
NOW = datetime(2026, 12, 17, 12, 0, 0)


def _record(engine, outcome, reclaimed, *, lane_ref, now=NOW, **kw):
    """Settle ONE lane outcome into the lane state (the real state machine)."""
    from daemon.services.disk_watchdog.lane_state import record_outcome

    params = dict(
        noop_threshold_bytes=NOOP_THRESHOLD,
        base_s=3600,
        cap_s=21600,
        min_spacing_s=900,
    )
    params.update(kw)
    return record_outcome(
        engine,
        "host:/",
        lane_ref,
        outcome,
        reclaimed,
        now=now,
        **params,
    )


# ── classify_outcome: the measured reclaim is productive ────────────────


def test_a_real_sub_gib_reclaim_with_a_real_action_is_productive():
    """THE MEASURED LANE: 657,358,848 B (657 MB) with a real action.

    Under the old rule this was ``no-op`` (657 MB < 1 GiB) — the lane
    that freed 657 MB and removed 2,010 paths grew the void streak and
    engaged the consecutive-void cap.
    """
    from daemon.services.disk_watchdog.lane_state import classify_outcome

    assert (
        classify_outcome(
            MEASURED_RECLAIMED_BYTES,
            ["/wt/ensemble-src-wt-stage-a"],
            noop_threshold_bytes=NOOP_THRESHOLD,
        )
        == "productive"
    )


def test_a_one_byte_reclaim_with_a_real_action_is_productive():
    """The floor of the productive range: ONE byte is a reclaim."""
    from daemon.services.disk_watchdog.lane_state import classify_outcome

    assert (
        classify_outcome(1, ["rm"], noop_threshold_bytes=NOOP_THRESHOLD)
        == "productive"
    )


def test_reclaimed_nothing_stays_a_void():
    """No figure, or zero bytes — nothing happened, whatever the floor."""
    from daemon.services.disk_watchdog.lane_state import classify_outcome

    # No byte figure at all (the report carried no metrics block).
    assert (
        classify_outcome(None, ["rm"], noop_threshold_bytes=NOOP_THRESHOLD)
        == "no-op"
    )
    # Zero bytes WITH a claimed action: the action freed nothing.
    assert (
        classify_outcome(0, ["rm"], noop_threshold_bytes=NOOP_THRESHOLD)
        == "no-op"
    )
    # Zero bytes, sentinel action.
    assert (
        classify_outcome(0, ["none"], noop_threshold_bytes=NOOP_THRESHOLD)
        == "no-op"
    )
    # A NEGATIVE figure is not a reclaim either.
    assert (
        classify_outcome(-1, ["rm"], noop_threshold_bytes=NOOP_THRESHOLD)
        == "no-op"
    )


def test_a_byte_figure_without_a_real_action_is_a_void():
    """Bytes without an action are not evidence of a removal."""
    from daemon.services.disk_watchdog.lane_state import classify_outcome

    assert (
        classify_outcome(
            MEASURED_RECLAIMED_BYTES, [], noop_threshold_bytes=NOOP_THRESHOLD
        )
        == "no-op"
    )
    assert (
        classify_outcome(
            MEASURED_RECLAIMED_BYTES,
            ["none"],
            noop_threshold_bytes=NOOP_THRESHOLD,
        )
        == "no-op"
    )


def test_the_byte_floor_is_not_the_gate():
    """The knob is INERT: the SAME measurement classifies the SAME way at
    any floor — the classification reads the MEASUREMENT, not the knob."""
    from daemon.services.disk_watchdog.lane_state import classify_outcome

    for floor in (0, 1, 1024, NOOP_THRESHOLD, 1 << 50):
        assert (
            classify_outcome(
                MEASURED_RECLAIMED_BYTES,
                ["rm"],
                noop_threshold_bytes=floor,
            )
            == "productive"
        ), f"floor={floor}"
        assert (
            classify_outcome(0, ["rm"], noop_threshold_bytes=floor) == "no-op"
        ), f"floor={floor}"


# ── record_outcome: the productive downgrade is GONE ─────────────────────


def test_a_productive_lane_really_resets_the_streak(engine):
    """A productive lane resets ``consecutive_noop_lanes`` to 0 and re-arms
    the MIN SPACING deadline — even below the old byte floor."""
    _record(engine, "no-op", 0, lane_ref="lane-1")
    _record(engine, "no-op", 0, lane_ref="lane-2")
    _record(engine, "no-op", 0, lane_ref="lane-3")
    state = _record(
        engine,
        "productive",
        MEASURED_RECLAIMED_BYTES,
        lane_ref="lane-productive",
    )
    assert state.last_outcome == "productive"
    assert state.consecutive_noop_lanes == 0
    assert state.last_reclaimed_bytes == MEASURED_RECLAIMED_BYTES
    assert state.next_auto_dispatch_at == (
        NOW + timedelta(seconds=900)
    ).isoformat()


def test_the_productive_downgrade_is_gone(engine):
    """THE DOWNGRADE MUST GO: a productive claim is recorded AS CLAIMED.

    The old rule rewrote a ``"productive"`` claim below
    ``noop_threshold_bytes`` to ``"no-op"`` — so a lane that really
    reclaimed space grew the streak and armed the doubling backoff.
    """
    state = _record(engine, "productive", 10, lane_ref="lane-x")
    assert state.last_outcome == "productive"
    assert state.consecutive_noop_lanes == 0
    assert state.last_reclaimed_bytes == 10
    assert state.next_auto_dispatch_at == (
        NOW + timedelta(seconds=900)
    ).isoformat()


def test_a_void_lane_still_grows_the_streak(engine):
    """The brake still bites: a lane that reclaimed NOTHING grows the
    streak and arms the doubling backoff."""
    first = _record(engine, "no-op", 0, lane_ref="lane-void-1")
    assert first.consecutive_noop_lanes == 1
    assert first.next_auto_dispatch_at == (NOW + timedelta(seconds=3600)).isoformat()
    second = _record(engine, "no-op", 0, lane_ref="lane-void-2")
    assert second.consecutive_noop_lanes == 2
    assert second.next_auto_dispatch_at == (NOW + timedelta(seconds=7200)).isoformat()


def test_the_settle_is_still_idempotent_per_lane_ref(engine):
    """A repeat settle of the SAME lane ref writes nothing."""
    first = _record(engine, "productive", MEASURED_RECLAIMED_BYTES, lane_ref="lane-i")
    again = _record(engine, "productive", MEASURED_RECLAIMED_BYTES, lane_ref="lane-i")
    assert again == first
    assert again.consecutive_noop_lanes == 0


# ── the frozen contract (another module changes these in parallel) ──────


def test_the_classifier_signature_is_unchanged():
    """The signature is FROZEN: the same parameters, the same kinds."""
    import inspect

    from daemon.services.disk_watchdog.lane_state import classify_outcome

    sig = inspect.signature(classify_outcome)
    assert list(sig.parameters) == [
        "reclaimed_bytes",
        "actions_taken",
        "noop_threshold_bytes",
    ]
    assert (
        sig.parameters["noop_threshold_bytes"].kind
        is inspect.Parameter.KEYWORD_ONLY
    )
    assert sig.parameters["reclaimed_bytes"].default is inspect.Parameter.empty
    assert sig.parameters["actions_taken"].default is inspect.Parameter.empty


def test_the_outcome_vocabulary_is_unchanged():
    """The vocabulary is FROZEN — ``productive`` / ``no-op`` / ``unknown``
    (and the house's ``failed`` / ``self-check-stop`` /
    ``removed-nothing``) all survive."""
    from daemon.services.disk_watchdog.lane_state import OUTCOMES

    assert "productive" in OUTCOMES
    assert "no-op" in OUTCOMES
    assert "unknown" in OUTCOMES
    assert "failed" in OUTCOMES
    assert "self-check-stop" in OUTCOMES
    assert "removed-nothing" in OUTCOMES


def test_the_knob_is_still_readable_with_its_default():
    """The knob, its name and its default stay readable and parseable —
    the daemon's own config chain reads them."""
    from tests.unit.services.disk_watchdog.conftest import watchdog_config

    cfg = watchdog_config()
    assert cfg.noop_threshold_bytes == 1073741824
    assert cfg.as_dict()["noop_threshold_bytes"] == 1073741824


# ── the consequence: the void-streak cap must not lock out a worker ────


def test_a_productive_lane_lifts_the_void_streak_cap(engine):
    """THE HARM, pinned end-to-end: three void lanes engage the
    consecutive-void cap; a lane that really reclaimed space (657 MB —
    below the old floor) LIFTS it.

    This is the lever that locked itself out: the cap is not time-based,
    it lifts ONLY when a productive lane resets the streak.
    """
    from daemon.services.disk_watchdog import lane_state
    from daemon.services.disk_watchdog.fences import Fences

    from tests.unit.services.disk_watchdog.conftest import watchdog_config

    fences = Fences(engine, watchdog_config(void_streak_cap=3))
    population = fences.population()

    # Arm three consecutive voids on the fences' own population.
    for i in range(3):
        lane_state.record_outcome(
            engine,
            population,
            f"lane-void-{i}",
            "no-op",
            0,
            noop_threshold_bytes=NOOP_THRESHOLD,
            base_s=3600,
            cap_s=21600,
            min_spacing_s=900,
        )

    engaged = fences.pre_dispatch(
        "disk-cleanup", mode="auto", live_probe=lambda: []
    )
    assert engaged.void_streak_cap_engaged is True

    # A working lane settles productive: the streak resets, the cap lifts.
    lane_state.record_outcome(
        engine,
        population,
        "lane-worker",
        "productive",
        MEASURED_RECLAIMED_BYTES,
        noop_threshold_bytes=NOOP_THRESHOLD,
        base_s=3600,
        cap_s=21600,
        min_spacing_s=900,
    )
    state = lane_state.read_state(engine, population)
    assert state.last_outcome == "productive"
    assert state.consecutive_noop_lanes == 0

    after = fences.pre_dispatch(
        "disk-cleanup", mode="auto", live_probe=lambda: []
    )
    assert after.void_streak_cap_engaged is False


# ── the house ACTIVITY vocabulary (the S1-S6 alignment) ──────────────────


def test_the_house_activity_tokens_are_recognised_as_real_actions():
    """THE HOUSE VOCABULARY, named and RECOGNISED.

    The reclaim-side instrument (``scripts/maintenance/worktree_retire.py``)
    writes its RETIRE reasons from four activity tokens. A lane that
    closed or removed a tree under one of them means the same thing to
    the settle and to the instrument — so each token must classify
    PRODUCTIVE against a real byte figure.
    """
    from daemon.services.disk_watchdog.lane_state import (
        HOUSE_ACTIVITY_TOKENS,
        classify_action_list,
        classify_outcome,
    )

    assert HOUSE_ACTIVITY_TOKENS == (
        "merged-into-latest",
        "porcelain-empty",
        "pushed",
        "abandoned",
    )
    for token in HOUSE_ACTIVITY_TOKENS:
        assert classify_action_list([token]) == "house", token
        assert (
            classify_outcome(
                MEASURED_RECLAIMED_BYTES,
                [token],
                noop_threshold_bytes=NOOP_THRESHOLD,
            )
            == "productive"
        ), token


def test_the_aged_abandoned_token_is_recognised():
    """The instrument writes the age INTO the abandoned token
    (``abandoned(age=8.3d>=7d)``) — the bare prefix is the token."""
    from daemon.services.disk_watchdog.lane_state import (
        classify_action_list,
        classify_outcome,
        is_house_activity,
    )

    aged = "abandoned(age=8.3d>=7d)"
    assert is_house_activity(aged) is True
    assert classify_action_list([aged]) == "house"
    assert (
        classify_outcome(
            MEASURED_RECLAIMED_BYTES,
            [aged],
            noop_threshold_bytes=NOOP_THRESHOLD,
        )
        == "productive"
    )


def test_the_permissive_rule_still_holds_for_an_unknown_action_id():
    """THE CURE MUST NOT BE NARROWED. The lane's action ids are its own
    idempotent ids — a lane that removed 2,010 paths under an id this
    module has never seen must NOT book a void again (that would
    re-engage the void cap)."""
    from daemon.services.disk_watchdog.lane_state import (
        classify_action_list,
        classify_outcome,
        is_house_activity,
    )

    unknown = "lane-sweep-2010-paths"
    assert is_house_activity(unknown) is False
    assert classify_action_list([unknown]) == "other"
    assert (
        classify_outcome(
            MEASURED_RECLAIMED_BYTES,
            [unknown],
            noop_threshold_bytes=NOOP_THRESHOLD,
        )
        == "productive"
    )


def test_the_empty_action_list_and_the_sentinel_are_still_a_void():
    """No action at all, or the ``["none"]`` sentinel — nothing ran."""
    from daemon.services.disk_watchdog.lane_state import (
        classify_action_list,
        classify_outcome,
    )

    assert classify_action_list([]) == "none"
    assert classify_action_list(None) == "none"
    assert classify_action_list(["none"]) == "none"
    for actions in ([], None, ["none"]):
        assert (
            classify_outcome(
                MEASURED_RECLAIMED_BYTES,
                actions,
                noop_threshold_bytes=NOOP_THRESHOLD,
            )
            == "no-op"
        ), actions


def test_a_house_token_does_not_rescue_a_lane_that_reclaimed_nothing():
    """The byte evidence still governs: a house token with ZERO bytes is
    a void (the action did not free anything)."""
    from daemon.services.disk_watchdog.lane_state import classify_outcome

    assert (
        classify_outcome(
            0,
            ["merged-into-latest"],
            noop_threshold_bytes=NOOP_THRESHOLD,
        )
        == "no-op"
    )


def test_the_house_vocabulary_matches_the_s1s6_instrument_source():
    """THE ALIGNMENT PIN: the tokens this module names are the tokens
    the reclaim-side instrument actually writes (and the age windows
    are the instrument's). A rename on either side goes RED here."""
    from pathlib import Path

    from daemon.services.disk_watchdog.lane_state import (
        HOUSE_ACTIVITY_TOKENS,
    )

    source = (
        Path(__file__).resolve().parents[4]
        / "scripts"
        / "maintenance"
        / "worktree_retire.py"
    ).read_text(encoding="utf-8")
    for token in ("merged-into-latest", "porcelain-empty", "pushed"):
        assert f'"{token}"' in source, token
    # The abandoned token carries its age: f"abandoned(age=...)".
    assert '"abandoned(age=' in source
    # The age windows the instrument uses.
    assert "ABANDONED_DAYS = 7.0" in source
    assert "REPORT_WINDOW_DAYS = 5.0" in source
    # Every named token is one the instrument can write.
    assert len(HOUSE_ACTIVITY_TOKENS) == 4
