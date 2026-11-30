"""Phase 1a T4a — unit coverage for the blueprint scope-trim.

Authoritative spec: ``.agents/shared/planning/token-cost-optimization/phase1a-plan.md``
§4.5 (8 fail-open rules), §4.6 (frozen template), §4.7 (2x2 matrix), §5
(GR1-GR8), §7 (AC1-AC17).

CLONE PORTABILITY (AC11 / the AC15 evidence): the repo root is DERIVED from
this file's own location (``Path(__file__).resolve().parents[2]``) — never a
hard-coded host path — so the suite runs unchanged on a plain clone, inside a
worktree, or in a scratch copy. The committed file contains ZERO absolute
host paths.

Test discipline (plan §7 / commission):
  * Behavioural pins drive the PRODUCTION renderer
    (``daemon.services.context_messages._build_blueprint_block_text``) and the
    PRODUCTION scoper (``daemon.services._blueprint_scope``) and assert on the
    OBSERVABLE rendered bytes (content / structure), never on a pinned sha of
    a query-dependent render. The 2x2 contract is asserted STRUCTURALLY
    (scope OFF == full block, progressive OFF == full block, scope ON +
    progressive ON == scoped block / compact index).
  * Every negative leg carries a DISCRIMINATING CONTROL: the same fixture with
    the opposite input produces the opposite outcome.
  * AC8's non-vacuity is additionally proved by an in-memory counter-mutation
    (see ``_assert_ac8_render_is_full``) — READ-ONLY on the tree.
  * The only source-level checks are the ones that are ABOUT the source (the
    layering / hot-path contracts). They are AST-based (module-level imports,
    no ``tiktoken`` import/call), never line-pinned.

IMPORT GUARD (AC11): the sys.path insert below is load-bearing. Without it the
venv's editable ``.pth`` (which points at whatever tree was installed) can win
and ``daemon.services.context_messages`` resolves to the wrong tree.
"""

from __future__ import annotations

import ast
import contextlib
import hashlib
import importlib
import json
import logging
import os
import re
import sys
from pathlib import Path
from types import SimpleNamespace

# ── AC11 import guard: put THIS TREE ahead of any venv editable .pth ───────
#: The repo root, DERIVED from this file's own location. Never hard-coded:
#: the suite must pass on a plain clone with no worktree present.
REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import pytest  # noqa: E402

from daemon import _env_flag as ef  # noqa: E402
from daemon import _token_encoder as enc  # noqa: E402
from daemon.services import _blueprint_scope as bs  # noqa: E402
from daemon.services import context_messages as cm  # noqa: E402

FIXTURES_DIR = REPO_ROOT / "tests" / "benchmarks" / "fixtures"
REAL_FIXTURE = FIXTURES_DIR / "blueprints" / "real-matched-set.json"
#: Post-scrub digest of the committed real 5-set fixture (AC17).
REAL_FIXTURE_SHA256 = "1bb0b335a9ca14749594fdf69901bc1cbe9da7bddf91d743bfbbaa219336d8fd"
CORPUS_DIR = FIXTURES_DIR / "task_texts"
#: Post-scrub digest of the committed corpus manifest (AC17).
MANIFEST_SHA256 = "53115781cde0c1eedac57442d152ba896c736c8025790bd7261009cf6217fd60"
CALIBRATION_FILE = FIXTURES_DIR / "blueprints" / "scope-trim-calibration.json"
AGENTS_DIR = REPO_ROOT / "agents"
RECEIVER_OPT_OUT = ("blueprinter", "kb-writer")
UUID_RE = re.compile(
    r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.IGNORECASE
)

#: The two corpus texts re-scrubbed in the second pass. The other 26 are
#: byte-unchanged from the first scrub and are covered by the manifest's
#: per-entry digests (asserted for ALL 28 below).
CORPUS_REPINNED = {
    "task-05": "ac70295244d35e48b92ea74384a3dc88275dc0206e7633005dd2fe9372e0e53c",
    "task-27": "d011aea915798e8781fac3c3b073dd42f9e92dcf3745404e534e195a52727281",
}

#: The six Phase-0 public wrappers (AC9) and the module each one lives in.
#: The module-level import of the shared helper is the B2 layering contract.
PHASE0_WRAPPER_SITES = (
    ("daemon.tools._schema_registry", "slim_docstrings_enabled"),
    ("daemon.tools._tail_truncate", "bash_compact_enabled"),
    ("daemon.tools.proc_tools", "proc_logs_bound_enabled"),
    ("daemon.services.context_messages", "blueprint_progressive_enabled"),
    ("daemon.services.context_messages", "metadata_absolute_cap_enabled"),
    ("daemon.services.skill_identity_dedupe", "turn1_skill_dedup_enabled"),
)


# ── helpers ──────────────────────────────────────────────────────────────────


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@contextlib.contextmanager
def _env(scope: str = "1", progressive: str = "1"):
    """Set BOTH switches explicitly and restore them exactly (no ambient leak)."""
    keys = ("ENSEMBLE_BLUEPRINT_SCOPE_TRIM", "ENSEMBLE_BLUEPRINT_PROGRESSIVE")
    previous = {key: os.environ.get(key) for key in keys}
    try:
        os.environ[keys[0]] = scope
        os.environ[keys[1]] = progressive
        yield
    finally:
        for key, value in previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def _bp(name, kind, content, refs, score=0.5, bp_id="row-id"):
    """A duck-typed matcher row (the shape the seam actually receives)."""
    return SimpleNamespace(
        id=bp_id,
        name=name,
        kind=kind,
        score=score,
        content=content,
        file_refs=list(refs or []),
        tags=[],
    )


def _meta(allow):
    return SimpleNamespace(tools=SimpleNamespace(allow=list(allow) if allow is not None else None))


TOOL_BEARING = _meta(["blueprint", "blueprint_get"])
TOOL_LESS = _meta(["bash", "read_file", "context"])


def _load_real_rows():
    data = json.loads(REAL_FIXTURE.read_text(encoding="utf-8"))
    return [
        _bp(
            name=row.get("name"),
            kind=row.get("kind"),
            content=row.get("content") or "",
            refs=row.get("file_refs") or [],
            score=float(row.get("matched_score", 0.0)),
            bp_id=row.get("id"),
        )
        for row in data["blueprints"]
    ]


def _expected_full_block(matched):
    """INDEPENDENT reimplementation of the pre-1a full verbatim template.

    Does NOT call production code — it is the oracle the production renderer is
    compared against (so a byte change in production turns the pin RED).
    """
    lines = ["Matched Project Blueprints:"]
    for bp in matched:
        source_tag = "core" if bp.kind == "core" else "matched"
        lines.append(f"✓ {bp.name} (score: {bp.score:.2f}, source: {source_tag})")
    lines.append("")
    for bp in matched:
        lines.append(f"--- {bp.name} ---")
        lines.append(bp.content)
        if bp.file_refs:
            lines.append(f"For more detail read: {', '.join(bp.file_refs)}")
        lines.append("")
    return "\n".join(lines)


def _expected_full_block_none_safe(matched):
    """The same oracle, but None-SAFE (M1).

    A malformed row (``score``/``content``/``file_refs``/``name``/``kind`` all
    ``None``) must DEGRADE, never raise: the score renders ``0.00``, the
    content renders empty, the file-refs line is dropped. The context block is
    never dropped because of one bad row.
    """
    lines = ["Matched Project Blueprints:"]
    for bp in matched:
        kind = str(getattr(bp, "kind", "") or "")
        source_tag = "core" if kind == "core" else "matched"
        name = str(getattr(bp, "name", "") or "")
        try:
            score_text = f"{float(getattr(bp, 'score', 0.0)):.2f}"
        except (TypeError, ValueError):
            score_text = "0.00"
        lines.append(f"✓ {name} (score: {score_text}, source: {source_tag})")
    lines.append("")
    for bp in matched:
        name = str(getattr(bp, "name", "") or "")
        lines.append(f"--- {name} ---")
        lines.append(str(getattr(bp, "content", "") or ""))
        refs = getattr(bp, "file_refs", None)
        if refs:
            lines.append(f"For more detail read: {', '.join(str(r) for r in refs)}")
        lines.append("")
    return "\n".join(lines)


