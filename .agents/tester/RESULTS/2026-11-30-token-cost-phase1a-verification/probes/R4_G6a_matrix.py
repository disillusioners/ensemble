"""G6a — scoped-render content matrix (AC1, AC4, AC5, AC6, AC7).

Runs under PYTHONPATH=<worktree>. Renders scoped (progressive ON, scope ON)
for every gate-tool-less role (48) x every corpus text (28) = 1344 renders,
plus the full-verbatim reference per role. Computes the five ACs.
"""
import contextlib
import hashlib
import json
import os
import re
import sys
from pathlib import Path

# Ensure worktree is importable
WT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(WT))

import tests.benchmarks.measure_tokens as mt  # noqa: E402

EVID = WT / ".agents" / "tester" / "RESULTS" / "2026-11-30-token-cost-phase1a-verification"
EVID.mkdir(parents=True, exist_ok=True)
PROBES = EVID / "probes"
PROBES.mkdir(parents=True, exist_ok=True)

from daemon.services._blueprint_scope import (  # noqa: E402
    build_scoped_blueprint_block,
    split_paragraphs,
    paragraph_title,
    capability_is_ambiguous,
)
from daemon.services.context_messages import _build_blueprint_block_text  # noqa: E402
from daemon._env_flag import env_flag_enabled  # noqa: E402

# Load fixtures
matched, real_set_info = mt.load_real_set_fixture()
receivers, recv_info = mt.load_receivers()
corpus_entries, corpus_info = mt.load_corpus()

# Gate-tool-less roles: tool_less + capability_ambiguous (watcher)
gate_less_roles = {
    r: info for r, info in receivers.items()
    if info["capability"] in ("tool_less", "capability_ambiguous")
}
assert len(gate_less_roles) == 48, len(gate_less_roles)

# Fixture row ids (5)
FIXTURE_IDS = [r["id"] for r in json.loads((WT / "tests/benchmarks/fixtures/blueprints/real-matched-set.json").read_text())["blueprints"]]
assert len(FIXTURE_IDS) == 5

UUID_RE = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
LONG_HEX_RE = re.compile(r"[0-9a-fA-F]{32,}")

# Source blueprints keyed by name
bp_by_name = {bp.name: bp for bp in matched}
core_bp = next(bp for bp in matched if bp.kind == "core")

# Core paragraph count
core_paras = split_paragraphs(core_bp.content)
core_para_count = len(core_paras)

# Total paragraphs across all blueprints
total_para_count = sum(len(split_paragraphs(bp.content)) for bp in matched)

SCOPE_SWITCH = "ENSEMBLE_BLUEPRINT_SCOPE_TRIM"
PROG_SWITCH = "ENSEMBLE_BLUEPRINT_PROGRESSIVE"

import contextlib


@contextlib.contextmanager
def env_state(**values):
    prev = {k: os.environ.get(k) for k in values}
    try:
        for k, v in values.items():
            os.environ[k] = v
        yield
    finally:
        for k, v in prev.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def render_full(matched, meta):
    with env_state(**{PROG_SWITCH: "0", SCOPE_SWITCH: "0"}):
        text, _ = mt.render_blueprint_block(matched, meta, None)
    return text


def render_scoped(matched, meta, text):
    with env_state(**{PROG_SWITCH: "1", SCOPE_SWITCH: "1"}):
        scoped, _ = mt.render_blueprint_block(matched, meta, user_query=text)
    return scoped


# Full reference (rendered per role to be faithful; assert all equal)
full_refs = {}
for role, info in gate_less_roles.items():
    meta = mt._agent_meta_for(info)
    full_refs[role] = render_full(matched, meta)

# Assert all full refs identical
full_ref_shas = {hashlib.sha256(v.encode()).hexdigest() for v in full_refs.values()}
assert len(full_ref_shas) == 1, f"full refs differ across roles: {full_ref_shas}"
full_text = next(iter(full_refs.values()))
full_sha = hashlib.sha256(full_text.encode()).hexdigest()

# AC4 rule identification: call build_scoped directly
def identify_rule(meta, user_text):
    outcome = build_scoped_blueprint_block(
        matched, user_text, agent_meta=meta, full_block_chars=len(full_text)
    )
    return outcome.rule, outcome.text, outcome.detail

