"""Revision guard for agents/ari/skills-template/resource-threshold-response.md (v1.3.3).

Pins the containment contracts, the version agreement between the skill
frontmatter and agents/ari/skill-set.yaml, the eleven ranked reclaim classes,
the velocity trigger, and FIXTURE 6 (ceiling vs bytes).

- ``test_strict_superset_of_v1_3_3`` pins the CAPTURED v1.3.3 revision
  (tests/fixtures/resource_threshold_response/v1.3.2.md — a byte capture of
  the post-fix skill) against the live body: the live skill must contain
  every line of its own captured revision, or the body drifted without a
  re-capture — except the NAMED, exact-length list of lines the v1.3.3
  class insertion legitimately renumbered.
- ``test_v1_3_1_lineage_preserved_minus_named_exemptions`` and
  ``test_v1_2_2_lineage_preserved_minus_named_exemptions`` pin the
  INHERITED lineages against the live body, except for their own explicit,
  NAMED, exact-length exemption lists.

It also pins the EXECUTABILITY dimension of the per-class budget table: the
``Executability`` column (spelled exactly), the three-value closed
vocabulary, the class ORDER that encodes it (executable-now, then
needs-one-time-step, then not-executable), the two one-time steps the
Unblock-ruling cells must carry, and the retire rule's ROLE-based keep
membership (never a pinned literal version).
"""

from __future__ import annotations

import importlib.util
import re
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SKILL = REPO_ROOT / "agents" / "ari" / "skills-template" / "resource-threshold-response.md"
SKILL_SET = REPO_ROOT / "agents" / "ari" / "skill-set.yaml"
FIXTURE = REPO_ROOT / "tests" / "fixtures" / "resource_threshold_response" / "v1.3.3.md"
#: The PRIOR captured revision (v1.2.2) — the lineage the v1.2.2-containment
#: test pins against, minus the named Measure-block amendments.
FIXTURE_V1_2_2 = (
    REPO_ROOT / "tests" / "fixtures" / "resource_threshold_response" / "v1.2.2.md"
)
#: The VELOCITY machine whose constants the policy body must mirror (M3).
VELOCITY_PATH = REPO_ROOT / "scripts" / "maintenance" / "disk_velocity.py"
#: The machine-side per-class budget table whose numbers the policy mirrors (M5).
BUDGET_PATH = REPO_ROOT / "scripts" / "maintenance" / "disk_class_budget.py"

#: The policy body's machine-readable constant block: ``NAME = value`` lines.
POLICY_CONST_RE = re.compile(r"^(VELOCITY_[A-Z_]+) = ([0-9]+(?:\.[0-9]+)?)$")

#: The executability verdict pinned per class key — the machine-side value.
EXECUTABILITY_BY_CLASS = {
    "journald-vacuum-keep-1GiB": "needs-one-time-step",
    "orphaned-run-dir-scratch": "not-executable",
    "shakedown-fleet-tmp": "executable-now",
    "superseded-release-stage-trees": "executable-now",
    "tmp-first-level-unattended": "executable-now",
    "pytest-scratch-residue": "not-executable",
    "user-caches": "needs-one-time-step",
    "tmp-test-clones": "not-executable",
    "leak-detection": "not-executable",
    "xdg-state-share": "not-executable",
    "ephemeral-dir": "not-executable",
}
#: The rank the class order must encode (lower ranks come first).
EXECUTABILITY_RANK = {
    "executable-now": 0,
    "needs-one-time-step": 1,
    "not-executable": 2,
}
#: The class order the body states: the machine's own executability order.
CLASS_ORDER = [
    "shakedown-fleet-tmp",
    "superseded-release-stage-trees",
    "tmp-first-level-unattended",
    "journald-vacuum-keep-1GiB",
    "user-caches",
    "orphaned-run-dir-scratch",
    "pytest-scratch-residue",
    "xdg-state-share",
    "ephemeral-dir",
    "tmp-test-clones",
    "leak-detection",
]


def _budget_table_rows() -> list[tuple[str, int]]:
    """The policy body's per-class budget TABLE, as (class_key, byte_budget).

    Parsed the way the machine side parses it: the table whose header names a
    byte-budget column; the key cell is the backticked slug in the first
    column, the budget cell is the exact integer. Tables WITHOUT a
    byte-budget column (e.g. the PROTECTED PATHS table) are not the budget
    table and are skipped.
    """
    lines = SKILL.read_text().splitlines()
    header: list[str] | None = None
    rows: list[tuple[str, int]] = []
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("|") and "|" in stripped[1:]:
            cells = [c.strip() for c in stripped.strip("|").split("|")]
            if header is None:
                header = [c.lower() for c in cells]
                continue
            if all(set(c) <= set("-: ") and "-" in c for c in cells if c):
                continue
            budget_idx = next(
                (idx for idx, name in enumerate(header) if "budget" in name), None
            )
            if budget_idx is None or budget_idx >= len(cells):
                continue  # not the budget table
            key = cells[0].strip("`").strip()
            rows.append(
                (key, int(cells[budget_idx].strip().strip("`").replace(",", "")))
            )
            continue
        if header is not None and not stripped.startswith("|"):
            header = None
    return rows


