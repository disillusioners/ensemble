# Sidecar `/notify` vs a REAL creator — RED reproduction (lane `fix/sidecar-notify-live-creator-refused`)

Date: 2026-12-19 · Tester dispatch (test-only; NO product-code edits)
Worktree: `/home/nea/ensemble-src-wt-sidecar-notify-live-creator` · base `e8ad743af865df5674327af74207d198bc1d7b62` (= origin/latest, v0.32.90 bump; the sidecar runs the same product)
Commits (tests-only, on the lane branch): `b47cf0bc3` harness (3 files, 2385 lines) · `137f943f2` rig robustness fix (12 lines, harness env)
Pack: `test/packs/live_view_notify_real_creator_red_test.sh` · evidence: `.ephemeral/tester/EVIDENCE/2026-12-19-sidecar-notify-real-creator-red/` (gitignored mirror, on disk — committed docs carry the data; raw run-logs stayed in `/tmp/tmp.yYw8Aka8Bs/`)

## Verdict (one line)
**RED reproduced on a real daemon-created chat-bound Ari root**: a between-turns creator (`status = completed`, measured 2.44 s after its turn) is refused by the sidecar door as `terminal` with ZERO rows written; a mid-turn creator (`running`) is queued and consumed. Emperor's leading hypothesis **CONFIRMED by measurement**; alternatives (a) scope/filter and (c) stale cache **REFUTED** (the sidecar's own DB session sees the row); (d) version skew not discriminable in a same-version fence and refuted as the sole cause (the same-version rig reproduces the live body shape).

## Rig (fenced real boot, both processes from the worktree venv, one DB)
- MAIN `python -m daemon` on 127.0.0.1:8077 (livez+readyz 39.2 s, SLO 120 s) · public-surface SIDECAR on **127.0.0.1:19851** (`ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_HOST=127.0.0.1`, `…_BIND_PORT`, `ENSEMBLE_LIVE_VIEWS_EXTERNAL_BASE_URL`) · mock OpenAI-compatible LLM on 127.0.0.1:11500 (`stream:true` SSE, 166 tool schemas in the agent turn, `[[HOLD]]` blocks a turn until `/control/release`).
- Both boots prefixed `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 ENSEMBLE_RAM_GUARD=0`; fake HOME + per-process `ENSEMBLE_DATA_DIR` under a `mktemp -d` wave root; `ENSEMBLE_SELF_ENV=dev`; DB = worktree `.env` target `ensemble_dev` (app role cannot `CREATE DATABASE` → shared-DB mode, own rows deleted at teardown).
- Creators are written by the RUNNING daemon through its own chat-source path: `POST /api/sources` (`enabled:false, autostart:false`, type telegram) → `POST /api/sources/{id}/mappings` → `daemon/services/instance_lifecycle.py:2469-2476` stamps `metadata.source_type = "telegram"`, `agent_id = ari`. A PLAIN creator (`POST /api/instances`) is driven through a turn as well.
- Auth: the REAL public passcode lane (per-run Fernet key minted in-process with `ViewPasscodeService`, grant cookie, shell bootstrap `X-View-Write-Token`).
- Port deviation: the leader-assigned **:9850 is NOT usable from this worktree** — the live prod sidecar (pid 941855) holds the port NUMBER on 192.168.1.151 and the daemon's port-ownership guard refuses a second install (`PORT OWNERSHIP REFUSED (socket-holder) … evidence=positive-install-mismatch`, exit 78) regardless of bind address; no sanctioned override exists for the socket-holder path. The harness defaults to 9850 and FAILS LOUD in ~15 s quoting the guard line; runs used `--sidecar-port 19851`. Door behaviour is port-independent.

