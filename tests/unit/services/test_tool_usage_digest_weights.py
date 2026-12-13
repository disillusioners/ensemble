"""Weight-disclosure truthfulness suite (the weight dimension's own contract).

The digest's weight disclosure used to dress a CALL-COUNT ranking as a
cost analysis.  Three defects are pinned here:

* (a) NO LOADED COUNT — the disclosure never said how many weights were
  LOADED, so a reader could not tell a weighted ranking from a
  frequency-only one;
* (b) THE MISCOUNT BUG — the "measured vs fallback" classification was
  made by comparing the RENDERED VALUE to the 230 constant, so a tool
  whose REAL measured weight happens to be exactly 230 was misreported
  as a fallback row (and the counts could be wrong in BOTH directions);
* (c) SILENT 230 INHERITANCE — a tool absent from the artifact inherited
  the 230 average silently: the disclosure counted the fallback rows but
  never NAMED them.

The reader's contract is pinned too: the artifact states are DISTINCT
(ABSENT / UNREADABLE / MALFORMED / EMPTY / LOADED), the schema-2
envelope and the LEGACY flat map are both accepted, and an unknown
schema is REJECTED LOUDLY with a NAMED reason (the house pattern of
``allowlist_source()``).

HERMETIC (binding): the reader is pointed at ``tmp_path`` through the
documented test-only seam ``ENSEMBLE_TOOL_USAGE_ARTIFACT_DIR`` (unset in
production); the ledger is a throwaway SQLite file under ``tmp_path``.
No live artifact is modified, no live install is touched, and no
database other than the throwaway SQLite file is contacted.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlmodel import SQLModel, Session

from daemon.repositories.tool_usage.models import ToolUsageDaily
from daemon.services import tool_usage_digest as tud

#: The run date (D) and its complete previous UTC day (D-1).
RUN_DATE = "2026-11-21"
DAY_D1 = "2026-11-20"
PROJECT = "p-weights"


# ── fixture builders ───────────────────────────────────────────────────────


def _row(
    day: str,
    project_id: str,
    tool_name: str,
    agent_id: str,
    call_count: int,
) -> ToolUsageDaily:
    return ToolUsageDaily(
        day=day,
        project_id=project_id,
        tool_name=tool_name,
        agent_id=agent_id,
        call_count=call_count,
        updated_at=f"{day}T00:00:00+00:00",
    )


def _sqlite_engine(tmp_path: Path, name: str = "weights.db") -> Engine:
    """File-backed SQLite (never ``:memory:``).  Only the ledger table
    is created — the rollup issues SELECTs only."""
    engine = create_engine(
        f"sqlite:///{tmp_path / name}",
        connect_args={"check_same_thread": False},
        future=True,
    )
    SQLModel.metadata.create_all(engine, tables=[ToolUsageDaily.__table__])
    return engine


def _seed(engine: Engine, rows: list[ToolUsageDaily]) -> None:
    with Session(engine) as session:
        session.add_all(rows)
        session.commit()


def _write_artifact(artifact_dir: Path, payload: Any) -> Path:
    """Write a weight artifact into the reader's artifact dir."""
    artifact_dir.mkdir(parents=True, exist_ok=True)
    path = artifact_dir / "tool-weights.json"
    if isinstance(payload, str):
        path.write_text(payload, encoding="utf-8")
    else:
        path.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
    return path


def _point_reader_at(monkeypatch: pytest.MonkeyPatch, artifact_dir: Path) -> None:
    """Point the READER at ``artifact_dir`` through the documented
    test-only seam (``ARTIFACT_DIR_ENV``; unset in production)."""
    monkeypatch.setenv(tud.ARTIFACT_DIR_ENV, str(artifact_dir))
    # The allow-list dimension is a DIFFERENT artifact; neutralise it so
    # these legs exercise the WEIGHT dimension alone.
    monkeypatch.setattr(tud, "allowlists", lambda: {})


def _render(engine: Engine) -> tuple[dict[str, Any], str]:
    data = tud.rollup(engine, RUN_DATE)
    return data, tud.render_markdown(data, "FIXED")