def _policy_tables() -> list[tuple[list[str], list[list[str]]]]:
    """Every markdown table in the policy body as (header_cells, [row_cells, ...])."""
    tables: list[tuple[list[str], list[list[str]]]] = []
    header: list[str] | None = None
    rows: list[list[str]] = []
    for line in SKILL.read_text().splitlines():
        stripped = line.strip()
        if stripped.startswith("|") and "|" in stripped[1:]:
            cells = [c.strip() for c in stripped.strip("|").split("|")]
            if header is None:
                header = cells
                continue
            if all(set(c) <= set("-: ") and "-" in c for c in cells if c):
                continue
            rows.append(cells)
            continue
        if header is not None:
            tables.append((header, rows))
            header = None
            rows = []
    if header is not None:
        tables.append((header, rows))
    return tables


def _budget_table() -> tuple[list[str], list[list[str]]]:
    """The per-class budget table: the one whose header names a byte-budget column."""
    for header, rows in _policy_tables():
        if rows and any("budget" in c.lower() for c in header):
            return header, rows
    raise AssertionError("the policy body carries no per-class budget table")


def _policy_executability() -> dict[str, str]:
    """The policy's ``Executability`` column as {class_key: verdict}.

    Parsed the way the machine side parses it: the table whose header names
    an executability column; the key cell is the backticked slug in the
    first column, the verdict cell is the exact string.
    """
    out: dict[str, str] = {}
    for header, rows in _policy_tables():
        idx = next(
            (i for i, c in enumerate(header) if "executability" in c.lower()), None
        )
        if idx is None:
            continue
        for row in rows:
            if len(row) <= idx:
                continue
            key = row[0].strip("`").strip()
            if not key or set(key) <= set("-: "):
                continue
            out[key] = row[idx].strip().strip("`").strip()
    return out


def _narrative_classes() -> list[tuple[str, str]]:
    """(class_key, executability verdict) for the narrative class sections.

    The sections are read in document order; a class key is resolved through
    the budget table's class-name cell, which the heading carries, and the
    verdict is the heading's trailing ``— <verdict>``.
    """
    text = SKILL.read_text()
    header, rows = _budget_table()
    name_idx = 1 if len(header) > 1 and header[1].strip() else 0
    name_to_key: dict[str, str] = {}
    for row in rows:
        if len(row) > name_idx:
            name_to_key[row[name_idx].strip()] = row[0].strip("`").strip()
    out: list[tuple[str, str]] = []
    for m in re.finditer(r"^### Class (\d+) — (.+)$", text, re.M):
        heading = m.group(2)
        key = None
        for name, k in name_to_key.items():
            if heading.startswith(name):
                key = k
                break
        assert key, "narrative class heading matches no table row: %r" % heading
        em = re.search(
            r" — (executable-now|needs-one-time-step|not-executable)\s*$", heading
        )
        assert em, "narrative class states no executability verdict: %r" % heading
        out.append((key, em.group(1)))
    return out


def _frontmatter_version(text: str) -> str:
    m = re.search(r"^version:\s*(.+)$", text, re.MULTILINE)
    assert m, "frontmatter version missing"
    return m.group(1).strip().strip('"')


def _skillset_version(text: str) -> str:
    m = re.search(
        r'name:\s*resource-threshold-response\s*\n\s*version:\s*"([^"]+)"',
        text,
    )
    assert m, "skill-set.yaml version for resource-threshold-response missing"
    return m.group(1)


#: The EXACT v1.3.2 fixture lines the v1.3.3 class-insertion legitimately
#: RENUMBERED (byte-identical to the fixture lines they exempt): the eight
#: narrative headings ``### Class 3`` .. ``### Class 10`` moved to
#: ``### Class 4`` .. ``### Class 11`` when ``### Class 3 — /tmp first-level
#: dirs untouched 3 days`` was inserted at position THIRD (the executability
#: order is load-bearing: the new class is executable-now and must not
#: outrank Class 1 or Class 2, nor be outranked by needs-one-time-step).
V1_3_2_LEGITIMATE_AMENDMENTS = [
    "### Class 3 — journald, /var/log/journal — needs-one-time-step",
    "### Class 4 — user caches (~/.cache 2.55 GiB + ~/.npm 1.20 GiB + /var/cache 0.54 GiB) — needs-one-time-step",
    "### Class 5 — orphaned run-dir scratch — not-executable",
    "### Class 6 — .pytest-scratch residue in live trees — not-executable",
    "### Class 7 — ~/.local/share — not-executable",
    "### Class 8 — the `.ephemeral/` class name — not-executable",
    "### Class 9 — 36 /tmp test clones — not-executable",
    "### Class 10 — leak detection — not-executable",
    '- **Archive-first.** Anything removed under a dirty-tree policy is archived into `/home/nea/reclaim-archive/<ts>-<label>/` with a manifest; never bare.',
]


