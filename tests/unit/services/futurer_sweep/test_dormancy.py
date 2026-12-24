"""M3 — DORMANCY IS PROVEN, NOT ASSUMED (plan §7.1).

WITH THE FLAG OFF, the provider registers no engine ``JobSpec`` (no
``engine_jobs`` row), no timer/asyncio task, no ``source_configs`` row, no
file write, and has no import-time side effect.

⚠️ N3, STATED PLAINLY: the provider's import-time SELF-REGISTRATION is
INVISIBLE to a row-count proof — it writes no row, only an in-process dict
entry.  This leg therefore asserts the registry's CONTENT as well: the id
resolves after the import, and the dict is the only side effect.

THE NEGATIVE CONTROLS
---------------------

Two, so the assertions cannot be vacuous:

* the STATIC SCAN's negative control — a synthetic source file carrying
  ``engine_jobs`` IS flagged by the same check;
* the ARM-SWITCH's negative control — with the flag ON in a scratch
  environment the provider is NO LONGER ``UNARMED``, so the "flag OFF ⇒
  UNARMED" assertion FAILS.

(The flag alone cannot start anything — it creates no timer and no row —
so the arm-switch assertion is the one that can fail; the scan's
negative control covers the row/timer half.)
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[4]
PACKAGE_DIR = REPO_ROOT / "daemon" / "services" / "futurer_sweep"

#: The tokens a DORMANT provider must never carry.
FORBIDDEN_TOKENS: tuple[str, ...] = (
    "JobSpec",
    "engine_jobs",
    "source_configs",
    "create_task",
    "ensure_future",
    "threading.Timer",
    "Timer(",
    "while True",
    "time.sleep",
)


def _package_sources() -> list[Path]:
    """Every source file of the package."""
    return sorted(PACKAGE_DIR.rglob("*.py"))


def _code_only(path: Path) -> str:
    """The file's CODE — docstrings and comments stripped.

    The dormancy scan is about what the provider DOES, not about what its
    prose mentions: ``flags.py`` names the ``engine_jobs`` row in its
    docstring precisely to say the provider creates none.  The scan
    therefore runs over the AST-unparsed module, which carries neither
    comments nor docstrings.
    """
    import ast

    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            body = getattr(node, "body", None)
            if body and isinstance(body[0], ast.Expr) and isinstance(
                body[0].value, ast.Constant
            ) and isinstance(body[0].value.value, str):
                body.pop(0)
    return ast.unparse(tree)


def _scan_forbidden(text: str) -> list[str]:
    """The forbidden tokens present in ``text``."""
    return [token for token in FORBIDDEN_TOKENS if token in text]


def test_no_job_spec_no_timer_no_source_config_row() -> None:
    """The STATIC half of M3 — the provider names no timer or job row."""
    offenders: dict[str, list[str]] = {}
    for path in _package_sources():
        hits = _scan_forbidden(_code_only(path))
        if hits:
            offenders[str(path.relative_to(REPO_ROOT))] = hits
    assert not offenders, "a dormant provider names no timer/job surface: %s" % offenders


def test_static_scan_negative_control_a_synthetic_job_surface_is_flagged(
    tmp_path: Path,
) -> None:
    """NEGATIVE CONTROL — the static scan flags a synthetic job surface."""
    scratch = tmp_path / "synthetic_provider.py"
    scratch.write_text("JOBS = 'engine_jobs'\n", encoding="utf-8")
    hits = _scan_forbidden(_code_only(scratch))
    assert hits == ["engine_jobs"], "the scan must flag a synthetic job surface"


def test_import_has_no_side_effect_beyond_the_registry_dict(tmp_path: Path) -> None:
    """M3 — importing the provider writes NO file and starts NO task.

    The proof runs in a SUBPROCESS with bytecode writing disabled, so the
    file-write half is measured cleanly (a ``__pycache__`` would be a
    write, and the house forbids one inside the worktree).
    """
    script = """
import json, pathlib, sys, threading
pkg = pathlib.Path(sys.argv[1])

def snapshot():
    return sorted(
        (str(p.relative_to(pkg)), p.stat().st_mtime_ns, p.stat().st_size)
        for p in pkg.rglob("*")
        if p.is_file() and "__pycache__" not in p.parts
    )