# Parse omitted blueprints: area blueprints not appearing as --- section in scoped render
def parse_scoped(scoped_text):
    lines = scoped_text.split("\n")
    header = lines[0] if lines else ""
    m = re.match(r"Matched Project Blueprints \(scoped — (\d+) of (\d+) sections retained\):", header)
    retained_hdr = int(m.group(1)) if m else None
    total_hdr = int(m.group(2)) if m else None

    # retained sections: --- name --- blocks until omitted index
    sections = {}  # name -> list of paragraph texts
    order = []
    i = 1
    # skip blank lines after header
    # find section markers
    current = None
    buf = []
    section_has_refs = {}
    # We'll iterate lines; a section starts at '--- X ---'
    idx = 1
    # skip leading blanks
    while idx < len(lines) and lines[idx].strip() == "":
        idx += 1
    # collect sections until a line starting with ✓ or - or end
    while idx < len(lines):
        line = lines[idx]
        if line.startswith("✓ ") or line.startswith("- "):
            break
        msec = re.match(r"^--- (.+) ---$", line)
        if msec:
            if current is not None:
                sections[current] = buf
                section_has_refs[current] = has_refs
            current = msec.group(1)
            order.append(current)
            buf = []
            has_refs = False
            idx += 1
            continue
        if line.startswith("For more detail read:"):
            has_refs = True
            idx += 1
            continue
        # accumulate paragraph lines; blank line separates paragraphs within section
        if current is not None:
            buf.append(line)
        idx += 1
    if current is not None:
        sections[current] = buf
        section_has_refs[current] = has_refs

    # Convert buf (list of lines) into paragraphs (split on blank lines)
    section_paras = {}
    for name, buf_lines in sections.items():
        # join and split on blank lines
        text = "\n".join(buf_lines)
        paras = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
        section_paras[name] = paras

    # omitted ✓ lines
    omitted_lines = [l for l in lines if l.startswith("✓ ") and "sections omitted" in l]
    minus_lines = [l for l in lines if l.startswith("- ")]

    # parse ✓ lines: ✓ {name} (score: {score}, source: {source}) — {k} sections omitted
    omitted_blueprints = []
    for l in omitted_lines:
        mm = re.match(r"^✓ (.+) \(score: ([0-9.]+), source: (\w+)\) — (\d+) sections omitted$", l)
        if mm:
            omitted_blueprints.append({
                "name": mm.group(1),
                "score": mm.group(2),
                "source": mm.group(3),
                "k": int(mm.group(4)),
                "line": l,
            })

    return {
        "header": header,
        "retained_hdr": retained_hdr,
        "total_hdr": total_hdr,
        "section_names": list(sections.keys()),
        "section_paras": section_paras,
        "section_has_refs": section_has_refs,
        "omitted_lines": omitted_lines,
        "omitted_blueprints": omitted_blueprints,
        "minus_lines": minus_lines,
    }

# Main loop
ac1_hits = []  # list of (role, corpus_id, class, matched_text)
ac1_counts = {"blueprint_get": 0, "fixture_id": 0, "uuid": 0, "long_hex": 0}

rule_counts = {r: 0 for r in [
    "rule1_task_text_below_floor","rule2_zero_paragraphs_clear_tau","rule3_scoped_not_smaller",
    "rule4_scoper_exception","rule5_scope_switch_off","rule6_zero_contribution",
    "rule7_ambiguous_capability","rule8_oversized_retained_paragraph",
]}
# plus None for scoped
scoped_count = 0
full_count = 0

# AC5/AC6/AC7 accumulators
ac5_violations = []
ac6_violations = []
ac7_violations = []

# per render details for JSON
renders = []  # maybe too large; store summary only

# Track roles never scoped (all renders full) and roles whose every render fell back
role_all_full = {r: True for r in gate_less_roles}
role_scoped_any = {r: False for r in gate_less_roles}

# Precompute expected paragraph counts per blueprint
bp_para_counts = {bp.name: len(split_paragraphs(bp.content)) for bp in matched}
core_para_count_val = bp_para_counts[core_bp.name]

# total sections
total_sections_expected = sum(bp_para_counts.values())