## The RED — creator A (chat-bound, between-turns) `d369ac75-9873-492d-9b5a-85963c6034ae`
Measured row after its turn: `status=completed · superseded_by=null · supersession_status=null · source_type=telegram · agent_id=ari · db=ensemble_dev` (reached `completed` 2.44 s after the turn ended). Daemon view: `status=completed, current_task=null, is_processing=null, liveness=null`.
Request (Angular-shape: header token, no auth cookie dependency, body note):
```
POST http://127.0.0.1:19851/views/public/interactive/19ee8106a2521dc536ea3d0c151d2b72/notify
X-View-Write-Token: <redacted sha8=7f01eedf>
{"message": "notify-real-creator A"}
```
Response — **HTTP 503**:
```json
{"error": "creator_instance_not_found",
 "reason": "creator instance is terminal — this surface never revives a finished creator (no signal was enqueued and no row was written)",
 "creator_instance_status": "terminal",
 "creator_signal": "refused:creator_instance_not_found",
 "answer_set_hash": "32fbfde6…",
 "committed_at": "2026-12-19T02:19:37.624224+00:00"}
```
— identical in shape to the live body from view `8d3bfbb880c5b29da0c24e2622b369f6`.
Zero-rows proof (before → after): `job_queue_items 0→0 · message_queue 0→0 · task 0→0 · job_locks 0→0 · creator_message_queue_all 1→1 (its own turn row) · creator_message_queue_notify_lane 0→0`.
Post-notify row: byte-identical status/timestamps — **the creator never woke** (waited for `running`: not reached).
Sidecar log: `02:19:37 daemon.routers.live_view_interactive WARNING [LiveViewInteractive] creator signal refused (view 19ee8106): creator instance is terminal — this surface never revives a finished creator (no signal was enqueued and no row was written) (CreatorSignalRefused)`.

## Creator B (chat-bound, mid-turn) `69895172-774d-4f20-b37f-9f2cf4f30436` — today's door works mid-turn
Row mid-turn: `status=running · source_type=telegram · agent_id=ari`. Request: `POST …/interactive/8b9eb7e8d614851af25b53a627107011/notify`, token sha8=79d7299d, body `{"message": "notify-real-creator B"}` → **HTTP 200**:
```json
{"notified": true, "committed": true, "answer_set_hash": "2656cc4e…", "last_notified_hash": "2656cc4e…",
 "job_id": "83a4d993-9ed5-4595-a4f4-d603910b3bec", "message_id": "316ff665-d5a3-4261-981a-9fe3c06e32a4",
 "creator_signal": "queued", "creator_instance_status": "ok", "committed_at": "…", "notified_at": "…"}
```
Counts before → after: `job_queue_items 0→1 · message_queue 0→1 · task 0→1 · job_locks 0→0 · creator_message_queue_all 1→2 · creator_message_queue_notify_lane 0→1`. After release: B's turn completed 1.72 s later; notify job `admission_state=done`, task `completed`, `message_queue.status=completed` (`work_id=83a4d993…`, idempotency `qa-notify:8b9eb7e8…:2656cc4e…`).

## Negative controls (today)
- C superseded `54989088-18d8-4d4c-81c0-9607d5262f3c` — row `status=idle · superseded_by=00d4e00b-2994-4e61-8b64-10289ae880a7 · supersession_status=pending · source_type=telegram` → **503** `{"error":"creator_instance_not_found","reason":"creator instance is superseded — the supersession fence refused the signal…","creator_instance_status":"superseded","creator_signal":"refused:creator_instance_not_found"}`; counts 0→0. Sidecar log: `daemon.services.supersession WARNING supersession: refusing superseded target instance 54989088… surface=G1: superseded-target-refused source_class=machine site=G1:_prepare_enqueued_message`.
- Unknown `fe33935f-9e9d-4e91-8f6d-33ad4c0a88f8` → **503** `{"error":"creator_instance_not_found","reason":"creator instance not found","creator_instance_status":"not_found"}`; counts 0→0; no row.
- Never-spawn fence holds even in the RED state: instance census 4 → 4.

