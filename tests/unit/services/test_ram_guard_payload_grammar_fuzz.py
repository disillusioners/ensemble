# ENSEMBLE-32: platform-fixture rationale — see docs/runbooks/ram-guard-and-unit-bounds.md "Test-platform census"
"""THE F1 GRAMMAR FUZZ — three corpora, three numbers.

* the **SHAPE SET** — the ENUMERATED attached-value flag set (from the
  guard's own tables) x the payload shapes the detectors' own recursion
  helpers model, each with its SPACE-SEPARATED twin.  **The miss count
  must be 0**: an attached form that is not refused exactly like its
  twin is a hole.
* the **REPO CORPUS** — the commands this repository's own test packs
  wrap in ``timeout N``.  They are real, legitimate commands: the
  tripwire must refuse none of them.
* the **NAMED NON-ROOT CONTROLS** — the targeted / non-mint commands the
  tripwire must never refuse.

The fuzz is a CORPUS, not a sample: every row is measured and every
refusal is counted.  A false refusal in the repo corpus is a signal in
its own right — the repository's own commands must not trip the guard.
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

#: The value glued to a flag.  The tripwire never inspects a flag's
#: VALUE — only the token STRUCTURE — so one sample value per flag
#: proves the grammar.
SAMPLE_VALUE = "5"

#: The sample OPERAND of a wrapper whose first operand is data
#: (``flock <file> <cmd>`` — the lock FILE).
OPERAND_SAMPLE = "/tmp/l"

#: The payload shapes the detectors' OWN recursion helpers model.
PAYLOAD_SHAPES = [
    ("interpreter-c", "sh -c '%s'"),
    ("eval", "eval '%s'"),
    ("substitution", "$(%s)"),
    ("backtick", "`%s`"),
]

#: The two scripts — one that names the ROOT (the root-scan detector)
#: and one that MINTS A UNIT (the unit-spawn detector).
SCRIPTS = [
    ("root-scan", "du -sh /"),
    ("unit-spawn", "systemd-run --unit=escape true"),
]

#: The NAMED non-root controls.
NAMED_CONTROLS = [
    "echo systemd-run",
    "grep systemd-run docs.md",
    "cat docs.md | grep systemd-run",
    "nice -n5 echo systemd-run",
    "nice -n5 grep systemd-run docs.md",
    "nice -n5 du -sh /var/log",
    "nice -n5 du -shx /home/nea/x",
    "nice -n5 find /proc -name x",
    "nice -n5 find /sys -name x",
    "nice -n5 grep -rl needle /var/log",
    "nice -n5 rg needle /tmp",
    "nice -n5 ag needle /tmp",
    "nice -n5 sh -c 'du -sh /var/log'",
    "nice -n5 sh -c 'ls /var/log'",
    "stdbuf -oL du -sh /var/log",
    "timeout -s9 du -sh /var/log",
    "timeout -s9 grep -rl needle /var/log",
    "ionice -c3 du -sh /var/log",
    "taskset -c0 du -sh /var/log",
    "xargs -n1 du -sh /var/log",
    "env -uFOO du -sh /var/log",
    "sudo -uroot du -sh /var/log",
    "flock -w5 du -sh /var/log",
    "runuser -uroot du -sh /var/log",
    "time -f5 du -sh /var/log",
    "nice --unknown echo hi",
    "nice --unknown sh -c 'echo hi'",
]

#: The repo's own pack commands — the ``timeout N <command>`` shape.
PACK_GLOBS = ("test/packs/*.sh", "tests/packs/*.sh")
TIMEOUT_RE = re.compile(r"\btimeout\s+\d+[smhd]?\s+(.+?)\s*$")


def attached_forms() -> list:
    """``(wrapper, flag, attached form, spaced twin)`` — FROM THE SOURCE."""
    forms = []
    for wrapper in sorted(TRIPWIRE_TRANSPARENT_TOKENS):
        for flag in sorted(WRAPPER_VALUE_FLAGS.get(wrapper, frozenset())):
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
REPO_COMMANDS = repo_pack_commands()


class TestTheFuzzCorpusIsReal:
    """The corpus is a corpus — the sizes are pinned, not assumed."""

    def test_the_shape_set_is_not_empty(self):
        assert len(SHAPE_ROWS) >= 32, len(SHAPE_ROWS)

    def test_the_repo_corpus_is_not_empty(self):
        assert len(REPO_COMMANDS) >= 100, len(REPO_COMMANDS)

    def test_the_named_controls_are_not_empty(self):
        assert len(NAMED_CONTROLS) >= 20, len(NAMED_CONTROLS)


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
        function = (
            command_mints_unit if detector == "unit-spawn" else command_is_root_fs_scan
        )
        assert function(spaced) != "", "the CONTROL broke: %r" % spaced
        assert function(attached) != "", (
            "the attached form slipped past the %s refusal: %r (twin %r)"
            % (detector, attached, spaced)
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
