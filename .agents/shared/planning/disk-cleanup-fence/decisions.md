# Decisions — the weekly disk-sweep ceremony envelope

**Companion to `README.md`, `investigation.md` and `history-check.md` (same directory).** Each
ruling below names the reasoning it settles on and the consequence it binds. Nothing here is a
silent pick.

**CITE DISCIPLINE.** This directory owns the **envelope's own rulings**. It does **not** own the
fence's engineering facts: the fence blob, the NEEDS-REVISION verdict, the merge order and the
composed cite live in `.agents/shared/planning/disk-safety/` and are **cited from there**, never
re-derived. Where a ruling here EXTENDS a sibling ruling, the sibling is named and the extension
is marked.

**NO MERGE COMMIT EXISTS YET.** Until the finalize lands, the merge sha does not exist, and every
cite that needs one names the **branch tip**, **labelled as a branch tip** (D4).

> **2026-12-04 — LANDED. THIS PARAGRAPH IS NOW HISTORICAL.** The merge commit **does** exist:
> `8406f49474b73a7ae030fd81eb1a0a24aa45e0e4` (parents `c23c28ca6ab55d7ad45f1862d1f468314eff5c6c`
> + `82c00c38c702efa2177dc0b35609279b0334b119`), on `origin/latest`'s first-parent chain. The
> finalize has bound `MERGE_SHA` and `EXPECTED_BLOB_SHA256` from that commit on 2026-12-04. The
> paragraph above is the **pre-bind ruling** and is retained verbatim — not deleted — because the
> branch-tip label was the correct cite *while the merge did not exist*, and deleting it would
> teach the next reader that a branch tip may be quietly re-labelled as a merge after the fact.
> See `FINALIZE-RUNBOOK.md` §1 for the merge-selection tie-break and §5 for what still carries a
> placeholder token.

---

## D1 — THE FIVE BOUND LEGS, and the scope ruling: **THE SHIPPED SET**

**Ruling.** The envelope binds **exactly five legs**, and it binds the set that **SHIPPED AND
RAN** — not an aspirational superset.

| Leg | What it binds | How it is checked |
|---|---|---|
| **L1 — COMMIT** | `MERGE_SHA` — the merge commit on `origin/latest` that carries the fence | `git -C /home/nea/ensemble-src cat-file -t <MERGE_SHA>` must print `commit`; `git -C /home/nea/ensemble-src cat-file -e <MERGE_SHA>:scripts/maintenance/disk_sweep_fence.sh` must exit 0 |
| **L2 — BYTES** | `EXPECTED_BLOB_SHA256` — the fence blob's sha256 **at that commit** | the fence's own envelope-integrity pre-check compares the running bytes against the pinned digest |
| **L3 — POPULATION** | the operator's **INDEPENDENT ENUMERATION** of registered worktrees, enumerated **independently of the fence's discovery** | the enumerated set is compared against the fence's own view |
| **L4 — DIVERGENCE CHECK** | agreement between two independent implementations | if the start-check says a path is a registered member and the fence says `FENCE_OK` ⇒ **DIVERGENCE ⇒ HARD STOP** |
| **L5 — BOUND** | the run's own counts, related to each other | see D2 |

**The scope ruling: THE SHIPPED SET.** "THE SHIPPED SET" is the fence that **actually shipped and
was actually run** — not an aspirational superset, not a fence that exists only in a design note.
The sibling lane's D6 (`disk-safety/decisions.md`) is the same ruling for the executor-family
census: the family list enumerates **what SHIPS**, and the gate asks "does it ship at commit X",
never "is it invoked" — because "is it invoked" is not a stable property of a file. The envelope
adopts that ruling unchanged for its own scope.

**Reasoning.** An envelope that binds more legs than the ceremony actually exercises is an
envelope that will report DEGRADED for a reason nobody can name. An envelope that binds fewer is
an envelope that will report OK on a run that did not close the thing it was built to close. The
shipped set is the only set that is simultaneously **true of the run** and **checkable from the
run**.

**L3 and L4 are load-bearing and may NEVER be dropped.** The fence's refusal set is **bounded by
its discovery** (`investigation.md` §4) — its own header says so, twice. A worktree of a repo the
fence never discovered cannot be matched against that repo's registry, so **completeness is the
operator's**, and the operator's independent enumeration is what closes the gap. The divergence
check is the complement: **two implementations disagreeing is the signal; one implementation
agreeing with itself is not evidence.** A lane whose only witness is the fence has no witness.

**Consequence.** The envelope carries five legs and names them. A reader who wants to know why
there is no sixth leg gets this ruling, not a guess. **L1 and L2 are the two that are currently
UNBOUND** (`README.md` §1) — and they are unbound for a reason recorded in D4 and D6.

---

## D2 — THE COUNT-FREE RULE

**Ruling.** **Expected counts are READ FROM THE RUN AND RECORDED. A count written by a human is a
hazard.** There are exactly **two permitted forms**, and no third.

**Form (a) — a value the run itself reports, which the receipt records.**

