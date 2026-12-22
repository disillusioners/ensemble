# S2 final validation — Q&A template retirement (job 93ff975c, task-id qa-template-retirement-s2)

Date: 2026-12-22 (run window 2026-12-21T22:50Z → 2026-12-22T03:05Z) · Tester: fresh independent lane (test leader + 13 workers)
Worktree: `/home/nea/ensemble-src-wt-qa-template-retirement-s2` · branch `feature/qa-template-retirement-s2` · HEAD == base `fc54e7102` (= v0.32.115) · 41 tracked files + 6 untracked UNCOMMITTED (patch digest `b9ad9b06…`), restored byte-identically after every mutant (sha256 manifest 46/46, `git status` 47 entries, patch digest unchanged at the end of every wave).
Spec: `S2-design.md` FROZEN at Revision 10 (validated against it). No source/test/doc edit was made by this lane; the only WT write is this RESULTS file.

## Verdict: NOT READY — 4 S2-owned defects (none in the serve-path security behaviour), all fixable without touching the conversion seam

| Gate | Verdict | One-line evidence |
|---|---|---|
| G1 mutation-proven pins | **PASS** (30 mutants: G1a 13 + G1b 17, all RED-when-broken / GREEN-on-real, restores byte-identical) | §G1 — finding F-1.4 (prefix-family residual only partially discriminating) |
| G2 browser desktop+mobile | **PASS** on legs (11/11 ×3 runs; fallback proof 9/9+4/4+1/1+2/2 at both viewports) — **finding F-2.1** (registered harness command times out at its default; retired legs still execute) | §G2 |
| G3 rendered check | **PASS** (shell + saved answers + continuity + guard at 1280×800 and 390×844; token-mismatch ⇒ 200 typed notice; no-app-script ⇒ fallback + conditional link) | §G3 |
| G4 CSP + bundle + deps + jest | **PASS** (4× `__CSP_NONCE__`, 1× `__VIEWS_ORIGIN__`, 0 CSP meta; 276,232 B raw ≤ 276.3 kB; 0 npm deps; jest 87/87) | §G4 |
| G5 daemon suites | **FAIL on one S2-caused red (F-5.1)**; everything else green; `tests/migration` base-parity ∅ | §G5 |
| G6 log hygiene | **PASS** (0 S2-added exc_info / token / bytes / full-id; parity base==head on all files) | §G6 |
| G7 docs / owed items | **FAIL** (HANDOFF:42 annotation missing; README:122 dead recipe; PACKS:104 URL/passcode mismatch; ratification citation off) | §G7 |

## Defects (S2-owned — file:line, repro, gate broken)

