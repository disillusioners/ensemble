"""Unit pins for the maintenance evidence-receipt lint.

WHY THIS FILE EXISTS
---------------------
The lint (``scripts/maintenance/evidence_receipt_lint.py``) is what makes a
maintenance evidence receipt CHECKABLE instead of assertable: a MUTATING leg
that hides the command it ran, or the output the command produced, FAILS.
The lint is only worth its bytes if it actually bites, so this file pins
the FAILING-BEFORE cases (the lint must reject a receipt whose mutating leg
is missing its evidence) NEXT TO the PASSING-AFTER cases (the shipped
template and a read-only leg must pass).  A lint that passes everything is
indistinguishable from no lint at all.

WHAT IS PINNED HERE
-------------------
* FAILING-BEFORE — a MUTATING leg with NO ``command:`` line ⇒ the lint
  FAILS and names that leg;
* FAILING-BEFORE — a MUTATING leg with a command but NO captured output ⇒
  the lint FAILS (the exit line alone is not captured output);
* PASSING-AFTER — the shipped template
  (``agents/maintenancer/evidence-receipt-template.md``) PASSES;
* PASSING-AFTER — a READ-ONLY leg with no command line PASSES (the command
  line is optional for a read-only leg);
* the CLI contract — exit 0 clean, exit 1 on violations, exit 2 on usage
  and IO errors — exercised through the REAL command line (subprocess), not
  only through an import.

THE SCRATCH DISCIPLINE
-----------------------
Every receipt the tests write is a `tmp_path` file — never the live tree,
never a shipped file.  The only file the tests READ out of the tree is the
shipped template, and they read it.
"""

from __future__ import annotations

import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT_PATH = REPO_ROOT / "scripts" / "maintenance" / "evidence_receipt_lint.py"
TEMPLATE_PATH = REPO_ROOT / "agents" / "maintenancer" / "evidence-receipt-template.md"

#: A MUTATING leg that forgot its command line.  The leg captured output
#: and an exit line, so only the command line is missing — the lint must
#: still FAIL it, and must name the leg.
RECEIPT_WITHOUT_COMMAND = """\
===== MUTATING LEG A: apply the journald cap =====
198:SystemMaxUse=1G
exit=0
"""

#: A MUTATING leg that ran a command but captured nothing.  The exit line
#: records how the command ended; it is NOT captured output, so this leg
#: FAILS.
RECEIPT_WITHOUT_OUTPUT = """\
===== MUTATING LEG B: apply the journald cap =====
command: sudo sed -i 's/^#SystemMaxUse=.*/SystemMaxUse=1G/' /etc/systemd/journald.conf
exit=0
"""

#: A READ-ONLY leg with NO command line.  The command line is OPTIONAL for
#: a read-only leg, so this receipt PASSES.
RECEIPT_READ_ONLY_NO_COMMAND = """\
===== READ-ONLY LEG 1: pre-flight read of the journald cap =====
#SystemMaxUse=1G
exit=0
"""

#: Two bad legs in one receipt — the lint must print EVERY violation, each
#: with the name of its leg (a lint that stops at the first violation is
#: a lint that makes the operator fix one thing per run).
RECEIPT_TWO_BAD_LEGS = """\
===== READ-ONLY LEG 1: pre-flight read of the journald cap =====
#SystemMaxUse=1G
===== MUTATING LEG A: apply the journald cap =====
command: sudo sed -i 's/^#SystemMaxUse=.*/SystemMaxUse=1G/' /etc/systemd/journald.conf
exit=0
"""


def _load():
    spec = importlib.util.spec_from_file_location("evidence_receipt_lint_under_test", SCRIPT_PATH)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def lint():
    return _load()


def _write(tmp_path: Path, text: str, name: str = "receipt.txt") -> Path:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return path


def _run_cli(*args: str) -> subprocess.CompletedProcess:
    """Run the lint through its REAL command line."""
    return subprocess.run(
        [sys.executable, str(SCRIPT_PATH), *args],
        capture_output=True,
        text=True,
        timeout=120,
    )


# ---------------------------------------------------------------------------
# FAILING-BEFORE — the lint must bite
# ---------------------------------------------------------------------------


