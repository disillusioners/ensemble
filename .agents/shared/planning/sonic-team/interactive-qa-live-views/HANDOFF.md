# HANDOFF — interactive-qa-live-views (FIX ATTEMPT 1/1, refreshed at v0.32.62)

Commission: turn the read-only live view into a working agent↔user channel (Emperor, Discord
2026-12-12; Ari → sonic-leader → sonic-developer; STANDARD path). Lane base `dbd16a9bd`; first cut
`80aaf1337` (tagged v0.32.58); revision `f1535449a` (tagged v0.32.59). Both releases are DEFECTIVE
(see the release record below) and are QUARANTINED in the stage journal — **neither v0.32.58 nor
v0.32.59 may be promoted**.

FIX ATTEMPT: five modules merged `--no-ff` in slot order onto the sync base `7b1f08c91`
(= lane base f1535449a + the concurrent kingdom-gate tip 648ef4a20), then synced to the moved
`origin/latest` `7ab478609` (concurrent kg1 + g8 lanes), with the version/CHANGELOG conflict resolved
by its owning module → **integration tip `04e1e575c` = origin/latest = tag v0.32.62** (pushed; the
peeled tag ref equals the tip. The post-tag HANDOFF commit is docs-only and is NOT part of the staged
payload — the g8-lane precedent).

## Files touched across modules

**iqlv-fix60-grant** (`988e84188`, slot 1 — F1+F2, ONE commit, 27 files):
`agents/ari/meta.json`; `daemon/tools/_tool_registry.py` (4 registry entries + SAME-PR prose
re-derived); `daemon/checkpoint_metrics.py` (VOCABULARY_VERSION 11→12); `.agents/shared/metrics/tool-categories.json`
(regenerated); `.agents/shared/planning/tool-usage-metrics-p1/allowlists.json` (regenerated);
`test/packs/metrics_read_mutation_matrix_test.py` (MT-VQ01 target); 18 registration/pin test files;
NEW `tests/unit/tools/test_live_view_qa_registration.py`.

**iqlv-fix60-tool** (`3ba612d2b`, slot 2 — F5,F6,F9,F10,F11): `daemon/tools/live_view_qa.py`;
`daemon/services/live_view_interactive_service.py`; `daemon/tools/instance.py` (F10 block only);
`tests/unit/tools/test_live_view_qa_tool.py` (+754); `tests/unit/services/test_live_view_interactive_service.py` (+185).

**iqlv-fix60-router** (`ad0249baf`, slot 3 — F7): `daemon/routers/live_view_interactive.py`;
`tests/unit/routers/test_live_view_interactive_router.py` (+164, 8 new tests).

**iqlv-fix60-page** (`10953000a`, slot 4 — F3): `daemon/services/live_view_qa_render.py`;
`tests/unit/services/test_live_view_qa_render.py` (+315); NEW `tests/unit/services/_live_view_qa_page_harness.js`.

**iqlv-fix60-bump** (`4f3b3cae5`, slot 5, re-aimed): `pyproject.toml`, `daemon/__init__.py`,
`tests/test_api.py`, `uv.lock`, `CHANGELOG.md`.

Integrated: **42 files vs origin/latest, +3054 / −145. The fix adds NO migration and NO schema change**
(the four additive interactive live-view tables shipped with the defective line and are unchanged).

## What changed

1. **F1 — the agent surface is no longer inert.** `"view-qa"` is now in `agents/ari/meta.json`
   `tools.allow` (after `"room"`, before `"dynamic-skill"`); the four `view_qa_*` tools joined
   `DYNAMIC_TOOL_NAMES` **and** `KNOWN_TOOL_NAMES` (the frozen-binary name universe — the review's
   fix alone would have left the validator universe blind in the frozen payload); the privileged-set
   entry got its own explanatory comment; the SAME-PR prose census was re-derived by grep.
   **Payload proof**: `pyi-archive_viewer -r -l releases/v0.32.62/ensemble-prod` lists
   `daemon.tools.live_view_qa`, `daemon.services.live_view_interactive_service`,
   `daemon.services.live_view_qa_render`, `daemon.repositories.live_view_interactive` (+`.models`),
   `daemon.routers.live_view_interactive`, `daemon.tools._tool_registry`; the staged
   `agents/ari/meta.json` carries `"view-qa"` (line 53).
