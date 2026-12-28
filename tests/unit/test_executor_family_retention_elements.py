"""Retention pins for the disk-safety Phase-2 conflict resolution.

Every element of the resolution must be present in the target file EXACTLY ONCE.
A missing element (0) and a duplicated element (>1) are both RED; each assertion is
named for the element it pins. A retention list that lives only in prose is the defect
this commission exists to close; so is one that is only reported.

THE ELEMENT IS THE CLAIM; THE NEEDLE IS ITS SPELLING. A needle written against
pre-landing text legitimately counts 0 (the criterion's annotation changed scope);
re-grounding it on the landed wording is TRANSLATION. Changing what an element ASSERTS
is cheating - that would be reported as a finding, never forced green.

Pin (iv) is a TRIPWIRE, not a proof: its green means the four enumerated invocation
SHAPES (dir-var-prefixed path, bash/sh in command position, ./source, exec) do not
invoke a non-shipped sibling - NOT that no shipped script does. A braced "${VAR}/x", a
split-quote "$VAR"/x, an unlisted dir var, an absolute path, or a var-built command name
evades it (tester anomaly 3fd1e113). Never cite a green pin (iv) as evidence of the
stronger claim; the invoke-frame inventory lane owns that proof.

PENDING entries are FAILURES, never skips: "not yet done" must not share a verdict with
"not applicable". The test is complete when PENDING == {}.

REGISTRATION: this file is the relational gate's sixth default target.
"""
from __future__ import annotations
import collections
import os
import pathlib
import re

import pytest

TARGET = pathlib.Path(os.environ.get(
    "RETENTION_TARGET",
    pathlib.Path(__file__).resolve().parents[2] / "tests" / "test_executor_family_payload.sh",
))

ELEMENTS = {
    'census: NON_SHIPPED_SIBLINGS allow-list definition': 'NON_SHIPPED_SIBLINGS="scripts/upgrade/boot_smoke.sh',
    'census: allow-list entry boot_smoke.sh': 'NON_SHIPPED_SIBLINGS="scripts/upgrade/boot_smoke.sh',
    # TRANSLATION (satellites-cutover 2026-12-20): the pointer-alias entry is
    # no longer the LAST line of the assignment — the landed wording closes
    # the list with the new remove_legacy_views_unit.sh entry. The CLAIM is
    # unchanged (the pointer-alias entry is inside the allow-list definition).
    'census: allow-list entry pointer-alias-repair.sh': 'scripts/upgrade/pointer-alias-repair.sh\nscripts/upgrade/remove_legacy_views_unit.sh"',
    'census: allow-list entry remove_legacy_views_unit.sh (satellites-cutover 2026-12-20, the legacy-views removal helper)': 'scripts/upgrade/remove_legacy_views_unit.sh"',
    'census: anti-rot leg (the allow-list cannot rot)': 'assert_eq "every NON_SHIPPED sibling still exists on disk"',
    'census: anti-leak leg (the exclusion is deliberate and pinned)': 'assert_eq "no NON_SHIPPED sibling appears in the family list"',
    'census: allow-list membership is literal (grep -Fqx)': 'printf \'%s\\n\' "$NON_SHIPPED_SIBLINGS" | grep -Fqx "$rel" && continue',
    'census: literal membership - the FAMILY list check is grep -Fqx (MUT-E class, both sides)': 'printf \'%s\\n\' "$FAMILY_PATHS" | grep -Fqx "$rel" && continue',
    'census: regular-file predicate (i) - DIRECTORIES are skipped (MUT-G)': '# (i) every REGULAR FILE in scripts/upgrade/ is in the family list OR in the',
    'census: pin (i) - every regular file is listed or allow-listed': 'assert_eq "no scripts/upgrade/ file is missing from the family list"',
    'census: criterion is DOES IT SHIP (a stable property of the file)': '# is "DOES IT SHIP" — a stable property of the file: ABSENT from',
    'census: the invocation observation is DEMOTED to secondary corroboration': 'SECONDARY corroboration, never as the criterion',
    'census: TRIPWIRE pin (iv) - its green means the FOUR enumerated invocation SHAPES do not invoke a non-shipped sibling, NOT that no shipped script does (braced/split-quote/unlisted-dir-var/absolute/var-built evasions; tester anomaly 3fd1e113); the invoke-frame inventory lane owns the proof': 'assert_eq "no shipped script invokes a NON_SHIPPED sibling"',
    'census: scope statement - this census walks scripts/upgrade/ FILES only': '# SCOPE: this census walks scripts/upgrade/ FILES only',
    'census: PARKED - a directory reaching this enumeration must be re-derived (a recorded, DEFERRED hazard)': 'PARKED: if a directory ever reaches THIS enumeration,',
    'P2: the maintenance/ fence travels in BOTH the shipped set and the exec paths (the one-transport ruling, file-side)': 'therefore travels in BOTH the',
    'census: proving mutation MUT-E (literal membership) - the census leg emits its missing-file failure': 'no scripts/upgrade/ file is missing from the family list',
    'census: proving mutation MUT-F (untracked probe) - the allow-list leg names its own failure': 'every NON_SHIPPED sibling still exists on disk',
}