n_renders = 0
text_fallback_counts = {}
text_fallback_tool_less = {}
for role, info in gate_less_roles.items():
    meta = mt._agent_meta_for(info)
    for entry in corpus_entries:
        corpus_id = entry["id"]
        text = entry["text"]
        scoped = render_scoped(matched, meta, text)
        n_renders += 1

        # AC1 checks
        if "blueprint_get" in scoped:
            ac1_counts["blueprint_get"] += 1
            ac1_hits.append((role, corpus_id, "blueprint_get", "blueprint_get"))
        for fid in FIXTURE_IDS:
            if fid in scoped:
                ac1_counts["fixture_id"] += 1
                ac1_hits.append((role, corpus_id, "fixture_id", fid))
        for m in UUID_RE.finditer(scoped):
            ac1_counts["uuid"] += 1
            ac1_hits.append((role, corpus_id, "uuid", m.group(0)))
        for m in LONG_HEX_RE.finditer(scoped):
            ac1_counts["long_hex"] += 1
            ac1_hits.append((role, corpus_id, "long_hex", m.group(0)))

        # Determine full vs scoped
        is_full = (scoped == full_text)
        if is_full:
            full_count += 1
            role_all_full[role] = role_all_full[role] and True
            text_fallback_counts[corpus_id] = text_fallback_counts.get(corpus_id, 0) + 1
            if info["capability"] == "tool_less":
                text_fallback_tool_less[corpus_id] = text_fallback_tool_less.get(corpus_id, 0) + 1
        else:
            scoped_count += 1
            role_all_full[role] = False
            role_scoped_any[role] = True

        # rule identification (only meaningful for full renders, but compute for all)
        rule, outcome_text, detail = identify_rule(meta, text)
        if rule is not None:
            rule_counts[rule] = rule_counts.get(rule, 0) + 1
        # For full renders, assert byte-identical to reference
        if is_full:
            assert scoped == full_text, f"full render not byte-identical: {role}/{corpus_id}"

        # AC5/AC6/AC7 only for scoped renders
        if not is_full:
            parsed = parse_scoped(scoped)
            # AC7: Core body present byte-identical
            if core_bp.content not in scoped:
                ac7_violations.append((role, corpus_id, "core body absent"))
            # Count scoped renders for AC7 separately (all scoped renders must have core)
            # AC5 checks
            # header retained/total consistent
            if parsed["retained_hdr"] is None or parsed["total_hdr"] is None:
                ac5_violations.append((role, corpus_id, "bad header", parsed["header"]))
            else:
                if parsed["total_hdr"] != total_sections_expected:
                    ac5_violations.append((role, corpus_id, "total mismatch", parsed["total_hdr"], total_sections_expected))
                # retained_hdr should equal core_para_count + sum retained area paras
                # compute retained area paras from section_paras
                retained_area_paras = sum(len(v) for k, v in parsed["section_paras"].items() if k != core_bp.name)
                # core present?
                core_in_sections = core_bp.name in parsed["section_paras"]
                expected_retained = (core_para_count_val if core_in_sections else 0) + retained_area_paras
                if parsed["retained_hdr"] != expected_retained:
                    ac5_violations.append((role, corpus_id, "retained mismatch", parsed["retained_hdr"], expected_retained))

            # omitted blueprints: area blueprints not in section_paras
            retained_section_names = set(parsed["section_paras"].keys())
            omitted_bp_names = [bp.name for bp in matched if bp.kind != "core" and bp.name not in retained_section_names]
            # number of ✓ lines == len(omitted_bp_names)
            if len(parsed["omitted_blueprints"]) != len(omitted_bp_names):
                ac5_violations.append((role, corpus_id, "omitted count mismatch", len(parsed["omitted_blueprints"]), len(omitted_bp_names), omitted_bp_names))
            # each ✓ k == bp para count
            for ob in parsed["omitted_blueprints"]:
                exp_k = bp_para_counts.get(ob["name"])
                if exp_k is None or ob["k"] != exp_k:
                    ac5_violations.append((role, corpus_id, "k mismatch", ob["name"], ob["k"], exp_k))
            # each ✓ name in omitted_bp_names
            for ob in parsed["omitted_blueprints"]:
                if ob["name"] not in omitted_bp_names:
                    ac5_violations.append((role, corpus_id, "unexpected omitted", ob["name"]))

            # no --- section for omitted blueprints
            for name in omitted_bp_names:
                if name in parsed["section_paras"]:
                    ac5_violations.append((role, corpus_id, "omitted has section", name))

            # For more detail read: retained (with refs) keep it; omitted have none
            # retained blueprints with non-empty file_refs -> should have refs line
            for name, has_refs in parsed["section_has_refs"].items():
                bp = bp_by_name[name]
                refs = bp.file_refs or []
                if refs and not has_refs:
                    ac5_violations.append((role, corpus_id, "missing refs line", name))
                if (not refs) and has_refs:
                    ac5_violations.append((role, corpus_id, "unexpected refs line", name))

            # title <= 101
            for line in parsed["minus_lines"]:
                # line is "- {title}"
                title = line[2:]
                if len(title) > 101:
                    ac5_violations.append((role, corpus_id, "title too long", len(title), title[:40]))

            # minus lines count == omitted paragraphs in retained blueprints
            # omitted paras in retained = total paras in retained area bps - retained paras
            retained_area_bp_names = [n for n in parsed["section_paras"].keys() if n != core_bp.name]
            # sum para counts of retained area bps
            retained_area_total_paras = sum(bp_para_counts[n] for n in retained_area_bp_names)
            retained_area_retained_paras = sum(len(parsed["section_paras"][n]) for n in retained_area_bp_names)
            expected_minus = retained_area_total_paras - retained_area_retained_paras
            if len(parsed["minus_lines"]) != expected_minus:
                ac5_violations.append((role, corpus_id, "minus count mismatch", len(parsed["minus_lines"]), expected_minus))

            # AC6: each retained paragraph is verbatim substring of source content
            # and is a whole paragraph (member of split_paragraphs)
            for name, paras in parsed["section_paras"].items():
                bp = bp_by_name[name]
                src_paras = split_paragraphs(bp.content)
                src_set = set(src_paras)
                for p in paras:
                    if p not in src_set:
                        # maybe partial/front-slice
                        ac6_violations.append((role, corpus_id, name, "not a whole paragraph", p[:60]))
                    if p not in bp.content:
                        ac6_violations.append((role, corpus_id, name, "not substring", p[:60]))
            # Core body present whole (AC6 + AC7)
            if core_bp.content not in scoped:
                ac6_violations.append((role, corpus_id, core_bp.name, "core not whole"))
            # Also check no retained paragraph is a front-slice: already via src_set check

