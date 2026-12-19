HANDOFF_PATH = .agents/shared/planning/sonic-team/docs-views-standalone-r2/HANDOFF.md

# HANDOFF — docs-views-standalone-r2

Lane: sonic-developer → sonic-coder (one module, one wave).
State: DELIVERED — NOT merged, NOT pushed, NOT tagged, NOT staged (the leader gate runs first).
Task worktree: /home/nea/ensemble-src-wt-docs-views-standalone-r2
Branch: docs/ensemble-views-standalone-r2
Base: e8ad743af865df5674327af74207d198bc1d7b62 (= origin/latest, v0.32.90)
Content commit: 7854ad76364dba4b7fa2d8c0feb63135a776b9b7
Diff range: origin/latest..<tip>, where tip = this file's commit sitting on top of the content commit.

## Files touched across modules

Module docs-views-standalone-r2-content (sonic-coder):
- docs/runbooks/ensemble-views-standalone.md (NEW, 553 lines)
- docs/runbooks/live-views-standalone.md (+2 pointer lines)
- docs/deployment.md (+1 line in §14.6)

Integration (sonic-developer):
- .agents/shared/planning/sonic-team/docs-views-standalone-r2/HANDOFF.md (this file)

## What changed

- The doc is re-landed from CONTENT only — copied out of the prior lane's tree into a new worktree built from origin/latest. No commit, merge, rebase or cherry-pick from that branch was used and no history came across.
- The 6-char passcode token the prior lane carried at source :47 and :370 is DELETED; board note #3139 is now cited as the APPLY GO note with no value. The stale "(line 361)" in-doc pointer went with it, so the doc carries no numeric in-doc line pointer at all.
- The §(h) apply-order cross-reference is restored to (§(i)); it had regressed to (Named follow-ups).
- §(i) Fences and Named follow-up 4 now state the two new edge files are present at tree 6cfddf6 and were added in e2715e7.
- The 17-name child-environ count carries an inline FRONT-DOOR RELAY ONLY marker.
- Typo fixed: sidcar-only → sidecar-only.
- New last bullet in §(h): the public board page renders every note body verbatim, so a live passcode must never be written into a board note — deliver it in chat. Rule only, no values.
- The two pointer files are byte-identical to the prior lane's content (verified with diff -q).
- Masked diff against the prior lane's content: the ONLY differences are E1a, E1b, E2, E4a, E4b, E5, E6, E7 (+ one blank line). Everything the commission marked KEEP is untouched.

## What is UNTESTED

