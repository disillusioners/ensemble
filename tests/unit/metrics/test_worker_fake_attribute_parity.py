"""THE SEAM-PARITY PIN — a test-side Worker stand-in may not OUT-DEFINE production.

THE DEFECT THIS FILE PINS
=========================
``daemon/services/worker_pool.py`` defines ``class TaskHeartbeat`` with
``self._current_task_id``. The production ``class Worker(threading.Thread)``
does NOT define that attribute at all — the BINDING lives on the
worker's HEARTBEAT (``worker._heartbeat._current_task_id``).

A TEST-SIDE DOUBLE USED TO CARRY IT DIRECTLY. The old ``_FakeWorker``
defined ``self._current_task_id`` ON THE WORKER. The double made the seam
LOOK wired — the family tests asserted a busy count and got the number
they planted — while the PRODUCTION Worker had no such attribute and the
readers (``w2._busy_count`` and ``instance_read``) read it off the Worker
with a defaulting ``getattr``. The gauge was structurally 0 in every
environment, and NOTHING PINNED IT. That is how the defect survived
roughly six releases.

``tests/unit/metrics/test_metrics_family_w2.py`` now RECONCILES its
``_FakeWorker`` to the production shape (it carries a ``_heartbeat``
whose ``_current_task_id`` is the binding). This pin is what keeps that
reconciliation honest — and what catches the NEXT double that hides the
same way.

THE PIN
=======
Every attribute a test-side Worker STAND-IN defines must ALSO EXIST on
the production ``Worker`` class. A double may not carry an attribute the
real class lacks: that attribute is a PROMISE about production that
production does not keep, and the promise is exactly what let the seam
rot unnoticed.

FAIL CLOSED, AND DISCOVER THE FAMILY
====================================
The discovery is AST-based and NAME-driven, so the NEXT fake cannot hide
the same way:

* every ``tests/**/*.py`` is walked (the test modules are NOT imported —
  importing 2 600 test modules would drag in pytest fixtures, DB mocks
  and side effects); two cheap TEXT pre-filters run before the AST parse
  — a file whose text never contains "worker" cannot hold a Worker
  stand-in (a name that tokenizes to "worker" must contain that
  substring), and a file in which no class STATEMENT carries a Worker
  stand-in name cannot hold one either — so only the files that could
  hold a stand-in are parsed, and a parse hole in one of those is
  reported loudly;
* a ClassDef is a Worker stand-in when its name carries a stand-in
  marker (``fake|mock|stub|dummy|double|spy``) DIRECTLY NEXT to the
  ``worker`` token, or when the class is named exactly ``Worker``;
* names containing ``pool`` are EXCLUDED — a POOL double's attributes
  are POOL attributes, not worker attributes (``_FakeWorkerPool`` is a
  different subject);
* pytest test classes (names starting with ``Test``) are excluded.

The production side is parsed from
``daemon/services/worker_pool.py``: the ``Worker`` class's attribute set
is the ``self.<name>`` assignments in ANY of its methods, plus the
annotated assignments in ``__init__``.

NOT VACUOUS
===========
A discovery that finds NOTHING must FAIL LOUD: an empty discovery would
otherwise make the pin pass silently — the exact failure mode this file
exists to prevent. The production class must also be located with a
non-empty attribute set.

Fence discipline: in-process only — no daemon boot, no DB, no network.
"""

from __future__ import annotations

import ast
import re
import warnings
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

#: The repo root (this file lives at ``tests/unit/metrics/<name>.py``).
REPO_ROOT = Path(__file__).resolve().parents[3]

#: The test tree the discovery walks.
TESTS_ROOT = REPO_ROOT / "tests"

#: The production source that defines the real ``Worker`` class.
PRODUCTION_SOURCE = REPO_ROOT / "daemon" / "services" / "worker_pool.py"

#: The production class the parity is measured against.
PRODUCTION_CLASS = "Worker"

#: The stand-in markers the discovery recognises.
STAND_IN_MARKERS = frozenset({"fake", "mock", "stub", "dummy", "double", "spy"})

#: A class statement spells its name out — used by the cheap pre-filter.
_CLASS_STATEMENT_RE = re.compile(r"^[ \t]*class[ \t]+([A-Za-z_]\w*)", re.MULTILINE)


