# HANDOFF — fixlane-pin-pack-landing (items 1, 2, 3; TAKEOVER completion)

Commission: `fixlane-pin-pack-landing` (front door, narrow: two test-side items + a third added mid-flight).
Deliverable tip: `91565a1bf` on branch `sonic/fixlane-pin-pack-landing`, base `a8de9c11e` (origin/latest at
landing time — the post-v0.32.141 docs-only tip, four commits past the `v0.32.141` release commit `be79a1200`).
This HANDOFF commit lands on top of `91565a1bf` (docs-only, pathspec-limited); the final tip is named in the
developer's report.
Diff range: `a8de9c11e..91565a1bf` (code) — `git diff --numstat a8de9c11e..<final-tip> -- .agents/tester/PACKS.md`
= `16 0`.
State: CANDIDATE ONLY — NOT pushed to origin/latest, NOT tagged, NOT staged, NOT promoted. The landing instruction
arrives from sonic-leader after the house re-verify wave (FRESH reviewer + FRESH tester). No production code changed.

TAKEOVER NOTE (2026-12-24): the previous developer (`659177d6`) authored the previous revision of this file at
`4c3fcf152` (deliverable tip `4e047a2fd` on `be79a1200`) and wedged post-commit; its work was intact and verified by
the leader. This takeover is a MERGE-AND-VERIFY completion, not a rebuild: (1) merged module B's typed-exit-2 tip
`4075aa3fd` (`e79ab79ce`); (2) re-synced the live tip `a8de9c11e` (`91565a1bf`); (3) re-ran BOTH packs at the new
tip; (4) updated this HANDOFF. Nothing already committed was redone; no source was authored by the developer; no
squash, no history rewrite, no force-push, no push to origin/latest.

TOPOLOGY (front door's "integration form" ruling — a MERGE, not a rewrite): the tip is FOUR `git merge --no-ff`
commits, in merge-order slots: `6734a535d` (module A `sonic/fixlane-pin-a` @ `a4fd614f0`), `4e047a2fd` (module B
`sonic/fixlane-pin-b` @ `cce3a483e`, the F1 repair), `e79ab79ce` (module B @ `4075aa3fd`, the typed-exit-2 fix),
and `91565a1bf` (origin/latest `a8de9c11e` re-sync). Module commits preserved: A = `41cf0e7c4` + `a4fd614f0`;
B = `63bf443be` + `44d7f5720` + `cce3a483e` + `4075aa3fd`. BOTH module branches are ANCESTORS of the tip
(`git merge-base --is-ancestor sonic/fixlane-pin-a 91565a1bf` -> 0 and `... sonic/fixlane-pin-b 91565a1bf` -> 0),
so per-item provenance survives into `origin/latest`.

BASE-MOVE NOTE (THREE moves during this lane): origin/latest moved `64b91eb5e` -> `4cff953e` (tag v0.32.140, the
ram-guard cancel-arm lane) -> `be79a1200` (tag v0.32.141) -> `a8de9c11e` (docs-only: the skill-system-revival
phase-3 landing notes; `PACKS.md` numstat `0 0` and `daemon/` EMPTY in that range, so the registry census baseline
is unchanged). The candidate was re-integrated onto each new tip in turn and BOTH packs were RE-RUN at the final
tip. Earlier candidates (`a10ade807`, `7f31a88fd`, `24c65bd04`, `edd67e4eb`, `0a84d14ce`, `380baafc9`,
`4e047a2fd` + handoffs) were discarded or superseded, not landed.

WAVE RESULT + F1 REPAIR: the house wave returned `REVIEW: NEEDS-REVISION` + `TEST: PASS` with ONE blocking finding
(F1): the ADDED superseding registry row carried 6 of the 7 front-door elements but NOT the stale-"UNCOMMITTED
ARTIFACT PAIR" correction the handoff claimed it carried — the item-3-B row rewrite had dropped that clause. REPAIR
(max-1 code re-dispatch, one clause, in scope): on module B's branch (`cce3a483e`), the clause was restored INSIDE
the added row, verbatim per the reviewer: "the 2026-12-21 row's ⚠ 'UNCOMMITTED ARTIFACT PAIR' warning is STALE — the
script is tracked (blob f210999e3, mode 755) and this row is committed at this tip" — placed immediately before
`NOT VERIFIED by this pack:` in the row's status cell. Fences held: the 2026-12-21 row stays BYTE-UNTOUCHED (line
7025 sha256 `af94f85f0ddac1b5` == base at `64b91eb5e`, `be79a1200`, `a8de9c11e` and the tip), `PACKS.md` numstat
stays 16/0, the census is unchanged, no other file changed, no pack script changed, no production code.

