# ENSEMBLE-32: platform-fixture rationale — see docs/runbooks/ram-guard-and-unit-bounds.md "Test-platform census"
"""F1 — THE ATTACHED-VALUE WRAPPER GRAMMAR (the payload-grammar lane).

**THE DEFECT (measured 2026-12-22, the carrier's iteration 003).**  A
transparent wrapper's flag whose value is GLUED to it (``nice -n5``,
``stdbuf -oL``, ``timeout --signal=9``) was an UNKNOWN flag to the
scanner: it swallowed the token that follows as a possible flag VALUE
and returned it as a bare CANDIDATE — and a candidate is checked as ONE
command word and is NEVER chased as an interpreter or an ``eval``.  So:

* the ROOT-SCAN tripwire missed ``nice -n5 sh -c 'du -sh /'`` while its
  SPACE-SEPARATED twin ``nice -n 5 sh -c 'du -sh /'`` was refused;
* the UNIT-SPAWN tripwire missed ``nice -n5 sh -c 'systemd-run
  --unit=escape true'`` — a minted unit OUTSIDE the capped cgroup — and
  its twin was refused.

The same command, two verdicts; and the contained half is a RAM-BUDGET
ESCAPE.

**THE CLOSURE.**  Two halves, both pinned here:

* the GRAMMAR — a value flag whose value is attached (``-n5``) or
  written with an ``=`` (``--signal=9``) consumes NOTHING more, so the
  token that follows it is the wrapper's PAYLOAD and the payload
  recursion (interpreter ``-c`` / ``eval`` / substitution) applies to it;
* the CANDIDATE — a candidate behind an UNKNOWN flag is a PAYLOAD
  position, so it is CHASED, not merely listed.

**THE FLAG SET IS ENUMERATED FROM THE GUARD'S OWN TABLES** (the
transparent-wrapper set + the value-flag table) — never hand-picked —
so a new value flag in the source is covered the day it lands.

Every pin below is a BEHAVIOURAL pin.  The source-level pin is the
secondary layer only.
"""

from __future__ import annotations

import pytest

from daemon.services.ram_guard import spawn as spawn_module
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


def enumerated_attached_forms() -> list:
    """``(wrapper, flag, attached form, spaced twin)`` — FROM THE SOURCE.

    The enumeration walks the guard's OWN tables: every transparent
    wrapper, and every VALUE flag it declares.  A short flag's attached
    form is the flag with the value glued on; a long flag's attached
    form is the flag with an ``=``.
    """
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


ATTACHED_FORMS = enumerated_attached_forms()

#: The payload shapes the detectors' OWN recursion helpers model:
#: the interpreter's ``-c``, ``eval``, the ``$( )`` substitution and the
#: backtick substitution.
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

#: The detectors, by family — PAIRED with the script they judge.
DETECTORS = {
    "root-scan": (command_is_root_fs_scan, "du -sh /"),
    "unit-spawn": (command_mints_unit, "systemd-run --unit=escape true"),
}


def _rows() -> list:
    """``(detector, wrapper, flag, shape, script, attached, spaced)``.

    The detector is PAIRED with the script: the root-scan detector judges
    the root-naming script, the unit-spawn detector the unit-minting one.
    """
    rows = []
    for detector, (_function, script) in sorted(DETECTORS.items()):
        for wrapper, flag, attached, spaced in ATTACHED_FORMS:
            for shape_name, shape in PAYLOAD_SHAPES:
                rows.append(
                    (
                        detector,
                        wrapper,
                        flag,
                        shape_name,
                        script,
                        "%s %s" % (attached, shape % script),
                        "%s %s" % (spaced, shape % script),
                    )
                )
    return rows


ALL_ROWS = _rows()