@dataclass(frozen=True)
class _StandIn:
    """A discovered test-side Worker stand-in."""

    path: str
    lineno: int
    name: str
    #: ``attribute name -> the line of the defining assignment``.
    attributes: dict[str, int] = field(default_factory=dict)

    def describe(self) -> str:
        where = f"{self.path}:{self.lineno}"
        return f"{self.name} ({where})"


def _class_tokens(name: str) -> list[str]:
    """Split a class name into its tokens (``_FakeWorker`` -> Fake, Worker)."""
    return re.findall(r"[A-Z]+(?![a-z])|[A-Z][a-z0-9]*|[a-z0-9]+", name)


def _is_worker_stand_in(name: str) -> bool:
    """Whether a class name denotes a stand-in for the production Worker."""
    # pytest test classes are not stand-ins.
    if name.startswith("Test"):
        return False
    # A POOL double's attributes are POOL attributes — a different subject.
    if "pool" in name.lower():
        return False
    tokens = _class_tokens(name)
    lowered = [token.lower() for token in tokens]
    if "worker" not in lowered:
        return False
    index = lowered.index("worker")
    neighbours: list[str] = []
    if index > 0:
        neighbours.append(lowered[index - 1])
    if index + 1 < len(lowered):
        neighbours.append(lowered[index + 1])
    # Rule A — a stand-in marker directly next to the "worker" token
    # (``_FakeWorker``, ``WorkerDouble``, ``MockWorker``).
    if any(neighbour in STAND_IN_MARKERS for neighbour in neighbours):
        return True
    # Rule B — the class is named exactly ``Worker`` (a marker-free
    # stand-in must not be able to hide either).
    return len(tokens) == 1 and tokens[0] == PRODUCTION_CLASS


def _iter_targets(target: ast.AST):
    """Flatten tuple/list assignment targets."""
    if isinstance(target, (ast.Tuple, ast.List)):
        for element in target.elts:
            yield from _iter_targets(element)
    else:
        yield target


def _self_attributes_assigned(node: ast.AST) -> list[str]:
    """The ``self.<name>`` attributes a statement assigns."""
    if isinstance(node, ast.Assign):
        targets: list[ast.AST] = list(node.targets)
    elif isinstance(node, ast.AnnAssign):
        # Covers BOTH ``self.x: T = v`` and the bare ``self.x: T``.
        targets = [node.target]
    else:
        return []
    names: list[str] = []
    for target in targets:
        for sub in _iter_targets(target):
            if (
                isinstance(sub, ast.Attribute)
                and isinstance(sub.value, ast.Name)
                and sub.value.id == "self"
            ):
                names.append(sub.attr)
    return names


def _class_attributes(class_node: ast.ClassDef) -> dict[str, int]:
    """``attribute name -> the line of its defining assignment``."""
    attributes: dict[str, int] = {}
    for statement in ast.walk(class_node):
        for name in _self_attributes_assigned(statement):
            attributes.setdefault(name, statement.lineno)
    return attributes


@lru_cache(maxsize=1)
def _production_worker_attributes() -> dict[str, int]:
    """The production ``Worker`` class's attribute set (name -> line)."""
    if not PRODUCTION_SOURCE.is_file():
        return {}
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        tree = ast.parse(PRODUCTION_SOURCE.read_text(encoding="utf-8", errors="replace"))
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef) and node.name == PRODUCTION_CLASS:
            return _class_attributes(node)
    return {}