ITEM 3-C (front door 21:4xZ, TYPED CODES — SUPERSEDES 3-B's bare-1 form): three states, three codes. EXIT 0 = full
PASS, only when LEG 9 is discharged (an operator act, NOT reachable by this pack). EXIT 2 = LEGs 1-8 PASS + LEG 9
OPERATOR-PENDING (this pack's steady state — the PROOF is incomplete, the ROW is not; LEG 9 has no schedule, so the
row is not held for it). EXIT 1 (any non-zero that is not 2) = a leg FAILED -> NEEDS-REVISION/FAIL, no landing.
The gate asserts BOTH the typed code AND the pack receipt (proof_complete + the leg table), so exit 2 can only mean
legs 1-8 PASS + the operator leg pending; it never lands on a bare non-zero and never conflates OPERATOR-PENDING
with FAILED. This ruling rides the same in-flight F1 fix attempt, and it is what `4075aa3fd` implements.

## Files touched across modules

Module A (items 1 + 2, branch `sonic/fixlane-pin-a` @ `a4fd614f0`, 2 commits — ancestor of the tip):
- `test/packs/sonic_fixlane_corrections_gate.sh` — NEW, mode 100755, +381/-0
- `.agents/tester/PACKS.md` — +12/-0 (the new pack's registry block, appended at EOF)
- `.agents/tester/RESULTS/sonic-fixlane-corrections-results.md` — NEW, +268/-0

Module B (item 3 + the item-3-B verdict revision + the F1 repair + the item-3-C typed exit, branch `sonic/fixlane-pin-b`
@ `4075aa3fd`, 4 commits — ancestor of the tip):
- `test/packs/rag_health_probe_reverify.sh` — +166/-23 (vs the original base `64b91eb5e`; +162/-23 at
  `cce3a483e`, then +7/-3 in `4075aa3fd`, which netted +4 lines because three of the seven added lines replace
  lines the earlier commits had themselves added)
- `.agents/tester/PACKS.md` — +4/-0 (the SUPERSEDING row, inserted directly after the 2026-12-21 block; carries the
  stale-⚠ correction clause, the TYPED EXIT CONTRACT in its Invocation cell, the typed-exit-2 verdict with run
  receipts, and the operator obligation verbatim)

Union at the tip (excluding this HANDOFF): 4 files, +831/-23. `daemon/` is untouched (empty diff over
`a8de9c11e..91565a1bf`); `daemon/services/rag_health_delivery.py` byte-untouched; `daemon/manager.py` is in NO
commit of the range (it was a scratch-mutation target only in the fixlane pack's P3b/P5 legs, restored byte-exactly
each time, and is never committed).

## What changed

1. Item 1 — the alias blind spot is now closed by a counter-mutation leg. `daemon/manager.py:5603` registers the probe
   `idle_policy=_IdlePolicy.UN_GATED` through the alias import at `:5578`; the canonical AST walker
   (`tests/unit/test_maintenance_no_idle_trigger.py`) matches only the identifier `IdlePolicy`, so a flip to
   `_IdlePolicy.IDLE_GATED` yields ZERO walker offences and the probe would starve with every gate GREEN. New
   phase 3b in the fixlane pack: scratch worktree at `$TIP_SHA`, flip ONLY the call-site value (the `as _IdlePolicy`
   import line is verified untouched — a non-aliased mutation would turn the walker RED and the leg would prove
   nothing), RECEIPT A asserts the walker stays GREEN, RECEIPT B asserts the enumerated census-row pin goes RED,
   then a byte-exact sha256-verified restore returns it to GREEN with the baseline fixture digest pinned on both sides.
   Assertions: `test/packs/sonic_fixlane_corrections_gate.sh:202, 219, 221, 238, 241, 247, 262, 264`.
2. Item 2 — the fix-lane-corrections integration gate is landed: the pack (P0-P7), its `.agents/tester/PACKS.md`
   registry row (block anchored at `<!-- sonic-fixlane-corrections-gate-20261223-begin -->`, PACKS.md line 7051) and
   the RESULTS file, taken from `sonic/fixlane-corrections-gate@e7257bee6` (parent `bf88faad8`). The registry edit
   is a pure APPEND (+12/-0) — never a copy of another branch's file.
3. Item 3 — the registered rag pack's `--env-file` defect (anomaly 1765d465) is cured IN THE PACK: it creates its own
   fixture env file at run time under its own `$TMP` (mode 600 via umask 077 + chmod, removed by the existing trap),
   passes `--env-file` to the proof harness, and proves the negative (no fixture -> the same rc=2 refusal, no evidence
   written). The stale pre-LEG-9 assertions (7 leg lines / pass=7 / total==7 / len(legs)==7 / proof_complete=True /
   checks==97) are reconciled to the harness's REAL 9-leg contract: 8 harness legs PASS + LEG 9 `operator_gated`,
   `proof_complete=False` BY DESIGN, `harness_complete=True`, `operator_gated_legs=[9]`,
   `safety.real_notification_sent is False` still asserted, per-leg check-count floors. The good-host posture moves
   to a PACK-RUN LOOPBACK STUB (a TEST TARGET) because the live host `https://rag.mtri.app` rejects the dummy-key
   fidelity POST with HTTP 401 ("No credentials provided") — measured: `SUMMARY pass=6 fail=2`; the justification and
   the posture change are stated in the pack header. Assertions: `test/packs/rag_health_probe_reverify.sh:204, 206,
   215, 216, 233, 235, 237, 240, 253, 273`.
4. Item 3-B -> 3-C (front-door rulings, 17:3xZ then 21:4xZ) — the pack's FINAL VERDICT is the TYPED one. Because the
   harness's summary under the fixture is `pass=8 fail=0 not_proven=0 safety=PASS proof_complete=False` (LEG 9
   undischarged BY DESIGN), the pack exits **2** with
   `RESULT: PASS (legs 1-8 pass; LEG 9 operator-pending — proof incomplete, not failed; typed exit 2 = OPERATOR-PENDING,
   not the harness argparse rc-2)` and prints the LEG 9 operator-gated disclosure on its OWN line:
   `LEG 9 operator-gated, 0 invocations — a disclosure, not a not-proven leg; summary.not_proven=0`.
   The TYPED EXIT CONTRACT is documented in a comment block in the pack and in the row's Invocation cell:
   0 = full PASS (LEG 9 discharged — operator act) · 1 = a leg FAILED · 2 = legs 1-8 PASS + LEG 9 OPERATOR-PENDING ·
   124 = TIMEOUT. Every PHASE still proves exactly what it proved; only the verdict changed (rc 1 -> rc 2 typed).
   Verdict block: `test/packs/rag_health_probe_reverify.sh:281-287`.

## Pack-side exit-code rule — COMPLIANT (receipt)

"The exit code is the lever, never the parenthetical" — now in its TYPED form (item 3-C, superseding 3-B's bare-1
form). The rag pack satisfies it at the landed sha:

- `test/packs/rag_health_probe_reverify.sh:285` prints
  `RESULT: PASS (legs 1-8 pass; LEG 9 operator-pending — proof incomplete, not failed; typed exit 2 = OPERATOR-PENDING,
  not the harness argparse rc-2)` — the typed OPERATOR-PENDING verdict, never rc 0;
- `:286` prints the LEG 9 operator-gated line on its OWN line, SEPARATE from the verdict:
  `LEG 9 operator-gated, 0 invocations — a disclosure, not a not-proven leg; summary.not_proven=0`;
- `:287` `exit 2` — the typed OPERATOR-PENDING code. It is NOT rc 1 (a failed leg) and NOT the harness's own
  argparse rc-2 (the negative pre-leg's usage error, asserted separately at `:215` and labelled in the verdict text).

WHICH OF THE TWO the harness's actual summary produces: `not_proven = 0` — no leg was not-proven (LEG 9's status is
`operator_gated`, not `not_proven`) — and `proof_complete = False` because the gate did not close. So the typed
exit-2 VERDICT is produced by `proof_complete=False` with `not_proven=0`, while LEG 9 stays a DISCLOSURE on its own
line and is never reported as a not-proven leg. Measured at the tip: rc 2 with the typed RESULT line; every phase
before it printed green.

## What is UNTESTED

- LEG 9 — the real send — is NOT proven: it is an operator obligation, reported `operator_gated`, 0 invocations, and
  never executed. That is WHY the pack exits 2 (typed OPERATOR-PENDING — proof incomplete, NOT failed). Not covered:
  real Discord API transport, live notification delivery, the production arming of
  `RAG_HEALTH_ALLOW_PROD_ROOM=1`, the ari-seat DM leg, a daemon-down drill, systemd unit activation.
- The rag pack's rc 2 is therefore NOT a defect and NOT a regression: every phase is green and the typed verdict is
  the documented contract. The consumer-side half — a reader REFUSING a not-proven pack — was exercised by the wave's
  tester at the earlier tip (real reader: rc 1 -> REFUSE; rc 0 -> ACCEPT; a coerced PASS parenthetical with rc 1 ->
  REFUSE); the typed-code reading (rc 2 = OPERATOR-PENDING, acceptable with the obligation recorded) is carried by the
  FRESH re-verify wave the leader dispatches on this tip.
- Module B's FIRST coder WEDGED after committing and never delivered its module report (2 h silent; terminated as a
  dead-end child — its work was already committed). The receipts below are the DEVELOPER's own runs, not coder claims.
  The item-3-B revision, the F1 repair and the item-3-C typed-exit revision were later coder turns and WERE reported.
