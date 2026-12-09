# HANDOFF — WORKTREE AUTO-RETIREMENT (sonic commission)

HANDOFF_PATH = .agents/shared/planning/sonic-team/worktree-auto-retirement/HANDOFF.md
Integration branch: `sonic/worktree-auto-retirement`, base `origin/latest` = `c050ea56c92f298115a0586d7a3bcf55daa2e3e1`
Live run: dry-run `2026-12-09T16:33:24Z` · execute `2026-12-09T16:36:21Z`

## Files touched across modules

**M1 wr-instrument** (new instrument)
- `scripts/maintenance/worktree_retire.py`

**M2 wr-tests** (new 69-node suite; one PACKS row appended)
- `tests/unit/test_worktree_retire.py`
- `.agents/tester/PACKS.md` (append-only registration row)

**Evidence committed by the integration layer (this run)**
- `.agents/tester/RESULTS/worktree-retire-20261209T163324Z-1019843.{json,md}` (dry-run)
- `.agents/tester/RESULTS/worktree-retire-20261209T163621Z-1022460.{json,md,manifest.json}` (execute)
- `.agents/shared/planning/sonic-team/worktree-auto-retirement/HANDOFF.md` (this file)

## What changed

A repeatable instrument now encodes the retire rule as executable policy (dry-run default; `--execute` acts; both emit a lint-clean evidence receipt + JSON v1 + manifest):

- **Census** = union of `git worktree list --porcelain` and the raw store `<repo>/.git/worktrees/*/gitdir`, deduped by realpath; the canonical checkout is never a candidate.
- **Report-only classes** (never candidates): canonical, `/tmp` registrations, `*-base`/`*-base2`/`*-base-<sha>`/`*l3base`, the live scripts-pin tree, `latest`-holders, locked, `/home/nea/reclaim-archive`, `system.img`, `*.qcow2`, missing dirs.
- **Rules**: (a) MERGED+PUSHED = HEAD ancestor of `origin/latest` + clean + unheld; (b) ABANDONED = no writes >=7d (5–7d report-only; <5d BLOCK `active`) + branch pushed + zero unpushed + clean; (c) SUPERSEDED stage = keep-by-role (current/rollback/staged/version>current) + successor-promoted proof from `releases/state.json` (`current`/`previous`; the journal carries no `promoted` vocabulary) + per-tree `origin/latest..HEAD == 0` + D4.
- **D4 protect**: HEAD reachable from no ref = never reclaimable.
- **Registry gate**: external/nested registration blocks; raw store re-read before every removal.
- **Occupancy gate**: run-wide process-cwd census (read-only `/proc/*/cwd`, own pid/scanner excluded, boundary-anchored), completeness-gated; on this host the read-only `sudo -n lsof -a -d cwd -Fpn` fallback is REQUIRED (`nea` reads only 16–18 of ~250 cwds).
- **Measurement**: three-leg positive control (classifier, known-size `du`, `df`), REAL vs APPARENT labels, per-tree sum vs ONE deduped `du -sc` fleet figure with the hardlink residual stated (never forced to balance).
- **Manifest-replaces-payload** (single-volume correction): path + HEAD + tree sha + real/apparent bytes + removed_at before removal; the `df -B1` delta is the authoritative freed-bytes figure.

**One live execution pass (this run)**

| Retired path | class | HEAD | real bytes |
|---|---|---|---|
| `ensemble-src-wt-portability-seam-map` | (a) merged-pushed | 695e9de3fd | 439,283,712 |
| `ensemble-src-wt-rag-tools` | (a) merged-pushed | f6dde5613e | 650,395,648 |
| `ensemble-src-wt-sonic-v1record-record` | (a) merged-pushed | b47351d9f8 | 437,211,136 |
| `ensemble-src-wt-sonic-wavec-r3` | (a) merged-pushed | 8cfe78b90f | 438,075,392 |
| `ensemble-src-wt-stage-v0.32.26` | (c) superseded stage | 49411714d5 | 874,704,896 |
| `ensemble-src-wt-stage-v0.32.28` | (c) superseded stage | 4d173f6527 | 436,879,360 |

