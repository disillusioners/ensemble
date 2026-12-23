#!/usr/bin/env python3
"""The F1 PAYLOAD-GRAMMAR DIFFERENTIAL — the base module vs the tip module.

**WHY THIS FILE EXISTS (the approver's note N5).**  The lane's receipt
quoted a base-vs-tip differential — "the base missed 100 of the family
rows", "the base missed 16 of the shape rows", "the base's 21
iteration-005 classes were all ALLOWED" — but the harness that produced
those numbers lived ONLY in the evidence directory.  A number nobody can
re-derive from the repository is a claim, not a measurement: the
house standard is that every number in the runbook is reproducible from
the tree it describes.  This harness IS that reproduction, and it reads
the CORPORA FROM THE REPOSITORY
(``tests/unit/services/ram_guard_payload_grammar_corpus.py`` and
``tests/unit/services/test_ram_guard_payload_grammar_fuzz.py``), so the
numbers cannot drift away from the fixtures they describe.

**THE COUNTING CONVENTION IS LABELLED, NOT ASSUMED.**  Two conventions
appear in the lane's documents and they are NOT the same number:

* **DISTINCT COMMANDS** — the runbook's ``1188`` (iteration 003) and
  ``1371`` (iteration 004): every distinct command string in the fuzz
  corpora, counted once.
* **DETECTOR INVOCATIONS** — the receipt's ``1767``: the same corpora,
  but the two CONTROL corpora (the repo pack corpus and the named
  controls) are measured against BOTH detectors and so are counted
  twice, and the iteration-005 class set is added (21 commands).

  ``832`` (the 416 shape rows with their twins) ``+ 164`` (the 82 family
  rows with their twins) ``+ 21`` (the classes) ``+ 658`` (the 329 repo
  commands x 2 detectors) ``+ 92`` (the 46 named controls x 2 detectors)
  ``= 1767``.  The runbook's ``1371`` is the same corpora WITHOUT the
  class set and with each control corpus counted once.

Both totals are printed by this harness, each labelled, so a reader never
has to guess which one a document quotes.

**THE BASE ASYMMETRY IS STATED, NOT HIDDEN.**  The oldest pre-fix module
(``449fa5aa1``) has **NO root-scan detector at all** — the tripwire was
unit-spawn-only then — so the base half of a differential against it
covers the unit-spawn rows only.  This harness says so on the output
rather than silently measuring half the matrix.

**THE BASE MODULE IS LOADED FROM THE GIT OBJECT STORE** (``git show
<base>:daemon/services/ram_guard/spawn.py``) with its relative imports
rewritten to absolute ones, and imported from a TEMP DIRECTORY — the
working tree is never modified.  The base's SIBLING modules (constants,
reasons, errors, platform) are the TIP's: only ``spawn.py`` is taken from
the base revision, which is the module under comparison.

Usage::

    ./.venv/bin/python scripts/ram_guard_payload_grammar_differential.py
    ./.venv/bin/python scripts/ram_guard_payload_grammar_differential.py \\
        --base ee418c084 --json /tmp/differential.json

Exit codes: 0 = the tip is clean, 1 = the tip regressed (a miss, a false
refusal, or a repo-corpus verdict change), 2 = the harness could not
run (no git, no base revision, no corpora).
"""

from __future__ import annotations

import argparse
import importlib
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from daemon.services.ram_guard import spawn as tip_module  # noqa: E402
from tests.unit.services.ram_guard_payload_grammar_corpus import (  # noqa: E402
    ITERATION_005_CLASSES,
    NAMED_CONTROLS,
    OPERAND_SAMPLE,
    PAYLOAD_SHAPES,
    SAMPLE_VALUE,
    SCRIPTS,
    family_rows,
)
from tests.unit.services.test_ram_guard_payload_grammar_fuzz import (  # noqa: E402
    attached_forms,
    repo_pack_commands,
)

SPAWN_REL = "daemon/services/ram_guard/spawn.py"

