#!/usr/bin/env python3
"""Evidence-receipt lint — a MUTATING leg that hides its command line FAILS.

WHY THIS MODULE EXISTS
----------------------
A maintenance evidence receipt is the ONLY artefact that says what a repair
actually DID: it is a sequence of legs, and each leg carries what the
operator saw when they ran the leg.  A receipt that records a MUTATING leg
without the command line (or without the output the command produced) is a
receipt that asserts a change without showing how the change was made — the
failure mode this lint exists to make IMPOSSIBLE to publish.

THE RECEIPT SHAPE (the canonical shape lives in
``agents/maintenancer/evidence-receipt-template.md``)
-----------------------------------------------------
A receipt is a SEQUENCE OF LEGS.  Each leg is opened by a header line of
EXACTLY this form::

    ===== READ-ONLY LEG <n>: <name> =====
    ===== MUTATING LEG <X>: <name> =====

* A **READ-ONLY** leg carries the captured output and an exit line.  Its
  command line is OPTIONAL — a read that names its own command is welcome,
  a read that does not is still valid.
* A **MUTATING** leg carries, IN ORDER: the ``command: <the exact command
  line>`` line, the captured stdout/stderr, and the exit line
  (``exit=<int>`` or ``<cmd> exit=<int>``).

WHAT THIS LINT ENFORCES
-----------------------
For every MUTATING leg:

1. a line matching ``^command: \\S`` — the exact command line;
2. at least one CAPTURED-OUTPUT line — a non-blank line that is neither the
   header, nor the ``command:`` line, nor the exit line;
3. an exit line — ``exit=<int>`` or ``<cmd> exit=<int>``.

For every READ-ONLY leg: the captured output and an exit line.

EXIT CODES
----------
``0`` = clean · ``1`` = at least one violation (EVERY violation is printed,
each with the name of the leg it belongs to) · ``2`` = usage or IO error
(missing argument, unreadable receipt, a directory in place of a file).

THE EMPTY RECEIPT IS A VIOLATION, NOT A PASS
---------------------------------------------
A receipt with no legs proves nothing, so it is a violation — never a
silent pass.  An empty file is the degenerate case of the same rule.

TWO DELIBERATE TIGHTENINGS (both documented, both deliberate)
--------------------------------------------------------------
* The EXIT LINE does not count as captured output.  The exit line records
  the command's status; the captured output records what the command
  PRINTED.  Counting the exit line as output would let a leg that captured
  nothing at all pass the "did it capture output" check — and a mutating
  leg that captured nothing is exactly the leg this lint must reject.
* A line that LOOKS like a leg header but is not exactly one (a missing
  colon, a stray indent, a missing space) is reported as a violation
  instead of being absorbed into the previous leg's body.  Without this a
  typo'd header would silently MERGE two legs — and a merged leg is a leg
  whose missing command line nobody would ever notice.

Stdlib only — no dependency beyond the standard library.

THE SUMMARY BLOCK
-----------------
``scripts/maintenance/evidence_df_summary.py`` (a sibling module) derives
the summary numbers from the legs; they are never retyped by hand.  A
summary block appended below the last leg is NOT captured output: a line
that is a SUMMARY marker (``SUMMARY``, ``## Summary``, ``SUMMARY:`` …)
starts a section whose lines are excluded from the captured-output count,
so an appended summary can never MASK a leg that captured nothing.  When
no marker is present the summary lines are counted as the last leg's tail,
which is the conservative reading.
"""

from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Sequence

#: Exit codes.  ``0`` clean, ``1`` violations, ``2`` usage/IO error.
EXIT_OK = 0
EXIT_VIOLATION = 1
EXIT_USAGE = 2

#: The leg header — EXACTLY of this form and nothing else.
HEADER_RE = re.compile(
    r"^===== (READ-ONLY|MUTATING) LEG ([A-Za-z0-9]+): (.+) =====\s*$"
)

#: A line that LOOKS like a leg header but is not one (see the module
#: docstring).  The leg id must be alphanumeric, so the ``<n>`` / ``<X>``
#: placeholders that the template's own documentation uses are NOT flagged.
NEAR_MISS_HEADER_RE = re.compile(
    r"^\s*=====\s*(?:READ-ONLY|MUTATING)\s+LEG\s+[A-Za-z0-9]+\b"
)

