# ENSEMBLE-32: platform-fixture rationale — see docs/runbooks/ram-guard-and-unit-bounds.md "Test-platform census"
"""F1 — THE MUTATION MATRIX, EXECUTABLE IN-REPO (iteration 005).

**WHY THIS FILE EXISTS.**  A matrix that only exists in prose cannot fail
and therefore cannot prove anything.  The scratchpad harness proved the
lane's legs; this file LANDS the matrix IN-REPO, where a change to the
guard breaks it.

**THE MODULE UNDER TEST IS A COPY.**  The source is copied into a tmp
dir, its RELATIVE imports are rewritten to absolute ones, the NAMED
textual mutation is applied, and the COPY is imported with
``importlib.import_module`` + ``importlib.reload`` — NEVER
``import daemon.tools.bash as b``: that binds the StructuredTool, not the
module, and yields a FALSE GREEN.

**EVERY LEG ASSERTS**

* the INTERCEPTION COUNTER is > 0 — BEFORE the pin verdicts are read, so
  a leg whose module refuses nothing cannot report a false green;
* the EXPECTED legs (the mutated family/class) FAIL;
* the other legs stay GREEN — PER-FAMILY DISCRIMINATION: a root-scan
  mutation must not break the unit-spawn pins and vice versa;
* the source is restored BYTE-EXACT (the copy's sha256 AND the
  repository's own sha256).

**THE CLASSES.**  One leg per class per detector: the attached-value
grammar (short and long), the runner's command string, the lock file's
operand, the ``flock -c`` command string, the long-flag twin, the
runner's bare-user tail, and the two candidate-chase classes of
iteration 005.
"""

from __future__ import annotations

import hashlib
import importlib
import re
import subprocess
import sys
from pathlib import Path

import pytest

from daemon.services.ram_guard import spawn as spawn_module

#: The module under test — its SOURCE is never written by this file.
SPAWN_PATH = Path(spawn_module.__file__)
REPO_ROOT = Path(__file__).resolve().parents[3]

#: The two scripts — one that MINTS A UNIT (the unit-spawn detector) and
#: one that NAMES THE ROOT (the root-scan detector).
UNIT_SCRIPT = "systemd-run --unit=escape true"
ROOT_SCRIPT = "du -sh /"

#: The detector of each family.
DETECTORS = {
    "unit-spawn": "command_mints_unit",
    "root-scan": "command_is_root_fs_scan",
}

#: ``(family, klass, command)`` — THE PIN SET.  Every row is a payload
#: that MUST be refused by its family; the mutation legs assert which
#: rows a named mutation breaks.
PIN_ROWS = [
    # ── the attached-value grammar (the short cluster and the long `=`) ──
    # The SUBSTITUTION shape: it is the shape the grammar alone carries —
    # the candidate net (the token after an UNKNOWN flag is a CANDIDATE
    # and a candidate is a COMMAND position) covers the other shapes.
    ("unit-spawn", "attached-short", "nice -n5 sh -c '%s'" % UNIT_SCRIPT),
    ("root-scan", "attached-short", "nice -n5 $(%s)" % ROOT_SCRIPT),
    (
        "unit-spawn",
        "attached-long",
        "timeout --signal=9 sh -c '%s'" % UNIT_SCRIPT,
    ),
    ("root-scan", "attached-long", "env --chdir=5 $(%s)" % ROOT_SCRIPT),
    # ── the RUNNER's command string ──
    ("unit-spawn", "runner", "su -c '%s'" % UNIT_SCRIPT),
    ("root-scan", "runner", "su -c '%s'" % ROOT_SCRIPT),
    # ── the LOCK FILE's operand ──
    ("unit-spawn", "lock-file", "flock /tmp/l %s" % UNIT_SCRIPT),
    ("root-scan", "lock-file", "flock /tmp/l %s" % ROOT_SCRIPT),
    # ── the LOCK FILE's `-c` command string ──
    ("unit-spawn", "lock-file-c", "flock -c '%s'" % UNIT_SCRIPT),
    ("root-scan", "lock-file-c", "flock -c '%s'" % ROOT_SCRIPT),
    # ── the CANDIDATE chase (iteration 005) ──
    (
        "unit-spawn",
        "candidate-runner",
        "nice --unknown su -c '%s'" % UNIT_SCRIPT,
    ),
    ("root-scan", "candidate-runner", "nice --unknown su -c '%s'" % ROOT_SCRIPT),
    (
        "unit-spawn",
        "candidate-lock-file",
        "nice --unknown flock /tmp/l %s" % UNIT_SCRIPT,
    ),
    (
        "root-scan",
        "candidate-lock-file",
        "nice --unknown flock /tmp/l %s" % ROOT_SCRIPT,
    ),
    # ── the LONG-FLAG TWIN (iteration 005) ──
    ("unit-spawn", "long-twin", "sudo --non-interactive su -c '%s'" % UNIT_SCRIPT),
    ("root-scan", "long-twin", "sudo --non-interactive $(%s)" % ROOT_SCRIPT),
    # ── the RUNNER's bare-user tail (iteration 005) ──
    ("unit-spawn", "runner-bare-user", "runuser root %s" % UNIT_SCRIPT),
    ("root-scan", "runner-bare-user", "runuser root %s" % ROOT_SCRIPT),
]

