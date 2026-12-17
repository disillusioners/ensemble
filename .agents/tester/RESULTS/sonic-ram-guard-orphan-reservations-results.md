# SONIC TEST RESULTS — commission `ram-guard-orphan-reservations`

- Tester: sonic-tester (integration lane)
- Date: 2026-12-17 (04:00–04:20Z)
- Surface: worktree `/home/nea/ensemble-src-wt-sonic-ram-guard-orphan`, branch `fix/ram-guard-orphan-reservations`
- Tip: `2aeeb9197` (merge `d61fa39ac` of module `207751e45` + HANDOFF commit `2aeeb9197`)
- Base: `f7149382f` (v0.32.82); diff range `f7149382f..2aeeb9197`
- Handoff: `.agents/shared/planning/sonic-team/ram-guard-orphan-reservations/HANDOFF.md` (read first)

## VERDICT

**TEST: PASS** — 159/159 on the scoped suite; all six required scenarios verified by node
id; the reported pre-existing red adjudicated pre-existing (diff-emptiness + dated
ancestor + tip reproduction; base EXECUTION not-verifiable under the one-worktree
fence); sensitivity proven by a positive control + three discriminating mutants that red
EXACTLY their predicted node sets (`test/packs/sonic_ram_guard_orphan_mutants.sh`,
registered in `PACKS.md`).

## Merged diff vs handoff (blast radius)

`git diff --stat f7149382f..2aeeb9197` = exactly the handoff's claimed set:
`daemon/services/ram_guard/guard.py` (+303), `daemon/services/ram_guard/verdict.py` (+13),
`tests/unit/services/test_ram_guard_orphan_retire.py` (NEW), `tests/unit/services/
test_ram_guard_reservation_leaks.py` (+118/−8), plus the HANDOFF doc. `errors.py`,
`budget.py`, `platform/`, `daemon/tools/`, `scripts/`, `tests/unit/tools/` all ABSENT —
verified. `git diff --stat 207751e45 d61fa39ac` EMPTY (merged tree == module tree). The
change is scoped (one subsystem) — no full-suite run per the scoped-test doctrine.

## Packs run (all `timeout`-wrapped, scrubbed runner, `-p no:cacheprovider`)

| Pack / leg | Nodes | Result |
|---|---|---|
| `test_ram_guard_orphan_retire.py` (NEW) | 12 | 12 passed |
| `test_ram_guard_reservation_leaks.py` | 60 | 60 passed |
| `test_ram_guard_reservation_ledger.py` | 15 | 15 passed |
| `test_ram_guard_fix_cycle_c1.py` | 24 | 24 passed |
| `test_ram_guard_guard.py` | 48 | 48 passed |
| **combined run** (handoff recipe) | **159** | **159 passed in 5.67s** (handoff claimed 159 in 5.42s) |
| `test_git_refusal_envelope.py` (pin adjudication) | 8 | 7 passed, **1 failed** = the documented pre-existing red |
| `sonic_ram_guard_orphan_mutants.sh` (5 legs) | 159×4 + 8 | `RESULT: PASS`, all legs exact |

Failing node ids (the ONLY red, attributed pre-existing):
`tests/unit/tools/test_git_refusal_envelope.py::test_l4_the_ram_guard_refusal_envelope_is_byte_unchanged`

## The six required scenarios → node evidence

1. **Fast-exit unit released** — `test_ram_guard_orphan_retire.py::test_the_fast_exit_unit_is_retired_within_three_ticks`
   (tick 1 keeps, tick 2 retires, paper 0, verdict readable), `::test_the_proven_gone_retire_works_with_the_fence_off`
   (fence OFF — the production posture — and `_retire_vanished_units()==0`, so the NEW leg did it),
   `::test_the_orphan_shape_the_holders_ledger_shows_is_the_one_we_reclaim` (the live
   holders row shape `…:268435456:0:<age_s>` is exactly what the leg reclaims).