#: The EXACT v1.3.3 fixture lines the v1.3.4 edit legitimately changed
#: (byte-identical to the fixture lines they exempt): the old archive-first
#: bullet, retired in favour of the delete-not-move rule.
V1_3_3_LEGITIMATE_AMENDMENTS = [
    '- **Archive-first.** Anything removed under a dirty-tree policy is archived into `/home/nea/reclaim-archive/<ts>-<label>/` with a manifest; never bare.',
]


def test_strict_superset_of_v1_3_3():
    """The live body must contain every line of its own captured v1.3.3 revision.

    The fixture is a byte capture of the post-fix skill; a line dropped or
    changed in the live body without a RE-CAPTURE fails here.  The ONLY
    exemptions are the NAMED, EXACT-length amendments above (the old
    archive-first bullet) — the exemption list is asserted non-empty and of
    EXACT length so it can never silently widen.
    """
    fixture_lines = [ln for ln in FIXTURE.read_text().splitlines() if ln.strip()]
    new_lines = SKILL.read_text().splitlines()
    assert V1_3_3_LEGITIMATE_AMENDMENTS, "exemption list must be non-empty"
    assert len(V1_3_3_LEGITIMATE_AMENDMENTS) == 1, (
        "exemption list must stay EXACTLY 1 line — a wider list would let "
        "the v1.3.3 lineage erode silently: %r" % (V1_3_3_LEGITIMATE_AMENDMENTS,)
    )
    for ex in V1_3_3_LEGITIMATE_AMENDMENTS:
        assert ex in fixture_lines, (
            "exemption names no verbatim v1.3.3 fixture line: %r" % ex
        )
    for ln in fixture_lines:
        if ln.strip() == "version: 1.3.3":
            continue
        if ln in V1_3_3_LEGITIMATE_AMENDMENTS:
            continue
        assert ln in new_lines, "v1.3.3 line dropped from live body: %r" % ln


#: The EXACT v1.3.1 fixture lines the b13485f3d doctrine edit legitimately
#: compressed (byte-identical to the fixture lines they exempt):
#:   1. the degraded-measurement line (fixture) — the long single line was
#:      split into the compressed census-fields line plus the new doctrine
#:      lines;
#:   2. the headroom-factor line — tightened;
#:   3. the projection-band line — tightened;
#:   4. the ownership-gate line — tightened;
#:   5. the percentage-ceiling line — tightened.
V1_3_1_LEGITIMATE_AMENDMENTS = [
    "Measures NOTHING: the fence precedes connection and sampler — no dispatch ledger, no disk percentage or free bytes; a labelled DEGRADED REFUSAL, not a disk reading. A DEGRADED MEASUREMENT MUST BE LABELLED `measurement: degraded` (now IMPLEMENTED in the detector). CONSUMER RULE: gate on `measurement == \"ok\"` before reading `in_flight` as a population — degraded census fields: NULL (`in_flight` = UNKNOWN-IN-FLIGHT, never \"nothing in flight\"); the bare predicate `not in_flight and not action_needed` is TRUE (`not None` is True): `measurement` is the load-bearing gate. stdout JSON only; degraded path exits NON-ZERO rc 2 — read the JSON AND honour the rc.",
    "- HEADROOM FACTOR: 0.5 — the trigger fires at HALF the reference peak, because a trigger pinned AT the observed worst burst would miss an equally large burst with a different sawtooth shape. Half the reference peak still sits far above the ~1.3 GiB/h net average of ordinary churn, so it does not fire on the sawtooth's own noise.",
    "2. PROJECTION BAND (`low_s` .. `high_s`, equivalently `low_hours` .. `high_hours`): the SOONEST the 90% threshold can be reached (at the fastest admissible sustained rate) and the LATEST (at the net rate). This is a TIME band to the threshold and is NOT the rate band.",
    "Therefore: NEVER DELETE ANOTHER LANE'S LIVE SCRATCH. The ownership gate is an INDEPENDENT gate that NO BUDGET may bypass — a budget authorizes bytes, it never authorizes taking another lane's working state. The ownership gate is evaluated FIRST and separately, and a class budget cannot buy past it.",
    "The percentage is a CEILING; the action selects on BYTES. Confirm the rule is present: df Use% rounds UP; the true ratio is used/size and can be a full point below the ceiling; never quote the ceiling as the ratio. The action is decided on FREE BYTES calibrated to the volume size; the percentage is retained ONLY as a coarse early warning and never selects the action.",
]


