"""The guard-half LOG-ARITY pin — the defect CLASS the R8 INFO call carried.

WHAT THIS FILE PROVES
----------------------
The R8 branch of ``daemon/services/skill_head_selection.py`` logged the
served-head verdict with a format string carrying **TEN** ``%s``
conversions and **NINE** positional arguments:

    logger.info(
        "[SkillHeadSelection] served the ACTIVE head for '%s': "
        "served_id=%s generation=%s -> head_id=%s generation=%s "
        "scope=%s scope_class=%s direction=%s markers=%s/%s",
        name, ..., scope_class, direction, presence[0], presence[1],
    )

Two faults lived in that one call:

* **ARITY** — ten conversions, nine arguments ⇒ ``TypeError: not enough
  arguments for format string`` at emit time;
* **MISALIGNMENT** — even with a tenth argument appended, the
  ``scope=%s`` placeholder would have received ``scope_class``: THE REAL
  SERVING SCOPE WAS NEVER PRINTED.

Why that was NOT a cosmetic defect: the resolver's failure path is
fail-soft.  ``resolve_for_serving`` catches every exception and degrades
to ``reason="resolution_error"`` / ``action=SERVE_SERVED`` — so the
TypeError was swallowed, the resolver STOPPED RESOLVING, and it never
said so.  It was also ORDER-DEPENDENT: the INFO branch only formats
when the module logger is enabled, so the defect appeared only when a
sibling suite had already turned INFO logging on.

This file pins the WHOLE CLASS, in three legs:

1. **AST** — every ``logger.<level>(...)`` call in the NEW guard-half
   files whose first argument is a literal (or a concatenation of
   literals) has EXACTLY as many ``%``-conversions as it has positional
   arguments.  Every violation is reported, not just the first.
2. **BEHAVIOUR** — with INFO logging actually ENABLED, the R8 path
   renders its line AND the resolution is NOT degraded (it never carries
   ``reason="resolution_error"``).
3. **ALIGNMENT** — the serving scope (``project_id``) is the argument
   the ``scope=%s`` placeholder consumes.

The checker is itself pinned: the ``TestTheCheckerItself`` class proves
the counter DETECTS a known violation (both directions), ignores an
escaped ``%%``, reads a literal concatenation and ignores keyword
arguments — so the AST leg cannot pass vacuously.
"""

from __future__ import annotations

import ast
import logging
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import pytest

from daemon.services import skill_head_selection as shs
from daemon.services.skill_head_selection import (
    ACTION_SERVE_HEAD,
    REASON_HEAD_PREFERRED,
    resolve_for_serving,
)

#: The repository root — derived from this file's own path.
REPO_ROOT = Path(__file__).resolve().parents[3]

#: The NEW guard-half files (added by THIS landing unit).  A %-format
#: arity violation in ANY of them is a defect THIS landing introduced,
#: so these are the files the failing pin covers.
NEW_GUARD_HALF_FILES = (
    "daemon/services/skill_head_selection.py",
    "daemon/services/skill_load_head_guard.py",
    "daemon/services/skill_class_registry.py",
)

#: The PRE-EXISTING files this landing MODIFIED.  Their defects are
#: REPORTED (a census), never fixed by this landing — fixing unrelated
#: pre-existing code is not this landing's job.
PRE_EXISTING_GUARD_HALF_FILES = (
    "daemon/services/skill_injection_service.py",
    "daemon/services/skill_clone_service.py",
    "daemon/services/context_messages.py",
    "scripts/maintenance/disk_class_budget.py",
)

#: The logging levels a %-format call may use.
LOG_LEVELS = frozenset(
    {
        "debug",
        "info",
        "warning",
        "warn",
        "error",
        "critical",
        "exception",
        "log",
    }
)

#: ONE %-conversion.  ``%%`` is an ESCAPED percent (NOT a conversion);
#: ``%(name)s`` is a NAMED conversion (one conversion).
_CONVERSION_RE = re.compile(
    r"%(?:%"
    r"|[-+ #0]*(?:\d+|\*)?(?:\.(?:\d+|\*))?"
    r"(?:\([A-Za-z_][A-Za-z0-9_]*\))?"
    r"[hlL]?[diouxXeEfFgGcrsa])"
)

#: The key that PRECEDES a conversion in the format string
#: (``scope=%s`` -> ``scope``).  Used only to name a placeholder.
_PLACEHOLDER_KEY_RE = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)\s*=\s*$")