- Nothing but the mechanical credential gate was executed: no markdown render, no link check, no doc pack, no reviewer or tester wave (that is the leader's next leg).
- The gate is shape-based. It proves no 6-char alphabet token other than ordinary words and known technical tokens survives; it cannot prove by identity that a rotated generation-2 value is absent, because this lane never held those values.
- The three long lines introduced by E1b/E4a/E4b, and the placement of the new bullet as the last bullet of §(h), were checked by reading the committed blob — not by rendering the page.
- The source worktree /home/nea/ensemble-src-wt-docs-views-standalone was verified only as HEAD + clean; it is not this lane's to close and was not audited beyond that.

## Known risks

- The prior lane's branch docs/ensemble-views-standalone @ 527b3fc140dd02289378d37b950d16d3b6abffd0 and its worktree STILL carry the credential. They are left untouched and are reported as a stray for the worktree-reclaim lane; anyone who re-reads that tree re-exposes it.
- Three replacement lines exceed the doc's ~92-col prose wrap. The doc already carried 71 such lines, so this is cosmetic only.
- The sweeps report ordinary words as survivors (listed below). None of them is a value, but a reviewer should read the list rather than assume.
- The tip is unmerged and unpushed by instruction — nothing here is landed.

## How to verify

On the task worktree (base e8ad743af865df5674327af74207d198bc1d7b62, tip = this commit):

1. Structure — one content commit plus this file, three files:

```bash
git -C /home/nea/ensemble-src-wt-docs-views-standalone-r2 log --oneline e8ad743af865df5674327af74207d198bc1d7b62..HEAD
git -C /home/nea/ensemble-src-wt-docs-views-standalone-r2 diff --stat e8ad743af865df5674327af74207d198bc1d7b62..HEAD
```

2. Backticked 6-char alphabet tokens in added lines — expected EMPTY (the credential was backticked at both source sites):

```bash
git -C /home/nea/ensemble-src-wt-docs-views-standalone-r2 diff e8ad743af865df5674327af74207d198bc1d7b62..HEAD | grep -E '^\+' | grep -Eo '`[23456789abcdefghjkmnpqrstuvwxyz]{6}`'
```

3. Value-shaped token presented as a code on keyword lines — expected EMPTY:

```bash
git -C /home/nea/ensemble-src-wt-docs-views-standalone-r2 diff e8ad743af865df5674327af74207d198bc1d7b62..HEAD | grep -E '^\+' | grep -Ei 'passcode|gate code|view code|unlock' | grep -Eo '`[23456789abcdefghjkmnpqrstuvwxyz]{6}`|"[23456789abcdefghjkmnpqrstuvwxyz]{6}"'
```

4. Bare 6-char alphabet tokens on those keyword lines — expected only the ordinary word expect (1x, on a pre-existing line):

```bash
git -C /home/nea/ensemble-src-wt-docs-views-standalone-r2 diff e8ad743af865df5674327af74207d198bc1d7b62..HEAD | grep -E '^\+' | grep -Ei 'passcode|gate code|view code|unlock' | tr -c '[:alnum:]' '\n' | grep -E '^[23456789abcdefghjkmnpqrstuvwxyz]{6}$' | sort | uniq -c | sort -rn
```

5. Whole-diff sweep of every 6-char alphabet token — every survivor is an ordinary word or a known technical token:

```bash
git -C /home/nea/ensemble-src-wt-docs-views-standalone-r2 diff e8ad743af865df5674327af74207d198bc1d7b62..HEAD | grep -E '^\+' | tr -c '[:alnum:]' '\n' | grep -E '^[23456789abcdefghjkmnpqrstuvwxyz]{6}$' | sort | uniq -c | sort -rn
```

   Survivors, all ordinary: agents, system, shared, change, header, expect, center, status, sha256, assets, answer, server, queued, branch, serves, schema, return, readyz, create, authed, arrays, traces, tester, stayed, states, starts, stamps, stages, secret, pushed, number, marker, marked, fences, defect, caveat, bypass, append, access.
   sha256 and readyz are technical tokens; every other survivor is an ordinary English word. The counts rise on the final tip because this file (its paths and this list) is itself inside the diff range.

6. Committed blobs, not only the diff: run legs 4 and 5 against git -C <worktree> show HEAD:<path> for each of the three doc files. The two pointer files additionally carry pre-existing backticked technical tokens (shasum, sha256, asuser) from origin/latest; none is on a keyword line.

7. In-doc numeric line pointers — expected EMPTY:

```bash
git -C /home/nea/ensemble-src-wt-docs-views-standalone-r2 show HEAD:docs/runbooks/ensemble-views-standalone.md | grep -nE '\(line [0-9]+'
```

8. Content fidelity vs the prior lane's content (any backticked 6-char token is masked on BOTH sides, so the credential never prints):

```bash
diff /home/nea/ensemble-src-wt-docs-views-standalone/docs/runbooks/ensemble-views-standalone.md /home/nea/ensemble-src-wt-docs-views-standalone-r2/docs/runbooks/ensemble-views-standalone.md | sed -E 's/`[23456789abcdefghjkmnpqrstuvwxyz]{6}`/`<TOKEN>`/g'
```

   Expected: exactly E1a, E1b, E2, E4a, E4b, E5, E6, E7 (+ one blank line).

## Bash-raises used

none

## Complexity self-assessment

low — docs-only, one module, seven content edits plus the credential scrub, one content commit, no merge, no push, no tag, no stage in this phase. No handover was raised and no override applies.
