"""D7-B: paused slot accounting in start_job_atomic_with_lock."""

import uuid
from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine, text
from sqlmodel import SQLModel

from daemon.repositories.job_queue.models import AdmissionState, JobItem, JobLock
from daemon.repositories.job_queue.repository import JobRepository
from daemon.repositories.task.models import TaskStatus, TaskType


def _create_engine(tmp_path, name):
    db_path = tmp_path / name
    eng = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(eng)
    return eng


def _insert_instance(eng, instance_id, status):
    now = datetime.now(timezone.utc).isoformat()
    with eng.begin() as conn:
        conn.execute(text(
            """
            INSERT INTO instances
                (instance_id, agent_id, agent_dir, status, project_id,
                 created_at, updated_at, version)
            VALUES
                (:instance_id, 'developer', 'agents/developer', :status,
                 'p1', :created_at, :updated_at, 1)
            """), {"instance_id": instance_id, "status": status,
                   "created_at": now, "updated_at": now})


def _insert_queue(eng, queue_id, concurrency_limit=1):
    now = datetime.now(timezone.utc).isoformat()
    with eng.begin() as conn:
        conn.execute(text(
            """
            INSERT INTO job_queues
                (queue_id, project_id, queue_name, queue_name_lower,
                 queue_type, concurrency_limit, is_system, is_paused,
                 description, created_at, updated_at)
            VALUES
                (:queue_id, 'p1', :queue_id, :ql, 'fifo', :cl, 0, 0,
                 NULL, :created_at, :updated_at)
            """), {"queue_id": queue_id, "ql": queue_id.lower(),
                   "cl": concurrency_limit, "created_at": now, "updated_at": now})


def _insert_job_item(eng, job_id, instance_id, queue_id, admission_state):
    now = datetime.now(timezone.utc).isoformat()
    with eng.begin() as conn:
        conn.execute(text(
            """
            INSERT INTO job_queue_items
                (job_id, agent_id, agent_dir, message, source,
                 project_id, queue_id, priority, admission_state,
                 created_at, instance_id, job_type, retry_count, metadata)
            VALUES
                (:job_id, 'developer', 'agents/developer', 'test', 'api',
                 'p1', :queue_id, 0, :admission_state,
                 :created_at, :instance_id, 'message', 0, '{}')
            """), {"job_id": job_id, "queue_id": queue_id,
                   "admission_state": admission_state, "created_at": now,
                   "instance_id": instance_id})


def _insert_lock(eng, job_id, instance_id, queue_id, slot=0):
    now = datetime.now(timezone.utc).isoformat()
    with eng.begin() as conn:
        conn.execute(text(
            """
            INSERT INTO job_locks
                (lock_id, project_id, queue_id, job_id, instance_id,
                 lock_slot, acquired_at)
            VALUES
                (:lock_id, 'p1', :queue_id, :job_id, :instance_id,
                 :slot, :now)
            """), {"lock_id": str(uuid.uuid4()), "queue_id": queue_id,
                   "job_id": job_id, "instance_id": instance_id,
                   "slot": slot, "now": now})


def _insert_task(eng, work_id, instance_id, status):
    now = datetime.now(timezone.utc).isoformat()
    with eng.begin() as conn:
        conn.execute(text(
            """
            INSERT INTO task (task_type, instance_id, message_id, status,
                              retry_count, created_at, cancel_requested,
                              retry_scheduled, work_id, is_deferred,
                              is_background)
            VALUES (:task_type, :instance_id, :message_id, :status,
                    :retry_count, :created_at, :cancel_requested,
                    :retry_scheduled, :work_id, :is_deferred,
                    :is_background)
            """), {
            "task_type": TaskType.PROCESS_MESSAGE.value,
            "instance_id": instance_id,
            "message_id": str(uuid.uuid4()),
            "status": status,
            "retry_count": 0,
            "created_at": now,
            "cancel_requested": False,
            "retry_scheduled": False,
            "work_id": work_id,
            "is_deferred": False,
            "is_background": False,
        })