- Module A's coder reported normally; its receipts were re-verified independently by the developer (read of the
  committed diff + the developer's own runs).
- The previous developer (`659177d6`) wedged after committing the previous HANDOFF revision (`4c3fcf152`); this
  takeover re-verified its merge state from the objects (not from its report) before adding the two merges above.
- The LIVE good host is no longer exercised by the rag pack (it 401s the dummy-key fidelity POST), so the live RAG
  dependency is NOT covered by the pack any more; the good-host legs now run against the loopback stub.
- Neither pack is a repo-wide gate: no full-repository regression sweep was run, and the fixlane pack's P5/P6 legs were
  not adjudicated at a tip other than its correction range.
- The daemon's RUNTIME starvation behaviour under the alias flip is not exercised: phase 3b proves the static/rungate
  pin catches the flip, not that a running daemon would starve.
- The F1 mutant sensitivity (`daemon/rag/health_probe.py`) is the documented historical sensitivity (2026-12-21 row)
  and is NOT re-run by this pack.
- The loopback stub answers `/health` and `/query/data` with 200 and an empty JSON body; a future harness change that
  expects a richer response shape would make the good-host legs fail against it (the pack would report it, not pass
  silently).
- The candidate was NOT re-run against any tip newer than `a8de9c11e`; if origin/latest moves again, both packs must be
  re-run at the new tip before the landing.

