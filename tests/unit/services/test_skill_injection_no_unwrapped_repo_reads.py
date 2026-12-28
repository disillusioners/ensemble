"""THE ASYNC-ONLY CONTRACT OF THE EXPLICIT-LOAD SEAM (guard).

WHAT THIS FILE PINS
-------------------
``daemon/services/skill_injection_service.py`` states its own contract
in its module docstring:

    **Async-only.** All public methods are ``async``; sync DB /
    repository calls go through ``asyncio.to_thread`` (the project
    pattern, established in Phase 2).

Two repository reads inside
:meth:`SkillInjectionService.inject_explicit_skill` broke that
contract — they ran a SQLAlchemy ``Session`` + ``SELECT``
(``daemon/repositories/skill/repository.py:654``) DIRECTLY ON the
daemon's event loop:

* **P1a** — the PRE-selection capture (``pre_selection_body``), the
  read the F2 fix round introduced so the head guard observes the
  STALE body the name resolution started from;
* **P1b** — the "was found but REFUSED" existence check
  (``_found_row``), the read that makes the operator log truthful
  instead of claiming a missing skill that in fact exists.

Both are now ``await asyncio.to_thread(...)`` — a WRAP, not a
restructure: the ``try`` / ``except Exception`` blocks around them are
untouched, and no behaviour changed beyond moving the read off the
event loop.

THE TWO GUARDS
--------------
**G1 — the STATIC guard.** An AST walk of the method source asserts
that EVERY repository read inside it — every
``self._skill_repo.<something>`` / ``self._ab_test_repo.<something>``
reference — is the callable argument of an AWAITED
``asyncio.to_thread(...)`` call. A read that is invoked directly (the
event-loop-blocking shape) is a violation.

* The method scope finds **3** repository reads (P1a, the clone
  fallback, P1b) — all three AWAITED and wrapped.
* The class scope finds **5** (the three above plus
  ``self._skill_repo.get_ab_variants`` and
  ``self._ab_test_repo.increment_comparison`` in
  ``_select_ab_variant``) — all five AWAITED and wrapped.

The counts are asserted as FLOORS (never as exact pins): a floor
catches the vacuous case — a method that stops reading the repository
at all would otherwise satisfy a "zero violations" assertion without
ever proving the checker works — while never failing a legitimate
future read that is wrapped correctly.

**G2 — the BEHAVIOURAL guard.** A guard nobody has seen fail is a
comment, not a guard. G2 MUTATES the tree: it unwraps ONE of the two
``asyncio.to_thread`` wraps back into a direct call and proves the
guard tests go RED against the mutated tree — then RESTORES the tree
BYTE-IDENTICALLY and re-verifies GREEN.

Since M14 the mutated "tree" is a SCRATCH COPY, never the real
production file. The guard resolves its target file from the
``SGHR_GUARD_ROOT`` environment variable, DEFAULTING TO THE REAL
REPOSITORY ROOT — so normal (non-mutation) operation still asserts
against the real production file — and the mutation leg builds a
SCRATCH tree, COPIES the production file into it, and points
``SGHR_GUARD_ROOT`` there. The scan and the mutation BOTH operate on
the copy: the real production file is never opened for writing by any
path. The copy fork closes a real hazard — under SIGKILL or a default
SIGTERM neither ``finally`` nor ``atexit`` runs, and this host's
RAM-guard sweep kills process trees, so a kill inside the mutation
window could otherwise strand a MUTATED production file in the
worktree; with the copy, the worst such a kill can strand is a
mutated file inside a scratch temp directory. The teeth are unchanged
— the leg still proves 3 reads / 0 violations clean, then 3 reads /
EXACTLY 1 violation after the mutation with the read COUNT unchanged,
RED on the unwrapped read and GREEN again after the restore — the
copy is what makes the proof honest, not weaker.

The mutation+restore pair is OWNED BY A CHILD PROCESS (the mutation
driver), not by this test:

* pytest's global ``timeout_method = "thread"`` kills a timed-out
  test with ``os._exit(1)`` — which unwinds NEITHER a ``finally``
  block NOR an ``atexit`` handler. A mutation owned by the test
  process could therefore strand a MUTATED copy. A child process is
  not killed by the parent's exit, so the child finishes its restore;
* the child restores in a ``finally`` AND through an ``atexit`` net;
* the write itself is ATOMIC (temp file + ``os.replace``), so a
  concurrent reader sees either the old bytes or the new ones, never
  a half-written file;
* the leg carries the ``no_xdist`` marker: pytest-xdist skips such
  tests on workers automatically, so the leg always runs serially.
  Pre-M14 that mattered because the mutation was visible to the whole
  worktree; since M14 the mutation lives in a scratch copy other
  processes never see — what remains is load: nested pytest
  subprocesses under wall-clock budgets (INNER < PARENT < MARK,
  pinned) do not belong inside a parallel worker.

The mutated copy is VALID Python (the file still imports) and the
restore is asserted byte-identically by sha256 — the child reports
the restored copy's hash, and the parent re-reads ``SERVICE_PATH``
(the REAL production file) and asserts it never changed during the
leg.

TEST HYGIENE
------------
No store contact, no daemon boot, no manager/app construction. The
guards are PURE source analysis — they parse the module TEXT and never
import it, so a mutated tree is safe to parse.
"""