def test_a_mutating_leg_without_a_command_line_fails(lint) -> None:
    """The FAILING-BEFORE case: a MUTATING leg that hid its command line."""
    violations = lint.lint_receipt(RECEIPT_WITHOUT_COMMAND)
    assert violations, "a MUTATING leg with no 'command:' line must FAIL"
    assert any(
        "command:" in v.message for v in violations
    ), f"the violation must name the missing command line: {[v.message for v in violations]}"
    assert any(
        v.label == "MUTATING LEG A: apply the journald cap" for v in violations
    ), f"the violation must name the leg: {[v.label for v in violations]}"


def test_a_mutating_leg_without_captured_output_fails(lint) -> None:
    """The FAILING-BEFORE case: a MUTATING leg that captured nothing.

    The exit line records how the command ENDED; it is not the output the
    command produced, so it cannot stand in for captured output.
    """
    violations = lint.lint_receipt(RECEIPT_WITHOUT_OUTPUT)
    assert violations, "a MUTATING leg with no captured output must FAIL"
    assert any(
        "captured output" in v.message for v in violations
    ), f"the violation must name the missing captured output: {[v.message for v in violations]}"
    assert any(
        v.label == "MUTATING LEG B: apply the journald cap" for v in violations
    ), f"the violation must name the leg: {[v.label for v in violations]}"


def test_the_cli_fails_a_mutating_leg_without_a_command_line(tmp_path) -> None:
    """The same FAILING-BEFORE case, through the real CLI: exit 1."""
    path = _write(tmp_path, RECEIPT_WITHOUT_COMMAND)
    proc = _run_cli(str(path))
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert "MUTATING LEG A: apply the journald cap" in proc.stdout, proc.stdout


def test_the_cli_fails_a_mutating_leg_without_captured_output(tmp_path) -> None:
    """The same FAILING-BEFORE case, through the real CLI: exit 1."""
    path = _write(tmp_path, RECEIPT_WITHOUT_OUTPUT)
    proc = _run_cli(str(path))
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert "MUTATING LEG B: apply the journald cap" in proc.stdout, proc.stdout


# ---------------------------------------------------------------------------
# PASSING-AFTER — the shapes that must NOT be rejected
# ---------------------------------------------------------------------------


def test_a_read_only_leg_without_a_command_line_passes(lint) -> None:
    """PASSING-AFTER: the command line is OPTIONAL for a read-only leg."""
    assert lint.lint_receipt(RECEIPT_READ_ONLY_NO_COMMAND) == []


def test_the_shipped_template_passes(lint) -> None:
    """PASSING-AFTER: the canonical template is itself a clean receipt."""
    assert TEMPLATE_PATH.is_file(), f"the template is missing: {TEMPLATE_PATH}"
    violations = lint.lint_receipt(TEMPLATE_PATH.read_text(encoding="utf-8"))
    assert violations == [], f"the shipped template must pass its own lint: {violations}"


def test_the_shipped_template_passes_through_the_cli() -> None:
    """PASSING-AFTER: the template passes through the real CLI too."""
    proc = _run_cli(str(TEMPLATE_PATH))
    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_the_shipped_template_carries_one_read_only_and_two_mutating_legs(lint) -> None:
    """The template is the canonical shape: one read-only, two mutating."""
    legs, _ = lint.parse_receipt(TEMPLATE_PATH.read_text(encoding="utf-8"))
    kinds = [leg.kind for leg in legs]
    assert kinds.count("READ-ONLY") == 1, kinds
    assert kinds.count("MUTATING") == 2, kinds


def test_the_shipped_template_names_the_derived_summary(lint) -> None:
    """The template's preface states that the summary is DERIVED, not typed."""
    text = TEMPLATE_PATH.read_text(encoding="utf-8")
    assert "scripts/maintenance/evidence_df_summary.py" in text, (
        "the template must name the script that derives the summary numbers"
    )
    assert "DERIVED" in text, "the template must state that the summary is derived"


# ---------------------------------------------------------------------------
# The receipt-level rules
# ---------------------------------------------------------------------------


def test_an_empty_receipt_is_a_violation_not_a_pass(lint) -> None:
    """An empty receipt proves nothing — it FAILS."""
    violations = lint.lint_receipt("")
    assert violations, "an empty receipt must never pass silently"
    assert any("no legs" in v.message for v in violations), [
        v.message for v in violations
    ]


def test_a_receipt_with_prose_but_no_leg_is_a_violation(lint) -> None:
    """Prose without a leg header is not a receipt."""
    violations = lint.lint_receipt("I did the thing and it worked.\n")
    assert violations, "a receipt with no leg header must FAIL"
    assert any("no legs" in v.message for v in violations), [
        v.message for v in violations
    ]


