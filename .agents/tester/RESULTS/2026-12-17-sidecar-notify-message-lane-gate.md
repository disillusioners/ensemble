# sidecar `/notify` message-lane delivery fix — tester gate (fix/sidecar-notify-message-lane)

**Date:** 2026-12-17 → 2026-12-18 · **Commissioner:** leader (giter front door) · **Tester:** tester (gate lead) · **Worktree:** `/home/nea/ensemble-src-wt-sidecar-notify-fix` · **Base:** `92abbcae1` · **Commissioned tip:** `3fea3d92b` → fix round 1 (`a84f065a1`) → fix round 2 = **FINAL product HEAD `5be910205`** (product frozen; test commits on top).

**Verdict summary:** product legs A2 / delivery ×2 / negatives ×2 / custom-agent / browser **PASS** at product == `5be910205`. **Scale legs FAIL their N≥10 contract under the 300 s pack cap** (measured ceiling 3/10 in-budget; N=10 functional contract holds by DB truth only). Tier-2 regression: pending. Test-only review items (MA-2/3/4/7/9/10, G7, G9) landed in tests/e2e + tests/browser.

## 1. What the Emperor will literally see on a shell view's notify during the soak (observed on the real boot)

`POST /views/public/interactive/{view_id}/notify` with the baked write token, after `/answer` + `/commit`:

| Situation | Status | Body (fix-round-2 shape) | Timing (observed) |
|---|---|---|---|
| creator **running** (tool in flight) | **200** | `notified:true`, `committed:true`, `answer_set_hash` == `last_notified_hash` (and the **persisted** stamp equals it), `job_id`, `message_id`, `creator_signal:"queued"`, `creator_instance_status:"ok"`, `committed_at`, `notified_at` — **no `creator_instance_id`** | commit→notified **204 ms**; consumed at the creator's **next LLM call** **40.1 s** (after `bash sleep 45` returned); next assistant turn 53.2 s; job/task/message **finalized 166.8 s** |
| creator **idle** | **200** | same shape | commit→notified **0.235 s**; a real turn (`assistant_after` 49.5 s); consumed 20.4 s; finalized **88.0 s** |
| creator **terminal** | **503** | `error:"creator_instance_not_found"`, `reason:"creator instance is terminal — this surface never revives a finished creator…"`, `creator_instance_status:"terminal"`, `creator_signal:"refused:creator_instance_not_found"`, `answer_set_hash`, `committed_at` — **no `notified` / `last_notified_hash` / `notified_at`**; stamp row not written | zero rows; creator stays `terminated` |
| creator **superseded** | **503** | same six-key envelope, `creator_instance_status:"superseded"` | zero rows; supersession 1→1; instance `idle`→`idle` |
| creator **agent_id unresolvable** | **503** | `error:"enqueue_failed"`, `creator_instance_status:"agent_not_found"`, `creator_signal:"refused:enqueue_failed"` | zero rows |
| **6th notify within the hour** | **429** | `error:"notify_rate_limited"`, `creator_signal:"capped"`, `limit:5`, `window_seconds:3600`, `count:5`, `retry_after_seconds` + **`Retry-After: 3595`** header; no `notified` | nothing written; stamp unmoved |
| **same commit again** (dedup) | **200** | `notified:false`, `reason:"no_changes_since_last_notify"`, `creator_signal:"queued"`, `answer_set_hash == last_notified_hash`, `last_notified_at` | no new row |

The notify text the creator receives (transcript, index 6 after the tool-call assistant at index 4): `[live-view interactive] A viewer asked to be notified about the interactive view <id> (…). answer_set_hash=…` + fenced **UNTRUSTED VIEWER DATA** block; the creator's next turn opened *"The mid-turn notify signal has been received and handled."* / *"I've confirmed the context: this is the notify job dispatched to me as the creator instance…"* Final states in both delivery arms: `job_queue_items.admission_state=done`, `task=completed`, `message_queue.status=completed`, **`job_locks=0`**.

## 2. Legs

