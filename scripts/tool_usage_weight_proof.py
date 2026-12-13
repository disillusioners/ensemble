#!/usr/bin/env python3
"""Render the tool-usage digest against an ARBITRARY weight artifact.

This is the PROOF DRIVER for the weight-disclosure contract: it renders
the digest the way the daemon would (the SAME ``rollup()`` +
``render_markdown()`` code path) against a chosen artifact directory and
a chosen ledger fixture, and writes the rendered markdown to ONE path.

WHY IT EXISTS
    The weight disclosure has two variants — the LOADED one (the artifact
    carries per-tool weights) and the FALLBACK one (it does not).  A
    reader can only tell them apart by SEEING BOTH.  This driver renders
    both from the same fixture so the two documents can be read side by
    side (see ``.agents/shared/planning/tool-usage-metrics-p1/proof/``).

THE HARD FENCES (binding)
    * It NEVER calls ``write_digest()`` — the write surface defaults to
      the LIVE install, so the driver renders and writes the markdown
      itself, to ``--out`` and NOWHERE ELSE.  The throwaway ledger lives
      in a ``TemporaryDirectory`` that is removed at exit.
    * It REFUSES to write into the live install (``~/agents-ensemble``)
      and into a frozen install's root.
    * It issues SELECTs only — the ledger is built from the fixture into
      a throwaway SQLite file.
    * It is DETERMINISTIC: the ``generated_at`` header defaults to the
      run date at midnight UTC (no wall-clock read), so two runs over one
      fixture produce byte-identical output.

USAGE
    python3 scripts/tool_usage_weight_proof.py \\
        --artifact-dir <dir with tool-weights.json> \\
        --ledger-fixture <fixture.json> \\
        --out <scratch path>/digest.md

    The ledger fixture is JSON: either a bare list of rows or an object
    with ``rows`` (and optionally ``run_date``)::

        {
          "run_date": "2026-11-21",
          "rows": [
            {"day": "2026-11-20", "project_id": "p-demo",
             "tool_name": "bash", "agent_id": "ari", "call_count": 5}
          ]
        }
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from sqlalchemy import create_engine  # noqa: E402
from sqlmodel import SQLModel, Session  # noqa: E402

from daemon.repositories.tool_usage.models import ToolUsageDaily  # noqa: E402
from daemon.services import tool_usage_digest as tud  # noqa: E402


class ProofRefused(RuntimeError):
    """Raised when the driver refuses to run (a fence tripped)."""


def _refuse(message: str) -> None:
    raise ProofRefused(message)


def _live_install_roots() -> list[Path]:
    """The roots this driver must NEVER write into."""
    roots: list[Path] = []
    home = Path.home()
    roots.append(home / "agents-ensemble")
    if getattr(sys, "frozen", False):
        # A frozen install's own root is the live install.
        try:
            from daemon.repositories.source.maintenance_seed import (
                resolve_live_install_root,
            )

            roots.append(Path(resolve_live_install_root()))
        except Exception:  # pragma: no cover — defensive only
            pass
    return roots


def _refuse_live_install(out_path: Path) -> None:
    """Refuse an ``--out`` inside the live install."""
    try:
        resolved = out_path.resolve()
    except OSError:  # pragma: no cover — defensive only
        resolved = out_path
    for root in _live_install_roots():
        try:
            root_resolved = root.resolve()
        except OSError:  # pragma: no cover — defensive only
            root_resolved = root
        if resolved == root_resolved or root_resolved in resolved.parents:
            _refuse(
                f"refusing to write inside the live install: {resolved} "
                f"(the live install is {root_resolved})"
            )


def _load_fixture(path: Path) -> tuple[list[dict[str, Any]], str | None]:
    """Read the ledger fixture → (rows, run_date)."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        _refuse(f"ledger fixture not found: {path}")
    except (OSError, ValueError) as exc:
        _refuse(f"ledger fixture unreadable ({path}): {exc}")
    if isinstance(raw, list):
        rows_raw, run_date = raw, None
    elif isinstance(raw, dict):
        rows_raw = raw.get("rows") or []
        run_date = raw.get("run_date")
    else:
        _refuse(f"ledger fixture must be a list or an object: {path}")
    if not isinstance(rows_raw, list):
        _refuse(f"ledger fixture 'rows' must be a list: {path}")
    return list(rows_raw), (str(run_date) if run_date else None)


def _derive_run_date(rows: list[dict[str, Any]]) -> str:
    """The run date (D) — the day after the latest ledger day.

    Derived from the FIXTURE (never from the clock) so the render is
    reproducible.
    """
    days = [str(r.get("day", "")) for r in rows if r.get("day")]
    if not days:
        return (date.today() + timedelta(days=1)).isoformat()
    latest = max(days)
    return (date.fromisoformat(latest) + timedelta(days=1)).isoformat()


