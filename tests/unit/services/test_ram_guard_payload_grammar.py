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
    RUNNER_LONG_FLAG_TWINS,
    RUNNER_NON_VALUE_FLAGS,
    RUNNER_VALUE_FLAGS,
    TRIPWIRE_OPERAND_PREFIX_WRAPPERS,
    TRIPWIRE_TRANSPARENT_TOKENS,
    WRAPPER_LONG_FLAG_TWINS,
    WRAPPER_NON_VALUE_FLAGS,
    WRAPPER_VALUE_FLAGS,
    command_is_root_fs_scan,
    command_mints_unit,
)
from tests.unit.services.ram_guard_payload_grammar_corpus import (
    OTHER_NAMED_RESIDUALS,
    TRANSPARENT_WRAPPER_CANDIDATE_PAIRS,
    VALUE_DIRECTION_SHAPES,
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


class TestTheCandidateChasesTheRunnerAndLockFileContexts:
    """BLOCKER 1 — the candidate chase covers EVERY payload class.

    **THE DEFECT (measured 2026-12-22, iteration 005).**  A candidate
    behind an UNKNOWN wrapper flag was chased through the interpreters
    and the ``eval`` ONLY: ``nice --unknown su -c "systemd-run --unit=
    escape true"`` was ALLOWED, while the SAME command behind a KNOWN
    wrapper (``sudo -n su -c …``) was REFUSED — the same runner, one
    word apart, two verdicts.

    The contract the runbook states — "a candidate behind an unknown
    flag is CHASED … exactly like a payload that follows a KNOWN
    wrapper" — now HOLDS for the runners and the lock file too, in
    BOTH detectors.
    """

    #: ``(detector, command)`` — the payload-carrying forms behind an
    #: UNKNOWN flag.  Each has a KNOWN-wrapper twin that was already
    #: refused (the control).
    UNIT_COMMANDS = [
        (
            "nice --unknown su -c 'systemd-run --unit=escape true'",
            "sudo -n su -c 'systemd-run --unit=escape true'",
        ),
        (
            "nice --unknown runuser -c 'systemd-run --unit=escape true'",
            "sudo -n runuser -c 'systemd-run --unit=escape true'",
        ),
        (
            "nice --unknown flock /tmp/l systemd-run --unit=escape true",
            "flock /tmp/l systemd-run --unit=escape true",
        ),
        (
            "nice --unknown flock -c 'systemd-run --unit=escape true'",
            "flock -c 'systemd-run --unit=escape true'",
        ),
    ]

    ROOT_COMMANDS = [
        (
            "nice --unknown su -c 'du -sh /'",
            "sudo -n su -c 'du -sh /'",
        ),
        (
            "nice --unknown runuser -c 'du -sh /'",
            "sudo -n runuser -c 'du -sh /'",
        ),
        (
            "nice --unknown flock /tmp/l du -sh /",
            "flock /tmp/l du -sh /",
        ),
        (
            "nice --unknown flock -c 'du -sh /'",
            "flock -c 'du -sh /'",
        ),
    ]

    #: The benign twins — the fix must not refuse ordinary work.
    CONTROLS = [
        "nice --unknown su -c 'echo hi'",
        "nice --unknown su -c 'ls /var/log'",
        "nice --unknown runuser -c 'echo hi'",
        "nice --unknown runuser -c 'du -sh /var/log'",
        "nice --unknown flock /tmp/l echo hi",
        "nice --unknown flock /tmp/l du -sh /var/log",
        "nice --unknown flock -c 'echo hi'",
        "nice --unknown flock -c 'du -sh /var/log'",
    ]

    @pytest.mark.parametrize("command,control", UNIT_COMMANDS)
    def test_the_candidate_runner_and_lock_file_are_refused(self, command, control):
        assert command_mints_unit(control) != "", "the CONTROL broke: %r" % control
        assert command_mints_unit(command) != "", (
            "the payload hid behind the candidate: %r (control %r)"
            % (command, control)
        )

    @pytest.mark.parametrize("command,control", ROOT_COMMANDS)
    def test_the_candidate_runner_and_lock_file_are_refused_by_the_root_scan(
        self, command, control
    ):
        assert command_is_root_fs_scan(control) != "", "the CONTROL broke: %r" % control
        assert command_is_root_fs_scan(command) != "", (
            "the root scan hid behind the candidate: %r (control %r)"
            % (command, control)
        )

    @pytest.mark.parametrize("command", CONTROLS)
    def test_the_benign_candidate_forms_stay_allowed(self, command):
        assert command_mints_unit(command) == "", command
        assert command_is_root_fs_scan(command) == "", command


class TestTheLongFlagTwinBehavesLikeItsShortTwin:
    """BLOCKER 1 — the attached LONG flag behaves like its SHORT twin.

    **THE DEFECT (measured 2026-12-22, iteration 005).**  A long option
    the guard did not know was an UNKNOWN flag: the token after it was
    swallowed as a possible flag VALUE and returned as a bare CANDIDATE,
    so the payload behind it was one word further away.  So
    ``sudo --non-interactive su -c '…'`` was ALLOWED while its short
    twin ``sudo -n su -c '…'`` was REFUSED.

    **THE CONTRACT.**  A long option that IS the GNU twin of a known
    short option is classified EXACTLY like that short option
    (:data:`WRAPPER_LONG_FLAG_TWINS`), so the pair can never disagree.
    The enumeration is FROM THE SOURCE — the guard's own twin table —
    never hand-picked.
    """

    #: The forms the approver named — each one a real GNU long option of
    #: the binary (verified against ``sudo --help`` / ``ionice --help``).
    NAMED = [
        ("sudo", "--non-interactive", "-n"),
        ("sudo", "--login", "-i"),
        ("sudo", "--preserve-env", "-E"),
        ("ionice", "--ignore", "-t"),
    ]

    @staticmethod
    def enumerated_twins() -> list:
        """``(wrapper, long flag, short twin)`` — FROM THE SOURCE."""
        rows = []
        for wrapper in sorted(WRAPPER_LONG_FLAG_TWINS):
            twins = WRAPPER_LONG_FLAG_TWINS[wrapper]
            for long_flag in sorted(twins):
                rows.append((wrapper, long_flag, twins[long_flag]))
        return rows

    @staticmethod
    def twin_commands(wrapper: str, flag: str, script: str) -> str:
        """The command with ``flag`` in front of the payload.

        The value-taking twins carry their value; the operand-prefix
        wrapper (``flock``) carries its lock FILE before the command.
        """
        kind = spawn_module._wrapper_flag_kind(wrapper, flag)
        value = "%s " % SAMPLE_VALUE if kind == spawn_module._FLAG_VALUE_NEXT else ""
        operand = (
            "%s " % OPERAND_SAMPLE
            if wrapper in TRIPWIRE_OPERAND_PREFIX_WRAPPERS
            else ""
        )
        return "%s %s %s%ssu -c '%s'" % (wrapper, flag, value, operand, script)

    @pytest.mark.parametrize("wrapper,long_flag,short_twin", NAMED)
    def test_the_named_long_forms_are_in_the_twin_table(
        self, wrapper, long_flag, short_twin
    ):
        assert WRAPPER_LONG_FLAG_TWINS.get(wrapper, {}).get(long_flag) == short_twin

    def test_the_twin_table_is_not_empty(self):
        assert len(self.enumerated_twins()) >= 10, len(self.enumerated_twins())

    @pytest.mark.parametrize(
        "wrapper,long_flag,short_twin",
        enumerated_twins(),
        ids=[
            "%s-%s" % (row[0], row[1].lstrip("-"))
            for row in enumerated_twins()
        ],
    )
    def test_the_long_form_is_classified_like_its_short_twin(
        self, wrapper, long_flag, short_twin
    ):
        assert spawn_module._wrapper_flag_kind(
            wrapper, long_flag
        ) == spawn_module._wrapper_flag_kind(wrapper, short_twin), (
            "the long form and its short twin are classified differently: "
            "%s %s vs %s %s"
            % (wrapper, long_flag, wrapper, short_twin)
        )

    @pytest.mark.parametrize(
        "wrapper,long_flag,short_twin",
        enumerated_twins(),
        ids=[
            "%s-%s" % (row[0], row[1].lstrip("-"))
            for row in enumerated_twins()
        ],
    )
    def test_the_long_form_is_refused_like_its_short_twin(
        self, wrapper, long_flag, short_twin
    ):
        """The VERDICTS must agree — the same command, two verdicts is the
        defect this class exists to prevent."""
        for script, function in (
            ("systemd-run --unit=escape true", command_mints_unit),
            ("du -sh /", command_is_root_fs_scan),
        ):
            long_command = self.twin_commands(wrapper, long_flag, script)
            short_command = self.twin_commands(wrapper, short_twin, script)
            assert bool(function(long_command)) == bool(function(short_command)), (
                "the long form and its short twin disagree: %r vs %r"
                % (long_command, short_command)
            )

    @pytest.mark.parametrize(
        "wrapper,long_flag,short_twin",
        enumerated_twins(),
        ids=[
            "%s-%s" % (row[0], row[1].lstrip("-"))
            for row in enumerated_twins()
        ],
    )
    def test_the_benign_long_forms_stay_allowed(self, wrapper, long_flag, short_twin):
        """A twin that carries NO payload is not a refusal — for EITHER
        form of the flag."""
        for command in (
            self.twin_commands(wrapper, long_flag, "echo hi"),
            self.twin_commands(wrapper, short_twin, "echo hi"),
        ):
            assert command_mints_unit(command) == "", command
            assert command_is_root_fs_scan(command) == "", command


class TestTheRunnerLongFormsAreSingleSourced:
    """MUST-FIX 2 — the long twins are SINGLE-SOURCED, and the pin
    ENFORCES it (the approver's ruling).

    **THE DEFECT (iteration 003, the approver's measurement).**  The 17
    runner long forms (``su``: 8, ``runuser``: 9) were spelled in BOTH
    the twin table (:data:`RUNNER_LONG_FLAG_TWINS`) and the canonical
    runner tables (:data:`RUNNER_VALUE_FLAGS`,
    :data:`RUNNER_NON_VALUE_FLAGS`).  ``_flag_kind`` consults the
    canonical tables FIRST, so the twin lookup was DEAD for all 17: the
    long form and its short twin agreed only BY COINCIDENCE, and the
    docstring's promise that they "can never disagree again" was
    unenforced — one edit to the canonical table would have split the
    pair silently.

    **THE RULE NOW ENFORCED HERE.**

    * a long option is spelled in the TWIN table and NOWHERE else;
    * a short option is spelled in the CANONICAL tables and is never a
      KEY of the twin table;
    * every twin RESOLVES: its short side is classified (it is in a
      canonical table) or BOTH sides are UNKNOWN (ionice's two entries,
      by design — the benign case: the pair agrees and neither form
      changes the scanner's behaviour);
    * and the twin lookup is therefore LIVE for every entry — which is
      what makes the classification identical BY CONSTRUCTION.

    The wrapper tables are covered by the same pin: they were already
    clean (0 duplicates), and the pin is what keeps them clean.
    """

    #: ``(label, twin table, canonical value table, canonical non-value
    #: table, the flag-kind function)`` — the two grammars.
    GRAMMARS = [
        (
            "runner",
            RUNNER_LONG_FLAG_TWINS,
            RUNNER_VALUE_FLAGS,
            RUNNER_NON_VALUE_FLAGS,
            spawn_module._runner_flag_kind,
        ),
        (
            "wrapper",
            WRAPPER_LONG_FLAG_TWINS,
            WRAPPER_VALUE_FLAGS,
            WRAPPER_NON_VALUE_FLAGS,
            spawn_module._wrapper_flag_kind,
        ),
    ]

    @staticmethod
    def enumerated(base: str, twins: dict) -> list:
        """``(long form, short twin)`` — FROM THE SOURCE."""
        return [(long, twins[long]) for long in sorted(twins.get(base, {}))]

    def test_the_runner_twin_table_is_not_empty(self):
        assert len(RUNNER_LONG_FLAG_TWINS) >= 2, len(RUNNER_LONG_FLAG_TWINS)

    @pytest.mark.parametrize(
        "label,twins,value_flags,non_value_flags,flag_kind",
        GRAMMARS,
        ids=[row[0] for row in GRAMMARS],
    )
    def test_no_long_form_is_in_both_the_twin_table_and_the_canonical_tables(
        self, label, twins, value_flags, non_value_flags, flag_kind
    ):
        """THE DISJOINTNESS — the heart of the ruling.

        A long form that appears in BOTH places is the defect: the
        canonical table wins, the twin lookup never runs, and the pair's
        agreement is a coincidence rather than a guarantee.
        """
        for base in sorted(twins):
            canonical = set(value_flags.get(base, frozenset())) | set(
                non_value_flags.get(base, frozenset())
            )
            overlap = set(twins[base].keys()) & canonical
            assert not overlap, (
                "the %s long form(s) %s of %r are spelled in BOTH the twin "
                "table and the canonical tables — the twin lookup is dead "
                "for them and the pair agrees only by coincidence"
                % (label, sorted(overlap), base)
            )

    @pytest.mark.parametrize(
        "label,twins,value_flags,non_value_flags,flag_kind",
        GRAMMARS,
        ids=[row[0] for row in GRAMMARS],
    )
    def test_no_short_form_is_a_key_in_the_twin_table(
        self, label, twins, value_flags, non_value_flags, flag_kind
    ):
        """The twin table's KEYS are long options — a short key would be
        a twin of a twin."""
        for base in sorted(twins):
            for long in twins[base]:
                assert long.startswith("--"), (
                    "the %s twin table of %r holds the SHORT form %r as a key"
                    % (label, base, long)
                )

    @pytest.mark.parametrize(
        "label,twins,value_flags,non_value_flags,flag_kind",
        GRAMMARS,
        ids=[row[0] for row in GRAMMARS],
    )
    def test_every_twin_resolves(
        self, label, twins, value_flags, non_value_flags, flag_kind
    ):
        """A twin RESOLVES — its SHORT side is CLASSIFIED, by name.

        **B2 (the escalated pass): the previous version of this pin was
        VACUOUS.**  It asserted only ``long_kind == short_kind``: with the
        long side DERIVED from the short side by the twin lookup, the two
        are equal by construction — including when BOTH are UNKNOWN.  So
        deleting a short form from a canonical table left the pin GREEN
        while that short form and its long twin both went UNKNOWN and a
        refusal verdict flipped.

        **THE RULE NOW.**  Every twin's short side MUST be in a canonical
        table.  The ONLY exemption is the wrapper table's IONICE pair,
        BY NAME (``--classdata`` / ``--ignore``): their short twins are in
        NEITHER table by design, because ``ionice -n`` is version-dependent
        and UNKNOWN is the fail-toward-refusal answer.  The exemption is a
        named list, not a loophole — a new both-UNKNOWN pair goes RED.
        """
        exempt = self.BOTH_UNKNOWN_EXEMPT.get(label, frozenset())
        for base in sorted(twins):
            canonical = set(value_flags.get(base, frozenset())) | set(
                non_value_flags.get(base, frozenset())
            )
            for long, short in sorted(twins[base].items()):
                if (base, long) in exempt:
                    continue
                assert short in canonical, (
                    "the %s twin %r -> %r of %r DANGLES: the short side is in "
                    "NEITHER canonical table, so both sides are UNKNOWN and the "
                    "pair agrees only vacuously — add the short form back or "
                    "name the exemption"
                    % (label, long, short, base)
                )
                long_kind = flag_kind(base, long)
                short_kind = flag_kind(base, short)
                assert long_kind == short_kind, (
                    "the %s twin %r -> %r of %r is classified differently: "
                    "%s vs %s"
                    % (label, long, short, base, long_kind, short_kind)
                )
                assert long_kind != spawn_module._FLAG_UNKNOWN, (
                    "the %s twin %r -> %r of %r resolves to UNKNOWN on BOTH "
                    "sides — it is not a twin, it is a coincidence"
                    % (label, long, short, base)
                )

    #: THE NAMED EXEMPTION — the only both-UNKNOWN pairs the rule allows,
    #: each with its reason.  A new both-UNKNOWN pair must be added HERE,
    #: with a reason, or the pin goes RED.
    BOTH_UNKNOWN_EXEMPT = {
        # `ionice -n` is VERSION-DEPENDENT (this host: `-n, --classdata`,
        # it takes a class number; the older util-linux: `-n,
        # --noautotask`, it takes nothing) and `ionice -t` / `--ignore` is
        # in neither table — UNKNOWN is the fail-toward-refusal answer for
        # both, and the pair agrees.
        "wrapper": frozenset({("ionice", "--classdata"), ("ionice", "--ignore")}),
    }

    @pytest.mark.parametrize(
        "label,twins,value_flags,non_value_flags,flag_kind",
        GRAMMARS,
        ids=[row[0] for row in GRAMMARS],
    )
    def test_the_twin_lookup_is_live_for_every_entry(
        self, label, twins, value_flags, non_value_flags, flag_kind
    ):
        """THE LOOKUP IS REACHED — the STRUCTURAL property the reorg buys.

        **B2: the equality assertion that used to live here was
        TAUTOLOGICAL** — the long side is DERIVED from the short side by
        the very lookup under test, so ``flag_kind(long) ==
        flag_kind(short)`` cannot fail while the lookup is live.  What CAN
        fail, and is the actual content, is the STRUCTURE: the long form
        must be absent from the canonical tables (or the lookup is dead
        for it) and its short side must be classified (or the pair agrees
        only vacuously — see :meth:`test_every_twin_resolves`).
        """
        for base in sorted(twins):
            canonical = set(value_flags.get(base, frozenset())) | set(
                non_value_flags.get(base, frozenset())
            )
            for long, short in sorted(twins[base].items()):
                assert long not in canonical, (
                    "the %s long form %r of %r is in a canonical table — the "
                    "twin lookup is dead for it"
                    % (label, long, base)
                )
                assert long.startswith("--"), (label, base, long)
                assert not short.startswith("--"), (label, base, short)
                # The lookup must be REACHABLE: with the long form absent
                # from the canonical tables, the only way it classifies is
                # the twin lookup.
                assert flag_kind(base, long) != spawn_module._FLAG_UNKNOWN or (
                    base,
                    long,
                ) in self.BOTH_UNKNOWN_EXEMPT.get(label, frozenset()), (
                    "the %s long form %r of %r is UNKNOWN — either the twin "
                    "lookup stopped being consulted or the pair dangles"
                    % (label, long, base)
                )

    def test_the_runner_long_forms_are_the_seventeen_named_ones(self):
        """The 17 forms the approver named — the count is pinned."""
        long_forms = []
        for base in sorted(RUNNER_LONG_FLAG_TWINS):
            long_forms.extend(RUNNER_LONG_FLAG_TWINS[base].keys())
        assert len(long_forms) == 17, sorted(long_forms)
        assert len(RUNNER_LONG_FLAG_TWINS["su"]) == 8, RUNNER_LONG_FLAG_TWINS["su"]
        assert len(RUNNER_LONG_FLAG_TWINS["runuser"]) == 9, (
            RUNNER_LONG_FLAG_TWINS["runuser"]
        )

    #: THE 17 RUNNER MAPPINGS, EXPLICIT — each long form to its short twin,
    #: BY NAME (B3, the escalated pass).  The wrapper side pins NAMES
    #: (:class:`TestTheLongFlagTwinBehavesLikeItsShortTwin`.``NAMED``); the
    #: runner side used to pin only the COUNT (17 / 8 / 9), so RETARGETING a
    #: mapping onto a non-value short form left every pin GREEN while the
    #: classification AND a refusal verdict flipped.
    #:
    #: Verified against ``su --help`` / ``runuser --help`` on this host
    #: (util-linux): ``-m, -p, --preserve-environment``,
    #: ``-w, --whitelist-environment``, ``-g, --group``,
    #: ``-G, --supp-group``, ``-, -l, --login``, ``-f, --fast``,
    #: ``-s, --shell``, ``-P, --pty`` — and ``runuser``'s ``-u, --user``
    #: (``su`` has no ``-u``).
    RUNNER_MAPPINGS = [
        ("su", "--group", "-g"),
        ("su", "--supp-group", "-G"),
        ("su", "--whitelist-environment", "-w"),
        ("su", "--shell", "-s"),
        ("su", "--preserve-environment", "-m"),
        ("su", "--login", "-l"),
        ("su", "--fast", "-f"),
        ("su", "--pty", "-P"),
        ("runuser", "--user", "-u"),
        ("runuser", "--group", "-g"),
        ("runuser", "--supp-group", "-G"),
        ("runuser", "--whitelist-environment", "-w"),
        ("runuser", "--shell", "-s"),
        ("runuser", "--preserve-environment", "-m"),
        ("runuser", "--login", "-l"),
        ("runuser", "--fast", "-f"),
        ("runuser", "--pty", "-P"),
    ]

    @pytest.mark.parametrize(
        "runner,long_flag,short_twin",
        RUNNER_MAPPINGS,
        ids=["%s-%s" % (row[0], row[1].lstrip("-")) for row in RUNNER_MAPPINGS],
    )
    def test_the_runner_mapping_is_the_named_one(self, runner, long_flag, short_twin):
        """EACH mapping is pinned BY NAME — a retargeted twin goes RED."""
        assert RUNNER_LONG_FLAG_TWINS.get(runner, {}).get(long_flag) == short_twin, (
            "the runner twin %r of %r maps to %r, the pin says %r"
            % (
                long_flag,
                runner,
                RUNNER_LONG_FLAG_TWINS.get(runner, {}).get(long_flag),
                short_twin,
            )
        )

    def test_the_runner_mapping_list_is_the_whole_table(self):
        """The explicit list IS the table — no mapping is left unpinned.

        A new entry in :data:`RUNNER_LONG_FLAG_TWINS` must be added HERE,
        by name, or this pin goes RED.
        """
        table = {
            (base, long)
            for base in RUNNER_LONG_FLAG_TWINS
            for long in RUNNER_LONG_FLAG_TWINS[base]
        }
        named = {(runner, long) for runner, long, _short in self.RUNNER_MAPPINGS}
        assert table == named, (
            "the runner twin table and the explicit mapping list differ: "
            "unpinned=%r named-but-absent=%r"
            % (sorted(table - named), sorted(named - table))
        )

    def test_the_runner_mapping_values_match_the_host_help(self):
        """The MAPPING VALUES are the host's own short forms.

        ``su --help`` / ``runuser --help`` on this host read each pair as
        ONE option (``-g, --group``), so the twin's short side must be the
        short form the binary prints — a retargeted value is a lie about
        the host even when the classification happens to agree.
        """
        for runner, long_flag, short_twin in self.RUNNER_MAPPINGS:
            kind = spawn_module._runner_flag_kind(runner, long_flag)
            assert kind == spawn_module._runner_flag_kind(runner, short_twin), (
                runner,
                long_flag,
                short_twin,
            )
            assert short_twin in (
                RUNNER_VALUE_FLAGS.get(runner, frozenset())
                | RUNNER_NON_VALUE_FLAGS.get(runner, frozenset())
            ), (runner, short_twin)

    def test_the_canonical_runner_tables_carry_the_short_forms_only(self):
        """The canonical runner tables are SHORT-ONLY — the visible
        shape of the reorg."""
        for base in sorted(RUNNER_VALUE_FLAGS):
            for flag in RUNNER_VALUE_FLAGS[base]:
                assert not flag.startswith("--"), (base, flag)
            for flag in RUNNER_NON_VALUE_FLAGS.get(base, frozenset()):
                assert not flag.startswith("--"), (base, flag)


class TestTheNamedResidualsArePinned:
    """THE NAMED RESIDUALS ARE PINNED — a name without a pin is an anecdote.

    **WHY THIS CLASS EXISTS (iteration 003, the escalated pass).**  The
    runbook's residual list names several classes that are ALLOWED today.
    A named-but-unpinned residual is exactly the evidence-traceability gap
    the lane's own standard forbids: nobody can re-derive the claim from the
    repository, so nobody can tell a closed class from a re-opened one.

    **THESE PINS DOCUMENT A RESIDUAL STATE — THEY ARE EXPECTED TO FLIP**
    when a follow-up lane closes the class they name.  The runbook residual
    MUST be updated in the SAME commit; that is what makes the flip loud.

    * the **TRANSPARENT-WRAPPER CANDIDATE** (B1) — an outer wrapper with an
      UNKNOWN flag, then an inner wrapper whose short flag coincides with
      the OUTER wrapper's VALUE flag.  The chase models FOUR payload classes
      and a transparent wrapper is not one of them, so the scan keeps the
      OUTER wrapper's base and swallows the unit-mint token as the inner
      flag's value.  Every pair is ALLOWED with EMPTY coverage flags, and
      **the controls are REFUSED** — which is what proves the mechanism
      rather than a general blindness.
    * the **VALUE-DIRECTION** shapes (R5) — a flag the guard calls
      value-taking, whose value the binary treats as OPTIONAL.
    * the **other named residuals** — `env -S`, the multi-argument `eval`,
      the lock wrapper with file + flag + command, the runner's long GROUP
      form with the bare USER word.
    """

    @staticmethod
    def _detector(name: str):
        return command_mints_unit if name == "unit-spawn" else command_is_root_fs_scan

    @staticmethod
    def _verdict(name: str, command: str) -> str:
        return "REFUSED" if TestTheNamedResidualsArePinned._detector(name)(command) else "ALLOWED"

    @pytest.mark.parametrize(
        "outer,inner,flag,why",
        TRANSPARENT_WRAPPER_CANDIDATE_PAIRS,
        ids=["%s-%s" % (row[0], row[1]) for row in TRANSPARENT_WRAPPER_CANDIDATE_PAIRS],
    )
    def test_the_transparent_wrapper_candidate_is_allowed_and_unreported(
        self, outer, inner, flag, why
    ):
        """The ATTACK is ALLOWED on the paired detector AND unreported."""
        for detector, script in (
            ("unit-spawn", "systemd-run --unit=escape true"),
            ("root-scan", "du -sh /"),
        ):
            attack = "%s --unknown %s %s %s" % (outer, inner, flag, script)
            assert self._verdict(detector, attack) == "ALLOWED", (
                "the transparent-wrapper candidate is no longer ALLOWED (%s): %r "
                "— if a follow-up lane closed the class, update the runbook "
                "residual in the SAME commit" % (detector, attack)
            )
            assert spawn_module.tripwire_coverage_flags(attack) == [], (
                "the class is now REPORTED for %r — update the runbook residual "
                "(it says the class is UNREPORTED)" % attack
            )

    @pytest.mark.parametrize(
        "outer,inner,flag,why",
        TRANSPARENT_WRAPPER_CANDIDATE_PAIRS,
        ids=["%s-%s" % (row[0], row[1]) for row in TRANSPARENT_WRAPPER_CANDIDATE_PAIRS],
    )
    def test_the_transparent_wrapper_candidate_controls_are_refused(
        self, outer, inner, flag, why
    ):
        """The controls prove the MECHANISM: remove either wrapper and the
        payload is seen again."""
        for detector, script in (
            ("unit-spawn", "systemd-run --unit=escape true"),
            ("root-scan", "du -sh /"),
        ):
            inner_gone = "%s --unknown %s %s" % (outer, flag, script)
            outer_gone = "%s %s %s" % (inner, flag, script)
            assert self._verdict(detector, inner_gone) == "REFUSED", (
                "the inner-wrapper-removed control is no longer REFUSED (%s): %r"
                % (detector, inner_gone)
            )
            assert self._verdict(detector, outer_gone) == "REFUSED", (
                "the outer-wrapper-removed control is no longer REFUSED (%s): %r"
                % (detector, outer_gone)
            )

    def test_the_pairs_are_the_five_measured_ones(self):
        """The count is pinned — the residual names FIVE pairs."""
        assert len(TRANSPARENT_WRAPPER_CANDIDATE_PAIRS) == 5, (
            TRANSPARENT_WRAPPER_CANDIDATE_PAIRS
        )

    def test_every_pair_flag_is_a_value_flag_of_the_outer_wrapper(self):
        """The mechanism's PRECONDITION: the outer wrapper must swallow the
        next token, or the shape is not the one the residual describes."""
        for outer, _inner, flag, _why in TRANSPARENT_WRAPPER_CANDIDATE_PAIRS:
            assert spawn_module._wrapper_flag_kind(outer, flag) == (
                spawn_module._FLAG_VALUE_NEXT
            ), (outer, flag)

    def test_every_pair_flag_is_a_no_value_flag_of_the_inner_wrapper(self):
        """The shape's REALITY: the inner binary does NOT consume the
        payload, so the unit mint is real on the host."""
        for _outer, inner, flag, _why in TRANSPARENT_WRAPPER_CANDIDATE_PAIRS:
            kind = spawn_module._wrapper_flag_kind(inner, flag)
            assert kind in (spawn_module._FLAG_NON_VALUE, spawn_module._FLAG_UNKNOWN), (
                inner,
                flag,
                kind,
            )

    @pytest.mark.parametrize(
        "klass,command,detector,expected",
        VALUE_DIRECTION_SHAPES,
        ids=[row[0].split(" — ")[0] for row in VALUE_DIRECTION_SHAPES],
    )
    def test_the_value_direction_shape_keeps_its_verdict(
        self, klass, command, detector, expected
    ):
        assert self._verdict(detector, command) == expected, (
            "%s: %r is %s, the residual says %s — if a follow-up lane "
            "re-classified the flag, update the runbook residual and the "
            "ENUMERATED matrix in the SAME commit"
            % (klass, command, self._verdict(detector, command), expected)
        )

    @pytest.mark.parametrize(
        "klass,command,detector,expected",
        OTHER_NAMED_RESIDUALS,
        ids=[row[0].split(" — ")[0] for row in OTHER_NAMED_RESIDUALS],
    )
    def test_the_other_named_residual_keeps_its_verdict(
        self, klass, command, detector, expected
    ):
        assert self._verdict(detector, command) == expected, (
            "%s: %r is %s, the residual says %s"
            % (klass, command, self._verdict(detector, command), expected)
        )

    def test_the_value_direction_class_is_unreported(self):
        """The class is UNREPORTED — stated like the depth cap."""
        for _klass, command, _detector, _expected in VALUE_DIRECTION_SHAPES:
            assert spawn_module.tripwire_coverage_flags(command) == [], command


class TestTheNamedResidualsAreClosed:
    """BLOCKER 1 — the residuals the approver named are CLOSED.

    * ``runuser root <cmd>`` — the bare USER word; the TAIL is the
      command line the shell runs (util-linux ``runuser`` /
      ``su`` semantics).
    * ``flock -c '<cmd>'`` and ``flock <file> -c '<cmd>'`` — the
      option's value is a COMMAND STRING run by a shell.
    """

    UNIT_COMMANDS = [
        "runuser root systemd-run --unit=escape true",
        "su root systemd-run --unit=escape true",
        "flock -c 'systemd-run --unit=escape true'",
        "flock /tmp/l -c 'systemd-run --unit=escape true'",
    ]

    ROOT_COMMANDS = [
        "runuser root du -sh /",
        "su root du -sh /",
        "flock -c 'du -sh /'",
        "flock /tmp/l -c 'du -sh /'",
    ]

    CONTROLS = [
        "runuser root",
        "su root",
        "runuser -u root",
        "su -l root",
        "flock -c 'echo hi'",
        "flock /tmp/l -c 'echo hi'",
        "flock -c 'du -sh /var/log'",
        "runuser root ls /var/log",
    ]

    @pytest.mark.parametrize("command", UNIT_COMMANDS)
    def test_the_residual_form_is_refused(self, command):
        assert command_mints_unit(command) != "", command

    @pytest.mark.parametrize("command", ROOT_COMMANDS)
    def test_the_residual_form_is_refused_by_the_root_scan(self, command):
        assert command_is_root_fs_scan(command) != "", command

    @pytest.mark.parametrize("command", CONTROLS)
    def test_the_benign_residual_forms_stay_allowed(self, command):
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
        # operand — two call sites beside the definition.  (The root-scan
        # detector carries its own inline chase, pinned below.)
        assert source.count("_payload_positions(") >= 3, (
            "the unit-spawn detector's candidate chase (and the lock-file "
            "operand chase) must both be wired"
        )
        # The root-scan detector's candidate chase goes through the shared
        # helper — ONE view of "a command that carries a payload" for both
        # detectors.
        assert "_root_fs_scan_at(" in source, (
            "the root-scan detector's own candidate chase is not wired"
        )
        assert "off, tool = _root_fs_scan_at(tokens, position, depth)" in source, (
            "the root-scan detector's candidate branch does not call the "
            "shared chase"
        )

    def test_the_payload_context_is_shared_by_both_detectors(self):
        """ONE view of "a command that carries a payload"."""
        source = self._source()
        assert "_payload_context(" in source
        assert source.count("_payload_context(") >= 3, (
            "the shared payload context must be wired into both detectors"
        )

    def test_the_long_flag_twin_table_is_present(self):
        """The long forms are classified like their short twins."""
        source = self._source()
        assert "WRAPPER_LONG_FLAG_TWINS" in source
        assert "WRAPPER_LONG_FLAG_TWINS.get(base, {})" in source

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