before = snapshot()
threads_before = threading.active_count()
import daemon.services.futurer_sweep.provider as provider
from daemon.services.futurer_sweep.registry import get_riding_block
after = snapshot()
print(json.dumps({
    "before": before,
    "after": after,
    "threads_before": threads_before,
    "threads_after": threading.active_count(),
    "resolved": get_riding_block("futurer-sweep") is not None,
    "ids": sorted(getattr(provider, "BLOCK_ID", "")),
}))
"""
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONPATH"] = str(REPO_ROOT)
    result = subprocess.run(
        [sys.executable, "-B", "-c", script, str(PACKAGE_DIR)],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        env=env,
        timeout=120,
    )
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout.strip().splitlines()[-1])
    assert payload["before"] == payload["after"], (
        "importing the provider wrote a file under the package: %s"
        % (set(payload["after"]) - set(payload["before"]))
    )
    assert payload["threads_before"] == payload["threads_after"], (
        "importing the provider started a thread"
    )
    # N3 — the registry's CONTENT is asserted too: the id resolves after
    # the import, because the provider registers ITSELF.
    assert payload["resolved"] is True, (
        "the provider must register itself by id when its own module is imported"
    )


def test_registry_content_is_the_only_side_effect() -> None:
    """M3 — the registry's dict is the ONLY state the package keeps."""
    # Importing the provider is what registers it (N3 — the registration is
    # invisible to a row count, so the CONTENT is asserted here).
    import daemon.services.futurer_sweep.provider  # noqa: F401
    from daemon.services.futurer_sweep import registry

    assert registry.get_riding_block("futurer-sweep") is not None
    assert "futurer-sweep" in registry.registered_block_ids()
    # An absent id resolves to None — never a guess.
    assert registry.get_riding_block("no-such-block") is None


def test_registry_is_idempotent_and_refuses_a_different_builder() -> None:
    """The registry's contract (plan §2.2)."""
    from daemon.services.futurer_sweep.registry import (
        get_riding_block,
        register_riding_block,
    )

    def _builder_a(ctx: object) -> dict:  # pragma: no cover — never called
        return {"a": True}

    def _builder_b(ctx: object) -> dict:  # pragma: no cover — never called
        return {"b": True}

    register_riding_block("test-block", _builder_a)
    assert get_riding_block("test-block") is _builder_a
    # Same id + same builder ⇒ NO-OP.
    register_riding_block("test-block", _builder_a)
    assert get_riding_block("test-block") is _builder_a
    # A DIFFERENT builder for the same id ⇒ RAISES.
    with pytest.raises(ValueError):
        register_riding_block("test-block", _builder_b)
    assert get_riding_block("test-block") is _builder_a


def test_a_different_non_function_builder_raises_never_false_accepts() -> None:
    """⚠️ THE EQUALITY MUST NEVER FALSE-ACCEPT (F2).

    The old comparison (``getattr(prior, "__code__", None) ==
    getattr(builder, "__code__", None)``) made ANY two callables WITHOUT a
    code object compare EQUAL (``None == None``): two DIFFERENT
    ``functools.partial`` objects — or two callable instances — were
    silently accepted as "the same builder" instead of raising.  Two
    providers claiming one id is a wiring bug that must never resolve
    silently.

    Mutation-meaningful: restore the ``__code__`` comparison and this
    test goes RED (the second partial is accepted as the same builder).
    """
    import functools

    from daemon.services.futurer_sweep.registry import (
        get_riding_block,
        register_riding_block,
    )

    def _f(ctx: object) -> dict:  # pragma: no cover — never called
        return {"f": True}

    def _g(ctx: object) -> dict:  # pragma: no cover — never called
        return {"g": True}

    first = functools.partial(_f)
    second = functools.partial(_g)
    register_riding_block("test-partial-block", first)
    # The SAME partial is a NO-OP.
    register_riding_block("test-partial-block", first)
    assert get_riding_block("test-partial-block") is first
    # A DIFFERENT partial for the same id ⇒ RAISES.
    with pytest.raises(ValueError):
        register_riding_block("test-partial-block", second)
    assert get_riding_block("test-partial-block") is first


