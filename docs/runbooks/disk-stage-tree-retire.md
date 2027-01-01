# Disk: SELF-RETIRING release-stage tree retire (Emperor ruling: class RELEASED FROM G3)

## The ruling

The release-stage-tree class is **RELEASED FROM G3**.  A superseded tree is
retired **BY RULE**, not by per-event human ruling.  Two exceptions are
ABSOLUTE: **(a)** the D4 protect class, and **(b)** unpushed commits.
Retirement also carries two POSITIVE requirements that are not exceptions
but gates: the SUCCESSOR-PROMOTED PROOF and the two CENSUS GATES below.

NOTE (2026-12-21) — BUILD HOSTS AND THE 24 H RULE: on a build host, stage trees older
than 24 h are retired by the retention rule in `docs/runbooks/stage-tree-lifecycle.md` §12
(runner `scripts/maintenance/stage_tree_retention.py`) WITHOUT this gate's deep checks;
this runbook's gate remains the deep-check path.

## Creation-site finding (verified)

There is NO code site that creates `ensemble-src-wt-stage-*` trees.  The
creation recipe is an AGENT-RUN command —
`git worktree add --detach /home/nea/ensemble-src-wt-stage-<V> <tag>` —
verified in `.agents/shared/planning/ari-room/phase3-plan.md` (~L180),
`.agents/shared/planning/aegis-security-family/phase6-plan.md` (~L112) and
`.agents/shared/planning/tool-usage-metrics-p1/phase5-plan.md` (~L174).
`grep -rn "worktree add" scripts/ daemon/` → zero hits.  The retire path is
therefore driven by the STANDING RULE below, not by a creation hook.

**AMENDED 2026-12-27 — THERE IS NOW A CREATION SITE, AND IT WRITES THE CLAIM ROW.**
The finding above is a DATED SNAPSHOT of the tree, not rewritten out of history: as of
2026-12-27 the house helper `scripts/maintenance/create_stage_tree.sh` IS the code site
that creates a release-stage worktree — it creates the tree at the sanctioned path,
captures its `head_sha`, and PRINTS the exact `wt.claim.<slug>` row payload, which the
CREATING LANE writes with its own `shared_meta_kv` call BEFORE `stage.sh` runs.  The
helper cannot write the row itself: the KV store is PARTITIONED by the caller's
`context_key`, so only the lane's own call lands in the lane's partition.  **The
consequence for THIS runbook is direct: a NEW stage tree carries its ownership row BY
CONSTRUCTION, so the OWNERSHIP CENSUS GATE below can classify it instead of refusing it
as OWNERSHIP_UNKNOWN.**  The trees measured before 2026-12-27 still carry no row, and
they are refused exactly as before — the cure for them is a per-row close (see the two
retire shapes below), never a narrower gate.

## THE ONE AUTHORITY PER TREE (2026-12-27) — ALIGNED WITH THE SIBLING RUNBOOK

This runbook and `docs/runbooks/stage-tree-lifecycle.md` state ONE authority per tree,
in the SAME words.  The stage-tree CLOSE authority is not this runbook's subject — the
sibling runbook owns the gate (S1-S6) — but the retire path acts on the SAME trees, so
the authority statement is stated here too, in the same substance:

- **THE CREATOR** — the release lane that stages `<v>`.  It creates the tree WITH the
  house helper `scripts/maintenance/create_stage_tree.sh` and WRITES the tree's
  `wt.claim.<slug>` row AT CREATION (before `stage.sh` runs).  The claim row is part of
  the CREATION: the helper prints the row payload (the WRITTEN fields `path`, `slug`,
  `branch`, `state`, `role`, `release_version`, `stage_tag`, `head_sha`,
  `owner_instance`) and the LANE writes it with its own `shared_meta_kv` call — the KV
  store is PARTITIONED by the caller's `context_key`, so only the lane's own call lands
  in the lane's partition.  **A NEW stage tree therefore carries its ownership row BY
  CONSTRUCTION, and this runbook's OWNERSHIP CENSUS GATE can classify it instead of
  refusing it as OWNERSHIP_UNKNOWN.**
- **THE CLOSER (normal)** — the CEREMONY LANE (the lane that runs the promote ceremony)
  closes the tree under the sibling runbook's gate, on the turn AFTER the promote
  completes.
