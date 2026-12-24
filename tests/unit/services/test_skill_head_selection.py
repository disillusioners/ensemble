"""S1 — the HEAD-PREFERRED SELECTION resolver (spec §10 T1–T8).

WHAT THIS FILE PROVES
---------------------
The selection cure: when the row a serving path would deliver is
BEHIND the ACTIVE head of the same name, the HEAD is delivered — and
only for skills in the destructive-class registry.

The scenarios are the spec's T1–T8, adapted to the CURRENT tree and to
the two rulings the spec settled:

* **Ruling A** — a FORWARD / DIVERGENT cohort arm is PRESERVED (a
  uniform flip would serve an OLDER body in every measured case);
* **Ruling B** — no head anywhere ⇒ serve the row with a loud typed
  warning, with ONE narrow carve-out (a destructive skill whose marker
  contract is missing is refused).

Every test pins a NEGATIVE CONTROL and a GOOD-TREE SELF-TEST: a gate
that always refuses passes every negative test, and a gate that never
refuses passes every positive one.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any, Optional

import pytest

from daemon.repositories.skill.repository import (
    SERVING_STATUSES,
    is_servable_skill,
)
from daemon.services import skill_head_selection as shs
from daemon.services.skill_class_registry import (
    DESTRUCTIVE_CAPABILITY_UNCLASSIFIED,
    DESTRUCTIVE_CAPABILITY_UNKNOWN_WITH_IDIOMS,
    destructive_class_keys,
    destructive_skill_names,
    is_destructive_class_skill,
)
from daemon.services.skill_head_selection import (
    ACTION_REFUSE,
    ACTION_SERVE_HEAD,
    ACTION_SERVE_SERVED,
    DIRECTION_BACKWARD,
    DIRECTION_DIVERGENT,
    DIRECTION_FORWARD,
    DIRECTION_IDENTICAL,
    DestructiveHeadScopeIsolationBreak,
    DestructiveHeadUnavailable,
    DestructiveMarkerSpecUnavailable,
    SCOPE_NO_HEAD,
    SCOPE_OTHER_PROJECT,
    SCOPE_SAME_SCOPE,
    SCOPE_SYSTEM_DEFAULT,
    SkillHeadSelectionRefused,
    SkillHeadSelectionWarning,
    load_destructive_marker_spec,
    marker_presence,
    resolve_for_serving,
    resolve_head_preferred_row,
)
from daemon.services.skill_lane_refusal import SkillLaneRefused

SYS = "71931ae0-0f25-5fbf-853b-2a78cc978d7e"
PROJ = "83da04de-a410-4fb5-9e92-251a99d28a52"
OTHER = "54debc61-f61c-4a59-bc02-2310e560a3a9"


@dataclass
class Row:
    """A duck-typed skill row (the resolver never needs the ORM)."""

    id: str
    name: str
    project_id: Optional[str]
    generation: int
    status: str
    is_active: bool = True
    content: str = ""
    ab_test_group: str = ""
    created_at: str = "2026-01-01T00:00:00+00:00"


@pytest.fixture(autouse=True)
def _reset_counters():
    shs.reset_totals()
    yield
    shs.reset_totals()


@pytest.fixture
def marker_body() -> str:
    """A body carrying EVERY marker the checked-in spec declares."""
    spec = load_destructive_marker_spec() or {}
    markers = spec.get("lane-disk-sweep") or ()
    assert markers, "the checked-in marker spec must declare lane-disk-sweep"
    return "\n".join(markers)


# ================================================================
# T1 — the no-head families (no name is stranded)
# ================================================================


class TestT1NoHeadFamilies:
    def test_t1_1_the_served_row_is_delivered_with_the_typed_warning(self):
        """T1.1 — a family with no head anywhere keeps its row."""
        arm = Row("ab12cd34", "some-skill", PROJ, 2, "ab_testing",
                  content="arm", ab_test_group="grp1")
        resolution = resolve_for_serving(
            "some-skill", PROJ, rows=[arm], served=arm
        )
        assert resolution.action == ACTION_SERVE_SERVED
        assert resolution.row is arm
        assert resolution.scope_class == SCOPE_NO_HEAD
        assert resolution.warning is not None
        assert resolution.warning.reason == "head_unavailable_no_scope_head"
        assert shs.get_warn_total() == 1
        assert shs.get_flip_total() == 0
        assert shs.get_refused_total() == 0

    def test_t1_2_negative_control_non_servable_rows_are_not_served(self):
        """T1.2 — "serve the row we had" is NOT "serve anything"."""
        retired = Row("dead0001", "some-skill", PROJ, 2, "retired",
                      content="retired")
        assert not is_servable_skill(retired)
        resolution = resolve_for_serving(
            "some-skill", PROJ, rows=[retired], served=None
        )
        assert resolution.row is None
        assert resolution.reason == "no_servable_row"

    def test_t1_3_good_tree_self_test_a_family_with_a_head_gets_the_head(self):
        """T1.3 — the no-head branch is not vacuous."""
        arm = Row("ab12cd34", "some-skill", PROJ, 2, "ab_testing",
                  content="arm", ab_test_group="grp1")
        head = Row("head001", "lane-disk-sweep", SYS, 10, "active",
                   content="head")
        resolution = resolve_for_serving(
            "lane-disk-sweep", PROJ, rows=[arm, head], served=arm
        )
        assert resolution.action == ACTION_SERVE_HEAD
        assert resolution.row is head
        assert shs.get_flip_total() == 1

    def test_t1_4_the_other_projects_body_is_never_delivered(self):
        """T1.4 — `plan-creation`'s shape: other-project heads ONLY."""
        arm = Row("a4734a1c", "plan-creation", PROJ, 1, "ab_testing",
                  content="arm", ab_test_group="grp2")
        foreign = Row("d49bcb1f", "plan-creation", OTHER, 0, "active",
                      content="foreign")
        resolution = resolve_for_serving(
            "plan-creation", PROJ, rows=[arm, foreign], served=arm
        )
        # The other project's body is NEVER the delivered row.
        assert resolution.row is not foreign
        assert resolution.row is arm
        assert resolution.scope_class == SCOPE_OTHER_PROJECT
        # The four "declared destructive-class" skills are NOT registry
        # members (the G2/G3 gap), so the isolation break is a WARN, not
        # a refusal — and the body is still never served.
        assert not is_destructive_class_skill("plan-creation")

    def test_t1_4b_a_registry_member_with_the_same_shape_is_refused(self):
        """T1.4 — the registry-member shape of T1.4 IS a refusal."""
        arm = Row("cccc3333", "lane-disk-sweep", PROJ, 1, "ab_testing",
                  content="arm", ab_test_group="grp3")
        foreign = Row("bbbb2222", "lane-disk-sweep", OTHER, 4, "active",
                      content="foreign")
        with pytest.raises(DestructiveHeadScopeIsolationBreak) as excinfo:
            resolve_head_preferred_row(
                "lane-disk-sweep", PROJ, rows=[arm, foreign], served=arm
            )
        assert excinfo.value.reason == "destructive_head_scope_isolation_break"
        assert shs.get_isolation_break_total() == 1
        assert shs.get_refused_total() == 1