#: The classes, per family — the shape the matrix covers.
CLASSES = sorted({(family, klass) for family, klass, _command in PIN_ROWS})

#: ``(leg name, the source text to replace, its replacement, the classes
#: the leg must break)`` — the MUTATION MATRIX.  The anchors are UNIQUE
#: in the source (the leg asserts it).
MUTATIONS = [
    # ── the SHARED grammar — both families break together ──
    (
        "A1-the-short-cluster-attached-value",
        """                if offset + 1 == len(cluster):
                    return _FLAG_VALUE_NEXT
                return _FLAG_VALUE_ATTACHED""",
        """                if offset + 1 == len(cluster):
                    return _FLAG_VALUE_NEXT
                return _FLAG_UNKNOWN  # MUTATION: the attached value is not recognised""",
        [("root-scan", "attached-short")],
    ),
    (
        "A2-the-long-equals-attached-value",
        """        name, separator, _value = flag.partition("=")
        if separator:
            return _FLAG_VALUE_ATTACHED""",
        """        name, separator, _value = flag.partition("=")
        if separator:
            return _FLAG_UNKNOWN  # MUTATION: the attached value is not recognised""",
        [("root-scan", "attached-long")],
    ),
    (
        "J-the-long-flag-twin-is-not-recognised",
        """        twin = twins.get(name)
        if twin is not None:
            # The long form IS its short twin — the same classification.
            return _flag_kind(base, twin, value_flags, non_value_flags, twins)""",
        """        twin = twins.get(name)
        if twin is not None:
            # MUTATION: the long form is not classified like its short twin
            return _FLAG_UNKNOWN""",
        [("root-scan", "long-twin")],
    ),
    # ── the UNIT-SPAWN legs — the root-scan pins stay GREEN ──
    (
        "B-the-unit-spawn-candidate-chase",
        """            for position in extra_positions:
                positions.extend(
                    _payload_positions(tokens, position, depth, unscanned)
                )""",
        """            for position in extra_positions:
                pass  # MUTATION: the candidate chase is removed""",
        [("unit-spawn", "candidate-runner"), ("unit-spawn", "candidate-lock-file")],
    ),
    (
        "D-the-unit-spawn-runner-chase",
        """        if base in TRIPWIRE_COMMAND_STRING_RUNNERS:
            # `su -c '<cmd>'` / `runuser -u root -c '<cmd>'` — the payload is
            # a COMMAND STRING run by a shell: recurse into it (the bash
            # lane's `_systemctl_guard` does the same for the same runners).
            script = (
                _command_string_runner_script(tokens, index + 1)
                if depth < TRIPWIRE_MAX_DEPTH
                else None
            )""",
        """        if False and base in TRIPWIRE_COMMAND_STRING_RUNNERS:  # MUTATION
            script = (
                _command_string_runner_script(tokens, index + 1)
                if depth < TRIPWIRE_MAX_DEPTH
                else None
            )""",
        [("unit-spawn", "runner"), ("unit-spawn", "runner-bare-user"), ("unit-spawn", "long-twin")],
    ),
    (
        "F-the-unit-spawn-lock-file-operand",
        """            if (
                base in TRIPWIRE_OPERAND_PREFIX_WRAPPERS
                and index < len(tokens)
                and not tokens[index].startswith("-")
            ):""",
        """            if (
                False  # MUTATION: the lock file is not skipped
                and base in TRIPWIRE_OPERAND_PREFIX_WRAPPERS
                and index < len(tokens)
                and not tokens[index].startswith("-")
            ):""",
        [("unit-spawn", "lock-file")],
    ),
    (
        "H-the-unit-spawn-flock-command-string",
        """            script = (
                _operand_wrapper_command_string(tokens, index)
                if depth < TRIPWIRE_MAX_DEPTH
                else None
            )""",
        """            script = None  # MUTATION: the `flock -c` payload is not chased""",
        [("unit-spawn", "lock-file-c")],
    ),
    (
        "K-the-unit-spawn-runner-bare-user-tail",
        """            if depth < TRIPWIRE_MAX_DEPTH:
                tail = _runner_tail(tokens, index)
                if tail:""",
        """            if depth < TRIPWIRE_MAX_DEPTH:
                tail = None  # MUTATION: the bare-user tail is not chased
                if tail:""",
        [("unit-spawn", "runner-bare-user")],
    ),
    # ── the ROOT-SCAN legs — the unit-spawn pins stay GREEN ──
    (
        "C-the-root-scan-candidate-chase",
        """        off, tool = _root_fs_scan_at(tokens, position, depth)
        if off:
            return off, tool""",
        """        off, tool = ("", "")  # MUTATION: the candidate chase is removed
        if off:
            return off, tool""",
        [("root-scan", "candidate-runner"), ("root-scan", "candidate-lock-file")],
    ),
    (
        "E-the-root-scan-runner-chase",
        """    elif base in TRIPWIRE_COMMAND_STRING_RUNNERS:
        script = _command_string_runner_script(tokens, i + 1)""",
        """    elif base in TRIPWIRE_COMMAND_STRING_RUNNERS:
        script = None  # MUTATION: the runner's command string is not chased""",
        [("root-scan", "runner")],
    ),
    (
        "G-the-root-scan-lock-file-operand",
        """        if (
            base in TRIPWIRE_OPERAND_PREFIX_WRAPPERS
            and i < n
            and not tokens[i].startswith("-")
        ):""",
        """        if (
            False  # MUTATION: the lock file is not skipped
            and base in TRIPWIRE_OPERAND_PREFIX_WRAPPERS
            and i < n
            and not tokens[i].startswith("-")
        ):""",
        [("root-scan", "lock-file")],
    ),
    (
        "I-the-root-scan-flock-command-string",
        """            script = (
                _operand_wrapper_command_string(tokens, wrapper_index)
                if depth < TRIPWIRE_MAX_DEPTH
                else None
            )""",
        """            script = None  # MUTATION: the `flock -c` payload is not chased""",
        [("root-scan", "lock-file-c")],
    ),
    (
        "L-the-root-scan-runner-bare-user-tail",
        """            tail = _runner_tail(tokens, wrapper_index)
            if tail:""",
        """            tail = None  # MUTATION: the bare-user tail is not chased
            if tail:""",
        [("root-scan", "runner-bare-user")],
    ),
]