#: The command line of a leg — ``command:`` then a non-blank value.
COMMAND_RE = re.compile(r"^command: \S")

#: A ``command:`` line with NO command on it — a broken command line.
EMPTY_COMMAND_RE = re.compile(r"^command:\s*$")

#: An exit line — ``exit=<int>`` or ``<cmd> exit=<int>``.
EXIT_RE = re.compile(r"^(?:.*\s)?exit=(-?\d+)\s*$")

#: The start of an appended summary block (excluded from captured output).
SUMMARY_RE = re.compile(r"^\s*(?:#{1,6}\s*)?SUMMARY\s*[:=-]*\s*$", re.IGNORECASE)

#: The label used when a violation belongs to the receipt as a whole.
RECEIPT_LABEL = "<receipt>"


@dataclass(frozen=True)
class Leg:
    """One leg of a receipt."""

    kind: str  # "READ-ONLY" or "MUTATING"
    leg_id: str  # the <n> / <X> token of the header
    name: str  # the <name> of the header
    header: str  # the header line, verbatim
    body: tuple[str, ...]  # the lines below the header

    @property
    def label(self) -> str:
        """The leg's name, as a violation names it."""
        return f"{self.kind} LEG {self.leg_id}: {self.name}"


@dataclass(frozen=True)
class Violation:
    """One thing the receipt gets wrong."""

    label: str  # the leg's name, or RECEIPT_LABEL
    message: str

    def render(self) -> str:
        return f"  - [{self.label}] {self.message}"


def _is_exit_line(line: str) -> bool:
    """True when ``line`` is an exit line.

    A ``command:`` line is NEVER an exit line: the command line records
    what was run, the exit line records how it ended, and the receipt
    carries both as separate facts.
    """
    if line.startswith("command:"):
        return False
    return EXIT_RE.match(line) is not None


def _is_summary_line(line: str) -> bool:
    """True when ``line`` starts an appended summary block."""
    return SUMMARY_RE.match(line) is not None


def _label(kind: str | None, leg_id: str | None, name: str | None) -> str:
    if kind is None:
        return RECEIPT_LABEL
    return f"{kind} LEG {leg_id or ''}: {name or ''}"


def parse_receipt(text: str) -> tuple[list[Leg], list[Violation]]:
    """Split ``text`` into legs on the header regex.

    Returns the legs AND the violations found while splitting (a header
    that looks like a leg header but is not one).  Text BEFORE the first
    header is the receipt's preamble — it belongs to no leg.
    """
    legs: list[Leg] = []
    violations: list[Violation] = []
    current_kind: str | None = None
    current_id: str | None = None
    current_name: str | None = None
    current_header: str | None = None
    body: list[str] = []

    def close_leg() -> None:
        nonlocal current_kind, current_id, current_name, current_header, body
        if current_kind is not None:
            legs.append(
                Leg(
                    kind=current_kind,
                    leg_id=current_id or "",
                    name=current_name or "",
                    header=current_header or "",
                    body=tuple(body),
                )
            )
        current_kind = current_id = current_name = current_header = None
        body = []

    for raw in text.splitlines():
        header = HEADER_RE.match(raw)
        if header is not None:
            close_leg()
            current_kind = header.group(1)
            current_id = header.group(2)
            current_name = header.group(3)
            current_header = raw
            body = []
            continue
        if NEAR_MISS_HEADER_RE.match(raw):
            violations.append(
                Violation(
                    RECEIPT_LABEL if current_kind is None else _label(current_kind, current_id, current_name),
                    (
                        "malformed leg header — expected exactly "
                        "'===== READ-ONLY LEG <n>: <name> =====' or "
                        "'===== MUTATING LEG <X>: <name> ====='"
                    ),
                )
            )
            # Not counted as captured output: a header-shaped line is never
            # evidence that the command printed something.
            continue
        if current_kind is None:
            # Preamble (before the first leg) — belongs to no leg.
            continue
        body.append(raw)
    close_leg()
    return legs, violations