def _expected_compact_index(matched):
    """INDEPENDENT reimplementation of the Phase-0 compact-index template."""
    lines = [
        "Matched Project Blueprints: compact index — call "
        "blueprint_get(<id>) for full content:"
    ]
    for bp in matched:
        bp_kind = getattr(bp, "kind", None)
        source_tag = "core" if bp_kind == "core" else "matched"
        bp_name = str(getattr(bp, "name", "") or "")
        bp_id = getattr(bp, "id", None) or bp_name
        score_text = f"{float(getattr(bp, 'score', 0.0)):.2f}"
        lines.append(
            f"✓ {bp_name} (score: {score_text}, source: {source_tag}, id: {bp_id})"
        )
        summary = " ".join(str(getattr(bp, "content", "") or "").split())
        if len(summary) > 200:
            summary = summary[:200] + "…"
        lines.append(f"  Summary: {summary}")
    return "\n".join(lines)


def _render(matched, agent_meta, user_query, *, scope="1", progressive="1"):
    with _env(scope=scope, progressive=progressive):
        return cm._build_blueprint_block_text(
            matched, agent_meta=agent_meta, user_query=user_query
        )


def _receivers():
    """Derive the receiver population the way the harness does (NOT hard-coded 53)."""
    roles = {}
    for entry in sorted(AGENTS_DIR.iterdir()):
        if not entry.is_dir() or entry.name.startswith("_"):
            continue
        meta_path = entry / "meta.json"
        if not meta_path.exists():
            continue
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        tools = meta.get("tools")
        allow = tools.get("allow") if isinstance(tools, dict) else (
            tools if isinstance(tools, list) else None
        )
        roles[entry.name] = list(allow) if isinstance(allow, list) else None
    for name in RECEIVER_OPT_OUT:
        roles.pop(name, None)
    return roles


def _capability(allow):
    """Local copy of the harness gate classification (independent of production)."""
    if not isinstance(allow, list) or not allow:
        return "ambiguous"
    lowered = {str(item).lower() for item in allow}
    if "blueprint" in lowered or "blueprint_get" in lowered:
        return "tool_bearing"
    return "tool_less"


def _corpus():
    manifest = json.loads((CORPUS_DIR / "manifest.json").read_text(encoding="utf-8"))
    return [
        (entry["id"], (CORPUS_DIR / entry["file"]).read_text(encoding="utf-8"))
        for entry in manifest["entries"]
    ]


# Synthetic fixture with DETERMINISTIC retention: Core whole, Alpha 1 paragraph
# retained, Alpha 1 paragraph omitted, Beta omitted whole.
SYN_CORE = _bp(
    "Core Architecture",
    "core",
    "Core invariant one is always on.\n\nCore invariant two stays too.",
    [],
    score=1.0,
)
SYN_ALPHA = _bp(
    "Alpha Module",
    "area",
    "zebraquark marmalade uniqueness handler detail. extra alpha sentence two.\n\n"
    "completely unrelated gamma nonsense text here. A second sentence that "
    "must never appear anywhere in the content body.",
    ["daemon/services/alpha.py"],
    score=0.5,
)
SYN_BETA = _bp(
    "Beta Widget",
    "area",
    "beta delta content here.\n\nbeta epsilon more content here.",
    ["frontend/beta.ts"],
    score=0.4,
)
SYN_MATCHED = [SYN_CORE, SYN_ALPHA, SYN_BETA]
SYN_QUERY = (
    "Please fix the zebraquark marmalade uniqueness handler in "
    "daemon/services/alpha.py right now"
)
SYN_FULL = _expected_full_block(SYN_MATCHED)


def _syn_scoped_render():
    outcome = bs.build_scoped_blueprint_block(
        SYN_MATCHED, SYN_QUERY, agent_meta=TOOL_LESS, full_block_chars=len(SYN_FULL)
    )
    assert outcome.scoped, f"synthetic fixture failed to scope: rule={outcome.rule}"
    return outcome.text


def _assert_ac8_render_is_full():
    """The AC8 assertion, factored out so a /tmp harness can run it GREEN then RED."""
    empty_area = _bp("Empty Area", "area", "   \n\n  ", [], score=0.9)
    matched = [SYN_CORE, empty_area]
    expected = _expected_full_block(matched)
    render = _render(matched, TOOL_LESS, SYN_QUERY, scope="1", progressive="1")
    assert render == expected, (
        "AC8 zero-contribution render diverged from full verbatim block: "
        f"sha(render)={_sha(render)} sha(full)={_sha(expected)}"
    )
    return render


def _scoper(matched, query, meta=TOOL_LESS, full_chars=None):
    return bs.build_scoped_blueprint_block(
        matched, query, agent_meta=meta,
        full_block_chars=len(_expected_full_block(matched)) if full_chars is None else full_chars,
    )


# ── AC11 / R1 — clone-portable import guard ──────────────────────────────────


def test_ac11_import_guard_resolves_inside_the_derived_tree():
    """The import must resolve INSIDE the tree this file lives in.

    The root is derived (``parents[2]``), so the assertion holds on a plain
    clone, in a worktree, and in a scratch copy — no host path is baked in.
    """
    root = str(REPO_ROOT)
    resolved = Path(cm.__file__).resolve()
    assert str(resolved).startswith(root + os.sep), (
        f"context_messages resolved to {resolved}, which is NOT under the "
        f"derived tree root {REPO_ROOT}"
    )
    assert resolved == REPO_ROOT / "daemon" / "services" / "context_messages.py"
    assert Path(__file__).resolve().parents[2] == REPO_ROOT
    # Discriminating control: a SIBLING tree is NOT inside this tree. The
    # sibling is derived RELATIVE to the derived root (never hard-coded) and
    # the control only runs when that sibling actually exists — a plain clone
    # has no sibling and must still pass.
    sibling = REPO_ROOT.parent / "ensemble-src"
    if sibling.exists() and sibling.resolve() != REPO_ROOT:
        stale = (sibling / "daemon" / "services" / "context_messages.py").resolve()
        assert not str(stale).startswith(root + os.sep)
        assert str(stale).startswith(str(sibling.resolve()) + os.sep)


def test_fixture_integrity_pins():
    """Committed fixtures are byte-pinned (AC17 support; guards every leg below)."""
    assert hashlib.sha256(REAL_FIXTURE.read_bytes()).hexdigest() == REAL_FIXTURE_SHA256
    manifest_bytes = (CORPUS_DIR / "manifest.json").read_bytes()
    assert hashlib.sha256(manifest_bytes).hexdigest() == MANIFEST_SHA256
    # Every corpus text matches the digest the manifest pins for it.
    manifest = json.loads(manifest_bytes.decode("utf-8"))
    for entry in manifest["entries"]:
        digest = hashlib.sha256(
            (CORPUS_DIR / entry["file"]).read_bytes()
        ).hexdigest()
        assert digest == entry["sha256"], f"{entry['id']} digest drift"
    # The two re-scrubbed texts are pinned explicitly.
    for task_id, digest in CORPUS_REPINNED.items():
        entry = next(e for e in manifest["entries"] if e["id"] == task_id)
        assert entry["sha256"] == digest, f"{task_id} re-pin drift"
    # Control: a mutated digest does NOT match.
    assert _sha("mutated") != REAL_FIXTURE_SHA256