| Leg | Product sha | Harness sha | Result | Evidence |
|---|---|---|---|---|
| S0 recon | `3fea3d92b` | — | DONE | tree clean; venv `.pth` → WT; fence `ensemble_dev`; **Tier-2: `daemon/api.py` touched** |
| A unit (pre-final) | `3fea3d92b` | — | PASS 189/189 | lane 18 · role 57 · router 75 · qa_render 39 |
| **A2 unit (final)** | **`5be910205`** | — | **PASS 264/264** | lane **30** · role **57** · router **75** · registry **102** (`tests/test_registry.py`); recounted **RED 7/5/0/0 · idle 10/0/10/10 · mid-turn 10/0/10/11 · CAP 5/0/5/5**; new-contract controls (503 six-key, stamp-on-truth, `task_id_refresh_failed` ⇒ retry 200 with persisted stamp, post-commit failure ⇒ `queued`, cap 429 + nothing written, dedup before cap, never-spawn, vocabulary) all PASS; `creator_instance_id` = one internal var `live_view_interactive.py:681` |
| **delivery-midturn** | **`5be910205`** | `6f1e92ff0` | **PASS** | §1; order 4<6<7; persisted stamp == hash; wave 355 MB reclaimed; sandbox 0→0; ports free |
| **delivery-idle** | **`5be910205`** | `6f1e92ff0` | **PASS** | §1; wave 338.8 MiB reclaimed; sandbox 0→0 |
| **negatives-cap-dedup** | **`5be910205`** | `6f1e92ff0` | **PASS** | §1; lane 5/0/5/5 unchanged across the 6th; stamp unmoved; dedup no new row |
| **negatives-creator** | **`5be910205`** | `6f1e92ff0` | **PASS** | §1; real supersession path (sidecar log `G1: superseded-target-refused`); sidecar answered both |
| **custom-agent** | **`5be910205`** | `6f1e92ff0` | **PASS** | sidecar log `custom-agent discovery: registered 28` (the SIDECAR resolved it); positive 200 + final done/completed/completed/0 + transcript; negative 503 agent_not_found, zero rows |
| **scale-midturn N=10** | **`5be910205`** | `c093666b0` | **FAIL (×2)** | `budget exhausted: finalized 3/10 within 280.0s` (realistic and fast creator alike); **mechanism**: per-notify work 2.7–5.2 s but consecutive processings start **~30.6 s apart** = the queue's dispatch/claim interval between creator wake turns ⇒ N=10 ≈ 300 s dispatch, cannot fit 280 s at any creator style; 10/10 notifies 200, `distinct_hashes==10`, stamp == last hash, `job_locks 0`; probe HTTP 202 but **no `message_queue` row** (probe-terminal unobservable); `post_teardown_db_truth` 3 done + 7 queued/pending; an earlier capped N=10 wave (pre-hardening, MAIN outlived the wave) drained **10/10 done/completed, locks 0, counts 10/0/10/11** — DB truth only |
| **scale-idle N=10** | **`5be910205`** | worktree HEAD `cf589eeb7` (daemon from the `5be910205` export) | **FAIL (in-budget)** | `budget exhausted: finalized 5/10 within 280.0s` (poll window 154.5 s; fast creator, `agentic-mini`); cadence: first finalize 4.6 s then **29.4 / 31.0 / 30.8 / 29.9 s apart** — the same ~30 s dispatch/claim interval as mid-turn; 10/10 notifies 200, `distinct_hashes==10`, stamp == last hash; probe **200** with its own `message_queue` row but task `pending` (**terminality NOT-OBSERVED** — the 200 is queue acceptance only); `job_locks` 0 at the last poll snapshot, **1 at teardown** (the probe being claimed); `admission_states` 5 done + 5 queued; wave 338.7 MiB reclaimed; sandbox 0→0; ports free; df 83.55 → 83.41 GB |
| **browser notify leg** | **`5be910205`** | `5b0efd3c0` → `dc1dc85d2` | **PASS** | 26/26 legs · 38/38 @`6f1e92ff0`; **28/28 legs · 40/40 passConditions** @`dc1dc85d2` (42 s); fixture pins SQLite (MA-9) + rolling-window cap leg (G9) |
| **D Tier-2 regression** | `5be910205` | — | PENDING | recipe `whole-tree-base-proven-diff` from pristine exports HEAD vs `92abbcae1` |

## 3. Disk backstop (front-door tap closed)

`df -B1 /` **BEFORE 10,527,531,008 → AFTER 17,620,144,128 avail** (+7,092,613,120 B). **11 sandboxes deleted**, **0 refused**, **0 skipped-live** (no sandbox had a holder or was a registered worktree — the "one refused" premise: none was refused). Manifest (gitignored): `.pytest-scratch/disk-teardown-manifest-20261217T190048Z.json`. Bulk breakdown of one 665 MB sandbox: `code/` export 469 MB, `home/` 193 MB (`.npm`/`.cache`), logs <1 MB — no venv copy. `.pytest-scratch/` sweep +20,539,993 B (council-round2 + a dead session pid); manifest kept. Gate-run df: 89.25 → 84.43 GB avail across the real-boot packs, never within 80 GiB of the 8 GiB floor.

**Runner teardown + retention** (`370895b5b`, `3ba827152`): `finally` + `atexit` + SIGTERM/SIGINT→SystemExit; stale sweep (>20 min, skips live/fresh, never evidence dirs); `flock` one-wave cap (second wave **exit 2** — proven live); sparse export 128.7 MiB; shared npm/uv caches outside the wave glob; 8 GiB backstop in the runner. Baseline test `tests/e2e/test_live_view_notify_harness_hygiene.py`: **7 → 11 passed** (pass-path + forced-failure sandbox-count deltas, atexit net, `--keep`, escape guard, sweep removed/kept, lock refusal, MA-7 token-shape grep, redacted-summary-is-printed, G7 sweep, gitignore). Validation smoke: wave 338.5 MiB reclaimed, sandbox count **0 → 0**.

