# HANDOFF — v0.33.9 "THE TRUTHFULNESS TRIO" (stage-only, NO promote)

Integration tip: `f7ec52c22` on `feature/v0.33.9-truthfulness-trio` (pushed to origin).
Cut base: `c55cf0ef0` (= `origin/latest` = tag `v0.33.7`, the live release).
Delta over `v0.33.7` at this tip (pre-version-bump): **11 files, +2219/-99**.
After the integrator's four-site version bump the trunk tip's delta is **15 files, +2223/-103**.
Migration delta `v0.33.7..<this tip>` under `daemon/migrations/versions/`: **EMPTY (0 files)** —
166 distinct migration prefixes == 166 `.sql` files (corpus invariant holds).

**RELEASE STATUS: THE RELEASE LEGS ARE HELD.** `origin/latest` is untouched at `c55cf0ef0`;
no `v0.33.8`/`v0.33.9` tag exists; nothing was staged, promoted, armed, restarted or written
to any `.env`/DB. The front door's hard rule: the only coherent base is the consult lane's
MERGED TRUNK TIP, because promoting `v0.33.8` and then `v0.33.9` built on `c55cf0ef0` would
silently REMOVE the consult bundle (`daemon/tools/futurer_bundle.py`, absent from this tree)
from the live tree. Live evidence at hand-off: `git ls-remote origin refs/heads/latest` =
`c55cf0ef0`; `git ls-remote --tags origin 'v0.33.8*'` = empty; `merge-base(this branch,
feature/v0.33.8-futurer-consult-bundle)` = `c55cf0ef0` = this cut's base exactly. The local
consult branch `50be9cc22` was deliberately NOT baked in: it is unpublished and moving.

## Files touched across modules

Per module (disjoint file sets; every merge was clean — `ort`, zero conflicts):

- **probe-outcome** (item 3 — the only implementation) — `daemon/tools/upgrade_tools.py`,
  `scripts/upgrade/lib.sh`, `scripts/upgrade/status.sh`,
  `tests/unit/tools/test_upgrade_tools.py`, `tests/mocks/upgrade_tools_live_safety_mock.py`,
  NEW `tests/unit/tools/test_probe_outcome_truthfulness.py` (34 nodes).
- **close-receipt-pins** (item 1) — `scripts/maintenance/retire_stage_trees.sh` (the one
  source file, the `kv-leg` line fix its pins earned) and NEW
  `tests/unit/test_truthful_close_receipt_pins.py` (7 nodes: P1, P2, P3, P4, P5 x2 + the
  seam guard).
- **census-tier-pins** (item 2 — pin-only, NO source file) — NEW
  `tests/unit/test_disk_watchdog_stage_tree_repo_tier.py` (9 nodes).
