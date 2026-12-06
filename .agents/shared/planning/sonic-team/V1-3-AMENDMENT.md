# Sonic Team — Contract Revision v1.3 Amendment Record (2026-12-05)

**Lane:** sonic contract revision v1.3 (edits C1–C5) · **Worktree:** `/home/nea/ensemble-src-wt-sonic-contract-v13` (branch `sonic/contract-v13`, base `a3c10b9ce` = `origin/latest` at commission open) · **Scope:** prompts + pins + spec record ONLY — no staging, no daemon boot, no live contact, steady-team agent dirs untouched.

**Ruling:** the user, 2026-12-05 — sonic contract revision v1.3, five edits: **C1** explore-retry gate, **C2** closed review verdict vocabulary, **C3** maintenancer invocation contract, **C4** developer knowledge-write reversal, **C5** re-verify gate. This record is written by the spec-record module (slot 4 — worktree `/home/nea/ensemble-src-wt-sonic-v13-spec`, branch `sonic/v13-spec`, base `3be82a529`) AFTER the three prompt modules landed: it is the contract RECORD of work that exists, not a design.

**Authoritative frozen strings:** the landed prompt artifacts (quoted verbatim in §2); `phase1-implementation-spec-v1.1.md` (same dir — top amend block dated 2026-12-05 + §11.1 supersession rows); decision ledger: `decisions.md` §"Sonic contract revision v1.3 (2026-12-05 — C1–C5)" (R21–R25).

**REVISION DERIVATION (derived, not assumed).** v1.2 is CONSUMED, not skipped: `V1-1-AMENDMENT.md:5` records *"v1.2 is MERGED INTO v1.1: one release, one ceremony"*, and the spec's own §11 supersession table labels the combined content **"v1.2 replacement"** — so the contract version in force after the combined rework is v1.1+v1.2 as ONE release, and the next integer is v1.3. Contrary-evidence check at this lane's data: `grep -rn "v1\.3" .agents/shared/planning/sonic-team/` returns exactly ONE hit — `disk-auto-mgmt/HANDOFF.md:16` (*"skill revision v1.3.0"*), an unrelated skill's version string, measured on this tree. NO sonic-contract v1.3 exists anywhere in the planning tree. Derivation: **v1.3 = THIS revision (C1–C5)** — the first contract revision after the consumed v1.2.

## 1. What changed (diff summary — per file)