## Known risks

- The landing base is the post-`v0.32.141` docs-only tip `a8de9c11e` — the fourth tip this lane has built on
  (`64b91eb5e` -> `4cff953e`/v0.32.140 -> `be79a1200`/v0.32.141 -> `a8de9c11e`); the front door flagged that the tip
  might become a release base, and it did twice. Landing onto it is a front-door decision, not the lane's.
- The registered rag pack now exits 2 on every run until an operator discharges LEG 9. Any registry sweep that reads
  exit codes must read the TYPED contract: 2 = OPERATOR-PENDING (the row may land with the obligation recorded), 1 =
  a leg failed. That is the intended contract (the exit code is the lever), and the superseding registry row records
  the typed verdict so it is not mistaken for a broken pack.
- RULING CONFLICT, resolved and disclosed: an earlier front-door note sanctioned `RESULT: PASS (phases 0-4 green;
  LEG 9 operator-gated, not discharged)` at rc 0; item 3-B (17:3xZ) then said the exit code is the lever and forbade
  rc 0 with a PASS parenthetical (bare rc 1); item 3-C (21:4xZ) SUPERSEDES 3-B's bare-1 form with three typed codes
  (0 full PASS / 1 leg failed / 2 legs 1-8 PASS + LEG 9 OPERATOR-PENDING). This lane applied the LATEST ruling (3-C).
  Reverting is one block in the pack + the row + a re-run, if the front door rules otherwise.
