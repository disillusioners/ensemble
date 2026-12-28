"""F1's PRODUCTION RESIDUAL — the P5 open-A/B belt AT THE THREE CALL SITES.

WHAT THIS FILE PROVES
----------------------
F1 (the ONE shared head election) put the P5 open-A/B belt into ONE rule
set (:func:`daemon.services.skill_load_head_guard.is_shared_head_candidate`)
and wired the RESOLVER half to it.  But the belt needs BOTH repositories,
and in PRODUCTION none of the three serving call sites handed the A/B
repository over — so the resolver's half of the ONE rule set ran with the
belt SKIPPED while the guard's half ran with it ACTIVE.  The two halves
therefore DISAGREED in production (and agreed only in a test that passed
the repositories by hand).

This file closes that residual at the THREE production call sites:

* **P1** ``daemon/services/skill_clone_service.py`` — the clone-on-miss
  explicit path;
* **P2** ``daemon/services/skill_injection_service.py`` — the servable
  sibling of the explicit-load path;
* **P6** ``daemon/services/context_messages.py`` — the auto-load RENDER
  boundary.

THE ACCEPTANCE (a) IS PRODUCTION-SHAPED
---------------------------------------
The elected head is read off the resolution the CALL SITE actually
produced — a spy on the module-level ``resolve_for_serving`` the call site
calls — and it is compared with the head the GUARD half elects for the
SAME family.  A hand-rolled call with the repositories passed by hand
would prove nothing about production: that is the very gap this file
closes.

THE ACCEPTANCE (b) — THE BELT IS SKIPPED, NEVER FABRICATED
-----------------------------------------------------------
With the A/B repository ABSENT the belt cannot shadow anything: the
resolver still elects a head and nothing raises.  The elected head is then
the open-A/B group's own ACTIVE row (NOT the belt-fallback row), which is
exactly what "the belt was skipped" looks like — a fabricated repository
would have produced the belt-fallback row.

THE ACCEPTANCE (c) — THE CONSTRUCTOR STAYS BACKWARD-COMPATIBLE
----------------------------------------------------------------
``SkillCloneService`` constructed WITHOUT ``ab_test_repo`` behaves
exactly as today (the belt is skipped): the parameter is keyword-only and
defaults to ``None``, so every existing construction site and every test
double keeps working unchanged.

MUTATION-PROOF
--------------
Removing the threading at ANY ONE call site turns the (a) legs RED: the
resolver then elects the open-A/B group's own row while the guard elects
the belt-fallback row — the two ids DIVERGE.  The tree is restored
byte-identically (sha256) and re-verified green.

TEST HYGIENE
------------
No store contact, no manager/app construction, no daemon boot, no network,
no live-shaped (HOME-derived) path.  Every double is a local class.
"""

from __future__ import annotations

import inspect
import re
import unittest.mock
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from daemon.services import context_messages as context_messages_module
from daemon.services import skill_clone_service as clone_module
from daemon.services import skill_injection_service as injection_module
from daemon.services.skill_clone_service import SkillCloneService
from daemon.services.skill_injection_service import SkillInjectionService
from daemon.services.skill_load_head_guard import (
    LOAD_CLASS_DB_ROW,
    check_explicit_load_head,
)

REPO_ROOT = Path(__file__).resolve().parents[3]

#: A destructive-class name — the family the resolver may REFUSE, so the
#: belt really bites (a non-registry name is served unchanged).
NAME = "lane-disk-sweep"
PROJECT = "proj-belt-callsite-1"

#: The belt-fallback row — the ``generation=0`` clone.  Under an OPEN A/B
#: group BOTH group rows are shadowed, so BOTH halves fall back to it.
STALE_ID = "row-gen0-clone"
#: The cohort ARM (``ab_testing``) — never a head for the resolver half.
ARM_ID = "row-gen3-arm"
#: The second ACTIVE variant — what makes the group OPEN-SHADOWED.
VARIANT_ID = "row-gen2-variant"


# ================================================================
# THE DOUBLES
# ================================================================


def _row(
    row_id: str,
    *,
    generation: int,
    status: str = "active",
    group: str | None = None,
    content: str = "body",
) -> SimpleNamespace:
    """One duck-typed skill row (the resolver never needs the ORM)."""
    return SimpleNamespace(
        id=row_id,
        name=NAME,
        project_id=PROJECT,
        generation=generation,
        created_at=f"2026-12-{generation:02d}T00:00:00",
        content=content,
        is_active=True,
        status=status,
        ab_test_group=group,
    )


