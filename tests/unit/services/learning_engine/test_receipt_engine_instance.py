"""G4.6 — the engine run's ``instance_id``.

The engine is a SERVICE-LEVEL poller: ``JobSpec`` carries no
instance/project/owner field, so NO production caller can supply an
instance id today (R4.8 is real). The column exists so the value is
RECORDED the moment a binding exists, and so the drop pattern this
column exists to detect cannot recur: ``daemon/services/
tool_usage_observation.py`` has NO instance parameter even though the
value is live at its fan-out site.

WHAT IS PROVEN HERE (and what is NOT):

* the model carries ONE nullable ``instance_id`` TEXT column;
* the writer's INPUT carries it (``TerminalStamp.instance_id``) — so
  the writer's signature, not just its behaviour, refuses to drop it;
* an engine run executed WITH an instance writes a NON-NULL
  ``instance_id`` onto the row (functional, on the VALUE);
* the PRODUCTION caller leaves it unset — the binding is P5's.

DISCLOSED LIMIT (labelled, not hidden): in this fixture the INSTANCE
is supplied by the test, not by a production caller. In production the
column is NULL until P5 binds a run to an instance.

Fence discipline: throwaway in-memory SQLite engine only. No daemon
boot, no live store, no network.
"""

from __future__ import annotations

import inspect
import re
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool
from sqlmodel import SQLModel, Session, select

from daemon.repositories.engine.models import EngineRun
from daemon.repositories.engine.repository import EngineRepository
from daemon.services.engine.registry import EngineRegistry
from daemon.services.engine.spec import (
    IntervalTrigger,
    JobSpec,
    ServiceMeta,
)
from daemon.services.engine.state import TerminalStamp, now_iso, stamp_terminal

REPO_ROOT = Path(__file__).resolve().parents[4]
EXECUTION_PY = REPO_ROOT / "daemon" / "services" / "engine" / "execution.py"
#: The lane base — Phase 4's diff is measured against it (G4.13).
LANE_BASE = "856e9944f"


def _engine():
    from sqlmodel.pool import StaticPool as _StaticPool

    engine = create_engine(
        "sqlite://",
        poolclass=_StaticPool,
        connect_args={"check_same_thread": False},
    )
    SQLModel.metadata.create_all(engine)
    return engine


def _meta(**overrides):
    base = dict(
        service_tag="orphan-watcher-sweep",
        category="reconciler",
        service_name="Orphan Watcher Sweep",
        module_info="daemon.services.orphan_watcher_sweep",
        description="Reconcile orphaned watcher rows.",
    )
    base.update(overrides)
    return ServiceMeta(**base)


def _spec(**overrides):
    base = dict(
        id="orphan-watcher",
        meta=_meta(),
        trigger=IntervalTrigger(seconds=90),
        max_runtime_s=60.0,
        timeout_policy="cancel",
        concurrency_class="DB_OFFLOAD",
        priority=5,
        retry_max=2,
        retry_backoff_base_s=1.0,
        retry_backoff_cap_s=4.0,
    )
    base.update(overrides)
    return JobSpec(**base)


def _run_rows(repo: EngineRepository, job_id: str) -> list[EngineRun]:
    with Session(repo.engine) as s:
        return list(
            s.exec(select(EngineRun).where(EngineRun.job_id == job_id)).all()
        )


# ── the model ─────────────────────────────────────────────────────────


def test_the_model_carries_the_instance_id_column() -> None:
    """MUTATION (drop the model field): the set differs ⇒ red."""
    names = [c.name for c in EngineRun.__table__.columns]
    assert "instance_id" in names


def test_the_model_column_is_nullable_text() -> None:
    """MUTATION (make it NOT NULL / VARCHAR): the map differs ⇒ red."""
    from sqlalchemy import Text

    column = EngineRun.__table__.columns["instance_id"]
    assert column.nullable is True
    assert isinstance(column.type, Text)


def test_the_model_column_count_is_fourteen() -> None:
    """MUTATION (add or drop a column): the count differs ⇒ red."""
    assert len(EngineRun.__table__.columns) == 14


# ── the writer's input ────────────────────────────────────────────────


def test_the_terminal_stamp_carries_the_instance_id() -> None:
    """MUTATION (drop the dataclass field): the parameter is missing ⇒ red.

    The writer's SIGNATURE carries the value — that is the point of
    the column: a writer that cannot name an instance cannot drop it.
    """
    parameters = inspect.signature(TerminalStamp).parameters
    assert "instance_id" in parameters
    assert parameters["instance_id"].default is None


