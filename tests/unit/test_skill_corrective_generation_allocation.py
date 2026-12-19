"""Corrective-FIX generation allocation (2026-12-03 fix).

The bug
-------
``SkillEvolutionService._evolve_fix_corrective`` minted the corrected
child at ``skill.generation + 1``. A FIX-formed pair places its arms at
ADJACENT generations ``(g, g+1)`` of one ``(project_id, name)``, so
correcting the LOWER arm computed EXACTLY the sibling's slot and the
insert violated ``uq_skills_project_name_gen``
(``UNIQUE(project_id, name, generation)``).

The fix
-------
``SkillRepository.next_generation(project_id, name)`` returns
``max(generation) + 1`` over EVERY row of the family (inactive rows
included; ``0`` for an empty family). The corrective path uses it,
retries ONCE on ``IntegrityError`` against a fresh derivation, and then
raises the typed ``SkillGenerationAllocationExhausted``.

These tests exercise the REAL UNIQUE constraint on a FILE-BACKED SQLite
engine — no mock, no constraint removed. The engine fixture is copied
from ``tests/services/conftest.py`` (file-backed + QueuePool + WAL) so
this file is self-contained under ``tests/unit/``.

Out-of-scope pins (deliberately NOT changed by this fix) live here too:
the non-corrective FIX still derives ``parent.generation + 1``; an
unresolved pair's lower arm can still be corrected; the corrective
creates no ``skill_ab_tests`` row; the child still inherits
``auto_load=False``.
"""

from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from sqlalchemy import event
from sqlalchemy.pool import QueuePool
from sqlmodel import SQLModel, Session, create_engine, select


# =============================================================================
# Engine fixture (copied from tests/services/conftest.py — file-backed)
# =============================================================================

_DB_FILENAME = "skill-corrective-gen.db"
_BUSY_TIMEOUT_MS = 5000
_POOL_SIZE = 5
_POOL_OVERFLOW = 10

# WHY these settings (WHY-comments restored from the copied
# ``tests/services/conftest.py`` fixture, 2026-12-03):
#   * ``busy_timeout`` — a writer that finds the database locked WAITS
#     (up to 5 s) instead of erroring with "database is locked"
#     (SQLite's default busy timeout is 0 = fail immediately). The
#     corrective race tests simulate exactly that contention, so the
#     wait is load-bearing here, not decoration.
#   * ``journal_mode=WAL`` — a property of the DATABASE FILE (it
#     persists across connections), which is why it is set ONCE by the
#     fixture on one connection instead of per-connection in
#     ``_enable_sqlite_pragmas``.
#   * FILE-BACKED (``tmp_path``), never ``:memory:`` — a ``:memory:``
#     DB plus a non-shared pool hands every pool connection its OWN
#     empty database, so data written through one session would be
#     invisible to the next; the file gives every connection the same
#     database (QueuePool = one connection per session).


def _enable_sqlite_pragmas(engine) -> None:
    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute(f"PRAGMA busy_timeout={_BUSY_TIMEOUT_MS}")
        cursor.execute("PRAGMA synchronous=NORMAL")
        cursor.close()


@pytest.fixture
def engine(tmp_path: Path):
    """File-backed SQLite engine (one connection per session) + skill tables."""
    from daemon.repositories.skill.models import (
        Skill,
        SkillABTest,
        SkillEmbedding,
        SkillLineage,
        SkillTrigger,
        SkillUsageRecord,
    )

    _ = (Skill, SkillLineage, SkillUsageRecord, SkillTrigger,
         SkillEmbedding, SkillABTest)
    engine = create_engine(
        f"sqlite:///{tmp_path / _DB_FILENAME}",
        connect_args={
            "check_same_thread": False,
            "timeout": _BUSY_TIMEOUT_MS / 1000.0,
        },
        poolclass=QueuePool,
        pool_size=_POOL_SIZE,
        max_overflow=_POOL_OVERFLOW,
        pool_recycle=3600,
    )
    _enable_sqlite_pragmas(engine)
    with engine.connect() as conn:
        conn.exec_driver_sql("PRAGMA journal_mode=WAL")
    SQLModel.metadata.create_all(engine)
    yield engine
    engine.dispose()


@pytest.fixture
def project_id() -> str:
    return "test-project"


# =============================================================================
# Service fixtures (shape copied from tests/services/test_skill_evolution_service.py)
# =============================================================================


class FakeConfig:
    """Minimal ``SkillEvolutionConfig`` stub with the fields the service reads."""

    def __init__(
        self,
        *,
        ab_sample_size: int = 10,
        ab_min_difference: float = 0.15,
        max_extensions: int = 3,
        capture_min_iterations: int = 5,
        capture_min_duration_seconds: int = 60,
        analysis_model: str | None = "gpt-4o-mini",
        evolution_model: str | None = "gpt-4o",
    ) -> None:
        self.ab_sample_size = ab_sample_size
        self.ab_min_difference = ab_min_difference
        self.max_extensions = max_extensions
        self.capture_min_iterations = capture_min_iterations
        self.capture_min_duration_seconds = capture_min_duration_seconds
        self.analysis_model = analysis_model
        self.evolution_model = evolution_model


@pytest.fixture
def llm_config():
    return {
        "base_url": "https://api.openai.com/v1",
        "api_key": "test-key",
        "model": "gpt-4o",
    }


@pytest.fixture
def fake_embedding_service():
    svc = MagicMock()
    svc.update_skill_embeddings = AsyncMock(return_value=3)
    svc.embed_text = AsyncMock(return_value=[0.0] * 1536)
    svc.cosine_similarity = MagicMock(return_value=0.0)
    svc.embedding_repo = MagicMock()
    svc.embedding_repo.get_all_for_project = MagicMock(return_value=[])
    return svc


@pytest.fixture
def fake_metrics_service():
    svc = MagicMock()
    svc.get_ab_comparison_stats = AsyncMock(return_value={})
    return svc


@pytest.fixture
def skill_repo(engine):
    from daemon.repositories.skill.repository import SkillRepository

    return SkillRepository(engine)


@pytest.fixture
def ab_test_repo(engine):
    from daemon.repositories.skill.repository import SkillABTestRepository

    return SkillABTestRepository(engine)