- **THE CLOSER (creator-gone)** — **S2-O3 CREATOR-GONE CLOSE**, in the sibling runbook:
  when the creator instance is confirmed TERMINAL the close authority passes to the
  housekeeping / retire lane, under four legs — REGISTRY ATTRIBUTION (the tree is a
  registered worktree, named by its EXACT registered path, never by name), CREATOR
  INSTANCE TERMINAL (a read-only `instances` read), S1 DONE-PURPOSE and S4 UNOCCUPIED.
  **THE CREATOR IDENTITY COMES FROM WHICHEVER OWNER-BEARING CENSUS ROW NAMES THAT
  PATH** — the tree's `wt.claim.<slug>` row OR the `wt.active.<branch>.<task-id>` row
  for the tree's registered branch; both carry `owner_instance`, and the census reads
  both families.  S2-O3 replaces the OWNERSHIP leg only; every other leg of the gate is
  unchanged, and a tree with NO owner-bearing row at all stays `reason=no-claim-row`
  (refused — the cure is the creation-time claim row).
- **THE NON-CLOSER** — the `worktree-reclaim` skill: it holds its own authority and its
  own guard set, and it never runs the stage-tree gate.

**THE THREE OWNERSHIP LEGS, ONE MODEL (2026-12-28 — ALIGNED WITH THE SIBLING RUNBOOK
§S2).** S2-O1 (the creation receipt — the systemd user journal's `ensemble-exec-*`
line) is an OPERATOR/HUMAN check, NEVER an executor leg and never executor-emitted;
S2-O2 (the tree's `wt.claim.<slug>` row with its WRITTEN `release_version` /
`stage_tag` / `head_sha` fields) is THE executor-read leg; S2-O3 is the creator-gone
leg. The executor's close receipt names S2-O2 or S2-O3 — never S2-O1, and never a
`creation-receipt=` token.

**THE TWO RETIRE SHAPES — AND WHERE EACH ONE APPLIES.**  Closing a `wt.claim.<slug>` row
has exactly TWO shapes, and this runbook's executor uses the SECOND one, because it never
owns the rows it reads:

