# guideline-tmp-unattended-sweep

**Status:** draft
**Feature:** tmp-first-level-unattended class sweep — aggressive cleanup of first-level subdirectories of /tmp not touched in 3 days (Emperor ruling 2026-12-10); class key `tmp-first-level-unattended`; budget table row selects the class (no new cron)
**Audience:** operator / agent / both

## 1. Purpose & doctrine

The tmp-first-level-unattended class extends the disk sweep into /tmp: any first-level subdirectory of /tmp that has not been touched in 3 days is removed outright. The doctrine is the Emperor's ruling, carried verbatim:

> "actually you can aggressive cleanup inside tmp, because it temporary anyway, can recover. we need the cleanup job know how to cleanup things in tmp dir too. any first level sub dir in tmp not touched in 3days, just remove it."

The .git correction, in substance: directories marked with a `.git` entry are open-source repositories this system pulled because a lane is investigating them for QnA or mining them for external experience. They are work in progress and their content may be the only local copy of an investigation in flight. They are never age-swept, regardless of how stale they look.

## 2. States

- **dry-run (DEFAULT)** — mutates nothing. Emits the manifest plus verdict lines. `DF_AFTER` equals `DF_BEFORE`. This is the safe default and the only state that runs without an interlock.
- **apply** — `--apply --confirm-tmp-sweep`. A non-/tmp root additionally needs `--allow-non-tmp-root` (test-only). Only in this state does removal happen.

## 3. EXACT enablement steps

1. Run the dry-run first, against /tmp, and read the manifest + verdict lines.
2. Only after the dry-run is reviewed, re-run with `--apply --confirm-tmp-sweep`.
3. For a non-/tmp root (test only), add `--allow-non-tmp-root` in addition to the interlock.
4. The class is selected by the budget table (see §10); no new cron is added — the existing disk sweep schedule carries it.

What NOT to do:
- Never generalise the override to /home, /var, or the worktree forest.
- Never add /tmp as a root of `disk_sweep_fence.sh` — that fence refuses /tmp by construction.
- Never skip the dry-run; never run apply on an unreviewed manifest.

## 4. The rules that bite

- **Under-fencing trap.** The Emperor's first classifier omitted systemd/snap and reported three system directories as DELETABLE. A classifier that under-fences is MORE dangerous than none because it reads as authoritative. Wrong move: trust a classifier that has not been exercised against the real fence. Silent consequence: system directories deleted. Signal: none — mitigation is prevention discipline (run the fence, review the manifest).
- **Land mine: top-level mtime lies.** A directory's top-level mtime does not reflect content churn; a sole-copy path was destroyed while being written. Wrong move: age-sweep on directory mtime alone. Silent consequence: in-flight investigation data lost. Signal: none — mitigation is prevention discipline (use max-descendant mtime / btime, never the root mtime).
- **Fence before age verdict; hold outranks everything.** The fence is evaluated before the age verdict and a hold outranks everything. Wrong move: apply the age verdict first and treat the fence as advisory. Silent consequence: a held or protected tree is removed. Signal: the fence's refusal token (REFUSED_*) in the manifest.
- **.git directories are never age-swept.** Wrong move: age-sweep a tree carrying a `.git` entry. Silent consequence: the only local copy of an in-flight investigation is destroyed. Signal: none — mitigation is prevention discipline (the .git check is a hard gate).
- **byte_budget=0 does NOT mean measure-only for this class.** The AGE GUARD is the bound for tmp-first-level-unattended, not the byte budget. Wrong move: assume a zero byte budget makes the class inert. Silent consequence: the class runs (or is wrongly disabled) contrary to intent. Signal: the class's measured/evaluated status line in the budget output.

## 5. Verification & probe

Dry-run command: run the sweep in dry-run (default) against /tmp and inspect the manifest + verdict lines. Expected verdict tokens: the fence refusal tokens (`REFUSED_PROTECTED`, `REFUSED_ENUMERATION_ERROR`, `REFUSED_LINKED_WORKTREE`, `REFUSED_REGISTERED_WORKTREE`, `FENCE_OK`) and the hold token `BLOCK reason=held-by-name`.

Live dry-run numbers: pending capture at the integration tip — this guideline is draft and the dry-run has not been executed in this tree. The numbers are recorded in the integration handoff once the probe runs.

What an unrun probe MEANS: the class is UNVERIFIED for this deployment; do not rely on the lane until the dry-run is archived. A skipped probe is an open risk, not a pass.

## 6. Evidence discipline

The manifest path convention: manifests live under `.agents/shared/planning/...`, NEVER under /tmp. Per-cell escaping is mandatory (a multi-line stderr never enters a TSV cell raw). fsync-before-remove: write and fsync the manifest before any rm. Deliberate non-archive: there is no archive by default — the content is gone; only the manifest row survives.

## 7. Rollback

Manifest-only: rollback is by manifest inspection, with no archive by default. What is recoverable: the manifest row (path, verdict, bytes). What is not: the content itself — it is gone; only the manifest row survives.

## 8. First real use

NOT YET. The rule catches almost nothing on day one because old scratch was already swept manually; the value is STEADY-STATE: /tmp can never again hold more than ~3 days of accumulation.

## 9. Status

draft (2026-12-10). Honest gap line: the live dry-run numbers (§5) are UNVERIFIED in this tree; the unit suite and pack are pre-integration (slot 2 / slot 4); the budget table row is owned by a sibling module and may not be present in this tree.

## 10. Source-of-truth pointers

- Module path: `scripts/maintenance/disk_class_budget.py` (budget table / class key `tmp-first-level-unattended`).
- Unit suite: `tests/unit/test_disk_class_tmp_unattended.py` (owned by module slot 2).
- Pack: `tests/packs/tmp_unattended_sweep_unit_test.sh`.
- Class key: `tmp-first-level-unattended`.
- Budget table row: `BUDGET_TABLE` entry for `tmp-first-level-unattended` (in `scripts/maintenance/disk_class_budget.py`).
- Planning dir: `.agents/shared/planning/...` (manifests under here; never under /tmp).
