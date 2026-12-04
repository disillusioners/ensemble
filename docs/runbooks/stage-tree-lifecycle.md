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
hands over; the ceremony lane closes (ownership transfer via the tree's claim row).
Standing footprint between releases is still 0.

---

## 1. RULE

A release stage worktree is the builder's scratch, not a residue.

It is created by the release lane, read by staged verification, read once more by the
ceremony's S1 pre-flight, then CLOSED by the ceremony lane after a successful promote.

The staged payload in `releases/<v>/` is the deliverable. The tree is not.

---

## 2. WHAT B DOES / DOES NOT DO

**B stops growth, it does not reclaim.**

B stops the next ~1.5 GiB per release from becoming permanent residue
(standing footprint between releases -> 0).

B does NOT reclaim the mass already resident. At 2026-12-03, 12 stage trees held
**18.00 GiB** (10 clean + tip-reachable = 15.04 GiB; 5 born that day); under the
worktree-reclaim skill's own rules (48h-cold / census-row / dirty-archive-first) only
**~1 of the 12** was removable that day.

Landing this rule does NOT empty the disk. The standing backlog is a separate reclaim
question (one writer per path, on the Emperor's green).

---

## 3. THE STAGE-TREE CLOSE GATE

**Refuse by default.** Evaluate per tree, immediately before the verbs. ALL must hold.

### S1 DONE-PURPOSE
The release this tree built is finished with it: the promote for `<v>` COMPLETED
successfully. Read-only evidence: the upgrade journal's current release == `<v>`, or
`release_info` shows `<v>` live. Nothing after the promote reads the tree.


### S2 OURS + ATTRIBUTED
This lane created the tree, OR the tree's `wt.claim.<slug>` row names this lane's
release `<v>` (ownership transfer); AND the tree is attributed to a release by
ONE of:

- **S2a MANIFEST-MATCH (preferred)** — the tree's binary sidecar `artifact_sha256`
  equals `releases/<v>/manifest.json`'s `binary_sha256`. Record
  `attribution=manifest-match`.
- **S2b CONSTRUCTION-PROOF** (used when the release manifest was EVICTED by the
  retention sweep — measured: 11 of the 12 standing trees) — ALL must hold: the
  tree's detached HEAD equals the tag's peeled commit
  (`git -C <path> rev-parse HEAD` == `git rev-parse <tag>^{commit}`), the
  sidecar's `git_head` equals that same commit, the sidecar's `git_dirty` is
  `false`, and the sidecar's `artifact_sha256` equals
  `sha256(<path>/dist/ensemble-prod)`. Record
  `attribution=tag+sidecar-self-consistent; manifest=evicted`.
  (iii) is BUILD-TIME state — present-tense cleanliness is S5's job, never S2's.
- **S2c NONE OF THE ABOVE — REFUSE:** `wt-stage-refuse: path=<path> guard=S2
  reason=unverifiable`. An unverifiable tree is NEVER treated as verified, and a
  tree is NEVER attributed by its path/name (a stage tree's name can lie about
  its content — the 2026-10-21 v0.26.3-in-`wt-stage-v0262` precedent).

Additional rules for S2:

- The FE sidecar sha is NOT a discriminator (measured: 3 distinct values across
  the 12 trees; one value spans two versions) — record it in the receipt, never
  use it to decide attribution. The BE `artifact_sha256` (or the construction
  proof) is the only key.
- A tree that fails S2c stays registered and is reported — a separate close
  path is a ruling, not a silent workaround.

### S3 UNPROTECTED
Its realpath (`realpath <path>`, no trailing slash) is none of:

- the canonical checkout;
- a `-base` tree;
- `ensemble-src-wt-scripts-pin`;
- any tree holding `latest`;
- any tree whose `git worktree list --porcelain` entry carries `locked`.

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

Survives elsewhere: `manifest.source_commit`, `manifest.binary_sha256`, the FE manifest sha.

Exists nowhere else: `git_dirty`, `build_at`, `build_tool`, and the `rollback_safe` SOURCE.

The same loss was recorded for v0.25.2 — `.agents/tester/PACKS.md:2970` ("build-provenance
sidecars destroyed with staging worktree").

So read them into the receipt FIRST:

- `<path>/dist/ensemble-prod.build-provenance.json`;
- `<path>/frontend/dist/frontend/browser/index.html.build-provenance.json`;
- the stage receipt's `source=` (rollback_safe source).

---

## 5. VERBS

Only when S1-S5 pass, in this order:

1. `git worktree remove <path>` WITHOUT `--force` (if git itself refuses, that is a
   refusal — report it);
2. delete this lane's `wt.claim.<slug>` / `wt.active.<branch>.<task-id>` rows (one key per
   call, read-back `{}`);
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

---

## 7. ATTRIBUTION IS BY SHA, NEVER BY PATH

A stage tree's name can lie about its content (2026-10-21: the v0.26.3 sidecars were found
in a stale-named `wt-stage-v0262`; attribution was by `artifact_sha256 ==
manifest.binary_sha256`, not path —
`.agents/tester/LESSONS/2026-10-21-v0263-doc-fix-release-lessons.md:19`).

Before closing, verify the tree's `artifact_sha256` against `releases/<v>/manifest.json`'s
`binary_sha256`. If they differ, this tree does NOT hold `<v>`'s build -> refuse
(guard=S2, reason=attribution-mismatch).

---

## 8. RESTART-SAFETY

The promote pipeline runs after the arming lane's turn and may restart the daemon — the
close must be idempotent and re-derivable: on any later turn, if `<v>` is live and the stage
tree for `<v>` is still registered, close it then. A tree that is already closed must not be
re-closed (registry re-read first).

---

## 9. OPEN RULINGS (the Emperor's)

(i) The earlier close point — this requires rewriting the S1 skills to a release-dir 3-way,
or moving the sidecar home into `releases/<v>/`.

(ii) The S1 skills' scoping note ("kept until the ceremony COMPLETES; the ceremony lane
closes it after a successful promote") — a DB skill edit, deliberately NOT in this lane.

---

## REFERENCES

- `scripts/upgrade/stage.sh` — G3 excludes the FE provenance sidecar from the payload;
  `_provenance_write` (`scripts/upgrade/lib.sh`) emits `git_head`, `git_dirty`, `build_at`,
  `build_tool`, `artifact_sha256`.
- DB skill `staged-release artifact-integrity verification (S1 read-only lane)`,
  id `7ebf4c16-dafd-464a-a940-1f07e1aa6c4b` — §2 "both sidecars live in the WORKTREE".
- DB skill `staged-release-artifact-verification`,
  id `a6464ff2-d255-4630-8a22-a639399e6c8d`.
- `.agents/shared/planning/aegis-security-family/phase6-plan.md:256` — P6-R6: the staging
  worktree is the ONLY sidecar location.
- `.agents/tester/PACKS.md:2970` — v0.25.2 sidecar loss.
- `.agents/tester/LESSONS/2026-10-21-v0263-doc-fix-release-lessons.md:19` — attribute
  sidecars by content, never by path.
