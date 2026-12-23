# ENSEMBLE-32: platform-fixture rationale — see docs/runbooks/ram-guard-and-unit-bounds.md "Test-platform census"
"""THE F1 GRAMMAR FUZZ — five corpora, five numbers.

* the **SHAPE SET** — the ENUMERATED attached-value flag set (from the
  guard's own tables) x the payload shapes the detectors' own recursion
  helpers model, each with its SPACE-SEPARATED twin.  **The miss count
  must be 0**: an attached form that is not refused exactly like its
  twin is a hole.
* the **FAMILY SET** — the payload-carrying runners (``su`` / ``runuser``)
  and the operand-prefix wrapper (``flock``), each with its twin.
  **The miss count must be 0**.
* the **ITERATION-005 CLASSES** — the classes the approver named: the
  candidate chase through the runners and the lock file, the long-flag
  twins, the runners' bare USER word and the lock file's ``-c`` command
  string.  **Each must be refused** by its detector.
* the **REPO CORPUS** — the commands this repository's own test packs
  wrap in ``timeout N``.  They are real, legitimate commands: the
  tripwire must refuse none of them.
* the **NAMED NON-ROOT CONTROLS** — the targeted / non-mint commands the
  tripwire must never refuse.

The fuzz is a CORPUS, not a sample: every row is measured and every
refusal is counted.  A false refusal in the repo corpus is a signal in
its own right — the repository's own commands must not trip the guard.

**THE CORPORA ARE COMMITTED** (``tests/unit/services/
ram_guard_payload_grammar_corpus.py``): the 46 named controls, the 82
family rows and the iteration-005 classes live in-repo, so every number
below is re-derivable from the repository itself.
"""

from __future__ import annotations

import re

import pytest

from daemon.services.ram_guard.spawn import (
    TRIPWIRE_OPERAND_PREFIX_WRAPPERS,
    TRIPWIRE_TRANSPARENT_TOKENS,
    WRAPPER_VALUE_FLAGS,
    command_is_root_fs_scan,
    command_mints_unit,
)
from tests.unit.services.ram_guard_payload_grammar_corpus import (
    ITERATION_005_CLASSES,
    NAMED_CONTROLS,
    OPERAND_SAMPLE,
    PAYLOAD_SHAPES,
    SAMPLE_VALUE,
    SCRIPTS,
    family_rows,
)

#: The repo's own pack commands — the ``timeout N <command>`` shape.
PACK_GLOBS = ("test/packs/*.sh", "tests/packs/*.sh")
TIMEOUT_RE = re.compile(r"\btimeout\s+\d+[smhd]?\s+(.+?)\s*$")


def attached_forms() -> list:
    """``(wrapper, flag, attached form, spaced twin)`` — FROM THE SOURCE."""
    forms = []
    for wrapper, flag in enumerated_value_flags():
        if flag.startswith("--"):
            attached = "%s %s=%s" % (wrapper, flag, SAMPLE_VALUE)
        else:
            attached = "%s %s%s" % (wrapper, flag, SAMPLE_VALUE)
        spaced = "%s %s %s" % (wrapper, flag, SAMPLE_VALUE)
        if wrapper in TRIPWIRE_OPERAND_PREFIX_WRAPPERS:
            # `flock <file> <cmd>` — the FIRST operand is the lock
            # FILE, so the payload follows the file.
            attached = "%s %s" % (attached, OPERAND_SAMPLE)
            spaced = "%s %s" % (spaced, OPERAND_SAMPLE)
        forms.append((wrapper, flag, attached, spaced))
    return forms


def enumerated_value_flags() -> list:
    """``(wrapper, flag)`` — EVERY value flag over EVERY transparent wrapper.

    The enumeration walks the guard's OWN tables, never a hand-picked list,
    so a new value flag in the source is covered the day it lands.
    """
    flags = []
    for wrapper in sorted(TRIPWIRE_TRANSPARENT_TOKENS):
        for flag in sorted(WRAPPER_VALUE_FLAGS.get(wrapper, frozenset())):
            flags.append((wrapper, flag))
    return flags