- P7's "<= 3 files in the merged diff" check holds only for the CORRECTION range (BASE `2e45d516b` .. TIP
  `bf88faad8`). With TIP set to the landing tip the range names 6 files (other lanes' work); with TIP set to this
  candidate it names 4 (this landing); and with TIP set to the CURRENT tip the tip now CARRIES a release tag
  (`v0.32.141`), which P7's no-tag check rejects. All three readings FAIL P7 — that is knob semantics for a
  correction-range leak check plus a release-tag check, not a pack defect, and the pack was NOT weakened to green it.
  OBSERVATION (pre-existing, non-blocking, reviewer F7): P7's no-tag check uses `git ls-remote --tags origin`, so an
  unreachable origin makes it vacuously green.
- The fixlane pack's wall clock grew (phase 3b adds 2 suite runs + 1 worktree checkout). At the final tip it took
  327 s — inside the registered `timeout 600` wrapper (a timeout kill would have been rc=124), but the margin varies
  by run (291-333 s observed across the lane) and is materially smaller than at registration.
- The registry rows are APPENDS by ruling, so PACKS.md grows monotonically; the 2026-12-21 rag row still carries its
  now-false "UNCOMMITTED ARTIFACT PAIR" warning BY DESIGN (an in-place edit would have broken the DELETIONS=0 gate).
  The correction lives in the superseding row directly below it — the added row carries the clause verbatim (F1
  repaired): "the 2026-12-21 row's ⚠ 'UNCOMMITTED ARTIFACT PAIR' warning is STALE — the script is tracked (blob
  f210999e3, mode 755) and this row is committed at this tip".
- The tip is a MERGE of both module branches, so BOTH module branches are ancestors of it: the Close Gate's G1
  (merged into origin/latest) is satisfiable directly once the tip is pushed — no branch alignment is needed. Until
  that landing, every lane worktree correctly REFUSES at G1 (see the report's close-gate receipts).
- The wave's tester left an untracked RESULTS file in the integration worktree
  (`.agents/tester/RESULTS/sonic-fixlane-pin-pack-landing-results.md`, TEST: PASS at the pre-fix tip `380baafc9`).
  Per the fix's "no other file changes" fence it was NOT committed (committing another lane's artifact would
  misattribute it); it was PRESERVED at `/home/nea/fixlane-pin-wave-evidence/` — the leader/tester lane owns whether
  it lands. It is still ABSENT from this worktree at the final tip (porcelain empty).
- The fixture's `SYSTEM_ENCRYPTION_KEY` is a Fernet-SHAPED DUMMY (satisfies `is_encryption_available()`), never a key
  and never used to encrypt anything; `RAG_HEALTH_ALLOW_PROD_ROOM` is not armed anywhere (asserted by the pack).
- The pack depends on the proof script `tests/manual/rag-health-probe/rag_health_probe_proof.py` being present in the
  tree under test; it exists at the tip sha (verified by RUNNING the pack, not by reading the path).

## How to verify

From the tip (the worktree `/home/nea/ensemble-src-wt-fixlane-pin`, or `git checkout 91565a1bf`):

- `cd <tip> && timeout 600 bash test/packs/sonic_fixlane_corrections_gate.sh` -> expect `RESULT: PASS (phases 0-7
  green, incl. 3b)`, rc 0 (327 s at the final tip). Knobs: `BASE_SHA=2e45d516bdc88265c8db96a4d95e6b4f8572abf5`,
  `TIP_SHA=bf88faad8d0af49846f570f7185e71d5effabaa4`, `FIXTURE_SHA=d6ddb35615608949b4eb639f4a209b157cd1d7a31210291c586a191e42aacc1e`.
- `cd <tip> && timeout 900 bash test/packs/rag_health_probe_reverify.sh` -> expect rc **2** (typed OPERATOR-PENDING)
  with `RESULT: PASS (legs 1-8 pass; LEG 9 operator-pending — proof incomplete, not failed; typed exit 2 =
  OPERATOR-PENDING, not the harness argparse rc-2)` followed by the separate line
  `LEG 9 operator-gated, 0 invocations — a disclosure, not a not-proven leg; summary.not_proven=0` (244 s at the
  final tip). All phases print green; the verdict is the typed OPERATOR-PENDING one BY DESIGN.