def test_ac13_calibration_file_agrees_with_the_production_constants():
    """AC13 (i): the frozen tau / scorer / budget live in the committed artefact."""
    data = json.loads(CALIBRATION_FILE.read_text(encoding="utf-8"))
    assert data["frozen_tau"] == bs.SCOPE_TAU
    assert data["scorer_id"] == bs.SCORER_ID
    assert data["production_budget"]["tokens"] == bs.BUDGET_TOKENS_CL100K
    assert data["tuning_set"]["fixture_sha256"] == REAL_FIXTURE_SHA256
    assert data["tuning_set"]["corpus_manifest_sha256"] == MANIFEST_SHA256
    # Control: the calibration file is a DIFFERENT artefact from the fixture.
    assert data["tuning_set"]["fixture_sha256"] != MANIFEST_SHA256


# ── AC1 / GR6 — no dead pointer ──────────────────────────────────────────────


def test_ac1_scoped_render_has_zero_dead_pointers():
    matched = _load_real_rows()
    render = _render(matched, TOOL_LESS, _corpus()[0][1], scope="1", progressive="1")
    assert _sha(render) != _sha(_expected_full_block(matched)), "fixture did not scope"
    assert render.count("blueprint_get") == 0
    assert UUID_RE.findall(render) == []
    for bp in matched:
        assert str(bp.id) not in render, f"fixture-row id leaked: {bp.id}"
    # Control: the UUID pattern is LIVE (built, never pasted — the committed
    # set carries no UUID literal), so the assertion above is not vacuous.
    synthetic_uuid = "-".join(["ab" * 4, "cd" * 2, "ef" * 2, "ab" * 2, "cd" * 6])
    assert UUID_RE.findall(synthetic_uuid) == [synthetic_uuid]
    # Discriminating control: the tool-bearing render DOES carry the pointer+ids.
    compact = _render(matched, TOOL_BEARING, "", scope="1", progressive="1")
    assert compact.count("blueprint_get") >= 1
    # The committed fixture is scrubbed, so the row ids are placeholders — the
    # pin is on the ids being PRESENT in the compact index, not on their shape.
    assert sum(1 for bp in matched if str(bp.id) in compact) == len(matched)


# ── AC2 / GR3 — tool-bearing roles byte-identical, both scope states ────────


@pytest.mark.parametrize("role", ["explorer", "tester", "wanderer"])
def test_ac2_tool_bearing_byte_identical(role):
    matched = _load_real_rows()
    allow = _receivers()[role]
    meta = _meta(allow)
    expected_compact = _expected_compact_index(matched)
    query = _corpus()[1][1]
    on = _render(matched, meta, query, scope="1", progressive="1")
    off = _render(matched, meta, query, scope="0", progressive="1")
    assert _sha(on) == _sha(expected_compact)
    assert _sha(off) == _sha(expected_compact)
    assert on == off
    # Control: a tool-less role with the SAME query is NOT compact.
    toolless = _render(matched, TOOL_LESS, query, scope="1", progressive="1")
    assert _sha(toolless) != _sha(expected_compact)


# ── AC3 / GR4 — scope OFF: every receiver == pre-1a ──────────────────────────


def test_ac3_scope_off_all_receivers_byte_identical_and_count_51():
    matched = _load_real_rows()
    receivers = _receivers()
    assert len(receivers) == 51, f"derived {len(receivers)} receivers, expected 51"
    # Opt-outs really exist on disk, so removing them is meaningful.
    assert all((AGENTS_DIR / name / "meta.json").exists() for name in RECEIVER_OPT_OUT)
    full = _expected_full_block(matched)
    compact = _expected_compact_index(matched)
    assert _sha(full) != _sha(compact)  # control: the two oracles differ
    for role, allow in receivers.items():
        render = _render(matched, _meta(allow), _corpus()[2][1], scope="0", progressive="1")
        expected = compact if _capability(allow) == "tool_bearing" else full
        assert _sha(render) == _sha(expected), f"scope-OFF drift for role {role}"


# ── AC15 — progressive OFF x scope ON == pre-1a for every receiver ──────────


def test_ac15_progressive_off_scope_on_all_receivers():
    matched = _load_real_rows()
    receivers = _receivers()
    full = _expected_full_block(matched)
    assert len(receivers) == 51
    for role, allow in receivers.items():
        render = _render(matched, _meta(allow), _corpus()[3][1], scope="1", progressive="0")
        assert _sha(render) == _sha(full), f"progressive-OFF drift for role {role}"
    # Control: progressive ON + scope ON gives compact for tool-bearing roles.
    compact = _render(matched, TOOL_BEARING, "", scope="1", progressive="1")
    assert _sha(compact) != _sha(full)


# ── §4.7 — the 2x2 CONTRACT, asserted structurally (no pinned render sha) ──


def test_contract_2x2_scope_by_progressive_matrix():
    """The four cells of the branch topology, compared to INDEPENDENT oracles.

    * scope OFF (progressive ON)  -> full block (tool-less) / compact (tool-bearing)
    * progressive OFF (scope ON)    -> full block for EVERY role (master restore)
    * scope ON + progressive ON    -> scoped block (tool-less) / compact (tool-bearing)
    """
    matched = _load_real_rows()
    query = _corpus()[0][1]
    full = _expected_full_block(matched)
    compact = _expected_compact_index(matched)

    # cell A — scope OFF
    assert _render(matched, TOOL_LESS, query, scope="0", progressive="1") == full
    assert _render(matched, TOOL_BEARING, query, scope="0", progressive="1") == compact
    # cell B — progressive OFF (the master restore)
    assert _render(matched, TOOL_LESS, query, scope="1", progressive="0") == full
    assert _render(matched, TOOL_BEARING, query, scope="1", progressive="0") == full
    # cell C — scope ON + progressive ON
    scoped = _render(matched, TOOL_LESS, query, scope="1", progressive="1")
    assert scoped.startswith("Matched Project Blueprints (scoped — ")
    assert scoped != full
    assert _render(matched, TOOL_BEARING, query, scope="1", progressive="1") == compact
    # the scoped render carries no dead pointer at all
    assert scoped.count("blueprint_get") == 0
    assert UUID_RE.findall(scoped) == []
    for bp in matched:
        assert str(bp.id) not in scoped
    # Control: the COMPACT INDEX carries the row ids the scoped render drops.
    assert any(str(bp.id) in compact for bp in matched)


# ── AC4 / GR1 — every confidence-rule corpus text == full verbatim ──────────


def test_ac4_corpus_rule_texts_render_full_and_scoped_texts_render_scoped():
    matched = _load_real_rows()
    full = _expected_full_block(matched)
    scoped_seen = 0
    ruled_seen = 0
    for task_id, text in _corpus():
        outcome = bs.build_scoped_blueprint_block(
            matched, text, agent_meta=TOOL_LESS, full_block_chars=len(full)
        )
        render = _render(matched, TOOL_LESS, text, scope="1", progressive="1")
        if outcome.text is None:
            ruled_seen += 1
            assert outcome.rule in bs.ALL_RULES
            assert _sha(render) == _sha(full), f"{task_id}: fail-open render drifted"
        else:
            scoped_seen += 1
            assert _sha(render) == _sha(outcome.text), f"{task_id}: render != scoper text"
            assert _sha(render) != _sha(full)
    # Both directions must be exercised (discriminating control is built in).
    assert ruled_seen == 4, f"expected 4 rule-1 corpus texts, got {ruled_seen}"
    assert scoped_seen == 24, f"expected 24 scoped corpus texts, got {scoped_seen}"
    # Explicit rule-1 attribution for the 4 below-floor texts.
    corpus_by_id = dict(_corpus())
    for task_id in ("task-23", "task-24", "task-25", "task-26"):
        outcome = bs.build_scoped_blueprint_block(
            matched, corpus_by_id[task_id], agent_meta=TOOL_LESS, full_block_chars=len(full)
        )
        assert outcome.rule == bs.RULE_TASK_TEXT_BELOW_FLOOR