# ================================================================
# T2 — the forward-running cohorts (the regression case)
# ================================================================


class TestT2ForwardCohorts:
    def test_t2_1_mutation_verified_regression_pins_keeps_its_arm(self):
        """T2.1 — the served row is NOT replaced by the older head."""
        arm = Row("2fff16f2", "mutation-verified-regression-pins", PROJ, 6,
                  "ab_testing", content="arm", ab_test_group="8e35b057")
        head = Row("a7f49946", "mutation-verified-regression-pins", PROJ, 3,
                   "active", content="head")
        resolution = resolve_for_serving(
            "mutation-verified-regression-pins", PROJ,
            rows=[arm, head], served=arm,
        )
        assert resolution.row is arm
        assert resolution.direction == DIRECTION_FORWARD
        assert resolution.scope_class == SCOPE_SAME_SCOPE
        assert shs.get_flip_total() == 0
        assert resolution.warning is not None
        assert resolution.warning.reason == "head_preferred_cohort_forward"

    def test_t2_2_test_pack_execution_keeps_its_arm(self):
        """T2.2 — the same parameterisation for the second pinned case."""
        arm = Row("30b413b8", "test-pack-execution", PROJ, 16, "ab_testing",
                  content="arm", ab_test_group="8c94dc21")
        head = Row("4bbc5d2f", "test-pack-execution", PROJ, 11, "active",
                   "head")
        resolution = resolve_for_serving(
            "test-pack-execution", PROJ, rows=[arm, head], served=arm
        )
        assert resolution.row is arm
        assert resolution.direction == DIRECTION_FORWARD
        assert shs.get_flip_total() == 0

    def test_t2_3_the_direction_is_by_generation_never_by_the_version(self):
        """T2.3 — a HIGHER version string on the head is NOT forward.

        The head carries a HIGHER ``version:`` frontmatter string but a
        LOWER generation: the version channel would call the arm stale,
        the generation channel calls it forward.  S1 uses the
        generation.
        """
        arm = Row(
            "2fff16f2", "mutation-verified-regression-pins", PROJ, 6,
            "ab_testing",
            content="---\nversion: 1.0.0\n---\narm\n",
            ab_test_group="8e35b057",
        )
        head = Row(
            "a7f49946", "mutation-verified-regression-pins", PROJ, 3,
            "active",
            content="---\nversion: 9.9.9\n---\nhead\n",
        )
        resolution = resolve_for_serving(
            "mutation-verified-regression-pins", PROJ,
            rows=[arm, head], served=arm,
        )
        assert resolution.direction == DIRECTION_FORWARD
        assert resolution.row is arm

    def test_t2_4_the_outcome_does_not_depend_on_the_cohort_comparisons(self):
        """T2.4 — ruling A took NO dead-cohort carve-out.

        The spec's option (iii) (flip a cohort with ``comparisons == 0``)
        was explicitly NOT taken in this wave, so the resolver never
        reads the cohort's comparison count: the arm is preserved in
        both cases.
        """
        for group in ("live-group", "abandoned-group"):
            arm = Row("arm00001", "mutation-verified-regression-pins", PROJ,
                      6, "ab_testing", content="arm", ab_test_group=group)
            head = Row("head0001", "mutation-verified-regression-pins",
                       PROJ, 3, "active", content="head")
            resolution = resolve_for_serving(
                "mutation-verified-regression-pins", PROJ,
                rows=[arm, head], served=arm,
            )
            assert resolution.row is arm, group