@pytest.fixture
def evolution_service(
    engine, llm_config, fake_embedding_service, fake_metrics_service
):
    from daemon.repositories.skill.repository import (
        SkillABTestRepository,
        SkillLineageRepository,
        SkillRepository,
        SkillUsageRepository,
    )
    from daemon.services.skill_evolution_service import SkillEvolutionService

    return SkillEvolutionService(
        skill_repo=SkillRepository(engine),
        lineage_repo=SkillLineageRepository(engine),
        usage_repo=SkillUsageRepository(engine),
        embedding_service=fake_embedding_service,
        metrics_service=fake_metrics_service,
        ab_test_repo=SkillABTestRepository(engine),
        config=FakeConfig(),
        llm_config=llm_config,
    )


# =============================================================================
# Helpers
# =============================================================================


def _make_skill(skill_repo, project_id, name, **kwargs):
    defaults = {
        "name": name,
        "description": f"desc for {name}",
        "content": f"content for {name}",
        "project_id": project_id,
    }
    defaults.update(kwargs)
    return skill_repo.create(**defaults)


def _seed_legacy_skill(skill_repo, project_id, name, **kwargs):
    """Seed a row at the ORM layer, BYPASSING the create guard.

    A/B pairs are LEGITIMATELY two same-name rows — but the Step-2
    one-active-head guard refuses to CREATE a second same-name row
    while the first is still ``status='active'``. A pair's arms are
    ``ab_testing`` (a serving status, tolerated by the guard), so the
    pair fixture seeds its arms in that state; this helper exists for
    the fixtures that need the pre-pair shape (an ``active`` row that
    the pair then arms).

    The guard is a PRODUCTION invariant — it is never weakened for a
    test. The bypass lives HERE, in the fixture, and only for the
    shapes the suite is about.
    """
    from daemon.repositories.skill.models import Skill
    from datetime import datetime, timezone

    defaults = {
        "name": name,
        "description": f"desc for {name}",
        "content": f"content for {name}",
        "project_id": project_id,
    }
    defaults.update(kwargs)
    now = datetime.now(timezone.utc).isoformat()
    with Session(skill_repo.engine) as session:
        row = Skill(
            created_at=now,
            updated_at=now,
            **defaults,
        )
        session.add(row)
        session.commit()
        session.refresh(row)
        return row


def _build_pair(skill_repo, ab_test_repo, project_id, name, generations):
    """Create ``len(generations)`` rows of ``name`` and pair the first two.

    ``generations`` is ordered lower-arm-first; the pair is formed over
    the FIRST TWO rows (the arms), any extra rows are bystanders.
    Returns ``(lower, upper, group)``.
    """
    rows = [
        # Seeded at the ORM layer: a pair's arms are TWO same-name
        # rows, and the Step-2 create guard refuses a second same-name
        # row while the first still holds ``status='active'``. The arms
        # are ``ab_testing`` (the serving status the guard tolerates),
        # which IS the pair's real shape.
        _seed_legacy_skill(
            skill_repo, project_id, name, generation=g,
            status="ab_testing", is_active=True,
        )
        for g in generations
    ]
    lower, upper = rows[0], rows[1]
    group = str(uuid.uuid4())
    for row in (lower, upper):
        skill_repo.update(row.id, ab_test_group=group, status="ab_testing")
    ab_test_repo.create_ab_test(group, lower.id, upper.id)
    return lower, upper, group


def _edit_script(anchor: str, replacement: str, description: str | None = None):
    payload: dict[str, Any] = {
        "edits": [
            {"op": "replace", "anchor": anchor, "replacement": replacement}
        ]
    }
    if description is not None:
        payload["description"] = description
    return json.dumps(payload)


def _family(skill_repo, project_id, name):
    """All rows of ONE family, straight from the repo read helper."""
    return skill_repo.list_by_name(project_id, name)


# =============================================================================
# T1 — the discriminating lower-arm case
# =============================================================================


class TestLowerArmCorrective:
    @pytest.mark.asyncio
    async def test_corrective_on_lower_arm_of_adjacent_pair_mints_max_plus_one(
        self, evolution_service, skill_repo, ab_test_repo, project_id
    ):
        """LOWER arm gen=1, sibling gen=2 — the ONLY shape that fails
        under ``parent+1`` (which computes 2, the sibling's slot).
        The fix must land at max+1 = 3.

        PINNED AT THE FIRST DERIVATION (2026-12-03), not just the
        end-state slot: the end-state assertion alone is also
        satisfied by the retry ladder re-deriving correctly after a
        bad first derivation. Two SYNC recording spies (the derivation
        and the mint both run behind ``asyncio.to_thread``, so both
        spies must be sync) capture (a) every slot ``_next_generation``
        returns and (b) every ``_skill_repo.create`` mint attempt.
        The happy path must record EXACTLY ``[3]`` derivations and
        EXACTLY ONE mint: the true max+1 on the FIRST derivation, no
        retry. This catches BOTH regression shapes:
          * ``_next_generation`` deriving ``skill.generation + 1`` →
            first call returns 2 → sequence ``[2, 3]``, two mints →
            both assertions fail;
          * the derivation bypassed for an inline
            ``skill.generation + 1`` (only the retry consults the
            helper) → sequence ``[3]`` but TWO mint attempts (the
            first insert REALLY collides on the sibling's slot) → the
            mint-count assertion fails.
        """
        lower, upper, _group = _build_pair(
            skill_repo, ab_test_repo, project_id, "lower-arm", [1, 2]
        )

        real_derive = evolution_service._next_generation
        derived_slots: list[int] = []

        def _recording_derive(pid, name):
            # SYNC — this runs behind asyncio.to_thread; an async
            # wrapper here would feed a coroutine into the mint path.
            slot = real_derive(pid, name)
            derived_slots.append(slot)
            return slot

        real_create = evolution_service._skill_repo.create
        mint_attempts = {"n": 0}

        def _counting_create(**kwargs):
            mint_attempts["n"] += 1
            return real_create(**kwargs)

        script = _edit_script(
            "content for lower-arm", "content for lower-arm, fixed",
            description="Lower-arm, corrected",
        )
        with patch.object(
            evolution_service, "_call_llm", AsyncMock(return_value=script)
        ), patch.object(
            evolution_service, "_next_generation",
            side_effect=_recording_derive,
        ), patch.object(
            evolution_service._skill_repo, "create",
            side_effect=_counting_create,
        ):
            result = await evolution_service.evolve_skill(
                lower.id, "FIX", "repair the defective lower arm",
                corrective=True,
            )

        assert result["skipped"] is False
        child = skill_repo.get(result["new_skill_id"])
        assert child.generation == 3, (
            "the corrected child must land at max+1 (3), NOT the "
            "sibling's slot (2) — parent+1 would collide here"
        )
        assert derived_slots == [3], (
            "the FIRST derivation must return the family's true max+1 "
            "(3) and the happy path must derive EXACTLY ONCE — a "
            f"regression to skill.generation + 1 records {derived_slots} "
            "([2, 3]: first derivation returns the sibling's slot, the "
            "retry re-derives) and fails here"
        )
        assert mint_attempts["n"] == 1, (
            "the happy path must mint EXACTLY ONCE — a first "
            "derivation that returns an occupied slot raises a REAL "
            "UNIQUE collision and forces a second (retry) mint "
            f"attempt; observed {mint_attempts['n']}"
        )
        assert child.status == "active"
        assert child.ab_test_group is None
        assert child.is_active is True
        # E-6 (corrective contract, 2026-12-19): the pair resolves to
        # the CORRECTED COPY — never to the stale control (the
        # surviving sibling). The stale control AND the defective arm
        # are both retired, so the family carries exactly one head.
        assert result["winner_id"] == result["new_skill_id"]
        assert skill_repo.get(lower.id).status == "inactive"
        assert skill_repo.get(upper.id).status == "inactive"