## Hypothesis discrimination (runtime side)
Built the sidecar's engine/repository exactly as `daemon/standalone_public_lifespan.py:853-855` does, with the sidecar's env: `sidecar_session_sees_row` = **true** for A, B, C; `status_read` A=`completed`, B=`completed` (read post-release), C=`idle`; `current_database() = ensemble_dev`. Predicted branch for A (`completed` ∈ terminal set → refusal) matches the actual 503. ⇒ the refusal is the door's **deliberate terminal-set classification**, not a lookup/scope/cache failure.
Static trace (recon): `TERMINAL_CREATOR_STATUSES = {completed, error, terminated, failed}` at `daemon/services/sidecar_message_lane.py:89-91`; decision `:328-334`; closed error row + terminal mapping `daemon/routers/live_view_interactive.py:1044-1056`; `_refusal_signal` carries the ROW not the reason token (`:667-675`) — that is why terminal shows as `refused:creator_instance_not_found`. MAIN's own lanes revive `completed`: HTTP `daemon/services/instance_messaging.py:3363-3400` (terminal → RUNNING, checkpoint/thread reload), tool lane `daemon/tools/live_view_qa.py:970-1035` (no status check at all).

## Verdict lines (pack output, verbatim semantics)
- `today` (characterization): **PASS** — `A_between_turns_503_terminal, A_zero_notify_lane_rows, B_midturn_200_queued, B_at_least_one_row, C_refused, unknown_refused_not_found` all true.
- `required` (Emperor): **FAIL** — `A_between_turns_200_committed=false, A_at_least_one_row=false, A_woken_same_instance=false`; `never_spawn_instance_count_unchanged=true`; B/C/unknown as above. `RESULT: FAIL`, rc 1 — **178 s** (margin 122 s; builder smoke 232.7 s).

## Lane baselines on the untouched worktree (today)
| Contract | Lives at | Today |
|---|---|---|
| Lock exhaustion N≥10 / locks 0 | `tests/unit/test_live_view_notify_message_lane.py::TestTheGreenLeg` (`:835-947`) | PASS (10 notifies, 10/10/10 rows, `job_locks == 0`, all `done`) |
| Negatives: missing / terminal ×4 / superseded | unit `:597-676`, `:1724-1749`; e2e `negatives-creator` (`tests/e2e/live_view_notify_delivery_e2e.py:3775-3830`) | PASS — ⚠️ `[completed]` refusal is PINNED as correct at `:616` and `:1724-1749` (must flip with the fix) |
| Dedup (`answer_set_hash`) | unit `:677-720`, `:1018-1066`; e2e `negatives-cap-dedup` (`:3528`) | PASS |
| Per-view cap | unit `TestTheNotifyCap` `:950-1100`; e2e `negatives-cap-dedup` | PASS |
Unit file: `30 passed in 74.51 s` via `scripts/run_tests_scrubbed.sh` (use `--timeout=280`, NOT `-p pytest_timeout` — double registration aborts collection). E2e legs need `--sidecar-port 19850` (9850 guard): `negatives-creator` PASS 108.9 s; `negatives-cap-dedup` 1 FAIL (racy `job_locks` 0→1 count while the worker processed the queued jobs) then 3/3 PASS → flaky 1F/3P, documented, **not quarantined** (auto-skipping a real-boot cap/dedup control costs more than a 1-in-4 count race; fix = assert lane-row deltas excluding `job_locks` or wait for quiescence).

## Deviations / decisions
1. Sidecar port 9850 → 19851 (RED rig) / 19850 (e2e legs): port-ownership guard, see above.
2. Mock LLM instead of a provider: the worktree `.env` carries no `OPENAI_*` and the fence must not read other checkouts; the mock also gives the deterministic `[[HOLD]]` mid-turn.
3. Shared `ensemble_dev` (no `CREATE DATABASE` privilege) with own-row cleanup (16 tables, counts in evidence).
4. Rig env fences the unused MCP builtins (`MCP_DISABLE_BUILT_IN_WEBFETCH/CONTEXT7=true`) after run 1 stalled >60 s on their uvx/npx cold start under a fresh HOME (`137f943f2`; self-healing on a normal boot, `daemon/manager.py:3989`).

