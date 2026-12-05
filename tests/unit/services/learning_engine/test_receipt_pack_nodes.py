"""G4.x — the PACK NODES: the dedicated nodes the gate pack needs.

WHY THIS FILE EXISTS
====================
The Phase-4 gate pack (``test/packs/learning_engine_receipt_unit_test.sh``)
must be able to point a node at the FARM — a mutated COPY of the tree —
so a mutation leg can prove the mutated copy was the one under test.
The Phase-4 test files read their subject from the REPOSITORY ROOT
(``REPO_ROOT = Path(__file__).resolve().parents[4]``), so a farm
mutation to a SOURCE file is invisible to them.

These nodes are therefore TREE-SCOPED: the subject is read from

* ``LE_RECEIPT_PACK_TREE_ROOT`` — the tree to scan (default: the
  repository root). In the authoritative legs it is the worktree; in a
  mutation leg it is the farm.
* ``LE_RECEIPT_PACK_DELTA_PATHS_FILE`` — a file holding the newline
  separated RELATIVE paths of Phase 4's delta (default: the lane-base
  git delta of the tree root).

Nothing here is a NEW gate: each node restates a gate the Phase-4
contract already names, in the tree-scoped shape the pack needs.

THE GATES
=========
* G4.1 — the model's ``instance_id`` column and its index; the
  PostgreSQL mirror's ``IF NOT EXISTS`` pair and its position BEFORE
  the shared statement loop (source-text pins, tree-scoped).
* G4.9 — the carrier table EQUALS the tree-derived set (AST
  set-equality, tree-scoped: a 16th constant in the FARM turns it RED).
* G4.13 — Phase 4's engine-core footprint is EXACTLY the declared list.
* G4.14 — Phase 4's delta arms NOTHING (comments and strings stripped
  by a TOKENIZER, so prose never trips the scan).

Fence discipline: no daemon boot, no live store, no network. The
tree-scoped nodes read files; the module-scoped ones import PURE data
modules.
"""

from __future__ import annotations

import io
import os
import pathlib
import re
import subprocess
import tokenize

from daemon.repositories.pok.models import POKWriteGateLedger
from daemon.services.learning_engine import carriers

REPO_ROOT = pathlib.Path(__file__).resolve().parents[4]

#: The lane base — Phase 4's delta is measured against it.
LANE_BASE = "856e9944f"

#: The index name the 3-site pin binds (byte-identical in the model,
#: the ``.sql`` file and the PostgreSQL mirror).
POK_INDEX_NAME = "idx_pok_ledger_instance_id"

#: G4.13 — the EXACT engine-core footprint Phase 4 may touch.
EXPECTED_ENGINE_CORE = frozenset(
    {
        "daemon/services/engine/state.py",
        "daemon/services/engine/execution.py",
    }
)

#: G4.14 — the arming tokens the plan names. ``arm(`` is matched as a
#: word-bounded CALL (``warm(`` must not trip it).
ARMING_TOKENS = (
    "resolve_arming",
    "configure_repository",
    "ENSEMBLE_LEARNING_ENGINE_ENABLED",
)

#: The delta files that can hold a call site. A ``.md`` or a ``.sql``
#: cannot.
SOURCE_SUFFIXES = (".py", ".sh")


# ── the tree-scoped inputs ────────────────────────────────────────────


def _tree_root() -> pathlib.Path:
    """The tree this node's subject lives in."""
    raw = os.environ.get("LE_RECEIPT_PACK_TREE_ROOT", "").strip()
    return pathlib.Path(raw) if raw else REPO_ROOT


