"""Seam C / C-1 — the tick's step (2): the spool-side candidate pass.

The spool side answers the TORN-pair question (plan §12): a torn pair is
identified by the ABSENCE of a later write given the presence of an
earlier one, and the lane NEVER repairs a torn pair by guessing.

The write sequence post-D1 (plan §12):

    W1 spool INSERT (identity + state='marked' + payload)
    W2 spawn txn (instance row + intent stamp)
    W3 mapping upsert
    W4 enqueue txn (MQ + Task + Event)

so:

    T2  W1+W2, no mapping        ⇒ TORN_INSTANCE_WITHOUT_MAPPING
    T5  spool marked, payload NULL ⇒ TORN_SPOOL_PAYLOAD
    T6  stamp present, no spool row ⇒ TORN_STAMP_WITHOUT_SPOOL

The JOIN is on the STAMP KEY (``inbound:{source_id}:{external_msg_id}``)
— AC-C20: the spool's ``instance_id`` column is a best-effort pointer,
never the join key.

These tests drive the REAL lane functions over a REAL SQLite database.
Fixtures are SHAPE fixtures only (synthetic ids) — the live specimens
``4ae353b5`` / ``375b80f3`` are never referenced.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel

from daemon.repositories.husk_recovery.models import HuskRecoveryLedger
from daemon.repositories.instance.models import Instance
from daemon.repositories.job_queue.models import JobItem
from daemon.repositories.message_queue.models import MessageQueue
from daemon.repositories.source.models import InstanceMapping, ProcessedMessage
from daemon.repositories.task.models import Task
from daemon.services import husk_recovery as lane

_ROOT = Path(__file__).resolve().parents[3]


# ── fixtures ─────────────────────────────────────────────────────────────


@pytest.fixture()
def db_engine():
    """A REAL SQLite database carrying the tables the two passes read."""
    engine = create_engine(
        "sqlite://",
        poolclass=StaticPool,
        connect_args={"check_same_thread": False},
    )
    SQLModel.metadata.create_all(
        engine,
        tables=[
            Instance.__table__,
            InstanceMapping.__table__,
            MessageQueue.__table__,
            ProcessedMessage.__table__,
            Task.__table__,
            JobItem.__table__,
            HuskRecoveryLedger.__table__,
        ],
    )
    with engine.begin() as conn:
        conn.execute(
            text(
                "CREATE TABLE IF NOT EXISTS checkpoints ("
                "thread_id TEXT NOT NULL, checkpoint_ns TEXT NOT NULL DEFAULT '',"
                "checkpoint_id TEXT NOT NULL, parent_checkpoint_id TEXT,"
                "type TEXT, checkpoint BLOB, metadata BLOB, PRIMARY KEY"
                " (thread_id, checkpoint_ns, checkpoint_id))"
            )
        )
    yield engine
    engine.dispose()


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat()


def _add_instance(
    engine,
    instance_id: str,
    *,
    stamp: dict | None = None,
    created_at: datetime | None = None,
    parent_id: str | None = None,
) -> None:
    now = datetime.now(timezone.utc)
    created = created_at or (now - timedelta(days=3))
    metadata = {"dispatch_intent": stamp} if stamp else {}
    with Session(engine) as session:
        session.add(
            Instance(
                instance_id=instance_id,
                agent_id="leader",
                agent_dir="/tmp/agents-ensemble/leader",
                status="idle",
                version=1,
                instance_metadata=metadata,
                created_at=_iso(created),
                updated_at=_iso(now),
                parent_id=parent_id,
            )
        )
        session.commit()


def _add_mapping(engine, instance_id: str, *, source_id="discord-42") -> None:
    with Session(engine) as session:
        session.add(
            InstanceMapping(
                mapping_id=f"map-{instance_id}",
                source_id=source_id,
                external_user_id=f"user-{instance_id}",
                agent_instance_id=instance_id,
                agent_id="leader",
                agent_dir="/tmp/agents-ensemble/leader",
            )
        )
        session.commit()


def _add_spool_row(
    engine,
    *,
    source_id: str = "discord-42",
    external_message_id: str = "ext-42",
    payload: dict | None = None,
    state: str = "marked",
    processed_at: datetime | None = None,
) -> None:
    with Session(engine) as session:
        session.add(
            ProcessedMessage(
                source_id=source_id,
                external_message_id=external_message_id,
                state=state,
                payload=payload,
                processed_at=_iso(
                    processed_at or (datetime.now(timezone.utc) - timedelta(days=3))
                ),
                updated_at=_iso(datetime.now(timezone.utc)),
            )
        )
        session.commit()


class _Manager:
    """The manager surface the delegated legs and the lane's SQL need."""

    def __init__(self, engine) -> None:
        self.engine = engine
        from daemon.repositories.factory import create_instance_repository
        from daemon.repositories.source.repository import (
            SQLModelSourceRepository,
        )

        self._instance_repository = create_instance_repository(
            engine=engine, create_tables=False
        )
        self._source_repository = SQLModelSourceRepository(engine=engine)


