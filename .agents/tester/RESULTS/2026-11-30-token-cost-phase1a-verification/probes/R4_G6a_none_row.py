"""R4 G6a — the None-row case (headline) + the AC13 fallback-metric honesty.

(a) no exception escapes (no KeyError)
(b) a render is still produced
(c) NO rule-4 fallback is counted for the None row (counter before/after)
(d) the corpus fallback metric is NOT inflated (before vs after the fix)

The "before" side is simulated IN-PROCESS from the REAL pre-fix source
(git 83b9a7b4) loaded into a temp scratch dir — no tracked file is edited.
"""
import contextlib
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

WT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(WT))
sys.path.insert(0, str(Path(tempfile.gettempdir()) / "r4_prefix_sim"))

# ── Build the PRE-FIX scoper shim IN-PROCESS from git (no tracked file is
# edited; the shim lives in a temp dir and is regenerated on every run) ──────
PREFIX_COMMIT = "83b9a7b4ba9f7dd2ce032b2b84d0ec865921fa7a"
_SHIM_ROOT = tempfile.mkdtemp(prefix="r4_prefix_sim_")
_SHIM_PKG = Path(_SHIM_ROOT) / "r4shim"
(_SHIM_PKG / "prefixsim").mkdir(parents=True, exist_ok=True)
(_SHIM_PKG / "__init__.py").write_text("")
(_SHIM_PKG / "prefixsim" / "__init__.py").write_text("")
(_SHIM_PKG / "_token_encoder.py").write_text(
    "from daemon._token_encoder import estimate_tokens_conservative, get_encoder\n")
_prefix_src = subprocess.run(
    ["git", "-C", str(WT), "show", f"{PREFIX_COMMIT}:daemon/services/_blueprint_scope.py"],
    check=True, capture_output=True, text=True).stdout
(_SHIM_PKG / "prefixsim" / "_blueprint_scope.py").write_text(_prefix_src)
sys.path.insert(0, _SHIM_ROOT)

import tests.benchmarks.measure_tokens as mt  # noqa: E402
from daemon.services import context_messages as cm  # noqa: E402
from daemon.services import _blueprint_scope as bs  # noqa: E402
from r4shim.prefixsim import _blueprint_scope as prefix_scope  # noqa: E402  (pre-fix source)

EVID = WT / ".agents/tester/RESULTS/2026-11-30-token-cost-phase1a-verification"
EVID.mkdir(parents=True, exist_ok=True)

assert str(Path(cm.__file__).resolve()).startswith(str(WT)), cm.__file__
assert prefix_scope.__file__.startswith(_SHIM_ROOT), prefix_scope.__file__
assert "prefixsim" in prefix_scope.__file__

matched, _info = mt.load_real_set_fixture()
receivers, _rinfo = mt.load_receivers()
corpus_entries, _cinfo = mt.load_corpus()
core = next(bp for bp in matched if bp.kind == "core")
area = next(bp for bp in matched if bp.kind != "core")

TOOL_LESS = mt._agent_meta_for(receivers["worker"])
QUERY = corpus_entries[0]["text"]
SCOPE_SWITCH = "ENSEMBLE_BLUEPRINT_SCOPE_TRIM"
PROG_SWITCH = "ENSEMBLE_BLUEPRINT_PROGRESSIVE"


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


def counters():
    return cm.blueprint_scope_rule_counts()


def reset_counters():
    cm.BLUEPRINT_SCOPE_RULE_COUNTS.clear()


def render_seam(rows, meta, query):
    with env_state(**{PROG_SWITCH: "1", SCOPE_SWITCH: "1"}):
        return cm._build_blueprint_block_text(rows, agent_meta=meta, user_query=query)


# ── the None-row case ────────────────────────────────────────────────────────
rows_with_none = [core, None, area]
full_ref = cm._build_blueprint_full_block(matched)
full_ref_sha = hashlib.sha256(full_ref.encode()).hexdigest()
# The reference the seam's fail-open returns for THIS row set (the None row
# is skipped by the full-block builder, so this block is SHORTER than full_ref).
full_ref_none_rows = cm._build_blueprint_full_block(rows_with_none)
full_ref_none_rows_sha = hashlib.sha256(full_ref_none_rows.encode()).hexdigest()

