# Stage-Tree Lifecycle — Option B (release stage worktree closed after the promote ceremony)

**Commission:** ENSEMBLE-49-B (Option B). **Ruling:** the release lane closes its stage
worktree; standing footprint between releases -> 0; never `--force`, never `rm -rf` the tree.
**Ownership:** the release lane CREATES the stage tree; the ceremony lane CLOSES it.
**Scope:** this runbook only. No DB skill is edited here.

---

## THE RULING AND ITS ONE DEVIATION

**Ruled:** Option B.

**Ground truth (verified read-only):** the promote / rollback / journal / boot-sweep /
ledger lanes never read the stage tree.

**The deviation — the ceremony's read-only pre-flight DOES read it:**

- DB skill `staged-release artifact-integrity verification (S1 read-only lane)`,
  id `7ebf4c16-dafd-464a-a940-1f07e1aa6c4b`;
- sibling `staged-release-artifact-verification`,
  id `a6464ff2-d255-4630-8a22-a639399e6c8d`.

2 of that skill's 4 sha waypoints live ONLY in the stage tree:

- `<tree>/dist/ensemble-prod.build-provenance.json`;
- `<tree>/frontend/dist/frontend/browser/index.html.build-provenance.json`.

`releases/<v>/` keeps NO sidecar copy — deliberate house rule
(`.agents/shared/planning/aegis-security-family/phase6-plan.md:256`; `scripts/upgrade/stage.sh`
G3 excludes the FE sidecar from the payload). The skill's migration-census / drift /
fe_index legs also run inside the tree.

⇒ Closing BEFORE the ceremony makes S1 **unrunnable**, not stale.

⇒ **THE CLOSE FIRES AFTER THE PROMOTE CEREMONY COMPLETES.** The creator creates and
hands over; the ceremony lane closes (ownership: the tree's claim row — §S2-O2 — or, for
a tree with no claim row, the creator-gone leg §S2-O3; the journal-derived creation
receipt §S2-O1 is an OPERATOR check, never an executor-emitted leg — §S2). Standing
footprint between releases is still 0.

### THE ONE AUTHORITY PER TREE (2026-12-27) — CREATOR, CLOSER, CREATOR-GONE

**ONE tree, ONE authority, and it is WRITTEN DOWN HERE.** Before this section this
runbook carried two statements that disagreed: §5 said "the release lane that built the
tree never closes it", while a close by another lane HAD happened. The reconciliation is
ONE rule with ONE narrow exception — and the exception is named, bounded and gate-bound.

