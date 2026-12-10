# PART 1 RECEIPT — fake-home-reclaim (nine orphaned fake HOMEs)

Written: 2026-12-10T04:30Z UTC (after completion). Granting authority: Emperor's direct order 2026-12-10T03:1xZ.
Population: EXACTLY the nine commissioned paths; nothing else was touched. Archiving was a NO-OP (single volume /dev/sda1).

## Per-path verdict table (FINAL)

| path | verdict | bytes (du -sb, apparent) | pass-1 | pass-2 |
|---|---|---|---|---|
| /tmp/tmp.SrRj3MVElV | REMOVED | 709,566,047 | rm rc=1 (read-only modcache) | chmod -R u+w + rm rc=0 |
| /tmp/tmp.bW4iJ6TXHK | REMOVED | 746,166,169 | rm rc=1 (read-only modcache) | chmod -R u+w + rm rc=0 |
| /tmp/tmp.r6LwUq4rKD | REMOVED | 703,713,976 | rm rc=1 (read-only modcache) | chmod -R u+w + rm rc=0 |
| /tmp/tmp.ymRhfoX8y6 | REMOVED | 703,716,720 | rm rc=1 (read-only modcache) | chmod -R u+w + rm rc=0 |
| /tmp/tmp.TtGo00UTCC | REMOVED | 703,716,764 | rm rc=1 (read-only modcache) | chmod -R u+w + rm rc=0 |
| /tmp/tmp.1FZrJbP8AI | REMOVED | 118,644,829 | rm rc=1 (read-only modcache) | chmod -R u+w + rm rc=0 |
| /tmp/tmp.YRqVtE8hfU | REMOVED | 63,119,773 | rm rc=0 (single pass; no go/pkg/mod content) | — |
| /tmp/tmp.RNkJpJTjjb | REMOVED | 695,870,341 | rm rc=1 (read-only modcache) | chmod -R u+w + rm rc=0 |
| /tmp/tmp.u9OMHGR4dm | REMOVED | 118,641,788 | rm rc=1 (read-only modcache) | chmod -R u+w + rm rc=0 |

Per-path apparent-size sum: 4,563,156,407 B (~4.25 GiB).

## df before -> after (AUTHORITATIVE)

- BEFORE (immediately before first rm): device /dev/sda1 size=246,918,062,080 used=241,275,539,456 avail=5,625,745,408
- AFTER (immediately after last rm):  device /dev/sda1 size=246,918,062,080 used=236,434,219,008 avail=10,467,065,856
- DELTA: used -4,841,320,448 B; avail +4,841,320,448 B (internally consistent)

## df delta vs per-path sum (BOTH reported, per commission)

- df delta: 4,841,320,448 B
- per-path du -sb sum: 4,563,156,407 B
- difference: +278,164,041 B (+6.1%) — df freed MORE than the apparent-size sum.
- Why (not forced to balance): (a) `du -sb` reports APPARENT sizes while df counts ALLOCATED BLOCKS — the leaked go module caches hold tens of thousands of small files, so block rounding inflates on-disk usage above the apparent sum; (b) concurrent volume churn during the window — the pass-1 -> continuation gap alone showed 8,011,776 B of unrelated freeing by other activity. Not a hardlink artifact (df delta exceeds the sum; cross-path hardlinks would have inflated the sum instead).
- Intermediate checkpoints: pass-1 freed 2,281,820,160 B; continuation freed 2,551,488,512 B; gap churn -8,011,776 B.

## Fence results (all nine; re-evaluated immediately before EACH removal)

- STRUCTURE: 9/9 contain go/pkg/mod AND .cache/go-build (except tmp.YRqVtE8hfU: go/pkg/mod present but empty, .cache/go-build present) — pass.
- OCCUPANCY: /proc/*/cwd scan = 0 hits on 9/9 (boundary-anchored, own pid excluded); mandatory `sudo -n lsof -a -d cwd -Fpn` fallback = rc 0, 0 target hits on 9/9 (snapshot: part1-lsof-snapshot.txt).
- REGISTRATION: fresh sweep across 19 house repos before EACH removal — 0 registrations at/under any target on 9/9 (snapshot: part1-worktree-registry-snapshot.txt).
- AGE: no file written in the last 60 minutes at any decision point (dir mtimes changed only by our own in-progress unlink during pass-1 -> pass-2).
- EXCLUSIONS: none. REFUSALS log records none.

## Notes

- Two-pass removal: pass-1 `rm -rf` hit Go module-cache immutability (module trees are 0555 dirs / 0444 files -> EACCES on unlink). pass-2 used OWNER-level `chmod -R u+w` (no sudo) then `rm -rf --one-file-system` -> rc=0. sudo was used READ-ONLY ONLY (`lsof`); no sudo writes; no process was signalled or killed.
- btime_utc available for all nine (2026-12-09T22:05:52Z .. 22:55:59Z); all ~5-6h old at removal.
- Module inventory: 6 paths carry github.com,golang.org,modernc.org; 2 carry github.com only; 1 empty.
- Culprit fingerprint `.config/llm-supervisor-proxy`: PRESENT in exactly one path (/tmp/tmp.SrRj3MVElV); absent in the other eight.

## Manifest paths (all under this directory)

- part1-manifest.md (written BEFORE any rm)
- part1-CMDS.log (every fence/rm command, appended as executed)
- part1-REFUSALS.log (none)
- part1-receipt.md (this file)
- part1-lsof-snapshot.txt (full lsof cwd snapshot, pre-flight)
- part1-worktree-registry-snapshot.txt (all-repos worktree registry, pre-flight)