#: The scope ids the resolver reasons about.
SYS = "71931ae0-0f25-5fbf-853b-2a78cc978d7e"
PROJ = "83da04de-a410-4fb5-9e92-251a99d28a52"

#: The marker of the R8 INFO line (the call this file pins).
R8_LOG_MARKER = "served the ACTIVE head"


# ================================================================
# THE CHECKER
# ================================================================


@dataclass(frozen=True)
class LogCall:
    """One ``logger.<level>(...)`` call, measured."""

    path: str
    lineno: int
    level: str
    conversions: int
    args: int
    fmt: str
    arg_sources: tuple[str, ...]

    @property
    def violation(self) -> bool:
        """True when the conversion count and the argument count differ."""
        return self.conversions != self.args

    def describe(self) -> str:
        return (
            f"{self.path}:{self.lineno} logger.{self.level} "
            f"conversions={self.conversions} args={self.args} "
            f"fmt={self.fmt!r}"
        )


def _literal_str(node: ast.AST) -> Optional[str]:
    """The str value of a literal / literal-concatenation node."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left = _literal_str(node.left)
        right = _literal_str(node.right)
        if left is None or right is None:
            return None
        return left + right
    return None


def _is_logger_obj(node: ast.AST) -> bool:
    """True for ``logger`` and for ``<anything>.logger``."""
    if isinstance(node, ast.Name):
        return node.id == "logger"
    if isinstance(node, ast.Attribute):
        return node.attr == "logger"
    return False


def count_conversions(fmt: str) -> int:
    """Count the %-conversions in a format string.

    ``%%`` is an escaped percent and is NOT a conversion; a literal
    percent that is not followed by a conversion character is not a
    conversion either.
    """
    count = 0
    index = 0
    while index < len(fmt):
        if fmt[index] == "%":
            match = _CONVERSION_RE.match(fmt, index)
            if match:
                if match.group(0) != "%%":
                    count += 1
                index = match.end()
                continue
        index += 1
    return count


def placeholder_keys(fmt: str) -> list[Optional[str]]:
    """The key that precedes each conversion, in order (``None`` if bare)."""
    keys: list[Optional[str]] = []
    index = 0
    while index < len(fmt):
        if fmt[index] == "%":
            match = _CONVERSION_RE.match(fmt, index)
            if match:
                if match.group(0) != "%%":
                    head = fmt[: match.start()]
                    found = _PLACEHOLDER_KEY_RE.search(head)
                    keys.append(found.group(1) if found else None)
                index = match.end()
                continue
        index += 1
    return keys


def _logger_calls(
    source: str, path: str = "<source>"
) -> list[tuple[ast.Call, Optional[str]]]:
    """EVERY ``logger.<level>(...)`` call, with its literal format (or None).

    A call whose first argument is not a literal is still a logger call —
    it is simply not STATICALLY COUNTABLE (an f-string interpolates its
    own values and can never have an argument-count mismatch).
    """
    tree = ast.parse(source, filename=path)
    calls: list[tuple[ast.Call, Optional[str]]] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if not isinstance(func, ast.Attribute):
            continue
        if func.attr not in LOG_LEVELS:
            continue
        if not _is_logger_obj(func.value):
            continue
        if not node.args:
            continue
        calls.append((node, _literal_str(node.args[0])))
    return calls


def scan_source(source: str, path: str = "<source>") -> list[LogCall]:
    """Every MEASURABLE ``logger.<level>(...)`` call in a source string."""
    calls: list[LogCall] = []
    for node, fmt in _logger_calls(source, path):
        if fmt is None:
            # A non-literal first argument (an f-string, a variable) is
            # NOT statically countable — it is reported as skipped, never
            # as a violation.
            continue
        calls.append(
            LogCall(
                path=path,
                lineno=node.lineno,
                level=node.func.attr,
                conversions=count_conversions(fmt),
                args=len(node.args) - 1,
                fmt=fmt,
                arg_sources=tuple(
                    ast.get_source_segment(source, arg) or "?"
                    for arg in node.args[1:]
                ),
            )
        )
    return calls


def scan_file(relative_path: str) -> list[LogCall]:
    """Every measurable ``logger.<level>(...)`` call in a repo file."""
    path = REPO_ROOT / relative_path
    assert path.exists(), f"the guard-half file is missing: {relative_path}"
    return scan_source(path.read_text(encoding="utf-8"), path=relative_path)


def skipped_non_literal_calls(relative_path: str) -> list[str]:
    """The logger calls whose first argument is NOT a literal."""
    path = REPO_ROOT / relative_path
    source = path.read_text(encoding="utf-8")
    skipped: list[str] = []
    for node, fmt in _logger_calls(source, relative_path):
        if fmt is None:
            skipped.append(f"{relative_path}:{node.lineno} logger.{node.func.attr}")
    return skipped


# ================================================================
# LEG 1 — THE AST CENSUS (the NEW files: a violation is OURS)
# ================================================================


class TestLogArityCensus:
    """Every %-format logger call in the NEW guard-half files."""

    def test_no_new_guard_half_file_has_a_conversion_arity_violation(self):
        """The R8 call had ten conversions and nine arguments.

        This leg pins the WHOLE NEW-file set, not just that one call.
        """
        violations: list[str] = []
        measured = 0
        for relative_path in NEW_GUARD_HALF_FILES:
            for call in scan_file(relative_path):
                measured += 1
                if call.violation:
                    violations.append(call.describe())
        assert not violations, (
            "log-format arity violations in the NEW guard-half files "
            f"(measured {measured} literal-format calls):\n  "
            + "\n  ".join(violations)
        )

    def test_the_census_actually_measured_the_new_files(self):
        """The census is not vacuous: it MEASURED the calls it claims to.

        A census that silently stopped walking the files would pass the
        leg above while pinning nothing.
        """
        measured = sum(len(scan_file(p)) for p in NEW_GUARD_HALF_FILES)
        assert measured >= 20, (
            f"the census measured only {measured} literal-format logger "
            "calls across the NEW guard-half files — the walk is broken"
        )

    def test_the_selection_module_still_carries_the_r8_line(self):
        """The R8 line is still there (the census has something to pin)."""
        calls = [
            call
            for call in scan_file("daemon/services/skill_head_selection.py")
            if R8_LOG_MARKER in call.fmt
        ]
        assert len(calls) == 1, (
            "the R8 'served the ACTIVE head' log line must exist exactly "
            f"once; found {len(calls)}"
        )

    def test_the_pre_existing_guard_half_files_have_no_violation(self):
        """The CENSUS over the PRE-EXISTING files (report-only side).

        These files were MODIFIED, not authored, by this landing — a
        violation here is a PRE-EXISTING defect and is REPORTED, never
        silently fixed.  The census makes the report checkable.
        """
        violations: list[str] = []
        for relative_path in PRE_EXISTING_GUARD_HALF_FILES:
            for call in scan_file(relative_path):
                if call.violation:
                    violations.append(call.describe())
        assert not violations, (
            "log-format arity violations in the PRE-EXISTING guard-half "
            "files (REPORT-ONLY — this landing does not fix them):\n  "
            + "\n  ".join(violations)
        )

    def test_every_measurable_logger_call_is_reported(self):
        """Every logger call is ACCOUNTED for — measured or skipped.

        A call whose first argument is a literal is MEASURED; a call
        whose first argument is an f-string is SKIPPED BY CONSTRUCTION
        (an f-string interpolates its own values and cannot have an
        argument-count mismatch).  The two sets must partition the whole
        logger surface of the NEW files — a call in neither set would
        mean the walk dropped it.
        """
        for relative_path in NEW_GUARD_HALF_FILES:
            path = REPO_ROOT / relative_path
            source = path.read_text(encoding="utf-8")
            total = len(_logger_calls(source, relative_path))
            measured = len(scan_file(relative_path))
            skipped = len(skipped_non_literal_calls(relative_path))
            assert measured + skipped == total, (
                f"{relative_path}: {total} logger calls, but "
                f"{measured} measured + {skipped} skipped — the walk "
                "dropped a call"
            )

    def test_the_class_registry_leaf_has_no_logger_surface(self):
        """``skill_class_registry.py`` is a PURE-DATA leaf.

        It holds the skill -> class_key map and never logs.  A logger
        call there would be a NEW surface to pin, so the census states
        the expectation explicitly instead of leaving it implicit.
        """
        calls = scan_file("daemon/services/skill_class_registry.py")
        skipped = skipped_non_literal_calls("daemon/services/skill_class_registry.py")
        assert not calls and not skipped, (
            "the class registry leaf gained a logger call: "
            f"{[c.describe() for c in calls] + skipped}"
        )


# ================================================================
# LEG 2 — THE CHECKER IS NOT VACUOUS
# ================================================================


class TestTheCheckerItself:
    """The counter must DETECT a violation, or leg 1 pins nothing."""

    def test_the_counter_detects_a_known_arity_violation(self):
        calls = scan_source(
            'logger.info("a=%s b=%s", 1)\n',
        )
        assert len(calls) == 1
        assert calls[0].conversions == 2
        assert calls[0].args == 1
        assert calls[0].violation is True

    def test_the_counter_detects_a_surplus_argument(self):
        calls = scan_source('logger.warning("a=%s", 1, 2)\n')
        assert calls[0].conversions == 1
        assert calls[0].args == 2
        assert calls[0].violation is True

    def test_the_counter_ignores_an_escaped_percent(self):
        calls = scan_source('logger.info("100%% done %s", 1)\n')
        assert calls[0].conversions == 1
        assert calls[0].args == 1
        assert calls[0].violation is False

    def test_the_counter_ignores_a_percent_that_is_not_a_conversion(self):
        """A percent NOT followed by a conversion character is literal.

        NOTE: ``"100% done"`` IS a conversion in Python (``% d`` — the
        space flag plus the ``d`` conversion), so the counter counts it
        as ONE.  A percent followed by a non-conversion character is the
        genuinely literal case.
        """
        calls = scan_source('logger.info("progress: 100%!", 1)\n')
        assert calls[0].conversions == 0
        assert calls[0].args == 1
        assert calls[0].violation is True

    def test_the_counter_counts_a_space_flag_conversion(self):
        """``"% d"`` is a real conversion — the counter must count it."""
        calls = scan_source('logger.info("100% done", 1)\n')
        assert calls[0].conversions == 1
        assert calls[0].args == 1
        assert calls[0].violation is False

    def test_the_counter_reads_a_literal_concatenation(self):
        calls = scan_source(
            'logger.info(\n'
            '    "head for \'%s\': "\n'
            '    "served_id=%s generation=%s",\n'
            '    name, sid, gen,\n'
            ')\n'
        )
        assert len(calls) == 1
        assert calls[0].conversions == 3
        assert calls[0].args == 3
        assert calls[0].violation is False

    def test_the_counter_ignores_keyword_arguments(self):
        """``extra=`` / ``exc_info=`` never consume a conversion."""
        calls = scan_source(
            'logger.warning("name=%s", name, extra={"event": "x"})\n'
        )
        assert calls[0].conversions == 1
        assert calls[0].args == 1
        assert calls[0].violation is False

    def test_the_placeholder_keys_name_the_conversions_in_order(self):
        """The key before each conversion names it (a bare one is None)."""
        keys = placeholder_keys("scope=%s scope_class=%s markers=%s/%s")
        assert keys == ["scope", "scope_class", "markers", None]
        assert placeholder_keys("a=%s b=%d") == ["a", "b"]
        assert placeholder_keys("plain %s") == [None]


# ================================================================
# LEG 3 — THE BEHAVIOURAL PIN (the R8 path with INFO ENABLED)
# ================================================================


@dataclass
class Row:
    """A duck-typed skill row (the resolver never needs the ORM)."""

    id: str
    name: str
    project_id: Optional[str]
    generation: int
    status: str
    is_active: bool = True
    content: str = ""
    ab_test_group: str = ""
    created_at: str = "2026-01-01T00:00:00+00:00"


@pytest.fixture(autouse=True)
def _reset_counters():
    shs.reset_totals()
    yield
    shs.reset_totals()


@pytest.fixture
def info_logging_enabled():
    """Turn INFO logging ON for the resolver module — and restore it.

    The defect was ORDER-DEPENDENT precisely because the INFO branch
    only formats when the module logger is enabled.  This fixture makes
    the pin deterministic: it does not depend on a sibling suite having
    run first.
    """
    logger = logging.getLogger("daemon.services.skill_head_selection")
    original = logger.level
    logger.setLevel(logging.INFO)
    try:
        yield logger
    finally:
        logger.setLevel(original)


def _r8_rows() -> tuple[Row, Row]:
    """The R8 shape: a served arm BEHIND the ACTIVE head."""
    arm = Row(
        "cccc3333",
        "lane-disk-sweep",
        PROJ,
        0,
        "ab_testing",
        content="arm",
        ab_test_group="grp1",
    )
    head = Row(
        "2f735f66",
        "lane-disk-sweep",
        SYS,
        10,
        "active",
        content="head",
    )
    return arm, head


class TestTheR8InfoPath:
    """The R8 INFO line renders AND the resolution is NOT degraded."""

    def test_the_r8_path_is_not_degraded_when_info_logging_is_on(
        self, caplog, info_logging_enabled
    ):
        """The pin that fails when the one-argument fix is reverted.

        With the defect, the INFO call raises ``TypeError: not enough
        arguments for format string``; the fail-soft seam swallows it and
        the resolution degrades to ``reason="resolution_error"`` /
        ``action=SERVE_SERVED`` — the resolver silently stops resolving.
        """
        caplog.set_level(logging.INFO)
        arm, head = _r8_rows()

        resolution = resolve_for_serving(
            "lane-disk-sweep", PROJ, rows=[arm, head], served=arm
        )

        assert resolution.reason != "resolution_error", (
            "the R8 resolution was DEGRADED to reason=resolution_error — "
            "the INFO log call raised and the fail-soft seam swallowed it"
        )
        assert resolution.reason == REASON_HEAD_PREFERRED
        assert resolution.action == ACTION_SERVE_HEAD
        assert resolution.row is head

    def test_the_r8_line_actually_renders(self, caplog, info_logging_enabled):
        """The line is EMITTED and RENDERED (not merely queued)."""
        caplog.set_level(logging.INFO)
        arm, head = _r8_rows()

        resolve_for_serving(
            "lane-disk-sweep", PROJ, rows=[arm, head], served=arm
        )

        rendered = caplog.text
        assert R8_LOG_MARKER in rendered, (
            "the R8 INFO line did not render — the %-format call raised "
            "at emit time"
        )

    def test_the_r8_line_prints_the_serving_scope(self, caplog, info_logging_enabled):
        """The rendered line carries the SERVING SCOPE.

        This is the MISALIGNMENT leg: with the arguments shifted, the
        ``scope=%s`` placeholder consumed ``scope_class`` and the real
        serving scope was never printed.
        """
        caplog.set_level(logging.INFO)
        arm, head = _r8_rows()

        resolve_for_serving(
            "lane-disk-sweep", PROJ, rows=[arm, head], served=arm
        )

        rendered = caplog.text
        assert f"scope={PROJ}" in rendered, (
            "the R8 line did not print the serving scope "
            f"({PROJ}) — the placeholder consumed another value"
        )

    def test_the_serving_scope_is_the_sixth_positional_argument(self):
        """The STRUCTURAL alignment pin.

        The ``scope=%s`` placeholder must consume the ``project_id``
        argument — the serving scope — and NOT ``scope_class``.
        """
        relative_path = "daemon/services/skill_head_selection.py"
        path = REPO_ROOT / relative_path
        source = path.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=relative_path)

        found = None
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            if not isinstance(func, ast.Attribute):
                continue
            if func.attr not in LOG_LEVELS:
                continue
            if not _is_logger_obj(func.value):
                continue
            if not node.args:
                continue
            fmt = _literal_str(node.args[0])
            if fmt is None or R8_LOG_MARKER not in fmt:
                continue
            found = (node, fmt, source)
        assert found is not None, "the R8 log call was not found"

        node, fmt, source = found
        keys = placeholder_keys(fmt)
        assert "scope" in keys, f"the R8 format string has no scope= key: {fmt!r}"
        scope_index = keys.index("scope")

        arg_sources = [
            ast.get_source_segment(source, arg) or "?" for arg in node.args[1:]
        ]
        assert scope_index < len(arg_sources), (
            "the R8 call has fewer arguments than its placeholders"
        )
        assert arg_sources[scope_index] == "project_id", (
            "the scope=%s placeholder consumes "
            f"{arg_sources[scope_index]!r}, not the serving scope "
            "('project_id') — the arguments are misaligned"
        )

    def test_the_r8_conversion_and_argument_counts_agree(self):
        """The counts agree — the arity leg on the very call that broke."""
        calls = [
            call
            for call in scan_file("daemon/services/skill_head_selection.py")
            if R8_LOG_MARKER in call.fmt
        ]
        assert len(calls) == 1
        call = calls[0]
        assert call.conversions == 10, (
            f"the R8 format string has {call.conversions} conversions; the "
            "pin expects the ten it always had"
        )
        assert call.args == 10, (
            f"the R8 call passes {call.args} arguments for ten "
            "conversions — the one-argument fix is missing"
        )
        assert call.violation is False