# ── the stamp-key join (AC-C20) ──────────────────────────────────────────


def test_ac_c20_the_spool_index_is_keyed_by_the_stamp_key(db_engine):
    """The spool index is keyed by ``inbound:{sid}:{eid}`` — the stamp key."""
    _add_spool_row(
        db_engine, source_id="discord-42", external_message_id="ext-42"
    )
    mgr = _Manager(db_engine)
    index, degraded = lane.tick_spool_side(
        mgr, now=datetime.now(timezone.utc)
    )
    assert degraded is False
    assert "inbound:discord-42:ext-42" in index


def test_ac_c20_the_spool_instance_id_column_is_never_the_join_key(db_engine):
    """The spool's ``instance_id`` column is a best-effort pointer.

    A spool row that POINTS at an instance but carries NO stamp key
    (the untouched mapper path) is NEVER a candidate: the index is keyed
    by the stamp key only, so the row is not reachable from any stamp.
    """
    with Session(db_engine) as session:
        session.add(
            ProcessedMessage(
                source_id="discord-42",
                external_message_id="ext-42",
                state="marked",
                payload={"content": "hello"},
                instance_id="husk-mapper-path",
                processed_at=_iso(datetime.now(timezone.utc) - timedelta(days=3)),
            )
        )
        session.commit()
    mgr = _Manager(db_engine)
    index, degraded = lane.tick_spool_side(
        mgr, now=datetime.now(timezone.utc)
    )
    assert degraded is False
    # The row IS in the index (its identity is well-formed) — but the
    # join to an instance runs on the STAMP KEY, and NO instance
    # carries it: the mapper path wrote the spool row and pointed it at
    # an instance WITHOUT minting that instance's stamp.  The
    # `instance_id` column is a best-effort pointer, NEVER the join key
    # — so the spool row reaches NO candidate.
    assert "inbound:discord-42:ext-42" in index
    _add_instance(db_engine, "husk-mapper-path")  # NO stamp
    _add_mapping(db_engine, "husk-mapper-path")
    candidates, degraded = lane.tick_instance_side(
        mgr, now=datetime.now(timezone.utc), spool_index=index
    )
    assert degraded is False
    # the instance is a PRE-STAMP row (no stamp ⇒ no torn verdict) and
    # it carries NO payload: the spool row never joined to it.
    assert len(candidates) == 1
    assert candidates[0]["spool_payload_available"] is False
    assert candidates[0]["torn"] is False
    assert lane.classify(candidates[0]) == "RECOVERABLE_REUSABLE_PAYLOAD_LOST"


def test_the_spool_index_excludes_a_row_younger_than_the_floor(db_engine):
    """A spool row younger than the 900 s floor is not in the index."""
    _add_spool_row(
        db_engine,
        processed_at=datetime.now(timezone.utc) - timedelta(seconds=60),
    )
    mgr = _Manager(db_engine)
    index, degraded = lane.tick_spool_side(
        mgr, now=datetime.now(timezone.utc)
    )
    assert degraded is False
    assert index == {}


