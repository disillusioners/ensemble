# 2026-12-14 — E2E gate RE-TEST: `feature/qa-detail-field` @ `0ad1d04e1` (previous gate `a1f2a179a`, base `c06dedc20`) — LANDING VERIFICATION at `1f16d611d` (§0d), pass 2 at `1b30e02f1` (§0e), landing sha `9d7006354` (§0f, citation-only)

**LANDING VERDICT (§0d): PASS at `1f16d611d` — 177/177 pytest nodes on the 5 declared files, browser harness 18/18 legs / 29/29 passConditions (confirmation run), migration set confirmed (3 SQL files, 1 CREATE + 1 DROP TABLE each).**

**LANDING VERDICT (pass 2, §0e): PASS at `1b30e02f1` — 120/120 pytest nodes on the 2 declared files (tool 47, router 73), browser harness 18/18 legs / 29/29 passConditions (confirmation run); RESULT text keeps the full view id; router log records carry 0 full view ids (2 legacy tool error sites still do — see §0e).**

**LANDING SHA (pass 3, §0f, citation-only): `9d7006354` — full gate measured at `1b30e02f1` (120/120, 18/18, 29/29); the `9d7006354` delta is log-only (developer-reported 108 passed / 0 failed, mutation proof 3/3 red on revert, selections 2 + 1 passed); the browser harness was NOT re-run at `9d7006354`.**

**VERDICT: PASS at `0ad1d04e1` — with a mandatory provenance caveat (§0c).**

The 10 declared suites are green at `0ad1d04e1770b49314552a8d249ef05d46ff92fc` (**296 pytest nodes executed / 296 passed / 0 failed / 0 skipped / 0 errors**, collected == executed per file) and the run window is **proven bit-exact** by an independent mtime sweep (§0c). The browser harness is **18/18 legs, 29/29 passConditions** (rc 0, 53 s) measured against a tree **materialised from `0ad1d04e1` and verified byte-equal — 18571/18571 entries, 0 mismatches, 0 missing, 0 extras — both before and after the run** (§3). The original-defect closure holds (5/5 original nodes + 4 new terminal siblings = a 9-node family) and the 6-status terminal parametrization is 6/6 (§4). The tidy pass `a1f2a179a → 0ad1d04e1` is behaviour-preserving on every axis checked (§0b).

**The branch tip moved twice while this gate ran** (`d479d5b81` at 18:21:10Z, `1f16d611` at 18:38:01Z). Neither is gated at the 10-suite level. See §0c before acting on any number in this file.

Scope: targeted re-test only — the 10 leader-named files + the browser harness + the closure + the two proofs. No whole tree, no BASE leg (no git commands were permitted in this run), no new venv.

## 0d. LANDING VERIFICATION at `1f16d611d` — targeted re-run (2026-12-14T19:01–19:09Z)

**VERDICT: PASS at `1f16d611d469586917a83ecc4f3e17a0c3986c37`.** HEAD resolved without any git command (read-only `.git` file reads: `$WT/.git` → gitdir → `HEAD` → commondir `refs/heads/feature/qa-detail-field` → `1f16d611d…`) at start AND end of every leg; zero tree drift (13 measured files sha256-identical before↔after; `find $WT -newer <marker> -not -path '*/.git/*'` → 0 entries). No whole tree, no new venv, no BASE leg, no git commands.

### What changed since the last cited sha (`0ad1d04e1` → `1f16d611d`)
Two commits after the previous gate (per the commit records; not re-diffed — no git command was permitted):
- `d479d5b81` — `fix(qa-detail): last-polish pass — view_id prefix at WARN, one .sql per table, header-set pins`
- `1f16d611d` — `fix(qa-detail): type-only WARN logging at the four view-id sites`

Behaviour-preserving except the intended tightenings:
- **view_id prefix / type-only WARN logging** — the added log fields are the 8-char view-id prefix (`(view_id or "")[:8]`; router `_view_id_log_prefix` :156/:164, service `_view_log_prefix` :71/:81, tool `_view_log_prefix` :90/:96) and `type(exc).__name__` (exception CLASS name, not exception text) at the view-id WARN sites.
- **one .sql per table (migration file split)** — exactly 3 files under `daemon/migrations/versions/` with unique date prefixes `20261214_000001` / `_000002` / `_000003`, each exactly 1 CREATE TABLE + 1 DROP TABLE (0 other statements): `…_create_live_view_interactive_question_details.sql` (404 B), `…_create_live_view_interactive_view_notify_state.sql` (330 B), `…_create_live_view_interactive_question_embeds.sql` (485 B); zero cross-file CREATE/DROP of those tables across all 155 entries in `versions/`.
- **header-set pins** — added assertions; router suite 61→70 nodes, csp 25→28 nodes. The renderer was untouched by the two commits → the browser run below is a **confirmation run**.

### Evidence at `1f16d611d`

| suite (file) | collected = executed | passed | failed | skipped | error | pytest summary line |
|---|---|---|---|---|---|---|
| `tests/unit/routers/test_live_view_interactive_router.py` | 70 | 70 | 0 | 0 | 0 | `70 passed in 26.85s` |
| `tests/unit/routers/test_live_view_interactive_csp.py` (no `-k`) | 28 | 28 | 0 | 0 | 0 | `28 passed in 7.19s` |
| `tests/migration/test_qa_detail_migration.py` | 6 | 6 | 0 | 0 | 0 | `6 passed in 0.58s` |
| `tests/unit/tools/test_live_view_qa_detail_schema.py` | 15 | 15 | 0 | 0 | 0 | `15 passed in 6.26s` |
| `tests/unit/services/test_live_view_interactive_service.py` | 58 | 58 | 0 | 0 | 0 | `58 passed in 93.76s (0:01:33)` |
| **TOTAL** | **177** | **177** | **0** | **0** | **0** | pytest wall 134.64 s; pack wall 164 s (< 300 s) |

- Command: `timeout 300 bash $TMPM/runner.sh` → 5 serial legs, each `timeout 240 env -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_HOST -u POSTGRES_PORT -u DATABASE_URL -u PG_TEST_ALLOWED_DBS PYTHONPATH=$WT PYTHONDONTWRITEBYTECODE=1 ENSEMBLE_PYTEST_SCRATCH_ROOT=$TMPM/scratch DAEMON_LOG_DIR=$TMPM/logs ENSEMBLE_SELF_ENV=dev ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 DAEMON_BYTECOMPAT_ROOT=$WT /home/nea/ensemble-src/.venv/bin/python -m pytest <file> -v --tb=short -rfEs -p no:cacheprovider --basetemp=$TMPM/pytest`. Interpreter Python 3.13.15; `daemon.__file__=$WT/daemon/__init__.py`; no venv created. `DRY=1` argv proof: 5 paths inline (scalar `FILES=`), no placeholder leak. No-write proof: 8/8 target+daemon sha256 identical before↔after, `find -newer` → 0 entries (the 4 pre-existing `.pytest-scratch/session-*` dirs predate the marker).
- Schema≡model equivalence: `tests/migration/test_qa_detail_migration.py::test_q2_schema_model_equivalence` — PASS (in the 6/6 above).
- Browser harness **confirmation run**: `tests/browser/qa_write_path_harness.mjs` + `tests/browser/serve_qa_fixture.py` → **rc 0, 54 s (18:57:31Z→18:58:25Z), 18/18 legs, 29/29 passConditions**; banner `QA_FIXTURE_MODULE daemon=$WT/daemon/__init__.py`; ports 17673 / 17674 / 17998 free before and after; counters detailCount=12, answerPostCount=9, jobId=`job-1`, committed=true, questionCount=17, `QA_MATERIALIZE_SUMMARY={"questions": 12, "materialized": 1, "link_cards": 5, "dropped": 0}`; CSP exactness booleans all true; negative controls unchanged (401 `write_token_invalid` + answer unchanged; noSelf cspViolation; ordinaryPage `scriptRan=true`; foreign-origin refused; `X-View-Write-Token` present, no Cookie/Authorization). `answerSetHash=67e84b6f…` — non-comparable by design (per-run `secrets.token_hex(16)` ids). Evidence preserved at `/tmp/qadetail-landing-b-HIHYqn` (`harness.out` 38,560 B; `shots/iqa-pass-2026-12-14T18-58-25-247Z.png`). Per-leg table identical to §3's 18 legs.