def test_every_violation_is_printed_with_its_leg(lint) -> None:
    """The lint prints EVERY violation — one leg per run is not enough."""
    violations = lint.lint_receipt(RECEIPT_TWO_BAD_LEGS)
    labels = {v.label for v in violations}
    assert "READ-ONLY LEG 1: pre-flight read of the journald cap" in labels, labels
    assert "MUTATING LEG A: apply the journald cap" in labels, labels


def test_a_read_only_leg_without_an_exit_line_fails(lint) -> None:
    """A read-only leg still owes an exit line."""
    violations = lint.lint_receipt(
        "===== READ-ONLY LEG 1: pre-flight read =====\n#SystemMaxUse=1G\n"
    )
    assert violations, "a read-only leg with no exit line must FAIL"
    assert any("exit line" in v.message for v in violations), [
        v.message for v in violations
    ]


def test_a_malformed_leg_header_is_reported_not_absorbed(lint) -> None:
    """A header-shaped line that is not a header is a violation.

    Without this, a typo'd header would MERGE two legs — and a merged leg
    is a leg whose missing command line nobody would ever notice.
    """
    violations = lint.lint_receipt(
        "===== MUTATING LEG A apply the journald cap =====\n"
        "command: sudo true\n"
        "output\n"
        "exit=0\n"
    )
    assert violations, "a malformed leg header must be reported"
    assert any("malformed leg header" in v.message for v in violations), [
        v.message for v in violations
    ]


def test_an_empty_command_line_is_not_captured_output(lint) -> None:
    """A ``command:`` line with NO command on it is a broken command line.

    It is not evidence that the command printed anything, so it cannot
    stand in for captured output either.
    """
    violations = lint.lint_receipt(
        "===== MUTATING LEG A: apply the journald cap =====\ncommand: \nexit=0\n"
    )
    messages = [v.message for v in violations]
    assert any("command:" in m for m in messages), messages
    assert any("captured output" in m for m in messages), messages


def test_the_exit_line_does_not_count_as_captured_output(lint) -> None:
    """The exit line is the command's status, not the command's output."""
    legs, _ = lint.parse_receipt(RECEIPT_WITHOUT_OUTPUT)
    assert legs, "the leg must be recognised"
    assert lint.captured_output(legs[0]) == [], (
        "the exit line must not be counted as captured output"
    )


# ---------------------------------------------------------------------------
# The CLI contract
# ---------------------------------------------------------------------------


def test_a_clean_receipt_exits_zero(tmp_path) -> None:
    """Exit 0 = clean."""
    path = _write(tmp_path, RECEIPT_READ_ONLY_NO_COMMAND)
    proc = _run_cli(str(path))
    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_an_empty_file_exits_one_with_the_no_legs_violation(tmp_path) -> None:
    """An empty receipt is a violation (exit 1), never a silent pass."""
    path = _write(tmp_path, "")
    proc = _run_cli(str(path))
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert "no legs" in proc.stdout, proc.stdout


def test_a_missing_receipt_exits_two(tmp_path) -> None:
    """Exit 2 = usage/IO error (a missing file is NOT a violation)."""
    proc = _run_cli(str(tmp_path / "does-not-exist.txt"))
    assert proc.returncode == 2, proc.stdout + proc.stderr
    assert "ERROR" in proc.stderr, proc.stderr


def test_a_directory_in_place_of_a_receipt_exits_two(tmp_path) -> None:
    """Exit 2 = usage/IO error (a directory is not a receipt)."""
    proc = _run_cli(str(tmp_path))
    assert proc.returncode == 2, proc.stdout + proc.stderr


def test_a_binary_receipt_exits_two(tmp_path) -> None:
    """Exit 2 = usage/IO error (a receipt that is not text is not a receipt)."""
    path = tmp_path / "receipt.bin"
    path.write_bytes(b"\x00\x01\x02\xff\xfe not utf-8 \xc3\x28")
    proc = _run_cli(str(path))
    assert proc.returncode == 2, proc.stdout + proc.stderr
    assert "ERROR" in proc.stderr, proc.stderr


def test_a_missing_argument_exits_two() -> None:
    """Exit 2 = usage error (the receipt path is required)."""
    proc = _run_cli()
    assert proc.returncode == 2, proc.stdout + proc.stderr