from __future__ import annotations

import ast
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest


REPO_ROOT = Path(__file__).resolve().parents[3]
SERVICE_REL = Path("daemon") / "services" / "skill_injection_service.py"

#: Target root for the service file under guard. Defaults to the real
#: repository root so that normal (non-mutation) operation still asserts
#: against the REAL production file. The mutation leg overrides this via
#: the ``SGHR_GUARD_ROOT`` environment variable so it can point the
#: guard at a SCRATCH copy instead — the real production file is then
#: never opened for writing.
GUARD_ROOT = Path(os.environ.get("SGHR_GUARD_ROOT", str(REPO_ROOT)))
SERVICE_PATH = GUARD_ROOT / SERVICE_REL

#: Load-bearing timeout ordering for the child-process mutation leg.
#: INNER (the subprocess inside ``_run_static_guards``) < PARENT (the
#: driver subprocess) < MARK (the pytest per-test timeout). Raising
#: INNER above PARENT reopens the stranded-mutation window the
#: child-process design exists to close — pinned by an assertion in
#: ``test_the_guard_catches_an_unwrapped_repository_read``.
INNER_TIMEOUT = 180
PARENT_TIMEOUT = 280

#: The method the contract is about, and the class that owns it.
_CLASS_NAME = "SkillInjectionService"
_METHOD_NAME = "inject_explicit_skill"

#: The two repository ATTRIBUTES the service holds. A read through
#: either of them is a SQLAlchemy ``Session`` + ``SELECT``.
_REPO_ATTRS = ("_skill_repo", "_ab_test_repo")

#: The repository reads the method scope holds as of this commit
#: (P1a, the clone-service fallback, P1b) and the class scope holds
#: (the three above plus the two A/B reads). Asserted as FLOORS.
_METHOD_READ_FLOOR = 3
_CLASS_READ_FLOOR = 5

#: The static-guard nodes, re-run against the mutated tree. The
#: behavioural node itself is NOT in this list — the inner run
#: therefore cannot recurse into the mutation.
_THIS_FILE = "tests/unit/services/test_skill_injection_no_unwrapped_repo_reads.py"
_STATIC_TEST_NODES = (
    f"{_THIS_FILE}::test_inject_explicit_skill_has_no_unwrapped_repository_read",
    f"{_THIS_FILE}::test_skill_injection_service_has_no_unwrapped_repository_read",
)

#: The marker the RED assertion looks for in the inner run.
_RED_MARKER = "UNWRAPPED repository read"