# =============================================================================
# T2 — a SECOND corrective in the same family
# =============================================================================


class TestRepeatedCorrective:
    @pytest.mark.asyncio
    async def test_second_corrective_on_same_family_mints_max_plus_two(
        self, evolution_service, skill_repo, ab_test_repo, project_id
    ):
        """After the first corrective mints gen 3, a SECOND corrective
        (over a fresh pair built on the current rows) mints gen 4 —
        never a re-collision at 3."""
        lower, upper, _group = _build_pair(
            skill_repo, ab_test_repo, project_id, "twice", [1, 2]
        )
        script = _edit_script(
            "content for twice", "content for twice, fixed once"
        )
        with patch.object(
            evolution_service, "_call_llm", AsyncMock(return_value=script)
        ):
            first = await evolution_service.evolve_skill(
                lower.id, "FIX", "repair", corrective=True,
            )
        first_child = skill_repo.get(first["new_skill_id"])
        assert first_child.generation == 3

        # Build a SECOND live pair over the current rows so the
        # membership pre-check passes: lower arm = the sibling (gen 2,
        # now active), upper = the first corrected child (gen 3).
        second_group = str(uuid.uuid4())
        for row_id in (upper.id, first_child.id):
            skill_repo.update(
                row_id, ab_test_group=second_group, status="ab_testing"
            )
        ab_test_repo.create_ab_test(second_group, upper.id, first_child.id)

        second_script = _edit_script(
            "content for twice", "content for twice, fixed twice"
        )
        with patch.object(
            evolution_service,
            "_call_llm",
            AsyncMock(return_value=second_script),
        ):
            second = await evolution_service.evolve_skill(
                upper.id, "FIX", "repair again", corrective=True,
            )

        assert second["skipped"] is False
        second_child = skill_repo.get(second["new_skill_id"])
        assert second_child.generation == 4, (
            "the second corrective must land above the first child (4)"
        )


# =============================================================================
# T3 — the max slot held by an INACTIVE / superseded row
# =============================================================================


class TestInactiveMaxSlot:
    @pytest.mark.asyncio
    async def test_family_whose_max_slot_is_held_by_an_inactive_superseded_row_still_succeeds(
        self, evolution_service, skill_repo, ab_test_repo, project_id
    ):
        """An inactive row HOLDS its generation slot (the UNIQUE
        constraint ignores ``is_active``). A corrective must allocate
        ABOVE it — proving the helper counts inactive rows."""
        lower, _upper, _group = _build_pair(
            skill_repo, ab_test_repo, project_id, "held-slot", [1, 2]
        )
        # A retired row sitting on the family's MAX slot.
        retired = _make_skill(
            skill_repo, project_id, "held-slot", generation=4,
            status="inactive", is_active=False,
        )

        script = _edit_script(
            "content for held-slot", "content for held-slot, fixed"
        )
        with patch.object(
            evolution_service, "_call_llm", AsyncMock(return_value=script)
        ):
            result = await evolution_service.evolve_skill(
                lower.id, "FIX", "repair", corrective=True,
            )

        assert result["skipped"] is False
        child = skill_repo.get(result["new_skill_id"])
        assert child.generation == 5, (
            "the child must land above the INACTIVE row holding gen 4 "
            "(an is_active-filtered helper would have returned 3)"
        )
        # The retired row is untouched.
        assert skill_repo.get(retired.id).is_active is False


# =============================================================================
# W1 (2026-12-03) — the collision predicate narrows the IntegrityError catch
# =============================================================================