2. **Vanished unit released** — `test_ram_guard_reservation_leaks.py::TestTheUnitVanishRetirement::test_the_fence_off_gate_keeps_the_paper_and_the_record`
   (RE-PINNED: part (a) the proven-gone shape now retires through the fence-independent leg;
   parts (b1)–(b5) keep the deferral: read-failed, dir-present, stamped-alive, claimed, kill-failed).
3. **Long-lived unit NOT reclaimed** — `test_ram_guard_orphan_retire.py::test_a_live_unit_is_never_retired_by_either_leg`
   (2×TTL+5 = 105 ticks, live payload measured, still held), `::test_the_ttl_backstop_keeps_a_reservation_that_is_still_measured`
   (measured ⇒ never a TTL candidate, however old), `::test_a_kill_failed_record_is_never_retired_by_the_orphan_net`,
   `::test_a_claimed_record_is_never_retired_by_the_orphan_net`, `::test_a_live_env_stamped_process_keeps_the_paper`.
4. **TTL backstop** — `::test_the_ttl_backstop_reclaims_a_record_the_evidence_leg_cannot_prove_gone`
   (state read FAILED ⇒ proven-gone can never prove it; dir present ⇒ F7 skip holds; the
   backstop overrides at exactly the TTL age, keeps before it) and
   `::test_the_ttl_backstop_reclaims_a_dir_present_record_too` (dir present + readable-but-alive shape).
5. **No double-release** — `::test_the_paper_is_returned_exactly_once_when_the_lane_races_the_leg`
   (both race orders; `release_grant` spied: exactly one call per tracking id; the lane's
   release after the leg finds nothing). Corroborated by
   `test_ram_guard_reservation_leaks.py::TestTheUnitVanishRetirement::test_the_release_and_the_tick_race_returns_the_paper_exactly_once`
   (R-GO-7) and `TestTheRetireLockInterleaving::test_release_racing_the_tick_returns_the_paper_exactly_once`.
6. **Admission UNCHANGED** — `::test_the_admission_floor_and_the_refusal_are_unchanged`
   (floor 256 MiB, paper floor, fail-closed `budget-reservation-saturated`, envelope key
   set == `ENVELOPE_KEYS`, containment "none"/unit None; plus a structural pin: no
   orphan/ttl parameter on `RamGuard.__init__` — the TTL is a module constant, not a knob).
   `errors.py`/`budget.py` diff-EMPTY over the range is the integration-level ground.

## Pre-existing red adjudication (`test_l4_the_ram_guard_refusal_envelope_is_byte_unchanged`)

- **Diff-emptiness**: `git diff --stat f7149382f..2aeeb9197 -- daemon/services/ram_guard/errors.py
  daemon/services/ram_guard/budget.py tests/unit/tools/test_git_refusal_envelope.py` = EMPTY.
  The compared bytes are produced by `build_refusal_envelope` (`errors.py`) from the test's
  own sample dict (`test_git_refusal_envelope.py`) — producer, inputs and pin all
  byte-identical across the range ⇒ the outcome at base equals the outcome at tip.