- **close-line-spec** (the runbook half of item 1 — doc-only) —
  `docs/runbooks/stage-tree-lifecycle.md` (one line: the fenced `wt-stage-close:` spec gains
  `kv-leg=` in the emitter's exact position).
- **release-vehicle** — `CHANGELOG.md` (the `## [v0.33.9]` entry + one precision correction).

## What changed

1. **The self-probe names WHICH failure it saw (item 3).** The daemon self-probe returned
   `None` for every failure — a socket timeout, a connection-refused, an HTTP 503, a
   thread-level surprise — and every render printed the same flat "not answering"; the
   sibling shell surface had the same defect from the other side (`status.sh` ran the house
   classifier inside a `$( )` subshell, so the globals never reached the parent, and
   `_probe_once_classified` captured curl's exit code and then DISCARDED it). The outcome is
   now structured on BOTH surfaces and the failure states render distinctly:
   timeout -> `did not answer in <N>s` (python `3.0s`, shell `5s` — each surface renders its
   OWN real budget, read from the live constant/global, never a re-stated literal);
   refused -> `not reachable (connection refused)`; a reachable-but-non-2xx daemon ->
   `answered with HTTP <code>`; no port -> `self-probe unavailable (no daemon port resolved)`;
   anything else -> `probe failed (<reason>)`; answered-but-unusable body -> `answered but the
   body was not valid JSON`. The flat "not answering" verdict is gone from every probe render
   on both surfaces. The probe BUDGETS are unchanged.
2. **The close receipt names the leg it could not close (item 1).** The receipt's ownership
   leg and build-identity invariants already HELD on trunk (the brief's premise was false at
   trunk; it was true of the pre-invariant tree `d291cc65a^`), so they are now PINNED on the
   PRODUCED RECEIPT rather than re-implemented. The real gap — the `wt-stage-close:` line
   carried no kv-leg status, so a close with a PENDING kv leg printed `rc=0` (the git-remove
   rc, not "every leg closed") while the house greps STDOUT — is FIXED: the line now carries
   `kv-leg=<settled|pending-executor|executor-receipted|unverified>`, the record's own
   vocabulary, resolved ONCE (`kv_verification`) and written TWICE (line + record), so the two
   surfaces can never disagree. Additive only: no field removed or renamed, stream order
   unchanged, the executor stays DB-free (the verb is never run — the debt is only recorded).
3. **The stage-tree census names the root it read (item 2, pin-only).** The repo-tier lever was
   ALREADY FIXED at `6d4156c1` (v0.33.6): the managed key `limits.disk_watchdog_stage_tree_repo`
   WINS over the explicit env tier `ENSEMBLE_STAGE_TREE_REPO`, both unset DISABLES the census
   with the named `stage-tree-repo-unset` error, and the implicit `.git` cwd walk-up stays DEAD.
   The deliverable is a behavioural pin on the census RESULT, not source text, plus the doc
   pins (`.env.prod.example` says RESTART and names both load sites; the Empress advisory says
   "restart the daemon") and the guard that the DB tier stays SYSTEM-LOCKED.
4. **The house spec follows the emitter.** `docs/runbooks/stage-tree-lifecycle.md` now carries
   the `kv-leg=` token in the fenced `wt-stage-close:` spec, with the four tokens matching the
   code's `kv_verification` expression token-for-token.

## What is UNTESTED

- **NO full-repo suite sweep.** The integrator ran the cut's affected surface (1268 nodes) plus
  the neighbour packages, NOT the whole repo suite; the tester owns that.
- **The `unverified` kv-leg token's PRODUCTION reachability is UNTESTED.** Its vocabulary
  membership is pinned; the scenario that produces it (a census file inside the tree, so the
  re-read cannot be performed) is exercised only by a fixture — no real deployment does that.
- **The two failure budgets are deliberately different** (python 3.0s vs curl 5s), so the two
  surfaces agree on the outcome CLASS, never on the seconds; no test asserts cross-surface
  second-equality (it would be false by design).
- **The integration seam between the two surfaces is pinned only where the parity fixture
  reaches it.** `TestReadPairParity` exercises the no-listener case (both surfaces ->
  `not reachable`); the timeout case is pinned per surface (python 3.0s, shell 5s) but NOT
  cross-surface in one run.
- **The live host's census is still DISABLED** — that is the OPERATOR's step (set the env tier
  and restart), FENCED OUT of this cut. No live-path exercise happened here.
- **The `handback_is_active_state` surface was judged OUT OF SCOPE and is already
  distinguishable** (`kind=budget` for the timeout vs `kind=state`/`kind=nonzero_exit` for an
  answered probe) and already behaviourally pinned by `tests/test_bounded_subprocess_waits.sh`
  (sites 4b/4c) and `tests/packs/promote_handback_halt_gate_legs_test.sh`. No new pin was added
  because the existing ones already fail when the behaviour regresses.

## Known risks

- **The RELEASE IS HELD** (see the status header). Until the consult lane's merged trunk tip
  carries `daemon/tools/futurer_bundle.py`, this cut must not be staged: promoting `v0.33.8`
  then `v0.33.9` from this base would remove the bundle from the live tree.
- **The version-bump FROM value is ambiguous and is STATED, not resolved:** the four sites read
  `0.33.7` at this cut's base, while `v0.33.8` belongs to the consult cut. The slot is
  `v0.33.9` either way. If the consult merge lands first, one `patch` bump reads
  `0.33.8 -> 0.33.9`; otherwise `0.33.7 -> 0.33.9` needs the bump applied and the intermediate
  squashed so the transient `0.33.8` never enters history.
- **The flat verdict survives on three surfaces OUT OF SCOPE, by explicit fence:**
  `scripts/upgrade/lib.sh:13302` (`gate_version`'s WARN), `scripts/deploy.sh:420`,
  `scripts/watchdog-watcher.sh:661`. The two python render surfaces and `status.sh` are fixed.
- **The sibling census pins are WEAKER than the new ones:** in
  `tests/unit/services/disk_watchdog/test_drain_safe_census.py` item-05, the managed-key case
  CANNOT fail on an order inversion because its fixture repo has no members — the inversion
  mutant that kills the new pin is invisible to them. REPORTED, not fixed (that file is in no
  module's set).
- **`status.sh` now runs the house classifier in the PARENT shell** (it used to run inside a
  `$( )` subshell). The gate readers consume `_PROBE_STATUS`, which is unchanged; the display
  path is the only consumer of the newly published `_PROBE_CURL_RC`/`_PROBE_MAX_TIME_S`.
- **The `kv-leg` field sits between `rc` and `build-identity`.** Every consumer found parses
  `key=value` (`daemon/services/disk_watchdog/stage_tree_leg.py:504` `_KV_RE`, the pack's
  `close_fields()` at `:199-207`), so no positional reader breaks — but a future consumer that
  assumes a fixed field ORDER would.
- **The six pre-existing base reds** (3 in `tests/unit/tools/test_upgrade_tools.py`, 3 in
  `tests/unit/services/disk_watchdog/`) are untouched by this cut — measured IDENTICALLY at the
  base and at the merged tip. They are NOT re-pointed here.
- **The CHANGELOG's tag-to-tag range cannot be spelled out** (the `v0.33.9` tag does not exist
  yet); the endpoint is named as "this release commit" resolved by `git rev-parse <merge>^2`
  (with the split-bump caveat `<merge>^2^`). No sha is spelled out for that endpoint.

## How to verify

Run on the MERGED tree (`feature/v0.33.9-truthfulness-trio` @ `f7ec52c22`; the interpreter is
the shared venv — a worktree has no venv of its own, so PROVE the import path first:
`python -c "import daemon; print(daemon.__file__)"` must point INSIDE the tree under test):

```
PY=/home/nea/ensemble-src/.venv/bin/python
cd <merged tree>

# 1. the three new pin files — 50 nodes, all GREEN
$PY -m pytest tests/unit/tools/test_probe_outcome_truthfulness.py \
               tests/unit/test_truthful_close_receipt_pins.py \
               tests/unit/test_disk_watchdog_stage_tree_repo_tier.py -q
#   EXPECT: 50 passed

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
#   EXPECT: 6 failed, 1268 passed
#   the 6 are the PRE-EXISTING base reds, named:
#     test_upgrade_tools.py::TestArmPreflightDbPreflight::test_promote_shell_change_is_confined_to_the_two_sanctioned_hunks
#     test_upgrade_tools.py::TestArmPreflightStopScriptSibling::test_passes_present_executable_sibling_arms
#     test_upgrade_tools.py::TestScriptsPinSelfAdvance::test_ac_d4_3_non_git_pin_is_never_eligible
#     disk_watchdog/test_measurement_age_chain.py::test_pin_c_the_operator_override_mint_carries_the_samples_stamp
#     disk_watchdog/test_service_no_fake_zero.py::test_pin7a_the_operator_override_mint_carries_the_samples_reading
#     disk_watchdog/test_service_no_fake_zero.py::test_pin7b_the_work_due_mint_carries_the_samples_reading

# 5. the RED legs (a pin that cannot fail is worth nothing) — run the pins against the
#    PRE-INVARIANT trees; each MUST be RED for the RIGHT reason:
#    item 1: RETIRE_STAGE_TREES_SCRIPT_OVERRIDE=<the d291cc65a^ executor> -> 5 failed / 2 passed
#             (P1, P2, P3 and BOTH P5 line pins RED)
#    item 2: run the pin file inside a 6d4156c1^ checkout -> 2 failed / 7 passed
#    item 3: run the new pin file against the pre-fix tree -> 18 failed / 16 passed
```

## Bash-raises used

**none.** No command exceeded the 600 s default, so no raise from sonic-leader was consumed.
Every long run (the 374 s integrated sweep, the 152 s neighbour sweep, the 92 s disk-watchdog
package, the close-authority pack) was executed as a BACKGROUND `proc`, never as a blocking
bash call. The `git worktree remove` / `git merge --no-ff` calls were all short. One fleet-wide
RAM-guard refusal (`budget-reservation-saturated`) blocked two bash calls while other lanes
held the fleet reservation; the work was retried after the budget freed and NOTHING was
partially applied (the guard refused before arming).

## Complexity self-assessment

**MEDIUM.** Assessed at plan-open, after the explore and the plan, before any dispatch — and
NOT raised to high, for these reasons: three items, but two of them are PIN-ONLY (test files,
no source), so the depth is bounded; the one implementation touches three source files of
which one (`scripts/upgrade/lib.sh`) is shared, and that change is one published global plus
one call site; two existing pins needed re-pointing (not weakening); every acceptance has a
failable test with a RED leg on a pre-invariant tree and a mutation proof. The heaviness that
was NOT in the cut: the release legs (version bump, trunk write, tag, stage) are held on the
consult lane's trunk tip, which is a SEQUENCING constraint, not complexity.
No override was applied: the verdict is `medium` and stands as assessed.