def _disclosure_lines(markdown: str) -> list[str]:
    """The weight-disclosure blockquote lines of a rendered digest."""
    return [
        ln
        for ln in markdown.splitlines()
        if ln.startswith("> **Weight disclosure:**")
        or ln.startswith("> weights loaded:")
        or ln.startswith("> Fallback tools")
        or ln.startswith("> ⚠️ Weight artifact state:")
    ]


def _table_rows(markdown: str) -> dict[str, list[str]]:
    """``{tool_name: [tool, weight, calls_24h, calls_7d, score, cell]}``."""
    out: dict[str, list[str]] = {}
    for ln in markdown.splitlines():
        if not ln.startswith("| ") or ln.startswith("| Tool |"):
            continue
        cells = [c.strip() for c in ln.strip().strip("|").split("|")]
        if len(cells) == 6:
            out[cells[0]] = cells
    return out


# ── (a)+(c) the reader states are DISTINCT ────────────────────────────────


def test_an_absent_artifact_is_disclosed_loudly_and_every_row_is_230(
    monkeypatch, tmp_path
):
    """No artifact at all → ABSENT, LOUD, and every Weight is 230.

    The disclosure must SAY that the ranking is frequency-only (not a
    cost ranking) and must NAME the tools that inherit the 230 average.
    """
    artifact_dir = tmp_path / "artifacts"
    artifact_dir.mkdir(parents=True, exist_ok=True)  # EMPTY — no artifact
    _point_reader_at(monkeypatch, artifact_dir)

    src = tud.tool_weight_source()
    assert src.state == tud.WEIGHT_STATE_ABSENT
    assert src.rejection_reason, "the absent state must carry a NAMED reason"
    assert src.weights == {}
    assert src.loaded_count == 0

    engine = _sqlite_engine(tmp_path)
    _seed(
        engine,
        [
            _row(DAY_D1, PROJECT, "bash", "a", 5),
            _row(DAY_D1, PROJECT, "read_file", "a", 3),
        ],
    )
    data, md = _render(engine)

    assert data["weight_state"] == tud.WEIGHT_STATE_ABSENT
    assert data["weights_loaded"] == 0

    rows = _table_rows(md)
    assert set(rows) == {"bash", "read_file"}
    for cells in rows.values():
        assert cells[1] == "230", "every row must render the 230 fallback"

    lines = _disclosure_lines(md)
    joined = "\n".join(lines)
    assert "ABSENT" in joined
    assert "⚠️" in joined, "the degraded state must be LOUD"
    assert "frequency-only" in joined
    # (c) the fallback tools are NAMED, never silent.
    assert "bash" in joined and "read_file" in joined


def test_an_empty_artifact_is_disclosed_with_the_empty_reason(monkeypatch, tmp_path):
    """``{}`` is a VALID but EMPTY artifact — its own state, distinct from
    ABSENT and from MALFORMED."""
    artifact_dir = tmp_path / "artifacts"
    _write_artifact(artifact_dir, {})
    _point_reader_at(monkeypatch, artifact_dir)

    src = tud.tool_weight_source()
    assert src.state == tud.WEIGHT_STATE_EMPTY
    assert src.rejection_reason
    assert src.loaded_count == 0

    engine = _sqlite_engine(tmp_path)
    _seed(engine, [_row(DAY_D1, PROJECT, "bash", "a", 5)])
    data, md = _render(engine)

    assert data["weight_state"] == tud.WEIGHT_STATE_EMPTY
    joined = "\n".join(_disclosure_lines(md))
    assert "EMPTY" in joined
    assert "currently empty" in joined
    assert "frequency-only" in joined
    assert "bash" in joined, "the fallback tool must be named"
    assert _table_rows(md)["bash"][1] == "230"