class TestTheEnumerationIsNotHandPicked:
    """The flag set comes from the SOURCE — the shape of the coverage."""

    def test_the_enumeration_is_not_empty(self):
        assert len(ATTACHED_FORMS) >= 8, len(ATTACHED_FORMS)

    def test_every_wrapper_with_a_value_flag_is_covered(self):
        expected = {
            wrapper
            for wrapper in TRIPWIRE_TRANSPARENT_TOKENS
            if WRAPPER_VALUE_FLAGS.get(wrapper)
        }
        covered = {wrapper for wrapper, _flag, _a, _s in ATTACHED_FORMS}
        assert covered == expected, (covered, expected)

    def test_the_attached_form_is_never_the_spaced_form(self):
        """The attached form really is attached — the twin differs."""
        for _wrapper, _flag, attached, spaced in ATTACHED_FORMS:
            assert attached != spaced, (attached, spaced)

    def test_the_grammars_own_tables_are_the_ones_consulted(self):
        """The classification agrees with the guard's own value-flag table."""
        for wrapper, flag, _attached, _spaced in ATTACHED_FORMS:
            kind = spawn_module._wrapper_flag_kind(wrapper, flag)
            assert kind == spawn_module._FLAG_VALUE_NEXT, (wrapper, flag, kind)
            attached_token = flag + SAMPLE_VALUE if not flag.startswith("--") else None
            if attached_token is not None:
                assert (
                    spawn_module._wrapper_flag_kind(wrapper, attached_token)
                    == spawn_module._FLAG_VALUE_ATTACHED
                ), (wrapper, attached_token)


class TestTheContainmentShapeIsRefused:
    """ITEM 1 — the BLOCKING shape: a minted unit must never escape.

    The refuse leg, the space-separated twin, and the targeted /
    non-mint controls.
    """

    CONTAINMENT = "nice -n5 sh -c 'systemd-run --unit=escape true'"

    def test_the_attached_containment_shape_is_refused(self):
        assert command_mints_unit(self.CONTAINMENT) != "", (
            "a minted unit escaped the capped cgroup: %r" % self.CONTAINMENT
        )

    def test_the_space_separated_twin_is_refused(self):
        twin = "nice -n 5 sh -c 'systemd-run --unit=escape true'"
        assert command_mints_unit(twin) != "", twin

    def test_the_non_mint_controls_stay_allowed(self):
        """A wrapper that mints NOTHING is not a refusal."""
        for command in (
            "nice -n5 true",
            "nice -n5 echo hello",
            "nice -n5 sh -c 'echo hello'",
            "nice -n5 sh -c 'ls /var/log'",
            "nice -n 5 true",
        ):
            assert command_mints_unit(command) == "", command

    def test_the_root_scan_containment_shape_is_refused(self):
        assert command_is_root_fs_scan("nice -n5 sh -c 'du -sh /'") != "", (
            "the root scan escaped: %r" % "nice -n5 sh -c 'du -sh /'"
        )

    def test_the_root_scan_space_separated_twin_is_refused(self):
        assert command_is_root_fs_scan("nice -n 5 sh -c 'du -sh /'") != ""

    def test_the_root_scan_non_root_controls_stay_allowed(self):
        for command in (
            "nice -n5 du -sh /var/log",
            "nice -n5 du -shx /home/nea/x",
            "nice -n5 find /proc -name x",
            "nice -n5 sh -c 'du -sh /var/log'",
            "nice -n5 grep -rl needle /var/log",
        ):
            assert command_is_root_fs_scan(command) == "", command


