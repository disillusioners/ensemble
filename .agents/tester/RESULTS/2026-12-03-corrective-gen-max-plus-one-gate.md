# GATE — corrective generation allocation (`fix/corrective-gen-max-plus-one`)

**Date:** 2026-12-03
**Gate role:** independent verification (developer/reviewer claims NOT trusted; everything re-run)
**Worktree:** `/home/nea/ensemble-src-wt-corrective-gen-max-plus-one`
**Branch:** `fix/corrective-gen-max-plus-one`
**Base:** `8cae66dd74e2323a049a1bd77411145d41fb222f`
**Tip:** `93226c737bf8785fd593864f0ae643df87560bb3` (3 commits)
**Interpreter:** worktree `.venv/bin/python` — Python 3.14.7, pytest 9.0.2 (+ pytest-timeout; NO pytest-xdist, NO pytest-randomly)
**Preflight:** `git status --porcelain` empty; HEAD == declared tip; venv complete.

## What the fix is (verified from the diff, not from the claim)

- `daemon/repositories/skill/repository.py` — NEW `SkillRepository.next_generation(project_id, name)`:
  `select(max(Skill.generation))` over `project_id == project_id AND name == name`, `0` for an empty
  family. **No `is_active` / `status` filter** — a retired row keeps holding its slot.
- `daemon/services/skill_evolution_service.py` — corrective FIX mints at `_next_generation(...)`
  (fail-closed via `SkillGenerationHelperMissing` when the repo lacks the helper, NEVER falling back
  to `parent+1`); `IntegrityError` narrowed by `_is_generation_slot_collision`; ONE re-derivation +
  ONE retry; then typed `SkillGenerationAllocationExhausted(reason="generation_allocation_exhausted")`.
  A NON-generation `IntegrityError` re-raises untouched on both attempts.
- `daemon/services/skill_job_dispatcher.py` — the two typed refusals (+ `to_payload()`).
- `daemon/tools/skill_evolution_tools.py` — both typed refusals rendered as structured JSON (as DATA),
  ahead of the generic `ERROR:` flattening.
- Non-corrective FIX path **unchanged**: `generation=skill.generation + 1`.

## 1. Test runs — exact commands + counts

All runs: `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0`, command-level `timeout`, `-p no:cacheprovider`.

| # | Command (abridged) | Result |
|---|---|---|
| 1 | `timeout 300 .venv/bin/python -m pytest tests/unit/test_skill_corrective_generation_allocation.py -q --tb=short` | **21 passed** (5.15s), rc=0 |
| 2 | `... tests/repositories/test_skill_repository.py ...` | **106 passed** (9.44s), rc=0 (incl. `TestNextGeneration` 3) |
| 3 | `timeout 600 ... tests/services/test_skill_evolution_service.py ...` | **127 passed** (23.29s), rc=0 |
| 3b | `... "tests/services/test_skill_evolution_service.py::TestCorrectiveFix" ...` | **3 passed**; cited pin `test_corrective_fix_on_pair_member` located at `:4686` |
| 4 | `... tests/unit/test_skill_evolution_change_summary_hygiene.py ...` | **7 passed** (3.53s), rc=0 (`inspect.getsource` pin green) |
| 5 | `... tests/tools/test_skill_evolution_tools.py tests/unit/test_skill_evolution_lane_gate.py ...` | **102 passed** (3.91s), rc=0; `corrective=False` call pins present at `tools:288`, `tools:458`, `lane_gate:1818` |
| 6 | `... tests/integration/test_skill_cross_phase_flow_b.py --override-ini="addopts=" -m integration` | **5 failed, 8 passed** (5.04s), rc=1 |

**File 6 required `--override-ini="addopts=" -m integration`** — `pyproject.toml:105` carries
`addopts = "-m 'not integration and not postgres and not slow and not conformance'"`, so the default
run collects **0** nodes (13 deselected, exit 5). That is a marker filter, not an absence of tests.

### File 6 is RED at BASE too — PRE-EXISTING, not lane-caused

Same command at base `8cae66dd7` (the 4 product files restored to base, then restored back):
**5 failed, 8 passed** — byte-identical failure set. Root cause:
`evolution_service._call_llm` is stubbed to return `"new improved body"` while
`_generate_evolved_payload` → `_parse_edit_script` now demands a JSON edit script
(`ValueError: evolution response is not a JSON edit script: Expecting value: line 1 column 1`).
The lane's diff does not touch that path.

**Consequence (material):** the cited integration pin `assert new_skill.generation == 2`
(`test_skill_cross_phase_flow_b.py:494`) is **never reached** — the test dies three frames earlier.
That pin is currently **VACUOUS**; the load-bearing non-corrective fence is the new unit pin
`TestNonCorrectiveFixUnchanged` (mutation-proven below). The test file is **untouched** by this lane.

