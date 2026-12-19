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
    assert first.id in msg
    assert "version=1.0.0" in msg
    assert f"gen={first.generation}" in msg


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
    assert blocker.id in msg
    assert "version=1.0.0" in msg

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
    old = _mk(skill_repo, project_id, "extra2-skill", status="ab_testing",
              is_active=True, version="1.0.0")
    new = _mk(skill_repo, project_id, "extra2-skill", status="ab_testing",
              is_active=True, version="2.0.0")
    # A same-family row to be extra-deactivated (e.g. stale control).
    stale = _mk(skill_repo, project_id, "extra2-skill", status="active",
                is_active=True, version="0.5.0")
    group = str(uuid.uuid4())
    with Session(skill_repo.engine) as s:
        for r in (old, new):
            obj = s.get(Skill, r.id)
            obj.ab_test_group = group
            s.add(obj)
        s.commit()
    ab_test_repo.create_ab_test(group, old.id, new.id)

    assert ab_test_repo.resolve_atomic(
        group, new.id, old.id, extra_deactivate_ids=[stale.id]) is True
    assert skill_repo.get(stale.id).status == "inactive"
    assert skill_repo.get(stale.id).is_active is False
    assert skill_repo.get(new.id).status == "active"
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