def test_the_terminal_stamp_defaults_to_none() -> None:
    """MUTATION (make the field mandatory): the assertion fails ⇒ red."""
    stamp = TerminalStamp(
        job_id="j",
        service_tag=None,
        started_at=now_iso(),
        finished_at=now_iso(),
        outcome="SUCCEEDED",
    )
    assert stamp.instance_id is None


# ── the functional leg ────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_an_engine_run_executed_with_an_instance_records_it() -> None:
    """G4.6 — the VALUE lands on the row (functional).

    MUTATION (drop the value at the writer): the equality fails ⇒ red.
    """
    eng = _engine()
    repo = EngineRepository(eng)
    reg = EngineRegistry(repo)
    await reg.aregister(_spec())
    job = repo.get_job("orphan-watcher")
    assert job is not None

    stamp = TerminalStamp(
        job_id="orphan-watcher",
        service_tag="orphan-watcher-sweep",
        started_at=now_iso(),
        finished_at=now_iso(),
        outcome="SUCCEEDED",
        skip_reason=None,
        duration_seconds=0.1,
        attempt=1,
        consecutive_skips=0,
        instance_id="inst-engine-1",
    )
    await __import__("asyncio").to_thread(stamp_terminal, repo, stamp)

    rows = _run_rows(repo, "orphan-watcher")
    assert len(rows) == 1
    assert rows[0].instance_id == "inst-engine-1"


@pytest.mark.asyncio
async def test_a_run_without_an_instance_records_null() -> None:
    """MUTATION (invent a value): the assertion fails ⇒ red."""
    eng = _engine()
    repo = EngineRepository(eng)
    reg = EngineRegistry(repo)
    await reg.aregister(_spec())

    stamp = TerminalStamp(
        job_id="orphan-watcher",
        service_tag="orphan-watcher-sweep",
        started_at=now_iso(),
        finished_at=now_iso(),
        outcome="SUCCEEDED",
        attempt=1,
    )
    await __import__("asyncio").to_thread(stamp_terminal, repo, stamp)

    rows = _run_rows(repo, "orphan-watcher")
    assert len(rows) == 1
    assert rows[0].instance_id is None


# ── the production caller (the labelled limit) ────────────────────────


def test_the_production_caller_reads_the_instance_from_the_spec() -> None:
    """T4.4 (amended) — the instance enters scope ON THE JOB'S SPEC.

    The spec → ``TerminalStamp`` → ``EngineRun`` path is never
    resolved-then-dropped (D4.10): the ONLY ``TerminalStamp(...)``
    construction site in the engine tree reads the value OFF THE SPEC.
    The spec field is P5's deliverable (D5.4a / T5.3) and is NOT
    landed, so the value is None today — P4 consumes the field and
    does NOT invent it.

    MUTATION (resolve the instance elsewhere / drop it): red.
    """
    source = EXECUTION_PY.read_text(encoding="utf-8")
    match = re.search(r"stamp\s*=\s*TerminalStamp\((.*?)\n\s*\)", source, re.DOTALL)
    assert match, "the execution seam must build a TerminalStamp"
    # The COMMENT lines are stripped first — the seam explains WHY the
    # value is absent, and that prose must not be mistaken for an
    # argument.
    code = "\n".join(
        line
        for line in match.group(1).splitlines()
        if not line.lstrip().startswith("#")
    )
    assert 'instance_id=getattr(spec, "instance_id", None)' in code


def test_the_spec_module_is_untouched_in_this_phase() -> None:
    """P5 owns the spec's instance-carrying field — P4 does NOT add it.

    MUTATION (add a spec field): the assertion fails ⇒ red.
    """
    spec_source = (
        REPO_ROOT / "daemon" / "services" / "engine" / "spec.py"
    ).read_text(encoding="utf-8")
    assert "instance_id" not in spec_source


def test_the_engine_core_footprint_is_exactly_the_declared_list() -> None:
    """G4.13 — the engine-core footprint is a CLOSED list.

    Phase 4 touches ``daemon/services/engine/`` in EXACTLY TWO files:
    ``state.py`` and ``execution.py``. ``daemon/repositories/engine/
    models.py`` is OUTSIDE that tree. An undeclared engine-core hunk —
    INCLUDING A COMMENT-ONLY HUNK — is a Phase 4 defect.

    MUTATION (touch a third engine-core file): the set differs ⇒ red.
    """
    import subprocess

    base = LANE_BASE
    out = subprocess.run(
        [
            "git",
            "diff",
            "--name-only",
            base,
            "--",
            "daemon/services/engine/",
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    touched = {line.strip() for line in out.splitlines() if line.strip()}
    assert touched == {
        "daemon/services/engine/state.py",
        "daemon/services/engine/execution.py",
    }, touched