- **SHAPE A — GIT-LANE WORKTREE MODE (DELETE; the lane's OWN rows).**  The git lane's
  Worktree Mode deletes ITS OWN KV rows after the worktree removal, with its own
  `shared_meta_kv` tool call: **one key per call, read-back `{}`** — the chained cleanup
  after the merge is `delete_keys wt.claim.<slug> + wt.active.<branch>.<task-id>`.  This
  shape applies to a row the closing lane itself wrote, in its own partition.
- **SHAPE B — RETIRE EXECUTOR (RETIRE IN PLACE; rows the closer does NOT own).**  The
  retire EXECUTOR is DB-free and has NO KV-purge step, so it never deletes a foreign
  row.  Such a row is closed PER-ROW, IN PLACE, with the row **KEPT for audit**:

  ```sql
  UPDATE shared_context_metadata
     SET meta_value = jsonb_set(meta_value,'{state}','"retired"')
   WHERE id = <row id> AND meta_key = 'wt.claim.<slug>';
  ```

  **`state` IS A KEY INSIDE `meta_value` (JSONB) — THERE IS NO `state` COLUMN.**  One row
  per call, with a receipt naming the row it closed.

  **THE VERB AND THE SEAT ARE NAMED — THE EXECUTOR NEVER RUNS THE STATEMENT.**  The
  retire executor is DB-free: it PRINTS the runbook's SHAPE B predicate (the row's OWN
  id + meta_key, with the state-before) and RECORDS it; it NEVER executes it.  The
  statement is executed by the ONLY in-house DML verb that can reach a row in ANOTHER
  lane's partition — `shared_meta_kv` CANNOT do this job, because its `context_key`
  auto-resolves to the CALLER, so a closer can never reach the creator's partition:

  - **THE VERB: `ens_db_repair_execute`** (`daemon/tools/ens_db_tools.py:939`).
  - **THE SEAT: `maintenancer`** — the only seat holding the `ens-db` category
    (`agents/maintenancer/meta.json`).
  - **THE THREE GATES:** the kill-switch `ENSEMBLE_REPAIR_ENABLED`; input validation
    (no `.sql` filename, no non-idempotent DML, no self-surgery); and the single-use
    confirm nonce (5-minute TTL, action-bound — the DRY-RUN mints it, the CONFIRM
    consumes it).
  - **THE RECEIPT:** every dry-run AND every committed repair writes a `repair_log`
    row in the SAME `BEGIN/COMMIT` as the repair — that row (its id, or the read-back)
    IS the receipt.

  **UNTIL A RECEIPT EXISTS, THE DEBT IS VISIBLE.**  The printed action carries
  `executor=ens_db_repair_execute`, `seat=maintenancer` and `status=pending-executor`;
  the close receipt's `kv_receipt` is `null`.  The executor's post-close verification
  leg re-reads the census rows for the closed path and flags every row that is STILL
  `active` on STDERR as
  `wt-stage-kv-overdue: path=<path> key=<meta_key> state=active reason=kv-retire-overdue`,
  and records `kv_retire_overdue` in the close receipt.  A census re-read that could not
  be performed leaves `kv_retire_overdue: null` — that value means UNVERIFIED (the
  verification could not be performed), NEVER "clean": a reader must not read `null`
  as a clean bill.  The removal succeeded, the retire did not, and the debt is VISIBLE,
  never silent.  **THE RECEIPT RECONCILES THE SHARED CENSUS (2026-12-28):** the
  verification re-reads the census after the removal — the census is a SHARED export,
  and another lane (or a re-armed claim) CAN change it between the decision-pass read
  and this re-read, so a row can be `active` in the re-read and absent from the
  decision-pass read (the mixed state).  One row can also read `active` there AND carry
  an executor receipt — the census file cannot see the committed `jsonb_set`.  An
  EXECUTOR-RECEIPTED action is NOT overdue (overdue means STILL `pending-executor`): a
  receipted still-active row is recorded as `wt-stage-kv-reconciled: …
  reason=executor-receipted(<receipt>)`, and the close receipt's `kv_retire_verification`
  field names WHICH it was (`executor-receipted` / `pending-executor` / `settled` /
  `unverified`).

**NEVER BULK-DELETE CLAIM ROWS** and never `clear_all` a partition to tidy up a claim:
**a stale row is closed per-row, with a receipt.**  A stale `active` row is the gate
doing its job — the cure is CLOSING that claim (the owning lane's SHAPE A, or SHAPE B
for a foreign row), never narrowing the gate.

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
  row (`wt.claim.*` with the `stage_tag` field) — the executor
  never guesses the tag from it; the caller reads that row and passes the
  tag it names.  Since 2026-12-27 that row is written AT CREATION by the
  creating lane, from the payload the house helper
  `scripts/maintenance/create_stage_tree.sh` prints (the WRITTEN fields
  `release_version` / `stage_tag` / `head_sha` / `owner_instance` beside
  `path` / `slug` / `branch` / `state` / `role`).  **AMENDED 2026-12-27 — THE ROW'S
  `state` IS `active`, NOT `staged`:** the staged-ness of the release is carried by
  the `stage_tag` FIELD, and the row's `state` is the house LIVE-claim vocabulary
  (`live = {active, claimed, running, open}`; `dead = {closed, released, done, retired,
  merged}`).  A state in NEITHER vocabulary — `staged` — classifies the row UNKNOWN on
  the owner-unresolved fallback path and the tree is refused as OWNERSHIP_UNKNOWN, which
  is the defect the creation-time row exists to fix.  (The executor's own header comment
  still reads `state: staged`; that comment is stale on this point and the executor file
  is owned by a sibling lane.)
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
- `OWNED_BY_DEAD_LANE`, `NOT_OWNED`, `NOT_APPLICABLE` ⇒ may proceed —
  **in THIS runbook's GENERIC reclaim contract. THE CLOSE PATH IS THE ONE
  EXCEPTION (2026-12-28): the sibling runbook's stage-tree CLOSE gate
  (`--close <path>`) REFUSES `NOT_OWNED` with
  `wt-stage-refuse: path=<path> guard=S2 reason=no-claim-row` — a close
  asserts WHOSE claim row carried it, and a COMPLETE census read that
  names NO owner-bearing row is no authority to close under. The
  permissive reading stands for the RECLAIM path only; it never carries a
  stage-tree close, and the close receipt's `ownership-leg=S2-O2` is
  named ONLY on a DEAD-lane verdict carried by an owner-bearing row.**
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
  refused and `--apply` removes nothing.

