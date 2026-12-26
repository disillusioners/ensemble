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
  * The ONLY source-level checks are the ones that are ABOUT the source (the
    layering / hot-path contracts). They are AST-based (module-level imports,
    no ``tiktoken`` import/call), never line-pinned.
  * NO private helpers (``_measure_tokens`` / ``_score_text`` /
    ``_boosted_scores`` / ``_Paragraph`` / ``_trigger_queries_text``) are
    called directly — every assertion goes through the public seam
    (``_build_blueprint_block_text`` / ``build_scoped_blueprint_block``).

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
#: Post-scrub digest of the committed corpus manifest (top-level
#: ``excerpt_semantics`` added in cycle 2b; all 28 .txt files unchanged).
MANIFEST_SHA256 = "ff950bf041717cc7c480cd1700a3fc2a9ffb9f6f6b6169279f2e53610498f377"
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

#: Measured offline lookup table (tiktoken cl100k_base, this repo). The
#: conservative estimator (/1) must NEVER under-count any of these, and the
#: old /2 divisor would have under-counted emoji-8x4B (16 < 23) and
#: flags-4x4B (12 < 24).
_MEASURED_CL100K_TABLE = (
    ("ascii-prose", "The quick brown fox jumps.", 6),
    ("ascii-code", "def f(x): return x+1 #ok", 10),
    ("cjk", "日本語のテスト文字列でトークン数を確認する", 21),
    ("emoji-8x4B", "🚀🔥🎯✅💡🧩🛡️⚡", 23),
    ("flags-4x4B", "🇺🇸🇯🇵🇩🇪🇫🇷", 24),
    ("emoji-zwj", "👨‍👩‍👧‍👦🚀✨", 23),
    ("mixed-cjk-emoji", "テスト🚀確認✅文字列🔥", 16),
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
    """INDEPENDENT reimplementation of the pre-1a full verbatim template."""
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
    """The same oracle, but None-SAFE (M1)."""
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
    """Derive the receiver population the way the harness does (NOT hard-coded 56)."""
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
    """The import must resolve INSIDE the tree this file lives in."""
    root = str(REPO_ROOT)
    resolved = Path(cm.__file__).resolve()
    assert str(resolved).startswith(root + os.sep), (
        f"context_messages resolved to {resolved}, which is NOT under the "
        f"derived tree root {REPO_ROOT}"
    )
    assert resolved == REPO_ROOT / "daemon" / "services" / "context_messages.py"
    assert Path(__file__).resolve().parents[2] == REPO_ROOT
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
    manifest = json.loads(manifest_bytes.decode("utf-8"))
    # excerpt_semantics (cycle 2b) must be present at the top level.
    assert "excerpt_semantics" in manifest, "manifest lost excerpt_semantics"
    for entry in manifest["entries"]:
        digest = hashlib.sha256(
            (CORPUS_DIR / entry["file"]).read_bytes()
        ).hexdigest()
        assert digest == entry["sha256"], f"{entry['id']} digest drift"
    for task_id, digest in CORPUS_REPINNED.items():
        entry = next(e for e in manifest["entries"] if e["id"] == task_id)
        assert entry["sha256"] == digest, f"{task_id} re-pin drift"
    assert _sha("mutated") != REAL_FIXTURE_SHA256


def test_ac13_calibration_file_agrees_with_the_production_constants():
    data = json.loads(CALIBRATION_FILE.read_text(encoding="utf-8"))
    assert data["frozen_tau"] == bs.SCOPE_TAU
    assert data["scorer_id"] == bs.SCORER_ID
    assert data["production_budget"]["tokens"] == bs.BUDGET_TOKENS_CL100K
    assert data["tuning_set"]["fixture_sha256"] == REAL_FIXTURE_SHA256
    assert data["tuning_set"]["corpus_manifest_sha256"] == MANIFEST_SHA256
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
    # The UUID pattern is LIVE (built, never pasted — committed set carries
    # no UUID literal), so the assertion above is not vacuous.
    synthetic_uuid = "-".join(["ab" * 4, "cd" * 2, "ef" * 2, "ab" * 2, "cd" * 6])
    assert UUID_RE.findall(synthetic_uuid) == [synthetic_uuid]
    compact = _render(matched, TOOL_BEARING, "", scope="1", progressive="1")
    assert compact.count("blueprint_get") >= 1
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
    toolless = _render(matched, TOOL_LESS, query, scope="1", progressive="1")
    assert _sha(toolless) != _sha(expected_compact)


# ── AC3 / GR4 — scope OFF: every receiver == pre-1a ──────────────────────────
#
# RE-PINNED 53 -> 56 (commission adaptive-team, 2026-12-26: three new agents x
# one receiver each = +3; the scope-OFF byte-identical and progressive-OFF drift
# legs were re-measured for all 56 receivers and show NO drift — the COUNT moved,
# the content did not). The population stays DERIVED from the receiver set
# (never hard-coded); only the literal expectation moves. The tripwire is
# UNCHANGED: the legs still fail on a receiver's scope-off byte drift AND on a
# mis-derived population.


def test_ac3_scope_off_all_receivers_byte_identical_and_count_56():
    matched = _load_real_rows()
    receivers = _receivers()
    assert len(receivers) == 56, f"derived {len(receivers)} receivers, expected 56"
    assert all((AGENTS_DIR / name / "meta.json").exists() for name in RECEIVER_OPT_OUT)
    full = _expected_full_block(matched)
    compact = _expected_compact_index(matched)
    assert _sha(full) != _sha(compact)
    for role, allow in receivers.items():
        render = _render(matched, _meta(allow), _corpus()[2][1], scope="0", progressive="1")
        expected = compact if _capability(allow) == "tool_bearing" else full
        assert _sha(render) == _sha(expected), f"scope-OFF drift for role {role}"


# ── AC15 — progressive OFF x scope ON == pre-1a for every receiver ──────────


def test_ac15_progressive_off_scope_on_all_receivers():
    matched = _load_real_rows()
    receivers = _receivers()
    full = _expected_full_block(matched)
    # RE-PINNED 53 -> 56 (commission adaptive-team, 2026-12-26) — the SAME
    # population move as the AC3 leg; see the dated note there.
    assert len(receivers) == 56
    for role, allow in receivers.items():
        render = _render(matched, _meta(allow), _corpus()[3][1], scope="1", progressive="0")
        assert _sha(render) == _sha(full), f"progressive-OFF drift for role {role}"
    compact = _render(matched, TOOL_BEARING, "", scope="1", progressive="1")
    assert _sha(compact) != _sha(full)


# ── §4.7 — the 2x2 CONTRACT, asserted structurally ─────────────────────────


def test_contract_2x2_scope_by_progressive_matrix():
    matched = _load_real_rows()
    query = _corpus()[0][1]
    full = _expected_full_block(matched)
    compact = _expected_compact_index(matched)
    assert _render(matched, TOOL_LESS, query, scope="0", progressive="1") == full
    assert _render(matched, TOOL_BEARING, query, scope="0", progressive="1") == compact
    assert _render(matched, TOOL_LESS, query, scope="1", progressive="0") == full
    assert _render(matched, TOOL_BEARING, query, scope="1", progressive="0") == full
    scoped = _render(matched, TOOL_LESS, query, scope="1", progressive="1")
    assert scoped.startswith("Matched Project Blueprints (scoped — ")
    assert scoped != full
    assert _render(matched, TOOL_BEARING, query, scope="1", progressive="1") == compact
    assert scoped.count("blueprint_get") == 0
    assert UUID_RE.findall(scoped) == []
    for bp in matched:
        assert str(bp.id) not in scoped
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
    assert ruled_seen == 4, f"expected 4 rule-1 corpus texts, got {ruled_seen}"
    assert scoped_seen == 24, f"expected 24 scoped corpus texts, got {scoped_seen}"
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
    assert lines[0] == "Matched Project Blueprints (scoped — 3 of 6 sections retained):"
    check_lines = [ln for ln in lines if ln.startswith("✓ ")]
    assert len(check_lines) == 1, f"expected 1 omitted-blueprint line, got {check_lines}"
    assert check_lines[0] == "✓ Beta Widget (score: 0.40, source: matched) — 2 sections omitted"
    dash_lines = [ln for ln in lines if ln.startswith("- ")]
    assert len(dash_lines) == 1, f"expected 1 omitted-paragraph title, got {dash_lines}"
    assert dash_lines[0] == "- completely unrelated gamma nonsense text here."
    assert len(bs.paragraph_title("x" * 500)) <= 101
    assert len(bs.paragraph_title("short sentence. more")) <= 101
    mutated = render + "\n✓ Spurious (score: 0.00, source: matched) — 1 sections omitted"
    mutated_checks = [ln for ln in mutated.splitlines() if ln.startswith("✓ ")]
    assert len(mutated_checks) == 2 != 1


# ── AC6 — whole-paragraph granularity ───────────────────────────────────────


def test_ac6_whole_paragraph_granularity():
    render = _syn_scoped_render()
    retained = bs.split_paragraphs(SYN_ALPHA.content)[0]
    omitted = bs.split_paragraphs(SYN_ALPHA.content)[1]
    index_start = min(
        (i for i, ln in enumerate(render.splitlines()) if ln.startswith(("✓ ", "- "))),
        default=len(render.splitlines()),
    )
    content_body = "\n".join(render.splitlines()[:index_start])
    assert retained in content_body, "retained paragraph not verbatim in render body"
    assert omitted not in content_body, "omitted paragraph leaked into the content body"
    assert omitted[:40] not in content_body, "front-slice of omitted paragraph in content body"
    assert "A second sentence that must never appear" not in render, "tail of omitted paragraph leaked"
    assert omitted in SYN_FULL
    assert bs.paragraph_title(omitted) in render
    matched = _load_real_rows()
    text = _corpus()[0][1]
    real = _render(matched, TOOL_LESS, text, scope="1", progressive="1")
    for bp in matched:
        for para in bs.split_paragraphs(bp.content):
            if para in real:
                assert para in bp.content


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
        assert core_content + "SENTINEL" not in outcome.text
    assert scoped_count == 24


# ── AC8 / GR2 — zero-contribution ⇒ full verbatim ───────────────────────────


def test_ac8_zero_contribution_full_block():
    render = _assert_ac8_render_is_full()
    empty_area = _bp("Empty Area", "area", "   \n\n  ", [], score=0.9)
    matched = [SYN_CORE, empty_area]
    outcome = bs.build_scoped_blueprint_block(
        matched, SYN_QUERY, agent_meta=TOOL_LESS, full_block_chars=len(SYN_FULL)
    )
    assert outcome.rule == bs.RULE_ZERO_CONTRIBUTION
    assert outcome.text is None
    assert _sha(render) == _sha(_expected_full_block(matched))
    assert bs.build_scoped_blueprint_block(
        [SYN_CORE, SYN_ALPHA], SYN_QUERY, agent_meta=TOOL_LESS,
        full_block_chars=len(_expected_full_block([SYN_CORE, SYN_ALPHA])),
    ).scoped


def test_ac8_rule_is_load_bearing_in_memory_mutation(monkeypatch):
    original = cm.build_scoped_blueprint_block

    def _neutralize_rule6(matched, user_query, *, agent_meta=None, full_block_chars=None, tau=None):
        outcome = original(
            matched, user_query, agent_meta=agent_meta,
            full_block_chars=full_block_chars, tau=tau,
        )
        if outcome.rule == bs.RULE_ZERO_CONTRIBUTION:
            return bs.ScopeOutcome("Matched Project Blueprints (scoped — 0 of 0 sections retained):\n--- Phantom ---\n")
        return outcome

    assert _sha(_assert_ac8_render_is_full()) == _sha(_assert_ac8_render_is_full())
    monkeypatch.setattr(cm, "build_scoped_blueprint_block", _neutralize_rule6)
    empty_area = _bp("Empty Area", "area", "   \n\n  ", [], score=0.9)
    mutated = _render([SYN_CORE, empty_area], TOOL_LESS, SYN_QUERY, scope="1", progressive="1")
    assert _sha(mutated) != _sha(_expected_full_block([SYN_CORE, empty_area]))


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
    assert ef.env_flag_enabled("__T4A_MISSING__") is True
    os.environ["__T4A_MISSING__"] = "no"
    try:
        assert ef.env_flag_enabled("__T4A_MISSING__") is False
    finally:
        os.environ.pop("__T4A_MISSING__", None)


def test_ac9_extended_policy_is_adoptable_through_parameters_only(caplog):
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
    with caplog.at_level(logging.WARNING, logger=ef.logger.name):
        assert _call("banana", **extended_kwargs) is True
    assert any("not in the disable set" in record.getMessage() for record in caplog.records)
    caplog.clear()
    with caplog.at_level(logging.WARNING, logger=ef.logger.name):
        assert _call("banana") is True
    assert not [r for r in caplog.records if "not in the disable set" in r.getMessage()]
    for raw, expected in default_cases.items():
        assert _call(raw) is expected, f"default policy drifted for {raw!r}"
        assert _call(raw, **extended_kwargs) is expected, f"extended drifted for {raw!r}"
    assert ef.DISABLE_VALUES < ef.EXTENDED_DISABLE_VALUES
    assert ef.EXTENDED_TRUTHY_VALUES == frozenset({"1", "true", "yes", "on", ""})


# ── B2 — layering ────────────────────────────────────────────────────────────


def _module_level_env_flag_imports(module_file: Path):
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
    assert not (REPO_ROOT / "daemon" / "services" / "_env_flag.py").exists()
    assert not (REPO_ROOT / "daemon" / "tools" / "_env_flag.py").exists()
    helper_tree = ast.parse(helper.read_text(encoding="utf-8"))
    for node in ast.walk(helper_tree):
        if isinstance(node, ast.ImportFrom):
            assert (node.module or "").split(".")[0] not in ("daemon", "services", "tools")
            assert node.level == 0
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert alias.name.split(".")[0] not in ("daemon", "services", "tools")
    for module_name, wrapper_name in PHASE0_WRAPPER_SITES:
        module = importlib.import_module(module_name)
        module_file = Path(module.__file__).resolve()
        tree, imports = _module_level_env_flag_imports(module_file)
        assert imports, f"{module_name} does not import the shared helper"
        for node in imports:
            assert node in tree.body, (
                f"{module_name} imports the helper INSIDE a function — it must be eager"
            )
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
    assert len({name for _module, name in PHASE0_WRAPPER_SITES}) == 6


# ── B3 — hot path: no lazy encoder resolution, conservative over-count ─────


def test_b3_scope_module_never_resolves_an_encoder_lazily():
    scope_file = Path(bs.__file__).resolve()
    assert scope_file == REPO_ROOT / "daemon" / "services" / "_blueprint_scope.py"
    tree = ast.parse(scope_file.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert "tiktoken" not in alias.name
        if isinstance(node, ast.ImportFrom):
            assert "tiktoken" not in (node.module or "")
        if isinstance(node, ast.Call):
            target = node.func
            name = target.id if isinstance(target, ast.Name) else getattr(target, "attr", "")
            assert "tiktoken" not in name
    assert bs.get_encoder is enc.get_encoder
    assert bs.estimate_tokens_conservative is enc.estimate_tokens_conservative
    encoder_tree = ast.parse(
        (REPO_ROOT / "daemon" / "_token_encoder.py").read_text(encoding="utf-8")
    )
    # Cycle 2b: the leaf is STDLIB-ONLY — warm_encoder (and with it the
    # tiktoken import) was removed; tiktoken resolution now lives in
    # daemon/loader.py + daemon/manager.py (boot warm), never on the hot path.
    tiktoken_imports = [
        node for node in ast.walk(encoder_tree)
        if isinstance(node, ast.Import)
        and any("tiktoken" in alias.name for alias in node.names)
    ]
    assert not tiktoken_imports, "the token-encoder leaf must not import tiktoken"
    # The divisor is 1 (cycle 2b) and warm_encoder is gone.
    assert enc._CONSERVATIVE_ESTIMATE_BYTES_PER_TOKEN == 1
    assert not hasattr(enc, "warm_encoder")


def test_b3_conservative_estimator_overcounts_measured_table():
    """NEVER skips: the measured table is the offline oracle."""
    for label, text, true_tokens in _MEASURED_CL100K_TABLE:
        estimate = enc.estimate_tokens_conservative(text)
        assert estimate >= true_tokens, (
            f"{label}: estimate {estimate} < measured {true_tokens}"
        )
    # The old /2 divisor would have under-counted these two.
    for label, text, true_tokens in _MEASURED_CL100K_TABLE:
        if label in ("emoji-8x4B", "flags-4x4B"):
            old = (len(text.encode("utf-8")) + 1) // 2
            assert old < true_tokens, f"{label}: /2 did not under-count ({old} >= {true_tokens})"
    # Optional cross-check against tiktoken if it is importable + cached.
    try:
        import tiktoken

        encoder = tiktoken.get_encoding("cl100k_base")
    except Exception:
        encoder = None
    if encoder is not None:
        for row in _load_real_rows():
            for paragraph in bs.split_paragraphs(row.content):
                actual = len(encoder.encode(paragraph))
                estimate = enc.estimate_tokens_conservative(paragraph)
                assert estimate >= actual, (
                    f"{row.name}: estimate {estimate} < cl100k {actual}"
                )
        # CJK sample, meaningful multibyte case.
        cjk = "蓝图上下文注入路径上的段落分数由保守的字节基准估算器计算。"
        assert enc.estimate_tokens_conservative(cjk) >= len(encoder.encode(cjk))
    # Fail loudly if the estimator ever drops below the table's true tokens
    # (already asserted above — re-assert as a single aggregate guard).
    assert all(
        enc.estimate_tokens_conservative(text) >= true for _l, text, true in _MEASURED_CL100K_TABLE
    )


# ── M1 — None-safe rows ─────────────────────────────────────────────────────


def test_m1_malformed_row_degrades_to_the_full_block_and_never_drops_context():
    malformed = SimpleNamespace(
        id=None, name=None, kind=None, score=None, content=None, file_refs=None, tags=[]
    )
    matched = [SYN_CORE, malformed]
    render = _render(matched, TOOL_LESS, SYN_QUERY, scope="1", progressive="1")
    assert render == _expected_full_block_none_safe(matched)
    assert render.startswith("Matched Project Blueprints:")
    assert SYN_CORE.content in render
    assert "--- Core Architecture ---" in render
    assert "✓  (score: 0.00, source: matched)" in render
    healthy = _bp("Healthy", "area", "body text", ["x/y.py"], score=0.5)
    healthy_render = _render([SYN_CORE, healthy], TOOL_LESS, SYN_QUERY, scope="1", progressive="1")
    assert healthy_render != render
    assert _expected_full_block_none_safe([SYN_CORE, healthy]) == _expected_full_block(
        [SYN_CORE, healthy]
    )


# ── M2 — byte basis ─────────────────────────────────────────────────────────


def test_m2_conservative_estimate_is_byte_based_not_char_based():
    cjk = "中文估算"
    ascii_text = "abcd"
    assert len(cjk) == len(ascii_text)
    assert enc.estimate_tokens_conservative(cjk) > enc.estimate_tokens_conservative(ascii_text)
    assert enc.estimate_tokens_conservative(cjk) != (len(cjk) + 2) // 3
    assert enc.estimate_tokens_conservative(cjk) >= (len(cjk) + 2) // 3
    assert enc.estimate_tokens_conservative("a" * 200) == 2 * enc.estimate_tokens_conservative("a" * 100)
    assert (len(cjk) + 2) // 3 == (len(ascii_text) + 2) // 3


# ── M3 — rule-8 byte-length gate ────────────────────────────────────────────


def test_m3_rule8_gate_short_circuits_on_the_byte_length(monkeypatch):
    class _HugeEncoder:
        def encode(self, _text):
            return [0] * (bs.BUDGET_TOKENS_CL100K + 100)

    monkeypatch.setattr(bs, "get_encoder", lambda: _HugeEncoder())
    small = "zebraquark " + ("y" * 2000)
    assert len(small.encode("utf-8")) <= bs.BUDGET_TOKENS_CL100K
    outcome_small = bs.build_scoped_blueprint_block(
        [SYN_CORE, _bp("Small", "area", small, [], score=0.5)],
        SYN_QUERY,
        agent_meta=TOOL_LESS,
        full_block_chars=None,
    )
    assert outcome_small.rule != bs.RULE_OVERSIZED_RETAINED_PARAGRAPH
    assert small in (outcome_small.text or "")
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


# ── M4 — the rule id is CONSUMED (counter + log) ────────────────────────────


def test_m4_rule_id_is_consumed_by_the_counter_and_appears_in_the_log(caplog):
    before = cm.blueprint_scope_rule_counts()
    with caplog.at_level(logging.DEBUG, logger=cm.logger.name):
        render = _render(SYN_MATCHED, _meta([]), SYN_QUERY, scope="1", progressive="1")
    after = cm.blueprint_scope_rule_counts()
    assert after.get(bs.RULE_AMBIGUOUS_CAPABILITY, 0) == (
        before.get(bs.RULE_AMBIGUOUS_CAPABILITY, 0) + 1
    )
    assert after.get(bs.RULE_TASK_TEXT_BELOW_FLOOR, 0) == (
        before.get(bs.RULE_TASK_TEXT_BELOW_FLOOR, 0)
    )
    assert any(
        bs.RULE_AMBIGUOUS_CAPABILITY in record.getMessage() for record in caplog.records
    )
    assert render == SYN_FULL


# ── M5 — error branches (public API only) ───────────────────────────────────


def test_m5_measurement_exception_degrades_to_the_conservative_estimate(monkeypatch, caplog):
    class _RaisingEncoder:
        def encode(self, _text):
            raise RuntimeError("encoder accessor failed")

    class _WorkingEncoder:
        def encode(self, _text):
            return [0] * 50

    big = " ".join("tok%04d" % i for i in range(3000)) + " zebraquark"
    assert len(big.encode("utf-8")) > bs.BUDGET_TOKENS_CL100K

    # Raising encoder -> rule 8 fires, encoding == "bytes1", caplog WARNING.
    monkeypatch.setattr(bs, "get_encoder", lambda: _RaisingEncoder())
    with caplog.at_level(logging.WARNING, logger=cm.logger.name):
        outcome = bs.build_scoped_blueprint_block(
            [SYN_CORE, _bp("Big", "area", big, [], score=0.5)],
            SYN_QUERY,
            agent_meta=TOOL_LESS,
            full_block_chars=None,
        )
    assert outcome.rule == bs.RULE_OVERSIZED_RETAINED_PARAGRAPH
    assert outcome.text is None
    assert outcome.detail["oversized_paragraph_encoding"] == "bytes1"
    assert any("RuntimeError" in record.getMessage() for record in caplog.records)
    # Working encoder (returns < BUDGET) -> the same input is retained.
    caplog.clear()
    monkeypatch.setattr(bs, "get_encoder", lambda: _WorkingEncoder())
    outcome_ok = bs.build_scoped_blueprint_block(
        [SYN_CORE, _bp("Big", "area", big, [], score=0.5)],
        SYN_QUERY,
        agent_meta=TOOL_LESS,
        full_block_chars=None,
    )
    assert outcome_ok.scoped
    assert big in (outcome_ok.text or "")

    # The context render survives a raising encoder (no exception escapes).
    monkeypatch.setattr(bs, "get_encoder", lambda: _RaisingEncoder())
    render = _render([SYN_CORE, _bp("Big", "area", big, [], score=0.5)], TOOL_LESS, SYN_QUERY)
    assert isinstance(render, str) and render


def test_m5_malformed_score_renders_zero_and_never_raises():
    # Public-API path 1: _build_blueprint_full_block with a None score.
    malformed = _bp("Beta Widget", "area", SYN_BETA.content, ["frontend/beta.ts"], score=None)
    block = cm._build_blueprint_full_block([SYN_CORE, SYN_ALPHA, malformed])
    assert "(score: 0.00, source: matched)" in block
    # Public-API path 2: the omitted index of a scoped render.
    outcome = bs.build_scoped_blueprint_block(
        [SYN_CORE, SYN_ALPHA, malformed],
        SYN_QUERY,
        agent_meta=TOOL_LESS,
        full_block_chars=None,
    )
    assert outcome.scoped
    assert "✓ Beta Widget (score: 0.00, source: matched) — 2 sections omitted" in outcome.text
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
    assert render == SYN_FULL
    caplog.clear()
    monkeypatch.setattr(cm, "build_scoped_blueprint_block", bs.build_scoped_blueprint_block)
    with caplog.at_level(logging.WARNING, logger=cm.logger.name):
        _render(SYN_MATCHED, TOOL_LESS, SYN_QUERY, scope="1", progressive="1")
    assert not [r for r in caplog.records if "scope-trim failed" in r.getMessage()]


# ── BLOCKING 1 — wrong-typed file_refs + seam guard ─────────────────────────


def test_blocking1_wrong_typed_file_refs_degrade_gracefully():
    # file_refs as an int and as a str must NOT raise and must NOT iterate
    # the value char-by-character.
    for bad_refs in (5, "oops"):
        row = SimpleNamespace(
            id="bad", name="BadRefs", kind="area", score=0.5,
            content="some body paragraph here.", file_refs=bad_refs, tags=[],
        )
        block = cm._build_blueprint_full_block([SYN_CORE, row])
        assert "For more detail read:" not in block, f"refs leaked for {bad_refs!r}"
        render = cm._build_blueprint_block_text(
            [SYN_CORE, row], agent_meta=TOOL_LESS, user_query=SYN_QUERY
        )
        assert isinstance(render, str)
    # malformed score/content/name/kind also degrade.
    for bad in (
        _bp("X", "area", "body", [], score="not-a-number"),
        SimpleNamespace(id="r", name=5, kind="area", score=0.5, content="body", file_refs=[], tags=[]),
        SimpleNamespace(id="r", name="X", kind=5, score=0.5, content="body", file_refs=[], tags=[]),
        SimpleNamespace(id="r", name="X", kind="area", score=0.5, content=5, file_refs=[], tags=[]),
    ):
        block = cm._build_blueprint_full_block([SYN_CORE, bad])
        assert isinstance(block, str)
        r = cm._build_blueprint_block_text([SYN_CORE, bad], agent_meta=TOOL_LESS, user_query=SYN_QUERY)
        assert isinstance(r, str)
    # malformed_rows is counted in the scoper.
    row = SimpleNamespace(id="bad", name="BadRefs", kind="area", score=0.5, content="body paragraph text here.", file_refs=5, tags=[])
    outcome = bs.build_scoped_blueprint_block(
        [SYN_CORE, row], SYN_QUERY, agent_meta=TOOL_LESS, full_block_chars=None
    )
    assert outcome.detail.get("malformed_rows", 0) >= 1


def test_blocking1_full_block_raises_once_no_reentry_and_propagates(monkeypatch, caplog):
    secret = "SECRET-BLOCKING-1-xyz"
    calls = {"n": 0}

    def _raising(matched):
        calls["n"] += 1
        raise RuntimeError(secret)

    monkeypatch.setattr(cm, "_build_blueprint_full_block", _raising)
    with caplog.at_level(logging.ERROR, logger=cm.logger.name):
        with pytest.raises(RuntimeError):
            cm._build_blueprint_block_text(SYN_MATCHED, agent_meta=TOOL_LESS, user_query=SYN_QUERY)
    # The renderer is called ONCE (no re-entry) and the exception propagates
    # to the outer seam, which owns the single ERROR log (see the seam test).
    assert calls["n"] == 1, f"re-entry detected: {calls['n']} calls"
    msgs = [r.getMessage() for r in caplog.records]
    assert all(secret not in m for m in msgs)


async def test_blocking1_seam_does_not_raise_omits_block(monkeypatch, caplog):
    secret = "SECRET-BLOCKING-1-xyz"
    calls = {"n": 0}

    def _raising(matched):
        calls["n"] += 1
        raise RuntimeError(secret)

    monkeypatch.setattr(cm, "_build_blueprint_full_block", _raising)

    async def _match(project_id=None, query=None):
        return [SYN_CORE, SYN_ALPHA]

    manager = SimpleNamespace()
    manager._project_repository = SimpleNamespace(
        get=lambda pid: None,
        get_metadata=lambda pid, key: True,
    )
    manager._blueprint_matcher = SimpleNamespace(match=_match)
    manager._skill_injection_service = None
    manager._engine = None

    agent_meta = SimpleNamespace(
        id=None, blueprint_inactive=False, context_injection=None, skill_injection=None
    )

    with caplog.at_level(logging.ERROR, logger=cm.logger.name):
        persistent, ephemeral = await cm.assemble_context_messages(
            instance_id="inst-1",
            user_query=SYN_QUERY,
            project_id="proj-1",
            agent_meta=agent_meta,
            manager=manager,
            instance_repository=None,
            parent_id=None,
        )
    assert isinstance(persistent, list)
    assert isinstance(ephemeral, list)
    joined = " ".join(str(getattr(m, "content", "")) for m in persistent)
    assert "Core Architecture" not in joined
    assert "Alpha Module" not in joined
    msgs = [r.getMessage() for r in caplog.records]
    assert any("RuntimeError" in m for m in msgs), msgs
    assert all(secret not in m for m in msgs), msgs


# ── trigger_queries boost (public API only) ──────────────────────────────────


def test_trigger_queries_boost_is_additive_capped_and_absent_safe():
    # The committed fixture carries NEITHER field -> the boost is a no-op there.
    for row in _load_real_rows():
        assert getattr(row, "triggers", None) is None
        assert getattr(row, "trigger_queries", None) is None

    strong = "zebraquark marmalade uniqueness handler detail."
    weak = "marmalade " + " ".join(f"filler{i}" for i in range(60))
    content = strong + "\n\n" + weak

    # ABSENT triggers -> no boost (weak paragraph omitted at tau=0.15).
    plain = _bp("Trigger Module", "area", content, [], score=0.5)
    outcome_plain = bs.build_scoped_blueprint_block(
        [SYN_CORE, plain], SYN_QUERY, agent_meta=TOOL_LESS, full_block_chars=None, tau=0.15
    )
    assert weak not in (outcome_plain.text or "")

    # triggers (objects with .query_text) -> weak retained at tau=0.15.
    boosted = _bp("Trigger Module", "area", content, [], score=0.5)
    boosted.triggers = [SimpleNamespace(query_text="marmalade handling notes")]
    outcome_boosted = bs.build_scoped_blueprint_block(
        [SYN_CORE, boosted], SYN_QUERY, agent_meta=TOOL_LESS, full_block_chars=None, tau=0.15
    )
    assert weak in (outcome_boosted.text or "")

    # trigger_queries (plain list) -> same shape, weak retained.
    boosted2 = _bp("Trigger Module", "area", content, [], score=0.5)
    boosted2.trigger_queries = ["marmalade handling notes"]
    outcome_boosted2 = bs.build_scoped_blueprint_block(
        [SYN_CORE, boosted2], SYN_QUERY, agent_meta=TOOL_LESS, full_block_chars=None, tau=0.15
    )
    assert weak in (outcome_boosted2.text or "")

    # file_refs boost has the SAME shape -> weak retained (reference).
    boosted3 = _bp("Trigger Module", "area", content, ["daemon/services/alpha.py"], score=0.5)
    outcome_boosted3 = bs.build_scoped_blueprint_block(
        [SYN_CORE, boosted3], SYN_QUERY, agent_meta=TOOL_LESS, full_block_chars=None, tau=0.15
    )
    assert weak in (outcome_boosted3.text or "")

    # UNRELATED trigger -> no boost (weak omitted).
    unrelated = _bp("Trigger Module", "area", content, [], score=0.5)
    unrelated.triggers = [SimpleNamespace(query_text="completely unrelated vocabulary")]
    outcome_unrel = bs.build_scoped_blueprint_block(
        [SYN_CORE, unrelated], SYN_QUERY, agent_meta=TOOL_LESS, full_block_chars=None, tau=0.15
    )
    assert weak not in (outcome_unrel.text or "")

    # Capped at 1.0: a paragraph already at score 1.0 stays retained at tau=1.0
    # regardless of triggers (the boost cannot push above 1.0).
    high = _bp("High", "area", "zebraquark marmalade uniqueness handler detail.", [], score=0.5)
    high.triggers = [SimpleNamespace(query_text="marmalade")]
    outcome_high = bs.build_scoped_blueprint_block(
        [SYN_CORE, high], SYN_QUERY, agent_meta=TOOL_LESS, full_block_chars=None, tau=1.0
    )
    assert outcome_high.scoped
    assert "zebraquark marmalade uniqueness handler detail." in (outcome_high.text or "")

    # At tau=0.50 both the boosted and unboosted omit the weak paragraph.
    outcome_plain_high = bs.build_scoped_blueprint_block(
        [SYN_CORE, plain], SYN_QUERY, agent_meta=TOOL_LESS, full_block_chars=None, tau=0.50
    )
    outcome_boosted_high = bs.build_scoped_blueprint_block(
        [SYN_CORE, boosted], SYN_QUERY, agent_meta=TOOL_LESS, full_block_chars=None, tau=0.50
    )
    assert weak not in (outcome_plain_high.text or "")
    assert weak not in (outcome_boosted_high.text or "")


# ── AC14 — scoped branch reachable ONLY for tool-less roles ─────────────────


def test_ac14_scoped_branch_only_toolless_and_compact_text_unchanged():
    matched = _load_real_rows()
    query = _corpus()[5][1]
    tb_on = _render(matched, TOOL_BEARING, query, scope="1", progressive="1")
    tb_off = _render(matched, TOOL_BEARING, query, scope="0", progressive="1")
    assert tb_on == tb_off == _expected_compact_index(matched)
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
    assert bs.clears_task_text_floor(SYN_QUERY)


def test_rule2_zero_paragraphs_clear_tau():
    q = "zqxwv utiop asdfg hjkl mnbv qwer tyui plmko"
    outcome = _scoper(SYN_MATCHED, q)
    assert outcome.rule == bs.RULE_ZERO_PARAGRAPHS_CLEAR_TAU and outcome.text is None
    assert _scoper(SYN_MATCHED, SYN_QUERY).scoped


def test_rule3_scoped_not_smaller_than_full():
    # Rule 3: scoped >= full chars -> returns full block.
    outcome = _scoper(SYN_MATCHED, SYN_QUERY, full_chars=0)
    assert outcome.rule == bs.RULE_SCOPED_NOT_SMALLER and outcome.text is None
    assert _scoper(SYN_MATCHED, SYN_QUERY).scoped
    # Through the public seam the render is a string (full block on rule 3).
    render = _render(SYN_MATCHED, TOOL_LESS, SYN_QUERY, scope="1", progressive="1")
    assert isinstance(render, str)


def test_rule4_scoper_exception_fails_open(caplog, monkeypatch):
    def _boom(*args, **kwargs):
        raise RuntimeError("injected scoper fault")

    monkeypatch.setattr(cm, "build_scoped_blueprint_block", _boom)
    with caplog.at_level(logging.WARNING, logger=cm.logger.name):
        render = _render(SYN_MATCHED, TOOL_LESS, SYN_QUERY, scope="1", progressive="1")
    assert _sha(render) == _sha(SYN_FULL)
    assert any(bs.RULE_SCOPER_EXCEPTION in r.getMessage() or "RuntimeError" in r.getMessage() for r in caplog.records)
    # The seam already built full_block -> returned without re-entry.
    monkeypatch.setattr(cm, "build_scoped_blueprint_block", bs.build_scoped_blueprint_block)
    assert _sha(_render(SYN_MATCHED, TOOL_LESS, SYN_QUERY)) != _sha(SYN_FULL)


def test_rule5_scope_switch_off_through_seam(caplog):
    # progressive=1, scope=0, tool-less -> rule 5.
    before = cm.blueprint_scope_rule_counts()
    with caplog.at_level(logging.DEBUG, logger=cm.logger.name):
        render = _render(SYN_MATCHED, TOOL_LESS, SYN_QUERY, scope="0", progressive="1")
    after = cm.blueprint_scope_rule_counts()
    assert _sha(render) == _sha(SYN_FULL)
    assert after.get(bs.RULE_SCOPE_SWITCH_OFF, 0) == before.get(bs.RULE_SCOPE_SWITCH_OFF, 0) + 1
    assert any(bs.RULE_SCOPE_SWITCH_OFF in r.getMessage() for r in caplog.records)


def test_rule6_zero_contribution():
    _assert_ac8_render_is_full()


def test_rule7_ambiguous_capability():
    outcome = _scoper(SYN_MATCHED, SYN_QUERY, meta=_meta([]))
    assert outcome.rule == bs.RULE_AMBIGUOUS_CAPABILITY and outcome.text is None
    assert bs.capability_is_ambiguous(_meta(None))
    assert not bs.capability_is_ambiguous(TOOL_LESS)
    render = _render(SYN_MATCHED, _meta([]), SYN_QUERY, scope="1", progressive="1")
    assert _sha(render) == _sha(SYN_FULL)


def test_rule8_oversized_retained_paragraph():
    big = " ".join("tok%04d" % i for i in range(3000)) + " zebraquark"
    huge = _bp("Huge", "area", big, ["x/y.py"], score=0.5)
    outcome = _scoper([SYN_CORE, huge], SYN_QUERY)
    assert outcome.rule == bs.RULE_OVERSIZED_RETAINED_PARAGRAPH and outcome.text is None
    assert outcome.detail["oversized_paragraph_tokens"] > bs.BUDGET_TOKENS_CL100K
    assert _scoper(SYN_MATCHED, SYN_QUERY).scoped
    # Through the seam: returns the full block.
    render = _render([SYN_CORE, huge], TOOL_LESS, SYN_QUERY, scope="1", progressive="1")
    assert _sha(render) == _sha(_expected_full_block([SYN_CORE, huge]))


# ── §4.6 — frozen template shape ────────────────────────────────────────────


def test_frozen_template_shape():
    render = _syn_scoped_render()
    lines = render.splitlines()
    assert lines[0].startswith("Matched Project Blueprints (scoped — ")
    assert lines[0].endswith("sections retained):")
    assert "--- Core Architecture ---" in lines
    assert "--- Alpha Module ---" in lines
    assert "--- Beta Widget ---" not in lines
    assert "For more detail read: daemon/services/alpha.py" in lines
    assert "For more detail read: frontend/beta.ts" not in lines
    assert lines[-2].startswith("✓ ") and lines[-1].startswith("- ")
    assert SYN_FULL.splitlines()[0] == "Matched Project Blueprints:"


def test_frozen_constants():
    assert bs.SCORER_ID == "minmax-bm25-paragraph-v1"
    assert bs.SCOPE_TAU == 0.70
    assert bs.FILE_REFS_BOOST == 0.30
    assert bs.FLOOR_TOKENS == 6 and bs.FLOOR_CHARS == 40
    assert bs.TITLE_MAX_CHARS == 100
    assert bs.BUDGET_TOKENS_CL100K == 2338
    assert len(bs.ALL_RULES) == 8 and len(set(bs.ALL_RULES)) == 8


# ── ROUND 4 — None-row fix, literal-None capability, O4 refs filter ─────────


def test_none_row_dropped_before_scoped_render_no_fallback():
    """The round-4 blocking fix: a None row must NOT inflate the fallback rate."""
    before = cm.blueprint_scope_rule_counts()
    outcome = bs.build_scoped_blueprint_block(
        [SYN_CORE, None, SYN_ALPHA],
        SYN_QUERY,
        agent_meta=TOOL_LESS,
        full_block_chars=None,
    )
    after = cm.blueprint_scope_rule_counts()
    # No exception / no rule fired — the scoped render proceeds.
    assert outcome.rule is None
    assert outcome.text is not None
    # The dropped None row stays OBSERVABLE.
    assert outcome.detail["malformed_rows"] == 1
    # The rule counters are UNCHANGED (no rule-4 exception was swallowed).
    assert after == before
    assert after.get(bs.RULE_SCOPER_EXCEPTION, 0) == before.get(bs.RULE_SCOPER_EXCEPTION, 0)
    # The surviving rows are both rendered.
    assert SYN_CORE.content in outcome.text
    retained = bs.split_paragraphs(SYN_ALPHA.content)[0]
    assert retained in outcome.text
    # DISCRIMINATING CONTROL: the same call WITHOUT the None row produces the
    # same scoped text and malformed_rows == 0.
    control = bs.build_scoped_blueprint_block(
        [SYN_CORE, SYN_ALPHA],
        SYN_QUERY,
        agent_meta=TOOL_LESS,
        full_block_chars=None,
    )
    assert control.rule is None
    assert control.text == outcome.text
    assert control.detail.get("malformed_rows", 0) == 0


def test_capability_is_ambiguous_for_none_agent_meta():
    """A None agent_meta is capability-ambiguous (rule 7) — public API."""
    assert bs.capability_is_ambiguous(None) is True
    # Control: a tool-less role with an explicit allow-list is NOT ambiguous.
    assert bs.capability_is_ambiguous(TOOL_LESS) is False
    # Through the public scoper: None meta fires rule 7.
    outcome = bs.build_scoped_blueprint_block(
        SYN_MATCHED, SYN_QUERY, agent_meta=None, full_block_chars=None
    )
    assert outcome.rule == bs.RULE_AMBIGUOUS_CAPABILITY
    assert outcome.text is None


def test_o4_non_string_file_refs_are_filtered_not_stringified():
    """O4: non-string refs are FILTERED (not stringified) in both renderers."""
    row = SimpleNamespace(
        id="r", name="MixedRefs", kind="area", score=0.5,
        content="zebraquark marmalade uniqueness handler detail.",
        file_refs=["ok", 7], tags=[],
    )
    # Full verbatim block.
    block = cm._build_blueprint_full_block([row])
    refs_line = next(ln for ln in block.splitlines() if ln.startswith("For more detail read:"))
    assert refs_line == "For more detail read: ok"
    assert "7" not in refs_line
    # Scoped render (the row is retained).
    outcome = bs.build_scoped_blueprint_block(
        [SYN_CORE, row], SYN_QUERY, agent_meta=TOOL_LESS, full_block_chars=None
    )
    assert outcome.scoped
    scoped_refs_line = next(
        ln for ln in outcome.text.splitlines() if ln.startswith("For more detail read:")
    )
    assert scoped_refs_line == "For more detail read: ok"
    assert "7" not in scoped_refs_line
    # CONTROL: two string refs render BOTH in both renderers.
    row2 = SimpleNamespace(
        id="r2", name="MixedRefs2", kind="area", score=0.5,
        content="zebraquark marmalade uniqueness handler detail.",
        file_refs=["ok", "two"], tags=[],
    )
    block2 = cm._build_blueprint_full_block([row2])
    refs_line2 = next(ln for ln in block2.splitlines() if ln.startswith("For more detail read:"))
    assert refs_line2 == "For more detail read: ok, two"
    outcome2 = bs.build_scoped_blueprint_block(
        [SYN_CORE, row2], SYN_QUERY, agent_meta=TOOL_LESS, full_block_chars=None
    )
    assert outcome2.scoped
    scoped_refs_line2 = next(
        ln for ln in outcome2.text.splitlines() if ln.startswith("For more detail read:")
    )
    assert scoped_refs_line2 == "For more detail read: ok, two"