def _delta_paths(root: pathlib.Path) -> list[str]:
    """Phase 4's delta paths, RELATIVE to the tree root.

    The default is the UNION of the committed, the working tree and the
    UNTRACKED: ``git diff`` alone cannot see an untracked file, and the
    three new census modules are exactly the kind of file a delta-only
    scan would miss.  The pack passes the same union explicitly (so the
    farm legs measure the farm's tree), and this default keeps the node
    correct when it is run on its own.
    """
    raw = os.environ.get("LE_RECEIPT_PACK_DELTA_PATHS_FILE", "").strip()
    if raw:
        text = pathlib.Path(raw).read_text(encoding="utf-8")
        return [line.strip() for line in text.splitlines() if line.strip()]
    status = subprocess.run(
        ["git", "status", "--porcelain", "--untracked-files=all"],
        cwd=root,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    diff = subprocess.run(
        ["git", "diff", "--name-only", LANE_BASE],
        cwd=root,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    paths = []
    for line in status.splitlines():
        if len(line) > 3:
            paths.append(line[3:].strip())
    for line in diff.splitlines():
        if line.strip():
            paths.append(line.strip())
    return sorted(set(paths))


def _strip_shell(source: str) -> str:
    """The source with its COMMENTS and QUOTED STRINGS removed.

    A shell file cannot be tokenized as Python, so the tokenize-based
    stripper does not apply to it.  A line-based state machine does:
    an unquoted ``#`` starts a comment (the rest of the line is prose)
    and a quoted span is a string (a call site inside a quoted span is
    data, not code).  The stripper is deliberately CONSERVATIVE: it
    removes MORE than the tokenize stripper would, so prose can never
    trip the scan — and a real call site in shell code is never inside
    a quoted span.
    """
    out: list[str] = []
    for raw in source.splitlines():
        in_single = False
        in_double = False
        cut = len(raw)
        index = 0
        while index < len(raw):
            char = raw[index]
            if in_single:
                if char == "'":
                    in_single = False
            elif in_double:
                if char == "\\":
                    index += 2
                    continue
                if char == '"':
                    in_double = False
            else:
                if char == "'":
                    in_single = True
                elif char == '"':
                    in_double = True
                elif char == "#":
                    cut = index
                    break
            index += 1
        out.append(raw[:cut])
    return "\n".join(out)


def _strip_prose(source: str, suffix: str) -> str | None:
    """The source with its COMMENTS and STRINGS removed.

    ``None`` means the file's tokens are UNKNOWN — the scan cannot
    conclude anything about it.  The UNKNOWN case is CONSERVATIVE and
    never degrades to "no hits": a file that will not tokenize is
    NAMED and the gate refuses to call the delta clean (the tree's own
    call-site scanner makes the same choice — an untokenizable source
    is reported, not silently passed).
    """
    if suffix == ".sh":
        return _strip_shell(source)
    if suffix != ".py":
        return None
    kept: list[str] = []
    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(source).readline))
    except (tokenize.TokenError, IndentationError, SyntaxError):
        return None
    for token in tokens:
        name = tokenize.tok_name[token.type]
        if name in ("COMMENT", "STRING", "FSTRING_MIDDLE"):
            continue
        kept.append(token.string)
    return "\n".join(kept)


# ── G4.1 — the model and the PostgreSQL mirror ────────────────────────


def test_pack_g4_1_the_model_declares_the_ledger_column() -> None:
    """G4.1 — the model's ``instance_id`` column exists and is NULLABLE.

    MUTATION (drop the column from the model): the set differs ⇒ red.
    """
    names = [column.name for column in POKWriteGateLedger.__table__.columns]
    assert "instance_id" in names, names
    column = POKWriteGateLedger.__table__.columns["instance_id"]
    assert column.nullable is True


def test_pack_g4_1_the_model_declares_the_ledger_index() -> None:
    """G4.1 — the model's index exists, is NON-UNIQUE and UNPREDICATED.

    MUTATION (drop the index from the model): the set differs ⇒ red.
    """
    indexes = {
        index.name: index
        for index in POKWriteGateLedger.__table__.indexes
    }
    assert POK_INDEX_NAME in indexes, sorted(indexes)
    index = indexes[POK_INDEX_NAME]
    assert index.unique is False
    assert not getattr(index, "dialect_options", {}).get("sqlite_where", None)