PENDING: dict[str, str | None] = {
}

ABSENT: dict[str, str] = {
    'P2: the REMOVED directory-copy transport - its payload-dir install leg must NOT occur': 'the payload-dir copy succeeds on a present source dir',
    'P2: the REMOVED fail-open destination leg must NOT occur': '_fail "the fail-closed payload copy creates NO destination"',
}

@pytest.mark.parametrize("element,needle", list(ELEMENTS.items()), ids=list(ELEMENTS))
def test_element_present_exactly_once(element, needle):
    text = TARGET.read_text(encoding="utf-8")
    n = text.count(needle)
    assert n == 1, f"{element}: expected exactly 1 occurrence of {needle!r} in {TARGET.name}, found {n}"

@pytest.mark.parametrize("element,needle", list(ABSENT.items()), ids=list(ABSENT))
def test_absent_element_occurs_zero_times(element, needle):
    text = TARGET.read_text(encoding="utf-8")
    n = text.count(needle)
    assert n == 0, f"{element}: expected ZERO occurrences of {needle!r} in {TARGET.name}, found {n}"

def test_pending_block_is_empty():
    assert PENDING == {}, (
        "retention pins NOT FINALISED - PENDING is non-empty (a pending element is a FAILURE, never a skip): "
        + "; ".join(sorted(PENDING))
    )

def test_pending_entries_are_well_formed():
    unfilled = sorted(k for k, v in PENDING.items() if v is None)
    assert not unfilled, (
        "unfilled pending element(s) - a pending element is a FAILURE, never a skip: "
        + "; ".join(unfilled)
    )
    text = TARGET.read_text(encoding="utf-8")
    bad = [f"{k}: found {text.count(v)}" for k, v in PENDING.items() if text.count(v) != 1]
    assert not bad, "pending element(s) not present exactly once: " + "; ".join(bad)

