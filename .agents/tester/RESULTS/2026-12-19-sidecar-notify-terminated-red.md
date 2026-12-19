# Sidecar `/notify` vs a `terminated` creator — RED for the FRONT-DOOR RULING (lane `fix/sidecar-notify-terminated-refusal`)

Date: 2026-12-19 · Tester dispatch (tests/harness ONLY; no product edits)
Worktree: `/home/nea/ensemble-src-wt-sidecar-notify-terminated` · base `2b7556dd3cf2a533375e216db7f728ec7d0268e5` (= origin/latest, the landed merge of the previous lane — the real-boot harness is in the tree)
Test-side commits: `6d1a44a94` (T + ST legs, dual polarity) · `2ecefd1cf` (`T_never_woke` derives from the wake window) · `5e3be9aed` (T terminates a NON-terminal creator + `T_row_is_terminated` pre-notify gate)
Pack: `test/packs/live_view_notify_real_creator_red_test.sh` · evidence: `.ephemeral/tester/EVIDENCE/2026-12-19-sidecar-notify-terminated-red/` (gitignored mirror)

## The ruling under test
Front door, on top of the Emperor's: keep full delegation for `completed` / `error` / `failed`, but the PUBLIC door must REFUSE a `terminated` creator with ZERO rows and the distinct honest slug **`creator_instance_terminated`** (not folded onto `creator_instance_not_found`); `not_found` / `superseded` unchanged; the supersession answer WINS over `terminated`.

## Verdict (one line)
**RED reproduced on a genuinely `terminated` creator.** `RESULT: FAIL` (rc 1) in **197.6 s** (margin 102.4 s): `today` PASS (11/11 — the violation faithfully reproduced), `required` FAIL (all T refusal clauses false). `latest` today revives a terminated creator through the public door: 200 `queued`, lane rows +1, `running` +1.92 s, MAIN claims and a continuation turn runs.

## Setup gate — T's row is `terminated` BEFORE the notify (full row, redacted)
`instance_id c4375d1e-ebdb-4413-8469-e8e7cb2cfd10 · status terminated · superseded_by null · supersession_status null · source_type telegram · agent_id ari · created 10:17:39.293 · updated 10:17:39.488 · last_activity_at null · title null · database ensemble_dev`; view status `terminated`; `T_row_is_terminated: true` in BOTH verdicts (rig fails loud otherwise).
Terminate path: `DELETE /api/instances/{id}` → `daemon/routers/instances.py:608` → `manager.terminate_instance` → `instance_lifecycle.terminate_instance`. On a NON-terminal (idle/created) creator it writes `status=terminated`; on an already-terminal creator the re-entrancy guard (`skip_per_node_work = status in TERMINAL_STATUSES`) skips the per-node work, so **terminating a `completed` instance leaves it `completed`** — the lane's "drive one turn, then terminate" instruction cannot produce a terminated row, and the first official run (T read `completed`, sidecar `Reactivating … (was completed)`) was therefore re-run after the fix. Design relevance: the door's refusal must key on the DB `status == terminated`.

## T (terminated creator) — the violation
Request: `POST http://127.0.0.1:19851/views/public/interactive/9ada9d1a…/notify` · `X-View-Write-Token: <sha8 09d3e8ab>` · body `{"message": "notify-real-creator T"}` → **200**
`notified=true · committed=true · creator_signal=queued · creator_instance_status=ok · job_id 66b66e62-9c60-4cb8-99d7-5324401343f1 · message_id f38c9148-d870-4f8c-9a5e-88d9aa5f89b9`.
Lane counts before → after: `job_queue_items 0→1 · message_queue 0→1 · task 0→1 · job_locks 0→0 · notify_lane 0→1`.
Wake timeline: **`running` +1.917 s** (10:19:39.827) → **claim +10.907 s** → turn_start +11.755 s → turn_end +12.127 s → `completed`; `consumed_row` ✓, `assistant_after_notify` ✓, `notify_text_in_transcript` ✓, `mock_marker_seen` ✓. Row after: `running` mid-flight → `completed`.
MAIN: `Observer (message branch): woke worker pool for pre-existing Task on job 66b66e62… / instance c4375d1e… (no spawn; instance already exists for this message job)`. Sidecar: **`Reactivating terminal instance c4375d1e… (was terminated) for new message`** — the door undid a deliberate termination for an anonymous viewer's button.

## Baselines (today, and what must hold after the fix)
- **(a) superseded AND terminated (must KEEP answering `superseded`):** row `status=terminated · superseded_by b6547311… · supersession_status=pending` → **503** `error=creator_instance_not_found · reason "creator instance is superseded — the supersession fence refused the signal (no signal was enqueued and no row was written)" · creator_instance_status=superseded · creator_signal=refused:creator_instance_not_found`; lane **0→0**; sidecar `supersession: refusing superseded target … surface=G1`. A door-side `terminated` check must NOT shadow this (production torn-down predecessors are `terminated`, `daemon/services/supersession_teardown.py:396`).
- **(b) `completed` creator (sanity, unchanged):** A → 200 `queued`, lane 0→1, woken on the same instance, `consumed` + `assistant_after` + notify-text ✓.
- B mid-turn → 200 `queued` (0→1); C superseded → 503 (0→0); unknown → 503 `not_found` (0→0). Instance census **6 → 6** (never-spawn intact).

## Verdict lines (official run @ `5e3be9aed`)
- `today` **PASS** (11/11): `T_row_is_terminated, T_200_queued, T_rows_plus_one, T_revived_running, T_continuation_turn, ST_refused_superseded, ST_zero_rows, A_200_queued, C_refused, unknown_refused_not_found, never_spawn_instance_count_unchanged`.
- `required` **FAIL**: `T_503, T_error_creator_instance_terminated, T_signal_refused_creator_instance_terminated, T_status_terminated, T_zero_rows, T_row_byte_identical, T_never_woke` all **false** (the door revived a terminated creator); `A_*` (200/row/woken/consumed/assistant_after/notify-text) true, `ST_refused_superseded` + `ST_zero_rows` true, `B_midturn_200_queued` + `B_at_least_one_row` true, `C_refused`, `unknown_refused_not_found`, `never_spawn_instance_count_unchanged` true.

## GREEN wiring (what flips with the fix)
Under `--expect required` the pack demands: T → **503** with `error == creator_instance_terminated`, `creator_signal == refused:creator_instance_terminated`, `creator_instance_status == terminated`; zero rows across `job_queue_items` / `message_queue` / `task` / `job_locks` / notify-lane; the creator row byte-identical before vs after; the creator never woke (`T_never_woke` true, derived from the wake window). ST must remain `superseded` (503, zero rows) in BOTH polarities; A/B/C/unknown and the never-spawn census unchanged. Must also flip (not by me): `tests/unit/test_live_view_notify_message_lane.py::test_the_door_revives_each_terminal_status[terminated]` and the delivery e2e's terminated arm currently assert "revived".

## Deviations / notes
1. T is terminated while non-terminal (immediately after creation) because terminating a completed instance is a no-op on status — documented above; the ruling does not depend on turn history.
2. `T_never_woke` was corrected (2ecefd1cf): it previously read true from a post-turn poll even when T woke; it now derives from the wake window and reads **false** today.
3. Ports: sidecar 19851 (9850 belongs to the live prod sidecar — port-ownership guard), main 8077, mock LLM 11500; daemons 0 after teardown; own rows deleted; worktree byte-clean.
4. Fleet RAM saturation (anomaly `de46b5a1`) delayed the first builder attempt; the run itself needed no retries.