## Gaps
- No separate post-create snapshot of A's row (first snapshot is after-turn); D (plain creator) per-phase rows are in `evidence.json` but were not part of the verdicts.
- `predicted_branch` in the discriminator ignores the supersession join (cosmetic; no verdict consumes it).
- Runtime margin 122 s on the official run, 67 s on the builder smoke — a slow boot can still TIMEOUT; phases `up|red|down` exist for a split without relaxing the cap.
- The lane's e2e has no unknown-creator arm (unit only) — the RED harness covers it at real boot.
-ensure.md: Tier 0 (test-only diff). Static `dev.sh --timeout-graceful-shutdown 10` check: see the dispatch report.

## Fix-direction notes for the developer (not applied — product code untouched)
1. Treat `completed` as live-but-idle at the door (`sidecar_message_lane.py:89-91` / `:328-334`); keep `error|terminated|failed` and the supersession fence refused.
2. Route through the same enqueue path the FE uses (`enqueue_message_job`). Verify whether the terminal → RUNNING revive prelude (`instance_messaging.py:3363-3400`: checkpoint/history/thread reload) is executed inside the **sidecar** process (its lane calls the shared service) and whether the sidecar has the checkpointer/thread-reload dependencies; if not, the sidecar should only enqueue the wake row and let MAIN's worker revive — the Emperor's "same logic as the FE" must hold end to end.
3. Flip the unit pins that assert the overruled behaviour (`:616`, `[completed]` at `:1724-1749`; check `TestTheFenceIsNotWidened` ×4 at `:739-792`).
4. GREEN re-dispatch: `timeout 300 bash test/packs/live_view_notify_real_creator_red_test.sh --expect required --sidecar-port 19851` must print `RESULT: PASS` (A → 200 `committed:true`, ≥1 row, woken on the same instance).

---

# GREEN — product fix `61bfb4ccd4e31185c16c82decdfef8057be6447f` (same worktree, same lane)

Test-side commits on top: `d1894c5d2` (harness GREEN legs: wake-latency poller, `consumed`/`assistant_after`/notify-text proof, `--extra-terminal-leg`, self-contained `--phase park`) · `f033dcca3` (e2e cap-leg assertion fix, authorized) · `f070c6d2e` (CDP browser driver against a parked rig) · docs commits below. Emperor ruling 2026-12-18: `completed` = live-but-idle; the door delegates to the FE-equivalent shared lane; refused = not-found + superseded only.

## Verdict (one line)
**GREEN — `RESULT: PASS` (rc 0) in 151 s** (margin 149 s): all 14 `required` checks true. A `completed` creator is queued (200), revived on the SAME instance, MAIN claims the PENDING Task and runs a continuation turn that carries the notify text (`consumed` + `assistant_after`). Mid-turn unchanged; superseded/unknown still refused with zero rows; never-spawn census 5→5; an `error` creator is revived too (full delegation). No product defect observed.