def _build_ledger(engine, rows: list[dict[str, Any]]) -> None:
    """Seed the throwaway ledger (the only DB write in the driver)."""
    models: list[ToolUsageDaily] = []
    for idx, r in enumerate(rows):
        day = str(r.get("day") or "")
        tool = str(r.get("tool_name") or "")
        if not day or not tool:
            _refuse(f"ledger row {idx} needs 'day' and 'tool_name'")
        models.append(
            ToolUsageDaily(
                day=day,
                project_id=str(r.get("project_id") or "__none__"),
                tool_name=tool,
                agent_id=str(r.get("agent_id") or "unknown"),
                call_count=int(r.get("call_count") or 0),
                updated_at=f"{day}T00:00:00+00:00",
            )
        )
    with Session(engine) as session:
        session.add_all(models)
        session.commit()


def _main() -> int:
    parser = argparse.ArgumentParser(
        description="Render the tool-usage digest against a chosen weight artifact.",
    )
    parser.add_argument(
        "--artifact-dir",
        required=True,
        help="the directory holding tool-weights.json (may be EMPTY — that is the negative control)",
    )
    parser.add_argument(
        "--ledger-fixture",
        required=True,
        help="the JSON ledger fixture (rows + optional run_date)",
    )
    parser.add_argument(
        "--out",
        required=True,
        help="the ONE path the rendered markdown is written to",
    )
    parser.add_argument(
        "--generated-at",
        default="",
        help="the generated-at header (default: the run date at midnight UTC — deterministic)",
    )
    args = parser.parse_args()

    artifact_dir = Path(args.artifact_dir).expanduser()
    fixture_path = Path(args.ledger_fixture).expanduser()
    out_path = Path(args.out).expanduser()

    if out_path.is_dir():
        _refuse(f"--out must be a FILE path, not a directory: {out_path}")
    _refuse_live_install(out_path)

    rows, run_date = _load_fixture(fixture_path)
    run_date = run_date or _derive_run_date(rows)
    generated_at = args.generated_at or f"{run_date}T00:00:00+00:00"

    # Point the READ-ONLY artifact reader at the chosen artifact dir
    # (the documented test-only seam; unset in production).
    os.environ[tud.ARTIFACT_DIR_ENV] = str(artifact_dir)

    # FENCE: the write surface is NEVER reachable from this driver.
    def _forbidden_write(*_a: Any, **_k: Any) -> None:
        _refuse(
            "write_digest() must never be called by the proof driver "
            "(it defaults to the LIVE install)"
        )

    tud.write_digest = _forbidden_write  # type: ignore[assignment]

    with tempfile.TemporaryDirectory(prefix="tool-usage-weight-proof-") as scratch:
        engine = create_engine(
            f"sqlite:///{Path(scratch) / 'ledger.db'}",
            connect_args={"check_same_thread": False},
            future=True,
        )
        SQLModel.metadata.create_all(engine, tables=[ToolUsageDaily.__table__])
        _build_ledger(engine, rows)

        data = tud.rollup(engine, run_date)
        markdown = tud.render_markdown(data, generated_at)

    # The ONE write: the rendered markdown, to --out and nowhere else.
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(markdown, encoding="utf-8")

    print(f"artifact dir      : {artifact_dir}")
    print(f"ledger fixture    : {fixture_path} ({len(rows)} rows)")
    print(f"run date          : {run_date}")
    print(f"weight state      : {data.get('weight_state')} ({data.get('weight_state_reason') or '—'})")
    print(f"weights loaded    : {data.get('weights_loaded')}")
    print(f"fallback tools    : {', '.join(data.get('weight_fallback_tools') or []) or '(none)'}")
    print(f"unweighable tools : {', '.join(data.get('unweighable_tools') or []) or '(none)'}")
    print(f"written           : {out_path}")
    print("--- weight disclosure (verbatim) ---")
    for line in markdown.splitlines():
        if (
            line.startswith("> **Weight disclosure:**")
            or line.startswith("> weights loaded:")
            or line.startswith("> Fallback tools")
            or line.startswith("> ⚠️ Weight artifact state:")
            or line.startswith("> All tools in this section")
            or line.startswith("> While the fallback")
            or line.startswith("> Rows on the fallback")
        ):
            print(line)
    print("--- rendered rows ---")
    for line in markdown.splitlines():
        if line.startswith("| ") and not line.startswith("| Tool |") and not line.startswith("|---"):
            print(line)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(_main())
    except ProofRefused as exc:
        print(f"PROOF REFUSED: {exc}", file=sys.stderr)
        raise SystemExit(2) from exc