- **bytes freed (df -B1 before→after, AUTHORITATIVE)**: 236,807,942,144 → 233,928,204,288 = **2,879,737,856 B (2.68 GiB)**.
- Real-block sum of the 6 trees: **3,276,550,144 B (3.05 GiB)** — the ~397 MB gap is concurrent volume churn; cite the df delta.
- Fleet deduped (one `du -sc` pass): **52,130,484,224 B**; per-tree sum 57,629,720,576 B; hardlink residual 5,499,236,352 B (stated, not forced).
- Registry: 104 → 101 registrations (6 removed, 3 lane worktrees added).
- Runtime: 135.254 s. Receipt lint: OK — 19 legs, 0 violations.
- Occupancy: `proc+lsof`, complete=True (proc_readable 18/253, lsof_entries 255, unreadable_after_merge 0).
- Population: **6 RETIRE / 75 BLOCK / 25 REPORT** of 106 non-canonical registrations.

**Time-to-next-threshold-crossing (computed honestly)**: after the run the true ratio is 0.947392; the next threshold above it is **0.95**, i.e. 643,954,688 B away. The instrument's pump-only model (13.71 creations/day × 491,798,605 B mean) gives **0.095 days ≈ 2.3 hours** (band: 0.655 d at the 7-day min rate of 2/day; 0.026 d at the max of 50/day). **The worktree retire alone cannot deliver weeks.** The volume-level tap is elsewhere: `/tmp` +44.56 GiB over 13 days (≈3.4 GiB/day) while home −29.70 and var −22.58 (net −7.47); ≈85% of freed home+var bytes were re-consumed by `/tmp`. ~65 GiB of unclassed `/tmp` scratch (16,475 ad-hoc dirs + 13,399 loose files; top ten ≈19.4 GiB) has no class row and no owner.

## What is UNTESTED

- The registry-gate "re-read the raw store immediately before EVERY removal" race: no external injection seam; exercised only by the run's own removals.
- A real `git worktree remove` refusal (git refusing a clean tree) was not induced; the BLOCK-recording path is covered synthetically only.
- Real `sudo -n lsof` denial/absence: the fail-closed branch is exercised with a fake failing lsof, not a real refusal.
- lsof timeout / partial output.
- The 5–7d REPORT window on a pushed+clean tree: code path only (no such tree in the live population; the age-5/6 trees present are BLOCKed earlier by dirty/unpushed).
- The opt-in real-repo dry-run canary (`WORKTREE_RETIRE_REAL_CANARY=1`) — skipped by default.
- Exit code 2 (forced positive-control failure) — no portable external trigger.
- Legacy stage-name parsing: `v0335`/`v0333` parse literally and stay in-pipeline (safe direction); not proven equivalent to v0.32.35 (which is the rollback keeper anyway).
- The interval is a worktree-class pump model only; the `/tmp` tap is cited, not modeled.
- The base-class trees (5) were never executed against: `--retire-base-class` is opt-in and default OFF.

## Known risks

