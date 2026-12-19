"""Unit tests for the Step-2 one-active-generation guard.

Covers :class:`ActiveSkillConflictError` on the insert / update / resolve
paths of the skill store.
"""

from __future__ import annotations

import uuid

import pytest
from sqlmodel import Session, select

from daemon.repositories.skill.models import Skill, SkillABTest
from daemon.repositories.skill.repository import (
    ActiveSkillConflictError,
    SkillABTestRepository,
    SkillRepository,
)


def _mk(repo, project_id, name, *, status="active", is_active=True,
        generation=None, content="body", version=None):
    if version is not None:
        content = f"version: {version}\n{content}"
    if generation is None:
        with Session(repo.engine) as s:
            existing = list(s.exec(
                select(Skill).where(
                    Skill.project_id == project_id, Skill.name == name)))
        generation = len(existing)
    with Session(repo.engine) as s:
        skill = Skill(
            name=name, description="d", content=content,
            project_id=project_id, lineage_origin="imported",
            generation=generation, status=status, is_active=is_active,
            created_at="2026-01-01T00:00:00+00:00",
            updated_at="2026-01-01T00:00:00+00:00",
        )
        s.add(skill)
        s.commit()
        s.refresh(skill)
        return skill


def test_create_second_active_raises_and_names_both_rows(skill_repo, project_id):
    first = _mk(skill_repo, project_id, "conflict-skill", version="1.0.0")
    with pytest.raises(ActiveSkillConflictError) as exc:
        skill_repo.create(
            name="conflict-skill", description="d", content="version: 2.0.0\nbody",
            project_id=project_id, lineage_origin="imported", generation=1,
            status="active", is_active=True,
        )
    msg = str(exc.value)
    # The persisted incumbent(s) are named with the identity triple ...
    assert first.id in msg
    assert "version=1.0.0" in msg
    assert f"gen={first.generation}" in msg
    # ... AND the incoming (not-yet-persisted) row echoes its own
    # version (from the content front-matter) + generation, saying
    # explicitly that it has no id yet.
    assert "version=2.0.0" in msg
    assert "gen=1" in msg
    assert "not yet persisted" in msg
    assert "no id" in msg
    # ``conflicts`` stays the PERSISTED rows only (the challenger has no id).
    assert [row["id"] for row in exc.value.conflicts] == [first.id]
    assert exc.value.conflict_ids == [first.id]


def test_update_promote_to_active_conflicts(skill_repo, project_id):
    first = _mk(skill_repo, project_id, "upd-skill", version="1.0.0")
    second = _mk(skill_repo, project_id, "upd-skill", status="inactive",
                 is_active=False, version="2.0.0")
    with pytest.raises(ActiveSkillConflictError) as exc:
        skill_repo.update(second.id, status="active", is_active=True)
    msg = str(exc.value)
    assert first.id in msg
    assert "version=1.0.0" in msg


def test_update_different_project_allowed(skill_repo, project_id, other_project_id):
    _mk(skill_repo, project_id, "cross-skill", version="1.0.0")
    second = _mk(skill_repo, other_project_id, "cross-skill",
                 status="inactive", is_active=False, version="2.0.0")
    # Different project scope -> no conflict.
    updated = skill_repo.update(second.id, status="active", is_active=True)
    assert updated is not None
    assert updated.is_active is True


def test_ab_testing_arms_not_blocked(skill_repo, project_id):
    # Two ab_testing arms with is_active=True coexist (bounded transition).
    a = _mk(skill_repo, project_id, "ab-skill", status="ab_testing",
            is_active=True, version="1.0.0")
    b = _mk(skill_repo, project_id, "ab-skill", status="ab_testing",
            is_active=True, version="2.0.0")
    assert a.is_active and b.is_active