def test_v1_3_1_lineage_preserved_minus_named_exemptions():
    """Every inherited v1.3.1 line survives VERBATIM, except the named amendments.

    The v1.3.1 fixture is a captured revision: this test is the lineage pin
    the v1.3.2 fixture cannot provide (a captured current revision trivially
    contains itself). The exemption list is asserted non-empty and of EXACT
    length so it can never silently widen.
    """
    fixture_v1_3_1 = (
        REPO_ROOT / "tests" / "fixtures" / "resource_threshold_response" / "v1.3.1.md"
    )
    fixture_lines = [ln for ln in fixture_v1_3_1.read_text().splitlines() if ln.strip()]
    new_lines = SKILL.read_text().splitlines()
    assert V1_3_1_LEGITIMATE_AMENDMENTS, "exemption list must be non-empty"
    assert len(V1_3_1_LEGITIMATE_AMENDMENTS) == 5, (
        "exemption list must stay EXACTLY 5 lines — a wider list would let "
        "the v1.3.1 lineage erode silently: %r" % (V1_3_1_LEGITIMATE_AMENDMENTS,)
    )
    for ex in V1_3_1_LEGITIMATE_AMENDMENTS:
        assert ex in fixture_lines, (
            "exemption names no verbatim v1.3.1 fixture line: %r" % ex
        )
    # The v1.3.3 class insertion RENUMBERED the SAME eight narrative headings
    # in this lineage too (the v1.3.1 and v1.3.2 captures carry byte-identical
    # Class 3..Class 10 headings — asserted below, so the share is PROVEN, not
    # assumed). They are one named amendment fact, so ONE named list governs
    # both lineage pins; the v1.3.1-SPECIFIC list above stays EXACTLY 5.
    assert len(V1_3_2_LEGITIMATE_AMENDMENTS) == 9, (
        "the shared V1_3_2 exemption list must stay EXACTLY 9 lines — a wider "
        "list would let the v1.3.1 lineage erode silently: %r"
        % (V1_3_2_LEGITIMATE_AMENDMENTS,)
    )
    for ex in V1_3_2_LEGITIMATE_AMENDMENTS:
        assert ex in fixture_lines, (
            "the renumbering amendment names no verbatim v1.3.1 fixture line: %r"
            % ex
        )
    for ln in fixture_lines:
        if ln.strip() == "version: 1.3.1":
            continue
        if ln in V1_3_1_LEGITIMATE_AMENDMENTS:
            continue
        if ln in V1_3_2_LEGITIMATE_AMENDMENTS:
            continue
        assert ln in new_lines, (
            "v1.3.1 lineage line dropped or changed without a named "
            "exemption: %r" % ln
        )



#: The EXACT v1.2.2 fixture lines the v1.3.1 Measure-block truth fix
#: legitimately changed (byte-identical to the fixture lines they exempt):
#:   1. the wrapper-acceptance line (fixture line 33) — the wrapper's accepted
#:      invocations are now all three forms (DB form; option-shaped-$2 no-DB
#:      fallback; usage guard on a missing/empty `$2`), and the DB-name
#:      requiredness is qualified to the DB form;
#:   2. the fallback prose line (fixture line 37) — same truth, compressed;
#:   3. the fallback coverage line (fixture line 41) — the old coverage claim
#:      ("path scan, live processes, artifact mtimes") was FALSE on all three
#:      counts; the fallback measures NOTHING (the fence precedes both the
#:      connection and the sampler), and the line now carries the
#:      implemented `measurement: degraded` promise plus the consumer rule.
V1_2_2_LEGITIMATE_AMENDMENTS = [
    "`--allow-db`/DB-name is REQUIRED — wrapper passes DB name; detector refuses any DB not allowed; never pass a live DB name. (detail: `worktree-reclaim`.)",
    "The live deployment has exactly one DB (`ensemble_prod`) — so the REQUIRED invocation above CANNOT be run when the rule needs it. Documented fallback: the same detector WITHOUT the DB argument —",
    "Covers: the path scan, live processes, artifact mtimes. Does NOT cover: the dispatch ledger (typed/legacy rows) or `token_coverage`. A DEGRADED MEASUREMENT MUST BE LABELLED `measurement: degraded` — never treated as a clean reading, never used to satisfy \"nothing is in flight\", never used to justify a relay. A degraded reading that cannot prove in-flight state is reported as unknown-in-flight — not the same as nothing in flight.",
    '- **Archive-first.** Anything removed under a dirty-tree policy is archived into `/home/nea/reclaim-archive/<ts>-<label>/` with a manifest; never bare.',
]


def test_v1_2_2_lineage_preserved_minus_named_exemptions():
    """Every inherited v1.2.2 line survives VERBATIM, except the named amendments.

    The v1.2.2 fixture is a captured revision: this test is the lineage pin
    the v1.3.1 fixture cannot provide (a captured current revision trivially
    contains itself). The exemption list is asserted non-empty and of EXACT
    length so it can never silently widen.
    """
    fixture_lines = [
        ln for ln in FIXTURE_V1_2_2.read_text().splitlines() if ln.strip()
    ]
    new_lines = SKILL.read_text().splitlines()
    assert V1_2_2_LEGITIMATE_AMENDMENTS, "exemption list must be non-empty"
    assert len(V1_2_2_LEGITIMATE_AMENDMENTS) == 4, (
        "exemption list must stay EXACTLY 4 lines — a wider list would let "
        "the v1.2.2 lineage erode silently: %r" % (V1_2_2_LEGITIMATE_AMENDMENTS,)
    )
    for ex in V1_2_2_LEGITIMATE_AMENDMENTS:
        assert ex in fixture_lines, (
            "exemption names no verbatim v1.2.2 fixture line: %r" % ex
        )
    for ln in fixture_lines:
        if ln.strip() == "version: 1.2.2":
            continue
        if ln in V1_2_2_LEGITIMATE_AMENDMENTS:
            continue
        assert ln in new_lines, (
            "v1.2.2 lineage line dropped or changed without a named "
            "exemption: %r" % ln
        )