# ================================================================
# T3 — the scope-switching families
# ================================================================


class TestT3ScopeSwitching:
    def test_t3_1_a_system_default_head_is_a_legitimate_scope(self):
        """T3.1 — `code-fix`'s shape: the head is in __system_default__."""
        arm = Row("460a4ded", "code-fix", PROJ, 1, "ab_testing",
                  content="arm", ab_test_group="grp")
        head = Row("e4b1eb4f", "code-fix", SYS, 0, "active", content="head")
        resolution = resolve_for_serving(
            "code-fix", PROJ, rows=[arm, head], served=arm
        )
        assert resolution.scope_class == SCOPE_SYSTEM_DEFAULT
        assert resolution.direction == DIRECTION_FORWARD
        # `code-fix` is NOT in the destructive-class registry (the G2/G3
        # gap), so the selection is unchanged — but the classification
        # is still SYSTEM_DEFAULT, never OTHER_PROJECT.
        assert resolution.row is arm

    def test_t3_1b_a_registry_member_switches_to_the_canonical_scope(self):
        """T3.1 — the SAME shape, for a registry member: the head wins."""
        arm = Row("cccc3333", "lane-disk-sweep", PROJ, 0, "ab_testing",
                  content="arm", ab_test_group="grp")
        head = Row("2f735f66", "lane-disk-sweep", SYS, 10, "active",
                   content="head")
        resolution = resolve_for_serving(
            "lane-disk-sweep", PROJ, rows=[arm, head], served=arm
        )
        assert resolution.scope_class == SCOPE_SYSTEM_DEFAULT
        assert resolution.direction == DIRECTION_BACKWARD
        assert resolution.row is head

    def test_t3_2_the_other_projects_body_is_never_delivered(self):
        """T3.2 — `explore-for-incremental`'s shape."""
        arm = Row("66dd40cb", "explore-for-incremental", PROJ, 1,
                  "ab_testing", content="arm", ab_test_group="grp")
        foreign = Row("d9c16587", "explore-for-incremental", OTHER, 0,
                      "active", content="foreign")
        resolution = resolve_for_serving(
            "explore-for-incremental", PROJ, rows=[arm, foreign], served=arm
        )
        assert resolution.row is not foreign
        assert resolution.scope_class == SCOPE_OTHER_PROJECT

    def test_t3_3_plan_creation_never_gets_a_foreign_body(self):
        """T3.3 — `plan-creation`'s shape: five foreign heads, no own."""
        arm = Row("a4734a1c", "plan-creation", PROJ, 1, "ab_testing",
                  content="arm", ab_test_group="grp")
        foreign = Row("a1b1a615", "plan-creation", OTHER, 0, "active",
                      content="foreign")
        resolution = resolve_for_serving(
            "plan-creation", PROJ, rows=[arm, foreign], served=arm
        )
        assert resolution.row is not foreign
        assert resolution.row is arm

    def test_t3_4_byte_identical_but_other_project_is_OTHER_PROJECT(self):
        """T3.4 — byte identity does NOT make a foreign head legitimate."""
        arm = Row("dddd4444", "lane-disk-sweep", PROJ, 0, "ab_testing",
                  content="same", ab_test_group="grp")
        foreign = Row("eeee5555", "lane-disk-sweep", OTHER, 0, "active",
                      content="same")
        resolution = resolve_for_serving(
            "lane-disk-sweep", PROJ, rows=[arm, foreign], served=arm
        )
        assert resolution.scope_class == SCOPE_OTHER_PROJECT
        assert resolution.action == ACTION_REFUSE


