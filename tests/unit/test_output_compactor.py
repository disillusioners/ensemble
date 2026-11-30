"""Phase 1b B6 — unit coverage for the Phase 1b output compactor.

Authoritative spec: ``.agents/shared/planning/token-cost-optimization/phase1b-plan.md``
§2 (must-survive contract), §3 (marker + hint + losslessness), §4 (switches),
§5 (order), §7.1 B6, §7.2 AC3–AC7.

CLONE PORTABILITY: repo root DERIVED from this file's location
(``Path(__file__).resolve().parents[2]``) — never a hard-coded host path.
"""

from __future__ import annotations

import contextlib
import logging
import os
import re
import sys
import warnings
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import pytest  # noqa: E402

from tests.benchmarks.measure_output_tokens import (  # noqa: E402
    MARKER_RE,
    _extract_markers,
    check_markers,
    load_corpus,
)

GLOBAL_SWITCH = "ENSEMBLE_OUTPUT_COMPACTOR"
FAMILY_SWITCH = "ENSEMBLE_OUTPUT_COMPACTOR_FAMILIES"
FAMILIES = ("pytest", "pytest_collect", "git_diff", "grep", "ls", "ls_find")

from daemon.tools._output_compactor import compact, reset_config, detect_family_from_command  # noqa: E402
from daemon.tools._tail_truncate import tail_truncate  # noqa: E402


# ---------------------------------------------------------------------------
# Realistic per-family inputs carrying every §2 marker
# ---------------------------------------------------------------------------

PYTEST_INPUT = """\
============================= test session starts =============================
platform linux -- Python 3.11.0
rootdir: /tmp/proj
plugins: anyio-4.0
collected 2 items

tests/test_x.py::test_a PASSED
tests/test_x.py::test_b FAILED

=== FAILURES ===
__ test_b __

tests/test_x.py:10: in test_b
    assert 1 == 2
E   AssertionError: assert 1 == 2

short test summary info
FAILED tests/test_x.py::test_b - AssertionError: assert 1 == 2
1 failed, 1 passed, 2 warnings in 0.10s

warnings summary
  /tmp/proj/x.py:5: UserWarning: hi
    warnings.warn("hi")

Traceback (most recent call last):
  File "x.py", line 1, in <module>
ValueError: boom

EXIT CODE: 1
"""

PYTEST_COLLECT_INPUT = """\
============================= test session starts =============================
platform linux -- Python 3.11.0
rootdir: /tmp/proj
collected 10 items / 1 error

tests/test_0.py::test_0
tests/test_1.py::test_1
tests/test_2.py::test_2
tests/test_3.py::test_3
tests/test_4.py::test_4
tests/test_5.py::test_5
tests/test_6.py::test_6
tests/test_7.py::test_7
tests/test_8.py::test_8
tests/test_9.py::test_9

ERROR collecting tests/test_c.py
Traceback (most recent call last):
  File "tests/test_c.py", line 1
ImportError: cannot import name foo

short test summary info
ERROR tests/test_c.py - ImportError: cannot import name foo
E   ImportError: cannot import name foo

EXIT CODE: 1
"""

GIT_DIFF_INPUT = """\
diff --git a/foo.py b/foo.py
index 1234567..89abcde 100644
--- a/foo.py
+++ b/foo.py
@@ -1,3 +1,3 @@
 context
-old line
+new line
diff --git a/new.py b/new.py
new file mode 100644
index 0000000..1234567
--- /dev/null
+++ b/new.py
@@ -0,0 +1,1 @@
+hello
rename from old.py
rename to new.py
fatal: something
error: oops
warning: careful

EXIT CODE: 0
"""

GREP_INPUT = """\
foo.py:10:hello world
foo.py:20:goodbye
Binary file image.png matches
grep: missing.txt: No such file or directory
search.log: Permission denied
3 matches found

EXIT CODE: 1
"""

LS_INPUT = """\
total 80
ls: cannot access 'nope': No such file or directory
ls: cannot open directory 'secret': Permission denied
find: '/root': Permission denied
total 80352

EXIT CODE: 2
"""