def _ensure_body(root: pathlib.Path) -> str:
    """The body of ``_ensure_postgres_columns`` in ``daemon/manager.py``."""
    source = (root / "daemon" / "manager.py").read_text(encoding="utf-8")
    start = source.index("def _ensure_postgres_columns")
    body = source[start:]
    return body.split("\n    def ", 1)[0]


def test_pack_g4_1_the_mirror_statements_are_idempotent() -> None:
    """G4.1 — the mirror's statements carry ``IF NOT EXISTS``.

    MUTATION (remove ``IF NOT EXISTS``): the assertion fails ⇒ red.

    SOURCE-TEXT pin: there is no PostgreSQL in this suite, so the
    mirror's runtime idempotency is proved at the source level only
    (a labelled limit, carried in the pack's report).
    """
    body = _ensure_body(_tree_root())
    assert (
        "ALTER TABLE pok_write_gate_ledger ADD COLUMN IF NOT EXISTS " in body
    )
    assert f"CREATE INDEX IF NOT EXISTS {POK_INDEX_NAME} " in body
    assert (
        "ALTER TABLE engine_runs ADD COLUMN IF NOT EXISTS instance_id TEXT" in body
    )


def test_pack_g4_1_the_mirror_statements_precede_the_shared_loop() -> None:
    """G4.1 — the mirror rides the SHARED statement loop.

    MUTATION (hand-execute the mirror outside the loop): the assertion
    fails ⇒ red.  The loop is located by an ANCHORED regex so a
    COMMENT quoting the loop's text cannot be mistaken for the loop.
    """
    root = _tree_root()
    source = (root / "daemon" / "manager.py").read_text(encoding="utf-8")
    start = source.index("def _ensure_postgres_columns")
    mirror_at = source.index(
        "ALTER TABLE pok_write_gate_ledger ADD COLUMN IF NOT EXISTS", start
    )
    engine_mirror_at = source.index(
        "ALTER TABLE engine_runs ADD COLUMN IF NOT EXISTS", start
    )
    loop = re.search(r"^\s+for stmt in statements:", source[start:], re.M)
    assert loop is not None, "the shared statement loop must exist"
    loop_at = start + loop.start()
    assert mirror_at < loop_at
    assert engine_mirror_at < loop_at
    assert "conn.execute(text(stmt))" in source[loop_at : loop_at + 200]


# ── G4.9 — the carrier table equals the tree ─────────────────────────


def test_pack_g4_9_the_table_equals_the_derived_set() -> None:
    """G4.9 — the table's (constant, kind) pairs EQUAL the derived set.

    MUTATION (add a 16th constant in the FARM): the sets differ ⇒ red.

    The derivation is AST-based (``carriers.derive_context_kinds``), so
    it reads CONSTANT NAMES bound to CONSTANT STRING values — not text.
    """
    root = _tree_root()
    derived = carriers.derive_context_kinds(root)
    derived_pairs = {(row["constant"], row["kind"]) for row in derived}
    table_pairs = {(row["constant"], row["kind"]) for row in carriers.CONTEXT_KINDS}
    assert derived_pairs == table_pairs, sorted(
        derived_pairs.symmetric_difference(table_pairs)
    )
    assert len(table_pairs) == 15


# ── G4.13 — the engine-core footprint ────────────────────────────────


def test_pack_g4_13_the_engine_core_footprint_is_the_declared_set() -> None:
    """G4.13 — the engine-core footprint is a CLOSED list.

    MUTATION (add a third engine-core file, even a comment-only one):
    the set differs ⇒ red.

    Every engine-core path in the delta must EXIST under the tree root:
    a phantom path must not be able to flip the set.
    """
    root = _tree_root()
    delta = _delta_paths(root)
    engine_paths = {
        path for path in delta if path.startswith("daemon/services/engine/")
    }
    for path in sorted(engine_paths):
        assert (root / path).exists(), f"the delta path does not exist: {path}"
    assert engine_paths == set(EXPECTED_ENGINE_CORE), sorted(engine_paths)


# ── G4.14 — the delta arms nothing ───────────────────────────────────