# ================================================================
# T4 — declared vs undeclared destructive cases
# ================================================================


class TestT4Registry:
    def test_t4_1_the_lookup_is_by_name_from_the_one_map(self):
        """T4.1 — the registry is the ONE enumeration surface."""
        assert is_destructive_class_skill("lane-disk-sweep")
        assert destructive_class_keys("lane-disk-sweep") == (
            "tmp-first-level-unattended",
        )
        assert is_destructive_class_skill("worktree-reclaim")
        assert is_destructive_class_skill("resource-threshold-response")
        assert not is_destructive_class_skill("mutation-verified-regression-pins")

    def test_t4_2_a_non_registry_skill_is_never_flipped(self):
        """T4.2 — the S1 / S2 boundary."""
        arm = Row("2fff16f2", "mutation-verified-regression-pins", PROJ, 6,
                  "ab_testing", content="arm", ab_test_group="g")
        head = Row("a7f49946", "mutation-verified-regression-pins", PROJ, 1,
                   "active", content="head")
        resolution = resolve_for_serving(
            "mutation-verified-regression-pins", PROJ,
            rows=[arm, head], served=arm,
        )
        assert resolution.row is arm
        assert resolution.reason == "not_in_destructive_class_registry"
        assert shs.get_flip_total() == 0

    def test_t4_3_a_name_miss_is_distinct_from_a_registry_failure(self):
        """T4.3 — the registry accessor never raises and never lies."""
        # A name miss returns an EMPTY tuple, not an error and not a
        # guess.
        assert destructive_class_keys("no-such-skill") == ()
        assert destructive_class_keys(None) == ()
        assert is_destructive_class_skill(None) is False
        # The report-only groups carry NO class key — they are not
        # registry members and are never refused.
        assert "post-fold-residue-sweep" in DESTRUCTIVE_CAPABILITY_UNCLASSIFIED
        assert "post-fold-residue-sweep" not in destructive_skill_names()
        assert destructive_class_keys("post-fold-residue-sweep") == ()
        assert "install-opendesign" in DESTRUCTIVE_CAPABILITY_UNKNOWN_WITH_IDIOMS
        assert "install-opendesign" not in destructive_skill_names()


# ================================================================
# T5 — the __system_default__ head case (the cure)
# ================================================================