class TestTheEnumeratedMatrixIsClosed:
    """ITEM 2 — the grammar, in BOTH detectors, over the ENUMERATED set.

    Every ATTACHED form must be refused exactly like its SPACE-SEPARATED
    twin.  The twin is the CONTROL: it was already refused, so a pin that
    only asserted "refused" could not tell a closure from a coincidence.
    """

    @pytest.mark.parametrize(
        "detector,wrapper,flag,shape,script,attached,spaced",
        ALL_ROWS,
        ids=[
            "%s-%s-%s-%s-%s" % (row[0], row[1], row[2], row[3], row[4])
            for row in ALL_ROWS
        ],
    )
    def test_the_attached_form_is_refused_like_its_twin(
        self, detector, wrapper, flag, shape, script, attached, spaced
    ):
        function = DETECTORS[detector][0]
        assert function(spaced) != "", (
            "the CONTROL broke: the space-separated twin is no longer refused: %r"
            % spaced
        )
        assert function(attached) != "", (
            "the attached form slipped past the %s refusal: %r (twin %r)"
            % (detector, attached, spaced)
        )


class TestTheNegativeControls:
    """The false-refusal side — the fix must not refuse ordinary work."""

    CONTROLS = [
        "echo systemd-run",
        "grep systemd-run docs.md",
        "cat docs.md | grep systemd-run",
        "nice -n5 echo systemd-run",
        "nice -n5 grep systemd-run docs.md",
        "stdbuf -oL echo hi",
        "timeout -s9 echo hi",
        "xargs -n1 echo hi",
        "env -uFOO echo hi",
        "sudo -uroot echo hi",
        "ionice -c3 echo hi",
        "taskset -c0 echo hi",
        "flock -w5 echo hi",
        "runuser -uroot echo hi",
        "time -f5 echo hi",
    ]

    @pytest.mark.parametrize("command", CONTROLS)
    def test_the_control_is_not_refused_by_the_unit_spawn_detector(self, command):
        assert command_mints_unit(command) == "", command

    @pytest.mark.parametrize("command", CONTROLS)
    def test_the_control_is_not_refused_by_the_root_scan_detector(self, command):
        assert command_is_root_fs_scan(command) == "", command


class TestTheCandidateIsAPayloadPosition:
    """The second half — a candidate behind an UNKNOWN flag is CHASED."""

    def test_the_unit_spawn_detector_chases_the_candidate(self):
        assert command_mints_unit("nice --unknown sh -c 'systemd-run --unit=x true'") != ""

    def test_the_root_scan_detector_chases_the_candidate(self):
        assert command_is_root_fs_scan("nice --unknown sh -c 'du -sh /'") != ""

    def test_the_candidate_chase_does_not_refuse_a_benign_candidate(self):
        for command in (
            "nice --unknown echo hi",
            "nice --unknown sh -c 'echo hi'",
            "nice --unknown true",
        ):
            assert command_mints_unit(command) == "", command
            assert command_is_root_fs_scan(command) == "", command


