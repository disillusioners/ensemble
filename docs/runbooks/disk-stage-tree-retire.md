# Disk: SELF-RETIRING release-stage tree retire (Emperor ruling: class RELEASED FROM G3)

## The ruling

The release-stage-tree class is **RELEASED FROM G3**.  A superseded tree is
retired **BY RULE**, not by per-event human ruling.  Two exceptions are
ABSOLUTE: **(a)** the D4 protect class, and **(b)** unpushed commits.

## Creation-site finding (verified)

There is NO code site that creates `ensemble-src-wt-stage-*` trees.  The
creation recipe is an AGENT-RUN command —
`git worktree add --detach /home/nea/ensemble-src-wt-stage-<V> <tag>` —
verified in `.agents/shared/planning/ari-room/phase3-plan.md` (~L180),
`.agents/shared/planning/aegis-security-family/phase6-plan.md` (~L112) and
`.agents/shared/planning/tool-usage-metrics-p1/phase5-plan.md` (~L174).
`grep -rn "worktree add" scripts/ daemon/` → zero hits.  The retire path is
therefore driven by the STANDING RULE below, not by a creation hook.

## Rule set (as implemented)

KEEP SET — by ROLE, not by name:
- the CURRENT release's tree, and the ROLLBACK TARGET's tree.
- Auto-detected from the install root (`current` symlink + `releases/state.json`
  `previous`); overridable with `--current` / `--rollback`.

ABSOLUTE EXCEPTIONS (hard refusals, never flag-overridable):
- **(a) D4 PROTECT**: the tree's HEAD commit is reachable from NO local
  branch, NO tag, and NO remote-tracking ref — its content exists NOWHERE
  ELSE (`git rev-list --count <head> --not --branches --tags --remotes` > 0).
  NEVER reclaimable by any class until its owning lane pushes or the Emperor
  rules.  The refusal NAMES the tree and the uncovered-commit count.
- **(b) UNPUSHED**: per-tree `git rev-list --count origin/latest..HEAD` > 0.
  PER-TREE truth only — a repo-global count is byte-identical across every
  tree (one shared object store) and is NEVER used.  The refusal NAMES the
  count.

PER-TREE VERIFICATION — all four axes recorded for every candidate:
1. **clean/dirty** — `git status --porcelain`.  A dirty tree is REPORTED as
   dirty and REFUSED by default: dirt may be the only copy of someone's
   work.  Never silently removed.
2. **pushed/unpushed** — the per-tree count, named in the refusal.
3. **held/unheld** — a live process cwd under the path (`/proc/*/cwd` scan,
   own pid excluded; cwd leg only — the exe leg is unreliable for venv
   interpreters).  Re-checked immediately before any removal.
4. **D4** — content-exists-elsewhere: yes/no.

TAG-LINEAGE PRECEDENT (POK disk-03) STANDS: reachable-from-a-tag IS
exists-elsewhere, so a superseded tree may be retired even if UNMERGED —
the rule NEVER refuses on "unmerged into latest" alone.  A local-only
release tag outlives its branch.

Candidacy: a registered worktree (EXACT porcelain path, never a name/prefix
match) carrying the build-provenance sidecar
`dist/ensemble-prod.build-provenance.json`.  The canonical checkout is
never a candidate.  Detached and branch-checked-out members of the class
alike qualify (the sidecar is the class marker).

## Mechanics

- Enumerate: `git worktree list --porcelain` (exact registered paths).
- Remove: `git worktree remove <path>` ONLY — never `rm -rf`, never bare,
  never `git worktree prune`, never `--force`.
- DEFAULT IS DRY-RUN.  `--apply` makes it act.

## Self-retiring (Option B — remove-at-stage-success, the structural fix)

The class REGROWS ~1.07 GiB PER PROMOTE (tonight's v0.32.25 promote added a
tree while superseding v0.32.24's).  A one-time reclaim is undone in ~13
promotes, so the retire path is drivable BY RULE and BY EVENT:

- the whole-class pass is NON-INTERACTIVE: one invocation applies the full
  rule (keep-set + D4 + unpushed + dirty + held) to the entire class;
- `--apply` is still explicit;
- NO ceremony handshake is required to act (`--ceremony-closed` is accepted
  as a legacy no-op) — the REAL hazard guard is the held check, re-run
  immediately before each removal.

**EVENT THAT SHOULD CALL IT**: a successful promote that supersedes a tree.
Resolve the outcome with `scripts/maintenance/promote_outcome.py` (the
TERMINAL event — never the last event; Fixture 7) and, on terminal
`commit`, run:

```bash
scripts/maintenance/retire_stage_trees.sh --apply
```

A scheduler or the promote-success hook can call exactly that; no human
need remember.

## Usage

```bash
# dry-run (default) — whole-class verdicts, removes nothing
scripts/maintenance/retire_stage_trees.sh

# explicit roles (overrides install-root auto-detection)
scripts/maintenance/retire_stage_trees.sh --current v0.32.25 --rollback v0.32.23

# act (promote-success event / scheduler)
scripts/maintenance/retire_stage_trees.sh --apply

# machine-readable verdicts
scripts/maintenance/retire_stage_trees.sh --json
```

Each verdict line records the four axes:
`<VERDICT> <path> tag=<t> head=<sha> dirty=<n> unpushed=<n|unknown> held=<no|yes:pids> d4=<elsewhere|nowhere-else> reasons=<...>`

## Protection model

| Protection | Basis |
|---|---|
| tag == CURRENT | by ROLE (auto or `--current`) |
| tag == ROLLBACK TARGET | by ROLE (auto or `--rollback`) — beats dirty |
| commits exist nowhere else | D4 — ABSOLUTE, not overridable |
| unpushed > 0 | per-tree push truth — ABSOLUTE, not overridable |
| dirty > 0 | REPORTED + refused by default |
| process cwd under path | held — refused, re-checked pre-removal |