@lru_cache(maxsize=1)
def _discovery() -> tuple[tuple[_StandIn, ...], tuple[str, ...]]:
    """Walk the test tree for Worker stand-ins.

    Returns ``(stand_ins, unparseable_files)``.
    """
    stand_ins: list[_StandIn] = []
    unparseable: list[str] = []
    if not TESTS_ROOT.is_dir():
        return (), (f"{TESTS_ROOT} does not exist",)
    for path in sorted(TESTS_ROOT.rglob("*.py")):
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                source = path.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            unparseable.append(f"{path}: {exc}")
            continue
        # PRE-FILTER (safe, and load-bearing for the 30 s per-test budget):
        # two cheap text filters run BEFORE the AST parse.
        #
        # (1) a class name that tokenizes to include "worker" MUST contain
        #     the substring "worker" case-insensitively, so a file without
        #     that substring cannot hold a Worker stand-in;
        # (2) every class statement in a file spells its name out
        #     (``class <Name>``), so a file in which NO class statement
        #     carries a Worker stand-in name cannot hold one either.
        #
        # Together they cut the AST parse from ~2 700 files to a handful,
        # and they cannot hide a stand-in: the name predicate is a pure
        # function of the class name, and both filters are conservative
        # over-approximations of it. A file that COULD hold a stand-in is
        # always parsed, and a parse hole in such a file is reported
        # loudly below.
        if "worker" not in source.lower():
            continue
        if not any(
            _is_worker_stand_in(name) for name in _CLASS_STATEMENT_RE.findall(source)
        ):
            continue
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                tree = ast.parse(source)
        except (SyntaxError, ValueError) as exc:
            unparseable.append(f"{path}: {exc}")
            continue
        for node in ast.walk(tree):
            if not isinstance(node, ast.ClassDef):
                continue
            if not _is_worker_stand_in(node.name):
                continue
            try:
                relative = str(path.relative_to(REPO_ROOT))
            except ValueError:  # pragma: no cover — the path is under REPO_ROOT
                relative = str(path)
            stand_ins.append(
                _StandIn(
                    path=relative,
                    lineno=node.lineno,
                    name=node.name,
                    attributes=_class_attributes(node),
                )
            )
    return tuple(stand_ins), tuple(unparseable)


def test_the_production_worker_class_is_located_with_attributes() -> None:
    """The production side of the pin is real, not an empty set."""
    production = _production_worker_attributes()
    assert production, (
        f"the production class {PRODUCTION_CLASS} was not located in "
        f"{PRODUCTION_SOURCE} — the parity pin would compare against "
        "NOTHING and pass vacuously"
    )
    assert PRODUCTION_SOURCE.is_file(), (
        f"the production source {PRODUCTION_SOURCE} is missing"
    )


def test_the_discovery_finds_worker_stand_ins() -> None:
    """The discovery is NOT vacuous — it finds the stand-in family."""
    stand_ins, unparseable = _discovery()
    assert not unparseable, (
        "test files could not be parsed — the discovery has a hole:\n"
        + "\n".join(unparseable)
    )
    assert stand_ins, (
        "the discovery found NO Worker stand-ins — the parity pin would "
        "compare against NOTHING and pass vacuously. If the stand-ins were "
        "renamed, the NAME RULES in this file must be widened, not the "
        "assertion weakened."
    )
    assert any(stand_in.attributes for stand_in in stand_ins), (
        "the discovery found Worker stand-ins but none of them defines a "
        "single attribute — the parity comparison would be vacuous"
    )


def test_no_worker_stand_in_out_defines_the_production_worker() -> None:
    """THE PIN — every stand-in attribute must exist on the real Worker."""
    production = _production_worker_attributes()
    assert production, (
        f"the production class {PRODUCTION_CLASS} was not located in "
        f"{PRODUCTION_SOURCE}"
    )
    stand_ins, unparseable = _discovery()
    assert not unparseable, (
        "test files could not be parsed — the discovery has a hole:\n"
        + "\n".join(unparseable)
    )
    assert stand_ins, (
        "the discovery found NO Worker stand-ins — the parity pin would "
        "pass vacuously"
    )

    violations: list[str] = []
    for stand_in in stand_ins:
        for attribute, lineno in sorted(stand_in.attributes.items()):
            if attribute in production:
                continue
            violations.append(
                f"{stand_in.path}:{lineno}: the Worker stand-in "
                f"{stand_in.name} defines self.{attribute}, but the "
                f"production {PRODUCTION_CLASS} class "
                f"({PRODUCTION_SOURCE}) has no such attribute"
            )

    assert not violations, (
        "a test-side Worker stand-in OUT-DEFINES the production Worker "
        "class — the double promises an attribute production does not "
        "have, which is how the busy seam rotted unnoticed:\n"
        + "\n".join(violations)
    )
