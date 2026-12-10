"""The metric-alert ENGINE pack (host-resource commission, module M2).

The pins are the STATE-MACHINE acceptance pins, driven by a fake
clock (deterministic, no sleeps, no threads):

* for_s DEBOUNCE — 299 s held does NOT fire, 300 s does; a single
  spike never fires; a missing reading breaks the streak;
* MISSING = UNKNOWN, never OK — the entry is journalled ONCE, never
  firing, never health; the one ``metric unreadable`` emission lands
  at the for_s mark, cooldown-bounded, once per entry;
* MISSING while FIRING ⇒ UNKNOWN, never a false RESOLVED;
* recovery — the UNKNOWN exit is journalled (no anomaly) and a
  predicate breach needs a FRESH full for_s streak;
* RESOLVED records ``duration_s = now - fired_at``;
* cooldown — a re-fire inside the window is suppressed, the first
  tick after expiry fires; RESOLVED bypasses the window (and does
  not re-arm it);
* the journal is bounded (maxlen 256, drop-oldest);
* a missing render extra falls back to the plain message, logged
  ONCE per rule+key — the tick never dies on a template.

Standalone: no live PG, no daemon, no registry writes.
"""

from __future__ import annotations

import logging

import pytest

from daemon.services.metrics_query.alerting import (
    JOURNAL_MAXLEN,
    KIND_FIRING,
    KIND_RESOLVED,
    KIND_UNKNOWN,
    KIND_UNKNOWN_RECOVERED,
    AlertRule,
    MetricAlertEngine,
)

#: The breach value for a gt 0.9 rule.
HOT = 0.97
#: The all-clear value.
COLD = 0.5


class Clock:
    """A deterministic monotonic clock (house style)."""

    def __init__(self) -> None:
        self.t = 0.0

    def __call__(self) -> float:
        return self.t

    def advance(self, seconds: float) -> None:
        self.t += seconds


def _rule(**overrides) -> AlertRule:
    """A rule on the disk metric with overridable fields."""
    base = dict(
        rule_id="r",
        metric="ensemble_disk_used_ratio",
        op="gt",
        threshold=0.9,
        for_s=300.0,
        severity="critical",
        category="resource-exhaustion",
        message="volume at {value:.2%} ({avail_gib:.1f} GiB free)",
        cooldown_s=3600.0,
        enabled=True,
    )
    base.update(overrides)
    return AlertRule(**base)


def _ctx(extras=None):
    """The render context the sampler would supply for the disk rule."""
    return {"ensemble_disk_used_ratio": extras if extras is not None
            else {"avail_gib": 12.5}}


class TestDebounce:
    def test_299s_held_does_not_fire(self) -> None:
        """The predicate held 299 s is BELOW the 300 s debounce — the
        streak is still pending, nothing is emitted."""
        clock = Clock()
        eng = MetricAlertEngine(rules=[_rule()], clock=clock)
        eng.evaluate({"ensemble_disk_used_ratio": HOT}, _ctx())  # t=0
        clock.advance(299)  # t=299: held 299 s
        assert eng.evaluate({"ensemble_disk_used_ratio": HOT}, _ctx()) == []
        assert eng.state_for("r") == "OK"

    def test_300s_held_fires(self) -> None:
        """The predicate held the full 300 s fires on the 300 s tick."""
        clock = Clock()
        eng = MetricAlertEngine(rules=[_rule()], clock=clock)
        eng.evaluate({"ensemble_disk_used_ratio": HOT}, _ctx())  # t=0
        clock.advance(300)  # t=300: held exactly for_s
        emissions = eng.evaluate({"ensemble_disk_used_ratio": HOT}, _ctx())
        assert [e.kind for e in emissions] == [KIND_FIRING]
        assert emissions[0].value == HOT
        assert eng.state_for("r") == "FIRING"

    def test_a_single_spike_never_fires(self) -> None:
        """One breaching tick followed by a clear tick NEVER fires —
        the streak is broken before the debounce completes."""
        clock = Clock()
        eng = MetricAlertEngine(rules=[_rule()], clock=clock)
        eng.evaluate({"ensemble_disk_used_ratio": HOT}, _ctx())  # t=0
        clock.advance(1000)
        emissions = eng.evaluate({"ensemble_disk_used_ratio": COLD}, _ctx())
        assert emissions == []
        assert eng.state_for("r") == "OK"

    def test_a_missing_reading_breaks_the_streak(self) -> None:
        """A spike, then a MISSING tick, then breach again: the streak
        restarted at the recovery tick — the debounce must complete
        FRESH (no fire at the old streak's completion mark)."""
        clock = Clock()
        eng = MetricAlertEngine(rules=[_rule(for_s=300.0)], clock=clock)
        eng.evaluate({"ensemble_disk_used_ratio": HOT}, _ctx())  # t=0
        clock.advance(100)  # t=100: missing → UNKNOWN (streak broken)
        assert eng.evaluate({}, _ctx()) == []
        clock.advance(299)  # t=399: recovery — the FRESH streak starts
        assert eng.evaluate({"ensemble_disk_used_ratio": HOT}, _ctx()) == []
        clock.advance(300)  # t=699: the FRESH streak (from 399) completes
        emissions = eng.evaluate({"ensemble_disk_used_ratio": HOT}, _ctx())
        assert [e.kind for e in emissions] == [KIND_FIRING]

    def test_firing_is_stable_while_the_predicate_holds(self) -> None:
        """A FIRING rule does not re-fire on every breaching tick."""
        clock = Clock()
        eng = MetricAlertEngine(rules=[_rule(for_s=0.0, cooldown_s=0.0)],
                                clock=clock)
        emissions = eng.evaluate({"ensemble_disk_used_ratio": HOT}, _ctx())
        assert [e.kind for e in emissions] == [KIND_FIRING]
        clock.advance(10)
        assert eng.evaluate({"ensemble_disk_used_ratio": HOT}, _ctx()) == []