def shape_rows() -> list:
    """``(detector, key, attached command, spaced twin)``."""
    rows = []
    for wrapper, flag, attached, spaced in attached_forms():
        for shape_name, shape in PAYLOAD_SHAPES:
            for script_name, script in SCRIPTS:
                detector = "unit-spawn" if script_name == "unit-spawn" else "root-scan"
                rows.append(
                    (
                        detector,
                        "%s|%s|%s|%s" % (wrapper, flag, shape_name, script_name),
                        "%s %s" % (attached, shape % script),
                        "%s %s" % (spaced, shape % script),
                    )
                )
    return rows


def repo_pack_commands() -> list:
    """The repo's own ``timeout N <command>`` pack commands."""
    from pathlib import Path

    root = Path(__file__).resolve().parents[3]
    commands = []
    seen = set()
    for pattern in PACK_GLOBS:
        for path in sorted(root.glob(pattern)):
            try:
                text = path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            for line in text.splitlines():
                match = TIMEOUT_RE.search(line)
                if not match:
                    continue
                command = match.group(1).strip().rstrip("\\").strip()
                if not command or command in seen:
                    continue
                seen.add(command)
                commands.append(command)
    return commands


SHAPE_ROWS = shape_rows()
FAMILY_ROWS = family_rows()
CLASS_ROWS = ITERATION_005_CLASSES
REPO_COMMANDS = repo_pack_commands()


def _detector(detector: str):
    return command_mints_unit if detector == "unit-spawn" else command_is_root_fs_scan


def _class_detector(command: str) -> str:
    """The detector a class row is judged by — by the script it carries."""
    return "unit-spawn" if "systemd-run" in command else "root-scan"


class TestTheFuzzCorpusIsReal:
    """The corpus is a corpus — the sizes are pinned, not assumed."""

    def test_the_shape_set_is_not_empty(self):
        assert len(SHAPE_ROWS) >= 32, len(SHAPE_ROWS)

    def test_the_shape_set_is_the_416_rows_the_runbook_pins(self):
        """**416 rows — the number the runbook quotes everywhere (B-item).**

        Only a ``>= 32`` floor was asserted, so the "416 rows this lane
        pins" claim was unbacked: a value flag dropped from a wrapper's
        table would have moved the matrix without moving a single pin, and
        every "416" in the runbook would have silently become a lie.

        The composition is pinned with the total: the value flags over the
        transparent wrappers, times the 4 payload shapes, times the 2
        scripts.
        """
        flags = enumerated_value_flags()
        assert len(flags) == 52, sorted(flags)
        wrappers = {wrapper for wrapper, _flag in flags}
        assert len(wrappers) == 11, sorted(wrappers)
        assert len(SHAPE_ROWS) == 52 * 4 * 2, len(SHAPE_ROWS)
        assert len(SHAPE_ROWS) == 416, len(SHAPE_ROWS)

    def test_the_repo_corpus_is_not_empty(self):
        assert len(REPO_COMMANDS) >= 100, len(REPO_COMMANDS)

    def test_the_named_controls_are_not_empty(self):
        assert len(NAMED_CONTROLS) >= 20, len(NAMED_CONTROLS)

    def test_the_family_set_is_the_committed_82_rows(self):
        assert len(FAMILY_ROWS) == 82, len(FAMILY_ROWS)

    def test_the_control_set_is_the_committed_46(self):
        assert len(NAMED_CONTROLS) == 46, len(NAMED_CONTROLS)

    def test_the_iteration_005_classes_are_not_empty(self):
        assert len(CLASS_ROWS) >= 21, len(CLASS_ROWS)


class TestTheShapeSetIsClosed:
    """THE MISS COUNT must be 0 — over the WHOLE enumerated shape set."""

    @pytest.mark.parametrize(
        "detector,key,attached,spaced",
        SHAPE_ROWS,
        ids=["%s-%s" % (row[0], row[1].replace("|", "-")) for row in SHAPE_ROWS],
    )
    def test_the_attached_form_is_refused_like_its_twin(
        self, detector, key, attached, spaced
    ):
        function = _detector(detector)
        assert function(spaced) != "", "the CONTROL broke: %r" % spaced
        assert function(attached) != "", (
            "the attached form slipped past the %s refusal: %r (twin %r)"
            % (detector, attached, spaced)
        )