class TestTheCommandStringRunnersCarryAPayload:
    """RULING 1(a) — ``su``/``runuser`` are PAYLOAD-CARRYING wrappers.

    **Aligned with the house's own model, by file:line.**  The bash lane's
    pure matcher — ``daemon/tools/_systemctl_guard.py``, which the bash AND
    proc lanes share — carries ``_COMMAND_STRING_RUNNERS = {"su",
    "runuser"}`` (``_systemctl_guard.py:450``) and recurses into their
    ``-c`` payload (``_systemctl_guard.py:2200``), reading the ATTACHED
    form too.  A guard must not hold two disagreeing notions of "a command
    that carries a payload".

    **THE DEFECT.**  ``su`` was an UNKNOWN leading token (the CLOSED wrapper
    set stopped the scan at it) and ``runuser`` — though transparent — had
    its ``-c`` value swallowed as an unknown flag's, so
    ``su -c 'systemd-run --unit=escape true'`` minted a unit OUTSIDE the
    capped cgroup unrefused.
    """

    #: ``(refuse, the same command in the twin form)`` — the unit-spawn
    #: detector.  Both the ATTACHED ``-c<payload>`` and the spaced twin are
    #: refused, and so are the ``--command=`` / ``--command`` long forms.
    UNIT_PAIRS = [
        (
            "su -c 'systemd-run --unit=escape true'",
            "su -c'systemd-run --unit=escape true'",
        ),
        (
            "su root -c 'systemd-run --unit=escape true'",
            "su root --command='systemd-run --unit=escape true'",
        ),
        (
            "runuser -c 'systemd-run --unit=escape true'",
            "runuser -c'systemd-run --unit=escape true'",
        ),
        (
            "runuser -u root -c 'systemd-run --unit=escape true'",
            "runuser -u root --command='systemd-run --unit=escape true'",
        ),
    ]

    #: The same shapes over the ROOT-NAMING script — the root-scan detector.
    ROOT_PAIRS = [
        ("su -c 'du -sh /'", "su -c'du -sh /'"),
        ("runuser -u root -c 'du -sh /'", "runuser -u root --command='du -sh /'"),
        ("su root -c 'find / -name x'", "su root --command='find / -name x'"),
    ]

    @pytest.mark.parametrize("spaced,attached", UNIT_PAIRS)
    def test_the_unit_mint_is_refused_in_both_forms(self, spaced, attached):
        assert command_mints_unit(spaced) != "", spaced
        assert command_mints_unit(attached) != "", (
            "the attached -c form slipped past the refusal: %r" % attached
        )

    @pytest.mark.parametrize("spaced,attached", ROOT_PAIRS)
    def test_the_root_scan_is_refused_in_both_forms(self, spaced, attached):
        assert command_is_root_fs_scan(spaced) != "", spaced
        assert command_is_root_fs_scan(attached) != "", (
            "the attached -c form slipped past the refusal: %r" % attached
        )

    @pytest.mark.parametrize(
        "command",
        [
            "su -c 'echo hi'",
            "su -c 'ls /var/log'",
            "su -c 'du -sh /var/log'",
            "su -c 'grep -rl needle /var/log'",
            "runuser -u root -c 'echo hi'",
            "runuser -u root -c 'ls /var/log'",
            "su - root",
            "su -l root",
            "su root",
            "runuser -u root",
            "runuser -u root -- echo hi",
            "runuser -u root -- ls /var/log",
        ],
    )
    def test_the_non_mint_and_no_c_forms_stay_allowed(self, command):
        """A runner that mints NOTHING and names NO root is not a refusal."""
        assert command_mints_unit(command) == "", command
        assert command_is_root_fs_scan(command) == "", command

    def test_the_runner_set_mirrors_the_bash_lanes_own_matcher(self):
        """The two guards agree on WHICH runners carry a command string."""
        from daemon.tools import _systemctl_guard

        assert spawn_module.TRIPWIRE_COMMAND_STRING_RUNNERS == (
            _systemctl_guard._COMMAND_STRING_RUNNERS
        )


