"""The stale-injection guard — loud, additive, non-fatal.

The guard fires when the row being SERVED is STRICTLY behind the
lineage head: it logs at ERROR level, increments a counter, and renders
a VISIBLE MARKER line into the auto-load block. The marker is ADDITIVE:
it never removes, truncates, replaces or blocks the skill body.

A guard failure (DB error, unparseable content, a repository without
the cross-scope lister) degrades to a WARNING log and NO marker — it
must never crash the daemon and never block message assembly.
"""

from __future__ import annotations

import logging
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from daemon.services import skill_lineage_head as head_mod
from daemon.services import context_messages
from daemon.services.skill_lineage_head import (
    STALE_SKILL_VERSION_MARKER,
    check_injected_skill_staleness,
    get_stale_version_served_total,
    render_stale_version_marker,
    reset_stale_version_served_total,
    resolve_lineage_head,
    build_candidate,
)


DEACTIVATED_MARKER = "DEACTIVATED-BODY-MARKER"
LIVE_MARKER = "LIVE-BODY-MARKER"


@pytest.fixture(autouse=True)
def _reset_counter():
    reset_stale_version_served_total()
    yield
    reset_stale_version_served_total()


# ============================================================
# Doubles
# ============================================================


def _skill_row(
    *,
    skill_id: str,
    name: str = "resource-threshold-response",
    content: str,
    generation: int = 0,
    created_at: str = "2026-01-01T00:00:00+00:00",
):
    return SimpleNamespace(
        id=skill_id,
        name=name,
        content=content,
        generation=generation,
        created_at=created_at,
    )


def _repo(*rows):
    class _Repo:
        def list_by_name_all_scopes(self, name):
            return [r for r in rows if r.name == name]
    return _Repo()


def _bank_repo(row):
    class _Bank:
        def get_by_name_any_agent(self, name):
            return row if row is not None and getattr(row, "name", None) == name else None
    return _Bank()


# ============================================================
# The guard fires
# ============================================================


class TestTheGuardFires:
    def test_stale_injected_version_fires_error_log_counter_and_marker(self, caplog):
        injected = _skill_row(
            skill_id="injected-1",
            content="---\nversion: 1.1.0\n---\n# Body\n",
        )
        head_row = _skill_row(
            skill_id="head-1",
            name="resource-threshold-response",
            content="---\nversion: 1.2.2\n---\n# Body\n",
            generation=3,
            created_at="2026-02-02T00:00:00+00:00",
        )
        repo = _repo(head_row)

        with caplog.at_level(logging.ERROR, logger=head_mod.logger.name):
            check = check_injected_skill_staleness(
                skill=injected, skill_repo=repo, skill_bank_repo=None
            )

        assert check.stale is True
        assert check.injected_version == "1.1.0"
        assert check.head_version == "1.2.2"
        assert check.head_skill_id == "head-1"
        assert check.reason == "injected_behind_head"

        marker = render_stale_version_marker(check)
        assert marker.startswith(STALE_SKILL_VERSION_MARKER)
        # The full pinned literal shape — greppable and stable.
        assert marker == (
            "[STALE SKILL VERSION] name=resource-threshold-response "
            "injected=1.1.0 head=1.2.2 head_skill_id=head-1 — this body is "
            "BEHIND the lineage head; treat it as OUT OF DATE."
        )

        assert get_stale_version_served_total() == 1
        # ERROR log fired (at least one ERROR record on our logger).
        assert any(r.levelno == logging.ERROR for r in caplog.records)

    def test_the_counter_increments_per_firing(self, caplog):
        injected = _skill_row(skill_id="i", content="---\nversion: 1.1.0\n---\n")
        head_row = _skill_row(skill_id="h", content="---\nversion: 1.2.2\n---\n", created_at="2026-02-02T00:00:00+00:00")
        repo = _repo(head_row)
        for _ in range(3):
            check_injected_skill_staleness(skill=injected, skill_repo=repo, skill_bank_repo=None)
        assert get_stale_version_served_total() == 3

    def test_the_bank_template_is_considered_as_a_head_candidate(self, caplog):
        injected = _skill_row(skill_id="i", content="---\nversion: 1.1.0\n---\n")
        bank_row = SimpleNamespace(
            id="bank-head",
            name="resource-threshold-response",
            content="---\nversion: 1.5.0\n---\n",
            created_at="2026-03-03T00:00:00+00:00",
        )
        # No skills rows → head comes only from the bank.
        repo = _repo()
        bank_repo = _bank_repo(bank_row)
        check = check_injected_skill_staleness(
            skill=injected, skill_repo=repo, skill_bank_repo=bank_repo
        )
        assert check.stale is True
        assert check.head_version == "1.5.0"
        assert check.head_skill_id == "bank-head"
        assert get_stale_version_served_total() == 1


