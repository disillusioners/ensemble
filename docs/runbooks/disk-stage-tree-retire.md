# Disk: SELF-RETIRING release-stage tree retire (Emperor ruling: class RELEASED FROM G3)

## The ruling

The release-stage-tree class is **RELEASED FROM G3**.  A superseded tree is
retired **BY RULE**, not by per-event human ruling.  Two exceptions are
ABSOLUTE: **(a)** the D4 protect class, and **(b)** unpushed commits.
Retirement also carries two POSITIVE requirements that are not exceptions
but gates: the SUCCESSOR-PROMOTED PROOF and the two CENSUS GATES below.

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

KEEP SET — by ROLE, not by name.  THREE roles, and keep membership is
expressed by role ONLY — never by pinning a literal version:

| Role | Meaning | Established by |
|---|---|---|
| `current-release` | the tree whose tag IS the current release | `current` symlink or `releases/state.json` `current`; `--current` overrides |
| `rollback-target` | the tree whose tag IS the rollback target | `releases/state.json` `previous`; `--rollback` overrides |
| `staged-release` | the tree whose tag IS the staged, NOT-YET-PROMOTED release | `--staged <tag>` (repeatable) AND/OR auto-detect from the release journal |

THE STAGED ROLE — how it is established:

- **Explicit flag**: a caller which KNOWS the staged tag MUST pass
  `--staged <tag>`.  The authority the ceremony lane writes is the KV claim
  row (`wt.claim.*` with `state: staged` and `stage_tag`) — the executor
  never guesses the tag from it; the caller reads that row and passes the
  tag it names.
- **Auto-detect**: `releases/state.json`'s journal is scanned in order; a
  `staged` event (`release <tag> staged at …`) adds its tag, and a
  SUCCESSFUL promote event (`promote <tag> committed …`) removes it again —
  a staged release that was successfully promoted is no longer staged, it
  is current.  A rollback/abort/failure event proves nothing.
- **NO staged release established is NOT permission to retire** — see the
  successor-promoted requirement below.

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

SUCCESSOR-PROMOTED REQUIREMENT (fail closed — "superseded" is PROVEN, never
inferred from "not current and not rollback"): a tree may be retired only
when
- (a) its release tag is neither current, rollback-target nor staged, AND
- (b) there is POSITIVE evidence that a LATER release has been promoted
  successfully: the release journal (`releases/state.json` history) contains
  a successful-promote event naming a release NEWER than the tree's tag.

Absence of that evidence is a named REFUSAL — never a retirement.  The
refusal reasons, each naming the missing proof:
- `successor-unproven(no-release-journal)` — no state file / journal at all;
- `successor-unproven(no-successful-promotion-in-journal)` — the journal
  exists but no successful promote is recorded;
- `successor-unproven(no-promoted-release-newer-than:<tag>)` — promotions
  are recorded, none newer than this tree's tag;
- `successor-unproven(tag-not-version-comparable:<tag>)` — the tree's HEAD
  carries no exact dotted-numeric release tag, so release identity cannot
  be proven (an untagged candidate is refused, not guessed).

A rollback, abort or failure event NEVER proves a promotion; the proof set
is the terminal SUCCESS events only.

OWNERSHIP CENSUS GATE — the canonical ownership vocabulary
(`OWNED_BY_LIVE_LANE` / `OWNED_BY_DEAD_LANE` / `OWNERSHIP_UNKNOWN` /
`NOT_OWNED` / `NOT_APPLICABLE`) is IMPORTED from
`scripts/maintenance/disk_reclaim_eligibility.py`, never re-declared:

- `OWNED_BY_LIVE_LANE` and `OWNERSHIP_UNKNOWN` ⇒ REFUSE (named, with the
  verdict and the core's own reason string);
- `OWNED_BY_DEAD_LANE`, `NOT_OWNED`, `NOT_APPLICABLE` ⇒ may proceed;
- the census rows come from `--census <file>` (or `$ENSEMBLE_WT_CENSUS`), a
  JSON OBJECT of `wt.active.*` / `wt.claim.*` KV rows (the same shape
  `lane_ownerships_from_kv_rows` consumes);
- a MISSING, UNREADABLE, NON-OBJECT or **EMPTY** census is an INCOMPLETE
  read ⇒ `OWNERSHIP_UNKNOWN` ⇒ REFUSE.  An empty census read is not proof
  that nothing is claimed — "If the census read returns `{}` for your own
  partition, liveness + the 48h filter are the only real protection for
  other lanes' trees — say so in the report rather than implying the census
  covered them" (worktree-reclaim skill);
- the vocabulary import itself is a fail-closed event: if
  `disk_reclaim_eligibility.py` cannot be imported, EVERY non-keep tree is
  refused and `--apply` removes nothing.

PROCESS CENSUS COMPLETENESS (fail closed):

- an UNREADABLE `/proc/<pid>/cwd` is **UNKNOWN-HELD** — never unheld: a
  process you cannot inspect may be holding the tree (on a nea-space probe,
  root-owned processes are exactly this blind spot);
- the scan is gated on COMPLETENESS (entries present vs entries inspectable,
  reusing the decision core's `read_process_table` / `ProcessTable.complete`):
  a PARTIAL census refuses every non-keep tree —
  `proc-census-partial(inspected=M/of=P,unreadable=K)+unknown-held` — exactly
  as the core refuses on a partial `ProcessTable`;
- holders that CAN be seen are refused with their pids named
  (`held=pids:<pids>`); the scanner's own pid is excluded;
- `--proc-root` exists ONLY as a test seam (fixture injection); never pass
  it in production.

PER-TREE VERIFICATION — all axes recorded for every candidate:
1. **clean/dirty** — `git status --porcelain`.  A dirty tree is REPORTED as
   dirty and REFUSED by default: dirt may be the only copy of someone's
   work.  Never silently removed.
2. **pushed/unpushed** — the per-tree count, named in the refusal.
3. **held/unheld** — live process cwd under the path (own pid excluded; cwd
   leg only — the exe leg is unreliable for venv interpreters), subject to
   the completeness gate above.  Re-checked immediately before any removal.
4. **D4** — content-exists-elsewhere: yes/no.
5. **ownership** — the census verdict (gate above).
6. **successor** — the promotion proof (gate above).

TAG-LINEAGE PRECEDENT (POK disk-03) STANDS: reachable-from-a-tag IS
exists-elsewhere, so a superseded tree may be retired even if UNMERGED —
the rule NEVER refuses on "unmerged into latest" alone.  A local-only
release tag outlives its branch.

Candidacy: a registered worktree (EXACT porcelain path, never a name/prefix
match) that satisfies the CONTENT PREDICATE — a release stage tree is
(a) **DETACHED at a release tag** AND (b) carrying **BOTH build-provenance
sidecars**: `dist/ensemble-prod.build-provenance.json` AND
`frontend/dist/frontend/browser/index.html.build-provenance.json`.  The FE
sidecar is FIVE levels deep — a shallow sweep misses it.  The canonical
checkout is never a candidate.  The NAME is a HINT, never the definition: a
tree that satisfies the predicate is IN the class whatever it is called, and a
tree that does not is OUT of it whatever it is called.

THE PREDICATE'S TWO LEGS ARE THE SIBLING RUNBOOK'S DECISION POINTS — the
ruling is the Emperor's (the leader's), recorded in
`docs/runbooks/stage-tree-lifecycle.md` §3 "RETIRE-RULE DECISION POINTS":

- **DP-1 — criterion (b), the sidecar leg: BOTH sidecars.**  NOT APPLIED:
  at-least-one.  The rejected alternative would admit the FE-only
  `ensemble-src-wt-stage-v0.32.43` and `ensemble-src-wt-stage-v0.32.44` —
  trees carrying NO backend provenance at all.
- **DP-2 — criterion (a), the detachment leg: DETACHED at a release tag.**
  NOT APPLIED: branch-attached-at-the-tag.  The rejected alternative would
  admit `ensemble-src-wt-stage-v0.32.16` — the IN-FLIGHT release's own stage
  tree (HEAD -> `refs/heads/release/v0.32.16`), which must NOT be closed
  before its own promote.

THE CODE WAS WIDER THAN THIS RUNBOOK, AND IS NOW NARROWED TO IT.  Before
v0.32.57 `scripts/maintenance/retire_stage_trees.sh` accepted AT-LEAST-ONE
sidecar and did not require detachment, so this text described a WIDER class
than the shipped code applied and the two operator runbooks disagreed.  The
shipped code now applies EXACTLY the predicate above — both sidecars at their
exact depths, and the porcelain block's own `detached` flag.  Narrowing is the
CONSERVATIVE direction: a narrower class means FEWER removals, never more.

Keep-role trees DISPLAY all axes (a keep-role line may read `held=unknown` or
`ownership=OWNERSHIP_UNKNOWN` — informational only: the role is
dispositive, and a role is never retired).

## Mechanics

- Enumerate: `git worktree list --porcelain` (exact registered paths).
- Remove: `git worktree remove <path>` ONLY — never `rm -rf`, never bare,
  never `git worktree prune`, never `--force`.
- DEFAULT IS DRY-RUN.  `--apply` makes it act.
- Immediately before ANY removal the FULL decision is re-computed FRESH
  (roles, journal, both censuses, all axes) and only a tree the fresh pass
  still says RETIRE about is acted on; anything else is refused with
  `REFUSE(now-…)` and a non-zero exit.

## Self-retiring (Option B — remove-at-stage-success, the structural fix)

The class REGROWS one tree PER PROMOTE (a promote stages a new tree while
superseding the previous one).  A one-time reclaim is undone promote after
promote, so the retire path is drivable BY RULE and BY EVENT:

- the whole-class pass is NON-INTERACTIVE: one invocation applies the full
  rule (keep-set by role + successor proof + D4 + unpushed + dirty + held +
  both censuses) to the entire class;
- `--apply` is still explicit;
- NO ceremony handshake is required to act (`--ceremony-closed` is accepted
  as a legacy no-op) — the PRE-CEREMONY protection is the staged-release
  ROLE plus the successor-promoted PROOF, not a handshake flag; the REAL
  removal-time guard is the fresh re-decision and the held check,
  re-run immediately before each removal.

**EVENT THAT SHOULD CALL IT**: a successful promote that supersedes a tree.
Resolve the outcome with `scripts/maintenance/promote_outcome.py` (the
TERMINAL event — never the last event; Fixture 7) and, on terminal
`commit`, run:

```bash
scripts/maintenance/retire_stage_trees.sh --apply \
    --staged <next-staged-tag-if-any> \
    --census <wt-claim-census.json>
```

A scheduler or the promote-success hook can call exactly that; no human
need remember.

## Usage

```bash
# dry-run (default) — whole-class verdicts, removes nothing
scripts/maintenance/retire_stage_trees.sh

# explicit roles (overrides install-root auto-detection) + explicit staged tag
scripts/maintenance/retire_stage_trees.sh \
    --current <CURRENT_TAG> --rollback <ROLLBACK_TAG> --staged <STAGED_TAG>

# with the ownership census (JSON object of wt.active.* / wt.claim.* rows)
scripts/maintenance/retire_stage_trees.sh --census <census.json>

# act (promote-success event / scheduler)
scripts/maintenance/retire_stage_trees.sh --apply --census <census.json>

# machine-readable verdicts
scripts/maintenance/retire_stage_trees.sh --json
```

Each verdict line records the axes:

```
<VERDICT> <path> role=<r|-> tag=<t> head=<sha> dirty=<n>
    unpushed=<n|unknown> held=<no|yes:pids|unknown>
    d4=<elsewhere|nowhere-else> ownership=<verdict|unavailable>
    reasons=<comma-separated named reasons>
```

## Protection model

| Protection | Basis | Direction |
|---|---|---|
| tag == CURRENT | by ROLE (auto or `--current`) | KEEP, never retired |
| tag == ROLLBACK TARGET | by ROLE (auto or `--rollback`) — beats dirty | KEEP, never retired |
| tag == STAGED, NOT promoted | by ROLE (`--staged` and/or journal auto-detect) | KEEP until proven promoted |
| successor promotion proven | POSITIVE journal evidence (successful promote NEWER than the tree) | REQUIRED to retire; absence ⇒ named REFUSE |
| ownership census LIVE / UNKNOWN | canonical vocabulary, imported | REFUSE, named |
| census missing / unreadable / empty | INCOMPLETE read ⇒ `OWNERSHIP_UNKNOWN` | REFUSE, named |
| `/proc` entry unreadable | UNKNOWN-HELD — never unheld | REFUSE, named |
| process census partial | completeness gate (`ProcessTable.complete`) | REFUSE, named |
| commits exist nowhere else | D4 — ABSOLUTE, not overridable | REFUSE, named |
| unpushed > 0 | per-tree push truth — ABSOLUTE, not overridable | REFUSE, named |
| dirty > 0 | REPORTED + refused by default | REFUSE, named |
| process cwd under path (visible) | held — refused, re-checked pre-removal | REFUSE, named |