def test_paused_task_holder_allows_second_job(tmp_path):
    eng = _create_engine(tmp_path, "paused_task.db")
    qid = "q1"
    _insert_queue(eng, qid, concurrency_limit=1)
    holder_instance = "inst-holder"
    holder_job = "job-holder"
    _insert_instance(eng, holder_instance, "running")
    _insert_job_item(eng, holder_job, holder_instance, qid, AdmissionState.ACTIVE.value)
    _insert_lock(eng, holder_job, holder_instance, qid, slot=0)
    _insert_task(eng, holder_job, holder_instance, TaskStatus.PAUSED.value)

    # new job
    new_instance = "inst-new"
    new_job = "job-new"
    _insert_instance(eng, new_instance, "running")
    _insert_job_item(eng, new_job, new_instance, qid, AdmissionState.QUEUED.value)

    repo = JobRepository(engine=eng)
    job, acquired = repo.start_job_atomic_with_lock(
        new_job, new_instance, "p1", qid, 1
    )
    assert acquired is True
    assert job is not None
    assert job.job_id == new_job


def test_running_holder_blocks_second_job(tmp_path):
    eng = _create_engine(tmp_path, "running_holder.db")
    qid = "q1"
    _insert_queue(eng, qid, concurrency_limit=1)
    holder_instance = "inst-holder"
    holder_job = "job-holder"
    _insert_instance(eng, holder_instance, "running")
    _insert_job_item(eng, holder_job, holder_instance, qid, AdmissionState.ACTIVE.value)
    _insert_lock(eng, holder_job, holder_instance, qid, slot=0)
    _insert_task(eng, holder_job, holder_instance, TaskStatus.RUNNING.value)

    new_instance = "inst-new"
    new_job = "job-new"
    _insert_instance(eng, new_instance, "running")
    _insert_job_item(eng, new_job, new_instance, qid, AdmissionState.QUEUED.value)

    repo = JobRepository(engine=eng)
    job, acquired = repo.start_job_atomic_with_lock(
        new_job, new_instance, "p1", qid, 1
    )
    assert acquired is False
    assert job is None


def test_paused_instance_holder_allows_second_job(tmp_path):
    eng = _create_engine(tmp_path, "paused_instance.db")
    qid = "q1"
    _insert_queue(eng, qid, concurrency_limit=1)
    holder_instance = "inst-holder"
    holder_job = "job-holder"
    _insert_instance(eng, holder_instance, "paused")
    _insert_job_item(eng, holder_job, holder_instance, qid, AdmissionState.ACTIVE.value)
    _insert_lock(eng, holder_job, holder_instance, qid, slot=0)

    new_instance = "inst-new"
    new_job = "job-new"
    _insert_instance(eng, new_instance, "running")
    _insert_job_item(eng, new_job, new_instance, qid, AdmissionState.QUEUED.value)

    repo = JobRepository(engine=eng)
    job, acquired = repo.start_job_atomic_with_lock(
        new_job, new_instance, "p1", qid, 1
    )
    assert acquired is True
    assert job is not None


def test_sparse_slot_capacity_third_not_acquired(tmp_path):
    eng = _create_engine(tmp_path, "sparse.db")
    qid = "q1"
    _insert_queue(eng, qid, concurrency_limit=1)
    holder_instance = "inst-holder"
    holder_job = "job-holder"
    _insert_instance(eng, holder_instance, "running")
    _insert_job_item(eng, holder_job, holder_instance, qid, AdmissionState.ACTIVE.value)
    _insert_lock(eng, holder_job, holder_instance, qid, slot=0)
    _insert_task(eng, holder_job, holder_instance, TaskStatus.PAUSED.value)

    # second job admitted while holder paused
    second_instance = "inst-second"
    second_job = "job-second"
    _insert_instance(eng, second_instance, "running")
    _insert_job_item(eng, second_job, second_instance, qid, AdmissionState.QUEUED.value)

    repo = JobRepository(engine=eng)
    job2, acquired2 = repo.start_job_atomic_with_lock(
        second_job, second_instance, "p1", qid, 1
    )
    assert acquired2 is True

    # holder resumes (no longer paused)
    with eng.begin() as conn:
        conn.execute(text("UPDATE instances SET status='running' WHERE instance_id=:i"),
                     {"i": holder_instance})
        conn.execute(text("UPDATE task SET status='running' WHERE work_id=:w"),
                     {"w": holder_job})

    # third job should NOT be acquired
    third_instance = "inst-third"
    third_job = "job-third"
    _insert_instance(eng, third_instance, "running")
    _insert_job_item(eng, third_job, third_instance, qid, AdmissionState.QUEUED.value)

    job3, acquired3 = repo.start_job_atomic_with_lock(
        third_job, third_instance, "p1", qid, 1
    )
    assert acquired3 is False
    assert job3 is None


