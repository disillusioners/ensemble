# F10 RECEIPT-SEMANTICS — ACCEPTANCE GATE

- **Date**: 2026-12-06
- **Lane**: `fix/f10-receipt-semantics` @ base `56a1eea3852137b680bba590a55aad4d62425475` (= `origin/latest` v0.32.30 at commission time; the fix is UNCOMMITTED in the working tree)
- **Worktree**: `/home/nea/ensemble-src-wt-f10-receipt-semantics` (registered)
- **Lane role**: Tester (fresh instance, zero prior context; every leg EXECUTED, none read-only)
- **Evidence tarball**: `.agents/tester/EVIDENCE/2026-12-06-f10-receipt-semantics-gate/f10-evidence-20261206.tar.gz` — 83,544 B, sha256 `662532e612dc737ce913289e9ee4a5ed8bf6c8805d75e3feebb6eeca622452d5`, 117 entries (NOT extracted)
- **Registered pack row**: `.agents/tester/PACKS.md` lines 1–9 (`f10_receipt_semantics_acceptance_unit_test`, row at line 8)

---

## 1. GATE VERDICT

**READY — 11/11 legs executed and adjudicated. NET-NEW REDS EMPTY over 67 dual-leg suites (1,442 collected nodes per leg). No blocking defects.**

The acceptance bar (five clauses) is met on all four receipt surfaces, and the negative control is proven NON-VACUOUS: the BASE tree reproduces the original defect, and the BASE tree trips the wire gate (3 RED), so the gate distinguishes the broken build from the fixed build.

| Leg | Verdict | Real counts / measured result |
|---|---|---|
| **L1** run the new test file | ✅ PASS | **15/15** nodes, 4.45 s (re-validated at 3.50 s / 4.18 s under the registered invocation). 15 collected = 15 expected |
| **L2** negative control BOTH directions | ✅ PASS | fixed: `result_summary == ""` (0 B, sha `e3b0c442…`) ≠ blob `8b429b8f…` (144 B); **BASE reproduces the bug**: `result_summary` IS the bookkeeping blob, no machine-readable field |
| **L3** wire-output proof (4 surfaces) | ✅ PASS | `WorkRecord.to_dict` / `JobResponse.model_dump` + `model_dump_json` / SSE `to_payload` / SSE `to_completed_payload` — **all four carry the block**; all **13** `RECONCILIATION_BLOCK_KEYS`; normal record carries **none** |
| **L4** list surfaces + batched fetch | ✅ PASS | `/api/jobs` **7 SELECTs / 1 against `task` / 0 per-row / 1 batched** — identical at n=5 and n=2 (O(1) in rows). `/api/work` 6 / 2 / 0 / 1. The fix adds **no** query (payload columns merged into the existing timing batch) |
| **L5** owner resolvability, both halves | ✅ PASS | positive: `owner_resolvable="resolved"`, `JobRepository.get` → `admission_state="done"` (readable), `MissionResolver.resolve` → `MissionRecord`. bogus: `owner_resolvable="not_found"`, `owner_job_id` verbatim (**no substitution**), `owner_instance_id` recorded (**no invention**) |
| **L6** read-time states | ✅ PASS | `present` → `"completed"`/`True`; `gone` → `"gone"`/`False` (real empty engine); `unknown` → `"unknown"`/`None` (**never `gone`**, repo `get()` raises). Exactly **1** lookup before emission in each case |
| **L7** mutation legs | ✅ PASS | 3/3 named mutations RED with reachability proven — table in §2 |
| **L8** legacy parity | ✅ PASS | reserved key + **all 10** block-only keys absent; normal payload **byte-identical** (190 B, sha `9f86919d…`, `cmp` rc=0) vs base; reconciled 252 B also byte-identical |
| **L9** base comparison | ✅ PASS | **67** dual-leg suites, **1,442** nodes/leg, **net-new reds EMPTY**; 57 pre-existing base reds byte-identical by node id |
| **L10** blind-spot closure | ✅ PASS | **NO divergence**: `job_get` + `job_list` both use `WorkRecord.to_dict` (proven by a spy **wrapping the real method**, not a mock); exactly **2** `_enrich_terminal_record` callers, **neither drops the block**; `ensure_job_ids` carries the block on **3/3** paths |
| **L11** frontend behaviour | 🟠 **FAIL (report-only, out of lane)** | the user-visible surface is **BLIND** to the marker — see §8 |

**Canonical invocation (registered, and validated by EXECUTION):**
```
cd $WT && timeout 300 env -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_HOST -u POSTGRES_PORT \
  PYTHONDONTWRITEBYTECODE=1 ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 ENSEMBLE_PYTEST_SCRATCH_ROOT=$WT/.pytest-scratch \
  <canonical-venv> -m pytest tests/job_queue/test_f10_receipt_semantics.py --tb=short -q -rfE -p no:cacheprovider
```

---

## 2. MUTATION TABLE — every leg RED/GREEN with node ids

**Standard applied throughout: a mutation that stayed GREEN was treated as BLOCKING (a vacuous pin), and a mutation that stayed green because the code path was never CALLED was distinguished from one that stayed green because the assertion was insensitive.** Reachability was proven by counters injected into the mutant (hit counts below), so "never called" was excluded as an explanation.

