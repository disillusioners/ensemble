# Maintenance evidence receipt — the canonical shape

## How to use

A maintenance evidence receipt is the only artefact that says what a repair
actually DID. It is a **sequence of legs**, and each leg carries what the
operator saw when they ran that leg. Copy the shape below; do not invent
one.

Every leg is opened by a header line of EXACTLY this form:

    ===== READ-ONLY LEG <n>: <name> =====
    ===== MUTATING LEG <X>: <name> =====

A **READ-ONLY** leg carries the captured output and an exit line. Its
command line is **optional** — naming the command you ran is welcome, not
naming it is still a valid read-only leg.

A **MUTATING** leg carries, IN ORDER:

1. `command: <the exact command line>` — the command verbatim, exactly as
   it was run (with the `sudo`, the paths and the flags);
2. the captured stdout/stderr — what the command printed;
3. the exit line — `exit=<int>` or `<cmd> exit=<int>`.

**Every mutating leg captures the command line AND its stdout/stderr.** A
mutating leg that does not say what it ran is not evidence, it is a claim.
`scripts/maintenance/evidence_receipt_lint.py` FAILS such a receipt (exit 1)
and names the leg that is missing its evidence.

**The summary numbers are DERIVED** by
`scripts/maintenance/evidence_df_summary.py` — never retyped. The summary
is computed from the legs, so a number a human typed is a number that can
be wrong. If a receipt carries a summary block, start it with a `SUMMARY`
line so the lint does not count the summary as the last leg's captured
output.

Check a receipt before it is published:

    python3 scripts/maintenance/evidence_receipt_lint.py path/to/receipt.txt

Exit 0 = clean · exit 1 = violations (every violation is printed, each
with the name of its leg) · exit 2 = usage or IO error.

## The receipt

Everything below the marker line is the receipt body: copy it verbatim, at
column 0, and replace the content with what you actually ran and saw. The
marker line and this preface belong to no leg.

--- receipt body begins ---

===== READ-ONLY LEG 1: pre-flight read of the journald cap =====
#  This file is part of systemd.
#
#  See journald.conf(5) for details.

[Journal]
#SystemMaxUse=1G
#SystemMaxFileSize=
#RuntimeMaxUse=
exit=0
===== MUTATING LEG A: apply the journald cap =====
command: sudo sed -i 's/^#SystemMaxUse=.*/SystemMaxUse=1G/' /etc/systemd/journald.conf && sudo grep -n '^SystemMaxUse' /etc/systemd/journald.conf
198:SystemMaxUse=1G
exit=0
===== MUTATING LEG B: restart the journald unit and confirm it is live =====
command: sudo systemctl restart systemd-journald && systemctl is-active systemd-journald
active
exit=0