def test_versions_agree_and_bumped():
    skill_text = SKILL.read_text()
    ss_text = SKILL_SET.read_text()
    sv = _frontmatter_version(skill_text)
    ssv = _skillset_version(ss_text)
    assert sv == ssv, "frontmatter version %s != skill-set.yaml version %s" % (sv, ssv)
    assert tuple(int(x) for x in sv.split(".")) > (1, 2, 2), "version not > 1.2.2: %s" % sv


def test_seven_ranked_classes_present():
    text = SKILL.read_text()
    fixture_text = FIXTURE_V1_2_2.read_text()
    classes = [
        ("journald", "4,664,066,048 B"),
        ("orphaned run-dir scratch", "~9.5-10 GiB"),
        ("/tmp/shakedown-fleet-*", "1,761,275,904 B"),
        ("superseded release-stage trees", "17,792,544,033 B"),
        (".pytest-scratch residue", "704,530,663 B"),
        ("user caches", "4,607,347,866 B"),
        ("/tmp test clones", "24,588,687,769 B"),
    ]
    for name, fig in classes:
        assert name in text, "class name missing: %s" % name
        assert fig in text, "byte figure missing for %s: %s" % (name, fig)
        assert name not in fixture_text, "class already present in v1.2.2: %s" % name
    assert text.count("Guard:") >= 7, "each class needs a guard statement"
    assert text.count("Unblock ruling:") >= 7, "each class needs an unblock-ruling statement"


def test_ruled_classes_carry_the_emperor_ruling_not_the_old_guard():
    """The ruled classes must NOT carry the superseded guard/unblock text.

    The Emperor ruled on four classes (2026-12-05); the stage-tree class's
    old guard ("G3 = reported, never removed") and old unblock ruling
    ("Emperor class ruling") are FALSE now and must not survive in the body.
    """
    text = SKILL.read_text()
    for stale in (
        'G3 = "reported, never removed"',
        "Emperor class ruling",
        "G3 currently makes release-stage trees permanently untouchable",
        "48h recency floor only",
    ):
        assert stale not in text, "a superseded guard/unblock survives: %r" % stale
    for ruled in (
        "standing authorization granted (Emperor ruling 2026-12-05)",
        "OVERRIDDEN for this class (Emperor ruling 2026-12-05)",
        "released from G3 (Emperor ruling 2026-12-05)",
        "never fenced — the fence decides (Emperor ruling 2026-12-05)",
    ):
        assert ruled in text, "the ruling for %r is absent from the body" % ruled


def test_the_two_new_class_keys_are_present():
    text = SKILL.read_text()
    for key in ("xdg-state-share", "ephemeral-dir"):
        assert "`%s`" % key in text, "new class key missing from the body: %s" % key
    assert "1,728,574,879 B" in text
    assert ".ephemeral/ commission (5f863964)" in text


def test_budget_table_has_eleven_rows_and_the_pinned_budgets():
    """The per-class budget TABLE carries the eleven ruled rows and their budgets."""
    text = SKILL.read_text()
    table = _budget_table_rows()
    assert len(table) == 11, "the budget table must carry exactly eleven rows, got %d" % len(table)
    assert [r[0] for r in table] == CLASS_ORDER
    budgets = {r[0]: r[1] for r in table}
    assert budgets == {
        "journald-vacuum-keep-1GiB": 1073741824,
        "orphaned-run-dir-scratch": 0,
        "shakedown-fleet-tmp": 1073741824,
        "superseded-release-stage-trees": 2688968489,
        "tmp-first-level-unattended": 0,
        "pytest-scratch-residue": 536870912,
        "user-caches": 0,
        "tmp-test-clones": 2147483648,
        "leak-detection": 0,
        "xdg-state-share": 0,
        "ephemeral-dir": 0,
    }


def test_executability_column_is_spelled_exactly_and_sits_after_the_unblock_ruling():
    """The budget table carries the column, spelled EXACTLY, in the right place."""
    header, rows = _budget_table()
    low = [c.lower() for c in header]
    assert "executability" in low, (
        "the budget table carries no Executability column: %s" % header
    )
    idx = low.index("executability")
    assert header[idx] == "Executability", (
        "the column header must be spelled EXACTLY 'Executability', got %r"
        % header[idx]
    )
    assert "unblock ruling" in low[:idx], (
        "the Executability column must come AFTER the Unblock ruling column: %s"
        % header
    )
    assert idx == len(header) - 1, (
        "the Executability column must be the LAST column of the table: %s" % header
    )
    for row in rows:
        assert len(row) == len(header), (
            "a row does not carry a cell for every column: %r" % (row,)
        )