class TestGenerationSlotCollisionPredicate:
    """``_is_generation_slot_collision`` must positively identify the
    ``uq_skills_project_name_gen`` UNIQUE violation on BOTH driver
    surfaces and REJECT every other IntegrityError.

    Driver reality (empirically verified on this stack's SQLite,
    2026-12-03): a composite-UNIQUE violation reads ``UNIQUE constraint
    failed: skills.project_id, skills.name, skills.generation`` — the
    COLUMNS, never the constraint name. PostgreSQL exposes the name on
    ``exc.orig.diag.constraint_name`` and typically in the driver text
    (simulated here synthetically — no PG instance in the test loop).
    """

    def test_sqlite_composite_unique_violation_is_positive(
        self, engine, skill_repo
    ):
        """REAL SQLite driver error: the exact observed message form."""
        from sqlalchemy.exc import IntegrityError

        from daemon.services.skill_evolution_service import (
            _is_generation_slot_collision,
        )

        # The first row is seeded at the ORM layer in a NON-active
        # status: the Step-2 guard refuses a second same-name ACTIVE
        # row, and this pin is about the UNIQUE-constraint driver
        # error, not about the guard. An ``ab_testing`` row is a
        # serving ARM (tolerated by the guard), so the second insert
        # really reaches ``uq_skills_project_name_gen``.
        _seed_legacy_skill(
            skill_repo, "p", "pred", generation=0,
            status="ab_testing", is_active=True,
        )
        with pytest.raises(IntegrityError) as excinfo:
            _make_skill(skill_repo, "p", "pred", generation=0)
        assert (
            "UNIQUE constraint failed: "
            "skills.project_id, skills.name, skills.generation"
        ) in str(excinfo.value), (
            "the exact SQLite driver form must be asserted — the "
            "predicate's column-signature fallback is calibrated to it"
        )
        assert _is_generation_slot_collision(excinfo.value) is True

    def test_sqlite_not_null_violation_is_negative(self, engine, skill_repo):
        """REAL SQLite driver error: NOT NULL is NOT a slot collision."""
        from sqlalchemy.exc import IntegrityError

        from daemon.services.skill_evolution_service import (
            _is_generation_slot_collision,
        )

        with pytest.raises(IntegrityError) as excinfo:
            _make_skill(skill_repo, "p", "pred", content=None)
        assert "NOT NULL constraint failed" in str(excinfo.value)
        assert _is_generation_slot_collision(excinfo.value) is False

    def test_pg_diag_constraint_name_is_positive(self):
        """PSYCOPG-STYLE (synthetic — no PG in the loop): the name
        travels on ``exc.orig.diag.constraint_name`` even when the
        message text carries no constraint name."""
        from sqlalchemy.exc import IntegrityError

        from daemon.services.skill_evolution_service import (
            _is_generation_slot_collision,
        )

        class _Diag:
            constraint_name = "uq_skills_project_name_gen"

        class _Orig:
            diag = _Diag()

        exc = IntegrityError("relation conflict", None, _Orig())
        assert _is_generation_slot_collision(exc) is True

    def test_pg_constraint_name_in_message_text_is_positive(self):
        """PSYCOPG-STYLE (synthetic — no PG in the loop): the name
        travels in the DRIVER text (``exc.orig`` — a real psycopg2
        error's ``__str__`` IS that DETAIL text), with no ``diag`` at
        all (older drivers).

        Fixture corrected 2026-12-03 (driver-text-only predicate):
        the original construction put the message in the wrapper's
        ``statement`` slot (``orig=Exception("dup")``) — under the
        corrected predicate that shape is precisely the echo surface
        that must NOT be read, so the synthetic now mirrors the real
        driver layout (text on ``orig``). The inverse is pinned too:
        the same text placed ONLY in the wrapper's statement echo
        must NOT trip.
        """
        from sqlalchemy.exc import IntegrityError

        from daemon.services.skill_evolution_service import (
            _is_generation_slot_collision,
        )

        driver_text = (
            'duplicate key value violates unique constraint '
            '"uq_skills_project_name_gen"\n'
            "DETAIL: Key (project_id, name, generation)=(p, n, 1) "
            "already exists."
        )
        exc = IntegrityError("(DuplicateError)", None, Exception(driver_text))
        assert _is_generation_slot_collision(exc) is True

        # INVERSE (the F1 hazard): identical text arriving ONLY via
        # the wrapper's echoed statement — e.g. a NOT NULL failure
        # whose parameter echo carries it — must NOT trip.
        echo_only = IntegrityError(driver_text, None, Exception("nope"))
        assert _is_generation_slot_collision(echo_only) is False

    def test_other_unique_constraint_and_fk_are_negative(self):
        """A different UNIQUE column set, and an FK failure, are NOT
        slot collisions — both must propagate untouched."""
        from sqlalchemy.exc import IntegrityError

        from daemon.services.skill_evolution_service import (
            _is_generation_slot_collision,
        )

        other_unique = IntegrityError(
            "UNIQUE constraint failed: skills.project_id, skills.name",
            None,
            Exception("dup"),
        )
        assert _is_generation_slot_collision(other_unique) is False
        fk = IntegrityError(
            "FOREIGN KEY constraint failed", None, Exception("fk")
        )
        assert _is_generation_slot_collision(fk) is False