## 2. Gate requirement → evidence

| Gate requirement | Verdict | Proven by |
|---|---|---|
| Lower arm of an adjacent pair mints `max+1`, no raise | **PASS** | `TestLowerArmCorrective::test_corrective_on_lower_arm_of_adjacent_pair_mints_max_plus_one` — pair (1,2), child asserted `generation == 3`; under the bug it raises the real UNIQUE violation |
| Monotonic repeat: second corrective mints `max+2` | **PASS** | `TestRepeatedCorrective::test_second_corrective_on_same_family_mints_max_plus_two` — 3 then **4** |
| Max slot held by a SUPERSEDED-but-present row still succeeds | **PASS** | `TestInactiveMaxSlot::…inactive_superseded_row_still_succeeds` — retired row at gen 4 ⇒ child **5**; structurally guaranteed: `next_generation` filters only `(project_id, name)` |
| Race: one succeeds; other retries once → next gen or TYPED reason; never untyped IE, never duplicate | **PASS (simulated)** | `TestRaceRetry::test_concurrent_corrective_retries_once_and_succeeds_at_true_max_plus_one` (stale derive ⇒ REAL IntegrityError ⇒ retry at 3; asserts exactly 2 derivations, exactly ONE new row, generations unique) + `…second_integrity_error_raises_typed_generation_allocation_exhausted` (typed, `attempts==2`, not an `IntegrityError`) |
| DERIVED and CAPTURED still write generation 0 | **PASS** | `TestUntouchedCreationSites::test_derived_still_writes_generation_zero` + `…captured_still_writes_generation_zero` |
| **ANTI-RIGGING**: non-corrective FIX still derives `parent+1` | **PASS (mutation-proven)** | `TestNonCorrectiveFixUnchanged` — target gen 2, bystander gen 5, asserts **3** (max+1 would be 6); M2 below turns it RED |
| Corrective child's unpaired/active shape unchanged (pre-existing pin, UNCHANGED) | **PASS** | `tests/services/test_skill_evolution_service.py::TestCorrectiveFix::test_corrective_fix_on_pair_member` (`:4686`) — file **untouched** by the lane (`git diff` empty), asserts `status=="active"`, `ab_test_group is None`, pair resolved to sibling |
| Out-of-scope: unresolved-pair lower arm still succeeds | **PASS** | `TestOutOfScopePins::test_corrective_on_lower_arm_of_unresolved_adjacent_pair_still_succeeds` |
| Out-of-scope: zero `skill_ab_tests` rows created | **PASS** | `TestOutOfScopePins::test_corrective_path_creates_zero_skill_ab_tests_rows` |
| Out-of-scope: child `auto_load` still False | **PASS** | `TestOutOfScopePins::test_corrective_child_still_inherits_auto_load_false` (discloses the known residual: gen-0 ancestor keeps `True`) |
| Non-generation `IntegrityError` re-raised untouched | **PASS** | `TestNonCollisionIntegrityErrorReraised::test_not_null_violation_propagates_untouched_never_typed` — REAL `NOT NULL constraint failed: skills.content` from a real insert; asserts exactly ONE derivation, no typed label, nothing minted |
| Typed reasons reach the tool envelope as DATA | **PASS** | `TestToolEnvelope::test_tool_envelope_surfaces_typed_generation_allocation_reason` + `…generation_helper_missing_reason` (drives the real `skill_evolve` tool; asserts `not raw.startswith("ERROR:")`, `reason`, `attempts`) |
| Fail-closed when the repo lacks `next_generation` | **PASS** | `TestFailClosedAllocation::test_repository_without_next_generation_raises_and_mints_nothing_at_parent_plus_one` + `…helper_missing_is_both_typed_refusal_and_runtime_error` |

## 3. Mutation / discrimination

| Mutation | Applied | Observed | Restored |
|---|---|---|---|
| **M1** — corrective path restored to `_mint_at(skill.generation + 1)`, retry removed (pre-fix shape) | file edit, no commit | **11 failed / 10 passed** (rc=1). Pack-level: `RESULT: FAIL (node-count DROP: 10 < expected 21)`, rc=1 | sha256 `7d88f9b4…82754` identical; 21 passed again |
| **M2** — non-corrective FIX changed to `next_generation` (max+1) | file edit, no commit | Anti-rigging pin **RED**: `assert 6 == 3` | sha256 identical; pin green again |

Post-restore: `git status --porcelain` clean; `git diff` empty; HEAD unchanged `93226c737`.

## 4. Pack wiring — the file WAS an orphan (closed)

