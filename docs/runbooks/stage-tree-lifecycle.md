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

At 2026-12-04 the class is CONTENT-DEFINED (§3), so the census is larger than the glob:
**15 trees, 22.5 GiB standalone** (`du -sh` per tree: ~1.6 GiB each, except the two dirty
trees `ensemble-src-wt-stage-v03137` and `ensemble-src-wt-stage-v0342-rider`, which `du -sh`
prints as 1.5G). The `sfw-*` equivalents are the glob's blind spot: each is registered,
detached at a release tag, clean and sidecar-bearing — and each holds a release payload
that retention already evicted, so its binaries and FE sidecar exist ONLY inside the tree.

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

The 2026-12-04 census of that class is the glob `ensemble-src-wt-stage-*` (12 trees) plus
the measured equivalents `ensemble-src-wt-sfw-stage` (tag v0.32.2),
`ensemble-src-wt-sfw-stage2` (tag v0.32.4) and `ensemble-src-wt-sfw-gate` (tag v0.32.3) —
15 trees. The census is a SNAPSHOT of the class, not the rule: a tree that satisfies
(a)+(b) is IN the class whatever it is called, and a tree that satisfies neither is OUT of
it whatever it is called. The bare glob is NOT the class — it missed the `sfw-*`
equivalents, every other guard leg of which passes for them (see §9 for the third
equivalent, measured into the class this round).

### S1 DONE-PURPOSE
The release this tree built is finished with it: the promote for `<v>` COMPLETED
successfully. Read-only evidence: the upgrade journal's current release == `<v>`, or
`release_info` shows `<v>` live. Nothing after the promote reads the tree.


### S2 OURS + ATTRIBUTED
S2 has two halves — OWNERSHIP (may this lane close the tree?) and ATTRIBUTION (which release
is it?). BOTH must hold.

**OWNERSHIP — either leg stands alone:**

- **S2-O1 CREATION RECEIPT** — this lane created the tree. The creation receipt stands on
  its own: no claim row is needed, and a tree whose creation receipt establishes ownership
  STAYS VERIFIABLE. (Measured: the 12 standing glob trees carry NO `wt.claim.*` row and
  are attributed through this leg plus the construction proof — they must not become
  unverifiable.)
- **S2-O2 CLAIM ROW (ownership transfer)** — the tree's `wt.claim.<slug>` row names this
  lane's release `<v>`. The claim row MUST carry `release=<v>` and `tag=<tag>` (in
  addition to `path`, `slug`, `branch`, `state`) — S2-O2 reads exactly those two fields.
  The release lane writes/refreshes that claim row when it CREATES the stage tree, BEFORE
  `stage.sh` runs.

If NEITHER leg establishes ownership, fail CLOSED with:

```text
wt-stage-refuse: path=<path> guard=S2 reason=no-claim-row
```

Ownership is NEVER attributed by tree name.

Two measured facts make that clause a definition rather than a live check (2026-12-04):
no live stage tree currently carries a `wt.claim.*` row — the KV read is PARTITION-SCOPED,
so a row written in another partition is not visible to this lane's read — and no live row
schema carries a `release`/`tag` field at all. Hence the field contract above.

**ATTRIBUTION — the tree is attributed to a release `<v>` by ONE of:**

