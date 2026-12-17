# qna-angular-spa — Final verification gate (pre-merge)

**Date:** 2026-12-16 (19:18Z → ~22:30Z)
**Commissioner:** giter (front door) · **Tester:** tester (gate lead) · **Lane:** `feature/qna-angular-spa`
**Tips gated:** commissioned tip **`10dc7a935`** (items 1–6; 8 commits over merge-base `e1cc38123`, 48 files, +10365/−76, **no core-seam file touched**) → tip advanced mid-gate to **`d524872b4`** (parent `10dc7a935`; 9 files, +279/−53: `daemon/config.py`, `daemon/services/live_view_qa_render.py`, `daemon/standalone_public_lifespan.py`, 5 test files) — items 7, 6b, 8.
**Execution shape:** every suite serialized ("one at a time" per the commission), every command under a hard `timeout`, pristine `git archive <sha>` exports for everything after the worktree was observed dirty (a sibling lane committed during the gate; see Anomalies). Throwaway artifacts only under `/tmp`.

| Item | Tip | Result | Counts |
|---|---|---|---|
| 1 Daemon unit/integration (live-views routers/services, standalone public role, config gates, qa tools, mint census, negative sweep) | 10dc7a935 | **PASS** | 990 collected / 988 passed / 2 failed = known `TestPhase1SeedDefaults` pair · **net-new 0** |
| 2 Contract legs (E9 I–VIII, closeouts, t1–t5, (x)(y)(z)) | 10dc7a935 (working copy, hash-pinned) | **PASS** | 76/76 (I–VIII 23, closeouts 9, t1–t5 13, (x) 2, (y) 6, (z) 3) + 20 extra spa_shell nodes |
| 3 Shell stage fixtures | 10dc7a935 (export) | **PARTIAL — 1 PASS / 2 TIMEOUT (Gap)** | `test_guidelines_payload.sh` PASS 49/49 (177 s); `test_stage_plugins_tree.sh` TIMEOUT ×2 @300 s; `test_release_journal.sh` TIMEOUT @300 s — no tally reached (budget, not assertion) |
| 4 Browser harness `qa_write_path_harness.mjs` | 10dc7a935 (export) | **PASS** | 21/21 legs · 33/33 passConditions · exit 0 · 42 s · negative control 401 `write_token_invalid` |
| 5 SPA gate (`build:qa-app` → postbuild → probe) | 10dc7a935 (clean tree) | **PASS** | probe 70/70 · nonce negative control ×1 · budget 269.7 kB (< 400 kB) · dist 568 K · absolute `/views/public/…` URLs · `<base>` 0 |
| 6 **E2E** (real fenced sidecar :9850 + passcode + real browser) | 10dc7a935 (export + tip-built bundle) | **FAIL (11/12 rows)** | S1–S6, S8, S9, rotate, default-selector PASS; **S7 `/notify` → 503 DEFECT** |
| 7 New-tip re-run of the 5 named files + glob-gap sweep | d524872b4 (export) | **PASS** | 251/251 (37/39/118/49/8) · sweep 14 files / 482 nodes PASS |
| 6b E2E re-check (focused rows) | d524872b4 (export + tip-built bundle) | **P1 DEFECT-CONFIRMED · P2–P5 PASS** | S7 503 persists; S1–S5, rotate, default, S8 mermaid PASS; no boot refusal |
| 8 Full item-1 set at the new tip | d524872b4 (export) | **PASS** | 993 collected / 991 passed / 2 failed = the known pair · **net-new 0** · OP2 parity node passes under the amended fence (A 549/549 87 s; B 442/444 184 s) |

## Verdict

**NOT READY as specified.** One defect blocks the commission's required E2E: **notify is non-functional on the public-surface sidecar** (S7). Everything else in the shell contract is proven end-to-end on the *real* sidecar boot path at both tips. Item 3's two over-cap fixtures are an evidence Gap (budget), not a known failure.

## Defects

