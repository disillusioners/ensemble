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


def _code_only(path: pathlib.Path, *, strip_doc_constants: bool = False) -> str:
    """The file's CODE with every docstring stripped (module, class and
    function — docstrings are ALLOWED to name the detector; code is not).

    ``strip_doc_constants`` additionally drops module-level STRING
    CONSTANT assignments (``CATEGORY_DOC = \"\"\"...\"\"\"``, the tool
    schema prose): those are documentation carried in a constant, not a
    code path — the tools module documents the K4(a) ruling that way.
    """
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

    transformer = _StripDocstrings()
    if strip_doc_constants:
        class _StripDocConstants(_StripDocstrings):
            def visit_Module(self, node):
                node = self._strip(node)
                node.body = [
                    stmt
                    for stmt in node.body
                    if not (
                        isinstance(stmt, ast.Assign)
                        and isinstance(stmt.value, ast.Constant)
                        and isinstance(stmt.value.value, str)
                    )
                ]
                return node

        transformer = _StripDocConstants()

    return ast.unparse(transformer.visit(tree))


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
            # The census is the single allowlisted exception for the
            # ``subprocess`` token (two read-only git reads). Every other
            # forbidden token still applies to it.
            if path.name == "stage_tree_census.py" and token == "subprocess":
                continue
            if token in code_text:
                offenders.append(f"{path.name}: {token}")
    assert not offenders, "forbidden K4(a) code paths: " + ", ".join(offenders)


def test_static_no_subprocess_or_detector_or_dsn_in_tools_module():
    """S2 (fix-round 2): the SAME K4(a) code fence on the agent-facing
    tools module ``daemon/tools/disk_watchdog.py``.

    The tools surface is where a future shortcut ("shell out to the
    detector / pass the DSN") would most plausibly appear — the package
    pin alone left it unguarded. Docstrings may name the ruling; CODE
    may not carry the forbidden paths.
    """
    path = pathlib.Path(__file__).parents[4] / "daemon/tools/disk_watchdog.py"
    assert path.is_file(), path
    code_text = _code_only(path, strip_doc_constants=True)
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
    offenders = [token for token in forbidden_tokens if token in code_text]
    assert not offenders, (
        "forbidden K4(a) code paths in daemon/tools/disk_watchdog.py: "
        + ", ".join(offenders)
    )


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


#: The ONE managed key the broad "no enable/disable key" heuristic may
#: not swallow (commission disk-cleanup-v2, R7): the OWNER-TAP toggle —
#: ``limits.disk_watchdog_owner_notice_enabled`` switches the owner
#: NOTICE (a /tmp leftover owner is told to clean up) on and off. It is
#: NOT a service kill switch: the watchdog's arm stays the startup env
#: (``ENSEMBLE_DISK_WATCHDOG_ENABLED``) and no managed key can stop the
#: sampler, the evaluator or a dispatch.
_OWNER_NOTICE_ALLOWLIST: frozenset[str] = frozenset(
    {"limits.disk_watchdog_owner_notice_enabled"}
)


def test_no_enable_disable_managed_key_for_service():
    """The watchdog is NOT killable by settings_set: no enable/disable
    managed key exists (only the arm ENV, read at startup).

    The ONE exception is the owner-TAP toggle (disk-cleanup-v2 R7) — it
    gates the owner NOTICE, never the service: the assertions below
    keep that exception EXPLICIT and SINGULAR.
    """
    from daemon.services.settings_service import MANAGED_KEYS

    keys = set(MANAGED_KEYS)
    assert "limits.disk_watchdog_enabled" not in keys
    assert "disk_watchdog_enabled" not in keys
    # The allowlist is EXPLICIT and SINGULAR.
    assert len(_OWNER_NOTICE_ALLOWLIST) == 1
    (owner_key,) = _OWNER_NOTICE_ALLOWLIST
    assert owner_key in keys, "the owner-notice toggle left MANAGED_KEYS"
    spec = MANAGED_KEYS[owner_key]
    assert spec.value_type == "bool", "the owner-notice toggle is not a bool"
    for key in keys:
        if key in _OWNER_NOTICE_ALLOWLIST:
            continue
        assert "enable" not in key or "watchdog" not in key
    # NO OTHER key may pair an enable/armed verb with the watchdog — the
    # service must stay unkilled by a settings write.
    for key in keys:
        if key in _OWNER_NOTICE_ALLOWLIST:
            continue
        lowered = key.lower()
        if "watchdog" in lowered:
            assert not (
                "enabled" in lowered or "armed" in lowered
            ), f"a watchdog kill switch appeared: {key}"


# ---------------------------------------------------------------------------
# A4 extension (system-schedule-row-class, 2026-12-15): the SCHEDULING
# run-now verb routes through the SAME fence path — pinned statically so a
# future "just call manual_trigger for system rows too" shortcut, or a
# re-implementation of the fence, goes RED.  In-process only: these are
# SOURCE pins — no DSN, no subprocess, no live census.
# ---------------------------------------------------------------------------

