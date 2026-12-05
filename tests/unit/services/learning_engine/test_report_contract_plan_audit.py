"""Phase 2 — THE STATIC PINS: the census, the migrations, the relocation audit.

Covers G2.12 (this phase changed no family, no flip, no table, no
column) and G2.13 (the relocation is complete and auditable).

These gates are READ-ONLY over the plan set and the tree: the plan
files are never edited, only read.
"""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path


#: The repo root, resolved from THIS FILE's own path.
REPO_ROOT = Path(__file__).resolve().parents[4]

#: The phase's static baseline (the commit this phase started from).
BASELINE = "a6d80a8d6"

#: The plan directory — OVERRIDABLE.
#:
#: The pack's G2.13 mutation leg must relocate a decision row's body in
#: P5's section 3 and prove the audit goes RED — but the REAL plan files
#: are NEVER edited. The leg therefore points this at a ``mktemp`` COPY of
#: the plan set through ``LEARNING_ENGINE_PLAN_DIR``. With the variable
#: unset (the normal case) the plan set is read from the repository, so
#: the default behaviour is unchanged.
PLAN_DIR = Path(
    os.environ.get("LEARNING_ENGINE_PLAN_DIR")
    or (REPO_ROOT / ".agents" / "shared" / "planning" / "learning-engine")
)
PHASE2_PLAN = PLAN_DIR / "phase2-plan.md"
PHASE5_PLAN = PLAN_DIR / "phase5-plan.md"

#: The TEN relocated decision ids (phase2-plan.md §11.1).
RELOCATED_IDS = (
    "D5.3",
    "D5.10",
    "D5.11",
    "D5.12",
    "D5.17",
    "D5.18",
    "D5.19",
    "D5.20",
    "D5.21",
    "D5.22",
)

#: The SIX that stay as DECISION ROWS in P2's §3 (the other four are
#: re-issued under a new id and keep the old id as their anchor).
RELOCATED_AS_ROWS = ("D5.3", "D5.10", "D5.11", "D5.12", "D5.17", "D5.18")

#: The FOUR re-issued under a new id (phase2-plan.md §11.1).
RELOCATED_AS_MAPPINGS = (
    ("D5.19", "D2.4"),
    ("D5.20", "D2.10"),
    ("D5.21", "D2.12"),
    ("D5.22", "D2.1"),
)

#: The SIXTEEN that stay in P5 (phase2-plan.md §11.2).
STAYING_IDS = (
    "D5.1",
    "D5.2",
    "D5.4",
    "D5.4a",
    "D5.5",
    "D5.6",
    "D5.7",
    "D5.8",
    "D5.9",
    "D5.13",
    "D5.14",
    "D5.15",
    "D5.16",
    "D5.23",
    "D5.24",
    "D5.25",
)

#: The TWENTY-SIX ids the relocation partitions.
def _sort_key(decision_id: str):
    match = re.match(r"D(\d+)\.(\d+)(a?)", decision_id)
    assert match, decision_id
    return int(match.group(1)), int(match.group(2)), match.group(3)


ALL_26 = tuple(sorted(set(RELOCATED_IDS) | set(STAYING_IDS), key=_sort_key))


def _git(*args: str) -> str:
    proc = subprocess.run(
        ["git", *args], cwd=str(REPO_ROOT), capture_output=True, text=True, timeout=120
    )
    assert proc.returncode == 0, "git %s failed: %s" % (" ".join(args), proc.stderr.strip())
    return proc.stdout


def _read(path: Path) -> str:
    assert path.is_file(), "the plan file is missing: %s" % path
    return path.read_text(encoding="utf-8")


def _section(text: str, start_marker: str, end_marker: str) -> str:
    start = text.index(start_marker)
    end = text.index(end_marker, start + 1)
    return text[start:end]


def _relocated_rows(text: str) -> list[tuple[str, str]]:
    """§11.1 — the RELOCATED TO P2 table's rows as ``(decision_id, new_home)``.

    Parsed from the plan: the id is the FIRST cell of a table row and the
    new home is the THIRD cell. The header row and the separator row carry
    no ``**D5.x**`` id and are therefore skipped by the same pattern.
    """
    section = _section(text, "### 11.1 RELOCATED", "### 11.2 STAYS")
    rows: list[tuple[str, str]] = []
    for line in section.splitlines():
        stripped = line.strip()
        if not stripped.startswith("|"):
            continue
        cells = stripped.split("|")
        match = re.match(r"\*\*(D5\.\d+a?)\*\*", cells[1].strip())
        if match:
            rows.append((match.group(1), cells[3].strip()))
    return rows


