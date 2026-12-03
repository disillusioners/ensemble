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
#   ruling_anchor  a CONTENT-ANCHORED citation site in plan.md — a string
#                that occurs EXACTLY ONCE in the plan and sits within
#                ±TEARPROOF_RULING_WINDOW lines of THE RULING the token
#                implements (a section heading, a binding-ruling label, or
#                the rule bullet the ruling belongs to);
#   ruling_marker a distinctive substring that MUST appear within that
#                window (the traceability anchor — a plan edit that moves
#                the ruling re-triangles this census).
#
# WHY THE ANCHOR IS A STRING AND NOT A LINE NUMBER (round 5): the pin used
# to cite an ABSOLUTE plan line (815 for sidecar_conflict).  The v4.10/
# v4.11 amendments inserted lines above the ruling and moved it to 861 —
# 46 lines away — so the lane's OWN plan amendment broke the lane's OWN
# citation pin.  A pin on an absolute line number is a maintenance trap in
# a living document: EVERY amendment above the ruling re-breaks it.  The
# anchor is now located BY CONTENT, so insertions above the ruling cannot
# break it; the ±25 proximity rule itself is UNCHANGED (and the anchor's
# uniqueness is asserted, so an ambiguous anchor is a loud failure, not a
# silent pass).
#   carriers     the production files that must carry the token (only
#                where the implementation ACTUALLY carries it — verified
#                by grep when the implementation lands).
CENSUS_JOURNAL_TEARPROOF = [
    (
        "sidecar_conflict",
        "**Conflict handling (binding):**",
        "Sidecar vs a parseable journal",
        ["scripts/upgrade/lib.sh", "launcher.sh", "daemon/services/rollback_target_chain.py"],
    ),
    (
        "sidecar_foreign",
        "#### 3.5.1d **SIDECAR / JOURNAL QUARANTINE CONSISTENCY**",
        "NOT authoritative",
        ["scripts/upgrade/lib.sh", "launcher.sh", "daemon/services/rollback_target_chain.py"],
    ),
    (
        "sidecar_unknown",
        "**Never** consulted while the journal parses",
        "HALT (fail closed)",
        ["scripts/upgrade/lib.sh", "scripts/upgrade/rollback.sh", "launcher.sh", "daemon/services/rollback_target_chain.py"],
    ),
    (
        "archive_conflict",
        "**Conflict handling (binding):**",
        "disagreement ⇒ HALT",
        ["scripts/upgrade/lib.sh", "launcher.sh", "daemon/services/rollback_target_chain.py"],
    ),
    (
        "archive_foreign",
        "#### 3.5.1d **SIDECAR / JOURNAL QUARANTINE CONSISTENCY**",
        "Never resolve a different target silently",
        ["scripts/upgrade/lib.sh", "launcher.sh", "daemon/services/rollback_target_chain.py"],
    ),
    (
        "quarantine_unknown",
        "**C-5 GATE SPLIT — record gates become DEGRADATIONS; target gates SURVIVE.**",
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
    token's CITATION SITE, and the site is located BY CONTENT (a unique
    anchor string), never by an absolute line number (round 5: the pin used
    to cite plan line 815 and the lane's own v4.10/v4.11 amendments moved
    the ruling to 861 — 46 lines away — breaking the lane's own pin; a pin
    on an absolute line number is a maintenance trap in a living document).
    The ±25 proximity rule itself is UNCHANGED, and the anchor's uniqueness
    is asserted, so an ambiguous anchor fails loudly instead of passing
    silently."""
    assert TEARPROOF_PLAN.is_file(), f"plan missing: {TEARPROOF_PLAN}"
    plan_lines = TEARPROOF_PLAN.read_text(encoding="utf-8", errors="replace").splitlines()
    assert CENSUS_JOURNAL_TEARPROOF, "the tearproof census must not be empty"
    for token, ruling_anchor, ruling_marker, _carriers in CENSUS_JOURNAL_TEARPROOF:
        assert isinstance(token, str) and token, f"bad token: {token!r}"
        assert isinstance(ruling_anchor, str) and ruling_anchor, (
            f"bad ruling_anchor for {token!r}: {ruling_anchor!r}"
        )
        # THE CITATION SITE IS LOCATED BY CONTENT, NOT BY LINE NUMBER: the
        # anchor must occur EXACTLY ONCE in the plan (an ambiguous anchor is
        # a loud failure — never a silent pass), and the ruling marker must
        # sit within ±TEARPROOF_RULING_WINDOW lines of it.  The ±25 rule is
        # UNCHANGED; only the way the site is found changed, so an insertion
        # ABOVE the ruling (a plan amendment) can no longer break the pin.
        anchor_lines = [
            i for i, line in enumerate(plan_lines) if ruling_anchor in line
        ]
        assert len(anchor_lines) == 1, (
            f"the citation anchor for {token!r} must occur EXACTLY ONCE in "
            f"the plan (found {len(anchor_lines)}): {ruling_anchor!r}"
        )
        site = anchor_lines[0]
        lo = max(0, site - TEARPROOF_RULING_WINDOW)
        hi = min(len(plan_lines), site + TEARPROOF_RULING_WINDOW)
        window = "\n".join(plan_lines[lo:hi])
        assert ruling_marker in window, (
            f"the ruling marker for {token!r} is not within "
            f"±{TEARPROOF_RULING_WINDOW} lines of its citation site "
            f"({ruling_anchor!r} at plan line {site + 1}) "
            f"(the plan drifted — re-derive the citation)"
        )


# THE CARRIER GAPS ARE CLOSED (round-4 W-7 closure): the two designated
# carriers that did not literally carry their token — rollback.sh for
# `sidecar_unknown` (it RELAYS the resolver's halt line and never spelled
# the token) and lib.sh for `quarantine_unknown` (it implements the
# THREE-state read; the CALLER names the halt) — now NAME their token in
# a comment.  The naming is deliberate (the leader's ruling): the census's
# invariant ("every designated carrier names the token") is worth more than
# a smaller table, because a reader grepping any engine finds the
# vocabulary.  There is therefore NO exemption list any more and the
# EVERY-carrier assertion below stands unconditionally.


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
    weakened out of the census.  ROUND-4: the two carrier gaps that existed
    are CLOSED (the tokens are now NAMED in their carriers), so there is no
    exemption list any more and this assertion stands unconditionally."""
    missing = []
    for token, ruling_line, _marker, carriers in CENSUS_JOURNAL_TEARPROOF:
        for src in carriers:
            if token in _read_existing(src):  # asserts the carrier EXISTS
                continue
            missing.append((token, ruling_line, src))
    assert not missing, (
        "slice-2b halt token absent from a designated carrier (EVERY carrier "
        "must carry it): " + repr(missing)
    )
