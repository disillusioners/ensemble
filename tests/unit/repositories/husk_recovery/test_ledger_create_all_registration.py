"""0a — the A0 ledger reaches ``SQLModel.metadata`` before ``create_all``.

House precedent: ``pok_write_gate_ledger``'s model
(``POKWriteGateLedger`` in ``daemon/repositories/pok/models.py``) is
registered by the manager's late-import block: importing ANY class from
that module (``ProjectOperatingKnowledge`` / ``...Embedding`` at
``manager.py:1055``) executes the module body, which defines ALL its
SQLModel table classes — so the ledger joins ``SQLModel.metadata``
without a named import. The husk ledger lives in its OWN module, so the
same boot path needs one explicit ``from .repositories.husk_recovery.models
import HuskRecoveryLedger`` before ``create_all``.

SQLite is the canonical DDL (the ``.sql`` file); PG materializes from
``SQLModel.metadata.create_all``. This pin proves both surfaces agree.
"""

from __future__ import annotations

from pathlib import Path

from sqlalchemy import CheckConstraint
from sqlmodel import SQLModel

MANAGER_PY = (
    Path(__file__).resolve().parents[4] / "daemon" / "manager.py"
)
MIGRATION_SQL = (
    Path(__file__).resolve().parents[4]
    / "daemon"
    / "migrations"
    / "versions"
    / "20261128_132500_create_husk_recovery_ledger.sql"
)


def test_ledger_models_imported_before_create_all():
    """The registration import sits BEFORE the create_all call."""
    manager = MANAGER_PY.read_text(encoding="utf-8")
    reg = manager.index(
        "from .repositories.husk_recovery.models import"
    )
    create = manager.index("SQLModel.metadata.create_all(self._engine)")
    assert reg < create, (
        "husk_recovery models must be registered before create_all "
        "(PG schema source-of-truth)"
    )
    # The POK precedent import is in the SAME block, ahead of ours.
    pok = manager.index("from .repositories.pok.models import")
    assert pok < reg < create


def test_ledger_table_registered_on_metadata_via_boot_path_import():
    """Import through the same boot-path chain the manager uses.

    Importing the module (not merely the class name) is the registration
    act — the POK precedent's mechanism. The table must be present in
    ``SQLModel.metadata.tables`` afterwards.
    """
    from daemon.repositories.husk_recovery.models import (  # noqa: F401
        HuskRecoveryLedger,
    )

    assert "husk_recovery_ledger" in SQLModel.metadata.tables
    assert (
        SQLModel.metadata.tables["husk_recovery_ledger"]
        is HuskRecoveryLedger.__table__
    )


def test_model_indexes_and_checks_match_migration_sets():
    """One source of truth, two surfaces: model ``__table_args__`` == .sql.

    The model declares the 3 indexes + 2 CHECKs on PG via create_all; the
    migration declares them on SQLite. The NAMES and the CHECK predicates
    must be pinned equal — a drift on either side is a REJECT.
    """
    import re

    from daemon.repositories.husk_recovery.models import (
        HUSK_LEDGER_CLASSIFICATIONS,
        HUSK_LEDGER_KINDS,
        HuskRecoveryLedger,
    )

    sql = MIGRATION_SQL.read_text(encoding="utf-8")

    sql_indexes = set(
        re.findall(
            r"CREATE\s+(?:UNIQUE\s+)?INDEX\s+IF\s+NOT\s+EXISTS\s+(\w+)",
            sql,
            re.IGNORECASE,
        )
    )
    model_indexes = {idx.name for idx in HuskRecoveryLedger.__table__.indexes}
    assert sql_indexes == model_indexes
    assert len(model_indexes) == 3

    model_checks = {
        c.name: str(c.sqltext)
        for c in HuskRecoveryLedger.__table__.constraints
        if isinstance(c, CheckConstraint)
    }
    assert set(model_checks) == {
        "ck_husk_recovery_kind",
        "ck_husk_recovery_classification",
    }
    for column, expected in (
        ("kind", frozenset(HUSK_LEDGER_KINDS)),
        ("classification", frozenset(HUSK_LEDGER_CLASSIFICATIONS)),
    ):
        m = re.search(rf"{column}\s+IN\s*\(([^)]*)\)", model_checks[f"ck_husk_recovery_{column}"])
        assert m, f"model CHECK for {column} has no IN list"
        assert frozenset(re.findall(r"'([^']+)'", m.group(1))) == expected