# element 6 - no assertion-name duplication or loss (ours + theirs - base PLUS the
# labels the POST-merge lanes added - 14b7d1cbe and e12e25005; 4d79dbb3a added none;
# regenerated)
EXPECTED_LABEL_COUNTS = {
    '7c a target with a family hole refuses (rc 1)': 1,
    '7c advancing the staging tree itself refuses (rc 1)': 1,
    '7c an absent target refuses (rc 1)': 1,
    '7c pin HEAD moved to the target': 1,
    '7c the advance names T_old and T_new': 1,
    '7c the advance succeeds on a behind pin with a local target': 1,
    '7c the refusal names the fetch+checkout hand command': 1,
    '7c the refusal names the missing family path': 1,
    '7c the self-guard refusal is named': 1,
    '7d a DIRTY pin worktree refuses (rc 1)': 1,
    '7d the dirty refusal leaves HEAD unmoved': 1,
    '7d the refusal names the DIRTY tree': 1,
    '7e N-stealer race: EXACTLY ONE winner': 1,
    '7e N-stealer race: the other stealers refused': 1,
    '7e every loser carries a refusal reason': 1,
    '7e no CAS debris (claim/marker/retired) survives': 1,
    '7f out-of-range pid ($E7_BAD_PID) refuses (rc 1)': 1,
    '7f the refusal names the out-of-range pid ($E7_BAD_PID)': 1,
    'Makefile install stages the executor family': 1,
    'Makefile install targets the scratch INSTALL_DIR': 1,
    'byte-compatible with lib.sh _tree_manifest/_tree_hash_of_lines': 1,
    'deploy.sh stages it into the install dir': 1,
    'deploy.sh stages the executor family': 1,
    'every NON_SHIPPED sibling still exists on disk': 1,
    'every family path exists in the repo': 1,
    'every mapped sha256 matches the staged bytes': 1,
    'every slice sha256 matches the staged bytes': 1,
    'family list is non-empty': 1,
    'gate names the uncovered shipped path': 1,
    'gate rc 0 when the stamp covers every shipped path': 1,
    'gate rc 1 when a shipped path is absent at the stamp': 1,
    'gate reports nothing when the stamp covers the set': 1,
    'no *.plist anywhere in the payload': 1,
    'no NON_SHIPPED sibling appears in the family list': 1,
    'no scripts/maintenance/ file is missing from the family list': 1,
    'no scripts/maintenance/ path is exempted from the census (that census is STRICT)': 1,
    'no scripts/upgrade/ file is missing from the family list': 1,
    'no shipped script invokes a NON_SHIPPED sibling': 1,
    "payload lib.sh carries the repo's PIPELINE_SCRIPTS_REV": 1,
    'slice projection carries NO scripts/ member': 1,
    'slice projection carries the staleness module': 1,
    'stage.sh REFUSES (exit 78) when the entry check fails': 1,
    'stage.sh declares NO payload-dir side list': 1,
    'stage.sh does NOT use the removed directory-copy transport': 1,
    'stage.sh gates on the stamp covering the shipped set': 1,
    'stage.sh installs the family into the payload root': 1,
    'stage.sh journals the ownership transfer': 1,
    'stage.sh re-hashes the daemon slice post-stage': 1,
    'stage.sh records the advanced pin commit': 1,
    'stage.sh records the daemon-slice per-file map': 1,
    'stage.sh records the daemon-slice tree aggregate': 1,
    'stage.sh records the release source commit': 1,
    'stage.sh records the scripts per-file map': 1,
    'stage.sh records the scripts tree aggregate': 1,
    'stage.sh records the shipped stamp': 1,
    'stage.sh refuses (78) when a configured pin cannot advance': 1,
    'stage.sh resolves the pin via the shared helper': 1,
    'stage.sh runs the staleness entry check BEFORE signing the manifest': 1,
    # 14b7d1cbe (2026-12-08, working-tree census gate): stage.sh runs the census on the tree it stages.
    'stage.sh runs the working-tree census gate on the staged tree': 1,
    'stage.sh sources the family library': 1,
    "stage.sh's family-walk rationale states the whole-tree/unbounded truth (and the stale claim is gone)": 1,
    'the ONE TRANSPORT/ONE LIST note is present in executor_family.sh AND stage.sh': 1,
    'the RECORDED/NOT RE-VERIFIED disclosure is present in executor_family.sh AND stage.sh': 1,
    'the broken-module refusal names the fail-closed token': 1,
    'the family install FAILS CLOSED on a missing declared member (naming the path)': 1,
    'the family list declares NO directory-shaped entry': 1,
    # 14b7d1cbe (2026-12-08, working-tree census gate): an ABSENT scripts/maintenance/ is refused too (non-vacuous).
    'the gate REFUSES an ABSENT scripts/maintenance/ (non-vacuous)': 1,
    # 14b7d1cbe (2026-12-08, working-tree census gate): one undeclared scripts/maintenance/ file is refused (rc 1).
    'the gate REFUSES an undeclared scripts/maintenance/ file (rc != 0)': 1,
    # 14b7d1cbe (2026-12-08, working-tree census gate): a GREEN census prints no offending path.
    'the green gate prints no offending path': 1,
    'the missing-slice refusal names the incident defect': 1,
    # e12e25005 (2026-12-28, member->exec-list lower bound): scripts/install-dir-guard.sh is exec-listed.
    'the named exec-critical member scripts/install-dir-guard.sh is exec-listed': 1,
    # e12e25005 (2026-12-28, member->exec-list lower bound): scripts/maintenance/create_stage_tree.sh is exec-listed.
    'the named exec-critical member scripts/maintenance/create_stage_tree.sh is exec-listed': 1,
    # e12e25005 (2026-12-28, member->exec-list lower bound): scripts/maintenance/disk_sweep_fence.sh is exec-listed.
    'the named exec-critical member scripts/maintenance/disk_sweep_fence.sh is exec-listed': 1,
    # e12e25005 (2026-12-28, member->exec-list lower bound): scripts/maintenance/retire_stage_trees.sh is exec-listed.
    'the named exec-critical member scripts/maintenance/retire_stage_trees.sh is exec-listed': 1,
    # e12e25005 (2026-12-28, member->exec-list lower bound): scripts/maintenance/run_disk_inflight_detector.sh is exec-listed.
    'the named exec-critical member scripts/maintenance/run_disk_inflight_detector.sh is exec-listed': 1,
    # e12e25005 (2026-12-28, member->exec-list lower bound): scripts/stop-ensemble.sh is exec-listed.
    'the named exec-critical member scripts/stop-ensemble.sh is exec-listed': 1,
    # 14b7d1cbe (2026-12-08, working-tree census gate): the non-vacuous refusal names the absent dir.
    'the non-vacuous refusal names the absent maintenance dir': 1,
    'the per-file map covers every shipped script': 1,
    'the python family mirror equals the shell list': 1,
    # 14b7d1cbe (2026-12-08, working-tree census gate): the refusal names the offending path.
    'the refusal NAMES the undeclared maintenance path': 1,
    'the removed directory-copy transport appears in NEITHER executor_family.sh NOR stage.sh': 1,
    'the slice tree aggregate is a 64-hex sha256': 1,
    'the slice walker fails-closed iff a slice member is missing': 1,
    'the stamp is a 40-hex commit sha (the daemon parses it as one)': 1,
    "the stamp-coverage gate's covered set REACHES the maintenance/ member (the shipped set == the list)": 1,
    'the tree aggregate is a 64-hex sha256': 1,
    'the tree aggregate recomputes identically': 1,
    # 14b7d1cbe (2026-12-08, working-tree census gate): the census is GREEN on the real tree.
    'the working-tree census gate is GREEN on the real tree': 1,
}