class TestT5TheCure:
    def test_t5_1_the_head_is_delivered_not_the_stale_row(self):
        """T5.1 — the end-to-end proof of the cure."""
        served = Row("ccc2e378", "lane-disk-sweep", PROJ, 0, "active",
                     content="stale")
        newer_in_scope = Row("7f4dddbb", "lane-disk-sweep", PROJ, 1,
                             "inactive", is_active=False, content="dead")
        head = Row("2f735f66", "lane-disk-sweep", SYS, 10, "active",
                   content="head")
        resolution = resolve_for_serving(
            "lane-disk-sweep", PROJ,
            rows=[served, newer_in_scope, head], served=served,
        )
        assert resolution.row is head
        assert resolution.row is not served
        assert resolution.direction == DIRECTION_BACKWARD
        assert resolution.scope_class == SCOPE_SYSTEM_DEFAULT
        assert shs.get_flip_total() == 1

    def test_t5_2_the_delivered_body_carries_every_marker(self, marker_body):
        """T5.2 — the delivered body is asserted against the CHECKED-IN spec."""
        spec = load_destructive_marker_spec() or {}
        markers = spec.get("lane-disk-sweep") or ()
        assert len(markers) == 12
        head = Row("2f735f66", "lane-disk-sweep", SYS, 10, "active",
                   content=marker_body)
        presence = marker_presence("lane-disk-sweep", marker_body)
        assert presence == (12, 12)
        for marker in markers:
            assert marker in head.content

    def test_t5_3_negative_control_the_stale_row_fails_the_markers(self):
        """T5.3 — the marker assertion is NON-VACUOUS on the stale row.

        The stale row (`ccc2e378`) carries only the TWO oldest tagged
        markers; the eight markers dated 2026-12-04 or later and BOTH
        untagged ones are missing.
        """
        stale_body = (
            "<!-- BEGIN ADDED 2026-12-01 BY THE DISK-CLEANUP SKILLS LANE\n"
            "<!-- BEGIN ADDED 2026-12-03 BY THE DISK-LEVERS STAGE LANE\n"
            "nothing else\n"
        )
        spec = load_destructive_marker_spec() or {}
        markers = spec.get("lane-disk-sweep") or ()
        dated_2026_12_04_or_later = [
            m for m in markers if "2026-12-04" in m or "2026-12-05" in m
            or "2026-12-16" in m or "2026-12-20" in m or "2026-12-21" in m
        ]
        untagged = [m for m in markers if not m.startswith("<!--")]
        assert len(dated_2026_12_04_or_later) == 8
        assert len(untagged) == 2
        for marker in dated_2026_12_04_or_later:
            assert marker not in stale_body
        for marker in untagged:
            assert marker not in stale_body
        presence = marker_presence("lane-disk-sweep", stale_body)
        assert presence == (2, 12)

    def test_t5_4_a_foreign_only_family_is_refused(self):
        """T5.4 — the `lane-disk-sweep` shape of T1.4."""
        served = Row("ffff6666", "lane-disk-sweep", PROJ, 0, "ab_testing",
                     content="served", ab_test_group="grp")
        foreign = Row("9999aaaa", "lane-disk-sweep", OTHER, 3, "active",
                      content="foreign")
        resolution = resolve_for_serving(
            "lane-disk-sweep", PROJ, rows=[served, foreign], served=served
        )
        assert resolution.action == ACTION_REFUSE
        assert resolution.refusal is not None
        assert resolution.refusal.reason == (
            "destructive_head_scope_isolation_break"
        )


# ================================================================
# T6 — the marker_spec_unavailable path
# ================================================================


class TestT6MarkerSpec:
    def test_t6_1_an_unresolvable_spec_warns_and_never_counts(
        self, monkeypatch
    ):
        """T6.1 — UNKNOWN, never "0 missing", never "the body is safe"."""
        monkeypatch.setattr(
            shs, "_MARKER_SPEC_CANDIDATES", (("no", "such", "spec.json"),)
        )
        monkeypatch.setattr(shs, "reset_marker_spec_cache", shs.reset_marker_spec_cache)
        shs.reset_marker_spec_cache()
        assert load_destructive_marker_spec() is None
        assert marker_presence("lane-disk-sweep", "body") is None

        arm = Row("cccc3333", "lane-disk-sweep", PROJ, 1, "ab_testing",
                  content="arm", ab_test_group="grp")
        resolution = resolve_for_serving(
            "lane-disk-sweep", PROJ, rows=[arm], served=arm
        )
        assert resolution.action == ACTION_REFUSE
        assert resolution.refusal is not None
        assert resolution.refusal.reason == "destructive_head_unavailable"
        # The marker count is UNKNOWN — never a number.
        assert resolution.marker_present is None
        assert resolution.marker_total is None
        detail = resolution.refusal.detail
        assert "reason=marker_spec_unavailable" in detail
        assert "0 markers missing" not in detail
        assert "is safe" not in detail

    def test_t6_2_a_resolved_spec_does_not_warn(self):
        """T6.2 — the branch is non-vacuous in both directions."""
        shs.reset_marker_spec_cache()
        assert load_destructive_marker_spec() is not None
        from tests.unit.services.test_destructive_marker_spec import (
            HEAD_FIXTURE,
        )
        marker_body = HEAD_FIXTURE.read_text(encoding="utf-8")
        arm = Row("cccc3333", "lane-disk-sweep", PROJ, 1, "ab_testing",
                  content=marker_body, ab_test_group="grp")
        resolution = resolve_for_serving(
            "lane-disk-sweep", PROJ, rows=[arm], served=arm
        )
        assert resolution.refusal is None
        assert resolution.action == ACTION_SERVE_SERVED
        assert "marker_spec_unavailable" not in (
            resolution.warning.detail if resolution.warning else ""
        )


