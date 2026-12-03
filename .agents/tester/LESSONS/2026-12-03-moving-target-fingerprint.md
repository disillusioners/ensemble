# Verify against a fingerprint, not a commit — when the developer edits concurrently (2026-12-03)

**Found during:** learning-engine Phase 1 verification. The developer edited module code, the test file, the pack and the artifacts at least five times *while* 10 workers were verifying (13:01 → 14:54 UTC). HEAD never moved (the phase is uncommitted), so `git rev-parse HEAD` proved nothing about which revision a worker had read.

**Traps hit:**
- A defect found at 12:50 (`alias.py` dangling-alias false positive; the `daemon.api` import side effect) was **fixed by 13:08** — reporting it unqualified would have been wrong. Two other defects (the census empty-read collapse; the bare-int metrics) survived every edit.
- A pack invocation executed mid-rewrite returned `rc=127 meout: command not found` — invalid, discarded. A transient node count (44 → 35 → 44 → 45) came from the mid-rewrite test file.
- The pack's own `git status` porcelain hash cannot see content edits inside untracked paths — the pristine marker stayed stable through every dev edit. **Per-file shas are the only real witness.**
- A worker's "bare invocation still falls back to python3" claim was a **stale carry-over** from its previous turn (it had not re-run the bare invocation that turn). Adjudicated against the direct execution + the pack's own source, which won.

**Rule:** for any verification of uncommitted work in a shared worktree, (1) take a **fingerprint** before and after every run — `stat -c '%y %n'` + `sha256sum` of every file under test, plus the porcelain sha and HEAD; (2) pin every verdict to that fingerprint in the report; (3) when a worker reports a defect, **re-verify it against the settled revision** (FIXED / STILL-PRESENT) before it reaches the final report; (4) wait for sha stability (≥60 s, two readings) before a confirmation run; (5) one mid-rewrite result = discard, never average; (6) if the tree moves after your wave, re-run against the moved-to bytes and say so — a verdict on stale bytes is not a verdict on what ships.

**Worked:** dispatching targeted re-verifications to the *same* workers that found the defects (context intact) — each came back in one turn with FIXED/STILL-PRESENT + evidence. **Wasted:** assuming the first "settled" fingerprint was final (it moved twice more).

**Gate hygiene: keep the hashed tree clean.** A dual-side gate's BASE leg is a `git archive` export — if the gate writes its own prep/leg outputs (collect-only dumps, shard logs, declared-node lists) **into** the export, the export's hash changes without its content changing, and the next run looks like drift. Write all prep and leg output **outside** the hashed tree. The only in-tree write to expect is a gitignored runtime log.
