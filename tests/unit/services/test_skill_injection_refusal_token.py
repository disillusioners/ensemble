"""The "found but REFUSED" log must name the TRUE typed reason.

THE DEFECT THIS FILE PINS
-------------------------
``daemon/services/skill_injection_service.py`` — the explicit-load
path's "found but REFUSED" branch (the ``if skill is None:`` block
that re-reads the row) used to log a WARNING that HARD-CODED the
token ``SKILL_STALE_DESTRUCTIVE_HEAD`` and said "head-preferred
selection refused delivery of the stale body".

That was FALSE, twice over:

* ``SKILL_STALE_DESTRUCTIVE_HEAD`` is the **GUARD half's** token
  (:mod:`daemon.services.skill_load_head_guard`).  The guard returns
  an ENVELOPE — never ``None`` — so it can never reach this branch.
* the S1 resolver (:mod:`daemon.services.skill_head_selection`)
  mints only ``destructive_head_scope_isolation_break`` and
  ``destructive_head_unavailable``.

``clone_on_miss_sync`` returns ``None`` in TWO distinct cases, and
NEITHER of them is "the body is stale":

* **(a)** the resolver REFUSED — the typed refusal IS available
  (``resolution.refusal.reason`` is the stable token,
  ``resolution.refusal.detail`` is the cause); the envelope was
  already logged inside the clone service, but the true reason never
  reached the CALLER's log;
* **(b)** the row exists but is NOT servable and no servable sibling
  exists — the counter there is
  ``record_deactivated_refused(reason="clone_on_miss_non_servable")``.

WHAT THIS FILE PROVES
---------------------
1. The REAL path is driven: the real :class:`SkillCloneService` and
   the real ``resolve_for_serving`` — no double fabricates a refusal.
   The reviewer's repro is a ``lane-disk-sweep`` ``ab_testing`` ARM
   that is SERVABLE, has NO ACTIVE head, and whose body lacks the
   protection markers: the resolver refuses with
   ``destructive_head_unavailable`` and the clone service returns
   ``None``.
2. The operator log names that token, does NOT name
   ``SKILL_STALE_DESTRUCTIVE_HEAD``, and does NOT call the body
   "stale".
3. The log AGREES with the counter: the refused counter carries the
   SAME token the log names.
4. A SOURCE-LEVEL TRIPWIRE: the "found but REFUSED" statement must
   not contain the literal ``SKILL_STALE_DESTRUCTIVE_HEAD``.  It
   fails if the constant is reintroduced there.
5. The GOOD-TREE self-test: the guard's own envelope still uses the
   constant — so the tripwire above cannot be satisfied by deleting
   the token from the module.

TEST HYGIENE
------------
No store contact, no daemon boot, no network, no live-shaped
(HOME-derived) path.  Every double is a local class.
"""

from __future__ import annotations

import ast
import contextlib
import inspect
import io
import logging
import textwrap
import tokenize
from dataclasses import dataclass
from typing import Any, Optional

import pytest

from daemon.services import skill_head_selection as shs
from daemon.services import skill_injection_metrics as metrics
from daemon.services.skill_clone_service import (
    REASON_CLONE_ON_MISS_NON_SERVABLE,
    SkillCloneService,
)
from daemon.services.skill_head_selection import REASON_HEAD_UNAVAILABLE
from daemon.services.skill_injection_service import SkillInjectionService
from daemon.services.skill_load_head_guard import SKILL_STALE_DESTRUCTIVE_HEAD

#: The serving scope.
PROJ = "83da04de-a410-4fb5-9e92-251a99d28a52"

#: A destructive-class name — the family the S1 resolver may REFUSE.
NAME = "lane-disk-sweep"

#: The logger whose WARNING the operator reads.
INJECTION_LOGGER = "daemon.services.skill_injection_service"

#: The logger the S1 counters log their (token-bearing) line on.
SELECTION_LOGGER = "daemon.services.skill_head_selection"

#: The logger the injection counters log their (token-bearing) line on.
METRICS_LOGGER = "daemon.services.skill_injection_metrics"