## 4. Review items (test-only) landed

MA-2 (smoke raises when the creator never receives) · MA-3 (scale/delivery PASS requires `done` + `completed`; failed/dead_letter/cancelled/queued-at-budget ⇒ FAIL) · MA-4 (probe to terminal; `distinct_hashes == N`; `admission_states == ["done"]*N`) · MA-7 (redacted summary printed; header allow-list; cookie/auth headers dropped entirely; hygiene grep) · MA-9 e2e-side (fixture per-variable `POSTGRES_*`/`DATABASE_URL*`/`PG*` scrub + `_SqliteEngineGuard` + `db_backend` exposed and asserted; negative control with 13 ambient Postgres vars) · MA-10 (scale default **N=10**; docstrings truthful; outer cap stays **300 s** — internal budget 280 s yields an explicit verdict, never a SIGTERM) · G7 (evidence sweep option) · G9 (rolling-window cap leg via `/__fixture__/cap/advance`, window read from the shipped 429 body).
Commits: harness `b5c269097`, `5cf6b73b5`, `df7682acf`, `14c86e356`; browser `dc1dc85d2`; re-point `6f1e92ff0`.

## 5. Per-leg hygiene (G7/G12/G14)

Every real-boot pack: harness exit 0 (PASS packs) / 1 (in-budget FAIL verdicts); wave dir removed by the harness (escape guard ran; 338–355 MB reclaimed each); **sandbox count 0 → 0** every run; `wave-teardown.json` children SIGTERM exit −15 in ~0.27 s; `ports_free {8079:true, 9850:true}`; df recorded before/after; evidence dirs `/tmp/notify-e2e-evidence-<ts>-<pid>/` (gzipped logs); no token / `view_grant=` shape in any gate transcript (scanned). Stale-sweep line (validation run): `[sweep] reclaimed 0 B (0 dir(s) removed, 0 kept)`. Unit legs (G14): `ENSEMBLE_PYTEST_SCRATCH_ROOT=<mktemp>` + `DAEMON_LOG_DIR=<mktemp>/logs`, scratch removed after.

## 6. Product defects vs test defects

- **Product: none found** on any PASS leg. Two product-side properties recorded, not defects: (a) message-lane dispatch cadence ~30 s between creator wake turns (scale ceiling); (b) a mid-turn probe message may be admitted (HTTP 202) without a `message_queue` row for that instance.
- **Test defects (mine, fixed):** harness docstring/implementation mismatch (advertised scenarios not implemented — gate pack refused to run); smoke proved enqueue only (never waited for finalization); smoke passed when the creator never received (MA-2); unredacted summary/headers (MA-7); fixture not pinned to SQLite (MA-9); scale defaults < contract (MA-10); loose terminal sets (MA-3); probe asserted only HTTP 200 (MA-4); **7.7 GB sandbox leak** (teardown only on the clean path).

## 7. Pre-existing reds

None inside the four lane suites at `5be910205`. Known pre-existing, not in these legs: `tests/unit/test_guideline_absent_config_neutral_pins.py` (3 failed), an order-dependent import-graph test, the `TestPhase1SeedDefaults` pair (`tests/unit/services/test_live_views_service.py:244/:270`), everything in `QUARANTINE.md`. Tier-2 verdict pending.

## 8. Follow-ups NOT fixed

1. **Scale N≥10 vs the 300 s cap** — the review asked for a scenario-aware `timeout 600`; the test-lead rule is a non-negotiable 300 s pack cap, so the harness was changed to always yield an in-budget verdict instead. The contradiction is open: either the cap is raised by the gate owner for scale only, or the scale contract is restated to the measured ceiling (3 in-budget; N=10 by DB truth).
2. Probe-to-terminal is unobservable within budget: the mid-turn probe showed 202 with no `message_queue` row; the idle probe's row existed but its task was still `pending` when the budget verdict fired — MA-4's hard requirement is unreachable on these paths, and the "unblocked" wording must not rest on the HTTP status.
3. Per-notify latency series and predicted `N_max` print only on the success path.
4. No browser `agent-not-found` leg (real-boot custom-agent pack covers it).
5. Dedup-does-not-burn-cap-budget is not exercised in E2E (unit covers it).
6. Dev-DB residue (tagged `notify-e2e-*` projects/instances/views/custom agents + queued jobs from the cap/scale runs) is disclosed by the harness and left in place; `/tmp/iqa-chrome-*` scratch remains.
7. The three lane unit suites are still **PACKS.md-unregistered** (Improvement Notice: "a pack that is not registered is not gate-verifiable").
8. MAIN outlived a capped wave by ~4 min in the pre-hardening N=10 run; mechanism unproven, ordering is now children-first.