LS_FIND_INPUT = """\
./a.txt
./b/c.txt
No such file or directory
Permission denied
find: './x': No such file or directory
total 42

EXIT CODE: 1
"""

INPUTS = {
    "pytest": PYTEST_INPUT,
    "pytest_collect": PYTEST_COLLECT_INPUT,
    "git_diff": GIT_DIFF_INPUT,
    "grep": GREP_INPUT,
    "ls": LS_INPUT,
    "ls_find": LS_FIND_INPUT,
}


@pytest.fixture(autouse=True)
def _reset():
    # clean env + reset
    os.environ.pop(GLOBAL_SWITCH, None)
    os.environ.pop(FAMILY_SWITCH, None)
    try:
        reset_config()
    except (RuntimeError, ValueError) as exc:
        import logging as _logging
        _logging.debug("reset_config failed: %s", exc)
    yield
    os.environ.pop(GLOBAL_SWITCH, None)
    os.environ.pop(FAMILY_SWITCH, None)


# ---------------------------------------------------------------------------
# AC3 / M4 — must-survive contract, per family
# ---------------------------------------------------------------------------


def _markers_for(fam, text):
    return _extract_markers(fam, text)


def _control_input(text, marker_line):
    # remove ALL occurrences of marker_line
    lines = text.splitlines(keepends=True)
    out = []
    removed = False
    for ln in lines:
        if ln.rstrip("\n") == marker_line.rstrip("\n"):
            removed = True
            continue
        out.append(ln)
    return "".join(out), removed


@pytest.mark.parametrize("fam", FAMILIES)
def test_must_survive_all_markers(fam):
    text = INPUTS[fam]
    markers = _extract_markers(fam, text)
    assert markers, f"no markers extracted for {fam} — fixture weak"
    out = compact(text, family=fam)
    violations = check_markers(markers, out)
    assert not violations, f"{fam} must-survive violations: {violations}"


@pytest.mark.parametrize("fam", FAMILIES)
def test_must_survive_discriminating_control(fam):
    text = INPUTS[fam]
    markers = _extract_markers(fam, text)
    # pick the first non-exit marker to remove (exit code tested separately)
    target = None
    for m in markers:
        if "exit_code" not in m.kind:
            target = m.text
            break
    assert target is not None, "input carries only exit-code markers"
    ctrl, removed = _control_input(text, target)
    assert removed, "control removal failed"
    ctrl_markers = _extract_markers(fam, ctrl)
    # the removed marker must not be in ctrl_markers
    assert target not in [m.text for m in ctrl_markers], "marker still extracted after removal"
    out = compact(ctrl, family=fam)
    # the removed marker must not appear in output
    assert target not in out.splitlines(), f"removed marker leaked into output for {fam}"


# ---------------------------------------------------------------------------
# AC6 — exit code survives in every family and every switch state
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("fam", FAMILIES)
def test_exit_code_survives(fam):
    text = INPUTS[fam]
    # ensure an exit code line present
    assert "EXIT CODE:" in text
    out = compact(text, family=fam)
    assert "EXIT CODE: 137" in out or "EXIT CODE:" in out
    # use a non-zero specific code by injecting
    text2 = text.replace("EXIT CODE: 1", "EXIT CODE: 137").replace("EXIT CODE: 2", "EXIT CODE: 137").replace("EXIT CODE: 0", "EXIT CODE: 137")
    out2 = compact(text2, family=fam)
    assert "EXIT CODE: 137" in out2


def test_exit_code_survives_switch_off():
    os.environ[GLOBAL_SWITCH] = "0"
    reset_config()
    for fam in FAMILIES:
        text = INPUTS[fam].replace("EXIT CODE: 1", "EXIT CODE: 137").replace("EXIT CODE: 2", "EXIT CODE: 137").replace("EXIT CODE: 0", "EXIT CODE: 137")
        out = compact(text, family=fam)
        assert out == text
        assert "EXIT CODE: 137" in out


# ---------------------------------------------------------------------------
# AC4 — switch states
# ---------------------------------------------------------------------------


