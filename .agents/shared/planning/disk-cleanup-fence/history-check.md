# History check — the weekly disk-sweep ceremony envelope

**TREE.** The plan home is `.agents/shared/planning/disk-cleanup-fence/` on `origin/latest`. The
fence lives on `refs/heads/feature/disk-cleanup-skills`. **No merge commit exists yet** — every
sha in this directory that names a commit is a **branch tip**, labelled as such (`decisions.md`
D4).

> **2026-12-04 — LANDED. THE TREE LINE ABOVE IS HISTORICAL ON ONE POINT.** The merge commit now
> exists: `8406f49474b73a7ae030fd81eb1a0a24aa45e0e4` on `origin/latest`. The branch-tip
> labelling rule (D4) is unchanged and still governs a cite for a sha that does not exist yet —
> but the sha this lane cites now exists, so the durable cite is the merge commit, not a branch
> tip. See `FINALIZE-RUNBOOK.md`.

**QUESTION THIS PAGE ANSWERS:** was the envelope's shape (degraded-until-finalize, count-free,
branch-tip-labelled, two-receipt citation) a choice, or an accident of sequence? And **what must
a reader verify before trusting any page in this directory?**

---

## H1 — The lane's history in one line each

- **2026-12-01 — the incident that created the fence.** A disk sweep deleted `/tmp/wt-base-c2`, a
  **registered, dirty** worktree, because the class rule `base-extract-clone` carried **no
  git-worktree-registration membership check**. Three uncommitted tester RESULTS edits were
  unrecoverable (no commits lost). The lesson recorded by the sibling lane: *a destructive rule
  enforced only in prose is not a rule* — the refusal has to live in **code**.
- **2026-12-01 — the fence's first version** (`127af7fc4`). Read-only by construction, fail-closed,
  with the membership check. It had **no** discovery-independent guard and a default depth of 3.
- **2026-12-01 → 2026-12-02 — the false clear.** An **earlier** fence version **FALSE-CLEARED a
  standalone clone that discovery had missed** — `FENCE_OK` for the clone and for a file inside
  it, **exit 0**, "cleanup may proceed" on a path that should never have been swept
  (`investigation.md` §2).
- **2026-12-02 — the guard and the depth** (`cbe2304dc`). The D1 discovery-independent walk-up is
  added; the default depth moves **3 → 4** because depth 3 misses 19 registered worktrees
  including 7 main checkouts; and the census KV bracket is **regressed** to the malformed form.
