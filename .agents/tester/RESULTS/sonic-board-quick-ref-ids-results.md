# SONIC TEST RESULTS — board quick-reference pointers (`quick_ref_job_id` / `quick_ref_instance_id`)

**TEST: PASS** (with one NAMED RESIDUAL and one NAMED STANDING DEBT — both disclosed below, neither a new red)

- Commission: `board-quick-ref-ids` · release **v0.33.19**
- Tree under test: **`4a85305dfc5591cd417aa8cf934d4c9de39ff019`** (annotated tag `v0.33.19`), materialised with
  `git archive 4a85305df | tar -x -C /tmp/sonic-verify-test` — **no worktree, no branch, no write to the repo or the protected stage tree**
- Base tree: **`e42b189fe`**, materialised the same way into `/tmp/sonic-verify-base`
- Tester: sonic tester (independent re-verification; the developer's numbers were NOT taken on trust)
- Date: 2027-01-02

---

## 1. The IMPORT PROOF (mandatory first check)

The shared venv `/home/nea/ensemble-src/.venv` carries an editable-install stub
`_editable_impl_ensemble.pth` pointing at `/home/nea/ensemble-src-wt-empress-lovely-care-merge`
— **a path that does not exist**, so it is a no-op; it does NOT point at the tree under test.

Proof, taken **inside a real pytest session** against the scratch tree:

```
daemon                          = /tmp/sonic-verify-test/daemon/__init__.py          [OK]
daemon.services.board_service   = /tmp/sonic-verify-test/daemon/services/board_service.py  [OK]
daemon.tools.board_tools        = /tmp/sonic-verify-test/daemon/tools/board_tools.py       [OK]
```

The base tree was proved the same way (`/tmp/sonic-verify-base/...`). The pack carries this as
**LEG 0 — the BINDING PROOF** so the gate can never test a foreign tree.

---

## 2. The runs — ACTUAL counts (the developer's claims, independently reproduced)

| # | Command | Developer's claim | **MEASURED** | Verdict |
|---|---|---|---|---|
| 1 | `pytest tests/unit/test_board_service.py tests/unit/tools/test_board_tools.py tests/migration/test_board_index_parity.py tests/migration/test_board_runner_apply_rollback.py` | 155 passed | **155 passed** | ✅ EXACT MATCH |
| 2 | version gate + wider pins *(selection read verbatim from the `## [v0.33.19]` CHANGELOG entry — see below)*: `pytest tests/test_api.py::test_health_check tests/unit/tools/test_module_level_inputs_a.py tests/unit/test_board_gap_pins.py tests/unit/test_board_registration.py tests/test_prompt_artifact_baseline.py tests/migration/test_migration_dup_prefix_guard.py` | 108 passed | **108 passed** | ✅ EXACT MATCH |
| 3 | `pytest tests/test_migration_system_comprehensive.py` | 22 passed | **22 passed** | ✅ EXACT MATCH |
| 4 | `python3 scripts/protection/generate_prompt_artifact_baseline.py --check --tree /tmp/sonic-verify-test` | "OK — 253 versioned artifact(s) match" | **`PROMPT-BASELINE: OK — 253 versioned artifact(s) match .prompt-artifacts.sha256`** | ✅ EXACT MATCH |

**Step 2's pin selection was IDENTIFIED, not guessed** — the `## [v0.33.19]` CHANGELOG entry names the
exact node list verbatim. No "closest equivalent" was needed.

**Zero reds in all four runs.** The blast radius was NOT widened: the change touches
`daemon/services/board_service.py`, `daemon/tools/board_tools.py`, `daemon/models/board.py`,
`daemon/manager.py`, one `.sql` migration, `agents/ari/tools_note.md` and the prompt baseline —
all covered by the four runs above.

---

## 3. NEW-BEHAVIOUR COVERAGE — independently exercised, not merely present

The developer's own tests cover the new behaviour, but taking them on trust would prove nothing about
the **contract**. So a **pack-owned probe** was written (sonic-tester-authored, `test/packs/sonic_board_quick_ref_probe_unit_test.py`,
13 nodes) that builds its **own** SQLite engine, its **own** `BoardService` and the **REAL** board
tools, and drives the whole chain *tool → service → SQLite → read-back*. It never reuses the
developer's fixtures or their assertions.

**12/12 behaviour nodes GREEN** (the 13th node is the binding proof). Each named behaviour, confirmed
genuinely exercised:

| Named behaviour | Probe node | Result |
|---|---|---|
| create WITH both IDs | `test_01_create_with_both_ids_stores_and_returns_them` | ✅ stored **and** returned by `board_get` |
| create with BOTH EMPTY — must SUCCEED | `test_02_create_with_both_empty_succeeds_and_stores_null` (+ `test_02b` whitespace-only) | ✅ no error, stored NULL |
| update WITH IDs | `test_03_update_with_ids_sets_them` | ✅ set and read back |
| update with an EMPTY value — must NOT error, clears the pointer | `test_04_update_with_empty_value_clears_and_does_not_error` (+ `test_04b` omitted ⇒ unchanged) | ✅ no error, pointer cleared to NULL |
| read-back through **board_list AND board_get**, both fields present | `test_05_read_back_through_board_list_and_board_get`, `test_05b_both_fields_are_present_in_every_payload_even_when_unset` | ✅ both keys present in BOTH payloads, always |
| `linked_job_ids` still grow-only and unchanged | `test_06_linked_job_ids_are_grow_only_and_untouched_by_the_quick_refs`, `test_06b_a_quick_ref_value_is_never_appended_to_the_linked_list` | ✅ grows only (`["job-linked-1","job-linked-2"]`), never shrinks, never receives a quick-ref value |
| NULL-able at the DATABASE level | `test_08_the_columns_are_null_able_at_the_database_level` | ✅ raw SQL returns SQL `NULL` (not `''`) |

---

## 4. The MIGRATION — fresh DB, clean apply, idempotent second run

Driven through the **REAL** `daemon.migrations.runner.MigrationRunner` over the **REAL** shipped
`.sql` files, on FRESH SQLite files under pytest's `tmp_path` (pack-owned probe, 4 nodes, all GREEN):

- **LEG A — the real boot order (`create_all` FIRST, runner AFTER):** first run applies
  `['20261020_060000', '20270102_120000']`; **the SECOND run is a NO-OP (`[]`)** — no error, **no second
  ledger row**, **no column drift**. Idempotent. ✅
- **LEG A2 — NULL-ability at the DB level:** `PRAGMA table_info(board_items)` reports
  `notnull == 0` for both columns; a row written with NULL quick-refs reads back SQL `NULL`. ✅
- **LEG B — the ALTER genuinely ADDS the columns** on a schema created by the `.sql` CREATE (not
  `create_all`), then the second run is idempotent. ✅
- **LEG D — the honest negative:** an ALTER against a **missing** `board_items` table **RAISES**
  `MigrationError` (fail-closed) and does **not** land in the ledger — a silently-skipped ALTER would
  leave a fresh DB columnless and the boot would never say so. ✅

The repo's own harness for this (`tests/migration/test_board_runner_apply_rollback.py`) also passed as
part of run #1.

**The PostgreSQL path was NOT exercised** (no live PG leg). The two `_ensure_postgres_columns`
entries (`daemon/manager.py:11941-11948` — `ALTER TABLE board_items ADD COLUMN IF NOT EXISTS
quick_ref_job_id TEXT` and the same for `quick_ref_instance_id`) were verified **by inspection only**,
exactly as the lane's own handoff discloses.

---

## 5. The TWO CLAIMED PRE-EXISTING REDS — RE-PROVED INDEPENDENTLY (not taken on trust)

### (a) `tests/test_api.py` — 11 failures

| Tree | Result |
|---|---|
| **TIP** `4a85305df` | **11 failed / 36 passed** |
| **BASE** `e42b189fe` (pristine, zero changes of this cut) | **11 failed / 36 passed** |

The failure **sets** were diffed and are **BYTE-IDENTICAL** (`diff` of the sorted `FAILED` id lists is
empty) — 11 ids, the same 11:

```
test_create_instance_success · test_project_id_roundtrip · test_list_instances_no_project_id_filter
test_list_instances_filter_by_project_id · test_list_instances_filter_by_nonexistent_project_id
test_list_instances_project_id_with_status_filter · test_get_instance_success
test_get_instance_not_found · test_send_message_success · test_send_message_instance_not_found
test_global_exception_handler
```

Cause (observed, not diagnosed): an asyncio event-loop isolation fault inside that file —
`RuntimeError: Task ... got Future <Future pending> attached to a different loop`. **PRE-EXISTING, NOT
caused by this change.** ✅

### (b) `agents/ari/tools_note.md` — the always-injected prompt-budget breach — **NAMED STANDING DEBT**

Measured with the **house estimator** (`tiktoken` `cl100k_base`) and the **house caps** from
`tests/unit/test_ari_tools_note_budget.py` (`MAX_CHARS = 33_000`, `MAX_CL100K_TOKENS = 8_300`):

| Tree | chars | cl100k tokens | vs cap 33_000 / 8_300 |
|---|---|---|---|
| **BASE** `e42b189fe` | **33,380** | **8,464** | **OVER by 380 chars / 164 tokens** |
| **TIP** `4a85305df` | **34,684** | **8,787** | **OVER by 1,684 chars / 487 tokens** |

**DELTA DEEPENED BY THIS CUT: +1,304 chars / +323 tokens.** The breach is **pre-existing** (RED AT
BASE): `tests/unit/test_ari_tools_note_budget.py` → **2 failed / 44 passed at BOTH base and tip**, the
same two nodes (`test_tools_note_is_within_the_named_char_budget`,
`test_tools_note_is_within_the_named_cl100k_budget`).

> **NAMED STANDING DEBT — NOT silently passed, NOT fixed by deleting doctrine.** The file was already
> over its always-injected budget before this cut; the mandated board-quick-ref guideline deepens it.
> Closing it requires deleting pre-existing always-injected prompt doctrine, which is outside this
> commission's fence. Tracked in `.agents/shared/planning/token-cost-optimization/`. This block is
> **re-paid on EVERY ari LLM call.**

---

## 6. SENSITIVITY — the suite DISCRIMINATES a broken build from a working one

Each mutant was planted, run, and **reverted byte-identically** (sha256 verified, `diff` empty).

### POSITIVE CONTROL — the unmutated release tip

`board corpus (155) + pack-owned probe (13)` → **167 passed**, 0 failed. The green leg is
informative, not vacuous.

### M1 — `_row_to_item` omits ONE of the two quick-ref keys

`daemon/services/board_service.py`: the `"quick_ref_instance_id": row.quick_ref_instance_id` line
replaced by a comment.

**Result: 24 failed / 144 passed.** RED node ids (15 shipped + 9 pack-probe), including:

```
tests/unit/test_board_service.py::TestQuickRefFields::test_update_with_an_empty_value_clears_and_never_raises
tests/unit/test_board_service.py::TestQuickRefFields::test_read_back_through_list_and_get
tests/unit/test_board_service.py::TestQuickRefFields::test_both_keys_are_emitted_on_every_item_even_when_unset
tests/unit/test_board_service.py::TestCreateAndRead::test_create_returns_the_canonical_item_shape
sonic_board_quick_ref_probe_unit_test.py::test_05_read_back_through_board_list_and_board_get
```
Failure shape: `KeyError: 'quick_ref_instance_id'` / `AssertionError: 'quick_ref_instance_id' in {...}`.

### M2 — `update_item` treats an EMPTY quick-ref as an ERROR

`daemon/services/board_service.py`: the update path raises `BoardValidationError` when a quick-ref is
`""`, inverting the "empty is legal / empty CLEARS" contract.

**Result: 6 failed / 162 passed.** RED node ids:

```
tests/unit/test_board_service.py::TestQuickRefFields::test_update_with_an_empty_value_clears_and_never_raises
tests/unit/test_board_service.py::TestQuickRefFields::test_a_whitespace_only_pointer_clears_on_update
tests/unit/test_board_service.py::TestQuickRefFields::test_the_quick_ref_fields_never_touch_the_linked_job_list
tests/unit/test_board_service.py::TestQuickRefFields::test_clearing_an_already_null_pointer_does_not_bump_updated_at
sonic_board_quick_ref_probe_unit_test.py::test_04_update_with_empty_value_clears_and_does_not_error
sonic_board_quick_ref_probe_unit_test.py::test_07_service_layer_directly_same_contract
```
Failure shape: `daemon.models.board.BoardValidationError: quick_ref_job_id must be a non-empty string`.

### The REVERTS — byte-identical

```
before  9463adc0941744232065e430685025556e095de2c4d1757b06ea631cc1413bae  daemon/services/board_service.py
mutated 94146d0d99f850a682c803b217affa2d23c7cb02e86c8753446018c3ebfcd7de  (M1) / <M2 sha>
after   9463adc0941744232065e430685025556e095de2c4d1757b06ea631cc1413bae  daemon/services/board_service.py
>>> REVERT IS BYTE-IDENTICAL (diff empty) <<<   >>> HASH MATCH <<<
```

Independently re-proved against a **fresh extraction of the pristine tip**: `daemon/services/board_service.py`,
`daemon/tools/board_tools.py`, `daemon/models/board.py`, `daemon/tools/upgrade_tools.py`,
`scripts/upgrade/lib.sh`, `agents/ari/tools_note.md` and the new `.sql` are all **IDENTICAL** to
`git archive 4a85305df`. The tree under test is byte-clean.

---

## 7. The registered pack

`test/packs/sonic_board_quick_ref_mutation_sensitivity_unit_test.sh` — **RESULT: PASS** (exit 0),
6 legs: binding proof · positive control (168 passed) · M1 discriminates (24 failed / 144 passed) ·
M2 discriminates (6 failed / 162 passed) · pre-existing-red attribution (identical 11-id sets) ·
the prompt-budget debt measured at base and tip. The tree under test is **read-only** — every mutant
is planted in a scratch copy under a `mktemp` dir discarded on exit. Registered with **ONE row** in
`.agents/tester/PACKS.md` (block `<!-- sonic-board-quick-ref-ids-20270102-begin -->` … `-end -->`),
tagged `sonic`.

**A pack bug this tester found and fixed in its own pack:** the first LEG 4 read the base tree's
failure set as EMPTY because the filtered `git archive` omitted the root `config.yaml`, so
`tests/test_api.py` **ERRORED AT COLLECTION** instead of running. The pack now carries `config.yaml`
in every materialised tree AND **refuses** an errored leg as vacuous rather than reading it as a clean
base. (This is exactly the "a green that cannot fail" hazard; the fix is in the shipped pack.)

---

## 8. NAMED RESIDUAL — the HTML board view drops both quick-ref pointers (UNDISCLOSED by the lane)

`daemon/services/board_view_service.py` builds a **second** projection — `BoardItemView` — which is
documented as *"the ONLY shape `daemon.services.board_view_pages` consumes"*. **`BoardItemView` has NO
`quick_ref_job_id` / `quick_ref_instance_id` field**, and neither `board_view_service.py` nor
`board_view_pages.py` contains the string `quick_ref` **at all**.

Consequence: the board HTML page — **live-reachable at `GET /public/board/index.html`**
(`daemon/routers/live_views.py:4616`) — shows `linked_job_ids` but **never shows the quick-ref
pointers**, even when they are set. The raw data IS available at the seam
(`fetch_board_items` reads `board_service.list_items()`, whose dicts already carry both keys), so the
gap is a projection omission, not a data gap.

Why this is a RESIDUAL and not a FAIL: the commissioned contract is the **four board tools**, and that
contract is fully met and mutation-proven (LEG 1–3). The HTML view is a different surface the
commission did not name, no test asserts either way, and surfacing the fields there is a rendering
decision (the two opaque IDs would need a presentation). It is therefore **named, not passed over**.

It does, however, **defeat the stated motivation** on that surface: the guideline's own words are
*"an item pointing at running work with empty pointers strands that work: my successor cannot tell
what is running"* — yet a successor reading the **HTML** board page cannot see the pointer even when
it is set.

**Suggested follow-up (one line each):** add the two fields to `BoardItemView`; map them in
`_item_to_view`; render them in `board_view_pages`. The lane's own HANDOFF does not mention this seam
at all.

---

## 9. NOT VERIFIABLES — what could NOT be checked

1. **PostgreSQL** — no live PG leg was run. The `.sql` runner is a SQLite no-op on PG; the PG columns
   arrive via `SQLModel.metadata.create_all()` (fresh DB) and the two `_ensure_postgres_columns`
   entries (existing DB). Both were verified **by inspection only**.
2. **The live daemon / a live board write** — no daemon was booted, nothing was promoted, no live Ari
   performed a real tool invocation.
3. **The HTML board view surface** — exercised only by INSPECTION (the omission in §8); no browser
   rendered the page and no test pins the view's field set.
4. **The FULL repository suite was not run** — only the four pinned selections above, by blast radius.
5. **The staged binary / the FE artifact** — not built, not served, not started.
6. **`uv lock` / `uv sync`** — never run; the `uv.lock` change is the one version line, so its
   consistency with a fresh resolve is unverified by tooling.
7. **The five `--no-ff` merges** — verified by inspection (disjoint file sets, no conflict) and by
   re-running the pinned tests on the merged tree; **no test asserts the merged tree equals the module
   union**.
8. **The `whitespace-only` pointer decision** — the commission named only `""`; the whitespace-only
   extension is the lane's own and is tested, but it was not specified by the commission.

---

## 10. VERDICT

**TEST: PASS.**

Every claimed number (155 / 108 / 22 / 253 artifacts) reproduced **exactly**. The new behaviour is
**genuinely exercised** on a real service + real SQLite + real tools, not merely present. The
migration applies cleanly on a fresh DB and is **idempotent** on a second run, and the columns are
NULL-able at the database level. Both claimed pre-existing reds were **independently re-proved** on a
pristine base tree with a **byte-identical failure set**. The suite **discriminates**: two mutants
each drove it RED (24 and 6 failures) and each was reverted **byte-identically** (sha256 verified),
with a **green positive control** proving the green leg is informative.

Disclosed, not hidden: **one NAMED STANDING DEBT** (the `tools_note.md` prompt-budget breach,
pre-existing at base and **deepened** by +1,304 chars / +323 tokens) and **one NAMED RESIDUAL**
(the HTML board view projection drops both quick-ref pointers — §8).

**Not verified:** the PostgreSQL path, the live daemon, the HTML rendering, the full repository suite,
and the staged/FE artifacts — §9, itemised.

---

### Environment / provenance notes

- The tree under test was materialised with `git archive` (NO worktree, NO branch, NO write to
  `/home/nea/ensemble-src` or to the protected stage tree `/home/nea/ensemble-src-wt-stage-v0.33.19`).
- `/home/nea/ensemble-src` was on branch `maint/reattach-20261222T064816Z` (another lane's branch) with
  253 dirty paths; **nothing was committed, pushed, tagged or branched**. The only writes are the pack
  script, ONE registry row (append-only, +3 lines, 0 deletions — the file is mid-rewrite in that shared
  tree, so the append was placed strictly AFTER the current last line) and this RESULTS file.
- Both scratch trees were **deleted** after the run; the bytes were given back.
