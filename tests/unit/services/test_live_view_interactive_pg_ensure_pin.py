"""Pin tests for the ``detail_short`` PostgreSQL boot-ensure (qa-daemon).

The new ``live_view_interactive_question_details.detail_short`` column is
carried by:
  * the SQLModel model (fresh PG + fresh SQLite via ``create_all``),
  * the SQLite migration
    ``daemon/migrations/versions/20261219_000001_add_live_view_interactive_question_detail_short.sql``,
  * and the idempotent boot-ensure in
    ``EnsembleManager._ensure_postgres_columns`` (EXISTING PG databases).

The .sql runner is SQLite-only, so an existing PG database would never
see the migration file — the manager entry is what keeps the interactive
Q&A surface alive after promote. This module pins BOTH halves so a future
edit cannot drop one silently.

Stdlib only; no DB, no daemon boot.
"""

from __future__ import annotations

import pathlib
import re

_REPO_ROOT = pathlib.Path(__file__).parents[3]
_MANAGER = _REPO_ROOT / "daemon" / "manager.py"
_MIGRATION = (
    _REPO_ROOT
    / "daemon"
    / "migrations"
    / "versions"
    / "20261219_000001_add_live_view_interactive_question_detail_short.sql"
)

_ENSURE_STATEMENT = (
    "ALTER TABLE live_view_interactive_question_details "
    "ADD COLUMN IF NOT EXISTS detail_short TEXT"
)


def test_manager_boot_ensure_carries_the_column():
    """Existing PG databases get ``detail_short`` from the manager."""
    mgr = _MANAGER.read_text(encoding="utf-8")
    assert _ENSURE_STATEMENT in mgr


def test_migration_file_exists_and_mentions_the_column_in_up():
    assert _MIGRATION.is_file(), f"missing migration file {_MIGRATION}"
    content = _MIGRATION.read_text(encoding="utf-8")
    match = re.search(r"--\s*UP\s*\n(.*?)(?=--\s*DOWN|$)", content, re.DOTALL)
    assert match, "migration has no parseable UP section"
    up = match.group(1)
    assert "detail_short" in up
    assert "DROP" not in up