def _count_non_paused_holders(eng, queue_id):
    with eng.begin() as conn:
        rows = conn.execute(text(
            "SELECT job_id, instance_id FROM job_locks "
            "WHERE project_id = 'p1' AND queue_id = :q"
        ), {"q": queue_id}).fetchall()
    counting = 0
    for job_id, instance_id in rows:
        paused = False
        if instance_id:
            with eng.begin() as conn:
                row = conn.execute(
                    text("SELECT status FROM instances WHERE instance_id=:i"),
                    {"i": instance_id},
                ).first()
            paused = row is not None and row[0] == "paused"
        if (not paused) and job_id:
            with eng.begin() as conn:
                row = conn.execute(text(
                    "SELECT 1 FROM task WHERE work_id=:w AND status='paused' LIMIT 1"
                ), {"w": job_id}).first()
            paused = row is not None
        if not paused:
            counting += 1
    return counting


def test_resumed_holder_may_exceed_the_concurrency_limit(tmp_path):
    eng = _create_engine(tmp_path, "resume_bound.db")
    qid = "q1"
    limit = 1
    _insert_queue(eng, qid, concurrency_limit=limit)

    holder_instance = "inst-holder"
    holder_job = "job-holder"
    _insert_instance(eng, holder_instance, "running")
    _insert_job_item(eng, holder_job, holder_instance, qid, AdmissionState.ACTIVE.value)
    _insert_lock(eng, holder_job, holder_instance, qid, slot=0)
    _insert_task(eng, holder_job, holder_instance, TaskStatus.PAUSED.value)

    second_instance = "inst-second"
    second_job = "job-second"
    _insert_instance(eng, second_instance, "running")
    _insert_job_item(eng, second_job, second_instance, qid, AdmissionState.QUEUED.value)

    repo = JobRepository(engine=eng)
    job2, acquired2 = repo.start_job_atomic_with_lock(
        second_job, second_instance, "p1", qid, limit
    )
    assert acquired2 is True
    assert job2 is not None

    with eng.begin() as conn:
        conn.execute(text("UPDATE instances SET status='running' WHERE instance_id=:i"),
                     {"i": holder_instance})
        conn.execute(text("UPDATE task SET status='running' WHERE work_id=:w"),
                     {"w": holder_job})

    assert _count_non_paused_holders(eng, qid) == limit + 1

    with eng.begin() as conn:
        row_count = conn.execute(text(
            "SELECT COUNT(*) FROM job_locks WHERE project_id='p1' AND queue_id=:q"
        ), {"q": qid}).fetchone()[0]
    assert row_count == limit + 1

    third_instance = "inst-third"
    third_job = "job-third"
    _insert_instance(eng, third_instance, "running")
    _insert_job_item(eng, third_job, third_instance, qid, AdmissionState.QUEUED.value)
    job3, acquired3 = repo.start_job_atomic_with_lock(
        third_job, third_instance, "p1", qid, limit
    )
    assert acquired3 is False
    assert job3 is None


def test_job_lock_docstring_states_the_d7_b_truth():
    doc = JobLock.__doc__ or ""
    flat = " ".join(doc.split())
    assert "at most concurrency_limit rows can exist per queue" not in flat
    assert "concurrency_limit + R" in flat
    assert "_resume_cascade_db_sync" in flat
