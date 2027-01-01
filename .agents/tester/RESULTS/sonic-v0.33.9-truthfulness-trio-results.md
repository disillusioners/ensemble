# SONIC RE-VERIFY RESULTS — v0.33.9 "THE TRUTHFULNESS TRIO"

**Verdict: TEST: PASS** (one minor doc-claim anomaly, reported separately — see §7)

- **Tip under test:** `a6a379b9f` (content tip `d880d41de`), branch `feature/v0.33.9-truthfulness-trio`, PUSHED.
- **Base:** `c55cf0ef0` (= `origin/latest` = tag `v0.33.7`). Trunk untouched.
- **Tester worktree (mine, detached @ a6a379b9f):** `/home/nea/ensemble-src-wt-sonic-tester-v0339-r2`
- **Base comparison worktree (mine, detached @ c55cf0ef0):** `/home/nea/ensemble-src-wt-sonic-tester-v0339-r2-base`
- **Interpreter:** `/home/nea/ensemble-src/.venv/bin/python` (py 3.13.15). Proven:
  `sys.executable=/home/nea/ensemble-src/.venv/bin/python` and
  `daemon.__file__=/home/nea/ensemble-src-wt-sonic-tester-v0339-r2/daemon/__init__.py`
  (asserted to be INSIDE the worktree under test before any result was trusted).
- **Fences honoured:** no write to the live install (`/home/nea/agents-ensemble`), no write to the
  live checkout's working tree (`/home/nea/ensemble-src`), no env/DB write, no restart, no promote,
  no tag, no stage. Every mutation was made on a COPY inside the tester worktree and restored
  byte-identically (sha256 recorded below). The tip tree ends CLEAN (`git status --porcelain` empty).

---

## 0. CARRIES — byte-identity confirmed (so those proofs carry by identity)

`git diff --name-only cf248c528..a6a379b9f` →
`HANDOFF.md, CHANGELOG.md, daemon/tools/upgrade_tools.py, scripts/maintenance/retire_stage_trees.sh,
tests/unit/test_truthful_close_receipt_pins.py, tests/unit/tools/test_probe_outcome_truthfulness.py`
— exactly six files. Per-file sha256 of the CARRIED files, `cf248c528` vs `a6a379b9f`:

| file | sha256 | verdict |
|---|---|---|
| `tests/unit/test_disk_watchdog_stage_tree_repo_tier.py` | `6c25c60c…87e45e1d` | IDENTICAL |
| `tests/unit/tools/test_upgrade_tools.py` | `e22bc9b8…867326b` | IDENTICAL |
| `tests/mocks/upgrade_tools_live_safety_mock.py` | `ab016d66…a80f4` | IDENTICAL |
| `scripts/upgrade/lib.sh` | `ab92240e…36db9f9` | IDENTICAL |
| `scripts/upgrade/status.sh` | `4539a392…e071c7f` | IDENTICAL |
| `docs/runbooks/stage-tree-lifecycle.md` | `ebd0cabd…9ae` | IDENTICAL |

⇒ the census-tier pin file, `test_upgrade_tools.py`, the live-safety mock, `lib.sh`, `status.sh` and
the runbook carry their `cf248c528` proofs BY IDENTITY. **NOT re-run** (except where the tip sweep
re-ran them anyway, below).

---

## 1. SENSITIVITY OF THE NEW PINS (planted mutants, on the tip, restored byte-identically)

### 1a — P6 mixed-state precedence mutant → RED (exactly 1 node)

Mutation (`scripts/maintenance/retire_stage_trees.sh`): the precedence reverted to `reconciled` before
`overdue` (tip: `unverified > pending-executor > executor-receipted > settled`).

Result: **1 failed, 7 passed** — the ONLY red is
`tests/unit/test_truthful_close_receipt_pins.py::test_p6_the_mixed_state_line_reads_pending_executor`.

Verbatim RED:
```
E  AssertionError: wt-stage-close: path=…/test_p6_the_mixed_state_line_r0/wt-stage-v9.9.6-p6-mixed
   version=v9.9.6 tag=v9.9.6 tip=283b299d … rc=0 kv-leg=executor-receipted build-identity=UNPROVEN
   ownership-leg=S2-O2
E  registry: before=3 after=2
E  wt-stage-kv: path=… action=retire-claim-row key=wt.claim.house-lane … status=executor-receipted …
E  assert 'executor-receipted' == 'pending-executor'
E  - pending-executor
E  + executor-receipted
tests/unit/test_truthful_close_receipt_pins.py:936: AssertionError
```
⇒ the produced line reads `rc=0 kv-leg=executor-receipted` exactly as required.

### 1b — Timeout-bound render mutant → RED (exactly 2 nodes)