class TestMissingIsUnknown:
    def test_a_missing_reading_is_unknown_never_ok(self) -> None:
        """The acceptance pin: a missing metric ⇒ UNKNOWN — never OK,
        never firing, never an 'ok' emission."""
        clock = Clock()
        eng = MetricAlertEngine(rules=[_rule()], clock=clock)
        emissions = eng.evaluate({}, _ctx())
        assert eng.state_for("r") == "UNKNOWN"
        assert emissions == []  # the ENTRY is journaled, not emitted
        kinds = [t.kind for t in eng.journal_snapshot()]
        assert kinds == [KIND_UNKNOWN]

    def test_the_unknown_entry_is_journalled_once(self) -> None:
        """A second missing tick does NOT journal another entry."""
        clock = Clock()
        eng = MetricAlertEngine(rules=[_rule()], clock=clock)
        eng.evaluate({}, _ctx())
        clock.advance(10)
        eng.evaluate({}, _ctx())
        kinds = [t.kind for t in eng.journal_snapshot()]
        assert kinds.count(KIND_UNKNOWN) == 1

    def test_none_value_is_missing_too(self) -> None:
        """``None`` is MISSING exactly like an absent key."""
        clock = Clock()
        eng = MetricAlertEngine(rules=[_rule()], clock=clock)
        eng.evaluate({"ensemble_disk_used_ratio": None}, _ctx())
        assert eng.state_for("r") == "UNKNOWN"

    def test_a_non_numeric_reading_is_missing_too(self) -> None:
        """A string is not a reading — it is UNKNOWN, never a crash."""
        clock = Clock()
        eng = MetricAlertEngine(rules=[_rule()], clock=clock)
        eng.evaluate({"ensemble_disk_used_ratio": "97%"}, _ctx())
        assert eng.state_for("r") == "UNKNOWN"

    def test_the_unreadable_anomaly_emits_at_the_for_s_mark(self) -> None:
        """UNKNOWN held >= for_s emits ONE 'metric unreadable' anomaly
        (kind ``unknown``); the entry before the mark emits nothing."""
        clock = Clock()
        eng = MetricAlertEngine(rules=[_rule(for_s=300.0, cooldown_s=0.0)],
                                clock=clock)
        eng.evaluate({}, _ctx())  # t=0: entry
        clock.advance(299)
        assert eng.evaluate({}, _ctx()) == []  # 299 s held — not yet
        clock.advance(1)
        emissions = eng.evaluate({}, _ctx())  # t=300: held 300 s
        assert [e.kind for e in emissions] == [KIND_UNKNOWN]
        assert emissions[0].description.startswith("metric unreadable")
        assert emissions[0].value is None

    def test_the_unreadable_anomaly_emits_once_per_entry(self) -> None:
        """A later missing tick does NOT re-emit for the same entry."""
        clock = Clock()
        eng = MetricAlertEngine(rules=[_rule(for_s=0.0, cooldown_s=0.0)],
                                clock=clock)
        first = eng.evaluate({}, _ctx())
        assert [e.kind for e in first] == [KIND_UNKNOWN]
        clock.advance(100)
        assert eng.evaluate({}, _ctx()) == []
        # A fresh entry (after recovery) may emit again:
        clock.advance(100)
        eng.evaluate({"ensemble_disk_used_ratio": COLD}, _ctx())  # recover
        clock.advance(100)
        again = eng.evaluate({}, _ctx())  # new entry, held 0 >= for_s 0
        assert [e.kind for e in again] == [KIND_UNKNOWN]

    def test_unknown_is_never_treated_as_health(self) -> None:
        """UNKNOWN never resolves and never fires — a long unknown
        stretch yields exactly one emission and no state lies."""
        clock = Clock()
        eng = MetricAlertEngine(rules=[_rule(for_s=0.0, cooldown_s=10.0)],
                                clock=clock)
        eng.evaluate({}, _ctx())  # entry + immediate emission (for_s 0)
        for _ in range(5):
            clock.advance(100)
            emissions = eng.evaluate({}, _ctx())
            # Cooldown 10 s has long expired — but ONE per entry:
            assert emissions == []