class _FamilySkillRepo:
    """The skill repository double — the family AND the A/B variants."""

    def __init__(self, rows: list[Any]) -> None:
        self._rows = list(rows)

    def list_by_name_all_scopes(self, name: str) -> list[Any]:
        return [r for r in self._rows if r.name == name]

    def list_by_name(self, project_id: Any, name: str) -> list[Any]:
        return [
            r
            for r in self._rows
            if r.name == name and r.project_id == project_id
        ]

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

    def get_ab_variants(self, group: str) -> list[Any]:
        return [r for r in self._rows if r.ab_test_group == group]


class _OpenAbRepo:
    """The A/B repository double — ONE OPEN test (``resolved_at`` unset)."""

    def __init__(self, test: Any = None) -> None:
        self._test = test or SimpleNamespace(id="ab-1", resolved_at=None)

    def get_by_group(self, group: str) -> Any:
        return self._test

    def increment_comparison(self, group: str) -> Any:
        return None


class _BankRepo:
    """The skill-bank double — no template (nothing to clone / refresh)."""

    def get_by_name_and_agent(self, name: str, agent_id: str) -> Any:
        return None

    def get_by_name_any_agent(self, name: str) -> Any:
        return None


def _family() -> dict[str, Any]:
    """THE SCENARIO — one name, one OPEN A/B group, three rows.

    ``stale``   gen 0  ``active``     no group    the stale
               ``generation=0`` clone — the belt-fallback head;
    ``arm``     gen 3  ``ab_testing`` grp-open   the cohort ARM;
    ``variant`` gen 2  ``active``     grp-open   the second ACTIVE
               variant — the row that makes the group OPEN-SHADOWED
               (>= 2 same-name active variants in one open group).

    WITH the belt both group rows are excluded from head candidacy, so
    BOTH halves elect the ``generation=0`` clone.  WITHOUT the belt the
    resolver elects ``variant`` (the resolver half also refuses an
    ``ab_testing`` arm) — a DIFFERENT row, which is the divergence this
    module closes.
    """
    stale = _row(
        STALE_ID,
        generation=0,
        content="# The stale generation-0 clone body\n",
    )
    arm = _row(
        ARM_ID,
        generation=3,
        status="ab_testing",
        group="grp-open",
        content="# The cohort arm body\n",
    )
    variant = _row(
        VARIANT_ID,
        generation=2,
        group="grp-open",
        content="# The active variant body\n",
    )
    rows = [stale, arm, variant]
    return {
        "stale": stale,
        "arm": arm,
        "variant": variant,
        "rows": rows,
        "skill_repo": _FamilySkillRepo(rows),
        "ab_repo": _OpenAbRepo(),
    }


# ================================================================
# THE GUARD HALF — the reference the resolver half must agree with
# ================================================================


async def _guard_head_id(family: dict[str, Any]) -> str:
    """The head the GUARD half elects for the family (the F1 reference)."""
    from daemon.services.skill_deactivation import is_open_ab_shadowed

    # Precondition — the belt really shadows BOTH group rows.  Without
    # this the acceptance would be vacuous.
    assert is_open_ab_shadowed(
        family["arm"], family["skill_repo"], family["ab_repo"]
    )[0] is True
    assert is_open_ab_shadowed(
        family["variant"], family["skill_repo"], family["ab_repo"]
    )[0] is True

    async def rows_provider(name: str, project_id: Any) -> list[Any]:
        return list(family["rows"])

    report = await check_explicit_load_head(
        served=family["arm"],
        skill_name=NAME,
        project_id=PROJECT,
        load_class=LOAD_CLASS_DB_ROW,
        rows_provider=rows_provider,
        skill_repo=family["skill_repo"],
        ab_test_repo=family["ab_repo"],
    )
    return str(report.head_skill_id or "")