## Item 1 — A (`completed`, between turns; real chat-bound Ari root `9c042722…`, view `871c5ae3…`)
Request: `POST http://127.0.0.1:19851/views/public/interactive/871c5ae3d5a9d98ee7de86ddb0476f9f/notify` · `X-View-Write-Token: <sha8 62390646>` · body `{"message": "notify-real-creator A"}` → **200**:
```json
{"notified": true, "committed": true, "job_id": "fe9d7f2b-91ee-4a99-8cc3-357b14b7f202", "message_id": "1122c932-531b-4a09-93de-fde355c7b154", "creator_signal": "queued", "creator_instance_status": "ok", "answer_set_hash": "655ed769…", "committed_at": "2026-12-19T05:52:44.967574+00:00"}
```
Lane counts before → after: `job_queue_items 0→1 · message_queue 0→1 · task 0→1 · job_locks 0→0 · creator_message_queue_all 1→2 · creator_message_queue_notify_lane 0→1`.
Wake timeline (UTC): notify_sent `05:52:44.880` → response `05:52:45.113` → **running `05:52:46.587` (+1.707 s)** → **claim `05:53:19.441` (+34.561 s)** → turn_start `05:53:19.892` (+35.012 s) → turn_end `05:53:20.064` (+35.184 s) → `completed`.
Proof: `consumed` ✓ (message `1122c932` `completed`, job `fe9d7f2b` done) · `assistant_after` ✓ (notify_index 6 → assistant_index 7, head "Mock answer.") · `notify_text_in_turn` ✓. Sidecar log `05:52:45 daemon.services.instance_messaging INFO Reactivating terminal instance 9c042722… (was completed) for new message`; MAIN log `05:53:19 daemon.services.job_feedback_observer INFO Observer (message branch): woke worker pool for pre-existing Task on job fe9d7f2b… / instance 9c042722… (no spawn; instance already exists for this message job)`.

## Item 2 — B (`running`, mid-turn, held by `[[HOLD]]`)
Request `POST …/8ca545fc3f2e6f1d0cf3fac8140d0ad3/notify`, token sha8 50530ab1 → **200** `{"notified": true, "committed": true, "job_id": "04cd19fd-…", "message_id": "dbc3fd37-…", "creator_signal": "queued", "creator_instance_status": "ok"}`; counts notify_lane 0→1, creator_all 1→2; after release the turn completed in 27.63 s, job `done`, task `completed`, message `completed` → consumed ✓ (unchanged behaviour).

## Items 3/4 — negatives (unchanged contract)
C superseded → **503** `{"error":"creator_instance_not_found","reason":"creator instance is superseded — the supersession fence refused the signal (no signal was enqueued and no row was written)","creator_instance_status":"superseded","creator_signal":"refused:creator_instance_not_found"}`, counts 0→0. Unknown → **503** `{"error":"creator_instance_not_found","reason":"creator instance not found","creator_instance_status":"not_found"}`, counts 0→0, no row.

## Item 5 — never-spawn
Instance census start → end = **5 → 5** (`never_spawn_instance_count_unchanged: true`) across all legs.

## Item 8 — E (`error` creator, `--extra-terminal-leg`)
After a `[[FAIL]]` turn the daemon wrote **`error`** (3.24 s). `/notify` (view `62e2753b…`, token sha8 bb50b3fb) → **200** `{"notified": true, "committed": true, "job_id": "8849eede-…", "message_id": "25444030-…", "creator_signal": "queued", "creator_instance_status": "ok"}`; running +1.888 s, claim +30.19 s, turn_start +30.609 s, turn_end +30.822 s → `completed`; continuation turn succeeds, `assistant_after` ✓. Sidecar: `Reactivating terminal instance 1287da63… (was error) for new message`.

## Wake latency — what it is and what it is not
The revive prelude is DB-only and immediate: notify → `running` in **0.2 s** (idle rig, browser leg) to **1.7–2.0 s** (GREEN runs). The variable part is notify → MAIN's claim of the PENDING Task: **0.2 s** on an idle shared queue vs **30–35 s** when `ensemble_dev` carries other tenants' `system_parallel_queue` backlog (the FIFO processor walks oldest queues first). This is the pre-existing wake gap the developer named (sidecar `safe_notify_all_pools` is a no-op → poll-interval + backlog latency), not the door. The browser leg observed the whole gap between `running` and the LLM call (+22 s), confirming the structure.

