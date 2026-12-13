# ENSEMBLE-54 — interactive Q&A write fence (fail-closed) — gate record

**Date:** 2026-12-13
**Commission:** ENSEMBLE-54 follow-on gate set (a)/(b)/(c)/(d)/(e), preliminary + final tips
**Author:** Tester (test leader), evidence read and aggregated by the tester; execution dispatched to worker instances
**Status:** UNCOMMITTED — the giter commits this file. Nothing else in the lane worktree was modified: a read-only `git --no-optional-locks -C <lane> status --porcelain` shows exactly one entry, this file. Lane HEAD is `refs/heads/fix/interactive-qa-write-fence-fail-closed` at `1ce6f455d`.

## Verdict summary

| Gate | What it proves | Preliminary | Final tip `1ce6f455d` |
|---|---|---|---|
| (a) money tests | fence is fail-closed; the tests can go RED | PASS (`b54e7dbcb`), PASS (`c63cdaaea`) | **PASS** |
| (b) harness on pre-fix tree | the harness detects the broken write path | PASS (`56de0a817` RED) | n/a (pre-fix tree unchanged) |
| (c) browser-real harness | write path works in real Chromium; CSP can block | base GREEN (`8990fffde`), fixed GREEN (`c63cdaaea`) | **PASS** |
| (d) six controls | each control has a live carrier; suite green | pytest 264/264 (`c63cdaaea`) | **PASS** (264/264) |
| (e) alias mutant | non-canonical aliases cannot land; full conjunction | PASS (`c63cdaaea`, 166/166) | **PASS** (166/166) |

**Overall: PASS at the final tip `1ce6f455d0975384beb331a366ebe1859c35af28`.** Every result is field-for-field identical to the `c63cdaaea` run. No leg changed between the two tips.

## Trees and provenance

| Tree | Commit | Role |
|---|---|---|
| Main checkout `/home/nea/ensemble-src` | `bf4bfde6e720d889bb5dc00dfe9490ceb5dbafc1` | never read for code, never modified; dirty 86 → 94 during the commission, all from other lanes (`.agents/wanderer/` appeared 2026-12-13T07:30:11Z) |
| As-shipped base | `8990fffde3db0cda96302e9b3ea10e87de84b6c3` | production source for the RED leg / BASE-PROOF |
| Pre-fix (dead arm) | `56de0a817` | gate (b) RED |
| Preliminary fix | `b54e7dbcb` | preliminary gate (a) |
| First frozen tree | `c63cdaaea869a2a4fd5a5d5c8bc56d7a26751986` | first full gate set |
| **Final tip** | **`1ce6f455d0975384beb331a366ebe1859c35af28`** | **re-gate target (the landed tree)** |
| Last commit touching `tests/` | `7c27f89879bbe6816f5c3110261495b6d989646f` | code citation for tests |
| Last commit touching `daemon/` | `1ce6f455d` itself (comment-only) | accurate citation; see delta proof |

Citation note: the tip DOES touch `daemon/tools/view_write.py`, but only with comment lines (5 added, 5 deleted; zero executable lines changed). "Prose-only" is true in substance; the precise statement is: tip = `1ce6f455d`; last commit touching `daemon/` = `1ce6f455d` (comments only); last commit touching `tests/` = `7c27f8987`.

## Final-tip delta `c63cdaaea → 1ce6f455d` — verified independently

Confirmed (each read directly from the diff artifacts):

1. `git diff --stat c63cdaaea 1ce6f455d` = **3 files, +8/−6** — `HANDOFF.md` (+2), `.agents/tidier/notes.md` (+1/−1), `daemon/tools/view_write.py` (+5/−5).
2. Every changed line in `daemon/` is a comment: 5 added lines, 0 non-comment; 5 deleted lines, 0 non-comment. The change rewrites the POLICY (R2) comment block; no executable line moved.
3. `daemon/tools/view_write.py` is **1053 lines at both tips** (910 at base).
4. The executable line at `:778` is byte-identical at both tips and still at line 778.
5. `git diff --stat c63cdaaea 1ce6f455d -- tests/` is **empty**; the three overlaid test files have byte-identical blobs at both tips (`ab243e10…`, `0a29beaf…`, `85cda03c…`).