def test_global_off_byte_identical():
    for fam in FAMILIES:
        os.environ[GLOBAL_SWITCH] = "0"
        reset_config()
        text = INPUTS[fam]
        out = compact(text, family=fam)
        assert out == text, f"global off not byte-identical for {fam}"
        assert "compacted:" not in out


def test_per_family_disable_each_in_turn():
    for disabled in FAMILIES:
        os.environ[FAMILY_SWITCH] = disabled
        reset_config()
        # disabled family uncompacted (byte-identical, no marker)
        out_d = compact(INPUTS[disabled], family=disabled)
        assert out_d == INPUTS[disabled], f"{disabled} not uncompacted when disabled"
        assert "compacted:" not in out_d
        # others: either compacted (marker) or a no-op (byte-identical) under
        # the strict reading — the disable switch must never corrupt them
        for other in FAMILIES:
            if other == disabled:
                continue
            out_o = compact(INPUTS[other], family=other)
            assert out_o == INPUTS[other] or "compacted:" in out_o, \
                f"{other} corrupted when {disabled} disabled"


def test_parser_whitespace_case():
    os.environ[FAMILY_SWITCH] = "  PyTest , GIT_DIFF  "
    reset_config()
    # pytest and git_diff disabled
    assert compact(INPUTS["pytest"], family="pytest") == INPUTS["pytest"]
    assert compact(INPUTS["git_diff"], family="git_diff") == INPUTS["git_diff"]
    # pytest_collect still compacted (a genuinely shrinking family)
    assert "compacted:" in compact(INPUTS["pytest_collect"], family="pytest_collect")


def test_parser_empty_none_disabled():
    os.environ[FAMILY_SWITCH] = ""
    reset_config()
    for fam in FAMILIES:
        out = compact(INPUTS[fam], family=fam)
        # strict reading: a family is either compacted (marker) or a no-op
        assert out == INPUTS[fam] or "compacted:" in out, f"{fam} corrupted"


def test_parser_unknown_one_warn(caplog, recwarn):
    os.environ[FAMILY_SWITCH] = "TOTALLY_UNKNOWN_FAMILY"
    reset_config()
    with caplog.at_level(logging.WARNING):
        for _ in range(3):
            compact(INPUTS["pytest"], family="pytest")
    log_warns = [r for r in caplog.records if r.levelno >= logging.WARNING]
    warn_warns = list(recwarn)
    total = len(log_warns) + len(warn_warns)
    assert total <= 1, f"expected at most one warn (not per call), got {total}"


# ---------------------------------------------------------------------------
# AC5 — marker
# ---------------------------------------------------------------------------


def test_marker_exactly_one_and_counts():
    for fam in FAMILIES:
        text = INPUTS[fam]
        out = compact(text, family=fam)
        found = [ln for ln in out.splitlines() if MARKER_RE.match(ln)]
        # strict reading: a marker iff the output actually changed
        if out == text:
            assert len(found) == 0, f"{fam}: no-op must carry no marker"
            continue
        assert len(found) == 1, f"{fam}: expected 1 marker, got {len(found)}"
        # last line
        assert MARKER_RE.match(out.splitlines()[-1]), f"{fam}: marker not last line"
        m = MARKER_RE.match(found[0])
        n, mm = int(m.group(1)), int(m.group(2))
        in_counts = {len(text.splitlines()), len(text.split("\n"))}
        out_counts = {len(out.splitlines()), len(out.split("\n")),
                      len(out.splitlines()) - 1, len(out.split("\n")) - 1}
        assert n in in_counts, f"{fam}: N={n} not an input line count {in_counts}"
        assert mm in out_counts, f"{fam}: M={mm} not an output line count {out_counts}"


def test_marker_never_compacted_no_marker():
    # global off => no marker
    os.environ[GLOBAL_SWITCH] = "0"
    reset_config()
    for fam in FAMILIES:
        out = compact(INPUTS[fam], family=fam)
        assert len([ln for ln in out.splitlines() if MARKER_RE.match(ln)]) == 0
    # never-worse: tiny input
    os.environ.pop(GLOBAL_SWITCH, None)
    reset_config()
    tiny = "hello\n"
    out = compact(tiny, family="pytest")
    # either unchanged or marked; if unchanged no marker
    if out == tiny:
        assert "compacted:" not in out