# ============================================================
# The guard is silent
# ============================================================


class TestTheGuardIsSilent:
    def test_injected_equal_to_head_is_silent(self, caplog):
        injected = _skill_row(skill_id="i", content="---\nversion: 1.1.0\n---\n")
        head_row = _skill_row(skill_id="h", content="---\nversion: 1.1.0\n---\n", created_at="2026-02-02T00:00:00+00:00")
        repo = _repo(head_row)
        with caplog.at_level(logging.ERROR, logger=head_mod.logger.name):
            check = check_injected_skill_staleness(
                skill=injected, skill_repo=repo, skill_bank_repo=None
            )
        assert check.stale is False
        assert get_stale_version_served_total() == 0
        assert not any(r.levelno == logging.ERROR for r in caplog.records)

    def test_injected_ahead_of_head_is_silent(self, caplog):
        injected = _skill_row(skill_id="i", content="---\nversion: 2.0.0\n---\n")
        head_row = _skill_row(skill_id="h", content="---\nversion: 1.1.0\n---\n", created_at="2026-02-02T00:00:00+00:00")
        repo = _repo(head_row)
        with caplog.at_level(logging.ERROR, logger=head_mod.logger.name):
            check = check_injected_skill_staleness(
                skill=injected, skill_repo=repo, skill_bank_repo=None
            )
        assert check.stale is False
        assert get_stale_version_served_total() == 0
        assert not any(r.levelno == logging.ERROR for r in caplog.records)

    def test_only_gen_0_exists_means_the_head_is_the_injected_row(self):
        injected = _skill_row(skill_id="only", content="---\nversion: 1.1.0\n---\n")
        # The injected row IS in the repo (same id) — head == injected.
        repo = _repo(injected)
        check = check_injected_skill_staleness(
            skill=injected, skill_repo=repo, skill_bank_repo=None
        )
        assert check.stale is False
        assert get_stale_version_served_total() == 0

    def test_unparseable_injected_version_is_silent(self):
        injected = _skill_row(skill_id="i", content="# Body\nno frontmatter\n")
        head_row = _skill_row(skill_id="h", content="---\nversion: 1.2.2\n---\n", created_at="2026-02-02T00:00:00+00:00")
        repo = _repo(head_row)
        check = check_injected_skill_staleness(
            skill=injected, skill_repo=repo, skill_bank_repo=None
        )
        assert check.stale is False
        assert get_stale_version_served_total() == 0

    def test_no_head_is_silent(self):
        injected = _skill_row(skill_id="i", content="---\nversion: 1.1.0\n---\n")
        repo = _repo()
        check = check_injected_skill_staleness(
            skill=injected, skill_repo=repo, skill_bank_repo=None
        )
        assert check.stale is False
        assert get_stale_version_served_total() == 0

    def test_the_inversion_case_does_not_fire_for_the_newer_gen0(self):
        # gen 0 carries a NEWER version than gen 3 → gen 0 IS the head.
        # The injected gen-0 body is therefore NOT stale.
        gen0_new = _skill_row(
            skill_id="gen0-new", content="---\nversion: 1.3.0\n---\n",
            generation=0, created_at="2026-01-01T00:00:00+00:00",
        )
        gen3_old = _skill_row(
            skill_id="gen3-old", content="---\nversion: 1.2.2\n---\n",
            generation=3, created_at="2026-02-02T00:00:00+00:00",
        )
        repo = _repo(gen0_new, gen3_old)
        check = check_injected_skill_staleness(
            skill=gen0_new, skill_repo=repo, skill_bank_repo=None
        )
        assert check.stale is False
        assert get_stale_version_served_total() == 0


# ============================================================
# The guard never raises
# ============================================================