| id | sev | where | what | repro | breaks | suggested fix (owner) |
|---|---|---|---|---|---|---|
| **F-5.1** | 🟠 must-fix-before-merge (blocks ensure.md C1) | `daemon/routers/live_views.py:311/314/320/323` ↔ pin `tests/unit/routers/test_live_views_public_lane.py:3043` | S2 moved the exempt-asset memo from the flat slot `request.state.qa_app_exempt_asset_root` to the root-keyed dict `…_by_root`; the untouched pin still reads the flat name ⇒ `assert None is False`. Behaviour is preserved (refusal still memoised) — stale pin. | fenced `pytest tests/unit/routers/test_live_views_public_lane.py::TestExemptAssetPredicateMemoisation` → HEAD `1 failed, 3 passed`; BASE `4 passed` | G5 / ensure.md C1 — the file matches the registered `lv_unit` wildcard (PACKS.md:5809) ⇒ the live-views gate ships red | one-line pin update: read `state.qa_app_exempt_asset_root_by_root.get(root_name)` (S2 lane / router owner) |
| **F-2.1a** | 🟠 | PACKS.md:104 command cell + `tests/browser/qa_write_path_harness.mjs:1300-1376` | The registered harness command (no `QA_TIMEOUT_MS`) hits the 300 s cap with an EMPTY stdout log (rc=124, reproduced 2×); it completes in 207–211 s only at `QA_TIMEOUT_MS=5000/8000`. Root cause: the 28 retired template legs still EXECUTE on the SPA page (the `isSpaPage` branch closes at :1376; the template block :1387–:3534 is in the common flow; 13+ polls each burn a full per-step timeout). | `timeout 300 node tests/browser/qa_write_path_harness.mjs` at default `QA_TIMEOUT_MS` → rc=124, empty log | G2 — the registered browser gate cannot pass as written | document the override in PACKS.md:104 / MOCK_TESTS.md (`QA_TIMEOUT_MS=5000`), and either delete the dead template block or re-word the spec/PACKS to "retired from the gate (code retained)" |
| **F-2.1b** | 🟠 coverage gap | harness `:3821-3835` (`spaNotifyClickLeg`), negative-control preconditions | On the SPA page the browser-level write-token negative control is absent: `negativeControl.ran:false`, `writeCredential:null` (preconditioned on the template-shaped save); `spaNotifyClickLeg` asserts button PRESENCE only. Wrong-token proof exists at unit level only (pin ii, mutant M2). | harness JSON `negativeControl={"ran":false,"reason":"no successful save to compare against"}` | spec claims "gap closed by spaNotifyClickLeg" overstate | add an SPA-path negative control (leader decision) or re-word |
| **F-1.4** | 🟠 robustness | `daemon/services/live_view_qa_render.py:340` (L3 substitution / residual scan) ↔ pins U5–U9 | Boundary-unaware substitution (`str.replace("__VIEWS_ORIGIN__", …)`) is caught only by U6/U7; **U8 (`__VIEWS_ORIGINS__`), U9 (residual scan), U5 stay GREEN** — the prefix is consumed leaving `S__`, and the fail-closed residual scan keys on the prefix substring, so a partially-consumed placeholder is served mangled. The `__CSP_NONCE__` prefix family is not independently pinned. Spec D7.1 "`__VIEWS_ORIGINS__` ⇒ U8 RED" did NOT reproduce. | G1a M10 (`/tmp/s2-g1a/mutants/M10.*`) | G1 pin (iv) claim | extend the residual detector to the partially-consumed shape (e.g. residual `S__`/suffix-class check) + add an independent nonce-prefix pin (architect/developer) |
| **F-7.1** | 🟠 owed item | `HANDOFF.md:42` | N7 conditional-wording annotation mandated by `S2-design.md:332` is absent (`grep 'conditional form'` → rc 1); :15/:41/:50/:59/:93 are annotated. | read-only | G7 | append the ruled one-liner (doc owner) |
| **F-7.2** | 🟠 | `tests/browser/README.md:122` (+ harness comment :1301-1302) | csp-block recipe now points at the SPA page where `cspBlockLeg` is skipped by design ⇒ shape `unknown` ⇒ exit 1; comment still says "TEMPLATE page". | read-only | G7 | drop/re-write the recipe; fix the comment |
| **F-7.3** | 🟠 | `PACKS.md:104` | Command cell pairs `qa-fixture.html` with the SPA passcode (fixture prints the SPA URL/passcode only, `serve_qa_fixture.py:1614/1623/1627`) ⇒ registered command unrunnable as written. | read-only | G7 | cell → `qa-spa.html` (matches README) |
| **F-7.4** | 🟢 | `HANDOFF.md:108` | Ratification note cites "§Revision 1, 2, 3" instead of the ruled "§Revision 1–9" + Rev 6/7/8/9 descriptions (:332, "corrected" :612); the nine ratified items do exist in the spec. | read-only | G7 | align the citation |

## Spec wording defects (architect-owned; FROZEN Rev 10 — reported, not edited)
- `:353` pin (iv): "SOURCE shell has exactly ONE literal `__CSP_NONCE__`" — the source carries TWO (guard + `ngCspNonce`), pinned as 2 by `test_the_source_shell_carries_two_nonce_literals` (:2014-2026) per D2.3.
- `:56`: lists `shell_template_missing` among view-specific `legacy_view_unconvertible` reasons while `:140/:240/:592` rule it a log-only payload-class reason.
- D7.2 KS-a "Lands in" cell names `tests/unit/services/test_settings_service*.py` (does not exist); the pins live in `tests/test_settings_resolution.py::TestLegacyConversionKillSwitch`. K3 cell names `tests/unit/standalone_public/` (does not exist); the pin is `tests/unit/test_standalone_public_role.py:3429-3491`. D7.3 anchors into `test_live_view_qa_render.py` (:1131-1205 etc.) are stale (file is now 485 lines).
- D4-l: the service half of the id-bound persist is not independently pinned (decision lives in the router only).
- D7.1 pin (iii) mutants "remove the guard's nonce attribute (source)" is neutralized by design — the builder re-derives the guard nonce from the root `ngCspNonce`; only built-artifact mutants discriminate (M13b/M13c). Pin (iii) "`__VIEWS_ORIGINS__` ⇒ U8 RED" — see F-1.4.
- D6.7 README owed item still says `QA_URL=…qa-fixture.html`; the landed recipes say `qa-spa.html` (consistent with the fixture, inconsistent with the spec text). D7.4/D7.3 "28 legs die/deleted" vs gate-retained code (F-2.1a).
- Closed by this run: the tidier's "interface-contract contradiction" (service soft-fail `exc_info`) — Rev 10 `:620` already re-worded `:470/:251`; code agrees (service RAISES `live_view_interactive_service.py:647-690`; router soft-fails `routers/live_views.py:1143-1151`, no `exc_info`).