| id | site (verified line anchors) | control | mutated | RED node ids | reachability | restored |
|---|---|---|---|---|---|---|
| **(a)** | `daemon/services/work_resolver.py:1215` — `_parse_task_reconciliation` (def `:1155`) | **15 passed** rc=0 | **11 failed / 4 passed** rc=1 | 11: `test_A1_live_case`, `test_A1_mutation_red_proof`, `test_A3_shape_pin`, `test_A4_owner_resolvability_pin`, `test_A6_watcher_body_no_bookkeeping`, `test_C1_terminal_sse_completed_payload_carries_block`, `test_F5_measurement_recovered_states`, `test_M9_parser_failure_shapes`, `test_W1_list_surfaces_carry_block`, `test_W3_gone_and_unknown_states`, `test_W5_wrong_current_status_mutation_goes_red` | counter **15** hits | sha256 `72ebda93…0b07` == baseline, `cmp` IDENTICAL → **15 passed** |
| **(b)** | `daemon/services/work_resolver.py:954` — `_parse_task_result_summary` (def `:876`) — **the SUMMARY parser, where the bookkeeping leak lived** | **15 passed** rc=0 | **8 failed / 7 passed** rc=1 | 8: `test_A1_live_case`, `test_A1_mutation_red_proof`, `test_A2_byte_for_byte_pin`, `test_A2_finished_case_negative_control`, `test_A6_watcher_body_no_bookkeeping`, `test_F5_measurement_recovered_states`, `test_M9_parser_failure_shapes`, `test_W5_wrong_current_status_mutation_goes_red` | counter **15** hits | sha256 == baseline → **15 passed** |
| **(c)** | `daemon/routers/jobs_streaming.py:287` — the **`to_completed_payload`** reconciliation assignment (def `:223`) | **15 passed** rc=0 | **1 failed / 14 passed** rc=1 | 1: `test_C1_terminal_sse_completed_payload_carries_block` | counter **1** hit | sha256 `9ad9809b…fb92a` == baseline → **15 passed** |
| **(c2)** *(supplementary)* | `daemon/routers/jobs_streaming.py:220` — the `to_payload` assignment | **15 passed** rc=0 | **1 failed / 14 passed** rc=1 | 1: `test_C1_terminal_sse_completed_payload_carries_block` (failure `KeyError: 'reconciliation'`) | counter **1** hit | → **15 passed** |
| **A** | `work_resolver.py:484-487` — `WorkRecord.to_dict` drops the 3 assignments | 15 passed | **4 failed** | `test_l10a_job_get_returns_reconciliation_block`, `test_l10a_job_list_returns_reconciliation_block`, `test_l10b_enrichment_carries_the_block_through`, `test_l10c_ensure_job_ids_carries_the_block` | — | — |
| **B** | `jobs_streaming.py:277-287` — `to_completed_payload` drops the assignment | 15 passed | **1 failed** | `test_l10a_streaming_payloads_carry_the_block` | — | — |
| **C** | `job_queue.py:2731-2734` — `_enrich_terminal_record` nulls the 3 aliases | 15 passed | **3 failed** | `test_l10b_enrichment_carries_the_block_through`, `test_l10b_watch_job_enriches_reconciled_record`, `test_l10b_watch_jobs_bulk_enriches_reconciled_record` | — | — |
| **D** | `work_resolver.py:2596-2605` — `_job_to_record` never derives the block | 15 passed | **11 failed** | all 8 job/list/wire/streaming/L10b/L10c nodes | — | — |
| **M1b** | batched query issued, payload dropped (`rows = []`) | — | **L4a RED / L4b GREEN** | `L4a/api-jobs: actor marker 'drift_reconciler_f10' absent from wire bytes` | census unchanged (7/1/0/1) → budget intact, block lost | — |
| **M2** | per-row `task_repo.get(task_payload.id)` injected | — | **L4b RED** | `L4b: PER-ROW task get issued on the /api/jobs list path` — 5× `FROM task WHERE task.id = ?` | — | — |

**No vacuous pins.** All four mutations in the primary table turned the suite RED, and the four that stayed GREEN under one mutation did so because the assertion class was insensitive to it — **not** because the code was never called (counters > 0 in every case).

**Coverage concentration (measured, not assumed):** mutations **(a)** and **(c2)** are caught **ONLY** by `tests/job_queue/test_f10_receipt_semantics.py`; their code is *executed* by the pre-existing suites (2 and 8 hits) but **unpinned** there. Mutations (b) and (c) each have a second, independent pin in the pre-existing `tests/unit/routers/test_jobs_streaming_resolver.py`. **Consequence:** until the new file is registered in a pack (it now is — §10), the block extractor and the `to_payload` carrier have no other gate.

**Advisory recorded:** `test_parse_task_result_summary_mutation_leg` is **self-referential** — it `monkeypatch.setattr`s the module attribute rather than mutating the production function, so it pins the *assertion helper*, not the production parser. Mutation (b) closed that gap (8 other nodes pin the production parser). Non-blocking.

---

## 3. THE WIRE-OUTPUT PROOF (L3) — AND THE LATENT BUG THIS GATE EXISTS TO CATCH

### 3.1 The finding of this lane

**`JobResponse`'s custom `@model_serializer` (`daemon/routers/schemas.py:327`) once never emitted the reconciliation fields, so the block did NOT reach the wire — despite three prior PASS verdicts.**

The mechanism, confirmed by reading the source:

- `JobResponse` is a Pydantic model with a **custom `@model_serializer`** (`:327`). That serializer — not Pydantic's default field walk — is what produces the wire body.
- The three reconciliation keys are emitted **inside the serializer's returned dict** (`:393-395`). They are *not* reached by virtue of being model fields.
- Therefore a serializer that omits them **silently drops the block from the wire while the Python attribute still works**: `resp.reconciliation` returns the dict, `resp.model_dump()` and `resp.model_dump_json()` do not contain it.

**Why three prior PASS verdicts were wrong — measured, not asserted:** the developer's acceptance file contains **ZERO** `model_dump` calls (`grep -c model_dump` = **0**). Its A1 assertions read **attributes only** (`wr.reconciliation is not None`, `resp.reconciliation["live_task_id"] == task_id`). An attribute-level assertion passes against a serializer that never emits the field. **Three attribute-level PASS verdicts and a broken wire are simultaneously true.**

This is the class of defect a static-only review cannot catch and that this gate was commissioned to catch: *the block was present in the model and absent from the wire.*

### 3.2 The proof (executed, on the serialized output — not the attributes)

Four surfaces, asserted on the **serialized** form:

| Surface | How proven | Result |
|---|---|---|
| `WorkRecord.to_dict()` (`work_resolver.py:400`) | assert the 3 keys present in the returned dict | ✅ all 13 `RECONCILIATION_BLOCK_KEYS` covered |
| `JobResponse.model_dump()` / `model_dump(mode="json")` / `model_dump_json()` | assert the 3 keys present in the dumped dict AND the block content present in the JSON | ✅ all present, `live_task_id` present in the JSON |
| SSE `_ResolvedWork.to_payload` (`jobs_streaming.py:171`) | assert `"reconciliation"` in the payload, block non-None, `reconciled is True` | ✅ 843 wire bytes |
| SSE `_ResolvedWork.to_completed_payload` (`jobs_streaming.py:223`) | same | ✅ 862 wire bytes |

Negative control: a **normal** record's `WorkRecord.to_dict()` carries **none** of the 3 keys, and `result_summary == "lane content"`.

**Discrimination proof:** the BASE tree was run against the same wire probe and went **RED on 3 nodes** (`L4a/api-jobs`, `L4a/api-work`, HEADLINE) — the probe detects exactly the "block never reached the wire" build. A mutation dropping only `to_completed_payload`'s assignment turned the wire gate **RED** while `to_payload` stayed green, so the gate discriminates the exact mutated surface.

---

## 4. THE BYTE-FOR-BYTE NEGATIVE CONTROL (A2) AND THE BASE PIN

### 4.1 The finished-case pin (A2)

`test_A2_byte_for_byte_pin` pins the **finished-case** receipt against a literal:

