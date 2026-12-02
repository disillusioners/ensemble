"""The skill-injection servability counters.

S1 (skill-delivery-truth lane): make "a deactivated body was served"
OBSERVABLE, house style — a sibling of
``daemon/services/report_integrity_metrics.py`` and
``daemon/services/schedule_fire_notify_metrics.py``: lock-guarded
module totals, ``record_*`` whole-body try/except (never raise), an
optional ``attach_sink``, ``get_*`` readers and test-only ``reset_*``.

The TRIPWIRE is ``skill_injection_deactivated_served_total`` — a
non-servable candidate reached the serve/render boundary. Post-fix it
MUST read 0: the upstream serving paths (the auto-search filter, the
explicit ``<meta>``-skill gate, the low-match advertiser) drop every
non-servable candidate before it can reach the boundary.

``skill_injection_deactivated_refused_total`` is the companion
counter: a non-servable candidate WAS refused at a serving path.
"""

from __future__ import annotations

import logging

import pytest

from daemon.services import skill_injection_metrics as metrics
from daemon.services.skill_injection_metrics import (
    SKILL_INJECTION_DEACTIVATED_REFUSED_TOTAL,
    SKILL_INJECTION_DEACTIVATED_SERVED_TOTAL,
    SKILL_INJECTION_DECLARATION_EXCLUDED_TOTAL,
)


@pytest.fixture(autouse=True)
def _reset_counters():
    """Zero the module-level counters around every test."""
    metrics.reset_deactivated_served_total()
    metrics.reset_deactivated_refused_total()
    metrics.reset_declaration_excluded_total()
    metrics.attach_sink(None)
    yield
    metrics.reset_deactivated_served_total()
    metrics.reset_deactivated_refused_total()
    metrics.reset_declaration_excluded_total()
    metrics.attach_sink(None)


# ============================================================
# The names
# ============================================================


class TestCounterNames:
    """The tripwire name is EXACT — an operator greps for it."""

    def test_the_tripwire_name_is_exact(self):
        assert (
            SKILL_INJECTION_DEACTIVATED_SERVED_TOTAL
            == "skill_injection_deactivated_served_total"
        )

    def test_the_refusal_name_is_exact(self):
        assert (
            SKILL_INJECTION_DEACTIVATED_REFUSED_TOTAL
            == "skill_injection_deactivated_refused_total"
        )

    def test_the_declaration_exclusion_name_is_exact(self):
        assert (
            SKILL_INJECTION_DECLARATION_EXCLUDED_TOTAL
            == "skill_injection_declaration_excluded_total"
        )


# ============================================================
# The counters
# ============================================================


