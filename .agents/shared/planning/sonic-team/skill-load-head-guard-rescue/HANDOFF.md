# HANDOFF-v2 — the skill-load head guard: RESCUE + LAND the guard and the S1 resolver

**REFRESHED after REVIEW round 1 (`REVIEW: NEEDS-REVISION`) and again after the re-verify wave.**
Round 1's two blocking findings and all five non-blocking findings are closed; the three wording
corrections the reviewer demanded are applied. The re-verify wave then recorded **F1 ABSENT, F2
ABSENT, F3/F4/F5/F7 ABSENT** (fresh reviewer `7fe75fa8`) with `TEST: PASS` (fresh tester
`16158e44`), and left ONE new blocking finding ("one line, in-scope"), one word, and two
documentation items — all applied in the bounded round-3 correction below.
The held-out half (`docs/skill-bodies-s3/**`) remains excluded from the tree AND from the history.

**FIX ROUND 1 ON THE LANDING (2026-12-29) — a fresh reviewer (`9d75a10a`) returned
`REVIEW: NEEDS-REVISION` on the merge tip `8ff46fc58`, and a fresh tester (`955aef36`) returned
`TEST: PASS`.** The single BLOCKING finding — the merge-introduced operator log that named a typed
token which could never be true — is closed below, with a mutation-proven pin. The non-blocking
findings are closed or explicitly recorded as gaps. **The 61 original commits are untouched; the fix
lands as ONE commit ON TOP of `8ff46fc58`.**

**ROUND 2 (2026-12-29) — a fresh reviewer (`32e416ed`) returned `REVIEW: NEEDS-REVISION` and a fresh
tester (`b08a6cac`) returned `TEST: FAIL` on the fix-round tip `548e57ce2`.** The reviewer **CONFIRMED
the round-1 blocking defect is ABSENT** — at the tip the branch logs the resolver's own token, the
guard constant appears in NO executable statement of `inject_explicit_skill` (tokenize + AST both
clean), the word "stale" appears nowhere on that path, and the log's token equals the counter's token in
both refusal cases. **What they found instead was ROUND 1'S OWN OUTPUT**: the gate pack registered
under C4 was **born stale against the commit that adds it** — it pinned the PRE-FIX tip and the
PRE-FIX counts, so it REFUSED (rc 97) / reported FAIL on the very tree it certifies, while the
PACKS.md row claimed "🟢 PASS (rc 0, all legs)". **A false claim on the trunk.** That is closed below,
together with three further defects the re-run exposed. **The 61 original commits and the fix-round
commit are untouched; round 2 lands as ONE commit ON TOP of `548e57ce2`.**

- **Commission:** front door 2293e729, 2026-12-28 — "RESCUE AND LAND AN UNLANDED FEATURE: the
  skill-load head guard", project 83da04de. Lane: sonic-developer (STANDARD path). 10 modules across
  5 phases, 10 `merge --no-ff` merges, 3 bounces, 1 defect the unit introduced (found at integration,
  fixed before the tip was frozen).
- **Base:** `origin/latest` moved NINE times during the commission — `d2a657f5` (the brief's base)
  -> `a93e52b25` -> `cffc72735` -> `5a7290ed` -> `b860158b1` -> `328524e1` -> `511a6e77` ->
  `35118808` -> `b62368120` -> **`1c43437e`** (final) — absorbed in **EIGHT** `--no-ff` merges, one of
  which took TWO advances at once (the anti-treadmill absorb: the baseline-pin-followup lane
  `35118808` plus a further disk-watchdog wave `b62368120`). **NINE trunk advances, EIGHT merges** —
  both numbers are stated with their meanings so the chain is unambiguous. All NINE
  advances are absorbed by `--no-ff` merge (no rebase, no history rewrite). Measured: none of them
  touches any file of this unit — the fourth advance touched only the baseline-pin-properties lane's
  own files (a handoff doc, `test/packs/sonic_agent_defs_checks.py`, a new test helper
  `tests/unit/_prompt_artifact_baseline_prop.py`, and six tests under `tests/unit/agents/` and
  `tests/unit/`), and the FIFTH — the disk-watchdog "no fake zero" lane, 15 files / +2820/-104 — is
  **DISJOINT** from this unit's 24 files (empty set intersection, measured): `daemon/api.py`,
  `daemon/models/disk_watchdog.py`, seven `daemon/services/disk_watchdog/*` files, five new tests
  under `tests/unit/services/disk_watchdog/`, and that lane's own handoff.
- **Integration branch:** `feature/skill-load-head-guard-rescue` — **code tip `b1f0288d9`** (the
  `__all__`-fix merge; its code commit is `74b09c40f`; beneath it the tree-advance merge
  `acb9e8f3b`, the R8 merge `7bf62d6c4`, the M14/M15 merge `8defeef5c`). This HANDOFF's commits sit
  on top and touch ONLY this file, so the code surface under test is `b1f0288d9` whatever the branch
  tip becomes.
- **Integration worktree:** `/home/nea/ensemble-src-wt-skill-head-guard-rescue`
- **Net delta vs the final base `1c43437e`:** **24 files changed, +12672 / -11**, EXCLUDING this
  HANDOFF (this HANDOFF is the 25th file). **The base has now moved NINE times and the unit's own
  delta has stayed EXACTLY the same since the `__all__` fix landed: 24 files, +12672 / -11, against
  every one of those bases.** The last two advances were DISJOINT from the unit's 24 files (empty set
  intersection, measured three ways) and the unit's files are **byte-identical** across them
  (`git diff b1f0288d9..b80402771` over the unit's 24 paths is EMPTY) — which is precisely the fact
  that makes every carry-forward below valid. **Every LIVE figure in this handoff excludes this
  handoff's own length** — a total that includes the file quoting it moves the moment it is written.
  The two HISTORICAL self-referential totals quoted in earlier revisions are named in M12 below, each
  with BOTH trees it spans; neither is a live figure.
- **THE HOUSE NOW HAS TWO HEAD GUARDS — they are DIFFERENT modules and this unit is NOT the
  disk-watchdog's.** This unit lands **`daemon/services/skill_load_head_guard.py`**, the
  **EXPLICIT-LOAD** seam: it compares the body about to be SERVED on the explicit-load path against
  the servable head of the same skill name in a legitimate scope. The **disk-watchdog** lane owns
  **`daemon/services/disk_watchdog/skill_head_guard.py`**, the **disk lane's own** seam, and it is
  NOT part of this unit (it arrived with the fifth trunk advance). The two are related by CONCEPT
  only — both concern a `lane-disk-sweep` head row — and the peer's module does **not** reference the
  unit's pinned row `2f735f66-efa5-48bb-8205-dab404a4ecfd`. **A reader landing this unit should not
  read one as the other.** The one place they meet is the test suite
  `tests/unit/services/disk_watchdog/test_skill_head_guard.py`, which exercises the PEER's module and
  contributes two of this unit's ELEVEN PRE-EXISTING reds (see Known risks 12 and the firm-bar table).
- **Complexity verdict: MEDIUM** — restated in the last section, NOT softened. Module-level flags
  (one `high`, four `medium`, two `low`) are recorded there, not absorbed.
- **STATUS: LANDED ON THE BRANCH — PUSHED, NOT MERGED.** The unit is **PUSHED to the BRANCH ref
  `refs/heads/feature/skill-load-head-guard-rescue`**, which already carries the reviewer-cleared sha
  `0e1153a90` and this handoff's own docs-only commit on top of it — the **CODE surface is unchanged
  from `b1f0288d9` throughout** ✓. **The TRUNK (`origin/latest`) was NOT touched by this commission**:
  it reads `1c43437e` before and after every push ✓ — and the front door's **merge lane** lands the
  branch into the trunk ✓. The release cycle remains FENCED OFF: no tag, no stage, no promote, no
  daemon restart, no `releases/**`, no CHANGELOG edit, no floor re-pin, no force-push ✓. The branch
  was pushed with an EXPLICIT BRANCH REFSPEC
  (`git push origin feature/skill-load-head-guard-rescue:refs/heads/feature/skill-load-head-guard-rescue`)
  and the tip re-verified immediately before each push ✓. **The destination is the BRANCH ref, NOT
  `:latest`** — `:latest` is the TRUNK's destination ref, and pushing into it would fast-forward the
  trunk from this branch instead of handing the branch to the merge lane ✓. **The branch's upstream
  WAS `origin/latest` before the push** — so a bare `git push` would have been REFUSED BY ACCIDENT
  rather than by design — **and it has SINCE been re-pointed** to
  `origin/feature/skill-load-head-guard-rescue`
  (`git branch --set-upstream-to=origin/feature/skill-load-head-guard-rescue`), so the branch **no
  longer tracks the trunk** ✓. **This handoff relies on the EXPLICIT refspec above and NEVER on that
  accident** — the accident is gone now, and the explicit refspec is what made each push safe ✓.

## WHAT THIS UNIT IS — stated honestly

**This unit is the guard PLUS the S1 resolver AND its three live serving wirings.** It is NOT "the
guard half". The reviewer's wording is adopted here, and the earlier phrase "the unit lands the GUARD
HALF ONLY" was INACCURATE and has been removed.

- **The guard (Feature A):** `daemon/services/skill_load_head_guard.py` (2,086 lines at the live
  code tip `b1f0288d9`; it was 2,088 before the `__all__` fix removed two lines) — the
  explicit-load stale-body guard, its marker spec, and the ONE shared head-election rule set.
- **The S1 resolver (Feature C):** `daemon/services/skill_head_selection.py` (1,412 lines) plus
  `daemon/services/skill_class_registry.py` (262) — the head-preferred serving resolver.
- **Its three live serving wirings:** P1 `daemon/services/skill_clone_service.py::clone_on_miss_sync`,
  P2 `daemon/services/skill_injection_service.py::_resolve_servable_sibling`, P6
  `daemon/services/context_messages.py::_build_auto_load_block`. Each can replace the served body
  with another row (possibly in another project) or deliver **nothing**.
- They are entangled through the shared class registry and the two marker specs; they are **not
  separable inside this unit** without a split, and the split was NOT attempted.

**What IS held out** is the third feature: `docs/skill-bodies-s3/**` (12 markdown files) — another
lane's document-only content. See the held-out-half report at the end of `## What changed`.

## Files touched across modules

**The guard half's own commits (cherry-picked onto the trunk base — the unit's foundation):**
`70be5301c` -> `0990d7f01` (Feature A, SEAM 2) · `c601fe86a` -> `ae4f0be6e` (Feature A, correction
pass) · `c297b9926` -> `f4eff8b31` (Feature C, the S1 resolver). The three docs-only commits
(`92dc0412b`, `d340b5f44`, `6351ce9b6`) were **skipped**, not merged-then-deleted.

**Phase 1 — M1 `sghr-m1-guard-delta`** (`feature/sghr-m1-guard-delta` @ `1f0660648` -> `c85de8c2a`):
`daemon/services/skill_load_head_guard.py`, `daemon/services/skill_injection_service.py`.
**M2 `sghr-m2-marker-contract`** (`0064141e2` -> `881e03d47`):
`daemon/services/skill_load_head_guard_markers.json`, `tests/unit/services/test_skill_load_head_guard.py`.
**M3 `sghr-m3-soundness`** (`4109e6b13` -> `3815e85d8`):
`tests/unit/services/test_skill_head_guard_soundness.py` (NEW), `daemon/services/skill_load_head_guard.py`
(PROSE), `daemon/services/skill_load_head_guard_markers.json` (PROSE).
**M4 `sghr-m4-logarity`** (`96a8969e0` -> `59ca91f1a`): `daemon/services/skill_head_selection.py`
(+1 line), `tests/unit/services/test_guard_log_arity.py` (NEW).

**Phase 2 — REVIEW ROUND 1, fix attempt #1 (the single code re-dispatch):**
**R1 `sghr-r1-head-election`** (`f9b49c7f0` -> `59d5af1ec`; bounce `8721237774` -> `03d0cb741`):
`daemon/services/skill_load_head_guard.py`, `daemon/services/skill_head_selection.py`,
`tests/unit/services/test_destructive_marker_spec.py`, `tests/unit/services/test_skill_load_head_guard.py`.
**R2 `sghr-r2-seam`** (`a6526b6db` -> `4d097f4c7`; docstring follow-up `8157907fd` -> `a40e015a1`):
`daemon/services/skill_injection_service.py`, `tests/unit/services/test_skill_guard_composed.py` (NEW).
**R3 `sghr-r3-autoload`** (`1e7592949`; bounce `ad0c290b9` -> `b08597895`):
`daemon/services/context_messages.py`, `daemon/services/skill_injection_metrics.py`,
`tests/unit/services/test_context_messages_refusal_observability.py` (NEW).
**R4 `sghr-r4-callsites`** (`dbf4ae239` -> `022aa774e`): `daemon/services/skill_clone_service.py`,
`daemon/manager.py`, `daemon/services/skill_injection_service.py`, `daemon/services/context_messages.py`,
`tests/unit/services/test_skill_head_belt_at_call_sites.py` (NEW).

**Phase 4 — ROUND 4/5, the final review findings:**
**R7 `sghr-r7-m14-hardening`** (`b8f46b448` -> `62848cda4`, merged as `8defeef5c`; `b8f46b448` is R7's
SOLE PARENT — the true fork point — and `git diff b8f46b448..8defeef5c` is ONE test file, +63/-25): the M14/M15
hardening — the mutation leg's copy fork and the timeout ordering pin.
**R8 `sghr-r8-docstring`** (`23d2953b1` -> `4576d4a18`): the guard module's docstring rewritten to
describe the M14 design instead of the pre-M14 one (docstring-only, proven by an AST comparison with
every docstring stripped).

**Phase 3 — ROUND 3, the bounded mechanical correction (after the re-verify wave):**
**R5 `sghr-r5-tothread`** (`2b1414d34` -> `b497e1586`): `daemon/services/skill_injection_service.py`
(4 lines), `tests/unit/services/test_skill_injection_no_unwrapped_repo_reads.py` (NEW).
**R6 `sghr-r6-alltypo`** (`b61fd710b` -> `6522593ac`): `daemon/services/context_messages.py` (1 word),
`tests/unit/services/test_context_messages_all_agreement.py` (NEW).

**THE UNION — 24 files, +12672 / -11 vs the final base `1c43437e`** (EXCLUDING this handoff,
which is the 25th row below):

| file | delta |
|---|---|
| `daemon/services/skill_load_head_guard.py` | A +2086 |
| `daemon/services/skill_head_selection.py` | A +1412 |
| `daemon/services/skill_class_registry.py` | A +262 |
| `daemon/services/skill_load_head_guard_markers.json` | A +44 |
| `daemon/services/destructive_marker_spec.json` | A +25 |
| `daemon/services/skill_injection_service.py` | M +315/-8 |
| `daemon/services/skill_clone_service.py` | M +91/-2 |
| `daemon/services/context_messages.py` | M +227/-1 |
| `daemon/services/skill_injection_metrics.py` | M +88 |
| `daemon/manager.py` | M +7 |
| `scripts/maintenance/disk_class_budget.py` | M +86 |
| `tests/unit/services/test_skill_load_head_guard.py` | A +2626 |
| `tests/unit/services/test_skill_head_guard_soundness.py` | A +997 |
| `tests/unit/services/test_skill_head_selection.py` | A +721 |
| `tests/unit/services/test_guard_log_arity.py` | A +665 |
| `tests/unit/services/test_skill_head_belt_at_call_sites.py` | A +622 |
| `tests/unit/services/test_skill_injection_no_unwrapped_repo_reads.py` | A +636 |
| `tests/unit/services/test_context_messages_all_agreement.py` | A +277 |
| `tests/unit/services/fixtures/lane_disk_sweep_head_2f735f66.md` | A +562 (the pinned head body, verbatim) |
| `tests/unit/services/test_context_messages_refusal_observability.py` | A +326 |
| `tests/unit/services/test_skill_guard_composed.py` | A +232 |
| `tests/unit/services/test_destructive_marker_spec.py` | A +205 |
| `tests/unit/services/test_skill_class_registry.py` | A +148 |
| `tests/unit/services/fixtures/lane_disk_sweep_head_2f735f66.meta.json` | A +12 (the RICHER sidecar) |
| `.agents/shared/planning/sonic-team/skill-load-head-guard-rescue/HANDOFF.md` | A (this file) |

**The 24 numeric rows above sum to exactly `+12672 / -11` — the caption's figure — re-derived
against `git diff --numstat 1c43437e 3dd5efe5b` with this handoff excluded. The caption and these
rows cannot disagree: both are stated against the same base (`1c43437e`) and the same exclusion
(this file), so neither moves when this handoff is edited.**