def _staying_ids(text: str) -> set[str]:
    """§11.2 — the backticked ``D5.x`` ids of the STAYS-IN-P5 paragraph."""
    section = _section(text, "### 11.2 STAYS", "### 11.3")
    return set(re.findall(r"`(D5\.\d+a?)`", section))


# ── G2.12 — no family, no flip, no table, no column ───────────────────


def test_g2_12_the_family_census_is_unchanged():
    from daemon.services.metrics_query.wiring import adjudication

    # RE-BASELINED 29 / 19 → 30 / 20 (learning-engine P3 T3.5, 2026-12-03):
    # P2 changed no family (its gate held at 29 / 19); the program's
    # SINGLE +1 is P3's ``learning_engine_cost`` (D2.14 / D5.13), so this
    # census literal follows the registry exactly once. A second +1 from
    # any other phase is RED here.
    assert len(adjudication.CATALOG_FAMILY_VERDICTS) == 30
    assert len(adjudication.REGISTERED_FAMILIES) == 20


def test_g2_12_the_metrics_kill_switch_reads_its_unoverridden_default(monkeypatch):
    from daemon.services import settings_service

    monkeypatch.delenv("LIMITS_METRICS_ENABLED", raising=False)
    resolved = settings_service.resolve("limits.metrics_enabled", None, None)
    assert resolved["value"] is False, resolved
    assert resolved["source"] == "default", resolved
    assert settings_service.MANAGED_KEYS["limits.metrics_enabled"].default is False


#: RE-BASELINED (learning-engine P3 / T3.1, 2026-12-03): P2 added NO
#: table, but P3 DID — the M1 token ledger. A phase-scoped gate cannot
#: forbid a LATER phase's table, so the two gates below now pin what
#: is STILL true and what the house rule actually demands:
#:
#: * no migration that existed at the P2 baseline was modified or
#:   removed, and every added migration is a DECLARED later-phase file;
#: * every changed path under ``daemon/migrations/`` or
#:   ``daemon/repositories/`` belongs to a DECLARED later-phase
#:   surface, and the M1 table ships its OWN ``.sql`` file (the house
#:   rule: "every new SQLModel table requires its own ``*.sql`` file").
#:
#: A later phase (P4's receipt ledger) EXTENDS the declared list.
#:
#: EXTENDED AGAIN (learning-engine P4 / T4.1 + T4.4, 2026-12-04): P4
#: adds NO table — it adds TWO COLUMNS to EXISTING tables
#: (``pok_write_gate_ledger.instance_id`` and
#: ``engine_runs.instance_id``). Each column rides its OWN ``.sql``
#: file (the same house rule), and the three repository files P4
#: touches are declared below.
DECLARED_LATER_MIGRATIONS = (
    "daemon/migrations/versions/20261203_224715_create_llm_token_ledger.sql",
    "daemon/migrations/versions/20261204_192500_add_pok_ledger_instance_id.sql",
    "daemon/migrations/versions/20261204_193000_add_engine_runs_instance_id.sql",
)
DECLARED_LATER_REPOSITORY_SURFACES = (
    "daemon/repositories/llm_token_ledger/",
    # ── Phase 4 (T4.1 / T4.4 / T4.8): the ledger column + index, the
    #    ledger read surface, and the engine run's column.
    "daemon/repositories/pok/models.py",
    "daemon/repositories/pok/repository.py",
    "daemon/repositories/engine/models.py",
)