def test_assertion_names_have_no_duplicates_or_losses():
    text = TARGET.read_text(encoding="utf-8")
    have = collections.Counter(re.findall('\\bassert_(?:eq|contains|not_contains|not_equals|true|false)\\s+"([^"]+)"', text))
    assert have == collections.Counter(EXPECTED_LABEL_COUNTS), (
        "assertion-label multiset drifted from the pinned inventory "
        "(ours + theirs - base + the post-merge lanes' labels)"
    )

# element 7 - the line accounting reconciles (re-derived at the final dry run)
# The fd4acbaf1 composition merge has a BASE and TWO sides. The 171 lines that
# landed AFTER that merge belong to NEITHER side of the fd4acbaf1 merge - they
# are three SEPARATE later lanes - hence three NAMED buckets, NOT 171 dumped
# into OURS_ADDED (which would misname their provenance and lose the merge's
# own two-sided attribution).
BASE_LINES = 590                # BASE 91438f753 (cycle-3 set A) - the merge's common ancestor, 590 lines
OURS_ADDED = 114               # OURS side of the fd4acbaf1 merge (14d07f8e9: 590 -> 704 lines)
THEIRS_ADDED = 264             # THEIRS side of the fd4acbaf1 merge (3c900fa8: 590 -> 854 lines)
CENSUS_GATE_ADDED = 58         # POST-merge lane 14b7d1cbe (2026-12-08 working-tree census gate) - NEITHER side of fd4acbaf1
SATELLITES_CUTOVER_ADDED = 40  # POST-merge lane 4d79dbb3a (2026-12-20 satellites cutover prep) - NEITHER side of fd4acbaf1
EXEC_LIST_BOUND_ADDED = 73     # POST-merge lane e12e25005 (2026-12-28 member->exec-list lower bound) - NEITHER side of fd4acbaf1
COLLAPSED_BLANKS = 0           # blank lines removed by ANY lane (14d07f8e9, 3c900fa8, 14b7d1cbe, 4d79dbb3a, e12e25005) - 0 on BOTH sides of fd4acbaf1 and on all three post-merge lanes (measured blank counts 63 -> 67 -> 68 -> 69)


def test_line_accounting_reconciles():
    lines = TARGET.read_text(encoding="utf-8").count("\n")
    expected = (
        BASE_LINES + OURS_ADDED + THEIRS_ADDED
        + CENSUS_GATE_ADDED + SATELLITES_CUTOVER_ADDED + EXEC_LIST_BOUND_ADDED
        - COLLAPSED_BLANKS
    )
    assert lines == expected, (
        f"line accounting: {lines} != "
        f"{BASE_LINES}+{OURS_ADDED}+{THEIRS_ADDED}"
        f"+{CENSUS_GATE_ADDED}+{SATELLITES_CUTOVER_ADDED}+{EXEC_LIST_BOUND_ADDED}"
        f"-{COLLAPSED_BLANKS}"
    )