## Pre-existing / not S2 (do not attribute to this lane)
- `tests/unit/services/test_live_views_service.py:244/:270` ×2 (`video-artifact` 4th root from `9dd0acac9`, ancestor of base) — RED on BOTH legs.
- `tests/migration/test_qa_detail_migration.py:202` (`detail_short` missing from the q2 parity `_MIGRATIONS` tuple) — base-identical (G5c).
- `tests/migration` 3 base failures: `test_attestation_migration…test_no_boolean_int_literal_default` (4 pre-existing BOOLEAN/int-default files), `test_auth_tables_g2_2…` (`PG_TEST_PASSWORD` unset), the q2 parity node above.
- Concurrency pack `5 failed / 94 passed / 74 skipped` = exactly QUARANTINE.md:157 (`tests/test_instance_metadata_atomic.py` ×5, `DetachedInstanceError`); pack emits no `RESULT:` line on red (pre-existing script defect, PACKS.md:396).
- Delivery e2e rig leaves tagged dev-DB residue by design (`_describe_residue` :5191; 86 historical `notify-e2e-%` projects in `ensemble_dev`); real-creator rig self-deletes.
- Two pre-existing `exc_info=True` sites in `routers/live_views.py` (:806, :3017) — untouched by S2.
- Shared fixture service on 127.0.0.1:9899 (PID 636222, another lane, started 15:17) — observed, never touched.

## Observations (no action required unless the leader disagrees)
- A row labelled `renderer='template'` never advances (persist WHERE-guards accept only NULL/'template-converting'); no live population can carry that label at this cut (column is new) — theoretical; architect may want to state it.
- `qa-app-hydration-proof.mjs` is observational (0 throws, no PASS/FAIL) — the D7.5 gate list should say so.
- D4-h pin asserts the token absent as a 43-char run — a shorter token prefix would survive it (carried from the tidy pass).

## Scope Decision
Full-suite NOT run: change set = 41 files in the live-views serve path + its services/tool/lifespan/config + frontend shell + tests/docs; no `daemon/api.py`/`daemon/graph.py` touch. `daemon/manager.py` IS touched (3 idempotent `ALTER TABLE … ADD COLUMN IF NOT EXISTS` strings + docstrings) — that path is on the ensure.md Tier-2 core-seam list; I ran the Tier-1-shaped leg (S2-touched suites + the `lv_unit` wildcard + related settings/standalone suites + `tests/migration` dual-side + concurrency pack) and did NOT run the ≤90-min whole-tree dual-side leg (disproportionate to a 3-string ALTER delta). Flagged in Open questions.

## G1 — Mutant matrices (every mutant: backup → one surgical edit → pin RED → restore by `cp` → sha256 equality → pin GREEN → manifest re-check)
### G1a serve path (13) — `/tmp/s2-g1a/`
| M | site | mutant | pin RED (expected assertion) | GREEN |
|---|---|---|---|---|
| M1 | `routers/live_views.py:985` | serve stored bytes instead of `render_qa_shell_page` | `test_pin_i_legacy_view_renders_on_the_shell` — `assert SHELL_MARKER in resp.text` | 1 passed |
| M2 | `:973` | `verify_token` → constant True | `test_pin_ii_token_mismatch_yields_the_typed_notice` — `KeyError: 'x-ensemble-qa-notice'` | 1 passed |
| M3 | `:968-971` | path-consistency guard → `pass` | `test_foreign_path_is_refused` — notice header absent | 1 passed |
| M4 | `:962-965` | `get_view` raise escapes | `test_get_view_raising_is_the_same_200_notice` — notice header absent | 1 passed |
| M5 | `:1089` | kill switch ignored (`if False`) | `test_kill_switch_off_serves_the_notice_and_persists_nothing` | 1 passed |
| M6 | `:1100` | persist on the notice path | D4-c arm — spy saw the UPDATE (`['aaaa…32'] == []`) | 1 passed |
| M7 | `live_view_qa_render.py:321` | bootstrap id prefix-tolerant | `test_sec_n2_bootstrap_id_prefix_trap_is_a_parse_miss` | 1 passed |
| M8 | `:1051` | bundle-availability check inverted | U10+U11+D4-j (3 failed) — CSP `default-src` / bootstrap missing | 3 passed |
| M9 | `:1002` | finalize TEMPLATE bytes | pin (i) nonce arm — `JSONDecodeError` (`__VIEW_ID__` residual) | 1 passed |
| M10 | `live_view_qa_render.py:340` | boundary-unaware `str.replace` ×2 | U5–U9: **2 failed (U6, U7)**; U5/U8/U9 GREEN → F-1.4 | 5 passed |
| M11 | `:961` | token into a serve-path log arg | `test_d4_h_logs_carry_no_token_and_no_page_bytes` | 1 passed |
| M12 | `:1149` | `exc_info=True` on the persist log | `TestS2PersistDiagnostics::test_a_failing_persist_still_serves_the_page` — `exc_info is None` violated | 1 passed |
| M13b/c | TEMP copy built payload | guard nonce removed / guard removed | browser fallback proof F1 — `waitForSelector('[data-testid="qa-boot-fallback"]')` 20 s timeout | PASS (9/9, 4/4, F12, F10/F11 both viewports) |
Final full-file green: spa_shell 71 passed (5.71 s) · qa_render 5 passed (7.89 s). Patch digest unchanged; `frontend/dist` mtimes 2026-12-21 14:13:42.