#: G4.14(iii) — the ONLY learning-engine files Phase 4's delta may
#: touch: the three census modules this phase adds.
DECLARED_LEARNING_ENGINE = frozenset(
    {
        "daemon/services/learning_engine/arbitration_gap.py",
        "daemon/services/learning_engine/carriers.py",
        "daemon/services/learning_engine/receipt_coverage.py",
    }
)


def test_pack_g4_14_the_learning_engine_delta_is_the_declared_set() -> None:
    """G4.14(iii) — Phase 4 touches NO learning-engine file other than
    the DECLARED ones.

    The Phase-4 census modules are the declared additions; every other
    file under ``daemon/services/learning_engine/`` belongs to an
    earlier phase and must be untouched by this phase's delta.

    NOTE: the sibling node ``test_phase4_touches_no_learning_engine_file``
    measures the delta with ``git diff`` alone, which cannot see an
    UNTRACKED file — so it passes vacuously for the three new census
    modules.  This node measures the UNION delta (committed + working
    tree + untracked), which can.
    """
    root = _tree_root()
    delta = _delta_paths(root)
    touched = {
        path for path in delta if path.startswith("daemon/services/learning_engine/")
    }
    assert touched == set(DECLARED_LEARNING_ENGINE), sorted(touched)


# ── G4.8 — the arbitration proof of absence ───────────────────────────


def test_pack_g4_8_the_proof_of_absence_holds_by_shape() -> None:
    """G4.8 — the proof of absence is asserted BY SHAPE, not by a count.

    The tree's OWN tokenize-based checker decides: the module's declared
    file set, its own patterns, and its own ``verify_absence`` runner.
    The pack NEVER hard-codes the file list and NEVER hard-codes a hit
    count — it asserts the SHAPE the plan binds on: ZERO CODE-token
    matches over the declared set (a hit in a comment or a string is
    prose, not logic).

    The four carriers and the second instance are named by the module;
    this node checks they are present and that the second instance stays
    labelled RELAYED (a claim that cannot be measured in the tree is
    never presented as a measurement).
    """
    from daemon.services.learning_engine import arbitration_gap

    result = arbitration_gap.verify_absence(_tree_root())
    assert result["shape_holds"] is True, result
    assert result["code_token_hits_total"] == 0, result
    assert len(arbitration_gap.CARRIERS) == 4, arbitration_gap.CARRIERS
    second = arbitration_gap.SECOND_INSTANCE
    assert second["id"] == "source-01-never-read-the-checkout", second
    assert "RELAYED" in second["status"], second


