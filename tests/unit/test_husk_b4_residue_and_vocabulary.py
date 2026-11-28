"""Seam B / AC-B14–B16 — residue sweep and closed vocabulary.

The sweeps are CONTENT-BASED (literal + marker presence); line numbers in
the plan are descriptive only. AC-B16 parses the design of record AND the
A-ledger migration at run time — no test-local copy of either vocabulary —
and asserts set equality with the implemented constants, then claims the
class-4 idempotency key on a real SQLite table built from the migration.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text

from daemon.migrations.runner import MigrationFile
from daemon.repositories.husk_recovery.models import (
    HUSK_LEDGER_CLASSIFICATIONS,
    HUSK_LEDGER_KINDS,
    HuskRecoveryLedger,
)
from daemon.repositories.husk_recovery.repository import HuskRecoveryLedgerRepository

_ROOT = Path(__file__).resolve().parents[2]
_PLAN_DIR = _ROOT / ".agents/shared/planning/never-dispatched-husk-recovery"
_DESIGN = _PLAN_DIR / "architecture-recommendation.md"
_MIGRATION = (
    _ROOT / "daemon/migrations/versions/20261128_132500_create_husk_recovery_ledger.sql"
)
_INSTANCE_READ = _ROOT / "daemon/tools/instance_read.py"

_MARKER = re.compile(
    r"SUPERSEDED|RETIRED|DROPPED|WITHDRAWN|CLOSED|NOT a signal|no longer matters",
    re.IGNORECASE,
)
_PIN_OR_LEG = re.compile(
    r"AC-B1[45]|M-B1[34]|pin-or-leg|gate-item|proof", re.IGNORECASE
)
_DROPPED_LITERALS = ("message_id IS NULL", "interaction-shaped", "slash-minted")


def _plan_files():
    return sorted(_PLAN_DIR.glob("*.md"))


def _parse_check_set(sql: str, column: str) -> frozenset[str]:
    match = re.search(
        rf"CHECK\s*\(\s*{column}\s+IN\s*\(([^)]*)\)\s*\)", sql, re.IGNORECASE
    )
    assert match, f"no table-level CHECK for {column}"
    return frozenset(re.findall(r"'([^']+)'", match.group(1)))


def _design_kinds() -> frozenset[str]:
    text_ = _DESIGN.read_text()
    section = text_.split("### D3.11 OBSERVABILITY", 1)[1].split("\n### ", 1)[0]
    match = re.search(r"kind \(([^)]*)\)", section)
    assert match, "D3.11 kind enumeration missing"
    return frozenset(re.findall(r"'([^']+)'", match.group(1)))


def _design_classifications() -> frozenset[str]:
    line = next(line for line in _DESIGN.read_text().splitlines() if "D3.8a — the" in line)
    tokens = set(re.findall(r"`([A-Z][A-Z_]+)`", line))
    tokens.discard("HELD_USER_ORIGIN")  # RETIRED — never in the closed set
    return frozenset(tokens)


class TestResidueSweep:
    def test_b14_detector_has_no_dropped_signal(self):
        src = _INSTANCE_READ.read_text()
        for literal in _DROPPED_LITERALS:
            assert literal not in src

    def test_b14_plan_dir_hits_are_marked(self):
        unmarked = []
        for path in _plan_files():
            for lineno, line in enumerate(path.read_text().splitlines(), 1):
                if not any(lit in line for lit in _DROPPED_LITERALS):
                    continue
                if not (_MARKER.search(line) or _PIN_OR_LEG.search(line)):
                    unmarked.append((path.name, lineno, line[:120]))
        assert unmarked == []

    def test_b15_design_residue_is_marked(self):
        unmarked = []
        for path in _plan_files():
            for lineno, line in enumerate(path.read_text().splitlines(), 1):
                if (
                    "BY_DESIGN_IDLE_INFERRED" in line
                    and any(x in line for x in ("message_id IS NULL", "≤ 2 s", "interaction-shaped"))
                    and not (_MARKER.search(line) or _PIN_OR_LEG.search(line))
                ):
                    unmarked.append((path.name, lineno, "inference residue"))
                if (
                    "HELD_USER_ORIGIN" in line
                    and not (re.search(r"RETIRED|SUPERSEDED|CLOSED", line, re.IGNORECASE) or _PIN_OR_LEG.search(line))
                ):
                    unmarked.append((path.name, lineno, "HELD_USER_ORIGIN"))
        assert unmarked == []

    def test_b15_d38_row_is_restated(self):
        design = _DESIGN.read_text()
        row = next(
            line
            for line in design.splitlines()
            if line.startswith("| `BY_DESIGN_IDLE_INFERRED` |")
        )
        assert "SUPERSEDED by D7.9(2)(b)" in row
        assert "stamp ABSENT" in row
        assert "structural CONVERSATION" in row
        assert "daemon/tools/instance.py:3484" in row

    def test_b15d_plan_dir_kind_enumerations_are_complete(self):
        kinds = sorted(_design_kinds())
        partial = []
        for path in _plan_files():
            for lineno, line in enumerate(path.read_text().splitlines(), 1):
                present = {
                    k for k in kinds if f"'{k}'" in line or f"`{k}`" in line
                }
                if len(present) >= 4 and present != set(kinds):
                    if "SUPERSEDED" not in line:
                        partial.append((path.name, lineno, sorted(present)))
        assert partial == []


class TestClosedVocabulary:
    def test_design_migration_and_code_agree(self):
        up_sql = MigrationFile.parse(_MIGRATION).up_sql
        kind_check = _parse_check_set(up_sql, "kind")
        class_check = _parse_check_set(up_sql, "classification")
        assert kind_check == _design_kinds()
        assert class_check == _design_classifications()
        assert frozenset(HUSK_LEDGER_KINDS) == _design_kinds()
        assert frozenset(HUSK_LEDGER_CLASSIFICATIONS) == _design_classifications()

    def test_class4_row_is_accepted_and_key_claimed_once(self):
        up_sql = MigrationFile.parse(_MIGRATION).up_sql
        statements = [
            stmt
            for stmt in (
                part.strip()
                for part in "\n".join(
                    ln for ln in up_sql.splitlines() if not ln.lstrip().startswith("--")
                ).split(";")
            )
            if stmt
        ]
        engine = create_engine("sqlite://")
        with engine.begin() as conn:
            for statement in statements:
                conn.execute(text(statement))

        row = HuskRecoveryLedger(
            kind="terminalized",
            classification="ZOMBIE_TERMINALIZE_TO_MATCH",
            actor="husk-recovery",
            rule="gate1-verdict-map",
            idempotency_key="husk-recovery:class4-shape:terminalize:v1",
        )
        repo = HuskRecoveryLedgerRepository(engine)
        assert repo.append(row) == "written"
        assert repo.append(row) == "echo"