_SCHEDULING_SERVICE = (
    pathlib.Path(__file__).parents[4] / "daemon/services/scheduling_service.py"
)
_SCHEDULING_TOOLS = (
    pathlib.Path(__file__).parents[4] / "daemon/tools/scheduling.py"
)


def _function_code(path: pathlib.Path, func_name: str) -> str:
    """The ast-unparsed CODE of one top-level function (docstring kept is
    irrelevant — the tokens pinned here never live in prose)."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == func_name:
            return ast.unparse(node)
    raise AssertionError(f"{func_name} not found in {path.name}")


def test_run_now_delegates_to_the_owner_run_now():
    """The scheduling service's run-now CALLS the owning service's
    ``run_now`` — it never reimplements the fence."""
    code = _function_code(_SCHEDULING_SERVICE, "run_schedule_now")
    assert ".run_now(" in code, "run_schedule_now must CALL svc.run_now(...)"
    # The fence + dispatch entry stay OWNED by the watchdog service.
    assert "pre_dispatch" not in code
    assert "dispatch_reclaim_lane" not in code


def test_run_now_path_carries_no_dsn_or_subprocess_census():
    """K4(a) discipline on the run-now path: in-process census only — the
    scheduling service/tools carry NO subprocess call, NO --allow-db flag,
    NO live DSN token."""
    forbidden = (
        "subprocess",
        "disk_inflight_detector",
        "--allow-db",
        "PGPASSWORD",
        "DATABASE_URL",
        "POSTGRES_DSN",
        "psql",
        "os.system",
        "os.spawn",
    )
    for path in (_SCHEDULING_SERVICE, _SCHEDULING_TOOLS):
        text = path.read_text(encoding="utf-8")
        offenders = [token for token in forbidden if token in text]
        assert not offenders, f"{path.name}: forbidden run-now paths {offenders}"


def test_run_now_refusal_taxonomy_is_typed():
    """Every fence refusal has a TYPED code (the closed run-now taxonomy) —
    the run-now verb cannot bypass the evaluator to a raw error."""
    from daemon.services.schedule_row_class import RUN_NOW_REASON_CODES

    assert RUN_NOW_REASON_CODES == frozenset(
        {
            "SYSTEM_SCHEDULE_RUN_NOW_FENCE_REFUSED",
            "SYSTEM_SCHEDULE_RUN_NOW_LANE_IN_FLIGHT",
            "SYSTEM_SCHEDULE_RUN_NOW_LANE_WINDOW",
            "SYSTEM_SCHEDULE_RUN_NOW_BACKOFF",
            "SYSTEM_SCHEDULE_RUN_NOW_NOT_AUTHORISED",
            "SYSTEM_SCHEDULE_RUN_NOW_CONFIG_DEGRADED",
            "SYSTEM_SCHEDULE_RUN_NOW_NOT_PERMITTED",
            "SYSTEM_SCHEDULE_RUN_NOW_UNAVAILABLE",
        }
    )


def test_stage_tree_census_subprocess_allowlist():
    """The census is the SINGLE allowlisted exception to K4(a)'s
    no-subprocess rule: two READ-ONLY git reads. Any new subprocess in
    the package fails the pin above; any new subprocess in THIS file
    fails THIS pin (exact allowlist, not a blanket skip)."""
    import ast

    path = _pkg() / "stage_tree_census.py"
    assert path.is_file(), path
    source = path.read_text(encoding="utf-8")
    code_text = _code_only(path)

    # (a) shell=True never appears.
    assert "shell=True" not in source, "shell=True forbidden in census"

    # (d) detector / DSN / --allow-db tokens never appear (code or docs).
    for tok in (
        "disk_inflight_detector",
        "run_disk_inflight_detector",
        "--allow-db",
        "PGPASSWORD",
        "DATABASE_URL",
        "POSTGRES_DSN",
        "psql",
        "os.system",
        "os.spawn",
        "os.posix_spawn",
    ):
        assert tok not in source, f"forbidden token {tok!r} in census"

    # (b) the ONLY subprocess call site is the _git helper, with the
    # fixed literal argv prefix.
    tree = ast.parse(source)
    run_calls = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "run"
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == "subprocess"
    ]
    assert len(run_calls) == 1, (
        f"expected exactly one subprocess.run in census, got {len(run_calls)}"
    )
    # The argv literal must be the fixed prefix (text pin).
    assert '["git", "-C", str(root), *args]' in source

    # (c) allowlisted read-only command shapes only.
    assert '["worktree", "list", "--porcelain"]' in source
    assert '["log", "--no-walk", "--format=%H %ct"' in source
    assert (
        '["for-each-ref", "--format=%(refname:short)|%(objectname)|%(*objectname)", "refs/tags"]'
        in source
    )

    # (e) the two sidecar names appear only as the BE/FE constants.
    assert 'BE_SIDECAR = "dist/ensemble-prod.build-provenance.json"' in source
    assert (
        'FE_SIDECAR = "frontend/dist/frontend/browser/index.html.build-provenance.json"'
        in source
    )
    # No third sidecar path constant: only these two names are assigned.
    sidecar_consts = [
        line for line in source.splitlines() if "SIDECAR" in line and "=" in line
    ]
    assert len(sidecar_consts) <= 4, sidecar_consts