```
PINNED_NORMAL_RECEIPT_BYTES = '{"agent_id": "developer", "completed_at": "2026-06-15T12:00:00+00:00", ...
  "result_summary": "lane content", ..., "status": "completed", "work_id": "job-base"}'
```

- `test_A2_finished_case_negative_control` — a naturally-completed task: `result_summary == "lane content"`, the reserved key **absent** from the stored payload, `_parse_task_reconciliation(...) is None`, and the assembled `WorkRecord`'s three aliases all `None`.
- `test_A2_byte_for_byte_pin` — the finished-case `WorkRecord.to_dict()` equals the literal byte-for-byte.
- **Cross-tree verification:** the finished-case `WorkRecord.to_dict()` JSON is **sha256 `74591b18db9a60e7…` on BOTH the fixed tree and the base tree** — byte-identical. This is the parity that RULING-1 (§7) rests on.

### 4.2 The base-side bookkeeping pin

The BASE tree's receipt `result_summary` **IS** the bookkeeping blob — the defect this lane exists to fix. **Re-derived by me at base `56a1eea38` under the SANCTIONED isolation form (`git worktree add --detach`, object store shared), driving the real base reconciler:**

```
base task.result                 = 137 B   sha256 65a9695c4d1bed1c1a97e0ec85ad2c5b0e179e5393b938ab1c13a6a59653082e
base receipt result_summary      = 137 B   sha256 65a9695c4d1bed1c1a97e0ec85ad2c5b0e179e5393b938ab1c13a6a59653082e
  = {"reconciled": true, "completed_by": "drift_reconciler_f10", "reason": "F10 drift: JobItem job-b... is done but task 1 is still running"}
```

At base the stored blob and the receipt's `result_summary` are the **same bytes** — the whole-dict dump — which is the leak. The fixed tree replaces it with `""` (0 B, sha `e3b0c442…`).

**CORRECTION (2026-12-07, correction lane) — the text this section previously carried MISATTRIBUTED the 517 B base pin.** The earlier claim ("not present / not reproducible / produced by scratch trees that were released under the disk rule") was **FALSE**: the lane measured the WRONG artifact. Corrected, with each claim verified against the tree on 2026-12-07:

- **The pin IS present.** `tests/job_queue/test_f10_receipt_semantics.py:533` — `PINNED_NORMAL_RECEIPT_BYTES` — **517 B** — sha256 `a6e633d5dedebce86d39a4b2f24a0a24c16a1e894f3049eabf6da07e918d0301` — **byte-exact** (re-measured by extracting the literal from the file and hashing it: length **517** ✓, digest ✓). It is compared at `:583` (`assert got == PINNED_NORMAL_RECEIPT_BYTES`) against the finished-case `WorkRecord.to_dict()` JSON as a **FROZEN CONSTANT** — **NOT** a run-time re-derivation of base behaviour.
- **It IS rebuildable from the repo alone.** The base sha IS HEAD's parent: `56a1eea38` == `HEAD^1` of `2fb12e3ca`, and the object is present in the LOCAL object store (`git cat-file -t 56a1eea38` → `commit`), so the sanctioned isolation form `git worktree add --detach 56a1eea38` works **from the local object store** — no network, no released scratch, no `/tmp` copy. The rebuild procedure is supplied by the test's own docstring (`:539-556`): the fixture builder in the test (same instance / task / payload), the frozen clock `now_utc_naive -> 2026-06-15T12:00:00`, and `json.dumps(record.to_dict(), sort_keys=True)`. **The pin does NOT depend on the released scratch.** *(Scope note, stated honestly: the rebuild itself was NOT re-executed in this correction lane — this dispatch's disk rule forbids creating a new worktree; what IS established here is the pin's presence, its exact bytes and digest, and the availability of the base commit in the local object store.)*
- **The 137 B / `65a9695c…` figure measured a DIFFERENT ARTIFACT** — the bookkeeping blob of a **real reconciled row** (the leak case: at base, `result_summary` IS the whole-dict dump), reproduced at base under the sanctioned isolation form. It is **NOT comparable** to the 517 B pin, which is the **normal-path** receipt of a **DIFFERENT fixture** (a naturally-completed task — `result_summary == "lane content"`, no reconciliation block). The two figures are different artifacts of different fixtures; neither is a re-measurement of the other, and no reader should treat the 137 B pair as evidence about this pin.

**RULING — ACCEPTABLE PIN.** The 517 B base pin is **correctly captured, byte-exact, and independently rebuildable from the repo alone**. **DISCLOSED LIMIT:** a frozen single-fixture constant proves that the CURRENT normal-path serialization equals a base capture **for THAT fixture** — it does **not** re-derive base behaviour on every run, and it says nothing about any other fixture. **Optional hardening named:** a `--re-derive` leg that rebuilds the base bytes in a detached base worktree and compares them against the constant (which would convert "rebuildable in principle" into "re-derived on every run").

---

## 5. OWNER RESOLVABILITY — BOTH HALVES

`owner_resolvable` is a read-time outcome with three distinguishable values (`daemon/constants.py`): `OWNER_RESOLVABLE_RESOLVED` / `OWNER_RESOLVABLE_NOT_FOUND` / `OWNER_RESOLVABLE_LOOKUP_ERROR`.

**(a) Positive — the owner resolves.** A reconciled record whose owner is a real job:
- `owner_resolvable == "resolved"` on **all three** receipt surfaces (`WorkRecord.reconciliation`, `WorkRecord.to_dict()["reconciliation"]`, `JobResponse.reconciliation`), assembled through the production detail path (`resolve_work` → `_task_to_record` → `_parse_task_reconciliation` → `jobs_crud._job_to_response`).
- `JobRepository.get("job-l5a")` → a real `JobItem` whose state is **READABLE**: `admission_state == "done"` (not `None`).
- `MissionResolver.resolve("inst-l5a")` → a real `MissionRecord` (mission_id `inst-l5a`, liveness `processing`, `linked_jobs=1`).

**(b) Negative — a bogus owner is DETECTABLE at receipt level.** With `owner_job_id` rewritten to a job id that does not exist (verified absent via `job_repo.get` → `None` *before* the rewrite):
- `owner_resolvable == "not_found"` on all three surfaces.
- `owner_job_id` is the bogus id **verbatim** — the receipt **does not fabricate or substitute** an owner (`!= "job-l5b"` asserted).
- `owner_instance_id` is the **recorded** instance id — **no invented id**.

**Extra distinction proven:** an owner lookup that *fails* (exception) yields `owner_resolvable == "lookup_error"` — distinct from `not_found`. The receipt never silently converts "lookup failed" into "resolved".

---

## 6. READ-TIME THREE-STATE PROOF (`present` / `gone` / `unknown`)