class TestMissingWhileFiring:
    def test_a_missing_reading_never_resolves_a_firing_rule(self) -> None:
        """The acceptance pin: MISSING while FIRING ⇒ UNKNOWN, NEVER a
        false RESOLVED."""
        clock = Clock()
        eng = MetricAlertEngine(rules=[_rule(for_s=0.0, cooldown_s=0.0)],
                                clock=clock)
        eng.evaluate({"ensemble_disk_used_ratio": HOT}, _ctx())  # fires
        assert eng.state_for("r") == "FIRING"
        clock.advance(10)
        emissions = eng.evaluate({}, _ctx())  # metric vanishes
        kinds = [e.kind for e in emissions]
        assert KIND_RESOLVED not in kinds
        assert eng.state_for("r") == "UNKNOWN"
        journal_kinds = [t.kind for t in eng.journal_snapshot()]
        assert KIND_RESOLVED not in journal_kinds
        assert KIND_UNKNOWN in journal_kinds


class TestRecovery:
    def test_the_unknown_exit_is_journalled_with_no_anomaly(self) -> None:
        """Recovery to a non-breaching reading: the exit is journalled
        as ``unknown_recovered`` and NO transition is emitted."""
        clock = Clock()
        eng = MetricAlertEngine(rules=[_rule()], clock=clock)
        eng.evaluate({}, _ctx())  # UNKNOWN
        clock.advance(10)
        emissions = eng.evaluate({"ensemble_disk_used_ratio": COLD}, _ctx())
        assert emissions == []
        assert eng.state_for("r") == "OK"
        journal_kinds = [t.kind for t in eng.journal_snapshot()]
        assert journal_kinds == [KIND_UNKNOWN, KIND_UNKNOWN_RECOVERED]

    def test_recovery_to_a_breach_needs_a_fresh_full_streak(self) -> None:
        """The acceptance pin: after UNKNOWN, a breach fires only after
        a FRESH full for_s streak — never immediately."""
        clock = Clock()
        eng = MetricAlertEngine(rules=[_rule(for_s=300.0)], clock=clock)
        eng.evaluate({}, _ctx())  # t=0 UNKNOWN
        clock.advance(100)
        eng.evaluate({"ensemble_disk_used_ratio": HOT}, _ctx())  # t=100
        assert eng.state_for("r") == "OK"
        clock.advance(299)  # t=399: 299 s of the fresh streak
        assert eng.evaluate({"ensemble_disk_used_ratio": HOT}, _ctx()) == []
        clock.advance(1)  # t=400: the fresh streak is complete
        emissions = eng.evaluate({"ensemble_disk_used_ratio": HOT}, _ctx())
        assert [e.kind for e in emissions] == [KIND_FIRING]

    def test_recovery_to_a_clear_reading_stays_ok(self) -> None:
        """Recovery to a non-breaching reading never fires."""
        clock = Clock()
        eng = MetricAlertEngine(rules=[_rule()], clock=clock)
        eng.evaluate({}, _ctx())
        clock.advance(10)
        eng.evaluate({"ensemble_disk_used_ratio": COLD}, _ctx())
        clock.advance(1000)
        assert eng.evaluate({"ensemble_disk_used_ratio": COLD}, _ctx()) == []
        assert eng.state_for("r") == "OK"