| Role | Who | When |
|---|---|---|
| **THE CREATOR** | the release lane that stages `<v>` | it creates the tree WITH the house helper `scripts/maintenance/create_stage_tree.sh` and WRITES the tree's `wt.claim.<slug>` row AT CREATION — BEFORE `stage.sh` runs. The claim row is part of the CREATION, never a later courtesy. |
| **THE CLOSER (normal)** | the CEREMONY LANE — the lane that runs the promote ceremony (`ari`; §5 is this runbook's ONLY definition of that term) | on the turn AFTER the promote for `<v>` completes, under the SAME S1-S6 gate and the SAME receipt vocabulary. |
| **THE CLOSER (creator-gone)** | the housekeeping / retire lane, under **S2-O3** and ONLY under S2-O3 | when the creator instance is confirmed TERMINAL the creator can never close its own tree, so the close authority passes. S2-O3's four legs are named in §S2-O3. |
| **THE NON-CLOSER** | the `worktree-reclaim` skill | it holds its own authority and its own guard set, and it never runs this gate. |

**"THE RELEASE LANE THAT BUILT THE TREE NEVER CLOSES IT" IS TRUE ONLY WHILE THE CREATOR
IS ALIVE.** It is the normal-case statement, not a permanent prohibition: when the creator
is gone, S2-O3 carries the close and the close receipt says which leg carried it.
**OWNERSHIP IS NEVER ATTRIBUTED BY TREE NAME** — the creator is proven by the claim row
it wrote at creation (§S2-O2), by the journal-derived creation receipt (§S2-O1 — an
OPERATOR check the executor never performs), or by the creator-gone leg (§S2-O3).

---

## 1. RULE

A release stage worktree is the builder's scratch, not a residue.

It is created by the release lane, read by staged verification, read once more by the
ceremony's S1 pre-flight, then CLOSED by the ceremony lane after a successful promote.

**IT IS CREATED WITH THE HOUSE HELPER, AND THE CLAIM ROW IS PART OF THE CREATION.**
The release lane creates the tree with `scripts/maintenance/create_stage_tree.sh`, which
creates the worktree, captures its `head_sha`, and PRINTS the exact `wt.claim.<slug>` row
payload; the lane writes that row with its OWN `shared_meta_kv` call BEFORE `stage.sh`
runs (the KV store is partitioned by the caller's `context_key`, so only the lane's own
call lands in the lane's partition). The row MUST carry the WRITTEN fields
`release_version` / `stage_tag` / `head_sha` / `owner_instance` (§S2-O2).

The staged payload in `releases/<v>/` is the deliverable. The tree is not.

(2026-12-21) On a BUILD HOST the 24 h retention rule in §12 applies to superseded stage
trees as well: a tree whose source is older than 24 h is retired there without the deep
checks of §3. See §12.

---

## 2. WHAT B DOES / DOES NOT DO

**B stops growth, it does not reclaim.**

B stops the next ~1.6 GiB per release from becoming permanent residue
(standing footprint between releases -> 0).

B does NOT reclaim the mass already resident. At 2026-12-03, the 12 glob-matched stage
trees held **18.00 GiB** (10 clean + tip-reachable = 15.04 GiB; 5 born that day); under the
worktree-reclaim skill's own rules (48h-cold / census-row / dirty-archive-first) only
**~1 of the 12** was removable that day.

**THE ARITHMETIC, WRITTEN OUT** (glob scope — the scope of the claim above):

```text
12 glob-named
  − 5 born that day (2026-12-03; <48h-cold, so not yet reclaimable)
  − 2 dirty (archive-first, §9 (iv))
  = 5 cold+clean
      − ~4 still carry census rows
      ⇒ ~1 removable
```

**MEASURED legs** (re-verified 2026-12-04, this round): the glob count at the 2026-12-03
census was **12**; the "born that day" count is **5**, read from the trees' own birth
times (2026-12-03 05:20:17Z, 07:31:19Z, 08:27:52Z, 09:53:25Z, 18:32:06Z); the dirty count
INSIDE the glob is **2** (`ensemble-src-wt-stage-v03137`,
`ensemble-src-wt-stage-v0342-rider`). The arithmetic is consistent: 12 − 5 − 2 = 5.
**ESTIMATE legs** (not measurements, and not measurable by this lane): "~4 still carry
census rows" and the derived "~1 removable" — both carry their own tilde; a tree's
census-row state is the reclaim skill's input, and this runbook reads no census row.
**The dirty count is 3 CLASS-wide, not 2** — the third, `ensemble-src-wt-merge-v03168`
(REMOVED 2026-12-04T17:09:19Z), is OUTSIDE the glob, so the glob-scoped arithmetic above is
UNCHANGED. At class scope the legs
are 16 − 5 − 3 = 8 cold+clean, and even that figure is an ESTIMATE: the three `sfw-*`
trees were born 2026-12-01 19:26Z, 2026-12-01 21:11Z and 2026-12-02 05:35Z, so their
<48h-cold state depends on the CENSUS HOUR, and a class-scoped count therefore cannot be
pinned to one number.

At 2026-12-04 the class is CONTENT-DEFINED (§3), so the census is larger than the glob:
**16 trees, 24.03 GiB standalone** (25,802,190,848 B, summed per tree at DISK usage —
`du -s --block-size=1`; the 12 glob-named are 18.01 GiB, rows 13-15 are 4.52 GiB and row 16
is 1.50 GiB; `du -sh` prints ~1.6G per tree, except the THREE dirty trees
`ensemble-src-wt-stage-v03137` (REMOVED 2026-12-04T16:43:31Z),
`ensemble-src-wt-stage-v0342-rider` (REMOVED 2026-12-04T16:43:32Z) and
`ensemble-src-wt-merge-v03168` (REMOVED 2026-12-04T17:09:19Z), which it printed as 1.5G —
all three REMOVED by the reclaim wave later the same day, so this census is a DATED
SNAPSHOT of 2026-12-04, not the live population). The `sfw-*` equivalents are the
glob's blind spot: each is registered, detached at a release tag, clean and sidecar-bearing
— and each holds a release payload that retention already evicted, so its binaries and FE
sidecar exist ONLY inside the tree (`ensemble-src-wt-sfw-stage` REMOVED
2026-12-04T16:43:22Z; `ensemble-src-wt-sfw-gate` REMOVED 2026-12-04T16:43:17Z; only
`ensemble-src-wt-sfw-stage2` survives). `ensemble-src-wt-merge-v03168` is the SECOND blind
spot: it is detached at tag v0.31.68, carries both sidecars, and holds the ONLY copy of
v0.31.68's binary — and it is DIRTY (four untracked tester files, §9 (iv))
(REMOVED 2026-12-04T17:09:19Z — that ONLY copy is gone; see §9 (iv) and the attestation
addendum).

Landing this rule does NOT empty the disk. The standing backlog is a separate reclaim
question (one writer per path, on the Emperor's green).

---

## 3. THE STAGE-TREE CLOSE GATE

**Refuse by default.** Evaluate per tree, immediately before the verbs. ALL must hold.

**SCOPE — this gate applies ONLY to release stage trees.** The class is CONTENT-DEFINED,
not name-defined: a release stage tree is a tree that is (a) DETACHED at a release tag AND
(b) CARRYING build-provenance sidecars (`dist/ensemble-prod.build-provenance.json` and
`frontend/dist/frontend/browser/index.html.build-provenance.json`). The name is a HINT,
never the definition.

The census of that class is a DATED SNAPSHOT (2026-12-04): the glob `ensemble-src-wt-stage-*`
(12 trees at the census) plus the measured equivalents `ensemble-src-wt-sfw-stage` (tag
v0.32.2) (REMOVED 2026-12-04T16:43:22Z), `ensemble-src-wt-sfw-stage2` (tag v0.32.4) (REMOVED
2026-12-04T19:28:18Z), `ensemble-src-wt-sfw-gate` (tag v0.32.3) (REMOVED
2026-12-04T16:43:17Z) and `ensemble-src-wt-merge-v03168` (tag v0.31.68) (REMOVED
2026-12-04T17:09:19Z) — **16 trees AT THE CENSUS; ELEVEN have since been removed.** The
census is a SNAPSHOT of the class, not the rule: a tree that satisfies (a)+(b) is IN the
class whatever it is called, and a tree that satisfies neither is OUT of it whatever it is
called. The bare glob is NOT the class — it missed the `sfw-*` equivalents AND
`merge-v03168`, every other guard leg of which passes for them (see §9 for the fourth
equivalent, measured into the class this round).

**ADDENDUM POINTER — THE CLASS IS 5 TREES NOW (re-measured 2026-12-04 ~19:5xZ).** The
attestation addendum (`.agents/shared/planning/worktree-close-after-merge/stage-tree-attestations-2026-12-04.md`,
addendum 2026-12-04) recorded the class at **10 survivors** after the first reclaim wave
(~16:41Z → ~17:09Z); a SECOND wave of the SAME reclaim run (`staleness-reclaim-20261204T145235Z`)
removed FIVE MORE class members at ~19:28Z — `ensemble-src-wt-sfw-stage2`,
`ensemble-src-wt-stage-ari-empyrea-v0328`, `ensemble-src-wt-stage-v0325`,
`ensemble-src-wt-stage-v0326`, `ensemble-src-wt-stage-v0327` — leaving **5 class trees**
(`stage-v0.32.11`, `stage-v0.32.12`, `stage-v0.32.13`, `stage-v0.32.15`, `stage-v3214`). A
host-wide predicate sweep returns **6** — the 5 survivors PLUS the canonical checkout
`/home/nea/ensemble-src` (detached at v0.30.9, both sidecars present), which was never a row
of the capture table. Every count quoted elsewhere in this runbook that names a class
population is a CAPTURE-TIME figure and is labelled as such.

**THE PREDICATE IS AUTHORITATIVE; THE CENSUS IS A LABEL.** Re-measured 2026-12-04 (capture
time): the glob matched **13** names — the 13th, `ensemble-src-wt-stage-v0.32.16` (born
2026-12-04 12:05:51Z), carried BOTH sidecars and its HEAD equalled `v0.32.16^{commit}`, but
it is **NOT DETACHED** (HEAD -> `refs/heads/release/v0.32.16`) — it is the IN-FLIGHT
release's stage tree, not a finished one. It fails leg (a) and is therefore **OUT of the
class** (its 1.50 GiB is not in the 24.03 GiB above), and it must NOT be closed before its
own promote. **Re-measured again at 2026-12-04 ~19:5xZ the glob matches 7 names**, and a
FOURTEENTH name has appeared since the census — `ensemble-src-wt-stage-v0.32.17` (DETACHED
at tag `v0.32.17`, BE sidecar present, **FE sidecar absent**) — which fails leg (b) and is
therefore OUT of the class on that count alone. The name is a HINT; the predicate decides.

### S1 DONE-PURPOSE
`<v>` is the version whose promote COMPLETED (the upgrade journal's current release ==
`<v>`) AND whose tag the tree must carry. Read-only evidence: the upgrade journal's
current release == `<v>`, or `release_info` shows `<v>` live.

**Nothing after the promote reads the tree EXCEPT the §4 attestation capture.**


### S2 OURS + ATTRIBUTED
S2 has two halves — OWNERSHIP (may this lane close the tree?) and ATTRIBUTION (which release
is it?). BOTH must hold.

**OWNERSHIP — exactly ONE of THREE legs must carry it, and the legs are NOT
interchangeable:**

- **S2-O2 CLAIM ROW (ownership transfer) — THE PRIMARY LEG, AND THE ONE THE HOUSE
  HELPER MAKES INEVITABLE.** The tree's `wt.claim.<slug>` row names this
  lane's release `<v>`. The claim row MUST carry the WRITTEN FIELDS `release_version=<v>`
  and `stage_tag=<tag>` (in addition to `path`, `slug`, `branch`, `state`) — S2-O2 reads
  exactly those two fields. The release lane writes/refreshes that claim row when it
  CREATES the stage tree, BEFORE `stage.sh` runs — the house helper
  `scripts/maintenance/create_stage_tree.sh` creates the tree AND PRINTS the exact
  `wt.claim.<slug>` row payload, and the LANE writes it with its OWN `shared_meta_kv`
  tool call (the KV store is PARTITIONED by the caller's `context_key`, so only the
  lane's own call lands in the lane's partition — no other process can write it for
  the lane).
  **A version mentioned in `purpose` is NOT ownership evidence; equality is by field.**
  `purpose` is free text and may name a version, a tag or both — a substring match on it
  is NEVER ownership. Ownership is established ONLY by `release_version` / `stage_tag`
  EQUALITY against this lane's `<v>` / `<tag>`.
  **THE FIELD CONTRACT (2026-12-27) — WHAT THE CREATION-TIME ROW MUST CARRY.** The row
  the house helper prints carries these WRITTEN fields: `path`, `slug`, `branch`,
  `state`, `role`, `release_version`, `stage_tag`, `head_sha` and `owner_instance`.
  **`state` IS `active` — THE HOUSE LIVE-CLAIM VOCABULARY, NOT `staged`.** The ownership
  census reads the row's `state` against TWO closed vocabularies — live = {`active`,
  `claimed`, `running`, `open`} and dead = {`closed`, `released`, `done`, `retired`,
  `merged`} (`scripts/maintenance/disk_reclaim_eligibility.py`) — and a state in NEITHER
  (`staged`) is OUT OF VOCABULARY: on the owner-unresolved fallback path it yields
  `state_nonlive_owner_unresolved:<state>` → UNKNOWN → the tree is classified
  `OWNERSHIP_UNKNOWN` and REFUSED, which is the exact defect the creation-time row
  exists to fix. **THE STAGED-NESS OF THE RELEASE IS CARRIED BY THE `stage_tag` FIELD
  (which S2-O2 reads by EQUALITY), NEVER BY THE `state` VALUE.**
  **RE-READ THE CLAIM ROW AT CLOSE TIME — A THIRD, DISTINCT REFUSAL.** The row is read
  again immediately before the verbs: a row whose `head_sha` does not match the tree's
  HEAD is REFUSED —
  `wt-stage-refuse: path=<path> guard=S2 reason=claim-row-stale` — and the row is NEVER
  silently refreshed to make it match. `claim-row-stale` is a THIRD reason, distinct from
  both `no-claim-row` and `claim-row-lacks-release`: the row EXISTS, names the right
  release, and still fails on a stale head. A stale row is a fact about the tree's state,
  not a clerical error to paper over.

- **S2-O1 CREATION RECEIPT — AN OPERATOR/HUMAN CHECK, NEVER AN EXECUTOR LEG, AND A
  FALLBACK — NEVER THE PRIMARY LEG.** **ONE MODEL, STATED ONCE (2026-12-28):** S2-O1
  (the creation receipt — the systemd user journal's `ensemble-exec-*` line) is an
  OPERATOR/HUMAN check, never an executor leg and never executor-emitted; S2-O2 (the
  tree's `wt.claim.<slug>` row with its WRITTEN `release_version` / `stage_tag` fields)
  is THE executor-read leg; S2-O3 is the creator-gone leg. (An earlier heading presented
  S2-O1 as machine-checkable and superseding the spec-only text — that was the N1-class
  overstatement: the executor performs no journal read, so a check only a human can
  confirm is not a machine-checkable executor leg. The reconciled model is the one
  stated here.)
  **THE CREATION RECEIPT IS THE SYSTEMD USER
  JOURNAL'S `ensemble-exec-*` ARGV LINE** — the journal line that records the
  `git worktree add --detach <path> <tag>` invocation. **THE DAEMON LOG RECORDS NEITHER
  THE ADD NOR THE REMOVE**, so the journal is the ONLY carrier: a "creation receipt"
  read out of the daemon log is NOT a receipt.
  The OPERATOR's check is a JOURNAL READ, never a tree-name match:

  ```bash
  journalctl --user --no-pager -o cat \
    | grep -F -- "ensemble-exec-" \
    | grep -F -- "worktree add" \
    | grep -F -- "<path>"
  ```

  **A NON-EMPTY MATCH IS AN INDICATOR, NOT PROOF.** The grep can match an ECHO or a
  dry-run that merely MENTIONS `worktree add` and the path; only the OPERATOR can
  confirm that the matching line is the ADD ITSELF. The operator CONFIRMS the
  indicator and records the evidence token
  `creation-receipt=journal(unit=<ensemble-exec-*>,path=<path>)` in their OWN operator
  note.
  **S2-O1 IS AN OPERATOR/HUMAN CHECK — THE EXECUTOR NEVER PERFORMS IT AND NEVER EMITS
  THAT TOKEN.** The retire executor is DB-free AND journal-free: it never runs
  `journalctl`, and its `wt-stage-close:` receipt carries `ownership-leg=S2-O2` or
  `ownership-leg=S2-O3(owner=…,registry=…)` — NEVER `S2-O1`, and NEVER a
  `creation-receipt=` token. A close receipt that carries no `creation-receipt=` claim
  is not a gap in the executor: the executor never made that claim.
  **WHY IT IS A FALLBACK:** a tree created by `scripts/maintenance/create_stage_tree.sh`
  runs in the lane's own shell and therefore leaves NO `ensemble-exec-*` journal line
  **whose argv carries `worktree add`** — such a tree is carried by S2-O2, whose claim
  row is written AT CREATION. **PRECISION (2026-12-28):** a tree created by that helper
  and run **THROUGH THE BASH TOOL** DOES leave a `Started ensemble-exec-*` journal line
  — but that line carries `create_stage_tree.sh`, NOT `worktree add`, so it does NOT
  match the receipt grep above. The earlier "leaves NO `ensemble-exec-*` journal line"
  wording was IMPRECISE; the CONCLUSION (such a tree is carried by S2-O2) still holds.
  S2-O1 exists for trees created BEFORE the helper existed (2026-12-27 and earlier) and
  for trees created outside a lane's tool call (an operator terminal).
  **A TREE WITH NO JOURNAL RECEIPT AND NO CLAIM ROW IS `reason=no-claim-row`** — it is
  refused, never attributed by name.

- **S2-O3 CREATOR-GONE CLOSE — THE LEG THAT REPLACES A GONE CREATOR.** The creator lane
  cannot close a tree it will never touch again: once its instance is TERMINAL, the close
  authority passes to the housekeeping / retire lane, which runs the SAME gate (S1-S6)
  and emits the SAME receipt vocabulary. **ALL FOUR LEGS must hold** — S2-O3 replaces the
  OWNERSHIP leg ONLY; every other leg of the gate is unchanged:
  1. **REGISTRY ATTRIBUTION** — the tree is a REGISTERED worktree of the repo
     (`git worktree list --porcelain` names its EXACT path). The attribution is by that
     EXACT registered path, NEVER by the tree's name. **THE CREATOR IDENTITY COMES FROM
     WHICHEVER OWNER-BEARING CENSUS ROW NAMES THAT PATH** — the tree's
     `wt.claim.<slug>` row OR the `wt.active.<branch>.<task-id>` row for the tree's
     REGISTERED branch. BOTH families carry `owner_instance`, and the census reads BOTH
     (`meta_key LIKE 'wt.active.%' OR meta_key LIKE 'wt.claim.%'`), so a creator-gone
     tree whose claim row is ABSENT but whose dispatch row EXISTS is still closable
     under this leg.
  2. **CREATOR INSTANCE TERMINAL** — the owner-bearing row's recorded owner instance
     (`owner_instance`) is confirmed TERMINAL (completed / terminated / error / failed)
     by a READ-ONLY `instances` read. An UNRESOLVED or unreadable owner is NOT
     terminal: the tree stays OWNERSHIP_UNKNOWN and is REFUSED.
  3. **S1 DONE-PURPOSE** — the purpose the creator created the tree for is COMPLETE:
     `<v>` is the version whose promote COMPLETED and whose tag the tree carries (§S1).
  4. **S4 UNOCCUPIED** — the tree is unoccupied under the §S4b occupancy census (both
     legs, strictly merged, COMPLETE and holder-free at the moment of removal).
  **A TREE WITH NO OWNER-BEARING ROW AT ALL — NEITHER a `wt.claim.<slug>` row NOR a
  `wt.active.<branch>.<task-id>` row for its registered branch — STAYS
  `reason=no-claim-row`** and is refused: there is no creator to prove TERMINAL. The
  cure is the creation-time claim row the house helper prints.
  **S2-O3 NEVER RELAXES S1, S3, S4, S5 OR S6.** The close receipt names the leg that
  carried it: `ownership-leg=S2-O3(owner=<instance[:8]>,registry=<path>)`.

If NO leg establishes ownership, fail CLOSED — and the reason says WHICH claim-row
fact failed. The THREE reasons are DISTINCT and are never conflated — and (2026-12-28)
the EXECUTOR EMITS ALL THREE on the close path (`--close <path>`), before the S4 gate,
the S6 attestation and the removal; a refused close removes NOTHING:

```text
wt-stage-refuse: path=<path> guard=S2 reason=no-claim-row
wt-stage-refuse: path=<path> guard=S2 reason=claim-row-lacks-release
wt-stage-refuse: path=<path> guard=S2 reason=claim-row-stale
```

- `reason=no-claim-row` — **NO row exists at all** for this path (`wt.claim.<slug>` is
  absent). Nothing claims the tree. **THIS INCLUDES THE NOT_OWNED VERDICT**: the
  generic reclaim contract (disk-reclaim) treats a COMPLETE census read that names no
  owner-bearing row as permissive `NOT_OWNED` — but a CLOSE asserts WHOSE claim row
  carried it, and with no row behind it there is no authority to close under, so the
  close path refuses. `NOT_OWNED` never carries a close.
- `reason=claim-row-lacks-release` — **a row EXISTS but LACKS the fields**: the row is
  present and readable, yet it carries no `release_version` / `stage_tag` (or carries them
  with a value other than this lane's `<v>` / `<tag>`). The row was FOUND and did not
  qualify — a different fact from "no row", and the two must stay distinguishable in the
  receipt.
- `reason=claim-row-stale` — the row EXISTS, names the right release, and still fails
  on the head: its `head_sha` does not match the tree's HEAD (§S2-O2's re-read).

**THE ROW IS NEVER SILENTLY REFRESHED.** A failing claim row refuses the close; the
cure is the OWNING LANE re-writing its own row (or the operator's decision), never the
executor papering over a mismatch.

Ownership is NEVER attributed by tree name.
### THE RETIRE GATE'S OWNER-LIVENESS LEG (2026-12-20)

The retire gate's ownership census gains an OWNER-LIVENESS LEG. A claim row
(`wt.active.*` / `wt.claim.*`) is no longer classified by its free-form `state`
alone: a claim row whose recorded owner instance is confirmed TERMINAL is a
DEAD claim (permissive for the retire path); an owner confirmed LIVE keeps it an
ALIVE claim; an unresolved or unreadable owner stays UNKNOWN -> REFUSE
(fail-closed, named per row). The leg is an INPUT: it is a read-only `instances`
read supplied to the gate, never a daemon write.

- Owner resolution precedence (fixed): explicit instance-id fields
  `owner_instance`, `instance_id`, `developer_instance`, `coder_instance`,
  `instance` (first non-empty wins) -> then the row's `_context_key` (the KV
  partition key = the writing lineage's tree-root instance id, carried by the
  census `context_keys` map; an ambiguous key never resolves) -> else UNRESOLVED.
- Instance status sets: LIVE = running, waiting, paused, waiting_children, idle,
  queued (non-terminal = live, fail-closed); TERMINAL = completed, terminated,
  error, failed (daemon/repositories/instance/models.py InstanceStatus). A status
  outside both sets is UNKNOWN.
- Decision table, in order: state in {closed, released, done, retired, merged} ->
  DEAD (unchanged, `state_vocabulary:dead`); owner LIVE -> ALIVE
  (`owner_live:<status>`); owner TERMINAL -> DEAD (`owner_terminal:<status>`,
  terminal-owner -> DEAD); owner status outside the vocabulary -> UNKNOWN
  (`owner_status_unknown:<status>`); owner unresolved OR no liveness input ->
  state fallback: {active, claimed, running, open} -> ALIVE
  (`state_vocabulary:live` / `state_nonlive_owner_unresolved:<state|missing>` /
  `state_nonlive_owner_unverified:<state|missing>`), everything else -> UNKNOWN
  (REFUSE, unresolved -> REFUSE).
- Reason tokens (`liveness_source`): `state_vocabulary:dead`,
  `state_vocabulary:live`, `owner_live:<status>`, `owner_terminal:<status>`,
  `owner_status_unknown:<status>`, `state_nonlive_owner_unresolved:<state|missing>`,
  `state_nonlive_owner_unverified:<state|missing>`.
`state_nonlive_owner_unverified:<state|missing>`.

Apply-mode hard-refuse: `instance-status-unreadable-in-apply-mode` (rc=78). Evidence token: `owner=<instance[:8]|->:<status|->:<liveness_source>[@<read_at>]`.- HARD RULES: no state value alone clears a claim except the pre-existing DEAD
  vocabulary; an unresolved or unreadable owner NEVER yields DEAD; with NO
  instance-status input the classification is EXACTLY the previous behaviour; an
  EMPTY instances read is NO input; the ownership census completeness rule
  (`census_read_is_complete` = non-empty AND all rows parsed) is unchanged;
  OWNED_BY_DEAD_LANE still requires a COMPLETE census.

The leg is an INPUT supplied via the executor's `--instance-status` flag
(read-only instances read), not a daemon-side mutation. S2-O2
(claim-row ownership for CLOSING a stage tree) is a DIFFERENT gate and is
unchanged by this leg.

Two measured facts make that clause a definition rather than a live check (2026-12-04):
no live stage tree currently carries a `wt.claim.*` row — the KV read is PARTITION-SCOPED,
so a row written in another partition is not visible to this lane's read — and no live row
schema carries a `release_version`/`stage_tag` field at all. Hence the field contract
above.

**AMENDED 2026-12-27 — THE FIELD CONTRACT IS NOW WRITTEN AT CREATION.** The 2026-12-04
measurement above is a DATED SNAPSHOT, not the current state: since 2026-12-27 the house
helper `scripts/maintenance/create_stage_tree.sh` CREATES the stage tree AND PRINTS the
`wt.claim.<slug>` row payload, and the lane writes that row AT CREATION (before
`stage.sh` runs) with its own `shared_meta_kv` call — so a NEW stage tree carries a
claim row with the WRITTEN fields `release_version` / `stage_tag` / `head_sha` /
`owner_instance` by construction. The measured gap ("no live row carries those fields")
is exactly the gap the helper closes; it is NOT rewritten out of this runbook, because
the trees measured on 2026-12-04 still carry no row.

**ATTRIBUTION — the tree is attributed to a release `<v>` by ONE of:**

- **S2a MANIFEST-MATCH (preferred)** — the tree's binary sidecar `artifact_sha256`
  equals `/home/nea/agents-ensemble/releases/<v>/manifest.json`'s `binary_sha256`. Record
  `attribution=manifest-match`. PREFER S2a whenever a manifest survives (measured
  2026-12-04: 5 survive — v0.31.44, v0.31.67, v0.32.10, v0.32.15 and v0.32.16, the last
  staged this round; the live check on v0.32.15 matches that tree's sidecar exactly, and
  v0.32.16's manifest matches its own stage tree's sidecar — but that tree is NOT detached,
  so it is not a class member and S2a has nothing to close).
- **S2b CONSTRUCTION-PROOF** (used when the release manifest was EVICTED by the
  retention sweep — **capture-time figure (2026-12-04, kept as captured): 11 of the 12
  standing glob trees, and 15 of the 16 class trees**; only
  `ensemble-src-wt-stage-v0.32.15` has a surviving manifest. **The class has since shrunk —
  re-measure the population before quoting a count; the attestation addendum pointer is in
  §3**) — ALL FOUR legs must hold, labelled as they are checked:

  (i) **HEAD == tag^{commit}** — the tree's detached HEAD equals the tag's peeled commit
      (`git -C <path> rev-parse HEAD` == `git rev-parse <tag>^{commit}`);
  (ii) **sidecar `git_head` == that commit** — the sidecar's `git_head` equals that same
      commit;
  (iii) **sidecar `git_dirty` == false** — build-time state (present-tense cleanliness is
      S5's job, never S2's);
  (iv) **sidecar `artifact_sha256` == `sha256(dist/ensemble-prod)`** — the sidecar's
      `artifact_sha256` equals `sha256(<path>/dist/ensemble-prod)`.

  Record `attribution=tag+sidecar-self-consistent; manifest=evicted`.

  **`<tag>` = `git rev-parse <v>^{commit}` — the release's OWN tag, never a tag inferred
  from the tree's name.** `<v>` is the release this tree built (S1); `<tag>` is the tag
  that release was published under.

  **S2b proves the tree holds a SELF-CONSISTENT BUILD OF THE TAG, not *the* released
  binary** (the manifest that would prove that was evicted) — **when a manifest survives,
  prefer S2a.** A rebuild from the same tag yields a different binary with the same
  `git_head`; S2b cannot tell that build from the promoted one. The manifest's
  `binary_sha256` is the only build-identity check in this ladder — which is why S2a is
  preferred whenever a manifest survives.
- **S2c NONE OF THE ABOVE — REFUSED-UNPROVEN:** `wt-stage-refuse: path=<path> guard=S2
  reason=refused-unproven` (the always-injected ari duty writes this as
  `refuse-unverifiable`). An unverifiable tree is NEVER treated as verified, and a
  tree is NEVER attributed by its path/name (a stage tree's name can lie about
  its content — the 2026-10-21 v0.26.3-in-`wt-stage-v0262` precedent). `refused-unproven`
  is DISTINCT from the attestation capture's `manifest-evicted`: an evicted manifest is a
  known provenance state (S2b), a refused-unproven tree is not.

Additional rules for S2:

- The FE sidecar sha is NOT a discriminator (measured 2026-12-04 at the capture: still
  **3 distinct values** across the 16 class trees; one value — `77586ecd…` — spans six
  trees and SIX release tags: v0.32.8, v0.32.11, v0.32.12, v0.32.13, v0.32.14, v0.32.15 —
  and a SEVENTH tree, the in-flight `ensemble-src-wt-stage-v0.32.16`, carries that same
  value without being a class member at all) — record it in the receipt, never use it to
  decide attribution. **THE COUNTS MOVE — the capture-time figures below are kept as
  captured; the current ones are in the attestation addendum (pointer in §3).** The
  attestation addendum (2026-12-04) counted **2 distinct FE values over the 10 surviving
  trees**; re-measured on the live host at 2026-12-04 ~19:5xZ the class is down to **5 trees
  carrying ONE distinct FE value** (`77586ecd…`) — **2 distinct values host-wide** counting
  the canonical checkout (`/home/nea/ensemble-src`, detached at v0.30.9), which was never a
  row of the capture table. The BE `artifact_sha256` (or the construction proof) is the only
  key (measured 2026-12-04 at the capture: **17 distinct BE values across the 17
  glob+equivalent trees** — every tree unique; **now 5 trees / 5 distinct BE values**, 6
  host-wide counting the canonical checkout — attestation addendum, §3 pointer).
- A tree that fails S2c stays registered and is reported — a separate close
  path is a ruling, not a silent workaround.

### S3 UNPROTECTED
The subject of this gate is a release stage tree — the CONTENT-DEFINED class of §3
(detached at a release tag AND carrying build-provenance sidecars; the glob
`ensemble-src-wt-stage-*` plus the measured equivalents `ensemble-src-wt-sfw-stage`
(REMOVED 2026-12-04T16:43:22Z), `ensemble-src-wt-sfw-stage2` (REMOVED
2026-12-04T19:28:18Z), `ensemble-src-wt-sfw-gate` (REMOVED 2026-12-04T16:43:17Z) and
`ensemble-src-wt-merge-v03168` (REMOVED 2026-12-04T17:09:19Z) — the four REMOVED names
are NO LONGER live class members, the class is **5 trees as of 2026-12-04 ~19:5xZ** (the
attestation addendum's 10 survivors minus FIVE more removed by a SECOND wave of the same
reclaim run at ~19:28Z — §3 pointer), and the 16-tree list is a
DATED SNAPSHOT, see
`.agents/shared/planning/worktree-close-after-merge/stage-tree-attestations-2026-12-04.md`
(addendum 2026-12-04)), never the bare glob alone. The class is enumerated in §3 by
PREDICATE, and the predicate decides membership: the 2026-12-04 census listed 16 trees,
and the glob's 13th name (`ensemble-src-wt-stage-v0.32.16`) is OUT of the class because
it is not detached. A name that matches the glob is NOT membership; a name that does not
match it is NOT exclusion.

Its realpath (`realpath <path>`, no trailing slash) is none of:

- the canonical checkout;
- a `-base` tree (basename `*-base`, `*-base2`, `*-base-<sha>`, `*l3base`);
- `ensemble-src-wt-scripts-pin`;
- any tree holding `latest`;
- any tree whose `git worktree list --porcelain` entry carries `locked`.

**Scope limit of the `-base` list.** It matches THOSE FOUR BASENAME PATTERNS and nothing
else (measured 2026-12-04 at the capture: 9 registered trees matched — 6 × `*-base`, 1 ×
`*-base2`, 1 × `*-base-<sha>` (`ensemble-src-wt-gate-base-ed8ab508c`), 1 × `*l3base`
(`ensemble-src-wt-gate61-l3base`); **re-measured 2026-12-04 ~19:5xZ only 1 registered tree
matches — `ensemble-src-wt-pok-gate-base` — the other 8 were removed by the reclaim
waves**). It is a NAME-shaped exclusion list, not a class
definition: a base tree whose basename carries the marker in another shape is NOT
protected by this leg, and a tree whose basename matches is protected by THIS leg only.
The stage-tree class itself is never name-defined — see the content-defined class in §3.

**The `locked` leg protects NOTHING today.** Re-measured 2026-12-04 (this round): the
registry-wide `locked` count is **0** — `git worktree list --porcelain` yielded **111**
registered worktrees (capture-time figure) and **zero** `locked` entries. **Re-measured
2026-12-04 ~19:5xZ: still ZERO `locked`, but the registry now holds only 44 registered
worktrees** — the reclaim waves removed 67 of the 111. Keep the leg — it is cheap and
future-proof — but read it as a future guard, NOT as a guard that is contributing today.
A tree with `locked` set would be refused by this leg; no live tree currently is.

### S4 UNOCCUPIED
No process has its cwd under the path:

```bash
for p in /proc/[0-9]*; do
  [ "${p#/proc/}" = "$$" ] && continue
  readlink -f "$p/cwd"
done 2>/dev/null | grep -v '(deleted)' | grep -c "^<realpath>/\|^<realpath>$" || true
```

The count must be 0 — **COUNT THE MATCHES, NOT THE EXIT STATUS** (`grep -c` exits 1 on a
zero count, so the `|| true` is load-bearing). Run the scan from a cwd OUTSIDE the tree;
boundary-anchored (a sibling sharing the prefix is NOT a hit).

### S4b — THE EXECUTOR'S OCCUPANCY CENSUS (two legs, strictly merged) AND THE PER-REMOVAL GATE

The snippet above is the MANUAL scan. The closing gate runs the MACHINE version of the same
question, and the machine version is stricter on purpose: the manual scan reads `cwd` only,
and on this host a `cwd`-only scan is a BLIND scan.

**TWO LEGS, ONE CENSUS (2026-12-17).** The occupancy question is answered by TWO legs and
merged STRICTLY:

- **PRIMARY — the PRIVILEGED `lsof` leg (ALL uids).** `sudo -n lsof` is granted on this host,
  so this leg is what makes the census COMPLETE FOR EVERY UID: it sees the root-owned and
  non-dumpable processes the unprivileged leg cannot read. Two dimensions, TWO captures,
  ONCE per decision pass (never per candidate):
  - the `cwd` dimension: `sudo -n -- lsof -a -d cwd -Fpn`;
  - the open-files dimension: ONE GLOBAL `sudo -n -- lsof -Fpn`, parsed in Python (`p<pid>`
    sections, `n<name>` fields; each absolute name is resolved, a trailing `" (deleted)"`
    is stripped first, non-absolute pseudo-names are ignored, and lsof's OWN annotations
    (` type=<KIND>` on sockets, ` (readlink: <errno>)` on vanished links) are stripped as
    METADATA — a name that still fails to normalise is an UNKNOWN leg, never a skip).
  - **`+D <dir>` IS FORBIDDEN — NEVER USE IT.** It re-walks the whole directory tree per
    process and TIMED OUT at 90 s on this host. The global capture parsed in Python is the
    only scalable form.
  - **THE RC=1 GOTCHA.** stdout and stderr are captured SEPARATELY and both are read:
    `rc=1` with **EMPTY stderr** = no open files = COMPLETE / no holders; `rc=1` **WITH
    stderr content** (e.g. `lsof: WARNING: can't stat(...)`) = genuine ERROR ⇒ UNKNOWN;
    `rc>=2` / timeout = ERROR. "exits 0 ⇒ complete" is WRONG as a standalone signal.
  - the `sudo -n -l lsof` probe runs first (one cheap authorization check per pass): a
    refused probe is an ERROR capture (`lsof-refused:rc=N`), never a silent pass.
  - the scanner's OWN process tree — itself, its ancestors and its TRANSITIVE descendants
    (the `sudo`/`lsof` children the capture spawns) — is EXCLUDED.
- **FALLBACK — the UID-SCOPED `/proc` leg** (items 1–6 below), under the front-door CGROUP
  RULING. It ALWAYS runs: it is the fallback evidence AND the OWNER-UID authority.
- **THE STRICT MERGE.** HELD if EITHER leg finds a holder (the pids are UNIONED); UNKNOWN if
  EITHER leg is unknown (an `lsof` capture error never reads as "no holder", and an `lsof`
  success never masks a `/proc` leg error — and vice versa); **NOT_HELD ONLY when BOTH legs
  are COMPLETE and holder-free.** That is the only verdict a removal may be gated on.

**WHAT "OTHER-UID OUT OF SCOPE" MEANS NOW (QUALIFIED).** The sentence in item 2 below is
TRUE OF THE `/proc` LEG: it is that leg's SCOPE rule, not a completeness proof for the
whole process table. The `lsof` leg is ALL-UID and is what makes the census complete for
every uid. The `/proc` leg stays authoritative for the owner-uid dimension
(`cwd`+`exe`+`fd`+`maps`+`cmdline` — legs `lsof` does not read); the `lsof` leg is a
SUPERSET of the coverage, never a replacement for a leg's own ruling.

**THE LEG, IN FULL.** The executor (`scripts/maintenance/retire_stage_trees.sh`) asks the
decision core (`scripts/maintenance/disk_reclaim_eligibility.py`) for one verdict per
candidate tree:

1. **SCOPE — the tree OWNER's UID.** `owner_uid = os.stat(<tree>).st_uid`. A pid is IN SCOPE
   only when its uid equals the owner's. The owner's uid comes from the `Uid:` line of
   `/proc/<pid>/status` (first field = the REAL uid); when `status` is ABSENT the pid dir's
   own owner is the fallback; when `status` is present but UNREADABLE — or neither source
   works — that pid's uid is UNKNOWN and the verdict is UNKNOWN unless the cgroup
   classification of item 6 exempts it.
2. **OTHER-UID PROCESSES ARE OUT OF SCOPE BY CONSTRUCTION OF THE `/proc` LEG.** A process
   running as another uid cannot hold a nea-owned checkout, so this leg neither counts it as
   a holder nor as a blind spot. That is what makes a COMPLETE `/proc` scan possible on this
   host — the root-owned `/proc` entries that are permanently unreadable to an unprivileged
   run are out of scope, not inside it. **IT IS A SCOPE RULE, NOT A COMPLETENESS PROOF:**
   the all-uid coverage comes from the PRIMARY `lsof` leg above, which SEES those processes.
3. **LEGS — five per in-scope pid:** the `cwd` link, the `exe` link, EVERY
   `/proc/<pid>/fd/*` link, the `maps` file (each line parsed with `maxsplit=5`; the 6th
   field, when present, is the pathname) and the `cmdline` (ABSOLUTE-PATH tokens only).
   Bracketed pseudo-paths (`[heap]`, `[stack]`, …), kernel pseudo-names in the maps
   pathname field (`anon_inode:[io_uring]` — a NON-absolute name is never a filesystem
   path, the same class as `[heap]`) and non-absolute cmdline tokens are ignored. Every
   path is resolved with `realpath` (M9: on the SOURCE side at collection time AND again
   at comparison time, on the TREE side once per decision — symlink-resolved, so a
   SYMLINK into the tree holds). **THE `(deleted)` ASYMMETRY (M9 ROOT-PREDICATE RULING,
   2026-12-17, scoped LITERALLY to the ruling's wording):** a `cwd` or `fd` LINK whose
   target ends in `" (deleted)"` is a **CLEAR** — the directory/file is already gone; it
   neither holds the tree nor is a blind spot (not a hold, not an UNKNOWN; counted as
   `deleted_clears`, telemetry only). The `exe` link, the `maps` pathname, `cmdline`
   tokens and BOTH lsof dimensions KEEP the strip-and-compare behaviour: their trailing
   `" (deleted)"` is stripped first and the stripped path is compared — a deleted name
   whose stripped path lies in the tree still HOLDS (the fail-closed side; the kernel
   keeps the inode alive). The maps hard refusals (NUL/CR/LF) are checked on the RAW
   pathname BEFORE `realpath` — a NUL byte in a maps pathname names the leg
   (`pid=<pid>;leg=maps:unparseable-path`) instead of crashing the scan.
   The `exe`/`fd`/`maps`/`cmdline` legs close the ENSEMBLE-49 blind spot: a tree-local
   interpreter is nobody's `cwd`, so a `cwd`-only scan cannot see it.
   **AN UNPARSEABLE HOLD SOURCE IS NOT A CLEAR (F1).** Two normalisers now split by domain (M7): `normalise_path` is the REGISTRY-domain rule and refuses interior whitespace (no registry row means such a path); `normalise_process_path` is the PROCESS-domain rule and accepts interior whitespace — POSIX paths may contain spaces, and 57 tracked paths in this repo do. EVERY occupancy leg (cwd, exe, fd/*, maps, cmdline, lsof-cwd, lsof-open-files), the TREE side of the containment test and `tree_owner_uid` use `normalise_process_path`. The F1 guard now fires ONLY on genuinely unparseable bytes (None, non-str, empty, NUL, CR, newline) — `pid=<pid>;leg=<leg>:unparseable-path` — never on a space-bearing path. A NON-EMPTY source that fails the process normaliser is therefore a leg ERROR and the verdict is UNKNOWN — never a silent skip. A REALPATH FAILURE on a NON-deleted source in the `/proc` LEG is likewise a NAMED leg error (`pid=<pid>;leg=<leg>:realpath-failed:<ExcName>`) => UNKNOWN => REFUSE — caught and named, never raised out of the scan (M9 §5). The `lsof` LEG keeps its OWN capture contract instead: an unresolvable captured name keeps its RAW text and is still compared (never dropped) — the captured names are KERNEL-resolved by lsof, and the unprivileged parser cannot traverse a root-owned directory to confirm that; the strict rule there would make the PRIMARY leg permanently UNKNOWN on any host with root-owned files. Registry-domain sites (`resolve_registration`, `resolve_requested_candidates`, the container rule) keep `normalise_path` and its strict semantics. 57 tracked paths in this repo carry a space (e.g. `.agents/tester/RESULTS/assets/2026-10-18-liveview-passcode/journey/Default/Account Web Data`), and every stage tree is a checkout of it, so the case is reachable, not theoretical.
   The collector records the same condition one layer up (a leg reader that cannot
   resolve/normalise an ABSOLUTE source records a leg error instead of dropping it). An
   ABSENT source (`None`/empty) and a RELATIVE token are not leg failures — they are not
   hold sources at all.
4. **HELD** iff a resolved hold source lies AT or BELOW the tree's REAL root —
   component-wise, REALPATH ON BOTH SIDES, symlink-resolved (**THE M9 ROOT-PREDICATE
   RULING, 2026-12-17**): the tree's real root is resolved ONCE per decision in
   `evaluate_occupancy` (and `evaluate_lsof_occupancy`), and every source is realpath'd
   before comparison, so a symlink into the tree holds. **THE ANCESTOR-CWD CLAUSE IS
   DELETED** — the former `OCCUPANCY_ANCESTOR_CWD_HOLDS` constant and both of its sites
   (/proc leg, lsof leg) are GONE: a cwd STRICTLY ABOVE the tree root (`/`, `/home`,
   `/home/nea`, the worktrees' parent) NEVER holds the tree, and there is NO special case
   for `/` — the direct component-wise test IS the whole predicate (AT holds, BELOW
   holds, ABOVE never holds). A cwd/fd LINK ending in `" (deleted)"` is a CLEAR (item 3).
   The scanner's OWN process tree (itself, its direct children, its ancestors) is still
   EXCLUDED: a scan must never hold itself.
5. **UNKNOWN ⇒ REFUSE.** A leg that cannot be read for any reason other than "the entry is
   gone" (a `PermissionError`, any other `OSError`, an unparseable hold source, an
   undeterminable uid that does not classify below, a failed scan) is UNKNOWN, and UNKNOWN
   REFUSES: the tree is never removed behind an incomplete scan. `ENOENT` is a RACE (the
   pid vanished mid-scan) — it is counted as vanished (telemetry, STDERR only) and it is
   not a refusal. An unparseable TREE path is likewise UNKNOWN
   (`proc:tree-path-unparseable` / `lsof:tree-path-unparseable`, leg-prefixed) —
   the same process normaliser gates both sides of the containment test, so an unparseable
   tree would otherwise compare "not within" against every source and read as removable.
6. **THE FRONT-DOOR RULING — unreadable same-uid processes are classified BY CGROUP
   (2026-12-16).** A pid that would be UNKNOWN — leg read errors, or an undeterminable uid
   — is classified by its cgroup, NEVER by its command name:
   - a pid whose EVERY hierarchy line in `/proc/<pid>/cgroup` resolves under
     `user.slice/user-<uid>.slice/user@<uid>.service/init.scope` — with the SAME `<uid>` as
     the tree owner's — is **OUT OF SCOPE**, exactly like an other-uid process. Those are
     the user systemd manager and its PAM helper (`(sd-pam)`): both non-dumpable, so their
     `cwd`/`exe`/`fd`/`maps` are unreadable even to their own uid, and **neither can ever
     hold a checkout** (they never `chdir` into one, never open one).
   - ANY other unreadable same-uid process — including a pid whose `/proc/<pid>/cgroup` is
     itself absent/unreadable/unparseable, or that carries one hierarchy line outside the
     init.scope path — is UNKNOWN ⇒ REFUSE, the reason naming `pid` + `comm` + `cgroup`.
   - **AMENDED 2026-12-20 (item 6b below):** the sentence above is the 2026-12-16 ruling's
     wording, kept verbatim. From 2026-12-20 an "ANY other unreadable same-uid process" is
     FIRST classified by the ONE allow-listed privileged proof leg (item 6b) — it is
     UNKNOWN ⇒ REFUSE only when that proof does not COMPLETE (proof error, zero live-pid
     names, unparseable capture). The cgroup ruling itself (the init.scope leaf, the
     vocabulary, the component-wise match) is unchanged.
   The predicate is match-COMPONENT-WISE on the cgroup path (`user@1000.service-foo/init.scope`
   never matches `user@1000.service`; only the `init.scope` LEAF qualifies — the
   `user@<uid>.service` unit as a whole is NOT exempt, because its session/app scopes CAN
   hold a checkout), both cgroup layouts are parsed (v2's single `0::<path>` line and v1's
   `N:controllers:<path>` lines — split on `:` with `maxsplit=2`, third field = path), and
   an empty/unparseable line is a FAILURE, not a skip. The classification applies ONLY to
   pids that would be UNKNOWN: a pid whose legs are all readable is scanned normally and
   can still HOLD the tree. Comm and cgroup are read for exactly those pids; the cgroup
   file stays readable for non-dumpable pids, which is what makes the classification
   possible where the five legs are not.
6b. **THE PROOF OBLIGATION (2026-12-20) — an unreadable same-uid pid is classified by
   ONE allow-listed privileged proof, never by its name.** The 2026-12-20 close lane hit
   the shape the cgroup ruling does not cover: `gpg-agent --supervised` (uid 1000, systemd
   user unit `gpg-agent.service` in `app.slice`, socket-activated) is NON-DUMPABLE, so all
   five `/proc` legs are `PermissionError`; the uid-scoped `/proc` leg returned UNKNOWN,
   the strict merge with the COMPLETE, holder-free privileged `lsof` leg stayed UNKNOWN, and
   the per-removal gate refused all three RETIRE trees `REFUSE(now-occupancy-unknown)` rc=4
   (evidence: the 2026-12-20 close-lane dispositions, stage-tree-retire-20261220 run;
   socket activation respawns the agent, so waiting never clears it). The proof leg closes
   exactly that gap:
   - **THE LEG.** ONE allow-listed READ-ONLY privileged capture per unreadable same-uid pid:
     `sudo -n -- lsof -a -p <pid> -Fpn`. It is the only allow-listed leg that covers all
     four unreadable leg classes (cwd, exe/txt, maps/mem, fd). The standing
     passwordless-sudo policy allows READ-ONLY tools only (`lsof -p`,
     `ls -l /proc/<pid>/fd`, `stat`): NO sudo writes, no `cat` of fd contents — the proof
     reads NAMES, never bytes.
   - **SCOPE.** ONLY same-uid pids whose `/proc` legs are UNREADABLE (leg errors) and that
     are NOT exempt by the cgroup ruling above (the owner's
     `user.slice/user-<uid>.slice/user@<uid>.service/init.scope` leaf — unchanged). A pid
     whose uid is undeterminable is NOT classified by proof. A readable pid's own legs
     decide — a proof NEVER exempts a readable holder.
   - **THE COMPLETENESS CONTRACT.** A proof is COMPLETE only with rc in {0,1} AND EMPTY
     stderr AND at least one captured absolute name for the pid. `rc=1` with stderr content,
     `rc>=2`, a timeout, or a spawn failure ⇒ PROOF ERROR ⇒ UNKNOWN ⇒ REFUSE — fail-closed
     unchanged. Zero captured names for a LIVE pid ⇒ ERROR (`lsof-no-names-pid-alive`) ⇒
     UNKNOWN; a VANISHED pid (absent `/proc` entry + `rc=1` empty stderr) is counted
     vanished and contributes nothing — the same race class as ENOENT.
   - **THE OUTCOMES.** A captured path AT or BELOW the candidate's REAL root ⇒ HELD (the
     refusal detail reason `proc:pids:<pid>:proof:sudo-lsof-p`; the gate line is unchanged,
     `REFUSE(now-occupancy-unknown) ... reason=held:...`). A COMPLETE capture whose every
     captured absolute path lies OUTSIDE the root ⇒ the pid is OUT OF SCOPE, cleared by
     proof, and the leg is RECORDED in the not-held detail reason as
     `proc:cleared:pid=<pid>:leg=sudo-lsof-p` (the plain `proc:no-in-scope-holder` stays
     when nothing was cleared). A captured name that fails the process normaliser
     (NUL/CR/LF) ⇒ UNKNOWN, never a clear. Results are unchanged for fully readable pids.
   - **NO NAME WHITELIST.** The exemption is a PROOF (a complete privileged read,
     holder-free), never a process name: `gpg-agent` is NOT added to any exemption
     vocabulary and the cgroup vocabulary is unchanged. A name may NEVER clear a holder.
   - **TEST SEAMS.** `--pid-probe-fixture FILE` (CLI only, TEST SEAM — synthetic per-pid
     proofs; ANY malformation is an ERROR). Under `--proc-root <fixture>` the real proof leg
     ABSTAINS (stderr telemetry `pid-probe telemetry: state=abstained(reason=proc-root-test-seam)`),
     so a seam run never touches the real host and stays fail-closed.
   - **TELEMETRY + RECEIPT INVARIANTS.** One new STDERR line per pass:
     `pid-probe telemetry: state=complete(source=sudo;probed=N;cleared=N;held=N;error=N;vanished=N;elapsed_ms=N)`
     (or `source=fixture`, `state=abstained(...)`, or `state=not-needed`). NO new JSON key
     (15 top-level keys unchanged), NO new stdout print (7 prints unchanged); the stdout
     `occupancy=` token and the `REFUSE(...)` line shapes are unchanged — volatile proof
     detail lives on STDERR and in `occupancy_reason` in `--json`, by design.
7. **THE RECEIPT + THE PER-REMOVAL GATE.**
   - **DRY-RUN classifies, it does not refuse.** Per candidate the MERGED verdict is
     `held` / `not-held` / `unknown`, printed as the stable token `occupancy=<verdict>` on
     the candidate line; the REASON (pid/fd-bearing, VOLATILE) goes to STDERR on a
     `occupancy-detail: <path> occupancy=<verdict> reason=<detail>` line (two runs over the
     same input print byte-identical stdout, D7 leg d/e). `--json` carries `occupancy` /
     `occupancy_reason` / `occupancy_pids` INSIDE the payload BY DESIGN. The decision
     ladder does NOT refuse on occupancy: the process census is PERMANENTLY partial on this
     host, so an occupancy refusal there would pin `retire=0` forever.
   - **`--apply` gates on it.** Between the fresh per-removal re-decision and the
     `git worktree remove` subprocess, a tree the fresh pass still calls RETIRE is removed
     ONLY when ITS per-removal census (the same two legs, strictly merged, fresh at that
     moment) is COMPLETE and HOLDER-FREE. Otherwise STDERR carries
     `REFUSE(now-occupancy-unknown) <path> reason=held:<detail>` or
     `... reason=unknown:<detail>`, rc is 4, and the tree is NEVER removed. The `now-`
     marks the fresh re-decision at the moment of removal; this token is DISTINCT from the
     dry-run `occupancy=<verdict>` classification (both exist, both are documented here).
   - **TEST SEAMS.** `--proc-root <root>` (a fixture `/proc`) and `--lsof-fixture <file>` (a
     synthetic capture) exist ONLY as test seams. Under `--proc-root != /proc` the
     privileged capture cannot be driven (it reads the real host), so it ABSTAINS (LOUDLY
     on STDERR: `lsof-census telemetry: state=abstained(reason=proc-root-test-seam)`) and
     the `/proc` fallback decides alone. A seam run is never a prod receipt.

**SECOND LATENT TRIGGER — an unreadable `/proc/<pid>/status`.** Under a `hidepid=` mount
option (or any mechanism that hides other processes), a pid's `Uid:` line cannot be read,
so its uid is UNDETERMINABLE. Only the ruling's init.scope classification can then exempt
it; every OTHER such pid is UNKNOWN ⇒ REFUSE, and ONE such pid poisons EVERY candidate of
EVERY owner (the uid-unknown branch is evaluated before any per-owner scoping). If the tool
ever starts refusing everything on a host where it previously retired trees, check
`mount | grep hidepid` first — it is a PERMISSION-shape change on the host, not a defect in
the leg.


**WHAT DID NOT CHANGE.** The D7 `held=` leg stays exactly as it is: the unscoped, `cwd`-only,
tri-state census whose PARTIAL state degrades LOUDLY to `held=unknown(census-partial)`. The
occupancy leg is ADDITIONAL and fails closed where the tri-state leg degrades loudly — the two
coexist, and the stricter one decides the removal.

**MEASURED ON THIS HOST (2026-12-17, M6 addendum, dry-run from `/tmp`, real repo, no
`--apply`, branch `feature/close-gate-occupancy-unknown-refuse-m6-addendum`; the
2026-12-16 pre-addendum figures are kept below for provenance).** uid-scoping still
collapses the blind set: ~300 pids scanned for uid 1000 (`excluded=3..4`, `vanished=0..2` —
STDERR telemetry). The same 2 non-dumpable same-uid pids (`systemd --user`, `(sd-pam)`) sit
in `0::/user.slice/user-1000.slice/user@1000.service/init.scope` and are OUT OF SCOPE by the
ruling.

**THE NEW LEG, MEASURED.** `sudo -n lsof -a -d cwd -Fpn` → rc=0, ~281-312 pid lines, ~0.2 s;
`sudo -n lsof -Fpn` (global) → rc=0, ~300 pids / ~15k-24k absolute name fields, ~1 s of
capture (`open-names` varies with the host's live processes). The executor's telemetry
reports the merged per-pass cost as
`lsof-census telemetry: state=complete(source=sudo;pids=302;cwd-names=302;open-names=15104;excluded=4;elapsed_ms=1468)`
— i.e. **~1.4-2.1 s per decision pass** for the whole merged scan (the two captures, the
parse, the exclusions), with ONE capture per pass regardless of the candidate count.
**WHICH LEG MADE THE CENSUS COMPLETE: the `lsof` leg.** It is the leg that SEES the
processes outside uid 1000; the `/proc` leg was and stays complete only for the owner's uid.

**THE DRY-RUN AT THIS TIP (re-measured 2026-12-17, post-M9/M11).** `candidates=18
keep=3 refuse=15 retire=0`; the occupancy distribution is **18 × `not-held`, 0 held,
0 unknown**, and EVERY clearance names BOTH legs (the M11 attribution):
`reason=lsof:no-all-uid-holder;proc:no-in-scope-holder`. The 15 refusals are the OTHER
gates (the ownership census is `unavailable(no-census-source)` without `--census`, the
voided staged pins whose release dir is absent, `dirty=1` trees, the ownership
`census_read_incomplete` refusals). `occupancy=not-held` in a DRY-RUN is a REPORT, not a
removal (FACT 2 — the occupancy refusal lives in the PER-REMOVAL GATE inside `--apply`).
The M9 ROOT-PREDICATE RULING (2026-12-17) deleted the ancestor-cwd clause — a cwd
strictly ABOVE the tree holds nothing — and M7 made interior whitespace ORDINARY in the
process domain, so the whitespace-bearing sources (e.g. a Chromium profile) that used to
read as an UNKNOWN leg are compared normally; only a genuinely unparseable byte
(NUL/CR/LF) still names its leg and stays UNKNOWN. Two consecutive runs printed
byte-identical STDOUT (re-measured 2026-12-17).

**THE F1-ERA FIGURES (2026-12-16, PAST MEASUREMENT — superseded by M7/M9, kept for
provenance).** Under the PRE-M7 strict-whitespace rule the same real-host dry run
measured `candidates=17 keep=2 refuse=15 retire=0` with **17 × `unknown`, 0 held,
0 not-held**: the unprivileged five-leg scan could not read a handful of same-uid
fds/maps/cmdlines of live GUI processes (interior-whitespace paths such as a Chromium
profile), which the F1 guard of the day correctly kept as an UNKNOWN leg rather than a
silent clear. M7 replaced refusal-by-whitespace with the two-domain normaliser split and
the class disappeared; M9 deleted the ancestor-cwd clause; M11 made every verdict name
its leg(s).

**THE PRE-ADDENDUM FIGURES (2026-12-16, branch ...-m3-fix, for provenance).** `267` pids
scanned (`excluded=3`, `vanished=0`); the occupancy verdict distribution was
**17 × `not-held` (`no-in-scope-holder`), 0 held, 0 unknown**; the ancestor-cwd clause did
not fire. (The maps leg's ABSOLUTE-only rule was measured too: the live daemons carry
`anon_inode:[io_uring]` pseudo-names in their maps pathname fields — kernel pseudo-names,
never filesystem holds; only an ABSOLUTE pathname that fails to normalise raises
`unparseable-path`.)

### S5 CLEAN
`git -C <path> status --porcelain` prints nothing. Gitignored build outputs (`dist/`,
`build/`, `frontend/node_modules/`, `frontend/dist/`, `.env`) do NOT count and are removed
WITH the tree. If anything else remains (an untracked evidence file, a modified decision
doc) it is a REFUSAL: land or archive it first — never `--force`, never `rm -rf` the tree,
never `git clean`.

### S6 PROVENANCE EVIDENCE PRESENT — else VOID-BY-ABSENCE

**The rule.** The close is REFUSED when the promoted release's build-provenance evidence
is ABSENT FROM BOTH SOURCES (§4):

- the **DURABLE RECEIPT** — `releases/<v>/manifest.json` → `stage_provenance` → `be` /
  `fe` — the STAGE-TIME RECORD, written at stage time by `scripts/upgrade/stage.sh`, and
  it SURVIVES the stage tree; and
- the **SIDECARS** — `<path>/dist/ensemble-prod.build-provenance.json` and
  `<path>/frontend/dist/frontend/browser/index.html.build-provenance.json` — the
  tree-local copy of the same stage-time facts.

When BOTH are absent the close is REFUSED, and that release's build provenance is
DECLARED VOID-BY-ABSENCE:

```text
wt-stage-refuse: path=<path> guard=S6 reason=void-by-absence
wt-stage-void: version=<v> tag=<tag> reason=void-by-absence
```

**THE FOUR LEGS — the receipt is read FIRST, and exactly one of these fires.**

| receipt present? | sidecars present? | verdict |
|---|---|---|
| YES | YES | the close proceeds; the RECEIPT supplies the values and the sidecars corroborate them (§4) |
| YES | NO | the close proceeds ON THE RECEIPT — this is the case the receipt exists for: the sidecars died with the tree, the stage-time record did not |
| NO | YES | the close proceeds ON THE SIDECARS — a release staged before the receipt landed; the facts are tree-local and are NOT durable |
| NO | NO | **REFUSED — `guard=S6 reason=void-by-absence`; the release is VOID-BY-ABSENCE** |

**"RECEIPT ABSENT" INCLUDES AN UNREADABLE RECEIPT.** A `releases/<v>/manifest.json` that
was retention-evicted, and a manifest that carries no `stage_provenance` block (every
release staged before this receipt landed), are the SAME absence — neither is
"provisionally present", and neither is a licence to go looking for the sidecars.

**THE ABSENCE IS A FINDING, NOT A FILE-NOT-FOUND.** A void-by-absence is recorded in the
PROVENANCE REGISTER (§10) — the durable statement that the release's build provenance is
unrecoverable on this host. It is never re-derived by looking again for a tree.

### S6 ADDENDUM (2026-12-21) — RETENTION EVICTS THE RECEIPT INSIDE THE PROMOTE WINDOW; THE EXECUTOR CAPTURES PRE-APPLY

**THE ORDERING FACT.** Retention evicts `releases/<ver>` INSIDE the promote window, BEFORE the
post-promote close gate runs: in the r4 promote the v0.32.112 promote committed at 17:43:55Z
and `releases/v0.32.109` was retention-evicted at 17:44:12Z — 17 s later — so for the
just-superseded release the durable receipt was ALREADY GONE when the close ran, and the RETIRE
tree `ensemble-src-wt-stage-v0.32.109-qa` proceeded on the SIDECARS-ONLY leg. The retire
executor then removed the tree WITHOUT copying the sidecar facts first, and `artifact_sha256` /
`build_at` / `build_tool` / `git_head` became unrecoverable — r3 hit 4 trees, r4 hit 1 (anomaly
08a7b310; the r3/r4 evidence dirs are
`/home/nea/agents-ensemble/data/evidence/stage-tree-retire-20261220-r3/` and `-r4/`).

**THE EXECUTOR'S PRE-APPLY CAPTURE.** The retire executor
(`scripts/maintenance/retire_stage_trees.sh`) now CAPTURES the sidecar facts BEFORE
`git worktree remove` for every RETIRE tree whose S6 receipt is absent. The predicate is S6's
own: **"RECEIPT ABSENT" INCLUDES AN UNREADABLE RECEIPT** — a `releases/<v>/manifest.json` that
was retention-evicted, and a manifest that carries no `stage_provenance` block (every release
staged before this receipt landed), are the SAME absence — and the executor reads the block as
ABSENT unless it is a NON-EMPTY object (missing key / non-object / empty object ⇒ absent — the
conservative direction: capture rather than skip). A receipt-PRESENT tree is untouched: no
capture, no output, unchanged behaviour.

**THE RECORD.** For each captured tree the executor writes
`<evidence-dir>/<tree-basename>/s6-attestation.json` (schema `s6-attestation-v1`, written via a
`.tmp` file + atomic rename) plus BOTH sidecar copies at their TREE-RELATIVE paths under the
same directory (`dist/ensemble-prod.build-provenance.json` and
`frontend/dist/frontend/browser/index.html.build-provenance.json`). The record carries each
sidecar's sha256 (of the sidecar FILE bytes) and its parsed fields VERBATIM. A MISSING sidecar
is recorded `absent` explicitly and NEVER blocks the retire; an UNREADABLE sidecar is recorded
`unreadable` and likewise never blocks. `build-identity=UNPROVEN` (attribution S2b) is
UNCHANGED — the capture only makes it EVIDENCED.

**THE EVIDENCE DIR.** `--evidence-dir PATH` (env `ENSEMBLE_RETIRE_EVIDENCE_DIR`); in `--apply`
the DEFAULT is `<install_root>/data/evidence/stage-tree-retire-<YYYYMMDD>/`. A dry run writes a
PREVIEW record (apply=False, `s6-attestation-preview:` on stderr) ONLY when the dir is given
EXPLICITLY — without an explicit dir a dry run writes NOTHING (the real-inventory canary stays
read-only), and nothing timestamped reaches stdout (stdout is byte-identical with vs without
the flag).

**FAIL-CLOSED.** In `--apply` a receipt-absent RETIRE tree whose attestation cannot be WRITTEN
is refused: `REFUSE(now-attestation-unwritable)` on stderr, rc=4, and NOTHING is removed for
that tree — the same fail-closed shape as the per-removal occupancy gate.

### RETIRE-RULE DECISION POINTS — THE DEFAULTS ARE FROZEN

Three questions sit on the RETIRE side of this class. Each is recorded here with the
DEFAULT THAT IS KEPT, so that no lane widens the class by accident. **THE RULING IS THE
EMPEROR'S (the leader's) — this runbook RECORDS the defaults; it does not make them.**

**DP-1 — criterion (b) "carrying build-provenance sidecars": BOTH, or AT-LEAST-ONE?**

- **THE QUESTION.** Does a tree qualify as a release stage tree when it carries only ONE
  of the two build-provenance sidecars?
- **THE ALTERNATIVES.** (i) BOTH sidecars — the BE sidecar AND the FE sidecar;
  (ii) AT-LEAST-ONE sidecar.
- **DEFAULT KEPT: (i) BOTH sidecars.** NOT APPLIED: (ii) at-least-one.
- **WHAT THE REJECTED ALTERNATIVE WOULD ADMIT.** (ii) would admit
  `ensemble-src-wt-stage-v0.32.43` and `ensemble-src-wt-stage-v0.32.44` — both DETACHED
  at their release tags, both carrying the FE sidecar ONLY (the BE sidecar is ABSENT in
  both) — i.e. FE-only trees would become class members, and a class member is a tree the
  ceremony lane may CLOSE.
- **THE RULING IS THE EMPEROR'S.**

**DP-2 — criterion (a) "detached at a release tag": DETACHED, or ON-THE-RELEASE-BRANCH?**

- **THE QUESTION.** Must a class member's HEAD be DETACHED at a release tag, or is a tree
  checked out ON the release branch at that tag enough?
- **THE ALTERNATIVES.** (i) DETACHED at a release tag; (ii) a tree on the release branch
  at the tag.
- **DEFAULT KEPT: (i) DETACHED at a release tag.** NOT APPLIED: (ii) on-the-release-
  branch.
- **WHAT THE REJECTED ALTERNATIVE WOULD ADMIT.** (ii) would admit
  `ensemble-src-wt-stage-v0.32.16` — it carries BOTH sidecars, but its HEAD is
  `refs/heads/release/v0.32.16` (NOT detached) and its sidecars' `git_head`
  (`d9db17884cb52980af2e072eec854b99a12a7d63`) is NOT the tree's HEAD
  (`b5aee07e1973ef02befa4c0c788bfa2bcfe8ee7c`). It is the IN-FLIGHT release's stage tree;
  a class member may be closed, and that one must NOT be closed before its own promote.
- **THE RULING IS THE EMPEROR'S.**

**DP-3 — the removal verb for standalone clones that ARE class members but have NO
applicable removal verb.**

- **THE QUESTION.** A class member that is a STANDALONE CLONE (not a registered
  worktree) has no `git worktree remove` to apply to it, and `rm -rf` is barred. What
  verb removes it?
- **THE ALTERNATIVES.** (i) ARCHIVE-MOVE into `/home/nea/reclaim-archive/<ts>-<label>/`
  with a manifest — the existing archive-first rule
  (`agents/giter/skills-template/worktree-reclaim.md`, RULE 3 (d)); (ii) BARE DELETION
  (`rm -rf`) — never.
- **DEFAULT KEPT: no removal under this runbook.** (i) is a PROPOSAL ONLY — it is not a
  verb this runbook grants, and nothing here executes it.
- **WHAT THE REJECTED ALTERNATIVE WOULD ADMIT.** (ii) would destroy the tree's
  build-provenance sidecars and its payload — the 2026-12-04 loss class (§9 (iv)), in
  which nine releases lost their ONLY build-provenance copy.
- **THE TWO TREES IN SCOPE (measured 2026-12-11).** `ensemble-src-wt-stage-bgqpg`
  (DETACHED at tag v0.32.50; both sidecars present; 1,434,890,240 B at the capture — a
  CAPTURE-TIME figure; the tree's footprint MOVES, and a same-day re-measure reads
  1,640,943,616 B) and `ensemble-src-wt-bgqpg-fix` (on branch
  `sonic/bgqpg-handoff-fix`; tag v0.32.53). Both are class members by the predicate, and
  NEITHER has an applicable removal verb: `git worktree remove` does not apply to an
  own-main-worktree clone.
- **THIS COMMISSION DOES NOT EXECUTE IT.** Reclaim decisions stay with the TYPED RECLAIM
  LANES, and a stage-tree reclaim lane is BARRED until 2026-12-12T11:29:45Z. The
  archive-move is a PROPOSAL for that lane to adjudicate — NEVER bare deletion, and
  NEVER an archive-move executed from this lane.
- **THE RULING IS THE EMPEROR'S.**

### On any failure
`wt-stage-refuse: path=<path> guard=<S#> reason=<short>` in the report. The tree is left
untouched and never forced.

---

## 4. BEFORE THE REMOVAL — CAPTURE THE ATTESTATION

**THE READ ORDER IS FIXED: THE DURABLE RECEIPT FIRST, THE SIDECARS SECOND.** The
build-provenance facts live in TWO places. They used to live ONLY inside the stage tree
(the FE sidecar is deliberately excluded from the payload); the DURABLE RECEIPT is now
the stage-time record that OUTLIVES the tree.

**AMENDED 2026-12-21:** the EXECUTOR implements this capture for the RETIRE path
(2026-12-21) — see the S6 addendum in §3.

### READ ORDER — THE DURABLE RECEIPT FIRST, THE SIDECARS SECOND

**SOURCE 1 — THE DURABLE RECEIPT (FIRST).** The release manifest's `stage_provenance`
block:

```text
/home/nea/agents-ensemble/releases/<v>/manifest.json  ->  stage_provenance  ->  be | fe
```

Each of `be` / `fe` carries `git_head`, `git_dirty`, `artifact_sha256`, `build_at`,
`build_tool` and `artifact_path`. It is written at STAGE TIME by
`scripts/upgrade/stage.sh` and it SURVIVES the stage tree — it is the only copy of these
facts that outlives the removal.

**SOURCE 2 — THE SIDECARS (SECOND).** The tree-local copies of the same stage-time
facts:

```text
<path>/dist/ensemble-prod.build-provenance.json
<path>/frontend/dist/frontend/browser/index.html.build-provenance.json
```

**WHICH ONE WINS.** The RECEIPT wins — it is the stage-time record of the build that was
promoted; the sidecar is the tree-local copy of the same facts. When both are present
they must AGREE: a disagreement is a PROVENANCE DEFECT — it is REPORTED (the receipt's
value is what goes into the receipt) and it is never resolved by preference. When the
receipt is absent (an evicted manifest, or a release staged before the receipt landed)
the sidecars are the source, and their facts are NOT durable.

**BOTH ABSENT ⇒ VOID-BY-ABSENCE.** The attestation is unsatisfiable when the receipt is
absent AND the sidecars are absent; the close is then REFUSED and the release is
declared VOID-BY-ABSENCE (§3, S6; §10).

**The sidecar key set is EXACTLY seven keys — `artifact_path`, `artifact_sha256`,
`build_at`, `build_tool`, `git_dirty`, `git_head`, `git_head_short`** (measured 2026-12-04
at the capture, across all 17 glob+equivalent trees — the 16 class members and the in-flight
`ensemble-src-wt-stage-v0.32.16` — with ZERO deviations on either sidecar; the FE sidecar
carries the same seven; **capture-time population — the class is 5 trees now, so this is no
longer re-measurable in place: see the attestation addendum, §3 pointer**). There is **NO
`rb_source`** and **NO `version`** field in a sidecar. Any receipt field with those names
came from somewhere ELSE — the table below says where.

### WHERE EACH FIELD COMES FROM

| receipt field | source |
|---|---|
| `git_head` | **FIRST** the DURABLE RECEIPT — `releases/<v>/manifest.json` → `stage_provenance` → `be.git_head`; **SECOND** the tree's BE sidecar `<path>/dist/ensemble-prod.build-provenance.json`. The receipt wins — it is the stage-time record; the sidecar is the tree-local copy. |
| `git_head_short` | the BE sidecar only (the truncated `git_head`) — the receipt carries no truncated head |
| `git_dirty` | **FIRST** the DURABLE RECEIPT (`stage_provenance.be.git_dirty`); **SECOND** the same sidecar — BUILD-TIME dirtiness; S5 re-checks present-tense cleanliness |
| `build_at` | **FIRST** the DURABLE RECEIPT (`stage_provenance.be.build_at`); **SECOND** the same sidecar |
| `build_tool` | **FIRST** the DURABLE RECEIPT (`stage_provenance.be.build_tool`); **SECOND** the same sidecar |
| `artifact_sha256` | **FIRST** the DURABLE RECEIPT (`stage_provenance.be.artifact_sha256`); **SECOND** the same sidecar — and it RE-HASHES: `sha256(<path>/dist/ensemble-prod)` must equal it |
| `artifact_path` | **FIRST** the DURABLE RECEIPT (`stage_provenance.be.artifact_path`); **SECOND** the same sidecar (the built artifact's path inside the tree) |
| `rb_source` | **NOT the sidecar.** The RELEASE JOURNAL's `staged` event — `releases/state.json` → `history[]` entry with `event=staged` → `rollback_safe=<bool> source=<src>` — plus the stage receipt's stdout `source=` line (`scripts/upgrade/stage.sh:1416`, journalled at `:1448`). Stdout/journal-only today and NOT part of the release payload — which is exactly why it dies with the log. |
| `version` | the RELEASE's version — the release directory / journal row. Never the sidecar. |
| `tag` | the RELEASE'S OWN tag — the tag `<v>` was published under. Never inferred from the tree's name. |
| `fe_sha256` | **FIRST** the DURABLE RECEIPT (`stage_provenance.fe.artifact_sha256`); **SECOND** the FE sidecar's `artifact_sha256` — a RECORD, never a discriminator (capture-time figure: 3 distinct values across the 16 class trees; one value spans six trees and SIX release tags — v0.32.8, v0.32.11, v0.32.12, v0.32.13, v0.32.14, v0.32.15. Since then the class has shrunk to 5 trees carrying ONE distinct FE value, 2 host-wide counting the canonical checkout — attestation addendum, §3 pointer) |

So read them into the receipt IN THIS ORDER:

1. the DURABLE RECEIPT — `releases/<v>/manifest.json` → `stage_provenance` → `be` / `fe`
   (FIRST);
2. the SIDECARS — `<path>/dist/ensemble-prod.build-provenance.json` and
   `<path>/frontend/dist/frontend/browser/index.html.build-provenance.json` (SECOND);
3. the release journal's `staged` event (for `rb_source` / `rollback_safe`) and the stage
   receipt's stdout `source=` line.

**THE RECEIPT SURVIVES THE STAGE TREE, NOT THE RELEASE DIRECTORY.** `stage_provenance`
lives INSIDE `releases/<v>/manifest.json`, so it outlives the removal of the stage tree —
which is what it is for — but it is evicted with the release directory exactly like every
other release-directory fact (§9 (ii)). "Durable" here means "durable past the CLOSE",
not "durable past retention".

The journal outlives the tree AND the release directory: measured 2026-12-04, the `staged`
rows for v0.32.13 and v0.32.14 survive in `releases/state.json` although those release
directories were retention-evicted. That is the only reason `rb_source` is recoverable at
all — it is a journal fact, never a sidecar fact.

Survives elsewhere: `manifest.source_commit`, `manifest.binary_sha256`, the FE manifest sha.

**`git_dirty`, `build_at` and `build_tool` NOW SURVIVE OUTSIDE THE TREE TOO** — they are
in the manifest's `stage_provenance` block (SOURCE 1, above). Before that receipt landed
they existed NOWHERE else — NOT in the release payload — which is why the capture had to
happen BEFORE the removal, and why a release whose tree is gone AND whose manifest
carries no `stage_provenance` is VOID-BY-ABSENCE (§3, S6). The `rollback_safe` SOURCE
survives only in the journal (and in the stage log), never in the payload.

The same loss was recorded for v0.25.2 — `.agents/tester/PACKS.md:2970` ("build-provenance
sidecars destroyed with staging worktree"). **v0.32.56 is the SECOND release in that gap
class** — and it is a DIFFERENT loss: its provenance is missing BY ABSENCE, not by
destruction (§10, PROVENANCE REGISTER).

---

## 5. VERBS

**WHO CREATES, WHO CLOSES.** The RELEASE lane CREATES the stage tree and hands it over;
the CEREMONY LANE CLOSES it. **CEREMONY LANE = the lane that runs the promote ceremony
(`ari`).** That is this runbook's ONLY definition of the term — every other section uses
it and none redefines it. The release lane that built the tree never closes it — **WHILE
IT IS ALIVE** — and the `worktree-reclaim` skill is a **NON-CLOSER** of stage trees: it
holds its own authority and its own guard set, and it does not run this gate.
**THE ONE AUTHORITY PER TREE IS STATED AT THE TOP OF THIS RUNBOOK** ("THE ONE AUTHORITY
PER TREE"): the CREATOR is the release lane, the CLOSER is the ceremony lane, and the ONE
exception is **S2-O3 CREATOR-GONE CLOSE** (§S2-O3), which passes the close to the
housekeeping / retire lane when the creator instance is confirmed TERMINAL.

**THE TRIGGER.** The close fires on the turn AFTER a promote for `<v>` completes — the
promote pipeline runs after that lane's turn and may restart the daemon it runs on. On that
turn the state is RE-DERIVED (`release_info` / the upgrade journal) and, if `<v>` is current
and `<v>`'s stage tree is still registered, it is closed then. A tree that is already closed
is NEVER re-closed: the registry is re-read first (`git worktree list --porcelain`), and a
tree that is no longer registered is not re-created, not touched and not re-closed.

**THE OPERATOR-RUN PATH.** When the promote is operator-run (no ari turn), the operator's
lane closes the stage tree under the SAME gate and emits the SAME `wt-stage-close:` line.
There is no second gate, no second receipt vocabulary and no exemption for the operator:
the operator's lane runs S1-S6 exactly as the ceremony lane does, a failure of any leg is
the SAME `wt-stage-refuse:` line with the SAME reason, and the operator's close is
re-derived on the same terms after a daemon restart (§8).

Only when S1-S6 pass, in this order:

1. `git worktree remove <path>` WITHOUT `--force` (if git itself refuses, that is a
   refusal — report it);
2. close this lane's KV rows in the shape the CLOSING lane owns — **THE TWO RETIRE
   SHAPES** below: the closing lane's OWN rows are DELETED with
   `shared_meta_kv(delete_keys=["wt.claim.<slug>"])` (one key per call, read-back
   `{}`); a row the closing lane does NOT own is RETIRED IN PLACE with
   `jsonb_set(meta_value,'{state}','"retired"')` and is KEPT for audit;
3. re-read `git worktree list --porcelain`.

Prohibited everywhere in this lane: `--force` on any git verb, `rm -rf` of the tree,
`git clean`.

### THE TWO RETIRE SHAPES — AND WHERE EACH ONE APPLIES (2026-12-27)

There are exactly TWO shapes for closing a `wt.claim.<slug>` row and they are NOT
interchangeable. **Pick the shape by WHO OWNS THE ROW, never by convenience.**
**NEVER BULK-DELETE CLAIM ROWS** — a stale row is closed PER-ROW, with a receipt.

**SHAPE A — GIT-LANE WORKTREE MODE (DELETE; the lane's OWN rows).** The git lane's
Worktree Mode deletes ITS OWN KV rows after the worktree removal, with its own
`shared_meta_kv` tool call: **one key per call, read-back `{}`** — the chained cleanup
after the merge is `delete_keys wt.claim.<slug> + wt.active.<branch>.<task-id>` (one key
per call, read-back `{}`; a detached tree has no branch-scoped row)
(`agents/giter/workflow.md`, Worktree Mode). **THIS SHAPE APPLIES TO THE ROW THE CLOSING
LANE ITSELF WROTE IN ITS OWN PARTITION** — the claim row it wrote at creation, and its
own `wt.active.<branch>.<task-id>` row.

**SHAPE B — RETIRE EXECUTOR (RETIRE IN PLACE; rows the closer does NOT own).** A row that
belongs to ANOTHER lane's partition cannot be deleted by the closer: the retire EXECUTOR
is DB-free and has NO KV-purge step. Such a row is closed PER-ROW, IN PLACE, with the row
**KEPT for audit**:

```sql
UPDATE shared_context_metadata
   SET meta_value = jsonb_set(meta_value,'{state}','"retired"')
 WHERE id = <row id> AND meta_key = 'wt.claim.<slug>';
```

**`state` IS A KEY INSIDE `meta_value` (JSONB) — THERE IS NO `state` COLUMN.** This shape
NEVER deletes the row: the retired row IS the audit trail. One row per call, and the
receipt names the row it closed (`meta_key` + `id` + the state the row carried before).

**THE VERB AND THE SEAT ARE NAMED — THE EXECUTOR NEVER RUNS THE STATEMENT.** The retire
executor is DB-free: it PRINTS the statement and RECORDS it; it NEVER executes it. The
statement is executed by the ONLY in-house DML verb that can reach a row in ANOTHER
lane's partition:

- **THE VERB: `ens_db_repair_execute`** (the privileged `ens-db` tool,
  `daemon/tools/ens_db_tools.py`). **`shared_meta_kv` CANNOT do this job** — its
  `context_key` auto-resolves to the CALLER, so it never reaches the creator's
  partition.
- **THE SEAT: `maintenancer`** — the only seat holding the `ens-db` category
  (`agents/maintenancer/meta.json`).
- **THE THREE GATES:** the kill-switch `ENSEMBLE_REPAIR_ENABLED`; input validation
  (no `.sql` filename, no non-idempotent DML, no self-surgery); and the single-use
  confirm nonce (5-minute TTL, action-bound — the DRY-RUN call MINTS the nonce, the
  CONFIRM call CONSUMES it).
- **THE RECEIPT: the `repair_log` ROW ID** the verb writes in the SAME
  `BEGIN/COMMIT` as the repair (every dry-run AND every committed repair writes one).

**UNTIL A RECEIPT EXISTS, THE DEBT IS VISIBLE.** The printed action carries
`executor=ens_db_repair_execute`, `seat=maintenancer` and `status=pending-executor`;
the close receipt's `kv_receipt` is `null`. A receipt (the `repair_log` id, or the
read-back) changes the action to `status=executor-receipted` and fills `kv_receipt`.

**THE ROW ID, AND WHAT TO PRINT WHEN IT IS UNKNOWN.** The predicate is keyed on the
row's OWN `id` — never on a `meta_key`+`context_key` pair. The census row carries that
`id` only when the census producer put it there. **WHEN THE CENSUS ROW CARRIES NO ID,
THE EXECUTOR PRINTS THE RESOLUTION SELECT ALONE, LABELED `statement-kind=resolution-select`,
AND MARKS THE ACTION `id=unresolved` — ONE EXECUTABLE STATEMENT, never a SELECT and an
UPDATE concatenated into a string no lane can run:**

```sql
SELECT id FROM shared_context_metadata WHERE meta_key = 'wt.claim.<slug>' AND context_key = '<partition>';
```

The shape-B UPDATE (with the `<row id>` placeholder) rides the ACTION as
`followup_statement` in the close record — it is printed as the action's statement
(`statement-kind=retire-update`) only once the id is resolved. **A PREDICATE THAT IS
NOT THE RUNBOOK'S SHAPE IS NEVER PRINTED** — no `meta_key`+
`context_key` UPDATE, no bulk statement, no delete.

**WHICH SHAPE, WHERE:** the closing lane's OWN rows -> SHAPE A (delete, one key per
call, read-back `{}`); a FOREIGN row the closer must still settle (a creator-gone tree's
row, a stale row left by a finished lane) -> SHAPE B (retire in place, row kept, receipt
per row). **NEVER BULK-DELETE CLAIM ROWS**, never `clear_all` a partition to tidy up a
claim: **a stale row is closed per-row, with a receipt.**

---

## 6. RECEIPT

One line per stage tree — a closed tree must be distinguishable from a vanished one.

```text
wt-stage-close: path=<path> version=<v> tag=<tag> tip=<sha8> git_head=<40hex> git_dirty=<true|false> build_at=<ISO-Z> build_tool=<tool> binary_sha256=<sha> fe_sha256=<sha> rb_source=<source> rc=<rc of git worktree remove> kv-leg=<settled|pending-executor|executor-receipted|unverified> build-identity=<PROVEN|UNPROVEN> ownership-leg=<S2-O2|S2-O3(owner=<instance[:8]>,registry=<path>)>
registry: before=<N> after=<M>
wt-stage-kv: path=<path> action=retire-claim-row key=<meta_key> partition=<context_key|unresolved> id=<row id|unresolved> state-before=<state the row carried> executor=ens_db_repair_execute seat=maintenancer status=<pending-executor|executor-receipted> statement-kind=<retire-update|resolution-select> statement=<ONE executable statement>
```

**`build-identity` is mandatory on every close** — it is the verdict of the ATTRIBUTION
leg, not a restatement of the gate:

- `build-identity=PROVEN` — the close was attributed by **S2a** (manifest-match): the
  tree's `artifact_sha256` equals the surviving manifest's `binary_sha256`, so the tree
  holds *the* released binary.
- `build-identity=UNPROVEN` — the close was attributed by **S2b**: the tree holds a
  SELF-CONSISTENT BUILD OF THE TAG, and the manifest that would prove it is *the* released
  binary was EVICTED. **Every S2b close carries `build-identity=UNPROVEN`** — the value is
  never omitted and is never `PROVEN` on the S2b path.

N/M = `git worktree list --porcelain | grep -c '^worktree '`.

**THE OWNERSHIP LEG IS NAMED ON THE RECEIPT** — so a reader can tell WHICH leg carried
the close: `ownership-leg=S2-O2` **ONLY when the ordinary ownership gate cleared the
close on an OWNER-BEARING census row** (the `OWNED_BY_DEAD_LANE` verdict — the row's
lane is closed, the census read was COMPLETE, and at least one row NAMES the tree), or
`ownership-leg=S2-O3(owner=<instance[:8]>,registry=<path>)` **ONLY when the creator-gone
leg ESTABLISHED it**. **THE LEG IS NEVER `-` AND NEVER NULL** — a close with no ownership leg named is an
incomplete receipt, so the executor REFUSES instead of removing anything:
`wt-stage-refuse: path=<path> guard=S2 reason=ownership-leg-undetermined`.
**`ownership-leg=S2-O1` IS NEVER EMITTED BY THE EXECUTOR** — S2-O1 is an OPERATOR check
(§S2-O1): the executor never reads the journal, so it never performs that leg and never
writes a `creation-receipt=` token into a close receipt. The executor's receipt names
S2-O2 or S2-O3 — never S2-O1.

**THE KV ROW ACTION IS PRINTED, NOT EXECUTED.** The `wt-stage-kv:` line carries the
SHAPE B statement (§THE TWO RETIRE SHAPES) together with the VERB, the SEAT and the
action's status. **THE POST-CLOSE VERIFICATION LEG (2026-12-27)** re-reads the census
rows for the closed path after the removal and flags every row that is STILL `active`:

```text
wt-stage-kv-overdue: path=<path> key=<meta_key> state=active reason=kv-retire-overdue
```

That line goes to **STDERR**, and the close receipt records `kv_retire_overdue: true`
(the removal succeeded, the retire did not). **THE DEBT IS VISIBLE, NEVER SILENT.**

**THE RECEIPT RECONCILES THE SHARED CENSUS (2026-12-28).** The verification re-reads
the census after the removal — the census is a SHARED export, and another lane (or a
re-armed claim) CAN change it between the decision-pass read and this re-read, so a
row can be `active` in the re-read and absent from the decision-pass read (the mixed
state). One row can also read `active` in it AND carry an executor receipt at the same
time — the census file cannot see the `jsonb_set` the applying lane committed. An
**executor-receipted action is NOT overdue**: overdue means STILL `pending-executor`.
A receipted still-active row is recorded as

```text
wt-stage-kv-reconciled: path=<path> key=<meta_key> state=active reason=executor-receipted(<receipt>)
```

(never the overdue token), and the close receipt's `kv_retire_verification` field says
WHICH it was: `executor-receipted` (a `--kv-receipt` covered the still-active rows),
`pending-executor` (rows still active with NO receipt — the retire is OVERDUE),
`settled` (nothing still active), or `unverified` (the census re-read itself failed —
`kv_retire_overdue: null`).

A refusal is:

```text
wt-stage-refuse: path=<path> guard=<S#> reason=<short>
```

A void-by-absence (§3, S6) is a refusal PLUS a release-level declaration:

```text
wt-stage-void: version=<v> tag=<tag> reason=void-by-absence
```

Two receipt vocabularies exist, one per gate — TASK trees close with `wt-close:` and refuse
with `wt-refuse:`, STAGE trees close with `wt-stage-close:` and refuse with
`wt-stage-refuse:` — and they never cross: a `wt-close:` line NEVER closes a stage tree
and a `wt-stage-close:` line NEVER closes a task tree. `wt-stage-void:` is a STAGE-family
line: it is never emitted for a task tree, and it never replaces a refusal — a
void-by-absence is reported AS a refusal, with the void declaration beside it.

---

## 7. ATTRIBUTION IS BY SHA, NEVER BY PATH

A stage tree's name can lie about its content (2026-10-21: the v0.26.3 sidecars were found
in a stale-named `wt-stage-v0262`; attribution was by `artifact_sha256 ==
manifest.binary_sha256`, not path —
`.agents/tester/LESSONS/2026-10-21-v0263-doc-fix-release-lessons.md:19`).

**This section is the S2a path ONLY.** When a manifest survives, the manifest is the
authority: before closing, verify the tree's `artifact_sha256` against
`/home/nea/agents-ensemble/releases/<v>/manifest.json`'s `binary_sha256`. If they differ,
this tree does NOT hold `<v>`'s build -> refuse (guard=S2, reason=attribution-mismatch).

**The path is ABSOLUTE and lives in the LIVE INSTALL.** The manifests are at
`/home/nea/agents-ensemble/releases/<v>/manifest.json` — NOT under the canonical checkout:
`/home/nea/ensemble-src` has NO `releases/` directory at all (measured 2026-12-04). Only 5
manifests survive the retention sweep — v0.31.44, v0.31.67, v0.32.10, v0.32.15 and
v0.32.16 (the last staged this round; plus the `current` symlink -> v0.32.15). When no
manifest survives there is NO manifest check to run here and S2b is the only ladder (§S2):
the manifest path is not a fallback to a file that does not exist.

---

## 8. RESTART-SAFETY

The promote pipeline runs after the arming lane's turn and may restart the daemon — the
close must be idempotent and re-derivable: the trigger and the re-derivation are stated in
§5, and they hold across the restart. On any later turn, if `<v>` is live and the stage
tree for `<v>` is still registered, close it then. A tree that is already closed must not be
re-closed (registry re-read first).

**WHO RE-DERIVES THE CLOSE AFTER A DAEMON RESTART.** The ceremony lane, on its FIRST turn
after the upgrade journal's current release == `<v>`; a tree already closed is never
re-closed. The restart does not cancel the close: the close is re-derived from state that
SURVIVES the restart — the upgrade journal's current release and the worktree registry —
never from the interrupted turn's memory. The first turn after the restart re-reads both;
only a tree that is still registered AND still passes S1-S6 is closed. Under the
operator-run path (§5) the re-arm belongs to the operator's lane on its first turn after
the same journal condition, and the two paths share the gate, the receipt vocabulary and
the never-re-close rule.

---

## 9. OPEN RULINGS (the Emperor's)

All FIVE rulings are carried here with their dispositions. **(iii) is CLOSED by this release
(v0.32.57) — the other FOUR remain OPEN.**

**(i) The earlier close point — OPEN.** Closing before the ceremony makes the S1 skills
unrunnable (their sidecar waypoints live only in the tree), so the close stays after the
promote. Landing it EARLIER needs the S1 skill rewrite — a release-dir 3-way read — or the
sidecar home moved into `releases/<v>/`. Neither is done by this lane.

**(ii) The root-only recovery of the evicted manifests — OPEN, and it is root-side work.**
The manifests the retention sweep evicted are recoverable only from
`/home/nea/.install-snapshots/` — measured 2026-12-04: `drwx------ 98 root root`, 98
entries, and NOT readable as `nea` (`ls` -> Permission denied). A root-side read of that
directory is therefore the ONLY way to upgrade a tree's S2b attribution (tag + sidecar) to
an S2a manifest-match: the manifest is gone from `releases/<v>/`, and S2b proves
commit-consistency only — it cannot tell the promoted build from a rebuild of the same tag.
Until that read exists, the evicted trees stay on the S2b ladder.

**(iii) The manifest-field recommendation — CLOSED BY THIS RELEASE (v0.32.57): the manifest
carries the stage-time provenance receipt.** The manifest IS the right home for the
fields that die with the tree, and it now holds them: `stage_provenance` (BE + FE) is
written into `releases/<v>/manifest.json` at stage time by `scripts/upgrade/stage.sh`, and
it SURVIVES the stage tree (§4 — the DURABLE RECEIPT, read FIRST). That closes the
recommendation itself, and with it the reason it was left open: the §4 attestation was
unsatisfiable once the tree was gone — now it is satisfiable from the receipt, and a
release with NEITHER source is declared VOID-BY-ABSENCE instead of left silent (§3, S6;
§10). **Rulings (i), (ii), (iv) and (v) remain OPEN.**

**(iv) The THREE dirty trees must be LANDED or ARCHIVED before any removal — OPEN, and a
hard precondition.** All three were class trees and all three were dirty, so S5 refused
them at the 2026-12-04 census. **ALL THREE ARE NOW REMOVED** — see the dated note at the
end of this item: the ARCHIVE half of this precondition was satisfied and the removal
happened anyway, and the PAYLOAD did not survive:

- `ensemble-src-wt-stage-v03137` (REMOVED 2026-12-04T16:43:31Z) — untracked
  `.agents/tester/RESULTS/sonic-two-defect-lanes-20261122-results.md`;
- `ensemble-src-wt-stage-v0342-rider` (REMOVED 2026-12-04T16:43:32Z) — a modified
  `.agents/shared/planning/agentic-bridge-repin/decisions.md` whose own `## 6.` section
  (post-incident resolution, 2026-11-23) is absent from HEAD. That section records that
  **v0.31.40 stays staged-unpromoted and MUST NOT be promoted**;
- `ensemble-src-wt-merge-v03168` (REMOVED 2026-12-04T17:09:19Z) — FOUR untracked files that
  exist in NO commit anywhere on this host:
  `.agents/tester/LESSONS/2026-11-29-merge-time-static-pin-staleness.md`,
  `.agents/tester/LESSONS/2026-11-29-staged-verification-v03168-method-notes.md`,
  `.agents/tester/RESULTS/2026-11-29-merge-v03168-full-gate.md`,
  `.agents/tester/RESULTS/2026-11-29-staged-verification-v03168.md`.
  It was ALSO the only copy of the v0.31.68 payload (its release directory was retention-
  evicted), so it WAS the **highest-urgency capture-before-close candidate in the corpus**.

All three must be LANDED (committed into the tree's branch) or ARCHIVED (copied out) before
any removal. `--force` would destroy them: it is prohibited, and it is the only thing that
would let any of the three go without its evidence landing first.

**MEASURED 2026-12-04 — this precondition did NOT prevent the removal.** The
`staleness-reclaim-20261204T145235Z` wave satisfied the ARCHIVE half and then `--force`-
removed all three trees the same day (16:43:31Z, 16:43:32Z, 17:09:19Z). The dirty delta DID
survive — archived byte-identical, sha256 match, restore commands in each sidecar's
`RECEIPT.md` (`merge-v03168` residue: 233,472 B against a 1,613,991,936 B tree). The PAYLOAD
did not: the wave's NOT-CARRIED policy classifies `dist/` and `frontend/dist/` as
`ignored-regenerable`, and for a release-stage tree those ARE the payload and the
build-provenance sidecars — for v0.31.68 (`releases/v0.31.68` already evicted) the tree was
their only copy. And the removal path's own stage-tree guard was a hardcoded TWO-NAME
substring allowlist (`phase2-ens-b/scripts/gates_0_4.py:25` `STAGE_GUARD =
["wt-stage-v0.32.15", "wt-stage-v0.32.16"]`, `:200` `sg = [p for p in STAGE_GUARD if p in t]`;
`phase2-ens-a/scripts/g123_gates.py:49`) — it skipped exactly two trees and recorded every
other class member `G2 PASS — not a guarded stage tree`. **Conclusion: archiving the dirty
delta is NOT archiving the tree, and a precondition satisfied by archiving a delta does not
prevent a removal that discards the payload.** Enforce this rule on the REMOVAL PATH against
the §3 class predicate, carrying `dist/` + `frontend/dist/` for any tree in that class. See
`.agents/shared/planning/worktree-close-after-merge/stage-tree-attestations-2026-12-04.md`
(addendum 2026-12-04).

**(v) The re-arm mechanism after a daemon restart — OPEN.** §8 names the re-arm: the
ceremony lane re-derives the close on its FIRST turn after the upgrade journal's current
release == `<v>`, and a tree already closed is never re-closed. That is a MECHANISM, not
yet a ruling on WHO may hold it when no lane survives the restart, nor on what happens
when the restart lands BETWEEN the promote completing and the close firing — in that
window the tree is closed by whichever lane takes the next turn, not necessarily the one
that armed the ceremony. The Emperor's ruling is required before the re-arm is treated as
binding. This runbook states the mechanism so the close is never lost across a restart;
it does not close the ruling.

**THE TWO POK ENTRIES THAT CONTRADICTED THIS RUNBOOK AS OF 2026-12-04 — BOTH SINCE
SUPERSEDED; THE CURRENT STATE (2026-12-19) FOLLOWS THE BULLETS.** (Not one of the five
rulings above — a follow-up raised by the 2026-12-04 removal waves.) Both prescribed a
`--force` removal of stage trees, which §9 (iv) records as exactly the mechanism that
destroyed six class members' payloads on 2026-12-04 (the bullets quote the rows AS THEY
READ THEN; both ids below are superseded ancestors now):

- `disk-churn-03-stage-worktree-per-release` (POK id
  `fee8de36-9091-4eb1-b669-274c91882416`, created by `ari`, audience `operation`) —
  *"Each release build leaves a registered stage worktree /home/nea/ensemble-src-wt-stage-*
  (~1.5 GiB). Collect with `git worktree remove --force` per path; never `rm -rf`, which
  leaves registry rot."* It names this runbook's OWN tree class and prescribed
  `git worktree remove --force` for `ensemble-src-wt-stage-*`.
- `merge-lane-01-post-merge-worktree-cleanup` (POK id
  `b12c5c9b-def0-41bc-b039-e489bd2b8cb6`, created by `leader`, audience `both`) —
  *"… then `git worktree remove --force` + `git branch -d`."* It prescribed `--force`
  post-merge cleanup.

**CURRENT STATE (measured 2026-12-19) — NEITHER ROW IS DISPUTED ANY MORE; THE `--force`
TEXTS SURVIVE ONLY IN SUPERSEDED ANCESTORS.** The 2026-12-04 measurement stands as recorded:
both rows then read `status=active`, `disputed=true`, and the leader's dispute suppressed
their ACTIVE INJECTION. As of 2026-12-19, `disk-churn-03-stage-worktree-per-release` is the
ACTIVE row `510a3e83-791b-4f8b-8938-d5fe8b6faa8d` (`fee8de36…` above is its superseded
ancestor) — `status=active`, `disputed=false`, untouched by the 2026-12-19 curation — and
its rule is IN FORCE: removal stays journaled clean+merged, NO `--force`.
`merge-lane-01-post-merge-worktree-cleanup` — the only one of the two still DISPUTED going
into 2026-12-19 — was SUPERSEDED that day (NOW-FALSE basis) as POK row
`7b972501-ed70-4242-81b8-74350e506d49` (`b12c5c9b…` above is its superseded ancestor):
`status=active`, `disputed=false`. Close Gate cleanup = `git worktree remove <path>` WITHOUT
`--force` (a git refusal is reported, never forced), then `git branch -d`; `--force` only
for an ARCHIVED RULE-3 tree, and reclaim stays no-force too. The supersede is no longer
pending the POK write gate: a reader who opens either ACTIVE row reads a no-`--force` rule;
only the superseded ancestors carry the old `--force` text. This runbook's §3–§5 gate —
`git worktree remove` WITHOUT `--force`, never `rm -rf`, never `git clean`, and the §9 (iv)
land-or-archive precondition — remains the governing procedure for a release stage tree.

**ALSO STILL OPEN (carried from this runbook's earlier text — the S1 skills' scoping
note).** The skills' note ("kept until the ceremony COMPLETES; the ceremony lane closes it
after a successful promote") still reads pre-lane. Fixing it is a DB skill edit, and this
lane edits no DB skill.

**RESOLVED IN THIS LANE — the prompts' enumeration is NOT short, and the PREDICATE is what
protects an unnamed tree.** `agents/giter/workflow.md` and `agents/sonic-developer/workflow.md`
carry the same content-defined class, and BOTH now name all THREE measured equivalents —
`ensemble-src-wt-sfw-stage`, `ensemble-src-wt-sfw-stage2` and `ensemble-src-wt-sfw-gate` —
PLUS the ratified clause `plus any tree satisfying that predicate`. **This lane EDITED both
prompt copies** (commits `9580ee7b7` and `1e59e18d3`); the gap this paragraph used to report
is CLOSED, not deferred to another lane.

The third same-class tree this round measured — `ensemble-src-wt-sfw-gate` (tag v0.32.3,
HEAD 7f165db8e3b6, detached, BE+FE sidecars present, `git_dirty=false`,
`artifact_sha256` re-hashes correctly, clean, ~1.6 GiB standalone; its v0.32.3 payload was
retention-evicted, so its binaries and FE sidecar existed ONLY inside that tree — REMOVED
2026-12-04T16:43:17Z by the reclaim wave) — is NAMED in both prompt copies.

**The name-based enumeration is no longer short because it was never the thing that protected
a tree: the PREDICATE is.** A same-class tree that no enumeration names is still IN the
class, because both prompt copies carry the predicate clause. That is exactly what
protected `ensemble-src-wt-merge-v03168` — see the paragraph below.

**AND A FOURTH — `ensemble-src-wt-merge-v03168` (tag v0.31.68) (REMOVED
2026-12-04T17:09:19Z; superseded by the attestation addendum).** Measured 2026-12-04 — the
census-hour values, kept as captured (the tree no longer exists):
HEAD 07a6fa8a811355e26524e1aff3e82e86b6ae37a0 == `v0.31.68^{commit}`, DETACHED, both
sidecars present, `git_dirty=False`, `artifact_sha256` re-hashes MATCH=YES, and the v0.31.68
release directory was retention-EVICTED — so this tree HELD the ONLY copy of v0.31.68's
binary and sidecars. Born 2026-11-29T09:23:00Z, FIVE DAYS before the round-1 capture, so
its absence from the census was a CENSUS MISS, not census drift. It WAS DIRTY (four untracked
tester files — §9 (iv)). It satisfied the content-defined predicate exactly, which is why
the ratified predicate clause in the prompts protects any such tree BY PREDICATE even
though it is not named — and it is STILL not named, and does not need to be: the
name-based enumeration is a LABEL, the predicate is what decides.

---

## 10. PROVENANCE REGISTER

One row per release whose build provenance was declared VOID-BY-ABSENCE (§3, S6). The
register is the durable statement that the facts are unrecoverable on this host — it is
NOT re-derived by looking for a tree again, and it is never withdrawn when a tree
disappears.

| version | tag | promoted + committed | reason | consequence |
|---|---|---|---|---|
| **v0.32.56** | `v0.32.56` (`872cafc8cd3e3a9ec3a2fd98514fd28c94883365`) | 2026-12-11T11:10:33Z — run `r-20261211-105644-7f5a` | NO tree on the host is BOTH detached at the v0.32.56 tag AND carrying build-provenance sidecars; the shipped `releases/v0.32.56/ensemble-prod` DOES match the manifest's `binary_sha256` `023ff47afc5626f027c162b387f736ad7dba9fa4958946da0e348562fc25a15f` | the ceremony-lane close of that stage tree was REFUSED at S2 (`reason=refuse-unverifiable`); the release's BUILD PROVENANCE is unrecoverable — anomaly `95aa57b7` |

**THE BINARY IS PROVEN; THE BUILD PROVENANCE IS NOT.** Those are two different claims and
the register keeps them apart: the shipped binary matches the manifest's `binary_sha256`,
so the ARTIFACT is identified; what no host can now produce is the stage-time record of
HOW it was built (`git_head`, `git_dirty`, `build_at`, `build_tool`) — v0.32.56 was staged
before the durable receipt existed, and no tree carries its sidecars.

**THE SECOND RELEASE IN THE v0.25.2 GAP CLASS.** v0.25.2 lost its build-provenance
sidecars WITH its staging worktree (`.agents/tester/PACKS.md:2970`); v0.32.56 is the
SECOND release in that class — and it is a DIFFERENT loss: v0.32.56's provenance is
missing BY ABSENCE (no tree on this host ever carried it), not by destruction.

**A VOID-BY-ABSENCE IS NOT A BAD-RELEASE VERDICT.** The register records PROVENANCE only.
It never blocks a promote, never says a shipped artifact is wrong, and never retracts a
release — the artifact evidence is a separate and intact line (§7).

---

## 11. HOW THIS LANE LANDS

- **THE MERGE** — this lane lands as a `--no-ff` MERGE, never a rebase: the lane's own
  commits stay untouched (their shas do not change), the sealed files (`agents/**`) are
  path-disjoint from the external commits they merge with (measured 2026-12-04: `git diff
  --name-only HEAD...origin/latest` touches NO `agents/` path — 26 external commits, 23 at
  the attestation capture), and the giter re-runs `sha256sum -c
  agents/.prompt-artifacts.sha256` on the MERGE COMMIT as a post-merge sanity check (217
  rows, 0 FAILED) before the lane is called landed.

---

## 12. BUILD-HOST RETENTION — THE 24 H RULE (2026-12-21)

The ruling (2026-12-21, recorded in the receipt of the first manual passes): "we have git
and tag, rule: 1 day/24h retention for old source only (the last version is keep). quick
delete, don't need deep check." The Emperor then asked that the disk cleanup job itself
know and apply the rule, on machines that BUILD ensemble only. This section documents
that build-host sweep; it is NOT the ceremony's close (§3).

**(a) SCOPE — build hosts only.** The sweep first proves it is on a build host: the gate
is `<install-root>/releases/state.json` present AND `ensemble-src-wt-stage-*` siblings of
the repo existing. When the gate fails the verdict is `not-a-build-host` and nothing is
touched.

**(b) WHAT IT BYPASSES.** On a build host, trees older than 24 h are retired by this rule
WITHOUT the Close Gate's S1–S6 deep checks (§3) and without the retire gate's
successor-promoted proof. That is the ruling's "quick delete, don't need deep check". The
guards that REMAIN are the two SKIP conditions and the archiving of uncommitted files:

- SKIP when a process has its cwd at or under the tree (it is held);
- SKIP when the tree's HEAD is reachable from NO ref of the canonical repo (its content
  exists nowhere else);
- uncommitted files are ARCHIVED FIRST (see (f)), never discarded.

**(c) KEEP-SET.** A tree is kept when any of these holds:

- it is the live release's tree (`current`);
- it belongs to a release with a `staged` history event NEWER than `current` (staged-pending
  — a later promote needs its source proof);
- its SOURCE age is under 24 h. Source age is the commit time of the tree's HEAD, never the
  directory mtime (a checkout's mtime is the checkout time, not the source's).

`previous` (the rollback target) is NOT kept: rollback uses the installed payload in
`releases/<v>/`, not the stage tree.

**(d) REMOVAL.** A registered tree is removed with `git worktree remove --force` (one
retry with `--force --force` when the first attempt fails), then
`git worktree prune --verbose --expire=1.week.ago` runs exactly once, in apply mode only,
and only after at least one registered tree was actually removed. The expiry exists
because our own removal already reaps our own registration (`git worktree remove` deletes
the admin entry), so a post-removal prune can only reach FOREIGN orphaned registrations;
the `--expire` window (default `1.week.ago`, the module constant `PRUNE_EXPIRE`) guarantees
that registrations younger than the window are never reaped — the protection the
2026-12-01 house rule (no prune in reclaim lanes; silent evidence loss) demands. The
receipt records `prune_expire=` and the prune output. A non-registered standalone clone is
removed directly ONLY when no `refs/heads/*` tip, `HEAD`, `refs/stash` (if present), or
any `refs/tags/*` tip (peeled to its commit) is local-only — each must be either a
remote-ref sha or an ancestor of `origin/latest`; otherwise the clone is skipped and
reported (`local-only-tips`). A clone holding objects `origin/latest` cannot reach is never
removed; a detached HEAD carrying unpushed commits is caught by the same leg. Nothing
outside the `ensemble-src-wt-stage-*` pattern is ever touched.

**(e) HOW TO RUN.** The default is a DRY-RUN (it prints the plan and deletes nothing):

```bash
python3 scripts/maintenance/stage_tree_retention.py
```

Add `--apply` to act. Flags: `--install-root` (default `/home/nea/agents-ensemble`),
`--repo` (default `/home/nea/ensemble-src`), `--archive-root` (default
`/home/nea/reclaim-archive`), `--json`. Fail-closed clauses: (a) the DEFAULT dry-run ALSO
fails closed on an unparseable `state.json` (rc != 0, nothing written, nothing deleted —
no keep-set, no honest plan); (b) an unreadable, 0-byte or unparsable
`releases/journal-history/*.json` means the keep-set is INCOMPLETE: no deletion is planned
or performed, every delete candidate is reported `SKIPPED reason=keep-set-incomplete`, and
the exit code is non-zero in BOTH modes (a partial plan must never read as authoritative
to a cron/CI consumer). `--apply` with an unparseable journal deletes nothing. Exit code 0
means the pass completed (even with nothing to delete); 1 means a step could not complete
(unparseable journal, archive failure, removal failure).

**(f) WHERE EVIDENCE LANDS.** Under `<archive-root>/stage-tree-purge-<UTC date>/`:

- `<tree>/<relpath>` — a copy of every uncommitted file of each removed tree;
- `MANIFEST.sha256` — the digests of those copies;
- `RECEIPT.txt` — one line per tree (deleted / kept / skipped, reason, HEAD, source age in
  hours, bytes), then `df` before/after and the bytes freed.

In apply mode every per-tree line is written at decision time and fsync'd; the archive
writes `MANIFEST.sha256` (fsync) and an `ARCHIVED <tree> files=N ...` line BEFORE the
removal attempt, and the `DELETED`/`FAILED` verdict line right after it — an archive never
lacks its human index even if the pass dies mid-way. The archive step reads
`git status --porcelain -z -uall` (literal NUL-terminated paths; every untracked file
listed individually). Dry-run plan lines read `WOULD-DELETE ... archived=0 would_archive=N`
(never `DELETED`); apply writes `DELETED`.

**(g) RELATION.** This is the BUILD-HOST sweep the ceremony close (§3) does not perform;
the ceremony lane still closes the just-promoted tree. The cleanup skill `lane-disk-sweep`
receives the matching text through the skill-keeper lane (filed separately).

---

## REFERENCES

- `scripts/upgrade/stage.sh` — G3 excludes the FE provenance sidecar from the payload;
  `_provenance_write` (`scripts/upgrade/lib.sh`) emits `git_head`, `git_dirty`, `build_at`,
  `build_tool`, `artifact_sha256`.
- `/home/nea/agents-ensemble/releases/<v>/manifest.json` — the LIVE-INSTALL manifest path
  (§7). 5 survive (measured 2026-12-04): v0.31.44, v0.31.67, v0.32.10, v0.32.15, v0.32.16.
  The canonical checkout has NO `releases/` directory.
- `/home/nea/agents-ensemble/releases/state.json` → `history[]` entries with `event=staged`
  — the journal home of `rollback_safe=` and `source=` (the receipt's `rb_source`), written
  by `stage.sh:1416` (stdout) and journalled at `:1448`.
- `/home/nea/.install-snapshots/` — root-only recovery of the retention-evicted manifests
  (§9 (ii)): `drwx------ 98 root root`, unreadable as `nea`.
- DB skill `staged-release artifact-integrity verification (S1 read-only lane)`,
  id `7ebf4c16-dafd-464a-a940-1f07e1aa6c4b` — §2 "both sidecars live in the WORKTREE".
- DB skill `staged-release-artifact-verification`,
  id `a6464ff2-d255-4630-8a22-a639399e6c8d`.
- `.agents/shared/planning/aegis-security-family/phase6-plan.md:256` — P6-R6: the staging
  worktree is the ONLY sidecar location.
- `.agents/tester/PACKS.md:2970` — v0.25.2 sidecar loss.
- `.agents/tester/LESSONS/2026-10-21-v0263-doc-fix-release-lessons.md:19` — attribute
  sidecars by content, never by path.
