"""R3 G6a — malformed-row path (new in round 3).

For each malformed field variant, feed through the FULL-block builder and the
scoped renderer in-process. Assert: no exception escapes, a render is still
produced, the malformed field is IGNORED (never stringified into the output),
and no real row id appears.
"""
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

WT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(WT))

import tests.benchmarks.measure_tokens as mt  # noqa: E402
from daemon.services import context_messages as cm  # noqa: E402
from daemon.services import _blueprint_scope as bs  # noqa: E402

EVID = WT / ".agents/tester/RESULTS/2026-11-30-token-cost-phase1a-verification"
EVID.mkdir(parents=True, exist_ok=True)

matched, _info = mt.load_real_set_fixture()
core = next(bp for bp in matched if bp.kind == "core")
area = next(bp for bp in matched if bp.kind != "core")

TOOL_LESS = SimpleNamespace(tools=SimpleNamespace(allow=["read_file"]))
QUERY = "blueprint scope trimming for tool-less roles daemon/services/context_messages.py"
SENTINEL_ID = "REAL-ROW-ID-SENTINEL-9f3c2a"

# Import guard
assert str(Path(cm.__file__).resolve()).startswith(str(WT)), cm.__file__

SCOPE_SWITCH = "ENSEMBLE_BLUEPRINT_SCOPE_TRIM"
PROG_SWITCH = "ENSEMBLE_BLUEPRINT_PROGRESSIVE"


@__import__('contextlib').contextmanager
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


def make_row(**overrides):
    base = dict(
        id=SENTINEL_ID,
        slug=area.slug,
        name=area.name,
        kind=area.kind,
        score=area.score,
        content=area.content,
        file_refs=area.file_refs,
        tags=area.tags,
    )
    base.update(overrides)
    return SimpleNamespace(**base)


CASES = {
    "file_refs_int_5": make_row(file_refs=5),
    "file_refs_none": make_row(file_refs=None),
    "file_refs_list_ok_int7": make_row(file_refs=["ok", 7]),
    "content_none": make_row(content=None),
}