The read-time states are produced through an **observer** (`_ReconciliationObserver`); the LIST path injects a page-scoped observer backed by the page's batched maps, the DETAIL path uses the repository-backed default.

| state | how exercised | observed | lookup count |
|---|---|---|---|
| **present** | the real reconciled row, resolved through the production path | `live_task_status_now == "completed"`, `live_task_present_now == True` | exactly **1** lookup before emission |
| **gone** | the recorded `live_task_id` does not resolve — a **second, genuinely empty** in-memory engine, through the **real** `TaskRepository` | `live_task_status_now == "gone"`, `live_task_present_now == False`, **≠ `"unknown"`** | exactly **1** lookup before emission |
| **unknown** | the repository's `get()` **actually raises** (`RuntimeError("simulated DB failure")`) | `live_task_status_now == "unknown"`, `live_task_present_now == None` — **NEVER `"gone"`** | attempts `[1]` — the lookup was attempted |

**No state without an observation.** The lookup counter is the proof: each state is emitted only after exactly one real lookup, and the "no state" path (`live_task_status_now is None` → `unknown`) is the only branch that does not assert a fabricated observation. A bare `except` that labelled every DB failure `"gone"` would fabricate an observation that never happened — that is the defect class the `unknown` state exists to prevent.

**Delete-race.** The `gone` leg is the delete-race semantics: the reconciler writes the block **into the live task's own `result`**, so the recorded `live_task_id` IS that row's id. If that row is deleted, the id stops resolving — `gone`. This is exercised through the real repository over an empty engine, not by fabricating a payload. (Structural note carried from the code: because the block lives *inside* `task.result`, a DELETED task row means there is no receipt left to read at all — so `"gone"` means "the recorded task id no longer resolves", not "the row vanished under us".)

**Negative control:** a naturally-completed task with plain JSON result parses to `None` — no state is fabricated for a non-reconciler row.

**Latent (unreachable) fabrication path — advisory.** With `task_repo is None` the parser takes the fallback branch (`work_resolver.py:1272-1280`): `current_status = getattr(task, "status", None)` and `present_now = True` — asserting presence **without a lookup**, against the function's own docstring ("NO state is produced without an observation"). **Unreachable in production:** both call sites (`work_resolver.py:2221`, `:2597`) pass `self._task_repo`. Recorded as an advisory, not a defect.

---

## 7. RULING-1 AND THE SECOND FINDING (LEADER'S RULINGS — CARRIED VERBATIM)

### 7.1 RULING-1 — ADDITIVE NULL KEYS: **ACCEPTABLE PARITY**

> **BASIS** (re-derived): 9/9 consumer tests across the four surfaces — S1 `/api/jobs` `JobResponse`, S2 `/api/work` `WorkRecord.to_dict`, S3 SSE `to_payload`, S4 SSE `to_completed_payload` — no LIVE consumer distinguishes `null` from `absent`.
> Backend census: the only branch on these keys in all of `daemon/` is `work_resolver.py:484` — the PRODUCER (`to_dict` deciding whether to emit). `work_notifier.py`: zero reads. `_enrich_terminal_record:2647` branches on the ATTRIBUTE `_recon_block is not None` — that is reconciled-vs-normal (the intended semantic), not null-vs-absent, and the attribute is `None` in both variants. `api.py:5460` is the unrelated `ServiceReconciliationService`.
> FE census: zero reads of any reconciliation key in all of `frontend/src`; `Job`/`JobEventPayload`/`Work` declare no such field; `workToJob` is fixed-field; `updateJobFromSse` copies named fields only. No FE consumer can distinguish — the key never reaches a branch.
>
> **THE ONE EXPOSURE, AND WHY IT DOES NOT FLIP THE RULING:** on S1 the raw JSON object RETAINS the key, so a hypothetical future consumer doing `"reconciliation" in body` WOULD see `True` vs `False`. You proved it (`test_S1_presence_check_consumer_WOULD_distinguishes`). The criterion is about CONSUMERS, present tense — a hypothetical future consumer is not a consumer. ⇒ **RULING: ACCEPT, with the exposure PINNED.** The test you wrote is now the guard: any future consumer that introduces a presence check on `reconciliation` must be rejected at review. Record that sentence in the artifact.

**Per-surface evidence table (the 9 tests):**

| Surface | Consumers that parse it | Test executed | Result |
|---|---|---|---|
| **S1** `/api/jobs` — `JobResponse` (per-job AND the list) | FE `job.model.ts` `Job` / `job.service.ts`; the Pydantic parser; no Python consumer | `test_S1_null_vs_absent_pydantic_parser_identical` — keys emitted `null` and **absent**, both fed to `JobResponse.model_validate()` | **PASS** — both re-serialize **identically**; `.get(k)` → `None` in both |
| | | `test_S1_generic_json_consumer_get_identical` | **PASS** — `.get(k)` → `None` in both |
| | | `test_S1_presence_check_consumer_WOULD_distinguish` | **DISTINGUISHES** — `'reconciliation' in body` → `True` (null) vs `False` (absent). **No such consumer exists today**; the test is now the guard |
| **S2** `/api/work` — `WorkRecord.to_dict` | FE `work.model.ts` `workToJob`; MCP `job_get`/`job_list` (both `return record.to_dict()`) | `test_S2_to_dict_omits_keys_when_None` | **PASS** — this surface **never emits null** (keys absent by design), so the null-vs-absent question does not arise for the same row |
| | | `test_S2_injected_null_vs_absent_consumer_identical` | **PASS** — every consumer observable identical except `in` |
| | | `test_S2_mcp_tools_return_to_dict_verbatim` | **PASS** — MCP output == `to_dict()`: keys **ABSENT** for a normal row; never null on this surface |
| **S3** SSE `to_payload` (the snapshot) | FE `jobs-page.store.ts:updateJobFromSse` | `test_S3_null_vs_absent_rest_of_payload_identical` | **PASS** — rest of the payload **byte-identical**; `.get` identical |
| **S4** SSE `to_completed_payload` (the terminal event) | FE `jobs-page.store.ts:updateJobFromSse` | `test_S4_null_vs_absent_rest_of_payload_identical` | **PASS** — rest of the payload **byte-identical**; `.get` identical |

**The shape divergence, stated plainly:** the SAME normal row renders as `present-null` on S1 / S3 / S4 and `absent` on S2 (and on the MCP surfaces, which share `to_dict()`). The divergence is real and measured (`test_cross_surface_same_row_shape_diverges`); it is ACCEPTED because no consumer distinguishes it, and the exposure is pinned.

### 7.2 SECOND FINDING — `""` vs `null` on `result_summary`: **NOT BYTE-PARITY, AND IT IS LIVE**