def test_executability_column_parses_to_the_pinned_values():
    """The Executability column parses to the eleven pinned verdicts."""
    parsed = _policy_executability()
    assert set(parsed) == set(EXECUTABILITY_BY_CLASS), (
        "executability key set drift: %s" % sorted(parsed)
    )
    assert parsed == EXECUTABILITY_BY_CLASS, (
        "executability value drift: %s" % parsed
    )


def test_the_class_order_encodes_executability():
    """The class order is EXECUTABILITY order, in the table and in the narrative."""
    header, rows = _budget_table()
    table_order = [r[0].strip("`").strip() for r in rows]
    assert table_order == CLASS_ORDER, (
        "the budget table's class order changed: %s" % table_order
    )
    narrative = _narrative_classes()
    assert [k for k, _ in narrative] == CLASS_ORDER, (
        "the narrative class order does not match the table's: %s" % narrative
    )
    ranks = [EXECUTABILITY_RANK[v] for _, v in narrative]
    assert ranks == sorted(ranks), (
        "the class order does not encode executability (executable-now, then "
        "needs-one-time-step, then not-executable): %s" % narrative
    )
    # the unauthorized class does not outrank the authorized one
    assert narrative.index(("orphaned-run-dir-scratch", "not-executable")) > (
        narrative.index(("shakedown-fleet-tmp", "executable-now"))
    ), "the unauthorized orphaned-run-dir-scratch outranks the authorized class"
    # the narrative and the table state the same verdict per class
    table_exec = _policy_executability()
    for key, verdict in narrative:
        assert table_exec[key] == verdict, (
            "the narrative and the table disagree for %s: %s vs %s"
            % (key, verdict, table_exec[key])
        )
    numbers = [
        int(m.group(1))
        for m in re.finditer(r"^### Class (\d+) — ", SKILL.read_text(), re.M)
    ]
    assert numbers == list(range(1, 12)), (
        "the narrative class numbering is not consecutive: %s" % numbers
    )


def test_the_two_one_time_steps_are_carried_by_the_unblock_ruling_cells():
    """Authorization is not execution: the cells carry the ONE-TIME STEP."""
    header, rows = _budget_table()
    idx = header.index("Unblock ruling")
    cells = {r[0].strip("`").strip(): r[idx] for r in rows}
    journald = cells["journald-vacuum-keep-1GiB"]
    for needle in (
        "one-time step",
        "SystemMaxUse=1G",
        "/etc/systemd/journald.conf",
        "restart systemd-journald",
        "NOT enforced",
        "commented out",
    ):
        assert needle in journald, (
            "the journald unblock-ruling cell does not carry %r: %r"
            % (needle, journald)
        )
    caches = cells["user-caches"]
    for needle in (
        "one-time step",
        "run the fence over them",
        "fence's verdict sets the budget",
    ):
        assert needle in caches, (
            "the user-caches unblock-ruling cell does not carry %r: %r"
            % (needle, caches)
        )
    # the narrative states the same two steps
    text = SKILL.read_text()
    assert "authorization is NOT execution" in text, (
        "the journald class must say that authorization is not execution"
    )
    assert "the ONE-TIME STEP is to run the fence over them" in text, (
        "the user-caches class must carry its one-time step"
    )


def test_the_retire_rule_states_membership_by_role_never_by_a_pinned_version():
    """Keep membership is by ROLE; a retired tree needs a PROVEN successful promote."""
    text = SKILL.read_text()
    section = text.split("## Per-class budget + retire path", 1)[1].split("\n## ", 1)[0]
    for role in (
        "the CURRENT release's tree",
        "the DESIGNATED ROLLBACK TARGET's tree",
        "the STAGED, not-yet-promoted release's tree",
    ):
        assert role in section, "the retire rule does not state the keep role %r" % role
    assert "PROMOTED SUCCESSFULLY" in section, (
        "the retire rule must require the successor's successful promote"
    )
    assert "PROVEN, never inferred" in section, (
        "the retire rule must say the promote is proven, never inferred"
    )
    assert "absence from the keep roles is not proof" in section, (
        "the retire rule must reject the 'not current and not rollback' inference"
    )
    assert not re.search(r"v0\.\d+\.\d+", section), (
        "the retire section still pins a literal version: %s"
        % re.findall(r"v0\.\d+\.\d+", section)
    )
    # the rest of the retire rule and the tag-lineage precedent are intact
    assert "Tag-lineage precedent:" in section
    assert "scripts/maintenance/retire_stage_trees.sh" in section
    assert "never on a per-event human ruling" in section
    # the whole body names no release version at all — membership is by role
    assert not re.search(r"v0\.\d+\.\d+", text), (
        "the policy body still names a literal release version: %s"
        % re.findall(r"v0\.\d+\.\d+", text)
    )


def test_janitor_semantics_section_present():
    """The janitor semantics — the owner's lifecycle is the tap — are stated."""
    text = SKILL.read_text()
    assert "## JANITOR SEMANTICS" in text
    assert "THE OWNER'S LIFECYCLE IS THE TAP" in text
    assert "NEVER DELETE ANOTHER LANE'S LIVE SCRATCH" in text
    assert "ownership gate is an INDEPENDENT gate" in text
    assert "8.88 GiB" in text


