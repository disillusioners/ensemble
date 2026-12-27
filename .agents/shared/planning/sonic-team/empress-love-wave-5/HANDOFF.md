HANDOFF_PATH = .agents/shared/planning/sonic-team/empress-love-wave-5/HANDOFF.md

# Empress_Love — wave 5 integration handoff (the code-review delta)

Lane worktree `/home/nea/ensemble-src-wt-empress-love`, branch `feature/empress-love`.
Base `a178af80317de4be14263d332614d72ac55c20dc` → integration tip `5f8b48f06` (before this handoff commit).
Three disjoint modules, three `--no-ff` merges (A → B → C), no conflicts, no push (lane fence).

| slot | module / coder | branch tip | commits | items |
|---|---|---|---|---|
| M1 `59fe06378` | wave5-flag-context / `e17c9caa` | `db592448c` | `9a846555d`, `eb93e8be4`, `db592448c` | 🔴1 (a+b), 🟡3, 🟢6 |
| M2 `35f5a8759` | wave5-env-write / `f4ef5f75` | `7899922f1` | `7899922f1` | 🟡2 |
| M3 `5f8b48f06` | wave5-futurer-docs / `4823c0ae` | `4df6cf99c` | `ae7ca42c5`, `151ee6a66`, `26cbc328f`, `4df6cf99c` | 🟡4, 🟡5, 🟢7–8 |

Module A's files are byte-identical to its branch tip in the merged tree (`git diff db592448c HEAD -- <A files>` is empty) — the merges dropped nothing.

## Files touched across modules