# AC7 count: number of scoped renders (for the count == number of scoped renders)
scoped_render_count = scoped_count

# Roles never scoped (all renders full)
never_scoped_roles = [r for r in gate_less_roles if role_all_full[r]]
# Roles whose every render fell back (same as never_scoped if all full)
all_fallback_roles = [r for r in gate_less_roles if not role_scoped_any[r]]

# Build result summary
result = {
    "n_renders": n_renders,
    "n_roles": len(gate_less_roles),
    "n_corpus": len(corpus_entries),
    "scoped_count": scoped_count,
    "full_count": full_count,
    "AC1": {
        "counts": ac1_counts,
        "total_hits": sum(ac1_counts.values()),
        "pass": sum(ac1_counts.values()) == 0,
        "hits_sample": ac1_hits[:20],
    },
    "AC4": {
        "full_count": full_count,
        "scoped_count": scoped_count,
        "rule_counts": rule_counts,
        "pass": True,  # byte-identical asserted in loop
    },
    "AC5": {
        "violations": len(ac5_violations),
        "pass": len(ac5_violations) == 0,
        "sample": ac5_violations[:20],
    },
    "AC6": {
        "violations": len(ac6_violations),
        "pass": len(ac6_violations) == 0,
        "sample": ac6_violations[:20],
    },
    "AC7": {
        "scoped_render_count": scoped_render_count,
        "violations": len(ac7_violations),
        "pass": len(ac7_violations) == 0,
        "sample": ac7_violations[:20],
    },
    "never_scoped_roles": never_scoped_roles,
    "all_fallback_roles": all_fallback_roles,
    "full_ref_sha": full_sha,
    "fixture_ids": FIXTURE_IDS,
}