class TestTheGuardNeverRaises:
    def test_an_exploding_read_degrades_to_warning_and_no_marker(self, caplog):
        class _BoomRepo:
            def list_by_name_all_scopes(self, name):
                raise RuntimeError("boom")

        injected = _skill_row(skill_id="i", content="---\nversion: 1.1.0\n---\n")
        with caplog.at_level(logging.WARNING, logger=head_mod.logger.name):
            check = check_injected_skill_staleness(
                skill=injected, skill_repo=_BoomRepo(), skill_bank_repo=None
            )
        assert check.stale is False
        assert get_stale_version_served_total() == 0
        assert any(r.levelno == logging.WARNING for r in caplog.records)

    def test_a_repository_without_the_new_method_degrades_to_warning(self, caplog):
        class _OldRepo:
            def get(self, sid):
                return None

        injected = _skill_row(skill_id="i", content="---\nversion: 1.1.0\n---\n")
        with caplog.at_level(logging.WARNING, logger=head_mod.logger.name):
            check = check_injected_skill_staleness(
                skill=injected, skill_repo=_OldRepo(), skill_bank_repo=None
            )
        assert check.stale is False
        assert get_stale_version_served_total() == 0
        assert any(r.levelno == logging.WARNING for r in caplog.records)

    def test_a_failing_bank_repo_degrades_gracefully(self, caplog):
        injected = _skill_row(skill_id="i", content="---\nversion: 1.1.0\n---\n")
        head_row = _skill_row(skill_id="h", content="---\nversion: 1.2.2\n---\n", created_at="2026-02-02T00:00:00+00:00")
        repo = _repo(head_row)

        class _BoomBank:
            def get_by_name_any_agent(self, name):
                raise RuntimeError("bank boom")

        with caplog.at_level(logging.WARNING, logger=head_mod.logger.name):
            check = check_injected_skill_staleness(
                skill=injected, skill_repo=repo, skill_bank_repo=_BoomBank()
            )
        # The skills-side head is still computable; the bank's failure
        # degrades the whole guard (no partial candidates).
        assert check.stale is False
        assert get_stale_version_served_total() == 0
        assert any(r.levelno == logging.WARNING for r in caplog.records)

    def test_a_raising_lister_repo_degrades_to_guard_failure(self, caplog):
        class _RaisingListerRepo:
            def list_by_name_all_scopes(self, name):
                raise RuntimeError("boom")

        injected = _skill_row(skill_id="i", content="---\nversion: 1.1.0\n---\n")
        with caplog.at_level(logging.WARNING, logger=head_mod.logger.name):
            check = check_injected_skill_staleness(
                skill=injected, skill_repo=_RaisingListerRepo(), skill_bank_repo=None
            )
        assert check.stale is False
        assert check.reason == "guard_failure"

    def test_a_repo_without_the_lister_degrades_to_guard_failure(self, caplog):
        class _NoListerRepo:
            def get(self, sid):
                return None

        injected = _skill_row(skill_id="i", content="---\nversion: 1.1.0\n---\n")
        with caplog.at_level(logging.WARNING, logger=head_mod.logger.name):
            check = check_injected_skill_staleness(
                skill=injected, skill_repo=_NoListerRepo(), skill_bank_repo=None
            )
        assert check.stale is False
        assert check.reason == "guard_failure"

    def test_a_none_skill_repo_degrades_to_guard_failure_not_no_head(self):
        injected = _skill_row(skill_id="i", content="---\nversion: 1.1.0\n---\n")
        check = check_injected_skill_staleness(
            skill=injected, skill_repo=None, skill_bank_repo=None
        )
        assert check.stale is False
        assert check.reason == "guard_failure"
        assert check.reason != "no_head"

    def test_a_none_skill_repo_is_silent(self):
        injected = _skill_row(skill_id="i", content="---\nversion: 1.1.0\n---\n")
        check = check_injected_skill_staleness(
            skill=injected, skill_repo=None, skill_bank_repo=None
        )
        assert check.stale is False
        assert get_stale_version_served_total() == 0

    def test_a_zero_candidate_repo_reports_no_head(self):
        class _EmptyRepo:
            def list_by_name_all_scopes(self, name):
                return []

        injected = _skill_row(skill_id="i", content="---\nversion: 1.1.0\n---\n")
        check = check_injected_skill_staleness(
            skill=injected, skill_repo=_EmptyRepo(), skill_bank_repo=None
        )
        assert check.stale is False
        assert check.reason == "no_head"


# ============================================================
# The seam — the marker is rendered into the auto-load block
# ============================================================