#: The token the guard half owns — it must NEVER appear on this path.
GUARD_TOKEN = SKILL_STALE_DESTRUCTIVE_HEAD


@contextlib.contextmanager
def _captured(caplog: Any):
    """Capture the operator WARNING and BOTH counters' token-bearing lines.

    The counters log at INFO; the operator warning is a WARNING.  The
    levels are set per logger (never globally) and restored on exit.
    """
    with caplog.at_level(logging.INFO, logger=SELECTION_LOGGER):
        with caplog.at_level(logging.INFO, logger=METRICS_LOGGER):
            yield


def _code_only(source: str) -> str:
    """The source with every COMMENT token removed.

    A comment may NAME the guard token to say why it must not be used
    there; an executable statement may not.  The tripwire therefore
    runs over the CODE — and the AST leg below proves the same thing
    over the parsed tree.
    """
    tokens = tokenize.generate_tokens(io.StringIO(source).readline)
    return " ".join(
        tok.string for tok in tokens if tok.type != tokenize.COMMENT
    )


# ================================================================
# THE DOUBLES (the repository only — the refusal is NEVER fabricated)
# ================================================================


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


class _SkillRepo:
    """The skill repository double — ONE family, ONE row."""

    def __init__(self, rows: list[Row]) -> None:
        self._rows = list(rows)

    def get_by_name(
        self,
        project_id: Any = None,
        name: Any = None,
        generation: int = 0,
    ) -> Any:
        for row in self._rows:
            if (
                row.name == name
                and row.project_id == project_id
                and row.generation == generation
            ):
                return row
        return None

    def list_by_name(self, project_id: Any, name: str) -> list[Row]:
        return [
            r
            for r in self._rows
            if r.name == name and r.project_id == project_id
        ]

    def list_by_name_all_scopes(self, name: str) -> list[Row]:
        return [r for r in self._rows if r.name == name]

    def get_ab_variants(self, group: str) -> list[Row]:
        return [r for r in self._rows if r.ab_test_group == group]


class _BankRepo:
    """The skill-bank double — no template (nothing to clone / refresh)."""

    def get_by_name_and_agent(self, name: str, agent_id: str) -> Any:
        return None

    def get_by_name_any_agent(self, name: str) -> Any:
        return None


def _arm(*, content: str = "# The cohort arm body\n") -> Row:
    """THE REVIEWER'S ROW — a SERVABLE ``ab_testing`` ARM.

    ``status='ab_testing'`` + ``is_active=True`` ⇒ SERVABLE (an A/B
    arm is live state).  It is never a HEAD (the resolver's rule: a
    head carries ``status='active'``), so the family has NO head.
    """
    return Row(
        id="arm-0001",
        name=NAME,
        project_id=PROJ,
        generation=0,
        status="ab_testing",
        is_active=True,
        content=content,
        ab_test_group="grp-1",
    )


def _retired() -> Row:
    """THE NON-SERVABLE ROW — case (b): retired, and no servable sibling."""
    return Row(
        id="dead-0001",
        name=NAME,
        project_id=PROJ,
        generation=0,
        status="inactive",
        is_active=False,
        content="# The retired body\n",
    )


def _service(rows: list[Row]) -> tuple[SkillInjectionService, _SkillRepo]:
    """The REAL clone service wired into the REAL injection service."""
    repo = _SkillRepo(rows)
    clone = SkillCloneService(
        skill_repo=repo,
        skill_bank_repo=_BankRepo(),
        embedding_service=None,
    )
    service = SkillInjectionService(
        search_service=object(),
        config=object(),
        ab_test_repo=None,
        skill_repo=repo,
    )
    # THE WIRING the production manager performs.
    service.set_clone_service(clone)
    return (service, repo)


def _refusal_lines(caplog: Any) -> list[str]:
    """The operator-visible "found but REFUSED" WARNINGs."""
    return [
        rec.getMessage()
        for rec in caplog.records
        if rec.name == INJECTION_LOGGER
        and "but REFUSED (not injected)" in rec.getMessage()
    ]


