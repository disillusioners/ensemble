# HANDOFF — passcode-as-URL-param on the public live views (sonic commission, Emperor's request 2026-12-18) — REFRESHED for re-dispatch #1 / v0.32.92

- Integration tip: `8b7a66c7470597c748e90585f620c919feea7f32` on `sonic/passcode-url-param` (the merged tree this HANDOFF documents; this HANDOFF commit rides on top of it)
- Base: `f77f3bec8816a50b232e784646785d8ee6c1f1c1` (`origin/latest` at re-dispatch #1; UNMOVED through the fix — no re-sync needed). Original dispatch base `e8ad743af865df5674327af74207d198bc1d7b62`; `origin/latest` moved once during the first integration (docs-only lane `docs-views-standalone-r2`, `0464ea69e`) and was merged then (`c8b5c3c14`).
- **Release vehicle: v0.32.92** (supersedes the staged-not-promoted v0.32.91 — see `## Supersede / disposal`). NO PROMOTE — stage only; the ceremony lane owns the flip.
- Re-dispatch #1 fix branches (merged `--no-ff`): `sonic/passcode-tools-plain` @ `ec874c5dfa6fac7070f8825551694de071e6b52b` (merge `2ed88c72b`), `sonic/passcode-tools-fixture` @ `a5a075b23a21392db0d13f56bab52008f630910c` (merge `f5b2c03f4`), `sonic/passcode-release` @ `470c72536` (merge `8b7a66c74`).
- First-cycle module branches (all already in `f77f3bec8`): `sonic/passcode-gate` @ `4c9b3d636` → `b69647bd4`; `sonic/passcode-logredact` @ `5f58891bb` → `2e3056a88`; `sonic/passcode-tools-plain` @ `1874ce612` → `b19f7dd08`; `sonic/passcode-tools-fixture` @ `e21b6cadd` → `d76233fec`; `sonic/passcode-release` @ `66955124c` → `0a36c1b17` (first tip); HANDOFF `3a59ee264`; re-sync merge `c8b5c3c14`; refreshed HANDOFF `f77f3bec8` (v0.32.91 stage + tag).

## Supersede / disposal

v0.32.91 was STAGED-NOT-PROMOTED (`releases/v0.32.91`; `current` stayed `releases/v0.32.90`). Re-dispatch #1 (REVIEW: NEEDS-REVISION — one blocking defect in `view_link` plus two record/claim items) produced fix commits post-dating the v0.32.91 stage, so the release is re-cut as **v0.32.92** to keep provenance honest (stage sidecar head == actual HEAD; `git describe --exact-match` holds). House precedent (v0.29.0 / disposed v0.28.17; the v0.30.8 → v0.30.9 record, commit `bf4bfde6e`, `.agents/shared/planning/sonic-team/ari-instance-stop-grant/HANDOFF.md`):
- v0.32.91 staged release dir: **DISPOSED** — sidecars preserved out-of-tree under `/tmp/v03291-sidecars-preserved-<ts>/` (manifest with its embedded `stage_provenance` + the two build sidecars from the stage tree), then the dir removed from `releases/`.
- v0.32.91 LOCAL tag: **DISPOSED**. REMOTE tag `v0.32.91` (annotated `90a6b72c7…`, peeled `f77f3bec8…`): **RETAINED as the immutable audit trail** (never moved).
- v0.32.91 stage tree `/home/nea/ensemble-src-wt-stage-passcode`: G3-protected release-stage tree — NOT closed by this lane; reported as `wt-refuse: path=/home/nea/ensemble-src-wt-stage-passcode guard=G3 reason=release-stage-tree` (its claim row kept, state marked superseded). The ceremony lane / reclaim path owns the close.
- Disposal does not alter the v0.32.92 tagged tree; it is executed in this ceremony AFTER the v0.32.92 stage succeeds. The staged v0.32.92 facts (tag, binary/provenance sidecars) ride the sonic-developer's leader report.

## Files touched across modules

**module `passcode-gate` (first cycle, slot 1)** — `daemon/routers/live_views.py` (EDIT, the SHARED router: 0 lines in `daemon/api.py` / `daemon/standalone_public_app.py`); `tests/unit/routers/test_live_views_passcode_param.py` (NEW, 44 nodes); `tests/e2e/passcode_url_param_probe.py` (NEW, 6-leg fenced probe).
**module `passcode-logredact` (first cycle, slot 2)** — `daemon/services/passcode_log_redaction.py` (NEW); `daemon/logging_setup.py` (EDIT, handler-level wiring on both processes); `tests/unit/test_passcode_log_redaction.py` (NEW, 35 nodes).
**module `passcode-tools-plain` (first cycle slot 3 + re-dispatch fix)** — `daemon/tools/live_views.py` (EDIT), `daemon/tools/live_view_qa.py` (EDIT), `tests/unit/tools/test_live_views_tool.py` (EDIT, +1 unlocked-mint test).
**module `passcode-tools-fixture` (first cycle slot 4 + re-dispatch fix)** — `daemon/tools/view_write.py` (EDIT), `daemon/tools/board_link.py` (EDIT), `tests/unit/tools/test_view_write_tool.py` (EDIT), `tests/unit/tools/test_board_link_tool.py` (EDIT), `tests/unit/tools/fixtures/module_level_inputs_a_base.json` (EDIT, documented re-baseline).
**module `passcode-release` (first cycle slot 5 + re-dispatch re-cut)** — `daemon/__init__.py`, `pyproject.toml`, `uv.lock`, `tests/test_api.py`, `CHANGELOG.md` (0.32.92 + the new section).

## What changed

The feature (unchanged from the first staging): a `?passcode=XXXX` query param on any passcode-gated public view (view_write reports, view_qa_publish Q&A pages, view_link roots, the public board) is verified by the SAME gate verify as the form POST (same row, generation and lockout counters — per-IP bucket → locked short-circuit → constant-time compare → grant mint / atomic strike) and, on success, sets the grant cookie (`view_grant`; `Path` = the exact queryless view path; `HttpOnly; Secure; SameSite=Lax; Max-Age=86400`) and 303-redirects to the SAME URL WITHOUT ANY QUERY STRING. Wrong param → gate form + the same wrong-attempt counter (10-strike lockout; locked row stays locked). Missing/empty param → the gate form as today, no strike. `_request_public_url_path` always strips `passcode` (percent-decoded, case-insensitive) from any echo path; other params stay verbatim. A stdlib `logging.Filter` on the installed handlers of both processes scrubs `passcode=<value>` and `passcode%3D<value>`. `view_write` / `view_qa_publish` / `view_link` / `board_link` return their `Public URL:` line WITH `?passcode=<code>` appended (first separator `?`); `Passcode:` line and the always-passcode contract unchanged; `Authenticated URL:` without the param; all four descriptions updated.

**Re-dispatch #1 fixes:**
1. **`view_link` return block (BLOCKING, fixed).** In `daemon/tools/live_views.py` the `_sep` / `public_url_with_passcode` / `return (...)` block was indented INTO `if result.locked_status:` — on a normal mint (`locked_status=False`) the closure fell off the end and returned `None`; the `Public URL: …?passcode=` line existed only in the locked state. Now dedented to function-body level: the return is UNCONDITIONAL and only `hint` stays behind the `if`. `view_qa_publish` was correctly placed and is untouched. New test `TestUnlockedMintPasscodeParam` in `tests/unit/tools/test_live_views_tool.py` stubs a REAL `locked_status=False` result (the fixture's `MagicMock()` had made `locked_status` truthy, hiding the bug) and asserts a string return, `Public URL: <url>?passcode=<code>`, `Passcode:` present, `Authenticated URL:` without the param (proven to fail against the buggy indentation).
2. **Fixture re-baseline record (BLOCKING, fixed).** `tests/unit/tools/fixtures/module_level_inputs_a_base.json` `meta.rebaseline_2026_12_19.changed_leaves` listed 2 leaves but the base→tip fixture diff changes **3** payload leaves: the third is `factories.create_view_write_tools[0][1].function.parameters.properties.path.description` (the "…The path must be CANONICAL…" clause) — STALE at base (`e8ad743af`: `daemon/tools/view_write.py` already carried the CANONICAL clause; the base fixture did not), caught up by the warm regeneration. Now listed in `changed_leaves` with a `stale_catch_up` block; `meta.base_commit` ("670b4e6ba"), the roster and every other payload untouched; own leaf-diff re-check equals the recorded set exactly (3).
3. **Record-claim correction (non-blocking).** The auth middleware's `[AuthAudit] event=request_denied_302 … return_to=%s` line (`daemon/middleware/auth.py`) logs the SANITIZED `return_to` **RAW** (truncated via `_audit_truncate`), NOT URL-quoted — `_quote` feeds only the `Location` header. So the logged form is `?passcode=…` (`=`), not `passcode%3D`. The redaction still holds: the filter scrubs the `=` form and, as defense-in-depth, the `%3D` form.

## What is UNTESTED

- **No real-browser run.** `Secure`-cookie storage on a loopback origin is emulated by header-level assertions + re-seeding the jar (probe curl `-H "Cookie: …"`, unit `client.cookies.set(...)`); browser storage/`SameSite` behaviour is not exercised by a real browser.
- **The qa-app ASSET-EXEMPTION path with a `passcode` param is unpinned** (an exempt asset root returns BEFORE gate #3, so the param is neither consumed nor counted — follows the brief's placement rule; no test).
- **`view_qa_publish` param append has no NEW pin** (`view_link` gained one this cycle; `view_write`/`board_link` already had pins; `view_qa_publish` relies on existing substring assertions).
- **The v0.32.92 stage/provenance facts are recorded in the leader report**, not here — this HANDOFF commits before the push/tag/stage (same posture as the v0.30.9 precedent). The real-boot evidence below is from the fixed merged tree before tagging.
- **The main-process real boot ran on a PRE-SEEDED migration ledger** (162 rows; schema from `SQLModel.metadata.create_all`) because the migration corpus is Postgres-flavored and cannot bootstrap SQLite; the sidecar never creates tables by design (`create_tables=False`). Gate behaviour does not depend on schema provenance.
- **The `[AuthAudit] return_to` redaction is covered shape-level only** (the exact format string through the filter), not end-to-end through a live auth bounce (fence: never import `daemon.api` in-process).
- **Filter ordering alongside the KMS filter** on the same handler is not stress-tested.
- **Full repo suite not run.** The 19-file gate on the fixed tip was run in FOUR CHUNKS (fleet RAM budget was saturated at the time: two admission refusals + one tiny-ceiling kill observed before chunks fit): 25 + 447 + 326 + 221 = **1019 passed, 0 failed**. In the one-session runs before the fix the same 19 files gave 1018 total with the single order-dependent red `test_import_graph_does_not_reach_daemon_api_or_daemon_manager` (absolute `sys.modules` asserts; passes alone 1/1 and with its file 57/57, and passed in the chunked order).
- **Fix-turn scope checks**: the re-dispatch coders ran only their own suites (+ `test_live_views_base_url.py` for tools-plain, `test_module_level_inputs_a.py` for tools-fixture, `test_health_check` for release); the merged-tree chunk runs above re-covered all 19 files together.

## Known risks

- **Accepted reviewer rulings (re-dispatch #1) — NOT to be re-litigated:** no CSRF same-host Origin/Referer on the param lane (GET navigation; the secret is the authorization; per-IP bucket + 10-strike lock are the same controls); the param 303 drops ALL query params incl. `raw=1` (commission-mandated "WITHOUT the query string"); the `?PASSCODE=` case asymmetry (not consumed/counted, still stripped from echoes); the POST lane's Location strips `?passcode=` (mandated redaction; `raw=1` round-trip pinned); the rate-limiter token per param entry (mirrors POST; 429 touches no strike).
- **Deliberate deviation documented in code** — the CSRF absence above; reviewer ruled ACCEPTABLE.
- **Import-chain cost:** `import daemon.logging_setup` now initializes `daemon.services`' package chain (~3.5 s cold); non-additive on real boot paths; not a cycle (subprocess pin).
- **Over-redaction in rare shapes** (e.g. `x-passcode=`, a `[TRUNCATED]` marker riding after a value) — fails safe, never leaks.
- **Pre-existing reds (base-state, not net-new):** 66 in `tests/unit/routers/`, 11 in `tests/test_api.py`, 2 doc-gate tests, 1 persona-neutrality test (lore-token counts unchanged by the CHANGELOG edits).
- **`uv.lock` one-line version edit only** (no `uv sync` in the shared venv — the editable `.pth` points at another worktree); `uv lock --check --offline` rc=0.
- **Order-dependent `test_import_graph_does_not_reach_daemon_api_or_daemon_manager`** fails in large combined sessions (absolute `sys.modules` asserts) — pre-existing, documented so the tester attributes it correctly.
- **Slot:** v0.32.92 verified FREE on origin at cut time; a concurrent cut would force the next slot.

## How to verify

From the fixed tree (`WT=/home/nea/ensemble-src-wt-passcode-url-param`; `PYTHONPATH` pinned because the shared `.venv`'s editable `.pth` points at another worktree):

```
cd $WT
PYTHONPATH=$WT .venv/bin/python -c "import daemon; print(daemon.__file__); print(daemon.__version__)"
  -> /home/nea/ensemble-src-wt-passcode-url-param/daemon/__init__.py ; 0.32.92

# 19-file gate, four chunks (observed on tip 8b7a66c74):
#   chunk 0: tests/unit/tools/test_live_views_tool.py                              -> 25 passed
#   chunk A: 7 router files (passcode_param, public_lane, board, session_bypass,
#            router, loopback_https_exempt, spa_shell)                             -> 447 passed (68.5 s)
#   chunk B: test_passcode_log_redaction, test_log_hygiene, test_view_passcode_service,
#            test_live_views_base_url, test_standalone_public_role, test_standalone_mode_fence
#                                                                                    -> 326 passed (60.7 s)
#   chunk C: test_live_view_qa_tool, test_view_write_tool, test_board_link_tool,
#            test_view_write_interactive_fence, test_module_level_inputs_a          -> 221 passed (194.8 s)
#   TOTAL 1019 passed, 0 failed;  RC=0 each chunk

# committed fenced probe (real routers + services, temp SQLite, fresh Fernet key, free port):
PYTHONPATH=$WT .venv/bin/python tests/e2e/passcode_url_param_probe.py
  -> PROBE RESULT: PASS (all 6 legs: 303+Set-Cookie+queryless Location; 200 content; wrong -> 200 gate form + strike=1;
     missing -> 200 gate form no strike; locked -> 200 locked page no increment; passcode absent from captured logs)

# release pins:
PYTHONPATH=$WT .venv/bin/python -m pytest tests/test_api.py::test_health_check -q -p no:randomly
  -> 1 passed (version 0.32.92)
```

Fenced real-boot evidence (recorded on the first staging tree `f77f3bec8`, before the fix; `daemon/routers/live_views.py` is byte-identical between `f77f3bec8` and the fixed tip — re-dispatch #1 touched only `daemon/tools/live_views.py`, the fixture JSON and the version files): sidecar real `python -m daemon` (role=public-surface) 303→200 content→200 gate form (wrong)→200 gate form (missing), `/views/livez` 200, passcode in logs 0; main real `python -m daemon` same chain + `/livez` 200, passcode in logs 0 (pre-seeded ledger). Fences: free ports, temp data dir, fresh Fernet key, per-variable PG env scrub, boot pins; the live soak port was never touched.

## Bash-raises used

none — every bash call ran under the default 600 s cap (longest blocking call 194.8 s, chunk C). The fleet RAM budget refused two admissions and killed one tiny-ceiling run during this cycle (observed; retried in chunks). The v0.32.92 builds (PyInstaller + frontend) run under the same 600 s cap; their facts ride the leader report.

## Complexity self-assessment

**medium.** The fix cycle was three surgical changes (a 12-line dedent + one test; one fixture record field; one HANDOFF claim) plus the release re-cut and the supersede/disposal. No schema change, no new subsystem, no auth-design change. Same three weight drivers as the first cycle: (a) the gate's exact-primitive reuse; (b) the echo/log hygiene fence; (c) the mandatory fixture record. No handover was raised.