class _ResolverSpy:
    """Records the resolution the CALL SITE actually produced.

    The spy WRAPS the module-level ``resolve_for_serving`` the call site
    calls — the call site's own invocation, with the repositories the
    call site chose to hand over.  That is what makes the acceptance
    production-shaped: a missing ``ab_test_repo`` at the call site shows
    up HERE, as a different elected head.
    """

    def __init__(self, module: Any) -> None:
        self._module = module
        self._real = module.resolve_for_serving
        self._patcher: Any = None
        self.resolutions: list[Any] = []

    def __enter__(self) -> "_ResolverSpy":
        def _wrapper(*args: Any, **kwargs: Any) -> Any:
            resolution = self._real(*args, **kwargs)
            self.resolutions.append(resolution)
            return resolution

        self._patcher = unittest.mock.patch.object(
            self._module, "resolve_for_serving", _wrapper
        )
        self._patcher.start()
        return self

    def __exit__(self, *exc: Any) -> bool:
        self._patcher.stop()
        return False

    @property
    def head_ids(self) -> list[str]:
        """The elected head id of every resolution the call site made."""
        return [
            str(getattr(resolution.head_row, "id", "") or "")
            for resolution in self.resolutions
        ]


# ================================================================
# (a) — THE BELT IS ACTIVE AT A PRODUCTION-SHAPED CALL SITE
# ================================================================


class TestTheBeltIsActiveAtTheCallSites:
    """ACCEPTANCE (a) — the resolver's belt is ACTIVE at all three
    production call sites, and the two halves elect the SAME row."""

    async def test_p1_the_clone_path_elects_the_same_head_as_the_guard(
        self,
    ) -> None:
        """P1 — ``clone_on_miss_sync`` elects the GUARD's head."""
        family = _family()
        service = SkillCloneService(
            family["skill_repo"],
            _BankRepo(),
            ab_test_repo=family["ab_repo"],
        )
        with _ResolverSpy(clone_module) as spy:
            delivered = service.clone_on_miss_sync(NAME, "maintenancer", PROJECT)

        guard_head = await _guard_head_id(family)
        assert guard_head == STALE_ID
        assert spy.resolutions, "the P1 call site never called the resolver"
        assert spy.head_ids == [STALE_ID] * len(spy.resolutions)
        # The DELIVERED body follows the elected head (the belt-fallback
        # clone), never the open group's own row.
        assert delivered is not None
        assert delivered.id == STALE_ID

    async def test_p2_the_injection_path_elects_the_same_head_as_the_guard(
        self,
    ) -> None:
        """P2 — ``_resolve_servable_sibling`` elects the GUARD's head."""
        family = _family()
        service = SkillInjectionService(
            search_service=object(),
            config=object(),
            ab_test_repo=family["ab_repo"],
            skill_repo=family["skill_repo"],
        )
        with _ResolverSpy(injection_module) as spy:
            delivered = await service._resolve_servable_sibling(NAME, PROJECT)

        guard_head = await _guard_head_id(family)
        assert guard_head == STALE_ID
        assert spy.resolutions, "the P2 call site never called the resolver"
        assert spy.head_ids == [STALE_ID] * len(spy.resolutions)
        assert delivered is not None
        assert delivered.id == STALE_ID

    async def test_p6_the_auto_load_boundary_elects_the_same_head_as_the_guard(
        self,
    ) -> None:
        """P6 — the auto-load RENDER boundary elects the GUARD's head."""
        family = _family()
        manager = SimpleNamespace(
            _skill_repo=family["skill_repo"],
            _skill_clone_service=SimpleNamespace(
                _skill_repo=family["skill_repo"],
                _ab_test_repo=family["ab_repo"],
            ),
            _skill_ab_test_repo=family["ab_repo"],
        )

        async def _fake_fetch(**kwargs: Any) -> Any:
            return (list(family["rows"]), [r.id for r in family["rows"]])

        with unittest.mock.patch.object(
            context_messages_module,
            "_fetch_auto_load_skills",
            side_effect=_fake_fetch,
        ):
            with _ResolverSpy(context_messages_module) as spy:
                await context_messages_module._build_auto_load_block(
                    agent_meta=SimpleNamespace(id="maintenancer"),
                    instance_id="inst-1",
                    project_id=PROJECT,
                    manager=manager,
                    instance_repository=None,
                )

        guard_head = await _guard_head_id(family)
        assert guard_head == STALE_ID
        assert spy.resolutions, "the P6 call site never called the resolver"
        assert set(spy.head_ids) == {STALE_ID}


# ================================================================
# (b) — THE BELT IS SKIPPED (NEVER FABRICATED) WHEN ABSENT
# ================================================================


