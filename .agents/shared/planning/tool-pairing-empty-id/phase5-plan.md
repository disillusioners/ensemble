# Phase 5 — House gate (reviewer + Tier-2 whole-tree, **both switches ON + a scoped OFF leg**) — **v5 (REVISED IN PLACE)**

**Status:** **v5 (in place) — the OFF-leg ownership is DISAMBIGUATED (the five OFF behaviours are asserted by the suites' M14/M27 switch tests; T5.13/T-14 are the GATE legs that run those suites at =0 and add the harvest-WARN check), and T5.14 records the test_compaction.py behaviour coupling. No design change.**

## Changelog v5

**Regenerated from the verified body state (grep-proof protocol) — every row is carried by a body line in this file.**

| # | Change | Body anchor (grep-verified) | Closes |
|---|---|---|---|
| 1 | **OFF-leg ownership disambiguated (W3 note N10)** — T5.13/T-14 (the gate legs, switches `=0`) vs M14/M27 (the ON-behaviour mutation rows in `test-plan.md` §2, which carry the **ON-state non-vacuity leg** — RED under the mutation AND GREEN when genuinely on): the **five OFF behaviours are asserted by the suites' M14/M27 switch tests**, and **T5.13/T-14 are the GATE legs** that run those suites with both switches at `0` and ADDITIONALLY assert the ungated F29 harvest-WARN presence on the gateway-reject path. Neither replaces the other | T5.13 (the disambiguation sentence) · `gate-and-release.md` T-14 (the same sentence) · `test-plan.md` M14/M27 | W3 note N10 |
| 2 | **T5.14 corpus coupling note (W1 note 4)** — `tests/unit/test_compaction.py:5523` imports `validate_and_heal_messages` (behaviour-coupled oracle `:5504-5507`); fine for the differential (byte-identical at base and HEAD, so the coupling cancels in the SET comparison) and recorded in the spec | T5.14 (the corpus coupling sentence) | W1 note 4 |

## Changelog v4

**Regenerated from the verified body state (grep-proof protocol of v3) — every row is carried by a body line in this file or in the file it names.**

| # | Change | Body anchor (grep-verified) | Closes |
|---|---|---|---|
| 1 | **BLK-2** — T5.14/AC5.14 redefined over the **import-tolerant PRE-EXISTING corpus** (nine files, each verified at HEAD to import none of the new symbols): base side = `git-archive` export of `f7149382f` **+ the repo-root `conftest.py`** (POK `base-leg-01`/`base-leg-02`), HEAD side = the worktree with SW1=0/SW2=0; bare-id FAILED/ERROR digests compared as SETS; **NON-VACUITY GUARD: collected-node counts EQUAL and > 0 on both sides** ("A == B == empty" is never a pass); **PRECONDITION: every corpus file byte-identical at base and HEAD (sha256 recorded)**; expected base-side collection errors: NONE; the expected base RED set is recorded as the base digest; the lane's NEW suites stay OUT and keep T5.13's lane-suite-scoped OFF claim | T5.14 · AC5.14 | BLK-2 |
| 2 | **BLK-1b** — the reviewer items now include L1b present and ordered after L1; the (x) re-id AND the (y) drop (recorded in `dropped_stray_ids`, NOT `removed_message_ids`); the D3 marker recording the FINAL minted ids; M41–M44 having rows | T5.10 (the reviewer verdict) · `gate-and-release.md` T-15 | BLK-1b |

## Changelog v3

**Regenerated from the verified body state — every row is carried by a body line in this file.**

| # | Change | Body anchor | Closes |
|---|---|---|---|
| 1 | **F7** — the OFF leg is **widened**: T5.13 now asserts **all five** OFF behaviours (probe-clean, no synthetic, no TM move, W4 leaves the falsy id untouched, terminal re-raise) **plus the harvest-WARN presence/absence** (the ungated F29 harvest WARN IS present — the ONE intentional additive diagnostic), and states the leg is **lane-suite scoped — no whole-tree OFF identity is claimed**. **T5.14 (new) — the base-differential OFF leg is REQUIRED**: the lane suites' bare-id FAILED digest at BASE must be **identical** to the lane suites' digest at HEAD with SW1=0/SW2=0 (`cmp` rc=0, `comm -13` EMPTY, both `(form, sha256)` recorded) | T5.13 · **T5.14** · AC5.13 · **AC5.14** · T5.11 (the evidence doc) · the exit-evidence greps | F7 |
| 2 | **F19** — the scheduling-freedom paragraph: P2/P3 may have been implemented and unit-tested concurrently with **P0's** base measurement once the canary was ACCEPTED; the gate's own legs (T-4/T-5) still run **sequentially, base first** | the F19 paragraph under the objective | F19 |
| 3 | **F13** — the leg command carries the **canonical env fence** (per-variable, PG* family, the whole `ENSEMBLE_AUTH_*` family, PORT, `PYTHONDONTWRITEBYTECODE=1`, the LLM overrides — **one line, no `#` inside it**), per `test-plan.md` §4.2 | T5.4 · T5.5 (the one-line command) | F13 |

## Changelog v2 (retained for history)

| # | Change | Why | Closes |
|---|---|---|---|
| 1 | **NEW T5.13 — a scoped OFF leg** with **both switches at 0** over the lane's own suites | §6.1 asserts what OFF restores; an asserted claim without a leg is a status word, not evidence | SC8, A-M1 |
| 2 | **T5.4/T5.5 pin the switch state explicitly** (`ENSEMBLE_TOOL_PAIRING_REID_EMPTY_IDS=1 ENSEMBLE_TOOL_PAIRING_SIGNATURE_FAMILY=1`) | The default is ON, but an ambient `=0` in the operator's shell would silently gut the gate | SC6 |
| 3 | **T5.11 evidence additions**: the two switches' resolved values at gate time, the OFF-leg result, the PROVISIONAL labels, and the canary verdict | The gate must show the lane ran the semantics it claims | SC6, SC10 |
| 4 | Reviewer checklist gains: the `:11736` gate, the channel hunk, move-not-mint, same-object identity, and that H3/L2/L3 are **absent** | The v2 blockers must be reviewable as presence/absence, not prose | B1, B2, B4, B7, D-A |

**Objective:** prove the lane is regression-free against a REAL measured base, that the OFF state restores HEAD, and that the review is clean. The diff touches `daemon/graph.py` — a core seam on the mechanical path-prefix list — so the tier is **Tier 2 (whole-tree dual-side)**, chosen BEFORE the run.

**F19 — scheduling freedom inside the canary gate (v3).** P5's gate starts only after P4 is green. **P2 and P3 MAY have been implemented and unit-tested concurrently with P0's base measurement (T0.5)** once the canary was **ACCEPTED** — that concurrency is permitted by `plan-overview.md` §4 and never with the base leg itself (D28: base first, never concurrent). The gate's own legs (T-4/T-5) still run **sequentially, base first**.

**Depends on:** Phase 4 (and the P0 canary ACCEPTED verdict)
**Owns (files):** `.agents/tester/PACKS.md`; `.agents/tester/RESULTS/<lane>-gate.md` (NEW); `.agents/reviewer/RESULTS/<lane>-review.md` (NEW)
**Does NOT touch:** any production or test file.

---

## 2. Decisions (this phase's slice)

| ID | Decision | Rationale | Rejected alternatives |
|---|---|---|---|
| D27 | **Tier 2** | The diff touches `daemon/graph.py`, on the mechanical core-seam path-prefix list (`ensure.md` § Gate Tiers). Mechanical, never a judgment call | Tier 1 |
| D28 | BASE leg FIRST, never concurrent | The digest canon | Concurrent legs (load-sensitive flake) |
| D29 | Digest FORM travels with each sha (`(form, sha)`) | A cross-form comparison false-mismatches | Bare sha |
| D30 | The verdict is a SET comparison (`comm -13` = ∅), never a count | Sets, not counts | Count comparison |
| D31 | The lane's packs are registered in `PACKS.md` | "A pack that is not registered is not gate-verifiable" | Ad-hoc packs |
| D32 | **A scoped OFF leg is part of the gate** | The gate table's "what OFF restores" is a testable claim and must be tested | Trusting the table |


---

## 3. Tasks

| ID | Task | Exact action | Touchpoints | Depends on | Risks | AC |
|---|---|---|---|---|---|---|
| T5.1 | Register the lane's packs | A `PACKS.md` row per lane pack: invocation, scope, last-run, status; each invocation resolves an interpreter explicitly and fails loud | `.agents/tester/PACKS.md` | T4.8 | — | AC5.1 |
| T5.2 | Load the recipes (before any leg) | Read `failed-digest-equality-gate.md`, `whole-tree-base-proven-diff.md`, `ensure.md` from their deterministic paths (never `skill_search`) | read-only | T5.1 | — | AC5.2 |
| T5.3 | Two throwaway DETACHED worktrees + per-tree venvs | base `f7149382f`; fix = lane tip; per tree `uv venv --python 3.13` + `uv sync --frozen`; in-tree import assertion | throwaway | T5.2 | — | AC5.3 |
| T5.4 | BASE leg (whole-tree, **switches pinned ON**) | One-line command, explicit timeout, collection ignoring `tests/packs` + `tests/e2e/test_context_injection_hybrid.py`, node list via `grep '::'`, env prefix `ENSEMBLE_TOOL_PAIRING_REID_EMPTY_IDS=1 ENSEMBLE_TOOL_PAIRING_SIGNATURE_FAMILY=1` | base worktree | T5.3 | — | AC5.4 |
| T5.5 | FIX leg (whole-tree, **switches pinned ON**) | The IDENTICAL command, after the base leg | fix worktree | T5.4 | — | AC5.5 |
| T5.6 | Digest both legs | Sorted failing node ids, `^(FAILED\|ERROR)`, ` - <msg>` stripped, BARE-ID form, `(form, sha256)` recorded | artifacts | T5.5 | — | AC5.6 |
| T5.7 | Compare three ways | `cmp`; `comm -13 base head` = NET-NEW **MUST BE EMPTY**; `comm -23` = FIXED; attribute count deltas with `--collect-only` | artifacts | T5.6 | — | AC5.7 |
| T5.8 | 3× flaky isolation on diff nodes | Sequential, isolated, both sides; classification ladder; `+N/-N` fingerprint | artifacts | T5.7 | — | AC5.8 |
| T5.9 | Stay-GREEN net | Same files, identical command, both trees; `grep '^(FAILED\|ERROR)'` empty; sorted PASSED sets `cmp` rc=0 | artifacts | T5.7 | — | AC5.9 |
| T5.10 | Reviewer verdict | Separate artifact; vocabulary `APPROVED` / `APPROVED-WITH-CONDITIONS` / `REJECTED`; **BLOCKING findings FIRST**; independent re-run of the reviewer's own repair list. A `REJECTED` blocks P6. **Checklist additions:** `:11736` admits `invalid_tool_calls`; the channel hunk sits after usage-limit/transient and before the terminal raise; move-not-mint present; same-object reassignment (no `model_copy`) in S1; **H3/L2/L3 absent**; both switches present and boot-time; **L1b present and ordered after L1**; **the (x) re-id AND the (y) drop are both implemented, the (y) drop recorded in `dropped_stray_ids` (NOT `removed_message_ids`)**; **the D3 marker records the FINAL minted ids**; **M41–M44 have rows** | `.agents/reviewer/RESULTS/<lane>-review.md` | T5.7, T5.9 | — | AC5.10 |
| T5.11 | Tester evidence doc | Base sha + merge-base; both commands verbatim; both digests with `(form, sha)`; counts; net-new (EMPTY) + fixed; 3× isolation; stay-GREEN; collection-ignore proof; wall clock vs the ≤90 min advisory; per-shard 5-min cap; PACKS rows exercised; pre-exclusion registry; **the two switches' resolved values; the OFF-leg result (all five behaviours + the harvest-WARN presence/absence); the base-differential OFF-leg digests; the PROVISIONAL labels; the P0 canary verdict** | `.agents/tester/RESULTS/<lane>-gate.md` | T5.8-T5.9, T5.13 | — | AC5.11 |
| T5.12 | Report, never manufacture | Any unexecuted leg, missing digest, or unresolved node ⇒ reported as SKIPPED/UNRESOLVED, never PASS | (evidence) | T5.11 | — | AC5.12 |
| **T5.13** | **Scoped OFF leg (v3 — widened)** | Run the lane's own suites with **both** switches at `0` (`ENSEMBLE_TOOL_PAIRING_REID_EMPTY_IDS=0 ENSEMBLE_TOOL_PAIRING_SIGNATURE_FAMILY=0`) in the fix worktree: they must be GREEN **and** the OFF behaviour must match HEAD. **All FIVE OFF behaviours asserted (not one):** (1) **probe-clean** — the probe reports CLEAN on a phantom-only history; (2) **no synthetic** — no synthetic id is minted; (3) **no TM move** — no `ToolMessage` is moved into the adjacent block; (4) **W4 leaves the falsy id untouched** — the fresh path leaves `""` unchanged; (5) **terminal re-raise** — a pairing body takes the terminal re-raise (no `ToolPairingInvalidError`, no W2 heal-once). **Plus the harvest-WARN presence/absence check (F7):** the ungated F29 harvest WARN **IS** present on the gateway-reject path (it is the ONE intentional additive diagnostic named in SC8) — assert its presence with SW2 OFF, and assert that no OTHER observable differs. **Ownership disambiguation (v5, N10):** the **five OFF behaviours are asserted by the lane suites' M14/M27 switch tests** (`test-plan.md` §2 — which also carry the ON-state non-vacuity leg: RED under the mutation AND GREEN when genuinely on); **T5.13 is the GATE leg** that runs those suites with both switches at `0` and additionally performs the harvest-WARN presence check — it does not replace M14/M27 and M14/M27 do not replace it. **Scope statement (binding):** this OFF leg is **lane-suite scoped** — it proves the OFF behaviour **over the lane's own suites only**; **no whole-tree OFF identity is claimed**. Record the commands and outputs | fix worktree | T5.5 | — | AC5.13 |
| **T5.14** | **Base-differential OFF leg (v4 — REDEFINED, BLK-2)** | Over an **import-tolerant PRE-EXISTING corpus**, not the lane's new suites. **Corpus (verified at HEAD: none imports `rewritten_messages` / `_iter_falsy_id_entries` / `tool_pairing_reid` / the switch getters / `dropped_stray_ids`):** `tests/unit/tool_pairing_history/test_full_history_heal.py`, `test_w2_wiring.py`; `tests/unit/tool_pairing_history_gate/test_interleave_pin.py`, `test_idempotence.py`, `test_probe_perf.py`, `test_probe_perf_invalid.py`; `tests/integration/test_tool_pairing_original_symptom.py`, `test_tool_pairing_original_symptom_v2.py`; `tests/unit/test_compaction.py`. **Base side** = a pristine `git-archive` export of `f7149382f` **plus the repo-root `conftest.py`** (POK `base-leg-01` / `base-leg-02`); **HEAD side** = the fix worktree with `SW1=0` and `SW2=0`. Compare the **bare-id FAILED/ERROR digests as SETS** (`cmp` rc=0, `comm -13` EMPTY) and record both `(form, sha256)`. **NON-VACUITY GUARD (binding): the collected-node counts must be EQUAL and > 0 on both sides** (`--collect-only`) — "A == B == empty" is NEVER a pass. **PRECONDITION (binding): every corpus file is byte-identical at base and HEAD (sha256 recorded per file)** — this is why the lane's additions for F15/F21 were relocated into NEW files (option (i)), leaving `test_full_history_heal.py` and `test_tool_pairing_original_symptom.py` UNTOUCHED. **Expected base-side collection errors: NONE** (any error ⇒ UNRESOLVED, reported). **Expected base RED set:** the base sha's pre-existing reds over these files, recorded as the base digest; the verdict is SET EQUALITY, not "zero reds". **Corpus coupling note (v5):** `tests/unit/test_compaction.py:5523` imports `validate_and_heal_messages` and its oracle comment at `:5504-5507` couples the file to the heal's behaviour — EXPECTED and fine for the differential: the file is byte-identical at base and HEAD (sha256 recorded per file), so the coupling is identical on both sides and cancels in the SET comparison. **The lane's NEW suites stay OUT of the differential** and keep the lane-suite-scoped OFF claim (T5.13: five behaviours + harvest WARN). **No whole-tree OFF identity is claimed** | base export + fix worktree | T5.13 | — | AC5.14 |

---

## 4. Acceptance criteria

| ID | Criterion |
|---|---|
| AC5.1 | Every lane pack has a `PACKS.md` row with invocation + scope + last-run + status |
| AC5.2 | The three recipe bodies were read before any leg ran |
| AC5.3 | Both worktrees are DETACHED/throwaway with their own venvs and passing in-tree import assertions |
| AC5.4 | The base leg ran with the one-line command, switches pinned `=1`, ignoring `tests/packs` and `tests/e2e/test_context_injection_hybrid.py` |
| AC5.5 | The fix leg ran after it with the identical command |
| AC5.6 | Both digests are BARE-ID with `^(FAILED\|ERROR)` captured, suffix stripped, `(form, sha256)` recorded |
| AC5.7 | `comm -13` EMPTY; `comm -23` reported; `cmp` reported |
| AC5.8 | Every diff node re-run 3× isolated and classified |
| AC5.9 | The stay-GREEN net is byte-identical |
| AC5.10 | A reviewer verdict exists in the exact vocabulary, BLOCKING first, not `REJECTED`, and it explicitly checks the five v2 presence/absence items |
| AC5.11 | The evidence doc carries every item in T5.11, including the switch values, the OFF-leg result (five behaviours + harvest WARN), the base-differential OFF-leg digests, the PROVISIONAL labels and the canary verdict |
| AC5.12 | Nothing unexecuted is reported as PASS |
| **AC5.13** | **The OFF leg is GREEN and ALL FIVE OFF behaviours are demonstrated to match HEAD** (probe-clean, no synthetic, no TM move, W4 leaves the falsy id untouched, terminal re-raise) **and the harvest-WARN presence/absence is asserted** (the ungated F29 harvest WARN IS present — the one intentional additive diagnostic). The leg is **lane-suite scoped**; **no whole-tree OFF identity is claimed** |
| **AC5.14** | **The base-differential OFF leg is executed over the PRE-EXISTING corpus**: the bare-id FAILED/ERROR digest at BASE (`git-archive` export of `f7149382f` + the root `conftest.py`) `cmp` == the digest at HEAD with SW1=0/SW2=0 (rc=0, `comm -13` EMPTY), the **collected-node counts are EQUAL and > 0 on both sides**, both `(form, sha256)` are recorded, and **every corpus file's sha256 is identical at base and HEAD** |

---

## 5. Tests owned

None — P5 executes. It consumes P4's tests, P0's base measurement and the canary verdict.

## 6. Risks carried

- **R10** — the gate runs **before** the bump, so `tests/test_api.py:227` is identical on both legs; the evidence must say so explicitly so P6 does not mistake a post-bump red for a lane regression.
- Budget — ≤90 min advisory; breach ⇒ STOP + report + one re-scope.

## 7. Exit evidence (pasteable)

```
grep -n "tool_pairing" .agents/tester/PACKS.md
ls .agents/tester/RESULTS/<lane>-gate.md .agents/reviewer/RESULTS/<lane>-review.md
grep -n "APPROVED\|APPROVED-WITH-CONDITIONS\|REJECTED" .agents/reviewer/RESULTS/<lane>-review.md
comm -13 base.digest head.digest | wc -l
comm -23 base.digest head.digest | wc -l
cmp base.digest head.digest; echo "cmp_rc=$?"
sha256sum base.digest head.digest
grep -n "OFF leg\|switches\|PROVISIONAL\|canary" .agents/tester/RESULTS/<lane>-gate.md
cmp base_off.digest head_off.digest; echo "cmp_rc=$?"
comm -13 base_off.digest head_off.digest | wc -l
sha256sum base_off.digest head_off.digest
```

`comm -13` must report `0`. The digest shas are recorded WITH the form.