Claims checked (one confirmed with an earlier tester correction retracted, one unidentifiable, one measured against the wrong reference pair):

- **"lenient `find_view_by_path` still 33 added / 0 deleted vs base" — CONFIRMED; the tester's earlier "+7/−2 does not reproduce" correction is RETRACTED.** `git diff --numstat 8990fffde 1ce6f455d -- daemon/services/live_view_interactive_service.py` = `33	0	daemon/services/live_view_interactive_service.py`; the file's diff is purely additive (one hunk inserting `find_view_by_path_strict` after the lenient method, before `discard_view`). The lenient `find_view_by_path` is byte-identical at `8990fffde`, `c63cdaaea` and the tip: source-segment sha256 `be4314cc6fa89da0299862336741ecbd5dc9b0445ccd0c17b7fb42f05cf9451f` (1791 bytes, lines 123–161 at all three tips), AST-dump sha256 `e2f3a23201faff268b1e01f3e4b2ccdac902f9b0c5a1b380b0d42939391edb50` (3016 bytes). **The serve path is unchanged.** The earlier +7/−2 was a different quantity: a mention-line count of `find_view_by_path` (excluding `_strict`) over the whole `daemon/` tree, spanning two files. Its two deleted lines are in `daemon/tools/view_write.py` — a docstring line and the base fence's own authority call `finder = getattr(service, "find_view_by_path", None)` at base line 234 inside `_lookup_interactive_view_id`. Removing that call is the fix itself, not a change to the serve path.
- **"perimeter still 0 lines"** — no measurable expression named "perimeter" exists in the lane's code or tests; the only hit is prose at `HANDOFF.md:108`. Measurable proxies at both tips: executable lines changed in `daemon/` = 0 added / 0 deleted; print/logger/debug statements in `view_write.py` = 8 at both tips.
- **"43 pre-existing ids byte-identical + 3 new"** — the HANDOFF states the reference pair itself: the fence module was 43 ids on `f7cc9b4a1` (the pre-fold tip) and 46 on `7c27f8987`; that pair was not measured here. Measured against other reference points: 32 new ids vs base `8990fffde`, 27 vs the preliminary `b54e7dbcb`. The 46 headline is exact.

## Gate (a) — pytest money tests

Command form (per leg, each its own invocation under an outer `timeout 300` / inner `timeout 270`, scrubbed env, `-p no:cacheprovider`, `-rfE`):

```
timeout 300 /tmp/iqa54-gate-a/bin/gate_a.sh <red|green|mutation|baseproof> <sha>
```

| Leg | Invocation | Exit | Counts line (`1ce6f455d` run) | Counts line (`c63cdaaea` run) |
|---|---|---|---|---|
| RED (as-shipped source + tip tests) | fence module (46 ids) | 1 | `36 failed, 10 passed, 10 warnings in 53.67s` | `36 failed, 10 passed, 10 warnings in 48.33s` |
| | tool nodes (2 ids) | 1 | `2 failed, 2 warnings in 3.32s` | `2 failed, 2 warnings in 3.44s` |
| | publisher nodes (4 ids) | 0 | `4 passed in 16.37s` | `4 passed in 21.64s` |
| | two money tests (`--tb=long -vv`) | 1 | `2 failed in 3.11s` | `2 failed in 3.07s` |
| GREEN (tip) | fence module | 0 | `46 passed, 22 warnings in 48.16s` | `46 passed, 22 warnings in 60.13s` |
| | tool nodes | 0 | `2 passed, 4 warnings in 3.11s` | `2 passed, 4 warnings in 3.08s` |
| | publisher nodes | 0 | `4 passed in 19.09s` | `4 passed in 26.60s` |
| MUTATION | fence module | 1 | `11 failed, 35 passed, 13 warnings in 44.76s` | `11 failed, 35 passed, 13 warnings in 53.36s` |
| | tool nodes | 1 | `2 failed, 2 warnings in 3.19s` | `2 failed, 2 warnings in 3.21s` |
| | publisher nodes | 0 | `4 passed in 20.14s` | `4 passed in 18.58s` |
| Restored | fence module | 0 | `46 passed, 22 warnings in 49.89s` | `46 passed, 22 warnings in 51.23s` |
| | tool nodes | 0 | `2 passed, 4 warnings in 3.11s` | `2 passed, 4 warnings in 3.04s` |
| | publisher nodes | 0 | `4 passed in 20.80s` | `4 passed in 20.29s` |
| BASE-PROOF | `8990fffde` / tip | 1 / 1 | `1 failed in 0.55s` / `1 failed in 0.55s` | `1 failed in 0.59s` / `1 failed in 0.54s` |