class TestNonCollisionIntegrityErrorReraised:
    @pytest.mark.asyncio
    async def test_not_null_violation_propagates_untouched_never_typed(
        self, evolution_service, skill_repo, ab_test_repo, project_id
    ):
        """W1 — a NON-generation IntegrityError must reach the caller
        as the ORIGINAL driver exception: no retry (``_next_generation``
        called exactly ONCE), no ``SkillGenerationAllocationExhausted``
        conversion, no minted row.

        The violation is REAL, not mocked: ``_produce_evolved_body`` is
        patched to hand back ``content=None`` so the actual insert
        raises the actual SQLite ``NOT NULL constraint failed:
        skills.content`` against the real file-backed engine.
        """
        from sqlalchemy.exc import IntegrityError

        from daemon.services.skill_job_dispatcher import (
            SkillGenerationAllocationExhausted,
        )

        lower, _upper, _group = _build_pair(
            skill_repo, ab_test_repo, project_id, "notnull", [1, 2]
        )
        rows_before = _family(skill_repo, project_id, "notnull")
        ids_before = {r.id for r in rows_before}

        real_derive = evolution_service._next_generation
        derive_calls = {"n": 0}

        def _counting_derive(pid, name):
            derive_calls["n"] += 1
            return real_derive(pid, name)

        meta = {
            "mode": "surgical",
            "edits_applied": 1,
            "edits_rejected": 0,
            "edit_rejections": [],
            "partial_apply": False,
        }
        with patch.object(
            evolution_service,
            "_produce_evolved_body",
            AsyncMock(return_value=(None, "desc", meta)),
        ), patch.object(
            evolution_service, "_next_generation", side_effect=_counting_derive
        ):
            with pytest.raises(IntegrityError) as excinfo:
                await evolution_service.evolve_skill(
                    lower.id, "FIX", "repair", corrective=True,
                )

        # The ORIGINAL driver error — not the typed refusal.
        assert "NOT NULL constraint failed" in str(excinfo.value)
        assert not isinstance(
            excinfo.value, SkillGenerationAllocationExhausted
        ), "a non-collision IntegrityError must NEVER be relabeled"
        # attempts never reached 2: exactly ONE derivation, no retry.
        assert derive_calls["n"] == 1, (
            "a non-collision IntegrityError must not trigger the "
            "re-derivation retry"
        )
        # Nothing minted, pair untouched.
        rows_after = _family(skill_repo, project_id, "notnull")
        assert {r.id for r in rows_after} == ids_before
        assert skill_repo.get(lower.id).status == "ab_testing"

    @pytest.mark.asyncio
    async def test_parameter_echo_carrying_constraint_literals_cannot_trip_the_predicate(
        self, evolution_service, skill_repo, ab_test_repo, project_id
    ):
        """W1 probe (2026-12-03) — the REAL parameter-echo hazard.

        SQLAlchemy's ``str(exc)`` appends ``[SQL: …]`` AND
        ``[parameters: …]``; the parameter echo carries the row's
        ``content``/``description`` VERBATIM, and skill bodies in this
        project DO document skill-evolution internals. This test
        fails a REAL insert on NOT NULL (``content=None`` against the
        real file-backed engine) while the row's ``description``
        carries BOTH magic literals — the constraint NAME
        (``uq_skills_project_name_gen``, tier 2) and the tier-3
        column-signature text. Under the old ``str(exc)``-matching
        predicate this misclassified as a slot collision (one
        pointless retry, then a false
        ``generation_allocation_exhausted``); the driver-text-only
        predicate must see straight through it.
        """
        from sqlalchemy.exc import IntegrityError

        from daemon.services.skill_evolution_service import (
            _GENERATION_UNIQUE_CONSTRAINT,
            _is_generation_slot_collision,
        )
        from daemon.services.skill_job_dispatcher import (
            SkillGenerationAllocationExhausted,
        )

        # BOTH literals: tier-2 name AND the tier-3 column signature.
        magic_description = (
            f"{_GENERATION_UNIQUE_CONSTRAINT} — and the driver "
            "signature UNIQUE constraint failed: skills.project_id, "
            "skills.name, skills.generation"
        )

        lower, _upper, _group = _build_pair(
            skill_repo, ab_test_repo, project_id, "echotrap", [1, 2]
        )
        rows_before = _family(skill_repo, project_id, "echotrap")
        ids_before = {r.id for r in rows_before}

        real_derive = evolution_service._next_generation
        derive_calls = {"n": 0}

        def _counting_derive(pid, name):
            derive_calls["n"] += 1
            return real_derive(pid, name)

        meta = {
            "mode": "surgical",
            "edits_applied": 1,
            "edits_rejected": 0,
            "edit_rejections": [],
            "partial_apply": False,
        }
        with patch.object(
            evolution_service,
            "_produce_evolved_body",
            AsyncMock(return_value=(None, magic_description, meta)),
        ), patch.object(
            evolution_service, "_next_generation", side_effect=_counting_derive
        ):
            with pytest.raises(IntegrityError) as excinfo:
                await evolution_service.evolve_skill(
                    lower.id, "FIX", "repair", corrective=True,
                )

        # The echo hazard is REAL in this test: both literals ARE in
        # the wrapper text (via [parameters: …]) — and the predicate
        # must nonetheless refuse to trip on them.
        assert "NOT NULL constraint failed" in str(excinfo.value)
        assert _GENERATION_UNIQUE_CONSTRAINT in str(excinfo.value), (
            "probe precondition: the constraint name must appear in "
            "str(exc) via the parameter echo, else this test is vacuous"
        )
        assert _is_generation_slot_collision(excinfo.value) is False, (
            "a NOT NULL violation whose parameter echo merely CARRIES "
            "the constraint literals is NOT a slot collision"
        )
        # The ORIGINAL driver error — not the typed refusal.
        assert not isinstance(
            excinfo.value, SkillGenerationAllocationExhausted
        ), "the echo must never relabel a genuine bug as slot exhaustion"
        # No pointless retry: exactly ONE derivation.
        assert derive_calls["n"] == 1
        # Nothing minted, pair untouched.
        rows_after = _family(skill_repo, project_id, "echotrap")
        assert {r.id for r in rows_after} == ids_before
        assert skill_repo.get(lower.id).status == "ab_testing"


# =============================================================================
# T4 / T5 — the bounded race
# =============================================================================


class TestRaceRetry:
    @pytest.mark.asyncio
    async def test_concurrent_corrective_retries_once_and_succeeds_at_true_max_plus_one(
        self, evolution_service, skill_repo, ab_test_repo, project_id
    ):
        """HONEST SIMULATION — not real-thread concurrency.

        The FIRST ``_next_generation`` call is forced to a STALE slot
        (2, already held by the sibling) so the insert REALLY raises
        ``IntegrityError`` against the real UNIQUE constraint. The
        single retry re-derives the true max+1 (3) and succeeds.
        Exactly ONE new row for the name exists afterwards.
        """
        lower, _upper, _group = _build_pair(
            skill_repo, ab_test_repo, project_id, "race", [1, 2]
        )
        rows_before = len(_family(skill_repo, project_id, "race"))
        real_derive = evolution_service._next_generation
        calls = {"n": 0}

        def _stale_then_real(pid, name):
            calls["n"] += 1
            if calls["n"] == 1:
                return 2  # STALE — the sibling's slot → real collision
            return real_derive(pid, name)

        script = _edit_script("content for race", "content for race, fixed")
        with patch.object(
            evolution_service, "_call_llm", AsyncMock(return_value=script)
        ), patch.object(
            evolution_service, "_next_generation", side_effect=_stale_then_real
        ):
            result = await evolution_service.evolve_skill(
                lower.id, "FIX", "repair", corrective=True,
            )

        assert result["skipped"] is False
        assert calls["n"] == 2, "exactly one re-derivation (bounded retry)"
        child = skill_repo.get(result["new_skill_id"])
        assert child.generation == 3
        rows_after = _family(skill_repo, project_id, "race")
        assert len(rows_after) == rows_before + 1, (
            "exactly ONE new row — the collided insert must not persist"
        )
        assert len({r.generation for r in rows_after}) == len(rows_after)

    @pytest.mark.asyncio
    async def test_second_integrity_error_raises_typed_generation_allocation_exhausted(
        self, evolution_service, skill_repo, ab_test_repo, project_id
    ):
        """BOTH derivations forced stale ⇒ the retry ALSO collides ⇒
        the TYPED exception reaches the caller (never a raw
        ``IntegrityError``)."""
        from daemon.services.skill_job_dispatcher import (
            SkillGenerationAllocationExhausted,
        )
        from sqlalchemy.exc import IntegrityError

        lower, _upper, _group = _build_pair(
            skill_repo, ab_test_repo, project_id, "exhaust", [1, 2]
        )
        script = _edit_script("content for exhaust", "content for exhaust, fixed")

        with patch.object(
            evolution_service, "_call_llm", AsyncMock(return_value=script)
        ), patch.object(
            evolution_service, "_next_generation", return_value=2
        ):
            with pytest.raises(SkillGenerationAllocationExhausted) as excinfo:
                await evolution_service.evolve_skill(
                    lower.id, "FIX", "repair", corrective=True,
                )

        exc = excinfo.value
        assert type(exc).reason == "generation_allocation_exhausted"
        assert exc.reason == "generation_allocation_exhausted"
        assert not isinstance(exc, IntegrityError), (
            "the caller must receive the TYPED refusal, not a driver error"
        )
        payload = exc.to_payload()
        assert payload["reason"] == "generation_allocation_exhausted"
        assert payload["attempts"] == 2
        assert payload["project_id"] == project_id
        assert payload["name"] == "exhaust"
        # The lower arm was NOT deactivated / no row was minted.
        assert skill_repo.get(lower.id).status == "ab_testing"