> This is a DIFFERENT question from RULING-1 and you were right to separate it. Your table:
> ```
>   incoming `result_summary` | `:391` JOBS `\|\|`        | `:417` WORKS `??`
>   `""` (reconciler DETAIL)  | **STALE PREVIOUS KEPT**   | `""` honoured
>   `null` (reconciler LIST)  | stale kept                | stale kept
>   absent                    | stale kept                | stale kept
> ```
> ⇒ **The JOBS path cannot represent "settled with no measurement"; the WORKS path can.** Same field, same function, opposite semantics — and it is live, because the reconciler emits `""` on the detail path and `null` on the list path.
>
> **MY RULING: does NOT block this fix**, for three stated reasons — (i) the API receipt is now truthful: `result_summary` is `""` (detail) or absent (list) and the block carries the marker; (ii) the FE is blind to `reconciliation` by design (zero reads), so this is a pre-existing FE value-vs-presence pattern, not a regression introduced by the fix; (iii) FE changes are fenced out of this lane.
> BUT it is a **NAMED FOLLOW-UP with your evidence table attached verbatim**, because the consequence is concrete: a reconciled job rendered through the JOBS path will keep a STALE previous `result_summary` — and the stale value could be the OLD BOOKKEEPING BLOB. State that consequence explicitly in the artifact. The fix shape for the owner of `jobs-page.store.ts` is `:391` `||` → `??` (or explicit `""` handling).

**The consequence, stated explicitly:** a reconciled job rendered through the JOBS path (`jobs-page.store.ts:391`, `||`) will keep a **STALE previous `result_summary`** — and because the pre-fix reconciler wrote the bookkeeping blob into exactly that field, **the stale value the user sees can be the OLD BOOKKEEPING BLOB** — the very defect this lane fixed, resurfacing on the FE surface as a stale value rather than a live one. The backend is truthful on every surface; only the FE's JOBS path can show something untrue, and only by displaying an OLD value.

**Named follow-up: `FE-01` — `jobs-page.store.ts:391` `||` → `??` (or explicit `""` handling).** Owner: the `jobs-page.store.ts` maintainer. **Out of this lane** (FE changes are fenced out). Evidence table above, carried verbatim.

---

## 8. L10 BLIND-SPOT CLOSURE AND L11 (FRONTEND)

### 8.1 L10 — the three surfaces the prior reviewer named as unexamined

**(a) MCP `job_get` / `job_list` — NO DIVERGENCE.** Both emit the block, and both use the **same** builder: `WorkRecord.to_dict`. Proven by a spy that **wraps the real method** (not a mock): `kinds == {"WorkRecord.to_dict"}` for both tools, with the reconciled `work_id` in the call set; both payloads carry `work_id`/`job_type`/`mission_liveness`/`completion_gate_escalated` and **no** `job_id` — the `WorkRecord` dict, never `JobItem.to_dict()`.

*Advisory (pre-existing, not a regression):* with the resolver unwired, `job_list` degrades to `JobItem.to_dict()` rows (no `work_id`, no reconciliation key) while `job_get` returns `{"error": "Job not found"}` — the two tools are **not symmetric in that state**. The block lives in `task.result`, which the JobItem branch never reads.

**(b) `_enrich_terminal_record` callers — exactly TWO, and NEITHER drops the block.** Repo-wide census → `daemon/tools/job_queue.py:2811` (`watch_job`, single) and `:3143` (`watch_jobs`, bulk); both obtain their record from `await job_service.get_work(...)`, both gate on `_is_terminal(record.status)`, and both therefore **can** receive a reconciled record (proven on the real record: `reconciliation` populated, `result_summary == ""` — the KNOWN-EMPTY sentinel). Executing the real closure on the real reconciled record: the block **survives**; the three aliases stay the same object; `measurement_recovered` flips to `True` and `measurement` becomes the fetched text; `result_summary == "RECOVERED LANE MEASUREMENT"`; the reconciler's bookkeeping JSON **never** becomes the summary. Negative control: a natural completion stays `reconciliation is None` and the manager is **not** called.

*Sibling seam:* `daemon/services/work_notifier.py:658 notify_work_watchers` resolves through the same resolver; the delivered body was `[JOB_EVENT] Job job-l10b... completed ✓ / Agent: developer / Result: NOTIFIER RECOVERED MEASUREMENT` — the empty summary did **not** strand the notification, the measurement was recovered, and neither `drift_reconciler_f10` nor `_ensemble_reconciliation` leaked into the body. This seam emits prose, not a structured payload — it has no structured block to drop.

**(c) `ensure_job_ids` propagation — 3/3 paths carry the block.** (i) the ensured id on the list page (`work_resolver.py:1674`); (ii) the `_missing` back-append (`:1960-1970`, exercised by pushing the ensured job out of the SQL-bounded page with 20 newer filler jobs and `limit=1`); (iii) the Python-slice patch-up (`:2139-2173`). The `_missing` path works because the recovered job is appended to `jobs` **before** the batched task-payload fetch (`:1990-1995`) and before `_page_job_ids` (`:2073`), so the page observer sees it.

### 8.2 L11 — the frontend is BLIND to the marker (report-only, NOT fixed)

```
$ grep -rn "drift_reconciliation" frontend/   → rc=1   (NO HITS)
$ grep -rn "reconciliation_block"  frontend/    → rc=1   (NO HITS)
$ grep -rn "\.reconciliation\b|'reconciliation'|\"reconciliation\"" frontend/src  → 0 hits
```
Every `reconciliation` hit in the FE is **unrelated** (resource-metric reconciliation, URL→view-state reconciliation, open-room presence).

- `Job` (`job.model.ts:65-100`), `Work` (`work.model.ts:41-70`), `JobEventPayload` (`job.model.ts:148-167`) declare **no** reconciliation field.
- `workToJob` (`work.model.ts:160-190`) is a fixed-field mapping that omits it.
- `updateJobFromSse` (`jobs-page.store.ts:383-424`) copies **named fields only** → the marker is **dropped at the model boundary**.

**Statement:** the FE consumes `reconciliation` **NOT AT ALL**. The backend now ships the discriminator on the SSE completed event (`jobs_streaming.py:277-287`), `/api/jobs`, `/api/work` and both SSE builders — and the FE drops it at the type boundary. **The user-visible surface is blind to the marker.** (The FE cannot be *executed* in this lane: `frontend/node_modules` is absent, so the FE evidence above is structural — grep + source reading — not a runtime trace. Stated as such.)

**Name-collision trap for a future implementer:** `frontend/src/app/services/job.service.ts:57` `reconciled_bad_state?: number` (consumed at `jobs.component.ts:2658`) is the **job-cleanup** counter, NOT the F10 marker. Grepping the FE for `reconcil` will hit it and may lead to the wrong conclusion.

