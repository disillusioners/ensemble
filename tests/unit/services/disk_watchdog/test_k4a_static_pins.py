"""K4(a) STATIC pins: no forbidden path under the package, and the ruling
is stated verbatim in the design note + fences + actuation docstrings.

EMPEROR RULING K4(a): THE DAEMON EVALUATOR IS THE ONLY AUTHORISER of a
reclaim dispatch. The CLI detector is suppress-only: it may refuse a
run, it may never authorise one.
"""

from __future__ import annotations

import ast
import pathlib


def _pkg() -> pathlib.Path:
    return pathlib.Path(__file__).parents[4] / "daemon/services/disk_watchdog"


def _code_only(path: pathlib.Path) -> str:
    """The file's CODE with every docstring stripped (module, class and
    function — docstrings are ALLOWED to name the detector; code is not)."""
    source = path.read_text(encoding="utf-8")
    tree = ast.parse(source)

    class _StripDocstrings(ast.NodeTransformer):
        def _strip(self, node):
            if node.body and isinstance(node.body[0], ast.Expr):
                value = node.body[0].value
                if isinstance(value, ast.Constant) and isinstance(
                    value.value, str
                ):
                    node.body = node.body[1:]
            self.generic_visit(node)
            return node

        visit_Module = _strip
        visit_ClassDef = _strip
        visit_FunctionDef = _strip
        visit_AsyncFunctionDef = _strip

    return ast.unparse(_StripDocstrings().visit(tree))


def test_static_no_subprocess_or_detector_or_dsn_under_package():
    """No module under daemon/services/disk_watchdog/ imports
    ``subprocess``, references ``disk_inflight_detector`` / ``--allow-db`` /
    DSN env names, or calls ``os.system``/``os.spawn*``/``os.posix_spawn``
    in CODE (docstrings may name the ruling)."""
    pkg = _pkg()
    assert pkg.is_dir(), pkg
    forbidden_tokens = (
        "subprocess",
        "disk_inflight_detector",
        "--allow-db",
        "PGPASSWORD",
        "DATABASE_URL",
        "POSTGRES_DSN",
        "psql",
        "os.system",
        "os.spawn",
        "os.posix_spawn",
    )
    offenders: list[str] = []
    for path in sorted(pkg.rglob("*.py")):
        code_text = _code_only(path)
        for token in forbidden_tokens:
            if token in code_text:
                offenders.append(f"{path.name}: {token}")
    assert not offenders, "forbidden K4(a) code paths: " + ", ".join(offenders)


def test_static_dispatch_entry_only_in_actuation():
    """The dispatch entry ``dispatch_reclaim_lane`` is DEFINED in
    actuation.py and INVOKED only from the service's evaluator path."""
    definitions = []
    invocations = []
    for path in sorted(_pkg().rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if node.name == "dispatch_reclaim_lane":
                    definitions.append(path.name)
            if isinstance(node, ast.Call):
                fn = node.func
                if (
                    isinstance(fn, ast.Attribute)
                    and fn.attr == "dispatch_reclaim_lane"
                ):
                    invocations.append(path.name)
    assert definitions == ["actuation.py"]
    assert set(invocations) <= {"service.py"}, invocations


def test_design_note_states_the_ruling_verbatim():
    """Rule 5 is stated plainly (Emperor's exact wording) in the design
    note AND the fences/actuation module docstrings (ruling 5a)."""
    pkg = _pkg()
    ruling = (
        "THE DAEMON EVALUATOR IS THE ONLY AUTHORISER of a reclaim dispatch"
    )
    suppress = (
        "The CLI detector is suppress-only: it may refuse a run, it may "
        "never authorise one"
    )
    for name in ("__init__.py", "fences.py", "actuation.py"):
        text = (pkg / name).read_text(encoding="utf-8")
        assert ruling in text, name
        assert suppress in text, name


def test_no_enable_disable_managed_key_for_service():
    """The watchdog is NOT killable by settings_set: no enable/disable
    managed key exists (only the arm ENV, read at startup)."""
    from daemon.services.settings_service import MANAGED_KEYS

    keys = set(MANAGED_KEYS)
    assert "limits.disk_watchdog_enabled" not in keys
    assert "disk_watchdog_enabled" not in keys
    for key in keys:
        assert "enable" not in key or "watchdog" not in key
