"""PHASE 8 — the F26 observability pins (plan §6, §10.4).

Assignment (§10.4): the F26 registration — the five counters, their
``allowed_values``, the verdict row, the ``REGISTERED_FAMILIES`` member and
the band.

Lane: in-memory SQLite + the in-process metric registry; NO DB, NO NETWORK,
NO DAEMON BOOT. The counters are process-durable registry objects, so the
pins read them directly after the real emit seams fire.
Base leg: every test imports its supersession symbol inside the test body →
RED (ImportError) on the base export.
"""

from __future__ import annotations

import pytest

from tests.unit._supersession_testkit import make_engine, seed_instance


@pytest.fixture()
def wiring():
    import daemon.services.metrics_query.wiring as wiring_module

    return wiring_module


class TestF26Registration:
    def test_the_five_counters_are_registered_under_f26(self, wiring):
        from daemon.services.metrics_query.wiring import w7

        registered = {m.name: m for m in wiring.registered_family_metrics()}
        for name in w7.F26_METRIC_NAMES:
            assert name in registered, f"{name} is not registered"
            metric = registered[name]
            assert metric.family == w7.FAMILY_ID == "F26"
            assert metric.kind == "counter"

    def test_every_declared_label_key_carries_allowed_values(self, wiring):
        from daemon.services.metrics_query.wiring import w7

        registered = {m.name: m for m in wiring.registered_family_metrics()}
        for name in w7.F26_METRIC_NAMES:
            metric = registered[name]
            assert metric.label_keys, f"{name} declares no label key"
            declared = set(metric.allowed_values or {})
            assert declared == set(metric.label_keys), (
                f"{name}: AM-2 requires one allowed_values set per label key"
            )
            for key in metric.label_keys:
                assert metric.allowed_values[key], f"{name}.{key} has an empty vocabulary"

    def test_the_vocabularies_are_the_documented_sizes(self, wiring):
        from daemon.services.metrics_query.wiring import vocab, w7

        registered = {m.name: m for m in wiring.registered_family_metrics()}
        assert set(registered[w7.M1_METRIC_NAME].allowed_values["outcome"]) == set(
            vocab.SUPERSEDE_OUTCOMES
        )
        assert set(registered[w7.M2_METRIC_NAME].allowed_values["handle_kind"]) == set(
            vocab.SUPERSEDE_HANDLE_KINDS
        )
        assert set(registered[w7.M3_METRIC_NAME].allowed_values["surface"]) == set(
            vocab.SUPERSEDE_REFUSAL_SURFACES
        )
        assert set(registered[w7.M4_METRIC_NAME].allowed_values["reason"]) == set(
            vocab.SUPERSEDE_SKIP_REASONS
        )
        # 17 handle kinds — the M2 label ceiling is the release registry
        assert len(vocab.SUPERSEDE_HANDLE_KINDS) == 17
        assert len(vocab.SUPERSEDE_REFUSAL_SURFACES) == 11

    def test_the_m3_vocabulary_is_reconciled_with_the_registry(self):
        from daemon.services import turn_start_surfaces as registry
        from daemon.services.metrics_query.wiring import vocab

        known = set(registry.FENCE_CLASSES) | set(registry.surface_ids())
        for value in vocab.SUPERSEDE_REFUSAL_SURFACES:
            assert value in known, f"{value} is not a registry unit"

    def test_the_verdict_row_and_the_registered_family_member(self):
        from daemon.services.metrics_query.wiring import adjudication, w7

        verdict_row = adjudication.CATALOG_FAMILY_VERDICTS[w7.FAMILY_ID]
        assert verdict_row[0] == w7.VERDICT == "IN"
        assert "w7.py" in verdict_row[1]
        assert w7.FAMILY_ID in adjudication.REGISTERED_FAMILIES

    def test_the_family_stays_inside_its_declared_band(self):
        from daemon.services.metrics_query.wiring import adjudication, vocab, w7

        band = adjudication.FAMILY_SERIES_BANDS[w7.FAMILY_ID]
        assert band == 256
        from daemon.services.metrics_query.wiring import registry as wiring_registry

        closed_space = 0
        by_name = {m.name: m for m in wiring_registry.FAMILY_METRICS}
        for name in w7.F26_METRIC_NAMES:
            metric = by_name[name]
            # ONE metric's series space is the PRODUCT of its label
            # cardinalities (M5 carries two labels), and the family's
            # closed space is the SUM over its metrics.
            series_space = 1
            for key in metric.label_keys:
                series_space *= len(metric.allowed_values[key])
            closed_space += series_space
        assert closed_space <= band
        assert closed_space == 68, (
            "5 outcomes + 17 kinds + 11 surfaces + 1 reason + (17 M5 kinds "
            "x 2 M5 reasons) — the M5 reason label grew from 1 to 2 on "
            "2026-12-15 (the system-owned skip decision joins the re-bound "
            "value); the band stays 256 (a declared ceiling, not a "
            "measurement)"
        )
        assert len(vocab.SUPERSEDE_OUTCOMES) == 5

    def test_the_m5_vocabulary_carries_the_skipped_protected_decision(self):
        """The system-owned skip MUST be a label VALUE of its own.

        The M5 ``reason`` label is a CLOSED set (AM-2): a value outside
        it folds to the reserved ``other`` and counts an invalid label —
        the skipped-protected decision would be INVISIBLE in the counter.
        """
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
        assert len(vocab.SUPERSEDE_NOT_RELEASED_REASONS) == 2
        # The registered metric carries the SAME vocabulary (the door
        # serves whatever the registration declares).
        registered = {
            m.name: m for m in w7.registered_family_metrics()
        }
        assert set(
            registered[w7.M5_METRIC_NAME].allowed_values["reason"]
        ) == set(vocab.SUPERSEDE_NOT_RELEASED_REASONS)

    def test_the_cluster_and_seam_anchor_are_recorded(self, wiring):
        from daemon.services.metrics_query.wiring import w7

        specs = wiring.registered_families()
        spec = specs[w7.FAMILY_ID]
        assert spec.cluster == w7.CLUSTER == "W7"
        assert spec.verdict == "IN"
        assert set(spec.metrics) == set(w7.F26_METRIC_NAMES)
        assert "emit_supersession_outcome" in spec.seam