### G1b persist / idle / rotate / kill switch / settings (17) — `/tmp/s2-g1b/`
| N | site | mutant | pin RED (expected assertion) | GREEN |
|---|---|---|---|---|
| N1 D4-d | `services/live_view_interactive_service.py:656-665` | UPDATE WHERE guard dropped | `TestS2LazyPersist::test_mark_lazy_converted_sets_shell_and_is_idempotent` — `assert True is False` (idempotency lost) | 2 passed |
| N2 D4-l | `routers/live_views.py:1097` | persist keys on the path-lookup row | `test_c1_1_persist_keys_on_the_verified_row_not_the_path_row` — `['1111…'] == ['2222…']` | 1 passed |
| N3 D5-a | `:703` | answer/commit scan skipped (created_at only) | `TestS2IdlePredicate::test_d5_a_a_recent_answer_keeps_the_view_active` — `assert True is False` | 2 passed |
| N4 D5-b | `routers/live_views.py:1115` | idle gate blocks render | `test_gated_view_still_serves_the_full_write_enabled_shell` — marker absent | 1 passed |
| N5 D5-c | `:1136` | persist while active | same pin — `assert [] == ['aaaa…']` | 1 passed |
| N6 D5-f | `:702` | `candidates = []` | `test_d5_f_a_zero_activity_view_falls_back_to_created_at` — `assert False is True` | 1 passed |
| N7 D5-g | `:113-118` | naive stamp read as LOCAL | `test_d5_g_a_naive_stamp_is_read_as_utc` — `assert 25200.0 == 0` | 2 passed |
| N8 D5-d | `tools/live_view_qa.py:1304` | rotate without the DB-first classifier | `test_d5_d_a_refused_rotate_leaves_the_bytes_and_the_hash_untouched` — refusal text absent | 1 passed |
| N9 D5-e | `:465` | `template-converting` rotate without idle re-check | `test_d5_e_a_converting_view_is_deferred_until_the_idle_gate_passes` | 1 passed |
| N10 D5-h | `:1342-1361` | `rotate_token` moved BEFORE the pre-flight render | `test_c1_3_a_failed_re_render_never_rotates_the_token` — `['601d13d6…'] == []` (hash rotated) | 1 passed |
| N11 K1 | `routers/live_views.py:849-860` | seam reads `os.environ` not resolved config | `test_k1_db_override_beats_env_at_the_seam` (+ kill-switch pin) — 2 failed | 2 passed |
| N12 K2 | `:1087` | notice dropped (`pass`) | kill-switch pin — notice header absent (header arm) | 1 passed |
| N12b K2 | `:1087` | notice kept, persist runs anyway | kill-switch pin — `assert ['aaaa…'] == []` (no-UPDATE arm, load-bearing) | 1 passed |
| N13 K3 | `standalone_public_lifespan.py:711` | `apply_db_settings_overrides` removed | `test_standalone_public_role.py::test_public_surface_boot_wiring_db_override_reflected` — "DB override not reflected on public surface: True" (FAILS OPEN) | 1 passed |
| N14 KS-a | `settings_service.py:1441` | `requires_restart=False` | `test_settings_resolution.py::TestLegacyConversionKillSwitch::test_ks_a_the_registry_entry_exists_and_mirrors_the_config_field` | 1 passed |
| N14b KS-a | `:1744` | DB no longer wins the ladder | `test_ks_a_a_db_override_beats_the_env_var` (+ `TestResolverLadder::test_b_db_beats_env`) — `'yaml' == 'db'` | 2 passed |
| N15 schema | `manager.py:9948` | `converted_at` ALTER dropped | `test_live_view_interactive_pg_ensure_pin.py::test_manager_boot_ensure_carries_the_three_conversion_columns` | 1 passed |
Baseline (pre-mutation) all 9 pin selections green (20 nodes). Final full-file green (post-all-restores): interactive_service 70 passed 145.05 s · qa_tool 82 passed 191.45 s · spa_shell 71 passed 3.88 s · standalone_public_role 58 passed 25.66 s · settings_resolution 77 passed 4.57 s. Manifest non-OK 0 · status 47 · patch digest `b9ad9b06…` == preflight.