**Adjacent FE sites (correct):** `job-card.component.ts:157` — `job.message ?? job.result_summary ?? ''` (**`??`**). `work.model.ts:176` — `result_summary: work.result_summary` (plain carry).

---

## 9. THE DISK INCIDENT AND ITS LESSON — FOR THE NEXT DISPATCHER

**What happened.** This lane copied the WHOLE REPO into `/tmp` once per sub-task — 11 copies, ≈7.6 GiB — while running the targeted suite against each copy. Free space on `/` fell from **12.1 GiB to 1.7 MiB in under two hours**. At zero the daemon's own shell-output capture failed: a command returned **empty stdout** because the tool could not write its capture file. The house could not see itself, and the reclaim lane — itself a disk consumer — could not run its guard checks until space was made by hand.

**The rule was already live, and the lane inverted it.** The POK entry `baseleg-02-worktree-vs-archive-choice` (**tester-authored, 2026-11-11**, now confirmed by **2 lanes**) states: *"Git-dependent pins under test → detached `git worktree` base leg (carries .git); an archive base SKIPS them, manufacturing fake diffs."* This lane's sub-briefs prescribed `cp -a` for mutation isolation and `git archive | tar -x` for base legs and wrote **"DO NOT use `git worktree add` — it writes to the shared .git"** — inverting a live peer-tester POK entry.

**Attribution, stated plainly: a lane obeys its brief over the store.** The leader's original briefs were **SILENT** on the isolation mechanism — **the omission is the leader's**. The inversion — writing a prohibition that contradicted live POK — was **the sub-brief's** (the tester's). **Dispatchers must carry the sanctioned isolation form themselves**; a brief that omits the mechanism does not transmit the rule, and a brief that misstates it actively defeats it.

**The rule, as now in force:** no `cp -r` of the repo; no `git clone` into /tmp; no whole-tree `git archive`; no new worktree **per worker/sub-task**. Run from the registered worktree; isolate with **`git worktree add --detach`**; point pytest at a scratch root **inside the worktree** via `ENSEMBLE_PYTEST_SCRATCH_ROOT`; read **`df -B1 --output=avail /`** before any write-heavy step and **STOP and report below 5 GiB**.

**Measured note for the machinery lane (the "tens of MB" claim).** `git worktree add --detach` shares the object store — `.git` is a **58-byte** pointer into the shared gitdir, so **zero object duplication** — and `git worktree remove` reclaims cleanly (measured net ≈ 0 across add+remove). But it still **materializes a full checkout**: **417 MiB** here (18,138 files), i.e. the checkout is comparable in size to a copy even though the object store is not. To actually land "tens of MB", the refinement is **`git worktree add --detach --no-checkout` + a sparse-checkout of only the needed subtrees**. `git worktree remove --force` is the matching reclamation, and it leaves no stale entry in `git worktree list`.

**Release performed by this lane (on the rule):** `f10-L7` 802,887,425 B · `f10-L9` 445,153,878 B · `f10-L10L11` 403,950,627 B · `f10-L5L6` 24,298 B · `f10-adjudicate` 11,521 B · `f10-probe` 275 B · `f10-acc` 0 B — **1,652,028,024 B total**; `df` 15,397,855,232 → 17,250,058,240 (+1.85 GiB; the excess over my own release is concurrent lanes reclaiming in parallel). **`/tmp/f10-review-agentic` was NOT released by this lane** — it is owned by the live `ephemeral-split` review council (both councilors `running`, writing at 18:08Z), and `disk-consumer-03-one-release-lane` forbids releasing a tree a live process holds. The evidence tarball was moved out of swept `/tmp` to `.agents/tester/EVIDENCE/2026-12-06-f10-receipt-semantics-gate/` (§ Evidence tarball above).

---

## 10. LESSON — THE PACKS.md SELF-CATCH

**The first draft of the registered invocation was broken, and only execution caught it.**

My first draft carried `--basetemp=$WT/.pytest-scratch/f10` alongside `ENSEMBLE_PYTEST_SCRATCH_ROOT`. Running it produced:

```
15 errors in 0.79 s
E   FileNotFoundError: [Errno 2] No such file or directory:
    '/home/nea/ensemble-src-wt-f10-receipt-semantics/.pytest-scratch/f10'
  tests/conftest.py:914: in _rogue_containment_port_claims_fence
    claims_dir = tmp_path_factory.mktemp("rogue-port-claims")
```

**Root cause:** pytest's `--basetemp` requires its **parent** to pre-exist and does not create it (`os.mkdir`, not `makedirs`), while `.pytest-scratch` is **swept** — a live `.sweep.lock` was present from a concurrent council lane. **Measured: 15 ERROR / 0.79 s with the flag; 15 PASS / 4.18 s without it.** The corrected form is `ENSEMBLE_PYTEST_SCRATCH_ROOT` **alone** (the repo's designed mechanism — `scripts/pytest_basetemp_proof.sh:430` resolves `SCRATCH_ROOT="${ENSEMBLE_PYTEST_SCRATCH_ROOT:-$WORKTREE/.pytest-scratch}"`).

**The row was rewritten without the flag, the reason was recorded inline in the Status cell so no future runner re-inherits it, and the final registered invocation was validated by EXECUTION: 15 passed, rc=0.** That validation is the only reason the row works — a registered invocation that has never been executed is a guess, and this one would have failed every test at setup.

---

## 11. NAMED GAPS AND FOLLOW-UPS (carried forward)

| id | item | status |
|---|---|---|
| **FE-01** | `jobs-page.store.ts:391` `\|\|` → `??` (or explicit `""` handling) — a reconciled job on the JOBS path keeps a STALE `result_summary`, and the stale value **can be the old bookkeeping blob** (§7.2) | **NAMED FOLLOW-UP** — owner: `jobs-page.store.ts` maintainer; out of this lane |
| **PACK-01** | `tests/job_queue/test_f10_receipt_semantics.py` is the **only** pin for `_parse_task_reconciliation`'s block extraction and the `to_payload` carrier (§2) | **RESOLVED** — registered as `f10_receipt_semantics_acceptance_unit_test`, PACKS.md lines 1–9 |
| **DOC-01** | `schemas.py` docstring claims the three `JobResponse` aliases "carry the SAME dict object" — **false at the Pydantic boundary** (identity `False`, content equal `True`); **true** on the `WorkRecord` dataclass | 🟠 open (doc accuracy) |
| **LAT-01** | `_parse_task_reconciliation` with `task_repo is None` fabricates `live_task_present_now=True` without a lookup, against its own docstring (§6) | 🟢 latent — **unreachable** from production call sites `:2221`/`:2597` |
| **DEAD-01** | `_stripped` (`work_resolver.py:979-983`) is **DEAD as a strip** — `_is_reconciler_payload` returns first, so the strip condition can never remove anything. The code's own comment says so | 🟢 defensive, documented |
| **GAP-01** | **41** derived suites NOT PROVEN (28 unit/root by wall-clock; 11 integration/e2e; 2 real-PG fence). The 11 integration/e2e are covered by ensure.md's pre-exclusion registry (live `:8079`, pin `e2e_workflows_ensure_test`) | declared, not estimated |
| **GAP-02** | The repo is **red at base** — 57 pre-existing reds, byte-identical by node id on both legs. "Identical" ≠ "healthy" | separate lane warranted |
| **GAP-03** | `origin/latest` drifted **86 commits** past the dispatched base (`7f2aaf960`); the drift touches **none** of the 8 reviewed modules, so the base premise holds | benign, disclosed |
| **GAP-04** | FE evidence is **structural** (grep + source), not a runtime trace — `frontend/node_modules` is absent | declared limit |
| **RULING-1** | additive null keys — **ACCEPTED PARITY**, exposure **PINNED** by `test_S1_presence_check_consumer_WOULD_distinguish` (§7.1) | **RULED** |

