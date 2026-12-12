# HANDOFF — interactive-qa-live-views (FINAL, refreshed at v0.32.59)

Commission (Emperor, Discord 2026-12-12; Ari → sonic-leader → sonic-developer; STANDARD path):
turn the read-only live view into a working agent↔user channel.
Base `dbd16a9bd`. Integration lineage: three modules merged `--no-ff` in slot order
(iqlv-data → iqlv-http → iqlv-tool) at `80aaf1337` (= v0.32.58), then the revision module
`iqlv-fix59` merged `--no-ff` on top → final tip `ffba4c9ce` (= v0.32.59).

## Files touched across modules

**iqlv-data** (slot 1, `501dfa91b`) — core: schema + domain
- `daemon/repositories/live_view_interactive/__init__.py` (new)
- `daemon/repositories/live_view_interactive/models.py` (new)
- `daemon/services/live_view_interactive_service.py` (new)
- `daemon/manager.py` (one additive edit — the SQLModel registration import block)
- `daemon/migrations/versions/20261212_000001_create_live_view_interactive_views.sql` (new)
- `daemon/migrations/versions/20261212_000002_create_live_view_interactive_questions.sql` (new)
- `daemon/migrations/versions/20261212_000003_create_live_view_interactive_answers.sql` (new)
- `daemon/migrations/versions/20261212_000004_create_live_view_interactive_commits.sql` (new)
- `tests/unit/repositories/test_live_view_interactive_models.py` (new)
- `tests/unit/services/test_live_view_interactive_service.py` (new)

**iqlv-http** (slot 2, `676739af0`) — public write lane + daemon wiring
- `daemon/routers/live_view_interactive.py` (new)
- `daemon/api.py` (+lifespan wiring + router mount)
- `tests/unit/routers/test_live_view_interactive_router.py` (new)

**iqlv-tool** (slot 3, `6651ed73f`) — agent surface + page renderer
- `daemon/tools/live_view_qa.py` (new)
- `daemon/services/live_view_qa_render.py` (new)
- `daemon/tools/views_auth.py` (additive — new gate set `VIEW_QA_AGENTS`)
- `daemon/tools/_tool_registry.py` (additive — new category `view-qa`)
- `daemon/tools/instance.py` (additive — factory wiring)
- `tests/unit/tools/test_live_view_qa_tool.py` (new)
- `tests/unit/services/test_live_view_qa_render.py` (new)

**iqlv-fix59** (revision, `ffba4c9ce`) — closes both integration findings
- `tests/unit/routers/test_live_view_interactive_router.py` (real-service test repaired)
- `daemon/api.py` (interactive lane gated on `config.live_views.enabled`, fail-closed)
- `tests/unit/tools/test_live_view_qa_tool.py` (sys.modules leak repaired — order independence)

Integrated: **21 files, +4139 / −0** at v0.32.58, plus the revision. **Zero deletions** — the change
is purely additive, which is the structural reason the read-only `view_write` lane is intact.

## What changed

A live view can now be a **channel**, not just a page.

1. **Four new tables** (additive; one ordered migration file each): `live_view_interactive_views`
   (view registry incl. `creator_agent_id` + `creator_instance_id` + `write_token_hash`),
   `live_view_interactive_questions` (ordered definitions), `live_view_interactive_answers`
   (per-question rows, `UNIQUE(view_id, question_id)` → incremental upsert),
   `live_view_interactive_commits` (append-only commit history; the latest row is the commit state).
2. **A new public write lane** under `/views/public/interactive/{view_id}/…`:
   `GET /state`, `POST /answer`, `POST /commit`, `POST /notify`. The write token is the credential
   on every endpoint.
3. **The server-side commit gate** — `commit()` verifies the token first, then refuses with
   `required_unanswered` (carrying `missing_question_ids` + ordinals) unless EVERY required
   question has an answer. The UI's disabled button is cosmetic; this is authoritative.