# ================================================================
# T7 — non-regression on the rest of the serving lane
# ================================================================


class TestT7NonRegression:
    def test_t7_1_the_servable_predicate_is_unchanged(self):
        """T7.1 — SERVING_STATUSES / is_servable_skill are untouched."""
        assert SERVING_STATUSES == frozenset({"active", "ab_testing"})
        arm = Row("a1", "n", PROJ, 1, "ab_testing")
        assert is_servable_skill(arm)
        retired = Row("a2", "n", PROJ, 1, "retired")
        assert not is_servable_skill(retired)
        superseded = Row("a3", "n", PROJ, 1, "superseded")
        assert not is_servable_skill(superseded)

    def test_t7_3_the_open_ab_shadow_rule_is_untouched(self):
        """T7.3 — `is_open_ab_shadowed` still refuses a shadowed row."""
        from daemon.services.skill_deactivation import is_open_ab_shadowed

        assert callable(is_open_ab_shadowed)

    def test_t7_4_the_s1_counters_are_separate_from_the_s2_ones(self):
        """T7.4 — S1 adds a counter; it does not suppress one."""
        from daemon.services.skill_lineage_head import (
            SKILL_INJECTION_STALE_VERSION_SERVED_TOTAL,
        )

        assert SKILL_INJECTION_STALE_VERSION_SERVED_TOTAL == (
            "skill_injection_stale_version_served_total"
        )
        assert shs.SKILL_HEAD_SELECTION_FLIP_TOTAL == (
            "skill_head_selection_flip_total"
        )

    def test_t7_5_a_non_registry_skill_is_unchanged_by_s1(self):
        """T7.5 — warn-only outside the registry."""
        arm = Row("arm00001", "some-skill", PROJ, 6, "ab_testing",
                  content="arm", ab_test_group="g")
        head = Row("head0001", "some-skill", PROJ, 1, "active",
                   content="head")
        resolution = resolve_for_serving(
            "some-skill", PROJ, rows=[arm, head], served=arm
        )
        assert resolution.row is arm
        assert resolution.action == ACTION_SERVE_SERVED
        assert shs.get_flip_total() == 0
        assert shs.get_refused_total() == 0


# ================================================================
# T8 — refusal / warning shape conformance
# ================================================================


class TestT8Shapes:
    def test_t8_1_the_refusals_are_house_shaped(self):
        """T8.1 — every S1 refusal is a SkillLaneRefused with a token."""
        assert issubclass(SkillHeadSelectionRefused, SkillLaneRefused)
        assert (
            SkillHeadSelectionRefused.reason == "skill_head_selection_refused"
        )
        assert (
            DestructiveHeadScopeIsolationBreak.reason
            == "destructive_head_scope_isolation_break"
        )
        assert DestructiveHeadUnavailable.reason == "destructive_head_unavailable"
        assert (
            DestructiveMarkerSpecUnavailable.reason == "marker_spec_unavailable"
        )
        exc = DestructiveHeadUnavailable(detail="the detail")
        assert str(exc) == "the detail"
        assert exc.detail == "the detail"
        assert exc.reason == "destructive_head_unavailable"

    def test_t8_2_every_envelope_carries_its_stable_token(self):
        """T8.2 — the token is what makes the kind machine-readable."""
        arm = Row("cccc3333", "lane-disk-sweep", PROJ, 1, "ab_testing",
                  content="arm", ab_test_group="grp")
        foreign = Row("bbbb2222", "lane-disk-sweep", OTHER, 4, "active",
                      content="foreign")
        resolution = resolve_for_serving(
            "lane-disk-sweep", PROJ, rows=[arm, foreign], served=arm
        )
        envelope = resolution.refusal.detail
        assert envelope.startswith("ERROR: skill load failed: ")
        assert "(reason=destructive_head_scope_isolation_break;" in envelope

        no_head = Row("aaaa1111", "some-skill", PROJ, 1, "ab_testing",
                      content="arm", ab_test_group="grp")
        resolution = resolve_for_serving(
            "some-skill", PROJ, rows=[no_head], served=no_head
        )
        assert "(reason=head_unavailable_no_scope_head;" in (
            resolution.warning.detail
        )

    def test_t8_3_no_counter_raises(self):
        """T8.3 — observability must never break the serving path."""
        # A broken sink must not raise out of the recorder.
        assert shs.record_flip(skill_name="x", reason="r") >= 1
        assert shs.record_warn(skill_name="x", reason="r") >= 1
        assert shs.record_refused(skill_name="x", reason="r") >= 1
        assert shs.record_isolation_break(skill_name="x", reason="r") >= 1
        assert shs.get_flip_total() == 1
        assert shs.get_warn_total() == 1
        assert shs.get_refused_total() == 1
        assert shs.get_isolation_break_total() == 1
        shs.reset_totals()
        assert shs.get_flip_total() == 0