2. **F2 — the SAME-PR pin ceremony, one commit.** 13 exact-set pins + 14 count pins (23→24),
   the memoir source-literal pins, the ari trailing-set/order pins, the mutation matrix, the metrics
   vocabulary bump and BOTH regenerated artifacts landed together. **Measured**: 35 reds introduced by
   the first cut → 0; the only remaining reds in the census are the pre-existing LEAVE set below.
3. **F3 — the page SAVES answers, proven through the real lane.** Per-question save (radio/checkbox/
   text change → `fetch POST /answer` with the token in the `X-View-Write-Token` HEADER, JSON body
   `{question_id,value}`, `credentials:"omit"`), `data-save-state` flips saved/error, `/state` hydration
   on load, commit gating from the server's `can_commit`, 409 missing-question marking, no `<form>`,
   no cookies/localStorage, **token never in a URL**. Proven by (a) a real-lane end-to-end test through
   the public passcode lane with the REAL service on file-backed SQLite — CSP `sandbox allow-scripts`
   (no script-src/default-src), token extracted from the page body, save → `/state` → reload → 409
   `required_unanswered` → answer → commit 200 → creator job recorded; (b) a node-executed page-script
   harness (16/16 expectations, RAN, not skipped).
4. **F5** `view_qa_rotate_token` re-renders the served page with the new token (atomic rewrite; a
   failed rewrite is reported honestly, the token DID rotate).
5. **F6** `view_qa_notify` really enqueues a creator job and reports the truth ("Notified: yes (job …)"
   or "Notified: NO — <reason>"); no false yes.
6. **F9** publish is failure-safe: the exists/overwrite refusal precedes every DB side effect; the
   payload is staged in a temp file and the target is replaced only after the passcode mint; a
   pre-existing page is never destroyed; new `LiveViewInteractiveService.discard_view(view_id)`
   compensates the rows on every failure path (honest "view rows orphaned" if the method is absent).
7. **F10** the dead `… if True else create_view_qa_tools(...)` merge artifact is removed.
8. **F11** `can_commit` is now the pure equality (every required question answered), so a pack with no
   required question is committable exactly as `commit()` accepts it (shared helper at both sites).
9. **F7** `/notify` and `/commit` carry a per-client token bucket (one Closure-captured
   `VerifyRateLimiter` per app, capacity 10 / refill 10 per minute, checked after `_authorize`, before
   the service call; 429 `{"error":"rate_limited"}` + `Retry-After: 60`, fail-OPEN). `/answer` and
   `/state` are not limited.
10. **F4 (handoff accuracy) — corrected.** v0.32.59 is the merge `f1535449a`; `ffba4c9ce` is the fix
    branch's pre-merge tip (an ancestor), not the release tip. The old claim "base and post-change
    counts identical" was FALSE: the pin census measured **15F/1550P at the lane base** and
    **50F/1515P at the defective tip** (35 introduced), now **8F/1564P** (the LEAVE set only).
11. **F8** — documented, not mitigated (see Known risks).
12. **Release record.** Tags v0.32.60 (`12b7fb724`) and v0.32.61 (`7ab478609`) were taken AND staged by
    the concurrent kg1/g8 lane while this fix was in flight; **both payloads include the defective tip
    `f1535449a` and therefore carry the same two blocking defects** — they are REPORTED here and in a
    durable journal `warn` row, NOT quarantined by this lane (cross-lane release). **v0.32.62 is the
    first fixed slot.** v0.32.58/v0.32.59 are quarantined in `releases/state.json`
    (`quarantined[] = [v0.28.5, v0.31.8, v0.32.58, v0.32.59]`, two `quarantine` history rows carry the
    defect reason; `journal_quarantine_clear` was never called on either).