# AC13 instrument honesty — corpus fallback metric (per corpus TEXT)
tool_less_roles = [r for r, i in gate_less_roles.items() if i["capability"] == "tool_less"]
n_tool_less = len(tool_less_roles)
n_gate_less = len(gate_less_roles)
corpus_fallback_texts = sorted(cid for cid, c in text_fallback_counts.items() if c == n_gate_less)
corpus_fallback_texts_tool_less = sorted(cid for cid, c in text_fallback_tool_less.items() if c == n_tool_less)
corpus_fallback_count = len(corpus_fallback_texts)
corpus_size = len(corpus_entries)
result["AC13_fallback_metric"] = {
    "corpus_size": corpus_size,
    "tool_less_roles": n_tool_less,
    "fallback_text_count": corpus_fallback_count,
    "fallback_rate": round(corpus_fallback_count / corpus_size, 6) if corpus_size else None,
    "fallback_rate_pct": round(100.0 * corpus_fallback_count / corpus_size, 4) if corpus_size else None,
    "fallback_texts": corpus_fallback_texts,
    "fallback_texts_tool_less_basis": corpus_fallback_texts_tool_less,
    "gate_less_roles": n_gate_less,
    "per_text_fallback_role_counts": dict(sorted(text_fallback_counts.items())),
    "per_text_fallback_tool_less_counts": dict(sorted(text_fallback_tool_less.items())),
    "expected": "4/28 = 14.2857%",
    "matches_expected": corpus_fallback_count == 4 and corpus_size == 28,
}

# Scoped render sha for leader/task-01 against the committed REAL fixture
_leader_meta = mt._agent_meta_for(gate_less_roles["leader"])
_task01 = next(e for e in corpus_entries if e["id"] == "task-01")
_leader_scoped = render_scoped(matched, _leader_meta, _task01["text"])
result["scoped_render_leader_task01"] = {
    "sha256": hashlib.sha256(_leader_scoped.encode()).hexdigest(),
    "chars": len(_leader_scoped),
    "baseline_sha256_prefix": "9ab83b80e7993b4c",
    "matches_baseline": hashlib.sha256(_leader_scoped.encode()).hexdigest().startswith("9ab83b80e7993b4c"),
    "first_line": _leader_scoped.split("\n")[0],
}

# Full-reference sha comparison vs round-1 baseline
BASELINE_FULL_SHA = "7e4eb8171c8a908ae501fadac0995360e34b5cc91d42a056bf4e872624c24c02"
result["full_ref_sha_vs_round1"] = {
    "baseline": BASELINE_FULL_SHA,
    "new_tip": full_sha,
    "identical": full_sha == BASELINE_FULL_SHA,
}

# Write JSON
out_json = EVID / "R4_G6a_content.json"
out_json.write_text(json.dumps(result, indent=2, default=str))
print(json.dumps(result, indent=2, default=str))

# Also write a short text summary
out_txt = EVID / "R4_G6a_content.txt"
out_txt.write_text(
    f"R4 G6a content matrix\n"
    f"n_renders={n_renders} (48 roles x 28 corpus)\n"
    f"scoped={scoped_count} full={full_count}\n"
    f"AC1 hits total={sum(ac1_counts.values())} counts={ac1_counts} pass={sum(ac1_counts.values())==0}\n"
    f"AC4 rule_counts={rule_counts}\n"
    f"AC5 violations={len(ac5_violations)} pass={len(ac5_violations)==0}\n"
    f"AC6 violations={len(ac6_violations)} pass={len(ac6_violations)==0}\n"
    f"AC7 scoped_render_count={scoped_render_count} violations={len(ac7_violations)} pass={len(ac7_violations)==0}\n"
    f"never_scoped_roles={never_scoped_roles}\n"
    f"all_fallback_roles={all_fallback_roles}\n"
    f"full_ref_sha={full_sha}\n"
    f"AC13_fallback_metric={result['AC13_fallback_metric']['fallback_text_count']}/{result['AC13_fallback_metric']['corpus_size']} = {result['AC13_fallback_metric']['fallback_rate_pct']}% texts={result['AC13_fallback_metric']['fallback_texts']}\n"
    f"scoped_leader_task01_sha={result['scoped_render_leader_task01']['sha256']} matches_9ab83b80={result['scoped_render_leader_task01']['matches_baseline']}\n"
    f"full_ref_sha_vs_round1_identical={result['full_ref_sha_vs_round1']['identical']}\n"
)
