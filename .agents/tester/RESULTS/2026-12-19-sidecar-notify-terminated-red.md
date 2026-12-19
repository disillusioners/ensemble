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

---

# GREEN — product fix `1991da21b59bd39d5c46100ed907cb03d8069c1b` (same worktree, same lane)

Test-side commits on top: `4369f512f` (M-4: `terminated` moved to the refused class — `WAKE_FINAL_STATES`, prediction block, turn-end detection) · docs commit below. Door order (measured true): origin → lookup (`not_found`) → supersession (`superseded`) → `status == terminated` → **`creator_instance_terminated`** (503) → agent pre-validation → delegate (`completed`/`error`/`failed` revive).

## Verdict (one line)
**GREEN — `RESULT: PASS` (rc 0) in 190 s on `4369f512f`, 23/23 `required` checks.** A `terminated` creator is refused at the public door with zero rows, a byte-identical row and no wake; a superseded+terminated creator still answers `superseded` (supersession wins over `terminated`); `completed`/`error` keep full delegation; never-spawn census intact. No product defect observed.

## Item 1 — T (`terminated`) refused, zero rows, never woke
Row before the notify (gated `T_row_is_terminated`): `ffeed39f-fc74-4bf8-8c81-10b049f0f0fc · status terminated · agent_id ari · source_type telegram · superseded_by null · created 11:00:28.872123Z · updated 11:00:29.129230Z` (terminate path `DELETE /api/instances/{id}` on a non-terminal creator: `terminate_instance: ffeed39f… complete (graph_unwind_ms=0, jobs_cancelled=0, …)`).
Request: `POST http://127.0.0.1:19851/views/public/interactive/81e95ceca43a13dd6c2078fd59396b7e/notify` · `X-View-Write-Token: <sha8 9be98d46>` · body `{"message":"notify-real-creator T"}` (0.109 s) → **503**:
```json
{"error": "creator_instance_terminated",
 "reason": "creator instance is deliberately terminated — revival requires a human (an FE message or instance_reclaim); no signal was enqueued and no row was written",
 "creator_instance_status": "terminated",
 "creator_signal": "refused:creator_instance_terminated",
 "answer_set_hash": "c3db4aeb68da83889635e4915d55dc65de813df09f0c686ac31bb8287e4bccfb",
 "committed_at": "2026-12-19T11:02:04.003257+00:00"}
```
Lanes before → after: `job_queue_items 0→0 · message_queue 0→0 · task 0→0 · job_locks 0→0 · notify_lane 0→0`. Byte-identical: `row_before` vs `measure.row` vs `after_notify.row` identical across all fields (status, superseded_by, supersession_status, timestamps, source_type, …). Never woke: `woke_poll` 15.56 s, status stayed `terminated`, `reached=false`; `wake_facts` empty; `grep "notify-real-creator T" llm.log` = 0; no `Observer … woke worker pool` line for `ffeed39f`. Sidecar: `11:02:04 daemon.routers.live_view_interactive WARNING [LiveViewInteractive] creator signal refused (view 81e95cec): creator instance is deliberately terminated — revival requires a human (an FE message or instance_reclaim); no signal was enqueued and no row was written (CreatorSignalRefused)` — the door refusal, not `Reactivating`.

## Item 2 — ST (superseded THEN terminated): supersession wins over `terminated`
Row `status=terminated · superseded_by=7c44b3e1-60a9-4006-831b-1cad03303805 · supersession_status=pending`. `POST …/656b3fab…/notify` → **503** `{"error":"creator_instance_not_found","reason":"creator instance is superseded — the supersession fence refused the signal (no signal was enqueued and no row was written)","creator_instance_status":"superseded","creator_signal":"refused:creator_instance_not_found","answer_set_hash":"09ebc37f…","committed_at":"2026-12-19T11:02:05.712365+00:00"}`; lanes 0→0. Sidecar: `supersession: refusing superseded target instance f7fb1e73… surface=G1: superseded-target-refused source_class=machine site=door:enqueue_creator_signal superseded-by:7c44b3e1…` — the shadowing-order proof at real boot: a door-side `terminated` check does NOT shadow the supersession answer.