cases = {}
for label, scoper in (("after_fix", bs), ("before_fix", prefix_scope)):
    reset_counters()
    # (a)+(b) through the SEAM with the NEW scoper in place (the pre-fix
    # scoper is substituted only for the "before" simulation).
    if label == "before_fix":
        original = cm.build_scoped_blueprint_block
        cm.build_scoped_blueprint_block = scoper.build_scoped_blueprint_block
    try:
        before = counters()
        exc = None
        out = None
        try:
            out = render_seam(rows_with_none, TOOL_LESS, QUERY)
        except Exception as e:  # noqa: BLE001
            exc = type(e).__name__
        after = counters()
        # full-block builder with the None row
        full_exc = None
        full_out = None
        try:
            full_out = cm._build_blueprint_full_block(rows_with_none)
        except Exception as e:  # noqa: BLE001
            full_exc = type(e).__name__
    finally:
        if label == "before_fix":
            cm.build_scoped_blueprint_block = original

    direct_exc = None
    direct_rule = None
    try:
        outcome = scoper.build_scoped_blueprint_block(
            rows_with_none, QUERY, agent_meta=TOOL_LESS, full_block_chars=len(full_ref)
        )
        direct_rule = outcome.rule
    except Exception as e:  # noqa: BLE001
        direct_exc = type(e).__name__

    delta = {k: after.get(k, 0) - before.get(k, 0) for k in set(before) | set(after)}
    delta = {k: v for k, v in delta.items() if v}
    cases[label] = {
        "seam_exception": exc,
        "render_produced": isinstance(out, str) and len(out) > 0,
        "full_block_exception": full_exc,
        "full_block_produced": isinstance(full_out, str) and len(full_out) > 0,
        "direct_scoper_exception": direct_exc,
        "direct_scoper_rule": direct_rule,
        "counters_before": before,
        "counters_after": after,
        "counter_delta": delta,
        "rule4_counted": after.get(bs.RULE_SCOPER_EXCEPTION, 0) - before.get(bs.RULE_SCOPER_EXCEPTION, 0),
        "full_block_render_failed_counted": after.get("full_block_render_failed", 0) - before.get("full_block_render_failed", 0),
        "render_equals_full_block": (out == full_ref) if out is not None else None,
        "render_equals_full_block_of_this_rowset": (out == full_ref_none_rows) if out is not None else None,
        "render_sha": hashlib.sha256(out.encode()).hexdigest() if out else None,
        "render_chars": len(out) if out else None,
        "render_first_line": out.split("\n")[0] if out else None,
    }

# ── (d) the corpus fallback METRIC, before vs after ──────────────────────────
def corpus_fallback(scoper):
    """Corpus fallback count/rate over the tool-less roles (no None rows)."""
    original = cm.build_scoped_blueprint_block
    if scoper is not bs:
        cm.build_scoped_blueprint_block = scoper.build_scoped_blueprint_block
    try:
        tool_less = {r: i for r, i in receivers.items() if i["capability"] == "tool_less"}
        per_role = {}
        rule_counts = {}
        for role, info in tool_less.items():
            meta = mt._agent_meta_for(info)
            fb = 0
            for entry in corpus_entries:
                reset_counters()
                out = render_seam(matched, meta, entry["text"])
                if out == full_ref:
                    fb += 1
                for k, v in counters().items():
                    rule_counts[k] = rule_counts.get(k, 0) + v
            per_role[role] = fb
        sizes = set(len(corpus_entries) for _ in tool_less)
        total_fb = sum(per_role.values())
        denom = len(tool_less) * len(corpus_entries)
        return {
            "tool_less_roles": len(tool_less),
            "corpus_size": len(corpus_entries),
            "fallback_count_total": total_fb,
            "denominator": denom,
            "fallback_rate": round(total_fb / denom, 6) if denom else None,
            "distinct_fallback_counts_per_role": sorted(set(per_role.values())),
            "fallback_texts_per_role": list(per_role.values())[0],
            "fallback_rate_per_role": (list(per_role.values())[0] / len(corpus_entries))
            if corpus_entries else None,
            "rule_counts": rule_counts,
        }
    finally:
        cm.build_scoped_blueprint_block = original


fallback_after = corpus_fallback(bs)
fallback_before = corpus_fallback(prefix_scope)