| File | Change |
|---|---|
| `agents/sonic-leader/rule.md` | **C2:** REVIEW VERDICT VOCABULARY (CLOSED) line + the three token-handling lines (FAIL terminal / WITHDRAWN void / MALFORMED VERDICT) + the two-caps paragraph (rule 6). **C3:** MAINTENANCER INVOCATION CONTRACT (rule 7). **C4:** LEADER-KNOWLEDGE-WRITE CONTRACT respec of the write-once moment (rule 9). **C5:** RE-VERIFY GATE + RE-VERIFY SENSITIVITY + RE-VERIFY RECEIPT + the worked precedent (rule 12) |
| `agents/sonic-leader/workflow.md` | **C1:** EXPLORE-RETRY GATE (§1(e)). **C2:** the closed vocabulary block + REVIEW LEG OUTCOMES + the two-caps paragraph (§3). **C5:** RE-VERIFY GATE / SENSITIVITY / RECEIPT + RE-VERIFY LEG + worked precedent (§3) and the §7 close-out receipt lines `re-dispatch:` / `re-verify:`. **C3:** MAINTENANCER INVOCATION CONTRACT (§5). **C4:** the v1.3 respec + LEADER-KNOWLEDGE-WRITE CONTRACT (§6) |
| `agents/sonic-developer/rule.md` | **C1:** EXPLORE-RETRY GATE (explore-bound section). **C4:** the three never-`experience()` sentences REMOVED — the KNOWLEDGE-WRITE CONTRACT in their place (MAY write one, read-only NOT exempt); the dispatch-discipline line reworded to "at most ONE bounded `experience()` write at the moment of learning" |
| `agents/sonic-developer/workflow.md` | **C1:** EXPLORE-RETRY GATE (§1). **C4:** KNOWLEDGE-WRITE CONTRACT (§1). **C5:** RE-VERIFY HANDOFF (§8 — the developer's refresh never substitutes for the leader's re-verify leg) |
| `agents/sonic-developer/tools_note.md` | **C4:** the `knowledge` row becomes "Read + ONE bounded write" (ONE `explore()` at plan-open + the contract's single `experience()` at the moment of learning); the KNOWLEDGE-WRITE CONTRACT block below the table; the old "`experience()` is NOT yours — the leader owns the single knowledge write" boundary sentence REMOVED |
| `agents/sonic-reviewer/rule.md` | **C2:** REVIEW VERDICT VOCABULARY (CLOSED) + SCOPE BLOCK + the non-contract declaration (`REVIEW: APPROVE` / `REVIEW: DEFECT ABSENT`) + the four-verdict list (SCOPE-BLOCK-carrying PASS, FAIL as TERMINAL kill, WITHDRAWN as void, MALFORMED) |
| `agents/sonic-reviewer/workflow.md` | **C2:** the same four strings in §Verdict format (vocabulary line, scope block, non-contract declaration, verdict list with MALFORMED) |
| `.agents/shared/planning/sonic-team/phase1-implementation-spec-v1.1.md` | THIS module (slot 4): top amend block dated 2026-12-05 (Status / Ruling / Worktree / Branch / Base + the C1–C5 bullets, the five frozen markers one per line) + **§11.1 v1.3 supersession rows** (five rows, one per edit; the verdict row carries the set-membership literal). ADDITIONS ONLY — the §11 table, the v1.1 body, the 2026-11-14 block, the v0.30.2 block and the frozen blocks all stand unrewritten (`git diff --numstat`: 31 added, 0 deleted) |
| `test/packs/sonic_agent_defs_checks.py` | **PLANNED — slot 5, NOT yet landed:** A12 REWRITTEN (both directions) + new A24 (C1), A25 (C2, incl. the spec's set-membership row), A26 (C3), A27 (C5) — ids and legs exactly as listed in §3 below |
| `agents/.prompt-artifacts.sha256` | baseline **217 rows UNCHANGED** (re-measured: 217 at base `a3c10b9ce`, 217 on the merged tree; `agents/` carries 351 `.md` files at both) — no file added or removed under `agents/`; only the shas of the touched sonic artifacts move. Slot 5 regenerates and pins |

## 2. Verbatim discipline language (as landed)

All strings below are quoted VERBATIM from the landed artifacts on the merged tree (`3be82a529`) — not paraphrased, not retyped from memory.

**C1 — explore-retry gate** (`agents/sonic-leader/workflow.md` §1(e); identical text in `agents/sonic-developer/rule.md` and `agents/sonic-developer/workflow.md` §1):

> EXPLORE-RETRY GATE: a retry after a timeout counts as ONE logical call against the commission's mandated knowledge-call budget, not two: the timeout is a transport failure of the ONE call, not its consumption.

**C2 — the closed vocabulary line** (`agents/sonic-reviewer/rule.md` §Verdict-bearing; identical in `agents/sonic-reviewer/workflow.md` §Verdict format, `agents/sonic-leader/rule.md` rule 6, `agents/sonic-leader/workflow.md` §3):

> REVIEW VERDICT VOCABULARY (CLOSED): `REVIEW: PASS`, `REVIEW: NEEDS-REVISION`, `REVIEW: FAIL`, `REVIEW: WITHDRAWN` — no other first line is a verdict.

**C2 — scope block** (`agents/sonic-reviewer/rule.md`; identical in `agents/sonic-reviewer/workflow.md`):

> SCOPE BLOCK: when the review's subject is a specific named defect or claim, the verdict MUST carry a scope block stating the subject, the file, the line, the introducing commit, the repairing commit (if any), the trees checked, and the resulting absence.

**C2 — the non-contract declaration** (`agents/sonic-reviewer/rule.md`; identical in `agents/sonic-reviewer/workflow.md`):

> `REVIEW: APPROVE` and `REVIEW: DEFECT ABSENT` are NOT contract tokens: they are declared non-contract, and their meaning — an affirmative scoped absence claim — is preserved by the mandatory SCOPE BLOCK on `REVIEW: PASS`.

**C2 — the three review-token handling lines** (`agents/sonic-leader/rule.md` rule 6; identical in `agents/sonic-leader/workflow.md` §3):

> REVIEW: FAIL is the terminal kill verdict: the leader reports `SONIC-VERDICT: FAIL` with the reviewer block attached and does NOT re-dispatch.
>
> REVIEW: WITHDRAWN is a void verdict: never aggregated as PASS or NEEDS-REVISION; the leader voids that leg and re-runs the review once on a corrected surface with fresh instances; a second WITHDRAWN ends the commission as `SONIC-VERDICT: FAIL`.
>
> MALFORMED VERDICT: a first line outside the closed vocabulary is a malformed verdict — never aggregated as PASS; the leader voids that leg, re-runs the review once on a corrected surface with fresh instances, and records the token-minting as an anomaly.

**C2 — review leg outcomes** (`agents/sonic-leader/workflow.md` §3):

> REVIEW LEG OUTCOMES: `REVIEW: PASS` closes; `REVIEW: NEEDS-REVISION` invites the one fix re-dispatch; `REVIEW: FAIL` is terminal (`SONIC-VERDICT: FAIL`, no re-dispatch); `REVIEW: WITHDRAWN` and a MALFORMED verdict void the leg and re-run the review once with fresh instances.

**C3 — maintenancer invocation contract** (`agents/sonic-leader/rule.md` rule 7; identical in `agents/sonic-leader/workflow.md` §5):

> MAINTENANCER INVOCATION CONTRACT: WHEN — a wedged lane, an exhausted NEEDS-REVISION cycle (the one fix attempt spent), or a phantom or unverifiable verification surface; WHAT — repair-grade access (daemon-log forensics, controlled DB repair, gated live-system operations) beyond the sonic loop; NOT — the maintenancer is NOT a verdict authority, NOT a substitute for the sonic-reviewer verdict, and it never converts a FAIL into a PASS.

**C4 — developer knowledge-write contract** (`agents/sonic-developer/rule.md`; identical in `agents/sonic-developer/workflow.md` §1 and `agents/sonic-developer/tools_note.md`):

> KNOWLEDGE-WRITE CONTRACT: the developer MAY write one `experience()` record at the moment of learning — at most ONE per commission, only when the commission taught something non-obvious, dated, commission-specific, and naming a file/function/rule; nothing learned means nothing recorded (no trivia manufacturing). A read-only commission is NOT exempt: a read-only commission that produced a non-obvious artifact MUST write.

**C4 — leader knowledge-write contract** (`agents/sonic-leader/rule.md` rule 9; identical in `agents/sonic-leader/workflow.md` §6):

> LEADER-KNOWLEDGE-WRITE CONTRACT: the leader's write is the leader's OWN learning — at most ONE `experience()` at commission completion, and NO DUPLICATE WRITE: if a child lane already recorded the commission's learning, the leader records nothing. A read-only commission is NOT exempt — a read-only commission that produced a non-obvious artifact MUST write, by the tier that learned it; the leader writes when there were zero children.

**C5 — re-verify gate** (`agents/sonic-leader/rule.md` rule 12; identical in `agents/sonic-leader/workflow.md` §3):

> RE-VERIFY GATE: a commission that used its max-1 re-dispatch CANNOT close PASS without a FRESH reviewer instance AND a FRESH tester instance on the new tip — max-1 is a RE-DISPATCH cap, not a re-verify cap, and reviewer reuse is forbidden (a fresh instance, never the same reviewer re-messaged or revived).

**C5 — re-verify sensitivity** (same two sites):

> RE-VERIFY SENSITIVITY: the tester leg must demonstrate SENSITIVITY (a mutant or negative control that MUST go RED) and run a POSITIVE CONTROL — a green leg that cannot distinguish a broken system from a working one is not a passing leg.

**C5 — re-verify receipt** (same two sites):

> RE-VERIFY RECEIPT: the close-out carries the re-verification's identity — reviewer instance id, tester instance id, tip sha — plus the leg's NOT-VERIFIABLES (what it could not check, volunteered rather than silent) and an explicit statement of the re-dispatch path taken.

**C5 — the §7 close-out receipt lines** (`agents/sonic-leader/workflow.md` §7):

```text
re-dispatch: <used: <verdict> | none>
re-verify: reviewer=<instance-id> tester=<instance-id> tip=<sha> not-verifiables: <list or none>
```

**C5 — the developer's re-verify handoff** (`agents/sonic-developer/workflow.md` §8):

> RE-VERIFY HANDOFF: the developer's bounce-and-refresh produces the NEW tip; the re-verify leg on that tip belongs to the leader, with a fresh reviewer instance AND a fresh tester instance — the developer's refresh never substitutes for the leader's re-verify leg.

## 3. Pin lockstep (slot 5 — the pack plan, verbatim ids)

`test/packs/sonic_agent_defs_checks.py` gains, at slot 5, EXACTLY the following ids and leg names — this record does not invent different ones, and the pack module (slot 5) implements them character-for-character:

- **A12 REWRITTEN** (C4): the three OLD never-experience constants become PROHIBITED (absent from the three developer artifacts) and the KNOWLEDGE-WRITE CONTRACT becomes REQUIRED (present in all three) — the v1.1 grant-reversal pattern, pinned in BOTH directions. Legs: `A12-drop-grant-rule-md`, `A12-drop-grant-workflow-md`, `A12-drop-grant-tools-note`, `A12-reinstate-never-experience`, `A12-drop-leader-no-duplicate`.
- **A24** (C1): EXPLORE-RETRY GATE required in the developer's rule.md + workflow.md and the leader's workflow.md; a "the timeout consumes the call and the budget is refilled" corruption is refused. Legs: `A24-drop-retry-rule-md`, `A24-drop-retry-workflow-md`, `A24-drop-retry-leader-workflow`, `A24-corrupt-retry-budget-refill`.
- **A25** (C2): the closed set required in the reviewer's rule.md + workflow.md and the leader's rule.md + workflow.md; the SCOPE BLOCK and the non-contract declaration required; the leader's FAIL / WITHDRAWN / MALFORMED handling required; a minted out-of-set token (e.g. `REVIEW: GOOD`) refused; the spec's set-membership row required. Legs: `A25-drop-vocab-reviewer-rule`, `A25-drop-vocab-reviewer-workflow`, `A25-drop-vocab-leader-rule`, `A25-drop-vocab-leader-workflow`, `A25-drop-scope-block`, `A25-drop-noncontract-declaration`, `A25-drop-malformed-handling`, `A25-drop-fail-handling`, `A25-drop-withdrawn-handling`, `A25-mint-new-token`, `A25-drop-spec-set-row`.
- **A26** (C3): the MAINTENANCER INVOCATION CONTRACT required in the leader's rule.md + workflow.md, including "NOT a verdict authority" and "never converts a FAIL into a PASS". Legs: `A26-drop-invocation-contract`, `A26-drop-not-a-verdict-authority`, `A26-drop-fail-conversion-clause`.
- **A27** (C5): the RE-VERIFY GATE + SENSITIVITY + RECEIPT required in the leader's rule.md + workflow.md; the §7 receipt lines required; a reused-reviewer wording refused. Legs: `A27-drop-re-verify-gate`, `A27-allow-reviewer-reuse`, `A27-drop-receipt-identity`, `A27-drop-sensitivity-clause`, `A27-drop-no-redispatch-statement`.

Say it plainly: **the pack module (slot 5) implements these ids/legs**, and **the spec's own §11.1 rows are pinned by A25** — `A25-drop-spec-set-row` is the set-membership pin (removing the §11.1 verdict row, or moving a token without moving that row, REDs). The five frozen markers in the spec's top amend block (`EXPLORE-RETRY GATE`, `REVIEW VERDICT SET (v1.3)`, `MAINTENANCER INVOCATION CONTRACT`, `KNOWLEDGE-WRITE CONTRACT`, `RE-VERIFY GATE`) are what the pack pins in THAT file.

## 4. Per-edit rationale (C1–C5)

**Figure-relay note (governs every commission-specific figure quoted in this section):** the job id, the instance ids, the mutant results, the positive controls and the not-verifiable counts below are RELAYED, not verified — no repo artifact carries them and the instance ids do not resolve from this scope. Each is covered by a row in the §5 figure table; the RULES the figures illustrate stand on their own and are what the pins enforce.

### C1 — EXPLORE-RETRY GATE

- **Gap:** the 300s explore-timeout handling lived only in POK (`sonic-explore-01-timeout-consumes-one-call`) — the prompts were silent, so a lane could mis-count a retry as a second call or stall intake on the knowledge read.
- **Edit:** the gate sentence in the leader's workflow §1(e) and the developer's rule.md + workflow.md §1 — a retry after a timeout counts as ONE logical call; the timeout is a transport failure, not consumption; after a failed retry, fall back to `pok_query`.
- **Buys:** knowledge-budget semantics are stated in the operative prompts; no lane double-counts or stalls.
- **Pin:** A24 (planned, slot 5) requires the gate in all three sites.
- **Mutation proof:** `A24-corrupt-retry-budget-refill` rewrites it to "the timeout consumes the call and the budget is refilled" and must RED.

### C2 — REVIEW VERDICT SET (v1.3)

- **Gap:** the reviewer's contract was closed at TWO tokens (`REVIEW: PASS`, `REVIEW: NEEDS-REVISION` — measured at base `a3c10b9ce`: ×2 / ×5 under `agents/`, no other token), leaving FAIL/WITHDRAWN undefined reviewer-side and unhandled leader-side. The live case proved tokens leak: in the **v0.32.12 defect re-verify commission (job 83114c6a-8afd-4e8d-896c-11a857a1dee0) a sonic-reviewer (instance 728c02b8) emitted `REVIEW: DEFECT ABSENT`** — a THIRD non-contract token in circulation, in the very lane this house routes defect-verdicts to. (`REVIEW: APPROVE` was never live: zero occurrences repo-wide at base.)
  **Relay status (C2 live case):** the live emission quoted above — the `REVIEW: DEFECT ABSENT` first line, its instance id and its commission — is RELAYED, not verified: no repo artifact carries it and the instance id does not resolve from this scope (see the figure table in §5, row 6). The STRUCTURAL fact it illustrates is independently confirmed by measurement — the reviewer's set was closed at two tokens at base.
- **Edit:** the CLOSED four-token set + MALFORMED VERDICT handling + the mandatory SCOPE BLOCK + `REVIEW: APPROVE`/`REVIEW: DEFECT ABSENT` declared non-contract (their affirmative-absence meaning preserved by the SCOPE BLOCK on PASS) + leader-side REVIEW LEG OUTCOMES and the two separate caps.
- **Buys:** every possible first line has a defined disposition (close / one fix re-dispatch / terminal / void+one retry / malformed+anomaly), and a scoped absence claim is expressible WITHOUT minting a token.
- **Pin:** A25 (planned, slot 5) — set in four artifacts, scope block, non-contract declaration, leader handling, spec set-membership row.
- **Mutation proof:** `A25-mint-new-token` (e.g. `REVIEW: GOOD`) must RED, as must every `A25-drop-*` leg incl. `A25-drop-spec-set-row`.

### C3 — MAINTENANCER INVOCATION CONTRACT

- **Gap:** the maintenancer has sat on the leader's roster (`meta.json` team_members, re-measured) and in rule 7 / workflow §5 as the repair escape hatch — its roster spot is pinned by `a2_leader_drop_maintenancer` — but NOTHING governed when it may be invoked or what it may not do.
- **Edit:** the invocation contract — WHEN (wedged lane / an exhausted NEEDS-REVISION cycle (the one fix attempt spent) / phantom surface), WHAT (repair-grade access beyond the sonic loop), NOT (not a verdict authority, not a reviewer substitute, never FAIL→PASS).
- **Buys:** a repair lane can be dispatched inside the loop without becoming a verdict-laundering path.
- **Pin:** A26 (planned, slot 5) requires the contract in leader rule.md + workflow.md, including both NOT-clauses.
- **Mutation proof:** `A26-drop-not-a-verdict-authority` and `A26-drop-fail-conversion-clause` must RED.

### C4 — KNOWLEDGE-WRITE CONTRACT (the reversal)

- **Gap:** A12 pinned three never-`experience()` sentences across the developer's artifacts (measured at base: pack line 829 + `a12_rule_corrupt` / `a12_workflow_corrupt` / `a12_toolsnote_corrupt`), while developers demonstrably DO write POK — the commission's two POK rows were authored by sonic-developer, and `pok_upsert` is a different surface from `experience()`. The zero-write bound suppressed genuine tier-level learning (read-only commissions producing non-obvious artifacts recorded nothing).
- **Edit:** the three prohibitions REMOVED; the KNOWLEDGE-WRITE CONTRACT in all three developer artifacts (MAY write ONE, at the moment of learning, read-only NOT exempt); the leader's write re-specified as its OWN learning with NO DUPLICATE WRITE.
- **Buys:** the write belongs to the tier that learned it; the leader never duplicates a child's write.
- **Pin:** A12 REWRITTEN in BOTH directions (planned, slot 5): old sentences PROHIBITED, new contract REQUIRED ×3, plus the leader's NO DUPLICATE WRITE.
- **Mutation proof:** `A12-reinstate-never-experience` (re-adding an old sentence) and each `A12-drop-grant-*` (removing the contract from any artifact) and `A12-drop-leader-no-duplicate` must RED.

### C5 — RE-VERIFY GATE

- **Gap:** the re-verify obligation existed only as soft, unpinned phrases (base leader rule.md:17 "then re-verify the refreshed surface once" + workflow.md:43-44 "re-verify once → REPORT"; the pack carried ZERO re-verify/re-dispatch assertions at base — re-measured; the spec had no gate). POK `sonic-verify-01-dispatch-verification-leg` recorded three commissions closing PASS with no independent re-verification after the fix.
- **Edit:** RE-VERIFY GATE (max-1 is a RE-DISPATCH cap, not a re-verify cap; fresh reviewer AND fresh tester; reviewer reuse forbidden) + RE-VERIFY SENSITIVITY (a mutant that MUST go RED + a positive control) + RE-VERIFY RECEIPT (instance ids, tip sha, not-verifiables, re-dispatch path) + the §7 receipt lines + the developer's RE-VERIFY HANDOFF.
- **Buys:** a PASS after a re-dispatch is closable ONLY with an observable, sensitive, receipted re-verification — and the absence of a re-verify leg is a recorded fact, not a silence.
- **Worked instance (the same commission, done right):** the v0.32.12 re-verify (job 83114c6a-8afd-4e8d-896c-11a857a1dee0) ran a **FRESH reviewer (728c02b8) AND a FRESH tester (ee910e54)**; the tester proved the harness **SENSITIVE** — its `kill -0` mutant went RED in all three trees, so the green leg was informative, not vacuous — and ran a **POSITIVE CONTROL** (the dead-pid lock removed exactly once by name, the live-own lock untouched — ruling out an inert sweep that trivially passes); the lane **volunteered five named not-verifiables**. v1.3 freezes that shape as the contract.
  **Relay status (C5 worked instance):** those commission specifics — the job id, the two instance ids, the mutant result, the positive control, the five not-verifiables — are RELAYED, not verified: no repo artifact carries them and the instance ids do not resolve from this scope (see the figure table in §5). The RULE they illustrate stands on its own — a FRESH reviewer AND a FRESH tester, sensitivity, a positive control, volunteered not-verifiables — and the precedent's teaching value is the SHAPE, not the ids.
- **Pin:** A27 (planned, slot 5) — gate + sensitivity + receipt in leader rule.md + workflow.md, the §7 lines, no reviewer reuse.
- **Mutation proof:** `A27-allow-reviewer-reuse` and the four `A27-drop-*` legs must RED.

## 5. Figure verification (re-measured 2026-12-05 at base `a3c10b9ce` unless noted)

Every repo-measurable row below was RE-MEASURED by this module (git grep/show at the base ref, file reads on the merged tree). Rows whose claim is not repo-derivable are marked relay — their status is copied only where the relay is consistent with what the repo shows.

| Figure | Status | Evidence |
|---|---|---|
| explore() times out at exactly 300s and the timeout consumes the mandated call; retry once as ONE logical call | VERIFIED (rule exists) | the landed gate text (leader workflow.md:11; developer rule.md:11; developer workflow.md:24 — re-read on this tree); the 2026-11-13 dry-run's plan-open explore hitting the 300s cap and returning nothing (V1-1-AMENDMENT.md §7 honest finding (i), anomaly `04408b5e` — repo-measurable reference); the POK row `sonic-explore-01-timeout-consumes-one-call` is RELAYED (this module has no knowledge tools) |
| "7 calls / 14 commissions / exactly 300s" | UNVERIFIED RELAY | re-measured at base: `git grep -n "14 commissions" a3c10b9ce` → 0; `git grep -nE "(^\|[^0-9])7 calls" a3c10b9ce` → hits only in unrelated contexts (a 2026-04 concurrency RESULTS note, a 2026-11 watchdog signoff); `exactly 300s` → only the central-polling-engine study. The counts are NOT re-derivable from the repo — recorded as relay, do not adopt (the 300s cap itself is corroborated by finding (i) + the POK relay) |
| the reviewer contract is closed at {REVIEW: PASS, REVIEW: NEEDS-REVISION} | VERIFIED (re-measured — reproduces exactly) | reviewer rule.md:24 + reviewer workflow.md §Verdict format + spec §6 reviewer bullet; at base `a3c10b9ce`: `git grep -o "REVIEW: [A-Z-]*" a3c10b9ce -- agents/` → `REVIEW: PASS` ×2, `REVIEW: NEEDS-REVISION` ×5, NO other REVIEW token |
| REVIEW: FAIL is UNREACHABLE | VERIFIED (re-measured) | the same base census shows zero `REVIEW: FAIL` under `agents/` — no reviewer emission site existed; the set was closed at two tokens. That unreachability is exactly what C2 supersedes (v1.3 makes FAIL a real, TERMINAL reviewer verdict) |
| "REVIEW: APPROVE is live" | REFUTED (re-measured) | `git grep -c "REVIEW: APPROVE" a3c10b9ce` → zero matches repo-wide — the token exists nowhere at base. v1.3 accounts for it as a DECLARED NON-CONTRACT token (reviewer rule.md:28 / workflow.md:39, quoted in §2) |
| "REVIEW: DEFECT ABSENT" observed live (reviewer 728c02b8) | OBSERVED INSTANCE, RELAYED | zero matches at base repo-wide (re-measured); on THIS tree the string appears ONLY as the declared-non-contract naming (reviewer rule.md:28 / workflow.md:39) — no repo artifact carries it as an emission; the receipt lived in the transcripts and the instance ids do not resolve from this scope; the structural fact (the two-token closed contract at base) is independently confirmed (row 3) |
| the maintenancer already exists on the leader | VERIFIED (re-measured) | `agents/sonic-leader/meta.json` team_members carries `maintenancer` (at base AND on this tree); named in leader rule.md rule 7 + workflow §5 (re-read); roster pinned by the pack's `a2_leader_drop_maintenancer` leg (measured at base pack line 1252). What was MISSING was the INVOCATION contract — which v1.3 lands |
| the re-verify obligation existed only as a soft, unpinned phrase | VERIFIED (re-measured) | at base: leader rule.md:17 "then re-verify the refreshed surface once" ✓; workflow.md:43-44 "re-verify once → REPORT" ✓ (both arrows); `git show a3c10b9ce:test/packs/sonic_agent_defs_checks.py \| grep -ci "re-verify"` → 0 and "re-dispatch" → 0; the spec at base → 0 "re-verify" mentions |
| POK `sonic-verify-01-dispatch-verification-leg` records the requirement | VERIFIED (relayed) | POK row read at plan-open (ari, 2026-12-05); this module cannot query POK — carried as relay, consistent with row 8's measured zero prompt/pack/spec enforcement at base |
| the C5 worked-instance specifics — commission job `83114c6a-8afd-4e8d-896c-11a857a1dee0`, fresh reviewer `728c02b8`, fresh tester `ee910e54`, the `kill -0` mutant RED in three trees, the positive control, five volunteered not-verifiables | UNVERIFIED RELAY | relayed from that commission's report — no repo artifact carries the figures and the instance ids do not resolve from this scope; the operative prompt labels the precedent RELAYED — that labelling is the prompt-side half of this fix wave (leader-prompts module: leader rule.md rule 12 + workflow.md §3) and is NOT yet present at this module's base (leader rule.md:46 still states the figures as fact — measured); the RE-VERIFY RULE they illustrate is stated independently of them (the rule is the contract; the figures are illustration only) |
| write counts (leader 14 / giter 2 / dev 0 / coders 0-of-44 / reviewers 0-of-5 / testers 0-of-4) | UNVERIFIED RELAY (exact counts) / STRUCTURALLY CONSISTENT (re-measured) | the coder/reviewer/tester zeros are contract-enforced by design — re-measured at base: `"knowledge"` in the allow lists → sonic-coder 0, sonic-reviewer 0, sonic-tester 0, sonic-developer 1; the developer's zero was the A12 never-`experience()` write-bound (measured, row 12), which v1.3 REVERSES; the exact per-tier counts are not re-derivable from the repo |
| "developers DO write POK; the 0-write claim is experience()-specific" | VERIFIED (relayed, distinct surfaces) | the two POK rows quoted by the commission — `disk-verify-01-worktree-fence-reds` (11:17:08Z) and `disk-policy-01-standing-class-rulings` (12:48:31Z) — were authored by sonic-developer per the commission; `pok_upsert` is a DIFFERENT surface from `experience()`. The POK store is not repo-measurable from this scope: relay, consistent with the structural reversal v1.3 lands |
| pack A12 pins the developer never-experience across 3 artifacts | VERIFIED (re-measured) | base pack line 829 `a12_developer_never_experience` + its counter-mutation legs `a12_rule_corrupt` / `a12_workflow_corrupt` / `a12_toolsnote_corrupt` (base lines 1424/1429/1434); the three frozen needles read at base; the three needles confirmed ABSENT from the current developer artifacts (the reversal is landed: 0 × "NEVER \`experience()\`" in all three) |
| the pack's base reds are A3 and A9 | PARTIALLY RE-MEASURED — structural facts ✓; the run result is relay | A3's red condition measured at base: sonic-leader's `meta.json` allow list carries another lane's `"room"` grant ✓; A9's steady-team fence defined at base pack line 770 ✓ (changed-agents/ set = sonic-* + baseline + exactly ari/rule.md). The full-run claim (A1–A23 otherwise green, self-test PASS) is the commission lane's run record — NOT re-run by this module; pack execution lands with slot 5 |
| base = origin/latest a3c10b9ce | VERIFIED (commit measured; the ref has since moved) | `git log --oneline -1 a3c10b9ce` resolves ✓ ("merge(tests): integrate fix/fixture-teardown-leak into latest"); `origin/latest` NOW reads `a21b1170c` — it has MOVED since commission open (later lanes), which does not affect the base claim (= origin/latest AT commission open) |

## 6. Evidence pointers (this lane)

- **Measured by THIS module:** every string in §2 (re-read from the seven landed artifacts on the merged tree `3be82a529`); every base measurement cited in §5 (`git grep` / `git show` at `a3c10b9ce`); the merged prompt tips (`git log`: a727104c2 leader-prompts slot 1 → e4e13d8ad developer-prompts slot 2 → 3be82a529 reviewer-prompts slot 3); the spec diff is additions-only (`--numstat` 31/0) with the full set-membership literal exactly once, inside the §11.1 rows; the baseline count (217 at base AND on the tree, 351 `agents/` `.md` files at both); the derivation grep (§ header — one unrelated hit).
- **NOT claimed by this lane:** the POST-EDIT pack evidence — the A12 rewrite + A24–A27 legs GREEN, the counter-mutation legs all-RED, the baseline regen — lands with the **slot-5 pack module** and is carried in the integration report. This record runs NO pack numbers it did not run.
- **Relayed (no tools to re-measure from this scope):** the POK rows (`sonic-explore-01-timeout-consumes-one-call`, `sonic-verify-01-dispatch-verification-leg`), the live-commission facts (job id, instance ids 728c02b8 / ee910e54, the emitted `REVIEW: DEFECT ABSENT` first line, the POK authorship timestamps), and the base pack run result (A1–A23 otherwise green, self-test PASS).
- **Self-test note (honest arithmetic):** the brief's expected five-marker grep count (→ 5) reads **6** on the landed spec: the five markers sit one-per-line in the top amend block (lines 31–35), and the sixth match is the §11.1 set-membership row (line 460) — the verdict-row literal Part 1(c) mandates, which contains the C2 marker as its prefix. Each marker is present; the literal itself is exactly once (→ 1 ✓).
- **Commit (this lane):** pathspec-limited to the three files in the module brief; no push, no merge, no tag, no stash.

## 7. Verdict-surface sweep (addendum A, 2026-12-06)

A stale artifact that PRESCRIBES an action the new rule forbids is the most dangerous kind of stale: it will be followed at 3am by an agent that trusts the diagram over the code. The sweep below is the measured result of checking every sonic-contract surface (and every non-sonic surface that could be mistaken for one) against the closed four-token vocabulary landed in v1.3. Nothing was rewritten except two pointer-style markers (see the table).

| Artifact | What it names | Verdict |
|---|---|---|
| SONIC-CONTRACT SURFACES | | |
| `agents/sonic-reviewer/rule.md` + `workflow.md` | the four-token closed set, SCOPE BLOCK, non-contract declaration, MALFORMED | AGREES (v1.3 landed) |
| `agents/sonic-leader/rule.md` | rule 6 names only `REVIEW: NEEDS-REVISION` / `TEST: FAIL`; the four-token handling lines; the C5 rule 12 | AGREES |
| `agents/sonic-leader/workflow.md` | §3 diagram (both lines), the disposition table, REVIEW LEG OUTCOMES, the two-caps paragraph | AGREES (re-dispatch #1 fixed the diagram) |
| `agents/sonic-leader/soul.md` | "One re-dispatch, then the truth" | CORRECTED in this wave: it prescribed a fix attempt for a failing change without distinguishing the terminal `REVIEW: FAIL`; item 5 now separates `REVIEW: FAIL` (terminal) / `REVIEW: NEEDS-REVISION` + `TEST: FAIL` (the one fix attempt) / `REVIEW: WITHDRAWN` + malformed (void the leg, one re-run) and names the fresh-instance re-verify leg |
| `agents/sonic-leader/tools_note.md` | generic verdict mentions only | AGREES |
| `agents/sonic-developer/rule.md` + `workflow.md` + `tools_note.md` | the explore bound, the knowledge-write grant, the §8 re-verify handoff clause | AGREES |
| `agents/sonic-tester/rule.md` + `workflow.md` | `TEST: PASS` / `TEST: FAIL` only | AGREES (the tester's own vocabulary; `TEST: FAIL` earns the ONE fix re-dispatch) |
| `phase1-implementation-spec-v1.1.md` | §6's two-token verdict-format sentence | CORRECTED in this wave (pointer-style SUPERSEDED marker added; the body stands as the v1.1 record) |
| `phase1-implementation-spec.md` (v1) | §3's state-machine sketch with the superseded disposition | CORRECTED in this wave (pointer-style SUPERSEDED marker added; the v1 record is NOT rewritten) |
| RECORDS (historical; not rewritten, quoted only as the measured-at-BASE gap) | | |
| `sonic-team/decisions.md` (R21–R25 + historical rows), `V1-3-AMENDMENT.md` §3–§5, `sonic-team/plan-overview.md`, `sonic-team/findings-B-infra.md`, `sonic-team/MORNING-REPORT.md`, `sonic-team/ari-instance-stop-grant/HANDOFF.md`, `.agents/tester/RESULTS/2026-11-13-sonic-v1-gate.md`, `.agents/tester/RESULTS/2026-11-13-sonic-v11-parallel-dryrun.md` | dated records quoting the old phrasing explicitly as what the base said; none prescribes a live flow | AGREES — historical |
| DIFFERENT CONTRACTS (checked; no conflict; NOT touched — the steady/expert team is outside this commission) | | |
| `agents/aegis/{skill-set.yaml, skills-template/aegis-strategy.md, workflow.md, soul.md, tools_note.md}` | the aegis finding-state machine (open \| in-remediation \| re-verify-pending \| resolved): a finding's re-verify round, NOT the sonic review leg | AGREES — DIFFERENT CONTRACT |
| `agents/coder/skills-template/work-partition.md`, `agents/wanderer/skills-template/investigation-strategy.md` | the expert worker-pool re-dispatch cap (= 1) | AGREES — DIFFERENT CONTRACT |
| `agents/designer/skills-template/design-strategy.md` | design verdicts carrying a `pinned_spec_sha` | AGREES — DIFFERENT CONTRACT |
| `agents/maintenancer/growth.md` | an example growth entry ("re-dispatch before escalating") | AGREES — not a verdict flow |
| `agents/{approver, approver[v2], architect, blueprinter, canary, cracker, critic, developer, developer[v2], doc-maintainer, leader, planner, planner[v2], project-manager, reviewer, reviewer[v2], sketcher, tidier, tidier[v2], video-producer}/**` | the expert team's own dispatch and verdict flows; they never name the sonic tokens | AGREES — DIFFERENT CONTRACT (steady team; untouched by this commission) |
| `docs/agent-prompt-writing-guide.md`, `docs/plans/prompt-reviews/**`, `docs/runbooks/**`, `docs/{deployment, job-task-system, hallucination-protection, retry-architecture}.md` | the general "max re-dispatch = 1" prompt-writing doctrine and unrelated code | AGREES — not the sonic verdict flow |

**What is now pinned so these cannot drift again:** the leader's `soul.md` correction (two pinned sentences separating the terminal / one-fix-attempt / void-and-re-run cases and naming the fresh-instance re-verify leg), the pointer-style SUPERSEDED marker in `phase1-implementation-spec-v1.1.md` §6, the pointer-style SUPERSEDED marker in `phase1-implementation-spec.md` §3, and the pack's new check **A29** (a pin module implements it in the same wave) — plus the anti-drift absence guards for the superseded strings in the two spec files. The v1.1 body and the v1 diagram are NOT rewritten; they stand as history, and the pointers are the operative hand-off to the v1.3 wording.