class TestResolved:
    def test_resolve_records_duration_s(self) -> None:
        """The acceptance pin: FIRING + predicate false ⇒ RESOLVED with
        ``duration_s = now - fired_at``."""
        clock = Clock()
        eng = MetricAlertEngine(rules=[_rule(for_s=0.0, cooldown_s=0.0)],
                                clock=clock)
        eng.evaluate({"ensemble_disk_used_ratio": HOT}, _ctx())  # t=0 fires
        clock.advance(140)
        emissions = eng.evaluate({"ensemble_disk_used_ratio": COLD}, _ctx())
        assert [e.kind for e in emissions] == [KIND_RESOLVED]
        assert emissions[0].duration_s == pytest.approx(140.0)
        assert emissions[0].value == COLD
        assert eng.state_for("r") == "OK"

    def test_resolve_description_is_the_rendered_current_state(self) -> None:
        """The RESOLVED description renders the template with the
        RESOLVING reading (the kind + the forced minor severity carry
        the resolved semantics)."""
        clock = Clock()
        eng = MetricAlertEngine(rules=[_rule(for_s=0.0, cooldown_s=0.0)],
                                clock=clock)
        eng.evaluate({"ensemble_disk_used_ratio": HOT}, _ctx())
        clock.advance(10)
        emissions = eng.evaluate({"ensemble_disk_used_ratio": COLD}, _ctx())
        assert emissions[0].description == (
            "volume at 50.00% (12.5 GiB free)"
        )


