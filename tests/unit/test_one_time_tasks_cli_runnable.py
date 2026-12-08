"""Pin: the one-time-task CLI actually runs (delivery module).

The documented command must execute successfully from a source checkout
with the house interpreter.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_catalog_subcommand_runs() -> None:
    proc = subprocess.run(
        [sys.executable, "scripts/maintenance/one_time_tasks.py", "catalog"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr
    assert "catalog:" in proc.stdout


def test_plan_subcommand_runs_against_scratch_sqlite(tmp_path: Path) -> None:
    db = tmp_path / "x.sqlite"
    proc = subprocess.run(
        [
            sys.executable,
            "scripts/maintenance/one_time_tasks.py",
            "plan",
            "--db-url",
            f"sqlite:///{db}",
            "--allow-db",
            str(db),
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr
    assert "PLAN — nothing below is executed" in proc.stdout