## Item 6/9 — unit on the fix commit (`61bfb4cc`)
`106/106 passed in 101.17 s`: lane `tests/unit/test_live_view_notify_message_lane.py` 30 passed (68.4 s) + router `tests/unit/routers/test_live_view_interactive_router.py` 76 passed (31.9 s), one scoped invocation via `run_tests_scrubbed.sh` (`--timeout=280`, outer `timeout 300`). Lock-exhaustion contract intact (`TestTheGreenLeg` idle + mid-turn: 10 notifies, 10/10/(11) rows, `job_locks == 0`, all `done`). The four former "refuses terminal status" pins are now REVIVE tests (`test_the_door_revives_a_terminal_creator_through_the_shared_lane`, `test_the_door_revives_each_terminal_status[completed|error|terminated|failed]`) and pass; router `test_notify_regression_live_session_delivery[COMPLETED]` passes; `creator_instance_terminal` has zero remaining references; superseded/missing/wrong-origin negatives, dedup, cap, `TestTheFenceIsNotWidened` ×4 all pass.

## Item 7 — lane e2e on the fix
Assertion fix `f033dcca3` (option b, 18+/1−): equality kept on the three enqueue lanes; `job_locks` count equality replaced by a job-id membership tripwire (the 429 creates no job id). Option (a) quiescence wait was tried and is infeasible — accepted notifies finalize at ~30 s each (real LLM turn), a 5-job drain ≈ 150 s busts the 280 s budget. **`negatives-cap-dedup` 3/3 PASS** (81 / 88 / 89 s) after the fix. **Flipped `negatives-creator` arm PASS** (188 s): terminated → 200 `notified:true, committed:true, job_id 5095ee50…, creator_signal queued, creator_instance_status ok`, instance revived to `running`; `consumed` at 8.4 s, `assistant_after` at 25.2 s, finalized 97.8 s (`job done`, task `completed`, message `completed`, `job_locks 0`), roles `[system, user, user]` → `next_assistant_index 3`; superseded arm still 503 `superseded`, lanes 0/0/0/0, `supersession_rows 1`.

## Item 10 — browser level (focused web automation)
**Part A — Angular shell DOM on the fixture** (`serve_qa_fixture.py` :9899 with BOTH pins `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 ENSEMBLE_RAM_GUARD=0`; `node tests/browser/qa_write_path_harness.mjs`, CDP :9333, vendored chromium-1223): **rc 0, 28/28 legs PASS in 43 s**. `notifyCreatorTerminalLeg`: `{status: 200, creatorSignal: "queued", jobIdPresent: true, doubleBefore: 2, doubleAfter: 3, oneNewEnqueue: true, pass: true}`; `notifyCreatorQueuedLeg` PASS (enqueue carries `instance_id`, `source=live-view-interactive`, idempotency `qa-notify:<view>:<hash>`); `notifyCreatorSupersededLeg` PASS (503 `superseded`, no enqueue). Screenshot `/tmp/notify-evidence-lc6Sww8G/shots/iqa-pass-2026-12-19T05-56-25-705Z.png`.
**Part C — REAL creator, REAL wake, real browser, parked rig** (`--phase park --sidecar-port 19852 --main-port 8076 --llm-port 11501`; driver `tests/browser/qa_notify_parked_rig_cdp.mjs`, chromium CDP :9334): creator `23490a93…` (`ari`, MAIN-created, `completed`), view `fc167739…`. Passcode interstitial (`#code`) → required answer saved (`data-save-state=saved`) → **real click on `#notify-btn`** on the template page (`daemon/services/live_view_qa_render.py`), waiter armed before the click → **200**:
```json
{"notified": true, "committed": true, "answer_set_hash": "1640649a…dfc905", "last_notified_hash": "1640649a…dfc905", "committed_at": "2026-12-19T06:07:12.256706+00:00", "job_id": "9da129e6-c73f-4756-ad02-ac8141766e93", "message_id": "35d7c60b-0175-415f-ac1f-9b09120f6d97", "creator_signal": "queued", "creator_instance_status": "ok", "notified_at": "2026-12-19T06:07:12.479508+00:00"}
```
UI signal `#notify-state` = "Notified 06:07:12". Wake: `running` at 06:07:12.664 (+0.2 s) → MAIN `Observer … woke worker pool for pre-existing Task on job 9da129e6… (no spawn)` at 06:07:34 → LLM continuation request 06:07:35.504 with the notify text `[live-view interactive] A viewer asked to be notified about the interactive view fc167739… (notifyrc-20261219T060448y A). answer_set_hash=1640649a…` → `Observer: finalized … status=completed … instance_was_terminal=True` → `completed` at 06:07:35.872 (+23.2 s end-to-end). Screenshots `parked-before-notify-…png` / `parked-after-notify-…png` under `/tmp/notify-evidence-lc6Sww8G/shots/`. Park released cleanly (rc 0, all PIDs gone, ports free).
**Coverage honesty:** the Angular shell's button × a REAL creator was NOT exercised — the qa-app bundle (`frontend/dist/frontend/browser/qa-app/index.html`) is not built on this host, so the Angular DOM runs only on the fixture (Part A) and a real creator is served only by the legacy template page (Part C). The cross becomes exercisable once the bundle is built and a rig serves it.

