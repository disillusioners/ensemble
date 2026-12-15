"""The schedules-layer ``system_owned`` protection flag — model +
migration pins (disk-watchdog commission, 2026-12-13).

Pins:
(a) the MODEL — ``SourceConfig.system_owned`` exists, nullable=False,
    server-defaulted FALSE, default False (every pre-existing row reads
    as unprotected), and ``to_dict()`` echoes it;
(b) the MIGRATION — the additive ``*_add_source_configs_system_owned.sql``
    file exists, its UP section is ADDITIVE-ONLY (one ADD COLUMN with
    the NOT NULL DEFAULT false, NO DROP), the house idempotent-skip
    contract holds (plain ADD COLUMN on SQLite — ``IF NOT EXISTS`` is a
    hard SQLite syntax error; the runner treats duplicate-column as an
    idempotent SKIP), and the DOWN is the inert house-symmetry shape;
(c) the SERVICE echo — ``ScheduleDetail`` / the REST detail response
    carry ``system_owned`` so a caller can SEE why a cancel would be
    refused.

The checksum ledger itself is dynamic (the runner computes SHA-256 per
file — ``tests/test_migration_system_comprehensive.py`` owns that
walk); this pack pins the FILE's presence and shape, which is what a
rename/drift would break.
"""

from __future__ import annotations

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]

MIGRATION_PATH = (
    REPO_ROOT
    / "daemon/migrations/versions/20261213_171500_add_source_configs_system_owned.sql"
)


class TestSourceConfigModelFlag:
    def test_system_owned_field_exists_with_defaults(self) -> None:
        from daemon.repositories.source.models import SourceConfig

        row = SourceConfig(source_id="r-1", source_type="scheduler", name="r-1")
        assert row.system_owned is False, (
            "the default must be False — every pre-existing row reads as "
            "UNPROTECTED"
        )

    def test_column_is_not_null_with_server_default_false(self) -> None:
        from sqlalchemy import Boolean

        from daemon.repositories.source.models import SourceConfig

        col = SourceConfig.__table__.c.system_owned
        assert col is not None, "the system_owned column is missing from the table"
        assert col.nullable is False
        assert isinstance(col.type, Boolean), f"unexpected column type {col.type!r}"
        server_default = col.server_default
        assert server_default is not None, (
            "the column MUST carry a server default so raw-SQL INSERTs "
            "omitting it and the migration's ADD COLUMN converge"
        )
        rendered = str(server_default.arg).strip().strip("'").lower()
        assert rendered == "false", (
            f"expected the dual-driver FALSE literal, got {rendered!r}"
        )

    def test_to_dict_echoes_the_flag(self) -> None:
        from daemon.repositories.source.models import SourceConfig

        row = SourceConfig(source_id="r-1", source_type="scheduler", name="r-1")
        d = row.to_dict()
        assert d["system_owned"] is False
        row_true = SourceConfig(
            source_id="r-2", source_type="scheduler", name="r-2", system_owned=True
        )
        assert row_true.to_dict()["system_owned"] is True

    def test_flag_defaults_on_legacy_shape_row(self) -> None:
        """A row constructed WITHOUT the flag (the legacy call shape) is
        unprotected — the migration's default and the ORM default agree."""
        from daemon.repositories.source.models import SourceConfig

        row = SourceConfig(
            source_id="legacy",
            source_type="scheduler",
            name="legacy",
            config={"recurrence": "daily"},
        )
        assert row.system_owned is False