def test_a_malformed_artifact_is_disclosed_with_the_malformed_reason(
    monkeypatch, tmp_path
):
    """An unknown schema version is REJECTED LOUDLY with a NAMED reason.

    It is never degraded silently into "no weights" — the reader names the
    version it found and the version it requires.
    """
    artifact_dir = tmp_path / "artifacts"
    _write_artifact(
        artifact_dir,
        {"schema_version": 7, "weights": {"bash": 500}},
    )
    _point_reader_at(monkeypatch, artifact_dir)

    src = tud.tool_weight_source()
    assert src.state == tud.WEIGHT_STATE_MALFORMED
    assert "7" in src.rejection_reason
    assert str(tud.WEIGHT_SCHEMA_VERSION) in src.rejection_reason
    assert src.weights == {}, "a rejected artifact carries NO weights"

    engine = _sqlite_engine(tmp_path)
    _seed(engine, [_row(DAY_D1, PROJECT, "bash", "a", 5)])
    data, md = _render(engine)

    assert data["weight_state"] == tud.WEIGHT_STATE_MALFORMED
    assert data["weight_state_reason"] == tud.tool_weight_source().rejection_reason
    assert "7" in data["weight_state_reason"]
    assert "2" in data["weight_state_reason"]
    joined = "\n".join(_disclosure_lines(md))
    assert "MALFORMED" in joined
    assert "REJECTED" in joined
    assert "frequency-only" in joined
    assert _table_rows(md)["bash"][1] == "230"


def test_an_artifact_that_is_not_json_is_disclosed_as_malformed(monkeypatch, tmp_path):
    """A file that is not JSON at all is MALFORMED, not EMPTY."""
    artifact_dir = tmp_path / "artifacts"
    _write_artifact(artifact_dir, "{not json at all")
    _point_reader_at(monkeypatch, artifact_dir)

    src = tud.tool_weight_source()
    assert src.state == tud.WEIGHT_STATE_MALFORMED
    assert "JSON" in src.rejection_reason


def test_an_unreadable_artifact_is_its_own_state(monkeypatch, tmp_path):
    """A file that exists but cannot be read is UNREADABLE — a third
    distinct truth, not "empty" and not "absent"."""
    artifact_dir = tmp_path / "artifacts"
    artifact_dir.mkdir(parents=True, exist_ok=True)
    blocked = artifact_dir / "tool-weights.json"
    blocked.mkdir(parents=True, exist_ok=True)  # a DIRECTORY, not a file
    _point_reader_at(monkeypatch, artifact_dir)

    src = tud.tool_weight_source()
    assert src.state == tud.WEIGHT_STATE_UNREADABLE
    assert src.rejection_reason


# ── (a) the loaded count + (c) the named fallback tools ───────────────────