OWNER-LIVENESS LEG (2026-12-20) — the gate gains an owner-liveness leg on top
of the canonical vocabulary above. A claim row is no longer classified by its
free-form `state` alone: a claim row whose recorded owner instance is confirmed
TERMINAL is a DEAD claim (permissive for the retire path); an owner confirmed
LIVE keeps it an ALIVE claim; an unresolved or unreadable owner stays UNKNOWN
-> REFUSE (fail-closed, named per row). The leg is an INPUT (a read-only
`instances` read supplied via `--instance-status`), not a daemon write.

- Owner resolution precedence (fixed): explicit instance-id fields
  `owner_instance`, `instance_id`, `developer_instance`, `coder_instance`,
  `instance` (first non-empty wins) -> then the row's `_context_key` (the KV
  partition key = the writing lineage's tree-root instance id, carried by the
  census `context_keys` map; an ambiguous key never resolves) -> else UNRESOLVED.
- Instance status sets: LIVE = running, waiting, paused, waiting_children, idle,
  queued (non-terminal = live, fail-closed); TERMINAL = completed, terminated,
  error, failed. A status outside both sets is UNKNOWN.
- Decision table, in order: state in {closed, released, done, retired, merged} ->
  DEAD (`state_vocabulary:dead`); owner LIVE -> ALIVE (`owner_live:<status>`);
  owner TERMINAL -> DEAD (`owner_terminal:<status>`, terminal-owner -> DEAD);
  owner status outside the vocabulary -> UNKNOWN (`owner_status_unknown:<status>`);
  owner unresolved OR no liveness input -> state fallback:
  {active, claimed, running, open} -> ALIVE (`state_vocabulary:live` /
  `state_nonlive_owner_unresolved:<state|missing>` /
  `state_nonlive_owner_unverified:<state|missing>`), everything else -> UNKNOWN
  (REFUSE, unresolved -> REFUSE).
- Reason tokens (`liveness_source`): `state_vocabulary:dead`,
  `state_vocabulary:live`, `owner_live:<status>`, `owner_terminal:<status>`,
  `owner_status_unknown:<status>`,
  `state_nonlive_owner_unresolved:<state|missing>`,
  `state_nonlive_owner_unverified:<state|missing>`.
- HARD RULES: no state value alone clears a claim except the pre-existing DEAD
  vocabulary; an unresolved or unreadable owner NEVER yields DEAD; with NO
  instance-status input the classification is EXACTLY the previous behaviour; an
  EMPTY instances read is NO input; the ownership census completeness rule
  (`census_read_is_complete` = non-empty AND all rows parsed) is unchanged;
  OWNED_BY_DEAD_LANE still requires a COMPLETE census.

NEW INPUT `--instance-status FILE` (env default `ENSEMBLE_WT_INSTANCE_STATUS`):
JSON either a flat `{instance_id: status}` object or an envelope
`{"read_at": <ISO-8601>, "source": "instances", "statuses": {...}}` produced
by a READ-ONLY whole-`instances` SELECT. The census file gains optional
top-level `context_keys` (meta_key -> context_key, only keys that appear under
exactly ONE context_key), `ambiguous_keys` (list) and `read_at`; the executor
attaches `_context_key` / `_context_key_ambiguous` to each row. A legacy census
(no context_keys) behaves exactly as before.

Fail-closed: a missing input = today's behaviour; an unreadable/empty input in a
dry-run proceeds WITHOUT the liveness leg and prints
`instance-status=unavailable(<err>)`; in `--apply` an explicitly-passed-but-
unreadable input is a HARD-REFUSE rc=78
`instance-status-unreadable-in-apply-mode` (nothing removed).

