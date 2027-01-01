"""The vocabulary-amendment pack (registered pack ``metrics_vocabulary_amendment``).

AD5: ``VOCABULARY_VERSION`` rides 1 → 2 with this lane (the F7 op-enum
narrowing).  The freeze marker is a RENDERED series, not a doc field:
the bump is observable in the exposition body.

Mutation table: ``P2-M8`` (``VOCABULARY_VERSION`` left at 1).
"""

from __future__ import annotations

from daemon import checkpoint_metrics as cm


class TestVocabularyVersion:
    def test_the_version_is_eleven(self) -> None:
        """P2-M8 — the bump rode this lane.

        The marker rode 1 → 2 with the central-metrics-v1 lane (the F7
        op-enum narrowing), 2 → 3 with the metrics-agent-tools lane
        (the TOOL-CATEGORY vocabulary gained the ``metrics-read``
        privileged category, so the frozen label set changed and the
        bump contract requires the marker to move), 3 → 4 with the
        nest-anomaly-report lane (the SAME axis again — the
        ``nest-report`` WRITE category joined the tool-category label
        set), 4 → 5 with that lane's Phase 3 (the ``nest-report-read``
        PRIVILEGED READ category joined), 5 → 6 with the
        memoir-store-v1 lane (the ``memoir`` privileged category (#19)
        joined the tool-category label set), 6 → 7 with the
        prompt-reload lane (the ``prompt-reload`` PRIVILEGED category
        (#20, ari-exactly) joined the tool-category label set) and
        7 → 8 with the project-operating-knowledge Phase 1 lane (the
        ``pok`` NON-privileged category joined; artifact 61 → 62 —
        both numbers re-derived mechanically at the tree, the design's
        6→7 / 60→61 were stale) and 8 → 9 with the prompt-assent lane
        (the ``prompt-assent`` PRIVILEGED category (#21, ari-exactly)
        joined the tool-category label set; artifact 62 → 63 — both
        numbers re-derived mechanically at the tree) and 9 → 10 with
        the guideline-read-tool lane (the ``guidelines`` PRIVILEGED
        READ category (#22, the first privileged grant to a sonic
        agent — sonic-leader) joined the tool-category label set;
        artifact 63 → 64 — both numbers re-derived mechanically at
        the tree) and 10 → 11 with the group-chat lane (the ``room``
        PRIVILEGED category (#23, the agent group-chat surface) joined
        the tool-category label set; artifact 65 → 66 — both numbers
        re-derived mechanically at the tree).  The P2-M8 mutation
        (the marker left at 1) still REDS this pin.

        Since the 10 → 11 room record above: 11 → 12 (view-qa,
        2026-12-12), 12 → 13 (supersession-census, 2026-12-13) and
        13 → 14 (the Empress_Love wave 3 Part 4 lane, 2026-12-26: the
        NON-privileged ``futurer-history`` + ``futurer-sweep``
        categories joined the tool-category label set; artifact
        69 → 71; NEITHER is privileged — the privileged count stays
        25).  This pin was PRE-EXISTING RED at the lane base for
        vocabulary drift — the artifact moved to 13/69 without this
        file — recorded in
        /home/nea/ensemble-scratch/pytest-empress-love/base-red-set.txt
        GROUP A:
        tests/unit/metrics/test_metrics_vocabulary_amendment.py::TestVocabularyVersion::test_the_version_is_eleven
        (assert 13 == 11).  The test NAME is HISTORICAL; the pin is 15.

        14 → 15 (the v0.33.8 futurer consult-bundle cut, 2027-01-01):
        the NON-privileged ``futurer-bundle`` category joined the
        tool-category label set (artifact 71 → 72; the privileged count
        stays 25).  The constant and the artifact move in the SAME
        change — the F-1 pair contract.
        """
        assert cm.VOCABULARY_VERSION == 15

    def test_the_version_is_an_integer(self) -> None:
        assert isinstance(cm.VOCABULARY_VERSION, int)

    def test_the_gauge_renders_the_frozen_version(self) -> None:
        rendered = cm.render_metrics()
        assert f"ensemble_metrics_vocabulary_version {cm.VOCABULARY_VERSION}" in rendered

    def test_the_frozen_vocabulary_footer_renders_the_version(self) -> None:
        rendered = cm.render_metrics()
        assert f"# frozen vocabulary version: {cm.VOCABULARY_VERSION}" in rendered

    def test_the_version_label_rides_only_the_current_release_gauge(self) -> None:
        rendered = cm.render_metrics()
        version_series = [
            line
            for line in rendered.splitlines()
            if line.startswith("ensemble_metrics_vocabulary_version")
        ]
        assert version_series == [
            f"ensemble_metrics_vocabulary_version {cm.VOCABULARY_VERSION}"
        ]


class TestFrozenVocabulariesStillDerive:
    """A1 — every closed vocabulary is derived from code, never hand-listed."""

    def test_the_instance_status_vocabulary_still_matches_the_enum(self) -> None:
        from daemon.repositories.instance.models import InstanceStatus

        assert set(cm.INSTANCE_STATUS_VOCABULARY) == {
            member.value for member in InstanceStatus
        }

    def test_the_mcp_roster_vocabulary_still_matches_the_registry(self) -> None:
        from daemon.mcp.builtin_servers import get_registry

        names = {definition.name for definition in get_registry().get_all()}
        assert names <= set(cm.MCP_ROSTER_VOCABULARY)

    def test_the_tool_category_vocabulary_still_carries_the_reserved_bucket(self) -> None:
        assert cm.RESERVED_LABEL_VALUE in cm.tool_category_vocabulary()


class TestQueryVocabularyMirror:
    """The query envelope MIRRORS the registry's vocabulary version."""

    def test_the_query_schema_version_is_one(self) -> None:
        from daemon.services.metrics_query.constants import QUERY_SCHEMA_VERSION

        assert QUERY_SCHEMA_VERSION == 1

    def test_the_envelope_mirrors_the_registry_vocabulary_version(self) -> None:
        from daemon.services.metrics_query.envelope import envelope_header
        from daemon.services.metrics_query.provider import (
            RegistryMetricsQueryProvider,
        )

        header = envelope_header(RegistryMetricsQueryProvider())
        assert header["vocabulary_version"] == cm.VOCABULARY_VERSION
        assert header["schema_version"] == 1
        assert header["activation"]["query_api"] == "auth-gated-always-on"

    def test_the_two_axes_are_independent(self) -> None:
        """AM-7 — the shape axis and the vocabulary axis are separate."""
        from daemon.services.metrics_query.constants import QUERY_SCHEMA_VERSION

        assert QUERY_SCHEMA_VERSION != cm.VOCABULARY_VERSION
