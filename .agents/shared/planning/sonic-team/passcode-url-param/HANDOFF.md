# HANDOFF — passcode-as-URL-param on the public live views (sonic commission, Emperor's request 2026-12-18)

- Integration tip: `c8b5c3c14fbf0ffe402667220f2c6400b37a1a50` on `sonic/passcode-url-param` (the merged tree this HANDOFF documents; this HANDOFF commit rides on top of it)
- Base: `e8ad743af865df5674327af74207d198bc1d7b62` (`origin/latest` at dispatch). **`origin/latest` MOVED during integration** — the docs-only lane `docs-views-standalone-r2` landed (`0464ea69e`, 4 markdown files, ZERO overlap with this commission's 18 files). Merged per the finalize rule (`git merge --no-ff origin/latest`) and the gates were RE-RUN on the re-synced tip.
- Release slot: **v0.32.91** (verified FREE on `origin` at cut time; highest existing was v0.32.90)
- Merge order executed (each `--no-ff`): `passcode-gate` → `passcode-logredact` → `passcode-tools-plain` → `passcode-tools-fixture` → `passcode-release`. All five module file sets were disjoint (18 files total, zero overlap, zero conflicts).

## Files touched across modules

**module `passcode-gate` (merge slot 1, foundational)**
- `daemon/routers/live_views.py` — EDIT. The SHARED public gate router. It is mounted by BOTH the main app and the standalone public surface, so the param handling landed ONCE and both processes inherit it — `daemon/api.py` and `daemon/standalone_public_app.py` needed **zero lines** (inside the "at most one line each" budget, and no overlap with bug lane 95c35f56's files).
- `tests/unit/routers/test_live_views_passcode_param.py` — NEW, 44 nodes.
- `tests/e2e/passcode_url_param_probe.py` — NEW, fenced real-app probe (6 legs).

**module `passcode-logredact` (merge slot 2)**
- `daemon/services/passcode_log_redaction.py` — NEW. stdlib-only `logging.Filter` scrubbing `passcode=<value>` and the percent-encoded `passcode%3D<value>` form (case-insensitive; `&`/`?`/`%3F` prefixes); value → `[REDACTED]`, name kept; never raises; bytes/args/exc_info safe.
- `daemon/logging_setup.py` — EDIT. ONE wiring point: the filter is attached to the HANDLERS `install_root_logging()` installs (stderr + rotating file), never to a logger (a logger-level filter does not see records propagated from child loggers). Both processes pass through `_serve_with_bind_retry` → `install_root_logging()`, so this single point covers main + sidecar.
- `tests/unit/test_passcode_log_redaction.py` — NEW, 35 nodes.

**module `passcode-tools-plain` (merge slot 3)**
- `daemon/tools/live_views.py` — EDIT (`view_link` envelope + description).
- `daemon/tools/live_view_qa.py` — EDIT (`view_qa_publish` envelope + description).

**module `passcode-tools-fixture` (merge slot 4)**
- `daemon/tools/view_write.py` — EDIT (envelope + description, docstring AND `_full_doc_` channel).
- `daemon/tools/board_link.py` — EDIT (envelope + description, both channels).
- `tests/unit/tools/test_view_write_tool.py` — EDIT (new param pins).
- `tests/unit/tools/test_board_link_tool.py` — EDIT (the exact-equality line assertion now expects the param).
- `tests/unit/tools/fixtures/module_level_inputs_a_base.json` — EDIT. Deliberate, documented re-baseline: new `meta.rebaseline_2026_12_19` block, exactly the two `function.description` leaves regenerated from a warm (second) build; `meta.base_commit` and the tool roster untouched; every other factory asserted byte-identical.

**module `passcode-release` (merge slot 5, last so the bump sits at the tip)**
- `daemon/__init__.py`, `pyproject.toml`, `uv.lock`, `tests/test_api.py`, `CHANGELOG.md` — version `0.32.90` → `0.32.91` in exactly the five places the mirror commit `e8ad743af` touched; CHANGELOG entry added at the top in the file's own style.

## What changed

A passcode-gated public live view can now be unlocked by a `?passcode=XXXX` query parameter instead of the gate form, on every passcode-gated public view: `view_write` reports, `view_qa_publish` Q&A pages, `view_link` roots, and the public board (`/views/public/board/index.html`).

- **Same gate verify, not a second one.** The param lane runs in `_public_resolve` AND `_board_gate` (the shared router), placed AFTER the passcode-row lookup and BEFORE the grant-cookie check and the R1 session bypass, so the one-time link is always consumed and the address bar always cleaned. It reuses the POST lane's exact primitives: per-IP `VerifyRateLimiter` bucket → locked short-circuit → `ViewPasscodeService.verify(row, presented)` → `_grant_success_response` / `record_failure`.
- **Success** = the EXISTING single-homed `_grant_success_response` mints the grant cookie (`view_grant`; `Path` = the exact queryless view path; `HttpOnly; Secure; SameSite=Lax; Max-Age=86400`) and 303-redirects to the SAME URL WITHOUT ANY QUERY STRING. `_grant_success_response` gained a keyword-only `location: str | None = None` (default None ⇒ the POST lane and the session-bypass lane stay byte-identical).
- **Wrong param** = the gate form as today (failure page) AND the wrong-attempt counter increments EXACTLY as a wrong POST does (same `record_failure`, 10-strike ceiling, same `deny` audit row, same counter-snapshot-only log line). **Missing/empty param** = unchanged flow, NO strike. **Locked row** = locked page, NO compare, NO increment (a locked row stays locked; `refresh=True` remains the only recovery).
- **Never echo the passcode.** `_request_public_url_path` now ALWAYS drops the `passcode` param (percent-decoded, case-insensitive name match) from the query it feeds to the interstitial/failure form action AND the POST 303 Location; every other param (`raw=1`, utm, …) stays verbatim. The param-lane redirect target is fully queryless.
- **Never log the passcode.** New redaction filter on the installed handlers of BOTH processes. Measured beforehand: both uvicorn boot configs pass `access_log=False`, `uvicorn.access` is pinned to WARNING, the main's only custom access logger (`SelectiveAccessLogMiddleware`) logs `scope["path"]` (query-excluded), and the standalone registers no access-log middleware — so nothing logged a query string today. The one real vector was the auth middleware's `[AuthAudit] request_denied_302 … return_to=%s` line (URL-quoted, hence the `%3D` form the filter also scrubs).
- **Tools share a ready link.** `view_write`, `view_qa_publish`, `view_link`, `board_link` append `?passcode=<6-char code>` to the `Public URL:` line (first separator `?`; defensive `&` if a URL ever already carried a query — none does today). The separate `Passcode:` line and the always-passcode contract are unchanged; `Authenticated URL:` still carries no param. All four descriptions now say the URL is shared AS RETURNED (a link without the param still shows the gate).

## What is UNTESTED

- **No real-browser run.** `Secure`-cookie storage on a loopback origin is emulated by re-seeding the cookie jar (curl `-H "Cookie: …"` in the probes; `client.cookies.set(...)` in the unit suite) — the same posture as the existing live-views suites. Browser storage/`SameSite` behaviour is not exercised by a real browser.
- **The qa-app ASSET-EXEMPTION path with a `passcode` param is unpinned.** An exempt asset root returns BEFORE gate #3, so a param on an exempt asset URL is neither consumed nor counted. That follows the brief's placement rule but has no test.
- **`view_link` / `view_qa_publish` param append has no NEW pin.** The `passcode-tools-plain` module made no test edits; the existing suites assert only the substring prefix, which stays green whether or not the param is appended. (`view_write` / `board_link` DO have new pins.)
- **The main-process real boot ran on a PRE-SEEDED migration ledger.** A fresh SQLite main boot cannot bootstrap: the migration corpus is Postgres-flavored (`ALTER TABLE … DROP CONSTRAINT IF EXISTS` fails on SQLite), and the sidecar never creates tables by design (`create_tables=False`, "the MAIN owns the schema"). Both fenced boots therefore ran against a schema created by `SQLModel.metadata.create_all` plus a ledger pre-marked applied (162 rows). The gate behaviour under test does not depend on the schema provenance, but the boots are not "fresh install" boots.
- **The `[AuthAudit] return_to` redaction is covered shape-level only** (the exact format string through the filter), not end-to-end through a live auth bounce — the fence forbids importing `daemon.api` in-process.
- **Filter ordering alongside the KMS filter** on the same handler is not stress-tested (both attach; semantics independent).
- **The full repo suite was not run** — only the live-views surface, the log cluster, the tool suites and the release pins (~1017 nodes in the merged-tree run).
- **Order-dependent red, pre-existing:** `tests/unit/test_standalone_public_role.py::test_import_graph_does_not_reach_daemon_api_or_daemon_manager` fails in a large combined session (its final asserts are ABSOLUTE `sys.modules` checks) and passes alone (1 node) and with its whole file (57 nodes). Not caused by this commission; documented so the tester attributes it correctly.

## Known risks

- **DELIBERATE DEVIATION — no CSRF same-host Origin/Referer check on the param lane.** The POST lane's `_same_host_origin_check` would refuse every legitimately externally-followed one-time link (a chat link opens from a foreign origin). The secret IS the authorization; the durable 10-strike lock is the brute-force control. Documented in code. **The reviewer should rule on this explicitly.**
- **The param lane consumes a rate-limiter token on EVERY entry attempt** (mirrors the POST entry lane). A single link clicked more than ~5×/min from one IP gets the 429 page; the 429 consumes neither a strike nor a row-strike.
- **The param-lane 303 drops ALL query params** (including `raw=1`), per the commission's explicit "SAME URL WITHOUT the query string". The POST lane still round-trips its query verbatim (the `?raw=1` pin stays green).
- **Case asymmetry:** the param is READ case-sensitively (exact `passcode`) but DROPPED case-insensitively — `?PASSCODE=` is neither consumed nor counted, but IS stripped from echoes. Defense in depth, slightly surprising.
- **POST-lane Location change:** if a POST URL itself carries `?passcode=`, the 303 Location now strips it (the mandated redaction). `?raw=1`/utm behaviour is unchanged.
- **Import-chain cost:** `import daemon.logging_setup` now initializes `daemon.services`' package chain (~3.5 s cold). Non-additive on real boot paths (both entry points load it anyway); not a cycle, and a subprocess pin trips loudly if the chain ever grows that edge.
- **Over-redaction in rare shapes** (e.g. `x-passcode=`, or a `[TRUNCATED]` marker riding directly after a passcode value) — fails safe, never leaks.
- **Pre-existing reds to attribute, not fix:** 66 in `tests/unit/routers/` (baseline-proven identical at base by the gate module), 11 in `tests/test_api.py` (proven by reverting the version string), 2 doc-gate tests (`test_phase8_docs_gate.py`, `test_persona_neutrality.py`), plus the 1 order-dependent import-graph node above.

## How to verify

All commands from the merged task worktree (`PYTHONPATH` pinned because the shared `.venv`'s `_editable_impl_ensemble.pth` points at ANOTHER worktree):

```
WT=/home/nea/ensemble-src-wt-passcode-url-param
cd $WT
PYTHONPATH=$WT .venv/bin/python -c "import daemon; print(daemon.__file__)"
  -> /home/nea/ensemble-src-wt-passcode-url-param/daemon/__init__.py   (assert BEFORE trusting any run)

# 1. the new gate suite + the existing live-views surface (the commission's unit tests)
PYTHONPATH=$WT .venv/bin/python -m pytest \
  tests/unit/routers/test_live_views_passcode_param.py \
  tests/unit/routers/test_live_views_public_lane.py \
  tests/unit/routers/test_live_views_board.py \
  tests/unit/routers/test_live_views_session_bypass.py \
  tests/unit/routers/test_live_views_router.py \
  tests/unit/routers/test_live_views_loopback_https_exempt.py \
  tests/unit/routers/test_live_views_spa_shell.py \
  tests/unit/test_passcode_log_redaction.py tests/unit/test_log_hygiene.py \
  tests/unit/tools/test_live_views_tool.py tests/unit/tools/test_live_view_qa_tool.py \
  tests/unit/tools/test_view_write_tool.py tests/unit/tools/test_board_link_tool.py \
  tests/unit/tools/test_view_write_interactive_fence.py \
  tests/unit/tools/test_module_level_inputs_a.py \
  tests/unit/services/test_view_passcode_service.py \
  tests/unit/services/test_live_views_base_url.py \
  tests/unit/test_standalone_public_role.py tests/unit/test_standalone_mode_fence.py \
  -q -p no:randomly --timeout=180
  -> observed on the merged tip 0a36c1b17: 1017 passed, 1 failed in 364.24s
  -> RE-RUN on the re-synced tip c8b5c3c14 (after merging the moved origin/latest): 1017 passed, 1 failed in 357.22s
     (identical single node; the probe also re-ran PASS on that tip)
     (the 1 = the order-dependent import-graph node; it passes alone 1/1 and with its file 57/57)

# 2. the committed fenced probe (real routers + real services, temp SQLite, fresh Fernet key, free port)
PYTHONPATH=$WT .venv/bin/python tests/e2e/passcode_url_param_probe.py
  -> observed: PROBE RESULT: PASS — all 6 legs:
     leg1 GET ?passcode=<good>  -> 303 + Set-Cookie view_grant + Location '/views/public/reports/probe.html'
     leg2 GET clean URL + cookie -> 200 with the content
     leg3 GET ?passcode=<wrong> -> 200 gate form, failed_attempts=1
     leg4 GET without param     -> 200 gate form, no strike
     leg5 GET locked row        -> 200 locked page, no increment
     leg6 passcode absent from the captured log output
     non-vacuity: disabling the param-lane call reds 18/44; disabling the redaction reds 4/44

# 3. fenced REAL BOOT of the SIDECAR (python -m daemon, public-surface role, free port; the :9797 substitution)
#    env: ENSEMBLE_LIVE_VIEWS_STANDALONE_ROLE=public-surface _BIND_HOST=127.0.0.1 _BIND_PORT=<free>
#         ENSEMBLE_LIVE_VIEWS_EXTERNAL_BASE_URL=http://127.0.0.1:<free> ENSEMBLE_DATA_DIR=<tmp>/data
#         DAEMON_LOG_DIR=<tmp>/logs SYSTEM_ENCRYPTION_KEY=<fresh Fernet key>
#         ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 ENSEMBLE_RAM_GUARD=0 ENSEMBLE_SELF_ENV=dev
#         per-variable POSTGRES_*/DATABASE_URL/PG* unset (never the `env -u POSTGRES_*` glob)
#    observed on the merged tip: [STARTUP-MANIFEST] role=public-surface … version=0.32.91; Uvicorn running
curl -sS -o /dev/null -D h1.txt -w "%{http_code}\n" -G --data-urlencode "passcode@$TMP/passcode.txt" \
  http://127.0.0.1:<port>/views/public/reports/probe.html
  -> observed: 303 | location: /views/public/reports/probe.html
     set-cookie: view_grant=…; Path=/views/public/reports/probe.html; HttpOnly; Secure; SameSite=Lax; Max-Age=86400
curl -sS -o body2.html -w "%{http_code}\n" -H "Cookie: view_grant=<token>" http://127.0.0.1:<port>/views/public/reports/probe.html
  -> observed: 200, content marker present
curl -sS -o body3.html -w "%{http_code}\n" "http://127.0.0.1:<port>/views/public/reports/probe.html?passcode=ZZZZZZ"
  -> observed: 200, one <form> (gate form)
curl -sS -o body4.html -w "%{http_code}\n" "http://127.0.0.1:<port>/views/public/reports/probe.html"
  -> observed: 200, one <form> (gate form)
curl -sS -w "%{http_code}\n" http://127.0.0.1:<port>/views/livez
  -> observed: 200 {"status":"ok","role":"public-surface","enabled":true,"stale":false,"serving":true,"main_reachable":false}
grep -c -F "$(cat $TMP/passcode.txt)" $TMP/logs/*.log
  -> observed: 0   (the passcode never reaches the log)

# 4. fenced REAL BOOT of the MAIN process (python -m daemon, free port; the :9797 substitution)
#    same fences; plus a pre-seeded schema (SQLModel create_all) and a ledger pre-marked applied
#    (162 rows) because the migration corpus is Postgres-flavored and cannot run on SQLite.
#    observed on the merged tip: /livez 200, /views/livez 200, GET /views/livez 200 in the access log
#    chain observed: 303 (queryless Location + Set-Cookie) -> 200 content -> 200 gate form (wrong) -> 200 gate form (missing)
#    passcode occurrences in $TMP/logs/*.log: 0

# 5. the release pins
PYTHONPATH=$WT .venv/bin/python -m pytest tests/test_api.py::test_health_check -q
  -> observed: 1 passed (the endpoint serves version 0.32.91)
```

## Bash-raises used

none — every bash call ran under the default 600 s cap (longest blocking call ~365 s: the merged-tree pytest run). All long work (the pytest run, the two fenced daemon boots) ran under `proc`, never as a blocking wait.

## Complexity self-assessment

**medium.** The change is surgical and additive inside a security-critical but well-understood gate, with no schema change, no new subsystem and no auth-design change beyond the param. The weight came from three places: (a) the gate itself — the param lane must reuse the POST lane's exact primitives (rate bucket, locked short-circuit, constant-time compare, atomic strike) rather than invent a second verify; (b) the hygiene fence — stripping `passcode` from every echo path (form action + both 303 Locations) and from both processes' logs; (c) one deliberate byte-identity fixture re-baseline (`module_level_inputs_a_base.json`) forced by the mandated tool-description updates. No handover was raised.
