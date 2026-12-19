"""POK family admission cap as a managed setting (commission
pok-store-tooling, FIX 1).

The family bound is no longer a bare module constant read at admission:
it is the boot-applied managed setting ``limits.pok_family_max``
(registry spec + ``LimitsConfig`` field + ``pok_service.POK_FAMILY_MAX``
fallback), carried PER SERVICE at construction via
``POKService(family_max=...)``.

Legs:

* the DEFAULT bound (6) ADMITS the 5th and the 6th member of one family
  and refuses the 7th, naming the family, its TRUE active members and
  the ENFORCED value;
* an EXPLICIT ``family_max=2`` refuses the 3rd member, naming 2 (the
  constructor-carried value, never the module constant);
* constructor validation mirrors the active-cap guard: bool / non-int /
  ``< 1`` refuse with ``ValueError`` naming ``limits.pok_family_max``;
  ``None`` falls back to the module constant read at CONSTRUCTION time;
* FACTORY THREADING: a manager config with
  ``limits.pok_family_max = 2`` makes the built tools refuse the 3rd
  member naming 2; a manager with NO config falls back to the module
  constant (and follows a monkeypatched module global).

In-memory SQLite engine only (no InstanceManager, no live store, no
network/DB). asyncio_mode=auto (pyproject).
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from sqlalchemy.engine import create_engine
from sqlalchemy.pool import StaticPool
from sqlmodel import SQLModel

import daemon.constants as constants
import daemon.repositories.pok.models  # noqa: F401 — register the tables
from daemon.repositories.pok.models import (
    POKWriteGateLedger,
    ProjectOperatingKnowledge,
    ProjectOperatingKnowledgeEmbedding,
)
from daemon.services.pok_service import (
    POKError,
    POK_FAMILY_MAX,
    POKService,
)


def _engine():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SQLModel.metadata.create_all(
        engine,
        tables=[
            ProjectOperatingKnowledge.__table__,
            ProjectOperatingKnowledgeEmbedding.__table__,
            POKWriteGateLedger.__table__,
        ],
    )
    return engine


@pytest.fixture()
def svc() -> POKService:
    return POKService(_engine())


def _seed(svc: POKService, family: str, n: int, project_id: str = "p1") -> list[str]:
    slugs = [f"{family}-{i + 1:02d}-m" for i in range(n)]
    for i, slug in enumerate(slugs):
        out = svc.upsert(
            project_id=project_id, slug=slug, body=f"member {i}", agent_id="d"
        )
        assert out.action == "created"
    return slugs


# ── the default bound ────────────────────────────────────────────────────


class TestDefaultFamilyBound:
    def test_the_module_default_is_six(self) -> None:
        """The default tier is 6 (raised 4 → 6 by the 2026-12-19
        front-door ruling, ADJ 1)."""
        assert POK_FAMILY_MAX == 6

    def test_the_fifth_and_sixth_members_are_allowed(
        self, svc: POKService
    ) -> None:
        """6 IS the bound now — the 5th and the 6th member are ordinary
        writes, admitted with no refusal at all."""
        assert POK_FAMILY_MAX >= 6
        members = _seed(svc, "famcap", POK_FAMILY_MAX)
        assert svc._repo.count_active_in_family("p1", "famcap") == POK_FAMILY_MAX
        for slug in members[4:6]:
            assert slug  # the 5th and 6th members exist as ACTIVE rows
        assert len(members) == POK_FAMILY_MAX

    def test_default_refuses_the_seventh_member_naming_family_members_and_bound(
        self, svc: POKService
    ) -> None:
        members = _seed(svc, "famcap", POK_FAMILY_MAX)
        with pytest.raises(POKError) as ei:
            svc.upsert(
                project_id="p1",
                slug=f"famcap-{POK_FAMILY_MAX + 1:02d}-z",
                body="one too many",
                agent_id="d",
            )
        err = ei.value
        assert err.code == "pok_family_full"
        # the family, its TRUE active members, and the ENFORCED value
        assert err.details["family"] == "famcap"
        assert err.details["active_count"] == POK_FAMILY_MAX
        assert err.details["members"] == members
        msg = err.message
        assert "'famcap'" in msg
        assert f"holds {POK_FAMILY_MAX} active entries" in msg
        assert f"the bound is {POK_FAMILY_MAX}" in msg
        # the ENFORCED value is the new default — never the retired 4
        assert f"the bound is 6" in msg
        for slug in members:
            assert slug in msg

    def test_exactly_the_bound_is_admitted(self, svc: POKService) -> None:
        _seed(svc, "famexact", POK_FAMILY_MAX)
        assert svc._repo.count_active_in_family("p1", "famexact") == POK_FAMILY_MAX


# ── an explicit bound ───────────────────────────────────────────────────


class TestExplicitFamilyBound:
    def test_explicit_two_refuses_the_third_naming_two(self) -> None:
        svc = POKService(_engine(), family_max=2)
        assert svc._family_max == 2
        _seed(svc, "tight", 2)
        with pytest.raises(POKError) as ei:
            svc.upsert(project_id="p1", slug="tight-03-z", body="third", agent_id="d")
        err = ei.value
        assert err.code == "pok_family_full"
        assert err.details["active_count"] == 2
        assert f"the bound is 2" in err.message
        assert f"(limits.pok_family_max)" in err.message
        # the module constant would have said 4 — the carried value wins
        assert f"the bound is {POK_FAMILY_MAX}" not in err.message

    def test_explicit_bound_wider_than_the_default_admits_more(self) -> None:
        svc = POKService(_engine(), family_max=POK_FAMILY_MAX + 1)
        _seed(svc, "wide", POK_FAMILY_MAX)
        out = svc.upsert(
            project_id="p1",
            slug=f"wide-{POK_FAMILY_MAX + 1:02d}-z",
            body="one more than the default",
            agent_id="d",
        )
        assert out.action == "created"


# ── constructor validation (mirrors the active-cap guard) ───────────────


class TestConstructorValidation:
    @pytest.mark.parametrize("bad", [0, -1])
    def test_non_positive_is_refused_naming_the_setting(self, bad) -> None:
        with pytest.raises(ValueError) as ei:
            POKService(object(), family_max=bad)  # type: ignore[arg-type]
        assert str(bad) in str(ei.value)
        assert "limits.pok_family_max" in str(ei.value)
        assert "family_max must be >= 1" in str(ei.value)

    @pytest.mark.parametrize("bad", [True, 1.5, "abc"])
    def test_non_int_is_refused_never_coerced(self, bad) -> None:
        with pytest.raises(ValueError) as ei:
            POKService(object(), family_max=bad)  # type: ignore[arg-type]
        message = str(ei.value)
        assert "limits.pok_family_max" in message
        assert "family_max must be an int" in message
        assert repr(bad) in message

    def test_none_falls_back_to_the_module_constant_at_construction(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        import daemon.services.pok_service as pok_mod

        monkeypatch.setattr(pok_mod, "POK_FAMILY_MAX", 7)
        svc = POKService(object())  # type: ignore[arg-type]
        assert svc._family_max == 7
        # ...and an explicit value wins over the (patched) global.
        assert POKService(object(), family_max=2)._family_max == 2  # type: ignore[arg-type]


# ── factory threading ───────────────────────────────────────────────────


class _FakeProjectRepo:
    def get(self, pid):
        return SimpleNamespace(name="proj-one")


def _manager(engine, *, config=None):
    class FakeInstanceRepo:
        def get(self, iid):
            return SimpleNamespace(project_id="p1", agent_id="developer")

    manager = SimpleNamespace(
        _engine=engine,
        _instance_repository=FakeInstanceRepo(),
        _project_repository=_FakeProjectRepo(),
    )
    if config is not None:
        manager.config = config
    return manager


class TestFactoryThreading:
    def _tools(self, manager):
        from daemon.tools.pok import create_pok_tools

        return create_pok_tools(
            manager, current_instance_id="inst-1", agent_id="developer"
        )

    def test_config_bound_reaches_the_tools(self) -> None:
        engine = _engine()
        manager = _manager(
            engine,
            config=SimpleNamespace(limits=SimpleNamespace(pok_family_max=2)),
        )
        upsert = self._tools(manager)[0]
        for i in (1, 2):
            out = upsert.invoke(
                {"slug": f"thr-{i:02d}-m", "body": f"m{i}", "reason": "the invariant"}
            )
            assert out["action"] == "created"
        out = upsert.invoke(
            {"slug": "thr-03-z", "body": "third", "reason": "the invariant"}
        )
        assert out["code"] == "pok_family_full"
        assert "the bound is 2" in out["error"]

    def test_no_config_falls_back_to_the_module_constant(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        import daemon.tools.pok as pok_mod

        engine = _engine()
        # The fallback is read INSIDE the factory body, so a monkeypatched
        # module global is honoured at create time.
        monkeypatch.setattr(pok_mod, "POK_FAMILY_MAX", 2)
        upsert = self._tools(_manager(engine))[0]
        for i in (1, 2):
            assert (
                upsert.invoke(
                    {"slug": f"fb-{i:02d}-m", "body": f"m{i}", "reason": "the invariant"}
                )["action"]
                == "created"
            )
        out = upsert.invoke(
            {"slug": "fb-03-z", "body": "third", "reason": "the invariant"}
        )
        assert out["code"] == "pok_family_full"
        assert "the bound is 2" in out["error"]