## Item 3 — unchanged legs
- **A (`completed`)** → 200 `queued` (`job_id 6db9aea0…`), lanes 0→1, notify→running 2.149 s, →claim **41.651 s** (shared-DB backlog), →turn_start 42.237 s, →turn_end 42.435 s, `completed`; `consumed`/`assistant_after`/notify-text ✓; sidecar `Reactivating terminal instance 9e88fda7… (was completed)`.
- **B (mid-turn `[[HOLD]]`)** → 200 `queued` (`job_id b67ac960…`), lanes 0→1, consumed after release (`done`/`completed`).
- **C (superseded idle)** → 503 `superseded`, 0→0. **unknown** → 503 `not_found`, 0→0.
- **E (`error`, `--extra-terminal-leg`)** → status after the `[[FAIL]]` turn `error`; `/notify` → **200 `queued`** (`job_id d6fe2547…`), lanes 0→1; running +1.836 s, claim +32.889 s, turn_start +33.4 s, turn_end +33.688 s → `completed`; marker seen, notify text in transcript, `assistant_after` ✓; sidecar `Reactivating terminal instance 3b22824c… (was error)`.
- **Census 7 → 7** (`never_spawn_instance_count_unchanged`).

## Unit on `1991da21b`
Lane **32** + router **76** = **108/108**; `tests/unit/test_standalone_public_role.py` **57/57 alone** (29 s). A combined 3-file invocation reds exactly one node — `test_standalone_public_role.py:1078 test_import_graph_does_not_reach_daemon_api_or_daemon_manager` — the **already-quarantined order-dependent test** (QUARANTINE.md Active, 2026-12-18: the router file imports `daemon.api` in-process; base-identical red at `73af09dff` and HEAD). Keep the role file in its OWN invocation. Contract evidence: `TestTheGreenLeg` idle + mid-turn green (10 notifies, 10/10/(11) rows, `job_locks == 0`, all `done`); `[completed|error|failed]` revive + `test_the_door_refuses_a_terminated_creator_with_zero_rows` (`creator_instance_terminated`, zero rows, shared lane never reached); superseded controls `[idle|completed|terminated]`; router `[COMPLETED]`/`[TERMINATED]`.

## Delivery e2e on `1991da21b`
`negatives-creator` **PASS** (91 s): TERMINAL arm → 503 `creator_instance_terminated` (reason verbatim), lanes 0→0, `terminated → terminated`; SUPERSEDED arm → 503 `superseded`, 0 rows. `negatives-cap-dedup` **PASS** (82 s): 6th → 429 `capped` (`Retry-After 3594`), dedup repeat `no_changes_since_last_notify`, lane dicts 5/5/5/0 stable.

## Browser (fixture harness) on `4369f512f`
`tests/browser/qa_write_path_harness.mjs`: **28/28 PASS**, rc 0 (fixture in-process standalone public surface, both pins present, ~4 s boot). `notifyCreatorTerminalLeg`: 200/`queued`/job_id + exactly one enqueue (wording on the `completed` positive leg updated by the fix; assertions unchanged); `notifyCreatorSupersededLeg`: 503 `superseded`, no enqueue.

## Deviations / notes
1. Ports: GREEN rig 19851/8077/11500; e2e 19850/8079; fixture 9899/9333 — :9850 stays with the live prod sidecar.
2. M-4 was applied first so the GREEN ran on `4369f512f` (the HEAD reported); the unit and e2e legs ran on `1991da21b` (identical product code — M-4 touches the harness only).
3. Fixture workdir must be fresh per boot: reusing a SQLite workdir raises `ViewPasscodeRotationRequired` (the passcode row is Fernet-encrypted under the previous boot's random key).
4. `today` is the pre-fix characterization (T revived) and FAILS post-fix by design — labelled in the pack output.

## Residual gaps
- The Angular QA shell × a REAL creator remains uncovered (bundle not built on this host; the fixture covers the Angular DOM, the parked rig covered the template page in the previous lane).
- The dedup-repeat sibling leg's theoretical lock-race exposure (documented) is unchanged.