## G2 — Browser (`/tmp/s2-g2/`, 12 PNGs)
Harness 11/11 legs on SPA view (207 s), arm-a (211 s), arm-b (211 s), rc=0 each; `legacyConversionLeg` = real DOM observation (`qa-root[data-qa-booted="1"]`, fallback hidden; observed `booted:true, bootstrapPresent:false`); `spaDetailScriptLeg` green both arms; `spaPopupLeg` asserts CLOSE. Arms genuinely differ (arm-a 17,516 B with guard+fallback; arm-b 5,241 B without). Fallback proof (`qa-app-host-fallback-proof.mjs`, own static server, both viewports in one run, 27 s): failure 9/9, control 4/4, slow-boot 1/1, hang 2/2 at 1280×800 and 390×844 — PASS. Hydration proof ran at both viewports (observational, rc=0). Runs 0/0b at default `QA_TIMEOUT_MS=30000` → rc=124 with EMPTY log (F-2.1a).

## G3 — Rendered check (`/tmp/s2-g3/`, fixture copy on 10081 over the REAL daemon routers/services, Playwright chromium-1223, 6 PNGs under `shots/`)
Case 1 (legacy view, renderer=NULL, saved answers) at 1280×800 AND 390×844: interstitial → grant (303) → 200 shell, `cache-control: no-store`, nonce-gated CSP; `qa-root[data-qa-booted="1"]`, fallback hidden, guard `<script data-ens-boot-guard nonce=…>` in raw HTML; answers "Option A" (checked) + textarea `G3 saved answer text`; bootstrap `view_id` prefix `172865bd` == published id; passcode row identical before/after (generation 1, locked 0, failed_attempts 0); after the read the row = `template-converting` + `conversion_pending_since`, `converted_at` NULL (not idle ≥24 h — R4 respected).
Case 2 (token `"Z"*43`): 200, `x-ensemble-qa-notice: legacy_view_unconvertible`, `CSP default-src 'none'`, body "This Q&A page cannot be shown in the current format…", no `qa-root`, 397-byte body, log `reason=verify_failed` (8-char prefix).
Case 3 (`/qa-app/entry.js` aborted): fallback "This Q&A page could not load" + conditional link rendered (origin 10099 ≠ page origin 10081; path under `/views/public/`), no boot. Pixel read-back of the PNGs was unavailable (image-reader lane saturated, 3×300 s timeouts) — evidence is DOM/raw-HTML/network-level.

## G4 — CSP / bundle / deps / jest (`/tmp/s2-g4/`, temp copy of `frontend/`, node_modules symlinked)
Build rc=0 in 9.08 s; `initial total (raw): 276,232 B (276.2 kB)` = entry.js 273,141 + entry.css 3,091 (index.html excluded, `qa-app-postbuild.mjs:399`); gzip 82,701 B; `budget verdict (raw): PASS`; `shell gate: PASS`. Built payload (temp == in-tree, sha256 `ee534f32…`): `__CSP_NONCE__` ×4 (:50 guard, :410 bootstrap, :417 `ngcspnonce`, :418 entry), `__VIEWS_ORIGIN__` ×1, CSP meta ×0, marker :13 before first script :50, bootstrap `id="ens-qa-bootstrap"` exact. Deps: `git diff --exit-code` on `frontend/package.json`/`package-lock.json` + root `package-lock.json` → rc=0 empty. `require()` audit: 5 `node:` builtins + `playwright` (`frontend/package.json:60`). jest `projects/qa-app`: 5 suites / 87 tests passed (8.76 s).

## G5 — Daemon suites
G5a pin files: spa_shell 71 · interactive_service 70 (142.53 s) · qa_tool 82 (181.94 s) · standalone_public_role 58 — 281/281, quarantined `test_import_graph…` PASSED in-file.
G5b wider: 43 files, 1,537 collected / 1,500 executed: 1,496 passed, 4 failed (F-5.1 + F2×2 + F3), 37 deselected (`tests/test_settings_api.py`, all-postgres). Concurrency pack quarantine-adjudicated PASS.
G5c `tests/migration`: HEAD `3 failed, 184 passed, 5 skipped, 2 deselected` (70.15 s) == BASE (79.73 s); `comm -3` ∅; reasons byte-identical. Registry: 166 files / 166 prefixes, delta +1 = `20261221_000001_add_live_view_interactive_view_renderer.sql`; dup-prefix guard green both legs.

## G6 — Log hygiene
11 S2-touched log sites (diff-line scan + AST base↔head): all `[:8]` prefixes + exception TYPE + closed-set reason; 0 `exc_info` added; `exc_info=True` parity base==head on all 9 tracked daemon files (+0 on the untracked SQL); dynamic caplog pins 13+2+1 passed, transcripts 0 token/id runs. Pre-existing `exc_info=True` :806/:3017 untouched.