**NOT touched, deliberately:** `docs/skill-bodies-s3/**` (12 files, held out) · any `agents/**` prompt
artifact · any `.sql` migration · `releases/**` · `CHANGELOG` · `.env` · any version pin ·
`daemon/constants.py` (content-SHA256 sealed).

**Every test file in the diff is `A` (added).** Verified on the code tip `b1f0288d9` (this
handoff's docs-only commits sit on top of it and add no test file): **13** test paths (11 test
modules + 2 fixtures), **NO** modified, renamed or deleted pre-existing test. The only
pre-existing-file edits are production files.

## What changed

### FIX ROUND 1 (2026-12-29) — the merge-introduced refusal log named a token that could never be true

**THE DEFECT.** In the merge-introduced explicit-load path (`daemon/services/skill_injection_service.py`),
the "found but REFUSED" branch logged a WARNING that HARD-CODED `SKILL_STALE_DESTRUCTIVE_HEAD` and
said "head-preferred selection refused delivery of the stale body". That token is the **GUARD
half's** (`skill_load_head_guard.py:825`), and the guard returns an ENVELOPE — never `None` — so it
can never reach that branch. The S1 resolver mints only `destructive_head_scope_isolation_break` and
`destructive_head_unavailable`; the clone path also returns `None` for a NON-SERVABLE row with no
servable sibling (`clone_on_miss_non_servable`). On every one of those paths the body is NOT stale,
and the operator log, the refusal counter and the P6 site disagreed.