#: The relative imports → absolute ones (the copy is imported standalone).
RELATIVE_IMPORT_RE = re.compile(r"^from \.([\w.]+) import", re.MULTILINE)


def sha256_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def detector_for(module, family: str):
    """The family's detector — the attribute of the module UNDER TEST."""
    return getattr(module, DETECTORS[family])


def run_pin_set(module) -> tuple:
    """``(failed rows, counters by family)`` — the pin set against a module.

    A row FAILS when its detector does NOT refuse the row's command.
    """
    failed = []
    counters = {}
    for family, klass, command in PIN_ROWS:
        refused = bool(detector_for(module, family)(command))
        counters[family] = counters.get(family, 0) + int(refused)
        if not refused:
            failed.append((family, klass, command))
    return failed, counters


def build_mutant(tmp_path: Path, index: int, old: str, new: str) -> tuple:
    """Copy the module, apply the mutation, import the COPY.

    Returns ``(module, copy path, original bytes)``.
    """
    original = SPAWN_PATH.read_bytes()
    source = original.decode("utf-8")
    assert source.count(old) == 1, (
        "the mutation anchor is not UNIQUE in the source: %d occurrences"
        % source.count(old)
    )
    mutated = source.replace(old, new)
    assert mutated != source, "the mutation did not apply"
    mutated = RELATIVE_IMPORT_RE.sub(
        r"from daemon.services.ram_guard.\1 import", mutated
    )
    module_name = "ram_guard_spawn_mutant_%02d" % index
    copy_dir = tmp_path / module_name
    copy_dir.mkdir(parents=True, exist_ok=True)
    copy_path = copy_dir / (module_name + ".py")
    copy_path.write_text(mutated, encoding="utf-8")
    sys.path.insert(0, str(copy_dir))
    try:
        module = importlib.import_module(module_name)
        module = importlib.reload(module)
    finally:
        sys.path.remove(str(copy_dir))
    return module, copy_path, original