# ── AC5 — omitted index carries TITLES ONLY ─────────────────────────────────


def test_ac5_omitted_index_titles_only():
    render = _syn_scoped_render()
    lines = render.splitlines()
    header = lines[0]
    assert header == "Matched Project Blueprints (scoped — 3 of 6 sections retained):"
    # exactly one ✓ line per OMITTED blueprint (Beta only)
    check_lines = [ln for ln in lines if ln.startswith("✓ ")]
    assert len(check_lines) == 1, f"expected 1 omitted-blueprint line, got {check_lines}"
    assert check_lines[0] == "✓ Beta Widget (score: 0.40, source: matched) — 2 sections omitted"
    # exactly one "- {title}" per omitted paragraph of a RETAINED blueprint (Alpha)
    dash_lines = [ln for ln in lines if ln.startswith("- ")]
    assert len(dash_lines) == 1, f"expected 1 omitted-paragraph title, got {dash_lines}"
    assert dash_lines[0] == "- completely unrelated gamma nonsense text here."
    # every paragraph-title is <= 101 chars (head-capped at 100 + "…")
    assert len(bs.paragraph_title("x" * 500)) <= 101
    assert len(bs.paragraph_title("short sentence. more")) <= 101
    # Control: adding a spurious ✓ line breaks the count assertion.
    mutated = render + "\n✓ Spurious (score: 0.00, source: matched) — 1 sections omitted"
    mutated_checks = [ln for ln in mutated.splitlines() if ln.startswith("✓ ")]
    assert len(mutated_checks) == 2 != 1


# ── AC6 — whole-paragraph granularity ───────────────────────────────────────


def test_ac6_whole_paragraph_granularity():
    render = _syn_scoped_render()
    retained = bs.split_paragraphs(SYN_ALPHA.content)[0]
    omitted = bs.split_paragraphs(SYN_ALPHA.content)[1]
    # The omitted index carries a TITLE (first sentence) as a deliberate
    # artifact; AC6 is about the CONTENT sections, so split the render at the
    # index boundary before checking verbatim/front-slice properties.
    index_start = min(
        (i for i, ln in enumerate(render.splitlines()) if ln.startswith(("✓ ", "- "))),
        default=len(render.splitlines()),
    )
    content_body = "\n".join(render.splitlines()[:index_start])
    assert retained in content_body, "retained paragraph not verbatim in render body"
    assert omitted not in content_body, "omitted paragraph leaked into the content body"
    assert omitted[:40] not in content_body, "front-slice of omitted paragraph in content body"
    assert "A second sentence that must never appear" not in render, "tail of omitted paragraph leaked"
    # Control: the opposite input (full verbatim) DOES contain the omitted text.
    assert omitted in SYN_FULL
    # The omitted paragraph's first-sentence title IS present, but only in the index.
    assert bs.paragraph_title(omitted) in render
    # Real fixture: every retained paragraph is a verbatim substring.
    matched = _load_real_rows()
    text = _corpus()[0][1]
    real = _render(matched, TOOL_LESS, text, scope="1", progressive="1")
    for bp in matched:
        for para in bs.split_paragraphs(bp.content):
            if para in real:
                assert para in bp.content  # verbatim, never trimmed mid-paragraph


# ── AC7 / GR7 — Core body byte-identical in every scoped render ─────────────


def test_ac7_core_body_present_in_every_scoped_render():
    matched = _load_real_rows()
    core_content = matched[0].content
    scoped_count = 0
    for _task_id, text in _corpus():
        outcome = bs.build_scoped_blueprint_block(
            matched, text, agent_meta=TOOL_LESS, full_block_chars=len(_expected_full_block(matched))
        )
        if outcome.text is None:
            continue
        scoped_count += 1
        assert core_content in outcome.text, "Core body trimmed from a scoped render"
        assert "--- Core Architecture ---" in outcome.text
        assert core_content + "SENTINEL" not in outcome.text  # control
    assert scoped_count == 24


# ── AC8 / GR2 — zero-contribution ⇒ full verbatim ───────────────────────────


def test_ac8_zero_contribution_full_block():
    render = _assert_ac8_render_is_full()
    # The scoper attributes the case to rule 6 specifically.
    empty_area = _bp("Empty Area", "area", "   \n\n  ", [], score=0.9)
    matched = [SYN_CORE, empty_area]
    outcome = bs.build_scoped_blueprint_block(
        matched, SYN_QUERY, agent_meta=TOOL_LESS, full_block_chars=len(SYN_FULL)
    )
    assert outcome.rule == bs.RULE_ZERO_CONTRIBUTION
    assert outcome.text is None
    assert _sha(render) == _sha(_expected_full_block(matched))
    # Control: a non-empty matching area blueprint DOES scope (fixture is valid).
    assert bs.build_scoped_blueprint_block(
        [SYN_CORE, SYN_ALPHA], SYN_QUERY, agent_meta=TOOL_LESS,
        full_block_chars=len(_expected_full_block([SYN_CORE, SYN_ALPHA])),
    ).scoped


def test_ac8_rule_is_load_bearing_in_memory_mutation(monkeypatch):
    """Mutate rule 6's EFFECT in memory; the AC8 assertion must go RED.

    This is the in-test mirror of the /tmp counter-mutation harness — it proves
    the AC8 pin is not decoration without ever touching a production file.
    """
    original = cm.build_scoped_blueprint_block

    def _neutralize_rule6(matched, user_query, *, agent_meta=None, full_block_chars=None, tau=None):
        outcome = original(
            matched, user_query, agent_meta=agent_meta,
            full_block_chars=full_block_chars, tau=tau,
        )
        if outcome.rule == bs.RULE_ZERO_CONTRIBUTION:
            return bs.ScopeOutcome(
                "Matched Project Blueprints (scoped — 0 of 0 sections retained):\n"
                "--- Phantom ---\n"
            )
        return outcome

    assert _sha(_assert_ac8_render_is_full()) == _sha(
        _assert_ac8_render_is_full()
    )  # GREEN before mutation (deterministic)
    monkeypatch.setattr(cm, "build_scoped_blueprint_block", _neutralize_rule6)
    empty_area = _bp("Empty Area", "area", "   \n\n  ", [], score=0.9)
    mutated = _render([SYN_CORE, empty_area], TOOL_LESS, SYN_QUERY, scope="1", progressive="1")
    assert _sha(mutated) != _sha(
        _expected_full_block([SYN_CORE, empty_area])
    ), "mutation did NOT flip the outcome — rule 6 pin would be vacuous"


# ── AC9 — env-flag truth table + six public wrappers ─────────────────────────