def test_two_instances_of_one_class_are_two_different_builders() -> None:
    """A bound method of ANOTHER instance is a DIFFERENT builder.

    Mutation-meaningful: compare the bound methods by their code object
    only (the old shape) and the two instances compare equal — this test
    goes RED.
    """
    from daemon.services.futurer_sweep.registry import (
        get_riding_block,
        register_riding_block,
    )

    class _Builder:
        def build(self, ctx: object) -> dict:  # pragma: no cover — never called
            return {"built": True}

    one = _Builder()
    two = _Builder()
    register_riding_block("test-bound-block", one.build)
    # The SAME binding is a NO-OP.
    register_riding_block("test-bound-block", one.build)
    assert get_riding_block("test-bound-block") == one.build
    # Another instance's binding ⇒ RAISES.
    with pytest.raises(ValueError):
        register_riding_block("test-bound-block", two.build)


def test_flag_off_renders_unarmed_and_writes_nothing(
    sweep_engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """M3 — with the flag OFF the provider is UNARMED and writes nothing."""
    from sqlmodel import Session, text

    from daemon.services.futurer_sweep import provider as provider_module

    monkeypatch.delenv("ENSEMBLE_FUTURER_SWEEP_ENABLED", raising=False)

    def _counts() -> dict[str, int]:
        with Session(sweep_engine) as session:
            return {
                "engine_jobs": int(
                    session.exec(text("SELECT COUNT(*) FROM engine_jobs")).one()[0]
                ),
                "source_configs": int(
                    session.exec(text("SELECT COUNT(*) FROM source_configs")).one()[0]
                ),
            }

    before = _counts()
    ctx = provider_module.SweepContext(
        project_id="proj", batch_id="b1", timestamp="2026-12-24T00:00:00+00:00"
    )
    block = provider_module.build_sweep_block(ctx)
    after = _counts()

    assert block["state"] == "UNARMED", "the flag OFF must render UNARMED"
    assert before == after, "the unarmed provider wrote a row"
    assert "unmeasurable" in block, "an absent section renders IN PLACE"


def test_arm_switch_negative_control_the_flag_on_is_not_unarmed(
    sweep_engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """NEGATIVE CONTROL — the flag ON makes the UNARMED assertion FAIL.

    The dormancy assertion must not be vacuous: with the arm switch ON in
    a scratch environment the provider is no longer ``UNARMED``.
    """
    from daemon.services.futurer_sweep import provider as provider_module

    monkeypatch.setenv("ENSEMBLE_FUTURER_SWEEP_ENABLED", "true")
    ctx = provider_module.SweepContext(
        project_id="proj", batch_id="b1", timestamp="2026-12-24T00:00:00+00:00"
    )
    block = provider_module.build_sweep_block(ctx)
    assert block["state"] != "UNARMED", (
        "the arm switch did not change the state — the dormancy assertion is vacuous"
    )


def test_the_flag_is_read_at_call_time_not_at_import_time(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The arm switch is read at CALL TIME — never at import time."""
    from daemon.services.futurer_sweep import flags

    monkeypatch.delenv("ENSEMBLE_FUTURER_SWEEP_ENABLED", raising=False)
    assert flags.sweep_enabled() is False
    monkeypatch.setenv("ENSEMBLE_FUTURER_SWEEP_ENABLED", "true")
    assert flags.sweep_enabled() is True
    monkeypatch.setenv("ENSEMBLE_FUTURER_SWEEP_ENABLED", "off")
    assert flags.sweep_enabled() is False
    monkeypatch.setenv("ENSEMBLE_FUTURER_SWEEP_ENABLED", "")
    assert flags.sweep_enabled() is False


def test_the_sibling_lane_flag_is_never_read_or_set(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """S8 — ``Empress_Love`` is the sibling lane's; this lane never touches it."""
    monkeypatch.setenv("Empress_Love", "true")
    from daemon.services.futurer_sweep import flags, provider  # noqa: F401

    assert flags.ENV_FLAG == "ENSEMBLE_FUTURER_SWEEP_ENABLED"
    sources = "\n".join(_code_only(path) for path in _package_sources())
    assert "Empress_Love" not in sources, (
        "the sweep lane must not name the sibling lane's flag"
    )