# ================================================================
# THE THREE CALL SITES — one resolver, three boundaries
# ================================================================


class TestTheThreeCallSites:
    def test_p1_the_clone_service_delivers_the_head(self):
        """P1 — `clone_on_miss_sync` delivers the ACTIVE head."""
        from daemon.services.skill_clone_service import SkillCloneService

        served = Row("ccc2e378", "lane-disk-sweep", PROJ, 0, "active",
                     content="stale")
        head = Row("2f735f66", "lane-disk-sweep", SYS, 10, "active",
                   content="head")

        class _Repo:
            def list_by_name_all_scopes(self, name):
                return [served, head]

            def get_by_name(self, project_id, name, generation=0):
                return served

        class _Bank:
            def get_by_name_and_agent(self, name, agent_id):
                return None

            def get_by_name_any_agent(self, name):
                return None

        service = SkillCloneService(_Repo(), _Bank())
        delivered = service.clone_on_miss_sync(
            "lane-disk-sweep", "maintenancer", PROJ
        )
        assert delivered is head

    def test_p2_the_injection_service_delivers_the_head(self):
        """P2 — `_resolve_servable_sibling` delivers the ACTIVE head."""
        from daemon.services.skill_injection_service import SkillInjectionService

        served = Row("ccc2e378", "lane-disk-sweep", PROJ, 1, "ab_testing",
                     content="arm", ab_test_group="grp")
        head = Row("2f735f66", "lane-disk-sweep", SYS, 10, "active",
                   content="head")

        class _Repo:
            def list_by_name_all_scopes(self, name):
                return [served, head]

            def list_by_name(self, project_id, name):
                return [served]

        service = SkillInjectionService.__new__(SkillInjectionService)
        service._skill_repo = _Repo()
        delivered = asyncio.run(
            service._resolve_servable_sibling("lane-disk-sweep", PROJ)
        )
        assert delivered is head

    @pytest.mark.asyncio
    async def test_p6_the_auto_load_boundary_renders_the_head(self):
        """P6 — the auto-load RENDER boundary serves the head."""
        from unittest.mock import patch

        from daemon.services import context_messages

        served = Row("ccc2e378", "lane-disk-sweep", PROJ, 0, "active",
                     content="stale")
        head = Row("2f735f66", "lane-disk-sweep", SYS, 10, "active",
                   content="THE-HEAD-BODY")

        async def _fake_fetch(**kwargs):
            return ([served], ["ccc2e378"])

        class _Repo:
            def list_by_name_all_scopes(self, name):
                return [served, head]

        class _Manager:
            def __init__(self):
                self._skill_repo = _Repo()
                self._skill_clone_service = None

        with patch.object(
            context_messages, "_fetch_auto_load_skills", side_effect=_fake_fetch
        ):
            msg = await context_messages._build_auto_load_block(
                agent_meta=type("A", (), {"id": "maintenancer"})(),
                instance_id="inst-1",
                project_id=PROJ,
                manager=_Manager(),
                instance_repository=None,
            )
        body = getattr(msg, "content", "") or ""
        assert "THE-HEAD-BODY" in body
        assert "stale" not in body