- **The fleet is not garbage.** 48/106 candidates BLOCK because their branch was never pushed (D4), 21 because they are dirty; only 6 trees were provably dead. Retiring the remaining mass requires the owning lanes to push/merge or an Emperor ruling — a sweep would destroy sole copies.
- **The tap dominates.** Even after 2.88 GB freed, the pump-only model re-crosses 95% in ~2.3 h (band 0.026–0.655 d); `/tmp` grows ~3.4 GiB/day. Any receipt implying the volume is now safe would be false green.
- **Occupancy depends on read-only sudo.** If `sudo -n lsof` is denied, every rule candidate BLOCKs (fail closed) until a complete `--occupancy-census FILE` is supplied. The census is point-in-time; a process entering between the pre-removal re-scan and `git worktree remove` is a small unobserved race (git still refuses dirty trees; only clean trees are RETIRE).
- **Policy supersession.** The 2026-12-04 KB policy (reclaim = UNMERGED + stale-5d on both dates) and the historical `--force`+`prune` teardown prose are SUPERSEDED for this instrument by the commission's three-class rule and the plain-remove fence. Do not mix them.
- **Stale canonical checkout.** `/home/nea/ensemble-src` is detached at `bf4bfde6` (2026-11-14) and dirty — 3+ weeks behind `origin/latest`. Any local inspection there is stale by construction. The five self-cleaning scripts were never missing: they are in `scripts/maintenance/` at `origin/latest` (added 2026-12-01..05) and declared in `scripts/upgrade/executor_family.sh:115-126` + `daemon/tools/upgrade_journal.py:5291-5302` (commit `b27fe6c35`). The "absent from ensemble-src" reading was stale-checkout blindness.
- **Base-class policy is visible, not resolved.** 5 `-base` trees are report-only by default (`--retire-base-class` opt-in). The next run can flip that cheaply; the measured per-tree bytes are in the dry-run receipt.
- **Stage role mapping.** v0.32.38 (current), v0.32.35 (rollback), v0.32.42 (staged awaiting ceremony), v0.32.39–43 (version > current, in-pipeline) are keepers by role. A stage tree is retired only on proven successor promote.
- **df vs real-block sum.** The 2.88 GB df delta is ~397 MB below the 3.28 GB real-block sum due to concurrent churn; cite df for freed bytes, real blocks for per-tree size.

## How to verify (on the MERGED tree)

1. `python3 scripts/maintenance/worktree_retire.py --self-test` → exit 0, three positive-control legs pass.
2. `pytest tests/unit/test_worktree_retire.py -q -p no:cacheprovider` (house env scrubs + `ENSEMBLE_PYTEST_SCRATCH_ROOT=$(mktemp -d)`) → 68 passed, 1 skipped at the integration tip.
3. Dry-run against the host: `python3 scripts/maintenance/worktree_retire.py --repo /home/nea/ensemble-src --install-root /home/nea/agents-ensemble --dry-run --no-fetch --receipt-dir /tmp/wr-verify` → exit 0, `retired == []`, receipt lint OK.
4. Inspect the execute receipt: `.agents/tester/RESULTS/worktree-retire-20261209T163621Z-1022460.json` → `retired` has 6 entries, `manifest.entries` 6/6 with `removed_at`, `bytes_freed_df == 2879737856`.
5. `python3 scripts/maintenance/evidence_receipt_lint.py <the .md>` → exit 0, 19 legs.
6. `git -C /home/nea/ensemble-src worktree list --porcelain | grep -E 'portability-seam-map|rag-tools|sonic-v1record-record|sonic-wavec-r3|stage-v0.32.26|stage-v0.32.28'` → empty; the six directories are absent.
7. PACKS row: `.agents/tester/PACKS.md` carries the `worktree_retire_unit_test` registration (command + node count).

## Bash-raises used

none — every command ran inside the 600 s default (dry-run ≈4 min, execute 135 s, suite 125 s).

## Complexity self-assessment

**medium** — as dispatched at plan-open. No raised handover, no override. The commission stayed within the speed lane: a fully-specified rule set, two disjoint modules, one wave of coders, one adjudicated fix round, one live execution pass.

## POK/KB entries (verbatim — sonic-leader writes these; the leader's POK tool is scope-refused)