- pytest's **collected / passed / skipped** triple, **exactly as printed on the merged tree**.
- the fence's own printed counters: **`# candidates=`**, **`# refused=`**, **`# fence_ok=`**,
  **`# repos=`**.

**Form (b) — a bound RELATION between printed values.**

- **`# refused=` == `# candidates=`**
- **`# candidates=` == the number of paths supplied**
- **the POPULATION set digests are equal**

**NEVER a literal expected count written by a human.** No "the sweep must find 105 candidates", no
"the pack must be 83 nodes", no "expect 20 jobs" pasted into the envelope or the receipt.

**The one exception, and it is not a count.** Configuration the invocation **must carry** — the
two roots, and `--max-depth 4` — is asserted **from the printed `# flags:` line**, not counted.
`# flags:` records what was actually consulted, so "the invocation carried `--max-depth 4`" is
**observable** rather than asserted. This is configuration, not a count, and the distinction is
the whole point: a configuration is a thing you set and can read back; a count is a thing you
**expect** and must verify.

**Reasoning.** This EXTENDS the sibling lane's D7 (`disk-safety/decisions.md`), which ruled that
the envelope's BOUND check is **RELATIONAL, never literal-count-based**: "any literal count is
stale by the time it is read… counts are HISTORICAL, COMMIT-ANCHORED facts only; a present-state
count is not a fact." The relational form cannot drift, because N, P, F and S come from **one
invocation** and must agree with each other.

**And the operational reason is sharper here: the commit default depth moved from 3 to 4 inside
one session** (`investigation.md` §5). A "just use the default" instruction is not a stable
instruction when the default itself is not stable. The same is true of every count: a literal
count is a snapshot of a tree that has already moved by the time it is read.

**Consequence.** The envelope asserts **relations** and **printed values**, and the receipt
records the values the run produced. A reviewer who wants to check the envelope does **not** look
for a number to match; they re-run the thing and check that the relation holds. The
**skip reasons** are enumerated, and **no deselection** is permitted — a skip is a stated fact,
not a gap, and a `-k` / `-m` that silently shrinks N is a failure of the leg, not a convenience.

---

## D3 — THE CITATION POLICY

**Ruling.**

1. **Nothing pins a digest of bytes the envelope does not itself carry.**
2. **Nothing carries a current-or-superseded artifact digest.**
3. **The envelope RUNS THE FENCE — the fence is the ONLY artifact it pins bytes for.**
4. **The merge GATE is a lane artifact whose VERDICT the merge receipt cites: cite its RECEIPT (the
   recorded verdict at a named sha), NEVER its digest.**

**Two permitted shapes — the choice belongs to the lane:**

- **(a)** the envelope carries the gate **verbatim**, and the digest is **DERIVED FROM THE
  EMBEDDED BYTES AT RUN TIME** — never a literal pasted into the message;
- **(b)** the envelope carries **only** the fence, and the gate **belongs to the merge receipt**.

**Reasoning.** A digest in a message is a promise about bytes the message does not contain. If
the message does not carry the bytes, the digest is a claim about something else — about a file
somewhere, at some time, that the message's reader must go and find. That is a **cite that
resolves only while a file still exists**, in a lane whose entire failure mode is a false clear.
The envelope runs the fence; it therefore pins the fence's bytes, and nothing else's.

The merge GATE is a different kind of thing: it is a **lane artifact whose value is its VERDICT**,
not its bytes. The merge receipt is where a gate's verdict belongs — a recorded verdict at a
named sha. A digest of the gate would pin bytes whose value is not what anyone needs to check.

**Consequence.** The envelope carries the fence and the fence's digest-at-the-merge-sha (L2). If
the lane later wants the gate inside the envelope, it takes shape (a) — carry it **verbatim** and
**derive** the digest from the embedded bytes at run time — and never pastes a literal. Under
shape (b) the gate is simply absent from the envelope and present in the merge receipt. **Neither
shape permits a literal digest of a gate, and neither permits the current or superseded fence
blob to be pasted into the envelope** — those are historical measurements
(`investigation.md` §1.1), and an envelope that pins a superseded blob is an envelope that is
bound to the wrong bytes.

---

## D4 — THE BRANCH-TIP-VERSUS-MERGE RULE

**Ruling.** **A cite for a sha that does not exist yet is the same defect in a different costume.**
Until the merge lands, the cite is the **branch tip**, and it is **NAMED AS A BRANCH TIP** — it
**moves**, it is **not** a merge, and it is **not** a commit on `origin/latest`. When the merge
lands, the cite becomes the **MERGE COMMIT SHA ON `origin/latest`**, and the ceremony's receipt
and the merge receipt then speak about the **SAME BYTES**, because both carry the fence blob's
sha256.

**Reasoning.** This EXTENDS the sibling lane's D9 (`disk-safety/decisions.md`), whose durable-cite
convention already carries the timing caveat verbatim: *"the merge commit does not exist yet.
Until it does, cite the BRANCH TIP and say explicitly that it is a branch tip — a cite for a sha
that does not exist yet is the same defect in a different costume."* The envelope adopts it
because the envelope has the same problem and a sharper version of it: the envelope's L1 leg
**resolves a sha at run time**, so a placeholder sha is not a documentation wart — it is a leg
that cannot pass.