## 0e. LANDING VERIFICATION pass 2 at `1b30e02f1` — targeted re-run (2026-12-14T19:51–19:56Z)

**VERDICT: PASS at `1b30e02f1915ae241fd0c68337f1d58927dd1f48`.** HEAD resolved without git (read-only `.git` file reads) at start AND end of every leg; zero tree drift (sha256 of the 7 watched files identical before↔after; `find $WT -newer <marker> -not -path '*/.git/*'` → 0 entries). No whole tree, no new venv, no git commands.

**What changed since `1f16d611d`:** one log-content-only commit — six log sites (3 tool, 3 router) changed from full view_id / exception text to the 8-char view-id prefix + exception TYPE (`type(exc).__name__`); no envelope, status code, tool result or control flow touched (per commit record; exact per-site diff not generated — no git command permitted). Static scan: 13 router + 4 tool `logger.*` calls now carry prefix + type; every logger call in the two files is a standalone expression statement (log-only). **RESULT text still carries the full view id** (tool payloads `:430`, `:673`, `:805`, `:835`, `:929`, `:940`, `:1032`, `:1039`; service payloads `:1163`, `:1468`, `:1537` carry `"view_id": view_id`). Router log records: 0 full view_id / 0 full exception. Service log records: 0 full view_id, but `:640` (`find_view_by_path`) still logs `exc_info=True` (pre-existing). **Tool log records: TWO legacy `logger.error` sites in `_discard_view_rows` (`daemon/tools/live_view_qa.py:291` full view_id; `:300` full view_id + full `exc`) still carry the full view id — present at `1f16d611d` too, not introduced by this commit; "no log record carries the full view id" therefore holds for router + service but NOT for the tool.**

### Evidence at `1b30e02f1`

| suite (file) | collected = executed | passed | failed | skipped | error | pytest summary line |
|---|---|---|---|---|---|---|
| `tests/unit/tools/test_live_view_qa_tool.py` | 47 | 47 | 0 | 0 | 0 | `47 passed in 132.41s (0:02:12)` |
| `tests/unit/routers/test_live_view_interactive_router.py` | 73 | 73 | 0 | 0 | 0 | `73 passed in 28.80s` |
| **TOTAL** | **120** | **120** | **0** | **0** | **0** | pack wall 190 s (< 300 s; outer guard rc 0) |

- Command: `timeout 300 bash /tmp/qadetail-landing2-runner.sh` → 2 serial legs, each `timeout 240 env -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_HOST -u POSTGRES_PORT -u DATABASE_URL -u PG_TEST_ALLOWED_DBS ENSEMBLE_SELF_ENV=dev ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 DAEMON_BYTECOMPAT_ROOT=$WT PYTHONPATH=$WT PYTHONDONTWRITEBYTECODE=1 ENSEMBLE_PYTEST_SCRATCH_ROOT=$TMPM/scratch DAEMON_LOG_DIR=$TMPM/logs /home/nea/ensemble-src/.venv/bin/python -m pytest <file> -v --tb=short -rfEs -p no:cacheprovider --basetemp=$TMPM/pytest`. Interpreter Python 3.13.15; `daemon.__file__=$WT/daemon/__init__.py`. DRY=1 argv proof: both paths inline, no placeholder leak. No-write proof: 4 watched files sha256-identical before↔after, `find -newer` → 0 entries (the 4 pre-existing `.pytest-scratch/session-*` dirs predate the marker).
- Log-assertion nodes that PASSED (15): tool 3 (`test_notify_creator_not_found_warning_is_prefix_and_type_only`, `test_notify_enqueue_failed_warning_is_prefix_and_type_only`, `test_notify_mark_notified_warning_is_prefix_and_type_only`); router 12 (`test_the_notify_path_never_logs_the_full_view_id`, `test_the_commit_path_never_logs_the_full_view_id`, `test_the_service_error_path_never_logs_the_full_view_id`, `test_the_authorize_path_never_logs_the_full_view_id`, `test_the_verify_token_failure_never_logs_the_full_view_id`, `test_the_detail_path_never_logs_the_full_view_id`, `test_the_embed_path_never_logs_the_full_view_id`, `test_no_warning_on_any_path_carries_a_32_hex_string`, `test_all_four_type_only_sites_fire_and_stay_prefix_only`, `test_creator_not_found_warning_carries_prefix_and_type_only`, `test_creator_enqueue_failed_warning_carries_prefix_and_type_only`, `test_rate_limiter_warning_logs_type_only`).
- Browser harness **confirmation run**: `tests/browser/qa_write_path_harness.mjs` + `tests/browser/serve_qa_fixture.py` → **rc 0, 58 s (19:53:44Z→19:54:42Z), 18/18 legs, 29/29 passConditions**; banner `QA_FIXTURE_MODULE daemon=$WT/daemon/__init__.py`; ports 17675/17676/17996 free before and after; counters detailCount=12, answerPostCount=9, jobId=`job-1`, committed=true, questionCount=17; CSP exactness booleans all true; negative controls unchanged (401 `write_token_invalid` + answer unchanged; noSelf cspViolation; ordinaryPage `scriptRan=true`; foreign-origin refused; `X-View-Write-Token` present, no Cookie/Authorization). `answerSetHash=a77f16dc…` non-comparable (per-run token_hex ids). Evidence preserved at `/tmp/qadetail-landing2-b-SkwfzQ` (`harness.out` 38,688 B; `shots/iqa-pass-2026-12-14T19-54-42-352Z.png`).
- Not re-run this pass: the prior 5-file table (§0d) and the migration-set static check (unchanged).

## 0f. LANDING SHA `9d7006354` — citation-only refresh (no re-run, no git command)