def test_resolve_atomic_conflict_raises_and_rolls_back(
        skill_repo, ab_test_repo, project_id):
    # Pre-existing active row in the same family.
    blocker = _mk(skill_repo, project_id, "resolve-skill", version="1.0.0")
    old = _mk(skill_repo, project_id, "resolve-skill", status="ab_testing",
              is_active=True, version="2.0.0")
    new = _mk(skill_repo, project_id, "resolve-skill", status="ab_testing",
              is_active=True, version="3.0.0")
    group = str(uuid.uuid4())
    for r in (old, new):
        skill_repo.update(r.id, ab_test_group=group) if False else None
    # set ab_test_group via direct session to avoid guard
    with Session(skill_repo.engine) as s:
        for r in (old, new):
            obj = s.get(Skill, r.id)
            obj.ab_test_group = group
            s.add(obj)
        s.commit()
    ab_test_repo.create_ab_test(group, old.id, new.id)

    # Ensure old/new are ab_testing (not active) so blocker is the only active.
    # blocker remains active. Resolve promotes winner (new) to active -> conflict.
    with pytest.raises(ActiveSkillConflictError) as exc:
        ab_test_repo.resolve_atomic(group, new.id, old.id)
    msg = str(exc.value)
    # The incumbent conflicting row is named with the identity triple ...
    assert blocker.id in msg
    assert "version=1.0.0" in msg
    # ... AND the winner being promoted is named too (id + version + gen).
    assert new.id in msg
    assert "version=3.0.0" in msg
    assert f"gen={new.generation}" in msg
    assert "Winner being promoted" in msg
    # ``conflicts`` carries BOTH sides, tagged by role, winner included.
    by_id = {row["id"]: row for row in exc.value.conflicts}
    assert set(by_id) == {blocker.id, new.id}
    assert by_id[blocker.id]["role"] == "incumbent"
    assert by_id[new.id]["role"] == "winner"
    assert by_id[new.id]["version"] == "3.0.0"
    assert by_id[new.id]["generation"] == new.generation
    assert set(exc.value.conflict_ids) == {blocker.id, new.id}

    # Rollback: pair unresolved, loser untouched.
    pair = ab_test_repo.get_by_group(group)
    assert pair.resolved_at is None
    assert skill_repo.get(old.id).status == "ab_testing"
    assert skill_repo.get(old.id).is_active is True


def test_resolve_atomic_extra_deactivate_foreign_refused(
        skill_repo, ab_test_repo, project_id, other_project_id):
    # Winner family
    old = _mk(skill_repo, project_id, "extra-skill", status="ab_testing",
              is_active=True, version="1.0.0")
    new = _mk(skill_repo, project_id, "extra-skill", status="ab_testing",
              is_active=True, version="2.0.0")
    # Foreign row in a different family/project
    foreign = _mk(skill_repo, other_project_id, "foreign-skill",
                  status="active", is_active=True, version="9.0.0")
    group = str(uuid.uuid4())
    with Session(skill_repo.engine) as s:
        for r in (old, new):
            obj = s.get(Skill, r.id)
            obj.ab_test_group = group
            s.add(obj)
        s.commit()
    ab_test_repo.create_ab_test(group, old.id, new.id)

    with pytest.raises(ActiveSkillConflictError) as exc:
        ab_test_repo.resolve_atomic(
            group, new.id, old.id, extra_deactivate_ids=[foreign.id])
    msg = str(exc.value)
    assert foreign.id in msg
    # Rollback: pair unresolved, rows untouched.
    pair = ab_test_repo.get_by_group(group)
    assert pair.resolved_at is None
    assert skill_repo.get(old.id).status == "ab_testing"
    assert skill_repo.get(foreign.id).status == "active"
    assert skill_repo.get(foreign.id).is_active is True


def test_resolve_atomic_extra_deactivate_valid_family(
        skill_repo, ab_test_repo, project_id):
    """The CORRECTIVE shape: the winner is a corrected copy OUTSIDE the
    pair, the loser is the defective arm, and the extra id is the pair's
    OTHER arm (the stale control). All three rows share the family.
    """
    defective = _mk(skill_repo, project_id, "extra2-skill",
                    status="ab_testing", is_active=True, version="1.0.0")
    stale_control = _mk(skill_repo, project_id, "extra2-skill",
                        status="ab_testing", is_active=True, version="2.0.0")
    corrected = _mk(skill_repo, project_id, "extra2-skill", status="inactive",
                    is_active=False, version="3.0.0")
    group = str(uuid.uuid4())
    with Session(skill_repo.engine) as s:
        for r in (defective, stale_control):
            obj = s.get(Skill, r.id)
            obj.ab_test_group = group
            s.add(obj)
        s.commit()
    ab_test_repo.create_ab_test(group, defective.id, stale_control.id)

    assert ab_test_repo.resolve_atomic(
        group, corrected.id, defective.id,
        extra_deactivate_ids=[stale_control.id]) is True
    # The stale control (the pair's other arm) is retired ...
    assert skill_repo.get(stale_control.id).status == "inactive"
    assert skill_repo.get(stale_control.id).is_active is False
    # ... the corrected copy is the sole serving head ...
    winner = skill_repo.get(corrected.id)
    assert winner.status == "active" and winner.is_active is True
    assert winner.ab_test_group is None
    # ... and the defective arm is retired.
    loser = skill_repo.get(defective.id)
    assert loser.status == "inactive" and loser.is_active is False


def test_resolve_atomic_plain_resolve_promotes_the_winner(
        skill_repo, ab_test_repo, project_id):
    """A plain (no extras) resolve promotes the winner and retires the
    loser — the happy path stays intact under the guard.
    """
    old = _mk(skill_repo, project_id, "clean-skill", status="ab_testing",
              is_active=True, version="1.0.0")
    new = _mk(skill_repo, project_id, "clean-skill", status="ab_testing",
              is_active=True, version="2.0.0")
    group = str(uuid.uuid4())
    with Session(skill_repo.engine) as s:
        for r in (old, new):
            obj = s.get(Skill, r.id)
            obj.ab_test_group = group
            s.add(obj)
        s.commit()
    ab_test_repo.create_ab_test(group, old.id, new.id)
    assert ab_test_repo.resolve_atomic(group, new.id, old.id) is True
    winner = skill_repo.get(new.id)
    assert winner.status == "active" and winner.is_active is True
    assert winner.ab_test_group is None
    loser = skill_repo.get(old.id)
    assert loser.status == "inactive" and loser.is_active is False