class TestTheEmitSeams:
    def test_the_real_seams_increment_the_registered_counters(self, wiring):
        from daemon.services.metrics_query.wiring import w7
        from daemon.services import supersession as sup

        registered = {m.name: m for m in wiring.registered_family_metrics()}
        m1 = registered[w7.M1_METRIC_NAME]
        m2 = registered[w7.M2_METRIC_NAME]
        m3 = registered[w7.M3_METRIC_NAME]
        m4 = registered[w7.M4_METRIC_NAME]
        m5 = registered[w7.M5_METRIC_NAME]
        for metric in (m1, m2, m3, m4, m5):
            metric.reset()

        sup.emit_supersession_outcome("committed")
        sup.emit_handles_released("task", 3)
        sup.emit_handles_released("task", 0)  # a zero count emits nothing
        sup.emit_refusal("G1")
        sup.emit_standing_duty_skip()
        sup.emit_not_released("schedule_configs", sup.SUPERSEDE_NOT_RELEASED_REBOUND_TOKEN)

        assert m1.get(outcome="committed") == 1
        assert m2.get(handle_kind="task") == 3
        assert m3.get(surface="G1") == 1
        assert m4.get(reason="standing_duty") == 1
        assert m5.get(
            handle_kind="schedule_configs",
            reason=sup.SUPERSEDE_NOT_RELEASED_REBOUND_TOKEN,
        ) == 1
        for metric in (m1, m2, m3, m4, m5):
            metric.reset()

    def test_an_out_of_vocabulary_label_folds_and_is_counted(self, wiring):
        from daemon.services.metrics_query.wiring import w7
        from daemon.services import supersession as sup

        registered = {m.name: m for m in wiring.registered_family_metrics()}
        m3 = registered[w7.M3_METRIC_NAME]
        m3.reset()
        sup.emit_refusal("B99-not-a-surface")
        # the drift signal: the value folds to ``other`` and still counts
        assert m3.get() == 1
        assert m3.series_keys(), "the invalid label must leave a series"
        m3.reset()

    def test_a_refusal_on_a_real_surface_emits_m3(self, wiring):
        from daemon.services import supersession as sup
        from daemon.services.metrics_query.wiring import w7
        from tests.unit._supersession_testkit import write_supersession_row

        registered = {m.name: m for m in wiring.registered_family_metrics()}
        m3 = registered[w7.M3_METRIC_NAME]
        m3.reset()
        sup._refusal_log_windows.clear()

        engine = make_engine()
        predecessor = seed_instance(engine, status="terminated")
        successor = seed_instance(engine, status="idle")
        write_supersession_row(
            engine, predecessor_instance_id=predecessor, successor_instance_id=successor
        )
        with pytest.raises(sup.SupersededTargetRefused):
            sup.refuse_if_superseded(
                instance_id=predecessor,
                site="metrics-pin",
                surface="B2",
                engine=engine,
                source="instance_ops:caller",
                label="INSTANCE_NUDGE",
            )
        assert m3.get(surface="B2") == 1
        m3.reset()
        sup._refusal_log_windows.clear()
