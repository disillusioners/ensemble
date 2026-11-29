"""AC-L3 — ``record_intake_loss`` is the single, fail-open, text-free writer."""

from __future__ import annotations

import logging

import pytest
from sqlalchemy import create_engine

from daemon.repositories.husk_recovery.models import HuskRecoveryLedger
from daemon.repositories.husk_recovery.repository import HuskRecoveryLedgerRepository
from daemon.services import dispatch_loss
from daemon.services.dispatch_loss import record_intake_loss


@pytest.fixture(autouse=True)
def reset_sink():
    yield
    dispatch_loss.configure_loss_repository(None)


@pytest.fixture()
def repo():
    engine = create_engine("sqlite://")
    HuskRecoveryLedger.__table__.create(engine)
    return HuskRecoveryLedgerRepository(engine)


def _call(**overrides):
    kwargs = {
        "instance_id": "instance-1",
        "source_id": "discord",
        "external_msg_id": "msg-1",
        "stage": "enqueue",
        "intent_kind": "inbound-message",
        "error_class": "RuntimeError",
        "detail": {"attempt": 1},
    }
    kwargs.update(overrides)
    record_intake_loss(**kwargs)


def test_writes_one_loss_row_with_intake_actor(repo):
    dispatch_loss.configure_loss_repository(repo)
    _call()
    assert repo.counts_by(kind="loss", classification=None) == [("loss", None, 1)]
    row = repo.latest_per_instance(["instance-1"])["instance-1"]
    assert row.actor == "intake"
    assert row.kind == "loss"
    assert row.error_class == "RuntimeError"
    assert row.identity_key == "inbound:discord:msg-1"
    assert row.detail["stage"] == "enqueue"
    assert row.detail["attempt"] == "1"


def test_no_message_text_is_stored_even_if_detail_carries_it(repo):
    dispatch_loss.configure_loss_repository(repo)
    _call(detail={"content": "TOP SECRET USER TEXT", "message": "more text", "attempt": 2})
    row = repo.latest_per_instance(["instance-1"])["instance-1"]
    serialized = str(row.detail)
    assert "TOP SECRET USER TEXT" not in serialized
    assert "more text" not in serialized
    assert row.detail["attempt"] == "2"


def test_error_fingerprint_is_preserved_but_text_is_still_dropped(repo):
    """The registry's ``error_fp`` survives the allowlist; content does not."""
    dispatch_loss.configure_loss_repository(repo)
    _call(detail={"error_fp": "sha256:abc123", "content": "SECRET TEXT"})
    row = repo.latest_per_instance(["instance-1"])["instance-1"]
    assert row.detail["error_fp"] == "sha256:abc123"
    assert "SECRET TEXT" not in str(row.detail)


def test_repository_failure_fails_open_with_one_warning(repo, caplog):
    class Exploding:
        def append(self, row):
            raise RuntimeError("sink down")

    dispatch_loss.configure_loss_repository(Exploding())
    with caplog.at_level(logging.WARNING):
        _call()
    warnings = [record for record in caplog.records if record.levelno == logging.WARNING]
    assert len(warnings) == 1
    assert "instance-1" in warnings[0].getMessage()
    assert "msg-1" in warnings[0].getMessage()
    assert repo.counts_by() == []


def test_unconfigured_sink_fails_open_with_one_warning(caplog):
    dispatch_loss.configure_loss_repository(None)
    with caplog.at_level(logging.WARNING):
        _call()
    warnings = [record for record in caplog.records if record.levelno == logging.WARNING]
    assert len(warnings) == 1
    assert "no sink configured" in warnings[0].getMessage()