class TestTheBeltIsSkippedWhenTheRepositoryIsAbsent:
    """ACCEPTANCE (b) — absent A/B repository ⇒ the belt is SKIPPED.

    The resolver still elects a head, nothing raises, and the elected
    head is the open group's own ACTIVE row — NOT the belt-fallback row.
    A fabricated repository would have produced the belt-fallback row, so
    this assertion is what proves the belt was skipped and not invented.
    """

    async def test_p1_without_the_ab_repo_the_belt_is_skipped(self) -> None:
        """P1 — a clone service with NO A/B repository skips the belt."""
        family = _family()
        service = SkillCloneService(family["skill_repo"], _BankRepo())
        with _ResolverSpy(clone_module) as spy:
            delivered = service.clone_on_miss_sync(NAME, "maintenancer", PROJECT)

        assert spy.resolutions, "the P1 call site never called the resolver"
        assert spy.head_ids == [VARIANT_ID]
        assert delivered is not None
        assert delivered.id == VARIANT_ID
        assert spy.resolutions[0].refusal is None

    async def test_p2_without_the_ab_repo_the_belt_is_skipped(self) -> None:
        """P2 — an injection service with NO A/B repository skips it."""
        family = _family()
        service = SkillInjectionService(
            search_service=object(),
            config=object(),
            ab_test_repo=None,
            skill_repo=family["skill_repo"],
        )
        with _ResolverSpy(injection_module) as spy:
            delivered = await service._resolve_servable_sibling(NAME, PROJECT)

        assert spy.resolutions, "the P2 call site never called the resolver"
        assert spy.head_ids == [VARIANT_ID]
        assert delivered is not None
        assert delivered.id == VARIANT_ID
        assert spy.resolutions[0].refusal is None

    async def test_p6_without_the_ab_repo_the_belt_is_skipped(self) -> None:
        """P6 — a manager that exposes NO A/B repository skips the belt."""
        family = _family()
        manager = SimpleNamespace(
            _skill_repo=family["skill_repo"],
            _skill_clone_service=SimpleNamespace(
                _skill_repo=family["skill_repo"],
            ),
        )

        async def _fake_fetch(**kwargs: Any) -> Any:
            return (list(family["rows"]), [r.id for r in family["rows"]])

        with unittest.mock.patch.object(
            context_messages_module,
            "_fetch_auto_load_skills",
            side_effect=_fake_fetch,
        ):
            with _ResolverSpy(context_messages_module) as spy:
                await context_messages_module._build_auto_load_block(
                    agent_meta=SimpleNamespace(id="maintenancer"),
                    instance_id="inst-1",
                    project_id=PROJECT,
                    manager=manager,
                    instance_repository=None,
                )

        assert spy.resolutions, "the P6 call site never called the resolver"
        assert set(spy.head_ids) == {VARIANT_ID}
        assert all(r.refusal is None for r in spy.resolutions)


# ================================================================
# (c) — THE CONSTRUCTOR IS BACKWARD-COMPATIBLE
# ================================================================


class TestTheCloneServiceConstructorStaysCompatible:
    """ACCEPTANCE (c) — ``SkillCloneService`` without ``ab_test_repo``
    behaves EXACTLY as today (the belt is skipped)."""

    def test_the_parameter_is_keyword_only_and_defaults_to_none(self) -> None:
        """The signature is backward-compatible: the existing positional
        construction sites (and every test double) keep working."""
        signature = inspect.signature(SkillCloneService.__init__)
        parameter = signature.parameters.get("ab_test_repo")
        assert parameter is not None, "ab_test_repo is not a parameter"
        assert parameter.kind is inspect.Parameter.KEYWORD_ONLY
        assert parameter.default is None

    def test_a_service_built_without_the_parameter_holds_none(self) -> None:
        """The default IS ``None`` — the belt is skipped, never guessed."""
        family = _family()
        service = SkillCloneService(family["skill_repo"], _BankRepo())
        assert service._ab_test_repo is None

    async def test_a_service_built_without_the_parameter_behaves_as_today(
        self,
    ) -> None:
        """Today's exact behaviour: the belt is skipped at the call site."""
        family = _family()
        service = SkillCloneService(family["skill_repo"], _BankRepo())
        with _ResolverSpy(clone_module) as spy:
            delivered = service.clone_on_miss_sync(NAME, "maintenancer", PROJECT)

        assert spy.resolutions, "the P1 call site never called the resolver"
        assert spy.head_ids == [VARIANT_ID]
        assert delivered is not None
        assert delivered.id == VARIANT_ID

    def test_the_three_positional_construction_sites_keep_working(self) -> None:
        """The existing construction shape (three positional args) is
        unchanged — the fourth argument is OPTIONAL and keyword-only."""
        family = _family()
        service = SkillCloneService(
            family["skill_repo"], _BankRepo(), None
        )
        assert service._skill_repo is family["skill_repo"]
        assert service._embedding_service is None
        assert service._ab_test_repo is None