Evidence: per-tree TEXT token
`owner=<instance[:8]|->:<status|->:<liveness_source>[@<read_at>]` before
`reasons=`; the refusal token
`ownership=<VERDICT>(<reason>;src=<liveness_source>)`; `--json` per-tree fields
`owner_instance`, `owner_status`, `liveness_source`, `liveness_read_at`;
top-level `ownership_census.{sha256,read_at,context_keys,ambiguous_keys}` and
`instance_status.{source,sha256,read_at,count,error}`.

The leg is an INPUT supplied via the executor's `--instance-status` flag
(read-only instances read), not a daemon-side mutation. S2-O2
(claim-row ownership for CLOSING a stage tree) is a DIFFERENT gate and is
unchanged by this leg.
PROCESS CENSUS COMPLETENESS (D7 leg a — loud UNKNOWN, fail closed where it counts)

- an UNREADABLE `/proc/<pid>/cwd` is **UNKNOWN-HELD** — never unheld: a
  process you cannot inspect may be holding the tree (on a nea-space probe,
  root-owned processes are exactly this blind spot);
- the scan is classified into exactly THREE states (entries present vs
  entries inspectable, reusing the decision core's `read_process_table` /
  `ProcessTable.complete`):
  * **complete** — every entry inspected: `held=no` (or `held=yes:<pids>`
    when a holder is seen);
  * **partial** — the scan RAN but some entries are blind (the normal state
    on this host: the privileged scan is not granted).  A partial census
    **degrades LOUDLY and never refuses by itself**: the verdict line
    carries `held=unknown(census-partial)` and every RETIRE payload carries
    `;census=partial`.  It is **never pass-shaped**: it must never read as
    "no holders".  Refusing every non-keep tree on a permanently-partial
    census is the `retire=0`-forever state this instrument exists to fix.
  * **unavailable** — the census could not be read AT ALL (nothing was
    scanned): **REFUSE**, fail closed
    (`held=unknown(proc-census-unavailable:<err>)`) — zero evidence is not
    "no holders";
- holders that CAN be seen are refused with their pids named
  (`held=pids:<pids>`); the scanner's own pid is excluded;
- the VOLATILE counters (`inspected=` / `of=` / `unreadable=`) print to
  **stderr**, never stdout — stdout stays byte-identical across runs;
- `--proc-root` exists ONLY as a test seam (fixture injection); never pass
  it in production.

NOTE (2026-12-15): the `--apply` behaviour under a PARTIAL census was not
decided in the instrument lane — a partial census no longer blocks a
DRY-RUN verdict, and `--apply` remains fenced for this lane; the front door
owns that decision.

NOTE (2026-12-20) — OCCUPANCY PROOF OBLIGATION (cross-reference): the
PROCESS CENSUS COMPLETENESS leg above is the `/proc` leg; from 2026-12-20 an
unreadable same-uid pid is additionally classified by ONE allow-listed
privileged proof leg (sibling runbook
`docs/runbooks/stage-tree-lifecycle.md` §S4b item 6b): `sudo -n -- lsof -a -p <pid> -Fpn`,
read-only, rc in {0,1} with EMPTY stderr and at least one captured absolute name.
Outcome: a captured path AT or BELOW the candidate's REAL root ⇒ HELD; a COMPLETE
capture whose every path lies OUTSIDE the root ⇒ the pid is cleared by proof
(`proc:cleared:pid=<pid>:leg=sudo-lsof-p`); a proof error / zero live-pid names /
unparseable capture ⇒ UNKNOWN ⇒ REFUSE. The fail-closed rule is unchanged
(`REFUSE(now-occupancy-unknown)` rc=4), NO NAME WHITELIST applies (the exemption is
a proof, never a process name — `gpg-agent` is not added to any vocabulary), and a
seam run (`--proc-root <fixture>`) abstains and stays fail-closed. The two-leg strict
merge and the `REFUSE(now-occupancy-unknown)` line shape are unchanged.