4. **An agent authoring + read surface**: `view_qa_publish` (structured questions → page +
   passcode), `view_qa_answers` (the creator's READ path), `view_qa_notify`, `view_qa_rotate_token`.
5. **A daemon-generated interactive page** (radio groups / checkbox groups / text inputs,
   recommended option pre-selected AND visibly marked, per-question save state, a commit button
   enabled only when all required questions are answered, a "Notify the creator" button).
6. **The agent signal** — the creator's `agent_id` + `instance_id` are recorded on the view row at
   creation; the page's notify control and a successful commit both enqueue a job to that agent
   through the job system (`job_queue_service.enqueue(agent_id=…, instance_id=…)`).

### Auth for the public write path (the deliberate design)

The sandbox CSP `sandbox allow-scripts` (opaque origin — no cookies, no form POST, no same-origin
reads) is applied **only to the `reports` root**, by `_raw_lane_csp_headers()` in
`daemon/routers/live_views.py`. Therefore:

- The interactive page is **daemon-generated HTML written into the `reports` root** and served
  through the **existing** public lane — it inherits the existing passcode gate and the existing
  opaque-origin sandbox, both untouched.
- The write credential is a **per-view 256-bit bearer token** (`secrets.token_urlsafe(32)`, stored
  only as SHA-256, verified with `hmac.compare_digest`), embedded in the generated page and hence
  disclosed **only to a user who already passed the passcode gate**.
- Rejected: grant-cookie auth (an opaque-origin `fetch` sends no Cookie; `SameSite` +
  CORS-with-credentials is hostile to it); a distinct non-sandboxed serving mode (would put
  agent-authored HTML on the daemon's own origin, where it could read the grant cookie); relaxing
  the sandbox with `allow-forms`/`allow-same-origin` (downgrades the shared `reports` posture).
- CORS needed no change: the global `CORSMiddleware` already runs `allow_origins=["*"] /
  allow_methods=["*"] / allow_headers=["*"]`, and the page posts with `credentials: 'omit'`
  (no Cookie ⇒ `Access-Control-Allow-Origin: *`).
- The write lane lives under `/views/public/**` because that is the **only** proxy-exempt
  (anonymous) prefix; the new router is mounted **before** the live-views router so the existing
  `/views/public/{root}/{rel}` catch-all cannot steal it.
- **The lane is now FAIL-CLOSED on `config.live_views.enabled`** (revision): the service is wired
  by `_wire_live_view_interactive_service(app, config, manager)` called from INSIDE the
  `enabled` block, so with live views disabled the interactive lane is **inert** (no service on
  `app.state`; every endpoint answers the uniform 404 — never 401/200). The helper re-checks the
  flag and keeps the try/except unwired path.

### Question-pack machinery: SIBLING, not reused

`ask_questions`' `QuestionPackManager` keeps packs in an **in-memory dict** and its lifecycle is
welded to the chat lane's instance-pause / CAS-release / stale-pause-sweep protocol. A web page has
no instance to pause, and its answers must survive a daemon restart — so durable page-backed
answers needed their own tables. The answer-type *vocabulary* (single / multi / text) is mirrored;
the machinery is not.

## What is UNTESTED

**Resolved at v0.32.59 (were open at v0.32.58):**
- ✅ **The real-service ↔ real-router seam is now proven.** `test_real_service_save_answer_then_commit`
  RUNS and PASSES (it previously skipped, then failed) against the REAL service on a file-backed
  SQLite engine, asserting: state shape + `can_commit` false; optional-only answer still not
  committable; **409 `required_unanswered` with the required qid in `missing_question_ids`**;
  required answer → 200; commit → 200 + `answer_set_hash` + `commit.state == "committed"`;
  wrong token → 401.
- ✅ **The fail-open `live_views.enabled` gate is closed** — regression-proven both directions
  (disabled ⇒ inert; enabled ⇒ wired), plus mutation receipts (removing the guard fails the
  disabled test; always-return-early fails the enabled test) and an AST pin on the call site.
- ✅ **The feature suite is no longer order-dependent.** The `sys.modules` leak in the tool test
  file is repaired via a scoped `monkeypatch.setitem` fixture with teardown (restoring the ABSENT
  state when it was absent). Tools-first: **22 passed** (was 14 failed).

**Still untested (honest):**
- **The tool ↔ real-service seam is NOT exercised end-to-end.** The tool's tests install a fake
  service module (correctly scoped now). Verified only **structurally**: the lazy import resolves to
  the real class and constructs `LiveViewInteractiveService(engine)` with a matching signature.
  No committed test drives `view_qa_publish` against the real service on a real engine.
- **No browser-level rendering test.** The rendering check asserts the generated HTML contains the
  right inputs/labels/buttons; nothing executes the page's JS against a live endpoint.
- **No live-daemon boot smoke** of the interactive lane (a boot with the lane wired, a real
  passcode grant issued, and a real page rendered).
- **The PG path** (`create_all` + the interactive tables) is unexercised locally (SQLite only); the
  migration runner on fresh SQLite was not run (pre-existing breaker `20260714_000001`).
- **The full `tests/unit/` sweep was never completed** — the services+tools dirs alone exceed
  ~45 min and a 30-min run was stopped at ~26% with no new reds attributable to this work.

## Known risks

- **404-vs-401 existence oracle**: the view lookup precedes the token comparison because the wire
  contract mandates 404 for an unknown `view_id`. Not practically exploitable (view ids are
  128-bit random hex) but it is a real ordering property of the lane.
- **N+1 queries on `commit()`** — one session per question while building the response. Correct
  but wasteful; question sets are small so it is not a present hazard.
- **The interactive page shares the `reports` root with agent-authored pages.** An agent with
  `view_write` could overwrite an interactive page (same trust domain — the creator); the tool
  itself refuses to overwrite without `overwrite=True`.
- **The commit's creator signal is best-effort** (a missing job service logs; it does not fail the
  commit). `notify` stays 503 when the job service is absent.
- **`question_not_found` maps to the uniform `{"error":"view not found"}` 404** to keep the error
  vocabulary closed — documented in the router, but it conflates two conditions (this is also why
  the original real-service test's 404 was initially misread).
- **Behaviour change for operators who DISABLE live views**: the interactive lane is now inert by
  design (fail-closed). `config.live_views.enabled` defaults to True, so default behaviour is
  unchanged.
- **Mount-order hazard (closed, worth knowing):** the new router MUST stay included **before**
  `app.include_router(_build_live_views_router())` and before
  `tag_routes_by_path(app, path_prefix="/views/public")` in `daemon/api.py`. Reordering either
  silently breaks the lane.
- **AST call-site pin is source-shape-sensitive**: a future refactor that moves the
  `_wire_live_view_interactive_service` call into another helper fails it by design (the failure
  message explains the invariant).

**Pre-existing reds carried into every gate run (NOT caused by this work — verified base-vs-mine):**
- `tests/unit/routers/` — 72 failures in four routers with no live-view coupling:
  `test_slash_commands_router` (32), `test_defer_blocked_api` (20), `test_work_router` (17),
  `test_messages_router_ref_path` (3) — anyio "attached to a different loop" in db_offload.
  Base and post-change counts are identical (72 failed / 29 passed both ways).
- `tests/unit/services/test_live_views_service.py::TestPhase1SeedDefaults` — 2 failures, a pure
  `LiveViewsConfig()` default-roots assertion this work cannot touch.
- `tests/unit/services/test_auto_continue_boot_pass.py::TestLifespanEnvelope::test_api_py_wraps_pass_in_try_except`
  — fails IDENTICALLY on base `80aaf1337` (proven by string-offset comparison: the
  "StaleTaskRecovery" mention sits at offsets −102029/+4075 relative to the pass call, never inside
  the test's 2500-char window). Not caused by the `api.py` edits.

## How to verify

```bash
cd <task-worktree>   # e.g. /home/nea/ensemble-src-wt-iqlv-fix59
PY=/home/nea/ensemble-src/.venv/bin/python   # worktrees carry no .venv of their own

# 1. The feature suite — expect 55 passed, 0 failed
$PY -m pytest tests/unit/repositories/test_live_view_interactive_models.py \
              tests/unit/services/test_live_view_interactive_service.py \
              tests/unit/routers/test_live_view_interactive_router.py \
              tests/unit/tools/test_live_view_qa_tool.py \
              tests/unit/services/test_live_view_qa_render.py -q

# 2. ORDER INDEPENDENCE (the trap is closed) — expect 22 passed, both orders
$PY -m pytest tests/unit/tools/test_live_view_qa_tool.py \
              tests/unit/services/test_live_view_interactive_service.py -q
$PY -m pytest tests/unit/services/test_live_view_interactive_service.py \
              tests/unit/tools/test_live_view_qa_tool.py -q

# 3. The real-service seam + negative controls, by name — expect 29 passed, 0 skipped
$PY -m pytest tests/unit/routers/test_live_view_interactive_router.py -v

# 4. The read-only contract is intact — expect 77 passed
$PY -m pytest tests/unit/tools/test_view_write_tool.py tests/unit/tools/test_live_views_tool.py -q

# 5. The 4-file live-views baseline — expect 246 passed, 2 failed (the pre-existing
#    TestPhase1SeedDefaults pair)
$PY -m pytest tests/unit/tools/test_view_write_tool.py tests/unit/tools/test_live_views_tool.py \
              tests/unit/services/test_live_views_service.py tests/unit/config/test_live_views_config.py -q

# 6. The new public lane inherits the anonymous tag — expect 36 passed
$PY -m pytest tests/integration/test_auth_public_lane_tag.py \
              tests/integration/test_auth_middleware_dispatch.py -q
```

Hand re-check of the two release-critical behaviours: (a) commit with a required question
unanswered MUST return **409** `{"error":"required_unanswered"}` with the missing id, regardless of
any client-side button state; (b) with `live_views.enabled` false, every interactive endpoint MUST
return the uniform **404** `{"error":"view not found"}` — never 401 or 200.

## Bash-raises used

none — no command exceeded the 600 s default; no raise was requested or consumed. (Long test
sweeps went to background `proc` runs; one 30-min sweep was stopped at the RAM/time budget and is
reported honestly under "What is UNTESTED".)

## Complexity self-assessment

**medium** — assessed at plan-open, before dispatch, and unchanged by integration or the revision.

Why medium and not high: every cross-module boundary (URL paths, JSON shapes, token format, DB
column names, the service API) was decided and frozen *before* dispatch, so four modules coded
against a contract rather than discovering it; the public-lane change is purely additive (3939
insertions at v0.32.58, 0 deletions); the DB change is four new tables plus four new migration
files with no destructive edit; and the two security-critical mechanisms (the passcode gate, the
opaque-origin sandbox) are **reused**, not re-implemented. No module exceeded a one-shot coder turn
and no existing machinery needed redesign.

Why not low: the write path is a new unauthenticated surface on a hardened lane; the router has a
pinned method-surface matrix; the page's JS is coded against the endpoint contract in parallel; and
three real findings emerged at integration (an untested core seam, a fail-open gate, an
order-dependent test suite) that each needed a revision bounce rather than a clean first merge.
