# HANDOFF — Q&A Angular shell: ONE "Notify the creator" button + the answers-unchanged hash disable gate

HANDOFF_PATH = .agents/shared/planning/sonic-team/qa-notify-shell/HANDOFF.md

- Commission: sonic-leader, 2026-12-20 (Emperor's ask Discord ~10:45 ICT, binding addition ~10:55 ICT: "disable that button when answers didn't change from last button click … we have that feature before on previous version, just check and use that again"). Route STANDARD. STAGE ONLY — no promote, no daemon restart.
- Task worktree `/home/nea/ensemble-src-wt-qa-notify-shell` · integration branch `feature/qa-shell-notify-one-button`.
- **Base:** `origin/latest` `f47b0bfa0cdeee4406dcb0acc8462474f288b5f8` (v0.32.103 lineage; re-synced at push time — see §Release).
- **Merged tip (integration, before the bump):** `445475697`. **Release tip (bump merged):** `3256ac4ae` · `pyproject.toml` version `0.32.104`.
- **Slot:** `v0.32.104` (next free at dispatch; re-resolved at push time — see the leader report). **Staged id:** the stage runs AFTER this commit by design; the post-release refresh at the end of this file records the staged id and the Close Gate receipts.
- **Complexity verdict:** medium (§Complexity self-assessment).

## Files touched across modules

### Module qa-shell-notify — `sonic/qa-shell-notify @ 17a6bcdd2`, merged `783a0de43` (slot 1) — the FE vertical
- `frontend/projects/qa-app/src/app/services/qa-state.service.ts` — hash gate computeds, `canNotify`, `notify()` success/error adoption, typed 409 → inline; `commit()` / `canCommit` / `commit-*` notices removed
- `frontend/projects/qa-app/src/app/services/qa-api.service.ts` — `QaApiError.code` + `.detail` (additive), error body read on `!ok`, 409 split by slug, `commit()` removed
- `frontend/projects/qa-app/src/app/models/qa.models.ts` — `AnswerAck.answer_set_hash?`, `NotifyAck.committed?/committed_at?/notified_at?`; `CommitAck` removed
- `frontend/projects/qa-app/src/app/app.component.html` — one button + always-visible `notify-reason`; commit button removed
- `frontend/projects/qa-app/src/app/app.component.scss` — `.notify-reason`; `.btn-secondary` removed
- NEW `frontend/projects/qa-app/src/app/services/qa-state.service.spec.ts`, NEW `…/services/qa-api.service.spec.ts`, NEW `…/app.component.spec.ts`
- Not touched: `app.component.ts` (no change needed), `qa.models.spec.ts` (normalizers unchanged)

### Module qa-server-pin — `sonic/qa-server-pin @ 7fbf15e62`, merged `c5abb0efe` (slot 2)
- `tests/unit/routers/test_live_view_interactive_router.py` (+12/−1): zero-commit-row assertions behind the notify required gate

### Module qa-probe-sync — `sonic/qa-probe-sync @ 31cda2b97`, merged `445475697` (slot 3)
- `frontend/scripts/qa-app-probe.mjs` (+146/−31): dev probe re-synced to the one-button shell (also repairs the pre-existing 87b01e08a `detail-btn` drift)

### Module qa-release-bump — `sonic/qa-release-bump @ e219f6ebf`, merged `3256ac4ae` (slot 4)
- `CHANGELOG.md`, `pyproject.toml`, `daemon/__init__.py`, `tests/test_api.py`, `uv.lock` (`! New version 0.32.104`, the 5-file bump convention)

**Server production code: UNTOUCHED** — zero edits under `daemon/**`; the frozen template page `daemon/services/live_view_qa_render.py` untouched; `/commit` and `/notify` remain callable for API users and the template page (not converted). No user-bus-lane file, no satellites file touched.

## What changed

1. **One action.** The footer has exactly ONE button, `data-testid="notify-btn"`, labelled **"Notify the creator"** ("Working…" in flight, `aria-busy`). "Commit answers" and EVERY client path to `/commit` are gone (button, `QaStateService.commit()`, `QaApiService.commit()`, `CommitAck`, the `commit-*` notice kinds, `canCommit`).
2. **Composition = SERVER (already existed; chosen, not built).** One click = ONE `POST /notify`. Evidence — `daemon/routers/live_view_interactive.py` `notify_interactive_creator` (from L1757): `_authorize` → `_job_budget_allows` → `service.read_state` → **required gate** `assert_required_answered` (409 `{"error":"required_unanswered","missing_question_ids":[…],"missing_question_ordinals":[…]}` BEFORE dedup, no commit row) → **dedup** 200 `{"notified":false,"reason":"no_changes_since_last_notify",…}` → **cap** 429 `notify_rate_limited` + `Retry-After` → commit → enqueue through the typed door → 200 `{notified, committed, answer_set_hash, last_notified_hash, committed_at, job_id, message_id, creator_signal, creator_instance_status, notified_at}`. Pinned by `test_notify_success_body` (L787 `committed is True`; L791–793 `answer_set_hash == last_notified_hash == the committed hash`), `test_notify_required_unanswered_beats_the_dedup_short_circuit` (L845+), `test_notify_required_multi_answered_empty_list_is_409_with_ordinal` (L1180+). **No server defect found.** No client-side commit→notify sequence was added.
3. **Disable gate — the §8.7 mechanism REUSED, not re-invented.** `disabled = (answer_set_hash !== null && answer_set_hash === last_notified_hash) && !unsavedEdits`, plus the existing busy / rate-limited / offline / fatal blocks. `canNotify` has NO `can_commit` term. Both hashes come from the SERVER: `/state` top-level fields, every `/answer` ack (the real ack carries `answer_set_hash` — service L1524, router-backstopped L1383–1411 — now adopted by the FE), and every `/notify` 200 (both branches) adopted as BOTH hashes (the template's `adoptServerHashes` rule: adopt, never compute). `unsavedEdits` in an auto-save shell = an in-flight save OR a failed save (`savingIds ∪ erroredIds` non-empty) — the analogue of the template's `hasUnsavedEdits()` (which compared DOM drafts to saved values).
4. **Hash-gate provenance (file:commit, confirmed in-tree):** `77121f9d8` P1 canonical hash (`live_view_interactive_service.py`, 2026-12-14) → `a438c49f4` P3 router dedup + `answer_set_hash` (`live_view_interactive.py`) → **`3575d0f69` P4 renderer: ONE notify action + hash-disable** (`live_view_qa_render.py` `updateNotify`, ~L496–540) → `4720a78af` required gate before dedup → `1e7cb2f0a` / `61bfb4ccd` / `1991da21b` (typed door, shared FE-equivalent lane, terminated creator refused). **Why the shell dropped it:** the Angular shell was born (`250518c5e`, 2026-12-16) as a TWO-button surface mirroring the server's two routes, with `canNotify` ≡ `canCommit` (`fatal===null && can_commit && !blocked`); `d1528face` (same day) carried `last_notified_hash` in the MODEL / `normalizeQaState` only and never touched `canNotify`. No commit between the shell's birth and this base changes `canNotify` — the rule was never ported, not deliberately removed.
5. **First-load semantics (template parity, stated):** `last_notified_hash === null` ⇒ `hashUnchanged` false ⇒ the button is **ENABLED**, reason **"changes not yet notified"**. Required missing + never notified ⇒ ENABLED, reason "required questions unanswered". Reason line always visible with the template's four verbatim strings.
6. **Required gate AT THE CLICK.** With a required answer missing the button stays ENABLED; the click hits `/notify` → 409 → the API layer preserves the body → the inline `role="alert"` region (`data-testid="inline-error"`) shows `required_unanswered — nothing was committed and the creator was not notified (missing ordinals: 1; missing ids: q1)`; NO notice banner; nothing committed, no notify (server fact, now pinned). The old shell discarded the 409 body and `messageFor` mislabelled it as a dedup conflict — both fixed.
7. **a11y:** one focusable button; `aria-busy` + "Working…" while in flight; `aria-describedby="notify-reason"`; reason `role="status"` `aria-live="polite"`; errors in the `role="alert"` inline region.
8. **Behaviour changes beyond the pure port (honest list):** (a) a 429 on notify no longer overwrites the rate-limit notice + countdown with a conflict banner; (b) a 401 / interstitial / 404 on notify now routes to the same fatal panels `saveAnswer` already uses (session expired → reload instruction) instead of a generic "Something went wrong" notice; (c) the 'conflict' message for notify no longer says "already notified" (a 409 is never the dedup); (d) the 503 message is neutral ("The creator could not be notified right now. Retry the notify.") — no "your commit was saved" claim from the client.
9. **Dev probe re-synced** (`frontend/scripts/qa-app-probe.mjs`): leg 1 rewritten for the one-button flow + hash gate + typed 409; the mock `/state` hash is now a sha256 of the answers (was a constant `hash-1`); the mock `/notify` mirrors the real composition; `detail-btn` → `detail-popup-btn`. It had been broken at base since `87b01e08a` (2026-12-19) removed `detail-btn`.

## What is UNTESTED

- **Browser-real × real daemon** (Angular shell served as `renderer=shell` on a fenced rig): NOT run by this lane — the tester owns PROOF (a)–(e) plus the second-notify cap/dedup, `write_token_invalid`, superseded-creator refusal, `creator_instance_terminated`, and the revive path. Nothing in this commission touches those server behaviours; they are pinned by the router suite, not re-proven live here.
- The dev probe drives the built shell against a **mock server** under the plan-§5.2 D3b CSP constant, not the daemon-derived `_shell_csp_value` (named `[DEP]`, pre-existing); its other two `[DEP]` surfaces (N1 daemon-half premise, mermaid CORS) are also pre-existing and unchanged.
- The `/notify` 401 / interstitial / 404 DOM render is covered through the API mapping + the shared `setStateFromError` path, not by a dedicated DOM spec.
- `.notify-reason` styling is visual only (no spec asserts CSS).
- `tests/test_api.py` beyond the health/version assertion was not re-run after the bump (the bump rewrites one string; prior releases follow the same practice).
- The stage's `rollback_safe` is DERIVED by stage.sh (not asserted) — see §Known risks.

## Known risks

- **Failed-save semantics:** an errored answer keeps the button ENABLED (`unsavedEdits`), so a click commits the SERVER's set (without the failed edit) and notifies — this is the template's behaviour ("unsaved changes" ⇒ enabled); the footer still shows "N answers not saved". If the Emperor wants notify BLOCKED while an answer is unpersisted, that is a one-line policy change (`unsavedEdits` → `erroredIds().size > 0` blocks) — not made here.
- **Adoption vs reconcile race:** an `/answer` ack adoption and the following `refresh()` are both server-sourced; whichever lands last wins. Benign (both are truths about the server at different instants), and the next ack re-syncs.
- **Dedup-200 adoption:** adopting both hashes on a dedup 200 disables the button; a concurrent edit's ack re-enables it. Correct, but it means a viewer can never click into a dedup from this UI (the server's dedup stays the API/template safety net).
- **Probe coverage is mock-server-based**; it is a developer check, not a gate, and not a substitute for the tester's fenced rig.
- **Stage payload carries the satellites lane's migration** `daemon/migrations/versions/20261219_120000_create_satellite_audit_events.sql` (on `origin/latest` since `49f9cf158`, NOT from this commission; it contains `DROP TABLE IF EXISTS satellite_audit_events`). This commission's migration delta is zero. `ENSEMBLE_ROLLBACK_SAFE` is therefore left UNSET and derived by stage.sh; the derived value is in the leader report.
- The user-bus lane may take a slot concurrently; the slot is resolved at push time and never forced.

## How to verify

On the merged tree (`/home/nea/ensemble-src-wt-qa-notify-shell` @ `3256ac4ae`; node via `~/.nvm/versions/node/v24.23.0/bin`; do NOT symlink `node_modules` — jest's resolver rejects it):
```sh
cd frontend && npm ci --prefer-offline --no-audit --no-fund
npx jest projects/qa-app --maxWorkers=2          # expect: Test Suites: 5 passed, Tests: 64 passed
npm run build:qa-app                              # expect: "shell gate           : PASS"
node scripts/qa-app-probe.mjs                     # expect: checks: 92  passed: 92  failed: 0
cd .. && ENSEMBLE_SELF_ENV=dev /home/nea/ensemble-src/.venv/bin/python -m pytest tests/unit/routers/test_live_view_interactive_router.py -q -p no:cacheprovider   # expect: 81 passed
```
Evidence recorded by this lane: jest 5/64 and build PASS at `c5abb0efe`; probe 92/92 at `445475697`; router 81 at `c5abb0efe`; all re-run at the release tip (leader report).
Browser-real (tester, fenced rig — rig seeds `tests/e2e/run_live_view_notify_real_creator.sh` + `tests/browser/qa_notify_parked_rig_cdp.mjs`, with `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 ENSEMBLE_RAM_GUARD=0` and a per-variable `POSTGRES_*` scrub): build the shell (`npm run build:qa-app`), serve it as `renderer=shell`, then: (a) first load ⇒ button ENABLED, reason "changes not yet notified", NO commit button; (b) click with a required answer missing ⇒ 409, inline `required_unanswered … (missing ordinals: …)`, nothing committed, no notify; (c) answer all ⇒ click ⇒ ONE `POST /notify`, ONE combined 200, notice "notified", button DISABLED, reason "no changes since last notify"; (d) edit an answer ⇒ ENABLED; click ⇒ second notify; (e) second notify on an unchanged set is impossible from the UI (disabled) — hit `/notify` directly to see the cap/dedup answer; (f) invalid write token ⇒ 401 `write_token_invalid` (UI: the unauthorized fatal panel); (g) superseded / terminated creator refusals and the revive path are server-side and unchanged — exercise them per the rig's existing legs.

## Bash-raises used

none — no foreground command exceeded the 600 s default. The merged-tree probe run and the release builds/stage ran as background `proc` jobs (not raises). One verification command tree was RamGuard-killed (`cgroup-oom-kill`, 4 GiB exec ceiling) when jest-whole-frontend + build + pytest were chained in ONE shell; re-run separately, all green — no whole-frontend jest was needed (the FE diff is confined to `frontend/projects/qa-app/**` and `frontend/scripts/qa-app-probe.mjs`).

## Complexity self-assessment

**medium** — FE-only vertical (~10 files incl. 3 new specs), a reused and well-understood mechanism (template §8.7), server untouched except one test file's assertions; the risk sat in the auto-save × hash-gate interaction (`unsavedEdits`) and the typed-409 plumbing, not in coupling. Verdict reached after explore → plan → split, before dispatch (order per contract). No handover raised; no override.

---

## Release (post-release refresh — staged id + Close Gate receipts)

- **Slot taken:** `v0.32.104` (next free after `v0.32.103` at push time; re-checked: `git ls-remote --tags origin refs/tags/v0.32.104` empty before the push).
- **Base sync:** `origin/latest` unchanged at `f47b0bfa0` at FINALIZE — no re-sync merge needed.
- **Push order:** `git push origin feature/qa-shell-notify-one-button:latest` (fast-forward `f47b0bfa0..3379e464f`) FIRST, then annotated tag `v0.32.104` at `3379e464f` (`49fde2a91` → peeled `3379e464f`, both visible via `git ls-remote --tags origin refs/tags/v0.32.104 'refs/tags/v0.32.104^{}'`). Never `--tags`, never force.
- **Staged id:** `v0.32.104` at `/home/nea/agents-ensemble/releases/v0.32.104` (181M), `staged_at=2026-12-20T05:16:32Z`, `source_commit=3379e464f905f8a2e300388e0972b47ca8b4852f`. `current` untouched → still `releases/v0.32.103`. NO promote, NO daemon restart.
- **Provenance sidecars (both `head=3379e464f… dirty=false`, bound to the PUSHED tip):**
  - binary `dist/ensemble-prod.build-provenance.json`: `build_at=2026-12-20T05:11:51Z`, `build_tool=pyinstaller:ensemble.spec`, `artifact_sha256=69f4230c4ed0aa295a392f5c6eb8b389f44a343513d09441fd2512553936bc2b` (= `manifest.binary_sha256`).
  - FE `frontend/dist/frontend/browser/index.html.build-provenance.json`: `build_at=2026-12-20T05:09:13Z`, `build_tool=npm run build:frontend`, `artifact_sha256=3b56cfba7c30d7b3adb9d870a3f9a0a4491a0ee3151f12a59276d33959c6a071`; FE manifest sha `manifest.frontend_tree_sha256=446a8b94e5be449e7958192fb9af1e99f6919bbef7ee72f9d0d8273548b62c77` (106 entries). The staged payload carries the qa-app bundle (`frontend/dist/frontend/browser/qa-app/{index.html,entry.js,entry.css,main-K5JKMLLG.js,styles-WK2LC5GU.css,3rdpartylicenses.txt,prerendered-routes.json}`).
- **rollback_safe:** `false`, `source=explicit=false` (ENSEMBLE_ROLLBACK_SAFE=0). stage.sh exited 78 on its first pass (destructive-DDL substring match in `daemon/migrations/versions/20261219_120000_create_satellite_audit_events.sql`: `DROP TABLE IF EXISTS satellite_audit_events;`) and demands an explicit choice; by its own rule `=1` is reserved for an EMPTY delta vs the previous tag, and the delta is NOT empty (that file; this commission adds ZERO migrations). `contains_contract_phase=true`, `known_schema_gen=20261219_120000_create_satellite_audit_events.sql`, `pipeline_scripts_rev=229a0eb7d0e5b9d56723b443d61e0d90134a9d14` (unchanged pin — verified still accurate against the base). Note for the ceremony lane: the migration creates a NEW table behind an `IF EXISTS` guard and is additive; the `=0` is the rule-letter choice, not a claim that the satellites file is hostile.
- **Close Gate receipts (my trees):**
  - `wt-close: path=/home/nea/ensemble-src-wt-qa-shell-notify branch=sonic/qa-shell-notify tip=17a6bcdd2 guards=G2,G1,G3,G4 rc=0 kv=wt.claim.qa-shell-notify,wt.active.sonic/qa-shell-notify.qa-shell-notify`
  - `wt-close: path=/home/nea/ensemble-src-wt-qa-server-pin branch=sonic/qa-server-pin tip=7fbf15e62 guards=G2,G1,G3,G4 rc=0 kv=wt.claim.qa-server-pin,wt.active.sonic/qa-server-pin.qa-server-pin`
  - `wt-close: path=/home/nea/ensemble-src-wt-qa-probe-sync branch=sonic/qa-probe-sync tip=31cda2b97 guards=G2,G1,G3,G4 rc=0 kv=wt.claim.qa-probe-sync,wt.active.sonic/qa-probe-sync.qa-probe-sync`
  - `wt-close: path=/home/nea/ensemble-src-wt-qa-release-bump branch=sonic/qa-release-bump tip=e219f6ebf guards=G2,G1,G3,G4 rc=0 kv=wt.claim.qa-release-bump,wt.active.sonic/qa-release-bump.qa-release-bump`
  - the integration tree `/home/nea/ensemble-src-wt-qa-notify-shell` (branch `feature/qa-shell-notify-one-button`) is closed after this refresh commit is pushed — its receipt is in the leader report (same G2,G1,G3,G4 pass; `rc=0`; branch `-d`; KV `wt.claim.qa-notify-shell` deleted; the per-commission tracking row `sonic.qa-notify-shell.coders` deleted).
  - `wt-refuse: path=/home/nea/ensemble-src-wt-stage-v0.32.104-qa guard=G3 reason=release-stage-tree (detached at tag v0.32.104 + both sidecars) — left in place for the ceremony lane; claim row wt.claim.stage-v0.32.104-qa carries written release_version=v0.32.104 + stage_tag=v0.32.104 and is NOT deleted by this lane`.
  - registry: before=152, after module closes=148, after integration close=147; the stage tree remains (protected class).

### Re-stage (front-door adjudication) — 2026-12-20

HOUSE GATE: REVIEW: NEEDS-REVISION (F1 blocking, 2026-12-20) — v0.32.104 is NOT FOR PROMOTE; superseded by the fix release (slot resolved at push time).

- **Directive** (Ari, front door, 2026-12-20 ~05:35Z): the staged `v0.32.104` manifest carried `rollback_safe=false`; the live arm tool refuses a `rollback_safe=false` target (`manifest-unsafe … drop-release`) and a non-safe release also blocks the next promote's previous-capture gate. Directive: re-stage the SAME content with the explicit choice `ENSEMBLE_ROLLBACK_SAFE=1`.
- **Independent re-derivation of the additive-only proof (this lane, read-only — AGREES with the leader's):**
  - `git diff --name-only v0.32.103..3379e464f -- daemon/migrations/versions` = exactly ONE file: `daemon/migrations/versions/20261219_120000_create_satellite_audit_events.sql` (the satellites-build commission's migration, already on `origin/latest`; this commission adds ZERO migrations).
  - UP = `CREATE TABLE IF NOT EXISTS satellite_audit_events (…)` — a brand-new table (PK only; no FK; no extra index); DOWN = `DROP TABLE IF EXISTS satellite_audit_events` (that table only). No ALTER/DROP/RENAME/UPDATE/DELETE/INSERT of any pre-existing object (grepped).
  - `git grep satellite_audit_events v0.32.103 -- daemon` = ZERO hits — the table is absent at v0.32.103's schema head, and v0.32.103 ignores an unknown table ⇒ rolling back to v0.32.103 after applying it is safe.
- **ADJUDICATION RECORD (kept visible, not softened):** stage.sh's exit-78 help text reserves `ENSEMBLE_ROLLBACK_SAFE=1` for an EMPTY migration delta; the delta here is NON-empty but additive-only. `ENSEMBLE_ROLLBACK_SAFE=1` on this stage is a FRONT-DOOR ADJUDICATION (Ari, 2026-12-20 ~05:35Z, relaying the Emperor's promote need) on the additive-only proof — **override: ari**. The original `ENSEMBLE_ROLLBACK_SAFE=0` choice (first stage, 05:16:32Z) stays recorded as the rule-letter reading.
- **What ran (rc=0):** `ENSEMBLE_UPGRADE_LIVE=1 ENSEMBLE_ROLLBACK_SAFE=1 ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 ENSEMBLE_RAM_GUARD=0 VERSION=v0.32.104 bash scripts/upgrade/stage.sh live --skip-build --allow-stale-stage` from the existing stage tree `/home/nea/ensemble-src-wt-stage-v0.32.104-qa` (clean, detached at v0.32.104, untouched). Log: "staged release v0.32.104 at /home/nea/agents-ensemble/releases/v0.32.104 (rollback_safe=true source=explicit=true known_schema_gen=20261219_120000_create_satellite_audit_events.sql contains_contract_phase=true …)".
  - **Why `--allow-stale-stage`:** L1 tip-identity compares HEAD (the tag 3379e464f) against `origin/latest`; the docs-only post-release HANDOFF refresh (`0cbf93bef`) had advanced latest. The tag→tip delta is EXACTLY ONE file — `.agents/shared/planning/sonic-team/qa-notify-shell/HANDOFF.md` — which is NOT in the staged payload/manifest (verified: `HANDOFF` and `.agents/shared` absent from the manifest). Only the tip-identity check was overridden (`FRESHNESS OVERRIDE: tip-identity mismatch … operator accepted`); the L2 artifact-provenance checks passed on their own merits (`git_head` 3379e464f == HEAD, `dirty=false`, artifact sha == sidecar).
  - **Manifest delta (before → after): ONLY** `rollback_safe: false → true` and `staged_at: 2026-12-20T05:16:32Z → 2026-12-20T05:43:17Z`. Every other key identical — `binary_sha256=69f4230c4ed0aa295a392f5c6eb8b389f44a343513d09441fd2512553936bc2b`, `frontend_tree_sha256=446a8b94e5be449e7958192fb9af1e99f6919bbef7ee72f9d0d8273548b62c77`, `source_commit=3379e464f…`, `known_schema_gen=20261219_120000_create_satellite_audit_events.sql`, `contains_contract_phase=true`, `stage_provenance` (be/fe) verbatim.
  - **Payload byte-identity:** 5,544-file sha256 snapshot before vs after — ONLY `./manifest.json` differs. Tree sha unchanged (`3379e464f`), tag untouched, NO promote (`current` still → `releases/v0.32.103`).
  - **Journal (`releases/state.json` history, len 274):** `stage-scripts-advance` 05:43:49Z + `staged` 05:44:05Z appended.
  - **HONEST GAP:** the override's own best-effort journal append FAILED — stage log: "WARN: freshness-override journal append FAILED (best-effort) — override is taken but the audit trail is incomplete; reason=non-tip-tree". Cause (reproduced in a /tmp copy): `scripts/upgrade/journal_splice.py:1331` refuses an append under the live install root unless the pipeline lock (`rollback.lock.d`) is held by a live owner; the tip-identity guard runs BEFORE stage.sh acquires the lock, so the append is refused `live-install` and degrades to the WARN. The override is evidenced by the stage log and this HANDOFF, NOT by a state.json entry (state.json was never hand-edited). Reported as an anomaly.
- **Status:** v0.32.104 is **superseded** — the house-gate REVIEW on 3379e464f is NEEDS-REVISION (F1 blocking: a `/notify` 404 must not escalate to the fatal `not-found` panel; the fix release in the next free slot retires v0.32.104).