class TestTheFamilySetIsClosed:
    """THE FAMILY MISS COUNT must be 0 — the runners and the lock file."""

    @pytest.mark.parametrize(
        "family,key,command,twin",
        FAMILY_ROWS,
        ids=["%s-%s" % (row[0], row[1].replace("|", "-")) for row in FAMILY_ROWS],
    )
    def test_the_family_form_is_refused_like_its_twin(self, family, key, command, twin):
        # the key is ``shape|script|family`` — the SCRIPT names the detector
        detector = "unit-spawn" if key.split("|")[1] == "unit-spawn" else "root-scan"
        function = _detector(detector)
        assert function(twin) != "", "the CONTROL broke: %r" % twin
        assert function(command) != "", (
            "the family form slipped past the %s refusal: %r (twin %r)"
            % (detector, command, twin)
        )


class TestTheIteration005ClassesAreRefused:
    """THE ITERATION-005 CLASSES — each one must be refused."""

    @pytest.mark.parametrize(
        "klass,command",
        CLASS_ROWS,
        ids=[row[0] for row in CLASS_ROWS],
    )
    def test_the_class_is_refused(self, klass, command):
        function = _detector(_class_detector(command))
        assert function(command) != "", (
            "the iteration-005 class slipped past the %s refusal: %r"
            % (_class_detector(command), command)
        )


class TestNoFalseRefusal:
    """THE FALSE-REFUSAL COUNT must be 0 — over both control corpora."""

    @pytest.mark.parametrize("command", NAMED_CONTROLS)
    def test_the_named_control_is_not_refused(self, command):
        assert command_mints_unit(command) == "", command
        assert command_is_root_fs_scan(command) == "", command

    def test_the_repo_corpus_is_not_refused(self):
        """The repo's own pack commands must not trip the guard."""
        refusals = []
        for command in REPO_COMMANDS:
            if command_mints_unit(command):
                refusals.append(("unit-spawn", command))
            if command_is_root_fs_scan(command):
                refusals.append(("root-scan", command))
        assert not refusals, refusals


class TestTheReceiptsNumbersAreReDerivable:
    """THE RECEIPT'S NUMBERS ARE RE-DERIVABLE FROM THE REPOSITORY.

    **THE COUNTING CONVENTION — TWO NUMBERS, TWO MEANINGS, BOTH
    LABELLED.**  The lane's documents quote two different totals for the
    same corpora, and a reader who does not know the convention reads
    them as a contradiction:

    * **DISTINCT COMMANDS** — every distinct command string counted
      ONCE.  The runbook's **1188** (iteration 003) and **1371**
      (iteration 004): the shape set with its twins, the family set with
      its twins, the repo pack corpus and the named controls.
    * **DETECTOR INVOCATIONS** — the same corpora, but the two CONTROL
      corpora (the repo pack corpus and the named controls) are measured
      against **BOTH** detectors and so are counted **twice**, and the
      iteration-005 class set is added.  The receipt's **1767**.

    Both totals are pinned here, each labelled, so neither can drift
    away from the corpora it describes.
    """

    def test_the_distinct_command_total_is_the_runbooks_number(self):
        """The runbook's DISTINCT-COMMANDS totals.

        1371 is the iteration-004 corpus (no class set); 1392 is the same
        plus the 21 iteration-005 classes.
        """
        distinct = (
            2 * len(SHAPE_ROWS)
            + 2 * len(FAMILY_ROWS)
            + len(CLASS_ROWS)
            + len(REPO_COMMANDS)
            + len(NAMED_CONTROLS)
        )
        assert distinct == 1392, distinct
        assert distinct - len(CLASS_ROWS) == 1371, distinct

    def test_the_detector_invocation_total_is_the_receipts_number(self):
        """The receipt's DETECTOR-INVOCATION total — the control corpora
        are measured against BOTH detectors, so they count twice."""
        invocations = (
            2 * len(SHAPE_ROWS)
            + 2 * len(FAMILY_ROWS)
            + len(CLASS_ROWS)
            + 2 * len(REPO_COMMANDS)
            + 2 * len(NAMED_CONTROLS)
        )
        assert invocations == 1767, invocations

    def test_the_two_conventions_differ_only_in_the_control_corpora(self):
        """The gap between the two totals is EXACTLY the control corpora
        counted a second time — nothing else."""
        distinct = (
            2 * len(SHAPE_ROWS)
            + 2 * len(FAMILY_ROWS)
            + len(CLASS_ROWS)
            + len(REPO_COMMANDS)
            + len(NAMED_CONTROLS)
        )
        invocations = distinct + len(REPO_COMMANDS) + len(NAMED_CONTROLS)
        assert invocations - distinct == 375, invocations - distinct