def captured_output(leg: Leg) -> list[str]:
    """The lines of ``leg`` that count as captured stdout/stderr.

    A captured-output line is a non-blank line that is neither the header,
    nor the ``command:`` line, nor the exit line, nor part of an appended
    summary block.
    """
    out: list[str] = []
    for line in leg.body:
        if not line.strip():
            continue
        if COMMAND_RE.match(line):
            continue
        if EMPTY_COMMAND_RE.match(line):
            # A 'command:' line with NO command on it is a broken command
            # line, not captured output — it never counts as evidence that
            # the command printed something.
            continue
        if _is_exit_line(line):
            continue
        if _is_summary_line(line):
            # Everything from the summary marker down is the summary
            # block, not the leg's captured output.
            break
        out.append(line)
    return out


def lint_leg(leg: Leg) -> list[Violation]:
    """The violations of ONE leg."""
    violations: list[Violation] = []
    if leg.kind == "MUTATING" and not any(
        COMMAND_RE.match(line) for line in leg.body
    ):
        violations.append(
            Violation(
                leg.label,
                "missing the 'command:' line — a MUTATING leg MUST carry the "
                "exact command line it ran",
            )
        )
    if not captured_output(leg):
        violations.append(
            Violation(
                leg.label,
                "no captured output — the leg captured no stdout/stderr "
                "(the captured output is what makes the leg evidence)",
            )
        )
    if not any(_is_exit_line(line) for line in leg.body):
        violations.append(
            Violation(
                leg.label,
                "missing the exit line — expected 'exit=<int>' or "
                "'<cmd> exit=<int>'",
            )
        )
    return violations


def _lint_legs(
    legs: Sequence[Leg], violations: list[Violation]
) -> list[Violation]:
    """The receipt-level violation (no legs) plus every leg's violations."""
    if not legs:
        violations.append(
            Violation(
                RECEIPT_LABEL,
                "no legs found — an empty receipt is a violation: it proves "
                "nothing (a receipt needs at least one leg header)",
            )
        )
    for leg in legs:
        violations.extend(lint_leg(leg))
    return violations


def lint_receipt(text: str) -> list[Violation]:
    """Every violation of the receipt carried by ``text``."""
    legs, violations = parse_receipt(text)
    return _lint_legs(legs, violations)


def lint_path(path: Path) -> tuple[list[Leg], list[Violation]]:
    """The legs and the violations of the receipt at ``path``."""
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise _Unreadable(f"cannot read receipt '{path}': {exc}") from exc
    legs, violations = parse_receipt(text)
    return legs, _lint_legs(legs, violations)


class _Unreadable(Exception):
    """The receipt could not be read — a usage/IO error, not a violation."""


def render_report(path: Path, legs: Sequence[Leg], violations: Sequence[Violation]) -> str:
    """The human-readable report."""
    if not violations:
        return (
            f"evidence-receipt-lint: OK — {len(legs)} leg(s), 0 violation(s): {path}"
        )
    lines = [
        f"evidence-receipt-lint: {len(violations)} violation(s) in {path}",
    ]
    lines.extend(v.render() for v in violations)
    return "\n".join(lines)


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="evidence_receipt_lint.py",
        description=(
            "Lint a maintenance evidence receipt. A MUTATING leg MUST carry "
            "the exact command line it ran, the captured stdout/stderr and "
            "an exit line; a READ-ONLY leg must carry the captured output "
            "and an exit line (its command line is optional). A receipt with "
            "no legs is a violation."
        ),
        epilog=(
            "exit codes: 0 = clean · 1 = violations (every violation is "
            "printed with its leg) · 2 = usage/IO error"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "receipt",
        help="path to the evidence receipt to lint (required)",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    path = Path(args.receipt)
    try:
        legs, violations = lint_path(path)
    except _Unreadable as exc:
        print(f"evidence-receipt-lint: ERROR: {exc}", file=sys.stderr)
        return EXIT_USAGE
    print(render_report(path, legs, violations))
    return EXIT_VIOLATION if violations else EXIT_OK


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
