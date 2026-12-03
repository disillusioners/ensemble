# Disk-safety commission — residuals

**Companion to `plan-overview.md` and `decisions.md` (same directory).** These are the named residuals the two lanes leave open at hand-off: each is disclosed, not hidden, and each carries a one-line **blast radius** — what goes wrong, for whom, and in which direction (a lock is the safe direction; a destructive pass is not). None of these is silently "fixed" by prose; closing one is its own commission with its own proof.

Cites follow the durable-cite convention (`plan-overview.md` §3). No merge commit exists yet; the lane cites below are **branch tips**. No job id appears in this file.

---

## R1 — The typed vocabulary is dormant until the dispatch templates carry the token

**Residual.** The detector parses `kind=worktree-reclaim` / `kind=disk-cleanup`, but the vocabulary only becomes live when the dispatching templates actually stamp the token as the bare final line of the commission text. The trigger template edit that carries both tokens is in the Lane 2 working tree at hand-off (uncommitted); every other dispatch path is unchanged.

**Blast radius.** Until the templates stamp the token, any post-boundary cleanup row is INVISIBLE to the detector (the legacy fallback is gated to rows created before the boundary) — the hourly gate can read "quiet" while a lane runs, which is the exact false negative the detector was built to remove.

## R2 — An over-count direction: a sibling's stem reaching a shared instance can mark an unrelated row as a cleanup lane