**THE FIX — REPORTING ONLY; THE ENFORCEMENT IS UNCHANGED.** `SkillCloneService` now carries the typed
refusal OUT: a frozen `SkillCloneRefusal(reason, detail)` value object, a NEW
`clone_on_miss_sync_with_refusal(...)` returning `(row, refusal)`, and `clone_on_miss_sync` — whose
signature and return type are UNCHANGED — delegating to it. The injection service asks for the refusal
as well as the row and logs the TRUE typed token with a cause consistent with it:
`typed token=destructive_head_unavailable` / `destructive_head_scope_isolation_break` /
`clone_on_miss_non_servable`, NEVER `SKILL_STALE_DESTRUCTIVE_HEAD`, and never the word "stale" on
this path. **The log now AGREES with the counter that recorded it** (`record_refused` for the
resolver's token, `record_deactivated_refused` for the non-servable token). **NO new DB read** was
added (the async-only read floor of 3 still holds) and no production file other than the two named
above was touched.

**THE PIN.** `tests/unit/services/test_skill_injection_refusal_token.py` — **9 nodes**, driving the
REAL `SkillCloneService` and the REAL `resolve_for_serving` (the reviewer's repro: a
`lane-disk-sweep` `ab_testing` arm, servable, with NO ACTIVE head, whose body lacks the protection
markers). It asserts the WARNING carries `destructive_head_unavailable`, never
`SKILL_STALE_DESTRUCTIVE_HEAD`, never "stale"; that the log's token EQUALS the counter's token; and a
SOURCE-LEVEL tripwire (tokenize + AST over `inject_explicit_skill`) so the constant cannot come back
silently. **MUTATION-PROVEN — AND THE NUMBERS RE-DERIVED IN ROUND 2 (the two verdict blocks DISAGREED
on the second mutant; MY measurement wins):** restoring the old hard-coded
`SKILL_STALE_DESTRUCTIVE_HEAD` log turns **6 of the 9** nodes RED (the 6: the two token assertions, the
two counter-agreement assertions, the AST-clean assertion and the "never names the guard token"
assertion); dropping the refusal threading turns **4 of the 9** RED (the 4: the two token assertions
and the two counter-agreement assertions). **Round 1's "3 RED" for the threading-drop variant was
WRONG — it is 4** (the fresh tester's number), re-measured on a `git archive` scratch copy of the tip.

**THE TWO SIBLING SITES — MEASURED, NOT REACHED, LEFT ALONE.** The two neighbouring log sites ("no
servable row carries this name (the resolved row is retired)" and "the row carries a declared
disposition and no servable sibling exists") are **NOT reachable from the resolver-refused path**:
the refusal branch returns `(None, [])` BEFORE the gate that reaches them, and the clone service
never returns a non-servable row. They were therefore left UNCHANGED — churn without a defect behind
it would have been churn.

**THE OTHER REVIEW ITEMS IN THIS ROUND.**
- **C2 (the stale auto-load pin):** the class `TestTheAutoLoadPathIsUnchanged` asserted an invariant
  that was FALSE against the landed tree (the merge DID change the auto-load path — the P6 S1
  selection). Its three assertions were kept VERBATIM and at full strength; the class docstring and
  the section banner were restated to the truth; the class was RENAMED
  (`TestTheAutoLoadPathKeepsItsOwnGuard` — the old NAME was the false claim); and the TRUE invariant
  is now ENFORCED by 2 new nodes (the auto-load path reaches the shared head ELECTION via
  `skill_head_selection`, and the election it reaches IS the guard half's own predicate). No
  pre-existing assertion was weakened or deleted. File: **92 -> 94 passed, 0 failed**.
  **ROUND 2 — THOSE 2 NEW NODES NOW ASSERT THE CALL OVER CODE, NOT OVER SOURCE TEXT.** The re-verify
  reviewer measured that they were TEXT-SATISFIABLE: with the `resolve_for_serving` CALL removed from
  `_head_preferred_auto_load_row` (docstring + import kept), all 5 nodes of the class stayed GREEN.
  They now parse the AST of `daemon/services/context_messages.py` and assert the seam CONTAINS A CALL
  to the shared resolver, so the same mutant turns **BOTH** of them RED (measured: 2 failed / 3 passed
  in the class — the 3 ORIGINALS still GREEN, and **AST-verbatim-identical** pre/post, machine-checked
  with `ast.dump`). The file stays at **94 nodes** and the 11-suite set at **230 passed / 1 skipped**.
- **C4 (the gate pack) — ROUND 2: THE PACK WAS BORN STALE AGAINST THE COMMIT THAT ADDS IT, and that
  is closed.** The re-verify reviewer (`32e416ed`) measured the round-1 pack REFUSING on the very tree
  it certifies: it pinned the PRE-FIX tip (`TIP_SHA=8ff46fc58`) and the PRE-FIX counts, so
  `bash test/packs/skill_load_head_guard_base_tip_parity.sh` exited **97** at the preflight
  (`PREFLIGHT REFUSAL: TIP tree HEAD 548e57ce2... != pinned 8ff46fc58...`) while the PACKS.md row
  claimed "🟢 PASS (rc 0, all legs)" — **a false claim on the trunk**. Closed:
  1. **THE TIP PIN IS NOW NON-SELF-REFERENTIAL.** `TIP_SHA` pins the tip's **ANCESTOR**
     (`548e57ce2de166b1cfa936622b7613f15d9a8619`) and the preflight accepts the tip when
     `git merge-base --is-ancestor "$TIP_SHA" "$TIP_HEAD"` succeeds — so the pack PASSES on the commit
     that adds it AND on any LATER commit, while a wrong or moved tree still REFUSES. Re-pinning the
     sha to the adding commit would have shipped the SAME defect with a new number. `BASE_SHA` stays
     an EQUALITY pin (the base never moves); `TIP_SHA=` / `BASE=` overrides still work; the tip tree is
     now DERIVED from the pack's own location — the tree that CARRIES the pack.
  2. **THE COUNT PINS NOW CARRY THE MEASURED VALUES:** L1 and L5 expect
     `passed=230 failed=0 skipped=1 errors=0` (**231 collected** — the C2 restatement's two nodes) and
     the L2 collection delta is PINNED at **231**; the doc header states the same.
  3. **THE PACK'S L3 ANCHOR WAS A COIN FLIP** — the `work_router` family is red 6/6, 4/6 or **0/6**
     depending on the lane's load, and WHICH family carries the reds moves too, so the gate was RED for
     ENVIRONMENTAL reasons. It now gates on **EXECUTION**: both legs must have executed EVERY
     disputed node, the two serial red sets must be IDENTICAL, and a leg that produced ZERO counts
     FAILS LOUDLY instead of comparing empty sets. The `work_router` count is now REPORTED, not gated.
  Plus two more defects the re-run exposed: the repo pins pytest `timeout = 30`, so a loaded lane pushes
  a legitimate node past 30 s and pytest-timeout kills the whole run with NO summary line (that was the
  runner lane's real failure mode — now `--timeout 300` per leg); and the pack's EXIT trap DELETED ITS
  OWN EVIDENCE on a FAIL (the scratch is now PRESERVED on any non-zero exit, and its path printed).
  **MEASURED: `RESULT: PASS (all legs)`, rc 0** — three consecutive runs with byte-identical counts;
  the refusal half re-measured at **rc 97** naming both shas; L1 **230/1/0**; L2 tip **2074 passed /
  11 failed / 3 skipped** (2088) vs base **1845 / 11 / 1** (1857), net-new reds **0**, base-only **0**,
  red sets identical and EQUAL to the 11 base-proven reds node-for-node, collection delta **231**; L3
  **12 disputed nodes EXECUTED on BOTH serial legs** with IDENTICAL red sets (4 each); L5 **230/1/0
  GREEN**; L4 mutant **15 failed / 215 passed / 1 skipped RED**; L6 census **rc=0, stdout 0 B, stderr
  0 B** + payload **rc=0, 140 passed / 0 failed / ALL PASS**; byte-identity unchanged across all runs.
  The pack measures PINNED trees and REDS if the trunk later fixes one of the 11 pre-existing reds —
  drift means re-derive, not suppress.

**THE FIVE-TREE BYTE-IDENTITY PROOF — no production file moved across the last three rounds. (THE
FIVE TREES BELOW ARE HISTORICAL: they are the pre-absorb, pre-fix trees. The LIVE code tip's own
`daemon` / `scripts` tree ids are stated below and in the provenance table.)**
Reproduced by the developer directly from the object store (`git rev-parse <tree>:daemon` and
`git rev-parse <tree>:scripts` — the tree-object ids of those two directories), on FIVE trees:

| tree | `daemon` tree id | `scripts` tree id |
|---|---|---|
| `b8f46b448` | `43cfe884b0562ef7d5acd4ee40d41766ff968e2b` | `3c0dd19dbe2ba72b2c9413ffae5daabdae996daa` |
| `c125de972` | `43cfe884b0562ef7d5acd4ee40d41766ff968e2b` | `3c0dd19dbe2ba72b2c9413ffae5daabdae996daa` |
| `23d2953b1` | `43cfe884b0562ef7d5acd4ee40d41766ff968e2b` | `3c0dd19dbe2ba72b2c9413ffae5daabdae996daa` |
| `7bf62d6c4` | `43cfe884b0562ef7d5acd4ee40d41766ff968e2b` | `3c0dd19dbe2ba72b2c9413ffae5daabdae996daa` |
| `0b66c7095` | `43cfe884b0562ef7d5acd4ee40d41766ff968e2b` | `3c0dd19dbe2ba72b2c9413ffae5daabdae996daa` |

**All five are byte-identical in `daemon/` and in `scripts/`.** The M14/M15/R8 work therefore touched
**NO production file at all** — it is confined to ONE test file
(`tests/unit/services/test_skill_injection_no_unwrapped_repo_reads.py`). The five trees are the
round-3 handoff commit (`b8f46b448`), the **FIRST** trunk-advance merge (`c125de972`, base
`b860158b1`), the round-4 handoff (`23d2953b1`), the **R8** merge (`7bf62d6c4`) and the round-5
handoff (`0b66c7095`) — so the identity is not an accident of adjacent commits. **The M14/M15 merge
`8defeef5c` is NOT among the five but carries the SAME `daemon` hash `43cfe884…`** (it touched one
test file only). **The SECOND trunk-advance merge `acb9e8f3b` (base `328524e1`) carries `daemon`
`89c8ef15…`** — it brought the disk-watchdog lane's files in — and **the THIRD, `b80402771` (base
`511a6e77`), carries `daemon` `e4ec5124…`** (the R1/R3 wave's own daemon files), and the FOURTH,
`d25541e67` (base `b62368120`), carries `daemon` `65bd19c7…` — and the FIFTH, `3dd5efe5b` (base
`1c43437e`), carries `daemon` `65bd19c7…` too (the ninth advance touched no `daemon/` file). **The
unit's OWN
code tip `b1f0288d9` still carries `daemon` `8a06b530…`** (the `__all__` fix's two deleted lines) and
that commit is UNTOUCHED, with `scripts/` still `3c0dd19d…` on every one of those trees. *(The reviewer's own push-gate leg reached the same
hashes independently; the developer's reproduction is the table above.)*

**NOT VERIFIABLE (h) — and now re-verified.** That review did **not** fetch `origin/latest`; it took
the base **as given**. The developer has now re-checked it independently:
`git ls-remote origin refs/heads/latest` -> **`b860158b1724e05323a05211b2326a1971254ef2`** — the
same base this handoff used at that time, and it **IS** an ancestor of both `origin/latest` and the
code tip `7bf62d6c4`. **The trunk has since moved ONCE MORE, to `328524e1`** (the disk-watchdog "no
fake zero" lane, 15 files / +2820/-104), re-checked and absorbed by the developer — who COULD reach
the remote, which that review could not — and every base-bound figure below is re-derived against
`328524e1` and the code tip `b1f0288d9`. **The trunk has moved ONE MORE TIME SINCE, to
`511a6e77`** (the disk-watchdog R1/R3 fix wave: 18 files / +2960/-284 — `daemon/models/disk_watchdog.py`,
seven `daemon/services/disk_watchdog/*` files, nine tests under `tests/unit/services/disk_watchdog/`
(four of them new), and an AMENDED handoff for that lane), re-checked and absorbed by the developer.
**The trunk has moved THREE times since, to `35118808` (the baseline-pin-followup lane: 10 files, +1465/-35
— a canonical REGISTRATION-RATIONALE-CANONICAL block, a non-tautological registration-rationale
agreement check, consumer sites pointed at the canonical statement, and its HANDOFF-v2) and then to
`b62368120` (a further disk-watchdog wave: 11 files, +1932/-333)**, both absorbed IN ONE MERGE, and
**every base-bound figure below is re-derived against `b62368120`** — and the unit's own 24 files are
byte-identical across all three (measured for each advance separately: the intersection with the
unit's 24 files, its 13 test paths and its 11 production paths is EMPTY for each). **The ninth advance
(`b62368120` -> `1c43437e`, 6 files / +622/-286 — two baseline-pin handoff docs, a new
sonic-tester-results.md, `test/packs/sonic_agent_defs_checks.py`,
`tests/test_chart_image_delivery_e2e.py` and `tests/unit/test_anomaly_report_duty_prompts.py`) touches
NO `daemon/` file, which is why the base's `daemon` tree id is UNCHANGED by it.**

### What the guard does

On the **explicit** skill-load path (`<meta>` / `load_skill`), the seam asks: *is the body I am about
to serve the servable head of this skill name, in a legitimate scope?* The comparison base is the
servable head — max `generation` among rows with the same name, in a legitimate scope, passing the one
servable predicate (`is_servable_skill`). Three-class scope: `same-scope` / `system-default`
(`__system_default__`) / `other-project`; a head in ANOTHER project is never elected as the reference
body — it is REPORTED distinctly (`cross_scope_isolation`), never silently dropped. A mismatch is a
different generation OR the same generation with a different body digest (the digest comparison is the
backstop: 32 of 37 measured real mismatches carried no parseable `version:`). The verdict is **WARN by
default** (operator-visible event + counter; the load CONTINUES unchanged) and a narrow typed **REFUSE**
(`SKILL_STALE_DESTRUCTIVE_HEAD`) only when the served body is stale AND the skill name is in the
explicit destructive registry. It never raises into the load path, never writes to the store, never
mutates the observed row.

The defect it addresses: `inject_explicit_skill` resolves by NAME and pins `generation=0` (via
`SkillCloneService.clone_on_miss_sync`), so after a name evolves the explicit path keeps serving the
stale `generation=0` body silently (anomaly `a119fba9`). Measured origin of the work: the 2026-12-23
incident in which a destructive disk-reclaim lane was served lane-disk-sweep v1.3.0 (row `7f4dddbb`,
`ab_testing`, generation 1) instead of the active head `2f735f66` (v1.12.0, generation 10), carrying
only 2 of the 10 STEP-0 protection markers and no self-check section.

### THE FIX ROUND — every finding closed

**F1 (BLOCKING) — the two halves elected the reference head by DIFFERENT rule sets. CLOSED.**
The guard applied the P5 open-A/B belt and no status rule; the resolver applied `status=='active'` and
no belt. With a skill in an open A/B group the belt excluded BOTH A/B rows, the guard's head fell back
to the stale `generation=0` clone, and the resolver-delivered arm became `generation_mismatch` -> the
guard TYPED-REFUSED a body the resolver had deliberately upgraded.
The fix is **ONE shared rule set in ONE home**: the guard's `is_shared_head_candidate` (servable +
not-excluded-from-injection + the P5 belt + an optional `active_only` flag), which BOTH halves elect
through — the resolver delegates via `_is_head_candidate(active_only=True)`. There is no second copy
of the rule anywhere, and no import cycle (AST-pinned).
The **ruling-A reconciliation** is the load-bearing part: the guard's typed refusal is now
**DIRECTION-AWARE** — a served body NEWER than the head (`generation_delta < 0`) is the cohort running
forward, so it is REPORTED and **never refused**; backward/divergent still refuse. That closes the
reviewer's harm unconditionally, before any call-site wiring.
Then R4 made the resolver's belt **LIVE at the three production call sites** (P1 `skill_clone_service`,
P2 `skill_injection_service`, P6 `context_messages`), because R1 disclosed that its acceptance only
held when the repositories were passed by hand — in production P1/P2/P6 passed neither. P1 needed an
optional keyword-only `ab_test_repo` on `SkillCloneService` (default `None` => today's exact
behaviour) plus ONE construction line in `daemon/manager.py`; P2 already held `self._ab_test_repo`;
P6 reads `manager._skill_ab_test_repo`. The manager init order is verified in the tree and pinned by a
test (`_skill_ab_test_repo` is created at `manager.py:3122`, inside the same block that constructs the
clone service at `:3255`).

**F2 (BLOCKING) — the guard could not observe the BACKWARD case. CLOSED.**
The resolver ran BEFORE the guard observed (`served=selected`), so the guard's
`SKILL_STALE_DESTRUCTIVE_HEAD` was unreachable for the backward case that motivated the arc and its
mismatch counter/event never fired for it. The seam now captures the **pre-selection** body (the row
the name resolution started from, before the servable gate / S1 resolution substitutes it) and hands
it to the guard as `pre_selection_body`. The guard compares it against the **same** elected head in
**one** resolution, emits its own detection line (event `skill_explicit_load_pre_selection_mismatch`),
and carries it on the report as `pre_selection_outcome` / `pre_selection_mismatch_kind`. The
guard's `refusal` remains about the **served** body only — a stale pre-selection body never refuses a
fresh served body.

**F3 (REQUIRED) — the composed test. DONE.**
`tests/unit/services/test_skill_guard_composed.py` goes END-TO-END through `inject_explicit_skill`
**with the clone service wired** (the guard's own end-to-end tests use `make_service(skill_repo=repo)`
and never put S1 in the chain; the S1 tests call the resolver directly — so neither half alone could
observe the arc's case). It asserts the FRESH body is delivered (`ids == ["gen3"]`) AND the stale-body
detection is recorded (`get_head_mismatch_total() >= 1`).

**F4 — the refusal was opaque. BOTH halves CLOSED.**
P1: the operator log said *"Skill 'X' not found in project ... or skill bank"* for a skill that WAS
found and was REFUSED. It now distinguishes **found-but-REFUSED** (naming the typed token and the
reason) from **not found**. The agent-visible refusal envelope text is unchanged.
P6: the auto-load row was dropped **silently**. It is now dropped with an operator-visible WARNING at
the drop site naming the skill, the scope and the refusal's own S1 reason — never a "not found" story —
and the counter is homed in `daemon/services/skill_injection_metrics.py`, the codebase's own home for
that shape. What is SERVED is unchanged (fail-closed) and the agent-visible block is byte-identical.

**F5 — an undisclosed hot-path cost. CLOSED, with its cost stated.**
`gather_family_rows` issued the cross-scope `list_by_name_all_scopes` query BEFORE the registry gate —
a cross-scope query per auto-load skill, for every skill, on every message. The gather is now gated on
`is_destructive_class_skill`, so a non-registry skill never pays it.
**THE STATED COST:** a non-registry skill loses its cross-scope classification entirely (no
`head_unavailable_no_scope_head` other-scope tail, no `OTHER_PROJECT` classification) — warn-only
observability. S1 never changed such a selection, and the guard's own cross-scope reporting is
unaffected.

**F6 — the belt blocked the event loop. CLOSED.** The P5 belt called the **sync** `get_by_group` /
`get_ab_variants` from the guard's async path; the guard now resolves through `asyncio.to_thread`.
The "both repos required" rule and the "a failure inside `is_open_ab_shadowed` degrades to
not-shadowed" rule are unchanged and pinned.

**F7 — the marker-spec token was split across two modules. CLOSED.** The guard emitted
`marker_spec_unavailable` while the resolver's internal helper returned `unresolved-by-seam`. Both now
use `marker_spec_unavailable`. The assertion that pinned the old literal lived in
`tests/unit/services/test_destructive_marker_spec.py` — a file **NEW in this unit**, so unifying it
touched no pre-existing test.

### The defect this unit INTRODUCED — found at integration, fixed before the tip was frozen

`daemon/services/skill_head_selection.py::_resolve_rows` (the S1 resolver's R8 branch) logged the
served-head verdict with a format string carrying **ten `%s` conversions and nine positional
arguments**, and the arguments were **misaligned from position 6** — `scope=%s` consumed
`scope_class`, so the real serving scope was never printed. The fault was not cosmetic:
`resolve_for_serving` is fail-soft, so the emit-time `TypeError` was swallowed and the resolution
silently degraded to `reason=resolution_error` / `action=SERVE_SERVED` — **the resolver stopped
resolving without saying so**. It was also **order-dependent**: the INFO branch only formats when the
module logger is enabled, so the defect surfaced only when a sibling suite had already turned INFO
logging on (6 reds of `test_skill_head_selection.py` in a full-directory run; the suite passed in
isolation).
This defect is **introduced by the landing, not inherited**: `daemon/services/skill_head_selection.py`
does not exist on `origin/latest` (measured: 0 hits); the file arrives with this unit. The fix is one
inserted argument — `project_id` as the sixth argument, so `scope=%s` consumes the serving scope
(`project_id` IS the serving scope in that module; every other envelope there passes
`serving_scope=project_id`, and there is no variable named `scope` anywhere in the file). The format
string, the log level and every other statement are untouched.

### A regression the FIX ROUND introduced — caught at integration, fixed

R2's seam capture made the mismatch counter read **2 instead of 1** in two of the guard's own rows:
the pre-selection body and the served body were the **same** stale row, so one physical staleness was
observed twice. Neither module could see it alone (R1's branch was green because R2's seam was not
merged into it). The counter now counts **LOADS with a mismatch**, at most one bump per explicit load:
the pre-selection EMIT is suppressed when the served verdict is already a mismatch, and KEPT otherwise
(the backward case, where the pre-selection observation is the only evidence). The report fields stay
computed and truthful. **No assertion was changed** — the implementation was.

### ROUND 4 — the final minor findings (the round-3 review came back `REVIEW: PASS`)

The round-3 review returned **`REVIEW: PASS`** (reviewer `aed10228`) on the round-3 tip: P1 ABSENT,
P2 ABSENT, P3 DISCLOSED correctly with no "one shared rule" overclaim, P4 CORRECTED — and, the part it
laboured over, **BOTH NEW GUARDS PROVEN CAPABLE OF GOING RED**. It re-ran the guard's own AST functions
**in memory** against the tip's file: method scope **3 reads / 0 violations** (floor 3, exactly met),
class scope **5 reads / 0 violations** (floor 5, exactly met, covering the A/B reads at `:1699` and
`:1750`); and it **executed** the mutation helper to get **"3 reads / exactly 1 violation"** with the
read count unchanged. It confirmed the child-process ordering (inner 180 < parent 280 < mark 300),
the atomic write + sha256 byte-identical restore, the in-memory scratch copy for the `__all__` typo,
the `context_messages.__all__` = 59 entries / 0 missing / 0 duplicates against 113 module-level
public names (re-derived at the code tip `b1f0288d9`), the split
3/3, 13 test paths all `A`, and the acyclic import graph
`skill_class_registry <- skill_load_head_guard <- skill_head_selection <- {clone_service, context_messages}`.
It left four MINOR findings, all now closed:

**M12 — the self-referential delta. CLOSED.** The handoff's total included the handoff itself, so
writing the number moved it. **The two historical totals, each with BOTH trees it spans:**
- **`+13357`** — written at `c125de972`, where the handoff was **793** lines (12564 + 793). The very
  commit that wrote it, `b8f46b448`, grew the handoff to **799** lines, so the quoted total was stale
  by **6** lines (the total at `b8f46b448` was **+13363**).
- **`+13401`** — written when the handoff was **799** lines (12602 + 799). The commit that wrote it,
  `23d2953b1`, grew the handoff to **888** lines, so that quoted total was stale by **89** lines (the
  total at `23d2953b1` was **+13490**).

Both are HISTORICAL and are recorded here only as the record of the trap. The delta is now stated
**excluding this handoff** (**24 files, +12672 / -11**, EXCLUDING this handoff, which is the 25th
file). A total that includes the file quoting it cannot be quoted honestly — it moves the moment it is
written — so no LIVE figure in this handoff is stated that way.

**M13 — the stale size figures. CLOSED.** The complexity section quoted the ROUND-2 figures —
**23 files, +12271/-11, measured on `a40e015a1` vs base `cffc72735`** — a total that INCLUDED this
handoff, and it put that tree's `tests/` delta at "~5,700" lines when the measured value there was
**+7,116**. The tree actually carries **24 files, +12672 / -11** vs the final base `1c43437e`
(excluding this handoff) with **`tests/` at +8,029 lines**. The stale figures UNDERSTATED the size, so the MEDIUM verdict now
rests on a bigger unit than the earlier text claimed — the correction makes the call MORE conservative,
not less. The verdict is unchanged and NOT softened.

**M14 — the mutation leg wrote to the REAL production file. CLOSED (the copy fork was taken).**
The hazard: under SIGKILL or a default SIGTERM neither `finally` nor `atexit` runs, and this host's
RAM-guard sweep kills process trees, so a kill inside the seconds-wide mutation window could strand a
MUTATED production file in the worktree (the committed tip would be unaffected, but the hazard was
real). **THE PREFERRED FORK WAS TAKEN, and the guard's teeth are unchanged.** The guard now resolves
its target from `SGHR_GUARD_ROOT`, **defaulting to the REAL repository root** so normal
(non-mutation) operation still asserts against the real production file; the mutation leg builds a
SCRATCH tree, COPIES the production file into it, and points the env var there — so both the AST scan
and the mutation operate on the COPY and **the real production file is never opened for writing by any
path**. The measurements are unchanged: **3 reads / 0 violations clean** and **3 reads / EXACTLY 1
violation** after the mutation, with the read count unchanged, and the real file's sha256 verified
identical before and after. The fallback (leave the leg as is and disclose) was NOT needed.

**M15 — the timeout ordering was unpinned. CLOSED (a strengthening).** Raising the inner timeout
above the parent's 280 would silently re-open the stranded-mutation window the child-process design
exists to close. The inner and parent timeouts are now NAMED module constants (values unchanged) and
the behavioural test ASSERTS the ordering, reading the MARK from
`request.node.get_closest_marker("timeout")` rather than a duplicated literal, with a message naming
the invariant and the consequence of breaking it.

### ROUND 3 — the bounded mechanical correction (after the re-verify wave)

The re-verify wave on the pre-fix tip `a40e015a1` returned `REVIEW: NEEDS-REVISION` (fresh reviewer
`7fe75fa8`) and `TEST: PASS` (fresh tester `16158e44`). The reviewer recorded **F1 ABSENT, F2 ABSENT,
F3/F4/F5/F7 ABSENT** — every substantive finding of the fix round independently verified closed —
and left ONE new blocking finding, which it called "one line, in-scope", plus one word and two
documentation items. This round applies exactly those, and nothing else.

**P1 (BLOCKING) — two unwrapped synchronous DB reads on the event loop. CLOSED.**
`daemon/services/skill_injection_service.py:129-131` states the module's own contract: *"Async-only.
All public methods are `async`; sync DB / repository calls go through `asyncio.to_thread`"*. Every
other repository read in `inject_explicit_skill` was already wrapped; EXACTLY TWO were not, and both
are `self._skill_repo.get_by_name(project_id, skill_name, 0)` — a SQLAlchemy `Session` + SELECT
executed directly inside the `async def`:
  * P1a the pre-selection capture (introduced by the fix round for F2), and
  * P1b the "was found but REFUSED" existence check.
Both now call `await asyncio.to_thread(self._skill_repo.get_by_name, project_id, skill_name, 0)`.
Both `try/except Exception` blocks keep the same comments, bodies and `except` clause. The diff is
**4 lines**; no other statement moved.
**THE GUARD:** `tests/unit/services/test_skill_injection_no_unwrapped_repo_reads.py` — **636 lines at
the code tip `b1f0288d9`** (it was **574** lines at `b497e1586`; the growth is R7's hardening plus
R8's docstring) —
(a) a STATIC AST walk of `inject_explicit_skill` asserting that every `self._skill_repo.<x>` /
`self._ab_test_repo.<x>` reference is the callable argument of an **awaited** `asyncio.to_thread(...)`;
a directly-invoked read is a violation. It asserts on **3** repository reads (method scope) and **5**
(class scope, including the two A/B reads in `_select_ab_variant`), and the counts are FLOORS so a
seam that stops reading cannot go vacuously; (b) a BEHAVIOURAL mutation leg that unwraps ONE wrap back
into a direct call (AST-driven, valid Python) and proves the guard goes RED, then restores the tree
**byte-identically** and re-verifies GREEN. The mutation+restore pair runs in a **CHILD PROCESS** —
pytest's `timeout_method="thread"` kills via `os._exit(1)`, which unwinds no `finally` and runs no
`atexit`, so a test-owned mutation can never strand a mutated hot-path file. The write is atomic
(temp + `os.replace`); the leg carries `no_xdist`.
**MUTATION PROOF:** clean = 3 reads / 0 violations; mutated (line 1103 unwrapped) = 3 reads /
**1 unwrapped** -> guard RED (rc=1, marker "UNWRAPPED repository read"); after restore -> GREEN
(rc=0), tree sha256 identical. The parent was killed mid-mutation to confirm the tree still restores.
**BEHAVIOURAL PROBE:** with a thread-recording repository double, on-event-loop reads go **2 -> 0**
(the refusal path) and **1 -> 0** (the clone-absent path) with the read COUNT unchanged; both
`except Exception` blocks still catch a repository fault.

**P2 (MINOR) — the `__all__` typo. CLOSED.** `daemon/services/context_messages.py:3780` exported
`"reset_auto_load_dropped_totals"` (PLURAL) while the symbol is defined and imported as
`reset_auto_load_dropped_total` (SINGULAR), so `from daemon.services.context_messages import *`
raised `AttributeError`. One word; no other `__all__` entry, no import, no reformat; the file's line
count is unchanged (3783). **Verified on the merged tree: 59 `__all__` entries, 0 missing, and the
star-import binds all 59.**
**THE GUARD:** `tests/unit/services/test_context_messages_all_agreement.py` — 5 legs: every `__all__`
name exists as a module attribute (**all 59** checked, not a spot check); the real `import *` binds
every exported name; the auto-load reset is exported under its DEFINED name; the production source
carries no misspelling (AST-level `__all__` == runtime `__all__`); and an always-on mutation leg that
plants the original typo in a **scratch copy** of the source (the production file is never opened for
writing) and shows the guard red. **MUTATION PROOF:** green 5/5 -> typo planted -> RED 5/5 -> restored
byte-identically (sha256 identical before and after) -> green 5/5.
**MEASURED, NOT PAPERED OVER:** the REVERSE direction does NOT hold and was **not** asserted — the
**`context_messages.__all__`** is a curated EXPORT list (**59** exported names against **113** public
module-level names — the RUNTIME `dir(module)` count, re-derived at the code tip `b1f0288d9`).
A different measure is the AST count of that module's OWN definitions, **92**, whose **counting rule
is now stated explicitly: 92 = 54 module-level FUNCTION definitions + 1 module-level CLASS definition
+ 37 module-level ASSIGNMENTS, with imports and annotated assignments excluded** — re-derived at the
code tip `b1f0288d9` and identical at `b497e1586` and `c125de972`. **54** are deliberately not
exported, including stdlib imports and internal helpers such as
`record_auto_load_dropped` and `reset_auto_load_dropped_total` itself). The gap is recorded in the
test file's docstring rather than papered over by widening the assertion.

### WHAT WAS RE-DERIVED during the replay (resolved by intent, not by taking a side)

The archived delta is a **unique +226/-158 working-tree layer** reachable from **NO git ref**; it
survived only as a patch file. It applied cleanly to 2 of its 4 files and conflicted on 2.

1. **The delta's re-added local destructive-class map was DROPPED.** The patch re-introduces
   `DESTRUCTIVE_SKILL_CLASS_EXECUTES`, `DESTRUCTIVE_SKILL_CLASS_DELEGATING`,
   `DESTRUCTIVE_CAPABILITY_UNCLASSIFIED`, `DESTRUCTIVE_CAPABILITY_UNKNOWN_WITH_IDIOMS`,
   `classify_destructive_capability` and `destructive_class_keys` into `skill_load_head_guard.py` —
   while its own comment says the map "now lives in `daemon/services/skill_class_registry.py` — the ONE
   enumeration surface, imported by this module and by the selection resolver". The tree ALREADY did
   that. Keeping both would have created two sources of truth for the skill->class map — precisely the
   defect that registry exists to prevent. **Resolution: keep the import, drop the duplicated table,
   keep the delta's improved prose.**
2. **The token vocabulary was RE-DERIVED past the delta's literal content.** The delta left the guard
   with TWO spellings for ONE condition, both feeding the SAME report. The canonical token in this
   codebase is `marker_spec_unavailable`. **Resolution: one spelling — for both guard constants plus the
   three new aliases**, and in F7 the resolver's helper was brought onto the same spelling.
3. **`source_of_truth` was RE-POINTED and the exemplar body CHANGED** — see Q2. A behavioural change to
   a **pre-existing test's subject body**, reported as a finding, never a quiet rewrite.
4. **The delta's import-block blank-line removal was NOT forced** — the newer code had already
   reshaped that area; the intent was already satisfied.
5. **The guard's "SOURCE (per entry ...)" docstring was RE-DERIVED** to name the pinned head row
   `2f735f66` (generation 10, `__system_default__` project `71931ae0`), its frozen fixture and the
   canonical 12.

**The REVIEWER independently re-derived two of these and confirmed the third** — (a) that the delta
really dropped the duplicated class table into the new leaf, (b) the token unification, and (c) that
the delta's own inconsistency (it added the table AND the "MOVED ... IMPORTED below" prose but no
import) was correctly resolved to **one enumeration surface**. That confirmation is recorded here as
the reviewer's, not the developer's.

### Q1 — dead fields? (ANSWERED)

`pinned_row_id` / `pinned_generation` in `skill_load_head_guard_markers.json` have **no consumer**:
the loader reads ONLY `payload["skills"]`, and a repo-wide grep finds each key written in exactly one
file (the markers JSON itself). **Verdict: acceptable INERT METADATA, deliberately kept.** They record
*which* generation and *which* row the marker set belongs to — the marker vocabulary is
version-dependent and **NOT tree-derivable**, so a checked-in spec must pin it. Dropping them would
lose the only statement of which body the 12 markers describe. Pinned in
`tests/unit/services/test_skill_head_guard_soundness.py`.

### Q2 — is the marker contract WEAKENED? (ANSWERED: NO — it is CONVERGED)

- **(a) Convergence.** The guard spec's `skills["lane-disk-sweep"]` is **LIST-IDENTICAL** (order and
  content) to `destructive_marker_spec.json`'s canonical 12; the set-difference is EMPTY in both
  directions. The branch alone carried two divergent specs — the guard checking a superseded 9-item
  fence vocabulary while the resolver checked the canonical 12. The replay converges them.
- **(b) Marker presence, measured against the bodies `source_of_truth` names.** lane-disk-sweep
  **12/12 present** in the pinned fixture (sha256 `6ed1995d...`, 94,238 B — the digest its sidecar
  records); worktree-reclaim **9/9 present** in `agents/giter/skills-template/worktree-reclaim.md`;
  resource-threshold-response **4/4 present** in
  `agents/ari/skills-template/resource-threshold-response.md`. The live template
  `agents/maintenancer/skills-template/lane-disk-sweep.md` also carries **12/12** — but it does NOT
  carry `tmp-first-level-unattended`, which is exactly why the branch half alone was RED.
- **(c) The `source_of_truth` consumer — CORRECTED COUNT.** A repo-wide grep of `daemon/`, `scripts/`,
  `agents/` and `tests/` finds the key at: the markers JSON's own definition, the sibling spec's own
  key, the guard's prose (`skill_load_head_guard.py:738`), and **TWO test files** —
  `tests/unit/services/test_skill_load_head_guard.py:848` AND
  `tests/unit/services/test_skill_head_guard_soundness.py`. **Both anchors re-read at the code tip
  `b1f0288d9`** (identical at `c125de972` and at this handoff's tip). The earlier handoff said "the ONLY
  consumer"; that was one short. **The production claim still holds: zero runtime readers** — the
  repoint is TEST-ONLY and the runtime is unaffected.

**So: the repoint changes WHAT BODY THE TEST uses as the exemplar (the digest-pinned head row instead
of the live seeding template), not what the runtime checks.** The runtime guard still checks the SERVED
body against the pinned 12. The test's reference artifact changes to the one the spec itself DEFINES
(the pinned head) rather than to a different artifact (the template) that advances independently. The
scope change is real and is recorded under `## Known risks`: a later edit of the live template is no
longer re-checked against the marker set. The alternative (checking the live template) is what produced
the red.

**The pre-existing test whose subject changed** —
`test_skill_load_head_guard.py::TestTheDestructiveRegistry::test_every_marker_is_present_in_its_canonical_body`
— was RED at the branch half and is GREEN now, with **no assertion rewritten**. The only assertion
change in the whole unit is the archived delta's own 5-line hunk.

**The two destructive skills are checked on different vocabularies — and that is coherent.** Each skill
has its OWN marker list, keyed by its own body; they are different contracts over different bodies, and
both remaining bodies were measured to carry their own list in full (9/9 and 4/4). The spec file is a
map keyed by skill name, not one shared vocabulary.

### Q3 — P5 belt vs S1 resolver: conflict or complement? (ANSWERED, and CORRECTED)

**CORRECTION — the earlier handoff claimed the two predicates are "disjoint". They are NOT disjoint in
the strict set-theoretic sense: a row can be excluded by BOTH.** The unit's own test says so
(`test_skill_head_guard_soundness.py:625-631`). What was actually proven, and what the earlier handoff's
table hid, is this:

- **Non-subsumption is proven in BOTH directions**: S1's `status=='active'` rule excludes a row the
  belt admits, and the belt excludes a row S1's rule admits. Neither rule subsumes the other.
- **THE LOAD-BEARING ASYMMETRY: the belt lived only in the OBSERVER.** `skill_head_selection._resolve_rows`
  had no belt and carried a `status=='active'` rule the guard lacked. The belt constrained the
  observer, never the decider. **That asymmetry WAS F1, and F1 is now closed:** one shared rule set
  (`is_shared_head_candidate`), both halves elect through it, and the belt is live at all three
  production call sites.
- The **degrade path** is proven: when EVERY candidate is shadowed the guard elects **no** reference
  head and reports an unresolved outcome — it does **NOT** refuse and does **NOT** raise; when the
  repositories are absent the belt is **skipped, never fabricated**, and the row
  `test_the_belt_is_skipped_when_the_ab_test_repo_is_absent` pins that on BOTH halves (and states
  plainly that in that state the halves may still differ, because of the resolver's own `active` rule —
  an `ab_testing` arm is never the head the resolver delivers).

### Q4 — the `source_of_truth` consumer (ANSWERED)

See Q2(c). The read path is the repointed fixture; there are **two** test consumers and **zero**
production consumers. Asserted in the soundness file.

### Q5 — does the threading hold on the merged tree? (ANSWERED, with one gap recorded)

`SkillInjectionService.__init__` sets `self._ab_test_repo` and `self._skill_repo`; `is_open_ab_shadowed`
was already used in that module before this unit; `check_explicit_load_head` has exactly **one** call
site (the funnel for all three explicit-load classes); `_rows_for_name_all_scopes` uses the name-only
cross-scope lister, so the rows span ALL scopes, which the guard's scope rule depends on. A runtime spy
proves both repositories reach `resolve_head_with_scope_class`, and R4's tests read the elected head off
the resolution each CALL SITE actually produced and compare it with the guard half's head — ids EQUAL at
P1, P2 and P6.
**GAP, recorded by the reviewer and NOT closed:** Q5 covers the GUARD's threading. It does **not** cover
the S1 threading at P6, where the auto-load site reaches into `manager._skill_clone_service._skill_repo`
— a **private attribute of another object** — with a `manager._skill_repo` fallback. R3 made that
reach-in *observably safe* (a repository that cannot be resolved now warns and is counted under
`auto_load_guard_repository_unresolved`, so a missing repository is never reported as a missing head) but
did **not** restructure it.

### The held-out half — `docs/skill-bodies-s3/**` (the front door's upward carry)

**What it is.** 12 markdown files — `01-lane-disk-sweep.md`, `02-aegis-strategy.md`,
`03-in-process-surface-probe-harness.md`, `04-lane-abnormality-check.md`, `05-lane-metrics-watch.md`,
`06-lane-pok-sweep.md`, `07-lane-skill-check.md`, `08-pd4a-evidence-tree-hygiene.md`,
`09-readonly-forensic-commission.md`, `10-resource-threshold-response.md`,
`11-run-report-writer.md`, `MANIFEST.md` — **1,724 lines** (1,555 bodies + 169 MANIFEST), **184,445
bytes**, staged corrected evidence-write skill bodies plus a MANIFEST. It is **a different lane's
content**, from 3 commits of the "skill-bodies-s3" lane dated 2026-12-24: `92dc0412b` (stage 11
corrected evidence-write bodies), `d340b5f44` (drop undefined INSTALL_ROOT/--install-root),
`6351ce9b6` (body 09 adopts the seam's emitted target). (The brief's "~1,535 lines" was low; the
measured figure is 1,724.)

**Does anything reference it?** **NO.** `git grep -c "skill-bodies-s3" 6351ce9b6` -> **0 hits**; no
daemon code, test, script, agent or plugin path points at `docs/skill-bodies-s3/`. It is inert
document-only content.

**The exclusion is REAL, not cosmetic.** It was excluded by **skipping the three docs-only commits**
during the cherry-pick — not by merging and then `git rm`-ing. Verified on the code tip `b1f0288d9`:
`git rev-list --objects feature/skill-load-head-guard-rescue | grep -c skill-bodies-s3` -> **0** (the
blobs never entered the object graph), `git ls-tree -r --name-only HEAD | grep -c skill-bodies-s3` ->
**0**, and `git log --oneline -- docs/skill-bodies-s3/` on that branch -> **EMPTY**. The three
cherry-picked commits touch **0** `docs/` paths. The live template
`agents/maintenancer/skills-template/lane-disk-sweep.md` — a DIFFERENT artifact — is untouched.

**Nothing is lost.** `git ls-tree -r --name-only refs/heads/fix/skill-load-active-head-guard | grep -c
skill-bodies-s3` -> **12**, and that ref is **UNTOUCHED at `6351ce9b6`** (left in place deliberately; it
is the second copy of the unpublished commits). The archived delta is unaffected by the exclusion
(`d340b5f44` touches only `docs/` paths, and the delta patches only 4 non-docs files).

**What it would take to land it cleanly.** It is document-only and **independently landable** — it
needs its own decision on whether staged skill bodies belong in mainline. It can be dropped or landed
with **zero coupling** to this arc. The rich committed `.meta.json` sidecar rides with the unit (the
archived copy is the earlier, minimal 5-field sidecar and was deliberately NOT used).

## What is UNTESTED

**Per module:**
- **M1** — the P5 belt's real-DB path (duck-typed doubles only; no live Postgres A/B group); the belt's
  event-loop cost under a live A/B group; no daemon boot of the explicit-load seam.
- **M2** — the full `tests/unit/services/` directory timed out at 580 s in-module (closed at
  integration); no live-DB exercise; the live row was not re-verified (the fixture's digest sidecar is
  the evidence).
- **M3** — nothing in its own deliverable; the whole-directory sweep's residual failures were not
  re-verified at its base (closed at integration by the `origin/latest` comparison).
- **The guard module's own `__all__` completeness** — was NOT guarded, which is how the defect
  survived in the sibling module; **now guarded** (Known risk 17): the `__all__` agreement guard
  covers `skill_load_head_guard` as well as `context_messages`, with a star-import binding test and
  a source-vs-runtime agreement assertion for each, and regression pins on the two removed names.
- **M4** — the residual failures / errors in its whole-directory sweep are pre-existing and it did not
  investigate them; the behavioural pin depends on pytest's `LogCaptureHandler` re-raising at emit
  time (`logging.raiseExceptions=True`, the default) — confirmed empirically in this environment.
- **R1** — no live-daemon / real-DB run; the F1 acceptance passes the repositories to BOTH halves
  explicitly, and R4's call-site tests are what cover the production shape.
- **R2** — the end-to-end detection assertion could not pass in its own tree (the guard half had not
  merged); it was verified by the DEVELOPER on the merged tree and is green there.
- **R3** — the new log line and counter were exercised ONLY through unit doubles; the live log sink
  (stderr + rotating file) was not observed end-to-end; the live manager shape
  (`manager._skill_clone_service._skill_repo`) was not exercised at runtime; a real skill row with an
  empty body was not exercised against the store; no interaction measurement with the S1 counters.
- **R4** — no live-daemon boot (no store contact, no daemon restart, no network); the manager wiring is
  pinned by source/order assertions, not by constructing an `InstanceManager`; no belt behaviour was
  exercised against a live DB.

**Integration seams this lane created (the honest part):**
- **The replay's prose resolutions** (the docstring re-derivation, the token unification, the
  import-block intent) are reviewed by eye, not proven by a test. The token unification changed an
  **operator-visible report field's value** (`protection_markers_status`: "unresolved-by-seam" ->
  "marker_spec_unavailable"); no in-repo consumer breaks, but an **out-of-tree** consumer (an operator
  log scraper, a POK row) matching the old literal would now read the new one.
- **The `source_of_truth` repoint is asserted for the TWO known test consumers.** The guarantee "no
  production consumer" rests on a repo-wide grep at a point in time, not on a mechanism that would fail
  loudly if a consumer were added later.
- **The whole-directory comparison is anchored to a named base**, not to a moving target; the trunk
  moved NINE times during the commission. The whole-directory sweep below was measured on the round-2
  code tip `a40e015a1` against the then-trunk `cffc72735` — a HISTORICAL pair, both trees named.
  **The tip-vs-base SET comparison is RE-MEASURED by the developer on the FINAL code tip
  `3dd5efe5b` against the FINAL base `1c43437e`** (the 61-suite set, base and tip — see "How to
  verify"), so the decisive comparison needs no carry-forward at all: it was run on the tree that is
  being prepared for the push. The earlier tester leg's comparison (`c125de972` vs `b860158b1`) is
  recorded as HISTORICAL, and the developer's 42-suite superset reproduces its 9 node ids exactly.
- **No live-database, no daemon boot, no running-daemon exercise** of the guard on the real
  explicit-load seam. Every guard exercise is at the unit level with doubles. **No live A/B group**
  and no live Postgres A/B group was exercised anywhere.
- **The SELECTION tie-break residual** (Known risk 16) — same generation, different body, cross-scope
  — is DERIVED from the code, not observed.
- **Round 3's mutation legs are skipped under xdist** (`no_xdist`): the `test_guard_log_arity` and
  `test_skill_injection_no_unwrapped_repo_reads` mutation legs must be run SERIALLY to execute.
- **Round 4's scoped verification ran the TWO GUARD FILES ONLY** (8 passed, `py_compile` clean, the
  manual driver run 3/0 clean and 3/1 mutated with a byte-identical restore), plus the `git status` /
  `git diff` / sha256 checks quoted above — NOT the whole targeted set, because an independent wave leg
  was running on the host and the RAM guard had already killed two broad sweeps here. The full set is
  the reviewer + tester's leg on the code tip it was dispatched against, not this lane's.
- **The `__system_default__` scope is exercised by unit doubles only** — no live row from
  `71931ae0-0f25-5fbf-853b-2a78cc978d7e` was read.
- **The pre-selection capture costs TWO extra indexed row lookups per explicit load**, and the F4
  branch's existence check is a THIRD on the refusal/miss path only. Measured on `b8f46b448` (the
  round-3 code tip; every later commit touches only a test file, so the production behaviour is
  unchanged): the
  per-load `get_by_name(project_id, name, 0)` count is **2 on the happy path** (the pre-selection
  capture + the clone service's own identical `generation=0` read) and **3 on the refusal/miss path**
  (both of the above + the existence check).

  **CORRECTED IN THE FIX ROUND (2026-12-29) — THE FIGURE ABOVE WAS AN UNDERSTATEMENT; IT IS NOW
  THE MEASURED TRUTH.** The earlier claim "total skills-table reads are 3 on both" counted only the
  `get_by_name` reads and MISSED two reads the merge added: **the TOTAL skills-table reads on the
  explicit path are FOUR at the tip, against ONE at the base `1c43437e`** (the fix-round reviewer's
  instrumented-repo measurement; the two uncounted SITES are structurally re-derived below, by me).
  The uncounted reads:
  - **the S1 gather** — `daemon/services/skill_head_selection.py:936-950`: when the name is a
    destructive-class skill it calls `list_by_name_all_scopes(name)`. This read IS gated — the F5
    registry gate covers the gather (`is_destructive_class_skill(name)` decides it).
  - **the guard's UNGATED cross-scope provider** — `daemon/services/skill_injection_service.py:809`
    (the `getattr(self._skill_repo, "list_by_name_all_scopes", None)` inside
    `_rows_for_name_all_scopes`), handed to the guard unconditionally as `rows_provider` at
    `:939`: it issues `list_by_name_all_scopes(name)` on **EVERY explicit load, for ANY skill** — the
    F5 registry gate does NOT cover it.
  **P6 (the auto-load path) additionally spends ONE MORE read per auto-load skill per message** at
  the tip (the base already spent one via `_stale_skill_marker`).
  **KNOWN COST + FOLLOW-UP ITEM (recorded, NOT fixed in this round):** the unguarded cross-scope
  provider is a per-load read on a hot seam that a scope gate would remove. Closing it is a SEMANTIC
  change (it alters WHICH rows the guard may see) and is therefore deliberately OUT OF SCOPE for this
  fix round — the fix round changed REPORTING only, never the serving path's behaviour.

### FIGURE PROVENANCE — every figure in this handoff, with the tree it was measured on

**THE THREE TREE-HASH ROWS ABOVE ARE DERIVED, NOT HAND-COPIED, AND EACH ONE IS VERIFIED TO RESOLVE.**
They are produced by `git rev-parse <tree>:daemon` / `git rev-parse <tree>:scripts` and then checked
with `git cat-file -e <hash>` (each is a `tree` object that RESOLVES ✓). **A hand-copied hash is how
the earlier defect entered this table** — an earlier revision carried `26c5e5a4…` for the base, and
that string **is not an object in this repository at all** (`git cat-file -e 26c5e5a4` -> "Not a valid
object name"; `git cat-file --batch-all-objects` finds **0** objects with that prefix), so it named a
tree that does not exist. The base's true daemon tree id is
**`3a178aa7c1e99e0e8aef8bf6380ce4a206440bbe`** (`git rev-parse 1c43437e:daemon`) ✓. **Every figure in
this table is now derived by command, and a figure that does not resolve is a defect on its face.**

**LIVE** = measured on the code tip `b1f0288d9` and re-derived there. **HISTORICAL** = measured on the
tree(s) named, with BOTH trees stated. **No figure in this handoff is stated without one of these.**

| figure | value | measured on | kind |
|---|---|---|---|
| the unit's code delta vs the base | 24 files, +12672/-11 | `1c43437e` -> `3dd5efe5b`, handoff excluded | LIVE |
| the union table's 24 rows | sum +12672/-11 | `git diff --numstat 1c43437e 3dd5efe5b` | LIVE |
| the 11 unit suites | 228 passed, 1 skipped, 0 failed | `b1f0288d9` (re-measured) | LIVE |
| the guard test file | 636 lines | `b1f0288d9` (574 at `b497e1586`) | LIVE |
| `skill_load_head_guard.py` / `skill_head_selection.py` | 2,086 / 1,412 lines | `b1f0288d9` | LIVE |
| `context_messages.py` | 3,783 lines | `b1f0288d9` | LIVE |
| the `source_of_truth` anchors | `skill_load_head_guard.py:738`, `test_skill_load_head_guard.py:848` | `b1f0288d9` (re-read; identical at `c125de972`) | LIVE |
| `context_messages.__all__` | 59 exports, 0 missing, 0 duplicates, 113 public names, 54 not exported | `b1f0288d9` (runtime `dir(module)`) | LIVE |
| the AST count of `context_messages`' own definitions | 92 = 54 funcs + 1 class + 37 assigns | `b1f0288d9` (identical at `b497e1586`, `c125de972`) | LIVE |
| `skill_load_head_guard.__all__` | **58 entries, 0 duplicates, 0 ABSENT** | `b1f0288d9` | LIVE |
| the same module's `__all__` BEFORE the fix | 60 entries, 0 duplicates, **2 ABSENT** | `acb9e8f3b` | HISTORICAL |
| the `daemon` / `scripts` tree ids on the FIVE PRE-ABSORB TREES | `43cfe884...` / `3c0dd19d...` | identical on `b8f46b448`, `c125de972`, `23d2953b1`, `7bf62d6c4`, `0b66c7095` | HISTORICAL |
| the `daemon` / `scripts` tree ids at the LIVE code tip | `8a06b530ef0ba3e875076425276d5527afc860ac` / `3c0dd19dbe2ba72b2c9413ffae5daabdae996daa` | `b1f0288d9` | LIVE |
| the `daemon` / `scripts` tree ids at the BASE | `3a178aa7c1e99e0e8aef8bf6380ce4a206440bbe` / `ec3f05ddad68eb69dd091de5c9c4011f16787f38` | `1c43437e` | LIVE |
| the `daemon` / `scripts` tree ids at the BRANCH tip after the ninth absorb | `65bd19c76aa1a6669bef101aad6dbb5dac849ff0` / `3c0dd19dbe2ba72b2c9413ffae5daabdae996daa` | `3dd5efe5b` | LIVE |
| the test paths | 13, all `A` | `1c43437e` -> `3dd5efe5b` | LIVE |
| the held-out half | 0 in tree, 0 blobs in history, 12 on the held ref | `b1f0288d9` + `refs/heads/fix/skill-load-active-head-guard` @ `6351ce9b6` | LIVE |
| the 31 pre-existing suites' rows | 812 passed / 7 failed / 1 skipped (27 of 31 rows shown) | `b497e1586` | HISTORICAL |
| the 31-suite caption total | 949 / 7 / 2 = 812/7/1 + 137/0/1 | `b497e1586` + `b1f0288d9` | HISTORICAL |
| the whole-directory sweep | 102 failed / 8,518 passed / 24 skipped / 5 errors | `a40e015a1` vs `cffc72735` | HISTORICAL |
| the tip-vs-base set identity | base 24 green / 4 red / 9 absent vs tip 33 green / 4 red | `b860158b1` vs `c125de972` | HISTORICAL |
| the 60-suite set (the 51-suite set + the two advances' own touched test files), RE-MEASURED | base 43 green / 6 red / 11 absent vs tip 54 green / 6 red; **failing node-id sets IDENTICAL, TIP-only ∅, BASE-only ∅** | `b62368120` vs `d25541e67` | LIVE |
| the 42-suite extended set (the tester's first run) | the same 26/5/11 and 37/5/0 | `b860158b1` vs `c125de972` | HISTORICAL |
| the pre-existing reds | **7 suites / 11 node ids** (the tenth and eleventh are PRE-EXISTING reds that sat OUTSIDE the earlier comparison sets — see below) | `1c43437e` vs `3dd5efe5b` | LIVE |
| the sensitivity mutants | **(a) 3** — unwrapping ONE `asyncio.to_thread` back to a direct `self._skill_repo.get_by_name(...)`; **(b) 5** — reintroducing the `context_messages` `__all__` plural typo; **(c) 33** — disabling the shared head election with the predicate flipped IN PLACE (the source strings left intact), and **34** for the tester's REWRITE shape of the same mutant (the rule rewritten, which also removes the source strings the source-inspection guard reads) — the count belongs to the SHAPE, so every shape is stated here | mutants applied to production code identical at `c125de972` and `7bf62d6c4` | HISTORICAL |
| the `__all__` fix's production diff | exactly 2 deleted lines; AST identical outside `__all__` | `acb9e8f3b` -> `b1f0288d9` | LIVE |
| the round-1 / round-2 tester legs | 929/7/2 and 39-suite set | `35394b773` and `a40e015a1` | HISTORICAL |
| the self-referential totals | `+13357` stale by 6; `+13401` stale by 89 | `c125de972`->`b8f46b448`; `b8f46b448`->`23d2953b1` | HISTORICAL |
| the ROUND-2 size figures | 23 files, +12271/-11, `tests/` +7116 | `a40e015a1` vs `cffc72735` | HISTORICAL |

## Known risks

**KNOWN RISK 17 — `skill_load_head_guard.__all__` listed TWO NAMES THE MODULE DOES NOT HAVE — NOW
CLOSED.** *(Found by the generalization pass, measured at the code tip `7bf62d6c4`; fixed by the
`sghr-all-fix` module and merged as `b1f0288d9`.)* The new module's
`__all__` contains `DESTRUCTIVE_CAPABILITY_DELEGATING` and `DESTRUCTIVE_CAPABILITY_EXECUTES`; neither
is defined in `daemon/services/skill_load_head_guard.py`, and neither is imported from
`daemon/services/skill_class_registry.py` (that module defines `DESTRUCTIVE_CAPABILITY_UNCLASSIFIED`
and `DESTRUCTIVE_CAPABILITY_UNKNOWN_WITH_IDIOMS`, plus the four `DESTRUCTIVE_CLASSIFICATION_*`
strings — the `CAPABILITY_DELEGATING` / `CAPABILITY_EXECUTES` pair does not exist there either).
Measured at the code tip: `__all__` = **60** entries / 0 duplicates / **2 names ABSENT from the
module** (`hasattr` false for both), and `from daemon.services.skill_load_head_guard import *`
**raises `AttributeError: module 'daemon.services.skill_load_head_guard' has no attribute
'DESTRUCTIVE_CAPABILITY_DELEGATING'`**. **Impact today is LATENT**: no module in the repository
star-imports this one (the star-imports in `daemon/` are `daemon/models/__init__.py`'s), so nothing
breaks on the current tree. **Why it is disclosed rather than absorbed:** the invariant this unit
established — "every `__all__` entry exists as a module attribute" — is asserted by the new guard
test for `context_messages` ONLY, and the new module VIOLATES that same invariant for itself. The fix
is a **two-line removal** from `__all__` (the two names are the only offenders; the other 58 are
present). **THE FIX, as made** (`sghr-all-fix`, code commit `74b09c40f`, merged as `b1f0288d9`): the two
names were **REMOVED** from `__all__` — nothing was defined, imported or renamed, because inventing
public API to make a typo resolve would be worse than the typo. The module's `__all__` is now **58
entries, 0 missing, 0 duplicates** (`__all__ entries: 58 | missing: 0`, measured). **The production
diff is EXACTLY two deleted lines** — proven structurally: the module's AST with the `__all__`
contents blanked is IDENTICAL before and after. **Blast radius, measured:** `git grep` for the two
names now matches ONLY the guard test's own regression assertions and this handoff's disclosure —
**ZERO references under `daemon/`**; and `git grep` for
`from daemon.services.skill_load_head_guard import *` matches only the guard test's own exec string,
so **no module star-imports the guard module** (which is why the defect was latent, not live).
**GUARD COVERAGE, extended so the class cannot recur in either module:** the existing `__all__`
agreement guard now covers `daemon.services.skill_load_head_guard` as well as `context_messages`,
and EACH module has a **star-import binding test** (`exec("from ... import *", ns)` into a fresh
namespace, then every `__all__` name must be bound) plus a **source-vs-runtime `__all__` agreement**
assertion; the two typo names also carry their own regression pins. The guard file is **9 tests —
FIVE targeting `context_messages` (`:133`, `:150`, `:164`, `:181`, `:216`) and FOUR targeting
`skill_load_head_guard` (`:234`, `:251`, `:261`, `:267`)** — and the unit's other suite,
`test_skill_injection_no_unwrapped_repo_reads.py`, is **3** — **12 passed** on the developer's
re-run.
**The `__all__` figures quoted elsewhere in this handoff (59 / 113 / 54 / 92) are about
`context_messages`, NOT about this module** — measured and re-derived at the code tip, and correct for
that module.

1. **The marker set is a FROZEN snapshot pinned to generation 10 / row `2f735f66`.** A later edit of the
   live template is **not** re-checked against it. The runtime guard is unaffected (it checks the SERVED
   body, not the template), but the test's exemplar is the pinned head. **Mitigation:** the spec carries
   `pinned_row_id` + `pinned_generation` precisely so a re-pin is an explicit, dated act.
2. **The pre-existing test's subject body changed** (Q2). Reported as a finding; not a quiet rewrite.
3. **BEHAVIOUR CHANGE under an open A/B group — disclosed by R4, not smoothed over.** Threading the
   belt at the three call sites changes what production elects: the reference head becomes the
   `generation=0` clone rather than the group's own active row. That IS the F1 convergence with the
   guard half — it is **not** a no-op, and a reviewer should read it as a deliberate change of the
   reference head under A/B.
4. **A degraded state remains reachable at P6.** `manager._skill_ab_test_repo` is set in both `__init__`
   branches, so after a successful init it can never be *absent* — only `None`, and then the clone
   service is `None` too. It is absent only for a manager double or a partially-initialised manager: the
   belt is then skipped (never fabricated), which means the resolver's half would elect the open-A/B
   group's own row while the guard's half (belted) elects the belt-fallback row — the exact divergence
   F1 closed, in a degraded state. Not a wrong answer, but not the converged one either.
5. **The P5 belt calls SYNCHRONOUS repository methods from the guard's synchronous resolver, which the
   explicit-load seam runs on the event loop.** F6 moved the resolution through `asyncio.to_thread`, so
   the DB reads leave the loop; the remaining cost is bounded (the belt returns early for a row with no
   `ab_test_group`).
6. **The `unresolved-by-seam` / `marker_spec_unavailable` vocabulary is now unified across the two
   modules** (F7) — but the constant NAME `PROTECTION_MARKERS_UNRESOLVED_BY_SEAM` still carries the old
   spelling while its VALUE is the new one. A name/value mismatch kept for API compatibility.
7. **The mismatch counter now counts LOADS, not OBSERVATIONS.** The suppression gate mirrors `_emit`'s
   mismatch branch exactly; if a future verdict kind starts bumping the same counter, the gate must be
   widened with it. It is one branch in one place today.
8. **The `context_messages.py` 3000-line ceiling pin is RED — and it was ALREADY red at the trunk.**
   The trunk's file is **3557** lines (the pin is `tests/unit/services/test_context_module_split.py::test_context_messages_is_under_three_thousand_lines`);
   this unit's tip carries it at **3783**. The unit did not flip a green to red, but it moved a file that
   is already 19% over its ceiling. R3 moved the counter machinery into `skill_injection_metrics.py` to
   cut its own addition from +184 to +129. **A module-split lane should extract the P6 auto-load block
   (seam + drop ledger) into its own module.** Not fixed here; not re-pinned.
9. **The dropped row's id REMAINS in the auto-load block's `auto_load_skill_ids` metadata** (the ids
   come from the fetch, not the drop). Not changed — it is metadata, not agent-visible content, and
   changing it would alter dedup/REPLACE bookkeeping. Disclosed, not closed.
10. **In the repo-unresolved case the P6 row is still DROPPED (fail-closed) while the S1 token says "no
    head"** — the P6 reason plus `s1_reason=` in the detail is the corrective; an operator reading only
    the S1 counter still sees the "head" story.
11. **A body-less skill logs a WARNING per message assembly** (drop-path logging is sanctioned by the
    brief; no dedupe/rate-limit was added).
12. **ELEVEN pre-existing reds are NOT fixed and NOT re-pinned** (C4). Identical in count and cause on
    `origin/latest` — **HISTORICAL measurement**: the tester leg's 42-suite extended comparison, on
    the base `b860158b1` against the tip `c125de972`, put the count at **5 red suites / 9 red
    nodes**, with the failing node-id sets IDENTICAL on base and tip (TIP-only ∅, BASE-only ∅). The
    CURRENT count — **7 red suites / 11 red nodes** — is the developer's own 61-suite re-measurement on
    the base `1c43437e` against the tip `3dd5efe5b` (also TIP-only ∅, BASE-only ∅), and the two extra
    reds are attributed below. The node ids are listed in "How to verify" above. The three suites this unit's own 37-suite
    set saw were:
    - `tests/unit/services/disk_watchdog/test_skill_head_guard.py` — **2 failed, 17 passed**: the
      refusal text is `'refused: host facts unresolved - protected set unknown (fail-closed; no
      destructive reclaim)'` instead of the expected `STALE_SKILL_HEAD` / `SKILL_HEAD_UNKNOWN`.
    - `tests/unit/test_disk_class_budget.py` — **3 failed, 42 passed**: POLICY TRIPWIRE DISARMED — the
      live policy frontmatter is `1.3.4` while `EXPECTED_POLICY_VERSION` is `1.3.3`. The unit touches
      `disk_class_budget.py` but leaves `EXPECTED_POLICY_VERSION` **unchanged**, and the fence forbids a
      floor re-pin.
    - `tests/unit/test_blueprint_scope.py` — **2 failed, 44 passed**: derived 60 receivers, expected 56.
13. **The trunk moved NINE times under this commission** (`d2a657f5` -> `a93e52b25` -> `cffc72735`
    -> `5a7290ed` -> `b860158b1` -> `328524e1` -> `511a6e77` -> `35118808` -> `b62368120` ->
    `1c43437e`), absorbed in **EIGHT** `--no-ff` merges (one of which took two advances at once). The
    prepared tip is a descendant of `1c43437e`, but
    the tip MUST be re-verified immediately before the push; if it moved again, merge and re-run the
    suites — never force. The trunk is landing commits roughly every half hour, so this is a live
    re-verification, not a formality. **The fifth advance was absorbed and every base-bound figure
    re-derived against it (this document's FIGURE PROVENANCE table is the instrument).**
13a. **HOUSE-LEVEL OBSERVATION — `QUARANTINE.md` does not carry those eleven failing node ids.**
    Verified directly: `.agents/tester/QUARANTINE.md` (203 lines) contains **none** of the eleven node
    ids and **none** of the five red suite names (each grep count 0). **This is NOT this unit's debt —
    the unit introduced no failure of its own** — but it means the attribution of those eleven reds rests
    **solely on the executed base↔tip comparison** recorded in "How to verify", not on any registry
    entry. Recorded here as an observation only; **`QUARANTINE.md` was deliberately NOT edited** (it is
    the tester's registry, not this lane's file, and adding entries for reds this unit did not cause
    would misattribute them).

14. **The whole-directory sweep's residual 102 failures / 5 errors are pre-existing** (identical node IDs
    on `origin/latest`), but they are NOT individually attributed file-by-file here; the comparison is by
    SET and COUNT. The 5 errors are the postgres legs gated on `PG_TEST_PASSWORD`.
15. **`skill_head_selection.py` (1,412 lines) and `skill_load_head_guard.py` (2,086 lines) are new
    hot-path modules** landing alongside **+8,029 lines of tests** (13 test files, all `A`). That
    figure is the `tests/` delta vs the final base `1c43437e` at the branch tip `3dd5efe5b` (the
    unit's own 13 test files are byte-identical there and at the unit's code tip `b1f0288d9`); this
    handoff is not under `tests/`, so editing this file cannot change the number. The reviewer should
    read them as new code,
    not as a modification.

16. **THE SELECTION IS STILL NOT SHARED — only the PREDICATE is.** The guard elects
    max-generation with a `(created_at, id)` tie-break across same-scope + `__system_default__`
    (`skill_load_head_guard.py`); the resolver prefers the SAME-SCOPE row on a generation TIE
    (`skill_head_selection.py:1017-1026`). A **same-generation, different-body, CROSS-SCOPE** tie
    can therefore still make the guard compute a digest mismatch against a body the resolver
    delivered -> a typed refusal for a destructive skill. **Narrow, FAIL-CLOSED** (it refuses rather
    than serves a divergent body), **pre-existing to the shared-rule change**, and **NOT covered by
    the phrase "one shared rule"** — that phrase refers to the shared head-CANDIDATE rule set
    (`is_shared_head_candidate`), not to the shared SELECTION. No code change was made for this in
    round 3; it is disclosed, not closed.

17. **THE TWO MARKER SPECS ARE NOW PINNED TOGETHER BY A TEST — AND THE ASYMMETRY REMAINS AN OPEN
    QUESTION (a KNOWN GAP, deliberately NOT closed).** `destructive_marker_spec.json` (read by the
    RESOLVER, `skill_head_selection.py`) declares ONE skill (`lane-disk-sweep`, 12 markers);
    `skill_load_head_guard_markers.json` (read by the GUARD half) declares THREE (`lane-disk-sweep`
    with the SAME 12 markers, plus `worktree-reclaim` (9) and `resource-threshold-response` (4)).
    **KNOWN GAP:** the resolver's B4 carve-out can therefore never refuse `worktree-reclaim` /
    `resource-threshold-response`, while the guard half can. The intended DIRECTION is NOT derivable
    from the code or from the files' own prose (both self-describe as "the SINGLE SOURCE" for their
    own module), so the fix round pinned ONLY what is true and unambiguous — the guard's file is a
    SUPERSET in skill coverage, and the shared skill's marker lists are BYTE-IDENTICAL — in the new
    `tests/unit/services/test_marker_spec_agreement.py` (5 nodes, non-vacuity proven). Whether the
    resolver MUST know every destructive skill is a SEMANTIC change and is left OPEN.
18b. **THE REGISTERED GATE PACK HAS A NON-TRIVIAL FAILURE SURFACE OF ITS OWN, and it is disclosed
    rather than hidden.** (a) Its L3 leg gates on EXECUTION and on the two serial red sets being
    IDENTICAL — the red-set identity is, in principle, order-sensitive ACROSS the two legs (they run
    minutes apart), so a lane that flips the red-carrying family BETWEEN the legs fails the leg
    LOUDLY (a real asymmetry signal, never a silent pass). (b) The L2 parity leg asserts the net-new
    red set is EMPTY; a genuinely flaky node would fail it, and every measurement so far (four
    independent runs) has the red sets identical. (c) Raising the per-test timeout from the repo's
    pinned 30 s to 300 s weakens per-node hang detection; each leg is still bounded by `LEG_TIMEOUT`.
    (d) The pack's L3 anchor no longer requires the load-dependent `work_router` family to be red —
    that family is red 6/6, 4/6 or 0/6 depending on the lane's load, and WHICH family carries the
    reds moves with it, so gating on it made the gate RED for ENVIRONMENTAL reasons.
19. **THE FIX ROUND CHANGED REPORTING ONLY; THE SERVING PATH'S COST IS UNCHANGED.** The new
    refusal-aware clone call adds NO read (the async-only read floor of 3 still holds), but the
    UNGUARDED cross-scope provider (the known cost in the corrected cost disclosure above) remains —
    closing it is a semantic change, recorded as a FOLLOW-UP item, not done here.


## How to verify

Run from the integration worktree (`/home/nea/ensemble-src-wt-skill-head-guard-rescue`) at code tip
**`b1f0288d9`** (the `__all__`-fix merge — its code commit is `74b09c40f`; this handoff's commits on
top are docs-only), using the canonical venv (`/home/nea/ensemble-src/.venv/bin/python` — the
worktree has no `.venv` of its own). The base is **`1c43437e`**; the CODE diff range is
**`1c43437e..3dd5efe5b`** (the absorb merge; the unit's 24 files are byte-identical there and at the
unit's own code tip `b1f0288d9`, which is what that tip is for). **Check out `b80402771` to verify the
code surface** — or `b1f0288d9` for the unit's code alone. Every tip named in
an earlier revision of this handoff (`7bf62d6c4`, `c125de972`) is behind it and would have
exercised a tree WITHOUT the `__all__` fix, re-opening the defect this round closes.

**THE ROUND-3 REVIEW (`REVIEW: PASS`, reviewer `aed10228`, on the round-3 tip `b8f46b448`):**
P1 ABSENT (both reads are awaited `to_thread`, both `try/except` blocks byte-intact, no unwrapped
repository read anywhere in `inject_explicit_skill`); P2 ABSENT (the star-import binds); P3 DISCLOSED
correctly with no "one shared rule" overclaim; P4 CORRECTED.
**BOTH NEW GUARDS PROVEN CAPABLE OF GOING RED** — the reviewer re-ran the guard's own AST functions
**in memory** against the tip's file and measured: method scope **3 reads / 0 violations** (floor 3,
exactly met); class scope **5 reads / 0 violations** (floor 5, exactly met, covering the A/B reads at
`:1699` and `:1750`); and it **executed** the mutation helper to get **"3 reads / exactly 1
violation"** with the read count unchanged. It confirmed the child-process design's ordering is sound
(inner 180 < parent 280 < pytest mark 300), that the write is atomic (temp + `os.replace`) and the
restore is asserted byte-identically by sha256, and that the `__all__` guard plants the typo in an
**in-memory scratch copy** so the production file is never opened for writing. It also measured
the `context_messages.__all__` = **59 entries / 0 missing / 0 duplicates** against **113**
module-level public names (the runtime `dir(module)` count; re-derived by the developer at the code
tip `7bf62d6c4`),
verified the held-out split **3/3**, confirmed **13 test paths all `A`**, and confirmed the acyclic
import graph
`skill_class_registry <- skill_load_head_guard <- skill_head_selection <- {clone_service, context_messages}`.

**THE ROUND-3 REVIEWER'S NOT-VERIFIABLES, carried forward:** no live DB, no daemon boot, no live A/B
group, no live Postgres; the pre-existing reds were **READ FROM THIS HANDOFF's node-id list, not
re-run** by the reviewer; `context_messages.py` is 3,783 lines at the tip against the disclosed
already-red 3,000-line ceiling pin (risk 8); the `docs/skill-bodies-s3` CONTENT (1,724 lines /
184,445 bytes) was **not re-measured** — only its absence/presence, which is what the split turns on;
and the `__all__` "113 public module attributes" figure — which is the RUNTIME `dir(module)` count,
independently reproduced by the developer at the code tip `b1f0288d9` (the AST count of the module's
OWN definitions is a different measure, **92** = 54 module-level functions + 1 module-level class + 37
module-level assignments, imports and annotated assignments excluded) — was not re-derived by the
reviewer.

**THE RE-VERIFY WAVE (recorded here as evidence, on the PRE-fix tip `a40e015a1`):**
`REVIEW: NEEDS-REVISION` (fresh reviewer `7fe75fa8`) and `TEST: PASS` (fresh tester `16158e44`).
The reviewer recorded **F1 ABSENT, F2 ABSENT, F3/F4/F5/F7 ABSENT** and verified the held-out split on
all three counts (tree 0 paths, history 0 blobs, 12 paths still reachable on
`refs/heads/fix/skill-load-active-head-guard` @ `6351ce9b6`; protective bundle
**`/home/nea/agents-ensemble/data/evidence/reclaim/wt-landing-branch-6351ce9b6.bundle`** (156,356 bytes,
sha256 `e70dc6437478df49d8f7911cf490401ed76c6468d0af1a6ede36f30a766a1c8d`, sidecar
`wt-landing-branch-6351ce9b6.sha256` -> **OK**). **FIND IT WITH `find /home/nea -maxdepth 6 -name
'*.bundle'` — it sits at DEPTH 5**, so a `-maxdepth 4` search does NOT return it (that search returns
four OTHER bundles and zero of ours). **CORRECTION: a prior reviewer's not-verifiable that the
protective bundle was "NOT PRESENT at any path it enumerated" was a SEARCH-DEPTH ARTIFACT, not a
missing file** — the bundle was and is present, untouched, at the absolute path above. The fence was
never at risk: the 12 held-out paths were confirmed reachable on the held ref. The tester ran **39 targeted
suites** (no whole-tree sweep — the ram-guard/time fence was honored) in isolated worktrees: unit
suites 92 / 33 / 6 / 6+1skip / 34 / 19, fix-round suites 2 / 17 / 7, the pre-existing coverage all
green, the 7 pre-existing reds **identical on base and tip by node id**, **zero new failures**, and
**no adjusted pre-existing test** (every test change in the diff is `A`). Its SENSITIVITY proof:
mutant A (belt disabled) -> 6 red; mutant B (shared election disabled) -> 54 red; positive control
green. It did NOT mutate the belt-disabled seam's event-loop reads — that gap is what round 3 closed.

**THE CODE TIP'S OWN EVIDENCE (the developer's measurement, on `b497e1586` — the ROUND-2 code tip).
The delta between that tree and `7bf62d6c4` (the code tip of that round) is **11 files**, and its exact
composition is: **this handoff** (M) · the absorbed `baseline-pin-properties` lane's own handoff (A) ·
**THIS UNIT'S OWN `tests/unit/services/test_skill_injection_no_unwrapped_repo_reads.py`** (M, +99/-37
— R7's hardening plus R8's docstring) · and **eight** further test files from the absorbed trunk
advance (`test/packs/sonic_agent_defs_checks.py`, `tests/unit/_prompt_artifact_baseline_prop.py` (A),
`tests/unit/agents/test_aegis_security_family.py`, `tests/unit/agents/test_ba_agent.py`,
`tests/unit/agents/test_futurer_agent.py`, `tests/unit/test_anomaly_report_duty_prompts.py`,
`tests/unit/test_ari_tools_note_budget.py`, `tests/unit/test_stage_tree_lifecycle_docs.py`).
`daemon/` and `scripts/` are EMPTY across the whole delta.

**Why the figures below still hold at the code tip — the reason is the UNIT'S OWN FILE, and it is
MEASURED, not asserted:** that file carries **the SAME THREE TEST FUNCTIONS** at `b497e1586` and at
`7bf62d6c4` (AST-measured, and the same three names are still present at `b1f0288d9`: `test_inject_explicit_skill_has_no_unwrapped_repository_read`,
`test_skill_injection_service_has_no_unwrapped_repository_read` and
`test_the_guard_catches_an_unwrapped_repository_read` — the same three names at both trees), and the
production code it exercises is untouched (`daemon/` EMPTY across the delta). **The 11-suite table's
figures are the developer's RE-MEASUREMENT ON `b1f0288d9`** (228 passed / 1 skipped / 0 failed) — not
a figure carried forward from an older tree. The 31 pre-existing suites' rows below are a
**HISTORICAL** measurement on `b497e1586` and are labelled as such; they are NOT re-measured at the
code tip.

**The unit's own suites (all ELEVEN NEW files) — 228 passed, 1 skipped, 0 failed.**
(**RE-MEASURED on the FINAL code tip `b1f0288d9`** — the +4 over the earlier 224 are the four
new guard tests the `__all__` fix added to `test_context_messages_all_agreement.py`.)

**The table below lists ALL ELEVEN suites and sums to the headline.** (An earlier revision of this
handoff listed only NINE of them and summed to 216 while still quoting the 224 headline — the
headline was right, the table was incomplete; the two round-3 guards contribute the missing 3 and 5.
That is D5, closed.) The counts are the developer's own re-measurement on the **FINAL CODE TIP
`b1f0288d9`**, which independently reproduces the tester leg's figure.

| suite | result |
|---|---|
| `tests/unit/services/test_skill_load_head_guard.py` | **92 passed** |
| `tests/unit/services/test_skill_head_guard_soundness.py` | **34 passed** |
| `tests/unit/services/test_skill_head_selection.py` | **33 passed** |
| `tests/unit/services/test_guard_log_arity.py` | **19 passed** |
| `tests/unit/services/test_skill_head_belt_at_call_sites.py` | **17 passed** |
| `tests/unit/services/test_skill_injection_no_unwrapped_repo_reads.py` | **3 passed** |
| `tests/unit/services/test_context_messages_all_agreement.py` | **9 passed** |
| `tests/unit/services/test_context_messages_refusal_observability.py` | **7 passed** |
| `tests/unit/services/test_skill_guard_composed.py` | **2 passed** |
| `tests/unit/services/test_destructive_marker_spec.py` | **6 passed, 1 skipped** |
| `tests/unit/services/test_skill_class_registry.py` | **6 passed** |
| **SUM (11 suites)** | **228 passed, 1 skipped, 0 failed** |

**The table's sum equals the headline** (92+34+33+19+17+3+9+7+2+6+6 = **228**, plus the 1 skip) — and
the union table's sum equals the stated non-handoff delta (**24 files, +12672 / -11**, checked against
`git diff --numstat`). Both sums are stated against their headline rather than left to be inferred.

**The 31-suite relevant set (the C4 scope) — measured on `b497e1586` (the ROUND-2 code tip): 949
passed, 7 failed, 2 skipped; 28 of 31 suites green.** **The table below shows 27 of those 31
suites** — the four NOT shown are THIS UNIT'S OWN four suites (`test_skill_load_head_guard.py`,
`test_skill_head_selection.py`, `test_skill_class_registry.py`,
`test_destructive_marker_spec.py`), whose results are in the 11-suite table above. **The caption's
total decomposes exactly: the 27 rows shown sum to 812 passed / 7 failed / 1 skipped, and the four
not shown contribute 137 passed / 1 skipped (92 + 33 + 6 + 6), giving 949 / 7 / 2.** The 7 failures are exactly the three pre-existing reds in
Known risks 12; **every new guard suite is green.**

```
bash /tmp/sghr_run_suites.sh /home/nea/ensemble-src-wt-skill-head-guard-rescue $(cat /tmp/sghr_suite_list.txt | tr '\n' ' ')
```

| suite | result |
|---|---|
| `tests/unit/services/test_skill_injection_capability_gate.py` | 11 passed |
| `tests/unit/services/test_skill_injection_metrics.py` | 13 passed |
| `tests/unit/services/test_skill_injection_prefix_probe.py` | 7 passed |
| `tests/unit/services/test_skill_injection_servable_predicate.py` | 34 passed |
| `tests/unit/services/test_skill_lineage_head.py` | 34 passed |
| `tests/unit/services/test_context_messages_stable_id.py` | 17 passed |
| `tests/unit/services/disk_watchdog/test_skill_head_guard.py` | 2 failed, 17 passed (PRE-EXISTING) |
| `tests/unit/services/test_d1_seam_langgraph_2013_mimic.py` | 1 passed |
| `tests/unit/services/test_w5_claim_order_wc_wake.py` | 19 passed |
| `tests/unit/test_skill_clone_service.py` | 18 passed |
| `tests/unit/test_context_messages.py` | 82 passed, 1 skipped |
| `tests/unit/test_disk_class_budget.py` | 3 failed, 42 passed (PRE-EXISTING) |
| `tests/unit/test_skill_stale_deactivation.py` | 63 passed |
| `tests/unit/test_skill_fix_burst_guard.py` | 26 passed |
| `tests/unit/test_skill_capture_killswitch.py` | 54 passed |
| `tests/unit/test_skill_corrective_generation_allocation.py` | 22 passed |
| `tests/unit/test_skill_write_pair_unchecked_single_caller.py` | 1 passed |
| `tests/tools/test_skill_id_verbatim_contract.py` | 19 passed |
| `tests/unit/test_skill_ab_stall_traffic_predicate.py` | 13 passed |
| `tests/unit/test_project_skill_source_phase4_wiring.py` | 33 passed |
| `tests/unit/test_blueprint_scope.py` | 2 failed, 44 passed (PRE-EXISTING) |
| `tests/unit/routers/test_skills.py` | 86 passed |
| `tests/unit/routers/test_skill_patch_dual_column.py` | 9 passed |
| `tests/unit/test_skill_dual_column_live_writer.py` | 2 passed |
| `tests/services/test_skill_evolution_service.py` | 134 passed |
| `tests/unit/test_question_deferred_pause_edge_cases.py` | 5 passed |
| `tests/unit/test_question_deferred_pause_callback.py` | 6 passed |

**The whole-directory comparison (the decisive "no regression" evidence) — measured on `a40e015a1`
(the ROUND-2 code tip); this table's trees are `a40e015a1` and `cffc72735`, NOT the final code tip:**

| tree | result |
|---|---|
| `origin/latest @ cffc72735` | **102 failed, 8302 passed, 23 skipped, 5 errors** (40:53) |
| this unit's tip `a40e015a1` (the round-2 code tip; the sweep's tree) | **102 failed, 8518 passed, 24 skipped, 5 errors** (37:24) |

The **FAILED node-ID sets are IDENTICAL** (the single differing line is the same test id with a
trailing `RuntimeWarning` suffix on the origin side) and the ERROR sets are identical. The +216 passing
is exactly the unit's new tests (170 in the first phase + 46 in the fix round) and the +1 skipped is
`test_destructive_marker_spec`'s skip. **The unit introduces ZERO test failures** across the whole
`tests/unit/services/` directory. Re-run:
`cd <wt> && /home/nea/ensemble-src/.venv/bin/python -m pytest tests/unit/services/ -q --no-header
-p no:cacheprovider --tb=no -rf` (~38 min; run it in the background).


**THE FIRM BAR — MEASURED BY SET, NOT BY COUNT (the independent tester leg, instance `6d3d4b47`).**
**THE COMPARISON SET'S LITERAL MEMBERSHIP — PUBLISHED, SO IT NEVER HAS TO BE RE-DERIVED.**
The unit's central claim is "zero new failures, measured BY SET", and that claim is only reproducible if
the set is written down. The **61-suite comparison set** is exactly these 61 paths:

  - `tests/services/test_skill_evolution_service.py`
  - `tests/test_chart_image_delivery_e2e.py`
  - `tests/tools/test_skill_id_verbatim_contract.py`
  - `tests/unit/agents/test_aegis_security_family.py`
  - `tests/unit/agents/test_ba_agent.py`
  - `tests/unit/agents/test_futurer_agent.py`
  - `tests/unit/routers/test_skill_patch_dual_column.py`
  - `tests/unit/routers/test_skills.py`
  - `tests/unit/services/disk_watchdog/test_alert_no_measurement.py`
  - `tests/unit/services/disk_watchdog/test_measurement_age.py`
  - `tests/unit/services/disk_watchdog/test_measurement_age_chain.py`
  - `tests/unit/services/disk_watchdog/test_owner_tap_golden.py`
  - `tests/unit/services/disk_watchdog/test_reason_age.py`
  - `tests/unit/services/disk_watchdog/test_sampler_dead_branch_gone.py`
  - `tests/unit/services/disk_watchdog/test_service_no_fake_zero.py`
  - `tests/unit/services/disk_watchdog/test_skill_head_guard.py`
  - `tests/unit/services/disk_watchdog/test_stage_tree_leg.py`
  - `tests/unit/services/disk_watchdog/test_verdict_none_consumers.py`
  - `tests/unit/services/disk_watchdog/test_verdict_reading_age.py`
  - `tests/unit/services/disk_watchdog/test_verdict_view_age.py`
  - `tests/unit/services/test_context_messages_all_agreement.py`
  - `tests/unit/services/test_context_messages_refusal_observability.py`
  - `tests/unit/services/test_context_messages_stable_id.py`
  - `tests/unit/services/test_context_module_split.py`
  - `tests/unit/services/test_d1_seam_langgraph_2013_mimic.py`
  - `tests/unit/services/test_destructive_marker_spec.py`
  - `tests/unit/services/test_guard_log_arity.py`
  - `tests/unit/services/test_skill_class_registry.py`
  - `tests/unit/services/test_skill_guard_composed.py`
  - `tests/unit/services/test_skill_head_belt_at_call_sites.py`
  - `tests/unit/services/test_skill_head_guard_soundness.py`
  - `tests/unit/services/test_skill_head_selection.py`
  - `tests/unit/services/test_skill_injection_capability_gate.py`
  - `tests/unit/services/test_skill_injection_metrics.py`
  - `tests/unit/services/test_skill_injection_no_unwrapped_repo_reads.py`
  - `tests/unit/services/test_skill_injection_prefix_probe.py`
  - `tests/unit/services/test_skill_injection_servable_predicate.py`
  - `tests/unit/services/test_skill_lineage_head.py`
  - `tests/unit/services/test_skill_load_head_guard.py`
  - `tests/unit/services/test_w5_claim_order_wc_wake.py`
  - `tests/unit/test_anomaly_report_duty_prompts.py`
  - `tests/unit/test_ari_tools_note_budget.py`
  - `tests/unit/test_baseline_prop_registration_agreement.py`
  - `tests/unit/test_blueprint_scope.py`
  - `tests/unit/test_context_messages.py`
  - `tests/unit/test_disk_class_budget.py`
  - `tests/unit/test_project_skill_source_phase4_wiring.py`
  - `tests/unit/test_question_deferred_pause_callback.py`
  - `tests/unit/test_question_deferred_pause_edge_cases.py`
  - `tests/unit/test_skill_ab_stall_traffic_predicate.py`
  - `tests/unit/test_skill_capture_killswitch.py`
  - `tests/unit/test_skill_clone_service.py`
  - `tests/unit/test_skill_corrective_generation_allocation.py`
  - `tests/unit/test_skill_dual_column_live_writer.py`
  - `tests/unit/test_skill_evolution_lane_gate.py`
  - `tests/unit/test_skill_evolution_non_servable_guard.py`
  - `tests/unit/test_skill_fix_burst_guard.py`
  - `tests/unit/test_skill_metrics_capture_lane_off_seam.py`
  - `tests/unit/test_skill_stale_deactivation.py`
  - `tests/unit/test_skill_write_pair_unchecked_single_caller.py`
  - `tests/unit/test_stage_tree_lifecycle_docs.py`

**Its composition, spelled out, and IT ADDS UP:**
- **11** — this unit's own ELEVEN new suites (the 11-suite table above);
- **3** — the pre-existing coverage suites the lane's own set had omitted
  (`test_skill_evolution_lane_gate.py`, `test_skill_metrics_capture_lane_off_seam.py`,
  `test_skill_evolution_non_servable_guard.py`);
- **19** — the DISTINCT test files the four later trunk advances touched: the sixth advance's nine
  disk-watchdog files, the seventh advance's nine, the eighth advance's six (two of them new) and the
  ninth advance's own e2e file `tests/test_chart_image_delivery_e2e.py` — **25 paths as counted, which
  DEDUPE to 21 distinct paths**, of which **2 are NOT set members** —
  `test/packs/sonic_agent_defs_checks.py` and `tests/unit/_prompt_artifact_baseline_prop.py` — leaving
  **19** as set members ✓;
- **28** — the PRE-EXISTING suites of the 37-suite C4 scope (the 37-suite set measured on the base
  `b860158b1` against the tip `c125de972` ✓; that scope's other nine suites are this unit's own, and
  are counted in the 11 above, not here).

**11 + 3 + 19 + 28 = 61** ✓. **The 11 unit suites are ABSENT on the base** (they are new in this
unit), so the base runs **61 − 11 = 50** and the tip runs all **61** ✓.

**THE 61-SUITE COMPARISON SET** — the tables below are ITS result; its literal membership (all 61
paths) and its composition are published just above, and they add up. It is this unit's **37-suite C4
scope** **PLUS FIVE** (the three pre-existing coverage suites the lane's own set had omitted, plus the
two of this unit's own eleven suites that were not in the 37-suite set) **PLUS the 19 distinct test
files the later trunk advances touched** — **37 + 5 + 19 = 61 suites**, of which **11 are this unit's
own** and the other **50 are pre-existing** — measured on **BOTH** trees:

| tree | green | red | absent |
|---|---|---|---|
| base `1c43437e` | 43 | 7 | 11 (the unit's own suites are absent on base, as expected) |
| tip `3dd5efe5b` | 54 | 7 | 0 |

**The comparison set is the 60-suite set PLUS the ninth advance's own touched e2e file — 61 suites in
all** — so the tip side runs 11 more suites than the base side (the unit's own 11 are absent on the
base). **RE-MEASURED by the developer** on the final base and the tip after the ninth absorb (the
earlier tester leg's run on `b860158b1` vs `c125de972` gave the **NINE**-red membership ✓, while the
developer's own 51-suite re-measurement on the SAME base `328524e1` against `b1f0288d9` gave the
**TEN**-red membership ✓ — the two runs are NOT the same, and the difference is the tenth red
(explained below). The eleventh entered with the next advance's own touched file (also explained
below).

**The failing NODE-ID sets are IDENTICAL across both trees — TIP-only = EMPTY and BASE-only = EMPTY.**
The unit therefore **introduces ZERO failures and fixes NONE**: every red below is pre-existing.

**THE RED MEMBERSHIP ACROSS THE SEVENTH AND EIGHTH ADVANCES — STATED EXPLICITLY, NOT ABSORBED.** The
sixth advance rewrote
`daemon/services/disk_watchdog/actuation.py` (and six sibling modules in that package), which is the
module the `test_actuator_hook_no_spend` node exercises; it did **not** touch
`daemon/services/disk_watchdog/skill_head_guard.py` nor
`tests/unit/services/disk_watchdog/test_skill_head_guard.py`, the module and file the two nodes live
in. **Re-established on BOTH sides against the new base `511a6e77`, the membership was UNCHANGED: the same
nine node ids, in the same five suites, red on the base AND red on the tip.** The sixth advance's NINE
disk-watchdog test files added NO red — all nine were GREEN on both trees (`test_alert_no_measurement`
10 passed, `test_measurement_age` 16, `test_measurement_age_chain` 4, `test_owner_tap_golden` 2,
`test_sampler_dead_branch_gone` 13, `test_service_no_fake_zero` 13, `test_stage_tree_leg` 19,
`test_verdict_none_consumers` 10, `test_verdict_reading_age` 16).

**AFTER THE SEVENTH, EIGHTH AND NINTH ADVANCES (the anti-treadmill absorbs, base `1c43437e`), the
membership is ELEVEN node ids in SEVEN suites — and every change is a node ENTERING THE SET, not a
failure appearing.** The tenth is `tests/unit/test_anomaly_report_duty_prompts.py::TestTheSealRePin::
test_every_sealed_row_matches_the_real_bytes` and the eleventh is
`tests/test_chart_image_delivery_e2e.py::TestPhaseDDoesNotModifySealedArtifacts::
test_phase_d_does_not_modify_sealed_artifacts` — **both PRE-EXISTING** (measured already red at
`511a6e77` and at `b62368120` respectively, before the advances that touched their files), and each
entered the comparison only because its file became one of the advances' touched files (see both
attributions above). **The failing node-id sets on the base `1c43437e` and the tip `3dd5efe5b` are
IDENTICAL: TIP-only ∅, BASE-only ∅ — eleven nodes each, in seven suites. The two disk-watchdog nodes
are STILL RED on both sides** (the eighth advance rewrote
`daemon/services/disk_watchdog/actuation.py`, `alerts.py`, `evaluator.py` and `service.py`), and the
advances' own new suites are GREEN on both trees (`test_reason_age` 9 passed,
`test_verdict_view_age` 6, `test_baseline_prop_registration_agreement` 15). **NO new red, and none
fixed.**

**The ELEVEN pre-existing reds (node ids; identical on base and tip):**
1. `tests/unit/services/disk_watchdog/test_skill_head_guard.py::test_actuator_hook_no_spend`
2. `tests/unit/services/disk_watchdog/test_skill_head_guard.py::test_dispatch_seam_pin_raising_lister`
3. `tests/unit/test_disk_class_budget.py::test_live_policy_version_matches_expected_when_present`
4. `tests/unit/test_disk_class_budget.py::test_drift_tripwire`
5. `tests/unit/test_disk_class_budget.py::test_drift_tripwire_executability`
6. `tests/unit/test_blueprint_scope.py::test_ac3_scope_off_all_receivers_byte_identical_and_count_56`
7. `tests/unit/test_blueprint_scope.py::test_ac15_progressive_off_scope_on_all_receivers`
8. `tests/unit/services/test_context_module_split.py::test_context_messages_is_under_three_thousand_lines`
9. `tests/unit/test_skill_evolution_lane_gate.py::TestJobProcessorExecutionGate::test_refused_row_is_terminally_written_and_head_advances`
10. `tests/unit/test_anomaly_report_duty_prompts.py::TestTheSealRePin::test_every_sealed_row_matches_the_real_bytes`
11. `tests/test_chart_image_delivery_e2e.py::TestPhaseDDoesNotModifySealedArtifacts::test_phase_d_does_not_modify_sealed_artifacts`

**EVERY NODE ID IN THAT LIST IS EXECUTABLE — verified, not asserted.** Each of the eleven was resolved
as a PATH at the live code tip `b1f0288d9`: the file EXISTS there, the file CONTAINS that node, and
the node id is the one pytest ACTUALLY REPORTED in the developer's own base↔tip run. **Four of the
ELEVEN were mis-pathed under `tests/unit/services/` in an earlier revision** (the three
`test_disk_class_budget` nodes and the `test_skill_evolution_lane_gate` node): those
`tests/unit/services/` variants **NEVER EXISTED at any tree** (`git log --all` shows no such path),
so a verifier running the list verbatim would have hit pytest "file or directory not found" on four of
the eleven — and on two of the seven red suites. They now name their real paths,
`tests/unit/test_disk_class_budget.py` and `tests/unit/test_skill_evolution_lane_gate.py`. **The
other seven were already correct** (`tests/unit/services/disk_watchdog/test_skill_head_guard.py` ×2,
`tests/unit/test_blueprint_scope.py` ×2, `tests/unit/services/test_context_module_split.py` ×1) and
are unchanged. The list is now the instrument it claims to be.

(9 surfaces it surfaced only because the tester ADDED that suite; 8 is the `context_messages.py`
3000-line ceiling pin, already red at the trunk — see Known risks 8 and 12.)

**THE TENTH RED — ATTRIBUTED, NOT ABSORBED.** `tests/unit/test_anomaly_report_duty_prompts.py::
TestTheSealRePin::test_every_sealed_row_matches_the_real_bytes` (a HARD-RED tripwire: "the sealed rows
are stale") is **PRE-EXISTING and NOT caused by this unit**: it was measured **ALREADY RED at the
previous base `511a6e77`** (same node, same count — 1 failed / 22 passed — same assertion), i.e.
before either of the two advances landed. It simply sat **OUTSIDE the earlier comparison set** (that
file was in neither the 42-suite set nor the advance's own nine), so it only entered the set when the
two advances' own touched test files were added to it. **The advances did not cause it and did not
fix it** — the `baseline-pin-followup` lane's edit to that file was a DOCSTRING edit (the
REGISTRATION-RATIONALE-POINTER), and the red count in that suite is 1 before and 1 after. It is red
on the base AND on the tip, so it is neither introduced nor fixed by this unit.

**THE ELEVENTH RED — ALSO ATTRIBUTED, NOT ABSORBED.** `tests/test_chart_image_delivery_e2e.py::
TestPhaseDDoesNotModifySealedArtifacts::test_phase_d_does_not_modify_sealed_artifacts` is
**PRE-EXISTING**: it was measured **ALREADY RED at the previous base `b62368120`** (same node, same
1 failed / 23 passed / 4 deselected) — i.e. BEFORE the ninth advance landed — so the ninth advance
neither caused nor fixed it (its edit to that file was a row-count COMMENT, "the other 33 rows" ->
"the other 34 rows"). It entered the comparison set only because that file is one the ninth advance
touched, and it is red on the base AND on the tip.

**THE SENSITIVITY RESULT — each guard proven CAPABLE OF GOING RED.** This is the **F1 seam the earlier
testers never mutated**; it now turns red. Three mutants, each applied in a **SCRATCH worktree**,
measured, and **restored byte-identically**; each turned the RIGHT guard red and affected **NO other
suite**:

| mutant | newly-red nodes | where they land |
|---|---|---|
| (a) unwrap ONE `asyncio.to_thread` back to a direct `self._skill_repo.get_by_name(...)` in `inject_explicit_skill` | **3** | all in `test_skill_injection_no_unwrapped_repo_reads.py` (the new AST guard) |
| (b) reintroduce the `__all__` typo (plural) | **5** | all in `test_context_messages_all_agreement.py` (the new `__all__` guard) |
| (c) disable the F1 shared head election (`is_shared_head_candidate` -> always True) | **34** | across 4 suites: head_selection **13**, belt_at_call_sites **7**, load_head_guard **8**, soundness **6** |

**THE (c) COUNT IS SHAPE-DEPENDENT, AND IS STATED AS THE SHAPE YIELDS IT.** The tester's mutant (c)
rewrote the shared-election rule in a way that ALSO removed the source strings the source-inspection
guard reads, so at the current tree it turns **34** nodes red — the extra one over this handoff's
earlier **33** is `TestF6TheBeltRunsOffTheEventLoop::test_the_belt_rules_survive_the_async_wrap`,
**a source-inspection guard, not a "nothing asserts it" finding** ✓. The earlier 33 was measured at an
earlier tree with the predicate flipped in place, which left those source strings intact. **Both
counts are true of their own mutant shape**; the figure to reproduce is the SHAPE, not the number
alone.

**WHY THIS CARRIES FORWARD TO THE FINAL CODE TIP `b1f0288d9`.** These mutants mutate **production**
code. At `c125de972` and at `7bf62d6c4` the production code was **byte-identical** — the only
**code-surface** delta between them was ONE TEST FILE (`git diff --stat c125de972..7bf62d6c4 -- daemon/`
is EMPTY, and so is `-- scripts/`), and the FULL delta between those two trees was TWO files: that
test file and THIS HANDOFF. **That byte-identity does NOT extend to the live tip**: the `__all__` fix
changed `daemon/services/skill_load_head_guard.py` by two deleted lines, so the `daemon` tree at
`b1f0288d9` is `8a06b530…` where it was `43cfe884…` at `7bf62d6c4`. **The carry-forward therefore
rests on a RE-DERIVATION, not on a byte-identity claim** — the developer's own re-run of all eleven
unit suites ON `b1f0288d9` (228 passed, 1 skipped, 0 failed) confirms the suites these mutants turn
red are green at the live tip. The mutation RESULT is a property of the PRODUCTION code's shape, which
the two-line `__all__` removal does not change: it deletes two names from an export list and touches no
guard logic. **The counts belong to the mutant SHAPE, so the shapes are stated here: (a) unwrapping ONE
`asyncio.to_thread` -> **3** newly-red nodes (the AST guard's three reads); (b) reintroducing the
`__all__` typo -> **5**; (c) disabling the shared head election -> **33** with the predicate flipped
IN PLACE, and **34** with the tester's REWRITE shape, which also removes the source strings the
source-inspection guard reads (the extra node is
`TestF6TheBeltRunsOffTheEventLoop::test_the_belt_rules_survive_the_async_wrap`) — a real
source-inspection guard, not a "nothing asserts it" finding ✓.

**THE TIP-vs-BASE FAILURE-SET IDENTITY (HISTORICAL — this table is the tester's measurement, on the
base `b860158b1` against the tip `c125de972`; the DECISIVE comparison is now the developer's
61-suite RE-MEASUREMENT on the base `1c43437e` against the tip `3dd5efe5b`, which is a SUPERSET of
this 37-suite set and reproduces the same eleven node ids with TIP-only ∅ and BASE-only ∅ — see the
firm-bar table above).** The 37-suite relevant set was run on BOTH trees and the failing node IDs
compared:

| tree | result |
|---|---|
| base `b860158b1` | 24 suites green, 4 red; the 9 unit suites ABSENT (new in this unit) |
| tip `c125de972` (behind the final code tip `b1f0288d9`; the only code-surface delta is one test file — PLUS this handoff — outside this set) | 33 suites green, 4 red; all 9 unit suites green |

The **failing node-ID sets are IDENTICAL** — the same 8 pre-existing ids on both sides:
`disk_watchdog/test_skill_head_guard.py::test_actuator_hook_no_spend`,
`disk_watchdog/test_skill_head_guard.py::test_dispatch_seam_pin_raising_lister`,
`test_context_module_split.py::test_context_messages_is_under_three_thousand_lines`,
`test_blueprint_scope.py::test_ac3_scope_off_all_receivers_byte_identical_and_count_56`,
`test_blueprint_scope.py::test_ac15_progressive_off_scope_on_all_receivers`,
`test_disk_class_budget.py::test_live_policy_version_matches_expected_when_present`,
`test_disk_class_budget.py::test_drift_tripwire`,
`test_disk_class_budget.py::test_drift_tripwire_executability`.
**THE UNIT INTRODUCES ZERO TEST FAILURES.**

**ATTRIBUTION — stated plainly, as the front door required.** The whole-directory and tip-vs-base
figures above are **the DEVELOPER'S OWN measurement**. The independent tester leg confirmed the
**TARGETED SET only**: round 1 on the pre-fix tip `35394b773` (929 passed / 7 failed / 2 skipped on the
33-file relevant set, zero new failures, every test file `A`, and a sensitivity proof on the log-arity
path: reverting the `project_id` argument drove `test_guard_log_arity` RED at 6F/13P, then reverted and
re-verified 19/19 green); and round 2 on the pre-fix tip `a40e015a1` (39 targeted suites, the 7
pre-existing reds identical on base and tip by node id, zero new failures, no adjusted pre-existing
test, mutant A -> 6 red, mutant B -> 54 red, positive control green). Both testers' whole-directory
sweeps were **KILLED BY THE RAM GUARD at ~11% progress and neither ran the base comparison** — so
**no whole-tree number is independently confirmed**; the directory figures are mine alone.

**THE TESTER LEG'S LARGEST RUN (instance `6d3d4b47`, `TEST: PASS`) closes that gap at the SET level.**
It ran the **42-suite extended set on BOTH trees** (base vs tip), found the failing node-id sets
**identical** — TIP-only ∅, BASE-only ∅ — and **proved the F1 seam mutable** via three mutants, each
restored byte-identically (see "How to verify" above for both tables). **Its tree is the round-3 tip
`c125de972`; the production code at `c125de972` and at `7bf62d6c4` WAS byte-identical**
(`git diff --stat c125de972..7bf62d6c4 -- daemon/` is EMPTY, and so is `-- scripts/` — the only
code-surface delta was one test file, **PLUS this handoff**). **That byte-identity does NOT extend to
the live tip** — the `__all__` fix's two deleted lines make the `daemon` tree at `b1f0288d9`
`8a06b530…` — **so the carry-forward rests on the developer's own re-run of all eleven unit suites
ON `b1f0288d9`** (228 passed, 1 skipped, 0 failed), which confirms the affected suites are green at
the live tip. **So the tester leg's
set-level result and its sensitivity result both carry forward to this tip unchanged.**
**What still rests on the developer alone: the whole-directory figures** (102 failures / 5 errors on
the directory sweep) — no independent leg has completed a whole-tree run, because the RAM guard kills
it. **A fresh reviewer on the final code tip `b1f0288d9` is still required; that leg belongs to the
front door.**

**The held-out-half exclusion — the commands a reviewer should run:**
```
git rev-list --objects feature/skill-load-head-guard-rescue | grep -c skill-bodies-s3        # -> 0
git log --oneline -- docs/skill-bodies-s3/ feature/skill-load-head-guard-rescue              # -> empty
git ls-tree -r --name-only refs/heads/fix/skill-load-active-head-guard | grep -c skill-bodies-s3  # -> 12
git grep -c 'skill-bodies-s3' 6351ce9b6 | wc -l                                            # -> 0
```

**The reachability of the 6 unpublished commits (verbatim from the front door's measurement, re-verified
by this lane — all 6 are reachable from EXACTLY ONE ref, the LOCAL branch; NO remote ref contains them;
they are NOT published anywhere):**

| commit | reachable from |
|---|---|
| `70be5301c` | `refs/heads/fix/skill-load-active-head-guard` (LOCAL branch) |
| `92dc0412b` | `refs/heads/fix/skill-load-active-head-guard` |
| `c601fe86a` | `refs/heads/fix/skill-load-active-head-guard` |
| `d340b5f44` (the held tree's HEAD) | `refs/heads/fix/skill-load-active-head-guard` |
| `c297b9926` | `refs/heads/fix/skill-load-active-head-guard` |
| `6351ce9b6` (branch tip) | `refs/heads/fix/skill-load-active-head-guard` |

`git for-each-ref --contains 6351ce9b6 refs/remotes/` -> **empty**. The held tree's HEAD `d340b5f44`
IS an ancestor of the **HELD tip `6351ce9b6`** — and is **NOT** an ancestor of the branch tip
(`git merge-base --is-ancestor d340b5f44 feature/skill-load-head-guard-rescue` -> false), which is
exactly what "skipped, not merged-then-deleted" means: the docs commits never entered this branch. The **archived delta is reachable from NO ref at all** — it survived only
as a working-tree delta and is preserved **ONLY** by the archive `/home/nea/agents-ensemble/data/evidence/reclaim/wt-landing-20261228T120724Z/` (`sha256sum -c SHA256SUMS`
-> all OK; the archive was not modified by this lane).

**The archive is the source of the delta:** `/home/nea/agents-ensemble/data/evidence/reclaim/wt-landing-20261228T120724Z/tracked.diff`.

**The push (held; for the front door, after a FRESH reviewer + FRESH tester pass):**
```
git ls-remote origin refs/heads/latest          # re-verify the tip immediately before
git push origin feature/skill-load-head-guard-rescue:refs/heads/feature/skill-load-head-guard-rescue
```
Explicit refspec. **Never** `--tags`, **never** `--force`, **never** `--force-with-lease`. If
`origin/latest` moved again, merge it in, re-run the suite set, and fast-forward.

## Bash-raises used

**none in the integrator's own lane.** Every command ran under the default 600 s ceiling. The long runs (the whole
`tests/unit/services/` directory, ~38 min each) went to `proc` with `timeout 0` rather than a blocking
call, per the bash rule. No raise was consumed by this lane, in either phase.

**ROUND 2: 3 raises, all inside the gate pack's author lane.** The three full pack runs (each ~11 min,
over the 600 s default) ran synchronously under the 1800 s tool-layer cap at a 1500 s timeout — the
`proc` tool's concurrent-process cap was full of exited, unfreeable entries, so a background run was
not available. The integrator's own lane consumed **no** raise in either round: its longest command was
a chunk-sized test invocation inside the 600 s ceiling, and the pack itself was run in a CHILD lane's
background lane (the integrator's own `proc` lane was capped).

*(Two tooling notes for the next lane: `proc_stop` refused to kill this lane's own long runs — the
PID-ownership tracking-marker check aborts the kill — so the runs had to be terminated by a direct
`kill` from bash, and a stopped-by-tool report can be misleading; verify with `pgrep`. And a child
coder's `grep -rn "<pattern>" /home/nea/` walked the entire home tree for 15+ minutes because the match
count stayed below the `head -40` early-exit threshold — scope recursive searches to the worktree or
use `git -C <worktree> grep`.)*

## Complexity self-assessment

**MEDIUM** — the commission's verdict, unchanged from the pre-dispatch assessment and NOT softened.

Why it was MEDIUM and not LOW: the unit is large — **24 files, +12672 / -11** vs the final base
`1c43437e` (excluding this handoff, which is the 25th file), broken down exactly as
**`daemon/` 10 files +4557/-11**, **`tests/` 13 files +8029/-0**, and
**`scripts/` 1 file +86/-0**: two new hot-path modules
(`skill_head_selection.py` 1,412 and `skill_load_head_guard.py` 2,086) landing alongside **+8,029
lines** of tests; the landing unit MIXED TWO FEATURES and had to be split by the front door's ruling; the
archived delta is a ref that exists nowhere and had to be replayed with an intent-level resolution, not
a mechanical application; the marker-contract judgement required measuring two specs against three
bodies; and Q3 required a NEW proof test rather than a re-run.
**NOTE ON THE CORRECTION (it makes the verdict MORE conservative, not less):** this section previously
quoted the ROUND-2 figures (**23 files, +12271/-11, measured on `a40e015a1` vs base `cffc72735`**,
a total that included this handoff, and "~5,700 lines of tests" where that tree's measured `tests/`
delta was **+7,116**), which UNDERSTATED the size of the tree. The refreshed figures are larger, so
the MEDIUM call rests on a bigger unit than the earlier text claimed. The verdict is unchanged and NOT softened — if anything the correction argues for
at least MEDIUM.

Why it was MEDIUM and not HIGH: the branch merge onto the trunk was **conflict-free** (measured before
dispatch); the delta conflicted on only 2 of 4 files, and one of those was mechanical; the conflict
surface was enumerated and bounded before any dispatch; the archive protecting the work was verified
intact; the supporting modules form ONE linear dependency chain that must land together (no speculative
split was attempted); and the definition of done was bounded by the front door's "prepare, do not push"
fence.

**Module-level flags, recorded rather than absorbed:** M3 self-flagged `high` (the whole-directory
verification surface was far larger than its brief implied); R1, R2, R3, R4 and R5 each self-flagged
`medium`; R2's docstring follow-up and R6's one-word module each self-flagged `low`. The reviewer's blocking findings were closed in the fix round,
and the module that discovered the unit's own introduced defect (R1, via M3's whole-directory sweep) is
the same one that closed the regression the merge exposed.

**The commission verdict remains MEDIUM; no handover was raised and no override was applied.**

**ROUND 2 — the verdict is unchanged and NOT softened.** Round 2 was a correction round on the
integration's own output (the registered gate), not on the feature: the fix was a reporting-only
source change plus a test-strengthening change plus a gate pack, and it cost MORE than round 1 because
the pack's own defects (a self-referential pin, a coin-flip anchor, a per-test timeout that killed a
leg outright, and an EXIT trap that deleted its own evidence) had to be found and fixed before the
gate could be trusted at all. The unit's own code surface did not change in round 2.

**What this lane did NOT do, by fence:** no version bump, no tag, no stage, no promote, no daemon
restart, no `.env` touch, no `releases/**` change, no CHANGELOG edit, no floor re-pin, no unrelated file
change, no force-push, no bundle created, no ref deleted or moved, no `git gc`/`prune`/`repack`, and
`refs/heads/fix/skill-load-active-head-guard` left IN PLACE at `6351ce9b6`. `/tmp/wt-landing` was never
modified, restored into, removed or bundled. The canonical checkout `/home/nea/ensemble-src` was never
written in. No live database and no daemon was touched.
