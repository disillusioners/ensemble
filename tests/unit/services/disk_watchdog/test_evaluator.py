"""Evaluator acceptance: the two-sample rule and TRUE-ratio semantics."""

from __future__ import annotations

import pytest

from daemon.services.disk_watchdog.config import WatchdogConfig
from daemon.services.disk_watchdog.evaluator import Evaluator

from .conftest import make_sample


def _cfg(**overrides):
    from .conftest import watchdog_config

    return watchdog_config(**overrides)


def test_one_spike_never_fires():
    """ONE spike (a single breaching sample) never fires, never mints
    a token, never produces a sustained breach."""
    ev = Evaluator(_cfg())
    verdict = ev.evaluate(
        [make_sample(used_ratio=0.99, avail_bytes=1, offset_s=0.0)]
    )
    assert verdict.sustained is False
    assert verdict.ratio_breach is False
    assert verdict.token == ""
    assert verdict.authorised is False


def test_two_samples_short_span_never_fires():
    """Two breaching samples that do NOT span sustain_s never fire."""
    ev = Evaluator(_cfg(sustain_s=300))
    verdict = ev.evaluate(
        [
            make_sample(used_ratio=0.99, avail_bytes=1, offset_s=0.0),
            make_sample(used_ratio=0.99, avail_bytes=1, offset_s=60.0),
        ]
    )
    assert verdict.sustained is False
    assert verdict.token == ""


def test_two_samples_full_span_fires_and_mints():
    """Two breaching samples spanning >= sustain_s fire, mint a token,
    and the verdict is authorised."""
    ev = Evaluator(_cfg(sustain_s=300))
    verdict = ev.evaluate(
        [
            make_sample(used_ratio=0.93, avail_bytes=1, offset_s=0.0),
            make_sample(used_ratio=0.93, avail_bytes=1, offset_s=300.0),
        ]
    )
    assert verdict.sustained is True
    assert verdict.ratio_breach is True
    assert verdict.token != ""
    assert verdict.authorised is True
    assert ev.verify_token(
        verdict.token,
        kind=verdict.kind,
        population=verdict.population,
    ) is True


def test_true_ratio_vs_df_ceiling():
    """The commission's counter-example: a df-style ceiling reads 92%
    where the TRUE used/size is 90.8% — a 91% rule must NOT fire.

    The evaluator sees only the true ratio (0.908); it has no df
    ceiling input at all, so a 91% cap stays clear even if a human
    reading `df -h` would see 92%.
    """
    ev = Evaluator(_cfg(cap_ratio=0.91))
    samples = [
        make_sample(used_ratio=0.908, offset_s=0.0),
        make_sample(used_ratio=0.908, offset_s=300.0),
    ]
    verdict = ev.evaluate(samples)
    assert verdict.sustained is False
    assert verdict.used_ratio == pytest.approx(0.908)
    # The df-style 92% reading is NOT the evaluator's input:
    assert verdict.used_ratio < 0.92


def test_avail_byte_leg_two_sample():
    """The avail-bytes leg breaches on <= caution, ALSO two-sample."""
    ev = Evaluator(_cfg(caution_bytes=50))
    # One low-avail sample with a high ratio: no fire (two-sample unmet).
    one = ev.evaluate(
        [make_sample(used_ratio=0.5, avail_bytes=10, offset_s=0.0)]
    )
    assert one.sustained is False
    two = ev.evaluate(
        [
            make_sample(used_ratio=0.5, avail_bytes=10, offset_s=0.0),
            make_sample(used_ratio=0.5, avail_bytes=10, offset_s=300.0),
        ]
    )
    assert two.sustained is True
    assert two.avail_breach is True
    assert two.ratio_breach is False


def test_relay_escalates_never_bypasses():
    """ratio >= relay_ratio escalates severity (verdict.relay) but the
    verdict still carries the same authorisation rules — no bypass."""
    ev = Evaluator(_cfg(cap_ratio=0.90, relay_ratio=0.95))
    verdict = ev.evaluate(
        [
            make_sample(used_ratio=0.97, offset_s=0.0),
            make_sample(used_ratio=0.97, offset_s=300.0),
        ]
    )
    assert verdict.relay is True
    assert verdict.sustained is True
    assert verdict.token != ""  # the token is still evaluator-minted


def test_breach_must_be_current():
    """A breach that ENDED (the newest sample is clear) does not fire —
    the streak walks back from the newest sample only."""
    ev = Evaluator(_cfg())
    verdict = ev.evaluate(
        [
            make_sample(used_ratio=0.99, offset_s=0.0),
            make_sample(used_ratio=0.99, offset_s=300.0),
            make_sample(used_ratio=0.5, offset_s=360.0),  # clear now
        ]
    )
    assert verdict.sustained is False


def test_config_invalid_never_authorises():
    """NEUTRAL posture: an invalid config never mints an authorisation,
    and the reason SAY SO (the alert path reads it, fail-open)."""
    ev = Evaluator(_cfg(valid=False, invalid_reason="relay <= cap"))
    verdict = ev.evaluate(
        [
            make_sample(used_ratio=0.99, offset_s=0.0),
            make_sample(used_ratio=0.99, offset_s=300.0),
        ]
    )
    assert verdict.sustained is False
    assert verdict.token == ""
    assert "fail-closed" in verdict.reason
    assert "fail-open" in verdict.reason


