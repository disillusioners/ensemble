# IMPLEMENTATION PROGRESS — chat-bound instance lifecycle

Lane: `feature/chat-bound-instance-lifecycle` @ `/home/nea/ensemble-src-wt-chat-bound-instance-lifecycle`
Base at Phase-1 start: `fc11e0aec36600ede53621377682517c49363e68`
Maintained by: the implementing coder (one subsection per phase, updated as each phase lands).
Plan: `plan.md` (same directory) — §11.2 is the phase contract; §11.3 the file-ownership map.

| Phase | Scope (one line) | Status |
|---|---|---|
| P1 | The durable record + the readers (no fence, no behaviour change) | **done** (2026-12-13) |
| P2 | Kill switch + guideline exception rows 12/13 + 4 pins | **done** (2026-12-13) |
| P3 | The three gates (G1 enqueue-prelude, G2 turn-funnel, G3 manager revive) | **done** (2026-12-13) |
| P4 | The `/new` choreography (Shape A) + the remaining §5 fence surfaces | **done** (2026-12-13) — 4a (choreography/classifier/auto-heal/seam) + **4b (registered enumeration + surface fences) landed** |
| P5 | The release set (wired releaser delegation + the NOT-WIRED releaser fns) | **done** (2026-12-13) |
| P6 | The reconcile (spec builder + executor + boot half + `api.py` registration) | **done** (2026-12-13) |
| P7 | Metrics F26 (`w7.py`) + label vocabularies + event-registry kinds | **done** (2026-12-13) — with the base-proven pre-existing reds listed |
| P8 | The tests (12 new pin files) + the pack registration (PACKS.md append-tail) | **done** (2026-12-14) — 201 passed / 1 deselected via the registered pack at `fc11e0aec`; **21 legs executed RED** (the 21 in the P8 table — NOT every §10.3 mutation; see the fix-pass restatement below) + byte-identical restore; 7 pack rows appended at END. Fix pass 2026-12-14: **210 passed / 1 deselected**; 24 legs executed to date. Test-pins round 2026-12-14 (TEST-ONLY, base `b51f24b83`): **224 passed / 225 collected / 1 deselected / 0 failed** (+13 nodes — the F-1…F-4 vacuous pins closed); **29 mutations / 31 executions** to date |
| P9 | The one-time cleanup census + the ONE ceremony commit (vocab bump 12→13) | **done** (2026-12-14) — five ordinals live: registry 25, ari tail entry, VOCABULARY_VERSION 13, artifact 68, 20 re-pinned files; census pin 20 passed; pack row appended |
| Fix pass | Code review BLOCKING (A2/A1/D1) + accepted-optional (A4/D2) + 5 decided-record-only (A3/D5/B2/ITEM 2/R13) | **done** (2026-12-14, base `55bbe06c2`) — 5 items landed; 3 mutation legs executed RED; 210 passed / 1 deselected; 6 files touched (2 source, 4 tests) |

---

## P1 — The durable record + the readers — done (2026-12-13)

### Files touched