- `git diff --numstat a8de9c11e..91565a1bf -- .agents/tester/PACKS.md` -> expect `16 0` (DELETIONS = 0).
- `git diff --stat a8de9c11e..91565a1bf -- daemon/` -> expect EMPTY (no production code).
- `git merge-base --is-ancestor sonic/fixlane-pin-a 91565a1bf` and `... sonic/fixlane-pin-b 91565a1bf` -> expect 0
  (both module branches are ancestors of the tip).
- `sed -n '7029p' .agents/tester/PACKS.md | grep -c "warning is STALE — the script is tracked"` -> expect 1 (the F1
  correction clause); `sed -n '7025p' ... | sha256sum` -> expect `af94f85f0ddac1b5…` (the 2026-12-21 row
  byte-untouched).
- Registry census: rows 1501 -> 1503, distinct pack identities 1320 -> 1321, 0 rows removed, 0 identities removed.

## Bash-raises used

none. No command exceeded the 600 s default; the long pack runs were executed as background `proc` jobs
(`proc-84ec3ee6` fixlane and `proc-b35ec9ef` rag at the final tip; earlier runs on the superseded tips were
`proc-00e0c3c8` / `proc-a936b846` / `proc-5f95dab6` / `proc-efd17346` / `proc-cdff5e03` / `proc-13a27134` /
`proc-5398d965`) and their logs read back, never as a blocking call.

## Complexity self-assessment