RED-leg composition (identical at both tips): **38 FAILED, 0 ERROR** — 20 in-body `ImportError` (`cannot import name '_FenceAuthorityError'`), 13 `AssertionError` where **the write PROCEEDED**, 2 `AttributeError` (`find_view_by_path_strict` missing), 1 `RuntimeError` (a raising resolver **escapes the tool** at base: no typed refusal at all). All 3 new pins fail on base, each for a distinct reason.

Money-test evidence on base (verbatim; ephemeral fixture passcode redacted):

```
>       assert out.startswith("Error:"), out
E       AssertionError: Public URL: /views/public/reports/plain.html
E         Passcode: <ephemeral fixture passcode — minted>
E         Authenticated URL: /views/reports/plain.html
E         Generation: 1
E         Locked: no
E         Title: Plain page
E         Bytes: 57
E         Overwrote: no
E       assert False
```

The second money test's captured log names the mechanism: `[LiveViews] interactive view lookup failed for (reports, plain.html); treating the path as a non-interactive view` — the lenient lookup swallowed the real database error.

Mutation (one line; target string verified unique; site `daemon/tools/view_write.py:347` at both tips):

```diff
-    strict = getattr(service, "find_view_by_path_strict", None)
+    strict = getattr(service, "find_view_by_path", None)
```

BOTH money tests go RED under the mutation. Of the 3 new pins, only `test_empty_container_typed_arm_message_is_fence_authored` is sensitive to this mutation; the table-read-leg and resolver-guard pins are not (they are base-red but not discriminating for this substitution).