**The label is load-bearing, not pedantry.** A sha labelled "merge commit" that is actually a
branch tip teaches the reader that a branch tip may be called a merge commit. That is the exact
habit that makes the next artifact's cite worse.

**Consequence.** The envelope's `MERGE_SHA` field is a **placeholder that names its own kind**,
and the finalize's job is to replace it with a real merge commit sha on `origin/latest` — after
which the fence blob's digest is **re-derived at that commit** and re-verified against the tree.
Until then, L1 **cannot pass**, which is the fail-closed interim path (D6).

> **2026-12-04 — LANDED. THE "UNTIL THEN" IS OVER.** L1 **does now pass**. `MERGE_SHA` is bound
> to `8406f49474b73a7ae030fd81eb1a0a24aa45e0e4`, `EXPECTED_BLOB_SHA256` to
> `01a50e77e8e53b9e9d07d7a2d44c0cd466a31c17f1600e5685f59af5e47858a0` (70672 bytes), both derived
> at that same commit and re-verified against its tree. The consequence above stays as written
> because it is the rule that made the interim path fail-closed — and that rule still governs a
> value that does not resolve at run time. **A bound envelope is not a licence**: L1 passing is
> necessary, never sufficient. See `FINALIZE-RUNBOOK.md` §1 (tie-break), §3 (token scope),
> §5 (the 8 command-template slots that still carry the literal token).

---

## D5 — RULE (c) AS ADJUDICATED: the two historical job ids are **RECORDED, not purged**

**Ruling.** The operator's two historical job ids in the **frozen head** of the ceremony artifact
are **RECORDED**. They are **not** purged.

**Reasoning.** They are **pre-existing operator prose naming dispatch events**. **No envelope
mechanism depends on them** — nothing in L1–L5 reads them, resolves them, or gates on them. The
frozen head **describes both lanes in the operator's own words**, and the operator's words are the
base of the artifact: the base is captured **verbatim**
(sha256 `9f3d85966abc86e2a94524bbb79c835d8a86c1d8a816789daabd1e5937a39144`).

**Rewriting the operator's words to purge an id breaks the frozen-preservation contract for a
worse outcome.** The contract that matters here is *"the base is captured verbatim"* — a promise
about bytes. Editing the head to remove an id breaks that promise in exchange for removing a
thing that costs nothing. The two ids name dispatch events; dispatch events evaporate; the
headline prose is the operator's, and it stays.

**The contrast that makes the ruling legible.** The durable-cite convention says a **job id does
not belong in a cross-tree artifact** — that is a rule about **authoring a NEW cite**. It is not
a rule about **editing an existing frozen base** to purge a pre-existing mention. The two are
different operations and the ruling keeps them apart: the envelope **does not add** a job id
(`README.md` §2.4, and the ceremony's own **row id** is a subject, not a dispatch event — a
different thing entirely), and the envelope **does not remove** one that was there before it
arrived.

**If the HEAD should be rewritten, that is a separate authorised job and the operator's to
call.** It is not this lane's decision, it is not a documentation cleanup, and it is not a
consequence of rule (c).

---

## D6 — THE FAIL-CLOSED INTERIM PATH

**Ruling.** **An unresolved placeholder is NOT the pinned digest.** Therefore the **BYTES leg
(L2) cannot pass**, therefore the run is **DEGRADED** with **`actions_taken: none`**. **If the row
fires before the finalize, NOTHING DESTRUCTIVE HAPPENS — the sweep reports and stops.**

**The ONLY remedy for the bytes leg's stop is the finalize** — a real commit and a real digest at
that commit, re-verified against the tree. **Never a pasted digest and never a pasted count.**

**Reasoning.** The fence's own contract is asymmetric: a refusal is safe, a false clear is not.
The envelope inherits that contract at the **envelope** level, and its false-clear shape is
exactly the one this ruling closes: an envelope whose `EXPECTED_BLOB_SHA256` is a *placeholder
that was treated as a value* would pass L2 while proving nothing. So the placeholder is **not a
value**. It fails, loudly, in the safe direction, and the run reports DEGRADED and takes no
action.

The same argument kills the two tempting workarounds:

- **Pasting today's blob digest** would make the envelope *look* bound while the blob moves —
  the false clear, in envelope clothing, on a lane whose failure mode is precisely a false clear.
- **Pasting a count** would substitute a human-written expectation for a run-reported fact
  (D2) — and it would be a number that is stale the moment the gate re-runs.

**Consequence.** Until the finalize lands, the weekly row fires, the envelope reports DEGRADED,
`actions_taken` is `none`, and **nothing is deleted**. That is the designed behaviour of a
lane that has been built but not yet bound — not a defect, not a degraded mode to be worked
around, and not a reason to paste a digest. **The ceremony's own verdict is "DEGRADED, no
actions" until the finalize; after the finalize it is a real bound run.**