1. **worktree-retire-01-occupancy-census** — INVARIANT: no worktree is retired while a live process may be cwd'd inside it, and an incomplete process census blocks rather than passes. On this host `nea` can read only 16–18 of ~250 `/proc/<pid>/cwd` entries (root-owned), so the fail-closed census REQUIRES the read-only `sudo -n lsof -a -d cwd -Fpn` fallback (allow-listed); without it every rule candidate BLOCKs.
2. **worktree-retire-02-manifest-replaces-payload** — INVARIANT: on this single-volume host (/dev/sda1 covers /, /tmp, /home) archiving a worktree payload relocates bytes and frees nothing, so recoverability = a manifest of path + HEAD + tree sha + real/apparent bytes + removed_at written before removal; bytes freed are the `df -B1` delta, never the manifest's own arithmetic.
3. **worktree-retire-03-hardlink-dedup** — INVARIANT: `du -sb` is apparent and double-counts hardlinks; per-tree `du -s --block-size=1` counts an inode once per invocation, so per-tree sums double-count shared inodes (links=5 in this fleet). Fleet totals come from ONE `du -sc` invocation; the residual (per-tree sum − deduped fleet) is stated, never forced to balance. Measured: 5,499,236,352 B residual on 57.6 GB per-tree / 52.1 GB deduped.
4. **worktree-retire-04-stage-keep-roles** — INVARIANT: a release-stage tree is retired only on proven successor promote; keep-by-role = current (state.json `current`), rollback (`previous`), staged (a `staged` event with no later promote naming it), and any stage version > current (in-pipeline). Stage trees never fall through to rules (a)/(b). The journal carries NO `promoted` event vocabulary — `current`/`previous` are the promote evidence.
5. **worktree-retire-05-fleet-is-live-work** — INVARIANT: the house worktree fleet (44.65 GiB deduped across 98 dirs, census `5c9a858c`) is mostly LIVE work, not garbage: 48/106 candidates BLOCK because their branch was never pushed (D4-protected), 21 because dirty; only 6 trees (≈3.05 GiB real) are provably dead under the commission's rule. Retiring the rest requires the owning lanes to push/merge or an Emperor ruling — a sweep would destroy sole copies.
6. **worktree-retire-06-tmp-tap** — INVARIANT: the volume's growth is dominated by `/tmp`, not the worktree farm. `/tmp` +44.56 GiB over 13 days (≈3.4 GiB/day) while home −29.70 and var −22.58 (net −7.47); ≈85% of freed home+var bytes were re-consumed by `/tmp`. After freeing 2.88 GB the pump-only model re-crosses 95% in ~0.095 d (band 0.026–0.655 d) — worktree retire alone cannot deliver weeks. ~65 GiB of unclassed `/tmp` scratch (16,475 ad-hoc dirs + 13,399 loose files; top ten ≈19.4 GiB) has no class row and no owner.
7. **worktree-retire-07-stale-canonical-checkout** — INVARIANT: `/home/nea/ensemble-src` is detached at `bf4bfde6` (2026-11-14) and dirty — 3+ weeks behind `origin/latest`; any local inspection there predates recent work. The five self-cleaning scripts (`retire_stage_trees.sh`, `disk_class_budget.py`, `disk_inflight_detector.py`, `disk_velocity.py`, `run_disk_inflight_detector.sh`) ARE in `scripts/maintenance/` at `origin/latest` (added 2026-12-01..05) and declared in `scripts/upgrade/executor_family.sh:115-126` + `daemon/tools/upgrade_journal.py:5291-5302` (commit `b27fe6c35`). They were never missing — the checkout was stale.
8. **worktree-retire-08-policy-supersession** — INVARIANT: the 2026-12-04 reclaim policy (unmerged AND stale-5d on both dates) and the historical `git worktree remove --force` + `git worktree prune` teardown prose do NOT apply to this instrument. The commission's three-class rule (a merged+pushed, b abandoned+pushed, c superseded-stage) supersedes them; removal is plain `git worktree remove <path>`, and a refusal is a BLOCK recorded, never forced.
9. **worktree-retire-09-vanished-pid-not-unreadable** — INVARIANT: in the process census a pid dir that disappears between `listdir` and `readlink` is a GONE process, not an unreadable census; only an OSError on `readlink` marks a cwd unreadable. A test that simulates "unreadable" with a missing `cwd` proves nothing (the census stays complete); simulate `chmod 000` on the pid dir to force `PermissionError`.