def test_the_spool_index_excludes_an_enqueued_row(db_engine):
    """An ``enqueued`` row is NOT a candidate (the delivery committed)."""
    _add_spool_row(db_engine, state="enqueued", payload=None)
    mgr = _Manager(db_engine)
    index, degraded = lane.tick_spool_side(
        mgr, now=datetime.now(timezone.utc)
    )
    assert degraded is False
    assert index == {}


# ── the torn-pair verdicts (§12) ─────────────────────────────────────────


def _stamped_inbound(engine, instance_id: str, *, ext_id: str = "ext-42") -> None:
    stamp = {
        "kind": "inbound-message",
        "reason": "mapper-inbound",
        "by": "intake",
        "key": f"inbound:discord-42:{ext_id}",
        "expected_within_s": 900,
    }
    _add_instance(engine, instance_id, stamp=stamp)


def test_t6_a_stamp_without_a_spool_row_is_torn(db_engine):
    """T6: the stamp is present, the spool row is MISSING ⇒ TORN."""
    _stamped_inbound(db_engine, "husk-t6")
    _add_mapping(db_engine, "husk-t6")
    mgr = _Manager(db_engine)
    index, _ = lane.tick_spool_side(mgr, now=datetime.now(timezone.utc))
    candidates, degraded = lane.tick_instance_side(
        mgr, now=datetime.now(timezone.utc), spool_index=index
    )
    assert degraded is False
    assert len(candidates) == 1
    cand = candidates[0]
    assert cand["torn"] is True
    assert cand["torn_class"] == "TORN_STAMP_WITHOUT_SPOOL"
    assert lane.classify(cand) == "TORN_STAMP_WITHOUT_SPOOL"
    assert (
        lane.refusal_rule(cand, lane.classify(cand), "act", lane.ACT_DEFAULTS)
        == "torn-stamp-without-spool"
    )


def test_t5_a_spool_row_with_a_null_payload_is_torn(db_engine):
    """T5: the spool row is present, its payload is NULL ⇒ TORN."""
    _stamped_inbound(db_engine, "husk-t5")
    _add_mapping(db_engine, "husk-t5")
    _add_spool_row(db_engine, payload=None, state="marked")
    mgr = _Manager(db_engine)
    index, _ = lane.tick_spool_side(mgr, now=datetime.now(timezone.utc))
    candidates, degraded = lane.tick_instance_side(
        mgr, now=datetime.now(timezone.utc), spool_index=index
    )
    assert degraded is False
    assert candidates[0]["torn_class"] == "TORN_SPOOL_PAYLOAD"
    assert lane.classify(candidates[0]) == "TORN_SPOOL_PAYLOAD"
    assert (
        lane.refusal_rule(
            candidates[0], lane.classify(candidates[0]), "act", lane.ACT_DEFAULTS
        )
        == "torn-spool-payload"
    )


def test_t2_an_instance_without_a_mapping_is_torn(db_engine):
    """T2: the instance ∧ stamp are present, the MAPPING is missing ⇒ TORN."""
    _stamped_inbound(db_engine, "husk-t2")
    _add_spool_row(db_engine, payload={"content": "hello"}, state="marked")
    mgr = _Manager(db_engine)
    index, _ = lane.tick_spool_side(mgr, now=datetime.now(timezone.utc))
    candidates, degraded = lane.tick_instance_side(
        mgr, now=datetime.now(timezone.utc), spool_index=index
    )
    assert degraded is False
    assert candidates[0]["torn_class"] == "TORN_INSTANCE_WITHOUT_MAPPING"
    assert lane.classify(candidates[0]) == "TORN_INSTANCE_WITHOUT_MAPPING"