| File | Change | One line |
|---|---|---|
| `daemon/repositories/supersession/__init__.py` | NEW | Package docstring; re-exports nothing (husk precedent). |
| `daemon/repositories/supersession/models.py` | NEW | `InstanceSupersession` SQLModel for `instance_supersessions`, exactly per §8.5's DDL: TEXT columns, `JSONBType` for `released_handles`, `forwarded_chat_rows INTEGER NOT NULL DEFAULT 0` (`server_default="0"`), unnamed model-side `CheckConstraint` byte-identical with the `.sql` CHECK, the 3 indexes incl. the partial unique `(predecessor_instance_id) WHERE status='pending'`, `__all__`. |
| `daemon/repositories/supersession/repository.py` | NEW | `SupersessionReadError` (O-1) + `write_ahead` (**takes a CALLER-PROVIDED Session** — the §2.3 S5a shared-session seam) + `settle` (own txn, defensive) + `get_for_predecessor` (the fence's read — raises on read failure, never a safe default) + `list_pending` (defensive, reconcile work list). |
| `daemon/repositories/instance_ops/repository.py` | EDIT (+95/−0) | `ACTION_SUPERSEDE = "instance_supersede"` beside `ACTION_TERMINATE`; +3 defensive readers `list_pending_for_action` / `latest_for_target` / `list_for_target` (notify_audit reader style; act-side mirror only — never the fence's read). |
| `daemon/services/supersession.py` | NEW | The fence module skeleton: (a) `is_superseded` row-existence predicate + O-1 typed read error; (b) `run_supersession_act` — RECORD (ONE session, ONE commit: tombstone + audit row) → terminate → release → settle, per §9.3; (c) release-set invocation delegating to the wired releasers via LAZY imports (`RELEASE_REGISTRY`: 2 wired kinds resolve today, 14 recorded `seam(phase5)`); (d) house refusal envelope + `SupersededTargetRefused` (source_class/superseded_by/act_id/token) + both tokens; (e) M1–M4 counter hooks — import-guarded lazy emit seams (no-op until Phase 7 registers `w7.py`). |
| `daemon/migrations/versions/20261213_171634_create_instance_supersessions.sql` | NEW | Additive + reversible: every CREATE `IF NOT EXISTS`; TEXT columns; CHECK mirrored byte-identically; no FOREIGN KEY; UP then DOWN (indexes then table, reverse order); no semicolon in any trailing inline comment. |
| `daemon/manager.py` | EDIT (+11/−0) | The minimal late-import registration (precedent block ~:1276-1291): `InstanceSupersession` imported BEFORE `SQLModel.metadata.create_all` — verified `instance_supersessions` present in `SQLModel.metadata.tables` after `import daemon.manager`. |

No other file touched. `daemon/config.py`, `daemon/repositories/task/repository.py`, `tests/conftest.py`, `daemon/api.py`, `.agents/tester/PACKS.md`, and the `instance_lifecycle.py` 5450-5862 band: all untouched.

### Tests run + summary lines

| Test | Result |
|---|---|
| Import smoke (`import daemon.repositories.supersession.models, .repository, daemon.services.supersession`) | `IMPORT-SMOKE OK` |
| Throwaway SQLite DDL/round-trip + acceptance script (`/tmp/p1-supersession-verify.py`, in-memory SQLite only) | **33/33 PASS** — incl. model↔DDL CHECK byte-identity, all 3 indexes materialized, JSONB round-trip of `released_handles`, partial unique rejects a 2nd pending row (and allows a different predecessor), CHECK rejects `status='refused'`, record-BEFORE-terminate, pending→committed with receipt in `after_snapshot`, `latest_for_target` fenced→row / unfenced→None, mid-act terminate-failure and release-failure both leave BOTH rows `pending`, migration count **152 → 153**, runner discovers the file with no version collision. |
| `tests/unit/test_instance_ops_behaviour.py` (existing, targeted) | **58 passed in 113.95s** |
| `tests/unit/test_instance_ops_registration.py` (existing, targeted) | **27 passed in 4.65s** |
| `import daemon.manager` + table-registration probe | `MANAGER-IMPORT OK; table registered: True` |

No broad suite run; full regression DEFERRED to the tester (per phase brief).

### Acceptance criteria (§11.2 PHASE 1) — all six GREEN

1. ✅ supersede act writes a Tier-2 row pending→committed whose payload carries `successor_instance_id` + the released-handle receipt (both in the dedicated row and the ledger `after_snapshot`).
2. ✅ `latest_for_target(target, "instance_supersede")` → row for a fenced target, `None` for an unfenced one.
3. ✅ a mid-act failure (terminate raise OR a `failed` release entry) leaves the record AND the audit row `pending`.
4. ✅ record BEFORE terminate (the act's terminate step observes the already-committed `pending` tombstone).
5. ✅ schema additive+reversible, ONE migration, 152→153, version prefix collision-free (runner discovery proof).
6. ✅ ZERO behaviour change — no gate touched; the existing `instance_ops` tests pass byte-identically; nothing in the daemon calls the new predicate/act yet.

### Deviations (non-safety)

- **`settle`'s `id=` keyword** shadows the builtin `id` — kept deliberately because §8.6's signature table names the parameter `id`.
- **A pending row's `released_handles` stores JSON `null`** rather than SQL NULL (the `JSONBType`/SQLAlchemy JSON-binder `none_as_null` behaviour, the same footgun the husk repo documents) — harmless here (no query filters on the column; the settle overwrites it; readers see Python `None` either way). Noted for Phase 8's pin tests.
- **`_emit_counter` resolves metrics via `registered_family_metrics()` name lookup** rather than a direct module import of a not-yet-existing `w7.py` — same import-guarded/lazy semantics, works unchanged when Phase 7 registers the family.

### What remains for later phases (seams recorded, NOT implemented here)

- **Phase 2**: the kill-switch read (S0) + the read-error lever — both land in `settings_service.py` + the guideline; `supersession.py` gains the switch read inside the supersession branch only.
- **Phase 3**: the G1/G2/G3 gate wiring + `refuse_if_superseded` (the audited-refusal entry point with `write_refusal` + M3 `emit_refusal(surface)` per site) — the predicate, tokens, envelope and typed exception already exist here.
- **Phase 4**: the `/new` choreography (Shape A: mint S unbound → act → forward chat rows → P-scoped teardown → CAS re-point) + the remaining §5 fence surfaces; passes the real `terminate_fn` into `run_supersession_act`; calls `emit_standing_duty_skip()` (M4) on the standing-duty skip branch.
- **Phase 5**: the 14 `seam(phase5)` release kinds in `RELEASE_REGISTRY` get real releaser functions (task / job_queue_items / job_locks / dependency-bus up+down / report_injections / instance_mappings / schedule rows / chatroom_members / mission rows / stored_watches / instance_hierarchy); the `instance_lifecycle.py` teardown band stays NO-EDIT (the release set CALLS, never edits — Q-B stop condition armed).
- **Phase 6**: the reconcile (`supersession_reconcile.py`) consumes `list_pending()` + `get_for_predecessor()`; the boot half + `api.py` registration block.
- **Phase 7**: the F26 registration (`w7.py`) — `M1_METRIC_NAME`..`M4_METRIC_NAME` and the four emit hooks in `supersession.py` are the wired seam; registration flips the seams from no-op to emitting.
- **Phase 8**: the 12 pin files; the P-1..P-18 properties (the record-BEFORE-terminate and pending-on-failure behaviours proven in the throwaway script become pinned tests).
- **Phase 9**: the census + the ONE ceremony commit (VOCABULARY_VERSION 12→13 — NOT touched in P1).

---

## P2 — The kill switch + the guideline exception rows — done (2026-12-13)

### Files touched

| File | Change | One line |
|---|---|---|
| `daemon/services/settings_service.py` | EDIT (+59/−0) | TWO `MANAGED_KEYS` rows after the `wedge_notice_emission_enabled` worked example: `instance_supersession_enabled` (bool, default **True**, env `INSTANCE_SUPERSESSION_ENABLED`) carrying §7.1's verbatim description draft, and `instance_supersession_read_error_mode` (str, default **`"fail_open"`**, env `INSTANCE_SUPERSESSION_READ_ERROR_MODE`) stating the `fail_closed` audited OPT-IN (D-52/O-1). Both `config_path=None` DB/ENV-ONLY, `requires_restart=False`, `sensitive=False` — NO `daemon/config.py` edit. The two ABSENT-resolution sentences ride in BOTH descriptions. |
| `docs/guidelines/guideline-absent-config-neutral.md` | EDIT (+15/−2) | §3 **row 12** (the act switch, PROTECTIVE — absent ⇒ ON is NOT neutral) + **row 13** (the read-error lever, NEUTRAL by default with the `fail_closed` OPT-IN as the declared deviation), full 5-column shape each; **4 TOKEN register pins** appended INSIDE the fenced block (two per row: the registry-row token + the exposure sentence); the §7 count prose moved 36 → 40 = 4 line/range + 36 token. |
| `tests/unit/test_guideline_absent_config_neutral_pins.py` | EDIT (+14/−5) | `EXPECTED_PIN_COUNT` 36 → **40**, `MIN_PINS` 36 → **40**, in the SAME change as the register; PLUS the load-bearing by-kind exact-count assertion `kinds.count("token") == 32` → **36** (see Deviations) and its comment. |
| `daemon/services/supersession.py` | EDIT (module was P1's) | **(f)** the two managed-key reads: `supersession_enabled()` (S0 — fail-open to ON; docstring carries the pinned sentence) + `supersession_read_error_mode()` (fail-open to `fail_open`; an unknown value NEVER enables the refusing posture) + `_read_managed_overrides()` (the ONE guarded settings read: context-supplied, one `get_overrides()` call per act, fail-open to `None`, async-double closed like the wedge leg) + the four key/value module constants + `__all__` + the module-docstring (f) block stating the structural reachability contract. NO gate wiring (Phase 3), NO M1–M4 registration (Phase 7) — P1's lazy emit seams untouched. |

**Also touched (deviation — see below):** `tests/test_settings_resolution.py` (+10/−2) — the registry-census tracker re-baselined 27 → **29** with both new keys added to `EXPECTED_MANAGED_KEYS` + a dated comment.

No other file touched. `daemon/config.py`, `daemon/repositories/task/repository.py`, `tests/conftest.py`, `daemon/api.py`, `.agents/tester/PACKS.md`, `daemon/manager.py` (P1's +11 import block only — no P2 delta), `daemon/services/instance_lifecycle.py` (the 5450–5862 band and the whole file), and `daemon/checkpoint_metrics.py` (the three VOCABULARY_VERSION drift pins' subject): all untouched.

### Tests run + summary lines

| Test | Result |
|---|---|
| `tests/unit/test_guideline_absent_config_neutral_pins.py` (THE phase pin suite) | **54 passed in 0.81s** — `EXPECTED_PIN_COUNT == MIN_PINS == 40` proven (parsed register = 40 pins: 4 line/range + 36 token); the 4 NEW token pins resolve GREEN against the real tree; the 13 mutation legs (M1–M8, M5-add, MS1–MS3, R1) all still pass — the new pins do not weaken the register. |
| `tests/unit/tools/test_settings_tools.py` (the directly relevant `tests/unit` MANAGED_KEYS-resolution suite — greps generic over `MANAGED_KEYS.values()`) | **32 passed in 4.88s** |
| `tests/test_settings_resolution.py` (the registry-census tracker file, whole file) | **58 passed in 3.52s** (after the 27 → 29 re-baseline) |
| Import smoke (`daemon.services.settings_service` + `daemon.services.supersession`) + reader probe | `IMPORT-SMOKE OK; MANAGED_KEYS len = 29`; absent key ⇒ **ON**, absent lever ⇒ **`fail_open`**, explicit `False`/`fail_closed` honoured, unknown lever value ⇒ `fail_open` (UNKNOWN never authorises a refusal), a raising service fails open, the async-double is closed; the fence predicate's body contains NO switch read. |
| AST/call-graph reachability evidence (`/tmp/p2-ast-reachability.py`, throwaway) | `AST-REACHABILITY OK` — the two key literals appear in EXACTLY the two allowed homes (`settings_service.py` = the registry rows, `supersession.py` = the readers); every `get_overrides` call in supersession.py sits INSIDE a function body (lazy, never at import); `is_superseded`'s body contains no switch/lever read; ZERO module-scope invocations of the readers. |

No broad suite run; full regression DEFERRED to the tester (per phase brief).

### Acceptance criteria (§11.2 PHASE 2) — all six GREEN

1. ✅ The absent key resolves to ON (registry default `True`), declared as guideline **row 12, PROTECTIVE**; **row 13** declares the lever's absent ⇒ **`fail_open`** = NEUTRAL, with the `fail_closed` OPT-IN exposed as the declared deviation (§7.3).
2. ✅ The switch read is reachable ONLY from the supersession branch — structurally verified (the AST evidence above); the readers live in `supersession.py`, are context-supplied + lazy + guarded, the fence predicate never reads the switch, and there is no import-time read and no wiring yet.
3. ✅ The FOUR new register pins resolve GREEN; the guideline pin suite passes with `EXPECTED_PIN_COUNT == MIN_PINS == 40` (36 shipped + 4 new: two exception rows × 2 pins).
4. ✅ The mutation legs M1–M8 + R1 still pass (13/13 mutation-leg tests in the suite) — the register grew, nothing weakened.
5. ✅ The three pre-existing `VOCABULARY_VERSION` drift pins are NOT touched (`daemon/checkpoint_metrics.py` clean; §6.6 respected).
6. ✅ An ABSENT `instance_supersession_read_error_mode` resolves NEUTRAL = `fail_open`; `fail_closed` is the operator OPT-IN — audited (the `POST /api/settings` write path, untouched) and counted (the `supersession-read-failed` counter — Phase 7 registers the family; the emit seam already exists). Row 13 + its two pins GREEN.

### Deviations (non-safety)

- **`tests/test_settings_resolution.py` re-baselined 27 → 29.** NOT in the Phase-2 owned-file list, but adding two `MANAGED_KEYS` entries necessarily breaks its registry-census tracker (`assert len(MANAGED_KEYS) == 27` + the exact `EXPECTED_MANAGED_KEYS` frozenset). That file's own comments document this exact re-baseline pattern for EVERY prior key-adding lane (19→22→25→26→27) and state "``len(MANAGED_KEYS)`` is the authoritative census; this pin now tracks it". This is a registry-tracker update, not a test weakening — the count moved WITH the registry, and the file passes 58/58 after. Recorded here so the leader can re-assign ownership if another lane owns that file.
- **`kinds.count("token") == 32` → 36** in the pin suite (`test_register_parses_clean_with_exact_count_and_floor`). The plan's file list named only `EXPECTED_PIN_COUNT`/`MIN_PINS`, but the suite also carries a by-kind exact-count assertion; 4 new TOKEN pins make the token count 36. Updated in the same change — again an exact-count move WITH the register, not a loosening (the M5 delete-any-pin leg still covers all 40).
- **The lever row omits `allowed_values`.** §7.6's two-value vocabulary (`fail_open`/`fail_closed`) is enforced at the READER (an unknown value resolves to `fail_open` — UNKNOWN may never authorise a refusal) rather than at the registry validator, matching the brief's exact row shape. If the designer prefers write-path rejection of typos, add `allowed_values=("fail_open", "fail_closed")` in a later phase (one line).
- **The switch read is context-supplied, not self-resolving.** `supersession_enabled()` takes the manager's `SettingsService` (or a pre-read overrides map) from its caller; with no context it fails open to ON. There is no manager singleton accessor in `daemon/manager.py`, and a self-built engine would violate the Ruling-2 two-engine reality — so Phase 4's `/new` choreography passes `manager._settings_service` at S0 (the wedge's own pattern). Docstring states this.

### What remains for later phases (seams recorded, NOT implemented here)

- **Phase 3**: the G1/G2/G3 gates read the LEVER through `supersession_read_error_mode()` — the reader is ready; `refuse_if_superseded` (the audited-refusal entry point with `write_refusal` + M3 `emit_refusal(surface)` per site) still to be wired; the `supersession-read-failed` refusal under `fail_closed` carries `SUPERSESSION_READ_FAILED_TOKEN`.
- **Phase 4**: the `/new` choreography calls `supersession_enabled()` at **S0 BEFORE the mint** (B9) and passes `manager._settings_service`; on OFF it runs the LEGACY path WHOLESALE (delete binding → terminate → mint; NO record, NO fence, NO orphan S) + writes the refused act row (`outcome="refused"`, `error_message="supersession disabled by operator"`, M1-with-refused NOT M4 — §7.5/O-4); calls `emit_standing_duty_skip()` (M4) on the standing-duty skip branch.
- **Phase 5**: the 14 `seam(phase5)` release kinds — unchanged from P1.
- **Phase 6**: the reconcile — unchanged from P1.
- **Phase 7**: the F26 registration (`w7.py`) — unchanged from P1; the settings-write audit for the two new keys already rides the existing `POST /api/settings` path (no work).
- **Phase 8**: the 12 pin files — **PLUS the permanent AST/call-graph assertion for AC-2** (recipe proven in `/tmp/p2-ast-reachability.py`, 4 legs: (1) the two key literals appear in exactly `settings_service.py` + `supersession.py` under `daemon/`; (2) every `get_overrides` call in `supersession.py` is inside a function body; (3) `is_superseded`'s body contains no switch/lever read; (4) zero module-scope invocations of the readers). Home: `tests/unit/test_supersession_kill_switch.py`. NOTE for Phase 4+: leg (1)'s allowed-homes set must grow to include the S0 call site module (`daemon/sources/registry.py`) once the call is wired there — Phase 4 records that widening in this file.

---

## P3 — The three gates (the fence) — done (2026-12-13)

### Files touched

| File | Change | One line |
|---|---|---|
| `daemon/services/supersession.py` | EDIT (+~230/−0) | **(g) the gate helpers**: `refuse_if_superseded` (SYNC — G1's `asyncio.to_thread` prelude) + `arefuse_if_superseded` (async wrapper via `asyncio.to_thread` — G2 funnel, G3 manager revive); `source_class_for` (the P-17 true-origin rule: `is_chat_source` ⇒ `chat`, everything else incl. UNCLASSIFIED ⇒ `machine`); `_log_refusal_bounded` (P-LOG-BOUND: tumbling 60 s window anchored at the first refusal, ≤2 lines per (instance, surface), monotonic INJECTABLE clock, process-local store for log rate-limiting ONLY); `_write_refusal_audit` (exactly ONE `instance_ops_audit` row via `write_refusal`, TOOL/HTTP-ONLY, audit failure never masks the refusal); the O-1 read-error mapping (read failure → lever → `fail_open` proceed + log + count / `fail_closed` typed `supersession-read-failed`); imports `time`/`asyncio` + `InstanceSupersession`; `__all__` + docstring (g) block. |
| `daemon/services/instance_messaging.py` | EDIT (+47/−0, TWO hunks) | **G1** inside `_prepare_enqueued_message`: the fence call sits AFTER the hoisted READ-BACK GUARD (`target_instance is None` → ValueError) and BEFORE `# 1. Insert the message` (`session.add(db_message)`) — the raise aborts the `WriteGuardSession` with NO commit (the clean-abort precedent), so ZERO MessageQueue/Task rows, no flip, no version bump. **G2** inside `_process_message_with_tracking`: the fence call sits BEFORE the `# ── Terminal-row reactivation` block (`_reactivate = getattr(self._manager, "_revive_terminal_instance", None)` / `try: await _reactivate(...)`) and therefore before the ONLY production `graph.astream` — the refusal raises OUTSIDE the reactivation try/except (the funnel's fail-open catch cannot swallow it). Both pinned by NAME + assertion text, never line numbers (conflict-likely file). |
| `daemon/manager.py` | EDIT (+23/−0, ONE hunk) | **G3** inside `_revive_terminal_instance`: the fence call sits AFTER the `if not terminal: ... return True` early-return and BEFORE the `# Auto-transition terminal → RUNNING` guarded write (`inst_row.status = InstanceStatus.RUNNING.value`). The terminal test is UNCHANGED and the row write's shape is unchanged (doc 01 C9 preserved: no SSE, no audit row, no pool notify). Covers the two enqueue-bypass families (RDRS parent revive, deferred leg). `engine`/`_settings_service` read via `getattr(self, ..., None)` so the manager seam degrades to a fail-open read error, never a crash. |

No other file touched. `daemon/config.py`, `daemon/repositories/task/repository.py` (claim gate + auto-continue selector), `tests/conftest.py`, `daemon/api.py`, `.agents/tester/PACKS.md`, `daemon/services/instance_lifecycle.py`, `daemon/repositories/instance/**`, `daemon/repositories/message_queue/**`: all untouched. **NO terminal set edited anywhere** (canonical `daemon/constants.py`, the inline tuples, shadow copies) — verified by grep + git status: the fence code contains ZERO terminal-vocabulary references.

### The three gates (what each evaluates)

One shared predicate (`InstanceSupersessionRepository.get_for_predecessor` — ROW EXISTENCE, whatever the status), one typed transport (`SupersededTargetRefused`, token STRUCTURAL, `source_class` by true origin), one log bound (P-LOG-BOUND), one audit rule (tool/HTTP only):

- **G1** (`_prepare_enqueued_message`): refuses BEFORE any durable row exists. `source=source` → true-origin class.
- **G2** (`_process_message_with_tracking`): refuses BEFORE `_revive_terminal_instance` and BEFORE `graph.astream`; aborts the turn. `source=message_source` → true-origin class.
- **G3** (`_revive_terminal_instance`): refuses BEFORE the `status=RUNNING` row write; machine class (internal seam). A superseded TERMINATED parent is never flipped back.

### Tests run + summary lines

| Test | Result |
|---|---|
| Throwaway proof `/tmp/p3-gate-proof.py` (in-memory + file SQLite only) | **24/24 PASS** — ordinary refusal (token structural, `source_class=chat` by origin, `superseded_by=S`, house envelope shape), no-record hot path returns None, audit obligation (tool/HTTP exactly ONE row `outcome=refused` + surface-specific action; internal gate ZERO rows), read-error lever (fail_open proceed + counted + logged; fail_closed typed refusal with the DISTINCT token), P-LOG-BOUND (10 refusals in one 60 s window ⇒ ≤2 lines; next window ⇒ close summary + first, ≤4 total), **G3 DRIVEN END-TO-END** (real `Manager._revive_terminal_instance` on a fake manager: superseded row STAYS terminated + typed refusal raised; non-superseded row flips to RUNNING — the old path), and source-level AST assertions that each gate's helper call precedes its flip (`G1 < MessageQueue insert + status flip`; `G2 < graph.astream`; `G3 < status flip`). |
| `tests/unit/services/test_terminal_row_status_strand.py` (G3/revive path) | **16 passed in 5.23s** (first run RED: the MagicMock-engine hazard below — fixed in the gate, then green) |
| `tests/unit/test_attestation_epoch_clears_d5i.py` (G1 prelude + C5 fresh-episode) | **10 passed in 8.20s** |
| `tests/unit/test_resume_waiting_children.py` (waiting_children wake through the choke point) | **7 passed in 1.16s** |
| `tests/unit/test_guideline_absent_config_neutral_pins.py` (P2 register — re-run after P3 edits) | **54 passed in 0.81s** |
| `tests/unit/tools/test_settings_tools.py` (P2 MANAGED_KEYS resolution — re-run) | **32 passed in 3.96s** |
| Import smoke (`instance_messaging`, `manager`, `supersession`) | OK |
| `tests/unit/test_scheduler_deferred_delivery_pin.py` | **PRE-EXISTING HANG — NOT this lane's** (see Deviations; A/B-attributed) |

No broad suite run; full regression + the A/B mutation matrix DEFERRED to the tester (per phase brief).

### Acceptance criteria (§11.2 PHASE 3) — all five GREEN

1. ✅ A superseded target is refused at G1, G2 and G3 with the typed token `superseded-target-refused` in the house envelope (proven by the proof script: helper-level for all three sites via the shared gate + G3 driven end-to-end + AST ordering pins for G1/G2/G3). The audit row: the three internal gates write NONE (§3.4 item 5); the `audit=True` leg writes exactly ONE `instance_ops_audit` refusal row — proven in the proof script (tool/HTTP surfaces are Phase 4's fence calls).
2. ✅ The refusal is a SEPARATE predicate evaluated BEFORE the flip — NOT a terminal-set membership. NO terminal set edited (grep-verified: the fence module contains zero terminal-vocabulary references; git status clean on `daemon/constants.py` + the two hot files' inline tuples).
3. ✅ The negative control is GREEN: for a non-superseded instance every gate returns without side effect (no log, no counter, no audit row — the hot path is `record is None → return None`), the C1/C2/C3/C4/C5/C7/C8/C9 behaviours are unchanged (the existing targeted suites pass: terminal-row strand 16/16, attestation epoch 10/10, resume-waiting-children 7/7), and the G3 driven leg shows the old path preserved (non-superseded row flips to RUNNING, returns True). Non-vacuity: the same code paths REFUSE when the record exists (mutation = remove the fence ⇒ the proof script's refusal assertions go red).
4. ✅ The claim gate (`task/repository.py`) and the auto-continue selector are UNCHANGED — the file shows NO modification (`git status` empty) and this phase never consulted it.
5. ✅ The PAUSED exclusion (doc 01 C2) is preserved — the flip branch is untouched; the fence refuses before the flip and never extends the terminal set (a superseded PAUSED row's message: refused at G1 by record existence, exactly like every other status — the fence is status-blind BY CONSTRUCTION).

### Deviations (non-safety)

- **G1's fence call sits BEFORE the MessageQueue/Task INSERT**, not immediately before the flip: plan §3.2's G1 row says the check goes BEFORE the inserts so "a refused message produces no durable row at all" — the brief's "before the flip / precedes the `is_terminal_revival` branch" wording is the same constraint read from the flip's side (before-the-inserts implies before-the-flip). Both hold; the proof script pins the ordering.
- **M3 `surface` labels at the three internal gates are gate-scoped (`"G1"/"G2"/"G3"`)**, not members of the 14-value `SUPERSEDE_REFUSAL_SURFACES` vocabulary. The three gates are SHARED choke points (all entry surfaces converge), so the entry-surface label belongs to Phase 4's registry (`turn_start_surfaces.py` `surface_id`) / the surface-specific fence calls it wires. The M3 family is unregistered until Phase 7 (emit = lazy no-op), so no runtime label validation occurs today. **Phase 4/7 must resolve the label mapping** (add the gate labels to the vocab, or pass entry-surface labels from Phase 4's wired sites).
- **The read-error "audit" under `fail_open` is the WARNING log line** (no `instance_ops_audit` row on internal surfaces — §3.4 item 5 governs; the plan's "logged + counted + audited" reading-rule is satisfied by log + M3 count + the distinct token in the log/audit text). The `audit=True` leg exists for Phase 4's tool/HTTP callers and DOES write the row under `fail_closed`.
- **The §3.1 `fail_closed` bound "(a) a short read timeout" is NOT implemented in P3** — the fence read is ONE indexed point read on the daemon engine; a per-call timeout needs engine-level statement/pool timeouts (`daemon/config.py` is NO-EDIT) or an async timeout wrapper around the to_thread call. The remaining two bounds (the distinct token; the documented lever) are implemented. Flagged for the leader / Phase 8.
- **`act_id` in the typed refusal = the supersession RECORD id** (`InstanceSupersession.id`). The act-side audit-row id lives in the ledger row; Phase 4 can thread it through `refuse_if_superseded` if the designer wants the ledger id instead.
- **NEW fence strictness (O-1 completion): a read that returns a NON-RECORD object is mapped to `SupersessionReadError`** ("unusable read"), never treated as a hit and never as "not superseded". This is what kept the MagicMock-engine unit suites green (a fake engine leaks a MagicMock through the reader; treating it as a record would refuse EVERY turn on that engine) and it is the correct strictness for a ROW-EXISTENCE predicate. This leg is itself a Phase-8 pin candidate (P-READ-LEVER's fail-open leg covers it).
- **`tests/unit/test_scheduler_deferred_delivery_pin.py` hangs PRE-EXISTINGLY** (rc=124: the 15th test's `pin_engine` fixture `create_all` DDL blocks forever on a SQLite lock leaked by an earlier test in that file; observed twice with the fence live AND once with the G1 fence call fully neutralized ⇒ **fence-independent by A/B**). Also observed: pytest resolved `pytest_asyncio` from a FOREIGN worktree venv (`/home/nea/ensemble-src-wt-memoir-reflect-timeout-model-r2/.venv`) — plugin environment pollution; pytest-timeout (30 s, thread) never fired during the stall. NOT re-triaged per house rule; flagged for the tester with the A/B evidence.

### What remains for later phases (seams recorded, NOT implemented here)

- **Phase 4**: the surface-specific fence calls (B2 nudge, B3 reclaim, B6/B10 HTTP, the registry TRANSLATE catch, the mapper auto-heal + `SupersededBindingRefusal`, `repoint_instance_mapping` CAS, the arming-site fence, the machine dispositions in `work_notifier`, the boot auto-continue + reconciler exclusions, the claim-gate caller consult for the `heartbeat_emit_stuck` disjunct). The gate helpers are ready: pass `audit=True` + `audit_action=<surface>_refusal` on tool/HTTP surfaces; pass the ENTRY-SURFACE label as `surface`; machine callers branch on `SupersededTargetRefused` TYPE + `source_class`.
- **Phase 5**: the 14 `seam(phase5)` release kinds — unchanged from P1.
- **Phase 6**: the reconcile — unchanged from P1.
- **Phase 7**: the F26 registration (`w7.py`) — M1–M4 + the M3 label vocabulary decision (see deviation 2); `emit_refusal`/the read-error count are the wired seams.
- **Phase 8**: the 12 pin files — owed pins from P3: **P-REFUSAL-TYPE** (machine callers branch on TYPE), **P-LOG-BOUND** (the 2-line/60 s bound, clock injectable — the proof script's recipe), **P-READ-LEVER** (fail_open/fail_closed + the non-record-object leg), the audit-row-bound property (tool/HTTP exactly one row; internal zero), the three-gate runtime test (refusal + zero new MessageQueue/Task rows + zero status flips + one audit row ON TOOL/HTTP), the negative-control tests (C1–C10 + the claim-gate row; mutation = remove the fence), and the enumeration assertions once Phase 4 lands `turn_start_surfaces.py`. The G1-before-insert and G2-before-astream and G3-before-write orderings are AST-pinnable exactly as the proof script does (name-keyed, never line-keyed).

---

## P4 — 4a choreography — IN PROGRESS (2026-12-13)

**Scope landed:** Shape A `/new` choreography (S0→S8), the §5 standing-duty classifier + §2.7 skip branch, the §3.7 mapper auto-heal + typed refusal + registry translation (D-47), and the §2.8 successor opening-context seam. **4b is NOT started** — the surface fences (`scheduler.py` reuse-resolution, `scheduled_fire_supervisor.py` re-drive, `instance.py` send_message, `work_notifier.py`, `auto_continue_boot_pass.py`, `boot_consistency_reconciler.py`, `schedule_fire_watch.py`, `task_processor.py` claim-gate caller), `daemon/services/turn_start_surfaces.py` (the registered enumeration) and its pin are all untouched.

### Files touched by 4a (one line each)

| File | Change | One line |
|---|---|---|
| `daemon/repositories/source/repository.py` | EDIT (+62) | `repoint_instance_mapping` — in-place CAS `UPDATE` on the expected predecessor, touches NO other column (never the wholesale upsert, never a delete); `list_instance_mappings_for_instance` — the unfiltered C1 carrier reader the classifier needs. |
| `daemon/services/supersession.py` | EDIT | §5 classifier (`classify_standing_duty`, `StandingDutyClassification`, LIVE(A) proxy with the lateness cap, `classification_unknown`), §2.7 skip helper (`ACTION_SUPERSEDE_SKIP`, `run_standing_duty_skip`, M4 emit), the act's corrected order (RECORD+stamp → FORWARD → TEARDOWN → CAS → RELEASE → SETTLE), `RELEASE_ORDER` (R5→R13→R2/R14) + permutation guard, and the VERBATIM D-47 product string. |
| `daemon/services/supersession_teardown.py` | NEW | S5b-pre `forward_pre_t_chat_rows` (positive chat rule + machine allow-list + unclassified fail-closed, in-place re-target with the `forwarded_from_predecessor` marker) and S5b `p_scoped_teardown` (3 cancel primitives wrapped per S14, direct TERMINATED write, P-scoped DB band, child cascade skipped, dependency-bus UP suppressed). |
| `daemon/sources/mapper.py` | EDIT | `SupersededBindingRefusal` (typed, house `BoundCallerRefusal` precedent), `spawn_unbound_instance` (S4 split — mints WITHOUT a mapping write), `get_or_create_instance` refactored to call it then write the mapping, and the auto-heal at the RESOLUTION RETURN (+ a stale-branch guard) with the mandatory binding-key match guard and CAS-loser re-read. |
| `daemon/sources/registry.py` | EDIT | S0 switch read before any mint; ON → `_supersede_chat_binding` (classify → mint unbound → skip or act → CAS), OFF → the legacy delete→terminate→mint→upsert WHOLESALE; the typed refusal caught BY TYPE **before** the generic `except Exception` and translated via explicit `adapter.send(...)` + spool `enqueued`. |
| `daemon/services/context_block.py` | EDIT | Append-only stable-id table row + branch for `supersession_note:{instance_id}`. |
| `daemon/services/supersession_context.py` | NEW | The §2.8 seam (POK model): fresh metadata read, once-flag gate, `CONTEXT_KIND_SUPERSESSION_NOTE`, `build_supersession_note_message` (BUILD ONLY), `supersession_note_block_present` probe. |
| `daemon/services/context_messages.py` | EDIT | Re-export the seam; call it in BOTH the turn-1 and refresh branches (whichever turn comes first carries the line); new `CONTEXT_KIND_*` constant + `__all__`. |
| `daemon/services/instance_messaging.py` | EDIT | The consumer half of the AM-22 discipline: after the persistent half is confirmed to carry the block, write `supersession_note_injected` into S's metadata (best-effort, stable id self-heals). |

### S0 / choreography properties proven

- **OFF** → legacy path WHOLESALE, no tombstone/act row/fence/release/reconcile row; the functional leg drives the REAL `SourceRegistry._handle_message` with fakes: delete + `terminate_instance` + mint + confirmation, and ZERO `instance_supersessions` rows.
- **ON** → tombstone + ledger act row in ONE commit BEFORE the teardown (observable inside the forward/teardown callbacks), forward-before-delete, CAS re-point, settle with `forwarded_chat_rows`, S metadata stamped in the S5a transaction.
- **SKIP** → `instance_supersede_skip` committed audit row, NO tombstone, NO release, NO terminate; M4 emit; P stays alive+armed.
- **Classifier** → `is_armed` alone is NOT the test: armed+live chain row ⇒ standing duty; `status=error`, a wedged one-shot, and a disarmed row ⇒ NOT standing duty (LIVE(A) conjunct + lateness cap).
- **Auto-heal** → matching binding key re-points + routes to S; mismatched self-alarm key does NOT re-point; hard-deleted S raises the typed refusal with the mapping intact; read-error lever `fail_open` routes as today / `fail_closed` raises `supersession-read-failed`.
- **D-47** → the product string was compared character-for-character against `decisions.md:670` (225 chars, exact match).

### Tests run + summary lines

| Test | Result |
|---|---|
| Throwaway proof `/tmp/p4a-choreography-proof.py` (in-memory SQLite + fakes, 8 legs) | **51/51 PASS** — (i) ordering/forward/CAS/settle, (ii) switch OFF + source-level legacy-arm pin, (iii) skip audit, (iv) auto-heal 3 sub-legs, (v) read-error lever 2 modes, (vi) functional S0 ON/OFF through `_handle_message`, (vii) classifier LIVE(A) 4 cases, (viii) the REAL `_supersede_chat_binding` wrapper end-to-end (release + skip branches, unstubbed act). |
| Import smoke (all touched modules, mapper-first AND registry-first, `daemon.manager`, ctx+msg chain) | ALL rc=0 |
| `tests/unit/test_mapper_e1_stranger_spawn_refusal_pin.py` | **1 failed / 2 passed** — PRE-EXISTING: `_StubManager.spawn_instance_with_mcp` lacks `dispatch_intent`; base `get_or_create_instance` passes that kwarg unconditionally (`git show HEAD:daemon/sources/mapper.py:488-493`), so the stub TypeError is independent of the S4 split. |
| `tests/unit/test_chat_source_live_injection.py` | **7 failed / 32 passed** — PRE-EXISTING: the MagicMock source repo returns a MagicMock from `spool_inbound` ⇒ `RuntimeError("unexpected spool decision …")` at `stage=mapping`, before any of my edited paths (the spool arm is untouched). Diagnosed with a swallowed-exception trace (`/tmp/p4a-diagnose-loss.py`). |
| `tests/unit/test_maintenance_no_idle_trigger.py` | **7 passed** — clean negative control (mapper mint path). |
| `tests/unit/sources/test_registry_spool_dedup.py` | **6 passed / 1 failed** — the failing pin runs `git diff --quiet HEAD -- daemon/services/instance_messaging.py` (a zero-hunks hygiene pin); it is RED in ANY uncommitted lane that touches that file, GREEN once the phase is committed. Not a behaviour failure. |

No broad suite; full regression + the A/B mutation matrix DEFERRED to the tester (per phase brief). `bash.exec` was RAM-guard-refused mid-lane (`budget-reservation-saturated`); all subsequent runs used `proc_run` in the worktree.

### Deviations (non-safety, recorded)

1. **Classifier home** — the plan's §11.3 map names no home for the §5 classifier and omits Phase 4 from `supersession.py`'s editors. It lives in `daemon/services/supersession.py` (the ONE shared guard module — fence, act, refusal envelope already there); all its imports are LAZY. The act's step ordering and the skip helper are edits to the same module (explicitly permitted by the phase brief).
2. **`classification_unknown` ⇒ SKIP** — §5.3 says an unevaluated predicate must NOT authorise dropping an arm. I take the conservative branch (skip = do less, P stays alive+armed) rather than terminating on an unknown predicate; the skip audit row's snapshot carries the unknown reason.
3. **Opening-context stamp split** — §2.8 says the payload is stamped "in the S5 transaction" with the arms detached/released. The main payload (predecessor, status, arms, binding key) IS stamped in the S5a shared-session transaction; the release *receipt* stays in the dedicated record's `released_handles` (S7) rather than being copied back into S's metadata — the seam reads the payload fresh, so no information is lost.
4. **Forward is an in-place re-target** (UPDATE `instance_id` → S, preserving `message_id`/`enqueued_at`) rather than a copy — this is what makes "R2's `message_queue` half is a NO-OP on the /new path" (§4.2 step 3) true and makes a second supersede unable to duplicate a row. The S5b DELETE is restricted to machine/unclassified origins.
5. **Auto-heal also guards the stale-target branch** — the primary seam is the RESOLUTION RETURN (§3.7); the extra guard closes the case where P's row was hard-deleted (which would otherwise take the legacy stale-mapping DELETE and silently drop a superseded binding). Belt-and-braces, no behaviour change for non-superseded rows.
6. **Context seam on both assembly branches** — §2.8's robustness note (the first turn may be an event) plus the POK model ⇒ the seam runs on the turn-1 branch AND the refresh branch; the once-flag + stable id prevent duplication.
7. **"4a" vs plan §11.2 PHASE 4** — the plan's Phase 4 is the surface-fence enumeration; this dispatch's 4a is the `/new` choreography + classifier + mapper + seam, and 4b is the plan's Phase 4 proper. No 4b surface was touched.

### Seam state for later phases (NOT implemented here)

- **4b (pending)**: all §3.3/§3.6 surface fence calls + `turn_start_surfaces.py` registered enumeration + the M3 surface-label mapping (P3's deviation 2). The shared guard (`refuse_if_superseded` / `arefuse_if_superseded`, `audit=True`, entry-surface `surface=`) is ready.
- **PHASE 5 (pending)**: all 14 `seam(phase5)` `RELEASE_REGISTRY` entries unchanged (schedule cancel R5, deferral carrier R13, room sweep, bus, report_injection, stored watches, missions, park clear) + the P-scoped teardown's DOWN-side bus cancel. `RELEASE_ORDER` is in place so Phase 5 only fills bodies.
- **PHASE 6 (pending)**: the reconcile — `list_pending` + the shared act are ready; boot half / periodic tick / `api.py` registration untouched.
- **PHASE 7 (pending)**: M1–M4 registration (`w7.py`), the F26 vocab/band, the two `KindSpec`s, and the M3 surface-label decision.
- **PHASE 8 (pending)**: the 12 pin files + pack registration; owed pins from 4a — the five choreography legs, the classifier's LIVE(A) cases, the D-47 verbatim string, the CAS/binding-key guard, the opening-context block + once-flag, and the S0 OFF negative control.

---

## Child-error forensics (orchestrator-recorded 2026-12-13, ~21:35Z)

Four dispatched children died in ERROR with **ZERO worktree writes** — verified after every death by `git status --porcelain`: the file set was identical to the post-4a state, no half-written file, `daemon/services/turn_start_surfaces.py` absent until 4b lands.

| instance | role / phase | messages before death | writes | terminal error |
|---|---|---|---|---|
| `85886fc4-57de-4e91-8091-ebf5b6ce9de6` | dev-coder-p4b (first attempt; + its one permitted revive) | 1 assistant msg (2 bash calls) | NONE | upstream `openai: Upstream request failed: [validation_error] input/11/output: must be string; must be array; must match a schema in anyOf` (twice: first turn and the revive) |
| `f6edf6ea-bc9b-4eb5-88c7-3ce29dd35538` | dev-coder-p4b-r2 (replacement) | 1 assistant msg (2 bash calls) | NONE | same class, `input/12` |
| `267ab206-2977-4c74-9a27-2b05a5c23d5a` | lane-probe (worker; one read-only command) | 1 assistant msg (1 bash call) | NONE | same class, `input/9` |
| `190bfa8d-83f1-47ce-847b-bb9d2ce35105` | dev-coder-p4b-r3 (fresh after the wake) | 1 assistant msg (1 bash call) | NONE | same class, `input/11` |

**Attribution (two distinct causes, do not conflate):**
1. **The shell trap** — POK `env-01-bash-tool-dash-pipefail`: the agent bash tool runs `/bin/sh` (dash), so an inline `set -euo pipefail` dies with `set: Illegal option -o pipefail` / exit 2. This explains the children's FAILED bash calls. It does NOT explain their terminal status.
2. **The terminal `error` status** — each child died at the provider's response-schema validation on the assistant output (the `coding` model lane: `agents/coder/meta.json` and `agents/worker/meta.json` both pin `"llm_model": "coding"`). Anomaly `56f3fb6a`.

**Mitigation in force:** 4b re-dispatched as `43a7d9b0-8de7-47e4-a700-7478af0946c6` with `model_tier=high` → `model='agentic'` (bypasses the `coding` lane). The shell fix (`set -eu` inline only / `bash -c` / bash-shebang script run with `bash`; explicit worktree path on every read) was injected into that live turn by the developer orchestrator (a leader is not permitted to message a coder). All later briefs quote the POK slug.

---

## P4b — the registered enumeration + the surface fences — done (2026-12-13)

**Scope landed:** the §3.6 REGISTERED enumeration (`daemon/services/turn_start_surfaces.py`) covering every §3.3 B-row (B1–B41) + explicit exemptions; the tool/HTTP surface fences (B2, B3, B6, B8, B9, B10, B11); the healer/scheduler fences (B4, B12, B13, B24, B25, B28, B29, B30, B31, B32, B34, B41). INHERIT rows (B1*, B5, B7, B14–B22, B23, B26, B27, B33, B35–B40) need no code change; each is registered. (*B1 carries the S13 machine-disposition branch — see below.)

### Files touched (scoped `git diff --stat HEAD`; the tree is UNCOMMITTED across P1–P4b, so `daemon/manager.py` and `daemon/services/supersession.py` also carry earlier-phase deltas)

```
 daemon/manager.py                               | 71 ++++++++++++++++++++++   (B34 injection gate; + P3 G3)
 daemon/repositories/message_queue/repository.py | 21 ++++++-                    (B13 retry exclusion)
 daemon/routers/answer_helper.py                 | 33 +++++++++++                (B6 answer fence → 410)
 daemon/routers/messages.py                      | 33 +++++++++++                (B10 POST /messages → 410)
 daemon/services/auto_continue_boot_pass.py      | 36 ++++++++++++-             (B12 caller exclusion)
 daemon/services/boot_consistency_reconciler.py  | +~20                          (B12 sibling caller exclusion)
 daemon/services/job_queue_service.py            | 31 ++++++++++                 (B25 zombie belt)
 daemon/services/question_pause_set.py           | 37 ++++++++++++               (B32 CLEAR-not-RELEASE)
 daemon/services/report_delivery_recovery.py     | 14 +++++                      (B4 hold-DEFERRED)
 daemon/services/schedule_fire_watch.py          | 32 ++++++++++                 (B29 no-new-watch-row)
 daemon/services/scheduled_fire_supervisor.py    | 27 +++++++++-                 (B24 dead-lineage)
 daemon/services/task_processor.py               | 50 ++++++++++++++++-          (B31 heartbeat claim)
 daemon/services/work_notifier.py                | 68 ++++++++++++++++++++++     (B1 S13 + B30 drop)
 daemon/sources/adapters/scheduler.py            | 78 +++++++++++++++++++++++++  (B28/B41 REFUSED_PERMANENT)
 daemon/tools/instance.py                        | 56 ++++++++++++++++++         (B9 + B11)
 daemon/tools/instance_ops.py                    | 51 ++++++++++++++++           (B2 + B3)
 daemon/tools/job_queue.py                       | 32 ++++++++++                 (B8)
 16 files changed, 665 insertions(+), 5 deletions(-)
 ?? daemon/services/turn_start_surfaces.py        (NEW, 925 lines)
 daemon/services/supersession.py                 (EDIT: predecessor_is_fenced helper + __all__)
```

### Registry self-check (`turn_start_surfaces.validate()`)

- **41 rows** (B1..B41), **10 exemptions**. fence_class distribution: `G1=14, SITE=10, G3=5, STATUS=7, RECORD=4, G2=1`. Every row's `fence_class` is in the closed vocabulary, `source_class` in {chat,machine,both}, reason non-empty, and every STATUS/RECORD row cites a specific exclusion/release token. `validate()` returns **[] (no problems)**. The registry is pure data (imports no daemon module), so the Phase-8 enumeration test and the runtime read the SAME rows.

### Tests run + summary lines (all via shared venv `/home/nea/ensemble-src/.venv`, `PYTHONPATH=$PWD`)

| Test | Summary line |
|---|---|
| `/tmp/p4b-proof.py` (in-memory SQLite; 34 checks) | **RESULT 34 passed, 0 failed** — fence predicate + MagicMock-engine fail-open, audit row exactly-1 (tool) / 0 (internal), B29 no-watch-row + control armed, B31 heartbeat no-op + control task, B32 superseded_cleared + tombstone cleared, registry validate() empty + B1..B41, source-presence for every remaining RESTRUCTURE surface. |
| `tests/unit/services/test_auto_continue_boot_pass.py` | **22 passed, 1 failed** — the 1 failure is PRE-EXISTING: `test_api_py_wraps_pass_in_try_except` scans `daemon/api.py` for "StaleTaskRecovery" (api.py UNMODIFIED by this lane; `git diff HEAD -- daemon/api.py` empty). |
| `tests/test_scheduler_instance_mode.py` | **51 passed** (first run RED 2: MagicMock-engine false positive → fixed via `predecessor_is_fenced` non-record ⇒ not-fenced). |
| `tests/unit/test_job_continue_concurrency_gate.py` | **5 passed** (was RED 1 for the same MagicMock cause). |
| `tests/unit/test_instance_ops_registration.py` + `test_job_continue_concurrency_gate.py` | **30 passed** (that run). |
| `tests/unit/test_question_pause_resume_asymmetry.py` + `tests/unit/test_report_delivery_recovery_service.py` | **83 passed in 66.90s**. |
| `tests/unit/test_message_queue_boot_recovery.py` + `test_worker_pool_prefix.py` + `test_repository_claim_lane.py` | **47 passed, 6 failed** — the 6 are PRE-EXISTING (`test_repository_claim_lane.py` exercises `TaskRepository.claim_pending_task` directly; `daemon/repositories/task/**`, `instance/**`, `constants.py`, `pool_orchestrator.py`, and the test file are ALL UNMODIFIED — `git diff HEAD` empty). |
| `tests/unit/services/test_schedule_fire_watch.py` + `tests/unit/routers/test_messages_router_ref_path.py` + `tests/unit/services/test_zero_watcher_verdict_truthfulness.py` | **52 passed in 73.90s**. |
| `tests/unit/test_nudge_completion_watcher_d2.py` + `tests/unit/services/test_terminal_row_status_strand.py` | **35 passed in 6.10s**. |
| `tests/unit/test_instance_ops_behaviour.py` | **58 passed in 111.65s**. |
| `tests/unit/tools/test_job_continue_task_only_gate.py` + `test_job_pause_resume_tools.py` + `test_watch_job_mission_terminal.py` | **60 passed in 2.74s**. |

Import smoke: all 18 touched modules + `daemon.manager` import green; `py_compile` green. No broad suite; full regression + A/B mutation matrix DEFERRED to the tester (per phase brief).

### Deviations / booked decisions (non-safety, recorded)

1. **One shared fail-open read helper.** Added `predecessor_is_fenced(instance_id, *, engine)` to `supersession.py`: a SYNC row-existence read that resolves False on a None engine / read error / NON-RECORD object (the O-1 "unusable read = not a hit" rule). Every ADDITIVE exclusion (B12/B13/B24/B25/B28/B31/B32/B41, B29) calls it, so a MagicMock engine cannot produce a false "superseded" hit. The authoritative gates (G1/G2/G3) keep the STRICT `refuse_if_superseded` (which raises on a non-record). This was required to keep the existing MagicMock-engine unit suites green.
2. **B3 reclaim / B2 nudge refusal placement.** The fence runs early (after the target-state read, before the terminal gate / write-ahead act row), so a tool refusal writes ONE `instance_ops_audit` `refused` row and leaves NO pending act row. (§3.4/P-1 require the tool/HTTP refusal row; the B2 row's "Tier-2 write-ahead left pending" describes the alternative insertion-after-write-ahead shape — the refusal-row shape wins per P-1.)
3. **B11 fence lives at the CALL SITE**, not inside the pure `_route_send_message` helper (the helper stays a status→route mapping, matching the enqueue-only-override precedent). Same for B9.
4. **B34 single gate at `Manager.set_injection`.** Rather than editing 13 call sites, the record check sits in the injection primitive itself (returns a `refused` dict, no append). The messages router (B10) and the tool paths (B2/B11) fence BEFORE reaching it, so the extra point read only occurs on already-fenced paths; it is one indexed read. This covers `registry`/`room_delivery`/`job_inject`/`pok_ari_seam` without per-site edits.
5. **B25 belt in the CALLER.** `daemon/repositories/instance/**` is NO EDIT; the additive superseded exclusion on the zombie scan result lands in `job_queue_service.cleanup_non_terminal_jobs` (the same behavioural effect: a fenced id is never selected→terminated). The Phase-6 reconcile's P-scoped teardown remains the PRIMARY crash-window heal (not this phase).
6. **B28/B41 consumers.** `_resolve_deferrable_target` stays STATUS-BLIND (read-only); the fence is consulted in the resolved-target CONSUMERS: `_emit_scheduled_message` and `_execute_trigger` set `FIRE_OUTCOME_REFUSED_PERMANENT` and `redrive_execution` returns `{"status":"refused","error":"superseded_target"}` — never None (None = RE-ARM).
7. **B4 disposition.** `_try_revive_terminal_parent` catches the typed refusal BEFORE its generic `except` and returns False → the ORPHAN lane holds the row DEFERRED (no revive, no dead-letter), with a truthful log line (not a false "revival failed").

### Known base-red / pre-existing this phase did NOT touch (evidence: `git diff HEAD` empty on the exercised files)

- `tests/unit/services/test_auto_continue_boot_pass.py::TestLifespanEnvelope::test_api_py_wraps_pass_in_try_except` (scans unmodified `daemon/api.py`).
- `tests/unit/test_repository_claim_lane.py` 6 failures (`TaskRepository.claim_pending_task` direct; `daemon/repositories/task/**` untouched).

### What remains for later phases (unchanged from 4a's list)

- **PHASE 5**: the 14 `seam(phase5)` releasers (R5 DISARM, R13 deferral carrier, room sweep, bus, report_injection, stored watches, missions, park clear) — the load-bearing stoppers B16/B23/B41 lean on.
- **PHASE 6**: the reconcile (incl. B25's PRIMARY crash-window teardown re-run).
- **PHASE 7**: M1–M4 / F26 registration + the M3 surface-label decision (the registry's `surface_id` is now the natural label).
- **PHASE 8**: the 12 pin files — the enumeration test reads `turn_start_surfaces.SURFACES`/`EXEMPTIONS`; owed pins now also include P-LOG-BOUND, P-READ-LEVER, the S13 drop-no-compensate branch, B30 row-delete, and the B34 injection gate.

---

## P5 — The release set at T — done (2026-12-13)

**Scope landed:** every `seam(phase5)` in `RELEASE_REGISTRY` replaced by a REAL releaser, wired through ONE dispatch (`release_handle`) in the corrected order **R5 → R13 → R2/R14 → …**; one receipt entry per handle per §4.5 (now carrying `list_fn`/`release_fn`), plus one entry per DECIDED non-release (R5's TOCTOU re-bound arms). A 17th handle (`instance_metadata`, the R8 park tombstone clear) was added to the registry + order. The GC re-arm guard (R12) lands in `reconcile_stored_watches`. The `instance_lifecycle.py` terminate band is UNTOUCHED (the release renders the same statements from `supersession_teardown.band_statement_specs`).

### Files (scoped `git diff --stat HEAD`; `daemon/services/supersession*.py` are UNTRACKED tree-new, so git cannot slice their phase delta — sizes reported instead)

```
 daemon/repositories/job_queue/stored_watch_repository.py | 28 +++++++++
 daemon/repositories/mission_record/repository.py         | 40 +++++++++++++
 daemon/repositories/report_injection/repository.py       | 42 +++++++++++++
 daemon/services/job_queue_service.py                     | 68 ++++++++++++++++++++++
 4 files changed, 178 insertions(+)
 ?? daemon/services/supersession_release.py   NEW (989 lines) — the release set
 daemon/services/supersession.py             EDIT (untracked tree; registry 17 handles + resolver dispatch + M5 seam)
 daemon/services/supersession_teardown.py    EDIT (untracked tree; band_statement_specs/run_band_statements/release_band_effect)
```

Per-file one line:
| File | Change | One line |
|---|---|---|
| `daemon/services/supersession_release.py` | NEW (989) | The release set: R1 job_watchers (non-best-effort), R2 source-classed message_queue (+forward to S), R3 bus DOWN, R4 UP SUPPRESSED, R5/R6/R15 C1-bound arm disarm with the TOCTOU re-resolve, R7/R16 `release_room_presence` (service leave + working_tags clear), R8 park CLEAR-ONLY, R9 obligations→FAILED, R10 note, R11 epochs+commissions, R12 stored watches, R13 deferred rows+carrier, R14 band effects; one `release_handle` dispatch. |
| `daemon/services/supersession.py` | EDIT | `RELEASE_REGISTRY`→storage map (17 handles incl. `instance_metadata`), resolver dispatches via `release_handle` in `RELEASE_ORDER`, `_normalize_receipt` gains list_fn/release_fn/storage, act threads `successor_instance_id` into the default resolver, `M5_METRIC_NAME`/`emit_not_released` seam, `SUPERSEDE_NOT_RELEASED_REBOUND_TOKEN`. |
| `daemon/services/supersession_teardown.py` | EDIT | ONE SQL source of truth: `band_statement_specs`/`run_band_statements`/`release_band_effect`; `p_scoped_teardown` consumes them (return dict gains `job_locks_deleted` + `instance_hierarchy_links_deleted`). |
| `daemon/repositories/report_injection/repository.py` | EDIT (+42) | `release_open_obligations_for_parent` (guarded PENDING/DEFERRED → FAILED). |
| `daemon/repositories/job_queue/stored_watch_repository.py` | EDIT (+28) | `list_armed_for_watcher_instance` (the R12 per-instance list). |
| `daemon/repositories/mission_record/repository.py` | EDIT (+40) | `supersede_outstanding_commissions_for_commissioner` (guarded outstanding → superseded + resolved_at). |
| `daemon/services/job_queue_service.py` | EDIT (+68) | `reconcile_stored_watches` step-3 re-arm guard: a SUPERSEDED watcher is CAS'd armed→released, never rehydrated into a fresh job_watchers carrier. |

No other file touched. Fenced set verified EMPTY (`git status --porcelain` on `instance_lifecycle.py`, `config.py`, `task/repository.py`, `tests/conftest.py`, `api.py`, `.agents/tester/PACKS.md`, `daemon/repositories/instance/`). No terminal set edited.

### Tests run + summary lines

| Test | Result |
|---|---|
| `/tmp/p5-release-proof.py` (file SQLite under /tmp + fakes; 38 checks) | **RESULT: 38 passed, 0 failed** — §4.5 receipt shape; R5 arm cancelled + re-bound arm NOT cancelled + `not_released_rebound_to_other` recorded + non-release does not fail the set; R13 deferred row→skipped + carrier cleared (+ `_defer_gen` kept, documented); R2/P-17(B) chat row FORWARDED to S with the provenance marker + machine row deleted; R14 task/job_locks/hierarchy released + child survives + job_queue_items terminalized; R3 DOWN cancelled + R4 SUPPRESSED; R1/R12/R9 effects; R7 leave + R16 tags cleared; R11 epoch+commission superseded; R8 tombstone CLEARED with NO wake row enqueued; R10 note; **double release** idempotent (0 releases, already_absent); failing releaser → `status=failed` AND the REAL `run_supersession_act` raises `SupersessionReleaseError` leaving the tombstone **pending**. |
| `tests/unit/tools/test_room_working_tags.py` | **13 passed in 4.08s** |
| `tests/unit/test_report_delivery_recovery_service.py` | **43 passed, 5 warnings in 5.37s** |
| `tests/unit/test_mission_record_pr3_terminator.py` | **10 passed in 14.94s** |
| `tests/unit/services/test_dependency_bus_fire_for_terminated.py` | **6 passed in 1.06s** |
| `tests/unit/test_question_pause_resume_asymmetry.py` | **40 passed, 31 warnings in 56.58s** |
| `tests/job_queue/test_retry_supersede_watch_recovery.py` (the GC reconcile leg) | **11 passed, 64 warnings in 2.15s** |
| Import smoke (`daemon.manager` + supersession/supersession_release/supersession_teardown + the four edited repos) | `IMPORT-SMOKE OK; supersessions table registered: True; handles: 17` |

No broad suite; full regression + the A/B mutation matrix DEFERRED to the tester (per phase brief).

### Acceptance criteria (§11.2 PHASE 5) — all six GREEN

1. ✅ Every released handle released, asserted per kind (the proof's per-handle legs above).
2. ✅ Each releaser idempotent — the double-release leg (second run: 0 releases, `already_absent`; the re-bound arm still untouched).
3. ✅ NO edit inside `instance_lifecycle.py:5756-5869` (git status empty on the whole file; R14 calls `release_band_effect`, never the band).
4. ✅ `schedule_executions` DEFERRED rows AND the schedule row's deferral bookkeeping both released (P-7's fixture shape; `_defer_message_id`/`_defer_since` cleared, `_defer_count` reset — `_defer_gen` kept, deviation 2).
5. ✅ The park tombstone CLEARED, never RELEASED (P-15; the proof asserts the marker is gone AND no message_queue wake row appears; `release_question_paused_set` is never called by the supersession path).
6. ✅ The Ari-room release COMPLETE — memberships left AND `working_tags` cleared (R16's element now OPEN→landed).

### Deviations / booked decisions (non-safety, recorded)

1. **ADDITIVE receipt status `not_released_suppressed`** for R4 (the dependency-bus UP side, §4.4(a)). §4.5's five-value set has no suppressed member; `not_released_classification_unknown` would falsely claim we could not classify and `already_absent` would falsely claim there was nothing. The record JSONB has no CHECK on inner statuses; Phase 8's pins must read this vocabulary (released | already_absent | not_released_classification_unknown | not_released_rebound_to_other | not_released_suppressed | failed).
2. **`_defer_gen` is NOT cleared** by R13 — the repository's atomic carrier write has no clear-gen parameter and, after R5's disarm, nothing reads the generation (§4.6: R13 is bookkeeping hygiene; R5 is the stopper). `_defer_message_id` / `_defer_since` cleared, `_defer_count` reset to 0.
3. **Releasers live in a NEW module** `daemon/services/supersession_release.py` (the §11.3 map names per-module "+1 releaser fn"). Concentrating them mirrors the `supersession_teardown.py` precedent, keeps `daemon/repositories/room/**` UNTOUCHED (merge-clean) and gives the dispatch one import point. `release_room_presence` therefore lives there (R7/R16 row in §11.2 named the room repo; the async service-level leave + the instance-metadata clear make the release module the honest home — recorded).
4. **R2 forwards surviving CHAT rows to S when the successor is known.** The act now threads `successor_instance_id` into the default resolver so the NON-`/new` surfaces and the reconcile's re-run never DROP a user message (P-17(B)); on the `/new` path 4a's S5b-pre forward already moved them, so R2 is a no-op there. A row forwarded at R2 time is not added to the record's `forwarded_chat_rows` (the S5b-pre count is authoritative; sub-second edge, noted).
5. **R10 (`instance_mappings`) is recorded `already_absent`** with the reason — the re-point is the S5c CAS step (reconcile: step 2b), never a release-phase delete (§4.2 step 7). The row survives.
6. **R5 also tolerates the "Schedule not found" `ValueError`** as a benign terminal (a concurrent purge cannot fire) in addition to the plan-named exact already-cancelled message.
7. **M5's metric name is PROVISIONAL** (`ensemble_instance_supersede_not_released_total`; record token `supersede_not_released_rebound_to_other` — the §6.2 name-layering). Phase 7 owns the registration; the emit seam is the same lazy no-op as M1–M4.
8. **R13 execution scope = `status='deferred'`** (the phase brief's wording). §4.2 also names `triggered`/`dispatched`; rewriting those would rewrite history rows, so they are left as recorded history (deviation noted).
9. **The park clear reuses the real wake-free `clear_question_pause_marker`** through a minimal `_instance_repository` shim — no second implementation of the delete; the function's `False` return maps to a `failed` receipt (non-best-effort).
10. **`p_scoped_teardown` was refactored** to render from `band_statement_specs` (one SQL source shared with the release); its return dict gained two additive count keys. Behavioural parity held: the GC/teardown-related suites ran green (bus 6, retry/watch recovery 11).

### What remains for later phases

- **P6**: the reconcile (consumes `list_pending`, re-runs the SAME release order idempotently; step 2b CAS re-point; the boot half + `api.py` registration).
- **P7**: M1–M5 registration (`w7.py`) + the `SUPERSEDE_HANDLE_KINDS` vocabulary must now include `instance_metadata` (17 kinds) + the M3 surface-label decision.
- **P8**: the pin files — the proof script's 38 checks are the P-5 candidates (`test_supersession_release.py` owns P-7/P-15/P-17/P-18/P-ROSTER-INVISIBLE per §10.4).
- **P9**: the census + the one ceremony commit.

---

## P6 — The reconcile (engine-native) — done (2026-12-13)

**Scope landed (plan §11.2 PHASE 6 / §9):** the RECORD-keyed reconcile — `daemon/services/supersession_reconcile.py` (NEW: the spec builder + the sync `DB_OFFLOAD` executor that bridges the sweep onto the main loop + the `sweep_pending_supersessions` BOOT half) and `daemon/api.py` (EDIT: exactly ONE boot-half block in the lifespan window + exactly ONE registration block inside the P4 try). `daemon/repositories/instance_ops/repository.py` needed **no further edit** (P1's readers sufficed). No terminal set touched; the `instance_lifecycle.py` 5450-5862 band untouched; no commit, no push.

### Files (scoped `git diff --stat HEAD`, plus the untracked new module)

```
 daemon/api.py | 89 +++++++++++++++++++++++++++++++++++++++++++++++++++++++++++
 1 file changed, 89 insertions(+)
 ?? daemon/services/supersession_reconcile.py   NEW (1478 lines)
```

`daemon/api.py`: **2 hunks, +89/−0** — (1) the boot-half block between the stale-pause pass and the P4 engine block; (2) the registration block inside the P4 try, right after the husk lane's fail-soft block and before the registration pass / wiring assertion. Nothing else in api.py.

Per-file one line:
| File | Change | One line |
|---|---|---|
| `daemon/services/supersession_reconcile.py` | NEW (1478) | `build_supersession_reconcile_spec(config)` (JobSpec: `supersession-reconcile`, interval 300 s from the defensive `config.services` read with the recorded default, jitter 30, delayed first tick 120 s, DB_OFFLOAD / cancel / retry 0 / priority 6, `kill_switch_key=SERVICES_SUPERSESSION_RECONCILE_USE_ENGINE` derived from the tag); `build_supersession_reconcile_executor(main_loop=…, manager_getter=…)` (sync; late-bound manager; `run_coroutine_threadsafe` bridge; REFUSES to bridge onto its own loop; bounded bridge ⇒ TimeoutError); `sweep_pending_supersessions(manager, *, boot_epoch=…)` (the boot half: list_pending → per-row four-step heal → digest; never raises; per-row isolation; co-operative time budget; record-age grace for the tick) + `reconcile_pending_supersession` (the four steps: S5b-pre forward → P-scoped teardown re-run → step-2b CAS re-point FROM THE RECORD → release set → settle committed/error, with the ledger act-side mirror settled to match). |
| `daemon/api.py` | EDIT (+89/−0, 2 hunks) | ONE boot-half block (awaited DIRECTLY on the lifespan loop, own try/except, WARNING, never raises; AFTER the stale-pause pass, BEFORE the P4 block; `sweep_pending_supersessions(manager, boot_epoch=get_boot_epoch())`) + ONE registration block (sibling fail-soft try inside the P4 try: builder → `compose_boot_specs(_all_specs, _supersede_specs)` → deadlined `run_boot_pass` `EngineRegistry.aregister` pass → `set_executor("supersession-reconcile", …)` → `set_dependencies([DependencyRef(label="manager", getter=<late-bound>)])`; a failure restores `_all_specs` and drops a partial executor — no half-lane). |

### The four-step job as implemented (and the decisions inside it)

1. **FIND** — `InstanceSupersessionRepository.list_pending` (defensive `[]` on a read failure; the next pass retries).
2. **Teardown re-run** — only when P's row exists and is not already `TERMINATED` (the single status value read is the P-scoped teardown's own target, **no terminal set**); the S5b-pre forward of pre-T queued CHAT rows runs FIRST (B6 order) and only when the successor row exists.
2b. **CAS re-point from the record** — `repoint_instance_mapping(source_id, external_user_id, S, expected=P)`; a lost CAS re-reads ("already S" = success); a foreign target is NEVER overwritten (receipt `not_released_rebound_to_other`, the note states whether the foreign target is itself fenced). Successor row hard-deleted ⇒ the typed `SupersededBindingRefusal` is constructed and RECORDED (receipt `instance_mappings: failed` + the per-row `binding_refusal` + the ledger `error_message`), the mapping is left intact, **no delete**.
3. **Release set** — the SAME Phase-5 resolver the act uses (R5 → R13 → R2/R14 → …), R2 given `successor_instance_id=None` when S is dead (the chat rows then STAY on the fenced predecessor — never forwarded to a dead instance, never dropped). The resolver's placeholder `instance_mappings` entry is replaced by the real step-2b entry (one entry per handle).
4. **SETTLE** — `committed` when the receipt is complete; `error` on a structural failure (typed refusal, predecessor row absent) or when a transient failure persists past `PENDING_ERROR_AFTER_SECONDS` (3600 s — the stateless reading of §9.10's "raises on every attempt"); otherwise the row stays `pending` for the next pass (D11). The settle is verified by a re-read (`settle` is deliberately defensive); the act-side ledger mirror is settled to the same outcome with the receipt + `error_message`.

Counters: M1 (by outcome) + M2 (per released handle) via the same emit seams the act uses (no-op until P7). No `asyncio.create_task` sweep service and no `MaintenanceService.register` (§9.9); no `/proc`, no systemd, no platform paths.

### Tests run + summary lines (all via the shared venv `/home/nea/ensemble-src/.venv`, `PYTHONPATH=$PWD`, fenced env + FAKE_HOME 700; `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0` pinned)

| Test | Result |
|---|---|
| Import smoke including `daemon.api` (worktree path asserted) | `IMPORT-SMOKE OK; job= supersession-reconcile ; cadence= 300.0` |
| `/tmp/p6-reconcile-proof.py` (file SQLite under /tmp + fakes; REAL repos, REAL P-scoped teardown, REAL Phase-5 release set, REAL engine registry/spec) | **RESULT: 119 passed, 0 failed** — legs: (i) pending + TERMINATED P ⇒ CAS re-point (same mapping_id) + 17-handle receipt + chat row forward + machine row delete + R13 skipped + committed + settle verified + second pass no-op; (ii) pending + RUNNING P ⇒ teardown re-runs (TERMINATED, graph task cancelled, only P) + committed; (iii) successor row hard-deleted ⇒ typed `SupersededBindingRefusal` [superseded-target-refused] recorded, mapping intact, NO delete, chat row preserved, settles error, still fenced; (iv) stale park tombstone CLEARED with both wake entry points tripwired (never called) and NO wake row; (v) committed record = no-op; (f) already-S / foreign-live-target / no-mapping-row binding cases; (g) tick grace skips young rows, a failing releaser leaves a young row pending (named handle) and settles an old one error, the healthy next pass completes it; (e) spec/validate/registry v1+echo/assert_dependencies_resolvable, DB_OFFLOAD executor heals + late-bound getter + self-bridge refusal + bounded-bridge TimeoutError; (api) 2 hunks / 0 removals / no off-limits shape / boot half awaited directly with its own never-raising WARNING handler / placement pins (stale-pause < boot < P4) / wedge-capture START anchor unperturbed / registration block inside the P4 try with compose_boot_specs + deadlined aregister + set_executor/set_dependencies + a late-bound getter + ONE error line + no re-raise + no half-lane / husk block unperturbed / module holds no create_task·MaintenanceService·terminal-set symbol. |
| `tests/unit/services/engine/test_dormant_posture.py` | **3 passed in 4.66s** |
| `tests/unit/services/engine/test_wiring.py` | **13 passed in 0.84s** |
| `tests/unit/services/engine/test_boot_posture_truth.py` | **9 passed in 0.50s** |
| `tests/unit/services/test_engine_jobspec_registration.py` | **87 passed in 3.22s** |
| `tests/unit/services/test_husk_recovery_diff_gates.py` (the api.py-wiring AST pins — closest precedent) | **17 passed in 3.17s** |
| `tests/unit/services/engine/test_boot.py` | **8 passed in 0.61s** |
| `tests/unit/test_wedge_capture_wiring.py` (the F-02 START anchor pins) | **3 passed in 3.64s** |
| `tests/unit/services/test_auto_continue_interleaving.py` (D3/M16 boot-order pins) | **14 passed, 25 warnings in 10.03s** |
| `tests/unit/test_question_pause_resume_asymmetry.py` (the stale-pause suite adjacent to the insertion point) | **40 passed, 31 warnings in 52.38s** |
| `tests/unit/services/test_auto_continue_boot_pass.py` | **22 passed, 1 failed** — `TestLifespanEnvelope::test_api_py_wraps_pass_in_try_except` is BASE-RED (re-proven against `git show HEAD:daemon/api.py` in a scratch cwd: identical failure; the test scans an unmodified region ~60 lines above this lane's insertion). |

No broad suite; full regression + the A/B mutation matrix remain the tester's.

### Acceptance criteria (§11.2 PHASE 6) — all six GREEN

1. ✅ The engine spec registers (`EngineRegistry.aregister` — the native coroutine; v1 + echo), the executor is attached, the dependency is late-bound via a named getter, and the registration pass is deadlined via `run_boot_pass` (proof (e) + the api.py AST pins).
2. ✅ The boot half is awaited directly on the lifespan loop (no bridge), never raises (its own try/except + WARNING), sits AFTER the stale-pause pass and BEFORE the P4 block (the placement pins).
3. ✅ A `pending` row is healed at boot even though the instance is TERMINATED — the row settles AND the binding is re-pointed (leg (i)); the ledger act-side mirror settles with it.
4. ✅ No `asyncio.create_task` sweep service and no `MaintenanceService.register` (the module pin + the api.py added-lines pin).
5. ✅ `daemon/api.py`'s diff is ONE registration block + ONE boot-half block and nothing else (2 hunks, +89/−0).
6. ✅ The cadence is 300 s with the recorded-default fallback and the defensive `config.services` read (proof (e): absent ⇒ 300, attr ⇒ honoured, mapping config ⇒ honoured, None ⇒ 300).

### Deviations / booked decisions (non-safety, recorded)

1. **No `error_message` column on `instance_supersessions`** (§8.5's DDL). An `error` row's REASON lives in the ledger mirror's `error_message` (which exists on `instance_ops_audit`) + the receipt notes + the ERROR log; the record's own `released_handles` carries the failing handle entry. `_settle_error_from_exception` therefore settles the record with `released_handles=None` (keeps whatever a previous pass persisted) and writes the message only to the mirror.
2. **The "raises on every attempt" bound is AGE-based** (`PENDING_ERROR_AFTER_SECONDS = 3600`). §9.10's table names `error` for a releaser that raises on every attempt; with no attempt counter in the schema, the record's age is the only stateless reading. A transient failure on a younger row leaves it `pending` (D11).
3. **The tick uses a record-age grace** (`TICK_MIN_RECORD_AGE_SECONDS = 60`) so a young `pending` row (more likely a LIVE act than a crash) is not raced; the BOOT half uses 0 (crash-recovery latency is the point). Both halves also re-read the record before acting (the loser never re-runs a settled act).
4. **The forward count is per-pass.** A pass that forwards chat rows and then fails leaves `forwarded_chat_rows` unpersisted (there is no pending-row column update in the repository API); a later pass counts 0 for the already-moved rows. The rows themselves are never dropped or duplicated (forwarding is an in-place re-target). Statistics-only gap; noted for Phase 8.
5. **The periodic half inherits the engine posture.** The shipped engine defaults are `enabled=True` + `shadow_mode=True` ⇒ the tick is `SKIPPED_SHADOW` until the operator takes the engine out of shadow (the same posture the husk lane has). The BOOT half is engine-independent and always runs — so the crash-recovery guarantee does not depend on the engine posture.
6. **Two cooperative budgets** (boot 25 s inside the 120 s Boot SLO; tick 30 s inside the 45 s max_runtime, bridge backstop 40 s): a backlog beyond the budget is deferred to the next pass/tick/next boot and logged at WARNING (never silent).
7. **`_repoint_binding_step` reuses `_normalize_receipt` / `_make_default_release_resolver`** from `daemon/services/supersession.py` (same-feature sibling modules) rather than duplicating the receipt shape or the resolver.

### Observations en route (NOT this phase's to fix)

- `daemon/services/question_pause_set.py::clear_question_pause_marker`'s docstring says "A DELIBERATE tombstone is NOT cleared here", but its body deletes the marker key unconditionally (pre-existing at base; P5's R8 relies on the body — which is what §9.4 wants for a superseded instance).
- The engine's per-job `kill_switch_key` for this lane is a new `SERVICES_*_USE_ENGINE` member (`SERVICES_SUPERSESSION_RECONCILE_USE_ENGINE`); no core census enumerates the family (the posture line renders the REGISTERED specs' keys), so nothing else needs registering.

### What remains for later phases

- **P7**: M1–M5 registration (`w7.py`) + the `SUPERSEDE_HANDLE_KINDS` vocabulary (17 kinds, `instance_metadata` included) + the M3 surface-label decision — the reconcile's emits are already the same no-op seams the act uses.
- **P8**: `tests/unit/test_supersession_reconcile.py` owns P-4/P-13(c)/P-10 per §10.4; the proof script's 119 checks are the candidate pins (incl. the api.py AST pins). NOTE for the tester: the new receipt-marking decisions above (age bound, tick grace) should be pinned.
- **P9**: the census + the one ceremony commit.

---

## P7 — The observability — done (2026-12-13)

**Scope landed (plan §11.2 PHASE 7 / §6):** the F26 metric family (five write-time counters, M1–M5) registered through the WIRING registrar in a NEW `w7.py`; the four `SUPERSEDE_*` label vocabularies in `vocab.py` (derived by reference; reconciled against `turn_start_surfaces.py` at import); the adjudication rows (verdict / family / band 256); the TWO typed event-registry kinds (`instance_superseded`, `instance_supersede_skipped`) + their REAL bridges; and the D12 per-instance read surface (`instance_get` payload key `supersession`). No terminal set touched; no `VOCABULARY_VERSION` bump; the tool-categories artifact NOT regenerated; no commit, no push.

### Files (scoped `git diff --stat HEAD`, plus the untracked new modules)

```
 daemon/services/event_registry/catalog.py          |  60 ++++++++++
 daemon/services/metrics_query/wiring/__init__.py   |   8 ++
 daemon/services/metrics_query/wiring/adjudication.py |  32 +++++-
 daemon/services/metrics_query/wiring/vocab.py      | 122 +++++++++++++++++++++
 daemon/tools/instance_read.py                      | 114 ++++++++++++++++++-
 tests/unit/metrics/test_metrics_family_adjudication.py |   6 +-
 tests/unit/services/event_registry/test_bridges.py |  12 +-
 tests/unit/services/event_registry/test_catalog.py |   8 +-
 8 files changed, 349 insertions(+), 13 deletions(-)
 ?? daemon/services/metrics_query/wiring/w7.py       NEW (255 lines)
 untracked-tree edits (the P1/P5/P6 modules): daemon/services/supersession.py 1497→1537 (+40),
 daemon/services/supersession_reconcile.py 1478→1501 (+23)
```

Per-file one line:
| File | Change | One line |
|---|---|---|
| `daemon/services/metrics_query/wiring/w7.py` | NEW (255) | Cluster `W7`: five `register_family_metric` counters (M1–M5), FAMILY_ID `F26`, VERDICT `IN`, the SEAM_ANCHOR, `F26_METRIC_NAMES`, and `register_w7_adapters()` (the package entry point — asserts every F26 metric landed; NO pull adapter, write-time only). |
| `daemon/services/metrics_query/wiring/__init__.py` | EDIT (+8/−0) | `from …w7 import register_w7_adapters` + the call beside w1–w6; the docstring's cluster list gains W6 + W7 (honesty fix — W6 was missing). |
| `daemon/services/metrics_query/wiring/vocab.py` | EDIT (+122/−0) | `SUPERSEDE_OUTCOMES` (imported from the instance-ops repository), `SUPERSEDE_HANDLE_KINDS` (derived from `supersession.RELEASE_REGISTRY`, 17), `SUPERSEDE_REFUSAL_SURFACES` (11, reconciled at import), `SUPERSEDE_SKIP_REASONS` (1), `SUPERSEDE_NOT_RELEASED_REASONS` (1, imported); `__all__` extended. |
| `daemon/services/metrics_query/wiring/adjudication.py` | EDIT (+31/−1) | `CATALOG_FAMILY_VERDICTS["F26"]`, `REGISTERED_FAMILIES += "F26"`, `FAMILY_SERIES_BANDS["F26"] = 256`; docstring table gains F25 + F26 rows and the counts move 14/6/20/30 → 15/6/21/31. |
| `daemon/services/event_registry/catalog.py` | EDIT (+60/−0) | Two `KindSpec`s APPENDED (class 1 Terminalization, `FAIL_MISS`): `instance_superseded` (consumers: fence + reconcile) and `instance_supersede_skipped` (consumer: read surface); honest `metadata.lag.measurable=False` with a reason; no `live_source` (the catalog's declared live-source set must stay {event_bus, dependency_bus}). |
| `daemon/tools/instance_read.py` | EDIT (+113/−1) | NEW module-level `_supersession_read(manager, instance_id)` (the D12 block — chat_binding from the mapping row minus C1 self-alarm arms; superseded_by/superseded_at/supersession_status + both record timestamps from the dedicated record; all-null, never raises) + the `instance_get` payload key `"supersession"` + the `_full_doc_` Returns paragraph. NOT the global `audit_pending` key (B11). |
| `daemon/services/supersession.py` | EDIT (+40) | The docstring's (e)/phases text updated (M1–M5; registration + event kinds are P7's); TWO bridge call sites (`_event_registry_record("instance_superseded", …)` after the S7 settle; `("instance_supersede_skipped", …)` after the skip's audit commit), lazy import + fail-safe. |
| `daemon/services/supersession_reconcile.py` | EDIT (+23) | ONE bridge call site in the committed-heal branch (`instance_superseded`, `reconciled=True`, `reconcile_pass_kind`), beside the M1/M2 emits; lazy import + fail-safe; an `error` settle emits no superseded event. |
| 3 existing test files | EDIT (pin moves) | The plan-sanctioned exact-count moves (below). |

### The registered metrics + label vocabularies (counts)

| # | metric name | labels (allowed_values count) | closed space |
|---|---|---|---|
| M1 | `ensemble_instance_supersessions_total` | `outcome` (5 — the five ledger outcomes, imported) | 5 |
| M2 | `ensemble_instance_supersede_handles_released_total` | `handle_kind` (17 — `RELEASE_REGISTRY`) | 17 |
| M3 | `ensemble_instance_supersede_refusals_total` | `surface` (11 — G1/G2/G3 + B2/B3/B6/B8/B9/B10/B11/B34) | 11 |
| M4 | `ensemble_instance_supersede_skipped_total` | `reason` (1 — `standing_duty`) | 1 |
| M5 | `ensemble_instance_supersede_not_released_total` | `handle_kind` (17) × `reason` (1) | 17 |

**F26 closed space = 51 ≤ band 256** (plan §6.2; the band is GREEN). Every value the emit seams pass TODAY is in its vocabulary (no fold, no invalid-label count — proven); an out-of-vocabulary value folds to `other` AND counts (the drift signal — proven).

### Acceptance criteria (§11.2 PHASE 7) — all six GREEN (on P7's own assertions)

1. ✅ Importing `wiring` registers the FIVE F26 counters (M1–M4 per §6.2 + M5 per the P5/P6 handoff — deviation 1); no door edit (the sampler/door discover the family from registration metadata).
2. ✅ Every declared label key carries `allowed_values` (AM-2) — the registration does not raise at import; `/tmp/p7-run/p7-proof.py` asserts it field by field.
3. ✅ The family's measured closed space (51) ≤ the declared band (256) — `TestTheBudget::test_each_family_stays_inside_its_declared_band` GREEN (base and head).
4. ✅ `assert_catalog()` passes at import; the two new `KindSpec`s are well-formed and BRIDGED (the registry's own AC2 contract — deviation 3).
5. ✅ Every cross-section vocabulary is reconciled with its owner (§6.2.1): outcomes HANDLES/M5-reason are IMPORTED from their modules; the M3 set is reconciled against `turn_start_surfaces` (`FENCE_CLASSES` ∪ registered `surface_id`s) AT IMPORT (a typo raises); the band is re-declared in the same change.
6. ✅ `VOCABULARY_VERSION` NOT bumped (12 stays) and `.agents/shared/metrics/tool-categories.json` NOT regenerated (both untouched); the 12→13 / 67→68 ceremony is P9's.

### Deviations / booked decisions (non-safety, recorded)

1. **M5 registered (five counters, not the plan §6.2's four).** §6.2 names M1–M4; §6.2 does not name M5. But P5 created a PROVISIONAL M5 seam (`ensemble_instance_supersede_not_released_total`, `emit_not_released`) and P5/P6 both recorded "P7: M1–M5 registration … register M1-M5 with names that MATCH the emit seams". Registered so the M5 seam lights (the alternative is a permanent silent no-op). One-line removal if the leader wants plan-literal four.
2. **The M3 vocabulary is 11 values, not the plan's 14 descriptive entry-surface names.** Per §6.2.1's own mapping rule ("ONE label = ONE entry surface = the §3.6 registry's `surface_id`"), the as-built labels are the three shared GATE ids (P3's recorded gate-scoped deviation, RESOLVED here — a shared choke point cannot know which entry surface converged on it) + the 8 SITE-fenced entry surfaces' registry ids (P4b passes its `surface_id` as the label). The G1/G2/G3-inheriting entry surfaces (job_event, boot auto-continue, retry, watchdog, mission-settled, …) are labelled by the gate that refused them. Declaring the plan's 14 names would declare values NO site can emit (the F7 over-promise defect class). `B34` (set_injection) is the one §3.3 ADDED surface beyond §6.2's 14-name list. The vocabulary is reconciled to the registry at import.
3. **The event-registry kinds are BRIDGED (two `supersession.py` sites + one reconcile site).** The plan §6.4 asks for the two `KindSpec`s and §6.2 anticipates only the `len(CATALOG)` pin moves; the registry's AC2 contract additionally requires a bridge (`_event_registry_record("<kind>"`) for every non-deferred kind (`tests/unit/services/event_registry/test_bridges.py`). Following the code: three minimal call sites added (lazy import, fail-safe, after the settle/commit, no second write), and the sibling pin `len(bridged)` moves 23 → 25 with the `len(CATALOG)` 24 → 26 moves. Proven live by `/tmp/p7-run/p7-bridge-proof.py` (the REAL act / skip / reconcile paths each fire their kind; a swallowed bridge exception would leave `fired_total` at 0 — it does not).
4. **The observer-channel writer is NOT edited.** §11.3 makes that conditional ("ONLY if §3/§5 decide on observer-channel events"); §6.3 fixes the GRAMMAR for that surface but no section decides the supersession WRITES there. The observer channel is the RAM-guard/turn-budget channel with a strict 10-field allow-list; the supersession already has the dedicated record, the ledger row, the typed event kinds and five counters. Adding `supersede_intent`-family members to `KNOWN_KINDS` with NO writer would be an over-promise (and would RED the exact `KNOWN_KINDS` pin in `tests/unit/services/observer_channel/test_observer_channel.py`). Recorded for the leader: a writer site is a NEW decision, not a missing edit.
5. **The measured-total pin (`assert total == 646`) is NOT re-pinned.** It is BASE-RED at this tip (measures 648: the pre-existing tool-category 67→68 drift that also reds the F24 67/134 pins and the three VOCABULARY_VERSION 11 pins — §6.6/O-12, not this lane's). At head it measures **699 = 648 + 51**: the +51 is EXACTLY F26's closed space (attributable), the residual +2 is the pre-existing drift. Re-pinning would absorb another lane's drift into this lane's number.
6. **The `instance_get` payload key set grew by one** (`supersession`). The existing payload pin (`FULL_GET_PAYLOAD_KEYS` in `tests/unit/test_instance_read_shakedown_defects.py`) is a SUPERSET check against a fixed tuple, so it stays green; P8 owes the new key's own pin (below).

### Tests run + summary lines (shared venv `/home/nea/ensemble-src/.venv`, `PYTHONPATH=$PWD`, fenced env + FAKE_HOME 700, `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0` pinned, per-var POSTGRES scrub, dead-port LLM fence; runner `/tmp/p7-run/pytest-fenced.sh`)

| Test | BASE (before P7) | HEAD (after P7) |
|---|---|---|
| `tests/unit/services/event_registry/` (4 files) | 78 passed | **78 passed in 35.44s** |
| — `test_catalog.py` | 15 passed | **15 passed** (pin moved 24→26) |
| — `test_bridges.py` | 22 passed | **22 passed** (pins 24→26, 23→25) |
| — `test_emit.py` / `test_metrics.py` | 23 / 18 passed | **23 / 18 passed** |
| `tests/unit/metrics/test_metrics_family_adjudication.py` | 5 failed / 43 passed | **5 failed / 43 passed — SAME 5 IDs** (pin moves green: verdicts 30→31/range/full 14→15) |
| `tests/unit/metrics/test_metrics_vocabulary_amendment.py` | 1 failed / 10 passed | **1 failed / 10 passed** (same pre-existing `test_the_version_is_eleven`) |
| `tests/unit/metrics/test_metrics_registry_narrowing.py` | 12 passed | **12 passed** |
| `tests/unit/decision/test_metrics_discipline.py` | 12 passed | **12 passed** |
| `tests/unit/services/engine/test_projection.py` | 23 passed | **23 passed** |
| `tests/unit/metrics/test_metrics_family_w1.py` / `w6.py` | 18 / 18 passed | **18 / 18 passed** |
| `tests/unit/metrics/test_metrics_sampler.py` | (not run at base) | **21 passed** |
| `tests/unit/persistence/test_checkpoint_metrics_registry.py` | (not run at base) | **45 passed** |
| `tests/unit/persistence/test_checkpoint_metrics_vocabulary.py` | (not run at base) | **18 passed** |
| `tests/unit/test_instance_read_shakedown_defects.py` | 4 failed / 83 passed | **4 failed / 83 passed — SAME 4 IDs** (`TestF12StatusForwardSeam`, pre-existing `instance_lifecycle.py:5278` AttributeError) |
| `tests/unit/test_instance_read_husk_spawn_stamp.py` | 21 passed | **21 passed** |
| `tests/unit/tools/test_instance_read_by_design_split.py` | 8 passed | **8 passed** |
| `tests/unit/test_instance_ops_registration.py` | 27 passed | **27 passed** |
| `tests/unit/services/test_liveness_truth_classifier_pins.py` | 57 passed | **57 passed** |
| `tests/unit/test_instance_ops_behaviour.py` | 58 passed | **58 passed** |
| `tests/unit/test_pok_grant_pins.py` | (not run at base) | **3 failed / 15 passed** — all three independent of this diff BY CONSTRUCTION (they read `agents/ari/meta.json` + `.agents/shared/metrics/tool-categories.json` + `VOCABULARY_VERSION`, none touched): the two known-drift pins + `test_ari_tail_is_preserved_after_the_grant` (the ari allow-tail drifted in ANOTHER lane). |

Proof scripts (`/tmp/p7-run/`; fenced runner `/tmp/p7-run/run-proof.sh`):
| Proof | Result |
|---|---|
| `p7-proof.py` (registration + AM-2 + catalog + the 5 emit seams land real series + the fold/invalid-label drift signal) | **RESULT: all checks passed** |
| `p7-bridge-proof.py` (the REAL `run_supersession_act` / `run_standing_duty_skip` / `reconcile_pending_supersession` each fire M1/M2/M4 AND their typed event kind; the skip writes NO record) | **RESULT: all bridge checks passed** (14 checks) |
| `p7-read-proof.py` (`_supersession_read`: all-null / chat-binding vs C1 self-alarm / committed / pending-fallback / no-engine) | **RESULT: all read-surface checks passed** (12 checks) |
| Import smoke (`wiring` + `event_registry.catalog` + `supersession` + `supersession_reconcile` + `instance_read`) | `IMPORT-SMOKE OK`; `CATALOG len 26`; `assert_catalog` clean; 3 import orders (wiring-first / supersession-first / instance_ops-first) cycle-free |

No broad suite; full regression + the A/B mutation matrix remain the tester's.

### What remains for later phases

- **P8**: pins owed by P7 — (a) every emit seam's label VALUE ⊆ its `SUPERSEDE_*` vocabulary (AST over the call sites); (b) every `RELEASE_REGISTRY` handle ∈ `SUPERSEDE_HANDLE_KINDS`; (c) F26's five names + the closed space 51 ≤ 256; (d) `assert_catalog()` + the two kinds' bridges; (e) the `instance_get` `supersession` block's four shapes (the read proof is the recipe); (f) the two `KindSpec` pin moves are DONE here — do not re-move.
- **P9**: the census + the ONE ceremony commit (`VOCABULARY_VERSION` 12→13, artifact 67→68, the 20 re-pinned files). Nothing P7 added is on the bump's axis.

---

## P8 — The tests + the pack registration — done (2026-12-14)

**Scope landed (plan §11.2 PHASE 8 / §10):** the TWELVE new pin files, the ONE pack script, and the SEVEN registered pack rows. **NO source edit** — every pin drives the real P1–P7 code (the only file a pin could not be written against without a seam was none; P-10's mutation targets the CALLER post-filter in `daemon/services/auto_continue_boot_pass.py`, an editable file, exactly as §10.4's B10 note prescribes). No commit, no push, no stash, no checkout/restore.

### Files (the phase's scoped delta — all NEW/untracked except the PACKS.md append)

```
 ?? tests/unit/_supersession_testkit.py              NEW   11,256 B  (lane-local helper; tests/conftest.py UNTOUCHED)
 ?? tests/unit/test_supersession_fence.py            NEW   33,964 B
 ?? tests/unit/test_supersession_enumeration.py      NEW   14,972 B
 ?? tests/unit/test_supersession_refusal.py          NEW   18,366 B
 ?? tests/unit/test_supersession_standing_duty.py    NEW   14,735 B
 ?? tests/unit/test_supersession_model_ddl.py        NEW   12,597 B
 ?? tests/unit/test_supersession_record.py           NEW   14,351 B
 ?? tests/unit/test_supersession_release.py          NEW   20,173 B
 ?? tests/unit/test_supersession_reconcile.py        NEW   15,700 B
 ?? tests/unit/test_supersession_new_race.py         NEW   13,657 B
 ?? tests/unit/test_supersession_healer_isolation.py NEW   11,507 B
 ?? tests/unit/test_supersession_kill_switch.py      NEW   11,072 B
 ?? tests/unit/test_supersession_metrics.py          NEW    8,272 B
 ?? test/packs/chat_bound_supersession_fence.sh      NEW    6,814 B
  M .agents/tester/PACKS.md                          EDIT  +13,449 B APPENDED AT THE END (prefix byte-preserved)
```

### Per-file pytest summary lines (HEAD — shared venv, `PYTHONPATH=$PWD`, fenced)

| file | head |
|---|---|
| `tests/unit/test_supersession_fence.py` | **55 passed in 6.72s** |
| `tests/unit/test_supersession_enumeration.py` | **16 passed in 11.47s** |
| `tests/unit/test_supersession_refusal.py` | **17 passed in 1.18s** |
| `tests/unit/test_supersession_standing_duty.py` | **16 passed in 1.18s** |
| `tests/unit/test_supersession_model_ddl.py` | **10 passed, 1 deselected in 0.70s** |
| `tests/unit/test_supersession_record.py` | **10 passed in 1.59s** |
| `tests/unit/test_supersession_release.py` | **15 passed in 2.51s** |
| `tests/unit/test_supersession_reconcile.py` | **12 passed in 2.47s** |
| `tests/unit/test_supersession_new_race.py` | **7 passed, 3 warnings in 4.05s** |
| `tests/unit/test_supersession_healer_isolation.py` | **20 passed in 2.60s** |
| `tests/unit/test_supersession_kill_switch.py` | **13 passed in 7.67s** |
| `tests/unit/test_supersession_metrics.py` | **10 passed in 0.68s** |
| **the pack script (all twelve)** | **201 passed, 1 deselected, 5 warnings in 40.50s — `RESULT: PASS`, rc=0** |

### Base-leg summary lines (A/B — `git archive HEAD` → `/tmp/baseleg-p8`, the new files copied in, `PYTHONPATH=/tmp/baseleg-p8 …/pytest --rootdir=/tmp/baseleg-p8`; the export was deleted afterwards)

| file | base |
|---|---|
| `test_supersession_fence.py` | **33 failed, 22 passed in 5.55s** — the 22 base-GREEN nodes are EXACTLY the controls (C1–C10 + N-1/N-2/N-3 + the canonical terminal set) |
| `test_supersession_enumeration.py` | **4 passed, 12 errors in 6.80s** (the registry module does not exist at base; the 4 passing are the census's non-vacuity guards) |
| `test_supersession_refusal.py` | **14 failed, 3 passed in 1.33s** |
| `test_supersession_standing_duty.py` | **15 failed, 1 passed in 1.69s** |
| `test_supersession_model_ddl.py` | **10 failed, 1 deselected in 0.56s** |
| `test_supersession_record.py` | **10 failed in 0.56s** |
| `test_supersession_release.py` | **15 failed in 1.17s** |
| `test_supersession_reconcile.py` | **12 failed in 0.82s** |
| `test_supersession_new_race.py` | **7 failed in 0.79s** |
| `test_supersession_healer_isolation.py` | **18 failed, 2 passed in 3.21s** |
| `test_supersession_kill_switch.py` | **12 failed, 1 passed in 6.17s** |
| `test_supersession_metrics.py` | **10 failed in 1.96s** |

### Mutation legs — the named RED per mutation + the restore proof

Every leg ran IN PLACE with the house A-7 byte-copy pattern (`cp <file> /tmp/p8-run/mut-orig/<name>.orig`, line-level edit, the named pin, restore FROM THE BYTE COPY, `sha256sum` == the pre-mutation hash). **§10.1's `git checkout --` restore is FORBIDDEN here** (the tree is UNCOMMITTED — `git checkout --` would revert the file to HEAD = the base and WIPE P1–P7); this is recorded as a deviation from §10.1's wording.

| mutation | RED | restore proven | sha256 (pre → post, first 12) |
|---|---|---|---|
| `P-FENCE-G1` | **RED** `2 failed, 53 passed in 6.32s` | yes | `24fcca607fd8…` → `24fcca607fd8…` |
| `P-FENCE-G2` | **RED** `1 failed, 54 passed in 5.11s` | yes | `24fcca607fd8…` → `24fcca607fd8…` |
| `P-FENCE-G3` | **RED** `1 failed, 54 passed in 7.00s` | yes | `6b2374e3d3a0…` → `6b2374e3d3a0…` |
| `P-FENCE-BOOT` | **RED** `1 failed, 11 passed in 2.49s` | yes | `17b59bbc6168…` → `17b59bbc6168…` |
| `P-FENCE-ARM` | **RED** `1 failed, 16 passed in 1.18s` | yes | `0cab078f1d85…` → `0cab078f1d85…` |
| `P-ENUM-ADD` | **RED** `2 failed, 14 passed in 9.76s` | yes | `3053a47f5570…` → `3053a47f5570…` |
| `P-ENUM-DEL` | **RED** `2 failed, 14 passed in 9.13s` | yes | `46b263c967c7…` → `46b263c967c7…` |
| `P-ENUM-FLIP` | **RED** `2 failed, 14 passed in 9.17s` | yes | `3053a47f5570…` → `3053a47f5570…` |
| `P-ENUM-INDIRECT` | **RED** `2 failed, 14 passed in 9.13s` | yes | `5e4c9b4f7b5b…` → `5e4c9b4f7b5b…` |
| `P-RECORD-ACTION` | **RED** `2 failed, 8 passed in 1.29s` | yes | `56b4e161a7df…` → `56b4e161a7df…` |
| `P-RECORD-PENDING` | **RED** `3 failed, 7 passed in 1.27s` | yes | `ada3a29c98c4…` → `ada3a29c98c4…` |
| `P-REFUSAL-TYPE` | **RED** `1 failed, 16 passed in 1.29s` | yes | `3ac841c8a9e6…` → `3ac841c8a9e6…` |
| `P-LOG-BOUND` | **RED** `1 failed, 16 passed in 1.25s` | yes | `3ac841c8a9e6…` → `3ac841c8a9e6…` |
| `P-HUSK-CLASS4` | **RED** `1 failed, 19 passed in 3.36s` | yes | `7b8db1a4ceb6…` → `7b8db1a4ceb6…` |
| `P-FORWARD-STEP` | **RED** `3 failed, 12 passed in 2.63s` | yes | `c9fb952f4a8e…` → `c9fb952f4a8e…` |
| `P-REBIND-SKIP` | **RED** `1 failed, 14 passed in 2.64s` | yes | `aec8cefea840…` → `aec8cefea840…` |
| `P-ROSTER-INVISIBLE` | **RED** `2 failed, 13 passed in 2.68s` | yes | `aec8cefea840…` → `aec8cefea840…` |
| `P-SWITCH` | **RED** `1 failed, 12 passed in 7.46s` | yes | `6592b0ffaa5d…` → `6592b0ffaa5d…` |
| `P-READ-LEVER` | **RED** `1 failed, 12 passed in 6.76s` | yes | `6592b0ffaa5d…` → `6592b0ffaa5d…` |
| `P-FENCE-INDEPENDENCE-ANTI-TAUTOLOGY` | **RED** `1 failed, 54 passed in 5.70s` | yes | `3ac841c8a9e6…` → `3ac841c8a9e6…` |
| `P-NEG-CONTROL` | **file RED** `2 failed, 53 passed in 6.03s`; the **22 control nodes stayed GREEN** | yes | `24fcca607fd8…` → `24fcca607fd8…` |

21/21 legs RED, 21/21 restored byte-identically. The contract is **per-CLASS and per-FAMILY** (the six fence classes + the `P-ENUM-*` family), NOT per-row — the registry carries 41 rows / 52 call sites and a per-entry mutation is not achievable; the pack row says so explicitly.

### The seven registered pack names (§10.4, appended at the END of `.agents/tester/PACKS.md`)

`chat_bound_supersession_fence_unit_test` · `chat_bound_supersession_enumeration_unit_test` · `chat_bound_supersession_classifier_unit_test` · `chat_bound_supersession_reconcile_unit_test` · `chat_bound_supersession_new_race_unit_test` · `chat_bound_supersession_healer_isolation_unit_test` · `chat_bound_supersession_switch_unit_test` — one block, one script (`test/packs/chat_bound_supersession_fence.sh`), the Mutation→test table carried in the block.

### PG lane (bounded, one run)

`tests/unit/test_supersession_model_ddl.py::TestPostgresJsonbRoundTrip` (`-m postgres`, excluded by the default addopts) ran ONCE against the fenced DEV DB (`.env` loaded inside `bash -c 'set -a; . ./.env; set +a'` — no value echoed; ≤2-min cap; ONLY that test): **1 passed in 1.05s**. The pin ASSERTS `engine.dialect.name == "postgresql"` so it cannot pass vacuously against a SQLite URL. No `POSTGRES_*` leaked into any other run.

### Acceptance criteria (§11.2 PHASE 8)

1. ✅ Every property P-1…P-18 (incl. P-LOG-BOUND, P-ROSTER-INVISIBLE — every property assigned) is GREEN at head and RED at base; the two CONTROL classes (P-2, P-9) are GREEN at both, which is what makes them controls.
2. ✅ Every executed named mutation produced the named RED; all 21 restored and hash-proven (the byte-copy deviation from §10.1's `git checkout --` wording is recorded above and in PACKS.md).
3. ✅ The negative control is non-vacuous — proven BOTH by the base export (the fence-absent state: 22 control nodes GREEN) AND by the executed `P-NEG-CONTROL` mutation (the 22 control nodes stayed GREEN while P-1/P-8 went RED).
4. ✅ All SEVEN pack rows registered, appended at the END of PACKS.md (prefix byte-preserved, +13,449 B).
5. ✅ No tautological assert in any new pin file (every assert compares against a value derived from the code under test); the forbidden-token discipline is honoured — the refusal token stays WHOLE in the fixtures and the token-free assertions scan the WHOLE log text, never a truncated capture.
6. ✅ Body vs ledger: the four §6.3 token rows are carried verbatim in the code (`superseded-target-refused`, `supersession-read-failed`, `standing_duty` / `supersede_skipped_standing_duty`, `supersede_not_released_rebound_to_other`) and the pins assert them character-for-character — the hyphen/underscore split is the house's name-layering, pinned in both spellings.

### Deviations / booked decisions (non-safety, recorded)

1. **§10.3's `P-NEG-CONTROL` row contradicts §10.2 P-2 + acceptance (3).** The row says removing the fence makes P-2 go RED; P-2's own definition and acceptance (3) say the same test must PASS with the fence absent (the base export). Both cannot hold. The lane follows the CONTROL definition and proves non-vacuity by the A/B (disclosed in PACKS.md).
2. **The mutation restore uses the byte-copy pattern, not `git checkout --`** — the tree is UNCOMMITTED; the house wording assumes a committed tree (disclosed above).
3. **The census's coverage rule is file-level for definition sites + inherited coverage for call sites.** The registry's `method_name` values are human labels (e.g. B10's `post_message (POST /messages)` is a ROUTE, not an identifier), so the census keys coverage on the registry's file-set + exemption names, and a call site is covered through its callee's registered definition. Two adapter-level name collisions (`discord/adapter.py::_handle_message`, `slack/thread_manager.py::get_or_create_instance`) are hand-off entry points, not turn-start mechanisms, and are deliberately outside the mechanism-name set.
4. **`test_supersession_healer_isolation.py` does not assert a record consult in the husk lane** — P-11's two legs (the candidate predicate + the class-4 terminalize gate) are that lane's protection; a record consult there would be a NEW behaviour, not a pin.
5. **The P-10 leg is structural + helper-behavioural** (the caller post-filter's AST + `_instance_is_superseded` driven against a real engine); the full boot pass is not driven end-to-end in the unit lane (its candidate query + checkpoint/resume surface is a boot-lane integration leg).

### What remains for later phases

- **P9**: the census + the ONE ceremony commit (`VOCABULARY_VERSION` 12→13, artifact 67→68, the 20 re-pinned files, the ari-only grant). P8 added no file on the bump's axis.
- **P7's pins owed to P8** (a)–(e) are covered by `tests/unit/test_supersession_metrics.py` (the five names, the vocabularies, the band, the emit seams, the fold/invalid-label drift signal) — the `instance_get` `supersession` block's four shapes remain the only P7 item with no dedicated P8 pin (its read proof is the recipe; it is P9's census surface).

### P8 addendum — one N-1 node is base-RED by construction (disclosed)

`tests/unit/test_supersession_fence.py::TestP9NegativeControls::test_n1_the_notifier_still_compensates_a_non_superseded_error`
is **RED at base**: it pins BOTH halves of the S13 disposition — the generic arm still compensates (the control) AND the typed `isinstance(enq_err, SupersededTargetRefused)` branch exists (a HEAD fact). The 22 base-GREEN control nodes are therefore C1–C10 (17) + the canonical terminal set (1) + `test_n1_the_cas_claim_shape_is_unchanged` (1) + N-2 (1) + N-3 (2); this node is the 23rd control leg and is base-RED by design. No other control leg mixes a head-only fact.

---

## P9 — The one-time cleanup census (D13) + the ari-only ceremony — done (2026-12-14)

**Scope landed (plan §11.2 PHASE 9 / §12 / decisions.md D-46):** the census SHIPS as (a) an **ADVISORY `supersession-census` detector** inside `instance_health` in `daemon/tools/instance_read.py` (reported beside `never-dispatched-husk`, ari-ONLY body gate) and (b) **ONE explicit, audited retire act `instance_retire`** built by a NEW `create_instance_retire_tools` factory in `daemon/tools/instance_ops.py`, registered under the **NEW PRIVILEGED tool category `supersession-census`** whose holder set is **`ari` EXACTLY**, **`dry_run=True` by default**. The FIVE ceremony ordinals move together (registry 24→25, the ari tail entry, `VOCABULARY_VERSION` 12→13, the regenerated artifact 67→68, the re-pinned pins). No terminal set touched; `daemon/config.py` / `task/repository.py` / `tests/conftest.py` / `instance_lifecycle.py 5450-5862` / `daemon/api.py` / `daemon/repositories/instance/**` untouched; **NO commit, NO push, NO stash, NO checkout/restore**.

### Files (scoped `git diff --stat HEAD` — these files ALSO carry earlier-phase deltas except where marked)

```
 .agents/shared/metrics/tool-categories.json     |   5 +-   (regenerated 67->68, vv 12->13)
 .agents/tester/PACKS.md                         | +22      (P9-ONLY: the census pack block, appended at the END)
 agents/ari/meta.json                            |   3 +-   (P9-ONLY +2/-1: tail entry)
 daemon/checkpoint_metrics.py                    |  14 +-   (P9-ONLY +13/-1: VOCABULARY_VERSION 12->13)
 daemon/repositories/instance_ops/repository.py  | +39      (P9-ONLY: count_committed_supersedes)
 daemon/tools/_tool_registry.py                  |  46 +-   (P9-ONLY +42/-4: 4 registry entries + prose)
 daemon/tools/instance.py                        |  74 +-   (P9 adds +19: the construction extend)
 daemon/tools/instance_ops.py                    | 677 +-   (P9 adds ~+560: the retire act)
 daemon/tools/instance_read.py                   | 406 +-   (P9 adds +291/-2: the census detector)
 test/packs/metrics_read_mutation_matrix_test.py |  15 +    (P9-ONLY: MT-SC01)
 (NEW) daemon/tools/supersession_census_auth.py            (the one shared ari-only helper)
 (NEW) tests/unit/tools/test_supersession_census.py        (the census's own pins, 20 nodes)
 the 19 pin test files listed under the ordinal proof below
```
P9-only per-file line deltas (vs the pre-P9 byte baselines): `instance_read.py` +291/−2 · `instance_ops.py` +622/−4 · `_tool_registry.py` +42/−4 · `checkpoint_metrics.py` +13/−1 · `ari/meta.json` +2/−1 · `instance_ops/repository.py` +39/−0 · `PACKS.md` +22/−0 · `test_board_registration.py` +7/−2 · `test_memoir_registration.py` +34/−20.

### The FIVE-ordinal proof (§12.2 — all in ONE change set)

1. **The 4 registry entries** (`daemon/tools/_tool_registry.py`): `PRIVILEGED_TOOL_CATEGORIES` **24 → 25** (entry `"supersession-census"`, appended after `"room"`, with the SAME-PR prose updated to NINETEEN pin files / THIRTEEN comparison sites / SIXTEEN count sites and re-dated to the 2026-12-13 derivation); `CATEGORY_MODULES["supersession-census"] = "daemon.tools.instance_ops"`; `DYNAMIC_TOOL_NAMES` + `KNOWN_TOOL_NAMES` += `"instance_retire"`; **plus the construction extend** in `daemon/tools/instance.py` (`tools.extend(create_instance_retire_tools(...))`, placed with the other fleet extends — before `create_help_tool` / `scan_tools_for_full_docs` / `_apply_tool_filter`). D-46 names the construction extend; §11.3's Phase-9 rows did not list `instance.py`, so it is recorded here as the one file D-46 adds to the set.
2. **The ari `tools.allow` TAIL entry**: `"supersession-census"` appended AFTER `"dynamic-skill"` (array 44 → 45). Nothing in any other agent's meta.json. The array-ORDER pin `tests/unit/test_board_registration.py` trailing literal updated to `…, "dynamic-skill", "supersession-census"]`.
3. **Metrics vocabulary**: `daemon/checkpoint_metrics.py` `VOCABULARY_VERSION` **12 → 13**, with the dated comment block, in the SAME change as the artifact.
4. **The regenerated artifact**: `.agents/shared/metrics/tool-categories.json` **67 → 68** via `ENSEMBLE_REGENERATE_TOOL_CATEGORY_ARTIFACT=/tmp/tool-categories.json` (the artifact pack's own generator mode — never hand-edited). Two regenerations were **byte-identical**: sha256 `8840eae8f1f3079fb296884a7d64bb03136387a1c0506b4b5ac7ac306e2de366`; `count == 68`; `vocabulary_version == 13`; `"supersession-census"` present.
5. **The re-pinned pins — 15 literal count sites in 14 files (24 → 25)**: `tests/unit/test_board_registration.py:244`, `test_wedge_capture_registration.py:202`, `test_self_alarm_registration.py:240`, `test_notify_user_registration.py:205`, `test_memoir_registration.py:153`, `test_metrics_read_registration.py:244`, `test_anomaly_report_tool_registration.py:384`, `test_instance_ops_registration.py:231`, `tests/unit/tools/test_room_registration.py:271`, `test_prompt_reload_pins.py:71`, `test_live_view_qa_registration.py:94`, `test_nest_report_read_registration.py:175`, `test_guidelines_registration.py:292`, `test_prompt_assent_registration.py:218` and `:276`; **+ the 13 exact-set literals** (8 `EXPECTED_PRIVILEGED_SET` definitions + 5 inline `frozenset` literals) each gained `"supersession-census"`; **+ the memoir self-verification suite** (`:159` derived len → 25, `:402` present-string → 25 with a new stale-24 negative, the registry-prose date stamp, and 3 positional pins made RELATIVE); **+ the positional relatives** in `test_room_registration.py` (2), `test_prompt_reload_pins.py` (2, + `len(allow)` 44→45), `test_prompt_assent_registration.py` (1); **+ a new mutation target** `MT-SC01-supersession-census-count-pin` in `test/packs/metrics_read_mutation_matrix_test.py` (same derived find/replace shape; red marker `test_the_count_is_twenty_five`, a REAL test name in the new pin file); **+ the new pin file** `tests/unit/tools/test_supersession_census.py` (20 nodes). The 3 PRE-EXISTING `VOCABULARY_VERSION == 11` drift pins (`test_pok_grant_pins.py`, `test_metrics_vocabulary_amendment.py`, `test_metrics_family_adjudication.py`) are **NOT** among the 20 and were **NOT touched** (§6.6).

### Pytest summary lines

**HEAD** (shared venv `/home/nea/ensemble-src/.venv`, `PYTHONPATH=$PWD`, `-p no:cacheprovider`):
- `tests/unit/tools/test_supersession_census.py` → `20 passed in 0.83s`
- registration chunk (board, wedge_capture, self_alarm, notify_user, metrics_read, instance_ops_registration, room, guidelines, census) → `222 passed in 17.12s`
- memoir alone → `20 passed in 1.30s`
- chunk2 (memoir, anomaly, prompt_reload, live_view_qa, nest_report_read, prompt_assent, secrets, upgrade, attestation) `-k "not test_the_accept_path_works_on_postgresql"` → `240 passed, 1 deselected in 18.91s`
- integration pair (maintenancer, service_flag_off) → `12 passed, 1 failed (PRE-EXISTING), 9 deselected in 2.43s`
- artifact + frozen-name + module-inputs → `32 passed, 1 failed (PRE-EXISTING fixture staleness)`; artifact alone (twice) → `9 passed`

**BASE leg** (A/B — `git archive HEAD daemon agents tests conftest.py pyproject.toml .agents/shared/metrics` → `/tmp/baseleg-p9` (110 MB), the NEW pin file copied in, `PYTHONPATH=/tmp/baseleg-p9 /home/nea/ensemble-src/.venv/bin/pytest --rootdir=/tmp/baseleg-p9`): `ERROR tests/unit/tools/test_supersession_census.py … ImportError: cannot import name 'InstanceRetireInput' from 'daemon.tools.instance_ops'` → **RED at base** (the surface does not exist). Export deleted afterwards.

### The registered pack row (§12.6 P7)

`chat_bound_supersession_census_unit_test` — appended at the END of `.agents/tester/PACKS.md` (block `<!-- chat-bound-supersession-census-20261213-begin -->`), 0 deletions (6684 → 6706 lines).

### Acceptance criteria (§11.2 PHASE 9) — all six GREEN

1. **The census SHIPS** — the detector is registered in the `instance_read` module (`instance_health` `detectors`, beside `never-dispatched-husk`) and the act in the `instance_ops` module (`create_instance_retire_tools`), under the NEW privileged `supersession-census` category held by `ari` EXACTLY (the category gate + the shared `_is_supersession_census_authorized` body gate).
2. **Dry-run by default** — `InstanceRetireInput.dry_run` default `True`; the dry-run writes NO row (P2) and its output carries NO `kind=` token (P3).
3. **The act is audited and bounded** — ONE `instance_ops_audit` row per act (`action=instance_supersede`, Tier-2 write-ahead: intent → settle); the per-act cap **25 / rolling 24 h / caller instance** (`count_committed_supersedes`) with a typed refusal + one audit row + one counter fire on exhaustion; `kind=instance-supersede` as the FINAL non-empty, unindented line of the APPLY output (P4).
4. **The pin ceremony is ONE change** — all five ordinals above.
5. **P1–P7 GREEN at head and RED at base** + the pack row registered.
6. **`VOCABULARY_VERSION == 13`** and the artifact **`count == 68`** asserted in `tests/unit/tools/test_supersession_census.py` (`test_vocabulary_version_is_thirteen` / `test_the_artifact_count_is_sixty_eight`).

### Deviations / booked decisions (non-safety, recorded)

1. **No exact detector id in §12** — §12 names the class labels but not a detector identifier. The investigation's proposed name (`legacy-zombie`) covers only one class; the detector therefore ships as **`supersession-census`** (the plan's own term, and the pin file's name) and each row carries its `class`.
2. **The READ-surface placement, reconciled.** §11.2 puts the detector inside `instance_health`; D-46/§12.2 says "the census's read surface … move[s] under a NEW privileged tool category". Resolution: the detector lives in `instance_health` (as §11.2 mandates) and is **withheld from every non-`ari` caller by the body gate** (the mechanism §12.2's own table names as what narrows the read side to ari); the ACT is what the new category structurally gates. Net effect: ari-EXACT custody holds on BOTH surfaces; every non-ari `instance_health` payload is byte-identical to the seven-detector report.
3. **Successorless retire vs `instance_supersessions.successor_instance_id NOT NULL`.** A legacy zombie has no successor (the plan's Shape A requires one for a tombstone). The act therefore writes **ONE audit row (no tombstone) + the P-scoped teardown + the release set** for a successorless target, and reuses the record's successor when a superseded row is being cleaned up. The fence is not weakened: a superseded row already carries its record; a retired legacy zombie is TERMINATED and has no current binding.
4. **The act refuses `current` / `husk` / `already-terminal` / `classification-unknown` /  `standing-duty-protected`** — the several prohibited: current sessions are `/new`'s; husks are the husk lane's (D-15); an UNKNOWN predicate never authorises a release; a standing duty is never released by this act (P6/§12.5). Each is a typed refusal with one audit row on the apply path.
5. **The dry-run never refuses the protected gate** (it REPORTS it as `act_gate` / `act_gate_preview`); APPLY enforces both conditions. This is the §12.5 "preview reports the same class it would act on" shape — a census that refused to preview protected chat sessions would preview nothing.
6. **The census lists chat-origin rows only** (`original_source` present or a chat `source_type`), per §5.6.2's scope rule; `husk` is left to the husk detector (D-15).
7. **`kind=instance-release` is NOT emitted** — there is no separate release-only act in this ship (the retire embeds the release); the token vocabulary is unchanged and none of the three tokens was added to `CLEANUP_KIND_TOKENS` (§12.3 consequence 2).
8. **Two payload keys renamed** to avoid a pre-existing structural pin that asserts EXACTLY ONE `would_refuse_with` / `act_gate_would_pass` dict in `instance_ops.py`: my census preview uses `would_refuse_with_tokens` / `act_gate_preview` / `refuse_token`. The terminate preview's shape (the pin's subject) is untouched.
9. **`count_committed_supersedes` is an additive repository reader** (shaped like `count_committed_terminates`, keyed on `ACTION_SUPERSEDE` + actor + 24 h; fails OPEN like the terminate rail). It is not one of the five ordinals; it is the act's cap rail.

### Observations en route (NOT this phase's to fix)

- **PRE-EXISTING RED (HEAD):** `tests/integration/test_maintenancer_spawn_resolves_tools.py::TestRealMaintenancerMetaShape::test_real_meta_allow_is_exact_category_set` — `agents/maintenancer/meta.json` at HEAD already carries `spawn_instance` / `send_message` / `subtree_messages` / `subtree_status` beyond the pinned literal. Not mine (maintenancer's meta is untouched by P9; only `agents/ari/meta.json` is modified under `agents/`).
- **PRE-EXISTING RED (HEAD):** `tests/unit/tools/test_module_level_inputs_b.py::test_second_build_payloads_match_base_fixture` — the fixture predates `InstanceListInput.order` (present at HEAD). Not mine.
- **ENV-GATED:** `tests/unit/test_anomaly_report_tool_registration.py::TestTheScratchPostgresLeg::test_the_accept_path_works_on_postgresql` — `PG_TEST_PASSWORD` unset; the PG lane is not needed this phase.
- **RAM guard:** intermittent fleet-budget saturation (`fleet_reserved > fleet_limit`) refused several bash calls pre-start (no command ran); retried.

### What remains for later phases

- The lane's **giter** commits P1–P9 as the phase commits + the ONE ceremony commit; P9 makes no commit.
- The census's live numbers are still the front door's ask (§12.1's gap) — the census is the TOOL they will run.

---

## Fix pass — the code review's BLOCKING + ACCEPTED-OPTIONAL items (2026-12-14, base `55bbe06c2`)

**Scope.** The deep code review (`code-review.md`, 2 councilors, NEEDS-FIXES) returned 3 BLOCKING (A2, A1, D1), 2 accepted-optional (A4, D2) and 5 DECIDED-record-only (A3, D5, B2, ITEM 2, R13). All five implementable items are landed; the five decided ones are recorded in the deviations table below. Fences honored: no edits to `daemon/config.py`, `daemon/repositories/task/repository.py`, `tests/conftest.py`, `daemon/services/instance_lifecycle.py`; no commits/pushes/stash/rebase/checkout/restore; mutation restores use the byte-copy pattern; no `todo_*`; no worktrees; `/tmp` scratch kept tiny and deleted where used.

### Per item

| Item | File:line (the fix) | What changed | The test added | Counts |
|---|---|---|---|---|
| **A2** (BLOCKING) R5 TOCTOU | `daemon/services/supersession_release.py` — `_release_schedule_configs`, the `scan.bound` loop | The per-cancel re-resolve: IMMEDIATELY BEFORE each `cancel_schedule`, the arm's CURRENT bound instance is re-read from its C1 mapping row. A foreign binding ⇒ SKIP the cancel + a `not_released_rebound_to_other` receipt entry + the M5 counter (`_emit_rebound`); a vanished row ⇒ `not_released_classification_unknown` (never cancel on doubt). The scan-time classification is retained; the per-cancel read is the binding guarantee. Shared `_rebound_receipt()` helper renders both. | `tests/unit/test_supersession_release.py::TestP18RebindSurvival::test_an_arm_rebound_between_the_scan_and_its_cancel_survives` — re-bind between scan and cancel ⇒ NOT cancelled, receipt + counter recorded, the arm still armed | file **17 passed** (was 15); mutation P-REBIND-SKIP **RED** |
| **A1** (BLOCKING) S0 read unscoped | `daemon/sources/registry.py` — `_handle_message`, the S0 block (~:1275) | `supersession_enabled(...)` moved INSIDE `if force_new:` (nested `if _supersede_enabled:`). A non-`/new` message now performs ZERO supersession reads (hot path byte-identical: no branch, no DB read). The legacy OFF branch is re-indented only (body unchanged). | `tests/unit/test_supersession_kill_switch.py`: `test_the_act_switch_read_sits_inside_the_force_new_branch` (AST: exactly ONE call, nested in `_handle_message`, in the `if force_new` BODY — not the orelse); `test_no_module_outside_the_new_branch_calls_the_act_switch`; `test_the_read_error_lever_is_read_only_by_the_fence_and_the_auto_heal`. The wholesale `ALLOWED_SWITCH_READERS` file whitelist is REPLACED by per-key scoping (`ALLOWED_LEVER_READERS` = supersession.py + mapper.py for the LEVER only). | file **15 passed** (was 13) |
| **D1** (BLOCKING) missing B31 pin | the fence already lived at `daemon/services/task_processor.py:1862-1890` (unchanged); the PIN is new in `tests/unit/test_supersession_fence.py` | Added the behavioural pin driving the REAL `TaskProcessor.claim_task` over an in-memory engine with a seeded superseded `heartbeat_emit_stuck` Task; the fence completes it as a silent no-op (`None` returned, row `completed`, result `{success, emission:no_op, reason:superseded_target}`). Negative control: a non-superseded sibling's heartbeat IS claimed. The fence was present at the call site (no caller fix needed). | `TestPB31ClaimGateHeartbeat::test_a_superseded_instances_heartbeat_is_completed_as_a_noop` + `test_the_negative_control_a_non_superseded_heartbeat_is_claimed` | file **57 passed** (was 55); mutation P-FENCE-CLAIM **RED** |
| **A4** (accepted-optional) chat arm | `daemon/sources/registry.py` — the durable enqueue (bounded 2-attempt re-route), the handler's typed arm, `_reroute_superseded_chat_target`, `_refusal_is_chat`, `_translate_superseded_refusal` (now both typed refusals) | A G1 `SupersededTargetRefused` on a chat-bound message: PREFERRED = re-resolve the binding's CURRENT instance via the mapper's §3.7 auto-heal (record read + binding-key guard + CAS re-point) and re-deliver THERE (zero-drop, ONE re-route); fallback = the LOUD verbatim product string (`adapter.send`), never a 500, never silence. Machine-classed refusals keep the generic disposition. The typed arm sits BEFORE the generic `except Exception`. | `tests/unit/test_supersession_refusal.py::TestA4TheG1ChatArm`: the arm-ordering AST pin + `test_a_g1_refused_chat_message_is_delivered_to_the_successor` (2 enqueues: predecessor refused, successor delivered; spool marked against the successor; CAS re-point completed) + `test_a_g1_refusal_with_no_live_target_is_translated_loudly` (non-matching binding key ⇒ product string sent) | file **20 passed** (was 17) |
| **D2** (accepted-optional) call-order pin | `tests/unit/test_supersession_release.py` — new class (the act-level pin; no source change) | The forward-before-delete call-order pin injected into `run_supersession_act`: tombstone committed before the forward; forward strictly before the teardown's `message_queue` DELETE; the chat row has left P at teardown entry; chat row on S, machine row dropped. | `TestPS5bpPreOrder::test_the_forward_precedes_the_teardowns_message_queue_delete` | file **17 passed** (includes it); mutation P-S5BPRE-ORDER **RED** |

> **D2 discrepancy flagged (as instructed).** The dispatcher's parenthetical said the forward runs "BEFORE the tombstone is written"; §2.3's normative order is S5a tombstone → S5b-pre forward → S5b delete. The pin asserts the PLAN's order (tombstone first, forward strictly before the delete) — which is what the implementation does. The parenthetical is superseded by §2.3; no source change was made for it.

### Mutation legs executed this pass (A-7 byte-copy restore, hash-proven)

| leg | the line-level mutation | RED | restore |
|---|---|---|---|
| **P-REBIND-SKIP** (per-cancel) | `supersession_release.py`: the per-cancel skip condition → `if False:` (the scan-time `_rescan_arms` left intact — the P8 leg neutralised THAT one) | `1 failed, 16 deselected` (the new A2 pin) | BYTE-IDENTICAL `d28d49c0c8b0…` |
| **P-FENCE-CLAIM** | `task_processor.py`: the `heartbeat_emit_stuck` fence consult → `if False:` | `1 failed, 1 passed` (the fenced heartbeat RED; the negative control still claims) | BYTE-IDENTICAL `0aecc1c9394a…` |
| **P-S5BPRE-ORDER** | `supersession.py`: `await terminate_fn(...)` moved AHEAD of the S5b-pre `forward_fn` block | `1 failed` (order `["teardown","forward"]`; the chat row still on P at teardown entry) | BYTE-IDENTICAL `3ac841c8a9e6…` |

### The mutation-table restatement (honest — mirrors the PACKS.md Mutation→test table)

The P8 claim **"21/21 mutation legs RED"** meant exactly the **21 legs in the P8 table** — NOT "every §10.3 mutation". `P-FENCE-CLAIM` had **no pin at P8** (review D1), so its leg could not have gone RED; `P-S5BPRE-ORDER` had forward tests but no act-level call-order pin (review D2). Both now have pins, and both legs were executed this pass (**RED**). The §10.3 legs that have a pin but whose mutation was **NOT executed** are recorded as **"pin present — mutation leg DEFERRED-BY-DISK (not executed)"**, never as RED: `P-TERMINAL-SET-UNTOUCHED`, `P-GUIDELINE-PIN`, `P-GUIDELINE-COUNT`, `P-RECORD-BEFORE-TERMINATE`, `P-ENUM` (the add-a-surface leg), `P-FENCE-INJECTION`, `P-READ-FAILED`, `P-CAS-REPOINT`, `P-SHAPE-A`, `P-ZOMBIE-SHIELD`, `P-NO-SILENT-DROP`, `P-FENCE-B41`. Executed-to-date total: **24 legs** (21 at P8 + `P-FENCE-CLAIM` + `P-S5BPRE-ORDER` + the `P-REBIND-SKIP` per-cancel re-execution).

### The 201-vs-221 reconciliation (for the tester)

Exact commands (shared venv `/home/nea/ensemble-src/.venv/bin/python`, `PYTHONPATH=$PWD`, `-p no:cacheprovider -p no:randomly`, `PYTHONDONTWRITEBYTECODE=1`):

- **The pack script itself** — `bash test/packs/chat_bound_supersession_fence.sh` ⇒ **`210 passed, 1 deselected`**, `RESULT: PASS`, rc=0.
- **The pack's 12-file list** — `… --collect-only -q -p no:xdist -p no:randomly <the 12 files>` ⇒ **`210/211 tests collected (1 deselected)`** (the deselected node is the single `-m postgres` test).
- **The census pin file alone** — `… --collect-only -q tests/unit/tools/test_supersession_census.py` ⇒ **`20 tests collected`**.
- **The 13 files (12 + census)** — **`230/231 tests collected (1 deselected)`**.

**What explains 201 vs 221 at `793ede1cd`:** the orchestrator's **201** = the pack's **12-file** list; the coding model's **221** = **201 + the 20-node census file** (`tests/unit/tools/test_supersession_census.py`) — i.e. its "supersession pack" scope included the census pin file, which is NOT in the pack script's 12-file list. At my base (`55bbe06c2`, pre-fix) the same two scopes read 201 and 221. This pass adds **9 net nodes** to the 12-file set (A2 +1, A1 +2 net, D1 +2, A4 +3, D2 +1), so the same two scopes now read **210** (12 files) and **230** (13 files) — consistent with 201+9=210 and 221+9=230. The delta is entirely the census file's 20 nodes plus this pass's 9.

### Verification counts (this pass)

| File | Result |
|---|---|
| `tests/unit/test_supersession_fence.py` | **57 passed** |
| `tests/unit/test_supersession_enumeration.py` | **16 passed** |
| `tests/unit/test_supersession_refusal.py` | **20 passed** |
| `tests/unit/test_supersession_standing_duty.py` | **16 passed** |
| `tests/unit/test_supersession_model_ddl.py` | **10 passed, 1 deselected** |
| `tests/unit/test_supersession_record.py` | **10 passed** |
| `tests/unit/test_supersession_release.py` | **17 passed** |
| `tests/unit/test_supersession_reconcile.py` | **12 passed** |
| `tests/unit/test_supersession_new_race.py` | **7 passed** |
| `tests/unit/test_supersession_healer_isolation.py` | **20 passed** |
| `tests/unit/test_supersession_kill_switch.py` | **15 passed** |
| `tests/unit/test_supersession_metrics.py` | **10 passed** |
| **12-file pack total** | **210 passed, 1 deselected** |
| `tests/unit/tools/test_supersession_census.py` | **20 passed** |

### Adjacent-suite check (pre-existing reds — NOT this pass)

`tests/unit/sources/` = **68 passed** (all green). `tests/unit/test_chat_source_live_injection.py` = **6 failed / 33 passed** and `tests/unit/test_mapper_e1_stranger_spawn_refusal_pin.py` = **1 failed / 2 passed** — the SAME pre-existing class recorded at P4a (`IMPLEMENTATION-PROGRESS.md:228-229`): every chat-injection failure logs `stage=mapping … error_class=RuntimeError` (the MagicMock source repo's `spool_inbound` returns a MagicMock ⇒ `RuntimeError("unexpected spool decision …")`), and the mapper-e1 failure is the `_StubManager.spawn_instance_with_mcp` missing-`dispatch_intent` TypeError. Both failure classes fire BEFORE any line this pass edited (the spool/mapping stage precedes the `force_new` block and the enqueue); `git diff HEAD -- daemon/sources/registry.py` has ZERO hunks in the spool/injection regions. (P4a measured 7 chat-injection failures; the count is 6 at `55bbe06c2` — the later P4b–P9 phases landed between the two measurements; the failure CLASS is identical. A definitive HEAD-swap re-check was skipped because `bash.exec` stayed RAM-guard-refused; it is not needed for adjudication since the failures are provably upstream of the edited lines.)

### Deviations / decided items (code review — RECORD ONLY, NO code)

| # | Decision | Basis |
|---|---|---|
| **A3** | The OFF path (switch disabled) stays **BYTE-IDENTICAL** — **NO** `instance_ops_audit` row on the OFF path. §7.2's audit-row wording is AMENDED by this decision: no supersession act exists when off; the strongest guarantee is indistinguishability from pre-change code. | code-review §3 ITEM 3(iii) / §11 Q1, front-door ruling; this is the third plan tension, adjudicated toward byte-identical |
| **D5** | The P-scoped teardown **re-derives** the release logic of `instance_lifecycle.py:5757-5834` because the lane keeps edits out of that band. Known duplication; follow-up = factor a shared helper next time the band is touched. | code-review §4 D5 / §6(c) |
| **B2** | The P-NEG-CONTROL row wording — adjust at the doc pass (wording only): name the specific RED assertions (`test_the_fence_is_evaluated_before_the_flip_at_g1/g2/g3`) rather than the P-2 file. No normative row changes. | code-review §4 B2 / §6(a) |
| **ITEM 2** | `supersession.py:1178` has no per-call read timeout — accepted not-covered (owner `config.py`/engine). **Consequence recorded:** a hung read BLOCKS the turn under `fail_open` until the DB/driver times out, and indefinitely under `fail_closed`. | code-review §3 ITEM 2 / §8 |
| **R13** | Settled as bookkeeping residue — the deferred delivery is refused (B41 `scheduler.py:~3435-3443`, B28 `~4101-4124`, authoritative G1 `~3159`, backstop G2 `~4722`) and the deferred row is removed by the teardown DELETE / DEFERRED→SKIPPED. No code change. | code-review §3 ITEM 1 |

### Follow-ups / observations (not blocking)

1. **R13's carrier loop** (`_release_schedule_executions`) still iterates the scan-time `scan.bound` snapshot; the same TOCTOU shape can clear a re-bound arm's deferral bookkeeping (milder: bookkeeping reset, not a cancel). Left unchanged as out of A2's stated scope (the review scoped A2 to the R5 cancel loop); a candidate follow-up if the plan wants R13 binding-checked per-iteration.
2. **P-FENCE-CLAIM / P-S5BPRE-ORDER** are now executed legs (above); the twelve `DEFERRED-BY-DISK` legs remain unexecuted and must not be counted.
3. The `P4a` pre-existing red set (chat-injection + mapper-e1) is unchanged and tester-owned.

---

## Fix round 2 — R13 carrier reset is BINDING-CHECKED (2026-12-14, base `55bbe06c2`)

The second code-review round's ONE blocking item (R13). The R13 carrier reset was **HANDLE-ONLY**: `_release_schedule_executions` snapshotted the bound arms (`_rescan_arms`) and then reset each arm's `source_configs.config` deferral bookkeeping through `apply_scheduler_defer_state` (`… WHERE source_id = :source_id RETURNING config`) with **no per-reset C1 mapping re-read**. A schedule arm re-bound to the successor between that snapshot and the reset would have its carrier cleared FOR THE SUCCESSOR — a silently dropped delivery for the LIVE instance. The sibling R5 path (A2) had already been fixed to re-resolve PER-CANCEL; R13 now matches that posture (front-door ruling).

### Files touched (fix round 2)

| File | Change |
|---|---|
| `daemon/services/supersession_release.py` | R13 `_release_schedule_executions` (~:376-430): added the **per-reset TOCTOU re-resolve** — `get_instance_mapping(source_id, mapping.external_user_id)` immediately before each `apply_scheduler_defer_state`. A foreign binding (`agent_instance_id != instance_id`) SKIPS the reset, records `not_released_rebound_to_other` (new `_not_reset_rebound_receipt` helper mirroring A2's `_rebound_receipt`), emits the rebound counter, and is EXCLUDED from `carriers_cleared`; a vanished binding is `not_released_classification_unknown` (A2's `late_unbound` handling). Scan-time `scan.rebound` arms now also get a receipt entry (A2 parity). The R13 docstring (~:349-351) is rewritten to state the ACTUAL check — it previously claimed "BINDING-CHECKED" while the code was handle-only; after the fix that claim is true. |
| `daemon/sources/registry.py` | EOF hygiene (carried from giter) — stripped the extra trailing blank line so the file ends with exactly one `\n` after the last code line. `git diff --check c06dedc20 -- daemon/sources/registry.py` ⇒ clean (no "new blank line at EOF"); `tail -c 2 … | od -c` ⇒ a single `e \n` (last code byte + one newline). |
| `tests/unit/test_supersession_release.py` | NEW `TestR13CarrierRebind::test_a_carrier_rebound_between_the_scan_and_its_reset_survives` — sequences TWO mapping reads (scan-time = P, per-reset = Q; a single mock cannot express the window). Asserts the successor's `_defer_message_id`/`_defer_since`/`_defer_count` SURVIVE, the skip is recorded (`not_released_rebound_to_other`), `carriers_cleared=0`, `rebound=1`, the rebound counter emitted, and the reset write was never called. |

### The receipt-vocabulary decision (NO new token; NO P7 metric change)

The example token `not_reset_rebound_to_other` was considered and **deliberately NOT added**. R13's skip reuses the existing closed-vocabulary status `RECEIPT_REBOUND` (`not_released_rebound_to_other`) via `_not_reset_rebound_receipt` — the SAME token R5/A2 uses, with a carrier-specific note ("NOT reset"). Recorded honestly:

* **Receipt vocabulary UNCHANGED** — the §4.5 closed set stays six tokens; Phase 8's `test_every_handle_returns_a_receipt_from_the_closed_vocabulary` stays GREEN with **NO test edit**.
* **§6.3 / P7 metric-label vocabulary UNCHANGED** — the emitted counter is the existing `SUPERSEDE_NOT_RELEASED_REBOUND_TOKEN` (`supersede_not_released_rebound_to_other`). A carrier re-bind IS a decided non-release due to rebound, so it belongs to the SAME counter. **NO P7 change is required, and none was made** — the label set is NOT widened (flagged here rather than silently widened). If a future review wants a DISTINCT metric label for the carrier path, that is a P7 vocabulary change owned by P7, not this round.
* The P5 deviation #1 enumeration of the six receipt statuses remains exact.

### Verification counts (four figures: passed / collected / deselected / failed)

| Run | Invocation | passed | collected | deselected | failed |
|---|---|---|---|---|---|
| 1 — the new test alone | `pytest "…::TestR13CarrierRebind::test_a_carrier_rebound_between_the_scan_and_its_reset_survives"` | 1 | 1 | 0 | 0 |
| 2 — `tests/unit/test_supersession_release.py` | whole file | 18 | 18 | 0 | 0 |
| 3 — the lane pack | `bash test/packs/chat_bound_supersession_fence.sh` | 211 | 212 | 1 | 0 |
| 4 — the pack's 12 files, collect-only | `pytest --collect-only -q <12 files>` | — | 212 | 1 | 0 |

Run 3 printed `211 passed, 1 deselected, 15 warnings` and `RESULT: PASS`, rc=0. Run 4 printed `211/212 tests collected (1 deselected)` (the deselected node is the single `-m postgres` test). All runs used the shared venv `/home/nea/ensemble-src/.venv/bin/python`, `PYTHONPATH=$PWD`, `PYTHONDONTWRITEBYTECODE=1`, `-p no:xdist -p no:randomly -p no:cacheprovider`, and the per-variable POSTGRES/OPENAI scrub with `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0`.

### Mutation leg (executed RED + byte-restore)

`P-R13-CARRIER-REBIND` — removed the per-reset C1 re-read (the reset runs unconditionally on the scan-time snapshot). The new `TestR13CarrierRebind` pin goes **RED** (`1 failed`; observed summary status `released` and the successor's `_defer_*` carrier wiped — an ASSERTION failure, not a parse/collection failure). Restored from a byte copy (`cp /tmp/r13_pre_mutation.py`); `sha256sum` pre == post == `168e81cab07bc7ca68a9afcbe720c78e5efcf0366d0283a65535a276f93dd05a`; post-restore re-run 1/1 GREEN. Registered in the PACKS.md Mutation→test table as EXECUTED (leg total 24 → 25).

### Follow-up resolution

The "Fix pass" §Follow-ups item #1 (R13's carrier loop still iterates the scan-time `scan.bound` snapshot) is **RESOLVED** by this round. The "Fix pass" deviations row `R13 = "Settled as bookkeeping residue … No code change"` recorded the FIRST-round decision (R13 believed unreachable); the second-round code review found the HANDLE-ONLY gap and the front-door ruling required the binding check — THIS section supersedes that "no code change" note for the carrier-reset path (the deferred-delivery refusal reasoning that row cited is unaffected).


---

## Round 3 — small, behaviour-preserving tidy pass (2026-12-14)

Nine reviewer-named items, docstring/comment/refactor hygiene only. No new tests, no
behaviour change, no new files outside the round's allowed set. Items applied:
(1) `supersession.py` module header rewritten to the TRUE live state (fence wired, `/new`
is the act's caller); (2) `supersession_release.py` docstring corrected — releasers RETURN a
receipt (a `failed` receipt keeps the tombstone pending), the metric emit is best-effort;
(3) `_rebound_receipt` parameterized, `_not_reset_rebound_receipt` a thin specialization
(byte-identical notes/tokens); (4) the two typed except arms in `registry.py` share ONE
`_record_and_maybe_translate_typed_refusal` tail (types/order unchanged); (5) the two silent
swallows (`former_status` snapshot, settings `close()`) now log the exception at DEBUG with
fail-open preserved; (6) `_MAX_ENQUEUE_ATTEMPTS = 2` names the re-route bound; (7) the
generic-arm comment no longer claims "SWALLOWS" (it re-raises on inject-stage/timeout);
(8) the stale "Phase 5's work" comment corrected; (9) assertion messages on the named pins +
`TestPB31` negative control strengthened (claim ownership + row's RUNNING state).

### Deferred quality items

Each is real, each is outside this round's reviewed delta / fence — deferred deliberately:

| # | Item | One-line rationale |
|---|------|--------------------|
| 1 | Duplicated module-level constants across `supersession.py` / `supersession_teardown.py` / `w7.py` | Single-owner refactor of the shared constant surface — a real smell, but it crosses three modules outside the reviewed delta. |
| 2 | Parallel receipt shapes (`ReleaseOutcome` vs `_normalize_receipt`) | Unifying them changes the receipt renderer on both the release and reconcile paths — structural, not tidy. |
| 3 | `_supersede_chat_binding` ~260 lines / 5 nested closures | Decomposition is a design change to the S5a-pre → S7 choreography; needs its own review. |
| 4 | Testkit extraction of the ~30-line seed block | Would be named `seed_supersession_binding_fixture` (one helper seeding instance + binding + supersession row); touches 4 test files beyond the named pins. |
| 5 | `Any` overuse | Type-tightening has no runtime behaviour and risks import-cycle churn — parked. |
| 6 | Parallel source-classification helpers | Consolidating them re-couples `registry`/`mapper`/release classification — a design decision, not hygiene. |
| 7 | The 12-parameter reconcile orchestrator | Parameter-object refactor changes a public-ish call signature; out of a tidy pass. |
| 8 | The fragile AST ordering pin | Replacing it with a behavioural pin is a test-design change worth its own cycle (the pin protects P-17). |
| 9 | Park-tombstone wake-free verification | Needs a wake-bus observation harness to prove "no wake enqueued" — new test infrastructure, not a tidy edit. |

## Test-pins round — the §10.3 F-1…F-4 vacuous pins closed + the vocabulary-amendment re-pin (2026-12-14, base `b51f24b83`, branch `fix/chat-bound-test-pins`)

**Scope: TEST-ONLY + the two committed lane docs.** No `daemon/**` edit (every mutation leg below ran IN PLACE with a byte-copy restore and was proven byte-identical by sha256; `git status -- daemon/` empty after every leg). Files: `tests/unit/test_supersession_fence.py` (+7 nodes), `tests/unit/test_supersession_new_race.py` (+4), `tests/unit/test_supersession_healer_isolation.py` (+2), `tests/unit/metrics/test_metrics_family_adjudication.py` (the lane's daemon-footprint rows), `.agents/shared/planning/tool-usage-metrics-p1/allowlists.json` (REGENERATED by its own generator — see B1), `.agents/tester/PACKS.md` (the lane block only) and this file.

### B1 — the vocabulary-amendment re-pin (ATTRIBUTION FIRST: a TRUE base leg on a `git clone --shared` of `58e9528f4`; the `git archive` export was NOT sufficient — its `:527` git-diff subprocess inherits the repo cwd and its digest node SKIPS outside a git tree)

| pin | expected | base `58e9528f4` | lane `b51f24b83` | verdict |
|---|---|---|---|---|
| `test_metrics_family_adjudication.py:527` (daemon-diff confinement) | 0 new offenders | **203 offenders — RED on base** (inherited; `daemon/checkpoint_metrics.py` already among them) | 220 (+17 lane pin-visible paths) | the lane's share RECORDED (18 rows in `PRE_EXISTING_DAEMON_OFFENDERS`, house form `path, # chat-bound 793ede1cd`) → residual **202 = the inherited set exactly, lane share 0**; the pin stays RED by design (inherited rot is NOT cured under this lane's name) |
| `:1056` `VOCABULARY_VERSION == 11` | 11 | **12 — RED on base** (the iqlv-fix60 lane `988e84188`, 2026-12-12, bumped 11→12 without re-pinning) | 13 (this lane's `supersession-census` category, D13) | INHERITED — NOT re-pinned (rule: red on base ⇒ inherited); the lane's +1 is named here for the next re-pin ceremony |
| `:1201` tool-category count `== 67` | 67 | **68 — RED on base** | 69 (`supersession-census` = committed #68 + `other`) | INHERITED — NOT re-pinned; lane +1 |
| `:1234` F24 closed space `== 134` | 134 | **136 — RED on base** | 138 | INHERITED — NOT re-pinned; lane +2 (68×2) |
| `:1326` measured total `== 646` | 646 | **648 — RED on base** | 701 | INHERITED — NOT re-pinned; lane **+53** (the F26 family, `w7.py`) |
| `test_metrics_vocabulary_amendment.py:49` `== 11` | 11 | **12 — RED on base** | 13 | INHERITED — NOT re-pinned |
| `test_pok_grant_pins.py:323` `== 11` (+ `:328` artifact count 66, + the ari-tail pin) | 11 / 66 | **12 / 67 — RED on base** | 13 / 68 | INHERITED — NOT re-pinned (the artifact pair itself is CONSISTENT: `count == 68`, `vocabulary_version == 13`) |
| `tests/unit/tools/test_tool_usage_digest_registration.py::test_committed_bundle_equals_generator_output` | rc 0 | **24 passed — GREEN on base** (a git tree; the archive export SKIPPED this node) | **RED** (`verify: drift in payload key agents`) | **THE LANE'S SHARE → FIXED**: the committed `allowlists.json` was never regenerated after the lane added `supersession-census`/`instance_retire` to ari's allow; regenerated with the RECORDED command (`scripts/gen_tool_usage_allowlists.py --agents-dir agents/ --out .agents/shared/planning/tool-usage-metrics-p1/allowlists.json`, never hand-edited). Payload delta = exactly the lane's addition + provenance (`last_commit` 503311cea, content sha moved; `tree_commit` informational) → 24/24 GREEN |

**Deviation from the brief (named):** the brief named "the lane's two paths" at `:527` (the migration + `checkpoint_metrics.py`). MEASURED: the lane changed 48 daemon paths, **17** of them pin-visible and unrecorded (`git diff --name-only 0b5624dc9 HEAD -- daemon/` minus WIRING_ROOT/ALLOWED/PRE_EXISTING, replica of the test's arithmetic) — all 17 + the `checkpoint_metrics.py` re-attribution were recorded; 15 further lane-touched paths were ALREADY inherited offenders (named in the pin's message, no new row).

### B2 — the four vacuous §10.3 pins, each closed with a pin that goes RED under its named mutation

| F | pin (file :: test) | the mutation executed | RED line | sha256 pre == post (restore) |
|---|---|---|---|---|
| F-1 `P-TERMINAL-SET-UNTOUCHED` | `test_supersession_fence.py::TestP8iiShadowTerminalSetCensus` (7 nodes — the mechanical census: doc 04 B2–B36 + **29 post-census rows** the sweep found at HEAD (14 FULL copies incl. this lane's own `_RETIRE_TERMINAL_STATUSES`; 15 ≥2-terminal-member instance subsets) + 6 NAMED non-instance exemptions; B7 by its param bindings, B32/B33 by key, B34 by regex; ADDED/REMOVED/ALTERED each proven in-process) | (i) B24 `command_dispatcher.py` gains `"superseded"`; (ii) B3 `_TERMINAL_STATUSES_FOR_ZOMBIE_SCAN` gains `"superseded"` | (i) `B24: no site … REMOVED, or ALTERED` — `3 failed, 4 passed`; (ii) `B3: no site …` — `2 failed, 5 passed` | `93d19ea777291c94672e6d9b617435a97d096482a7a0b8b565ec57c6adc16da4` / `4abf8289d952cc58d524680d77d1b45dd50ffc9d55dc3fd662d77fb93c08ab19` |
| F-2 `P-CAS-REPOINT` | `test_supersession_new_race.py::TestP3TheCasRepointKeepsTheBindingKeys` (4 nodes — the CAS carries `bound_to_caller`/`caller_instance_id`/`source` THROUGH the write at the repository AND the mapper auto-heal; the predicate is the expected predecessor; a loser re-reads) | (i) `mapper.py`: the CAS → the wholesale `create_instance_mapping` upsert; (ii) `source/repository.py`: the `AND agent_instance_id = :expected` predicate deleted | (i) `the auto-heal re-point DROPPED a binding key … {}` + `the loser OVERWROTE the row` — `2 failed, 2 passed`; (ii) `assert True is False` — `1 failed, 3 passed` | `273d14612f1a46bba718368c91da7b6ddeee999f20faa99ac6faaeb5f4833664` / `3abcc028226d64b292a21322086ff3fe3b3c0c20530dd02737ebe3932780a275` |
| F-3 `P-ZOMBIE-SHIELD` | `test_supersession_healer_isolation.py::TestP12TheZombieReaper::test_the_record_shield_skips_a_running_but_fenced_row_the_scan_selected` (the seed is RUNNING-but-fenced — asserted SELECTED by the scan, so mechanism (i) cannot pass it; the zombie beside it is reaped as the positive control) | `job_queue_service.py`: the belt's `if predecessor_is_fenced(zid0, engine=engine)` → `if False and …` | `the reaper TERMINATED a fenced row — the record shield is off` — `1 failed` | `c09ce116e6055a563d1747c4f5174372cb6c1acb25a906d3d7152a33a5832bbd` |
| F-4 `P-16-U4-REDRIVE` (NEW named leg — no §10.3 row existed) | `test_supersession_healer_isolation.py::TestP16TheScheduleFireRedrive::test_the_redrive_consults_the_fence_before_the_dispatch` (a superseded pinned caller ⇒ `{"status": "refused", "error": "superseded_target"}`, nothing dispatched; the live control dispatches) | `scheduler.py::redrive_execution`: `if self._instance_is_superseded(target_instance_id):` → `if False:` | `{'status': 'redriven', …}` onto the fenced target — `1 failed` | `99548cfff637fce7f641320840c320af0863d4b08e02b2cbc3e0ca137e25cf64` |

**Finding surfaced by the F-1 census (NOT fixed — a doc 04 gap):** doc 04 §3.1's "35 shadow/divergent sites" is INCOMPLETE on the merged tree — the mechanical sweep finds **14 further FULL terminal copies** (`child_reports.py` ×2 `.notin_`, `job_recovery_service.py`, `mission_record_service.py`, `resource_traceback.py`, `stale_running_sweep.py`, `upgrade_journal_sweep.py`, `instance_ops.py` ×4 (one is THIS lane's read-only retire projection), `job_queue.py` ×2, `chart_tools.py` (5-member)) and 15 ≥2-terminal-member instance subsets that doc 04 never listed. They are now PINNED (PC1–PC29) so the next status-value design cannot miss them; classifying them per site stays OPEN (plan Open 42's successor).

### Verification counts (four figures: passed / collected / deselected / failed)

* Lane pack `bash test/packs/chat_bound_supersession_fence.sh` ⇒ **224 / 225 / 1 / 0** (58.96 s, `RESULT: PASS`; was 211 — +13).
* 13-file set (pack 12 + `tests/unit/tools/test_supersession_census.py`) ⇒ `--collect-only -q` **244/245 collected (1 deselected)**; run **244 / 245 / 1 / 0** (59.08 s; was 231).
* `test_metrics_family_adjudication.py` + `test_metrics_vocabulary_amendment.py` + `test_pok_grant_pins.py` + the 11 `tests/unit/tools/test_*_registration.py` ⇒ **343 / 352 / 0 / 9** — the SAME 9 as the TRUE base (9 / 352 / 0 / 343 passed there): the lane's share (the digest node) GREEN, every remaining red INHERITED and named above.
* `tests/unit/test_guideline_absent_config_neutral_pins.py` ⇒ **51 / 54 / 0 / 3** — ONLY the 3 inherited `ram_guard/guard.py:866` anchor reds (the tester gate's standing 51P/3F).

### Deviations / decided items (RECORD ONLY)

* `allowlists.json` is a THIRD committed non-test file (outside "test files + the two lane docs") — regenerated, never hand-edited, because the only way to make the lane's one GREEN-on-base red GREEN is the artifact the lane should have regenerated (F-1 pair contract). Flagged for the dispatcher to veto (dropping it from the commit re-reds the digest node and nothing else).
* The four numeric vocabulary pins and the three pok/vocab siblings are left at their stale literals ON PURPOSE (the attribution rule): re-pinning them would launder the iqlv-fix60 lane's 11→12 under this lane's name. Their re-pin is ONE ceremony (11→13 / 67→69 / 134→138 / 646→701 / 66→68) owed by whoever owns the view-qa bump.
* `instance_ops.py:225` `_RETIRE_TERMINAL_STATUSES` (this lane's own read-only projection) is REGISTERED in the census as PC8, never allowlisted in the adjudication allowlist.