- **Dated introduction (stronger than diff-emptiness)**: the failure content is exactly
  `budget_kind "hard"→""` + missing `holders_total`/`holders` — the C2 envelope shape. That
  shape was introduced by ancestor `e542593ae` (2026-12-15, "the refusal says WHO is holding
  the fleet (C2)", proven an ancestor of base `f7149382f`); the pin was last touched by
  `9e2ab6965` (2026-12-11), which predates it. Both are ancestors of the base ⇒ the drift
  existed at the base.
- **Tip reproduction**: scoped re-run at tip: 7 passed, 1 failed — the drift content matches
  the handoff's prediction exactly.
- **NOT-VERIFIABLE (volunteered)**: an actual BASE-TREE EXECUTION — the one-worktree fence
  (no second worktree, no /tmp copy) forbids checking out `f7149382f` to run the pin there.
  The pre-existence claim above is therefore documentary (diff-emptiness + dated ancestor),
  not an executed base leg. The developer's HANDOFF states the same gap ("the tester's base
  leg should confirm").
- **Not in QUARANTINE.md**: no entry exists for `test_git_refusal_envelope` (grep over
  `.agents/tester/QUARANTINE.md` = no hit) — the attribution here is this lane's own
  evidence, not a ledger carry-forward.

## Sensitivity (mandatory) — `test/packs/sonic_ram_guard_orphan_mutants.sh`

Registered ONE row in `.agents/tester/PACKS.md` (tagged sonic). Mutants are RUNTIME
monkeypatches via a pytest plugin generated into the gitignored `.pytest-scratch` — zero
tracked files touched (git status clean except the untracked pack script). Plugin patches
land in `pytest_collection_finish(session)` — AFTER test modules import their own constant
bindings, so tests keep pristine loop bounds while the guard's call-time reads see the
mutation. **`RESULT: PASS` twice consecutively, all 5 legs exact, 46.4 s wall** (the second
run proves determinism; the registered caller cap is 300 s):

| Leg | Mutation | Expected | Observed |
|---|---|---|---|
| 1 positive control | plugin loaded, INERT | 159 passed / 0 failed | EXACT ✓ |
| 2 ttl | `_ttl_liveness_clear → False` (backstop's only retire path dead) | 2 red: `…reclaims_a_record_the_evidence_leg_cannot_prove_gone`, `…reclaims_a_dir_present_record_too` | EXACT ✓ (157/2) |
| 3 provengone | `RAM_GUARD_PROVEN_GONE_TICKS := 10**9` | 5 red: fast-exit, fence-off, holders-shape, race exactly-once, re-pinned leaks fence-off | EXACT ✓ (154/5) |
| 4 double | `_retire_record` re-releases after clearing `reservation_returned` | 3 red: every `release_grant` CALL-counting observer (orphan race, C2 raise-retry, lock-interleaving) | EXACT ✓ (156/3) |
| 5 l4pin | none (attribution leg) | the documented pre-existing red reproduces | EXACT ✓ |

Bring-up notes (kept for honesty): two harness defects found and fixed while building the
pack — (a) `pytest_collection_finish(config)` is refused at registration (hookspec takes
`session`); (b) the CONSTANT TTL mutant (`RAM_GUARD_ORPHAN_TTL_TICKS:=huge`) is unusable:
the re-pinned leaks node re-imports the constant at CALL time (mid-function import) and
drove `range(huge)` — observed as a pytest-timeout kill in
`TestTheUnitVanishRetirement::test_the_fence_off_gate_keeps_the_paper_and_the_record`;
the bounded method-patch mutant replaces it. The initial `double` prediction (1 red) was
corrected to the true discriminating set (3 reds) — both extra reds are exactly-once
call-counting observers, consistent with the mutation.

## Not-verifiables (volunteered)

1. Base-tree EXECUTION of the L4 pin (one-worktree fence) — see above.
2. Live-daemon end-to-end of both legs — the handoff's own fence (live daemon v0.32.82 not
   poked/restarted); the legs take effect only after deploy+promote.
3. The TTL backstop's TRACKED (`cmd &`) branch — implemented but no new node exercises a
   tracked record (handoff-disclosed); the mutant legs above do not reach it either.
4. The broad `tests/unit/services/ + tests/unit/routers/` sweep was NOT run (front-door disk
   steer); the module's partial-failure attribution from that aborted sweep remains
   UNVERIFIED by anyone (handoff-disclosed).

## Footprint & fences

- Free space probed before/after: 19,459,366,912 B → 18,131,894,272 B — never below the
  12,884,901,888 B floor; no `budget-reservation-saturated` refusal was issued to this lane
  (no holders ledger to include).
- Worktree `.pytest-scratch`: 4.0K before lanes → 3.5M peak (session dirs) → **4.0K after
  pruning** (session dirs + debug scratch removed). No new worktree, no /tmp copy, no
  `go clean -cache`, no whole-tree suite, no tracked file modified (`git status --porcelain`
  = only the untracked `test/packs/sonic_ram_guard_orphan_mutants.sh`).
- `du -sh` worktree at lane end: 466M (unchanged from the handoff's post-prune figure).