**Worktree integrity at close:** `git status --porcelain` — 13 entries (11 fix files + `M .agents/tester/PACKS.md` + `?? .agents/tester/EVIDENCE/2026-12-06-f10-receipt-semantics-gate/` + `?? tests/job_queue/test_f10_receipt_semantics.py`); HEAD `56a1eea3852137b680bba590a55aad4d62425475`; diff stat `10 files changed, 1002 insertions(+), 49 deletions(-)`; **nothing staged, nothing committed** (the giter commits).


---

## 12. RECEIPT ADDENDA — 2026-12-07 CORRECTION LANE (the leader's three rulings, plus the lane's own measurements)

### 12.1 The `_NoTaskRepo.engine` stub change is an UPGRADE, not a concession

**"the stub's prohibition was replaced by a stronger positive property, proven at L4"**

- **What the OLD stub was.** `tests/unit/services/test_job_queue_proxy_phase1.py` — `_NoTaskRepo.engine` raised `AttributeError("TaskRepo engine is not used in JobItem-only tests")`. That was a **NEGATIVE ASSERTION**: *zero task-table access on the job-only path* — a rule you can only break.
- **What it became.** The stub now returns the real in-memory engine, because W-1 makes the jobs page issue ONE batched `SELECT … WHERE work_id IN (…)` against `task` so the reconciliation block rides the LIST rows. Editing the stub therefore **permits exactly the access it forbade**, and a stub edited to match new production behaviour is where a regression becomes invisible: the test still passes — and now passes **for a different reason**.
- **The disposition is an UPGRADE.** *"the stub's prohibition was replaced by a stronger positive property, proven at L4"*: "zero task-table access" (a rule you can only break) became "**exactly one batched query, zero per-row, O(1) in rows**" (a property you can test, COUNT, and regress). This is not a concession.
- **Where L4 proves it.** §1 GATE VERDICT, row **L4**: `/api/jobs` **7 SELECTs / 1 against `task` / 0 per-row / 1 batched** — identical at n=5 and n=2 (**O(1) in rows**); `/api/work` 6 / 2 / 0 / 1; "the fix adds **no** query (payload columns merged into the existing timing batch)". §2 mutation rows **M1b** (the batched query is issued but its payload is dropped ⇒ `L4a RED` — "actor marker 'drift_reconciler_f10' absent from wire bytes" — while the 7/1/0/1 census stays intact) and **M2** (a per-row `task_repo.get(task_payload.id)` is injected ⇒ `L4b RED` — "PER-ROW task get issued on the /api/jobs list path", 5× `FROM task WHERE task.id = ?`). **L4b is the per-row detector: it is ARMED, and it was shown to bite.**

### 12.2 The hold was refused, and the architecture held

**The hold message was refused and the commit happened in spite of it; the gate is at the push.**

Context, stated plainly: the DO-NOT-PUSH message sent to the REVIVED giter was **REFUSED on the revival path**, and the giter committed anyway. What contained the risk was **not the instruction** — it was that **the gate sits at the PUSH, and a commit is not a push**. A commit is harmless and revocable; the push is the only act that publishes.

General form, carried forward for every future hold: **a hold sent to a revived lane is a message in a queue, not a state of the world.** A hold that depends on the recipient's compliance is not a control — only a gate the publisher must pass is.

### 12.3 The census correction (15 → 19) — four NAMED additions, ZERO drops

- **19 node ids collected** (`--collect-only -q`, 2026-12-07, committed tree `2fb12e3ca`, RC=0, 0 collection errors): `test_A1_live_case` · `test_A1_mutation_red_proof` · `test_W5_wrong_current_status_mutation_goes_red` · `test_A2_finished_case_negative_control` · `test_A2_byte_for_byte_pin` · `test_F5_measurement_recovered_states` · `test_A6_watcher_body_no_bookkeeping` · `test_A3_shape_pin` · `test_A4_owner_resolvability_pin` · `test_C1_terminal_sse_completed_payload_carries_block` · `test_W1_list_surfaces_carry_block` · `test_W3_gone_and_unknown_states` · `test_W4_legacy_messages_route_does_not_leak_block` · `test_M9_parser_failure_shapes` · `test_parse_task_result_summary_mutation_leg` · **`test_W3_preserves_preexisting_content_on_force_complete`** · **`test_W3_no_measurement_reports_none_source`** · **`test_W4_owner_absent_repository_is_lookup_error`** · **`test_job_response_serializer_emits_reconciliation_keys`**
- **NO-DROPS PROOF:** the 15 cycle-1 node ids (those named in §2's mutation table and in the PACKS.md row's leg list) are a **SUBSET** of the 19 — all 15 are still collected. The four additions (bold above) are **APPENDED at the file tail** (`:1316`, `:1409`, `:1432`, `:1484`), and **none of the four is named anywhere in this cycle-1 artifact** (grep: 0 occurrences each). This is the **ADDITIONS** case, **not** the TEST-LOSS case — nothing was removed, nothing was edited down, and no original node was dropped.
- **When they arrived:** all four landed with the single commit `2fb12e3ca` (2026-12-07T04:39:43Z) — the fold cycle 2 that closed between the cycle-1 pack row (written 2026-12-06, base `56a1eea38`, fix UNCOMMITTED) and the commit. The cycle-1 census of 15 was accurate for the cycle-1 tree; the row was simply not bumped.
- **Governing standard:** **a total that moved is a number; four NAMED additions are a fact.** The row's census is fixed to **19** *because* the four are named and the other 15 are shown to still exist.