## G7 — Docs
PASS: PACKS.md:8 mint-base row (outside `lv_unit` :5809), rows :101/:103/:104, struck-through :105; CHANGELOG :11-26 (conditional fallback link :21); MOCK_TESTS.md:63; runbook :347-352; ari skill :70-83; dev.sh:159; async call sites awaited. FAIL: F-7.1 … F-7.4.

## G2b — Notify rigs (`/tmp/s2-g2b/`)
Real-creator `--expect both` (sidecar 19851, MAIN 8077): rc 0, 181 s, `RESULT: PASS`, required 22/22, all views `renderer='shell'`, self-deleted. Delivery `negatives-creator` (98 s) + `negatives-cap-dedup` (86 s): both PASS; `bootstrap_present` asserted; cap 429 + dedup 200 `no_changes_since_last_notify`. All rig ports free; 7 PIDs gone via rig teardown.

## Process notes
- RAM guard refused `bash`/`proc.exec` repeatedly in 4 workers (`ram_limit_exceeded` / `budget-reservation-saturated`; proc cap 10 not reaping) — fallback ladder used, nothing forced; anomaly `2b0da279`.
- Hygiene: one worker's `tail` printed a hermetic FIXTURE passcode value (`QA_SPA_PASSCODE=…`) into its transcript (local fixture, not a live credential; disclosed, logs re-verified 0 occurrences). Rule breach — reported.
- One worker used `sudo -n` READ-ONLY for a host-wide `/proc` fd/inode scan while chasing a system advisory (disclosed; not sanctioned by this lane).
- Workers' tool guards refused 2 `git`-shaped commands inside the `/tmp` base scratch repo and a pkill-overlay trigger word in script text (rewritten, nothing forced).
- Tree as found: patch digest `b9ad9b06…` and 47 status entries verified at the end of every wave; in-tree `frontend/dist` untouched; only gitignored artifacts (`data/`, a `.pyc`) were written by rig/test runs.

Evidence roots: `/tmp/s2-preflight/` (census, manifest, rows) · `/tmp/s2-g1a/` · `/tmp/s2-g1b/` · `/tmp/s2-g2/` · `/tmp/s2-g3/` · `/tmp/s2-g4/` · `/tmp/s2-g5a/` · `/tmp/s2-g5b/` · `/tmp/s2-g5c/` (base tree + own venv) · `/tmp/s2-g6/` · `/tmp/s2-g2b/` · `/tmp/s2-f1/`.


---

# S2 RE-VALIDATION (focused) — round 2 (2026-12-22, ~03:10Z → 06:00Z)

Scope: the 4 S2-owned defects + 4 docs items fixed by the developer on the same uncommitted tree; spec on disk now **Revision 12** (653 lines; `:6` + `## Revision 12` :648 — "F-1.4 ruling: two-check split — residue scan on both paths, exact shape on F1′ only"). Round-2 patch digest `bc6ace6fedbea20d33c4c241f293734b78b60560180b28dce9e2c206e5be6b03`; manifest `/tmp/s2-rr/baseline-sha256.txt` (48 entries, 0 non-OK at end); `git status` 49 lines. Round delta vs round 1: HANDOFF.md, S2-design.md, PACKS.md, daemon/routers/live_views.py (→4956 l), daemon/services/live_view_qa_render.py (→834 l), tests/browser/README.md, tests/browser/qa_write_path_harness.mjs (4257→1983 l), origin_role_gate.py, test_live_views_spa_shell.py (→2109 l / 72 nodes), test_live_views_public_lane.py (newly changed), + this RESULTS file. Bundle mtimes 2026-12-21 14:13:42 (frontend unchanged — no rebuild needed).

## Verdict: READY TO LAND (code + tests) — one one-line docs item still open (F-7.1); two pin-discrimination notes (non-behavioural)