Before: **no pack executed** `tests/unit/test_skill_corrective_generation_allocation.py`.
`skill_services_unit_test` = `tests/services/*`; `skill_repo_composite_unit_test` =
`tests/repositories/test_skill_repository.py` + a fixed `tests/unit/` list + `tests/tools/test_skill_*.py`;
`skill_integration_e2e_test` = `tests/integration/test_skill_cross_phase_flow_{a,b,c}.py`. None reach it.

Changes made (test infrastructure only — no product code, no existing assertion touched):

1. **NEW** `test/packs/skill_corrective_generation_allocation_unit_test.sh` — house shape: dual-layer
   timeout (110s internal + caller `timeout 300`), **per-variable** env scrub (never `env -u POSTGRES_*`),
   `-q --tb=short`, no `-x`, `RESULT: PASS|FAIL|TIMEOUT` with 0/1/124. Adds a **non-vacuity gate**
   (0 passing ⇒ FAIL) and a **node-count floor** (fewer than 21 ⇒ FAIL, so silent test removal cannot
   stay green; above 21 ⇒ PASS + DRIFT line).
2. `.agents/tester/PACKS.md` — a lane registration block **and** a row in the `## Unit Test Packs` master
   table.

Pack-level discrimination proven: with M1 applied the pack returned `RESULT: FAIL`, rc=1; restored it
returns `RESULT: PASS`, rc=0 (21 passed).

## 5. Tests judged vacuous or weak

- `tests/integration/test_skill_cross_phase_flow_b.py::TestStep4FixEvolution::test_evolve_fix_creates_new_generation_with_lineage`
  — **VACUOUS for the cited purpose**: dies on the stale plain-prose `_call_llm` stub before reaching
  `assert new_skill.generation == 2`. Red at base, red at tip, identical.
- Race proofs are **honest simulations** (`_next_generation` patched to return a stale slot; the
  IntegrityError is real). No real threads, no real concurrent sessions.
- `TestInactiveMaxSlot` uses `status="inactive", is_active=False` as the "superseded" shape —
  correct for `Skill` (its `status` is application-defined; `superseded` is a *usage-record* field),
  but there is no test literally naming a `superseded` skill row.

## 6. UNKNOWN / not executed

- **No PostgreSQL anywhere.** The stack has no reachable PG by design for this gate; every test is
  SQLite-backed. The PG branch of `_is_generation_slot_collision` (`exc.orig.diag.constraint_name`
  and the name-in-text route) is proven only against **fabricated exception objects** — never a real
  psycopg driver. Untested on PostgreSQL: real constraint-name surfacing, real TOCTOU under concurrent
  sessions.
- **No real concurrency / no real threads.** The race path is proven by patching the derivation, not by
  two live writers.
- `tests/integration/test_skill_cross_phase_flow_b.py` still RED (5F/8P) — **pre-existing at base**;
  not fixed here (out of lane fence; the stale stub belongs to a different owner).
- Not run: the rest of the tree (no blast-radius mandate for a whole-tree run). Node-count drift noted
  but not adjudicated: PACKS.md registers `tests/services/test_skill_evolution_service.py` at 123 nodes
  (2026-11-18); it now collects 127 — the file is untouched by this lane, so the drift is pre-existing.
- `pytest -m postgres` / `slow` / `conformance` surfaces untouched.

---

# ADDENDUM — FROZEN-TIP RE-VERIFICATION + RE-STAMP (2026-12-03)

**Frozen tip:** `282899291b1dc2ed87164ac86ac08ca01a9a49f8`
**Post-gate commits under review:**
- `6e4916006` — `fix(skill-evolution): collision predicate reads driver text only, pin first-derivation slot`
- `282899291` — `docs(skill-evolution): correct _next_generation Raises wording`

**Preflight:** `git rev-parse HEAD` == the frozen sha; `git status --porcelain` empty;
`git diff 6783fc0ba..HEAD --stat` = **4 files, none tester-owned**
(`skill_evolution_service.py` +74, `skill_job_dispatcher.py` +25,
`skill_evolution_tools.py` +4, `test_skill_corrective_generation_allocation.py` +206).

## What changed after the gate (read from the diff)

1. `_is_generation_slot_collision` now reads **`str(exc.orig)`** when `orig` is present;
   only when `orig` is absent does it fall back to `str(exc)` **sliced before `[sql:`**.
   Reason: SQLAlchemy's parameter echo carries the row's `content`/`description` verbatim, and a
   skill body that documents `uq_skills_project_name_gen` would otherwise make ANY violation of a
   different kind look like a slot collision.
2. NEW probe test `test_parameter_echo_carrying_constraint_literals_cannot_trip_the_predicate` —
   a REAL `NOT NULL` insert whose `description` carries BOTH magic literals.
3. `TestLowerArmCorrective` now records `derived_slots == [3]` **and** `mint_attempts == 1`
   (sync spies; both call sites run behind `asyncio.to_thread`).
