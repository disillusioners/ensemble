# D2 — privileged census helper (deployment package)

**Commission:** the Emperor-approved narrow-form privileged census helper for the
stage-tree retire gate (Discord 2026-12-08). **Base:** `origin/latest@db0c61521`,
branch `feature/d2-reclaim-census-helper`. **Mode:** files-only — authored in the
worktree, nothing installed on the host (devops installs from the handover).

| File | What |
|---|---|
| `integration-design.md` | THE design: the read-only code anchors in the reclaim lane, the narrow trigger (polkit / sudoers), the inputs the lane writes, the receipt contract, the ordered validation checks (the THREE-PART gate — `complete(rows=N)` AND `source_fidelity == "blocking"` AND not-stale — before any verdict), the fail-closed matrix with NAMED checks, the sha256 pinning (python3/hashlib verifier), the threat model (sudo posture disclosed), the operator-visible board escalation, residuals |

**Why (measured):** the retire gate's occupancy census is blind under the daemon's uid
(the Close Gate read 240 of 270 cwd links unreadable; an independent census read 264
`/proc` dirs with 29 cwd resolvable — both ~89 % blind — while a later unprivileged
smoke measured only 55–63 unreadable cwd links: the figures count DIFFERENT things
over different process mixes and are NOT reconciled, so the blind population is a LIVE
VARIABLE, not a constant) — mostly
root-owned processes — so the authorized stage-tree class (~40 GiB / 28 trees;
8,282,187,578 B apparent in the six-tree closable pool) is never retired. POK
`stage-gate-03-occupancy-proc-leg` names the cure (a privileged scan); POK
`stage-gate-04-scanner-self-count` (exclude the scanner and its children) and
`stage-gate-02-ownership-census-input` (the ownership leg reads `ENSEMBLE_WT_CENSUS`)
shape the receipt.

**Artifacts this design is the contract for:** `scripts/protection/ensemble-proc-census.{py,sha256,service,env}`,
`scripts/protection/ensemble-proc-census-verify.py` (the python3/hashlib PIN VERIFIER),
`scripts/protection/40-ensemble-proc-census.rules`, `scripts/protection/README.md`
(deployment map), `docs/runbooks/ensemble-proc-census-install.md` (devops handover),
`docs/deployment.md` §14 (Linux/systemd only).

**Status:** the lane-side wiring of §5 (retire_stage_trees.sh / receipt consumption) is a
FOLLOW-UP code commission — this package does not touch reclaim-lane code.