def _changed_paths_under(*paths: str) -> set[str]:
    """The paths under ``paths`` that differ from the baseline.

    TWO SOURCES, UNIONED — each sees what the other cannot:

    * ``git status --porcelain`` — the WORKING TREE: tracked
      modifications AND untracked files (the census diff cannot see an
      untracked artefact at all);
    * ``git diff --name-only <BASELINE>`` — everything COMMITTED since
      the baseline, which the working-tree status CANNOT see (a
      committed change is no longer "modified", so the porcelain form
      alone is a FALSE GREEN for it).

    The union is what makes the gate see an uncommitted edit AND a
    committed one. (This restores the ORIGINAL pin's baseline diff —
    the porcelain-only form silently dropped it.)
    """
    out: set[str] = set()
    for line in _git("status", "--porcelain", "--", *paths).splitlines():
        path = line[3:].strip()
        if " -> " in path:
            path = path.split(" -> ", 1)[1]
        out.add(path)
    for line in _git("diff", "--name-only", BASELINE, "--", *paths).splitlines():
        path = line.strip()
        if path:
            out.add(path)
    return out


def test_g2_12_the_migrations_directory_is_unchanged():
    """MUTATION (delete or rewrite a baseline migration): red."""
    baseline = [
        line
        for line in _git("ls-tree", "-r", "--name-only", BASELINE, "--", "daemon/migrations/versions/").splitlines()
        if line.endswith(".sql")
    ]
    current = sorted(
        str(path.relative_to(REPO_ROOT))
        for path in (REPO_ROOT / "daemon" / "migrations" / "versions").glob("*.sql")
    )
    # No baseline migration was removed.
    assert not (set(baseline) - set(current)), "a baseline migration was removed"
    # Every ADDED migration is a declared later-phase file.
    added = sorted(set(current) - set(baseline))
    assert added == sorted(DECLARED_LATER_MIGRATIONS), (
        f"an undeclared migration was added: {added}"
    )


def test_g2_12_no_migration_and_no_model_file_is_touched():
    """MUTATION (touch an undeclared migration or model): red."""
    changed = _changed_paths_under("daemon/migrations/", "daemon/repositories/")
    undeclared = {
        path
        for path in changed
        if path not in DECLARED_LATER_MIGRATIONS
        and not any(
            path.startswith(prefix)
            for prefix in DECLARED_LATER_REPOSITORY_SURFACES
        )
    }
    assert not undeclared, (
        "an undeclared migration / repository model changed:\n%s" % undeclared
    )
    # The house rule: the M1 table ships its OWN migration file.
    m1_migration = (
        REPO_ROOT
        / "daemon"
        / "migrations"
        / "versions"
        / "20261203_224715_create_llm_token_ledger.sql"
    )
    assert m1_migration.is_file()
    assert "llm_token_ledger" in m1_migration.read_text(encoding="utf-8")


def test_g2_12_the_job_metrics_block_shape_is_unchanged():
    from daemon.services.maintenance import MaintenanceService

    service = MaintenanceService()

    async def _noop():
        return None

    service.register("checkpoint_cleanup", min_interval_hours=1.0, execute_fn=_noop)
    metrics = service.job_metrics()
    assert set(metrics) == {"checkpoint_cleanup"}
    block = metrics["checkpoint_cleanup"]
    assert set(block) == {"last_success_ts", "consecutive_skips"}


def test_g2_12_the_job_metrics_block_shape_assertion_has_teeth():
    """A field ADDED to the block must break the pin.

    The FIRST assertion is the load-bearing one: it reads the REAL block,
    so a repository change can make it fail. The widening demonstration
    that follows is a COROLLARY of the pin's set equality — on its own it
    was an always-true assertion (a tautology no repository change could
    ever break), which is why the real pin is asserted first.
    """
    from daemon.services.maintenance import MaintenanceService

    service = MaintenanceService()

    async def _noop():
        return None

    service.register("checkpoint_cleanup", min_interval_hours=1.0, execute_fn=_noop)
    block = service.job_metrics()["checkpoint_cleanup"]
    assert set(block) == {"last_success_ts", "consecutive_skips"}, block
    widened = dict(block, extra_field=1)
    assert set(widened) != {"last_success_ts", "consecutive_skips"}


# ── G2.13 — the relocation is complete and auditable ──────────────────


def test_g2_13_the_six_relocated_decision_rows_are_in_phase2():
    text = _read(PHASE2_PLAN)
    section = _section(text, "## 3. Decisions", "## 4. Task decomposition")
    for decision_id in RELOCATED_AS_ROWS:
        row = "| **%s**" % decision_id
        assert row in section, "phase2 §3 carries no decision row for %s" % decision_id