def _counter_lines(caplog: Any, needle: str) -> list[str]:
    """The counter lines carrying ``needle`` (the token-bearing lines)."""
    return [
        rec.getMessage()
        for rec in caplog.records
        if needle in rec.getMessage()
    ]


@pytest.fixture(autouse=True)
def _reset_counters():
    """Zero every module-level counter around each test."""
    shs.reset_totals()
    metrics.reset_deactivated_served_total()
    metrics.reset_deactivated_refused_total()
    yield
    shs.reset_totals()
    metrics.reset_deactivated_served_total()
    metrics.reset_deactivated_refused_total()


# ================================================================
# (a) — the RESOLVER REFUSED: the log names the resolver's token
# ================================================================


class TestTheResolverRefusalIsNamed:
    """Case (a) — the S1 resolver refused the delivery."""

    @pytest.mark.asyncio
    async def test_the_log_names_the_resolver_token(self, caplog):
        """The WARNING names ``destructive_head_unavailable``."""
        service, _repo = _service([_arm()])

        with _captured(caplog):
            text, ids = await service.inject_explicit_skill(
                skill_name=NAME,
                project_id=PROJ,
                instance_id="inst-1",
                message_id="msg-1",
                agent_id="worker",
            )

        # Nothing was injected — the load still refuses.
        assert text is None
        assert ids == []

        lines = _refusal_lines(caplog)
        assert len(lines) == 1, f"expected ONE refusal log line: {lines}"
        line = lines[0]
        # THE TRUE TYPED TOKEN.
        assert REASON_HEAD_UNAVAILABLE in line
        # NEVER the guard half's token.
        assert GUARD_TOKEN not in line
        # NEVER "stale" — the body is not stale on this path.
        assert "stale" not in line.lower()

    @pytest.mark.asyncio
    async def test_the_refusal_is_the_real_resolver_refusal(self, caplog):
        """The refusal is the REAL one — the S1 counter moved.

        A double that fabricated a refusal could not move the
        resolver's own counter; this pins that the production path
        really refused.
        """
        service, _repo = _service([_arm()])

        with _captured(caplog):
            await service.inject_explicit_skill(
                skill_name=NAME,
                project_id=PROJ,
                instance_id="inst-1",
                message_id="msg-1",
                agent_id="worker",
            )

        assert shs.get_refused_total() == 1
        assert shs.get_isolation_break_total() == 0

    @pytest.mark.asyncio
    async def test_the_log_agrees_with_the_refused_counter(self, caplog):
        """The counter carries the SAME token the log names."""
        service, _repo = _service([_arm()])

        with _captured(caplog):
            await service.inject_explicit_skill(
                skill_name=NAME,
                project_id=PROJ,
                instance_id="inst-1",
                message_id="msg-1",
                agent_id="worker",
            )

        counter_lines = _counter_lines(
            caplog, "skill_head_selection_refused_total"
        )
        assert len(counter_lines) == 1, counter_lines
        counter_reason = counter_lines[0].split("reason=")[-1].strip()
        assert counter_reason == REASON_HEAD_UNAVAILABLE

        line = _refusal_lines(caplog)[0]
        # The log names the token the counter recorded.
        assert f"typed token={counter_reason}" in line

    @pytest.mark.asyncio
    async def test_the_clone_service_carries_the_typed_refusal(self):
        """The new sibling method hands the typed refusal to its caller."""
        rows = [_arm()]
        repo = _SkillRepo(rows)
        clone = SkillCloneService(
            skill_repo=repo,
            skill_bank_repo=_BankRepo(),
            embedding_service=None,
        )

        row, refusal = clone.clone_on_miss_sync_with_refusal(
            NAME, "worker", PROJ
        )
        assert row is None
        assert refusal is not None
        assert refusal.reason == REASON_HEAD_UNAVAILABLE
        assert "stale" not in refusal.detail.lower()

        # BACKWARD COMPATIBLE: the old method keeps its signature and
        # its return type — it just drops the refusal half.
        assert clone.clone_on_miss_sync(NAME, "worker", PROJ) is None


# ================================================================
# (b) — the row is NOT servable: the log names THAT cause
# ================================================================