class TestCooldown:
    def test_a_refire_inside_the_window_is_suppressed(self) -> None:
        """The acceptance pin: a re-fire inside the cooldown window
        does not fire — no emission, no journal record."""
        clock = Clock()
        eng = MetricAlertEngine(
            rules=[_rule(for_s=100.0, cooldown_s=1000.0)], clock=clock
        )
        eng.evaluate({"ensemble_disk_used_ratio": HOT}, _ctx())  # t=0 streak
        clock.advance(100)
        eng.evaluate({"ensemble_disk_used_ratio": HOT}, _ctx())  # t=100 fires
        clock.advance(100)
        eng.evaluate({"ensemble_disk_used_ratio": COLD}, _ctx())  # t=200 res.
        clock.advance(100)
        eng.evaluate({"ensemble_disk_used_ratio": HOT}, _ctx())  # t=300 streak
        clock.advance(100)  # t=400: debounce done, 300 s < 1000 s window
        assert eng.evaluate({"ensemble_disk_used_ratio": HOT}, _ctx()) == []
        journal_kinds = [t.kind for t in eng.journal_snapshot()]
        assert journal_kinds.count(KIND_FIRING) == 1  # the first fire only

    def test_it_fires_once_the_window_expires(self) -> None:
        """The acceptance pin: once the window expires with the
        condition still holding, it fires (after a resolve — a rule
        that never resolved has nothing to re-fire)."""
        clock = Clock()
        eng = MetricAlertEngine(
            rules=[_rule(for_s=100.0, cooldown_s=1000.0)], clock=clock
        )
        eng.evaluate({"ensemble_disk_used_ratio": HOT}, _ctx())  # t=0 streak
        clock.advance(100)
        eng.evaluate({"ensemble_disk_used_ratio": HOT}, _ctx())  # t=100 fires
        clock.advance(100)
        eng.evaluate({"ensemble_disk_used_ratio": COLD}, _ctx())  # t=200 res.
        clock.advance(100)
        eng.evaluate({"ensemble_disk_used_ratio": HOT}, _ctx())  # t=300 streak
        clock.advance(800)  # t=1100: window expired, still holding
        emissions = eng.evaluate({"ensemble_disk_used_ratio": HOT}, _ctx())
        assert [e.kind for e in emissions] == [KIND_FIRING]
        assert emissions[0].at == pytest.approx(1100.0)

    def test_a_suppressed_streak_survives_until_the_window(self) -> None:
        """The suppressed rule keeps HOLDING (no reset): the fire lands
        at the first tick after expiry without restarting the streak."""
        clock = Clock()
        eng = MetricAlertEngine(
            rules=[_rule(for_s=100.0, cooldown_s=1000.0)], clock=clock
        )
        eng.evaluate({"ensemble_disk_used_ratio": HOT}, _ctx())  # t=0
        clock.advance(100)
        eng.evaluate({"ensemble_disk_used_ratio": HOT}, _ctx())  # t=100 fire
        clock.advance(100)
        eng.evaluate({"ensemble_disk_used_ratio": COLD}, _ctx())  # t=200 res.
        clock.advance(100)
        eng.evaluate({"ensemble_disk_used_ratio": HOT}, _ctx())  # t=300 streak
        clock.advance(50)  # t=350: debounce of the fresh streak pending
        assert eng.evaluate({"ensemble_disk_used_ratio": HOT}, _ctx()) == []
        clock.advance(50)  # t=400: debounce done, 300 s < 1000 s window
        assert eng.evaluate({"ensemble_disk_used_ratio": HOT}, _ctx()) == []
        clock.advance(650)  # t=1050: still 50 s inside the window
        assert eng.evaluate({"ensemble_disk_used_ratio": HOT}, _ctx()) == []
        clock.advance(50)  # t=1100: exactly at expiry, still holding
        emissions = eng.evaluate({"ensemble_disk_used_ratio": HOT}, _ctx())
        assert [e.kind for e in emissions] == [KIND_FIRING]

    def test_the_unknown_emission_is_also_cooldown_bounded(self) -> None:
        """The ``metric unreadable`` emission gates on the same
        ``last_emit_at`` window."""
        clock = Clock()
        eng = MetricAlertEngine(
            rules=[_rule(for_s=0.0, cooldown_s=1000.0)], clock=clock
        )
        eng.evaluate({"ensemble_disk_used_ratio": HOT}, _ctx())  # t=0 fires
        clock.advance(10)
        emissions = eng.evaluate({}, _ctx())  # t=10 unknown, window open
        # The for_s mark is reached (for_s 0) but the window is open:
        # the anomaly is DEFERRED — the journal carries the entry, the
        # emission list is EMPTY.
        assert emissions == []
        journal_kinds = [t.kind for t in eng.journal_snapshot()]
        assert journal_kinds == [KIND_FIRING, KIND_UNKNOWN]
        clock.advance(990)  # t=1000: window expired, still unknown
        emissions = eng.evaluate({}, _ctx())
        assert [e.kind for e in emissions] == [KIND_UNKNOWN]
        assert emissions[0].description.startswith("metric unreadable")

    def test_resolved_bypasses_the_cooldown(self) -> None:
        """The acceptance pin: a RESOLVED emission lands even INSIDE
        the window."""
        clock = Clock()
        eng = MetricAlertEngine(
            rules=[_rule(for_s=0.0, cooldown_s=1000.0)], clock=clock
        )
        eng.evaluate({"ensemble_disk_used_ratio": HOT}, _ctx())  # t=0 fires
        clock.advance(50)  # t=50: deep inside the window
        emissions = eng.evaluate({"ensemble_disk_used_ratio": COLD}, _ctx())
        assert [e.kind for e in emissions] == [KIND_RESOLVED]

    def test_resolved_does_not_re_arm_the_window(self) -> None:
        """The resolve bypasses and does NOT extend the window: the
        next fire is gated by the FIRING's timestamp, not the resolve."""
        clock = Clock()
        eng = MetricAlertEngine(
            rules=[_rule(for_s=0.0, cooldown_s=100.0)], clock=clock
        )
        eng.evaluate({"ensemble_disk_used_ratio": HOT}, _ctx())  # t=0 fires
        clock.advance(50)
        eng.evaluate({"ensemble_disk_used_ratio": COLD}, _ctx())  # t=50 res.
        clock.advance(150)  # t=200: 200 s since the FIRE (> 100 s window)
        emissions = eng.evaluate({"ensemble_disk_used_ratio": HOT}, _ctx())
        assert [e.kind for e in emissions] == [KIND_FIRING]