- **S2a MANIFEST-MATCH (preferred)** — the tree's binary sidecar `artifact_sha256`
  equals `/home/nea/agents-ensemble/releases/<v>/manifest.json`'s `binary_sha256`. Record
  `attribution=manifest-match`. PREFER S2a whenever a manifest survives (measured: 4
  survive — v0.31.44, v0.31.67, v0.32.10, v0.32.15; the live check on v0.32.15 matches
  that tree's sidecar exactly).
- **S2b CONSTRUCTION-PROOF** (used when the release manifest was EVICTED by the
  retention sweep — measured: 11 of the 12 standing glob trees) — ALL must hold: the
  tree's detached HEAD equals the tag's peeled commit
  (`git -C <path> rev-parse HEAD` == `git rev-parse <tag>^{commit}`), the
  sidecar's `git_head` equals that same commit, the sidecar's `git_dirty` is
  `false`, and the sidecar's `artifact_sha256` equals
  `sha256(<path>/dist/ensemble-prod)`. Record
  `attribution=tag+sidecar-self-consistent; manifest=evicted`.
  `<tag>` is the RELEASE'S OWN tag — the tag `<v>` was published under. NEVER a tag
  inferred from the tree's NAME.
  **S2b proves COMMIT-CONSISTENCY, NOT BUILD-IDENTITY.** A rebuild from the same tag
  yields a different binary with the same `git_head`; S2b cannot tell that build from the
  promoted one. The manifest's `binary_sha256` is the only build-identity check in this
  ladder — which is why S2a is preferred whenever a manifest survives.
  (the third condition — `git_dirty=false` — is BUILD-TIME state: present-tense
  cleanliness is S5's job, never S2's.)
- **S2c NONE OF THE ABOVE — REFUSED-UNPROVEN:** `wt-stage-refuse: path=<path> guard=S2
  reason=refused-unproven`. An unverifiable tree is NEVER treated as verified, and a
  tree is NEVER attributed by its path/name (a stage tree's name can lie about
  its content — the 2026-10-21 v0.26.3-in-`wt-stage-v0262` precedent). `refused-unproven`
  is DISTINCT from the attestation capture's `manifest-evicted`: an evicted manifest is a
  known provenance state (S2b), a refused-unproven tree is not.

Additional rules for S2:

- The FE sidecar sha is NOT a discriminator (measured: 3 distinct values across
  the 15 class trees; one value — `77586ecd…` — spans six trees and five release
  tags) — record it in the receipt, never use it to decide attribution. The BE
  `artifact_sha256` (or the construction proof) is the only key.
- A tree that fails S2c stays registered and is reported — a separate close
  path is a ruling, not a silent workaround.

### S3 UNPROTECTED
The subject of this gate is a release stage tree — the CONTENT-DEFINED class of §3
(detached at a release tag AND carrying build-provenance sidecars; the glob
`ensemble-src-wt-stage-*` plus the measured equivalents `ensemble-src-wt-sfw-stage`,
`ensemble-src-wt-sfw-stage2`, `ensemble-src-wt-sfw-gate`), never the bare glob alone.

Its realpath (`realpath <path>`, no trailing slash) is none of:

- the canonical checkout;
- a `-base` tree (basename `*-base`, `*-base2`, `*-base-<sha>`, `*l3base`);
- `ensemble-src-wt-scripts-pin`;
- any tree holding `latest`;
- any tree whose `git worktree list --porcelain` entry carries `locked`.

**Scope limit of the `-base` list.** It matches THOSE FOUR BASENAME PATTERNS and nothing
else (measured 2026-12-04: 9 registered trees match — 6 × `*-base`, 1 × `*-base2`,
1 × `*-base-<sha>` (`ensemble-src-wt-gate-base-ed8ab508c`), 1 × `*l3base`
(`ensemble-src-wt-gate61-l3base`)). It is a NAME-shaped exclusion list, not a class
definition: a base tree whose basename carries the marker in another shape is NOT
protected by this leg, and a tree whose basename matches is protected by THIS leg only.
The stage-tree class itself is never name-defined — see the content-defined class in §3.

**The `locked` leg protects NOTHING today.** Measured 2026-12-04: the registry-wide
`locked` count is **0** (111 registered worktrees, zero `locked` entries in
`git worktree list --porcelain`). Keep the leg — it is cheap and future-proof — but read
it as a future guard, NOT as a guard that is contributing today. A tree with `locked` set
would be refused by this leg; no live tree currently is.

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
across all 15 class trees; the FE sidecar carries the same seven). There is **NO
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
| `fe_sha256` | the FE sidecar's `artifact_sha256` — a RECORD, never a discriminator (3 distinct values across the 15 class trees; one value spans six trees and five release tags) |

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
wt-stage-close: path=<path> version=<v> tag=<tag> tip=<sha8> git_head=<40hex> git_dirty=<true|false> build_at=<ISO-Z> build_tool=<tool> binary_sha256=<sha> fe_sha256=<sha> rb_source=<source> rc=<rc of git worktree remove>
registry: before=<N> after=<M>
```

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
`/home/nea/ensemble-src` has NO `releases/` directory at all (measured 2026-12-04). Only 4
manifests survive the retention sweep — v0.31.44, v0.31.67, v0.32.10, v0.32.15 (plus the
`current` symlink -> v0.32.15). When no manifest survives there is NO manifest check to
run here and S2b is the only ladder (§S2): the manifest path is not a fallback to a file
that does not exist.

---

## 8. RESTART-SAFETY

The promote pipeline runs after the arming lane's turn and may restart the daemon — the
close must be idempotent and re-derivable: the trigger and the re-derivation are stated in
§5, and they hold across the restart. On any later turn, if `<v>` is live and the stage
tree for `<v>` is still registered, close it then. A tree that is already closed must not be
re-closed (registry re-read first).

---

## 9. OPEN RULINGS (the Emperor's)

All FOUR rulings are carried here with their dispositions. None of them is closed by this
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

**(iv) The two dirty trees must be LANDED or ARCHIVED before any removal — OPEN, and a
hard precondition.** Both are class trees and both are dirty, so S5 refuses them today:

- `ensemble-src-wt-stage-v03137` — untracked
  `.agents/tester/RESULTS/sonic-two-defect-lanes-20261122-results.md`;
- `ensemble-src-wt-stage-v0342-rider` — a modified
  `.agents/shared/planning/agentic-bridge-repin/decisions.md` whose own `## 6.` section
  (post-incident resolution, 2026-11-23) is absent from HEAD. That section records that
  **v0.31.40 stays staged-unpromoted and MUST NOT be promoted**.