Module A (wave5-flag-context):
- `daemon/services/empress_love.py` — `_record_observation` (transition test, records unreadable observations), `is_empress_love_enabled` (both notify paths), `reverify_at_boot` (unreadable branch records), NEW `render_unreadable_text()`, module docstring, `__all__`.
- `daemon/services/empress_love_context.py` — NEW `_body_for_state`, `_authorized_bullet_line_indexes`, `_fit_block_to_cap`; `build_empress_love_context_message` (ON/UNREADABLE/OFF + enforced cap); `empress_love_block_state_in` (unreadable ⇒ "off"); docstrings.
- `daemon/manager.py` — `_on_empress_love_state_change` (single-flight, never raises).
- `tests/unit/services/test_empress_love_flag.py` (+7 legs; 2 existing legs' contracts changed — see below)
- `tests/unit/services/test_empress_love_schedule.py` (+2 legs)
- `tests/unit/services/test_empress_love_context_block.py` (+5 legs)

Module B (wave5-env-write):
- `daemon/services/env_write_service.py` — NEW `STATUS_APPLIED_CLEANUP_FAILED`, `_PostRenameFailure`; `_atomic_write_0600` split into pre-/post-rename phases; `write_env_key` outcome branches; docstrings.
- `tests/unit/services/test_env_write_service.py` (+3 legs, NEW `TestFailureAfterTheRename`)

Module C (wave5-futurer-docs):
- `daemon/services/futurer_sweep/sweep.py` — module `logger`, `INGEST_SCAN_LIMIT = 500`, the DONE-filtered repository call, two content-free warnings.
- `daemon/repositories/job_queue/repository.py` — ONE additive method `JobRepository.list_done_by_project` (no existing method changed).
- `tests/unit/services/futurer_sweep/test_ingest_logging_and_scan.py` — NEW (3 pins).
- `.agents/shared/planning/empress-love/decisions.md` — wave-4 heredoc leak stripped; D19–D21 appended.

Integration: the three merge commits above + this handoff.

## What changed

Item 1 🔴 — the self-sustaining reconcile chain (both halves).
- (a) `daemon/services/empress_love.py` — before: `is_empress_love_enabled()` :306-313 called `_notify_state_callbacks` on EVERY unreadable consult (unreadable is deliberately not cached) and :314-318 on every readable consult; `_record_observation` :245-275 saw readable states only. After: `_record_observation` :275-330 records EVERY observation (unreadable included) and returns was-transition := `previous is not None and (prev.enabled, prev.source) != (state.enabled, state.source)` (:311; `detail` ignored — exception-type flapping is not a transition; the FIRST observation in the process is the SILENT BASELINE — records, does not notify). Both consult paths notify iff transition (:385 unreadable, :390 readable). An unreadable observation emits no ARMED/DISARMED line (its line stays the latched `switch_unreadable` row) and keeps `_pending_subject` for the next readable observation. `reverify_at_boot` unchanged except that its unreadable branch now records the observation (:562) — it keeps its explicit notify on both branches (production: `daemon/api.py:1156` runs it before any consult).
- (b) `daemon/manager.py` — before: `_on_empress_love_state_change` :5080-5103 unconditionally `loop.create_task`'d a reconcile whose first act is another consult ⇒ reconcile → unreadable → notify → new reconcile → … After: :5080-5140 SINGLE-FLIGHT — done tasks pruned first, an in-flight (not-done) reconcile coalesces the new state with ONE info line (:5125) and no task; the task set is getattr-defensive; the method never raises (:5135).
- Counter-mutations (run by the coder, reverted, sha256-verified restore, never committed; recorded in the test docstrings): (a) unconditional notify restored ⇒ cold-start N=50 leg RED `assert 50 == 0`; (a') first-observation-fires restored ⇒ `assert 1 == 0`; (b) single-flight guard removed ⇒ `test_fifty_state_changes_schedule_one_reconcile` RED `assert 50 == 1`.
- EXISTING-TEST CONTRACT CHANGES (2, deliberate): `TestStateCallbacks::test_a_callback_receives_the_new_state` — the single consult is now the silent baseline (0 notifies); rewritten as baseline consult → `set_override(True)` → consult ⇒ exactly ONE notify carrying (enabled=True, source=db). `TestStateCallbacks::test_a_raising_callback_does_not_break_the_consult` — now actually FIRES the raising callback (baseline → flip) instead of passing vacuously. No other base test changed.
- Convention decision (integration): the reviewer's legs ("unreadable → OFF ⇒ one notify", "OFF → unreadable ⇒ one notify", "flap ⇒ one per transition", "N=50 ⇒ exactly ONE transition notify") are asserted as TOTALS after a readable baseline; that is what forced the silent-baseline rule (Module A's first cut had the first observation fire once, which made the transition legs read 2/2/4). A cold-start run of N unreadable consults notifies ZERO (pinned) — the boot reconcile is explicit.

Item 2 🟡 — `daemon/services/env_write_service.py` — before: `_atomic_write_0600` :195-221 did tmp → chmod(tmp) → `os.replace` → chmod(target) → dir fsync, and the caller :353-368 reported EVERY failure as `env-write-failed` (ok=False) with "the target file is byte-identical and no tmp file is left behind" — false after the rename. After: `_PostRenameFailure` (:208) is raised ONLY for the post-rename phase (:253-262); `write_env_key` catches it BEFORE the generic handler (:398) and returns `STATUS_APPLIED_CLEANUP_FAILED = "env-write-applied-cleanup-failed"` (:95) with ok=True, restart_required=True, before/after/env_path, detail "the write landed; only the post-write chmod/fsync failed (<real cause type>)"; the audit (`[EnvWrite]` line + `_journal_audit`) runs for BOTH landed outcomes. Pre-rename path unchanged (env-write-failed + byte-identical wording + tmp unlink). One extra diagnostic line added by the coder (:404, `[EnvWrite] post-write cleanup FAILED (…)`) — logs only.

Item 3 🟡 — `daemon/services/empress_love_context.py` — before: `EMPRESS_LOVE_BLOCK_MAX_BYTES` (:37) enforced nowhere. After: `build_empress_love_context_message` (:144-191) measures the WRAPPED block; over the cap, `_fit_block_to_cap` (:113) drops WHOLE trailing AUTHORIZED bullets — only "- " lines inside the run between "This authorizes me to:" and the "This never authorizes me" fence; never the fences, never a mid-line cut, a multi-line bullet is kept whole — until it fits; exactly ONE `logger.warning("[Empress_Love] block trimmed to %d bytes (cap %d)")` (:186), including the residual case (nothing droppable ⇒ same warning once, block returned as measured, never raised). Normal text byte-identical: ON body 1135 bytes, wrapped 1167 bytes (re-measured at the tip; pinned in `test_the_normal_block_is_byte_identical`; `test_byte_cap_on_block` 1167 still green).

Item 4 🟡 — `daemon/services/futurer_sweep/sweep.py` — module `logger` (:28); the inline `import logging` at ~:213 replaced by `logger.warning`; `except Exception as exc: pass` :274-275 → `logger.warning("futurer-sweep ingest failed for batch %s (%s)", b, type(exc).__name__)` (:269-272); the select-level silent `finished_rows = []` (~:145) → one content-free `ingest scan failed` warning (:149).

Item 5 🟡 — `sweep.py` :136-141 before: `select(JobItem).where(project_id)` + Python admission filter (hourly full scan). After: `JobRepository(engine).list_done_by_project(project_id, limit=INGEST_SCAN_LIMIT)` (:135-138; limit 500 at :34) — NEW additive `JobRepository.list_done_by_project` (`repository.py` :2109-2134): `admission_state == AdmissionState.DONE.value` in the SQL predicate, `created_at DESC`, `LIMIT`. `JobRepository.list()` was judged unsuitable (legacy-status per-kind predicates, soft-delete filter, (rows, total) shape). No existing method changed; no new soft-delete filtering.

Item 6 🟢 — `render_unreadable_text()` (`empress_love.py` :201): exactly `Empress_Love could not be read — treated as OFF until it resolves; none of its authorizations apply.`; `render_off_text` unchanged. The builder picks ON / UNREADABLE / OFF via `_body_for_state` (context :66-82); `empress_love_block_state_in` (:193-220) now maps the unreadable body to "off" (a delivered supersede) — before, any non-OFF body counted as "on".

Items 7–8 🟢 — `decisions.md`: the committed file ended with a wave-4 heredoc leak (`EOF` + `echo "written"; wc -l …`, no trailing newline) — stripped; D19 (public `RoomChatService.append_message` + `svc._repo` read, the `rag_health_delivery` precedent, no room file edited), D20 (subject universe = board items only; the futurer's inputs unchanged), D21 (this delta) appended in the file's style.

## What is UNTESTED

Module A:
- No daemon boot, no live DB, no live reconcile against a real schedule row — every leg is in-process (tmp sqlite / monkeypatch / a blocking-Event fake reconcile). The single-flight "coalesce, don't queue" behaviour under a real event loop with real DB latency is not exercised.
- The residual cap case (nothing droppable, still over cap) is unit-covered but never exercised against a real ari assembly.
- The pack and every `test_upgrade_*` were NOT run by the coder (integrator ran them — green, see below).

Module B:
- Post-rename failures are produced by patching `os.chmod` / the directory `os.fsync` — not exercised on a filesystem that genuinely returns EINVAL from the directory fsync.
- The `settings_tools.py` consumer's rendering of the new outcome is untested AND unchanged (it omits status/detail — see Known risks).

Module C:
- The LIMIT 500 boundary is not exercised with >500 DONE rows (the predicate + limit are proven through the class-method spy and the captured `before_cursor_execute` statement).
- `created_at DESC` ordering is not asserted across multiple DONE rows with distinct timestamps.
- The scan-failure warning path IS covered (`list_done_by_project` raising ⇒ typed status + one warning) — the coder's first report listed it untested; the bounce closed it.

Integration seams:
- The modules share no files. The one semantic seam: Module A changed the notify regime (silent baseline) and Module C's sweep reads the flag (`cached_flag_state` / `is_empress_love_enabled`) — the sweep's UNARMED path on unreadable reads `enabled` only and is unchanged (existing `test_flag_off_returns_unarmed_zero_side_effects`), but no test drives the sweep and the manager callback together as two subscribers under the new regime.
- The unreadable supersede body is a NEW delivered string; the AM-22 consumer marker relies on `empress_love_block_state_in` (unit-covered) — not exercised in a real assembly.

## Known risks

- Item 1: single-flight COALESCES (drops) a state change that arrives mid-reconcile. The running reconcile reads the current flag, so the row converges for a flip that landed before that read; a flip landing AFTER the read and before completion is not re-reconciled until the next transition or boot. This is the brief's explicit "coalesce, do not queue" shape.
- Item 1: the transition key is (enabled, source) — a db→env source change with the same enabled bit triggers one harmless extra reconcile; `detail` is ignored by design.
- Item 1: an unreadable observation writes the same "off" delivery marker as a disarm (the OFF-supersede rule is unchanged); only the block TEXT distinguishes "could not be read" from "the operator disarmed it".
- Item 2 RESIDUAL (named by Module B, not fixed — outside the item's file scope): `daemon/tools/settings_tools.py:752-770` returns its generic success JSON for ANY `ok=True` and omits `status`/`detail`. After a post-rename cleanup failure the service is truthful, but the agent calling `settings_env_set` sees a plain success whose note says "rewritten atomically at mode 0600" — possibly false (the chmod failed). The durable truth is the `[EnvWrite] post-write cleanup FAILED` log line + the journal row. Recommended follow-up: carry `status`/`detail` into the tool JSON (and re-word the note for the new status).
- Item 2: one extra diagnostic log line (not in the brief) — log surface only.
- Item 5: "newest-completed first" is APPROXIMATED by `created_at DESC` — `JobItem` carries no completion timestamp (completion lives on `Instance`); stated in the method docstring.
- Item 5: no soft-delete filter (kept the original scan's semantics) — soft-deleted DONE rows stay visible to the ingest, as before.
- Item 5: the LIMIT 500 window is newest-first; under a sustained backlog (>500 DONE consult rows per project per tick) the OLDEST un-ingested batches can starve. Previously unbounded (the defect being fixed).
- Docs: the wave-4 heredoc-leak strip in `decisions.md` is a change outside the commission's literal items (disclosed here).
- Integration: no conflicts; no `git add -A`; no stash; Module A's files byte-identical to its branch tip in the merged tree.

## How to verify

All commands from the lane worktree (`cd /home/nea/ensemble-src-wt-empress-love`), interpreter = the shared checkout's venv used read-only, env scrubbed:

1. The commission RUN list:
   `env -u Empress_Love -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_HOST -u POSTGRES_PORT PYTHONDONTWRITEBYTECODE=1 ENSEMBLE_RAM_GUARD=0 ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 ENSEMBLE_PYTEST_SCRATCH_ROOT=/home/nea/ensemble-scratch/pytest-empress-love /home/nea/ensemble-src/.venv/bin/python -m pytest -p no:cacheprovider tests/unit/services/test_empress_love_flag.py tests/unit/services/test_empress_love_context_block.py tests/unit/services/test_empress_love_schedule.py tests/unit/services/test_env_write_service.py tests/unit/tools/test_settings_env_set_tool.py tests/unit/services/futurer_sweep/ tests/unit/tools/test_upgrade_restart_empress.py tests/unit/tools/test_upgrade_empress_arm.py tests/unit/tools/test_upgrade_journal.py -q`
   Measured on `5f8b48f06`: **445 passed, 1 skipped, 0 failed** (87 s). Per file: flag 38 · context_block 23 · schedule 27 · env_write_service 41 · settings_env_set_tool 13 · futurer_sweep 76 (consult_audit 5, consult_dispatch 1, delivery 5, dormancy 1, ingest_logging_and_scan 3, resolved_surface 13, subjects 21, sweep_tick 8, writer 19) · upgrade_empress_arm 27 · upgrade_journal 180 · upgrade_restart_empress 20.
2. The pack, once: `./test/packs/empress_love_unit_test.sh` → measured `SUMMARY: 7 failed, 874 passed, 1 skipped` / `RESULT: FAIL` — the 7 are base reds (next step). Then `test ! -d scripts/upgrade/__pycache__` (the pack strips it; if present: `rm -f scripts/upgrade/__pycache__/*; rmdir scripts/upgrade/__pycache__`).
3. Net-new reds by test-id set-diff: run the pack's TARGETS with `-q -rfE` (extract `TARGETS=` from the pack script; `./scripts/run_tests_scrubbed.sh $TARGETS -q -rfE` under the same scrubbed env), take `grep -E '^FAILED ' | sed -E 's/ - .*$//' | sort -u`, and `comm -23` it against `grep -E '^FAILED ' /home/nea/ensemble-scratch/pytest-empress-love/base-red-set.txt | sed -E 's/ - .*$//; s/[[:space:]]+#.*$//' | sort -u`. Measured: **0 net-new**; the 7 are `test_metrics_family_adjudication.py` (6: TestNoProducerInstrumentation::test_the_daemon_diff_is_confin…, TestTheBudget::test_each_family_stays_insi…, TestTheF24Family ×3, TestThePlanningProjectionIsNeverEnforced::…) and `test_pok_grant_pins.py::TestThePokGrantOrdering::test_ari_tail_is_preserved_after_the_grant` — all GROUP B base reds. Logs: `/home/nea/ensemble-scratch/pytest-empress-love/wave5-run.log`, `wave5-pack.log`, `wave5-ids.log`, `wave5-red-ids.txt`, `wave5-net-new.txt` (empty).
4. Optional counter-mutation re-proof (never commit): delete the in-flight guard in `manager.py::_on_empress_love_state_change` → `tests/unit/services/test_empress_love_schedule.py -k test_fifty_state_changes_schedule_one_reconcile` RED (`assert 50 == 1`); restore.
5. Normal-text bytes: `python -c 'from daemon.services import empress_love as e; from daemon.services.empress_love_context import build_empress_love_context_message as b; print(len(e.render_on_text().encode()), len(b(e.FlagState(True,"env","x"),"i").content.encode()))'` → `1135 1167`.

## Bash-raises used

none — every command stayed under the 600 s default; the three long test runs went to a background proc.

## Complexity self-assessment

`medium` — assessed at plan time after the explore + split (local, reviewer-specified fixes with pin tests; the heaviest module was A: async single-flight + the transition/baseline semantics). No handover raised, no override.

Module worktrees: `/home/nea/ensemble-src-wt-empress-love-wave5-flag`, `…-wave5-envwrite`, `…-wave5-futurer` were created by this lane for the split and are closed under the Close Gate right after this handoff commits; the `wt-close:` receipts are in the leader report, not here (they post-date this file).