class TestCounters:
    """Lock-guarded totals, one structured log line, an optional sink."""

    def test_the_served_counter_increments(self):
        assert metrics.get_deactivated_served_total() == 0
        metrics.record_deactivated_served(skill_id="abc123", skill_name="x")
        assert metrics.get_deactivated_served_total() == 1
        metrics.record_deactivated_served(skill_id="abc123", skill_name="x")
        assert metrics.get_deactivated_served_total() == 2

    def test_the_refused_counter_increments(self):
        assert metrics.get_deactivated_refused_total() == 0
        metrics.record_deactivated_refused(skill_id="abc123", skill_name="x")
        assert metrics.get_deactivated_refused_total() == 1

    def test_the_counters_are_independent(self):
        metrics.record_deactivated_served(skill_id="a", skill_name="x")
        assert metrics.get_deactivated_refused_total() == 0
        metrics.record_deactivated_refused(skill_id="a", skill_name="x")
        assert metrics.get_deactivated_served_total() == 1
        assert metrics.get_deactivated_refused_total() == 1

    def test_the_declaration_exclusion_counter_is_independent(self):
        """An ACTIVE row excluded by DECLARATION is never "deactivated"."""
        metrics.record_declaration_excluded(
            skill_id="c0c427a0", skill_name="x", reason="explicit_excluded"
        )
        assert metrics.get_declaration_excluded_total() == 1
        assert metrics.get_deactivated_refused_total() == 0
        assert metrics.get_deactivated_served_total() == 0

    def test_the_declaration_exclusion_counter_resets(self):
        metrics.record_declaration_excluded(skill_id="a", skill_name="x")
        metrics.reset_declaration_excluded_total()
        assert metrics.get_declaration_excluded_total() == 0

    def test_one_structured_log_line_per_increment(self, caplog):
        with caplog.at_level(logging.INFO, logger=metrics.logger.name):
            metrics.record_deactivated_served(skill_id="abc12345", skill_name="x")
        lines = [
            rec.getMessage()
            for rec in caplog.records
            if SKILL_INJECTION_DEACTIVATED_SERVED_TOTAL in rec.getMessage()
        ]
        assert len(lines) == 1
        assert "skill_id=abc12345" in lines[0]
        assert "skill_name=x" in lines[0]

    def test_the_sink_receives_the_payload(self):
        received: list[dict] = []
        metrics.attach_sink(received.append)
        metrics.record_deactivated_served(
            skill_id="abc123", skill_name="x", reason="render_boundary"
        )
        assert len(received) == 1
        payload = received[0]
        assert payload["metric"] == SKILL_INJECTION_DEACTIVATED_SERVED_TOTAL
        assert payload["value"] == 1
        assert payload["total"] == 1
        assert payload["skill_id"] == "abc123"
        assert payload["skill_name"] == "x"
        assert payload["reason"] == "render_boundary"

    def test_a_broken_sink_never_raises(self):
        def _boom(_payload):
            raise RuntimeError("sink is down")

        metrics.attach_sink(_boom)
        metrics.record_deactivated_refused(skill_id="a", skill_name="x")
        assert metrics.get_deactivated_refused_total() == 1

    def test_the_reset_helpers_zero_the_counters(self):
        metrics.record_deactivated_served(skill_id="a", skill_name="x")
        metrics.record_deactivated_refused(skill_id="a", skill_name="x")
        metrics.reset_deactivated_served_total()
        metrics.reset_deactivated_refused_total()
        assert metrics.get_deactivated_served_total() == 0
        assert metrics.get_deactivated_refused_total() == 0


# ============================================================
# The tripwire, end to end
# ============================================================


class TestTheTripwireReadsZeroAfterAFix:
    """A healthy serving episode never arms the tripwire."""

    @pytest.mark.asyncio
    async def test_a_servable_serving_episode_leaves_the_tripwire_at_zero(self):
        from types import SimpleNamespace

        from daemon.services.skill_injection_service import SkillInjectionService

        class _Search:
            async def search(self, *args, **kwargs):
                return {
                    "injected": [
                        {
                            "skill": SimpleNamespace(
                                id="live-1",
                                name="live",
                                content="# Live",
                                is_active=True,
                                status="active",
                                ab_test_group=None,
                            ),
                            "score": 0.9,
                        }
                    ],
                    "low_match": [],
                }

        class _AbRepo:
            def get_by_group(self, group):
                return None

            def increment_comparison(self, group):
                return None

        class _Repo:
            def get_ab_variants(self, group):
                return []

            def list_by_name(self, project_id, name):
                return []

            def get_by_name(self, project_id, name, generation=0):
                return None

        class _Config:
            max_inject_skills = 2

        service = SkillInjectionService(
            search_service=_Search(),
            config=_Config(),
            ab_test_repo=_AbRepo(),
            skill_repo=_Repo(),
        )

        text, ids = await service.inject_skills(
            "q", project_id="proj-1", instance_id="i", message_id="m"
        )

        assert text is not None
        assert ids == ["live-1"]
        assert metrics.get_deactivated_served_total() == 0
        assert metrics.get_deactivated_refused_total() == 0