NOTE (2026-12-21) — S6 PRE-APPLY ATTESTATION CAPTURE (cross-reference): from
2026-12-21 the executor CAPTURES the build-provenance sidecar facts BEFORE
`git worktree remove` for every RETIRE tree whose S6 receipt is absent (the
receipt predicate is the sibling runbook's S6 one: an unreadable or block-less
manifest is the SAME absence, and the block counts as present only when it is a
NON-EMPTY object). `--evidence-dir PATH` (env `ENSEMBLE_RETIRE_EVIDENCE_DIR`)
names where the per-tree `s6-attestation.json` record + both sidecar copies
land; the `--apply` default is `<install-root>/data/evidence/stage-tree-retire-<YYYYMMDD>/`;
a dry run previews ONLY with an explicit dir (stdout byte-identity holds). A
MISSING sidecar is recorded `absent` and never blocks; an attestation that
cannot be WRITTEN is fail-closed: `REFUSE(now-attestation-unwritable)` rc=4,
nothing removed for that tree. See the S6 addendum in
`docs/runbooks/stage-tree-lifecycle.md` §3.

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
scripts/maintenance/retire_stage_trees.sh --census <census.json>

# with the owner-liveness leg (read-only instances read)
scripts/maintenance/retire_stage_trees.sh --census <census.json> \
    --instance-status <instance-status.json>
# with the S6 pre-apply attestation capture — [--evidence-dir PATH]
# (env ENSEMBLE_RETIRE_EVIDENCE_DIR; the --apply default is
# <install-root>/data/evidence/stage-tree-retire-<YYYYMMDD>/; a dry run
# previews only with an explicit dir)
scripts/maintenance/retire_stage_trees.sh --apply --census <census.json> \
    --evidence-dir <evidence-dir>
# act (promote-success event / scheduler)
scripts/maintenance/retire_stage_trees.sh --apply --census <census.json>

# machine-readable verdicts
scripts/maintenance/retire_stage_trees.sh --json
```

Each verdict line records the axes:

```
<VERDICT> <path> role=<r|-> tag=<t> head=<sha> dirty=<n>
    unpushed=<n|unknown> held=<no|yes:pids|unknown(census-partial)|
    unknown(census-unavailable:<err>)>
    d4=<elsewhere|nowhere-else> ownership=<verdict|unavailable>
    owner=<instance[:8]|->:<status|->:<liveness_source>[@<read_at>]
    reasons=<comma-separated named reasons>
    [retire-proof=successor=<tag>;event=<name>;ts=<journal ts>;
     source=<journal file>;head=<full sha>;tag=<tag>;census=<proc state>]