# =============================================================================
# AC3 — the FAIL-CLOSED guarantee (repository WITHOUT next_generation)
# =============================================================================


class _RepoWithoutNextGeneration:
    """Duck-typed repo proxy that does NOT expose ``next_generation``.

    Every OTHER repository method forwards to the real (file-backed)
    repository, so the corrective path runs normally right up to the
    generation derivation — where it must FAIL CLOSED rather than
    silently fall back to ``skill.generation + 1`` (:meth:`getattr` with
    a default sees no attribute, which is the "older implementation /
    test double" shape the helper's docstring names).
    """

    def __init__(self, real_repo: Any) -> None:
        self.__dict__["_real"] = real_repo

    def __getattr__(self, attr: str) -> Any:
        if attr == "next_generation":
            raise AttributeError(
                "repository does not expose next_generation (test double)"
            )
        return getattr(self.__dict__["_real"], attr)


class TestFailClosedAllocation:
    @pytest.mark.asyncio
    async def test_repository_without_next_generation_raises_and_mints_nothing_at_parent_plus_one(
        self, evolution_service, skill_repo, ab_test_repo, project_id
    ):
        """The fail-closed branch (previously UNTESTED).

        Both halves in one place:

        (a) ``_next_generation`` RAISES ``RuntimeError`` — directly, and
            through the corrective path — when the repository exposes no
            callable ``next_generation``.
        (b) NOTHING is minted at ``parent.generation + 1``: the family is
            byte-identical afterwards and the only row on that slot is
            still the pre-existing SIBLING. A silent ``parent + 1``
            fallback would have (i) returned 2, (ii) collided on
            ``uq_skills_project_name_gen``, or — worse, on a family whose
            sibling was gone — minted the collision bug straight back.
        """
        lower, upper, _group = _build_pair(
            skill_repo, ab_test_repo, project_id, "no-helper", [1, 2]
        )
        rows_before = _family(skill_repo, project_id, "no-helper")
        ids_before = {r.id for r in rows_before}
        assert sorted(r.generation for r in rows_before) == [1, 2]

        hidden_repo = _RepoWithoutNextGeneration(skill_repo)
        assert getattr(hidden_repo, "next_generation", None) is None, (
            "the proxy must NOT expose a callable next_generation"
        )
        # Forwarding still works, so only the derivation is doctored.
        assert hidden_repo.get(lower.id).id == lower.id

        script = _edit_script(
            "content for no-helper", "content for no-helper, fixed"
        )
        with patch.object(
            evolution_service, "_skill_repo", hidden_repo
        ), patch.object(
            evolution_service, "_call_llm", AsyncMock(return_value=script)
        ):
            # (a) — through the corrective path.
            with pytest.raises(RuntimeError) as excinfo:
                await evolution_service.evolve_skill(
                    lower.id, "FIX", "repair", corrective=True,
                )
            # (a) — and directly on the method.
            with pytest.raises(RuntimeError):
                evolution_service._next_generation(project_id, "no-helper")

        assert "next_generation" in str(excinfo.value), (
            "the refusal must NAME the missing helper, not surface an "
            "opaque AttributeError"
        )

        # (b) — nothing minted at the parent's generation + 1 slot.
        rows_after = _family(skill_repo, project_id, "no-helper")
        assert {r.id for r in rows_after} == ids_before, (
            "no row may be created when allocation fails closed"
        )
        at_parent_plus_one = [
            r for r in rows_after if r.generation == lower.generation + 1
        ]
        assert len(at_parent_plus_one) == 1 and at_parent_plus_one[0].id == upper.id, (
            "the parent+1 slot must still hold ONLY the pre-existing "
            "sibling — a fallback would have minted the collision bug back"
        )
        # The pair was not resolved and the lower arm not deactivated.
        assert skill_repo.get(lower.id).status == "ab_testing"

    @pytest.mark.asyncio
    async def test_helper_missing_is_both_typed_refusal_and_runtime_error(
        self, evolution_service, skill_repo, ab_test_repo, project_id
    ):
        """W2 — the fail-closed raise is a TYPED ``SkillLaneRefused``
        (reason ``generation_helper_missing``) AND a ``RuntimeError``.

        The dual bases are load-bearing: the pre-existing pin above
        asserts ``pytest.raises(RuntimeError)``; the tool envelope
        branches on ``SkillLaneRefused``. Breaking either base turns a
        contract RED, so both are asserted here explicitly.
        """
        from daemon.services.skill_job_dispatcher import (
            SkillGenerationHelperMissing,
        )
        from daemon.services.skill_lane_refusal import SkillLaneRefused

        lower, _upper, _group = _build_pair(
            skill_repo, ab_test_repo, project_id, "typed-helper", [1, 2]
        )
        hidden_repo = _RepoWithoutNextGeneration(skill_repo)
        script = _edit_script(
            "content for typed-helper", "content for typed-helper, fixed"
        )
        with patch.object(
            evolution_service, "_skill_repo", hidden_repo
        ), patch.object(
            evolution_service, "_call_llm", AsyncMock(return_value=script)
        ):
            with pytest.raises(SkillGenerationHelperMissing) as excinfo:
                await evolution_service.evolve_skill(
                    lower.id, "FIX", "repair", corrective=True,
                )

        exc = excinfo.value
        # BOTH bases hold simultaneously.
        assert isinstance(exc, SkillLaneRefused), (
            "the typed refusal surface (tool envelope) requires this base"
        )
        assert isinstance(exc, RuntimeError), (
            "the historical fail-closed pin (pytest.raises(RuntimeError)) "
            "requires this base — never drop it"
        )
        assert type(exc).reason == "generation_helper_missing"
        assert exc.reason == "generation_helper_missing"
        assert "next_generation" in str(exc)
        payload = exc.to_payload()
        assert payload["ok"] is False
        assert payload["reason"] == "generation_helper_missing"
        assert payload["project_id"] == project_id
        assert payload["name"] == "typed-helper"
        assert "attempts" not in payload, (
            "no allocation attempt exists — the helper was missing"
        )


