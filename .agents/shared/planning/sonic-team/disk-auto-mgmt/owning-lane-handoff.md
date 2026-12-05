# Owning-lane hand-off: ari-room harness runner cleanup

## Case
The ari-room harness runner lives in ANOTHER lane's worktree/branch (not this
repo's lane), so it was NOT modified here and that worktree was NOT touched.

## Runner location
- File: `/home/nea/ensemble-src-wt-ari-room-working-tags/.agents/tester/EVIDENCE/plane-pm-tier2-2026-11-02/driver.py`
- Lines: 1-101 (entire file; 101 lines)
- Tracked in the ari-room lane branch (commit 001aa21e3 touched it).

## Owning lane
The ari-room / tester lane that owns the
`ensemble-src-wt-ari-room-working-tags` worktree and its branch.  (The runner
is tester evidence; the owning lane is the one that commissioned the
plane-pm-tier2 functional gate.)

## Defect
The runner contains NO cleanup code at all: no `rm`/`rmtree`/`unlink`/`trap`,
no driver-level teardown, no manifest.  It writes per-shard scratch files
(`shardNNN.txt`, `shardNNN.out`) under a scratch dir and a progress.tsv /
failed_ids.txt, and never removes them.  A completed run leaves ~9.5-10 GiB of
orphaned run-dir scratch FOREVER.  (Verified: `grep -c "rm \|rmtree\|unlink\|trap "` = 0.)

## Proposed fix (for the owning lane)
1. Add a `trap`/`teardown` that removes the run dir on exit (success or failure).
2. Write a MANIFEST of artifacts left (paths + sha256) before teardown.
3. Add a driver that records what it left (run dir, shard files, progress,
   failed ids) so a later sweep can account for it.

## Note
No code was changed in the owning worktree by this lane.  This note is the
hand-off deliverable; the owning lane implements the fix.