### 🔴 D1 — `/notify` → 503 on the sidecar boot path (blocks the gate's E2E spec; present at 10dc7a935 AND d524872b4)
- **Repro:** on a public-surface sidecar (`ENSEMBLE_LIVE_VIEWS_STANDALONE_ROLE=public-surface`, `python -m daemon`), publish a shell view, grant the passcode, then with the baked write token: `POST /views/public/interactive/<vid>/answer` → 200, `POST …/commit` → 200, **`POST …/notify` → 503** `{"error":"enqueue_failed","reason":"enqueue failed (AttributeError)","creator_instance_id":…,"creator_instance_status":"unknown"}`; `last_notified_hash/at` stay null; SPA shows "Your commit was saved, but the creator could not be notified."
- **Mechanism:** `daemon/standalone_public_lifespan.py:487` wires `app.state.manager = BoardServiceShim(board_service)`; the shim's attribute set is pinned to exactly `{"board_service"}` (`:626` at 10dc7a935 / `:627` at d524872b4`, zero `enqueue_message_job` hits in the file); `daemon/routers/live_view_interactive.py:962` calls `await manager.enqueue_message_job(...)` → `AttributeError` → caught `:976` → 503 at `:1574-1590`. Sidecar log: `[LiveViewInteractive] creator message enqueue failed (view …): AttributeError`. The sidecar's startup manifest already includes an enqueue-only `job_queue_service`, but the notify lane never reaches it.
- **Why the browser harness did not catch it:** `tests/browser/serve_qa_fixture.py:604-631` wires a `_FixtureManager` that owns `enqueue_message_job` — the fixture masks the real wiring.
- **Blast radius:** notify on the two-process deployment (view.ensem.dev sidecar) only; `/commit` is unaffected (auto-signal best-effort → 200 with `job_id:null`). Not a security or data-integrity defect; it is a functional gap in one of the six interactive endpoints the lane serves "verbatim".
- **Attribution:** `standalone_public_lifespan.py` is lane-NEW; the Q&A-on-sidecar surface did not exist at base (no `reports` root on the sidecar), so this is lane-attributable, not pre-existing.
- **Suggested fix:** give `BoardServiceShim` an `enqueue_message_job` that delegates to the sidecar's `job_queue_service` (or route notify to the main daemon by design), extend the shim attribute-set contract, and add a test that POSTs `/notify` through the **real** `create_public_surface_app` wiring (not the fixture manager) asserting 200 + an enqueued job.

## E2E scenario table

| Row | 10dc7a935 | d524872b4 | Evidence |
|---|---|---|---|
| S1 passcode gate → `view_grant` cookie | PASS | PASS | gate 200 → POST 303 → `Set-Cookie: view_grant=…; Path=/views/public/reports/e2e-shell.html; HttpOnly; Secure; SameSite=Lax; Max-Age=86400` |
| S2 shell page headers: CSP == `_shell_csp_value` (byte-equal, in-process import) + COOP/nosniff/Referrer-Policy/no-store | PASS | PASS | CSP contains `frame-src 'self'`, `worker-src 'none'`, `connect-src 'self'`, `base-uri 'none'`, `frame-ancestors 'none'`; `Cross-Origin-Opener-Policy: same-origin`; `X-Content-Type-Options: nosniff`; `Referrer-Policy: no-referrer`; `Cache-Control: no-store` |
| S3 shell marker detected (`<meta name="ensemble-view" content="spa-shell">` in first 64 KiB) | PASS | PASS | S2's shell CSP is the server-side sniff proof |
| S4 bootstrap JSON present in raw HTML (`#ens-qa-bootstrap`, view_id + token) then **removed** from DOM | PASS | PASS | `waitForFunction(() => !document.getElementById('ens-qa-bootstrap'))` resolved |
| S5 `/state` 200 → renders | PASS | PASS | state questions 3 == rendered `[data-testid="question-card"]` 3 |
| S6 answer → commit | PASS | wire-level PASS | `POST /commit` 200 carrying `X-View-Write-Token` == baked token; server state `commit.state="committed"`, `answer_set_hash`, `committed_at` |
| **S7 notify** | **FAIL 503** | **DEFECT-CONFIRMED 503** | D1 above |
| S8 detail dialog → mermaid renders | PASS | PASS | iframe `…/detail/1?embed=overlay` 200 → `pre.mermaid svg` ≥ 1; asset `/views/public/assets/mermaid/mermaid.min.js` 200 with **`Access-Control-Allow-Origin: *`**; screenshot `/tmp/qna-e2e2-evidence-20261216T215800Z/detail-dialog-p5.png` |
| S9 token hygiene (localStorage / sessionStorage / cookie / URL / resource URLs / console / pageerror) | PASS | n/a (not re-run) | 0 leaks; grant cookie HttpOnly (not visible to JS) |
| Rotate-token = re-publish | PASS | PASS | new ≠ old (len 43), bootstrap `view_id` unchanged, old token → 401 `write_token_invalid`, new token → 200 |
| Default selector still `template` (no `?spa`) | PASS | PASS | marker absent, CSP byte-equals `_interactive_csp_value`, template-shaped body, no `?spa` in HTML / state JSON / request URLs |