def test_growth_rate_drives_the_budgets():
    """Budgets come from the GROWTH RATE, and each class names its rate."""
    text = SKILL.read_text()
    assert "BUDGETS COME FROM THE GROWTH RATE, NOT FROM ONE-TIME YIELD" in text
    assert text.count("Growth rate:") >= 7, "each class must name its growth rate"
    assert "~1.07 GiB PER PROMOTE" in text
    assert "~0.4 GiB/h" in text
    assert "~2.7 GiB recurring" in text


def test_velocity_trigger_states_window_sample_count_band():
    text = SKILL.read_text()
    assert "WINDOW" in text
    assert "SAMPLE-COUNT FLOOR" in text
    assert "21600" in text
    assert "6 h" in text
    assert "4 samples" in text
    assert "2 adjacent intervals" in text
    assert "3600" in text
    assert "13.9" in text
    assert "0.5" in text
    assert "6.95" in text
    assert "7462505676" in text
    # the machine emits a RATE band and a SEPARATE projection band
    assert "low_bytes_per_hour" in text
    assert "high_bytes_per_hour" in text
    assert "low_s" in text and "high_s" in text
    assert "1.26" in text and "6.388" in text
    assert "is_point" in text
    # the old, superseded framing must be gone
    for stale in ("2.2 h .. 24 h", "20.85", "30 minutes rolling", "3 samples minimum"):
        assert stale not in text, "stale velocity framing survived: %r" % stale
    assert "NEVER a point estimate" in text or "never a point estimate" in text.lower()


def test_fixture6_ceiling_vs_bytes():
    text = SKILL.read_text()
    assert "percentage is a CEILING" in text
    assert "action selects on BYTES" in text


def test_tmp_enumeration_refused_by_construction():
    text = SKILL.read_text()
    assert "REFUSED_ENUMERATION_ERROR" in text
    assert "BY CONSTRUCTION" in text


# ─────────────────────────────────────────────────────────────────────────────
# The drift tripwire — the policy body must mirror the CODE's constants
# ─────────────────────────────────────────────────────────────────────────────


def _load_budget_module():
    """Import scripts/maintenance/disk_class_budget.py BY PATH (M5's module).

    SKIPS EXPLICITLY when the module is absent from this tree — the sibling
    module that owns the machine-side budget table may not have merged yet.
    """
    if not BUDGET_PATH.is_file():
        pytest.skip(
            "BUDGET MODULE ABSENT on this tree: scripts/maintenance/"
            "disk_class_budget.py does not exist here (the sibling module "
            "that owns the machine-side budget table has not merged into "
            "this branch), so the policy/code budget drift tripwire cannot "
            "compare anything — the policy table is unverified until that "
            "module lands"
        )
    spec = importlib.util.spec_from_file_location("disk_class_budget_under_test", BUDGET_PATH)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _load_velocity_module():
    """Import scripts/maintenance/disk_velocity.py BY PATH (mirror of M3's test).

    SKIPS EXPLICITLY when the module is absent from this tree — the sibling
    module that owns it may not have merged yet — naming what is missing.
    """
    if not VELOCITY_PATH.is_file():
        pytest.skip(
            "VELOCITY MODULE ABSENT on this tree: scripts/maintenance/"
            "disk_velocity.py does not exist here (the sibling module that "
            "owns the velocity machine has not merged into this branch), so "
            "the policy/code drift tripwire cannot compare anything — the "
            "policy constants are unverified until that module lands"
        )
    spec = importlib.util.spec_from_file_location("disk_velocity_under_test", VELOCITY_PATH)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _policy_velocity_constants() -> dict[str, float]:
    """The constants the POLICY body states, parsed from its fenced block."""
    text = SKILL.read_text()
    assert "## Velocity trigger" in text, "the velocity trigger section is absent"
    section = text.split("## Velocity trigger", 1)[1].split("## Event-driven triggers", 1)[0]
    block = re.search(r"```text\n(.*?)```", section, re.S)
    assert block, "the velocity section carries no machine-readable ```text constant block"
    out: dict[str, float] = {}
    for line in block.group(1).splitlines():
        line = line.strip()
        if not line:
            continue
        m = POLICY_CONST_RE.match(line)
        assert m, "unparsable line in the policy constant block: %r" % line
        out[m.group(1)] = float(m.group(2))
    return out


def test_velocity_policy_constants_match_the_code():
    """DRIFT TRIPWIRE — the policy body states the CODE's constants.

    Reads the constants out of scripts/maintenance/disk_velocity.py by path
    and asserts the policy body's fenced block states the SAME names and the
    SAME values. It goes RED when the policy states a number the code does
    not use, and when the code grows a constant the policy does not mention.
    """
    velocity = _load_velocity_module()
    policy = _policy_velocity_constants()

    code_numeric = {
        name: value
        for name, value in vars(velocity).items()
        if name.startswith("VELOCITY_") and isinstance(value, (int, float))
        and not isinstance(value, bool)
    }
    assert code_numeric, "the velocity module exposes no numeric VELOCITY_* constant"
    assert set(policy) == set(code_numeric), (
        "the policy's velocity constant names %s differ from the code's %s"
        % (sorted(policy), sorted(code_numeric))
    )
    for name, value in sorted(code_numeric.items()):
        stated = policy[name]
        assert stated == pytest.approx(float(value), rel=1e-9), (
            "the policy body states %s = %s but the code uses %s"
            % (name, stated, value)
        )