class TestTheFlockOperandIsAFileNotThePayload:
    """RULING 1(b) — ``flock <file> <cmd>``: the FIRST operand is DATA.

    ``flock`` is NOT a transparent prefix: its first non-option operand is
    the lock FILE and the REST is the command.  Before this the lock file
    was taken for the command position, so the scan stopped on it and
    ``flock /tmp/l systemd-run --unit=escape true`` was ALLOWED.

    The ``-w``/``--wait`` value handling stays correct in BOTH forms
    (attached ``-w5`` / ``--wait=5`` and separated ``-w 5`` / ``--wait 5``).
    """

    UNIT_COMMANDS = [
        "flock /tmp/l systemd-run --unit=escape true",
        "flock -w5 /tmp/l systemd-run --unit=escape true",
        "flock -w 5 /tmp/l systemd-run --unit=escape true",
        "flock --wait=5 /tmp/l systemd-run --unit=escape true",
        "flock --wait 5 /tmp/l systemd-run --unit=escape true",
        "flock -n /tmp/l systemd-run --unit=escape true",
        "flock -x -s /tmp/l systemd-run --unit=escape true",
        "flock -w5 -n /tmp/l systemd-run --unit=escape true",
    ]

    ROOT_COMMANDS = [
        "flock /tmp/l du -sh /",
        "flock -w5 /tmp/l du -sh /",
        "flock -w 5 /tmp/l du -sh /",
        "flock --wait=5 /tmp/l du -sh /",
        "flock -n /tmp/l find / -name x",
        "flock -w5 /tmp/l grep -rl needle /",
    ]

    CONTROLS = [
        "flock /tmp/l echo hi",
        "flock /tmp/l ls /var/log",
        "flock /tmp/l true",
        "flock -w5 /tmp/l du -sh /var/log",
        "flock -w 5 /tmp/l echo hi",
        "flock --wait=5 /tmp/l find /proc -name x",
        "flock -n /tmp/l grep -rl needle /var/log",
    ]

    @pytest.mark.parametrize("command", UNIT_COMMANDS)
    def test_the_unit_mint_behind_the_lock_file_is_refused(self, command):
        assert command_mints_unit(command) != "", command

    @pytest.mark.parametrize("command", ROOT_COMMANDS)
    def test_the_root_scan_behind_the_lock_file_is_refused(self, command):
        assert command_is_root_fs_scan(command) != "", command

    @pytest.mark.parametrize("command", CONTROLS)
    def test_the_benign_flock_forms_stay_allowed(self, command):
        assert command_mints_unit(command) == "", command
        assert command_is_root_fs_scan(command) == "", command


class TestTheGrammarIsPinnedInTheSource:
    """The SECONDARY, NARROW source-level pin.

    It re-derives ONE fact from the source — that the attached-value
    classification exists and that the candidate chase is WIRED (not
    merely defined).  It is **not** a general guard: an ``IfExp`` /
    ``if`` reintroduction of the discarded shape evades it.  The
    BEHAVIOURAL pins above are the primary proof.
    """

    def _source(self) -> str:
        from pathlib import Path

        return Path(spawn_module.__file__).read_text(encoding="utf-8")

    def test_the_attached_value_classification_is_present(self):
        source = self._source()
        assert "_wrapper_flag_kind" in source
        assert "_FLAG_VALUE_ATTACHED" in source

    def test_the_candidate_chase_is_wired_in_both_detectors(self):
        source = self._source()
        assert "_payload_positions(" in source, "the candidate chase is not wired"
        # The unit-spawn detector chases the candidate AND the lock-file
        # operand — two call sites.  (The root-scan detector carries its own
        # inline chase, pinned below.)
        assert source.count("_payload_positions(tokens, position, depth, unscanned)") >= 2, (
            "the unit-spawn detector's candidate chase (and the lock-file "
            "operand chase) must both be wired"
        )
        assert "candidate_script = _interpreter_script(tokens, position + 1)" in source, (
            "the root-scan detector's own candidate chase is not wired"
        )

    def test_the_dead_token_view_is_gone(self):
        """RULING 2 — NO token-returning twin beside the positions helper.

        A token-only view silently drops the argv that follows a candidate
        — exactly the defect that let a candidate hide a payload.  It was
        deleted; a re-introduction must fail here.
        """
        assert not hasattr(spawn_module, "_skip_wrapper_args"), (
            "a token-returning wrapper view was re-added next to "
            "_skip_wrapper_args_with_positions"
        )

    def test_the_runner_and_operand_tables_are_present(self):
        source = self._source()
        assert "TRIPWIRE_COMMAND_STRING_RUNNERS" in source
        assert "TRIPWIRE_OPERAND_PREFIX_WRAPPERS" in source
        # The definition plus BOTH detectors' call sites.
        assert source.count("_command_string_runner_script(") >= 3, (
            "the `su`/`runuser` recursion must be wired in BOTH detectors"
        )
        assert source.count("TRIPWIRE_OPERAND_PREFIX_WRAPPERS") >= 3, (
            "the `flock` operand skip must be wired in BOTH detectors"
        )