# =============================================================================
# T6 / T7 — DERIVED + CAPTURED still write generation 0
# =============================================================================


class TestUntouchedCreationSites:
    @pytest.mark.asyncio
    async def test_derived_still_writes_generation_zero(
        self, evolution_service, skill_repo, project_id
    ):
        """BEHAVIOURAL: DERIVED creates a NEW name at generation 0."""
        parent = _make_skill(
            skill_repo, project_id, "derived-src", generation=2
        )
        script = _edit_script(
            "content for derived-src", "content for derived-src, derived"
        )
        with patch.object(
            evolution_service, "_call_llm", AsyncMock(return_value=script)
        ):
            result = await evolution_service.evolve_skill(
                parent.id, "DERIVED", "specialize for CI"
            )
        child = skill_repo.get(result["new_skill_id"])
        assert child.generation == 0
        assert child.name == "derived-src-specialized"

    @pytest.mark.asyncio
    async def test_captured_still_writes_generation_zero(
        self, evolution_service, skill_repo, project_id
    ):
        """BEHAVIOURAL: CAPTURED creates a new name at generation 0."""
        llm_payload = json.dumps({
            "name": "captured-cap",
            "description": "auto-captured from a real task",
            "content": (
                "## Procedure\n1. Read the task message and identify "
                "the goal.\n2. Apply the documented checklist step by "
                "step.\n3. Verify the outcome and report the result."
            ),
        })
        with patch.object(
            evolution_service, "_call_llm", AsyncMock(return_value=llm_payload)
        ):
            result = await evolution_service.capture_skill(
                "inst-abc",
                {
                    "task_message": "capture me",
                    "iterations": 6,
                    "duration_seconds": 70,
                    "agent_id": "agent-x",
                    "project_id": project_id,
                },
            )
        assert result["skipped"] is False
        child = skill_repo.get(result["new_skill_id"])
        assert child.generation == 0


# =============================================================================
# T8 — the ANTI-RIGGING pin (non-corrective FIX is NOT max+1)
# =============================================================================


class TestNonCorrectiveFixUnchanged:
    @pytest.mark.asyncio
    async def test_non_corrective_fix_still_derives_parent_generation_plus_one(
        self, evolution_service, skill_repo, project_id
    ):
        """DISCRIMINATING: the target sits at gen 2 while another row of
        the SAME name sits at gen 5. Under ``parent.generation + 1`` the
        challenger is 3; under ``max + 1`` it would be 6. Assert 3.

        Changing the non-corrective FIX to max+1 would RIG the A/B
        experiment (E-6 breaks generation ties to the newer generation,
        so the challenger would always win). This test goes RED on a
        future blanket "fix them both" change.
        """
        target = _make_skill(
            skill_repo, project_id, "no-rig", generation=2, status="active",
            is_active=True,
        )
        # A bystander row of the SAME name holding a HIGHER generation.
        _make_skill(
            skill_repo, project_id, "no-rig", generation=5,
            status="inactive", is_active=False,
        )
        script = _edit_script("content for no-rig", "content for no-rig, fixed")
        with patch.object(
            evolution_service, "_call_llm", AsyncMock(return_value=script)
        ):
            result = await evolution_service.evolve_skill(
                target.id, "FIX", "improve it"
            )
        assert result["skipped"] is False
        challenger = skill_repo.get(result["new_skill_id"])
        assert challenger.generation == 3, (
            "non-corrective FIX must stay parent+1 (3); max+1 (6) would "
            "rig the A/B experiment"
        )


# =============================================================================
# T9 / T10 / T11 — out-of-scope pins
# =============================================================================


