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
hands over; the ceremony lane closes (ownership: the creation receipt, or the tree's claim
row — §S2). Standing footprint between releases is still 0.

---

## 1. RULE

A release stage worktree is the builder's scratch, not a residue.

It is created by the release lane, read by staged verification, read once more by the
ceremony's S1 pre-flight, then CLOSED by the ceremony lane after a successful promote.

The staged payload in `releases/<v>/` is the deliverable. The tree is not.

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

**OWNERSHIP — either leg stands alone:**

- **S2-O1 CREATION RECEIPT** — this lane created the tree. The creation receipt stands on
  its own: no claim row is needed, and a tree whose creation receipt establishes ownership
  STAYS VERIFIABLE. (Measured: the standing glob trees carry NO `wt.claim.*` row and
  are attributed through this leg plus the construction proof — they must not become
  unverifiable.)
- **S2-O2 CLAIM ROW (ownership transfer)** — the tree's `wt.claim.<slug>` row names this
  lane's release `<v>`. The claim row MUST carry the WRITTEN FIELDS `release_version=<v>`
  and `stage_tag=<tag>` (in addition to `path`, `slug`, `branch`, `state`) — S2-O2 reads
  exactly those two fields. The release lane writes/refreshes that claim row when it
  CREATES the stage tree, BEFORE `stage.sh` runs.
  **A version mentioned in `purpose` is NOT ownership evidence; equality is by field.**
  `purpose` is free text and may name a version, a tag or both — a substring match on it
  is NEVER ownership. Ownership is established ONLY by `release_version` / `stage_tag`
  EQUALITY against this lane's `<v>` / `<tag>`.
  **RE-READ THE CLAIM ROW AT CLOSE TIME — A THIRD, DISTINCT REFUSAL.** The row is read
  again immediately before the verbs: a row whose `head_sha` does not match the tree's
  HEAD is REFUSED —
  `wt-stage-refuse: path=<path> guard=S2 reason=claim-row-stale` — and the row is NEVER
  silently refreshed to make it match. `claim-row-stale` is a THIRD reason, distinct from
  both `no-claim-row` and `claim-row-lacks-release`: the row EXISTS, names the right
  release, and still fails on a stale head. A stale row is a fact about the tree's state,
  not a clerical error to paper over.

If NEITHER leg establishes ownership, fail CLOSED — and the reason says WHICH claim-row
fact failed. The two reasons are DISTINCT and are never conflated:

```text
wt-stage-refuse: path=<path> guard=S2 reason=no-claim-row
wt-stage-refuse: path=<path> guard=S2 reason=claim-row-lacks-release
```

- `reason=no-claim-row` — **NO row exists at all** for this path (`wt.claim.<slug>` is
  absent). Nothing claims the tree.