class TestJournal:
    def test_the_journal_is_bounded_at_maxlen(self) -> None:
        """The acceptance pin: bounded at 256 entries, drop-oldest."""
        clock = Clock()
        eng = MetricAlertEngine(rules=[_rule(for_s=0.0, cooldown_s=0.0)],
                                clock=clock)
        # Each missing → clear pair journals 2 records; 600 ticks
        # produce far more than the bound.
        for _ in range(300):
            eng.evaluate({}, _ctx())  # unknown entry
            clock.advance(1)
            eng.evaluate({"ensemble_disk_used_ratio": COLD}, _ctx())  # exit
            clock.advance(1)
        snapshot = eng.journal_snapshot()
        assert len(snapshot) == JOURNAL_MAXLEN == 256
        # The OLDEST records are gone (drop-oldest)…
        assert snapshot[0].kind == KIND_UNKNOWN  # a pair boundary
        # …and the newest record is the last exit.
        assert snapshot[-1].kind == KIND_UNKNOWN_RECOVERED
        assert snapshot[-1].at == pytest.approx(599.0)

    def test_journal_snapshot_is_a_copy(self) -> None:
        """A snapshot mutation must not touch the live journal."""
        clock = Clock()
        eng = MetricAlertEngine(rules=[_rule()], clock=clock)
        eng.evaluate({}, _ctx())
        snapshot = eng.journal_snapshot()
        snapshot.clear()
        assert len(eng.journal_snapshot()) == 1


class TestRenderFallback:
    def test_a_missing_extra_falls_back_to_the_plain_message(
        self, caplog
    ) -> None:
        """A template needing an unsupplied extra NEVER crashes the
        tick: the description is the plain message."""
        clock = Clock()
        eng = MetricAlertEngine(rules=[_rule(for_s=0.0, cooldown_s=0.0)],
                                clock=clock)
        with caplog.at_level(logging.WARNING,
                             logger="daemon.services.metrics_query.alerting.engine"):
            emissions = eng.evaluate(
                {"ensemble_disk_used_ratio": HOT},
                {"ensemble_disk_used_ratio": {}},  # no avail_gib
            )
        assert [e.kind for e in emissions] == [KIND_FIRING]
        text = emissions[0].description
        assert "ensemble_disk_used_ratio" in text
        assert "{" not in text

    def test_the_fallback_warning_logs_once_per_rule_and_key(
        self, caplog
    ) -> None:
        """The fallback is logged ONCE per (rule, key) — not per tick."""
        clock = Clock()
        eng = MetricAlertEngine(rules=[_rule(for_s=0.0, cooldown_s=0.0)],
                                clock=clock)
        context = {"ensemble_disk_used_ratio": {}}
        with caplog.at_level(logging.WARNING,
                             logger="daemon.services.metrics_query.alerting.engine"):
            eng.evaluate({"ensemble_disk_used_ratio": HOT}, context)
            clock.advance(10)
            eng.evaluate({"ensemble_disk_used_ratio": COLD}, context)
            clock.advance(10)
            eng.evaluate({"ensemble_disk_used_ratio": HOT}, context)
        warnings = [
            r for r in caplog.records if "avail_gib" in r.getMessage()
        ]
        assert len(warnings) == 1


class TestDisabledRules:
    def test_a_disabled_rule_is_skipped_entirely(self) -> None:
        """No state, no journal, no emission for a disabled rule — and
        the enabled rule beside it still works."""
        clock = Clock()
        eng = MetricAlertEngine(
            rules=[
                _rule(rule_id="off", enabled=False, for_s=0.0),
                _rule(rule_id="on", for_s=0.0),
            ],
            clock=clock,
        )
        emissions = eng.evaluate({"ensemble_disk_used_ratio": HOT}, _ctx())
        assert [e.rule.rule_id for e in emissions] == ["on"]
        assert eng.state_for("off") == "OK"
        assert eng.state_for("on") == "FIRING"
        assert all(t.rule.rule_id != "off" for t in eng.journal_snapshot())

    def test_an_unknown_rule_id_state_is_empty(self) -> None:
        clock = Clock()
        eng = MetricAlertEngine(rules=[_rule()], clock=clock)
        assert eng.state_for("no-such-rule") == ""