class TestThePinSetIsReal:
    """The pin set is a PIN SET — every row is refused by the real module."""

    def test_the_pin_set_is_not_empty(self):
        assert len(PIN_ROWS) >= 18, len(PIN_ROWS)
        assert len(CLASSES) >= 18, CLASSES

    @pytest.mark.parametrize(
        "family,klass,command",
        PIN_ROWS,
        ids=["%s-%s" % (row[0], row[1]) for row in PIN_ROWS],
    )
    def test_the_row_is_refused_by_the_real_module(self, family, klass, command):
        assert detector_for(spawn_module, family)(command) != "", (
            "the pin set's row is not refused by the real module: %r" % command
        )

    def test_the_mutation_anchors_are_unique(self):
        source = SPAWN_PATH.read_text(encoding="utf-8")
        for name, old, _new, _classes in MUTATIONS:
            assert source.count(old) == 1, (
                "the mutation anchor of %s is not unique: %d occurrences"
                % (name, source.count(old))
            )


class TestTheMutationLegs:
    """THE MATRIX — every leg mutates, proves, discriminates, restores."""

    @pytest.mark.parametrize(
        "name,old,new,classes",
        MUTATIONS,
        ids=[leg[0] for leg in MUTATIONS],
    )
    def test_the_leg_discriminates_its_own_class_only(
        self, tmp_path, name, old, new, classes
    ):
        original_sha = sha256_bytes(SPAWN_PATH.read_bytes())
        module, copy_path, original = build_mutant(tmp_path, 0, old, new)
        try:
            # (iii) the INTERCEPTION COUNTER — asserted BEFORE the pin
            # verdicts are read: a module that refuses nothing would make
            # every leg a FALSE GREEN.
            failed, counters = run_pin_set(module)
            assert sum(counters.values()) > 0, (
                "%s: the interception counter is 0 — the detector family is "
                "NOT live under the mutation" % name
            )
            failed_classes = {(family, klass) for family, klass, _c in failed}
            expected = set(classes)
            # (i) the EXPECTED legs fail
            missing = expected - failed_classes
            assert not missing, (
                "%s: the mutation was NOT discriminated — these legs still "
                "pass: %s" % (name, sorted(missing))
            )
            # (ii) the other legs stay GREEN — PER-FAMILY DISCRIMINATION
            unexpected = failed_classes - expected
            assert not unexpected, (
                "%s: the mutation broke legs OUTSIDE its class (the "
                "per-family discrimination failed): %s"
                % (name, sorted(unexpected))
            )
        finally:
            # (iv) the byte-exact restore — the copy goes back to the
            # repository's bytes, and the repository's own file never moved.
            copy_path.write_bytes(original)
            assert sha256_bytes(copy_path.read_bytes()) == sha256_bytes(original)
            assert sha256_bytes(SPAWN_PATH.read_bytes()) == original_sha
            sys.modules.pop(module.__name__, None)

    def test_every_class_has_a_leg(self):
        """Every (family, class) of the pin set is covered by a named leg.

        **THE MASKED PAIRS.**  Two pairs are NOT covered by a leg, and
        the reason is MEASURED, not assumed: the unit-spawn detector
        defends the attached-value grammar TWICE — the token after an
        UNKNOWN flag is a CANDIDATE, and a candidate is a COMMAND
        position, so the payload is seen even when the GRAMMAR mutation
        removes the attached-value recognition.  The root-scan detector
        has no such second net, so the shared-grammar legs discriminate
        THERE.  A leg that claimed to break the unit-spawn rows would be
        a lie.
        """
        covered = set()
        for _name, _old, _new, classes in MUTATIONS:
            covered |= set(classes)
        pin_classes = {(family, klass) for family, klass, _c in PIN_ROWS}
        masked = {
            ("unit-spawn", "attached-short"),
            ("unit-spawn", "attached-long"),
        }
        assert (pin_classes - covered) <= masked, sorted(
            (pin_classes - covered) - masked
        )
        assert pin_classes - masked <= covered


