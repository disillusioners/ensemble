# Sonic Tester RESULTS — qa-notify-shell re-verify (v0.32.109, fix round 1, FRESH instance)

Task: qa-notify-shell — RE-VERIFY of the FIXED tip **15ee48241 (tag v0.32.109)** on a FENCED browser-real rig. This is a FRESH tester instance (the previous tester fa23a06b is not reused; its rig assets were taken over and extended).
Worktree: /home/nea/.ens-scratch/sonic-qa-one-button-test (detached @ 15ee48241; census row taken over → `wt.active.detached-15ee48241.sonic-qa-one-button-test`, mirror `.wt-census.json`).
Staged id: /home/nea/agents-ensemble/releases/v0.32.109 (manifest rollback_safe=true, source_commit=15ee48241…, staged_at 2026-12-20T07:04:09Z); `current` still → v0.32.103 (NO promote).
Fix round 1 delta under test: git diff 3379e464f..15ee48241 -- frontend/projects/qa-app = 7 files +459/−11 (F1 notify-404 de-escalation in qa-state.service.ts; F2 card `editing` output → `editedIds` → `unsavedEdits`; F3 503 committed_at message; F5 specs).

## Fences held
ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 + ENSEMBLE_RAM_GUARD=0 on every rig boot; per-variable POSTGRES_* scrub (`env -u` one-by-one); ENSEMBLE_DATA_DIR unset; mktemp FAKE_HOME inside the rig wrapper; one physical line per command; only recorded PIDs killed (the driver kills its own chrome pid, the harness its own booted pids); the live sidecar (192.168.1.151:9850) never contacted (rig binds 127.0.0.1:19852); jest/build/pytest run serialized (no rig boot concurrent). Token/passcode discipline: raw tokens parsed inside the pack processes, evidence carries sha8 only.

## Gate numbers (re-run on 15ee48241)
- jest projects/qa-app --maxWorkers=2: **5 suites / 79 tests, all pass** (5.9 s) — /tmp/sonic-qa-jest-v109.log
- npm run build:qa-app: **shell gate PASS** (budget verdict PASS; entry.js 272.0 kB) — first clean build sha256 entry.js `805f9806…`
- node scripts/qa-app-probe.mjs: **checks 92, passed 92, failed 0 → PASS** (dev check; the 3 [DEP] notes are pre-existing, unchanged)
- ENSEMBLE_SELF_ENV=dev pytest tests/unit/routers/test_live_view_interactive_router.py -q: **81 passed** (36 s, canonical venv)

## (i) staged-vs-tag-vs-fresh-build — byte-identical
sha256 over /home/nea/agents-ensemble/releases/v0.32.109/frontend/dist/frontend/browser/qa-app/ vs the stage tree (/home/nea/ensemble-src-wt-stage-v0.32.109-qa, verified earlier in-lane) vs my fresh build: **entry.js 805f9806…, entry.css bf90d0fb…, index.html 78f80f72…, main-BH36M4KX.js 805f9806… (== entry.js), styles-WK2LC5GU.css bf90d0fb… — ALL MATCH**. Reproducible build; no drift caveat.