results = {}
for case_name, row in CASES.items():
    entry = {"case": case_name, "overridden_field": {
        "file_refs_int_5": "file_refs=5",
        "file_refs_none": "file_refs=None",
        "file_refs_list_ok_int7": 'file_refs=["ok", 7]',
        "content_none": "content=None",
    }[case_name]}

    # --- FULL-block builder ---
    try:
        full_out = cm._build_blueprint_full_block([core, row])
        entry["full_exception"] = None
    except Exception as exc:
        full_out = None
        entry["full_exception"] = type(exc).__name__
    entry["full_render_produced"] = isinstance(full_out, str) and len(full_out) > 0

    # --- SCOPED renderer (through the seam) ---
    try:
        with env_state(**{PROG_SWITCH: "1", SCOPE_SWITCH: "1"}):
            scoped_out, kwarg_ok = mt.render_blueprint_block(
                [core, row], TOOL_LESS, user_query=QUERY
            )
        entry["scoped_exception"] = None
        entry["scoped_kwarg_accepted"] = kwarg_ok
    except Exception as exc:
        scoped_out = None
        entry["scoped_exception"] = type(exc).__name__
    entry["scoped_render_produced"] = isinstance(scoped_out, str) and len(scoped_out) > 0

    # --- direct scoper (diagnostics) ---
    try:
        outcome = bs.build_scoped_blueprint_block(
            [core, row], QUERY, agent_meta=TOOL_LESS, full_block_chars=None
        )
        entry["scoper_exception"] = None
        entry["scoper_rule"] = outcome.rule
        entry["scoper_malformed_rows"] = outcome.detail.get("malformed_rows")
        entry["scoper_scoped"] = outcome.scoped
    except Exception as exc:
        entry["scoper_exception"] = type(exc).__name__

    # --- assertions on output ---
    outputs = {"full": full_out, "scoped": scoped_out}
    entry["real_id_present"] = {
        k: (SENTINEL_ID in v if v is not None else None) for k, v in outputs.items()
    }
    # malformed field stringified into output?
    if case_name == "file_refs_int_5":
        entry["malformed_leak"] = {
            k: ("For more detail read: 5" in v or ", 5" in v) if v else False
            for k, v in outputs.items()
        }
        entry["refs_lines"] = {
            k: [ln for ln in (v or "").split("\n") if ln.startswith("For more detail read:")][:4]
            for k, v in outputs.items()
        }
    elif case_name == "file_refs_none":
        entry["malformed_leak"] = {
            k: ("None" in v) if v else False for k, v in outputs.items()
        }
        entry["refs_lines"] = {
            k: [ln for ln in (v or "").split("\n") if ln.startswith("For more detail read:")][:4]
            for k, v in outputs.items()
        }
    elif case_name == "file_refs_list_ok_int7":
        entry["malformed_leak"] = {
            k: ("For more detail read: ok, 7" in v or ", 7" in v) if v else False
            for k, v in outputs.items()
        }
        # The EXACT rendered refs line for the malformed row (the Core row's
        # refs line is a different line; pick the LAST one).
        entry["malformed_row_refs_line"] = {
            k: ([ln for ln in (v or "").split("\n") if ln.startswith("For more detail read:")] or [None])[-1]
            for k, v in outputs.items()
        }
        entry["refs_lines"] = {
            k: [ln for ln in (v or "").split("\n") if ln.startswith("For more detail read:")][:4]
            for k, v in outputs.items()
        }
    else:  # content_none
        entry["malformed_leak"] = {
            k: ("None" in v) if v else False for k, v in outputs.items()
        }
        entry["scoped_has_area_divider"] = (
            (f"--- {area.name} ---" in scoped_out) if scoped_out else None
        )

    # Verdict: no exception, render produced, no real id, no malformed leak
    ok = (
        entry["full_exception"] is None
        and entry["scoped_exception"] is None
        and entry["scoper_exception"] is None
        and entry["full_render_produced"]
        and entry["scoped_render_produced"]
        and not any(entry["real_id_present"].values())
        and not any(entry["malformed_leak"].values())
    )
    entry["verdict"] = "PASS" if ok else "REVIEW"

    # Excerpt (<= 20 lines) of scoped output
    entry["scoped_excerpt"] = (scoped_out or "").split("\n")[:20]
    entry["full_excerpt"] = (full_out or "").split("\n")[:20]

    results[case_name] = entry

# Aggregate
all_pass = all(v["verdict"] == "PASS" for v in results.values())
out = {
    "tip": "05330d86f7bb2d4de9cb3deb993a1b00c4d94b9e",
    "head_actual": "05330d86f7bb2d4de9cb3deb993a1b00c4d94b9e",
    "context_messages_file": str(Path(cm.__file__).resolve()),
    "cases": results,
    "all_pass": all_pass,
}
(EVID / "R4_G6a_malformed.json").write_text(json.dumps(out, indent=2, default=str))

lines = ["R4 G6a malformed-row path", f"all_pass={all_pass}"]
for name, e in results.items():
    lines.append(
        f"{name}: full_exc={e['full_exception']} scoped_exc={e['scoped_exception']} "
        f"scoper_exc={e['scoper_exception']} scoper_rule={e.get('scoper_rule')} "
        f"malformed_rows={e.get('scoper_malformed_rows')} "
        f"full_render={e['full_render_produced']} scoped_render={e['scoped_render_produced']} "
        f"real_id={e['real_id_present']} leak={e['malformed_leak']} verdict={e['verdict']}"
    )
    lines.append(f"  refs_lines={e.get('refs_lines')}")
    if "malformed_row_refs_line" in e:
        lines.append(f"  MALFORMED_ROW_REFS_LINE={e['malformed_row_refs_line']}")
    lines.append(f"  scoped_excerpt={e['scoped_excerpt'][:8]}")
(EVID / "R4_G6a_malformed.txt").write_text("\n".join(lines) + "\n")
print("\n".join(lines))
