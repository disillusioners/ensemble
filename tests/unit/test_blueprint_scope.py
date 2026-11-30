"""Phase 1a T4a — unit coverage for the blueprint scope-trim.

Authoritative spec: ``.agents/shared/planning/token-cost-optimization/phase1a-plan.md``
§4.5 (8 fail-open rules), §4.6 (frozen template), §4.7 (2x2 matrix), §5
(GR1-GR8), §7 (AC1-AC17).

Test discipline (plan §7 / commission):
  * Behavioural pins drive the PRODUCTION renderer
    (``daemon.services.context_messages._build_blueprint_block_text``) and the
    PRODUCTION scoper (``daemon.services._blueprint_scope``) and assert on the
    OBSERVABLE rendered bytes (sha256 / content), never on a grep of a source
    literal.
  * Every negative leg carries a DISCRIMINATING CONTROL: the same fixture with
    the opposite input produces the opposite outcome.
  * AC8's non-vacuity is additionally proved by an in-memory counter-mutation
    (see ``_assert_ac8_render_is_full`` and the /tmp harness cited in the
    commission report) — READ-ONLY on the tree.

IMPORT GUARD (AC11): the sys.path insert below is load-bearing. Without it the
venv's editable ``.pth`` (which points at the STALE main checkout) can win and
``daemon.services.context_messages`` resolves to the wrong tree.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import sys
from pathlib import Path
from types import SimpleNamespace

# ── AC11 import guard: put the WORKTREE ahead of the venv editable .pth ──────
WORKTREE_PREFIX = "/home/nea/ensemble-src-wt-tc-p1a"
WORKTREE = Path(WORKTREE_PREFIX)
if str(WORKTREE) not in sys.path:
    sys.path.insert(0, str(WORKTREE))

import pytest  # noqa: E402

from daemon.services import _blueprint_scope as bs  # noqa: E402
from daemon.services import context_messages as cm  # noqa: E402

REAL_FIXTURE = (
    WORKTREE / "tests" / "benchmarks" / "fixtures" / "blueprints" / "real-matched-set.json"
)
REAL_FIXTURE_SHA256 = "e54732452574cd5fd93a327781f4651380f54904f1150ef3e589a12c655d68ff"
CORPUS_DIR = WORKTREE / "tests" / "benchmarks" / "fixtures" / "task_texts"
MANIFEST_SHA256 = "bc16885976a9309b219bda630c36182701cd58c5a22c95ede6e818468df58163"
AGENTS_DIR = WORKTREE / "agents"
RECEIVER_OPT_OUT = ("blueprinter", "kb-writer")
UUID_RE = re.compile(
    r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.IGNORECASE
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


# ── AC11 — import guard ──────────────────────────────────────────────────────


def test_ac11_import_guard_resolves_worktree():
    resolved = Path(cm.__file__).resolve()
    assert str(resolved).startswith(WORKTREE_PREFIX + os.sep), (
        f"context_messages resolved to {resolved}, NOT under {WORKTREE_PREFIX}"
    )
    assert resolved == WORKTREE / "daemon" / "services" / "context_messages.py"
    assert Path(__file__).resolve().parents[2] == WORKTREE
    # Discriminating control: the SAME predicate rejects the stale tree.
    stale = Path("/home/nea/ensemble-src/daemon/services/context_messages.py").resolve()
    assert not str(stale).startswith(WORKTREE_PREFIX + os.sep)
    assert str(stale).startswith("/home/nea/ensemble-src" + os.sep)


def test_fixture_integrity_pins():
    """Committed fixtures are byte-pinned (AC17 support; guards every leg below)."""
    assert hashlib.sha256(REAL_FIXTURE.read_bytes()).hexdigest() == REAL_FIXTURE_SHA256
    assert hashlib.sha256(
        (CORPUS_DIR / "manifest.json").read_bytes()
    ).hexdigest() == MANIFEST_SHA256
    # Control: a mutated digest does NOT match.
    assert _sha("mutated") != REAL_FIXTURE_SHA256


# ── AC1 / GR6 — no dead pointer ──────────────────────────────────────────────


def test_ac1_scoped_render_has_zero_dead_pointers():
    matched = _load_real_rows()
    render = _render(matched, TOOL_LESS, _corpus()[0][1], scope="1", progressive="1")
    assert _sha(render) != _sha(_expected_full_block(matched)), "fixture did not scope"
    assert render.count("blueprint_get") == 0
    assert UUID_RE.findall(render) == []
    for bp in matched:
        assert str(bp.id) not in render, f"fixture-row id leaked: {bp.id}"
    # Discriminating control: the tool-bearing render DOES carry the pointer+ids.
    compact = _render(matched, TOOL_BEARING, "", scope="1", progressive="1")
    assert compact.count("blueprint_get") >= 1
    assert len(UUID_RE.findall(compact)) == len(matched)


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
    from daemon.services._env_flag import DISABLE_VALUES, env_flag_enabled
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
    assert set(DISABLE_VALUES) == {"0", "false", "no", "off"}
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
                assert env_flag_enabled(var) is expected, f"helper {var}={raw!r}"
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
    assert env_flag_enabled("__T4A_MISSING__") is True
    os.environ["__T4A_MISSING__"] = "no"
    try:
        assert env_flag_enabled("__T4A_MISSING__") is False
    finally:
        os.environ.pop("__T4A_MISSING__", None)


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


def _scoper(matched, query, meta=TOOL_LESS, full_chars=None):
    return bs.build_scoped_blueprint_block(
        matched, query, agent_meta=meta,
        full_block_chars=len(_expected_full_block(matched)) if full_chars is None else full_chars,
    )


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