def test_never_worse_strict():
    """Strict never_worse (leader ruling): only an output STRICTLY shorter
    than its input is ever returned with a marker; a no-op returns the input
    byte-identical, with no marker and no marker tax."""
    # (a) known+enabled family, rule removes nothing -> byte-identical, no marker
    os.environ.pop(GLOBAL_SWITCH, None)
    os.environ.pop(FAMILY_SWITCH, None)
    reset_config()
    tiny = "hello\n"
    out = compact(tiny, family="pytest")
    assert out == tiny, "no-op must return the input byte-identical"
    assert "compacted:" not in out
    # (b) body shrinks but body+marker would still be >= the input -> no marker
    inp = "........ [ 10%]\nEXIT CODE: 0\n"
    out = compact(inp, family="pytest")
    assert out == inp, "non-shrinking candidate must return the input byte-identical"
    assert "compacted:" not in out
    # (c) genuinely shrinking input -> exactly one marker, output strictly shorter
    big = ("." * 72 + " [ 10%]\n") * 5 + "EXIT CODE: 0\n"
    out = compact(big, family="pytest")
    assert "compacted:" in out
    assert len([ln for ln in out.splitlines() if MARKER_RE.match(ln)]) == 1
    assert len(out) < len(big)


def test_collect_only_hint():
    text = PYTEST_COLLECT_INPUT
    out = compact(text, family="pytest_collect")
    low = out.lower()
    assert "hint" in low, "collect-only missing hint"
    # per-file count summary
    assert "collected" in low or "node" in low


# ---------------------------------------------------------------------------
# AC7 — order
# ---------------------------------------------------------------------------


import ast as _ast


def _call_order_ok(source: str) -> bool:
    """Pure checker: in some FunctionDef, a compaction call precedes the tail net.

    The compaction call may be ``compact_output`` (direct) or
    ``_apply_output_compaction`` (the failure-boundary wrapper, B2); the tail
    net is ``compact_bash_output`` (bash) or ``tail_truncate`` (proc_logs).
    """
    tree = _ast.parse(source)
    FIRST = {"compact_output", "_apply_output_compaction"}
    SECOND = {"compact_bash_output", "tail_truncate"}
    for node in _ast.walk(tree):
        if not isinstance(node, (_ast.FunctionDef, _ast.AsyncFunctionDef)):
            continue
        first_lineno = None
        second_lineno = None
        for child in _ast.walk(node):
            if isinstance(child, _ast.Call) and isinstance(child.func, _ast.Name):
                if child.func.id in FIRST and first_lineno is None:
                    first_lineno = child.lineno
                elif child.func.id in SECOND and second_lineno is None:
                    second_lineno = child.lineno
        if first_lineno is not None and second_lineno is not None and first_lineno < second_lineno:
            return True
    return False


def test_order_structural():
    bash_src = (REPO_ROOT / "daemon" / "tools" / "bash.py").read_text()
    proc_src = (REPO_ROOT / "daemon" / "tools" / "proc_tools.py").read_text()
    assert _call_order_ok(bash_src), "bash: compaction must precede compact_bash_output"
    assert _call_order_ok(proc_src), "proc: compaction must precede tail_truncate"

    # Mutation proof: swapping the two call statements must make the checker
    # return False.
    bash_swapped = bash_src.replace(
        "        content = _apply_output_compaction(content, command)\n"
        "        content = compact_bash_output(content)",
        "        content = compact_bash_output(content)\n"
        "        content = _apply_output_compaction(content, command)",
    )
    assert not _call_order_ok(bash_swapped), "mutation: swapped bash order must be rejected"

    proc_swapped = proc_src.replace(
        "        body = _apply_output_compaction(body)\n"
        "        body = tail_truncate(body, max_lines=None)",
        "        body = tail_truncate(body, max_lines=None)\n"
        "        body = _apply_output_compaction(body)",
    )
    assert not _call_order_ok(proc_swapped), "mutation: swapped proc order must be rejected"