```

The ownership verdict carries the liveness source as a refusal suffix when it
refuses: `ownership=<VERDICT>(<reason>;src=<liveness_source>)`.

A RETIRE verdict carries the `retire-proof=` trailer: the proving promote
EVENT, the journal SOURCE FILE it was read from (the live
`releases/state.json` window OR a rotated
`releases/journal-history/*.json` archive), the git ancestry (full HEAD
sha + the tree's tag) and the PROC-census state at decision time
(`complete|partial|unavailable`).
(`complete|partial|unavailable`).

### --json evidence fields (owner-liveness leg)

Per-tree: `owner_instance`, `owner_status`, `liveness_source`,
`liveness_read_at`. Top-level: `ownership_census.{sha256,read_at,context_keys,
ambiguous_keys}` and `instance_status.{source,sha256,read_at,count,error}`.
### Census provenance — what the ownership census IS and how to produce it

TWO CENSUSES, TWO LEDGERS.  The ownership census (below) answers "which lane
owns this checkout"; the PROCESS census answers "does a live process hold
it" and is a TWO-LEDGER read of its own: the dispatch ledger is
`job_queue_items` PLUS the live `message_queue` rows (status
pending/ready/processing/retrying), because a `send_message(load_skill=...)`
dispatch appends a `<meta>` trailer after its typed kind token and the child
dispatch is where that token survives.  A DB role without SELECT on
`message_queue` degrades the WHOLE census — fail-closed: `measurement:
degraded`, `in_flight: null`, `suppression_reason: ledger_read_failed`,
EXIT_FAILURE.  A blind census must never read as "nothing in flight".

The operational ownership census is the **shared meta KV** written by the
git lane's Worktree Mode: the `wt.active.<branch>.<task-id>` and
`wt.claim.<slug>` rows (each carries `path`, `slug`, `state` — `active` =
a LIVE claim, `closed|released|done|retired|merged` = a dead lane, anything
else = UNKNOWN ⇒ REFUSE).  There are exactly two ways to get those rows into
the file the script takes:

```bash
# (a) the executor's own tool lane (preferred — the same rows the fence reads)
#     dump the shared-meta-KV state to a JSON object; the value is already the
#     `{key: row}` shape the script consumes.
#     CAVEAT (N2, 2026-12-15): `shared_meta_kv` returns ONE partition (the
#     tree-root instance's).  A single-partition read is NOT a complete census
#     on its own — the script REQUIRES the scope marker "whole-table", so a
#     bare partition read is refused (census_scope_partition).  The operational
#     census is the WHOLE-TABLE read over shared_context_metadata (route (b)).
#     The tool lane is useful to INSPECT one lane's claim, never as the census.
shared_meta_kv            # read-only list — inspection only

# (b) the DB directly (read-only), when the tool lane is unavailable: the KV
#     rows live in `shared_context_metadata` (context_key / meta_key /
#     meta_value JSONB — daemon/repositories/shared_meta_kv/models.py:49).
#     FILTER TO THE CLAIM SHAPE: object-valued rows that carry `path`.  The
#     wt.* key space also holds SCALAR provenance sub-keys (e.g.
#     `wt.claim.<slug>.head` = a sha string); those are not claims, and a
#     raw dump would count them as SKIPPED -> the W4 completeness rule would
#     (correctly) refuse everything.
# N2: emit the scope marker so the script accepts the read as complete.
#     The `rows` object is the claim-shape dump; `scope` is the literal
#     "whole-table" (anything else — or a bare object — is refused).
#     THE MARKER IS A TRUSTED PRODUCER DECLARATION: the script is DB-free
#     by design and cannot verify the read covered the whole table — only
#     THIS whole-table read-only SELECT may produce the marker.  Wrapping a
#     `shared_meta_kv` partition read in the marker is forbidden and is
#     exactly the fail-open the marker exists to prevent.
psql "$READ_ONLY_DSN" -A -t -c "SET default_transaction_read_only=on" \
  -c "SELECT json_build_object('scope', 'whole-table', 'rows',
          (SELECT json_object_agg(meta_key, meta_value)
           FROM shared_context_metadata
           WHERE (meta_key LIKE 'wt.active.%' OR meta_key LIKE 'wt.claim.%')
             AND jsonb_typeof(meta_value) = 'object'
             AND meta_value ? 'path'))" \
  > /tmp/wt-census.json

# EMPTY RESULT (no claim rows at all): json_object_agg returns NULL on zero
# rows, so the dump becomes `{"scope":"whole-table","rows":null}`.  That is
# an EMPTY read (incomplete(empty-read)), NOT a JSONDecodeError — handle it
# by treating a NULL rows field as {} (no claims).  The script already does
# this: read_census returns None only when the whole file fails to parse; a
# NULL rows field is caught as census_scope_partition(rows must be a JSON
# object) -> REFUSE, which is the correct fail-closed answer for a census
# that returns nothing.  To make an empty read explicit, normalise it:
jq 'if .rows == null then .rows = {} else . end' /tmp/wt-census.json \
   > /tmp/wt-census.json.tmp && mv /tmp/wt-census.json.tmp /tmp/wt-census.json

# TWO-ARTIFACT READ-ONLY RECIPE (2026-12-20): the census gains optional
# top-level `context_keys` (meta_key -> context_key, only keys that appear
# under exactly ONE context_key), `ambiguous_keys` (list) and `read_at`; the
# executor attaches `_context_key` / `_context_key_ambiguous` to each row.
# A legacy census (no context_keys) behaves exactly as before.
# (1) OWNERSHIP CENSUS — whole-table, claim-shape, with context_keys.
#     VALIDATED read-only against the live DB 2026-12-20 (239 rows,
#     238 context_keys, 1 ambiguous key).  PostgreSQL does not support
#     DISTINCT inside a window function, so the per-key grouping is a
#     GROUP BY (never a window function).
psql "$READ_ONLY_DSN" -A -t -c "SET default_transaction_read_only=on" \
  -c "WITH claim_rows AS (
        SELECT meta_key, meta_value, context_key
        FROM shared_context_metadata
        WHERE (meta_key LIKE 'wt.active.%' OR meta_key LIKE 'wt.claim.%')
          AND jsonb_typeof(meta_value) = 'object'
          AND meta_value ? 'path'
      ),
      ctx AS (
        SELECT meta_key, min(context_key) AS context_key, count(DISTINCT context_key) AS d
        FROM claim_rows
        GROUP BY meta_key
      )
      SELECT json_build_object(
        'scope','whole-table',
        'rows', (SELECT json_object_agg(meta_key, meta_value) FROM claim_rows),
        'context_keys', (SELECT json_object_agg(meta_key, context_key) FROM ctx WHERE d = 1),
        'ambiguous_keys', COALESCE((SELECT json_agg(meta_key) FROM ctx WHERE d <> 1), '[]'::json),
        'read_at', now()::text
      );" \
  > /tmp/wt-census.json

# (2) INSTANCE STATUS — read-only whole-`instances` SELECT:
psql "$READ_ONLY_DSN" -A -t -c "SET default_transaction_read_only=on" \
  -c "SELECT json_build_object('read_at', now(), 'source', 'instances',
          'statuses', (SELECT json_object_agg(instance_id, status) FROM instances))" \
  > /tmp/wt-instance-status.json

# Pass the instance-status artifact to the executor:
#   scripts/maintenance/retire_stage_trees.sh --census /tmp/wt-census.json \
#       --instance-status /tmp/wt-instance-status.json
# (or set ENSEMBLE_WT_INSTANCE_STATUS=/tmp/wt-instance-status.json).

# SCOPE MATTERS, and the census reports it honestly.  Two shapes were
# measured on the live host (2026-12-15):
#   * the CURRENT tree-root context (what `shared_meta_kv` returns) — the
#     live lane claims of THIS dispatch tree: 2 rows -> retire=14;
#   * the whole table (all historical contexts) — 206 claim rows, of which 56
#     still carry `state: active` from long-finished lanes.  A historical
#     `active` row is READ AS A LIVE CLAIM (that is the fail-closed rule):
#     the trees it names REFUSE with
#     `ownership=OWNED_BY_LIVE_LANE(live_lane_owns_candidate:kv_census:…)`,
#     so the whole-table run retires only 3.  That is the gate doing its job
#     on stale claims — the cure is CLOSING those claims (giter's Worktree
#     Mode), never narrowing the gate.  (These are the 2026-12-15 PRE-fix
#     figures, recorded for provenance; the POST-fix whole-table figures are
#     pending the final gate's read-only run — do not quote them as current.)
```

THE REPRODUCTION COMMAND (real registry, read-only, dry-run — the exact
shape used by the instrument lane's D7 proof):

```bash
scripts/maintenance/retire_stage_trees.sh --census /tmp/wt-census.json
# -> current=<tag> rollback=<tag> staged=<tag> staged-source=journal
#    apply=False candidates=N keep=3 refuse=K retire=R
#    proc-census=partial
#    ownership-census=complete(rows=2,skipped=0,scope=whole-table) ...
```

Without `--census` the ownership gate is `unavailable(no-census-source)`
and every non-keep tree REFUSES (`retire=0`) — that is the DEFAULT
invocation's shape, and it is correct: a missing census is an incomplete
read.  `retire>0` therefore REQUIRES the census file above.

W4 (census completeness): completeness is **ALL ROWS PARSED**, not
"non-empty".  A row that is not an object, or that carries no usable
`path`, is counted as SKIPPED — the census summary prints
`complete(rows=N,skipped=0)` (or `incomplete(unparsed-rows=K/of=N)`), and
ANY skipped row makes the read INCOMPLETE ⇒ `OWNERSHIP_UNKNOWN` ⇒ REFUSE
(the unparseable row may be the very claim that owns the candidate).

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
| process census partial | loud UNKNOWN (`held=unknown(census-partial)`, `;census=partial`) | verdict stands; never pass-shaped |
| process census unavailable | nothing scanned (fail closed) | REFUSE, named |
| commits exist nowhere else | D4 — ABSOLUTE, not overridable | REFUSE, named |
| unpushed > 0 | per-tree push truth — ABSOLUTE, not overridable | REFUSE, named |
| dirty > 0 | REPORTED + refused by default | REFUSE, named |
| process cwd under path (visible) | held — refused, re-checked pre-removal | REFUSE, named |