#: The prefix the mutation child prints its JSON report under.
_REPORT_PREFIX = "SGHR-GUARD-REPORT: "


# ------------------------------------------------------------------
# Source plumbing
# ------------------------------------------------------------------


def _read_source(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _find_class(tree: ast.Module) -> ast.ClassDef:
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == _CLASS_NAME:
            return node
    raise AssertionError(f"class {_CLASS_NAME} not found in the module")


def _find_method(cls: ast.ClassDef) -> ast.AsyncFunctionDef:
    for node in cls.body:
        if (
            isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and node.name == _METHOD_NAME
        ):
            return node
    raise AssertionError(f"method {_CLASS_NAME}.{_METHOD_NAME} not found")


def _parent_map(node: ast.AST) -> dict[ast.AST, ast.AST]:
    """``child -> parent`` for every node inside ``node``."""
    parents: dict[ast.AST, ast.AST] = {}
    for parent in ast.walk(node):
        for child in ast.iter_child_nodes(parent):
            parents[child] = parent
    return parents


def _is_repo_reference(node: ast.AST) -> bool:
    """True for a ``self._skill_repo.<x>`` / ``self._ab_test_repo.<x>``.

    The two-level shape only: the bare ``self._skill_repo`` HANDLE
    (passed whole into an off-thread resolver) is not a read.
    """
    return (
        isinstance(node, ast.Attribute)
        and isinstance(node.value, ast.Attribute)
        and node.value.attr in _REPO_ATTRS
        and isinstance(node.value.value, ast.Name)
        and node.value.value.id == "self"
    )


def _is_to_thread_call(call: ast.Call) -> bool:
    """True for ``asyncio.to_thread(...)`` (or a bare ``to_thread``)."""
    func = call.func
    if isinstance(func, ast.Attribute):
        return (
            func.attr == "to_thread"
            and isinstance(func.value, ast.Name)
            and func.value.id == "asyncio"
        )
    return isinstance(func, ast.Name) and func.id == "to_thread"


def _scan(scope: ast.AST) -> tuple[list[tuple[int, str]], list[str]]:
    """Scan ``scope`` for repository reads and unwrapped ones.

    Returns ``(reads, violations)`` where ``reads`` is one
    ``(lineno, source)`` entry per repository reference found and
    ``violations`` is one message per reference that is NOT the
    callable argument of an awaited ``asyncio.to_thread(...)`` call.
    """
    parents = _parent_map(scope)
    reads: list[tuple[int, str]] = []
    violations: list[str] = []

    for node in ast.walk(scope):
        if not _is_repo_reference(node):
            continue
        source = ast.unparse(node)
        reads.append((node.lineno, source))
        parent = parents.get(node)

        if (
            isinstance(parent, ast.Call)
            and _is_to_thread_call(parent)
            and (
                node in parent.args
                or any(kw.value is node for kw in parent.keywords)
            )
        ):
            # The reference is the OFF-THREAD callable. The call must
            # itself be awaited — a bare ``asyncio.to_thread(...)``
            # that is never awaited does not move the read off the
            # event loop, it only defers the scheduling.
            grandparent = parents.get(parent)
            if isinstance(grandparent, ast.Await):
                continue
            violations.append(
                f"line {node.lineno}: {source} is passed to "
                f"asyncio.to_thread(...) but the call is NOT awaited"
            )
            continue

        if isinstance(parent, ast.Call) and parent.func is node:
            violations.append(
                f"line {node.lineno}: {source} is called DIRECTLY — a "
                f"synchronous repository read on the event loop; it "
                f"must go through await asyncio.to_thread(...)"
            )
            continue

        violations.append(
            f"line {node.lineno}: {source} is a repository reference "
            f"that is not routed through await asyncio.to_thread(...)"
        )

    reads.sort()
    return reads, violations


def _scan_source(
    source: str, scope_name: str
) -> tuple[list[tuple[int, str]], list[str]]:
    """Scan ``source`` at the named scope (``method`` or ``class``)."""
    tree = ast.parse(source)
    cls = _find_class(tree)
    if scope_name == "method":
        scope: ast.AST = _find_method(cls)
    elif scope_name == "class":
        scope = cls
    else:  # pragma: no cover — a typo in this file
        raise AssertionError(f"unknown scope {scope_name!r}")
    return _scan(scope)


# ------------------------------------------------------------------
# The mutation used by the behavioural guard
# ------------------------------------------------------------------


def _unwrap_one_repo_read(source: str) -> str:
    """Rewrite ONE awaited ``asyncio.to_thread(<repo read>, ...)`` back
    into a DIRECT call — the exact event-loop-blocking shape the two
    wraps removed.

    The rewrite is AST-driven (the target is located by node position,
    not by matching text), so it does not depend on the formatting of
    the file, and it produces VALID Python — the mutated tree still
    imports.
    """
    tree = ast.parse(source)
    method = _find_method(_find_class(tree))

    targets: list[ast.Await] = []
    for node in ast.walk(method):
        if (
            isinstance(node, ast.Await)
            and isinstance(node.value, ast.Call)
            and _is_to_thread_call(node.value)
            and node.value.args
            and _is_repo_reference(node.value.args[0])
        ):
            targets.append(node)
    assert targets, "no awaited asyncio.to_thread(<repo read>, ...) found"

    target = min(targets, key=lambda n: (n.lineno, n.col_offset))
    call = target.value
    callee = ast.get_source_segment(source, call.args[0])
    assert callee, "could not read the repository-call source segment"
    rest = [ast.get_source_segment(source, arg) for arg in call.args[1:]]
    replacement = f"{callee}({', '.join(part for part in rest if part)})"

    data = source.encode("utf-8")
    lines = data.splitlines(keepends=True)
    starts: list[int] = []
    offset = 0
    for line in lines:
        starts.append(offset)
        offset += len(line)

    begin = starts[target.lineno - 1] + target.col_offset
    end = starts[target.end_lineno - 1] + target.end_col_offset
    mutated = data[:begin] + replacement.encode("utf-8") + data[end:]
    return mutated.decode("utf-8")


def _atomic_write(path: Path, data: bytes) -> None:
    """Replace ``path`` with ``data`` atomically.

    A reader (a parallel worker importing the module, an editor, a
    ``git`` process) never observes a half-written file.
    """
    fd, tmp_name = tempfile.mkstemp(
        dir=str(path.parent), prefix=f".{path.name}.", suffix=".mutating"
    )
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, path)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def _run_static_guards() -> subprocess.CompletedProcess:
    """Run THE STATIC GUARD TESTS against the current tree bytes."""
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            *_STATIC_TEST_NODES,
            "-q",
            "--no-header",
            "-p",
            "no:cacheprovider",
            "--tb=line",
        ],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        timeout=INNER_TIMEOUT,
    )