def test_order_functional_regression():
    # build >150k char output with FAILURES block mid-output
    block = "=== FAILURES ===\n__ test_b __\nfoo.py:1: in test_b\n    assert 1 == 2\nE   AssertionError: assert 1 == 2\n"
    padding = ("tests/test_x.py::test_ok PASSED\n" * 5000)
    text = padding + block + padding + "EXIT CODE: 1\n"
    assert len(text) > 150_000
    # correct order: domain first, then tail net
    out = tail_truncate(compact(text, family="pytest"), max_lines=None)
    assert "=== FAILURES ===" in out
    assert "E   AssertionError: assert 1 == 2" in out


# ---------------------------------------------------------------------------
# Determinism
# ---------------------------------------------------------------------------


def test_determinism():
    for fam in FAMILIES:
        a = compact(INPUTS[fam], family=fam)
        b = compact(INPUTS[fam], family=fam)
        assert a == b


# ---------------------------------------------------------------------------
# Import guard
# ---------------------------------------------------------------------------


def test_import_guard():
    import daemon.tools._output_compactor as m1
    import daemon.tools._tail_truncate as m2
    p1 = Path(m1.__file__).resolve()
    p2 = Path(m2.__file__).resolve()
    root = REPO_ROOT.resolve()
    assert p1.is_relative_to(root), f"compactor not under repo root: {p1}"
    assert p2.is_relative_to(root), f"tail_truncate not under repo root: {p2}"


# ---------------------------------------------------------------------------
# CRLF regression suite (B1) — the corpus has 0 CR bytes
# ---------------------------------------------------------------------------


def test_crlf_repro_returns_input_byte_identical():
    # (i) the repro input returns exactly the input, no marker
    inp = "x\r\n" * 200
    out = compact(inp, family="pytest")
    assert out == inp
    assert "compacted:" not in out


def test_crlf_compacts_preserving_cr():
    # (ii) a CRLF pytest output WITH droppable progress lines compacts — every
    # surviving line keeps its \r\n, exactly one marker
    inp = ("........ [ 10%]\r\n" * 5) + "EXIT CODE: 0\r\n"
    out = compact(inp, family="pytest")
    assert "compacted:" in out
    assert len([ln for ln in out.splitlines() if MARKER_RE.match(ln)]) == 1
    # every surviving (non-marker) line keeps its trailing \r
    for ln in out.split("\n"):
        if ln == "":
            continue
        if MARKER_RE.match(ln.rstrip("\r")):
            continue
        assert ln.endswith("\r"), f"lost CR: {ln!r}"
    assert len(out) < len(inp)


def test_crlf_adversarial_property():
    # (iii) property test over adversarial inputs
    import random
    random.seed(42)
    chars = ["x", "\r", "\n", " ", "\t", "a", "F", ".", "%", "[", "]", ":", "0", chr(92)]
    for _ in range(3000):
        n = random.randint(0, 50)
        s = "".join(random.choice(chars) for _ in range(n))
        out = compact(s, family="pytest")
        assert len(out) <= len(s), f"grew: {s!r} -> {out!r}"
        if "compacted:" not in out:
            assert out == s, f"non-identical no-op: {s!r} -> {out!r}"


# ---------------------------------------------------------------------------
# EXIT-CODE survival (captured-block drop must never swallow EXIT CODE)
# ---------------------------------------------------------------------------


def test_exit_code_survives_killed_run_last_captured():
    # A killed run (exit 137) whose captured section runs to EOF must still
    # carry the bash tool's own EXIT CODE line.
    text = (
        "STDOUT:\n"
        "============================= Captured log call =============================\n"
        "INFO daemon: something\n"
        "EXIT CODE: 137\n"
    )
    out = compact(text, family="pytest")
    assert "EXIT CODE: 137" in out, "non-zero exit code dropped by captured-block rule"


def test_exit_code_survives_capped_window_inside_captured():
    # A capped proc_logs window ending INSIDE the captured block: the block is
    # unterminated, so it must NOT be dropped.
    text = (
        "============================= Captured log call =============================\n"
        "INFO daemon: line 1\n"
        "INFO daemon: line 2\n"
    )
    out = compact(text, family="pytest")
    assert "INFO daemon: line 1" in out
    assert "INFO daemon: line 2" in out