Sidecar facts (real boot path, no fixture): role from env only (`ENSEMBLE_LIVE_VIEWS_STANDALONE_ROLE=public-surface`, no CLI flag) → `_serve_public_surface` → `create_public_surface_app`; bind `127.0.0.1:9850`; **`ENSEMBLE_LIVE_VIEWS_EXTERNAL_BASE_URL=http://127.0.0.1:9850`** (well-formed; no boot refusal at either tip); data dir + SQLite DB + scratch Fernet key under `/tmp`; startup manifest `role=public-surface` with the 9-service allowlist, version 0.32.81.

## ensure.md status (worktree copy; Tier 1 — no core seam touched; scoped by blast radius)

- **Critical — no regressions in the change set's packs:** 988/990 at 10dc7a935 with the only reds the pre-existing `TestPhase1SeedDefaults` pair (`tests/unit/services/test_live_views_service.py:244`, `:270` — video-artifact seed drift, known, NOT the lane's); 251/251 + 482/482 + 991/993 at d524872b4 (same 2 known reds). The qna suites are **pack-unregistered** (see notices) so they ran as ad-hoc scoped packs with dual-layer timeouts.
- **Critical — `dev.sh` carries `--timeout-graceful-shutdown 10`:** PASS (static, `dev.sh:159`).
- **Critical — concurrency/deadlock pack (`concurrency_atomic_unit_test`)** and the sync-DB-on-loop item it covers: **not run — out of blast radius** (the diff touches no concurrency/instance-messaging/task-processor/job-queue file; ensure.md scopes Core to the change set's packs).
- **Important (async-caller greps, original deadlock scenario):** out of blast radius — not run.
- **Release Gate:** not triggered (Tier 1 by the mechanical core-seam rule).
- **Item 3 fixtures vs ensure.md:** `test_guidelines_payload.sh` PASS; the other two could not reach a tally under the pack cap (Gap).

### ensure.md / PACKS.md Improvement Notices (read-only files — surface, never edit)
1. **Registered budget vs pack cap:** PACKS.md registers `test_release_journal.sh` at **1800 s** (rows ~3484/6144; also records `timeout 600 ⇒ RC=124`) while ensure.md keeps a 5-min cap per pack → this pack needs a TTQA split (Test Architecture Fix) or an explicit budget exception; at 300 s it yields no evidence.
2. **Stale registration:** PACKS.md row ~3507 says `shell_stage_plugins` `<1 min` (31/31 at dc17a9142); on this host the fixture's 17 `stage.sh` invocations take ~85 s each (60 s bounded agents walk saturating under concurrent-lane load) → > 300 s. Re-measure and either split or record the real budget.
3. **Unregistered suites:** the entire qna-angular-spa surface (spa_shell, public_lane, standalone_public_role, config gates, qa tools, mint census, negative sweep, `qa_write_path_harness.mjs`, `serve_qa_fixture.py`) has no PACKS.md row — "a pack that is not registered is not gate-verifiable" (the project's own doctrine).
4. **Un-quarantined known reds:** the 2 `TestPhase1SeedDefaults` failures are documented as pre-existing but are not in QUARANTINE.md; ensure.md says pre-existing failures must be quarantined, not left to red the gate.
5. **Fixture masks real wiring (test-architecture):** `serve_qa_fixture.py`'s `_FixtureManager` provides `enqueue_message_job`, so the browser harness cannot observe D1; add a real-factory notify test.

## Non-blocking observations
- `tests/unit/test_daemon_negative_sweep.py::TestOp2DataDirParity::test_relative_spelling_of_the_same_dir_passes` goes red whenever an ambient `ENSEMBLE_DATA_DIR` is set (the parity check at `daemon/standalone_public_lifespan.py:154` reads that var first — correct deploy-gate behavior); the test should `monkeypatch.delenv("ENSEMBLE_DATA_DIR", raising=False)` to be hermetic. Proven by a causation leg (passes with the var unset; my fence had set it).
- Importing `daemon.api` appends to CWD-relative `data/logs/ensemble.log` (`daemon/logging_setup.py:72`); gate runners should set `DAEMON_LOG_DIR` to scratch.
- `test_release_journal.sh` binds ephemeral localhost stub ports below 10000 (e.g. 4849, 2892) — fixture design, outside the mock-port convention; no conflict observed.

## Gaps (explicit)
- `test_stage_plugins_tree.sh` (the fixture that exercises the stage commit `2db0fd958`'s qa-app required-source guard; pre-fix baseline 17 pass / 21 fail) and `test_release_journal.sh`: **no post-fix counts obtained by this gate** — both exceeded the 300 s cap on this loaded host before any assertion tally. **Gap ACCEPTED by the gate owner — closed by the devops lane's serialized counts on the same tree: `test_stage_plugins_tree` 38/0, `test_guidelines_payload` 49/0, `test_release_journal` 467/19 (19 pre-existing GNU-debt). Not re-run.**
- S6/S9 browser legs were not re-run at d524872b4 (delta touches neither the SPA nor the interactive router); S6 closed wire-level (commit 200). S8's screenshot from the first E2E run was lost to scratch cleanup (assertions recorded); the 6b run preserved one.
- `concurrency_atomic_unit_test` and the Release Gate: not run (out of blast radius / not triggered).

## Anomalies / fences
- Anomaly `6ae36382`: a sibling lane edited the commissioned worktree during the gate (porcelain 0 → 9 between 19:13Z and 19:44Z; later committed as `d524872b4`). Items 1 and 5 ran on a clean tree; item 2 on the dirty copy with hash-pinning (pack files byte-identical before/after); everything after ran on pristine exports.
- RAM guard: `budget-reservation-saturated` refusals and one 325 MiB `cgroup-oom-kill` (E2E split into two browser sessions); one attribution leg SIGKILLed under host memory pressure and re-run. Anomaly `a9a1b2a9` (worker-filed).
- No source modified; no commits; no promote; no daemon restart; :8088 never contacted; :9850 verified free before each boot and after each cleanup (exact-PID); live install mtimes diff-identical before/after; no network beyond 127.0.0.1.

## Workers (instance ids)
qna-inv `bc2162f8` · qna-spa-gate `38f7e313` · qna-daemon-suites `d4c86a04` (items 1, 2, 7, 8) · qna-shell-fixtures `dfa7691f` · qna-harness `0a577e23` · qna-e2e `a22b3490` (items 6, 6b). Skills: `test-pack-execution` ×5 workers, `e2e-test` ×1 (feedback recorded by each).

## Gate change — round-5 security ruling (supersedes D1's framing) and re-run at 71bc32002

**Re-run at `71bc32002` (D1 fix, in place, port 9850):** E2E PASS under the *old* expectation — `POST /notify` → 200 `{"notified":true,"job_id":"d17ae78d-…","creator_instance_status":"ok"}` with a matching `message`/`queued` job row; browser 13/13 incl. the SPA's Notify control ("The creator has been notified.") and S8 mermaid `svg` + `ACAO: *` (screenshot `/tmp/qna-e2e3-evidence-20261216T231722Z/detail-dialog-n2.png`); rotate and default selector PASS; shim attribute set `{"board_service","job_queue_service"}` with `enqueue_message_job` (`standalone_public_lifespan.py:137`); fixture wires the **real** `BoardServiceShim` (`serve_qa_fixture.py:531`, `:560-564`, collaborators doubled); dist tip-exact (frontend diff empty). **Daemon suite at `71bc32002`, in place: 999 collected / 997 passed / 2 failed = the known pair, net-new 0** — `test_standalone_public_role.py` 55/55 (20 s), routers 549/549 (86 s), seven files 393/395 (174 s); sha-attributed by reflog (HEAD last moved 22:50:48Z; no entry after; tracked clean before/after every invocation; worktree ignored-set diff identical, scratch root + DAEMON_LOG_DIR redirects honored).

**Ruling (gate owner, after round-5 review):** the `71bc32002` 200 trades a loud 503 for a **slot-exhaustion DoS** — the sidecar's Task-less message row is claimed by MAIN into ACTIVE holding a `job_locks` slot and never terminalizes (no Task → `JobFeedbackObserver` never finalizes); 5 notifies exhaust `system_parallel_queue` (`concurrency_limit=5`) and block the project's entire parallel queue until restart; any page viewer can trigger it. The 200 therefore asserted a delivery that never happens. **D1 as originally filed ("503 = defect") is SUPERSEDED.**

**Interim fix (A) and the new notify gate:** `POST …/notify` → **503 with a clear, honest code** (NOT `creator_instance_not_found`), **zero JobItem rows created**, **zero queue slots held** — asserted directly against DB/queue state, not just the status code; `/commit` and the other five D2=K endpoints unaffected. The 200-and-delivers path is escalated to the Emperor (out of scope).

**Tester observation carried into the new gate:** at `71bc32002` the shim's `enqueue_message_job` also let **`/commit`'s auto-signal enqueue a `message` job** (`5cffde84-…`, `queued`, `agent_id=ari`, `priority=5`) — the same Task-less row class. The DoS guard must therefore assert zero JobItem rows / slots after `/commit` too (expected there: `job_id:null`, no row), otherwise the vector simply moves from `/notify` to `/commit`.

**Status:** HOLD for the new commit sha; then the full gate runs in place on that tip with the notify gate above. **Gate-owner confirmations:** (1) `/commit` auto-signal is ASSERTED as part of the zero-row/zero-slot check — under ruling (A) the shim refuses all enqueues, so `/commit` must still return 200 with the auto-signal failure swallowed as best-effort and create no JobItem row / hold no slot; a non-200, a row or a slot there is a defect reported with its code path. (2) Item 3 Gap ACCEPTED — closed by the devops lane's serialized counts on the same tree (`test_stage_plugins_tree` 38/0, `test_guidelines_payload` 49/0, `test_release_journal` 467/19 with the 19 pre-existing); not re-run by this gate. (3) Port 9850 unless the rogue-containment guard blocks it — then an isolated port, stated.

## Final gate at `e734ace68` (interim fix A) — in place, no repo copies

Tip `e734ace68602c524bcf57bf23efdb7590eef5787` (parent `71bc32002`; 5 files +474/−119: `daemon/routers/live_view_interactive.py`, `daemon/services/job_queue_service.py`, `daemon/standalone_public_lifespan.py`, `tests/unit/test_standalone_public_role.py`, `decisions.md`). HEAD never moved during any run (reflog: landed 00:19:16Z; runs 00:28Z–02:40Z). Port **9850** used throughout; no rogue-containment refusal in this environment.

| Leg | Result | Counts / evidence |
|---|---|---|
| E2E N1 `/notify` honest refusal | **PASS** | `/commit` **200** `{"ok":true,…,"job_id":null}`; `/notify` **503** `{"error":"public_surface_delivery_unavailable","reason":"creator delivery is unavailable on the public-surface sidecar — the notification signal is not enqueued from this surface (round-5 interim ruling; no job row is written and no queue slot is consumed)","creator_instance_status":"delivery_unavailable",…}`; second `/notify` identical; **`jobs=0 locks=0` before commit, after commit, after both notifies**; `/state` commit persisted, `last_notified_*` null; wrong token → 401; state 200 · detail 200 · embed 404 ×2 |
| E2E N1b `/commit` auto-signal | **PASS** | 200 with the auto-signal swallowed (`job_id:null`), zero rows / zero slots |
| E2E N2 S1–S5 | **PASS 8/8** | grant cookie attrs; CSP byte-equals `_shell_csp_value`; COOP same-origin; nosniff; no-referrer; no-store; marker; bootstrap present→removed; `/state` 3 == 3 cards |
| E2E S7-UI | **NOT-RUN (RAM)** | fleet reservation saturated (`budget-reservation-saturated: fleet_remaining 44.6 MB < admission floor 268 MB; reserved 6.02 GB of 6.07 GB`) — anomaly `994a61bb`. Static closure: any 503 → `'unavailable'` → "Your commit was saved, but the creator could not be notified. Retry the notify." (`frontend/projects/qa-app/src/…/qa-api.service.ts:171`, `qa-state.service.ts:45-48`); success text only `if (ack.notified)` (`:286-289`); retry is user-driven. Same text observed live at 10dc7a935 on the identical bundle |
| E2E S8 | **wire PASS · svg NOT-RUN (RAM)** | detail 200; `mermaid.min.js` 200 with `Access-Control-Allow-Origin: *`; svg + screenshot inherited from `71bc32002` (frontend diff empty) |
| E2E N3 rotate · N4 default | **PASS · PASS** | new≠old, same view_id, old→401, new→200 · template marker absent, CSP == `_interactive_csp_value`, no `?spa` |
| Static (A) checks | **PASS** | shim raises `PublicSurfaceDeliveryUnavailable` at `standalone_public_lifespan.py:206-212` BEFORE any lookup/row/slot; `job_queue_service` built but NOT wired into the shim (`:737-760`); attribute set `{"board_service","job_queue_service"}` (`:882-883`); router maps the typed refusal at `live_view_interactive.py:1027` ahead of the generic path (`creator_instance_not_found` / `"ok"` unreachable on this path); reachability sweep: no public-role path to a message/Task-less JobItem; fixture wires the REAL shim, no bypass |
| Daemon suite (in place) | **PASS** | role file **56/56** (33 s) · routers **549/549** (87 s) · seven files 393/395 = the 2 known (182 s) · delta's own surface (interactive router/csp/service) **163/163** (178 s) |
| Contract legs | **PASS 76/76** | I–VIII 23, closeouts 9, t1–t5 13, (x) 2, (y) 6, (z) 3 (+20 spa_shell) |
| SPA gate + probe | **PASS** | build 9 s `shell gate: PASS`; postbuild; probe `checks: 70 passed: 70 failed: 0`; nonce negative control ×1; budget 269.7 kB; `<base>` 0; probe port 35765 |
| Browser harness | **PASS** | in place; 21/21 legs · 33/33 passConditions · exit 0 · 43 s · negative control 401 `write_token_invalid` · import guard under $WT (`.pth` → sibling worktree, appended after PYTHONPATH). Notify legs run the shim's dispatch mechanics over the fixture's queue double (records, never raises) — "delivery available" branch; the (A) refusal is covered by the role file (56/56) + the real-boot E2E. Harness/README unchanged in the commit range |

**Verdict at `e734ace68`: no defect found. The interim (A) contract holds end-to-end on the real sidecar (honest 503, zero rows/slots before and after commit and notify; `/commit` 200 `job_id:null`), the shell contract is intact, every named test surface is green except the 2 known seed-drift reds. Two browser rows (S7-UI live, S8 svg live) are NOT-RUN for environment reasons (RAM fleet saturation, anomaly `994a61bb`) and closed by static evidence + the identical bundle's live behaviour at earlier tips. Open scope questions: Tier-2 whole-tree leg (core-seam path touched by a log-only helper) and the 22 unclassified exploratory reds.**

**Tier-2 note (ensure.md):** the delta touches `daemon/services/job_queue_service.py`, a mechanical Tier-2 core-seam path. The change is **log-safety only**: module-private `_idempotency_log_prefix(key)` (+21/−2) truncates the idempotency key (`qa-notify:{view_id}:{hash}`) so the view id never appears in INFO lines (O5); no API/behavior change. A whole-tree dual-side leg was not run (not in the frozen gate; see open questions).

**Exploratory job-queue sweep (over-broad by the tester's dispatch — 112 files / 3137 nodes):** 22 reds in unrelated subsystems, **unclassified** (no base leg: repo copies restricted): `test_checkpoint_retention_lane_pins` (1F+2 log-E), `test_child_report_next_turn_execution` (3), `test_anomaly_cluster_assignment` (1), `test_anomaly_report_tool_registration` (1), `test_api_router_extraction` (2), `test_coder_developer_migration` (5), `test_job_continue_concurrency_gate` (1, order-dependent), `test_long_tool_nudge` (1), `test_mapper_e1_stranger_spawn_refusal_pin` (1), `test_mission_reconciliation_sweep` (1), `test_phase4_manager_decomposition` (1), `test_skill_keeper_confinement` (2). 21/22 deterministic across 3×; the 2 "errors" are daemon LOG lines (`task_processor … unexpected keyword argument 'dispatch_chain'`), not test errors. None on a named surface; none plausibly dependent on a log-prefix helper.

Evidence: `/tmp/qna-e2e4-evidence-20261217T010651Z/` (N1/N3/N4, sidecar logs, ROWS.md), `/tmp/qna-e2e5-evidence-20261217T012450Z/` (retry, evidence-p2.json).

## Evidence locations
`/tmp/qna-e2e-evidence-20261216T213018Z/` (item 6: evidence*.json, dbread.json, sidecar logs, publish.log — token/passcode redacted) · `/tmp/qna-e2e2-evidence-20261216T215800Z/` (item 6b: ROWS.md, evidence-p2/p5/default.json, sidecar*.log, detail-dialog-p5.png) · `/tmp/qna-spa.MbTf7W/` (item 5 build/postbuild/probe logs) · `/tmp/stage-plugins.0RvdIi` (item 3 hang evidence, safe to delete).