- **2026-12-02 — the final-gate revision** (`a21c6e2b0`). The walk-up widens to a `.git` **ENTRY**
  (so a linked worktree's interior is covered), the census extraction is **rewritten** with the
  correct bracket and **pinned** by a test, an ancestor refusal is added, and the receipt gains a
  candidate-set digest and a timestamp.
- **The gate came back NEEDS-REVISION**, so **the fence blob WILL MOVE**. Hence the envelope
  ships **DEGRADED-UNTIL-FINALIZE** with `MERGE_SHA` and `EXPECTED_BLOB_SHA256` as **unresolved
  placeholders** (`README.md` §1; `decisions.md` D6).

**VERDICT: the shape was a choice, and each choice answers a named failure.** The degraded
interim is the answer to *a placeholder that was treated as a value*. The count-free rule is the
answer to *a human-written count that was stale by the time it was read*. The branch-tip label is
the answer to *a cite for a sha that does not exist yet*. The two-receipt citation policy is the
answer to *a digest in a message about bytes the message does not carry*. None of them is a
process artefact.

---

## H2 — THE COUNT-FREE LESSON, and what it cost to learn

**The lesson, in the order it happened.**

A reviewer's list of **seven** bad figures was handed to this lane. The obvious response was to
remove those seven figures. The response that was actually right was to **CENSUS the artifact**:
walk the whole message, find **every** numeral and **every spelled-out number word**, and
classify each one as **configuration**, **citation**, or **expectation**.

**The result: the seven became TWENTY-THREE edit sites.** Sixteen more figures were in the
artifact than the reviewer had named — and the figures **nobody remembered** were **exactly the
ones that would have stayed**.

**Why.** A named list is a sample, not a census. Whoever wrote the reviewer's list was reasoning
about the figures they had **noticed**, which is a set defined by their own attention. The figures
that would have survived removal are the ones that never got noticed — and a figure that nobody
noticed is exactly the figure that is wrong.

**The two rules that came out of it, and they are the house rules now:**

1. **Always CENSUS the artifact.** Never edit from a list. The list is a lead; the census is the
   evidence. (The sibling lane uses the same word for the same thing: *"Anchors in this brief are
   LEADS, not truth — re-grep every anchor at use time."*)
2. **Never remove a named list.** When a reviewer names figures, the named list **stays visible**
   next to the correction — it is not quietly deleted, and the correction is not folded into it.
   The house precedent is the sibling lane's, stated in its own words: *"Where a ruling corrects
   an earlier instruction, the correction is recorded here and the earlier wording is quoted — not
   edited out — so the wrong instruction stays visible next to the right one (the house precedent:
   a wrong claim is corrected by a third statement beside it, never by deleting it)."*

**What the classification bought.** Each of the twenty-three sites landed in exactly one of three
buckets, and each bucket has a different remedy:

| Bucket | Remedy | Rule |
|---|---|---|
| **CONFIGURATION** | asserted from what the tool **printed**, never counted | the two roots and `--max-depth 4` are read from the fence's own `# flags:` line (`decisions.md` D2) |
| **CITATION** | a named sha, a named digest, or a named verdict — **each with its kind stated** | the durable-cite convention (`decisions.md` D3, D4) |
| **EXPECTATION** | **removed** — a human-written expectation is a hazard | the count-free rule (`decisions.md` D2) |

**The residues stayed visible, and that is the point.** The frozen base's digest
(`9f3d8596…`) is a **CITATION** of the operator's own message and stays. The two historical job
ids in the frozen head are **CITATION**s of the operator's prose and stay, recorded, not purged
(`decisions.md` D5). The ceremony row id `34464b40-…` is a **CITATION** of the ceremony's
**subject** and stays. What went is every **EXPECTATION** — every literal count that a human
wrote down and a run was supposed to confirm.

---

## H3 — THE DISCIPLINE, now the house rule: **"a fabricated rule would be worse than an absent one"**

**The rule.** **Refuse to invent a rule you were never given.** And **report your own FALSE
POSITIVES instead of banking them.**

**What it costs to get wrong.** A rule that was never given, written down confidently, becomes
the next agent's constraint — and it will be obeyed, because it is written down and it sounds
like a rule. A rule that is *absent* is visible as an absence: someone can ask for it, and the
absence gets filled deliberately. A rule that is *fabricated* is invisible as a problem, because
it reads exactly like a rule. **A fabricated rule is therefore strictly worse than an absent
one** — it converts "we did not decide this" into "we decided this", with no trace of the
switch.

**How this lane applied it, concretely.** Two claims carried into this lane did not survive
re-measurement, and both were **recorded as CORRECTIONS with their evidence** rather than
smoothed over or quietly dropped (`investigation.md` §6):

1. The census bracket was said to be "carried over byte-identically from the earlier commit".
   **Measured, it is the opposite**: `127af7fc4:720` carries the **correct** `[^[:space:,}]` and
   `cbe2304dc:821` carries the **malformed** `[^[:space],}]`. The malformed form was **introduced**
   by `cbe2304dc`.
2. The census bracket was said to be **UNTESTED**. **Measured, that is true of `cbe2304dc` and
   false of the tip**: at `a21c6e2b0` the extraction is rewritten with the correct bracket and
   `test_m2_kv_census_form_yields_paths` pins the KV form.

**Note what did NOT change, and why the corrections are still safe to act on.** The *consequence*
of the defect (fail-closed — zero paths, exit 3, a false refusal and never a false clear) and the
*operational rule* (the census must be JSON-quoted) are unchanged by the provenance correction.
**A corrected provenance is not a licence to relax a rule.** The envelope binds a blob at a merge
commit that **does not exist yet**, so it may carry either form of the extraction; the envelope
therefore treats the census as **JSON-only** and depends on neither.

**Reporting a false positive is a deliverable, not an embarrassment.** The false positives in this
lane were found by **re-measuring** the claims rather than by being handed them, and each one is
now in the artifact with its evidence — a reader can check the correction against the same
commands that produced it.

---

## H4 — What a reader MUST verify before trusting this page

The page is a **plan home**: it records reasoning and cites. It is not a receipt, and it does not
prove the ceremony ran. Before trusting any of it, verify:

1. **That the merge commit exists at all.** Until the finalize lands, `MERGE_SHA` is a
   **placeholder** and L1 **cannot pass** — the envelope is DEGRADED by design
   (`README.md` §1; `decisions.md` D6). If a reader finds a *bound-looking* envelope before the
   finalize, that is a defect, not an improvement.
2. **That the blob digest is re-derived at the merge sha**, not carried forward from any
   historical measurement (`investigation.md` §1.1; `decisions.md` D3). The tip's
   `01a50e77…` and the superseded `51bc5ac8…` are **historical measurements**; neither may be
   pasted into the envelope.
3. **That every sha in this directory is labelled with its kind.** A sha labelled "merge commit"
   that is actually a branch tip is the defect the branch-tip rule exists to prevent
   (`decisions.md` D4). This applies to this page, not only to the envelope.
4. **That the counts in any receipt are RUN-REPORTED and related, not human-written**
   (`decisions.md` D2). A receipt carrying a literal expected count is a receipt to distrust
   regardless of whether the number happens to be right.
5. **That the POPULATION and DIVERGENCE CHECK legs are present** in the envelope and were actually
   run. They are the legs that close the fence's discovery-bounded gap; an envelope without them
   inherits the false clear (`investigation.md` §4; `decisions.md` D1).
6. **That the census handed to the fence is JSON-quoted.** A non-JSON census at a blob that still
   carries the malformed bracket yields zero paths and a refusal — fail-closed, but a lost run
   (`investigation.md` §6).
7. **That the `--max-depth 4` assertion is read from `# flags:`** rather than trusted, because the
   committed default already moved once inside one session (`investigation.md` §5).
8. **That the engineering facts are still where this directory says they are.** The fence blob, the
   NEEDS-REVISION verdict, the merge order and the composed cite live in
   `.agents/shared/planning/disk-safety/` — **not here**. If that directory has moved or
   superseded them, this directory's cites are stale and must be re-derived, not inherited.
9. **That this page's own claims still measure.** Every commit sha, line number and digest here
   was read from the repository at the time of writing. Line numbers are cited at the commit
   named; **an anchor that has drifted is a lead, not a truth**, and the house rule is to re-grep
   every anchor at use time.

---

## H5 — Rulings that look like defects here, and are not

- **The envelope is DEGRADED-UNTIL-FINALIZE.** That is the designed state of a lane that has been
  built and not yet bound (`decisions.md` D6), not a defect and not a reason to paste a digest.
- **The fence's refusal set is bounded by its discovery.** That is a **disclosure**, made twice in
  the fence's own header, and it is exactly what L3 and L4 exist to close (`investigation.md` §4).
  It is not a defect to be fixed inside the fence.
- **The two historical job ids in the frozen head.** **Recorded, not purged** (`decisions.md` D5).
  Rewriting the operator's words to purge an id would break the frozen-preservation contract for
  a worse outcome — and rewriting the head is a separate authorised job, and the operator's to
  call.
- **A cited blob that has moved.** Expected. The blob **will** move until the finalize; that is
  why the digest is a placeholder and not a literal.