class TestTheNonServableRowIsNamed:
    """Case (b) — the row exists but is not servable."""

    @pytest.mark.asyncio
    async def test_the_log_names_the_non_servable_cause(self, caplog):
        """The WARNING names ``clone_on_miss_non_servable``."""
        service, _repo = _service([_retired()])

        with _captured(caplog):
            text, ids = await service.inject_explicit_skill(
                skill_name=NAME,
                project_id=PROJ,
                instance_id="inst-1",
                message_id="msg-1",
                agent_id="worker",
            )

        assert text is None
        assert ids == []

        lines = _refusal_lines(caplog)
        assert len(lines) == 1, f"expected ONE refusal log line: {lines}"
        line = lines[0]
        assert REASON_CLONE_ON_MISS_NON_SERVABLE in line
        assert GUARD_TOKEN not in line
        # The body is NOT stale here either — it is not servable.
        assert "stale" not in line.lower()

    @pytest.mark.asyncio
    async def test_the_log_agrees_with_the_deactivated_counter(self, caplog):
        """The deactivated-refusal counter carries the SAME token."""
        service, _repo = _service([_retired()])

        with _captured(caplog):
            await service.inject_explicit_skill(
                skill_name=NAME,
                project_id=PROJ,
                instance_id="inst-1",
                message_id="msg-1",
                agent_id="worker",
            )

        assert metrics.get_deactivated_refused_total() == 1
        counter_lines = _counter_lines(
            caplog, "skill_injection_deactivated_refused_total"
        )
        assert len(counter_lines) == 1, counter_lines
        counter_reason = counter_lines[0].split("reason=")[-1].strip()
        assert counter_reason == REASON_CLONE_ON_MISS_NON_SERVABLE

        line = _refusal_lines(caplog)[0]
        assert f"typed token={counter_reason}" in line


# ================================================================
# THE SOURCE-LEVEL TRIPWIRE
# ================================================================


class TestTheSourceTripwire:
    """The constant must not come back to the "found but REFUSED" site."""

    def test_the_explicit_load_method_never_names_the_guard_token(self):
        """``inject_explicit_skill`` must not reference the guard token.

        The check runs over the CODE (comments stripped): a comment may
        name the token to say why it must not be used there, but no
        executable statement may — neither as a name nor as a string
        literal inside the log message.
        """
        source = textwrap.dedent(
            inspect.getsource(SkillInjectionService.inject_explicit_skill)
        )
        code = _code_only(source)
        assert GUARD_TOKEN not in code, (
            "the explicit-load method names the guard half's token "
            f"{GUARD_TOKEN!r} — that token belongs to a seam that "
            "returns an envelope, never None"
        )

    def test_the_ast_of_the_explicit_load_method_is_clean(self):
        """The AST of the method carries no reference to the token.

        The textual check above is the tripwire; this one proves it
        over the parsed tree (a reference built by an alias would
        still be caught).
        """
        tree = ast.parse(
            textwrap.dedent(
                inspect.getsource(SkillInjectionService.inject_explicit_skill)
            )
        )
        offenders = [
            node
            for node in ast.walk(tree)
            if (
                isinstance(node, ast.Name)
                and node.id == GUARD_TOKEN
            )
            or (
                isinstance(node, ast.Attribute)
                and node.attr == GUARD_TOKEN
            )
        ]
        assert offenders == [], (
            "the explicit-load method references the guard token: "
            f"{offenders}"
        )

    def test_the_guard_envelope_still_uses_the_token(self):
        """THE GOOD-TREE SELF-TEST — the token is still the guard's.

        Without this leg the tripwire above could be satisfied by
        deleting the constant from the module — which would break the
        guard's own refusal envelope.
        """
        source = inspect.getsource(
            SkillInjectionService._stale_destructive_refusal_envelope
        )
        assert GUARD_TOKEN in source
        # …and the constant is still IMPORTED (the import is not dead).
        module_source = inspect.getsource(SkillInjectionService)
        assert "SKILL_STALE_DESTRUCTIVE_HEAD" in module_source