## Deviations / decisions
1. Ports: GREEN rig 19851/8077/11500; e2e legs 19850/8079; parked rig 19852/8076/11501; fixture 9899, CDP 9333/9334 — :9850 stays with the live prod sidecar (port-ownership guard), confirmed by the orchestrator.
2. Harness CLI: phases are `--phase up|red|down|park` (positional `park` is rejected by argparse); split `up|red` phases cannot be used in this sandbox (systemd `KillMode=control-group` reaps the daemons when a phase exits) — `park` is self-contained for that reason.
3. `tests/browser/README.md:107` omitted `ENSEMBLE_RAM_GUARD=0` (the developer's refusal cause) — corrected on the branch (test-doc fix).

## Residual gaps
- Angular QA shell × real creator (bundle not built on this host) — see coverage statement.
- `negatives-cap-dedup` dedup-repeat sibling leg shares the theoretical `job_locks` race exposure (0/4 historical failures) — same option-(b) pattern applies if it ever fires; out of the authorized scope.
- Wake latency depends on the shared `ensemble_dev` queue backlog (0.2–35 s to claim) — environmental, not the door; a dedicated queue/DB would show the pre-existing poll-interval gap alone.
- `today` verdict is a pre-fix characterization and is expected to FAIL post-fix (labelled as such in the pack output).

---

# FINAL HEAD PROOF — `56c34aedabe96fbdbfc4875371805a617718e974` (before the merge to latest)

Lineage: `56c34aeda` (tests/docs cleanup: dead `port_is_listening` removed, pack banner reworded "real-creator GREEN gate (RED pre-fix)", PACKS wording) ← `9bd2bee99` (tidier docstring) ← `81ce201f3` (tidier docs) ← `4ca9b6cfa` (review follow-up: superseded control parametrized idle|completed|terminated + decisions.md records) ← `22bce8202` (tester docs) ← `61bfb4ccd` (product fix). Everything after `61bfb4ccd` is tests/docs/docstrings; product logic unchanged since the GREEN — proven, not assumed, on this HEAD.

## Unit (one scoped invocation via `run_tests_scrubbed.sh`, outer `timeout 300` + `--timeout=280`)
**PASS — 108/108 in 105.79 s**: `tests/unit/test_live_view_notify_message_lane.py` **32** (30 + net +2 from the superseded control parametrization) + `tests/unit/routers/test_live_view_interactive_router.py` **76**. 0 failed / 0 errors / 0 skipped.
- Lock-exhaustion contract `TestTheGreenLeg` (`:872`): idle → `job_queue_items=10 job_locks=0 message_queue=10 task=10`; mid-turn → `… task=11` (10 signal tasks + the live-turn Task); all rows `admission_state == done`, `task_work_id == job_id`.
- `TestTheTerminalStatuses::test_the_door_revives_each_terminal_status[completed|error|terminated|failed]` ×4 PASS (enqueue succeeds, 1/1/1 rows, creator → `running`).
- Three superseded control legs `TestTheDoor::test_the_door_refuses_a_superseded_creator_without_reviving_it[idle|completed|terminated]` (`:654`, from `4ca9b6cfa`) PASS — refused with `reason == "creator_instance_superseded"`, status `superseded`, not revived, zero rows.
- Missing-creator negative, dedup (phantom-task cancel, dedup-does-not-burn-cap), cap (sixth → nothing written, kill switch, capped-commit skips auto-signal, read-failure fails open), router `test_notify_regression_live_session_delivery[COMPLETED]` — all PASS.
- No-write fence: tree clean after the run; the only mtime hit in the window is the pre-existing gitignored `data/logs/ensemble.log`.

## Real-boot GREEN pack (once, on this HEAD)
`timeout 300 bash test/packs/live_view_notify_real_creator_red_test.sh --expect required --sidecar-port 19851` → **`RESULT: PASS`** (rc 0) in **123.0 s** (margin 177 s), **11/11 `required`** (no `--extra-terminal-leg` on this pass; E's three checks are the only ones absent vs the 14-check GREEN).
- **A (`completed`, creator `331576cf…`)**: `POST http://127.0.0.1:19851/views/public/interactive/4d4e9c12…/notify`, token sha8 369ab588, body `{"message":"notify-real-creator A"}` → **200** `{"notified":true,"committed":true,"answer_set_hash":"b00d3712…","job_id":"2384a1d7-eb7b-44df-ad94-9b831c53bc47","message_id":"aad448e7-cef3-44d1-acc1-5c402bfef8d9","creator_signal":"queued","creator_instance_status":"ok","committed_at":"2026-12-19T07:59:42.746634+00:00"}`. Rows `job_queue_items 0→1 · message_queue 0→1 · task 0→1 · job_locks 0→0 · notify_lane 0→1`. Timeline: notify `07:59:42.645` → response +0.267 s → **`running` +2.027 s** → **claim +10.774 s** → turn_start +11.262 s → turn_end +11.504 s → `completed`; `consumed_row` ✓, `assistant_after_notify` ✓ (notify_index 6 → assistant 7, "Mock answer."), `notify_text_in_transcript` ✓. MAIN: `Observer (message branch): woke worker pool for pre-existing Task on job 2384a1d7… / instance 331576cf… (no spawn; instance already exists for this message job)`; sidecar: `Reactivating terminal instance 331576cf… (was completed) for new message`.
- **B (`running` mid-turn)** → 200 `queued` (`job_id 62d1df46…`), rows 0→1, post-release `completed` in 4.89 s (job `done`, task/message `completed`).
- **C superseded** → 503 `creator_instance_not_found` / `superseded` (superseded_by `f589e66e…`, pending), rows 0→0; **unknown** → 503 `not_found`, rows 0→0, no row.
- **Census 4 → 4** (never-spawn intact). Ports 8077/19851/11500 free before and after; daemons 0; own rows deleted (instances 4, mappings 3, message_queue 5, job_queue_items 5, task 5, supersessions 1, live-view rows, project 1). Evidence: `/tmp/notify-real-creator-evidence-1797667077-$` (copied to `.ephemeral/tester/EVIDENCE/2026-12-19-sidecar-notify-real-creator-green/final-head-56c34aeda/`).

## Verdict for the merge gate
The tested HEAD is **`56c34aedabe96fbdbfc4875371805a617718e974`**: unit 108/108, real-boot GREEN 11/11, lock-exhaustion contract green, superseded control green in all three production shapes (idle/completed/terminated), never-spawn intact, no product defect observed. (A docs-only commit recording this section lands on top of `56c34aeda`; it touches `.agents/tester/` only.)