# ------------------------------------------------------------------
# G1 — the STATIC guard
# ------------------------------------------------------------------


def test_inject_explicit_skill_has_no_unwrapped_repository_read() -> None:
    """G1 — every repository read in the explicit-load seam is off-loop.

    The method scope holds three repository reads (the pre-selection
    capture, the clone-service fallback, the refused-existence check);
    all three must be the callable argument of an awaited
    ``asyncio.to_thread(...)``.
    """
    source = _read_source(SERVICE_PATH)
    reads, violations = _scan_source(source, "method")

    assert len(reads) >= _METHOD_READ_FLOOR, (
        f"the explicit-load seam now holds {len(reads)} repository "
        f"read(s) — expected at least {_METHOD_READ_FLOOR}. A drop "
        f"means the seam stopped reading the repository, which makes "
        f"this guard vacuous."
    )
    assert not violations, (
        "the explicit-load seam holds an UNWRAPPED repository read — "
        "a synchronous SQLAlchemy read on the event loop:\n  "
        + "\n  ".join(violations)
    )


def test_skill_injection_service_has_no_unwrapped_repository_read() -> None:
    """G1 (class scope) — the same contract across the whole service.

    This scope also covers the A/B repository
    (``self._ab_test_repo.<x>``), which the explicit-load seam reaches
    through ``_select_ab_variant``.
    """
    source = _read_source(SERVICE_PATH)
    reads, violations = _scan_source(source, "class")

    assert len(reads) >= _CLASS_READ_FLOOR, (
        f"SkillInjectionService now holds {len(reads)} repository "
        f"read(s) — expected at least {_CLASS_READ_FLOOR}."
    )
    assert not violations, (
        "SkillInjectionService holds an UNWRAPPED repository read — "
        "a synchronous SQLAlchemy read on the event loop:\n  "
        + "\n  ".join(violations)
    )