# ── the inflation demo: a None row injected into EVERY corpus render ────────
def corpus_fallback_with_none(scoper):
    original = cm.build_scoped_blueprint_block
    if scoper is not bs:
        cm.build_scoped_blueprint_block = scoper.build_scoped_blueprint_block
    try:
        meta = mt._agent_meta_for(receivers["worker"])
        fb = 0
        for entry in corpus_entries:
            out = render_seam([core, None, area], meta, entry["text"])
            if out == full_ref_none_rows:
                fb += 1
        return {"fallback_count": fb, "corpus_size": len(corpus_entries),
                "fallback_rate": round(fb / len(corpus_entries), 6)}
    finally:
        cm.build_scoped_blueprint_block = original


inflation_after = corpus_fallback_with_none(bs)
inflation_before = corpus_fallback_with_none(prefix_scope)

reset_counters()
out = {
    "tip": "05330d86f7bb2d4de9cb3deb993a1b00c4d94b9e",
    "context_messages_file": str(Path(cm.__file__).resolve()),
    "prefix_commit": PREFIX_COMMIT,
    "prefix_shim_root": _SHIM_ROOT,
    "prefix_shim_file": prefix_scope.__file__,
    "prefix_shim_sha256": hashlib.sha256(
        Path(prefix_scope.__file__).read_bytes()).hexdigest(),
    "full_ref_sha": full_ref_sha,
    "full_ref_none_rows_sha": full_ref_none_rows_sha,
    "cases": cases,
    "corpus_fallback_after": fallback_after,
    "corpus_fallback_before": fallback_before,
    "inflation_demo_after": inflation_after,
    "inflation_demo_before": inflation_before,
    "PASS_none_row_no_exception": cases["after_fix"]["seam_exception"] is None
    and cases["after_fix"]["full_block_exception"] is None,
    "PASS_none_row_render": cases["after_fix"]["render_produced"]
    and cases["after_fix"]["full_block_produced"],
    "PASS_no_rule4_counted": cases["after_fix"]["rule4_counted"] == 0
    and cases["after_fix"]["full_block_render_failed_counted"] == 0
    and cases["after_fix"]["counter_delta"] == {},
    "PASS_metric_uninflated": fallback_after["fallback_rate"] == fallback_before["fallback_rate"],
}
out["all_pass"] = (
    out["PASS_none_row_no_exception"] and out["PASS_none_row_render"]
    and out["PASS_no_rule4_counted"] and out["PASS_metric_uninflated"]
)
(EVID / "R4_G6a_none_row.json").write_text(json.dumps(out, indent=2, default=str))

L = ["R4 G6a — None-row case + fallback-metric honesty",
     f"tip={out['tip']}  full_ref_sha={full_ref_sha}",
     f"prefix shim={out['prefix_shim_file']} sha={out['prefix_shim_sha256']}"]
for label in ("after_fix", "before_fix"):
    c = cases[label]
    L.append(f"[{label}] seam_exc={c['seam_exception']} full_exc={c['full_block_exception']} "
             f"direct_scoper_exc={c['direct_scoper_exception']} direct_rule={c['direct_scoper_rule']} "
             f"render_produced={c['render_produced']} render_equals_full_of_this_rowset={c['render_equals_full_block_of_this_rowset']} "
             f"rule4_delta={c['rule4_counted']} full_block_render_failed_delta={c['full_block_render_failed_counted']} "
             f"counter_delta={c['counter_delta']}")
    L.append(f"        render_first_line={c['render_first_line']!r} chars={c['render_chars']} sha={c['render_sha']}")
L.append(f"corpus fallback AFTER : {json.dumps(fallback_after)}")
L.append(f"corpus fallback BEFORE: {json.dumps(fallback_before)}")
L.append(f"inflation demo AFTER (None row injected): {json.dumps(inflation_after)}")
L.append(f"inflation demo BEFORE(None row injected): {json.dumps(inflation_before)}")
L.append(f"PASS_none_row_no_exception={out['PASS_none_row_no_exception']}")
L.append(f"PASS_none_row_render={out['PASS_none_row_render']}")
L.append(f"PASS_no_rule4_counted={out['PASS_no_rule4_counted']}")
L.append(f"PASS_metric_uninflated={out['PASS_metric_uninflated']}")
L.append(f"all_pass={out['all_pass']}")
(EVID / "R4_G6a_none_row.txt").write_text("\n".join(L) + "\n")
print("\n".join(L))