## What is UNTESTED

- **No real browser run.** The page script is proven by a node-executed harness against a fake DOM and
  a fake `fetch` recorder, plus a real-lane HTTP end-to-end test. A browser (opaque-origin sandbox,
  real event dispatch) was not exercised.
- **No live-daemon boot smoke from the staged binary.** The payload proof is static (archive listing +
  staged meta.json + staged source at the tag). A frozen-binary boot with a real `view_qa_publish`
  call is the tester's/ceremony's leg.
- **The real `JobQueueService.enqueue` is not exercised** by the tool lane (a recording job double is
  used); no DB job row is created in the tests. The HTTP lane's job path was already covered by the
  existing router tests.
- **PostgreSQL**: the interactive tables/service were exercised on file-backed SQLite only. The four
  additive migrations' PG parity was not re-run in this pass.
- **Proxy/XFF keying** of the rate limiter is tested with synthetic client keys, not behind a real
  reverse proxy.
- An empty-input edge: clearing a previously SAVED answer is not persisted (no delete endpoint); the
  old value remains server-side and the UI marks the question unsaved.
- The mutation-matrix pack's `--selftest` FAILS ("the verifier did not detect the planted byte") —
  reproduced identically at the lane base: a pre-existing pack self-check defect, not introduced here;
  the pack was not fixed (out of scope).

## Known risks

- **v0.32.60 and v0.32.61 must not be promoted** for this feature: both staged payloads include the
  defective tip `f1535449a` (inert agent surface; page never saves). Recorded in the journal `warn`
  history and here. Only **v0.32.62** carries the fix.
