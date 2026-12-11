# guideline-tmp-unattended-sweep

**Status:** released (2026-12-11)
**Feature:** tmp-first-level-unattended class sweep — aggressive cleanup of first-level subdirectories of /tmp not touched in 3 days (Emperor ruling 2026-12-10); class key `tmp-first-level-unattended`; the ACTUATOR is the live schedule row `disk-threshold-maintenance-90` (a DB row OUTSIDE this repo) whose task message must NAME the class key `tmp-first-level-unattended` — that change is PENDING (the front door applies it after this artifact ships), so until it lands the class is declared-but-inert; no new cron — the existing disk sweep schedule carries it
**Audience:** operator / agent / both

## 1. Purpose & doctrine

The tmp-first-level-unattended class extends the disk sweep into /tmp: any first-level subdirectory of /tmp that has not been touched in 3 days is removed outright. The doctrine is the Emperor's ruling, carried verbatim:

> "actually you can aggressive cleanup inside tmp, because it temporary anyway, can recover. we need the cleanup job know how to cleanup things in tmp dir too. any first level sub dir in tmp not touched in 3days, just remove it."

The .git correction, in substance: directories marked with a `.git` entry are open-source repositories this system pulled because a lane is investigating them for QnA or mining them for external experience. They are work in progress and their content may be the only local copy of an investigation in flight. They are never age-swept, regardless of how stale they look.

## 2. States

- **dry-run (DEFAULT)** — mutates nothing. Emits the VERDICT LINES + SUMMARY ONLY — the dry-run writes NO manifest. The manifest is written at APPLY time, BEFORE removal (manifest-before-remove). `DF_AFTER` equals `DF_BEFORE`. This is the safe default and the only state that runs without an interlock.
- **apply** — `--apply --confirm-tmp-sweep`. A non-/tmp root additionally needs `--allow-non-tmp-root` (test-only). Only in this state does removal happen.

## 3. EXACT enablement steps

1. Run the dry-run first, against /tmp, and read the VERDICT LINES + SUMMARY (the dry-run writes no manifest — the manifest appears only at apply time, before removal).
2. Only after the dry-run is reviewed, re-run with `--apply --confirm-tmp-sweep`.
3. For a non-/tmp root (test only), add `--allow-non-tmp-root` in addition to the interlock.
4. The class is ACTUATED by the live schedule row `disk-threshold-maintenance-90` (a DB row OUTSIDE this repo): that row's task message must NAME the class key `tmp-first-level-unattended`. That change is PENDING — the front door applies it after this artifact ships; until it lands the class is declared-but-inert. No new cron is added — the existing disk sweep schedule carries it. (The budget table row — see §10 — is the POLICY declaration of the class, not the selector.)

What NOT to do:
- Never generalise the override to /home, /var, or the worktree forest.
- Never add /tmp as a root of `disk_sweep_fence.sh` — that fence refuses /tmp by construction.
- Never skip the dry-run; never run apply on an unreviewed dry-run report.

## 4. The rules that bite

- **Under-fencing trap.** The Emperor's first classifier omitted systemd/snap and reported three system directories as DELETABLE. A classifier that under-fences is MORE dangerous than none because it reads as authoritative. Wrong move: trust a classifier that has not been exercised against the real fence. Silent consequence: system directories deleted. Signal: none — mitigation is prevention discipline (run the fence, review the dry-run report — the verdict lines + summary).
- **Land mine: top-level mtime lies.** A directory's top-level mtime does not reflect content churn; a sole-copy path was destroyed while being written. Wrong move: age-sweep on directory mtime alone. Silent consequence: in-flight investigation data lost. Signal: none — mitigation is prevention discipline (use max-descendant mtime / btime, never the root mtime).
- **Fence before age verdict; hold always blocks.** The fence is evaluated before the age verdict. A hold always blocks removal — it is reported as `held-by-name` — and the fence ORDER only decides the reported reason, never whether the tree is removed. Wrong move: apply the age verdict first and treat the fence as advisory. Silent consequence: a held or protected tree is removed. Signal: a manifest row with `verdict=block` and the matching `reason=<token>` (e.g. `held-by-name`, `git-repo-may-be-investigation`, `in-use`).
- **.git directories are never age-swept.** Wrong move: age-sweep a tree carrying a `.git` entry. Silent consequence: the only local copy of an in-flight investigation is destroyed. Signal: none — mitigation is prevention discipline (the .git check is a hard gate).
- **byte_budget=0 does NOT mean measure-only for this class.** The AGE GUARD is the bound for tmp-first-level-unattended, not the byte budget. Wrong move: assume a zero byte budget makes the class inert. Silent consequence: the class runs (or is wrongly disabled) contrary to intent. Signal: the class's measured/evaluated status line in the budget output.

## 5. Verification & probe

Command to run: `<python> scripts/maintenance/disk_class_tmp_unattended.py --root /tmp` (dry-run is the default; add `--verbose` for per-path SKIP lines).

Per-candidate lines: `RETIRE <path> age=<s> bytes=<n>` · `BLOCK reason=<token> <path>` · and (only with `--verbose`) `SKIP reason=not-old-enough <path>`.

Closed reason vocabulary (exactly these 19 tokens):