# ================================================================
# THE PRODUCTION WIRING — the manager is the ONE construction site
# ================================================================


class TestTheManagerWiring:
    """The manager hands the A/B repository to the clone service.

    The manager is a CORE file: this pins the ONE construction call and
    the init ORDER it depends on (the A/B repository is created BEFORE
    the clone service is constructed).
    """

    @staticmethod
    def _manager_source() -> str:
        return (REPO_ROOT / "daemon/manager.py").read_text(encoding="utf-8")

    def test_the_manager_is_the_only_construction_site(self) -> None:
        source = self._manager_source()
        assert source.count("SkillCloneService(") == 1

    def test_the_construction_call_carries_the_ab_test_repo(self) -> None:
        source = self._manager_source()
        match = re.search(
            r"self\._skill_clone_service = SkillCloneService\((.*?)\n\s*\)",
            source,
            re.DOTALL,
        )
        assert match is not None, "the clone service construction moved"
        assert "ab_test_repo=self._skill_ab_test_repo" in match.group(1)

    def test_the_ab_test_repo_is_created_before_the_clone_service(self) -> None:
        """THE INIT-ORDER EVIDENCE: the attribute the construction call
        reads EXISTS by then."""
        source = self._manager_source()
        created_at = source.index(
            "self._skill_ab_test_repo = create_skill_ab_test_repository("
        )
        constructed_at = source.index(
            "self._skill_clone_service = SkillCloneService("
        )
        assert created_at < constructed_at

    def test_the_manager_does_not_reorder_the_init(self) -> None:
        """The change is ONE construction call — the surrounding init
        order is untouched (the injection service is still constructed
        BEFORE the clone service, which still depends on it)."""
        source = self._manager_source()
        injection_at = source.index(
            "self._skill_injection_service = SkillInjectionService("
        )
        constructed_at = source.index(
            "self._skill_clone_service = SkillCloneService("
        )
        assert injection_at < constructed_at


# ================================================================
# THE THREE CALL SITES THREAD THE REPOSITORY (source-level pin)
# ================================================================


class TestTheCallSitesThreadTheRepository:
    """Each call site hands the A/B repository to the ONE resolver."""

    @staticmethod
    def _call_source(relative: str, anchor: str) -> str:
        source = (REPO_ROOT / relative).read_text(encoding="utf-8")
        index = source.index(anchor)
        return source[index : index + 700]

    @staticmethod
    def _function_source(relative: str, anchor: str) -> str:
        """The block of ONE function — from its definition to the next
        top-level ``def``/``async def``."""
        source = (REPO_ROOT / relative).read_text(encoding="utf-8")
        index = source.index(anchor)
        rest = source[index + len(anchor) :]
        next_def = re.search(r"\n(?:async )?def \w", rest)
        return anchor + (rest[: next_def.start()] if next_def else rest)

    def test_p1_threads_the_clone_service_ab_test_repo(self) -> None:
        block = self._call_source(
            "daemon/services/skill_clone_service.py",
            "resolution = resolve_for_serving(",
        )
        assert "ab_test_repo=self._ab_test_repo" in block

    def test_p2_threads_the_injection_service_ab_test_repo(self) -> None:
        block = self._call_source(
            "daemon/services/skill_injection_service.py",
            "resolution = await asyncio.to_thread(",
        )
        assert 'ab_test_repo=getattr(self, "_ab_test_repo", None)' in block

    def test_p6_threads_the_managers_ab_test_repo(self) -> None:
        block = self._function_source(
            "daemon/services/context_messages.py",
            "async def _head_preferred_auto_load_row(",
        )
        assert 'getattr(manager, "_skill_ab_test_repo", None)' in block
        assert "ab_test_repo=ab_test_repo" in block


if __name__ == "__main__":  # pragma: no cover — the file is a pytest suite
    raise SystemExit("this file is a pytest suite")