def test_t3_a_clean_row_is_redispatchable(db_engine):
    """T3 (the control): spool + instance + stamp + mapping ⇒ REDISPATCHABLE."""
    _stamped_inbound(db_engine, "husk-t3")
    _add_mapping(db_engine, "husk-t3")
    _add_spool_row(db_engine, payload={"content": "hello"}, state="marked")
    mgr = _Manager(db_engine)
    index, _ = lane.tick_spool_side(mgr, now=datetime.now(timezone.utc))
    candidates, degraded = lane.tick_instance_side(
        mgr, now=datetime.now(timezone.utc), spool_index=index
    )
    assert degraded is False
    cand = candidates[0]
    assert cand["torn"] is False
    assert cand["spool_payload_available"] is True
    assert lane.classify(cand) == "RECOVERABLE_REDISPATCHABLE"


def test_the_slash_mint_is_not_torn(db_engine):
    """The control: a ``none-by-design`` stamp mints NO spool by design.

    It is excluded by the intent filter (it is not an actionable kind),
    so it never reaches the torn verdict at all.
    """
    stamp = {
        "kind": "none-by-design",
        "reason": "slash-new",
        "by": "intake",
        "key": None,
        "expected_within_s": 0,
    }
    _add_instance(db_engine, "husk-slash", stamp=stamp)
    mgr = _Manager(db_engine)
    index, _ = lane.tick_spool_side(mgr, now=datetime.now(timezone.utc))
    candidates, degraded = lane.tick_instance_side(
        mgr, now=datetime.now(timezone.utc), spool_index=index
    )
    assert degraded is False
    assert candidates == []


def test_a_pre_stamp_row_is_not_torn(db_engine):
    """The control: a pre-stamp row (no stamp) keeps PAYLOAD_LOST."""
    _add_instance(db_engine, "husk-prestamp")
    mgr = _Manager(db_engine)
    index, _ = lane.tick_spool_side(mgr, now=datetime.now(timezone.utc))
    candidates, degraded = lane.tick_instance_side(
        mgr, now=datetime.now(timezone.utc), spool_index=index
    )
    assert degraded is False
    assert candidates[0]["torn"] is False
    assert lane.classify(candidates[0]) == "RECOVERABLE_REUSABLE_PAYLOAD_LOST"


def test_a_torn_candidate_is_never_an_actionable_class(db_engine):
    """A torn pair is NEVER an actionable class — it is refused."""
    _stamped_inbound(db_engine, "husk-torn-actionable")
    _add_mapping(db_engine, "husk-torn-actionable")
    mgr = _Manager(db_engine)
    index, _ = lane.tick_spool_side(mgr, now=datetime.now(timezone.utc))
    candidates, _ = lane.tick_instance_side(
        mgr, now=datetime.now(timezone.utc), spool_index=index
    )
    cls = lane.classify(candidates[0])
    assert cls not in {
        "RECOVERABLE_REDISPATCHABLE",
        "RECOVERABLE_RECONSTRUCTABLE",
        "ZOMBIE_TERMINALIZE_TO_MATCH",
    }
    assert lane._act_for_classification(cls) is None


def test_an_unreadable_mapping_leg_degrades_the_pass(db_engine):
    """A mapping read that cannot run DEGRADES the pass (conjunct 4).

    The lane never claims "no mapping" from an unreadable table — that
    would fabricate a TORN verdict.
    """
    _stamped_inbound(db_engine, "husk-t2-degraded")
    _add_spool_row(db_engine, payload={"content": "hello"}, state="marked")
    mgr = _Manager(db_engine)

    def _boom(_instance_id):
        raise RuntimeError("the mapping table is unreadable")

    mgr._source_repository.get_instance_mapping_by_instance = _boom
    index, _ = lane.tick_spool_side(mgr, now=datetime.now(timezone.utc))
    candidates, degraded = lane.tick_instance_side(
        mgr, now=datetime.now(timezone.utc), spool_index=index
    )
    assert candidates == []
    assert degraded is True