- **STRUCTURAL (1)** — `not-first-level`: the root itself and any deeper path are never candidates.
- **FENCES (16, evaluation order)** — first match wins for the REPORTED reason; every match BLOCKS: `dot-dir`, `systemd-private`, `systemd-tmpfiles`, `snap-private-tmp`, `snap`, `hsperfdata`, `registered-worktree`, `registered-worktree-ancestor`, `in-use`, `git-repo-may-be-investigation`, `symlink`, `not-a-directory`, `mount-point`, `nested-git`, `secret-bearing-content`, `held-by-name`.
- **ADDITIVE (2)** — beyond the closed fence list, because a closed vocabulary with no way to say "unknown" forces a silent fail-open: `age-unreadable` (BLOCK — the age probe failed) and `not-old-enough` (a SKIP, not a BLOCK).

Summary shape: `SUMMARY retire=<n> block=<n> skip=<n> non_directories=<n>`, then one `block_reason[<token>]=<n>` per non-zero reason and `skip_reason[not-old-enough]=<n>`, then `GIT_REPOS count=<n> bytes=<n>`, `HOLDS count=<n>`, `REGISTERED_WORKTREES_UNDER_TMP count=<n>`, `DF_BEFORE`/`DF_AFTER` (identical in dry-run).

Live dry-run numbers (measured at the integration tip 2026-12-10T11:02:36Z, real /tmp, rc=0, stderr empty):
  SUMMARY retire=0 block=197 skip=34 non_directories=13596
  block_reason[dot-dir]=9 · [systemd-private]=7 · [snap-private-tmp]=1 · [hsperfdata]=1 · [registered-worktree]=5 · [git-repo-may-be-investigation]=163 · [nested-git]=9 · [secret-bearing-content]=2
  skip_reason[not-old-enough]=34
  GIT_REPOS count=168 bytes=21812761604 (≈20.31 GiB)
  HOLDS count=0 · REGISTERED_WORKTREES_UNDER_TMP count=5
  DF_BEFORE == DF_AFTER: /dev/sda1 246918062080 total, 159619637248 used, 87281647616 avail, 65%

retire=0 on the first live run — the rule catches almost nothing on day one because the old scratch was already swept by hand; the value is STEADY-STATE: /tmp can never again hold more than ~3 days of accumulation. `retire=0` is the expected day-one result, NOT a broken rule. The figures are a POINT-IN-TIME SNAPSHOT (churn moves them).

What an unrun probe MEANS: the class is UNVERIFIED for that deployment; do not rely on the lane until the dry-run is archived. A skipped probe is an open risk, not a pass.

## 6. Evidence discipline

The manifest path convention: manifests live under `.agents/shared/planning/...`, NEVER under /tmp. Per-cell escaping is mandatory (a multi-line stderr never enters a TSV cell raw). fsync-before-remove: write and fsync the manifest before any rm. Deliberate non-archive: there is no archive by default — the content is gone; only the manifest row survives.

## 7. Rollback

Manifest-only: rollback is by manifest inspection, with no archive by default. What is recoverable: the manifest row (path, verdict, bytes). What is not: the content itself — it is gone; only the manifest row survives.

## 8. First real use

NOT YET. The rule catches almost nothing on day one because old scratch was already swept manually; the value is STEADY-STATE: /tmp can never again hold more than ~3 days of accumulation.

## 9. Status

Merged and released (2026-12-11). At the merged tip ALL THREE surfaces are PRESENT: the unit suite (`tests/unit/test_disk_class_tmp_unattended.py`, 54 nodes), the pack (`tests/packs/tmp_unattended_sweep_unit_test.sh` — PACK OK, rc=0, porcelain EMPTY) and the budget table row (`tmp-first-level-unattended` in `scripts/maintenance/disk_class_budget.py`). The live dry-run was re-run at the release tail on 2026-12-11 (real /tmp, rc=0, stderr empty, retire=0 — the quiet run expected after the manual sweep; the figures in §5 are the 2026-12-10 snapshot).

Honest gap line: `--apply` has NOT been run against the real /tmp (by design — the code defaults to dry-run), so the removal path is exercised only by fixtures and the unit suite. ACTUATION is PENDING: the live schedule row `disk-threshold-maintenance-90` (a DB row OUTSIDE this repo) must gain the class key `tmp-first-level-unattended` in its task message — the front door applies that after this artifact ships; until it lands the class is declared-but-inert.

## 10. Source-of-truth pointers

- Module path: `scripts/maintenance/disk_class_budget.py` (budget table / class key `tmp-first-level-unattended`).
- Unit suite: `tests/unit/test_disk_class_tmp_unattended.py` (owned by module slot 2).
- Pack: `tests/packs/tmp_unattended_sweep_unit_test.sh`.
- Class key: `tmp-first-level-unattended`.
- Budget table row: `BUDGET_TABLE` entry for `tmp-first-level-unattended` (in `scripts/maintenance/disk_class_budget.py`) — the POLICY declaration of the class, NOT the selector.
- Actuator: the live schedule row `disk-threshold-maintenance-90` (a DB row OUTSIDE this repo); its task message must NAME the class key `tmp-first-level-unattended` — PENDING (the front door applies it after this artifact ships).
- Planning dir: `.agents/shared/planning/...` (manifests under here; never under /tmp).