def test_pack_g4_8_the_recorded_evidence_reproduces() -> None:
    """G4.8 — the recorded EVIDENCE reproduces (the count is pinned).

    The plan's negative control is "a THIRD hit, or either hit becoming
    code, flips this gate RED". The SHAPE check alone does not catch a
    THIRD hit that is prose, so this node pins the COUNT as well.

    WHAT IS ASSERTED WHERE (the distinction is deliberate):

    * ON THE RECORDED COMMITS (``git show <sha>:<path>`` at the module's
      own base / head / plan-cited-head) — the gap hit COUNT and the
      per-file hit LINE NUMBERS EQUAL ``RECORDED_OUTPUTS``. The commits
      are immutable history, so this is deterministic.
    * ON THE LIVE TREE — the SHAPE (zero code-token hits) and the gap hit
      COUNT and the PER-FILE hit COUNTS EQUAL the recorded ones. The live
      per-file hit LINE NUMBERS are deliberately NOT asserted against the
      recorded ones: the live working tree legitimately drifts from the
      recorded HEAD (a parallel lane's edit moves a comment down the
      file), and a line-number assertion there would be a false RED.
      The line numbers are asserted on the recorded commits above.

    The FARM is not a git checkout, so the recorded-commits leg runs
    only on the worktree; the live-tree leg is the one that must flip
    when the farm carries a THIRD hit.
    """
    import subprocess

    from daemon.services.learning_engine import arbitration_gap

    root = _tree_root()
    recorded = arbitration_gap.RECORDED_OUTPUTS
    recorded_by_file = recorded["gap_hit_lines_by_file"]
    recorded_total = recorded["gap_hit_count"]

    # --- the LIVE tree: the SHAPE first (it must hold for the count
    # evidence to mean anything) ---
    shape = arbitration_gap.verify_absence(root)
    assert shape["code_token_hits_total"] == 0, shape
    assert shape["shape_holds"] is True, shape

    # --- the LIVE tree: the COUNT and the per-file hit COUNTS ---
    live_by_file: dict[str, list[int]] = {}
    live_total = 0
    for rel in arbitration_gap.ARBITRATION_FILE_SET:
        text = (root / rel).read_text(encoding="utf-8")
        lines = arbitration_gap.matching_lines(text, arbitration_gap.GAP_PATTERN)
        live_by_file[rel] = lines
        live_total += len(lines)
    assert live_total == recorded_total, (
        "the live tree's gap hit count is %d, the recorded count is %d "
        "(live per file: %r; recorded per file: %r)"
        % (live_total, recorded_total, live_by_file, recorded_by_file)
    )
    live_counts = {rel: len(lines) for rel, lines in live_by_file.items()}
    recorded_counts = {rel: len(lines) for rel, lines in recorded_by_file.items()}
    assert live_counts == recorded_counts, (
        "the live tree's per-file gap hit COUNTS differ from the recorded "
        "ones (live: %r; recorded: %r)" % (live_counts, recorded_counts)
    )

    # --- the RECORDED COMMITS: the count AND the per-file hit LINES ---
    if not (root / ".git").exists():
        # the FARM is not a git checkout: the immutable-history leg cannot
        # run here, and the live-tree leg above is the one that must flip.
        return
    for key in ("base_commit", "head_commit", "plan_cited_head_commit"):
        commit = recorded[key]
        per_file: dict[str, list[int]] = {}
        total = 0
        for rel in arbitration_gap.ARBITRATION_FILE_SET:
            out = subprocess.run(
                ["git", "show", "%s:%s" % (commit, rel)],
                cwd=root,
                capture_output=True,
                text=True,
                check=True,
            ).stdout
            lines = arbitration_gap.matching_lines(
                out, arbitration_gap.GAP_PATTERN
            )
            per_file[rel] = lines
            total += len(lines)
        assert total == recorded_total, (commit, total, per_file)
        assert per_file == recorded_by_file, (commit, per_file)


def test_pack_g4_14_the_delta_arms_nothing() -> None:
    """G4.14 — no Phase-4 delta file ARMS the sink.

    MUTATION (introduce ``m1_sink.arm(True)`` or a production caller of
    ``resolve_arming``): the offender list differs ⇒ red.

    The scan reads the delta's SOURCE files from the tree root and
    strips COMMENTS and STRINGS first — a TOKENIZER for Python, a
    quote-aware line stripper for shell — because the arming tokens are
    NAMED in prose all over this tree.

    THE UNKNOWN CASE IS CONSERVATIVE: a source file whose tokens cannot
    be classified is NAMED and the gate REFUSES to call the delta clean.
    It never degrades to "no hits".
    """
    root = _tree_root()
    offenders: list[str] = []
    unknown: list[str] = []
    for rel in _delta_paths(root):
        path = root / rel
        if not path.is_file() or path.suffix not in SOURCE_SUFFIXES:
            continue
        code = _strip_prose(
            path.read_text(encoding="utf-8", errors="replace"), path.suffix
        )
        if code is None:
            unknown.append(rel)
            continue
        for token in ARMING_TOKENS:
            if token in code:
                offenders.append(f"{rel}: {token}")
        if re.search(r"\barm\s*\(", code):
            offenders.append(f"{rel}: arm(")
    assert unknown == [], (
        "the delta holds a source file whose tokens cannot be classified "
        "(UNKNOWN — the scan cannot conclude 'no hits' for it): %r" % unknown
    )
    assert offenders == [], offenders