4. `_MAX_GENERATION_MINT_ATTEMPTS = 2` named (documentation only — no loop drives it).
5. Docstring wording on the dual-base refusal and the PG synthetic fixture (now places the text on
   `orig`, plus an echo-only inverse).

## 1. Full gate set on the frozen tip

| # | File | Result |
|---|---|---|
| 1 | `tests/unit/test_skill_corrective_generation_allocation.py` | **22 passed**, rc=0 (5.95s) — expected 22 ✓ |
| 2 | `tests/repositories/test_skill_repository.py` | **106 passed**, rc=0 (8.52s) ✓ |
| 3 | `tests/services/test_skill_evolution_service.py` | **127 passed**, rc=0 (24.69s) ✓ |
| 4 | `tests/unit/test_skill_evolution_change_summary_hygiene.py` | **7 passed**, rc=0 (4.11s) ✓ |
| 5 | `tests/tools/test_skill_evolution_tools.py` + `tests/unit/test_skill_evolution_lane_gate.py` | **102 passed**, rc=0 (4.22s) ✓ |
| 6 | `test/packs/skill_corrective_generation_allocation_unit_test.sh` | `RESULT: PASS`, rc=0 (5.91s) — **DRIFT line present at 21→22**, cleared by the re-stamp below |

Commands unchanged from the gate run (`ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0`,
command-level `timeout`, `-p no:cacheprovider`, `--tb=short -q`).

## 2. Re-stamp (tester-owned files only)

- `test/packs/skill_corrective_generation_allocation_unit_test.sh` — `EXPECTED_NODES` **21 → 22**,
  header re-stamped; the guard remains a **FLOOR** (shrink stays RED; growth prints DRIFT).
- `.agents/tester/PACKS.md` — lane block (21 → 22 nodes), lane row (scope + date/status), and the
  `## Unit Test Packs` master-table row all re-stamped to 22 at the frozen tip.
- Post-restamp pack run: **22 passed, `RESULT: PASS`, no DRIFT line**, rc=0.

## 3. Discrimination re-proofs at the frozen tip

| Mutation | Observed | Restore |
|---|---|---|
| **M1a** first derivation → `skill.generation + 1`, retry INTACT | **4 failed / 18 passed.** `TestLowerArmCorrective::…mints_max_plus_one` **RED directly** (mint-count spy sees 2 attempts) — the previous 1F/20P hole is closed. Collateral reds: both NOT-NULL tests (`derive_calls == 1` now sees 0) + `TestRaceRetry::…retries_once…` | sha restored `f0b148a8…a233` |
| **M1b** faithful pre-fix (`parent+1`, retry removed) | **12 failed / 10 passed**; pack `RESULT: FAIL (node-count DROP: 10 < 22)`, rc=1 | sha identical |
| **M2** non-corrective → `next_generation` (max+1) | Anti-rigging pin **RED, `assert 6 == 3`** | sha identical |
| **M-predicate(True)** forced positive | **5 failed / 17 passed** — the parameter-echo probe **RED**, plus sqlite NOT-NULL negative, pg echo-only inverse, other-UNIQUE/FK, and the real NOT-NULL propagation test | sha identical |
| **M-predicate(False)** forced negative | **5 failed / 17 passed** — all three predicate positives + both `TestRaceRetry` nodes RED | sha identical |

**Tree proof after all mutations:** `sha256 daemon/services/skill_evolution_service.py` =
`f0b148a88f33d5aa0fd84f9e446be4945f942c667a3a3f533807f8846dfda233` (pristine),
`git rev-parse HEAD` = `282899291…`, `git diff` empty, only the two tester files modified
(then committed).

## 4. Coverage gaps carried forward (UNCHANGED)

- **`[sql:` slice fallback (orig-less exception) is UNTESTED.** Every synthetic `IntegrityError`
  in the suite supplies a non-`None` `orig` (all six constructions), so the `orig is None` branch
  never executes under test. An **out-of-tree probe** (no repo file) shows the branch behaves as
  intended — driver-text-before-`[sql:` → `True`; magic literals ONLY in the `[parameters: …]`
  echo → `False`; unrelated NOT NULL → `False` — but that is probe evidence, **not coverage**.
- **No PostgreSQL.** Every test is SQLite. The PG routes (`orig.diag.constraint_name`, name in
  driver text) are proven only against synthetic/fabricated exceptions — never a real psycopg driver.
- **No real threads / no real concurrent sessions.** Race proofs remain honest simulations
  (stale derivation patched in; the IntegrityError is real).
- `tests/integration/test_skill_cross_phase_flow_b.py` remains **5F/8P**, pre-existing at base —
  its `generation == 2` pin is still vacuous.