def test_a_populated_artifact_names_the_loaded_count_and_the_fallback_tools(
    monkeypatch, tmp_path
):
    """The populated disclosure states HOW MANY weights were loaded and
    NAMES every tool that inherits the 230 average."""
    artifact_dir = tmp_path / "artifacts"
    _write_artifact(
        artifact_dir,
        {
            "schema_version": 2,
            "method": "synthetic fixture",
            "tokenizer": "tiktoken-ish",
            "formula": "len(json.dumps(schema))",
            "fallback_weight": 230,
            "fallback_derivation": "51218/223",
            "generated_at": "2026-11-21T01:00:00+00:00",
            "source_tree": "0" * 40,
            "weights": {"bash": 500, "read_file": 120},
            "unweighable": {"mcp_flaky_tool": "no stable schema"},
        },
    )
    _point_reader_at(monkeypatch, artifact_dir)

    src = tud.tool_weight_source()
    assert src.state == tud.WEIGHT_STATE_OK
    assert src.schema_version == 2
    assert src.weights == {"bash": 500, "read_file": 120}
    assert src.loaded_count == 2
    assert "mcp_flaky_tool" in src.unweighable

    engine = _sqlite_engine(tmp_path)
    _seed(
        engine,
        [
            _row(DAY_D1, PROJECT, "bash", "a", 5),
            _row(DAY_D1, PROJECT, "read_file", "a", 3),
            _row(DAY_D1, PROJECT, "grep_files", "a", 2),
        ],
    )
    data, md = _render(engine)

    # (a) the loaded count — the ARTIFACT's count, not the rendered rows'.
    assert data["weights_loaded"] == 2
    assert data["weight_state"] == tud.WEIGHT_STATE_OK
    joined = "\n".join(_disclosure_lines(md))
    assert "weights loaded: 2 tools" in joined

    # the section's own counts describe the section's rows.
    assert "measured weights for 2 of 3 rendered rows in this project section" in joined
    assert "1 row uses the 230-token average fallback" in joined

    # (c) the fallback tool is NAMED — never a silent 230.
    assert "grep_files" in joined
    assert "Fallback tools" in joined

    # R8: the LOADED disclosure carries the truth about what the weight IS.
    assert "> **What the Weight column IS:** the tool's PROMPT-SCHEMA SIZE in tokens — the size of the JSON schema bytes the provider receives — NOT execution cost." in md
    assert "> Score = schema weight × calls is a schema-exposure ranking, not a runtime cost ranking: spawn_instance (1365) outranks read_file (88) regardless of what either tool costs to run." in md
    # ...and those two lines are the LAST two disclosure lines.
    disclosure = [ln for ln in md.splitlines() if ln.startswith("> ")]
    assert disclosure[-2] == "> **What the Weight column IS:** the tool's PROMPT-SCHEMA SIZE in tokens — the size of the JSON schema bytes the provider receives — NOT execution cost."
    assert disclosure[-1] == "> Score = schema weight × calls is a schema-exposure ranking, not a runtime cost ranking: spawn_instance (1365) outranks read_file (88) regardless of what either tool costs to run."

    # the rendered weights are the MEASURED ones.
    rows = _table_rows(md)
    assert rows["bash"][1] == "500"
    assert rows["read_file"][1] == "120"
    assert rows["grep_files"][1] == "230"

    # the artifact's own unweighable set is exposed to the caller.
    assert data["unweighable_tools"] == ["mcp_flaky_tool"]
    assert data["weight_fallback_tools"] == ["grep_files"]


# ── (b) the MISCOUNT regression ───────────────────────────────────────────


def test_a_tool_whose_real_weight_is_exactly_230_is_counted_as_measured(
    monkeypatch, tmp_path
):
    """THE MISCOUNT REGRESSION.

    A tool whose REAL measured weight is exactly 230 renders 230 — the
    same number the fallback constant carries.  The old classification
    compared the rendered VALUE to the constant, so it called this row a
    FALLBACK row (and reported "0 of 1 measured").  The truth is
    MEMBERSHIP in the artifact: the tool IS weighed, so it is a measured
    row and the section's heading is the weighted one.
    """
    artifact_dir = tmp_path / "artifacts"
    _write_artifact(
        artifact_dir,
        {
            "schema_version": 2,
            "weights": {"exactly_230": 230},
            "unweighable": {},
        },
    )
    _point_reader_at(monkeypatch, artifact_dir)

    engine = _sqlite_engine(tmp_path)
    _seed(engine, [_row(DAY_D1, PROJECT, "exactly_230", "a", 4)])
    data, md = _render(engine)

    rows = _table_rows(md)
    assert rows["exactly_230"][1] == "230", "the rendered value is unchanged"

    joined = "\n".join(_disclosure_lines(md))
    assert "measured weights for 1 of 1 rendered rows in this project section" in joined
    assert "0 rows use the 230-token average fallback" in joined
    assert "Fallback tools (no measured weight — they inherit the 230-token average): (none)." in joined
    assert data["weight_fallback_tools"] == []
    # The heading follows the MEMBERSHIP truth, not the rendered value.
    assert data["weight_heading"] == tud.WEIGHT_HEADING
    assert tud.WEIGHT_HEADING in md