#: The relative imports are rewritten to absolute ones so the extracted
#: base module can be imported outside its package.
RELATIVE_IMPORT_RE = re.compile(r"^from \.([\w.]+) import", re.MULTILINE)
BARE_RELATIVE_IMPORT_RE = re.compile(r"^from \. import", re.MULTILINE)

#: The receipt's differential base — a revision ON THIS BRANCH, so the
#: object it needs is in the repository (not in a scratchpad).
#:
#: ``449fa5aa1`` is the ORIGINAL pre-fix module: it has **NO root-scan
#: detector** (the tripwire was unit-spawn-only then), so the base half
#: of the differential covers the unit-spawn rows only — the asymmetry
#: the harness states on its output.  It is the base the receipt's
#: numbers were measured against:
#:
#: * the shape set: **100** attached misses + **4** control breaks
#:   (the twins) — the "100" is the UNIT-SPAWN half of the runbook's
#:   "300 of the 416" (the other 200 are root-scan rows, invisible to a
#:   base that has no root-scan detector);
#: * the class set: **12** misses.
#:
#: The receipt reported those as a single "16" (12 class + 4 twin) plus
#: the "100"; the harness prints them in their own buckets so no reader
#: has to reconstruct a total by hand.
DEFAULT_BASE = "449fa5aa1"


