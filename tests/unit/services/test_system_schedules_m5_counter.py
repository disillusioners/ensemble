"""C5 — the M5 counter carries the SYSTEM-OWNED skip decision.

The reviewer follow-up (2.4b): the M5 counter
``ensemble_instance_supersede_not_released_total`` must REGISTER at boot
and it must carry the ``supersede_not_released_skipped_protected``
decision as a LABEL VALUE of its own.

WHY the vocabulary matters: the M5 ``reason`` label is a CLOSED set
(AM-2). A value outside it folds to the reserved ``other`` and counts an
invalid label — the system-owned skip decision would have been
INVISIBLE in the counter (it would read as a generic ``other``), i.e.
the counter would UNDER-REPORT a decided non-release.

This file pins:

* the M5 metric is registered (the wiring import IS the registration);
* the skipped-protected token is in the M5 ``reason`` vocabulary;
* a REAL emit through the release seam lands on the counter UNDER ITS
  OWN LABEL (not folded to ``other``);
* the band still holds after the vocabulary growth (§6.2.1).

K4(a): in-process only — no DSN, no ``--allow-db``, no subprocess.
"""

from __future__ import annotations

import pytest


@pytest.fixture()
def wiring():
    import daemon.services.metrics_query.wiring as wiring_module

    return wiring_module


def test_the_m5_counter_is_registered_at_boot(wiring):
    """The registration IS the wiring import — the counter exists as
    soon as the wiring package is imported (the boot path)."""
    from daemon.services.metrics_query.wiring import w7

    registered = {m.name: m for m in wiring.registered_family_metrics()}
    assert w7.M5_METRIC_NAME in registered
    metric = registered[w7.M5_METRIC_NAME]
    assert metric.kind == "counter"
    assert metric.family == w7.FAMILY_ID == "F26"
    # The emit seam resolves the counter BY NAME at call time.
    assert "emit_not_released" in w7.SEAM_ANCHOR


def test_the_skipped_protected_token_is_in_the_reason_vocabulary(wiring):
    """The decision is a label VALUE of its own (never folded to
    ``other``)."""
    from daemon.services.metrics_query.wiring import vocab, w7
    from daemon.services.supersession import (
        SUPERSEDE_SKIPPED_PROTECTED_TOKEN,
    )
    from daemon.services.supersession_release import (
        SUPERSEDE_SKIPPED_PROTECTED_TOKEN as RELEASE_TOKEN,
    )

    assert RELEASE_TOKEN == SUPERSEDE_SKIPPED_PROTECTED_TOKEN
    assert SUPERSEDE_SKIPPED_PROTECTED_TOKEN in (
        vocab.SUPERSEDE_NOT_RELEASED_REASONS
    )
    registered = {m.name: m for m in wiring.registered_family_metrics()}
    assert SUPERSEDE_SKIPPED_PROTECTED_TOKEN in set(
        registered[w7.M5_METRIC_NAME].allowed_values["reason"]
    )


def test_the_emit_lands_under_its_own_label(wiring):
    """A REAL emit through the release seam increments the counter under
    the skipped-protected label (NOT a folded ``other``)."""
    from daemon.services.metrics_query.wiring import w7
    from daemon.services import supersession as sup
    from daemon.services.supersession_release import (
        _emit_skipped_protected,
    )

    registered = {m.name: m for m in wiring.registered_family_metrics()}
    m5 = registered[w7.M5_METRIC_NAME]
    m5.reset()
    try:
        _emit_skipped_protected("schedule_executions", "src-1")
        assert m5.get(
            handle_kind="schedule_executions",
            reason=sup.SUPERSEDE_SKIPPED_PROTECTED_TOKEN,
        ) == 1
        # The folded bucket must NOT carry it (that would be the
        # under-report the vocabulary fixes).
        assert m5.get(handle_kind="schedule_executions", reason="other") == 0
    finally:
        m5.reset()


def test_the_emit_is_fail_safe(wiring):
    """The emit NEVER raises (a metrics failure must not break the
    release act)."""
    from daemon.services.supersession_release import (
        _emit_skipped_protected,
    )

    _emit_skipped_protected("schedule_configs", "src-2")  # no raise


def test_the_band_still_holds_after_the_vocabulary_growth(wiring):
    """§6.2.1 — a vocabulary growth re-declares the closed space in the
    SAME change; the band stays a declared ceiling."""
    from daemon.services.metrics_query.wiring import adjudication, w7

    band = adjudication.FAMILY_SERIES_BANDS[w7.FAMILY_ID]
    assert band == 256
    registered = {m.name: m for m in wiring.registered_family_metrics()}
    closed_space = 0
    for name in w7.F26_METRIC_NAMES:
        metric = registered[name]
        series_space = 1
        for key in metric.label_keys:
            series_space *= len(metric.allowed_values[key])
        closed_space += series_space
    assert closed_space == 68
    assert closed_space <= band


def test_the_protection_gate_comment_is_narrowed_to_the_carrier():
    """C5(a) — the gate's comment must NOT overstate: it protects the
    CARRIER, while the predecessor's DEFERRED EXECUTION rows ARE
    terminalized by the ungated bulk UPDATE."""
    import pathlib

    source = pathlib.Path(
        "daemon/services/supersession_release.py"
    ).read_text(encoding="utf-8")
    assert "the row is left exactly as the system wrote it" not in source
    assert "the CARRIER is left as written" in source
    assert "terminalizes every DEFERRED" in source