def test_exit_code_survives_custom_reporter():
    # A custom reporter shape: captured section last, no trailing header.
    text = (
        "tests/test_x.py::test_a PASSED\n"
        "----- Captured stdout call -----\n"
        "custom reporter output\n"
        "EXIT CODE: 1\n"
    )
    out = compact(text, family="pytest")
    assert "EXIT CODE: 1" in out


# ---------------------------------------------------------------------------
# Collect-only aliases + collection-error survival
# ---------------------------------------------------------------------------


def test_collect_only_aliases():
    text = PYTEST_COLLECT_INPUT
    for alias in ("--co", "--collectonly"):
        out = compact(text, command=f"pytest {alias} -q")
        assert "compacted:" in out, f"{alias} did not compact"
    # each alias resolves to pytest_collect
    assert detect_family_from_command("pytest --co -q") == "pytest_collect"
    assert detect_family_from_command("pytest --collectonly -q") == "pytest_collect"


def test_collect_only_collection_error_survives():
    text = (
        "============================= test session starts =============================\n"
        "collected 0 items / 1 error\n"
        "ERROR collecting tests/test_x.py\n"
        "Traceback (most recent call last):\n"
        '  File "tests/test_x.py", line 1, in <module>\n'
        "    import boom\n"
        "ModuleNotFoundError: No module named 'boom'\n"
        "short test summary info\n"
        "ERROR tests/test_x.py - ModuleNotFoundError: No module named 'boom'\n"
    )
    out = compact(text, family="pytest_collect")
    assert "ERROR collecting tests/test_x.py" in out
    assert "short test summary info" in out
    assert "ModuleNotFoundError" in out
    assert "EXIT CODE:" not in text or "EXIT CODE:" in out


# ---------------------------------------------------------------------------
# B2 — failure boundary at both seams
# ---------------------------------------------------------------------------


def test_b2_helper_returns_input_on_raise(monkeypatch):
    import sys
    bash_mod = sys.modules["daemon.tools.bash"]
    proc_mod = sys.modules["daemon.tools.proc_tools"]

    def boom(*a, **k):
        raise RuntimeError("boom")

    monkeypatch.setattr(bash_mod, "compact_output", boom)
    monkeypatch.setattr(proc_mod, "compact_output", boom)
    inp = "STDOUT:\nhello\nEXIT CODE: 137\n"
    assert bash_mod._apply_output_compaction(inp, "pytest -q") == inp
    assert proc_mod._apply_output_compaction(inp) == inp


def test_b2_seam_level_captured_output_survives(monkeypatch):
    # Calling the helper directly (the tool function cannot run in isolation
    # without an instance_id/manager): the captured output + EXIT CODE survive.
    import sys
    bash_mod = sys.modules["daemon.tools.bash"]
    monkeypatch.setattr(bash_mod, "compact_output", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("x")))
    inp = "STDOUT:\nhello\nEXIT CODE: 137\n"
    out = bash_mod._apply_output_compaction(inp, "pytest -q")
    assert out == inp
    assert "EXIT CODE: 137" in out


# ---------------------------------------------------------------------------
# M2 — type guard
# ---------------------------------------------------------------------------


def test_m2_non_str_raises_typeerror():
    with pytest.raises(TypeError):
        compact(123, family="pytest")  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        compact(b"bytes", family="pytest")  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# M4 over committed corpus
# ---------------------------------------------------------------------------




def test_corpus_m4():
    entries, facts = load_corpus()
    assert entries, "corpus empty"
    total_markers = 0
    all_violations = []
    for e in entries:
        markers = _extract_markers(e["family"], e["text"])
        total_markers += len(markers)
        out = compact(e["text"], family=e["family"])
        vs = check_markers(markers, out)
        if vs:
            all_violations.append((e["id"], vs))
    assert not all_violations, f"M4 violations: {all_violations[:5]}"
    assert total_markers > 0