def test_g2_13_the_four_relocated_mappings_are_in_phase2():
    text = _read(PHASE2_PLAN)
    mapping = _section(text, "### 11.1 RELOCATED", "### 11.2 STAYS")
    for old_id, new_id in RELOCATED_AS_MAPPINGS:
        assert "**%s**" % old_id in mapping, old_id
        assert new_id in mapping, new_id


def test_g2_13_every_relocated_id_is_resolvable_in_phase2():
    text = _read(PHASE2_PLAN)
    for decision_id in RELOCATED_IDS:
        assert decision_id in text, decision_id


def test_g2_13_p5s_decision_table_no_longer_carries_the_ten_as_its_own():
    text = _read(PHASE5_PLAN)
    section = _section(text, "## 3. Decisions", "### 3.1")
    for decision_id in RELOCATED_IDS:
        row = _decision_row(section, decision_id)
        assert row is not None, "P5 §3 carries no row for %s" % decision_id
        assert "relocated to P2" in row, "%s is still carried as P5's own decision" % decision_id


def test_g2_13_the_sixteen_that_stay_are_p5s_own_and_are_not_relocated():
    text = _read(PHASE5_PLAN)
    section = _section(text, "## 3. Decisions", "### 3.1")
    for decision_id in STAYING_IDS:
        row = _decision_row(section, decision_id)
        assert row is not None, "P5 §3 carries no row for %s" % decision_id
        assert "relocated to P2" not in row, "%s must stay P5's own decision" % decision_id


def test_g2_13_the_ten_and_the_sixteen_partition_the_twenty_six_exactly():
    """The partition is READ FROM THE PLAN — the constants are a cross-check.

    The prior version compared ``RELOCATED_IDS`` with ``STAYING_IDS`` — two
    constants declared a few lines above in THIS file — and read NO file.
    Only a hand-edit of those constants could ever redden it: an assertion
    that cannot fail. Both sets are now PARSED from phase2-plan.md §11.1
    (the ten ``| **D5.x** |`` rows) and §11.2 (the sixteen backticked ids),
    so a change to the PLAN moves the assertion; the constants survive only
    as a cross-check against the parse.
    """
    text = _read(PHASE2_PLAN)
    parsed_relocated = {decision_id for decision_id, _home in _relocated_rows(text)}
    parsed_staying = _staying_ids(text)

    # the PARSE is the subject; the constants are the cross-check
    assert parsed_relocated == set(RELOCATED_IDS), sorted(
        parsed_relocated ^ set(RELOCATED_IDS)
    )
    assert parsed_staying == set(STAYING_IDS), sorted(parsed_staying ^ set(STAYING_IDS))

    # the partition itself, over the PARSED sets
    assert parsed_relocated & parsed_staying == set(), sorted(
        parsed_relocated & parsed_staying
    )
    assert len(parsed_relocated | parsed_staying) == 26, sorted(
        parsed_relocated | parsed_staying
    )

    # every relocated id is RESOLVABLE in P2: either a §3 decision row or a
    # §11.1 mapping onto a D2.x id.
    section3 = _section(text, "## 3. Decisions", "## 4. Task decomposition")
    homes = dict(_relocated_rows(text))
    for decision_id in sorted(parsed_relocated):
        as_row = "| **%s**" % decision_id in section3
        as_mapping = bool(re.findall(r"D2\.\d+", homes.get(decision_id, "")))
        assert as_row or as_mapping, (
            "%s is neither a §3 decision row nor a §11.1 D2.x mapping" % decision_id
        )


def test_g2_13_the_two_documents_agree_on_the_sixteen_that_stay():
    text = _read(PHASE2_PLAN)
    section = _section(text, "### 11.2 STAYS", "### 11.3")
    declared = set(re.findall(r"D5\.\d+a?", section))
    assert declared == set(STAYING_IDS), declared ^ set(STAYING_IDS)


def _decision_row(section: str, decision_id: str) -> str | None:
    for line in section.splitlines():
        if not line.startswith("|"):
            continue
        first = line.split("|")[1].strip()
        if first == decision_id:
            return line
    return None