class TestTheSeamRendersTheMarker:
    @pytest.mark.asyncio
    async def test_the_marker_is_rendered_and_the_body_survives(self, caplog):
        from unittest.mock import patch

        injected = SimpleNamespace(
            id="injected-1",
            name="resource-threshold-response",
            content="---\nversion: 1.1.0\n---\n# Live\n" + LIVE_MARKER,
            is_active=True,
            status="active",
        )

        async def _fake_fetch(**kwargs):
            return ([injected], ["injected-1"])

        # Fake repo exposing the cross-scope lister, returning a newer head.
        head_row = SimpleNamespace(
            id="head-1",
            name="resource-threshold-response",
            content="---\nversion: 1.2.2\n---\n# Head\n",
            generation=3,
            created_at="2026-02-02T00:00:00+00:00",
        )

        class _Repo:
            def list_by_name_all_scopes(self, name):
                return [head_row]

        class _Manager:
            def __init__(self):
                self._skill_repo = _Repo()
                self._skill_bank_repo = None

        agent_meta = SimpleNamespace(id="developer")

        with patch.object(
            context_messages, "_fetch_auto_load_skills", side_effect=_fake_fetch
        ):
            msg = await context_messages._build_auto_load_block(
                agent_meta=agent_meta,
                instance_id="inst-1",
                project_id="proj-1",
                manager=_Manager(),
                instance_repository=None,
            )

        body = getattr(msg, "content", "") or ""
        # ADDITIVE: the marker is present AND the skill body survives.
        assert STALE_SKILL_VERSION_MARKER in body
        assert LIVE_MARKER in body
        assert get_stale_version_served_total() == 1

    @pytest.mark.asyncio
    async def test_a_silent_guard_leaves_the_body_clean(self):
        from unittest.mock import patch

        injected = SimpleNamespace(
            id="injected-1",
            name="resource-threshold-response",
            content="---\nversion: 1.1.0\n---\n# Live\n" + LIVE_MARKER,
            is_active=True,
            status="active",
        )

        async def _fake_fetch(**kwargs):
            return ([injected], ["injected-1"])

        # Head is the injected row itself → silent.
        head_row = SimpleNamespace(
            id="injected-1",
            name="resource-threshold-response",
            content="---\nversion: 1.1.0\n---\n# Live\n",
            generation=0,
            created_at="2026-01-01T00:00:00+00:00",
        )

        class _Repo:
            def list_by_name_all_scopes(self, name):
                return [head_row]

        class _Manager:
            def __init__(self):
                self._skill_repo = _Repo()
                self._skill_bank_repo = None

        agent_meta = SimpleNamespace(id="developer")

        with patch.object(
            context_messages, "_fetch_auto_load_skills", side_effect=_fake_fetch
        ):
            msg = await context_messages._build_auto_load_block(
                agent_meta=agent_meta,
                instance_id="inst-1",
                project_id="proj-1",
                manager=_Manager(),
                instance_repository=None,
            )

        body = getattr(msg, "content", "") or ""
        assert STALE_SKILL_VERSION_MARKER not in body
        assert LIVE_MARKER in body
        assert get_stale_version_served_total() == 0

    @pytest.mark.asyncio
    async def test_a_manager_without_repos_renders_no_marker_and_does_not_crash(self):
        from unittest.mock import patch

        injected = SimpleNamespace(
            id="injected-1",
            name="resource-threshold-response",
            content="---\nversion: 1.1.0\n---\n# Live\n" + LIVE_MARKER,
            is_active=True,
            status="active",
        )

        async def _fake_fetch(**kwargs):
            return ([injected], ["injected-1"])

        agent_meta = SimpleNamespace(id="developer")

        with patch.object(
            context_messages, "_fetch_auto_load_skills", side_effect=_fake_fetch
        ):
            msg = await context_messages._build_auto_load_block(
                agent_meta=agent_meta,
                instance_id="inst-1",
                project_id="proj-1",
                manager=SimpleNamespace(),
                instance_repository=None,
            )

        body = getattr(msg, "content", "") or ""
        assert STALE_SKILL_VERSION_MARKER not in body
        assert LIVE_MARKER in body

    @pytest.mark.asyncio
    async def test_a_guard_failure_does_not_block_message_assembly(self):
        from unittest.mock import patch

        injected = SimpleNamespace(
            id="injected-1",
            name="resource-threshold-response",
            content="---\nversion: 1.1.0\n---\n# Live\n" + LIVE_MARKER,
            is_active=True,
            status="active",
        )

        async def _fake_fetch(**kwargs):
            return ([injected], ["injected-1"])

        class _Repo:
            def list_by_name_all_scopes(self, name):
                raise RuntimeError("db boom")

        class _Manager:
            def __init__(self):
                self._skill_repo = _Repo()
                self._skill_bank_repo = None

        agent_meta = SimpleNamespace(id="developer")

        with patch.object(
            context_messages, "_fetch_auto_load_skills", side_effect=_fake_fetch
        ):
            msg = await context_messages._build_auto_load_block(
                agent_meta=agent_meta,
                instance_id="inst-1",
                project_id="proj-1",
                manager=_Manager(),
                instance_repository=None,
            )

        body = getattr(msg, "content", "") or ""
        # The body is still rendered even though the guard exploded.
        assert LIVE_MARKER in body
        assert msg is not None