def test_resolve_atomic_extra_deactivate_non_arm_refused(
        skill_repo, ab_test_repo, project_id):
    """W-1: an extra id that is neither a pair arm nor the sanctioned
    corrective sibling is REFUSED (no arbitrary row may be retired
    through this path).
    """
    old = _mk(skill_repo, project_id, "arm-skill", status="ab_testing",
              is_active=True, version="1.0.0")
    new = _mk(skill_repo, project_id, "arm-skill", status="ab_testing",
              is_active=True, version="2.0.0")
    # Same family, but NOT an arm of the pair.
    bystander = _mk(skill_repo, project_id, "arm-skill", status="inactive",
                    is_active=False, version="0.5.0")
    group = str(uuid.uuid4())
    with Session(skill_repo.engine) as s:
        for r in (old, new):
            obj = s.get(Skill, r.id)
            obj.ab_test_group = group
            s.add(obj)
        s.commit()
    ab_test_repo.create_ab_test(group, old.id, new.id)

    with pytest.raises(ActiveSkillConflictError) as exc:
        ab_test_repo.resolve_atomic(
            group, new.id, old.id, extra_deactivate_ids=[bystander.id])
    assert bystander.id in str(exc.value)
    # Rollback: pair unresolved, rows untouched.
    pair = ab_test_repo.get_by_group(group)
    assert pair.resolved_at is None
    assert skill_repo.get(bystander.id).status == "inactive"
    assert skill_repo.get(new.id).status == "ab_testing"

def test_the_family_census_is_quiet_on_the_normal_ab_shape(
        skill_repo, project_id, caplog):
    """W-9: a LIVE A/B pair (two ``ab_testing`` arms, no separate head)
    is the NORMAL shape — the census must NOT fire on it. It fired on
    every live pair before, which is noise an operator learns to ignore.
    """
    import logging

    arm_a = _mk(skill_repo, project_id, "quiet-skill", status="ab_testing",
                is_active=True, version="1.0.0")
    arm_b = _mk(skill_repo, project_id, "quiet-skill", status="ab_testing",
                is_active=True, version="2.0.0")
    with caplog.at_level(logging.WARNING,
                         logger="daemon.repositories.skill.repository"):
        skill_repo.list_by_name(project_id, "quiet-skill")
    assert "Skill family census" not in caplog.text
    assert arm_a.id and arm_b.id


def test_the_family_census_fires_on_an_active_head_beside_a_live_pair(
        skill_repo, project_id, caplog):
    """W-9: an active serving head BESIDE a live A/B pair (three servable
    rows) is the shadow-accumulation shape the census exists to surface.
    """
    import logging

    _mk(skill_repo, project_id, "shadow-skill", version="1.0.0")
    _mk(skill_repo, project_id, "shadow-skill", status="ab_testing",
        is_active=True, version="2.0.0")
    _mk(skill_repo, project_id, "shadow-skill", status="ab_testing",
        is_active=True, version="3.0.0")
    with caplog.at_level(logging.WARNING,
                         logger="daemon.repositories.skill.repository"):
        skill_repo.list_by_name(project_id, "shadow-skill")
    assert "Skill family census" in caplog.text
    assert "1 serving head(s) / 3 servable" in caplog.text


def test_the_family_census_fires_on_two_serving_heads(
        skill_repo, project_id, caplog):
    """W-9: two serving heads in one family IS the shape the census
    exists to surface (the Step-2 guard refuses to CREATE it, but
    legacy rows carry it).
    """
    import logging

    _mk(skill_repo, project_id, "loud-skill", version="1.0.0")
    # The second head is seeded at the ORM layer (legacy shape).
    with Session(skill_repo.engine) as s:
        rows = list(s.exec(
            select(Skill).where(
                Skill.project_id == project_id,
                Skill.name == "loud-skill",
            )))
        second = Skill(
            name="loud-skill", description="d", content="version: 2.0.0\nb",
            project_id=project_id, lineage_origin="imported",
            generation=len(rows), status="active", is_active=True,
            created_at="2026-01-01T00:00:00+00:00",
            updated_at="2026-01-01T00:00:00+00:00",
        )
        s.add(second)
        s.commit()
    with caplog.at_level(logging.WARNING,
                         logger="daemon.repositories.skill.repository"):
        skill_repo.list_by_name(project_id, "loud-skill")
    assert "Skill family census" in caplog.text
    assert "2 serving head(s)" in caplog.text
