"""R3 G6a — rule-4 / outer-seam exception path (new in round 3).

Force the renderer to raise in-process; assert the OUTER seam catches it,
ERROR-logs type(exc).__name__, and OMITS the blueprint block (no partial
render, no traceback text in the rendered output).
"""
import asyncio
import json
import logging
import sys
from pathlib import Path
from types import SimpleNamespace

WT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(WT))

import tests.benchmarks.measure_tokens as mt  # noqa: E402
from daemon.services import context_messages as cm  # noqa: E402

EVID = WT / ".agents/tester/RESULTS/2026-11-30-token-cost-phase1a-verification"
EVID.mkdir(parents=True, exist_ok=True)

matched, _info = mt.load_real_set_fixture()
QUERY = "blueprint scope trimming for tool-less roles daemon/services/context_messages.py"
SECRET = "SECRET-R3-G6A-TRACEBACK-7d41"

assert str(Path(cm.__file__).resolve()).startswith(str(WT)), cm.__file__


class ChosenRenderFault(RuntimeError):
    pass


class ChosenFullFault(RuntimeError):
    pass


class Capture(logging.Handler):
    def __init__(self):
        super().__init__(level=logging.DEBUG)
        self.records = []

    def emit(self, record):
        self.records.append({
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        })


def make_manager():
    async def _match(project_id=None, query=None):
        return matched

    manager = SimpleNamespace()
    manager._project_repository = SimpleNamespace(
        get=lambda pid: None,
        get_metadata=lambda pid, key: True,
    )
    manager._blueprint_matcher = SimpleNamespace(match=_match)
    manager._skill_injection_service = None
    manager._engine = None
    return manager


def agent_meta():
    return SimpleNamespace(
        id=None, blueprint_inactive=False, context_injection=None, skill_injection=None
    )


async def run_case(label, target, exc_cls):
    counters_before = cm.blueprint_scope_rule_counts()
    cap = Capture()
    cm.logger.addHandler(cap)
    old_level = cm.logger.level
    cm.logger.setLevel(logging.DEBUG)
    original = getattr(cm, target)

    def _raising(*a, **k):
        raise exc_cls(SECRET)

    setattr(cm, target, _raising)
    try:
        persistent, ephemeral = await cm.assemble_context_messages(
            instance_id="inst-r3-g6a",
            user_query=QUERY,
            project_id="proj-r3-g6a",
            agent_meta=agent_meta(),
            manager=make_manager(),
            instance_repository=None,
            parent_id=None,
        )
        escaped = None
    except Exception as exc:
        persistent, ephemeral = None, None
        escaped = type(exc).__name__
    finally:
        setattr(cm, target, original)
        cm.logger.setLevel(old_level)
        cm.logger.removeHandler(cap)

    counters_after = cm.blueprint_scope_rule_counts()
    counter_delta = {k: counters_after.get(k, 0) - counters_before.get(k, 0)
                     for k in set(counters_before) | set(counters_after)}
    counter_delta = {k: v for k, v in counter_delta.items() if v}
    joined = " ".join(str(getattr(m, "content", "")) for m in (persistent or []))
    blueprint_markers = ["Core Architecture", "Designer Agent", "Matched Project Blueprints"]
    present = [m for m in blueprint_markers if m in joined]

    error_records = [r for r in cap.records if r["level"] == "ERROR"]
    type_logged = [r for r in error_records if exc_cls.__name__ in r["message"]]
    secret_in_logs = any(SECRET in r["message"] for r in cap.records)
    secret_in_output = SECRET in joined

    verdict = (
        escaped is None
        and isinstance(persistent, list)
        and isinstance(ephemeral, list)
        and not present
        and bool(type_logged)
        and not secret_in_logs
        and not secret_in_output
        and counter_delta.get("full_block_render_failed", 0) == 1
        and len(error_records) == 1
    )
    return {
        "case": label,
        "patched_target": target,
        "exception_class": exc_cls.__name__,
        "exception_escaped_to_caller": escaped,
        "persistent_count": len(persistent) if persistent is not None else None,
        "ephemeral_count": len(ephemeral) if ephemeral is not None else None,
        "blueprint_markers_in_output": present,
        "counters_before": counters_before,
        "counters_after": counters_after,
        "counter_delta": counter_delta,
        "full_block_render_failed_delta": counter_delta.get("full_block_render_failed", 0),
        "rule4_delta": counter_delta.get("rule4_scoper_exception", 0),
        "error_log_records": error_records,
        "type_name_in_error_log": bool(type_logged),
        "secret_in_logs": secret_in_logs,
        "secret_in_output": secret_in_output,
        "verdict": "PASS" if verdict else "REVIEW",
    }


async def main():
    results = []
    results.append(await run_case(
        "renderer_raises", "_build_blueprint_block_text", ChosenRenderFault
    ))
    results.append(await run_case(
        "full_block_builder_raises", "_build_blueprint_full_block", ChosenFullFault
    ))
    out = {
        "tip": "05330d86f7bb2d4de9cb3deb993a1b00c4d94b9e",
        "head_actual": "05330d86f7bb2d4de9cb3deb993a1b00c4d94b9e",
        "context_messages_file": str(Path(cm.__file__).resolve()),
        "cases": results,
        "all_pass": all(r["verdict"] == "PASS" for r in results),
    }
    (EVID / "R4_G6a_rule4.json").write_text(json.dumps(out, indent=2, default=str))
    lines = ["R4 G6a rule-4 / outer-seam exception path", f"all_pass={out['all_pass']}"]
    for r in results:
        lines.append(
            f"{r['case']}: patched={r['patched_target']} exc={r['exception_class']} "
            f"escaped={r['exception_escaped_to_caller']} persistent={r['persistent_count']} "
            f"markers={r['blueprint_markers_in_output']} type_in_error_log={r['type_name_in_error_log']} "
            f"secret_in_logs={r['secret_in_logs']} secret_in_output={r['secret_in_output']} "
            f"counter_delta={r['counter_delta']} "
            f"verdict={r['verdict']}"
        )
        for rec in r["error_log_records"]:
            lines.append(f"  LOG level={rec['level']} logger={rec['logger']} msg={rec['message']}")
    (EVID / "R4_G6a_rule4.txt").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


asyncio.run(main())