- `reason=claim-row-lacks-release` — **a row EXISTS but LACKS the fields**: the row is
  present and readable, yet it carries no `release_version` / `stage_tag` (or carries them
  with a value other than this lane's `<v>` / `<tag>`). The row was FOUND and did not
  qualify — a different fact from "no row", and the two must stay distinguishable in the
  receipt.

Ownership is NEVER attributed by tree name.

Two measured facts make that clause a definition rather than a live check (2026-12-04):
no live stage tree currently carries a `wt.claim.*` row — the KV read is PARTITION-SCOPED,
so a row written in another partition is not visible to this lane's read — and no live row
schema carries a `release_version`/`stage_tag` field at all. Hence the field contract
above.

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

### S5 CLEAN
`git -C <path> status --porcelain` prints nothing. Gitignored build outputs (`dist/`,
`build/`, `frontend/node_modules/`, `frontend/dist/`, `.env`) do NOT count and are removed
WITH the tree. If anything else remains (an untracked evidence file, a modified decision
doc) it is a REFUSAL: land or archive it first — never `--force`, never `rm -rf` the tree,
never `git clean`.

### On any failure
`wt-stage-refuse: path=<path> guard=<S#> reason=<short>` in the report. The tree is left
untouched and never forced.

---

## 4. BEFORE THE REMOVAL — CAPTURE THE ATTESTATION

The build-provenance sidecars live ONLY inside the stage tree (the FE sidecar is
deliberately excluded from the payload).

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
| `git_head` | the tree's BE sidecar `<path>/dist/ensemble-prod.build-provenance.json` |
| `git_head_short` | the same sidecar (the truncated `git_head`) |
| `git_dirty` | the same sidecar — BUILD-TIME dirtiness; S5 re-checks present-tense cleanliness |
| `build_at` | the same sidecar |
| `build_tool` | the same sidecar |
| `artifact_sha256` | the same sidecar — and it RE-HASHES: `sha256(<path>/dist/ensemble-prod)` must equal it |
| `artifact_path` | the same sidecar (the built artifact's path inside the tree) |
| `rb_source` | **NOT the sidecar.** The RELEASE JOURNAL's `staged` event — `releases/state.json` → `history[]` entry with `event=staged` → `rollback_safe=<bool> source=<src>` — plus the stage receipt's stdout `source=` line (`scripts/upgrade/stage.sh:1416`, journalled at `:1448`). Stdout/journal-only today and NOT part of the release payload — which is exactly why it dies with the log. |
| `version` | the RELEASE's version — the release directory / journal row. Never the sidecar. |
| `tag` | the RELEASE'S OWN tag — the tag `<v>` was published under. Never inferred from the tree's name. |
| `fe_sha256` | the FE sidecar's `artifact_sha256` — a RECORD, never a discriminator (capture-time figure: 3 distinct values across the 16 class trees; one value spans six trees and SIX release tags — v0.32.8, v0.32.11, v0.32.12, v0.32.13, v0.32.14, v0.32.15. Since then the class has shrunk to 5 trees carrying ONE distinct FE value, 2 host-wide counting the canonical checkout — attestation addendum, §3 pointer) |

So read them into the receipt FIRST:

- `<path>/dist/ensemble-prod.build-provenance.json`;
- `<path>/frontend/dist/frontend/browser/index.html.build-provenance.json`;
- the release journal's `staged` event (for `rb_source` / `rollback_safe`) and the stage
  receipt's stdout `source=` line.

The journal outlives the tree AND the release directory: measured 2026-12-04, the `staged`
rows for v0.32.13 and v0.32.14 survive in `releases/state.json` although those release
directories were retention-evicted. That is the only reason `rb_source` is recoverable at
all — it is a journal fact, never a sidecar fact.

Survives elsewhere: `manifest.source_commit`, `manifest.binary_sha256`, the FE manifest sha.

Exists nowhere else — NOT in the release payload: `git_dirty`, `build_at`, `build_tool`.
The `rollback_safe` SOURCE survives only in the journal (and in the stage log), never in
the payload — which is why it is captured, and why the capture must happen BEFORE the
removal.

The same loss was recorded for v0.25.2 — `.agents/tester/PACKS.md:2970` ("build-provenance
sidecars destroyed with staging worktree").

---

## 5. VERBS

**WHO CREATES, WHO CLOSES.** The RELEASE lane CREATES the stage tree and hands it over;
the CEREMONY LANE CLOSES it. **CEREMONY LANE = the lane that runs the promote ceremony
(`ari`).** That is this runbook's ONLY definition of the term — every other section uses
it and none redefines it. The release lane that built the tree never closes it, and the
`worktree-reclaim` skill is a **NON-CLOSER** of stage trees: it holds its own authority and
its own guard set, and it does not run this gate.

**THE TRIGGER.** The close fires on the turn AFTER a promote for `<v>` completes — the
promote pipeline runs after that lane's turn and may restart the daemon it runs on. On that
turn the state is RE-DERIVED (`release_info` / the upgrade journal) and, if `<v>` is current
and `<v>`'s stage tree is still registered, it is closed then. A tree that is already closed
is NEVER re-closed: the registry is re-read first (`git worktree list --porcelain`), and a
tree that is no longer registered is not re-created, not touched and not re-closed.

**THE OPERATOR-RUN PATH.** When the promote is operator-run (no ari turn), the operator's
lane closes the stage tree under the SAME gate and emits the SAME `wt-stage-close:` line.
There is no second gate, no second receipt vocabulary and no exemption for the operator:
the operator's lane runs S1-S5 exactly as the ceremony lane does, a failure of any leg is
the SAME `wt-stage-refuse:` line with the SAME reason, and the operator's close is
re-derived on the same terms after a daemon restart (§8).

Only when S1-S5 pass, in this order:

1. `git worktree remove <path>` WITHOUT `--force` (if git itself refuses, that is a
   refusal — report it);
2. delete the stage tree's `wt.claim.<slug>` row (if it has one) and this lane's
   `wt.active.<branch>.<task-id>` row (one key per call, read-back `{}`);
3. re-read `git worktree list --porcelain`.

Prohibited everywhere in this lane: `--force` on any git verb, `rm -rf` of the tree,
`git clean`.

---

## 6. RECEIPT

One line per stage tree — a closed tree must be distinguishable from a vanished one.

```text
wt-stage-close: path=<path> version=<v> tag=<tag> tip=<sha8> git_head=<40hex> git_dirty=<true|false> build_at=<ISO-Z> build_tool=<tool> binary_sha256=<sha> fe_sha256=<sha> rb_source=<source> rc=<rc of git worktree remove> build-identity=<PROVEN|UNPROVEN>
registry: before=<N> after=<M>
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

A refusal is:

```text
wt-stage-refuse: path=<path> guard=<S#> reason=<short>
```

Two receipt vocabularies exist, one per gate — TASK trees close with `wt-close:` and refuse
with `wt-refuse:`, STAGE trees close with `wt-stage-close:` and refuse with
`wt-stage-refuse:` — and they never cross: a `wt-close:` line NEVER closes a stage tree
and a `wt-stage-close:` line NEVER closes a task tree.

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
only a tree that is still registered AND still passes S1-S5 is closed. Under the
operator-run path (§5) the re-arm belongs to the operator's lane on its first turn after
the same journal condition, and the two paths share the gate, the receipt vocabulary and
the never-re-close rule.

---

## 9. OPEN RULINGS (the Emperor's)

All FIVE rulings are carried here with their dispositions. None of them is closed by this
runbook.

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

**(iii) The manifest-field recommendation — OPEN, and a `stage.sh` change (a separate
pipeline ruling).** The manifest is the right home for the fields that die with the tree:
add the FE sidecar sha, `git_dirty` and `build_at` to `manifest.json` at stage time. That
is a `scripts/upgrade/stage.sh` change. It matters to this runbook because the runbook dies
with its branch if it never merges — the manifest is the home that OUTLIVES the branch,
and the sidecar inside the tree does not.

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

**THE TWO LIVE POK ENTRIES THAT CONTRADICT THIS RUNBOOK — OPEN, AND BOTH MUST BE RETIRED OR
RE-SCOPED BEFORE THE NEXT PROMOTE.** (Not one of the five rulings above — a follow-up raised
by the 2026-12-04 removal waves.) Both prescribe a `--force` removal of stage trees, which
§9 (iv) records as exactly the mechanism that destroyed six class members' payloads on
2026-12-04:

- `disk-churn-03-stage-worktree-per-release` (POK id
  `fee8de36-9091-4eb1-b669-274c91882416`, created by `ari`, audience `operation`) —
  *"Each release build leaves a registered stage worktree /home/nea/ensemble-src-wt-stage-*
  (~1.5 GiB). Collect with `git worktree remove --force` per path; never `rm -rf`, which
  leaves registry rot."* It names this runbook's OWN tree class and prescribes
  `git worktree remove --force` for `ensemble-src-wt-stage-*`.
- `merge-lane-01-post-merge-worktree-cleanup` (POK id
  `b12c5c9b-def0-41bc-b039-e489bd2b8cb6`, created by `leader`, audience `both`) —
  *"… then `git worktree remove --force` + `git branch -d`."* It prescribes `--force`
  post-merge cleanup.

**The leader has marked BOTH as DISPUTED via curation, so their ACTIVE INJECTION is
suppressed** (measured 2026-12-04: both rows read `status=active`, `disputed=true`). The
supersede that replaces them is **PENDING THE POK WRITE GATE**. Until it lands, neither
entry may be followed as written: this runbook's §3–§5 gate — `git worktree remove` WITHOUT
`--force`, never `rm -rf`, never `git clean`, and the §9 (iv) land-or-archive precondition —
is the governing procedure for a release stage tree. `disputed=true` suppresses INJECTION; it
does NOT delete the text, and a reader who opens the POK row directly still sees a
`--force` instruction.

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

## 10. HOW THIS LANE LANDS

- **THE MERGE** — this lane lands as a `--no-ff` MERGE, never a rebase: the lane's own
  commits stay untouched (their shas do not change), the sealed files (`agents/**`) are
  path-disjoint from the external commits they merge with (measured 2026-12-04: `git diff
  --name-only HEAD...origin/latest` touches NO `agents/` path — 26 external commits, 23 at
  the attestation capture), and the giter re-runs `sha256sum -c
  agents/.prompt-artifacts.sha256` on the MERGE COMMIT as a post-merge sanity check (217
  rows, 0 FAILED) before the lane is called landed.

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