Mutation (`daemon/tools/upgrade_tools.py`): the render always names the socket budget
(`bound = _PROBE_TIMEOUT_S` instead of the carried `outcome.timeout_s`).

Result: **2 failed, 36 passed** —
`TestTimeoutBoundTruthfulness::test_outer_wait_for_path_names_the_outer_bound` and
`TestTimeoutBoundTruthfulness::test_the_two_paths_are_distinguishable`.

Verbatim RED:
```
E  AssertionError: did not answer in 3.0s
E  assert 'did not answer in 4.0s' in 'did not answer in 3.0s'
E  AssertionError: ('did not answer in 3.0s', 'did not answer in 3.0s')
E  assert 'did not answer in 3.0s' != 'did not answer in 3.0s'
```

### 1c — P1 / P2 (extra mutants, budget-permitted)

| mutant | result | red node | verbatim |
|---|---|---|---|
| P1: close record carries the RAW `ownership_leg` candidate | **1 failed, 7 passed** | `test_p1_close_receipt_leg_is_non_null_and_equals_the_leg_receipt` | `E assert None is not None` |
| P2a (the pin's OWN documented mutant): `identity = build_identity(tag, be_fields)` | **0 failed, 8 passed** | — | **DOES NOT KILL** — see §7 |
| P2b: the receipt's `build_identity` is wrong (`"UNPROVEN"`) | **2 failed, 6 passed** | `test_p2_close_receipt_and_attestation_agree_on_the_build_identity` (+ P3) | `E assert 'UNPROVEN' == 'PROVEN'` |

⇒ **P1 can fail. P2 can fail** (when the two writes of the one resolution DISAGREE).

**Restore proof** (after every mutant): `scripts/maintenance/retire_stage_trees.sh`
`sha256 = 63696a70ae75b04c7417461927b7cd46faad10225965288db28135914a42c4b7` and
`daemon/tools/upgrade_tools.py` `sha256 = 7eab65341926e6323f48f535d74fae1e9a84752c852aa4277d0834b8f0455f30`
— byte-identical to the tip in both cases; the tip tree ends clean.

---

## 2. POSITIVE CONTROL (what the CORRECT tree produces — same fixtures)

Driven directly from the pin module's own helpers (`/tmp/sonic-v0339-positive-control.py`):

**A — the P6 mixed-state close at the TIP's correct precedence:**
```
executor rc: 0
PRODUCED LINE: wt-stage-close: path=<tmp_path>/wt-stage-v9.9.6-p6-mixed … rc=0
                kv-leg=pending-executor build-identity=UNPROVEN ownership-leg=S2-O2
RECORD kv_retire_verification : pending-executor
RECORD kv_retire_overdue       : True
RECORD kv_retire_overdue_keys  : ['wt.active.feature/house-lane.house-reliability-pack']
RECORD kv_retire_reconciled    : ['wt.claim.house-lane']
```
⇒ same fixture, same inputs: the CORRECT precedence yields `pending-executor`, the mutant yields
`executor-receipted`. The leg discriminates a working system from a broken one.

**B — the two probe renders at the TIP's correct render:**
```
_PROBE_TIMEOUT_S      = 3.0
_PROBE_OUTER_TIMEOUT_S = 4.0
SOCKET-path render : did not answer in 3.0s
OUTER-path  render : did not answer in 4.0s
the two renders are distinguishable: True
```
⇒ the mutant renders `3.0s` on BOTH paths; the tip renders each path's true bound.

---

## 3. THE ① RED BASELINE — re-run at the pre-invariant tree (`d291cc65a^`)

Seam: `git show d291cc65a^:scripts/maintenance/retire_stage_trees.sh` into
`/tmp/sonic-v0339-seam-preinv/` **beside** a copy of `disk_reclaim_eligibility.py`
(byte-identical to the tip's: `1e16f3fe…f2e71`), then
`RETIRE_STAGE_TREES_SCRIPT_OVERRIDE=/tmp/sonic-v0339-seam-preinv/retire_stage_trees.sh`.

**Result: 6 failed, 2 passed** (the pin file grew to 8 tests, so the old "5 failed / 2 passed" is now 6/2):

| node | verdict |
|---|---|
| `test_p1_close_receipt_leg_is_non_null_and_equals_the_leg_receipt` | RED — `E assert None is not None` |
| `test_p2_close_receipt_and_attestation_agree_on_the_build_identity` | RED — `E assert 'PROVEN' == 'UNPROVEN'` |
| `test_p3_attach_record_is_unproven_by_design_while_a_close_can_be_proven` | RED — `unknown arg: --attach-receipt` (the pre-invariant executor has no attach surface) |
| `test_p5_the_close_line_carries_the_kv_leg_verdict` | RED — `the wt-stage-close: line carries NO kv-leg token` |
| `test_p5_the_line_token_spans_the_whole_kv_verdict_vocabulary` | RED — same missing token |
| `test_p6_the_mixed_state_line_reads_pending_executor` | RED — **the missing token** (`the wt-stage-close: line carries NO kv-leg token`), NOT a fixture error |
| `test_p4_a_pending_kv_leg_is_visible_even_when_the_close_returns_zero` | GREEN (pass) |
| `test_the_executor_under_test_is_the_one_in_this_checkout` | GREEN (pass) |

⇒ the RED reason for P6 is the ABSENT `kv-leg` token (the pre-invariant executor has 0 occurrences
of `kv-leg`), exactly as the dispatch required — not a broken fixture.

---

## 4. THE ③ TIMEOUT-BOUND RED — BOTH routes

**Route 1 (mutant 1b, above):** 2 failed / 36 passed, right reason.

**Route 2 (historical, preferred):** the tip's probe pin file run against
`daemon/tools/upgrade_tools.py` @ `b5bc8b209` (the pre-fix probe source, which carries neither
`timeout_s` nor `_PROBE_OUTER_TIMEOUT_S`):

**Result: 4 failed, 34 passed** — matching the developer's claim of 4:
```
FAILED …::TestTimeoutBoundTruthfulness::test_socket_path_names_the_socket_budget
FAILED …::TestTimeoutBoundTruthfulness::test_outer_wait_for_path_names_the_outer_bound
FAILED …::TestTimeoutBoundTruthfulness::test_the_two_paths_are_distinguishable
FAILED …::TestTimeoutBoundTruthfulness::test_the_outer_bound_is_the_wait_for_grace
E  assert None == 3.0
E  assert 'did not answer in 4.0s' in 'did not answer in 3.0s'
E  assert 'did not answer in 3.0s' != 'did not answer in 3.0s'
E  assert None == (3.0 + 1.0)
```
⇒ the source was restored byte-identically (`7eab6534…55f30`).

---

## 5. NET-NEW REDS — 0 (integrated sweep, ONE invocation)

Command (the cut's full affected surface, exactly as the handoff specifies):
```
pytest tests/unit/tools/test_upgrade_tools.py \
       tests/unit/tools/test_probe_outcome_truthfulness.py \
       tests/unit/test_truthful_close_receipt_pins.py \
       tests/unit/test_stage_tree_s2o3_leg.py \
       tests/unit/services/disk_watchdog/ \
       tests/unit/test_retire_stage_trees.py \
       tests/unit/test_disk_watchdog_stage_tree_repo_tier.py \
       tests/integration/test_consumer_enablement.py -q
```
**TIP: 6 failed, 1273 passed, 2 warnings in 373.11s** — matches the developer's 6F/1273P exactly.

The 6 reds:
```
tests/unit/tools/test_upgrade_tools.py::TestArmPreflightDbPreflight::test_promote_shell_change_is_confined_to_the_two_sanctioned_hunks
tests/unit/tools/test_upgrade_tools.py::TestArmPreflightStopScriptSibling::test_passes_present_executable_sibling_arms
tests/unit/tools/test_upgrade_tools.py::TestScriptsPinSelfAdvance::test_ac_d4_3_non_git_pin_is_never_eligible
tests/unit/services/disk_watchdog/test_measurement_age_chain.py::test_pin_c_the_operator_override_mint_carries_the_samples_stamp
tests/unit/services/disk_watchdog/test_service_no_fake_zero.py::test_pin7a_the_operator_override_mint_carries_the_samples_reading
tests/unit/services/disk_watchdog/test_service_no_fake_zero.py::test_pin7b_the_work_due_mint_carries_the_samples_reading
```

**BASE attribution** (same two red-bearing paths, base worktree @ `c55cf0ef0`):
**6 failed, 1059 passed** — the SAME SIX node ids, node-for-node.
⇒ **NET-NEW REDS = 0.** (None of the six is listed in `.agents/tester/QUARANTINE.md`; they are
attributed to the base by this run, not by the ledger.)

---

## 6. THE PACK

```
bash test/packs/stage_tree_close_authority_sonic_test.sh
RESULT: PASS=2 FAIL=0
  LEG 2 POS-CONTROL: 3/3   (PC-1 rc=0 ownership-leg='S2-O2' · PC-2 rc=0 ownership-leg='S2-O3(owner=inst-cre,registry=…)' · PC-3 rc=4 tree still on disk)
```
The pack is already registered in the shared registry (`.agents/tester/PACKS.md` line 7222, tagged
`sonic`) ⇒ gate-verifiable. No new pack was produced by this lane ⇒ no new registry row.

---

## 7. FIXTURE SAFETY OF THE NEW P6 HELPER — PROVEN (it only ever writes a tmp_path file)

**Static:** the helper writes exactly two files — `census_path` and
`os.path.dirname(census_path)/"mixed-extra-row.json"` — both derived from the census path the TEST
passes (`tmp_path/census-p6.json`). No other path appears in the helper.

**Escape guard, called directly** (`_assert_not_live_shaped`):
```
GUARD REFUSED  --census        /home/nea/ensemble-src/.env            → LIVE-SHAPED path
GUARD REFUSED  --close         /home/nea/agents-ensemble             → LIVE-SHAPED path
GUARD REFUSED  --close         /home/nea/ensemble-src-wt-v0339-cut   → live sibling worktree
GUARD REFUSED  --close         /home/nea/ensemble-src-wt-sonic-tester-v0339 → live sibling worktree
GUARD REFUSED  --evidence-dir  /home/nea/ensemble-src/data           → LIVE-SHAPED path
GUARD ACCEPTS  <scratch root>/probe/census.json
```
(LIVE_SHAPED_ROOTS = `('/home/nea/ensemble-src', '/home/nea/agents-ensemble')`;
SCRATCH_ROOT = `<the tester worktree>/.pytest-scratch`.)

**Empirical** (P6 node run inside a marker window, then a census-targeted sweep):
```
census files touched under the LIVE INSTALL / LIVE CHECKOUT : 0
census files touched under ANY ensemble-src-wt-* sibling    : 0
the ONLY census file written  : <wt>/.pytest-scratch/session-…/test_p6_the_mixed_state_line_r0/census-p6.json  (rows: 2)
EVERY file the node wrote, under <tmp_path>:
   p6-evidence/wt-stage-v9.9.6-p6-mixed/close-receipt.json
   p6-evidence/wt-stage-v9.9.6-p6-mixed/dist/ensemble-prod.build-provenance.json
   p6-evidence/wt-stage-v9.9.6-p6-mixed/frontend/dist/frontend/browser/index.html.build-provenance.json
   p6-evidence/wt-stage-v9.9.6-p6-mixed/s6-attestation.json
   census-p6.json · is-p6.json · mixed-extra-row.json
```
⇒ the helper writes a tmp_path file and nothing else. **LEG PASSES.**

---

## 8. THE NEW PIN FILES GREEN AT THE TIP

```
pytest tests/unit/test_truthful_close_receipt_pins.py tests/unit/tools/test_probe_outcome_truthfulness.py -q
46 passed in 78.64s     (close-receipt 8 nodes + probe-outcome 38 nodes; collected 8 + 38)
```
(the census-tier pin file's 9 nodes are inside the §5 sweep's 1273 passed).

---

## 9. NOT-VERIFIABLES / SCOPE LIMITS (explicit)

- **NOT re-run (carried by byte-identity, §0):** the census-tier pin file in isolation, the
  live-safety mock's own legs, `lib.sh`/`status.sh` shell-surface legs, the runbook doc pins, and the
  first-wave tester's ①/②/③ baselines at `d291cc65a^` / `6d4156c1^` / base. Each is byte-identical
  to the proven tree.
- **The ② RED baseline** (`6d4156c1^` → "2 failed / 7 passed") was NOT re-run: the census pin file
  it concerns is byte-identical to the proven tree, so its proof carries by identity (§0). It was not
  re-measured independently.
- **NOT run:** the whole-repo pytest suite (the handoff scopes the sweep to the cut's affected
  surface; the leader's doctrine scopes by blast radius). The sweep in §5 IS the full affected
  surface, not the whole repo.
- **NOT exercised:** the production reachability of the `unverified` kv-leg token (the handoff
  itself declares it untested — no real deployment produces it); the live host's census (still
  DISABLED — an operator step, fenced out of this cut).
- **The stage/promote/release legs** were NOT run (no stage, no promote, no tag — fenced).
- The two tester worktrees (`…-wt-sonic-tester-v0339-r2`, `…-wt-sonic-tester-v0339-r2-base`) are
  left in place, registered in `git worktree list`; they are reclaimable by a deletion lane.

## 10. ANOMALY (reported to the nest)

**The P2 pin's OWN documented mutant does not kill it.** `test_p2_close_receipt_and_attestation_agree_on_the_build_identity`
says "MUTANT (must be RED): derive the identity in the close path again (`identity = build_identity(tag, be_fields)`)".
Measured: that mutation leaves the suite **GREEN (8 passed)** — the attestation's identity is
`build_identity(tag, be_fields)` over the *same* `be_fields`, so the re-derivation is idempotent and
the two writes still agree. The pin itself IS sensitive (a wrong identity → 2 RED, §1c-P2b); only
the DOC-STATED mutant is a no-op. Severity: minor (doc-claim vs. reality; the pin's coverage is
unchanged).