def test_a_tool_absent_from_the_artifact_is_a_fallback_row_even_at_230(
    monkeypatch, tmp_path
):
    """The OTHER direction of the miscount: an ABSENT tool renders 230
    too — but it is a FALLBACK row and must be named as one."""
    artifact_dir = tmp_path / "artifacts"
    _write_artifact(
        artifact_dir,
        {"schema_version": 2, "weights": {"other": 12}},
    )
    _point_reader_at(monkeypatch, artifact_dir)

    engine = _sqlite_engine(tmp_path)
    _seed(engine, [_row(DAY_D1, PROJECT, "absent_tool", "a", 4)])
    data, md = _render(engine)

    joined = "\n".join(_disclosure_lines(md))
    assert "measured weights for 0 of 1 rendered rows in this project section" in joined
    assert "1 row uses the 230-token average fallback" in joined
    assert "absent_tool" in joined
    assert data["weight_fallback_tools"] == ["absent_tool"]
    assert data["weight_heading"] == tud.FALLBACK_WEIGHT_HEADING


# ── the heading variant, per section ──────────────────────────────────────


def test_the_heading_variant_follows_each_section_s_own_rows(monkeypatch, tmp_path):
    """A section whose rows are ALL on the fallback carries the fallback
    heading; a section with real weights carries the weighted one."""
    artifact_dir = tmp_path / "artifacts"
    _write_artifact(
        artifact_dir,
        {"schema_version": 2, "weights": {"w_heavy": 500}},
    )
    _point_reader_at(monkeypatch, artifact_dir)

    engine = _sqlite_engine(tmp_path)
    _seed(
        engine,
        [
            _row(DAY_D1, "p-aa", "w_heavy", "a", 4),
            _row(DAY_D1, "p-aa", "w_absent", "a", 2),
            _row(DAY_D1, "p-zz", "w_absent", "a", 3),
        ],
    )
    data, md = _render(engine)

    lines = md.splitlines()
    aa_idx = lines.index("## Project: p-aa")
    zz_idx = lines.index("## Project: p-zz")

    assert lines[aa_idx + 2] == tud.WEIGHT_HEADING
    assert lines[zz_idx + 2] == tud.FALLBACK_WEIGHT_HEADING
    assert lines.count(tud.WEIGHT_HEADING) == 1
    assert lines.count(tud.FALLBACK_WEIGHT_HEADING) == 1

    assert "measured weights for 1 of 2 rendered rows in this project section" in lines[aa_idx + 3]
    assert "measured weights for 0 of 1 rendered rows in this project section" in lines[zz_idx + 3]

    # R4 leg: a HAND-BUILT rollup (no weight_heading, no weight_measured) may
    # NOT have its heading inferred from a VALUE. A row carrying no marker
    # cannot prove it is measured, so it cannot support a schema-weight
    # heading; only an explicit weight_measured=True marker can.
    hand = {
        "run_date": "2026-11-21",
        "last24_day": "2026-11-20",
        "week_days": ["2026-11-15", "2026-11-20"],
        "projects": [
            {
                "project_id": "p-hand",
                "tools": [
                    {
                        "tool_name": "t",
                        "weight": 230,
                        "calls_24h": 1,
                        "calls_7d": 2,
                        "score": 460,
                        "allow_listed_any": False,
                        "allow_listed_cell": "no",
                        "agents": [],
                    }
                ],
            }
        ],
        "zero_near_zero": [],
        "allowlist_state": "ok",
    }
    hand_md = tud.render_markdown(hand, "FIXED")
    assert tud.FALLBACK_WEIGHT_HEADING in hand_md
    assert tud.WEIGHT_HEADING not in hand_md

    hand_true = {
        "run_date": "2026-11-21",
        "last24_day": "2026-11-20",
        "week_days": ["2026-11-15", "2026-11-20"],
        "projects": [
            {
                "project_id": "p-hand",
                "tools": [
                    {
                        "tool_name": "t",
                        "weight": 230,
                        "weight_measured": True,
                        "calls_24h": 1,
                        "calls_7d": 2,
                        "score": 460,
                        "allow_listed_any": False,
                        "allow_listed_cell": "no",
                        "agents": [],
                    }
                ],
            }
        ],
        "zero_near_zero": [],
        "allowlist_state": "ok",
    }
    hand_true_md = tud.render_markdown(hand_true, "FIXED")
    assert tud.WEIGHT_HEADING in hand_true_md


# ── the legacy flat map still loads ───────────────────────────────────────


