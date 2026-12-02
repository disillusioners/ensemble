"""AC-D5-13 — refusal/halt vocabulary census pin.

Provenance: every token in ``CENSUS`` is derived from the spec
``.agents/shared/planning/self-service-promote/architecture-recommendation.md``
and carries a ``spec_line`` field naming the line that quotes it. No token
was added because it happens to appear in the implementation; tokens that
cannot be traced to a spec line are NOT in this table.

A token that is absent from the implementation is a REAL FINDING and must
NOT be weakened out of the census — the census is spec-derived, and a missing
token means the implementation drifted from the spec, not that the census is
wrong.

The census pins two things (the two halves of AC-D5-13):

  1. Each expected refusal/halt vocabulary token is PRESENT (substring) in
     at least one of its designated production source files.
  2. The substitution-shape scanner ``tests/upgrade_refusal_scan.py`` reports
     0 findings over ``scripts/upgrade/*.sh``.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCANNER = ROOT / "tests" / "upgrade_refusal_scan.py"

# (token, spec_line, [designated production source files])
# spec_line = line number in architecture-recommendation.md that quotes token.
CENSUS = [
    ("watchdog_hold_unavailable", 371, ["scripts/upgrade/promote.sh", "scripts/upgrade/lib.sh", "daemon/tools/upgrade_tools.py"]),
    ("capture_invalid", 185, ["scripts/upgrade/promote.sh", "scripts/upgrade/lib.sh", "daemon/services/rollback_target_chain.py", "launcher.sh"]),
    ("rollback_target_ambiguous", 186, ["scripts/upgrade/promote.sh", "scripts/upgrade/lib.sh", "daemon/services/rollback_target_chain.py", "daemon/services/upgrade_journal_sweep.py", "launcher.sh"]),
    ("handback-budget-exhausted", 347, ["scripts/upgrade/lib.sh"]),
    ("executor_client_exit", 169, ["daemon/tools/upgrade_tools.py", "daemon/tools/upgrade_journal.py", "daemon/services/upgrade_journal_sweep.py"]),
    ("executor_liveness_unverifiable", 169, ["daemon/manager.py", "daemon/tools/upgrade_tools.py", "daemon/tools/upgrade_journal.py", "daemon/services/upgrade_journal_sweep.py"]),
    ("stale-scripts-dir", 413, ["daemon/tools/upgrade_tools.py"]),
    ("scripts-advance-unavailable", 220, ["daemon/tools/upgrade_tools.py"]),
    ("serving_green_commit", 20, ["scripts/upgrade/lib.sh", "daemon/tools/upgrade_tools.py", "daemon/tools/upgrade_journal.py", "daemon/services/upgrade_journal_sweep.py", "launcher.sh"]),
    ("rollback_requested", 186, ["scripts/upgrade/lib.sh", "daemon/tools/upgrade_journal.py", "daemon/services/rollback_target_chain.py", "daemon/services/upgrade_journal_sweep.py", "launcher.sh"]),
    ("wrongful_rollback_count", 206, ["launcher.sh"]),
    ("rollback_window_count", 404, ["scripts/upgrade/lib.sh", "scripts/upgrade/journal_splice.py", "daemon/tools/upgrade_tools.py", "daemon/tools/upgrade_journal.py", "launcher.sh"]),
    ("port-holder-outside-unit-lineage", 23, ["scripts/upgrade/lib.sh"]),
    ("NOT in the supervision-owned pid set", 59, ["scripts/upgrade/lib.sh", "daemon/services/bind_retry.py"]),
    ("already_closed", 202, ["scripts/upgrade/promote.sh", "daemon/services/upgrade_journal_sweep.py"]),
    ("previous_invalidated", 196, ["scripts/upgrade/promote.sh", "scripts/upgrade/lib.sh", "launcher.sh"]),
    ("watchdog_hold_deferred", 329, ["scripts/upgrade/lib.sh", "daemon/tools/upgrade_tools.py"]),
    ("owned-pids-outside-unit-cgroup", 129, ["scripts/upgrade/lib.sh"]),
    ("executor-inside-supervision-cgroup", 170, ["scripts/upgrade/lib.sh"]),
    ("watchdog_probe_unreadable", 150, ["scripts/upgrade/promote.sh", "scripts/upgrade/lib.sh"]),
    ("scripts-pin-drift", 220, ["daemon/tools/upgrade_tools.py"]),
    ("wrongful_rollback", 206, ["launcher.sh"]),
    ("stale-scripts", 421, ["scripts/upgrade/lib.sh", "daemon/tools/upgrade_tools.py"]),
]


def _read(path: str) -> str:
    p = ROOT / path
    if not p.is_file():
        return ""
    return p.read_text(encoding="utf-8", errors="replace")


def test_census_provenance_shape():
    assert CENSUS, "census must not be empty"
    for token, spec_line, sources in CENSUS:
        assert isinstance(token, str) and token, f"bad token: {token!r}"
        assert isinstance(spec_line, int) and spec_line > 0, f"bad spec_line for {token!r}: {spec_line!r}"
        assert isinstance(sources, list) and sources, f"no sources for {token!r}"
        # spec line must actually quote the token
        spec_text = (ROOT / ".agents/shared/planning/self-service-promote/architecture-recommendation.md").read_text(encoding="utf-8", errors="replace").splitlines()
        assert 1 <= spec_line <= len(spec_text), f"spec_line out of range for {token!r}"
        assert token in spec_text[spec_line - 1], (
            f"token {token!r} not present on spec line {spec_line}: {spec_text[spec_line-1]!r}"
        )


def test_refusal_vocabulary_present():
    missing = []
    for token, spec_line, sources in CENSUS:
        found = False
        for src in sources:
            if token in _read(src):
                found = True
                break
        if not found:
            missing.append((token, spec_line, sources))
    assert not missing, "refusal/halt vocabulary token absent from designated sources: " + repr(missing)


def test_shape_scanner_clean():
    assert SCANNER.is_file(), f"scanner missing: {SCANNER}"
    proc = subprocess.run(
        [sys.executable, str(SCANNER), str(ROOT)],
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, (
        f"upgrade_refusal_scan.py exited {proc.returncode}\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    )


# ── SLICE 2b (upgrade-journal-tearproof): the six NEW halt tokens ──────────
#
# PROVENANCE (deliberately a DIFFERENT shape from CENSUS above): these
# tokens are NOT derived from the self-service-promote architecture
# recommendation — they are the slice-2b contract's new halt vocabulary,
# specified by the upgrade-journal-tearproof plan's BINDING RULINGS
# (.agents/shared/planning/upgrade-journal-tearproof/plan.md).  The plan
# carries the RULINGS (§3.5.1b READ POLICY, §3.5.1d the pointer rule and
# the conflict rule, §3.5.2 the conflict-handling block, C-5's Opt-11
# named variant) but not the token STRINGS — the strings are the
# slice-2b shared contract's naming of those rulings.  Each row therefore
# pins:
#   token        the halt vocabulary token (grep-proven in the carriers);
#   ruling_line  plan.md's 1-based line carrying THE RULING the token
#                implements;
#   ruling_marker a distinctive substring that MUST appear on that line
#                (the traceability anchor — a plan edit that moves the
#                ruling re-triangles this census);
#   carriers     the production files that must carry the token (only
#                where the implementation ACTUALLY carries it — verified
#                by grep when the implementation lands).
CENSUS_JOURNAL_TEARPROOF = [
    (
        "sidecar_conflict",
        815,
        "Sidecar vs a parseable journal",
        ["scripts/upgrade/lib.sh", "launcher.sh", "daemon/services/rollback_target_chain.py"],
    ),
    (
        "sidecar_foreign",
        772,
        "NOT authoritative",
        ["scripts/upgrade/lib.sh", "launcher.sh", "daemon/services/rollback_target_chain.py"],
    ),
    (
        "sidecar_unknown",
        718,
        "HALT (fail closed)",
        ["scripts/upgrade/lib.sh", "scripts/upgrade/rollback.sh", "launcher.sh", "daemon/services/rollback_target_chain.py"],
    ),
    (
        "archive_conflict",
        818,
        "disagreement ⇒ HALT",
        ["scripts/upgrade/lib.sh", "launcher.sh", "daemon/services/rollback_target_chain.py"],
    ),
    (
        "archive_foreign",
        772,
        "Never resolve a different target silently",
        ["scripts/upgrade/lib.sh", "launcher.sh", "daemon/services/rollback_target_chain.py"],
    ),
    (
        "quarantine_unknown",
        848,
        "journal_is_quarantined_or_unknown",
        ["scripts/upgrade/lib.sh", "scripts/upgrade/rollback.sh"],
    ),
]

TEARPROOF_PLAN = ROOT / ".agents/shared/planning/upgrade-journal-tearproof/plan.md"


# the ruling marker must be found NEAR the cited line (the plan is edited
# as the implementation lands — an EXACT-line coupling made the OLD
# census's provenance test red on a benign plan edit; the window keeps the
# provenance honest without the brittleness)
TEARPROOF_RULING_WINDOW = 25


def test_journal_tearproof_tokens_ruling_provenance():
    """Every tearproof token traces to the plan's binding ruling — the
    ruling marker must appear within TEARPROOF_RULING_WINDOW lines of the
    cited line (the plan is the spec; the token is the contract's naming
    of the ruling)."""
    assert TEARPROOF_PLAN.is_file(), f"plan missing: {TEARPROOF_PLAN}"
    plan_lines = TEARPROOF_PLAN.read_text(encoding="utf-8", errors="replace").splitlines()
    assert CENSUS_JOURNAL_TEARPROOF, "the tearproof census must not be empty"
    for token, ruling_line, ruling_marker, _carriers in CENSUS_JOURNAL_TEARPROOF:
        assert isinstance(token, str) and token, f"bad token: {token!r}"
        assert 1 <= ruling_line <= len(plan_lines), (
            f"ruling_line out of range for {token!r}: {ruling_line}"
        )
        lo = max(0, ruling_line - 1 - TEARPROOF_RULING_WINDOW)
        hi = min(len(plan_lines), ruling_line - 1 + TEARPROOF_RULING_WINDOW)
        window = "\n".join(plan_lines[lo:hi])
        assert ruling_marker in window, (
            f"the ruling marker for {token!r} is not within "
            f"±{TEARPROOF_RULING_WINDOW} lines of plan line {ruling_line} "
            f"(the plan drifted — re-derive the citation)"
        )


# KNOWN CARRIER GAPS (round-3 B4 — MEASURED on the tree, DISCLOSED, not
# absorbed): two designated carriers do not literally carry their token.
# They stay designated — the census is spec-derived and a carrier is never
# dropped to make the test pass — and are exempted BY NAME until the plan
# author either closes the gap (name the token in the carrier) or corrects
# the designation.  The exemption is SELF-CLEANING: the test also asserts
# each exempted pair is STILL a gap, so once the token appears in the
# carrier the test goes RED and asks for the exception to be removed.
KNOWN_CARRIER_GAPS = {
    # rollback.sh consumes the resolver's `halt <token>` line generically
    # (it relays the token, it never names it).  Runtime emission:
    # lib.sh / launcher.sh / the python resolver — all three carry it.
    ("sidecar_unknown", "scripts/upgrade/rollback.sh"),
    # lib.sh implements the THREE-state read (rc 3) but the CALLER names the
    # halt: rollback.sh's quarantine gate prints `quarantine_unknown` and the
    # python engine carries HALT_QUARANTINE_UNKNOWN.  lib.sh carries the
    # function, not the token.
    ("quarantine_unknown", "scripts/upgrade/lib.sh"),
}


def _read_existing(path: str) -> str:
    """Like ``_read`` but a MISSING carrier is an assertion failure, never a
    silent empty read — ``_read`` returns "" for a file that does not exist,
    so a missing carrier used to satisfy nothing quietly (round-3 B4)."""
    p = ROOT / path
    assert p.is_file(), f"designated carrier is not an existing file: {path}"
    return p.read_text(encoding="utf-8", errors="replace")


def test_journal_tearproof_tokens_present_in_carriers():
    """Each of the six new halt tokens is PRESENT (substring) in EVERY one of
    its designated production source files — not merely in at least one.

    ROUND-3 B4: the inherited any-carrier loop (``if token in _read(src):
    found = True; break``) credited a token that only ONE carrier had, and
    ``_read`` returns "" for a missing file, so a carrier that did not exist
    satisfied nothing silently.  Now every designated carrier is asserted to
    be an EXISTING file before it is read, and the token must be in each of
    them.  A token absent from ANY designated carrier is a REAL FINDING (the
    implementation drifted from the slice-2b contract) — it must NOT be
    weakened out of the census; the two gaps that exist today are DISCLOSED
    by name in KNOWN_CARRIER_GAPS, and that list may not outlive them."""
    missing = []
    still_gaps = set()
    for token, ruling_line, _marker, carriers in CENSUS_JOURNAL_TEARPROOF:
        for src in carriers:
            if token in _read_existing(src):  # asserts the carrier EXISTS
                continue
            if (token, src) in KNOWN_CARRIER_GAPS:
                still_gaps.add((token, src))
            else:
                missing.append((token, ruling_line, src))
    assert not missing, (
        "slice-2b halt token absent from a designated carrier (EVERY carrier "
        "must carry it): " + repr(missing)
    )
    stale = KNOWN_CARRIER_GAPS - still_gaps
    assert not stale, (
        "a KNOWN_CARRIER_GAP was CLOSED — the token now appears in its "
        "carrier; remove the exception: " + repr(sorted(stale))
    )