def test_token_one_shot_and_stale():
    """A minted token is one-shot and TTL-bounded."""
    ev = Evaluator(_cfg())
    verdict = ev.evaluate(
        [
            make_sample(used_ratio=0.99, offset_s=0.0),
            make_sample(used_ratio=0.99, offset_s=300.0),
        ]
    )
    assert ev.consume_token(
        verdict.token,
        kind=verdict.kind,
        population=verdict.population,
    ) is True
    assert ev.consume_token(
        verdict.token,
        kind=verdict.kind,
        population=verdict.population,
    ) is False  # replay refused

    verdict2 = ev.evaluate(
        [
            make_sample(used_ratio=0.99, offset_s=0.0),
            make_sample(used_ratio=0.99, offset_s=300.0),
        ]
    )
    assert ev.verify_token(
        verdict2.token,
        kind=verdict2.kind,
        population=verdict2.population,
    ) is True
    # Advance the evaluator clock beyond the TTL (the clock is injectable).
    ev._clock = lambda: verdict2.issued_at_epoch + 10_000.0
    assert ev.verify_token(
        verdict2.token,
        kind=verdict2.kind,
        population=verdict2.population,
    ) is False


def test_forged_verdict_cannot_authorise():
    """A hand-built verdict (forged) has no live mint token."""
    ev = Evaluator(_cfg())
    forged = ev.evaluate(
        [
            make_sample(used_ratio=0.99, offset_s=0.0),
            make_sample(used_ratio=0.99, offset_s=300.0),
        ]
    )
    # Replace the token with a fabricated one — the evaluator's live
    # mint set does not contain it.
    from dataclasses import replace

    fake = replace(forged, token="fabricated-not-a-mint")
    assert fake.authorised is True  # shape says "authorised"...
    assert ev.verify_token(
        fake.token, kind=fake.kind, population=fake.population
    ) is False  # ...but the mint says no


def test_unparseable_stamp_never_fires_span_fail_closed():
    """FIX-ROUND 1 (minor 2): a garbage `ts` must not INFLATE the span.

    The old ``epoch`` degraded to 0.0 on a parse failure — pairing a
    garbage stamp with a real 2026 epoch produced a ~1.7e9 s span and
    fired a false sustained breach. Now the epoch is None and the
    two-sample rule treats the span as INSUFFICIENT (fail-closed).
    """
    from dataclasses import replace

    ev = Evaluator(_cfg(sustain_s=300))
    good_old = make_sample(used_ratio=0.99, offset_s=0.0)
    good_new = make_sample(used_ratio=0.99, offset_s=300.0)
    garbage = replace(good_new, ts="not-a-timestamp")
    assert garbage.epoch is None

    verdict = ev.evaluate([good_old, garbage])
    assert verdict.sustained is False
    assert verdict.token == ""
    assert verdict.authorised is False

    # The same samples with the REAL stamp still fire — the test is
    # discriminating (the parser fix is what changed the verdict).
    live = ev.evaluate([good_old, good_new])
    assert live.sustained is True
    assert live.token != ""


def test_token_is_bound_to_kind_and_population():
    """FIX-ROUND 1 (nit 7): a minted token authorises ONLY its own
    (kind, population) — re-targeting is refused."""
    ev = Evaluator(_cfg())
    verdict = ev.evaluate(
        [
            make_sample(used_ratio=0.99, offset_s=0.0),
            make_sample(used_ratio=0.99, offset_s=300.0),
        ]
    )
    assert ev.verify_token(
        verdict.token, kind=verdict.kind, population=verdict.population
    ) is True
    # Same token, different kind ⇒ refused.
    assert ev.verify_token(
        verdict.token, kind="worktree-reclaim", population=verdict.population
    ) is False
    # Same token, different population ⇒ refused.
    assert ev.verify_token(
        verdict.token, kind=verdict.kind, population="host:/data"
    ) is False
    # The one-shot burn carries the same binding.
    assert ev.consume_token(
        verdict.token, kind="worktree-reclaim", population=verdict.population
    ) is False
    assert ev.consume_token(
        verdict.token, kind=verdict.kind, population=verdict.population
    ) is True


# ── W5 (disk-cleanup-v2): the two-leg level model ─────────────────────────


def test_critical_fires_while_cap_leg_unmet():
    """The critical leg is INDEPENDENT of the cap leg: used_ratio above
    relay sustained over critical_sustain_s fires while the 300 s cap
    leg has not."""
    ev = Evaluator(
        _cfg(
            cap_ratio=0.97,
            relay_ratio=0.95,
            sustain_s=300,
            critical_sustain_s=120,
        )
    )
    verdict = ev.evaluate(
        [
            make_sample(used_ratio=0.96, offset_s=0.0),
            make_sample(used_ratio=0.96, offset_s=60.0),
            make_sample(used_ratio=0.96, offset_s=120.0),
        ]
    )
    assert verdict.sustained is False  # the cap leg (0.96 < 0.97) unmet
    assert verdict.critical is True
    assert verdict.level == "critical"
    assert verdict.relay is True
    assert verdict.authorised is True
    assert verdict.token != ""