Both must be LANDED (committed into the tree's branch) or ARCHIVED (copied out) before any
removal. `--force` would destroy them: it is prohibited, and it is the only thing that
would let either tree go without its evidence landing first.

**ALSO STILL OPEN (carried from this runbook's earlier text — the S1 skills' scoping
note).** The skills' note ("kept until the ceremony COMPLETES; the ceremony lane closes it
after a successful promote") still reads pre-lane. Fixing it is a DB skill edit, and this
lane edits no DB skill.

**MEASURED GAP (not a ruling) — the prompts' enumeration is one tree short.**
`agents/giter/workflow.md` and `agents/sonic-developer/workflow.md` carry the same
content-defined class, but their parenthetical enumeration names only
`ensemble-src-wt-sfw-stage` and `ensemble-src-wt-sfw-stage2`. This round measured a THIRD
same-class tree — `ensemble-src-wt-sfw-gate` (tag v0.32.3, HEAD 7f165db8e3b6, detached,
BE+FE sidecars present, `git_dirty=false`, `artifact_sha256` re-hashes correctly, clean,
~1.6 GiB standalone). Its v0.32.3 payload was retention-evicted, so its binaries and FE
sidecar exist ONLY inside that tree — exactly like the other two. It satisfies the same
predicate the prompts use, so the prompts' enumeration must gain it. The prompt lane owns
that edit; this lane does not touch the prompts.

---

## REFERENCES

- `scripts/upgrade/stage.sh` — G3 excludes the FE provenance sidecar from the payload;
  `_provenance_write` (`scripts/upgrade/lib.sh`) emits `git_head`, `git_dirty`, `build_at`,
  `build_tool`, `artifact_sha256`.
- `/home/nea/agents-ensemble/releases/<v>/manifest.json` — the LIVE-INSTALL manifest path
  (§7). 4 survive: v0.31.44, v0.31.67, v0.32.10, v0.32.15. The canonical checkout has NO
  `releases/` directory.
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