Landing sha `9d70063543784667f737af622ea7d45c1d7da6eb` (read-only ref read `/home/nea/ensemble-src/.git/refs/heads/feature/qa-detail-field`; zero git commands; no suite re-run). Evidence per sha:
- **Full gate at `1b30e02f1` (tester-measured, pass 2, §0e):** `test_live_view_qa_tool.py` 47/47 + `test_live_view_interactive_router.py` 73/73 = **120/120 nodes**, 0 failed / 0 skipped / 0 error; browser harness **18/18 legs, 29/29 passConditions**, rc 0, 58 s; RESULT text carries the full view id while router/service log records do not — open residue at this sha: tool `_discard_view_rows` `:291` / `:300` (full view_id, `exc` at `:300`) and service `find_view_by_path` `:640` (`exc_info=True`).
- **Log-only delta at `9d7006354` (developer-reported, NOT re-measured by this tester lane):** the three legacy sites above change from full view_id / `exc_info=True` traceback to 8-char prefix + `type(exc).__name__`; no envelope, status code, tool result, renderer or route changed. Developer run: `test_live_view_qa_tool.py` + `test_live_view_interactive_service.py` → **108 passed, 0 failed**; mutation proof **3/3 legs red on revert**; independent selections: tool `-k discard_view_rows` **2 passed**, service `-k find_view_by_path_lookup_failure` **1 passed**.
- **Browser harness NOT re-run at `9d7006354` — sound because:** the commit touches log strings only; the renderer, routes and envelopes are byte-identical (per the landing dispatch; not independently diffed — no git command permitted), so the 18/18-leg, 29/29-condition measurement at `1b30e02f1` (§0e) carries over.

---

## 0a. What this gate is