### 12.4 Correction-lane measurements (2026-12-07)

- **Tree bound on entry:** HEAD `2fb12e3ca0bdd0072ff89775316d1043a6fcd234`, branch `fix/f10-receipt-semantics`, base `56a1eea3852137b680bba590a55aad4d62425475` (= `HEAD^1`); **porcelain EMPTY** on entry (sha256 of the empty porcelain output = `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855`) — **no wedged-lane residue** to clean up.
- **Pack re-run (the census was EXECUTED, not asserted):** `cd $WT && timeout 300 env -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_HOST -u POSTGRES_PORT PYTHONDONTWRITEBYTECODE=1 ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 ENSEMBLE_PYTEST_SCRATCH_ROOT=$WT/.pytest-scratch /home/nea/ensemble-src/.venv/bin/python -m pytest tests/job_queue/test_f10_receipt_semantics.py --tb=short -q -rfE -p no:cacheprovider` → **19 passed**, **rc=0** (0 failed, 0 error) — **4.07 s** on the first re-run, **6.05 s** on the final re-run over the shipped text (the row's "19 passed" claim is timing-independent). Canonical venv used: **`/home/nea/ensemble-src/.venv`** (the repo venv — a worktree carries no `.venv`). `--basetemp` was **not** reintroduced.
- **Cwd-import verified:** `daemon.__file__` → `/home/nea/ensemble-src-wt-f10-receipt-semantics/daemon/__init__.py` — the WORKTREE, never the stale main checkout.
- **Correction scope:** this artifact (§4.2 rewrite + this §12) and the PACKS.md row for `f10_receipt_semantics_acceptance_unit_test` (census + legs + last-run + status). **No production code and no test file were touched** by the correction lane.


### 12.5 Delta credential sweep (2026-12-07) — doc-only is a reason to SCREEN, not a reason to skip

- **Scope:** the two files this correction lane changed — the `f10_receipt_semantics_acceptance_unit_test` row in `.agents/tester/PACKS.md` (line 8) and this artifact (§4.2 rewrite + this §12). A doc-only change is exactly where a literal gets pasted; the rule is about what SHIPS, not about what executes.
- **Instrument:** a purpose-built regex sweep, run from a scratch directory OUTSIDE the repo (mode 700, files mode 600, created under `umask 077`), deleted after the run. `gitleaks` and `trufflehog` are ABSENT on this host ⇒ **regex-only; no tool-based clean is claimed.**
- **Classes swept (10):** openai-style key (`sk-` + ≥16 contiguous alnum), bearer token, PEM `PRIVATE KEY` block header, AWS access-key id, GitHub token, Slack token, JWT, Fernet key, connection string with embedded credentials, and `name_with_value` for `SYSTEM_ENCRYPTION_KEY` / `ENSEMBLE_AUTH_CLIENT_SECRET` / `OPENAI_API_KEY` / `POSTGRES_PASSWORD` / `PLANE_MCP_API_KEY` / `EMBEDDING_API_KEY` / `LIGHTRAG_API_KEY`.
- **POSITIVE CONTROL — mandatory, and it caught a real instrument defect.** One deliberately fake credential per class was planted in a control file OUTSIDE the repo (mode 600, `umask 077`) and the SAME sweep was run over it: **10 / 10 classes DETECTED** (`openai_key`, `bearer_token`, `pem_private_key`, `aws_access_key`, `github_token`, `slack_token`, `jwt`, `fernet_key`, `conn_string_creds`, `name_with_value` — **0 NOT DETECTED**, so no class's clean is vacuous). The control's own BENIGN lines (a bare `env -u POSTGRES_PASSWORD`, and `POSTGRES_PASSWORD=<from .env>`) were classified BENIGN, not findings. **The FIRST control run exposed a genuine classifier defect:** the angle-bracket placeholder `POSTGRES_PASSWORD=<from .env>` was tokenised as a value (`<from`) and reported as a FINDING; the instrument was fixed to treat the whole `<…>` form as a placeholder, and the control was re-run — still **10/10 DETECTED**, with the placeholder correctly reclassified BENIGN. Control file and scratch dir were deleted after the run.
- **Verdict — CLEAN: 0 findings in the delta.** Across the two whole files the sweep produced **exactly 1 candidate**, adjudicated a FALSE POSITIVE: `.agents/tester/PACKS.md:6309` — the `OPENAI_API_KEY` **name** assigned the literal word `dummy` (written here WITHOUT the `=` between the two tokens, deliberately, so this receipt does not re-create the shape it adjudicates), a deliberately non-secret value in a mock-LLM fence; it is **pre-existing in HEAD and NOT in this lane's delta** (verified: the lane's PACKS.md delta is 1 insertion / 1 deletion, line 8 only).
- **Benign hits, listed separately (234 at the final pass over the shipped text; the count moves as this paragraph is appended, the FINAL pass is recorded in the correction lane's report — 0 findings in the delta either way):** 176 bare-name mentions with NO assignment (137 `POSTGRES_PASSWORD` + 10 `OPENAI_API_KEY` + 5 `ENSEMBLE_AUTH_CLIENT_SECRET` + 3 `SYSTEM_ENCRYPTION_KEY` + 3 `EMBEDDING_API_KEY` + 1 `PLANE_MCP_API_KEY` + 1 `LIGHTRAG_API_KEY` — the `env -u <NAME>` idiom and prose mentions); 15 placeholder assignments (`…`, `<redacted>`, `<redacted-from-.env>`, `<from worktree .env>`, `<from .env>`, `<placeholder>`, `<dummy>`); 43 loose-only fragments, each eyeballed and benign — 34 `sk-` skill-slug fence markers (e.g. `sk-cleanup-skills-…`, `sk-auto-mgmt-…`, `sk-consumer-03-one-release-lane`), 5 `bearer` forms (`bearer clamp` in prose; `Authorization: Bearer $TOKEN` — a shell variable, not a literal token), 4 connection-URL forms carrying NO embedded credential (`postgresql://$USER@<host>:<port>/…`, and the bare scheme `postgresql://`). The one loose `AKIA/ASIA` occurrence (PACKS.md:80) is a scanner-pattern NAME in prose, not a key.
- **One self-inflicted candidate, caught by the sweep and removed:** the FIRST final pass flagged **this receipt's own quotation** of the adjudicated candidate, because the receipt wrote the name and the literal value joined by `=`. The receipt now writes that pair WITHOUT the `=`, so a future gate does not re-flag the artifact for describing a false positive. (Recorded because the defect was real and the fix is in the artifact, not in the instrument.)
- **Why this clean is not vacuous:** every class was DETECTED in the control, so "0 findings" means *nothing credential-shaped is present*, not *the instrument cannot see credentials*.