def test_critical_single_sample_does_not_fire():
    """C4: ONE sample at >= critical never fires (needs the sustained
    critical window)."""
    ev = Evaluator(_cfg(critical_sustain_s=120))
    verdict = ev.evaluate([make_sample(used_ratio=0.99, offset_s=0.0)])
    assert verdict.critical is False
    assert verdict.level == "none"
    assert verdict.relay is False
    assert verdict.token == ""


def test_critical_two_samples_spanning_60s_do_not_fire():
    """Two samples spanning 60 s < critical_sustain_s (120) do not fire
    the critical leg."""
    ev = Evaluator(_cfg(critical_sustain_s=120))
    verdict = ev.evaluate(
        [
            make_sample(used_ratio=0.99, offset_s=0.0),
            make_sample(used_ratio=0.99, offset_s=60.0),
        ]
    )
    assert verdict.critical is False


def test_cap_leg_fires_with_300s_window_while_critical_false():
    """The cap leg keeps its own 300 s window: 0.93 >= cap sustained 300 s
    fires level "cap" while the critical leg (0.93 < relay 0.95) is False."""
    ev = Evaluator(_cfg(cap_ratio=0.91, relay_ratio=0.95, sustain_s=300))
    verdict = ev.evaluate(
        [
            make_sample(used_ratio=0.93, offset_s=0.0),
            make_sample(used_ratio=0.93, offset_s=300.0),
        ]
    )
    assert verdict.sustained is True
    assert verdict.critical is False
    assert verdict.level == "cap"
    assert verdict.relay is False  # the cap breach alone is not relay


def test_relay_semantic_change_is_pinned():
    """W5 pin for leader ruling 4: ``relay`` now MEANS the critical leg.

    * a cap-sustained verdict below relay has ``relay`` False (the OLD
      meaning would have said False too, but for a different reason —
      here it is pinned as "the critical leg did not fire");
    * a critical verdict has ``relay`` True even when the cap leg is
      unmet (the OLD ``relay_breach and sustained`` would have said
      False here).
    """
    ev = Evaluator(_cfg(cap_ratio=0.92, relay_ratio=0.95, sustain_s=300))
    cap_only = ev.evaluate(
        [
            make_sample(used_ratio=0.93, offset_s=0.0),
            make_sample(used_ratio=0.93, offset_s=300.0),
        ]
    )
    assert cap_only.sustained is True
    assert cap_only.critical is False
    assert cap_only.relay is False

    ev2 = Evaluator(
        _cfg(
            cap_ratio=0.99,  # the cap leg cannot fire at 0.96
            relay_ratio=0.95,
            sustain_s=300,
            critical_sustain_s=120,
        )
    )
    critical_only = ev2.evaluate(
        [
            make_sample(used_ratio=0.96, offset_s=0.0),
            make_sample(used_ratio=0.96, offset_s=60.0),
            make_sample(used_ratio=0.96, offset_s=120.0),
        ]
    )
    assert critical_only.sustained is False
    assert critical_only.critical is True
    # THE SEMANTIC CHANGE: relay True with the cap leg unmet (the old
    # ``relay_breach and sustained`` would have been False).
    assert critical_only.relay is True


def test_config_invalid_level_none():
    """The config-invalid branch carries critical=False and level "none"."""
    ev = Evaluator(_cfg(valid=False, invalid_reason="relay <= cap"))
    verdict = ev.evaluate(
        [
            make_sample(used_ratio=0.99, offset_s=0.0),
            make_sample(used_ratio=0.99, offset_s=300.0),
        ]
    )
    assert verdict.critical is False
    assert verdict.level == "none"
    assert verdict.authorised is False


def test_mint_operator_override_authorised_and_one_shot():
    """mint_operator_override mints an AUTHORISED below-cap verdict whose
    token verifies for (KIND_DISK_CLEANUP, population) and burns once."""
    from daemon.services.disk_watchdog.evaluator import KIND_DISK_CLEANUP

    ev = Evaluator(_cfg())
    override = ev.mint_operator_override(used_ratio=0.5, avail_bytes=1 << 40)
    assert override.authorised is True
    assert override.authorised_by == "operator-override"
    assert override.level == "below-cap"
    assert override.sustained is False
    assert override.critical is False
    assert override.kind == KIND_DISK_CLEANUP
    assert override.population == "host:/"
    assert override.config_valid is True
    assert ev.verify_token(
        override.token, kind=KIND_DISK_CLEANUP, population="host:/"
    ) is True
    assert ev.consume_token(
        override.token, kind=KIND_DISK_CLEANUP, population="host:/"
    ) is True
    # One-shot: the burn is final.
    assert ev.verify_token(
        override.token, kind=KIND_DISK_CLEANUP, population="host:/"
    ) is False
    # The override is NOT recorded as the last evaluation outcome.
    assert ev.last_verdict is None