class TestTheLanePinFileFailsUnderAMutation:
    """THE LANE'S OWN PIN FILE, run against a MUTATED module.

    The compact matrix above proves the per-family discrimination; this
    leg proves the REAL pin file — the lane's own behavioural pins — fails
    under a mutation, with pytest's own FAIL lines.
    """

    #: The leg: the unit-spawn candidate chase is removed.
    LEG = MUTATIONS[3]

    PLUGIN = '''\
"""Patch the ram-guard module with the MUTANT copy (the pin file imports
the module's NAMES, so the patch must happen BEFORE the pin file is
imported)."""
import importlib

_mutant = importlib.import_module("%(module)s")
_real = importlib.import_module("daemon.services.ram_guard.spawn")
for _name in dir(_mutant):
    if _name.startswith("__"):
        continue
    setattr(_real, _name, getattr(_mutant, _name))
'''

    def test_the_lane_pin_file_fails(self, tmp_path):
        name, old, new, _classes = self.LEG
        module, copy_path, _original = build_mutant(tmp_path, 90, old, new)
        module_name = module.__name__
        plugin_path = copy_path.parent / "ram_guard_mutant_plugin.py"
        plugin_path.write_text(self.PLUGIN % {"module": module_name}, encoding="utf-8")
        env = {
            "PATH": "/usr/local/bin:/usr/bin:/bin",
            "HOME": str(Path.home()),
            "PYTHONPATH": "%s:%s" % (copy_path.parent, REPO_ROOT),
            "PYTHONDONTWRITEBYTECODE": "1",
        }
        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "pytest",
                "tests/unit/services/test_ram_guard_payload_grammar.py",
                "-p",
                "ram_guard_mutant_plugin",
                "-p",
                "no:cacheprovider",
                "-q",
                "--timeout=60",
                "--basetemp=%s" % (tmp_path / "pytest"),
            ],
            cwd=str(REPO_ROOT),
            env=env,
            capture_output=True,
            text=True,
        )
        failures = [
            line for line in proc.stdout.splitlines() if line.startswith("FAILED")
        ]
        assert failures, (
            "the lane's pin file did NOT fail under the mutation — the leg "
            "would be a false green:\n%s" % proc.stdout[-2000:]
        )
        assert "candidate" in "\n".join(failures), (
            "the pin file failed, but not on the candidate chase:\n%s"
            % "\n".join(failures)
        )