## Rig waves (parked real-creator rig; real MAIN 18077 + real public-surface sidecar 19852 + mock LLM 11500)
All waves `tests/e2e/run_live_view_notify_real_creator.sh --phase park` + the kept orchestrators; every wave released (teardown rc=0, only run-owned rows deleted):
- wave yuihpcnk  (window1): core run1 controls/firstload/keyboard409 + run2 answer/notyet-reason/click200/disabled/edit-debounce — run1 PASS, run2 4/5 (edit-debounce leg's own early-break sampling artifact, see F2 below); negative-control invocation lacked the `shell-negative` flag (orchestrator bug, re-run in wave 3) — rig released cleanly.
- wave n1bfcwhj  (park2): orchestrator launched late → park expiry (RESULT: TIMEOUT rc=124, teardown still ran, no leak). No evidence consumed from this wave.
- wave _7k2k3h9  (window3): CORE 7/7 PASS + negative control PASS + (g) API legs all_pass + dbcounts. Rig released by explicit write after an orchestrator summary-print crash (release file written manually, teardown clean).
- wave h4oznokv  (window4): F2 fixed-window timeline + F1 interception (i)(ii) + F1 recover (iii) + wake — **all PASS**; RESULT: PASS rc=0.
- wave rv120oln  (window5-mutant): MUTANT run — `disabled` leg RED as required; RESULT: PASS rc=0 (rig side), driver rc=1 (the mutant's expected red).
Evidence root: /tmp/sonic-v109-evidence/{window1,window3,window4,window5-mutant}/ + /tmp/sonic-v109-park{1,2,3,4,5}.log.

## Positive control (shell on the wire) — wave _7k2k3h9 driver-core.json
appRoot (`qa-root`) present=true; `/views/public/qa-app/entry.js` **fetched, HTTP 200** (network_log entryJs status 200); `[data-testid="notify-btn"]` present; `[data-testid="commit-btn"]` ABSENT; element `#notify-btn` ABSENT (template discriminator); footer button count == 1 with testids ["notify-btn"]. (A later same-page revalidation in window4 logs a 304 for entry.js — cache revalidation, the 200 is the wave-3 fetch.)
Note: the commissioned shorthand `<app-root>` maps to the bundle's actual root element `<qa-root>` (selector 'qa-root', app.component.ts:14) — same convention the previous leg recorded.

## Negative control (template page) — wave _7k2k3h9 driver-negative-template.json
SHELL_LEGS=controls,shell-negative against parked view B's TEMPLATE page → PASS (rc 0): appRootPresent=false, shellNotifyBtn=false, templateNotifyBtn=true. The vacuous-pass trap is closed (a naive one-button check passes on BOTH pages; only the shell discriminators distinguish).

## Proof (a) first load, never notified — PASS
`firstload`: notifyDisabled=false, reason "required questions unanswered", footer single button. `notyet-reason` (answered, never notified): disabled=false, reason **"changes not yet notified"**, chip "Saved".

## Proof (b) required missing → click → 409 inline, deltas 0 — PASS
Enter-activated (keyboardActivated=true, Tab reaches the button in one hop) → ONE POST /notify → **409 {"error":"required_unanswered","missing_question_ordinals":[1],"missing_question_ids":[…]}**; inline region [data-testid="inline-error"] role="alert" renders the verbatim typed message (includes "missing ordinals: 1"); NO success notice; role=status/aria-live=polite on the reason; aria-describedby="notify-reason". dbcounts-after-run1 (fresh view): job_queue_items 1 / task 1 / message_queue 1 / commits 1 / answers 1 — the ONLY row set is the later (c) notify's (window3 dbcounts-after-core: 2 commits = core 200 + the aborted (ii) click's real 200; the 409 wrote nothing).

## Proof (c) all required answered → ONE click → one combined 200 — PASS
notifyCount=1, commitCount=0 (network log), status 200 {notified:true, committed:true, answer_set_hash == last_notified_hash (hashesEqual=true), job_id present, creator_signal="queued"}; notice "The creator has been notified."; commit row +1; ZERO /commit requests on every driver run of all waves.

## Proof (d) after a successful notify → DISABLED, forced click fires NO request — PASS (clean tip)
disabled=true, reason **"no changes since last notify"**, noRequestOnForcedClick=true (driver-core, window3 + window1 run2 `disabled` leg).

## Proof (e) edit → ENABLED again — PASS
After the auto-save ack (chip "Saved"): disabled=false, reason "changes not yet notified".

## (f) keyboard / a11y — PASS
Tab: textarea → notify-btn in ONE hop; Enter activates natively (text:"\r" CDP detail; the POST fired without a JS fallback); aria-busy/"Working…" sampled during the in-flight POST (busySeen=true); inline error role="alert"; reason role="status" aria-live="polite"; aria-describedby="notify-reason". Not asserted (visual only): .notify-reason styling; actual screen-reader announcement.

## F2 FIX CHECK (headline) — wave h4oznokv, leg edit-debounce: PASS
Fixed-window sampling (0–1.6 s, no early break). Timeline (t=0 at the input event):
- **7–657 ms (the 700 ms debounce, chip null — draft pending): ENABLED, reason "unsaved changes"** — 16 consecutive samples, every one `enabled|unsaved changes`
- 719–763 ms (auto-save in flight, chip "Saving…"): enabled, "unsaved changes"
- 807 ms (ack): chip "Saved", enabled, reason **"changes not yet notified"**
duringDebounceStates = ["enabled|unsaved changes"]; f2_gap_seen=false. The old-tip symptom (7–644 ms DISABLED / "no changes since last notify" — reproduced and evidenced by the previous leg at 3379e464f) is GONE. Multi-question last-uncheck path: **not verifiable on this rig — every parked question is type "text"; a multi question would be needed** (the fix covers it in code: setDirty fires on toggleMulti including the empty-set branch; jest carries 5 card `editing` spec cases).

## F1 FIX CHECK (CDP Fetch interception, wave h4oznokv) — leg f1-intercept + f1-recover: PASS
- (i) ONE POST /notify intercepted → 404 {"error":"view_not_found"}: **NO fatal panel** (fatalText null), form + question list + notify button present, **draft intact** (17-char textarea value byte-equal before/after), dismissible notice rendered: "The view was not found (404) — re-checking the current state. If the view was removed, this page will update." — **Dismiss clicked → notice gone** (noticeDismissed=true), and the fix's **/state re-load issued** (stateReloads=1).
- (ii) then GET /state intercepted → 404 on a page boot → **the fatal 'not-found' panel via load()**: [data-testid="fatal"] present, text "This view no longer exists." + Reload button, form gone. (Genuine-deletion path; driven by navigating while /state is intercepted — the notify-200 path reconciles through silent refresh(), so a page boot is the load() carrier.)
- (iii) interception released → **the shell recovers**: fresh boot renders the shell, edit re-enables, ONE click → **real 200 notified=true**, no fatal after.
network_log (window4): notifyResponses [{404 intercepted}, {200 real}]; commitResponses [].

## MUTANT (sensitivity — MUST go RED): PROVEN RED, then restored
Mutation: `canNotify` drops `!this.notifyDisabledByHash()` (qa-state.service.ts, marked MUTANT comment). Rebuilt: entry.js sha256 `84159a75…` (≠ clean 805f9806…).
Wave rv120oln driver-mutant.json: click200 PASS (server unaffected), **`disabled` leg FAIL** — disabled=false (button ENABLED after a successful notify), reason still "no changes since last notify", **noRequestOnForcedClick=false (the forced click FIRED a request)** → driver rc=1. The hash-gate break is caught by check (d) exactly as designed.
Restore: `git checkout -- frontend/projects/qa-app/src/app/services/qa-state.service.ts` → `git status --porcelain -- frontend/` EMPTY → rebuilt: **entry.js 805f9806… == the first clean build == staged/tag bundle**; shell gate PASS again. No other check ran on the mutant bundle.

## (g) API controls — wave _7k2k3h9 apilegs.json: all_pass=true
- dedup200: unchanged-set /notify → 200 {"notified":false,"reason":"no_changes_since_last_notify"} with equal hashes; rows_delta 0.
- unauthorized: 401 {"error":"write_token_invalid"} (token_sent_sha8 d903edd7); rows_delta 0.
- cap429: **429 {"error":"notify_rate_limited","count":5,"limit":5} + Retry-After: 3575**; the capped request wrote zero rows (ledger stayed 5 jobs/5 tasks/5 mq/5 commits).
- superseded (view C): **503 {"error":"creator_instance_not_found","creator_instance_status":"superseded"}** — zero rows.
- terminated (view T): **503 {"error":"creator_instance_terminated","creator_instance_status":"terminated"}** — zero rows ("revival requires a human").
UI fatal-panel render for 401 remains not-driven-in-browser (token baked into the page); the mapping + shared setStateFromError path is covered by jest + the API legs.

## (h) revive wake — wave h4oznokv leg wake: PASS
After the shell's notify 200 against the chat-bound completed creator (A): MAIN polled — creator **running at 07:52:17.533Z → completed at 07:52:29.523Z** (timeline recorded, final_status completed). The shell click wakes the completed creator and it runs to completion — the revive path proven on the shell surface.

## Not-verifiables / honest gaps
- Multi-question last-uncheck path (F2): no multi question on the rig (all type "text"); covered in code + jest, not browser-proven.
- Screen-reader announcement of the role="alert" region (no AT in the rig) and .notify-reason CSS (visual only).
- 401 fatal-panel render in-browser (token baked into the page; API leg + jest cover the mapping).
- window1's edit-debounce leg (wave yuihpcnk) carried a driver sampling artifact (early break mid-debounce mis-labelled afterAck) — superseded by window4's fixed-window leg; the wave-1 raw timeline still shows 0–644 ms DISABLED?no-changes → enabled|unsaved changes from 708 ms, consistent with the fix.
- park2 (n1bfcwhj) expired unparked (orchestrator launched late; teardown clean) — no evidence claimed from it.
- The wave-3 orchestrator crashed AFTER all legs at the summary-print (dict body slice) — release file written manually; legs' evidence unaffected; orchestrator fixed (finally-release) for windows 4/5.

## Census / worktree / durability
- Census row taken over: key `wt.active.detached-15ee48241.sonic-qa-one-button-test` (owner sonic-tester, base 15ee48241, heartbeat updated; taken_over_from the previous key recorded). Local mirror `.wt-census.json`. Shared-KV mirror (ensemble_dev shared_context_metadata): this lane has NO KV tool — the shared-side row mirror + deletion of the stale previous key `wt.active.detached-3379e464f.sonic-qa-one-button-test` is left to a KV-capable lane (leader/reclaim); the local mirror is deleted at Close Gate time.
- Pack assets committed on branch **sonic/qa-notify-shell-pack** (pathspec-limited: the 4 test/packs/qa_shell_sonic_* scripts + the PACKS.md row + this RESULTS file) and pushed to origin — BRANCH ONLY, never latest.
- Worktree closed via the Close Gate (receipt line in the report).

## Verdict
ALL commissioned items verified on the fixed tip 15ee48241 (tag v0.32.109): gates (jest 5/79, build PASS, probe 92/92, router pytest 81), positive+negative controls, (a)–(f) core, F1 interception (i)(ii)(iii), F2 debounce timeline, mutant RED + restore, (g) API controls, (h) revive wake, (i) staged-vs-tag byte-identity.