**Residual.** The legacy STEM fallback legitimately reads the instance-scoped event stream (a follow-up lane's stem arrives there). A sibling's stem reaching a SHARED instance can therefore make an UNRELATED row look like a cleanup lane — the alarm-SILENCING direction. Disclosed, not eliminated; the row-only typed token wins over it once the dispatch side stamps it.

**Blast radius.** A false IN-FLIGHT suppresses the hourly trigger — a lock, not a destructive pass; bounded by the liveness predicate (a dead owner does not hold) and mitigated by the typed token.

## R3 — The pin covers the detector but not the wrapper

**Residual.** The wrapper pins the detector's commit and blob digest and verifies them before running. Nothing pins the wrapper. In the file form (`<repo>/scripts/maintenance/run_disk_inflight_detector.sh …`) a locally edited wrapper runs unverified; in the envelope form the wrapper itself is piped from the object after the receipt's own blob check.

**Blast radius.** Wrapper edits are not runtime-integrity-checked in the file form — the wrapper is the trusted computing base, and the envelope form is the only lane where what runs is what the receipt verified.

## R4 — A venue refusal and a genuine guard defect produce byte-identical messages

**Residual.** "Pinned commit … is not a commit object" is emitted both when the venue cannot have the object (a `--depth 1` clone or a `git archive` export — a venue requirement, not a defect) and when the pin is genuinely wrong in a full-history clone.

**Blast radius.** An operator who diagnoses by message text alone may disable a healthy guard as "broken" or trust a broken one as "just the venue" — the venue (full-history clone or not) must be checked before the message is read.

## R5 — The refusal JSON goes to stderr; stdout is 0 bytes on refusal

**Residual.** On a refusal the wrapper re-emits the detector's machine-readable refusal on stderr and exits `2`; the envelope's captured stdout is discarded, so a caller reading stdout sees nothing.

**Blast radius.** A caller that reads only stdout sees an empty stream that looks like "nothing to report"; it must check the exit code and stderr, or a refusal is silently read as a quiet field.

## R6 — The pin must be re-pointed by hand on every detector change

**Residual.** The wrapper's three pinned values (commit, blob digest, path) are edited by hand whenever the detector changes; CI carries a pin test that stays red until the re-point lands, and the runtime wrapper refuses fail-closed on a blob mismatch.

**Blast radius.** A forgotten re-pin costs a red CI and a refusing wrapper — the detector does not run — never a stale detector running silently; the cost is availability of the hourly check, not safety.

## R7 — The fence's refusal set is bounded by its discovery

**Residual.** A worktree of a repo the fence never discovered cannot be matched against that repo's `git worktree list`. The discovery-independent `.git`-entry walk still refuses anything that IS inside a working tree, but the registry-membership check is only as complete as the derived repo set. Completeness comes from the operator's INDEPENDENT ENUMERATION (the envelope's ground-truth leg), not from the fence. That is a disclosure, not a defect.

**Blast radius.** An enumeration that misses a repo is a false clear for that repo's registered worktrees that lie outside any on-disk working tree — the completeness guarantee is the operator's, and a sweep that relies on the fence alone relies on a bounded set.

## R8 — A linked worktree of a repo the discovery missed is not caught by the new guard

**Residual.** The new guard walks UP from the candidate for a `.git` ENTRY (file or directory) and refuses; it is discovery-independent by design. A path whose only registration evidence lives in an undiscovered repo's list, and which presents no `.git` entry on disk (for example a stale or prunable registration), receives `FENCE_OK`.

**Blast radius.** Same direction as R7 — a registered path with no on-disk `.git` entry of a repo the discovery missed is cleared; the independent enumeration remains the closing leg.

## R9 — The protected set is 8 vs 4; this branch yields four

**Residual.** The fence's DEFAULT-PROTECTED on this branch enforces four paths plus the name-pattern backstop (`system.img`, `*.qcow2`). The envelope counts eight; the other four were not invented here and are not enforced by the fence unless passed explicitly (`--protected` is ADDITIVE; nothing removes the defaults).

**Blast radius.** A sweep that assumes the envelope's count assumes protection the fence does not provide — the four unlisted paths are refused only if the operator adds them, and the two counts must be reconciled before either is cited as "the protected set".

## R10 — The stage-time family walk is unbounded

**Residual.** The stage's whole-tree `find` over `scripts/` (the family-coverage walk) has no timeout. By contrast the fence's discovery is bounded at 30 s and can only be made shorter.

**Blast radius.** A slow or hung filesystem under `scripts/` can stall the stage indefinitely — a latency/availability risk at stage time, not a safety one; the fail-closed direction is unaffected.

## R11 — The payload's integrity is recorded, not re-verified at runtime

**Residual.** The staged payload's manifest and stamp-coverage are recorded at stage time; nothing re-verifies the payload's bytes when it runs. The wrapper's blob pin is the one exception, and it covers the detector only.

**Blast radius.** A payload altered after its manifest was recorded is not detected at run time — receipts prove what was BUILT, not what RUNS; the gap between the two is unmonitored except for the detector.

## R12 — A flat `make install` ships no payload

**Residual.** The release payload (the staged `releases/<ver>/` tree) is one carrier; a flat install is the other, and its `scripts/` tree comes from the installer's own copy path, not from a payload.

**Blast radius.** On a flat install "installed" and "payload-verified" are different claims — an operator who conflates them trusts a receipt that does not exist for that layout.

## R13 — A pre-existing ceremony-suite red that is base-identical

**Residual.** The ceremony suite shows a red that is present on the base commit as well and is not caused by these lanes.

**Blast radius.** The suite is red on this branch exactly as on the base — a reader who attributes it to these lanes mis-diagnoses, and a reader who dismisses ALL red as "pre-existing" can miss a new one; the base-identical proof must be re-made each time it is invoked.

---

## R14 — The reclaim receipt's figures are UNVERIFIED, and the 2026-11-18 artifact counts a DIFFERENT unit

**Residual.** The 2026-12-01 emergency-maintenance receipt quoted by the reclaim skill (11,251 PATHS / 49.88 GB du / 54 bounded batches / `df` 13.53 GB → 81.88 GB free / inodes 7.48M → 4.98M) has **NO reachable artifact**. A digit-aware search of the install evidence store returns ZERO standalone occurrences of 11,251, 49.88, 13.53, 81.88, 7.48, 4.98, 26.56 or 5,733 — every textual hit for those strings is a NANOSECOND TIMESTAMP FRAGMENT inside a mtime (e.g. `2026-11-11+18:30:05.1125150740`), never a count. The skill therefore carries those figures as UNVERIFIED, and this section is their durable home.

**The unit mismatch — the real finding.** The 2026-11-18 artifact counts **/tmp TOP-LEVEL ENTRIES** (26,654 scanned, 20,197 deleted); the 2026-12-01 evidence counts **TREES**. A path count and a tree count are not the same measure, so the two runs' numbers cannot be compared or swapped — and a reader who swaps them reads an 11-18 entry count into a 12-01 slot.

**The three corroborating surfaces for 2026-12-01 (the dispatch record):**

1. **POK row** `wt-reclaim-01-worktree-membership-check` (id `5bf97f53-84a6-4b0e-b089-347f330b23ef`, leader-written, last verified `2026-12-01T07:08:23.854832+00:00`), body verbatim: "Any deletion lane must assert `git worktree list --porcelain` membership per path: a registered worktree can match a class rule and be destroyed whole (2026-12-01: /tmp/wt-base-c2 deleted as a clone)." — **this slug is the STABLE, RESOLVABLE cite**: it travels with the repo and resolves in any clone.
2. **A memoir episode of 2026-12-01 05:07Z** recording the reclaim commission in flight, ~2 GB/min under 96% disk — **CORROBORATION ONLY**. An episode id does not travel with the repo, so it is NOT a cite and appears in no artifact.
3. **The live tree-count series** (unit: TREES + GB at four timestamps): 17G/71 trees @05:10 · 20G/68 @05:11 · 21G/65 @05:12 · 25G/58 @05:14 — a RATE series, not a total.

**What is NOT in the record.** The 2026-12-01 **TOTALS**. Only the rate series above exists, and a rate series cannot become a total without the run's duration — **no total was manufactured**, and the skill states the totals as not in the record. If a total is wanted, the source is the reclaim commission's own report (a dispatch-scoped document), not this file.

**The artifact reading that settles the unit question** (read 2026-12-02; `/home/nea/agents-ensemble/data/evidence/giter-disk-round2-20261118T1430Z/`, install evidence store, OUTSIDE the repo): `README.md` sha256 `bc9e392c0ec11b7662a682db5b9ead4fc3bc940f3f41225b75d18ac77cb066ed` · `delete-log.txt` sha256 `f4382df519d105744dfd549d144b8146fbd0417f5717bf1e175174f4c92264ef` · `delete-list3.tsv` sha256 `f895c8049b928c397fc5a16848126f98244f5c83c213514c6d03e3b63364e47b` · `classified-all.tsv` sha256 `ed7f274fb4709819f029696c93076878a0854de5dbd740574b67952e4e912c73` · `tmp-toplevel.raw` sha256 `61405ed99d9ae3ddb54fc600f0d293011a590246f732bce454b430ceb3e05d29`. Verbatim: "giter disk-cleanup round 2 — 2026-11-18T14:27Z-14:55Z" · "deleted: 20197 /tmp top-level entries (fenced: 48h-idle + not-open + not-evidence-refed) + 3 ancient pytest roots" · "worktrees: 34 -> 21 (13 reclaimed; sidecars in wt-sidecars-20261118T1435Z)" · "baks: 13 -> 9 (rule: 3-newest-per-kind + current-era)" · "df: 162G->102G used; inodes 6.24M->3.92M" · and from `delete-log.txt` the terminal line "DONE deleted=20197 failed=1 skipped=0". The artifact carries **NEITHER 11,251 NOR 49.88**; 26,654 lines in `tmp-toplevel.raw` and in `classified-all.tsv` = the top-level ENTRIES scanned (derived by line count, not quoted). **This 2026-11-18 run is RE-CITED, as its own run in its own unit — it is not the 2026-12-01 receipt, and it is not dropped.**

**Citation form.** PRIMARY = the branch tip `a21c6e2b00e2e72d661a4bf1648ef6fba26ad338` (a COMMITTED branch tip, still UNMERGED — `git merge-base --is-ancestor a21c6e2b0 origin/latest` → rc=1), ARTIFACT-LEVEL = the artifact's sha256 (or, where no artifact exists, the plain statement that none does), POINTER = this file. The POK slug `wt-reclaim-01-worktree-membership-check` is stable and resolvable; the memoir episode is corroboration only and is cited nowhere; the 2026-12-01 Code-area evidence stays labelled by its ABSOLUTE path (`/home/nea/agents-ensemble/data/evidence/code-reclaim-20261201/README.txt`), because it lives outside the repo.

**Blast radius.** A reader who takes the 2026-12-01 receipt's figures as measured will size a future reclaim against a total no artifact supports, and a reader who swaps the 11-18 entry count into the 12-01 slot will believe a tree count is a path count — the dangerous direction, because the number is used to authorise a destructive pass.

---

## Rulings that look like residuals but are not

- **Cross-kind suppression** (a live disk lane blocks a reclaim trigger and vice versa) is INTENDED POLICY — ruling D2 in `decisions.md`, bounded by liveness. It is not an over-count to be filtered away.
- **A soft-deleted row holding the gate while its owner is live** is the CORRECTED, safe behaviour — ruling D3. The earlier "never hold" instruction was the defect.
- **An absent owner on a non-terminal row holding** is the fail-closed leg — ruling D4; its bounded residual (a perpetually re-spawning row holds until dead-lettered) is stated there.