# ------------------------------------------------------------------
# G2 — the BEHAVIOURAL guard (mutation proof)
# ------------------------------------------------------------------


#: The driver the child process runs. It OWNS the mutation and the
#: restore: the parent test process never holds a mutated tree, so a
#: pytest timeout (``os._exit(1)``) cannot strand one.
_MUTATION_DRIVER = '''
import atexit, hashlib, importlib.util, json, os, shutil, sys, tempfile
from pathlib import Path

TEST_FILE = Path(sys.argv[1])
REAL_ROOT = Path(sys.argv[2])
_SERVICE_REL = Path("daemon") / "services" / "skill_injection_service.py"
_REAL_SERVICE = REAL_ROOT / _SERVICE_REL

# M14: mutate a SCRATCH COPY, never the real production file. The guard
# resolves its target via SGHR_GUARD_ROOT (defaulting to the real root),
# so pointing it at the scratch tree makes the scan + the mutation both
# operate on the copy. The real file is never opened for writing.
_SCRATCH = Path(tempfile.mkdtemp(prefix="sghr-guard-scratch-"))
(_SCRATCH / _SERVICE_REL).parent.mkdir(parents=True, exist_ok=True)
shutil.copy2(_REAL_SERVICE, _SCRATCH / _SERVICE_REL)
os.environ["SGHR_GUARD_ROOT"] = str(_SCRATCH)

spec = importlib.util.spec_from_file_location("sghr_guard_mod", TEST_FILE)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

service = mod.SERVICE_PATH
original = service.read_bytes()
report = {"original_sha256": hashlib.sha256(original).hexdigest()}


def _restore():
    try:
        current = service.read_bytes()
    except OSError:
        return
    if current != original:
        mod._atomic_write(service, original)


atexit.register(_restore)

try:
    original_text = original.decode("utf-8")
    mutated_text = mod._unwrap_one_repo_read(original_text)
    clean_reads, clean_violations = mod._scan_source(original_text, "method")
    mutated_reads, mutated_violations = mod._scan_source(
        mutated_text, "method"
    )
    report["clean_reads"] = len(clean_reads)
    report["clean_violations"] = len(clean_violations)
    report["mutated_reads"] = len(mutated_reads)
    report["mutated_violations"] = len(mutated_violations)
    report["violation_messages"] = mutated_violations

    mod._atomic_write(service, mutated_text.encode("utf-8"))
    red = mod._run_static_guards()
    report["red_returncode"] = red.returncode
    report["red_output"] = red.stdout + red.stderr
finally:
    _restore()
    report["restored_bytes_identical"] = service.read_bytes() == original
    report["restored_sha256"] = hashlib.sha256(service.read_bytes()).hexdigest()

green = mod._run_static_guards()
report["green_returncode"] = green.returncode
report["green_output"] = green.stdout + green.stderr

try:
    shutil.rmtree(_SCRATCH, ignore_errors=True)
except Exception:
    pass

print(mod._REPORT_PREFIX + json.dumps(report))
'''