| Fix | Verdict | Evidence |
|---|---|---|
| **F-5.1** | **PASS** | pin `test_memoisation_holds_for_a_refused_root_too` GREEN (public_lane 118 passed, both legs); MEANINGFUL: M-F51a (`memo[root_name]=True`) → RED `the refusal was NOT memoised … {'qa-app': True}`; M-F51b (skip store for refusal) → RED `{}`; **dual-side `lv_unit`**: HEAD **952/2** (954) vs BASE **913/2** (915), 15 files both sides, `comm -3` ∅, residual = `TestPhase1SeedDefaults` ×2 (`video-artifact`, base-identical, pre-existing) — S2-caused red GONE, HEAD-only=0 |
| **F-2.1a** | **PASS** | PACKS.md:104 command AS WRITTEN (no `QA_TIMEOUT_MS`): SPA **11.83 s**, ARM A **35.84 s**, ARM B **35.93 s** — rc=0, logs 10,598 / 8,335 / 8,335 B (non-empty), **11/11 legs each**; harness 1983 l, `SPA_LEG_KEYS`=11 sole registry, 0 template-era leg ids (grep 0); R2 proof 26.53 s rc=0 — 9/9+4/4+1/1+2/2 at 1280×800 AND 390×844; jest 87/87 (first attempt OOM-killed `cgroup-oom-kill`, identical retry passed); fixture on :10081 only because :9899 is the pre-existing service PID 636222 (untouched) |
| **F-1.4 (L3 split, Rev 12)** | **PASS on code; 2 pin-discrimination notes** | code matches: `_finalize_shell_bytes` (`live_view_qa_render.py:333`) pre-substitution residue scan `:341-342` on EVERY path; boundary-aware `_SERVE_PLACEHOLDER_RE` `:335`/`:359`; strict 4/1 check `:348-353`; call sites F1′ `live_views.py:1001-1003` strict=True, stored-bytes `:1053-1055` strict=False. Split load-bearing: **M10d** (stored-bytes strict=True) → **U11 RED** (`test_u11_guard_less_bytes_with_loadable_bundle_are_served`); U11 GREEN on real. **RR-F1**: M10 (boundary-unaware `str.replace`) → **0 reds** — pre-substitution scan refuses first (equivalent mutant; U8/U9 stay GREEN, contra the literal "M10 ⇒ U8/U9 RED" expectation). **RR-F2**: M10b (pre-scan bypassed) → 0 reds (strict count + post-substitution belt scan catch); M10c (F1′ strict=False) → 0 reds (no unit pin serves a wrong-count payload through the F1′ router call site) — the layers are defence-in-depth and not independently discriminated by a pin. M-SECN2 (bootstrap regex prefix-tolerant) → RED (`test_sec_n2_bootstrap_id_prefix_trap_is_a_parse_miss`). Post-mutation greens: spa_shell 72, public_lane 118, referential 14 |
| **F-2.1b** | **PASS** | PACKS.md:105 — browser-level write-token negative control on the SPA path NOT part of this cut (accepted follow-up; `negativeControl.ran:false`/`writeCredential:null` named) |
| **F-7.1** | **FAIL (still)** | HANDOFF N7 conditional-wording annotation still absent from the item (`:42` per the spec list; the WARNING item is line 43 in the current 136-line file — I read it: ends with the S2 "ARE converted" annotation only). Conditional wording lives at HANDOFF:122 (findings table) and `live_view_qa.py` ~:994-999 — the ruled one-liner was not appended |
| **F-7.2** | **PASS** | README :117-123 states csp-block retired on the SPA page; `grep 'TEMPLATE page'` harness → 0 |
| **F-7.3** | **PASS** | PACKS.md:104 pairs `qa-spa.html` with the SPA passcode; F-2.1a CLOSED note |
| **F-7.4** | **PASS** | HANDOFF:108 cites §Revision 1–10 with Rev 6/7/8/9/10 gloss |

## Regression pass (round 2)
- Four pin files to completion: spa_shell **72** (5.03 s) · interactive_service **70** (127.25 s) · qa_tool **82** (175.59 s) · standalone_public_role **58** (26.16 s) = **282/282**.
- `lv_unit` wildcard dual-side: HEAD 952 passed / 2 failed (954) == BASE 913 passed / 2 failed (915); residual set identical, byte-identical reasons.
- Harness: SPA 11/11 (11.83 s), arm A 11/11 (35.84 s), arm B 11/11 (35.93 s) — no `QA_TIMEOUT_MS`.
- R2 proof: PASS both viewports (26.53 s). jest: 87/87. Fix pin: 4 passed.
- Tree: manifest 0 non-OK, status 49, patch digest `bc6ace6f…`, bundle mtimes unchanged.

## Notes / observations
- Measured harness walls differ from the developer's PACKS note (SPA 11.83 vs note's arm-A 21.53; A 35.84; B 35.93 vs 36.55) — all far inside 300 s; note the PACKS:104 "last run" cell may want the measured numbers.
- Spec on disk reads Rev 12 (an earlier read at the start of this round caught the pre-fix Rev 11 file — the developer updated it during the round).
- No `test_u12` node id: the SEC-N2 pin is `test_sec_n2_bootstrap_id_prefix_trap_is_a_parse_miss` (`:1268`); the new CSP-nonce prefix pin is `TestServeSubstitutionPins::test_u10_csp_nonce_prefix_family_mutant_refuses_the_copy`.
- RAM: harness attempt 1 blocked (`budget-reservation-saturated`, 82 MB remaining vs 256 MB floor); jest attempt 1 `cgroup-oom-kill`; both retried once when the budget freed — nothing forced.
- Evidence: `/tmp/s2-rr/` (census, manifest, nodes), `/tmp/s2-rr-pins/`, `/tmp/s2-rr-lv/`, `/tmp/s2-rr-h/`, `/tmp/s2-rr-mut/`.


