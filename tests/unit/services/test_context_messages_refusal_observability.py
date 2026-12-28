"""F4 (P6 half) — the AUTO-LOAD drop is OBSERVABLE, not silent.

WHAT THIS FILE PROVES
----------------------
The P6 auto-load render boundary
(:func:`daemon.services.context_messages._build_auto_load_block`) DROPS
rows: a typed refusal from the S1 resolver
(:func:`daemon.services.skill_head_selection.resolve_for_serving`), and a
row that carries no renderable body.  Fail-closed stays fail-closed — the
agent does NOT get that skill — but the drop is now VISIBLE:

* ONE operator-visible log line AT THE DROP SITE, naming the SKILL, the
  SCOPE and the ACTUAL reason (the refusal's own token — never a "not
  found" mis-message);
* a P6 drop counter with a per-reason breakdown
  (``skill_autoload_dropped_total``).

The agent-visible CONTENT of the block is unchanged: the refusal envelope
is operator-side evidence and never reaches the agent.

The repository-unresolved degradation is named too: when the skill
repository cannot be obtained the guard CANNOT evaluate the family, and a
refusal that follows describes a missing HEAD — not the missing
repository.  The drop reason says which of the two actually happened.

SCOPE OF THIS FILE
------------------
A NEW file created by the ``sghr-r3-autoload`` module.  No existing test
file was edited (the sibling modules own those).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Optional
from unittest.mock import patch

import pytest

from daemon.services import context_messages
from daemon.services import skill_injection_metrics
from daemon.services.skill_head_selection import (
    REASON_HEAD_UNAVAILABLE,
    REASON_ISOLATION_BREAK,
)

SYS = "71931ae0-0f25-5fbf-853b-2a78cc978d7e"
PROJ = "83da04de-a410-4fb5-9e92-251a99d28a52"
OTHER = "54debc61-f61c-4a59-bc02-2310e560a3a9"

#: A destructive-class skill (the S1 registry owns this list).
DESTRUCTIVE = "lane-disk-sweep"

#: A skill that is NOT in the destructive-class registry.
PLAIN = "code-refactor"


@dataclass
class Row:
    """A duck-typed skill row (the seam never needs the ORM)."""

    id: str
    name: str
    project_id: Optional[str]
    generation: int
    status: str
    is_active: bool = True
    content: str = ""
    ab_test_group: str = ""
    created_at: str = "2026-01-01T00:00:00+00:00"


class _Repo:
    """The cross-scope lister the S1 resolver asks for."""

    def __init__(self, rows: list[Row]) -> None:
        self._rows = rows

    def list_by_name_all_scopes(self, name: str) -> list[Row]:
        return [r for r in self._rows if r.name == name]


class _Manager:
    """A manager double exposing the repository directly."""

    def __init__(self, repo: Any = None) -> None:
        self._skill_repo = repo
        self._skill_clone_service = None


class _NoRepoManager:
    """A manager double with NO reachable skill repository."""

    def __init__(self) -> None:
        self._skill_clone_service = None


@pytest.fixture(autouse=True)
def _reset_drop_counters():
    skill_injection_metrics.reset_auto_load_dropped_total()
    yield
    skill_injection_metrics.reset_auto_load_dropped_total()


async def _build(rows: list[Row], manager: Any, project_id: str = PROJ):
    """Build the auto-load block over ``rows`` (the fetch is stubbed)."""

    async def _fake_fetch(**kwargs):
        return (rows, [r.id for r in rows])

    with patch.object(
        context_messages, "_fetch_auto_load_skills", side_effect=_fake_fetch
    ):
        return await context_messages._build_auto_load_block(
            agent_meta=type("A", (), {"id": "maintenancer"})(),
            instance_id="inst-1",
            project_id=project_id,
            manager=manager,
            instance_repository=None,
        )


def _drop_lines(caplog) -> list[str]:
    return [
        rec.getMessage()
        for rec in caplog.records
        if "AUTO-LOAD ROW DROPPED" in rec.getMessage()
    ]


# ================================================================
# THE TYPED REFUSAL — dropped, and OBSERVABLE
# ================================================================


class TestTypedRefusalIsObservable:
    @pytest.mark.asyncio
    async def test_the_refused_row_is_dropped_and_counted(self, caplog):
        """A cross-scope isolation break drops the row — and counts it."""
        served = Row(
            "ccc2e378", DESTRUCTIVE, PROJ, 0, "ab_testing",
            content="THE-SERVED-BODY",
        )
        other_head = Row(
            "2f735f66", DESTRUCTIVE, OTHER, 10, "active",
            content="ANOTHER-PROJECT-BODY",
        )
        repo = _Repo([other_head])

        with caplog.at_level(logging.WARNING):
            msg = await _build([served], _Manager(repo))

        # The row is DROPPED: the agent does not get it.
        assert msg is None
        assert skill_injection_metrics.get_auto_load_dropped_total() == 1
        assert skill_injection_metrics.get_auto_load_dropped_by_reason() == {
            REASON_ISOLATION_BREAK: 1
        }

    @pytest.mark.asyncio
    async def test_the_drop_line_names_the_skill_the_scope_and_the_reason(
        self, caplog
    ):
        """The operator line carries the skill, the scope and the reason."""
        served = Row(
            "ccc2e378", DESTRUCTIVE, PROJ, 0, "ab_testing",
            content="THE-SERVED-BODY",
        )
        other_head = Row(
            "2f735f66", DESTRUCTIVE, OTHER, 10, "active",
            content="ANOTHER-PROJECT-BODY",
        )
        repo = _Repo([other_head])

        with caplog.at_level(logging.WARNING):
            await _build([served], _Manager(repo))

        lines = _drop_lines(caplog)
        assert len(lines) == 1, lines
        line = lines[0]
        # The metric name rides along, so the line can be correlated
        # with any metric sink that carries the counter.
        assert skill_injection_metrics.AUTO_LOAD_DROPPED_TOTAL in line
        assert DESTRUCTIVE in line
        assert PROJ in line
        # The ACTUAL reason — the refusal's own stable token.
        assert REASON_ISOLATION_BREAK in line
        # NEVER a "not found" mis-message.
        assert "not found" not in line.lower()
        # The envelope (the human evidence) rides along.
        assert OTHER in line

    @pytest.mark.asyncio
    async def test_the_agent_never_sees_the_envelope(self, caplog):
        """The observability is operator-side: the block is unchanged."""
        served = Row(
            "ccc2e378", DESTRUCTIVE, PROJ, 0, "ab_testing",
            content="THE-SERVED-BODY",
        )
        other_head = Row(
            "2f735f66", DESTRUCTIVE, OTHER, 10, "active",
            content="ANOTHER-PROJECT-BODY",
        )
        plain = Row("bead0001", PLAIN, PROJ, 1, "active", content="PLAIN-BODY")
        repo = _Repo([other_head])

        with caplog.at_level(logging.WARNING):
            msg = await _build([served, plain], _Manager(repo))

        body = getattr(msg, "content", "") or ""
        # The refused skill is absent; the served one is present.
        assert "THE-SERVED-BODY" not in body
        assert "ANOTHER-PROJECT-BODY" not in body
        assert "PLAIN-BODY" in body
        # The refusal envelope never reaches the agent.
        assert "ERROR: skill load failed" not in body
        assert DESTRUCTIVE not in body
        # ... but the operator line still names it.
        assert _drop_lines(caplog)


# ================================================================
# THE UNSERVABLE ROW — dropped, and OBSERVABLE
# ================================================================


class TestUnservableRowIsObservable:
    @pytest.mark.asyncio
    async def test_a_row_without_a_body_is_dropped_and_counted(self, caplog):
        """A row with no renderable body is dropped — and says so."""
        empty = Row("bead0002", PLAIN, PROJ, 1, "active", content="   ")

        with caplog.at_level(logging.WARNING):
            msg = await _build([empty], _Manager(_Repo([])))

        assert msg is None
        assert skill_injection_metrics.get_auto_load_dropped_total() == 1
        assert skill_injection_metrics.get_auto_load_dropped_by_reason() == {
            context_messages.AUTO_LOAD_DROP_REASON_NO_BODY: 1
        }
        lines = _drop_lines(caplog)
        assert len(lines) == 1, lines
        assert PLAIN in lines[0]
        assert PROJ in lines[0]


# ================================================================
# THE UNRESOLVED REPOSITORY — degraded, and NAMED
# ================================================================


class TestUnresolvedRepositoryIsNamed:
    @pytest.mark.asyncio
    async def test_the_degradation_names_what_could_not_be_resolved(self, caplog):
        """No reachable repository ⇒ the guard cannot evaluate the family."""
        served = Row(
            "ccc2e378", DESTRUCTIVE, PROJ, 0, "active",
            content="A-BODY-WITHOUT-THE-MARKERS",
        )

        with caplog.at_level(logging.WARNING):
            await _build([served], _NoRepoManager())

        degraded = [
            rec.getMessage()
            for rec in caplog.records
            if "AUTO-LOAD GUARD DEGRADED" in rec.getMessage()
        ]
        assert len(degraded) == 1, degraded
        assert DESTRUCTIVE in degraded[0]
        assert PROJ in degraded[0]
        assert "_skill_repo" in degraded[0]

    @pytest.mark.asyncio
    async def test_the_drop_reason_is_the_repository_not_a_missing_head(
        self, caplog
    ):
        """The refusal says "no head"; the drop says WHY.

        The repository was never resolved, so the family was never
        evaluated — the drop reason must not claim that a head was
        looked for and not found.
        """
        served = Row(
            "ccc2e378", DESTRUCTIVE, PROJ, 0, "active",
            content="A-BODY-WITHOUT-THE-MARKERS",
        )

        with caplog.at_level(logging.WARNING):
            await _build([served], _NoRepoManager())

        by_reason = skill_injection_metrics.get_auto_load_dropped_by_reason()
        assert by_reason == {
            context_messages.AUTO_LOAD_DROP_REASON_NO_REPO: 1
        }
        lines = _drop_lines(caplog)
        assert len(lines) == 1, lines
        assert context_messages.AUTO_LOAD_DROP_REASON_NO_REPO in lines[0]
        # The downstream token is still visible, so the two facts can
        # be correlated with the S1 counters.
        assert f"s1_reason={REASON_HEAD_UNAVAILABLE}" in lines[0]


# ================================================================
# THE NEGATIVE CONTROL — a served row is NOT a drop
# ================================================================


class TestServedRowIsNotADrop:
    @pytest.mark.asyncio
    async def test_a_served_head_is_not_counted_and_not_logged(self, caplog):
        """The guard SERVEing the head is not a drop — no false count."""
        served = Row("ccc2e378", DESTRUCTIVE, PROJ, 0, "active",
                     content="THE-SERVED-BODY")
        head = Row("2f735f66", DESTRUCTIVE, SYS, 10, "active",
                   content="THE-HEAD-BODY")
        repo = _Repo([head])

        with caplog.at_level(logging.WARNING):
            msg = await _build([served], _Manager(repo))

        body = getattr(msg, "content", "") or ""
        assert "THE-HEAD-BODY" in body
        assert skill_injection_metrics.get_auto_load_dropped_total() == 0
        assert _drop_lines(caplog) == []