@pytest.mark.no_xdist
@pytest.mark.timeout(300)
def test_the_guard_catches_an_unwrapped_repository_read(
    tmp_path: Path, request: pytest.FixtureRequest
) -> None:
    """G2 — the static guards have TEETH: they go RED on a mutation.

    The mutation unwraps ONE of the two ``asyncio.to_thread`` wraps
    back into a direct call, applied to a SCRATCH COPY (never the real
    production file). The guard tests must then FAIL against the mutated
    tree; the copy is then RESTORED BYTE-IDENTICALLY and the guards
    must be GREEN again.
    """
    # M15: pin the load-bearing timeout ordering. INNER (subprocess inside
    # _run_static_guards) < PARENT (driver subprocess) < MARK (pytest
    # per-test timeout). Raising INNER above PARENT reopens the
    # stranded-mutation window the child-process design exists to close.
    _mark = request.node.get_closest_marker("timeout")
    assert _mark is not None, "this test must carry the pytest timeout marker"
    _mark_value = _mark.args[0] if _mark.args else _mark.kwargs.get("timeout")
    assert INNER_TIMEOUT < PARENT_TIMEOUT < _mark_value, (
        "timeout ordering invariant broken: INNER < PARENT < MARK must hold "
        "(INNER = the subprocess timeout inside _run_static_guards, "
        "PARENT = the mutation-driver subprocess timeout, "
        "MARK = the pytest per-test timeout). Raising INNER above PARENT "
        "reopens the stranded-mutation window the child-process design "
        "exists to close."
    )

    driver = tmp_path / "sghr_guard_mutation_driver.py"
    driver.write_text(_MUTATION_DRIVER, encoding="utf-8")

    before = SERVICE_PATH.read_bytes()
    before_sha = _sha256(before)

    completed = subprocess.run(
        [sys.executable, str(driver), str(Path(__file__).resolve()), str(REPO_ROOT)],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        timeout=PARENT_TIMEOUT,
    )
    assert completed.returncode == 0, (
        "the mutation driver failed:\n" + completed.stdout + completed.stderr
    )

    report = None
    for line in completed.stdout.splitlines():
        if line.startswith(_REPORT_PREFIX):
            report = json.loads(line[len(_REPORT_PREFIX):])
    assert report is not None, (
        "the mutation driver printed no report:\n"
        + completed.stdout
        + completed.stderr
    )

    # --- the counts on both sides --------------------------------
    assert report["clean_violations"] == 0, (
        "the tree file is already RED — fix the seam before using it "
        "as the mutation baseline: "
        + repr(report.get("violation_messages"))
    )
    assert report["mutated_reads"] == report["clean_reads"], (
        f"the mutation changed the read COUNT "
        f"({report['clean_reads']} -> {report['mutated_reads']}) — it "
        f"must only unwrap one read"
    )
    assert report["mutated_violations"] == 1, (
        f"the mutation must produce exactly ONE unwrapped read, got "
        f"{report['mutated_violations']}: "
        + repr(report.get("violation_messages"))
    )

    # --- the guard went RED on the mutated tree ------------------
    assert report["red_returncode"] != 0, (
        "the static guards did NOT go RED on the unwrapped read — "
        "the guard has no teeth:\n" + report["red_output"]
    )
    assert _RED_MARKER in report["red_output"], (
        "the guards failed for the wrong reason:\n" + report["red_output"]
    )

    # --- the tree was restored BYTE-IDENTICALLY -------------------
    assert report["restored_bytes_identical"], (
        "the tree file was not restored byte-identically"
    )
    assert report["restored_sha256"] == report["original_sha256"], (
        "the restored tree file does not hash to its original bytes"
    )
    after = SERVICE_PATH.read_bytes()
    assert after == before, "the tree file changed during the mutation leg"
    assert _sha256(after) == before_sha

    # --- and the guards are GREEN again ---------------------------
    assert report["green_returncode"] == 0, (
        "the static guards did not return to GREEN after the restore:\n"
        + report["green_output"]
    )
