# HANDOFF — v0.33.9 "THE TRUTHFULNESS TRIO" (stage-only, NO promote)

**Content tip: `d880d41d`** on `feature/v0.33.9-truthfulness-trio` (pushed). This HANDOFF commit
rides ON TOP of it (a commit cannot contain its own sha; the content tip is the one that
carries the cut's code, tests, doc and CHANGELOG entry).
**Cut base: `c55cf0ef0`** (= `origin/latest` = tag `v0.33.7`, the live release).
**Content delta over `v0.33.7`** (the five module branches, EXCLUDING this file and the
CHANGELOG's own lines, which are written after the measurement): **10 files, +2423/-100**
(`git diff --numstat c55cf0ef0 <content-tip> -- <the 10 files>`): the three ITEM branches 9 files (+2422/-99) and the runbook spec +1/-1; this file's own lines
are deliberately NOT counted (a file cannot truthfully count itself). The integrator's
four-site version bump (+4/-4, NOT run) lifts the trunk tip to 16 files.
**Migration delta over `v0.33.7` under `daemon/migrations/versions/`: EMPTY (0 files)** —
166 distinct prefixes == 166 `.sql` files.
**`contains_contract_phase` is TRUE** — `scripts/upgrade/stage.sh:457` derives it with
`grep -liE 'DROP[[:space:]]+TABLE|DROP[[:space:]]+COLUMN'` over `daemon/migrations/versions/*.sql`,
and **139 files match**. (A file count that merely MENTIONS the word "contract" is NOT the derivation and is
deliberately not quoted here.) Terminals:
`contains_contract_phase=true` is EXPECTED, and **`ENSEMBLE_ROLLBACK_SAFE=1` MUST be passed
explicitly at stage time** — the derive-path greps the WHOLE corpus and exits 78 on these
legacy trees; the EMPTY migration delta is what makes the explicit `=1` a truthful adjudication.

**RELEASE STATUS: THE RELEASE LEGS ARE HELD.** `origin/latest` is untouched at `c55cf0ef0`; no
`v0.33.8`/`v0.33.9` tag exists; nothing was staged, promoted, armed, restarted or written to any
`.env`/DB. The only coherent base is the consult lane's MERGED TRUNK TIP: promoting `v0.33.8`
and then a `v0.33.9` built on `c55cf0ef0` would silently REMOVE the consult bundle
(`daemon/tools/futurer_bundle.py`, absent from this tree) from the live tree. Live evidence at
hand-off: `git ls-remote origin refs/heads/latest` = `c55cf0ef0`; `git ls-remote --tags origin
'v0.33.8*'` = empty; `merge-base(this branch, feature/v0.33.8-futurer-consult-bundle)` =
`c55cf0ef0` = this cut's base exactly. The local, moving `50be9cc22` was deliberately NOT baked in.

## Files touched across modules

Per module (disjoint file sets; every merge clean — `ort`, zero conflicts):

- **probe-outcome** (item 3 — the implementation) — `daemon/tools/upgrade_tools.py`,
  `scripts/upgrade/lib.sh`, `scripts/upgrade/status.sh`,
  `tests/unit/tools/test_upgrade_tools.py`, `tests/mocks/upgrade_tools_live_safety_mock.py`,
  NEW `tests/unit/tools/test_probe_outcome_truthfulness.py` (**38 nodes**).
- **close-receipt-pins** (item 1) — `scripts/maintenance/retire_stage_trees.sh` (the one source
  file) and NEW `tests/unit/test_truthful_close_receipt_pins.py` (**8 nodes**: P1, P2, P3, P4,
  P5 x2, P6, + the seam guard).
- **census-tier-pins** (item 2 — pin-only, NO source file) — NEW
  `tests/unit/test_disk_watchdog_stage_tree_repo_tier.py` (**9 nodes**).
- **close-line-spec** (the runbook half of item 1 — doc-only) —
  `docs/runbooks/stage-tree-lifecycle.md` (one line: the fenced `wt-stage-close:` spec gains
  `kv-leg=` in the emitter's exact position).
- **release-vehicle** — `CHANGELOG.md` (the `## [v0.33.9]` entry + its precision corrections).
- (the lead's 5th-file note) `features/v0.33.9-close-line-spec` at `64f4c6a6d` is the FIFTH
  module the CHANGELOG names as the runbook half of item 1.

**New pin nodes: 55** (38 + 8 + 9).

## What changed

1. **The self-probe names WHICH failure it saw (item 3).** The self-probe returned `None` for
   every failure — a socket timeout, a connection-refused, an HTTP 503, a thread-level
   surprise — and every render printed the same flat "not answering"; the sibling shell surface
   had the same defect from the other side (`status.sh` ran the house classifier inside a `$( )`
   subshell, so the globals never reached the parent, and `_probe_once_classified` captured
   curl's exit code and DISCARDED it). The outcome is now structured on BOTH surfaces:
   timeout -> `did not answer in <N>s`; refused -> `not reachable (connection refused)`;
   reachable-but-non-2xx -> `answered with HTTP <code>`; no port -> `self-probe unavailable
   (no daemon port resolved)`; else -> `probe failed (<reason>)`; answered-but-unusable body ->
   `answered but the body was not valid JSON`. "not answering" is gone from every probe render
   on both surfaces. The budgets are unchanged (python 3.0s socket / 4.0s outer wait_for; curl 5s).
2. **RE-DISPATCH FIX (item 3, MINOR): the rendered timeout N is now the bound that ACTUALLY
   expired.** There are TWO python timeout paths: the socket path (3.0s) and the outer
   `asyncio.wait_for` grace (4.0s, `_PROBE_OUTER_TIMEOUT_S = _PROBE_TIMEOUT_S + 1.0`); the old
   render named 3.0s on both. `ProbeOutcome` now carries `timeout_s` (the bound that expired)
   and the render names IT. `asyncio.to_thread` is not cancellable, so the thread still outlives
   the wait — now honestly rendered as 4.0s.
3. **The close receipt names the leg it could not close (item 1).** The receipt's ownership leg
   and build-identity invariants already HELD on trunk (the brief's premise was false at trunk;
   it was true of the pre-invariant tree `d291cc65a^`) — they are PINNED on the PRODUCED RECEIPT.
   The real gap — the `wt-stage-close:` line carried no kv-leg status, so a close with a PENDING
   kv leg printed `rc=0` (the git-remove rc, not "every leg closed") while the house greps
   STDOUT — is FIXED: the line carries
   `kv-leg=<settled|pending-executor|executor-receipted|unverified>`, the record's own
   vocabulary, resolved ONCE (`kv_verification`) and written TWICE (line + record). Additive
   only, stream order unchanged, executor stays DB-free.
4. **RE-DISPATCH FIX (item 1, BLOCKING): `overdue` DOMINATES `reconciled`.** The precedence was
   `reconciled` before `overdue`, so a close with BOTH a receipted and a non-receipted `active`
   census row for the same path rendered `rc=0 kv-leg=executor-receipted` (success-sounding)
   while a leg was genuinely pending. The expression is now `unverified` > `pending-executor` >
   `executor-receipted` > `settled` (a pure reorder, so the script's line numbers did not move).
   P6 pins the mixed state ON THE OPERATOR LINE. **AND the adjudicated cleanup (`3d71698f0`,
   merged `e61418f4c`) — comments and docstrings ONLY, no behaviour change:** the emitter's
   comment and the P6/helper docstrings said the census was STATIC; the lead adjudicated that
   over-claim wrong (the census is SHARED) and it now says so. `receipted_keys` is ALL-OR-EMPTY
   (`if kv_receipt: for action in actions: status = executor-receipted` receipts EVERY action),
   so a static census can never produce the mixed state — the second row must APPEAR BETWEEN THE
   TWO READS, which is what the P6 helper injects.
5. **The stage-tree census names the root it read (item 2, pin-only).** The repo-tier lever was
   ALREADY FIXED at `6d4156c1` (v0.33.6): the managed key `limits.disk_watchdog_stage_tree_repo`
   WINS over the explicit env tier `ENSEMBLE_STAGE_TREE_REPO`, both unset DISABLES the census
   with the named `stage-tree-repo-unset` error, and the implicit `.git` cwd walk-up stays DEAD.
   The deliverable is a BEHAVIOURAL pin on the census RESULT plus the doc pins and the guard
   that the DB tier stays SYSTEM-LOCKED.
6. **The house spec follows the emitter.** `docs/runbooks/stage-tree-lifecycle.md` carries the
   `kv-leg=` token in the fenced `wt-stage-close:` spec, in the emitter's field position.

## What is UNTESTED

- **NO full-repo suite sweep.** The integrator ran the cut's affected surface (1279 nodes) and
  the neighbour packages, NOT the whole repo suite; the tester owns that.
- **The `unverified` kv-leg token's PRODUCTION reachability is UNTESTED.** Its vocabulary
  membership is pinned and a fixture reaches it; no real deployment does (the scenario needs the
  census file inside the tree).
- **The P6 mixed-state fixture is TIMING-DEPENDENT (not a race, but not in-process either).**
  The executor is a SUBPROCESS, so the only way to make the census differ between its two reads
  is a helper process that waits for the evidence dir (created AFTER the decision pass) and then
  appends a second `active` row. The ordering is guaranteed by the pipeline
  (ctx read -> attestation -> removal -> re-read) and the window is wide (it includes
  `git worktree remove`), but the helper is a background process and its read-modify-write of the
  census file is unlocked. If a future refactor removes the removal step from between the reads,
  the window narrows. P6 asserts the produced LINE, so a helper that loses the window fails RED
  (never a silent pass).
- **The two failure budgets are deliberately different** (python 3.0/4.0 vs curl 5), so the two
  surfaces agree on the outcome CLASS, never on the seconds; no test asserts cross-surface
  second-equality (it would be false by design).
- **The integration seam between the two surfaces is pinned only where the parity fixture
  reaches it** (`TestReadPairParity` exercises the no-listener case); the timeout case is pinned
  per surface, not cross-surface in one run.
- **The live host's census is still DISABLED** — the OPERATOR's step (set the env tier and
  restart), FENCED OUT of this cut.
- **The `handback_is_active_state` surface is OUT OF SCOPE and already distinguishable**
  (`kind=budget` vs `kind=state`/`kind=nonzero_exit`), already behaviourally pinned by
  `tests/test_bounded_subprocess_waits.sh` (sites 4b/4c) and
  `tests/packs/promote_handback_halt_gate_legs_test.sh`.

## Known risks

- **THE MIXED-STATE RULE (the re-dispatch's blocking finding), stated here because the reviewer
  found the hole undisclosed.** `reconciled` and `overdue` are disjoint but NOT mutually
  exclusive. `overdue` now dominates, so a close with BOTH a receipted and a non-receipted
  `active` row for the same path reads `kv-leg=pending-executor` and never the success-sounding
  `kv-leg=executor-receipted`. **HOWEVER — the reachable path to the mixed state is NOT the
  "two rows in a static census" one the lead prescribed**: `kv_retire_actions` (:2807) appends
  one action per row with NO filter, and `if kv_receipt: for action in actions: action["status"]
  = "executor-receipted"` (:3111-3117) receipts ALL of them, so `receipted_keys` (:3142) is
  either ALL keys (with a receipt) or EMPTY (without). With a STATIC census the two lists can
  never both be non-empty: either every active row is reconciled or every active row is overdue
  (measured verdicts). The mixed state therefore requires the census FILE to differ between the
  two reads — the shared census is an export other lanes refresh, and the executor reads it
  twice (`Ctx()` at :1349, then `read_census` at :3131). **The emitter's own comment at
  :3124-3130 over-CLAIMED**: it said the census was STATIC ("... the read therefore yields the
  SAME rows ..."). True of this path's own writes, FALSE against other writers of the SHARED
  census export. **CORRECTED at `3d71698f0` (merged `e61418f4c`), comments only**: the block now
  says this path writes no census but the census is SHARED (another lane, or a re-armed claim,
  can change it between the decision-pass read and the re-read — exactly the mixed state), and
  the P6 docstring and the helper docstring say the same. 6 lines in, 6 lines out, so every
  CHANGELOG citation still resolves (verified :3174 :3184 :3204 :3247 :3274 :3532 :831 :850).
- **The RELEASE IS HELD** (see the status header). Until the consult lane's merged trunk tip
  carries `daemon/tools/futurer_bundle.py`, this cut must not be staged.
- **The version-bump FROM value is ambiguous and is STATED, not resolved:** the four sites read
  `0.33.7` at this cut's base, while `v0.33.8` belongs to the consult cut. The slot is `v0.33.9`
  either way.
- **The flat verdict survives on three surfaces OUT OF SCOPE, by explicit fence:**
  `scripts/upgrade/lib.sh:13302` (`gate_version`'s WARN), `scripts/deploy.sh:420`,
  `scripts/watchdog-watcher.sh:661`.
- **The sibling census pins are WEAKER than the new ones:**
  `tests/unit/services/disk_watchdog/test_drain_safe_census.py` item-05's managed-key case cannot
  fail on an order inversion (its fixture repo has no members; `census_stage_trees` on a bogus
  root returns `enabled=True` with an error). REPORTED, not fixed.
- **The `kv-leg` field sits between `rc` and `build-identity`.** Every consumer found parses
  `key=value` (`daemon/services/disk_watchdog/stage_tree_leg.py:504` `_KV_RE`; the pack's
  `close_fields()` at `:199-207`; `tests/unit/test_stage_tree_s2o3_leg.py:987`) — a future
  consumer assuming a fixed field ORDER would break.
- **The six pre-existing base reds** (3 in `tests/unit/tools/test_upgrade_tools.py`, 3 in
  `tests/unit/services/disk_watchdog/`) are untouched — measured identically at base and tip.
- **The CHANGELOG's tag-to-tag range cannot be spelled out** (the `v0.33.9` tag does not exist);
  the endpoint is "this release commit" via `git rev-parse <merge>^2` (split-bump caveat `^2^`).

## How to verify

Run on the MERGED tree (`feature/v0.33.9-truthfulness-trio` @ `4db7314a2`; the interpreter is the
shared venv — a worktree has no venv of its own, so PROVE the import path first:
`python -c "import daemon; print(daemon.__file__)"` must point INSIDE the tree under test):

```
PY=/home/nea/ensemble-src/.venv/bin/python
cd <merged tree>

# 1. the three new pin files — 55 nodes, all GREEN
$PY -m pytest tests/unit/tools/test_probe_outcome_truthfulness.py \
               tests/unit/test_truthful_close_receipt_pins.py \
               tests/unit/test_disk_watchdog_stage_tree_repo_tier.py -q
#   EXPECT: 55 passed   (38 + 8 + 9)

# 2. the re-pointed cross-surface parity pin
$PY -m pytest "tests/unit/tools/test_upgrade_tools.py::TestReadPairParity" -q
#   EXPECT: 1 passed

# 3. the close-receipt neighbours + the close-authority pack
$PY -m pytest tests/unit/test_stage_tree_s2o3_leg.py \
               tests/unit/services/disk_watchdog/test_stage_tree_leg.py \
               tests/unit/test_retire_stage_trees.py -q
#   EXPECT: 166 passed
bash test/packs/stage_tree_close_authority_sonic_test.sh
#   EXPECT: RESULT: PASS=2 FAIL=0   (POS-CONTROL: 3/3)

# 4. the full cut surface — NET-NEW REDS MUST BE 0
$PY -m pytest tests/unit/tools/test_upgrade_tools.py \
               tests/unit/tools/test_probe_outcome_truthfulness.py \
               tests/unit/test_truthful_close_receipt_pins.py \
               tests/unit/test_stage_tree_s2o3_leg.py \
               tests/unit/services/disk_watchdog/ \
               tests/unit/test_retire_stage_trees.py \
               tests/unit/test_disk_watchdog_stage_tree_repo_tier.py \
               tests/integration/test_consumer_enablement.py -q
#   EXPECT: 6 failed, 1273 passed   (was 1268 before the two re-dispatch fixes added 5 nodes)
#   the 6 are the PRE-EXISTING base reds, named:
#     test_upgrade_tools.py::TestArmPreflightDbPreflight::test_promote_shell_change_is_confined_to_the_two_sanctioned_hunks
#     test_upgrade_tools.py::TestArmPreflightStopScriptSibling::test_passes_present_executable_sibling_arms
#     test_upgrade_tools.py::TestScriptsPinSelfAdvance::test_ac_d4_3_non_git_pin_is_never_eligible
#     disk_watchdog/test_measurement_age_chain.py::test_pin_c_the_operator_override_mint_carries_the_samples_stamp
#     disk_watchdog/test_service_no_fake_zero.py::test_pin7a_the_operator_override_mint_carries_the_samples_reading
#     disk_watchdog/test_service_no_fake_zero.py::test_pin7b_the_work_due_mint_carries_the_samples_reading

# 5. the RED legs (a pin that cannot fail is worth nothing) — each MUST be RED for the RIGHT reason
#    item 1  : RETIRE_STAGE_TREES_SCRIPT_OVERRIDE=<the d291cc65a^ executor> -> 5 failed / 2 passed
#              (P1, P2, P3 and BOTH P5 line pins)
#    item 1  : the P6 MIXED-STATE leg is proven by the PRECEDENCE MUTANT (revert `overdue` dominance):
#              RED with `assert 'executor-receipted' == 'pending-executor'` — the line reading
#              kv-leg=executor-receipted while a leg is pending. (d291cc65a^ has NO kv-leg token at
#              all, so a mixed-state run there would fail for the WRONG reason.)
#    item 2  : the pin file inside a 6d4156c1^ checkout -> 2 failed / 7 passed
#    item 3  : the pin file against the cut base -> 18 failed / 16 passed; the timeout-bound pins
#              against b5bc8b209 -> 4 failed (the outer path named 3.0s after waiting 4.0s)
```

## Bash-raises used

**none.** No command exceeded the 600 s default, so no raise from sonic-leader was consumed.
Every long run (the 366 s and 374 s integrated sweeps, the 152 s neighbour sweep, the 92 s
disk-watchdog package, the close-authority pack) ran as a BACKGROUND `proc`, never as a blocking
bash call. One fleet-wide RAM-guard refusal (`budget-reservation-saturated`) blocked two bash
calls while other lanes held the fleet reservation; the work was retried after the budget freed
and NOTHING was partially applied (the guard refuses before arming).

## Complexity self-assessment

**MEDIUM.** Assessed at plan-open, after the explore and the plan, before any dispatch. Two of
the three items were PIN-ONLY, so the depth was bounded; the one implementation touches three
source files of which one (`scripts/upgrade/lib.sh`) is shared, and that change is one published
global plus one call site. The re-dispatch added two surgical fixes (a precedence reorder and a
rendered bound), each with a failable pin and a mutation proof. No override was applied: the
verdict is `medium` and stands as assessed.