Restore proof: pristine = restored sha256 (`b89a3b54…` at the tip; `4e444e46…` at `c63cdaaea` — differs only because the file's comment bytes differ), `git status --porcelain` empty, `git diff` empty, HEAD unchanged; re-run GREEN with counts identical to the GREEN leg.

BASE-PROOF: `tests/unit/tools/test_module_level_inputs_a.py::test_warm_payloads_are_byte_identical_to_the_base_fixture[create_view_write_tools]` fails **identically** on `8990fffde` and on the tip (`create_view_write_tools/view_write: the OpenAI tool payload moved — the agent-visible schema is NOT byte-identical to the BASE`) ⇒ pre-existing, not lane-caused.

## Gate (b) — pre-fix tree goes RED on the browser harness

`56de0a817` (as-shipped at that time) + trio from `86edafb17`: `QA_EXPECT=pass` exits 1 with `MISMATCH — expected pass, observed fail`; observed shape `fail`; page CSP `sandbox allow-scripts`; deciding evidence: origin `null` → `/state` and `/answer` preflight refused (no ACAO) → "Failed to load state". Real Chromium 148.0.7778.96; trio byte-identical to `86edafb17`.

Caveat carried verbatim: this RED is the **dead-write-path** shape (sandboxed CSP → opaque origin → preflight failure), NOT an open-write-fence shape. The open-fence non-vacuity is gate (a)'s pytest money tests.

## Gate (c) — browser-real harness

| Tip | Mode | Exit | Shape | Notes |
|---|---|---|---|---|
| `8990fffde` (base leg) | (i) pass / (ii) csp-block / (iii) no-token | 0 / 0 / 0 | pass / csp-block / pass | 12/12 pass conditions; tokenRequired 401; negativeControl ran+rejected; foreignOrigin blocked; ordinaryPage `sandbox allow-scripts`; CSP-block shown with 4 console entries |
| `c63cdaaea` | (i)/(ii)/(iii) | 0 / 0 / 0 | pass / csp-block / pass | field-identical to the base leg |
| **`1ce6f455d`** | (i) `QA_EXPECT=pass` | **0** | **pass** | 12/12 passConditions true |
| | (ii) `--omit-connect-self`, `QA_EXPECT=csp-block` | **0** | **csp-block** | page CSP `connect-src 'none'`, `cspOverride=omit-connect-self` |
| | (iii) new fixture, `QA_CONTROL=no-token` | **0** | **pass** | 12/12 passConditions true |

Mode (ii) blocking evidence, read from the stdout file (Chromium's own console, 4 entries):

```
[security]   Connecting to '…/state' violates the following Content Security Policy directive: "connect-src 'none'". The action has been blocked.
[javascript] Fetch API cannot load …/state. Refused to connect because it violates the document's Content Security Policy.
[security]   Connecting to '…/answer' violates the following Content Security Policy directive: "connect-src 'none'". The action has been blocked.
[javascript] Fetch API cannot load …/answer. Refused to connect because it violates the document's Content Security Policy.
```

With `answerLanded=false`, `saveState=error`, `commitDisabled=true`, `saveStateAfter="Failed to save — Failed to fetch"`. The CSP is shown to BLOCK, not only to allow.

Pass-mode leg values (tip): `negativeControl {ran:true, armed:true, status:401, body:{"error":"write_token_invalid"}, unchanged:true, rejected:true}`; `controls.tokenRequired {401, same body, unchanged:true, rejected:true}`; `controls.writeCredential {tokenHeader:true, cookieHeader:false, authorizationHeader:false}`; `controls.foreignOrigin {blocked:true}` (preflight refused from origin `http://127.0.0.1:9900`, no ACAO); `controls.noSelf {cspViolation:true}`; `controls.ordinaryPage {csp:"sandbox allow-scripts", scriptRan:true}`; `cspBlockLeg {shape:"csp-block", answerLanded:false, saveState:"error", commitDisabled:true}`; `saveStates` saved/unsaved; `commitDisabled:false`; page CSP nonce-gated with `connect-src 'self'`; `blockedHits: []`.

Browser identity: `/home/nea/.cache/ms-playwright/chromium-1223/chrome-linux64/chrome`, `Google Chrome for Testing 148.0.7778.96`; CDP `/json/version` → `Chrome/148.0.7778.96`; UA `HeadlessChrome/148.0.0.0`. No `CHROME_BIN` override. Harness trio blobs verified in-tree at both tips.

Comparison `c63cdaaea` vs `1ce6f455d`: field-for-field IDENTICAL on all three modes. Only ephemeral values differ (nonces, view ids, passcodes, timestamps). No finding.

## Gate (d) — the six controls

**pytest suite (8 files), per-file runs (authoritative), `1ce6f455d`:**

| File | Counts | Exit |
|---|---|---|
| `test_live_view_interactive_router.py` | `37 passed in 8.93s` | 0 |
| `test_live_view_interactive_csp.py` | `15 passed in 10.40s` | 0 |
| `test_live_view_interactive_service.py` | `19 passed in 43.04s` | 0 |
| `test_live_view_qa_render.py` | `9 passed in 10.48s` | 0 |
| `test_view_write_interactive_fence.py` | `46 passed, 22 warnings in 43.37s` | 0 |
| `test_live_view_qa_tool.py` | `38 passed in 96.60s (0:01:36)` | 0 |
| `test_view_write_tool.py` | `54 passed, 29 warnings in 35.95s` | 0 |
| `test_live_views_media.py` | `46 passed in 4.46s` | 0 |

**Total 264 passed, 0 failed** at both tips, for the DISCOVERY set. The HANDOFF's "225 passed" is correct for ITS set: the HANDOFF's eight files include `tests/unit/tools/test_live_view_qa_registration.py` (7 nodes) and exclude `tests/unit/routers/test_live_views_media.py` (46 nodes). Collect-only sums confirm both totals (HANDOFF set 46+54+38+7+15+37+9+19 = 225; discovery set 46+54+38+15+37+9+19+46 = 264), and `225 − 7 + 46 = 264`. **Both totals are correct for their own sets; neither is a miscount.** (Careful: the fence module is also 46 ids — the "46" in the formula is `test_live_views_media.py`.)

**The combined eight-file set exceeds the 5-minute pack cap on this host:** at `timeout 270` it exits 124 (at the tip, no summary line at all; at `c63cdaaea`, the summary printed at 260.98 s before the guard fired). At `timeout 600` it exits 0 with `264 passed, 51 warnings in 244.67s (0:04:04)`. Only the per-file runs are certified under 270 s. Recommendation: register this set as two packs of four (the qa-tool file alone takes 96–129 s).

Control carriers (pytest node ids re-located by content; all 20 ids collect at both tips; none moved):

1. **No transport header ⇒ 401 `write_token_invalid`** — `test_live_view_interactive_router.py::test_state_requires_the_write_token` (def 436, assert 439), `::test_state_rejects_a_wrong_write_token` (442/447), `::test_answer_requires_the_write_token` (450/456), `::test_answer_rejects_a_wrong_write_token` (459/466), `::test_commit_requires_the_write_token` (469/472), `::test_notify_requires_the_write_token` (475/478); `test_live_view_interactive_service.py::test_write_token_required` (205/217). Harness: the negative control / `tokenRequired` leg; at the tip the 401 body is `{"error":"write_token_invalid"}` and the answer stays "Option B".
2. **`connect-src` without `'self'` ⇒ browser-blocked save** — `test_live_view_interactive_csp.py::TestInteractivePageCsp::test_interactive_page_carries_a_nonce_csp` (301; `connect-src 'self'` assert 319), `::test_interactive_csp_directive_order_is_exact` (328/337), `::test_declared_external_base_joins_connect_src` (347/359); `test_live_view_qa_render.py::test_real_lane_end_to_end` (325). Harness: the csp-block leg (armed by `--omit-connect-self` / `QA_OMIT_CONNECT_SELF=1` / `?omit_connect_self=1`).
3. **Ordinary published page keeps `sandbox allow-scripts`** — `test_live_view_interactive_csp.py::TestOrdinaryPageUnchanged::test_ordinary_page_keeps_the_root_csp` (403); `test_live_views_media.py::TestHeadMedia::test_public_head_media_csp_matches_public_get` (647; `"sandbox allow-scripts"` 698); fail-closed family (`test_service_missing_keeps_the_ordinary_csp` 425, `test_service_without_the_method_keeps_the_ordinary_csp` 435, `test_raising_lookup_keeps_the_ordinary_csp` 446, `test_miss_keeps_the_ordinary_csp` 458). Harness: `controls.ordinaryPage` — OBSERVATION ONLY (no pass condition).
4. **Foreign origin ⇒ no ACAO / preflight 400** — **no pytest carrier exists** (proof of absence: `pytest --collect-only -k 'origin or cors or preflight or acao or foreign'` over the eight files → `no tests collected (264 deselected)`; greps for ACAO / `access-control-allow-origin` / `preflight` / `OPTIONS` over the eight files → no relevant hits; `foreign` → only `PRAGMA foreign_keys=ON`). Harness ONLY: `controls.foreignOrigin` (pass mode), blocked:true with the preflight-refused evidence quoted above. **Condition:** armed by the fixture's restrictive CORS list (`https://www.ensem.dev`); equivalence to the live `allow_origins` is NOT verified — `daemon/api.py:7644` defaults to `["*"]` when auth is off, so the leg is meaningful only under an auth-on / restrictive-list configuration.
5. **Token required ⇒ 401** — same node set as control 1 (the harness treats 1 and 5 as one observation, `tokenRequired`).
6. **Bearer-token-only** — `test_live_view_qa_render.py::test_token_never_in_url` (270; asserts 280/281), `::test_page_script_behavioural` (290), `::test_real_lane_end_to_end` (325); `test_live_view_interactive_router.py::test_the_write_token_may_ride_the_body` (481). Harness: `controls.writeCredential` — `tokenHeader:true`, `cookieHeader:false`, `authorizationHeader:false` (the page's own fetch carries only `X-View-Write-Token`; no Cookie, no Authorization).

## Gate (e) — alias mutant, full conjunction

In-repo nodes (8 ids: 4 fence alias tests + 4 publisher ids): **`8 passed, 4 warnings`**, exit 0, at both tips.

The full conjunction is **not** proven by any single in-repo node — measured, not assumed:

| Conjunct | Proven by |
|---|---|
| typed canonical-path error (exact wording `path must be canonical` + `non-canonical path`) | publisher nodes (`test_non_canonical_path_refused_before_any_row_or_file`, asserts at file lines 950–955); the fence alias nodes assert only the loose substring `canonical` |
| 0 view rows / 0 question rows | publisher nodes only (asserts 957/958) |
| no file / no directory | publisher nodes (964/965); fence dot-segment and root-dot nodes (584/626) |
| no mint (0 passcode rows) | all five alias nodes + publisher nodes |
| canonical page byte-identical | `test_canonical_alias_double_slash_is_refused` only (566) — vacuous in the publisher test, where the page is asserted not to exist |
| 0 answer / commit rows | **no in-repo node** |
| CSP (nonce, `connect-src 'self'`, no sandbox, no unsafe-inline) | **no node among the eight** (asserted separately in the CSP suite) |

Own probe (tester scratch, never committed; `/tmp/iqa54-gate-e/alias_probe.py`, sha256 `2a60ca66…`), driving the REAL `view_write` tool over a real temp reports root and temp SQLite, both tips:

```
TOTAL ASSERTIONS : 166
PASSED           : 166
FAILED           : 0
PROBE_RESULT     : ALL-PASS
```

Covers, for `qa//page.html`, `qa/./page.html`, `qa/page.html/`, `./page.html`: typed refusal (not an exception), zero view/question/answer/commit/passcode rows, no new file/directory, canonical page byte-identical with the daemon-rendered Q&A template intact, and a real loopback HTTP passcode flow whose CSP carries a nonce, `connect-src 'self'`, no sandbox, no unsafe-inline.

Probe caveat: the probe's banner prints a hard-coded `FROZEN_COMMIT` label (`c63cdaaea…`); the tip was proven from the worktree HEAD file and from `daemon.__file__`, not from that label.

## Daemon-boot / guard state

**No daemon was booted anywhere in this commission.** The browser fixture is an in-process app (real routers + real services), not a daemon boot; the gate (e) probe's uvicorn is loopback-only with `lifespan="off"`; the pytest sets are in-process with temp SQLite. Every pytest / fixture / probe invocation carried `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0` and `ENSEMBLE_RAM_GUARD=0`, plus a per-variable `env -u` scrub of `OPENAI_API_KEY`, `SYSTEM_ENCRYPTION_KEY`, `POSTGRES_DB/USER/PASSWORD/HOST/PORT`. No RAM-pool drain, no restart. Transient RAM-admission refusals were handled by sequential re-issue.

## Scratch paths (Close Gate)

Worktrees (all `/home/nea/ensemble-src-wt-iqa54-*`): `-prefix` (gate b, 3 untracked trio files), `-base` (clean @ 8990fffde), `-discovery` (BASE tree @ 8990fffde + 3 overlaid tip test files), `-fix` (clean @ 1ce6f455d), `-final` (clean @ 1ce6f455d), `-pytest` (clean @ 1ce6f455d, gitignored residue), `-alias` (clean @ 1ce6f455d, gitignored residue).

Evidence dirs: `/tmp/iqa54-gate-a/` (runner, per-sha legs, mutation pristine copies, delta-proof files), `/tmp/iqa54-gate-b/`, `/tmp/iqa54-gate-c-base/`, `/tmp/iqa54-gate-c-final/` (c63cdaaea), `/tmp/iqa54-gate-c-final-1ce6f455d/`, `/tmp/iqa54-gate-e/`, `/tmp/iqa54-discovery/`, `/tmp/iqa54_regate_*.out|.exit` (gate d tip), `/tmp/iqa54_pytest_*.out|.exit` (gate d c63cdaaea), fixture temp workdirs under `/tmp/iqa-fixture-*`.

## Artifacts the tester read directly (not only quoted)

- Gate (a): all 16 `.exit` files per tip, every counts line, `mutation.diff`, pristine/restored sha256, restore status/HEAD, overlay hash proofs, base-proof failure texts, money-test failure sections, the cumulative daemon diff, `item5-deleted.txt`.
- Gate (c): all six `.exit` files (three modes × two tips), JSON line-1 heads (shape + passConditions) for all three tip modes, the mode-(ii) four console entries in full, the fixture banners' `QA_FIXTURE_MODULE` lines.
- Gate (d): the eight per-file counts lines and exit files for the tip (`/tmp/iqa54_regate_*`), the combined 600 s summary + exit 0, the combined 270 s progress-only file + exit 124, and the same set for `c63cdaaea`.
- Gate (e): `pytest_nodes*.out|rc` and `probe*.out|rc` for both tips, the probe header/summary, and every worktree's HEAD read from `.git/worktrees/<name>/HEAD`.

## Not verified (explicit)

1. Live daemon / live install behaviour — never contacted, by fence.
2. PostgreSQL — all DB work was temp SQLite; PG row-level behaviour not exercised.
3. Control 4 against the live `allow_origins` posture (wildcard when auth off) — the harness leg proves blocking only under a restrictive list.
4. Non-loopback / standalone-port lane and its plain-HTTP `Secure`-cookie hazard — loopback only.
5. `QA_CONTROL=off`, `--cors-allow-origin`, non-loopback `--host`, `--keep-workdir`, explicit `--workdir` — not exercised.
6. The combined eight-file pytest set under the 5-minute cap — not certifiable on this host (exit 124); only per-file runs are.
7. `foreignOrigin` in csp-block mode reports `blocked:false` ("no CORS error observed; fetch may have succeeded (UNEXPECTED)") on both trees — judge that fence from pass mode only.
8. Which schema field the pre-existing warm-payload RED names — the assertion truncates its diff; identical on both trees regardless.
9. `test_c2_…` and `test_c3_…` are not discriminating for the lenient-lookup mutation (they are base-red pins on other arms).

## Side effects and dispatcher events

- Two skills were created by workers (neither requested, both unreviewed, both `status: active`): `browser-harness-prefixt-red-gate` (`db1c51df-612e-4f9f-af8f-cea33f979cfb`), `gate-control-three-carrier-map` (`e21f1297-c5e9-46f8-b3d5-aebd3a482caa`). The tester's toolset has no delete/deactivate verb; they are listed here for removal by whoever owns them.
- Two POK writes were made by a worker during gate (e) (unrequested), both in the agents-ensemble project scope, both `source_tier: agent`, neither pinned:
  - supersede `worktree-cwd-shadows-import-daemon`: old `c2f120c1-7388-4e11-913f-cd6475dd0b24` → new `61129887-8e89-4fa2-9226-ce96f50f5361`. The old row's first half ("venv .pth -> worktree root") was measurably false (the shared venv's `.pth` points at `/home/nea/ensemble-src-wt-stage-g8final`) and is correctly gone; but the old row's operating instruction "run python/pytest from the worktree root or /tmp, never /home/nea/ensemble-src" did NOT survive into the new body, which only implies it. Flagged for the curator.
  - addition `views-grant-cookie-secure-loopback-probe` (`6eecf2b0-6446-4d17-b8c9-44b4786e5d96`): the grant cookie is `HttpOnly; Secure; SameSite=Lax; Path=<exact view path>`, so a plain-HTTP cookie jar withholds it; replay the server-issued token as an explicit Cookie header for loopback probes.
- One worker (gate (c), first attempt) wedged: a bash call in flight for ~2 h, far beyond the tool's 1800 s ceiling, with the on-disk state consistent with a fixture launched as a foreground call. The instance was terminated and replaced once. Anomaly filed.
- Earlier anomalies filed from this commission: `proc_stop` aborting on a re-parented fixture PID (leaked listeners attributable to that class), and repeated transient bash RAM-admission refusals (`budget-reservation-saturated` / `ram_limit_exceeded`).
- Main checkout drift during the commission: dirty 86 → 94; the added entries are other lanes' (`.agents/wanderer/` at 07:30:11Z). This commission wrote nothing into the main checkout.