def test_budget_table_policy_matches_the_code():
    """DRIFT TRIPWIRE (budget side) — the policy table mirrors M5's code.

    Imports scripts/maintenance/disk_class_budget.py BY PATH and compares the
    policy body's table against the code's BUDGET_TABLE: the class-key SET and
    the class_key -> byte_budget MAPPING must be equal. It goes RED when the
    two drift. SKIPS EXPLICITLY when the module is absent from this tree.
    """
    budget = _load_budget_module()
    policy_budgets = budget.parse_policy_byte_budgets(SKILL)
    code_budgets = {e.class_key: e.byte_budget for e in budget.BUDGET_TABLE}
    assert policy_budgets, "the policy body yielded no byte-budget mapping"
    assert set(policy_budgets) == set(code_budgets), (
        "budget-table key drift: missing=%s extra=%s"
        % (sorted(set(code_budgets) - set(policy_budgets)),
           sorted(set(policy_budgets) - set(code_budgets)))
    )
    for key, value in sorted(code_budgets.items()):
        assert policy_budgets[key] == value, (
            "byte-budget drift for %s: policy=%s code=%s"
            % (key, policy_budgets[key], value)
        )


def test_velocity_policy_names_the_code_contract_version():
    """The contract version the code declares is stated in the policy body."""
    velocity = _load_velocity_module()
    version = getattr(velocity, "VELOCITY_CONTRACT_VERSION", None)
    assert version, "the velocity module declares no VELOCITY_CONTRACT_VERSION"
    assert version in SKILL.read_text(), (
        "the policy body does not name the velocity contract version %s" % version
    )


# ─────────────────────────────────────────────────────────────────────────────
# The executability drift tripwires — the policy table against the CODE side.
# The sibling module that owns the machine-side `executability` field may not
# have merged into this tree yet; each leg below then SKIPS EXPLICITLY,
# naming what is missing, and the policy side is verified by the local
# extractor above either way.
# ─────────────────────────────────────────────────────────────────────────────


def test_policy_table_read_back_with_the_sibling_modules_own_extractor():
    """The sibling module's OWN extractor must read the policy's executability."""
    budget = _load_budget_module()
    extractor = getattr(budget, "parse_policy_executability", None)
    if extractor is None:
        pytest.skip(
            "SIBLING EXECUTABILITY EXTRACTOR ABSENT on this tree: "
            "scripts/maintenance/disk_class_budget.py does not expose "
            "parse_policy_executability() yet (the sibling module that owns "
            "the machine-side executability field has not merged into this "
            "branch), so the policy table cannot be read back with the "
            "machine's own extractor — it is unverified until that module lands"
        )
    parsed = extractor(SKILL)
    assert parsed == EXECUTABILITY_BY_CLASS, (
        "the sibling extractor read %s, not the pinned verdicts" % parsed
    )


def test_policy_executability_matches_the_code_side_field():
    """DRIFT TRIPWIRE (executability side) — the policy table mirrors the code."""
    budget = _load_budget_module()
    entries = getattr(budget, "BUDGET_TABLE", [])
    if not entries or not hasattr(entries[0], "executability"):
        pytest.skip(
            "CODE-SIDE EXECUTABILITY FIELD ABSENT on this tree: the machine-side "
            "BudgetEntry carries no 'executability' field yet (the sibling "
            "module that owns it has not merged into this branch), so the "
            "policy/code executability drift tripwire cannot compare anything "
            "— the policy's verdicts are unverified until that module lands"
        )
    code = {e.class_key: e.executability for e in entries}
    assert code == EXECUTABILITY_BY_CLASS, (
        "code-side executability differs from the pinned values: %s" % code
    )
    assert _policy_executability() == code, (
        "policy/code executability drift: %s vs %s"
        % (_policy_executability(), code)
    )


def test_the_policy_class_order_is_the_machines_executability_order():
    """The policy's class order IS the machine's executability order."""
    budget = _load_budget_module()
    sorter = getattr(budget, "sort_by_executability", None)
    if sorter is None:
        pytest.skip(
            "SIBLING EXECUTABILITY SORTER ABSENT on this tree: "
            "scripts/maintenance/disk_class_budget.py does not expose "
            "sort_by_executability() yet (the sibling module that owns the "
            "machine-side executability field has not merged into this "
            "branch), so the policy's class order cannot be compared with the "
            "machine's own order"
        )
    code_order = [e.class_key for e in sorter(budget.BUDGET_TABLE)]
    assert code_order == CLASS_ORDER, (
        "the policy's class order is not the machine's executability order: "
        "policy=%s code=%s" % (CLASS_ORDER, code_order)
    )