class TestAdditiveMigration:
    def test_migration_file_exists(self) -> None:
        assert MIGRATION_PATH.is_file(), (
            f"missing migration file: {MIGRATION_PATH.name}"
        )

    def _marker_indexes(self, sql: str) -> tuple[int, int]:
        """The REAL section markers: lines that ARE ``-- UP`` / ``-- DOWN``
        (stripped-line equality — line-anchored).

        The header prose MENTIONS ``-- DOWN`` mid-line (backticked, line
        2: "an UP block AND a ``-- DOWN`` block") — a bare
        ``sql.index("-- DOWN")`` hit that byte-102 prose BEFORE the real
        ``-- UP`` marker (line 61) and sliced an EMPTY UP section (the
        start offset landed PAST the stop offset). Line-anchored markers
        skip prose mentions by construction; the UP-then-DOWN ordering
        assert keeps the house shape pinned.
        """
        up_idx: int | None = None
        down_idx: int | None = None
        offset = 0
        for line in sql.splitlines(keepends=True):
            stripped = line.strip()
            if stripped == "-- UP" and up_idx is None:
                up_idx = offset
            elif stripped == "-- DOWN" and down_idx is None:
                down_idx = offset
            offset += len(line)
        assert up_idx is not None, "no line-anchored '-- UP' marker found"
        assert down_idx is not None, "no line-anchored '-- DOWN' marker found"
        assert up_idx < down_idx, "'-- UP' must precede '-- DOWN'"
        return up_idx, down_idx

    def _up_section(self) -> str:
        sql = MIGRATION_PATH.read_text(encoding="utf-8")
        up_idx, down_idx = self._marker_indexes(sql)
        return sql[up_idx + len("-- UP") : down_idx]

    def test_up_is_additive_only_single_add_column(self) -> None:
        up = self._up_section()
        # ONE statement: the additive ADD COLUMN.
        assert (
            "ALTER TABLE source_configs ADD COLUMN system_owned "
            "BOOLEAN NOT NULL DEFAULT false;" in up
        ), f"UP section missing the ADD COLUMN: {up!r}"
        # ADDITIVE ONLY — no DROP, no UPDATE, no DELETE, no backfill in UP.
        for forbidden in ("DROP ", "UPDATE ", "DELETE ", "INSERT ", "CREATE "):
            assert forbidden not in up.upper(), (
                f"the UP section must be additive-only; found {forbidden!r}"
            )

    def test_up_is_sqlite_valid_plain_add_column(self) -> None:
        """``IF NOT EXISTS`` is a HARD SYNTAX ERROR for ADD COLUMN in
        SQLite — the house idempotent-skip contract relies on the
        runner's duplicate-column tolerance instead."""
        up = self._up_section()
        code_lines = [
            ln
            for ln in up.splitlines()
            if ln.strip() and not ln.lstrip().startswith("--")
        ]
        assert len(code_lines) == 1, f"UP must be exactly ONE statement, got {code_lines!r}"
        assert "IF NOT EXISTS" not in code_lines[0], (
            "SQLite ADD COLUMN must NOT carry IF NOT EXISTS (hard syntax "
            "error there; the runner's duplicate-column skip is the "
            "idempotency mechanism)"
        )

    def test_parser_catches_a_non_additive_up(self, monkeypatch, tmp_path) -> None:
        """NEGATIVE (throwaway file — the committed migration is NOT
        touched): the line-anchored parser feeds the REAL UP content to
        the additive-only assertions, so a UP carrying a DROP is still
        caught. The throwaway ALSO embeds the header-prose ``-- DOWN``
        mention that defeated the old str.index parser — proving the
        new parser slices the actual section, not prose."""
        import pytest as _pytest

        import tests.unit.test_schedules_system_owned_model as _mod

        bad = (
            "-- APPLY VIA THE MIGRATION RUNNER ONLY: an UP block AND a\n"
            "-- `-- DOWN` block live here (the prose mention that broke\n"
            "-- the old bare str.index parser).\n"
            "-- UP\n"
            "\n"
            "ALTER TABLE source_configs ADD COLUMN system_owned "
            "BOOLEAN NOT NULL DEFAULT false;\n"
            "ALTER TABLE source_configs DROP COLUMN legacy_col;\n"
            "\n"
            "-- DOWN\n"
            "\n"
            "ALTER TABLE source_configs DROP COLUMN system_owned;\n"
        )
        p = tmp_path / "throwaway_bad_up.sql"
        p.write_text(bad, encoding="utf-8")
        monkeypatch.setattr(_mod, "MIGRATION_PATH", p)
        with _pytest.raises(AssertionError, match="additive-only"):
            _mod.TestAdditiveMigration().test_up_is_additive_only_single_add_column()

    def test_down_is_the_inert_house_shape(self) -> None:
        sql = MIGRATION_PATH.read_text(encoding="utf-8")
        _up_idx, down_idx = self._marker_indexes(sql)
        down = sql[down_idx:]
        assert "ALTER TABLE source_configs DROP COLUMN system_owned;" in down, (
            "the DOWN (house symmetry, never executed — the runner is "
            "SQLite-only and applies UP-only) must mirror the ADD"
        )

    def test_migration_is_in_the_versions_directory_ledger(self) -> None:
        """The runner ledger discovers migrations from the versions dir —
        the file's name must carry the house UTC-timestamp prefix and the
        snake_case tail."""
        name = MIGRATION_PATH.name
        assert name.startswith("2026"), f"bad timestamp prefix: {name}"
        assert name.endswith("_add_source_configs_system_owned.sql"), (
            f"bad migration name: {name}"
        )


class TestServiceEcho:
    def test_schedule_detail_carries_the_flag(self) -> None:
        from daemon.services.scheduling_service import ScheduleDetail

        d = ScheduleDetail(
            source_id="s", label="s", status="running", recurrence=None,
            local_time=None, timezone=None, weekday=None, cron_expression=None,
            instance_mode=None, next_run_at_local=None, next_run_at_utc=None,
            agent=None, project_id=None, last_run_at=None,
        )
        assert d.system_owned is False, "the echo default must be unprotected"

    def test_rest_detail_response_carries_the_flag(self) -> None:
        from daemon.models.schedule import ScheduleDetailRestResponse

        r = ScheduleDetailRestResponse(
            id="s", source_id="s", label="s", status="running",
            recurrence=None, local_time=None, timezone=None,
            cron_expression=None, weekday=None, next_run_at_local=None,
            next_run_at_utc=None, last_run_at=None, agent_id=None,
            project_id=None, instance_mode=None, cancelled_at=None,
        )
        assert r.system_owned is False

    def test_row_to_detail_echoes_a_protected_row(self) -> None:
        from types import SimpleNamespace

        from daemon.services.scheduling_service import _row_to_detail

        row = SimpleNamespace(
            source_id="disk-watchdog-backstop",
            name="disk-watchdog-backstop",
            status="running",
            config={"recurrence": "cron", "schedule": "0 * * * *"},
            enabled=True,
            system_owned=True,
        )
        detail = _row_to_detail(row)
        assert detail.system_owned is True