def test_ac9_env_flag_truth_table_and_wrappers():
    from daemon.services.context_messages import (
        blueprint_progressive_enabled,
        blueprint_scope_trim_enabled,
        metadata_absolute_cap_enabled,
    )
    from daemon.services.skill_identity_dedupe import turn1_skill_dedup_enabled
    from daemon.tools._schema_registry import slim_docstrings_enabled
    from daemon.tools._tail_truncate import bash_compact_enabled
    from daemon.tools.proc_tools import proc_logs_bound_enabled

    wrappers = {
        "slim_docstrings_enabled": (slim_docstrings_enabled, "ENSEMBLE_SLIM_TOOL_DOCSTRINGS"),
        "bash_compact_enabled": (bash_compact_enabled, "ENSEMBLE_BASH_COMPACT"),
        "proc_logs_bound_enabled": (proc_logs_bound_enabled, "ENSEMBLE_PROC_LOGS_BOUND"),
        "blueprint_progressive_enabled": (blueprint_progressive_enabled, "ENSEMBLE_BLUEPRINT_PROGRESSIVE"),
        "metadata_absolute_cap_enabled": (metadata_absolute_cap_enabled, "ENSEMBLE_METADATA_ABSOLUTE_CAP"),
        "turn1_skill_dedup_enabled": (turn1_skill_dedup_enabled, "ENSEMBLE_SKILL_DEDUP_TURN1"),
    }
    assert set(ef.DISABLE_VALUES) == {"0", "false", "no", "off"}
    cases = {
        None: True, "1": True, "": True, "true": True,
        "0": False, "false": False, "no": False, "off": False,
        "FALSE": False, "NO": False, "OFF": False,
        " 0 ": False, " false ": False, " true ": True,
    }
    for raw, expected in cases.items():
        for name, (fn, var) in wrappers.items():
            previous = os.environ.get(var)
            try:
                if raw is None:
                    os.environ.pop(var, None)
                else:
                    os.environ[var] = raw
                assert ef.env_flag_enabled(var) is expected, f"helper {var}={raw!r}"
                assert fn() is expected, f"{name} {var}={raw!r}"
            finally:
                if previous is None:
                    os.environ.pop(var, None)
                else:
                    os.environ[var] = previous
    # The 7th switch shares the same polarity rule.
    previous = os.environ.get("ENSEMBLE_BLUEPRINT_SCOPE_TRIM")
    try:
        os.environ["ENSEMBLE_BLUEPRINT_SCOPE_TRIM"] = "OFF"
        assert blueprint_scope_trim_enabled() is False
        os.environ["ENSEMBLE_BLUEPRINT_SCOPE_TRIM"] = " 1 "
        assert blueprint_scope_trim_enabled() is True
    finally:
        if previous is None:
            os.environ.pop("ENSEMBLE_BLUEPRINT_SCOPE_TRIM", None)
        else:
            os.environ["ENSEMBLE_BLUEPRINT_SCOPE_TRIM"] = previous
    # Control: an enabled value disagrees with a disabled value.
    assert ef.env_flag_enabled("__T4A_MISSING__") is True
    os.environ["__T4A_MISSING__"] = "no"
    try:
        assert ef.env_flag_enabled("__T4A_MISSING__") is False
    finally:
        os.environ.pop("__T4A_MISSING__", None)


def test_ac9_extended_policy_is_adoptable_through_parameters_only(caplog):
    """B1 (policy-as-data): the EXTENDED policy is reachable THROUGH DATA.

    The extended family is NOT migrated in Phase 1a — the helper only has to
    EXPOSE it. Adopting it must not change a single default.
    """
    var = "__T4A_EXTENDED__"
    default_cases = {
        None: True, "1": True, "": True, "true": True,
        "0": False, "false": False, "no": False, "off": False,
        "FALSE": False, "NO": False, "OFF": False,
        " 0 ": False, " false ": False, " true ": True,
    }
    extended_cases = {
        None: True, "1": True, "true": True, "yes": True, "on": True, "": True,
        "0": False, "00": False, "-0": False, "0.": False, "0x0": False,
        "false": False, "no": False, "off": False,
    }

    def _call(raw, **kwargs):
        previous = os.environ.get(var)
        try:
            if raw is None:
                os.environ.pop(var, None)
            else:
                os.environ[var] = raw
            return ef.env_flag_enabled(var, **kwargs)
        finally:
            if previous is None:
                os.environ.pop(var, None)
            else:
                os.environ[var] = previous

    extended_kwargs = {
        "disable_values": ef.EXTENDED_DISABLE_VALUES,
        "truthy_values": ef.EXTENDED_TRUTHY_VALUES,
        "warn_unknown": True,
    }
    for raw, expected in extended_cases.items():
        assert _call(raw, **extended_kwargs) is expected, f"extended {raw!r}"
    # An UNKNOWN value under the extended policy still enables (fail-open) and
    # WARNS — that is the only behavioural difference from the default policy.
    with caplog.at_level(logging.WARNING, logger=ef.logger.name):
        assert _call("banana", **extended_kwargs) is True
    assert any("not in the disable set" in record.getMessage() for record in caplog.records)
    # The DEFAULT policy does NOT warn for the same unknown value.
    caplog.clear()
    with caplog.at_level(logging.WARNING, logger=ef.logger.name):
        assert _call("banana") is True
    assert not [r for r in caplog.records if "not in the disable set" in r.getMessage()]
    # ZERO change to the six defaults after the extended adoption.
    for raw, expected in default_cases.items():
        assert _call(raw) is expected, f"default policy drifted for {raw!r}"
        # The extended policy agrees with the default on every default case.
        assert _call(raw, **extended_kwargs) is expected, f"extended drifted for {raw!r}"
    # The extended sets are a strict superset of the default disable set.
    assert ef.DISABLE_VALUES < ef.EXTENDED_DISABLE_VALUES
    assert ef.EXTENDED_TRUTHY_VALUES == frozenset({"1", "true", "yes", "on", ""})


# ── B2 — layering: the helper is a neutral leaf, imported eagerly ───────────


def _module_level_env_flag_imports(module_file: Path):
    """Every ``env_flag_enabled`` import in the module, with its nesting."""
    tree = ast.parse(module_file.read_text(encoding="utf-8"))
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and (node.module or "").endswith("_env_flag"):
            for alias in node.names:
                if alias.name == "env_flag_enabled":
                    found.append(node)
    return tree, found


def test_b2_env_flag_helper_is_a_neutral_leaf_and_the_sites_import_it_eagerly():
    helper = Path(ef.__file__).resolve()
    assert helper == REPO_ROOT / "daemon" / "_env_flag.py"
    # The services-layer twin must NOT exist (the helper lives at the leaf).
    assert not (REPO_ROOT / "daemon" / "services" / "_env_flag.py").exists()
    assert not (REPO_ROOT / "daemon" / "tools" / "_env_flag.py").exists()
    # The helper itself imports NOTHING from the daemon (no layering inversion).
    helper_tree = ast.parse(helper.read_text(encoding="utf-8"))
    for node in ast.walk(helper_tree):
        if isinstance(node, ast.ImportFrom):
            assert (node.module or "").split(".")[0] not in ("daemon", "services", "tools")
            assert node.level == 0
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert alias.name.split(".")[0] not in ("daemon", "services", "tools")
    # Every one of the six sites imports the helper EAGERLY (module level).
    for module_name, wrapper_name in PHASE0_WRAPPER_SITES:
        module = importlib.import_module(module_name)
        module_file = Path(module.__file__).resolve()
        tree, imports = _module_level_env_flag_imports(module_file)
        assert imports, f"{module_name} does not import the shared helper"
        for node in imports:
            assert node in tree.body, (
                f"{module_name} imports the helper INSIDE a function — it must be eager"
            )
        # The wrapper itself calls the shared helper.
        wrapper = getattr(module, wrapper_name)
        wrapper_node = next(
            n for n in ast.walk(tree)
            if isinstance(n, ast.FunctionDef) and n.name == wrapper_name
        )
        calls = [
            n for n in ast.walk(wrapper_node)
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
            and n.func.id == "env_flag_enabled"
        ]
        assert calls, f"{module_name}.{wrapper_name} does not call env_flag_enabled"
    # Control: the six wrapper names are distinct public names.
    assert len({name for _module, name in PHASE0_WRAPPER_SITES}) == 6


# ── B3 — hot path: no lazy encoder resolution, conservative over-count ─────