class TestOutOfScopePins:
    @pytest.mark.asyncio
    async def test_corrective_on_lower_arm_of_unresolved_adjacent_pair_still_succeeds(
        self, evolution_service, skill_repo, ab_test_repo, project_id
    ):
        """PIN #2: no refusal was added for unresolved-pair members.
        The pair is NOT resolved; correcting the lower arm still works."""
        lower, _upper, group = _build_pair(
            skill_repo, ab_test_repo, project_id, "unresolved", [1, 2]
        )
        assert ab_test_repo.get_by_group(group).resolved_at is None

        script = _edit_script(
            "content for unresolved", "content for unresolved, fixed"
        )
        with patch.object(
            evolution_service, "_call_llm", AsyncMock(return_value=script)
        ):
            result = await evolution_service.evolve_skill(
                lower.id, "FIX", "repair", corrective=True,
            )
        assert result["skipped"] is False
        assert result["new_skill_id"]

    @pytest.mark.asyncio
    async def test_corrective_path_creates_zero_skill_ab_tests_rows(
        self, evolution_service, skill_repo, project_id
    ):
        """PIN #3: no pair-linking — the corrective creates NO new
        ``skill_ab_tests`` row (count before == count after)."""
        from daemon.repositories.skill.models import SkillABTest

        lower = _seed_legacy_skill(
            skill_repo, project_id, "no-pairlink", generation=1,
            status="ab_testing", is_active=True,
        )
        upper = _seed_legacy_skill(
            skill_repo, project_id, "no-pairlink", generation=2,
            status="ab_testing", is_active=True,
        )
        group = str(uuid.uuid4())
        for row in (lower, upper):
            skill_repo.update(
                row.id, ab_test_group=group, status="ab_testing"
            )
        # NOTE: the pair row IS created (the call below is live, not a
        # comment placeholder): the corrective's membership pre-check
        # requires a PERSISTED ``skill_ab_tests`` row naming BOTH
        # variants — without it the path under test returns the
        # ``ab_test_group column desync`` skip and NOTHING is
        # exercised. What this test counts is that the corrective adds
        # NO SECOND pair row (count before == count after).
        from daemon.repositories.skill.repository import SkillABTestRepository

        ab_repo = SkillABTestRepository(skill_repo.engine)
        ab_repo.create_ab_test(group, lower.id, upper.id)

        def _ab_count() -> int:
            with Session(skill_repo.engine) as session:
                return len(list(session.exec(select(SkillABTest))))

        before = _ab_count()
        script = _edit_script(
            "content for no-pairlink", "content for no-pairlink, fixed"
        )
        with patch.object(
            evolution_service, "_call_llm", AsyncMock(return_value=script)
        ):
            result = await evolution_service.evolve_skill(
                lower.id, "FIX", "repair", corrective=True,
            )
        assert result["skipped"] is False
        assert _ab_count() == before, (
            "the corrective must NOT create a new skill_ab_tests row"
        )

    @pytest.mark.asyncio
    async def test_corrective_child_still_inherits_auto_load_false(
        self, evolution_service, skill_repo, ab_test_repo, project_id
    ):
        """PIN #4: ``auto_load`` was NOT touched. The corrected child
        keeps the model default (False) while the gen-0 ancestor keeps
        True — the KNOWN RESIDUAL (report it, do not fix it here)."""
        ancestor = _seed_legacy_skill(
            skill_repo, project_id, "autoload", generation=0,
            auto_load=True, status="ab_testing", is_active=True,
        )
        upper = _seed_legacy_skill(
            skill_repo, project_id, "autoload", generation=1,
            status="ab_testing", is_active=True,
        )
        group = str(uuid.uuid4())
        for row in (ancestor, upper):
            skill_repo.update(
                row.id, ab_test_group=group, status="ab_testing"
            )
        ab_test_repo.create_ab_test(group, ancestor.id, upper.id)

        script = _edit_script(
            "content for autoload", "content for autoload, fixed"
        )
        with patch.object(
            evolution_service, "_call_llm", AsyncMock(return_value=script)
        ):
            result = await evolution_service.evolve_skill(
                ancestor.id, "FIX", "repair", corrective=True,
            )
        child = skill_repo.get(result["new_skill_id"])
        assert child.auto_load is False
        assert skill_repo.get(ancestor.id).auto_load is True


# =============================================================================
# T12 — the tool envelope carries the typed reason as DATA
# =============================================================================


class TestToolEnvelope:
    @pytest.mark.asyncio
    async def test_tool_envelope_surfaces_typed_generation_allocation_reason(
        self,
    ):
        """The ``skill_evolve`` TOOL must render the typed refusal as
        STRUCTURED JSON carrying ``reason`` — never the flattened
        ``ERROR: ... failed: ...`` prose."""
        from daemon.services.skill_job_dispatcher import (
            SkillGenerationAllocationExhausted,
        )
        from daemon.tools.skill_evolution_tools import (
            create_skill_evolution_tools,
        )

        service = MagicMock()
        service.evolve_skill = AsyncMock(
            side_effect=SkillGenerationAllocationExhausted(
                "refused: slot exhausted",
                project_id="proj-1",
                name="demo",
                attempts=2,
            )
        )
        manager = MagicMock()
        manager.is_skill_evolution_lane_enabled = MagicMock(
            return_value=True
        )
        manager._skill_evolution_service = service
        tools = {
            t.name: t for t in create_skill_evolution_tools(manager, "inst")
        }

        raw = await tools["skill_evolve"].ainvoke({
            "skill_id": "skill-1",
            "evolution_type": "FIX",
            "direction": "repair",
            "corrective": True,
        })

        assert not raw.startswith("ERROR:"), (
            "the typed refusal must not be flattened into a prose ERROR"
        )
        decoded = json.loads(raw)
        assert decoded["ok"] is False
        assert decoded["reason"] == "generation_allocation_exhausted"
        assert decoded["attempts"] == 2
        assert decoded["project_id"] == "proj-1"
        assert decoded["name"] == "demo"

    @pytest.mark.asyncio
    async def test_tool_envelope_surfaces_generation_helper_missing_reason(
        self,
    ):
        """W2 — ``SkillGenerationHelperMissing`` renders as STRUCTURED
        JSON carrying ``reason == "generation_helper_missing"`` as
        DATA, ahead of the generic ``except Exception`` prose path."""
        from daemon.services.skill_job_dispatcher import (
            SkillGenerationHelperMissing,
        )
        from daemon.tools.skill_evolution_tools import (
            create_skill_evolution_tools,
        )

        service = MagicMock()
        service.evolve_skill = AsyncMock(
            side_effect=SkillGenerationHelperMissing(
                "SkillRepository does not expose next_generation() — "
                "refusing to allocate. Fail-closed.",
                project_id="proj-2",
                name="typed",
            )
        )
        manager = MagicMock()
        manager.is_skill_evolution_lane_enabled = MagicMock(
            return_value=True
        )
        manager._skill_evolution_service = service
        tools = {
            t.name: t for t in create_skill_evolution_tools(manager, "inst")
        }

        raw = await tools["skill_evolve"].ainvoke({
            "skill_id": "skill-2",
            "evolution_type": "FIX",
            "direction": "repair",
            "corrective": True,
        })

        assert not raw.startswith("ERROR:"), (
            "the typed refusal must not be flattened into a prose ERROR"
        )
        decoded = json.loads(raw)
        assert decoded["ok"] is False
        assert decoded["reason"] == "generation_helper_missing"
        assert decoded["project_id"] == "proj-2"
        assert decoded["name"] == "typed"
        assert "next_generation" in decoded["error"]
