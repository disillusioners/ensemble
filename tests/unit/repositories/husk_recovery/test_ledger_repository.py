"""AC-L1 — the husk-recovery ledger append substrate (SQLite).

Pins: fresh key -> ``written``; same key again -> ``echo`` with NO
second row; a closed-vocabulary violation is refused (FAIL-CLOSED) and
never mistaken for an echo; the read selectors return the latest row
per instance and grouped counts.
"""

from __future__ import annotations

import pytest
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError

from daemon.repositories.husk_recovery.models import (
    HUSK_LEDGER_CLASSIFICATIONS,
    HUSK_LEDGER_KINDS,
    HuskRecoveryLedger,
)
from daemon.repositories.husk_recovery.repository import HuskRecoveryLedgerRepository


@pytest.fixture()
def repo():
    engine = create_engine("sqlite://")
    HuskRecoveryLedger.__table__.create(engine)
    return HuskRecoveryLedgerRepository(engine)


def _row(**overrides):
    values = {
        "kind": "loss",
        "actor": "intake",
        "instance_id": "instance-1",
        "error_class": "ValueError",
        "idempotency_key": "loss:instance-1:stage-1",
    }
    values.update(overrides)
    return HuskRecoveryLedger(**values)


def test_append_uses_one_on_conflict_statement_per_call(repo):
    """M-L1 control: the claim is a single UPSERT, not a read-then-insert."""
    statements: list[str] = []

    def record(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement)

    from sqlalchemy import event

    event.listen(repo._engine, "before_cursor_execute", record)
    try:
        assert repo.append(_row()) == "written"
        assert repo.append(_row()) == "echo"
    finally:
        event.remove(repo._engine, "before_cursor_execute", record)
    assert len(statements) == 2
    assert all("ON CONFLICT" in statement.upper() for statement in statements)


def test_append_fresh_key_written(repo):
    assert repo.append(_row()) == "written"


def test_append_same_key_echo_no_second_row(repo):
    assert repo.append(_row()) == "written"
    assert repo.append(_row()) == "echo"
    counts = repo.counts_by(kind="loss")
    assert counts == [("loss", None, 1)]


def test_distinct_keys_both_written(repo):
    assert repo.append(_row()) == "written"
    assert repo.append(_row(idempotency_key="loss:instance-1:stage-2")) == "written"
    assert repo.counts_by(kind="loss") == [("loss", None, 2)]


def test_null_idempotency_key_rows_are_not_conflated(repo):
    assert repo.append(_row(idempotency_key=None)) == "written"
    assert repo.append(_row(idempotency_key=None)) == "written"
    assert repo.counts_by(kind="loss") == [("loss", None, 2)]


@pytest.mark.parametrize("bad_kind", ["LOSS", "unknown", "held_user_origin", ""])
def test_unknown_kind_refused_not_echo(repo, bad_kind):
    with pytest.raises(IntegrityError):
        repo.append(_row(kind=bad_kind, idempotency_key=f"bad-kind:{bad_kind}"))
    assert repo.counts_by() == []


@pytest.mark.parametrize(
    "bad_classification", ["HELD_USER_ORIGIN", "UNKNOWN", "by_design_idle"]
)
def test_unknown_classification_refused_not_echo(repo, bad_classification):
    with pytest.raises(IntegrityError):
        repo.append(
            _row(
                classification=bad_classification,
                idempotency_key=f"bad-class:{bad_classification}",
            )
        )
    assert repo.counts_by() == []


def test_null_classification_passes(repo):
    assert repo.append(_row(classification=None)) == "written"


def test_every_vocabulary_value_is_accepted(repo):
    for index, kind in enumerate(HUSK_LEDGER_KINDS):
        assert repo.append(_row(kind=kind, idempotency_key=f"kind:{index}")) == "written"
    for index, classification in enumerate(HUSK_LEDGER_CLASSIFICATIONS):
        assert (
            repo.append(
                _row(
                    kind="observed",
                    classification=classification,
                    idempotency_key=f"class:{index}",
                )
            )
            == "written"
        )


def test_latest_per_instance_returns_newest_row(repo):
    assert repo.append(_row(created_at="2026-11-28T10:00:00+00:00", outcome="old")) == "written"
    assert repo.append(
        _row(
            created_at="2026-11-28T11:00:00+00:00",
            outcome="new",
            idempotency_key="loss:instance-1:stage-2",
        )
    ) == "written"
    assert repo.append(
        _row(
            instance_id="instance-2",
            created_at="2026-11-28T12:00:00+00:00",
            idempotency_key="loss:instance-2:stage-1",
        )
    ) == "written"
    latest = repo.latest_per_instance(["instance-1", "instance-2", "absent"])
    assert set(latest) == {"instance-1", "instance-2"}
    assert latest["instance-1"].outcome == "new"
    assert latest["instance-2"].instance_id == "instance-2"


def test_counts_by_filters_both_dimensions(repo):
    assert repo.append(_row(kind="observed", classification="BY_DESIGN_IDLE")) == "written"
    assert repo.append(
        _row(kind="observed", classification="BY_DESIGN_IDLE", idempotency_key="obs:2")
    ) == "written"
    assert repo.append(
        _row(kind="loss", classification=None, idempotency_key="loss:2")
    ) == "written"
    assert repo.counts_by(kind="observed") == [("observed", "BY_DESIGN_IDLE", 2)]
    assert repo.counts_by(classification="BY_DESIGN_IDLE") == [
        ("observed", "BY_DESIGN_IDLE", 2)
    ]