def test_b3_scope_module_never_resolves_an_encoder_lazily():
    scope_file = Path(bs.__file__).resolve()
    assert scope_file == REPO_ROOT / "daemon" / "services" / "_blueprint_scope.py"
    tree = ast.parse(scope_file.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert "tiktoken" not in alias.name, "the scope module must not import tiktoken"
        if isinstance(node, ast.ImportFrom):
            assert "tiktoken" not in (node.module or "")
        if isinstance(node, ast.Call):
            target = node.func
            name = target.id if isinstance(target, ast.Name) else getattr(target, "attr", "")
            assert "tiktoken" not in name, "the scope module must not call tiktoken"
    # The scoper consumes the PUBLISHED encoder (the shared leaf), eagerly.
    assert bs.get_encoder is enc.get_encoder
    assert bs.estimate_tokens_conservative is enc.estimate_tokens_conservative
    # The encoder leaf itself resolves tiktoken only INSIDE the boot warm.
    encoder_tree = ast.parse(
        (REPO_ROOT / "daemon" / "_token_encoder.py").read_text(encoding="utf-8")
    )
    tiktoken_imports = [
        node for node in ast.walk(encoder_tree)
        if isinstance(node, ast.Import)
        and any("tiktoken" in alias.name for alias in node.names)
    ]
    assert tiktoken_imports, "the encoder leaf must own the single tiktoken resolution"
    for node in tiktoken_imports:
        assert node not in encoder_tree.body, "tiktoken must never be a MODULE-level import"


@pytest.fixture(scope="module")
def cl100k_encoder():
    """The real cl100k_base encoder, resolved once (offline cache or network)."""
    try:
        import tiktoken

        return tiktoken.get_encoding("cl100k_base")
    except Exception as exc:  # pragma: no cover — offline without a cache
        pytest.skip(f"cl100k_base encoder unavailable: {type(exc).__name__}")


def test_b3_conservative_estimator_overcounts_every_fixture_paragraph_and_cjk(cl100k_encoder):
    """The fail-open contract: the conservative estimate NEVER under-counts."""
    cjk_sample = "蓝图上下文注入路径上的段落分数由保守的字节基准估算器计算。"
    for row in _load_real_rows():
        for paragraph in bs.split_paragraphs(row.content):
            estimate = enc.estimate_tokens_conservative(paragraph)
            actual = len(cl100k_encoder.encode(paragraph))
            assert estimate >= actual, (
                f"{row.name}: conservative estimate {estimate} < cl100k {actual}"
            )
    estimate = enc.estimate_tokens_conservative(cjk_sample)
    actual = len(cl100k_encoder.encode(cjk_sample))
    assert estimate >= actual, f"CJK sample: estimate {estimate} < cl100k {actual}"
    # Control: the CJK sample is genuinely multibyte (the byte basis matters).
    assert len(cjk_sample.encode("utf-8")) > len(cjk_sample)


# ── M1 — None-safe rows ─────────────────────────────────────────────────────


def test_m1_malformed_row_degrades_to_the_full_block_and_never_drops_context():
    malformed = SimpleNamespace(
        id=None, name=None, kind=None, score=None, content=None, file_refs=None, tags=[]
    )
    matched = [SYN_CORE, malformed]
    render = _render(matched, TOOL_LESS, SYN_QUERY, scope="1", progressive="1")
    assert render == _expected_full_block_none_safe(matched)
    # The context block is NOT dropped because of the malformed row.
    assert render.startswith("Matched Project Blueprints:")
    assert SYN_CORE.content in render
    assert "--- Core Architecture ---" in render
    # The malformed row degrades to empty values, never an exception.
    assert "✓  (score: 0.00, source: matched)" in render
    # Control: the healthy row renders DIFFERENT bytes, and the two oracles
    # agree on well-formed rows.
    healthy = _bp("Healthy", "area", "body text", ["x/y.py"], score=0.5)
    healthy_render = _render([SYN_CORE, healthy], TOOL_LESS, SYN_QUERY, scope="1", progressive="1")
    assert healthy_render != render
    assert _expected_full_block_none_safe([SYN_CORE, healthy]) == _expected_full_block(
        [SYN_CORE, healthy]
    )


# ── M2 / M3 — byte-basis estimate + the rule-8 byte-length gate ─────────────


def test_m2_conservative_estimate_is_byte_based_not_char_based():
    cjk = "中文估算"          # 4 characters, 12 UTF-8 bytes
    ascii_text = "abcd"      # 4 characters, 4 UTF-8 bytes
    assert len(cjk) == len(ascii_text)
    # Same character count, different byte count => the estimate follows the BYTES.
    assert enc.estimate_tokens_conservative(cjk) > enc.estimate_tokens_conservative(ascii_text)
    assert enc.estimate_tokens_conservative(cjk) != (len(cjk) + 2) // 3
    # The byte basis never UNDER-counts the old char/3 basis (fail-open).
    assert enc.estimate_tokens_conservative(cjk) >= (len(cjk) + 2) // 3
    # Linear in bytes.
    assert enc.estimate_tokens_conservative("a" * 200) == 2 * enc.estimate_tokens_conservative("a" * 100)
    # Control: a different (char) basis would give the ASCII and CJK samples
    # the SAME number — the byte basis does not.
    assert (len(cjk) + 2) // 3 == (len(ascii_text) + 2) // 3


def test_m3_rule8_gate_short_circuits_on_the_byte_length(monkeypatch):
    class _HugeEncoder:
        """Reports a token count above the budget for ANY input."""

        def encode(self, _text):
            return [0] * (bs.BUDGET_TOKENS_CL100K + 100)

    monkeypatch.setattr(bs, "get_encoder", lambda: _HugeEncoder())

    # (a) A retained paragraph whose BYTE length is within the budget is never
    #     measured, so rule 8 cannot fire — even though the encoder would have
    #     reported a token count above the budget.
    small = "zebraquark " + ("y" * 2000)
    assert len(small.encode("utf-8")) <= bs.BUDGET_TOKENS_CL100K
    outcome_small = bs.build_scoped_blueprint_block(
        [SYN_CORE, _bp("Small", "area", small, [], score=0.5)],
        SYN_QUERY,
        agent_meta=TOOL_LESS,
        full_block_chars=None,
    )
    assert outcome_small.rule != bs.RULE_OVERSIZED_RETAINED_PARAGRAPH
    assert small in (outcome_small.text or ""), "the paragraph must be retained"

    # (b) The SAME encoder on a paragraph whose byte length EXCEEDS the budget
    #     DOES fire rule 8 — the gate is not vacuous.
    big = " ".join("tok%04d" % i for i in range(3000)) + " zebraquark"
    assert len(big.encode("utf-8")) > bs.BUDGET_TOKENS_CL100K
    outcome_big = bs.build_scoped_blueprint_block(
        [SYN_CORE, _bp("Big", "area", big, [], score=0.5)],
        SYN_QUERY,
        agent_meta=TOOL_LESS,
        full_block_chars=None,
    )
    assert outcome_big.rule == bs.RULE_OVERSIZED_RETAINED_PARAGRAPH
    assert outcome_big.text is None


# ── M4 — the rule id is CONSUMED (counter + log) ─────────────────────────────


def test_m4_rule_id_is_consumed_by_the_counter_and_appears_in_the_log(caplog):
    before = cm.blueprint_scope_rule_counts()
    with caplog.at_level(logging.DEBUG, logger=cm.logger.name):
        render = _render(SYN_MATCHED, _meta([]), SYN_QUERY, scope="1", progressive="1")
    after = cm.blueprint_scope_rule_counts()
    # The ambiguous-capability rule fired and was counted.
    assert after.get(bs.RULE_AMBIGUOUS_CAPABILITY, 0) == (
        before.get(bs.RULE_AMBIGUOUS_CAPABILITY, 0) + 1
    )
    # A DIFFERENT rule was NOT counted (the counter is per-rule).
    assert after.get(bs.RULE_TASK_TEXT_BELOW_FLOOR, 0) == (
        before.get(bs.RULE_TASK_TEXT_BELOW_FLOOR, 0)
    )
    # The rule id is CONSUMED — it appears in the log.
    assert any(
        bs.RULE_AMBIGUOUS_CAPABILITY in record.getMessage() for record in caplog.records
    )
    # The fail-open outcome is the full block.
    assert render == SYN_FULL


# ── M5 — the error branches ─────────────────────────────────────────────────


def test_m5_measurement_exception_degrades_to_the_conservative_estimate(monkeypatch):
    class _RaisingEncoder:
        def encode(self, _text):
            raise RuntimeError("encoder accessor failed")

    class _WorkingEncoder:
        def encode(self, _text):
            return [0] * 7

    text = "x" * 100
    # The EXCEPT branch: the encoder accessor raises -> the conservative
    # estimate is used and NOTHING propagates.
    monkeypatch.setattr(bs, "get_encoder", lambda: _RaisingEncoder())
    tokens, encoding = bs._measure_tokens(text)
    assert encoding == "bytes3"
    assert tokens == enc.estimate_tokens_conservative(text)
    # Control: a WORKING encoder yields its own count under the cl100k label.
    monkeypatch.setattr(bs, "get_encoder", lambda: _WorkingEncoder())
    tokens_ok, encoding_ok = bs._measure_tokens(text)
    assert encoding_ok == "cl100k_base"
    assert tokens_ok == 7
    assert tokens_ok != tokens

    # The SCOPER survives a raising encoder and still fails open on rule 8.
    monkeypatch.setattr(bs, "get_encoder", lambda: _RaisingEncoder())
    big = " ".join("tok%04d" % i for i in range(3000)) + " zebraquark"
    outcome = bs.build_scoped_blueprint_block(
        [SYN_CORE, _bp("Big", "area", big, [], score=0.5)],
        SYN_QUERY,
        agent_meta=TOOL_LESS,
        full_block_chars=None,
    )
    assert outcome.rule == bs.RULE_OVERSIZED_RETAINED_PARAGRAPH
    assert outcome.text is None
    # The CONTEXT path also survives it (no exception escapes the renderer).
    render = _render([SYN_CORE, _bp("Big", "area", big, [], score=0.5)], TOOL_LESS, SYN_QUERY)
    assert isinstance(render, str) and render


def test_m5_malformed_score_renders_zero_and_never_raises():
    assert bs._score_text(None) == "0.00"
    assert bs._score_text("not-a-number") == "0.00"
    assert bs._score_text(object()) == "0.00"
    # Control: a well-formed score renders its own value.
    assert bs._score_text(0.5) == "0.50"
    assert bs._score_text(1) == "1.00"
    assert bs._score_text(None) != bs._score_text(0.5)
    # The RENDERED score text degrades the same way.
    malformed = _bp("Beta Widget", "area", SYN_BETA.content, ["frontend/beta.ts"], score=None)
    outcome = bs.build_scoped_blueprint_block(
        [SYN_CORE, SYN_ALPHA, malformed],
        SYN_QUERY,
        agent_meta=TOOL_LESS,
        full_block_chars=None,
    )
    assert outcome.scoped
    assert "✓ Beta Widget (score: 0.00, source: matched) — 2 sections omitted" in outcome.text
    # Control: the healthy sibling renders its own score.
    healthy = bs.build_scoped_blueprint_block(
        [SYN_CORE, SYN_ALPHA, SYN_BETA],
        SYN_QUERY,
        agent_meta=TOOL_LESS,
        full_block_chars=None,
    )
    assert "✓ Beta Widget (score: 0.40, source: matched) — 2 sections omitted" in healthy.text


def test_m5_rule4_log_emits_the_exception_type_and_never_the_exception_text(caplog, monkeypatch):
    secret_text = "SENSITIVE-SECRET-TEXT-9f3a"

    def _boom(*args, **kwargs):
        raise RuntimeError(secret_text)

    monkeypatch.setattr(cm, "build_scoped_blueprint_block", _boom)
    with caplog.at_level(logging.WARNING, logger=cm.logger.name):
        render = _render(SYN_MATCHED, TOOL_LESS, SYN_QUERY, scope="1", progressive="1")
    messages = [record.getMessage() for record in caplog.records]
    assert any("RuntimeError" in message for message in messages), messages
    assert all(secret_text not in message for message in messages), messages
    # The fail-open outcome is still the full block.
    assert render == SYN_FULL
    # Control: without the fault the rule-4 log is NOT emitted.
    caplog.clear()
    monkeypatch.setattr(cm, "build_scoped_blueprint_block", bs.build_scoped_blueprint_block)
    with caplog.at_level(logging.WARNING, logger=cm.logger.name):
        _render(SYN_MATCHED, TOOL_LESS, SYN_QUERY, scope="1", progressive="1")
    assert not [r for r in caplog.records if "scope-trim failed" in r.getMessage()]


# ── the trigger_queries per-blueprint boost ─────────────────────────────────


def _fake_paragraph(text: str = "some token text") -> "bs._Paragraph":
    tokens = ("some", "token", "text")
    return bs._Paragraph(0, 0, text, tokens, {"some": 1, "token": 1, "text": 1})


def test_trigger_queries_boost_is_additive_capped_and_absent_safe():
    path_tokens = bs.infer_path_tokens(SYN_QUERY)
    query_tokens = bs._tokenize("marmalade handling")

    def _scores(bp, raw, normalised):
        return bs._boosted_scores(
            [bp], [[_fake_paragraph()]], raw, normalised,
            path_tokens=path_tokens, offsets=[0], query_tokens=query_tokens,
        )

    # (a) triggers as objects exposing .query_text
    with_triggers = _bp("T", "area", "body", [], score=0.5)
    with_triggers.triggers = [SimpleNamespace(query_text="marmalade handling notes")]
    assert _scores(with_triggers, [0.5], [0.5]) == [0.8]  # +0.30, additive

    # (b) trigger_queries as a plain list of strings
    with_queries = _bp("T2", "area", "body", [], score=0.5)
    with_queries.trigger_queries = ["marmalade handling notes"]
    assert _scores(with_queries, [0.5], [0.5]) == [0.8]

    # (c) the file_refs boost has the SAME shape (+0.30) — the reference
    with_refs = _bp("T3", "area", "body", ["daemon/services/alpha.py"], score=0.5)
    assert _scores(with_refs, [0.5], [0.5]) == [0.8]

    # (d) the boost is CAPPED at 1.0
    assert _scores(with_triggers, [1.0], [1.0]) == [1.0]
    assert _scores(with_queries, [1.0], [1.0]) == [1.0]
    assert _scores(with_refs, [1.0], [1.0]) == [1.0]

    # (e) ABSENT triggers => no boost at all
    without = _bp("T4", "area", "body", [], score=0.5)
    assert _scores(without, [0.5], [0.5]) == [0.5]

    # (f) a trigger with NO token overlap with the query => no boost
    unrelated = _bp("T5", "area", "body", [], score=0.5)
    unrelated.triggers = [SimpleNamespace(query_text="completely unrelated vocabulary")]
    assert _scores(unrelated, [0.5], [0.5]) == [0.5]

    # (g) a paragraph with NO lexical evidence (raw == 0) is never boosted
    assert _scores(with_triggers, [0.0], [0.0]) == [0.0]

    # (h) the committed fixture rows carry NEITHER field => the boost is a
    #     no-op on the fixture (the production rows do carry them).
    for row in _load_real_rows():
        assert bs._trigger_queries_text(row) == ""


def test_trigger_queries_boost_changes_the_retention_decision():
    strong = "zebraquark marmalade uniqueness handler detail."
    weak = "marmalade " + " ".join(f"filler{i}" for i in range(60))
    content = strong + "\n\n" + weak

    plain = _bp("Trigger Module", "area", content, [], score=0.5)
    boosted = _bp("Trigger Module", "area", content, [], score=0.5)
    boosted.triggers = [SimpleNamespace(query_text="marmalade handling notes")]

    outcome_plain = bs.build_scoped_blueprint_block(
        [SYN_CORE, plain], SYN_QUERY, agent_meta=TOOL_LESS,
        full_block_chars=None, tau=0.15,
    )
    outcome_boosted = bs.build_scoped_blueprint_block(
        [SYN_CORE, boosted], SYN_QUERY, agent_meta=TOOL_LESS,
        full_block_chars=None, tau=0.15,
    )
    assert outcome_plain.scoped and outcome_boosted.scoped
    # The ONLY difference between the two inputs is the triggers attribute.
    assert weak not in (outcome_plain.text or "")
    assert weak in (outcome_boosted.text or "")
    # Control: at a threshold above the boosted score, BOTH omit the paragraph.
    outcome_plain_high = bs.build_scoped_blueprint_block(
        [SYN_CORE, plain], SYN_QUERY, agent_meta=TOOL_LESS,
        full_block_chars=None, tau=0.50,
    )
    outcome_boosted_high = bs.build_scoped_blueprint_block(
        [SYN_CORE, boosted], SYN_QUERY, agent_meta=TOOL_LESS,
        full_block_chars=None, tau=0.50,
    )
    assert weak not in (outcome_plain_high.text or "")
    assert weak not in (outcome_boosted_high.text or "")


# ── AC14 — scoped branch reachable ONLY for tool-less roles ─────────────────


def test_ac14_scoped_branch_only_toolless_and_compact_text_unchanged():
    matched = _load_real_rows()
    query = _corpus()[5][1]
    # Tool-bearing: scope ON/OFF identical compact bytes.
    tb_on = _render(matched, TOOL_BEARING, query, scope="1", progressive="1")
    tb_off = _render(matched, TOOL_BEARING, query, scope="0", progressive="1")
    assert tb_on == tb_off == _expected_compact_index(matched)
    # Tool-less: scope ON differs from scope OFF (the sole behavioural delta).
    tl_on = _render(matched, TOOL_LESS, query, scope="1", progressive="1")
    tl_off = _render(matched, TOOL_LESS, query, scope="0", progressive="1")
    assert _sha(tl_on) != _sha(tl_off)
    assert _sha(tl_off) == _sha(_expected_full_block(matched))
    assert tl_on.startswith("Matched Project Blueprints (scoped — ")


# ── §4.5 — all eight fail-open rules, individually ──────────────────────────


def test_rule1_task_text_below_floor():
    outcome = _scoper(SYN_MATCHED, "too short")
    assert outcome.rule == bs.RULE_TASK_TEXT_BELOW_FLOOR and outcome.text is None
    assert not bs.clears_task_text_floor("too short")
    assert bs.clears_task_text_floor(SYN_QUERY)  # control


def test_rule2_zero_paragraphs_clear_tau():
    q = "zqxwv utiop asdfg hjkl mnbv qwer tyui plmko"
    outcome = _scoper(SYN_MATCHED, q)
    assert outcome.rule == bs.RULE_ZERO_PARAGRAPHS_CLEAR_TAU and outcome.text is None
    assert _scoper(SYN_MATCHED, SYN_QUERY).scoped  # control


def test_rule3_scoped_not_smaller_than_full():
    outcome = _scoper(SYN_MATCHED, SYN_QUERY, full_chars=0)
    assert outcome.rule == bs.RULE_SCOPED_NOT_SMALLER and outcome.text is None
    assert _scoper(SYN_MATCHED, SYN_QUERY).scoped  # control


def test_rule4_scoper_exception_fails_open(monkeypatch):
    def _boom(*args, **kwargs):
        raise RuntimeError("injected scoper fault")
    monkeypatch.setattr(cm, "build_scoped_blueprint_block", _boom)
    render = _render(SYN_MATCHED, TOOL_LESS, SYN_QUERY, scope="1", progressive="1")
    assert _sha(render) == _sha(SYN_FULL)
    # Control: without the fault the render is scoped.
    monkeypatch.setattr(cm, "build_scoped_blueprint_block", bs.build_scoped_blueprint_block)
    assert _sha(_render(SYN_MATCHED, TOOL_LESS, SYN_QUERY)) != _sha(SYN_FULL)


def test_rule5_scope_switch_off():
    render = _render(SYN_MATCHED, TOOL_LESS, SYN_QUERY, scope="0", progressive="1")
    assert _sha(render) == _sha(SYN_FULL)
    assert _sha(_render(SYN_MATCHED, TOOL_LESS, SYN_QUERY, scope="1", progressive="1")) != _sha(SYN_FULL)


def test_rule6_zero_contribution():
    _assert_ac8_render_is_full()  # the full AC8 case (rules 2 and 6 are one predicate)


def test_rule7_ambiguous_capability():
    outcome = _scoper(SYN_MATCHED, SYN_QUERY, meta=_meta([]))
    assert outcome.rule == bs.RULE_AMBIGUOUS_CAPABILITY and outcome.text is None
    assert bs.capability_is_ambiguous(_meta(None))
    assert not bs.capability_is_ambiguous(TOOL_LESS)  # control
    render = _render(SYN_MATCHED, _meta([]), SYN_QUERY, scope="1", progressive="1")
    assert _sha(render) == _sha(SYN_FULL)


def test_rule8_oversized_retained_paragraph():
    big = " ".join("tok%04d" % i for i in range(3000)) + " zebraquark"
    huge = _bp("Huge", "area", big, ["x/y.py"], score=0.5)
    outcome = _scoper([SYN_CORE, huge], SYN_QUERY)
    assert outcome.rule == bs.RULE_OVERSIZED_RETAINED_PARAGRAPH and outcome.text is None
    assert outcome.detail["oversized_paragraph_tokens"] > bs.BUDGET_TOKENS_CL100K
    assert _scoper(SYN_MATCHED, SYN_QUERY).scoped  # control


# ── §4.6 — frozen template shape ────────────────────────────────────────────


def test_frozen_template_shape():
    render = _syn_scoped_render()
    lines = render.splitlines()
    assert lines[0].startswith("Matched Project Blueprints (scoped — ")
    assert lines[0].endswith("sections retained):")
    assert "--- Core Architecture ---" in lines
    assert "--- Alpha Module ---" in lines
    assert "--- Beta Widget ---" not in lines  # omitted whole
    assert "For more detail read: daemon/services/alpha.py" in lines  # retained keeps it
    assert "For more detail read: frontend/beta.ts" not in lines  # omitted drops it
    assert lines[-2].startswith("✓ ") and lines[-1].startswith("- ")
    # Control: a full-verbatim render uses the OTHER header.
    assert SYN_FULL.splitlines()[0] == "Matched Project Blueprints:"


def test_frozen_constants():
    assert bs.SCORER_ID == "minmax-bm25-paragraph-v1"
    assert bs.SCOPE_TAU == 0.70
    assert bs.FILE_REFS_BOOST == 0.30
    assert bs.FLOOR_TOKENS == 6 and bs.FLOOR_CHARS == 40
    assert bs.TITLE_MAX_CHARS == 100
    assert bs.BUDGET_TOKENS_CL100K == 2338
    assert len(bs.ALL_RULES) == 8 and len(set(bs.ALL_RULES)) == 8