| item | value |
|---|---|
| gated sha | `0ad1d04e1770b49314552a8d249ef05d46ff92fc` (tree `9fe993545b4462e5ca4ce6b3de1e07a2a0ab6c08`, parent `a1f2a179a10370546d1e544f243f0a95c5a26a9a`, author `giter <giter@ensemble.local> 1797269892 +0000` = 17:38:12Z) |
| commit subject | `refactor(qa-detail): bounded behaviour-preserving tidy pass (A-H)` |
| previous gate | `a1f2a179a10370546d1e544f243f0a95c5a26a9a` (this file's prior revision) |
| worktree | `/home/nea/ensemble-src-wt-qa-detail-field` (branch `feature/qa-detail-field`) |
| identity method | `.git` file reads only — `$WT/.git` → `gitdir: /home/nea/ensemble-src/.git/worktrees/ensemble-src-wt-qa-detail-field` → `HEAD` → loose ref `refs/heads/feature/qa-detail-field` → zlib-decompressed loose commit objects. **Zero git commands were issued by any worker in this gate.** |
| interpreter | shared `/home/nea/ensemble-src/.venv/bin/python` (3.13.15), `PYTHONPATH=$WT`; every pack proved `daemon.__file__ = /home/nea/ensemble-src-wt-qa-detail-field/daemon/__init__.py` |
| browser tree | `/tmp/qadetail-b2-LmwmBo/tree-0ad1d04e1` (434 M, materialised from `0ad1d04e1` blobs; preserved, not deleted — `harness.out`, `shots/` and the tree are readable) |

## 0b. What changed between `a1f2a179a` and `0ad1d04e1` — and why it is behaviour-preserving

Derived **without git**: recursive tree walk of the two commit trees (loose objects via zlib; pack-backed objects decoded by a pure-Python idx-v2 + OFS_DELTA/REF_DELTA reader). **15 files changed, 0 adds, 0 deletes, 0 mode changes.** The 627 pack-backed subtrees are sha-identical old↔new, so nothing is hidden under them.

| path | status | old sha12 | new sha12 | old B/L | new B/L | +/- |
|---|---|---|---|---|---|---|
| `daemon/routers/live_view_interactive.py` | M | `388c7dc90250` | `e39909ce40ba` | 66643/1599 | 70020/1661 | +74/−12 |
| `daemon/services/live_view_interactive_service.py` | M | `593cfdf0fc05` | `b7f14a85313f` | 61862/1496 | 66437/1608 | +137/−25 |
| `daemon/services/live_view_qa_render.py` | M | `e732291adbc6` | `c6e0aab3256c` | 64315/1488 | 64098/1481 | +10/−17 |
| `daemon/tools/live_view_qa.py` | M | `92166d4c3ad4` | `847cf5dbe355` | 41726/1020 | 43391/1053 | +59/−26 |
| `daemon/repositories/live_view_interactive/models.py` | M | `741370d7ba16` | `d2f86160cdb5` | 9815/296 | 10295/305 | +10/−1 |
| `tests/unit/routers/test_live_view_interactive_router.py` | M | `5049a95c155c` | `22cb5a0f9db9` | 97895/2502 | 98747/2518 | +19/−3 |
| `tests/unit/tools/test_live_view_qa_tool.py` | M | `8c9b1da70905` | `87ba497c2b31` | 69327/1789 | 69904/1800 | +11/−0 |
| `tests/unit/services/test_live_view_interactive_service.py` | M | `268a325bd492` | `b6112e4bad45` | 57109/1479 | 57530/1489 | +10/−0 |
| `tests/unit/services/test_live_view_qa_render.py` | M | `b170b275e198` | `de7c28eade24` | 36407/947 | 36838/957 | +10/−0 |
| `tests/unit/services/test_live_view_qa_detail_sanitizer.py` | M | `5f4b7677b25b` | `43990343ed1a` | 7200/223 | 7649/232 | +9/−0 |
| `tests/unit/repositories/test_live_view_interactive_models.py` | M | `c28743bf8429` | `317e14c88ad5` | 2310/58 | 2616/66 | +8/−0 |
| `tests/unit/services/_live_view_qa_page_harness.js` | M | `df8e62af890f` | `b02452cec0ba` | 42909/1356 | 43373/1365 | +11/−2 |
| `tests/browser/qa_write_path_harness.mjs` | M | `a6ed2616091a` | `e262391a8c9d` | 131203/3039 | 131203/3039 | +1/−1 |
| `tests/browser/serve_qa_fixture.py` | M | `274f84152cf3` | `0338455b032f` | 33975/887 | 33975/887 | +1/−1 |
| `.agents/tidier/notes.md` | M | `8779ff026329` | `5375852d296f` | 316763/1054 | 320424/1065 | +11/−0 |

### The four things the dispatch asked to be proven byte-identical

**(1) Refusal texts and caps — byte-identical.** AST constant multisets (docstrings separated) per changed `daemon/` file:
- *Removed string literals, every one verbatim:* `'detail too long (max 20000)'` (service) and the f-string fragment `' detail too long (max 20000)'` (tool) — both now render **byte-identical** `"detail too long (max 20000)"` through `QA_DETAIL_MAX_CHARS`; the f-string fragment `" detail_visibility must be 'collapsed' or 'expanded'"` (tool) — now renders byte-identical through `QA_DETAIL_VISIBILITY_REFUSAL` (hoisted in the service at L66; old inline occurrence L694). `'_QA_DETAIL_CSP_TEMPLATE'`, `'_flatten_detail_excerpt'`, `'_DETAIL_EXCERPT_MAX_CHARS'`, `'_DETAIL_EXCERPT_MAX_LINES'` are **`__all__` name strings only** — the constants themselves are value-identical and still defined and used (render L1196 / L183 / L121 / L125). `'detail'`, `''`, `None`, `'selection:'`, `','`, `':'`, `bool:False` are internals of deleted dead code.
- *Numeric caps unchanged:* `800` (router; two inline uses → `_SUMMARY_TEXT_BOUND = 800`), `4000` ×2 (service; three inline uses → `QA_MAX_ANSWER_TEXT_CHARS = 4000`), `20000` (inline → `QA_DETAIL_MAX_CHARS` / tool import). **The only added number in the whole diff is `int:8`** — the slice in the new `_view_log_prefix` / `_view_id_log_prefix` helpers.
- *Every pre-existing ALL_CAPS module constant is value-identical old→new; none changed, none disappeared.* Hoisted-new: `_SUMMARY_TEXT_BOUND=800`, `QA_DETAIL_MAX_CHARS=20000`, `QA_MAX_ANSWER_TEXT_CHARS=4000`, `QA_DETAIL_VISIBILITY_REFUSAL="detail_visibility must be 'collapsed' or 'expanded'"` — each with its old inline occurrence cited.
- *Runtime confirmation:* a fenced import of each changed module printed the constants; `runtime == HEAD-blob AST == working-tree AST` for every real module constant (the comparison script's trailing `False` is a script artifact from three classes: `_`-prefixed names the dump spec skips — all verified by explicit `getattr`; `TYPE_CHECKING`; `VIEW_QA_AGENTS`, imported not defined). Values printed: `QA_DETAIL_MAX_CHARS=20000`, `QA_MAX_ANSWER_TEXT_CHARS=4000`, `QA_DETAIL_VISIBILITY_REFUSAL="detail_visibility must be 'collapsed' or 'expanded'"`, `QA_EMBED_MAX_BYTES=262144`, `QA_EMBED_MAX_PER_DETAIL=8`, `_SUMMARY_TEXT_BOUND=800`, `_ANSWER_TEXT_BOUND=200`, `_NOTE_TEXT_BOUND=200`, `_DETAIL_EXCERPT_MAX_CHARS=200`, `_DETAIL_EXCERPT_MAX_LINES=3`, `CSP_NONCE_PLACEHOLDER='__CSP_NONCE__'`, `MAX_TITLE_LENGTH=200`.

**(2) `/notify` and `/commit` envelopes — unchanged.** The envelope key sets are module constants (`_ANSWER_KEYS`, `_COMMIT_KEYS`, `_STATE_DEFAULTS`, `_COMMIT_STATE_KEYS`, `_QUESTION_KEYS`, `_NOTIFY_ERROR_ROWS`) and are value-identical old→new; the error-code vocabulary (`invalid_question`, `invalid_answer`, `view_not_found`, …) is untouched. Runtime: the router pack (61/61) includes `test_notify_success_body` (exact 10-key set, `creator_instance_status == "ok"`), `test_notify_idempotent_body` (exact 5-key set, `reason == "no_changes_since_last_notify"`), `test_notify_required_unanswered_beats_the_dedup_short_circuit` (409, `error == "required_unanswered"`), `test_notify_regression_absent_instance_503_no_spawn` (503, exact 6-key set, `error == "creator_instance_not_found"`), `test_notify_without_a_job_service_answers_503`, `test_notify_enqueue_runtime_error_answers_503_enqueue_failed`, `test_notify_bounds_the_viewer_note`, `test_notify_message_frames_the_answer_summary_as_untrusted`, `test_commit_returns_the_c7_envelope`, `test_repeated_commit_does_not_enqueue_a_second_creator_signal` — all PASS. Browser, end-to-end through the real routers: `/notify` 200 `jobId="job-1"`, `/commit` `committed=true`.

**(3) CSP literals — unchanged.** `_EMBED_DOCUMENT_CSP`, `_QA_DETAIL_CSP_TEMPLATE`, `CSP_NONCE_PLACEHOLDER`, `WRITE_TOKEN_HEADER`, `_API_HEADERS` are value-identical old→new; the only router comment change near the CSP area is the `_VIEW_ID_RE` docstring correction (BOTH anonymous read routes refuse a bad id with the uniform 404) — comment only, no string touched. Runtime: `test_detail_route_headers_and_csp_exact`, `…_script_src_never_unsafe_inline`, `…_is_read_only`, `…_404_never_discloses_the_view_id`, `…_ordinal_bounds`, `…_405_body_and_state_unchanged`, `test_embed_route_serves_the_materialized_bytes_end_to_end` (byte-for-byte `resp.content`, `Content-Security-Policy == _EMBED_ROUTE_CSP`) — all PASS in the router pack; browser `cspDeltaLeg`: `detailCspExact=true`, `detailNoUnsafeInline=true`, `qaCspExact=true`, `qaHasFrameSrc=false`, `detailViolations=0`, `qaViolations=0`.

**(4) `allow_custom` tri-state — unchanged in behaviour.** The handling lives only in `daemon/tools/live_view_qa.py::_validate_questions`. It is **not byte-identical** (the `if ac is True: pass` accept-placeholder was collapsed), but it is behaviour-equivalent over the reachable domain, case by case:

| input | OLD | NEW |
|---|---|---|
| `ac is True` | `if ac is True: pass` → accept | `ac is False` false, `ac is not True` false → accept |
| `ac is False` | refusal `"…allow_custom=false is not supported: custom answers are always available; remove the key or set it to true"` | same literal, same refusal |
| `ac is None` | else-branch `not isinstance(None, bool)` → `"…allow_custom must be a boolean"` | `ac is not True` → same literal |
| non-bool (e.g. `"yes"`) | same refusal | same refusal |
| key absent | not inspected (`in` check) | not inspected |

The echo-note branch is unchanged on both sides. Pinned by 5 nodes in `tests/unit/tools/test_live_view_qa_detail_schema.py` (**blob unchanged** `22a0961edd7d`): `test_allow_custom_false_refused`, `test_allow_custom_true_accepted_echoed`, `test_allow_custom_other_refused`, `test_allow_custom_none_is_non_boolean_refused`, `test_allow_custom_key_is_inspected_not_ignored` — all PASS (that file's 15/15). The other 9 lane files contain **zero** `allow_custom` hits.

### The rest of the tidy pass, item by item

- **A — the one offload (runtime-touching, deliberate).** `POST /views/public/interactive/{view_id}/answer` backstop: `result["answer_set_hash"] = await asyncio.to_thread(compute, view_id)` (router NEW L1106-1108; `compute = getattr(service, "compute_answer_set_hash", None)` bound at L1102). The `except Exception` + `logger.warning(...)` mapping sits **outside/after** the await. Direct sync DB service calls in the file: **5 before → 4 after**, exactly as the commit message states; the 4 that remain are `_authorize` `service.get_view` (L794) and `service.verify_token` (L806), `GET /state` `service.read_state` (L1054), `POST /answer` `service.save_answer` (L1085). Tool lane unchanged (its single pre-existing `to_thread` L688 → L721, same call).
- **C — 12 silent swallows now visible (runtime-touching, control-flow identical).** 4 router + 6 service + 2 tool `except`-pass sites now log the **8-char view-id prefix and the exception TYPE only** — never the full view id, never the exception text. Every ADDED non-docstring string in the diff is one of these 12 format strings, or `''` (the `view_id or ""` in the prefix helper), or an f-string fragment reproducing byte-identical refusal text.
- **B — constants hoisted** (see (1) above); **D — comment/docstring corrections** (router `_VIEW_ID_RE` covers BOTH anonymous routes; tool publish docstring = ONE notify action; models docstring Four→Seven tables; browser harness/fixture commit-button wording +1/−1 each; router-test C5-fallback comment repositioned); **E — dead code removed**: `_detail_present` (verified dead — 1 occurrence in the old blob = its own definition, 0 references in any old blob and 0 in the new worktree), the `allow_custom` `pass` placeholder, a redundant `isinstance(value, list)` branch in `_format_answer` (output-equivalent: both str and list fell through to the identical `"selection:" + json.dumps(...)` line), 4 private names dropped from render `__all__`, a function-local `import json` hoisted to module scope, two no-op `# noqa: BLE001` comments deleted; **F — annotations** (`Sequence[str]` ×2, `Pattern[str]`, `list[dict]`, `_resolve_caller_project` return annotation, 5 public service methods annotated + docstringed); **H — size-rationale bands** on the 1000+-line modules.
- **Test-side changes are non-assertional.** Router test +19/−3 = comment corrections + the C5-fallback comment reposition; tool test +11/−0 = the FAKE-service module mirrors the two shared constants the validator now imports (**no assertion changed**); service/render/sanitizer/models tests = annotation / size-band / comment-only additions (−0 each); browser harness + fixture +1/−1 each = commit-button wording; page-harness JS +11/−2 = class-name/wording.
- **Thread identity is still untested, as before:** `grep -nE 'get_ident|current_thread|threading\.|main_thread|in_main_thread|thread_id|Thread\(|anyio|to_thread|run_in_threadpool'` over the 10 lane test files + `serve_qa_fixture.py` + `qa_write_path_harness.mjs` → **0 matches in all 12 files** (exit 1). The offload is invisible to the suite; behaviour-neutrality rests on the envelope/CSP/refusal pins above passing, not on any thread assertion.
- **Test-file blob identity (old→new):** CHANGED — router test, tool test, service test, render test, sanitizer test, models test, `serve_qa_fixture.py`, `qa_write_path_harness.mjs`. UNCHANGED — `test_live_view_interactive_csp.py` (`74355d330cce`), `test_live_view_qa_detail_schema.py` (`22a0961edd7d`), `tests/migration/test_qa_detail_migration.py` (`d85ce4b44814`), `tests/unit/test_standalone_public_role.py` (`5f2cd587f333`), `tests/conftest.py` (`db4d1c8a0f58`), `tests/unit/conftest.py` (`093ace7480b4`), `pyproject.toml` (`7f8a63cbd23c`).

## 0c. Provenance — the branch moved twice during this gate (read this before using any number)

| commit | committed (UTC) | tree | parent | subject |
|---|---|---|---|---|
| `0ad1d04e1770b49314552a8d249ef05d46ff92fc` | 17:38:12Z | `9fe993545b44…` | `a1f2a179a…` | `refactor(qa-detail): bounded behaviour-preserving tidy pass (A-H)` |
| `d479d5b817b9b9dc1f326f1e4bc5ad4f349910f3` | 18:21:10Z | `d11ddda3a8cb…` | `0ad1d04e1…` | `fix(qa-detail): last-polish pass — view_id prefix at WARN, one .sql per table, header-set pins` |
| `1f16d611d469586917a83ecc4f3e17a0c3986c37` | 18:38:01Z | `28a2d525ea05…` | `d479d5b81…` | `fix(qa-detail): type-only WARN logging at the four view-id sites` |

A concurrent lane (author `giter`) kept editing **and running pytest inside this worktree** while the gate ran. Every measurement below is stamped with what it actually measured.

| measurement | window (UTC) | measured against | verdict |
|---|---|---|---|
| **the 10 suites, 296 nodes** (§2) | 18:02:09Z → 18:06:45Z | **`0ad1d04e1`, bit-exact** | Independent sweep: **0 files modified anywhere in the tree between 17:38:13Z and 18:07:00Z** (and 0 in 17:38:13Z→18:01:30Z, 0 in 18:07:00Z→18:09:00Z); all 19 required paths matched the landing blob; the directory mtimes that reveal deletions are all after the window. **This number is the gate.** |
| browser run #1 (superseded) | 18:09:41Z → 18:10:34Z | a **hybrid, mid-edit tree** | 18/18 legs, 29/29 — but `daemon/routers/live_view_interactive.py` had been rewritten at **18:09:06Z** (35 s before launch), the three migration SQLs replaced at 18:09:25–33Z, and `tests/migration/test_qa_detail_migration.py` rewritten at **18:10:27.807Z, inside the run**. **Not attributable to any sha.** Retained only as the record of what happened; §3 reports the pinned re-measurement instead. |
| **browser run #2 (the gate's browser number)** | 18:40:36Z → 18:41:29Z | **`0ad1d04e1`, materialised + verified byte-equal** | §3. Tree verified **18571/18571 entries** blob-equal before the run and again after it. |
| scoped pytest, 3 files | 18:33:11Z → 18:33:47Z | `d479d5b81` source + an uncommitted intermediate router test | **103/103 passed** (router 69, csp 28, migration 6; `103 passed in 29.57s`). Executed `d479d5b81`'s committed router source — proven by the daemon log line `18:33:38 … mark_notified failed for cbdcd04a: RuntimeError: service exploded`, which carries the exception *text* only `d479d5b81` still logs — plus `d479d5b81`'s csp/migration tests and all 155 migration SQLs. The router *test* body was an uncommitted variant whose **leg set is identical to HEAD's** (69 node ids; 0 in-HEAD-not-executed, 0 executed-not-in-HEAD). |
| browser run #3 | 18:41:59Z → 18:42:52Z | **`1f16d611`, quiescent** | **18/18 legs, 29/29 passConditions**, rc 0. Worktree verified clean (1030 files hashed, 0 dirty) **before and after**; the ref did not move during the run. The worker added a bounded quiescence wait (disclosed) because the tree was dirty at 18:34:49Z. |

**Coverage consequence, stated plainly:** `0ad1d04e1` is fully gated (10 suites + browser + closure + proofs). `d479d5b81` has its 3 changed test files gated (103/103, with the attribution above) but **no browser measurement**. `1f16d611` has a browser measurement only — **its 10 suites have not been run by this gate** (its own commit message claims "104 passed"; the scoped run at the preceding state collected 103).

Anomaly filed: `32beceb1-e854-49a2-b46b-3120540c66a0` (major) — gated worktree mutated by a concurrent lane during the gate.

## 1. Identity, fence, and hygiene

- Env fence, identical on every pack (per-variable scrub — `env -u POSTGRES_*` is a silent no-op): `unset POSTGRES_DB POSTGRES_USER POSTGRES_PASSWORD POSTGRES_HOST POSTGRES_PORT DATABASE_URL PG_TEST_ALLOWED_DBS`; `PYTHONPATH=$WT PYTHONDONTWRITEBYTECODE=1 ENSEMBLE_SELF_ENV=dev ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0` (**pinned as a set**, never `-u`'d) `DAEMON_LOG_DIR=$TMPM/logs ENSEMBLE_PYTEST_SCRATCH_ROOT=$TMPM/scratch DAEMON_BYTECOMPAT_ROOT=$WT`. The browser fixture additionally scrubbed `OPENAI_API_KEY` and `SYSTEM_ENCRYPTION_KEY` by name.
- Dual-layer timeout on every pack: outer `timeout 300`, inner `timeout 240`. None approached either cap (longest pack 110.12 s).
- Interpreter proof, identical on all six packs: `INTERP 3.13.15 /home/nea/ensemble-src/.venv/bin/python` / `DAEMON_FILE /home/nea/ensemble-src-wt-qa-detail-field/daemon/__init__.py`. No venv created, nothing installed.
- No-write proof on every pack: `find $WT -newer <runner> -not -path '*/.git/*'` → **0 entries** on all six; the browser runs wrote only under `$TMPM` (fixture `--workdir`, `QA_OUT_DIR`, `DAEMON_LOG_DIR`), and the pinned run wrote nothing at all inside `$WT` because it executed in a materialised tree.
- Side-effect ledger: `.agents/shared/planning/designer-agent/install-audit.jsonl` `1797213982 84753` before AND after every pack and every browser run; `/tmp/pytest-of-nea/pytest-*` 4 → 4 on every pack.
- Registry: PACKS.md still has **no row** for any lane file → ad-hoc packs, registered by this report (PACKS.md not edited — the caller commits by explicit path). QUARANTINE.md: zero rows matching the lane files.
- Zero git commands were issued by any worker in this gate.

## 2. Suite table — the 10 leader-named files (one pack per worker, parallel wave)

Command form, identical for every row (`<FILES>` = the row's file(s); `cd $WT` inside the runner):
`timeout 300 bash $TMPM/run.sh` → `timeout 240 env -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_HOST -u POSTGRES_PORT -u DATABASE_URL -u PG_TEST_ALLOWED_DBS /home/nea/ensemble-src/.venv/bin/python -m pytest <FILES> -p no:cacheprovider --basetemp=$TMPM/pytest -v --tb=short -rfEs` (fence per §1).

| suite (file) | pack | collected = executed | passed | failed | skipped | error | duration (pytest summary line) | worker |
|---|---|---|---|---|---|---|---|---|
| `tests/unit/routers/test_live_view_interactive_router.py` | `qa_detail_interactive_router_unit_test` | **61** | 61 | 0 | 0 | 0 | `61 passed in 29.35s` | `3b402d3b` |
| `tests/unit/routers/test_live_view_interactive_csp.py` | `qa_detail_surface_unit_test` | **25** | 25 | 0 | 0 | 0 | `69 passed in 110.12s (0:01:50)` (pack total, with the tool file) | `910a1f9f` |
| `tests/unit/tools/test_live_view_qa_tool.py` | `qa_detail_surface_unit_test` | **44** | 44 | 0 | 0 | 0 | (same pack) | `910a1f9f` |
| `tests/unit/tools/test_live_view_qa_detail_schema.py` | `qa_detail_core_b_unit_test` | **15** | 15 | 0 | 0 | 0 | `68 passed in 15.53s` (pack total, with render + sanitizer) | `e425de96` |
| `tests/unit/services/test_live_view_interactive_service.py` | `qa_detail_core_a_unit_test` | **58** | 58 | 0 | 0 | 0 | `63 passed in 92.48s (0:01:32)` (pack total, with models + migration) | `15101bc7` |
| `tests/unit/services/test_live_view_qa_render.py` | `qa_detail_core_b_unit_test` | **28** | 28 | 0 | 0 | 0 | (same pack) | `e425de96` |
| `tests/unit/services/test_live_view_qa_detail_sanitizer.py` | `qa_detail_core_b_unit_test` | **25** | 25 | 0 | 0 | 0 | (same pack) | `e425de96` |
| `tests/unit/repositories/test_live_view_interactive_models.py` | `qa_detail_core_a_unit_test` | **2** | 2 | 0 | 0 | 0 | (same pack) | `15101bc7` |
| `tests/migration/test_qa_detail_migration.py` | `qa_detail_core_a_unit_test` | **3** | 3 | 0 | 0 | 0 | (same pack) | `15101bc7` |
| `tests/unit/test_standalone_public_role.py` | `standalone_public_role_unit_test` (own process — order-sensitive import graph) | **35** | 35 | 0 | 0 | 0 | `35 passed in 10.80s` | `823c4791` |
| **TOTAL (10 files)** | 6 packs | **296** | **296** | **0** | **0** | **0** | wall 18:02:09Z → 18:06:45Z | |
| selection re-run: router + tool files `-k notify` | `qa_detail_defect_closure_unit_test` | 105 collected → **26 selected / 79 deselected** | 26 | 0 | 0 | 0 | `26 passed, 79 deselected in 20.20s` | `716a6d10` |

Slicing proof per pack: `--collect-only -q` under the same fence, counted from node-id lines → collected == executed for every file (61/61, 25/25, 44/44, 15/15, 58/58, 28/28, 25/25, 2/2, 3/3, 35/35). Every pack proved its argv with a `DRY=1` run that printed exactly the declared files — zero `rc=3`, zero zero-executed aborts (the previous gate's trap did not recur; see the companion LESSONS file). The repo conftest's `collected: N node ids across 1 files (largest: …)` line was ignored as non-authoritative in every case.

## 3. Browser harness — `qa_detail_browser_e2e_test`, measured against a materialised `0ad1d04e1` (worker `b3896d01`)

`tests/browser/qa_write_path_harness.mjs` against `tests/browser/serve_qa_fixture.py` (**REAL routers + REAL services**, file-backed SQLite under `$TMPM/fixture-work`), Chrome `~/.cache/ms-playwright/chromium-1223/chrome-linux64/chrome` (276917464 B), node **v24.23.0**, fixture `127.0.0.1:17573` (foreign-CORS derived `17574`), CDP `17999` (≠ fixture±1) — all in 10000–19999, **all free before and after**. Ports differ from the superseded run's (17473/17474/17899) so no cross-lane interference.

**Tree provenance:** `/tmp/qadetail-b2-LmwmBo/tree-0ad1d04e1` — `rsync -a` of the worktree minus `.git/.venv/node_modules/.pytest-scratch/.pytest_cache/data/__pycache__/*.pyc`, then the 10 paths that differ between `0ad1d04e1` and the then-current HEAD restored from `0ad1d04e1` blobs (5 modified + 2 SQL files present only in `0ad1d04e1` + 3 SQL files deleted). Verification: **18571 / 18571 tree entries blob-id-equal to `0ad1d04e1`; 0 mismatches, 0 missing, 0 unreadable, 0 extras — re-run after the harness finished, still 18571/18571.** Three untracked-in-commit files (`.env` 461 B and the two `.agents/tester` artifacts) were removed **from the copy only** so the tree is byte-equal to the commit. Banner: `QA_FIXTURE_MODULE daemon=/tmp/qadetail-b2-LmwmBo/tree-0ad1d04e1/daemon/__init__.py` (+ the same for `routers.live_view_interactive` and `routers.live_views`).

Command: `timeout 300 env QA_URL=http://127.0.0.1:17573/views/public/reports/qa-fixture.html QA_PASSCODE=<fixture-minted> QA_EXPECT=pass QA_CONTROL=no-token QA_OUT_DIR=$TMPM/shots QA_CDP_PORT=17999 <fence per §1> node $TREE/tests/browser/qa_write_path_harness.mjs` → **harness_rc=0, wall 53 s (18:40:36Z → 18:41:29Z), 18/18 legs ran and passed, passConditions 29/29 true.**

| leg | ran | pass | observed deciding facts |
|---|---|---|---|
| detailMarkdown | ✓ | ✓ | href=`…/detail/3`, excerptLen=10, renderedH1=`Title`, renderedScripts=0, cspViolations=0 |
| detailMermaid | ✓ | ✓ | href=`…/detail/4`, excerpt=`diagram — expand to view`, excerptHasPlaceholder, excerptNoRawSource, containers=1, svgs=1, cspViolations=0 |
| detailImage | ✓ | ✓ | href=`…/detail/5`, excerpt=`cap`, imgCount=1, imgAlt=`cap`, srcIsData=true, cspViolations=0 |
| detailIframe | ✓ | ✓ | 6 branches all ran+passed (materialized / gated / external / foreign / oversize / nonself); `noIframeOutsideEmbedRoute=true`, `outsideEmbedRoute=0` on every non-materialized branch |
| detailScript | ✓ | ✓ | href=`…/detail/12`, scriptElements=0, cspViolations=0, pageSaveStateUnchanged=true |
| detailJavascriptUrl | ✓ | ✓ | href=`…/detail/13`, javascriptHrefElements=0, javascriptTextPresent=false |
| customCollapsedByDefault | ✓ | ✓ | toggleText=`Other / custom answer`, customHidden=true, answerType=`single` |
| customExpandTypeCount | ✓ | ✓ | customValueAfter=`my answer`, saveState=`saved` |
| requiredSatisfiedByCustom | ✓ | ✓ | markdownAnswered=true, customSaveState=`saved`, customValue=`custom required answer`, notifyDisabled=false, notifyReason=`changes not yet notified` |
| exclusivity | ✓ | ✓ | single AND multi: selectionClearedByCustom / customWon / customClearedBySelection / optionWon all true |
| notifyHashDisabled | ✓ | ✓ | disabledAfterNotify=true, unsavedEnabled=true, enabledAfterSave=true (reason pairs below) |
| notifyFeedback | ✓ | ✓ | notifyStatus=200, jobId=`job-1`, state=`saved`, text=**`Notified 18:41:21`** |
| saveNotifyWithDetailsAndCustom | ✓ | ✓ | **detailCount=12**, customSaveState=`saved`, answerPostCount=**9**, notifyStatus=200, committed=true, jobId=`job-1` |
| cspDelta | ✓ | ✓ | detailCspExact=true, detailNoUnsafeInline=true, qaCspExact=true, qaHasFrameSrc=false, detailViolations=0, qaViolations=0 |
| detailClose | ✓ | ✓ | detailOrdinalPath=true, escClosed=true |
| embedRenders | ✓ | ✓ | nonEmptyBody=true, **frameAncestorsDropped=true**, noResponseSandbox=true |
| inlineHandler | ✓ | ✓ | handlerAttributes=**[]**, globalHandlerAttributes=0, xssType=`undefined`, cspViolations=0, scriptSrcNoUnsafeInline=true |
| cspBlock (negative-control leg) | ✓ | ✓ | shape=`csp-block`, cspViolation=true, answerLanded=false, saveState=`error`, blockedHits=4 |

`legs` object 17 entries + `legVerdicts` 17 all true + the `cspBlockLeg` → **18/18 ran and passed.** passConditions (29/29 true): questionsRendered · loadPromiseSettled · nothingBlocked · answerSaved · notifyEnabled · detailMarkdownLeg · detailMermaidLeg · detailImageLeg · detailIframeLeg · detailScriptLeg · detailJavascriptUrlLeg · customCollapsedByDefaultLeg · customExpandTypeCountLeg · requiredSatisfiedByCustomLeg · exclusivityLeg · notifyHashDisabledLeg · notifyFeedbackLeg · saveNotifyWithDetailsAndCustomLeg · cspDeltaLeg · detailCloseLeg · embedRendersLeg · inlineHandlerLeg · cspShape · tokenRequired · negativeControlRejected · answerUnchanged · writeCredential · foreignOriginBlocked · cspBlockLegPassed.

Negative controls green: write-token **401** `{"error":"write_token_invalid"}` with the answer unchanged (`Option B`, re-read `stateStatus=200`); `noSelf` cspViolation=true (`connect-src 'none'`); `ordinaryPage` `sandbox allow-scripts` scriptRan=true; foreign-origin preflight refused (no ACAO); writeCredential = `X-View-Write-Token` present, **no** Cookie, **no** Authorization.

**Hash-disable reason pairs (text AND code), byte-identical to the `a1f2a179a` run:** after-notify `no changes since last notify` / `no changes since last notify` (disabled **true**); unsaved `unsaved changes` / `unsaved changes` (false); after-save `changes not yet notified` / `changes not yet notified` (false).

**Counters identical to the previous gate:** `detailCount=12`, `answerPostCount=9`, `jobId="job-1"`, `committed=true`, `questionCount=17`, `QA_MATERIALIZE_SUMMARY={"questions": 12, "materialized": 1, "link_cards": 5, "dropped": 0}`. `answerSetHash=58b739effca4ecba535f04af6a2afa8ef01cdfb307011d661e68b3d7dabaf0a0` — **not comparable across runs**: the fixture mints question ids per build with `secrets.token_hex(16)` (`daemon/services/live_view_interactive_service.py:772` via `tests/browser/serve_qa_fixture.py:663`) and `compute_answer_set_hash` digests `{"question_id","mode","value"}` items (`:1341-1360`), so the hash is per-run non-deterministic by design.

**Envelope visibility, unchanged limitation:** `last_notified_hash` = 0 occurrences, `message_id`/`messageId` = 0 occurrences, and **no server-side dedup `reason`** anywhere — the summary emitter does not print the parsed notify body and the harness never issues a second notify POST. Those fields are pinned at the router unit layer only.

Full harness output and the materialised tree are preserved at `/tmp/qadetail-b2-LmwmBo/` (`harness.out`, `shots/iqa-pass-2026-12-14T18-41-29-660Z.png`, `tree-0ad1d04e1/`).

## 4. Original-defect closure + the 6-status terminal parametrization

`qa_detail_defect_closure_unit_test` (worker `716a6d10`): router + tool files with `-k notify` → **105 collected, 26 selected, 79 deselected, 26 passed, 0 failed / 0 skipped / 0 error**, `26 passed, 79 deselected in 20.20s`. Per file: router 19 passed, tool 7 passed.

| # | original closure node | `0ad1d04e1` |
|---|---|---|
| 1 | `tests/unit/tools/test_live_view_qa_tool.py::test_f6_notify_enqueues_the_creator_job` | PRESENT — PASSED |
| 2 | `tests/unit/tools/test_live_view_qa_tool.py::test_f6_notify_absent_creator_instance_never_spawns` | PRESENT — PASSED |
| 3 | `tests/unit/routers/test_live_view_interactive_router.py::test_notify_regression_live_session_delivery[RUNNING]` | PRESENT — PASSED |
| 4 | `…::test_notify_regression_live_session_delivery[IDLE]` | PRESENT — PASSED |
| 5 | `…::test_notify_regression_absent_instance_503_no_spawn` | PRESENT — PASSED |
| new | `…::test_notify_regression_live_session_delivery[COMPLETED]` / `[TERMINATED]` / `[ERROR]` / `[FAILED]` | PRESENT — PASSED |

**The 6-status terminal parametrization is 6 separate nodes, 6/6 PASSED:** matching lines for `test_notify_regression_live_session_delivery[` = **6**; the literal `revive` appears **0** times in the run log. The closure family is therefore 9 nodes (2 tool + 6 parametrized + 1 absent-instance); the other 17 `-k notify` hits (envelope / idempotency / 503 / 409 / rate-limit / untrusted-framing pins) also PASSED.

**Precision caveat, carried forward unchanged:** "revive in place" is proven at the **router seam**, not against the real messaging path. `creator_status` is an inert input datum — the manager is a `SimpleNamespace`/AsyncMock double that stores `status` and the router never reads it (`daemon/routers/live_view_interactive.py` emits the constant `"creator_instance_status": "ok"`); `daemon/services/instance_messaging.py` / `_prepare_enqueued_message` is never invoked by any of the 10 suites, and **no assertion in the 10 suites flips an instance status to RUNNING**. The real revive set is present in production (terminal set `{COMPLETED, TERMINATED, ERROR, FAILED}` → `InstanceStatus.RUNNING` in `instance_messaging.py`), and its real-path suites (`tests/unit/services/test_a1_revival_carve_out.py`, `test_w5_claim_order_wc_wake.py`) are **outside this gate's declared set, not run here**.

## 5. ensure.md at this HEAD (scoped to the change set; `.agents/tester/rules/ensure.md` read, not modified)

| req | tier | verdict | evidence |
|---|---|---|---|
| C1 no regressions in changed packs | Critical | **PASS** | §2 (6 packs, 296/296) + §3 (browser 18/18, 29/29, pinned) + §4 |
| V3 no sync DB calls on the asyncio event loop | Critical | **IMPROVED — residue remains (leader adjudication)** | The `/answer` `compute_answer_set_hash` backstop is now `await asyncio.to_thread(compute, view_id)` (§0b item A); direct sync DB calls in the file go **5 → 4**. Remaining: `_authorize` `get_view`/`verify_token`, `GET /state` `read_state`, `POST /answer` `save_answer`; tool lane unchanged. The pack ensure.md names for this requirement (`concurrency_atomic_unit_test`) has zero `live_view` coverage (previous gate's finding) and was **not re-run** (targeted only). |
| V2 `dev.sh --timeout-graceful-shutdown 10` | Critical | **NOT RE-VERIFIED THIS GATE** | previous gate: PASS (`dev.sh:159`); no worker in this run re-grepped it |
| V1 deadlock/concurrency pack | Critical | **NOT RE-RUN** | outside the targeted change set; previous gate: PASS (quarantine-adjudicated) |
| V4 async-caller await audit | Important | **NOT-IN-CHANGE-SET** | unchanged from the previous gate |
| V5 no dead code from the fix | Nice-to-have | **PASS** | dead `_detail_present` verified dead (1 occurrence = its own definition, 0 references); no new unused symbol observed by the static pass |

ensure.md Improvement Notices: none — no requirement's METHOD contradicted the pack/timeout/scoping rules in this run.

## 6. What was NOT run (stated plainly)

- The whole tree — excluded by instruction. Only the 10 declared files + the harness ran (plus the 3-file scoped pack at the moved tip, §0c).
- The other 17 files of the previous gate's 27-file set (`test_live_views_service.py`, the live_views routers a/b/c, base_url/config/tool, the adjacent-refs leg) — not in this re-test's declared set.
- Any BASE leg / `git archive` repro — no git commands were permitted; the defect closure is HEAD-only here.
- `tests/unit/services/test_a1_revival_carve_out.py` and `test_w5_claim_order_wc_wake.py` (the suites that drive the REAL `_prepare_enqueued_message` revive) — outside the declared set.
- `concurrency_atomic_unit_test`, the Release Gate, e2e cells needing a live `:8079`, `tests/packs/*` scripts, frontend unit tests.
- The 10 suites at `d479d5b81` or `1f16d611`; a browser measurement at `d479d5b81`.
- Dedup-envelope end-to-end (`reason: no_changes_since_last_notify` over the wire) — the harness never issues a second notify POST; pinned at the router unit layer only.
- A second browser run for flakiness — unnecessary: 18/18 on the first pinned run (and 18/18 again at `1f16d611`).

## 7. Process observations (this gate)

1. **The previous gate's argv trap did NOT recur**: 6/6 pytest packs proved their argv with `DRY=1` (inline scalar `FILES=`, runner written with the file-write tool) and ran to completion on the first invocation — zero `rc=3`, zero zero-executed aborts. One **dispatch-template defect** did fire: the runner reached the closure worker with `TMPM=__TMPM__` unsubstituted, which in run mode would have created `__TMPM__/` **inside the worktree**; the `DRY=1` proof showed `--basetemp=__TMPM__/pytest` and the worker corrected it before any run-mode execution. No worktree write occurred. See the companion LESSONS file.
2. **Fleet RAM-budget admission guard** refused several worker calls *before start* (`ram_limit_exceeded` / `budget-reservation-saturated`, `containment: none`, nothing armed) across P1 (4), P3 (3), B1 (2), S1 (2), B2 (2), B3 (2), P7 (1). Every refusal was retried or rerouted through `proc_run`/`read_file`; **no leg was truncated and no measurement depends on a refused call**.
3. `proc_stop` aborted three times with "PID ownership verification failed" (the launcher exec-optimized, so the tracked PID no longer matched the marker). The pre-authorised fallback was used each time: `ss -ltnp` → `/proc/<pid>/cmdline` verified to be exactly the fixture launched by that worker → `kill -TERM <pid>`. **Never kill-by-name; port 8088 never touched.**
4. A concurrent lane edited production + test source and ran pytest in the gated worktree **during the gate** (§0c). The decisive instruments were the mtime buckets, the blob-id comparisons against the commit trees, and — for the browser — materialising a byte-equal tree instead of trusting the live worktree.
5. `rsync --exclude='data'` matched at any depth and silently dropped 7 committed `.agents/shared/planning/video-team/data/*.json` files from the materialised copy; **caught by the 18571-entry verification**, fixed with the anchored `--exclude='/data'`, re-verified.
6. The browser harness's stdout still does **not** carry the parsed notify body (`last_notified_hash` / `message_id` / dedup-`reason` invisible, §3). Extending the emitter would be a test change outside this gate's authorization.

## 8. Open decisions (leader)

1. **Which sha lands?** `0ad1d04e1` is fully gated (§2, §3, §4). `d479d5b81` has only its 3 changed test files gated (103/103, attribution in §0c). `1f16d611` has only a browser measurement. If either of the later commits lands, a pinned gate at that sha is required — the live worktree is not a safe measurement surface while the lane is still polishing.
2. **V3 residue:** accept the remaining 4 direct sync DB calls (`_authorize` ×2 reaching `/state`, `/answer`, `/commit`, `/notify`; `GET /state`; `POST /answer` `save_answer`) plus the tool lane, or commission a follow-up offload.
3. **Terminal-revive pin scope:** accept the seam-level pin (same instance id, exactly once, no spawn — status datum inert) or add a pin that drives the real `_prepare_enqueued_message` with a terminal row and asserts `status → RUNNING`.
4. **Harness output surface:** if end-to-end visibility of `last_notified_hash` / `message_id` / dedup-`reason` is wanted, the emitter must print `notifyClickObserved.body` and the harness must issue a deliberate second notify click.
5. **Repo hygiene (not lane-owned, carried over):** PACKS.md has no rows for the lane's files (ad-hoc packs registered by report); the `test/packs` collection landmine and the `concurrency_atomic_unit_test.sh` `.venv` hardcode remain open.