def load_base(revision: str):
    """The base module, extracted from the git object store and imported.

    READ-ONLY over the working tree: the module is written to a TEMP
    DIRECTORY and imported from there.
    """
    proc = subprocess.run(
        ["git", "show", "%s:%s" % (revision, SPAWN_REL)],
        cwd=str(REPO),
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise SystemExit(
            "cannot read %s:%s — %s" % (revision, SPAWN_REL, proc.stderr.strip())
        )
    source = RELATIVE_IMPORT_RE.sub(
        r"from daemon.services.ram_guard.\1 import", proc.stdout
    )
    source = BARE_RELATIVE_IMPORT_RE.sub(
        "from daemon.services.ram_guard import", source
    )
    name = "ram_guard_spawn_base_%s" % re.sub(r"\W", "_", revision)
    directory = Path(tempfile.mkdtemp(prefix="ram-guard-diff-"))
    (directory / (name + ".py")).write_text(source, encoding="utf-8")
    sys.path.insert(0, str(directory))
    try:
        module = importlib.import_module(name)
        module = importlib.reload(module)
    finally:
        sys.path.remove(str(directory))
    return module


def has_root_scan(module) -> bool:
    """Whether the module carries the ROOT-SCAN detector at all."""
    return callable(getattr(module, "command_is_root_fs_scan", None))


def verdict(module, detector: str, command: str) -> bool:
    """The module's verdict for the command under the detector."""
    if detector == "unit-spawn":
        return bool(module.command_mints_unit(command))
    return bool(module.command_is_root_fs_scan(command))


def shape_rows() -> list:
    """``(detector, key, attached, twin)`` — the 416-row shape set."""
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


def measure(module) -> dict:
    """Every corpus, measured against ONE module.

    The buckets are the ones the receipt used:

    * ``shape`` — the 416-row shape set.  ``misses`` = the ATTACHED form
      was not refused; ``control_breaks`` = the SPACE-SEPARATED TWIN was
      not refused (the twin is the control: it was always refused, so a
      break there is the module regressing on the easy form).
    * ``family`` — the 82-row family set, the same split.
    * ``classes`` — the iteration-005 class set, one command each.
    * ``repo`` — the repo pack corpus, measured against BOTH detectors
      (detector invocations).  A refusal here is a FALSE REFUSAL of the
      repository's own commands.
    * ``controls`` — the named controls, measured against BOTH detectors.

    A base module with NO root-scan detector measures the unit-spawn
    rows only — the asymmetry is recorded in ``root_scan_absent``.
    """
    shapes = shape_rows()
    families = family_rows()
    repo = repo_pack_commands()
    controls = list(NAMED_CONTROLS)

    root_scan = has_root_scan(module)
    result = {
        "root_scan_absent": not root_scan,
        "shape_rows": len(shapes),
        "family_rows": len(families),
        "class_rows": len(ITERATION_005_CLASSES),
        "repo_commands": len(repo),
        "controls": len(controls),
        "shape_misses": [],
        "shape_control_breaks": [],
        "family_misses": [],
        "family_control_breaks": [],
        "class_misses": [],
        "repo_refusals": [],
        "control_refusals": [],
        "skipped_root_scan_rows": 0,
    }

    for detector, key, attached, twin in shapes:
        if detector == "root-scan" and not root_scan:
            result["skipped_root_scan_rows"] += 1
            continue
        if not verdict(module, detector, twin):
            result["shape_control_breaks"].append((detector, key, attached, twin))
        if not verdict(module, detector, attached):
            result["shape_misses"].append((detector, key, attached, twin))

    for family, key, command, twin in families:
        detector = "unit-spawn" if key.split("|")[1] == "unit-spawn" else "root-scan"
        if detector == "root-scan" and not root_scan:
            result["skipped_root_scan_rows"] += 1
            continue
        if not verdict(module, detector, twin):
            result["family_control_breaks"].append((detector, family, command, twin))
        if not verdict(module, detector, command):
            result["family_misses"].append((detector, family, command, twin))

    for klass, command in ITERATION_005_CLASSES:
        detector = "unit-spawn" if "systemd-run" in command else "root-scan"
        if detector == "root-scan" and not root_scan:
            result["skipped_root_scan_rows"] += 1
            continue
        if not verdict(module, detector, command):
            result["class_misses"].append((klass, detector, command))

    for command in repo:
        for detector in ("unit-spawn", "root-scan"):
            if detector == "root-scan" and not root_scan:
                continue
            if verdict(module, detector, command):
                result["repo_refusals"].append((detector, command))

    for command in controls:
        for detector in ("unit-spawn", "root-scan"):
            if detector == "root-scan" and not root_scan:
                continue
            if verdict(module, detector, command):
                result["control_refusals"].append((detector, command))

    return result


def verdict_map(module) -> dict:
    """``command -> {"unit-spawn": bool|None, "root-scan": bool|None}``.

    ``None`` means **NOT MEASURED** — the module has no such detector
    (the oldest pre-fix module is unit-spawn-only).  A slot that one
    side cannot measure is NOT a verdict change: the base half of such
    a differential simply does not cover those rows, and the harness
    reports the uncovered rows as a COUNT rather than as changes.

    The verdict map is the CHANGE surface: the differential reports the
    commands whose verdict differs between the two sides.
    """
    verdicts = {}

    def record(detector: str, command: str) -> None:
        slot = verdicts.setdefault(
            command, {"unit-spawn": None, "root-scan": None}
        )
        if detector == "root-scan" and not has_root_scan(module):
            return
        slot[detector] = verdict(module, detector, command)

    for detector, _key, attached, twin in shape_rows():
        for command in (attached, twin):
            record(detector, command)
    for _family, key, command, twin in family_rows():
        detector = "unit-spawn" if key.split("|")[1] == "unit-spawn" else "root-scan"
        for candidate in (command, twin):
            record(detector, candidate)
    for _klass, command in ITERATION_005_CLASSES:
        detector = "unit-spawn" if "systemd-run" in command else "root-scan"
        record(detector, command)
    for command in repo_pack_commands():
        for detector in ("unit-spawn", "root-scan"):
            record(detector, command)
    for command in NAMED_CONTROLS:
        for detector in ("unit-spawn", "root-scan"):
            record(detector, command)
    return verdicts


def totals(measured: dict) -> dict:
    """The two COUNTING CONVENTIONS, each labelled.

    * ``detector_invocations`` — the receipt's convention: the two
      CONTROL corpora are measured against BOTH detectors and so are
      counted twice.
    * ``distinct_commands`` — the runbook's convention: every distinct
      command string once.
    """
    shape = measured["shape_rows"]
    family = measured["family_rows"]
    classes = measured["class_rows"]
    repo = measured["repo_commands"]
    controls = measured["controls"]
    return {
        "detector_invocations": (
            2 * shape + 2 * family + classes + 2 * repo + 2 * controls
        ),
        "distinct_commands": shape * 2 + family * 2 + classes + repo + controls,
        "shape_rows": shape,
        "family_rows": family,
        "class_rows": classes,
        "repo_commands": repo,
        "controls": controls,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default=DEFAULT_BASE, help="the base revision")
    parser.add_argument("--json", default=None, help="write the report as JSON")
    args = parser.parse_args()

    try:
        base = load_base(args.base)
    except SystemExit as error:
        print("HARNESS ERROR: %s" % error)
        return 2

    tip = tip_module
    print("F1 PAYLOAD-GRAMMAR DIFFERENTIAL (in-repo harness)")
    print("  base revision : %s" % args.base)
    print("  base module   : %s" % base.__file__)
    print("  tip module    : %s" % tip.__file__)
    print("")
    print("  COUNTING CONVENTION — two numbers, two meanings:")
    print("    DISTINCT COMMANDS     — every command string once (the runbook's 1188 / 1371)")
    print("    DETECTOR INVOCATIONS  — the two control corpora measured against BOTH")
    print("                            detectors and counted twice (the receipt's 1767)")
    print("")

    base_measured = measure(base)
    tip_measured = measure(tip)

    if base_measured["root_scan_absent"]:
        print(
            "  BASE ASYMMETRY — the base module has NO ROOT-SCAN DETECTOR:"
            " its half is UNIT-SPAWN-ONLY (%d root-scan rows skipped)."
            % base_measured["skipped_root_scan_rows"]
        )
    if tip_measured["root_scan_absent"]:
        print("  BASE ASYMMETRY — the TIP has no root-scan detector either.")
    print("")

    base_totals = totals(base_measured)
    tip_totals = totals(tip_measured)

    for label, measured, counted in (
        ("BASE", base_measured, base_totals),
        ("TIP ", tip_measured, tip_totals),
    ):
        print("=== %s ===" % label)
        print(
            "  size — shape set %d rows | family set %d rows | classes %d rows"
            " | repo corpus %d commands | named controls %d commands"
            % (
                counted["shape_rows"],
                counted["family_rows"],
                counted["class_rows"],
                counted["repo_commands"],
                counted["controls"],
            )
        )
        print(
            "  size — DETECTOR INVOCATIONS %d | DISTINCT COMMANDS %d"
            % (counted["detector_invocations"], counted["distinct_commands"])
        )
        print(
            "  shape set     — misses %d | control breaks %d"
            % (len(measured["shape_misses"]), len(measured["shape_control_breaks"]))
        )
        print(
            "  family set    — misses %d | control breaks %d"
            % (len(measured["family_misses"]), len(measured["family_control_breaks"]))
        )
        print("  class set     — misses %d" % len(measured["class_misses"]))
        print(
            "  repo corpus   — refusals %d | named controls — refusals %d"
            % (len(measured["repo_refusals"]), len(measured["control_refusals"]))
        )
        print("")

    # ── the CHANGE surface ──
    base_verdicts = verdict_map(base)
    tip_verdicts = verdict_map(tip)
    changed = []
    uncovered = 0
    for command in sorted(set(base_verdicts) | set(tip_verdicts)):
        before = base_verdicts.get(command, {"unit-spawn": None, "root-scan": None})
        after = tip_verdicts.get(command, {"unit-spawn": None, "root-scan": None})
        for detector in ("unit-spawn", "root-scan"):
            if before[detector] is None or after[detector] is None:
                # One side cannot measure this slot (the base has no
                # root-scan detector) — it is NOT a verdict change.
                if before[detector] is not None or after[detector] is not None:
                    uncovered += 1
                continue
            if before[detector] != after[detector]:
                changed.append((command, detector, before[detector], after[detector]))

    print("=== THE DIFFERENTIAL (base -> tip) ===")
    print("  commands compared      : %d" % len(set(base_verdicts) | set(tip_verdicts)))
    print("  verdict CHANGES        : %d" % len(changed))
    for command, detector, before_value, after_value in changed:
        print(
            "    CHANGED %r  %s %s->%s"
            % (command, detector, before_value, after_value)
        )
    if uncovered:
        print(
            "  NOT COMPARABLE slots   : %d  (one side has no such detector — "
            "the base half does not cover those rows)" % uncovered
        )
    print("")

    regressions = (
        len(tip_measured["shape_misses"])
        + len(tip_measured["shape_control_breaks"])
        + len(tip_measured["family_misses"])
        + len(tip_measured["family_control_breaks"])
        + len(tip_measured["class_misses"])
        + len(tip_measured["repo_refusals"])
        + len(tip_measured["control_refusals"])
    )
    print("=== VERDICT ===")
    print("  tip misses / false refusals : %d  (must be 0)" % regressions)
    print(
        "  tip shape-set misses %d | family-set misses %d | class misses %d"
        % (
            len(tip_measured["shape_misses"]),
            len(tip_measured["family_misses"]),
            len(tip_measured["class_misses"]),
        )
    )
    print(
        "  base shape-set misses %d | base family-set misses %d | base class misses %d"
        % (
            len(base_measured["shape_misses"]),
            len(base_measured["family_misses"]),
            len(base_measured["class_misses"]),
        )
    )
    # ── THE EXIT CONTRACT (iteration 003) ──
    # The runbook credits this harness with exiting non-zero on a
    # REPO-CORPUS VERDICT CHANGE, and the count used to be computed for the
    # printout only — so that leg of the contract was UNREACHABLE.  The
    # repo-corpus change count is now PART of the exit contract, and the
    # contract is printed as its own line so the claim is checkable.
    repo_commands = set(repo_pack_commands())
    repo_corpus_changes = [row for row in changed if row[0] in repo_commands]
    regressions += len(repo_corpus_changes)
    print(
        "  repo-corpus verdict changes : %d" % len(repo_corpus_changes)
    )
    print("")
    print("  THE EXIT CONTRACT — the harness exits NON-ZERO when ANY of these is non-zero:")
    print(
        "    tip shape-set misses %d | tip shape-set control breaks %d"
        % (
            len(tip_measured["shape_misses"]),
            len(tip_measured["shape_control_breaks"]),
        )
    )
    print(
        "    tip family-set misses %d | tip family-set control breaks %d"
        % (
            len(tip_measured["family_misses"]),
            len(tip_measured["family_control_breaks"]),
        )
    )
    print("    tip class-set misses %d" % len(tip_measured["class_misses"]))
    print("    tip repo-corpus refusals %d" % len(tip_measured["repo_refusals"]))
    print("    tip named-control refusals %d" % len(tip_measured["control_refusals"]))
    print("    repo-corpus verdict CHANGES %d" % len(repo_corpus_changes))
    print("    TOTAL %d  (must be 0)" % regressions)
    ok = regressions == 0
    print("  VERDICT: %s" % ("PASS" if ok else "FAIL"))

    if args.json:
        Path(args.json).write_text(
            json.dumps(
                {
                    "base_revision": args.base,
                    "base": base_measured,
                    "tip": tip_measured,
                    "base_totals": base_totals,
                    "tip_totals": tip_totals,
                    "verdict_changes": [list(row) for row in changed],
                    "repo_corpus_changes": len(repo_corpus_changes),
                    "regressions": regressions,
                },
                indent=2,
                default=str,
            ),
            encoding="utf-8",
        )
        print("  WROTE %s" % args.json)

    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