def test_a_legacy_flat_artifact_still_loads(monkeypatch, tmp_path):
    """Backward compatibility: the LEGACY flat map (``{"bash": 500}``) is
    read exactly as today's ``tool_weights()`` reads it."""
    artifact_dir = tmp_path / "artifacts"
    _write_artifact(artifact_dir, {"bash": 500, "read_file": 120})
    _point_reader_at(monkeypatch, artifact_dir)

    src = tud.tool_weight_source()
    assert src.state == tud.WEIGHT_STATE_OK
    assert src.weights == {"bash": 500, "read_file": 120}
    assert src.loaded_count == 2

    engine = _sqlite_engine(tmp_path)
    _seed(engine, [_row(DAY_D1, PROJECT, "bash", "a", 5)])
    data, md = _render(engine)

    assert data["weights_loaded"] == 2
    assert _table_rows(md)["bash"][1] == "500"
    assert "weights loaded: 2 tools" in "\n".join(_disclosure_lines(md))


def test_the_public_tool_weights_seam_never_raises(monkeypatch, tmp_path):
    """``tool_weights()`` stays the public seam other code uses: a
    missing / malformed / non-object artifact reads as an empty map."""
    artifact_dir = tmp_path / "artifacts"
    artifact_dir.mkdir(parents=True, exist_ok=True)
    _point_reader_at(monkeypatch, artifact_dir)
    assert tud.tool_weights() == {}

    _write_artifact(artifact_dir, ["nope"])
    assert tud.tool_weights() == {}

    _write_artifact(artifact_dir, {"schema_version": 2, "weights": {"bash": 500}})
    assert tud.tool_weights() == {"bash": 500}


def test_a_non_positive_weight_is_not_a_weight(monkeypatch, tmp_path):
    """A zero (or negative) weight is NOT a weight: the tool is named as
    unweighable and inherits the fallback — it is never counted as
    measured."""
    artifact_dir = tmp_path / "artifacts"
    _write_artifact(
        artifact_dir,
        {"schema_version": 2, "weights": {"zero_tool": 0, "bash": 500}},
    )
    _point_reader_at(monkeypatch, artifact_dir)

    src = tud.tool_weight_source()
    assert src.weights == {"bash": 500}
    assert src.loaded_count == 1
    assert "zero_tool" in src.unweighable

    engine = _sqlite_engine(tmp_path)
    _seed(engine, [_row(DAY_D1, PROJECT, "zero_tool", "a", 4)])
    data, md = _render(engine)

    assert data["weights_loaded"] == 1
    assert data["weight_fallback_tools"] == ["zero_tool"]
    assert _table_rows(md)["zero_tool"][1] == "230"


def test_the_disclosure_is_deterministic(monkeypatch, tmp_path):
    """Two renders over one fixture are byte-identical (the disclosure
    carries no clock and no unordered set)."""
    artifact_dir = tmp_path / "artifacts"
    _write_artifact(
        artifact_dir,
        {"schema_version": 2, "weights": {"bash": 500, "read_file": 120}},
    )
    _point_reader_at(monkeypatch, artifact_dir)

    engine = _sqlite_engine(tmp_path)
    _seed(
        engine,
        [
            _row(DAY_D1, PROJECT, "bash", "a", 5),
            _row(DAY_D1, PROJECT, "read_file", "a", 3),
            _row(DAY_D1, PROJECT, "grep_files", "a", 2),
        ],
    )
    first = tud.render_markdown(tud.rollup(engine, RUN_DATE), "FIXED")
    second = tud.render_markdown(tud.rollup(engine, RUN_DATE), "FIXED")
    assert first == second


def test_the_rollup_body_reads_no_clock_no_rng_and_no_registry():
    """The determinism invariant (§3.4) is structural: the weight facts
    must not introduce a wall-clock, an RNG or a live-registry read."""
    import inspect

    source = inspect.getsource(tud.rollup)
    assert "datetime.now" not in source
    assert "time.time" not in source
    assert ".now(" not in source
    assert "random" not in source
    assert "os.environ" not in source
    assert "getenv" not in source
    assert "tool_weights()" in source