- **F8 — the write token is embedded in the page under the shared `reports` root.** Any process that
  can read that root can extract the token and answer as the user. No cheap structural mitigation
  exists on this lane (the page must carry the raw token; cookie auth is impossible from the
  opaque-origin sandbox; the read lane's mode bits do not separate same-uid readers). Documented, not
  fixed.
- **`discard_view` is a public method that also deletes COMMIT rows** (the tool only calls it on a
  just-created view; a future caller must respect that contract).
- **Mint-success + replace-failure on a NEW path leaves a benign passcode row** for a page-less path.
- The tool's notify message mirrors the router's skeleton with ONE deliberate wording difference
  ("agent", not "viewer") — a future e2e asserting the router sentence on the TOOL lane would need
  updating.
- `daemon/tools/instance.py:311` still imports the now-unused alias `create_view_qa_tools` (dead
  import, no lint gate found; outside the F10 block).
- The rate limit is in-memory per process (a restart resets it) and per client key; a determined
  attacker with many addresses is bounded only per address.
- **Sync-merge policy note**: the sync merge to `7ab478609` took upstream content for the five
  version/CHANGELOG files (`-X theirs`), then the owning bump module re-applied 0.32.62 on top
  (second merge, same policy). The final content was verified by reading the files (version 0.32.62 in
  all four files; CHANGELOG `[v0.32.62]` above `[v0.32.60]` above `[v0.32.57]`).
- **Pre-existing reds carried by the tree (not introduced by this fix, each measured at the lane base
  or confirmed by the voided tester's base run):** 6× `test_maintenancer_end_to_end.py::TestKBIndexLoadable`
  (`agents/maintenancer/memory.md` missing); 1× `TestRealMaintenancerMetaShape::test_real_meta_allow_is_exact_category_set`;
  1× `TestTheScratchPostgresLeg::test_the_accept_path_works_on_postgresql`; 2×
  `test_live_views_service.py::TestPhase1SeedDefaults`; 1×
  `test_anomaly_report_grant_pins.py::TestTheSealMapAfterTheGrant::test_the_seal_map_is_zero_stale`
  (stale sealed rows for `agents/leader/rule.md`, `daemon/sources/registry.py` — fixing it requires
  editing a sealed-baseline test owned by another lane); the mutation-pack `--selftest` FAIL.

## How to verify

On the merged tree (`04e1e575c` / tag v0.32.62), with the venv interpreter
(`/home/nea/ensemble-src/.venv/bin/python -m pytest`, cwd = tree root, env scrubbed of
OPENAI_*/SYSTEM_ENCRYPTION_KEY/POSTGRES_*, `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0`,
`PYTHONDONTWRITEBYTECODE=1`, `-p no:cacheprovider`):

1. **The feature suites** (all green): `tests/unit/repositories/test_live_view_interactive_models.py`,
   `tests/unit/services/test_live_view_interactive_service.py`, `tests/unit/routers/test_live_view_interactive_router.py`,
   `tests/unit/services/test_live_view_qa_render.py`, `tests/unit/tools/test_live_view_qa_tool.py`.
   Measured on the merged tree: **3 failed / 1142 passed** for the feature+registration+live-views+auth
   bundle — the 3 being the pre-existing seal-map + 2 Phase1SeedDefaults reds above.
2. **The SAME-PR pin census**: `bash /tmp/iqlv-fix60/run_pins.sh <tree> <log>` → **8 failed / 1564 passed**
   (the LEAVE set only) on the merged tree; the lane base measured 15F/1550P and the defective tip
   50F/1515P. Extra registration files green: `test_tool_category_artifact.py`,
   `test_frozen_tool_name_discovery.py`, `test_tool_usage_digest_registration.py` (24 passed),
   `test_live_view_qa_registration.py`, `test_anomaly_report_grant_pins.py` (14 passed + the
   pre-existing seal-map red), `test_ari_user_ruling_allow_sets.py`, `test_aegis_security_family.py`
   (556 passed).
3. **The named negative controls** (all inside the router suite, exercised): commit refused 409
   `required_unanswered` with `missing_question_ids` while a required question is unanswered; a
   client-side "all answered" claim never bypasses the server gate; commit succeeds once all required
   answers exist; token required (401) and wrong token (401); uniform 404 on unknown view id for read
   and write; an unwired service collapses every endpoint to 404; non-interactive paths answer 405/404;
   the real-service save→commit lifecycle runs (never skipped on the merged tree).
4. **Mount order** (`daemon/api.py`): interactive router include at **8194** < live-views include at
   **8215** < public `tag_routes_by_path` at **8240** (verified).
5. **The payload**: `pyi-archive_viewer -r -l /home/nea/agents-ensemble/releases/v0.32.62/ensemble-prod | grep -E 'live_view_qa|live_view_interactive'`
   (modules + the 4 SQL data files); `grep -n '"view-qa"' releases/v0.32.62/agents/ari/meta.json`.
6. **The stage**: manifest `version=v0.32.62`, `binary_sha256=c79ae9ff…` == the BE provenance
   `artifact_sha256`; `rollback_safe=true (source=explicit)`; `known_schema_gen=20261212_000004_…sql`;
   BE provenance `git_head=04e1e575c…, git_dirty=false, build_tool=pyinstaller:ensemble.spec`;
   FE provenance `artifact_sha256=77586ecd…, build_tool=npm run build:frontend`, both at the same head.
   `current` still points at v0.32.57 (stage never flips).

## Bash-raises used

- **npm ci** in the stage tree: ~4 min wall (well inside the 600 s default; no raise needed in the end).
- **FE build** (`scripts/upgrade/_build_frontend.sh`): ~5 min wall (inside the default).
- **stage.sh live** (PyInstaller + assembly + checksum walks): ~5 min wall, `proc_run` with a 2400 s
  budget (the leader's pre-authorized stage raise); the stage re-used the pre-built FE and a cached uv
  environment, so it landed far below the ~900-1650 s estimate.
- All other calls were short (<=600 s). Long legs ran under `proc_run`, never a blocking wait.

## Complexity self-assessment

**medium.** Five single-turn modules confined to the feature's own files plus the mechanical
privileged-category ceremony; no architectural change; the heavy parts were test authoring (the
real-lane page E2E + node harness) and the release-cycle ceremony (slot race with two concurrent
lanes, the sync merge, the stage, the payload proof, the quarantine). No handover was raised.