MEDIUM. Two disjoint modules, no production code, no daemon/DB/room/notification contact, and the leader pre-verified
the load-bearing details (the alias form, the P3 assertion, the harness's LEG 9 disposition). The weight came from
seven things: the counter-mutation leg had to be non-vacuous by construction (walker GREEN + pin RED in the same
mutation); the rag pack's assertions had to be reconciled to a harness contract that had moved since the pack was
registered (7 legs -> 9, proof_complete True -> False by design) without weakening the no-send property; the item-3-B
ruling required the pack's VERDICT to change (rc 0 -> rc 1) while every phase stayed green; the item-3-C ruling then
retyped it (rc 1 -> rc 2 OPERATOR-PENDING) with the obligation recorded verbatim; the tip moved THREE times mid-lane,
each time forcing a re-integration and a re-run of both packs; the wave's F1 finding required one clause restored in
the added registry row; and the takeover itself added one merge-and-verify leg (module B's typed-exit tip + the live
tip re-sync + both packs re-run). Each fit one coder turn. No handover was raised; the verdict was never softened.

## Registry census and hazard dispositions

Census at origin/latest `a8de9c11e` -> tip `91565a1bf`: registry ROWS 1501 -> 1503 (+1 new pack row, +1 superseding
refresh row); distinct pack identities 1320 -> 1321 (+1 `sonic_fixlane_corrections_gate`; the superseding row REUSES
the existing `sonic_rag_health_probe_reverify` identity). Removal sets: ROWS REMOVED = 0 (empty set), IDENTITIES
REMOVED = 0 (empty set). Identities added: `sonic_fixlane_corrections_gate`.
Method: ROWS = the count of lines beginning with a pipe, a space and a backtick; IDENTITIES = the distinct values of the first backticked id on those lines (grep -oP over the first cell, pipe-strip, sort -u).

- H1 (registry truncation / "land as a delta, never a copy") — touches `.agents/tester/PACKS.md`. REFUSED as a vector,
  MITIGATED in the landing: the dirty canonical checkout's PACKS.md is 1034 rows vs origin/latest's 1501 and lacks 411
  pack identities; it was never read into the landing. The landed diff is a pure append, `git diff --numstat` shows
  DELETIONS = 0, and the census above reports both removal sets empty. Evidence: numstat `16 0`; rows/identities
  before/after; removal sets empty.
- H2 (the pack must point at a script that exists at the LANDED sha, proven by RUNNING it) — touches both packs'
  script references. MITIGATED: both packs were RUN at the tip tree (`91565a1bf`) — the fixlane pack rc=0
  `RESULT: PASS (phases 0-7 green, incl. 3b)` in 327 s; the rag pack rc=2 typed OPERATOR-PENDING with
  `RESULT: PASS (legs 1-8 pass; LEG 9 operator-pending …)` in 244 s with every phase green (rc 2 BY DESIGN, item
  3-C); its phase-2 guard proves `tests/manual/rag-health-probe/rag_health_probe_proof.py` resolves at the tip (also
  `git cat-file -e HEAD:tests/manual/...` -> exists). No NEW script was introduced by this lane (the fix is
  self-contained in the pack; the stub and the fixture live in the pack's own `$TMP`).
- H3 (the stale registry row) — touches the `sonic_rag_health_probe_reverify` row. MITIGATED deletion-free: the
  2026-12-21 row and its fences are BYTE-UNTOUCHED (line 7025 sha256 `af94f85f0ddac1b5` == base at every revision in
  the range); a SUPERSEDING row is APPENDED directly after it (block anchored at
  `<!-- sonic-rag-health-probe-reverify-fixture-fix-20261223-begin -->`, PACKS.md line 7028), carrying ALL SEVEN
  front-door elements: the fixture discipline (path/mode 600/lifecycle/keys), the negative leg's rc=2, the
  operator-gate disclosure, the TRUE phase count (0-4), the actual script path, the honest typed verdict (rc 2 /
  OPERATOR-PENDING with the obligation recorded), and — restored by the F1 repair — the stale-⚠ correction: "the
  2026-12-21 row's ⚠ 'UNCOMMITTED ARTIFACT PAIR' warning is STALE — the script is tracked (blob f210999e3, mode 755)
  and this row is committed at this tip". Evidence: `+4/-0` on that block; 0 deletions overall; the correction-clause
  grep-count 1 (line 7029), 0 outside it.

## Pack mapping (registry row -> script path -> phase count -> what each phase proves)

`sonic_fixlane_corrections_gate` -> `test/packs/sonic_fixlane_corrections_gate.sh` -> 8 phases (P0-P7) + the 3b
sub-leg. P0 import guard (daemon resolves inside the tree under test) · P1 canonical gate set, 58 nodes
(no-idle AST predicate 7 + fast-tick 16 + idle-starvation 35) · P2 the delivery file, 27 nodes incl. the 3 named
ari-room ids and the refusal pin · P3 the Phase-0 enumerator gate (exit 0) + the `rag_health_probe` census row
(`idle_policy == "un_gated"`, `idle_policy_source == "call-site"`) · P3b the alias counter-mutation (walker GREEN +
row pin RED + byte-exact restore + fixture digest) · P4 the EFFECTIVE policy at runtime + the no-policy CONTROL default ·
P5 SENSITIVITY A (RED@base -> overlay -> 7 passed -> RESTORE -> RED) · P6 SENSITIVITY B (RED@base -> overlay -> 27
passed -> RESTORE -> RED) · P7 leak checks (diff names, empty fence diff, pinned fixture digest, untagged tip).

`sonic_rag_health_probe_reverify` -> `test/packs/rag_health_probe_reverify.sh` -> 5 phases (0-4) + a TYPED VERDICT
block (281-287). P0 import guard · P1 the four unit suites via the house scrubbed runner (node-count floor >= 235 +
zero-failure) · P2 the STATIC delivery-safety assertion (the harness still REQUIRES `--capture-only` on every
invocation) · P3 the negative pre-leg (no `--env-file` => rc=2, no evidence written) then the 9-leg harness run against
the pack-run loopback TEST TARGET with the run-time fixture env file · P4 the machine-readable evidence JSON (9 legs,
8 pass + LEG 9 operator_gated, 105 checks, no notification sent, scratch confined to /tmp) · VERDICT: rc 2 typed
OPERATOR-PENDING with `RESULT: PASS (legs 1-8 pass; LEG 9 operator-pending — proof incomplete, not failed; typed exit
2 = OPERATOR-PENDING, not the harness argparse rc-2)` + the separate LEG 9 disclosure line.

## Operator obligations (verbatim — LEG 9 stays OPERATOR-GATED and NOT DISCHARGED)

Both the registry row and this handoff carry, VERBATIM:

`proof_complete=false`; LEG 9 operator-gated, 0 invocations; §9.5 operator obligations: install the Leg B unit ·
enable · start the timer · the kill switch for the old timer · the merge-commit advance.

Provenance: the REGISTRY ROW carried this text from commit `4075aa3fd` (module B's typed-exit revision — already
present before this takeover; verified at line 7029: `OPERATOR OBLIGATION (recorded verbatim): …`). This HANDOFF
ADDS it — the previous revision (`4c3fcf152`) predated the item-3-C typed ruling and described the rc-1 verdict
instead. No real send was performed by any lane at any point; `RAG_HEALTH_ALLOW_PROD_ROOM` stays unarmed in
production and armed only inside the pack's own run-time fixture.

## Receipts at the tip `91565a1bf` (developer's own runs, `proc-84ec3ee6` / `proc-b35ec9ef`, 2026-12-24)

Fixlane pack (`timeout 600 bash test/packs/sonic_fixlane_corrections_gate.sh`, default knobs) — rc 0, 327 s
(11:05:15Z -> 11:10:42Z): P0 import guard OK · P1 58 passed 0 failed · P2 27 passed 0 failed (3 named ids + refusal
pin) · P3 enumerator gate GREEN, row `un_gated` / `call-site` · P3b RECEIPT A walker 7 passed 0 failed under the alias
flip -> RECEIPT B row RED (`mutated rag_health_probe idle_policy: 'idle_gated' source: call-site`) -> RESTORE
sha256 == before, row GREEN again, fixture sha256 pinned -> P4 runtime `un_gated`, runtime gate False, CONTROL default
`idle_gated` · P5 1F/6P -> 7P -> 1F/6P (base tree byte-identical) · P6 3F/23P -> 27P -> 3F/23P (base tree
byte-identical) · P7 3 files named, fence diff empty, fixture sha256 pinned, no tag at the tip.
`RESULT: PASS (phases 0-7 green, incl. 3b)`.

Rag pack (`timeout 900 bash test/packs/rag_health_probe_reverify.sh`) — rc **2** (typed OPERATOR-PENDING), 244 s
(11:11:39Z -> 11:15:43Z), all phases GREEN: P0 import guard OK · P1 240 passed (floor 235; 43.09 s) · P2 capture-only
delivery safety asserted · P3 loopback stub on 127.0.0.1:33761 (TEST TARGET), fixture created under
`/tmp/rag-health-reverify-VAoF7S/fixture.env` (mode 600, no real credential, no prod room), NEGATIVE PRE-LEG rc=2,
then LEG 1 39/39 · LEG 2 4/4 · LEG 3 8/8 · LEG 4 9/9 · LEG 5 6/6 · LEG 6 4/4 · LEG 7 27/27 · LEG 8 8/8 · LEG 9
OPERATOR_GATED (0/0, not discharged) -> `SUMMARY pass=8 fail=0 not_proven=0 safety=PASS proof_complete=False` · P4
evidence OK (9 legs: 8 pass + LEG 9 operator_gated, 105 checks, no notification sent, scratch confined to /tmp).
VERDICT: `RESULT: PASS (legs 1-8 pass; LEG 9 operator-pending — proof incomplete, not failed; typed exit 2 =
OPERATOR-PENDING, not the harness argparse rc-2)` then `LEG 9 operator-gated, 0 invocations — a disclosure, not a
not-proven leg; summary.not_proven=0`; rc 2 (item 3-C: the typed code is the lever; LEG 9 is a disclosure, not a
not-proven leg; the PROOF is incomplete, the ROW is not).

Post-run cleanliness: `git status --porcelain` EMPTY in the integration worktree after BOTH packs; the transient
`.venv` symlink removed by each pack's own trap; no scratch worktree left registered (71 worktrees before and after).

Fixture keys (all dummy): `LIGHTRAG_HOST=http://127.0.0.1:<stub port>` (the ONLY key the harness REQUIRES),
`LIGHTRAG_API_KEY=dummy-key-not-real`, `LIGHTRAG_WORKSPACE=` (empty), `LIGHTRAG_TIMEOUT=30`,
`SYSTEM_ENCRYPTION_KEY=<Fernet-shaped dummy>`, `ENSEMBLE_NOTIFY_USER_ENABLED=false`;
`RAG_HEALTH_ALLOW_PROD_ROOM` is NOT set (asserted by the pack).