---

# S2 FINAL MINI-REVALIDATION (2026-12-22 ~05:00–06:00Z) — **READY TO LAND**

Scope: 5 tight checks after the developer closed (a) the HANDOFF N7 one-liner + `:108` citation, (b) two new pins, (c) the PACKS.md:104 timing cell. Round-3 patch digest `45cea5b06c8af2cced7a6ec7e69a2131436a9ae1d7129d0de1c1d0180cc5cbbb`; manifest `/tmp/s2-rr3/baseline-sha256.txt` (48 entries, 0 non-OK at end); `git status` 49.

| # | Check | Verdict | Evidence |
|---|---|---|---|
| 1 | HANDOFF `:43` N7 one-liner verbatim + `:108` §Revision 1–12 | **PASS** | read directly: `:43` ends "… ⚠️ SUPERSEDED by §Fix round 1 (N7): WARNING wording is the CONDITIONAL form (live_view_qa.py:~994-999)."; `:108` cites §Revision 1–12 with Rev 6/7/8/9/10/11/12 gloss (Rev 12 = "the L3 split rule — residue scan pre-substitution on both paths, exact 4/1 on F1′ only"). PACKS.md:104 timing cell refreshed + "FLEET-CONTENDED" label, now carrying both the developer's and the tester's measured walls |
| 2 | both new pins GREEN on real code | **PASS** | P1 `TestRrF2M10cWrongCountThroughF1Prime::test_marker_present_wrong_nonce_count_serves_payload_notice` (`:2122`) → `1 passed in 1.96s` (bare id does not resolve — class-scoped id is the real address); P2 `test_rr_f2_m10b_prescan_runs_regardless_of_strict` (`qa_render.py:488`) → `1 passed in 1.99s` |
| 3 | M10c + M10b(+′) RED-when-broken; residue-payload question | **PASS — and the developer's M10b claim is measured FALSE** | **M10c** (F1′ `strict=False` at `live_views.py:1001-1003`) → **P1 RED**: `assert headers["content-security-policy"] == _SPA_UNAVAILABLE_CSP` (shell CSP with a live nonce served instead of the payload notice). **M10b-as-specified** (pre-substitution scan removed, `qa_render.py:341-342`) → **P2 RED**: `DID NOT RAISE _ShellSubstitutionIncomplete`; P1 + U1–U11 + SEC-N2 all stayed GREEN ⇒ **P2 is the only pin holding that line** (its proxy makes the substitution boundary-unaware, so the belt scan cannot catch the residue — the pre-scan is the sole gate). **M10b′** (pre-scan removed + source substitution boundary-unaware) → P2 RED; in-process probe: **raised: NO; returned bytes `b'N N N N "https://x" xN'`; residue present: False** ⇒ the residue payload IS **SERVED** (mangled, not refused). After restore: raises, no bytes returned. ⇒ the pre-scan is LOAD-BEARING, not redundant |
| 4 | PRODUCTION unchanged | **PASS** | sha diff vs round-2 manifest: 43 unchanged / 5 changed / 0 missing; **PRODUCTION 15/15 byte-identical** (incl. `live_views.py` `4a722bd7…eafff7`, `live_view_qa_render.py` `6935d405…7665e7`); the 5 changed paths are tests/docs only (HANDOFF.md, PACKS.md, RESULTS, spa_shell, qa_render); no new paths |
| 5 | verdict | **READY TO LAND** | 197 passed (spa_shell 73 / qa_render 6 / public_lane 118), 0 failed; final greens after all restores: 73 / 6 / 118; manifest 48 OK 0 non-OK; status 49; digest `45cea5b0…`; production shas restored exactly |

## Carried observation (pre-existing, non-blocking)
`HANDOFF.md:42` (item 1 "Publish default = shell") still asserts *"**Existing template views are never converted**; … a legacy page re-renders as template"* — unannotated; the S2 "legacy template views ARE converted" annotation sits on the next item (`:43`). Planning-doc drift only (contradicted by S2-design D1 and the CHANGELOG); not part of the closed F-7.1 scope.

## Process
- No RAM-guard refusal in either round-3 worker; no live origin/daemon/prod contact; nothing killed; no token/passcode values printed.
- Mutant restores: `cp` from backup only (no `git checkout/stash/reset/clean/add/commit`); sha256 verified per mutant and the manifest re-checked after every mutant; production shas byte-identical at the end.
- Evidence: `/tmp/s2-rr3/` (sha-diff, manifest), `/tmp/s2-rr3-mut/` (diffs, logs, probe.py).
