# Changelog

All notable changes to the agents-ensemble project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).


## [v0.32.102] — 2026-12-19

### Q&A detail UX rework (stage-only, no promote) — detail row under the question, expandable inline + always-on popup icon; daemon `detail_short` field + additive `/state` keys

- **SPA (Q&A Angular):** the rectangle-with-`i` control at the right of the question is gone. A detail row now sits UNDER the question and ABOVE the options: an expandable text link (`data-testid="detail-toggle"`) plus a small, ALWAYS-visible popup icon button (`data-testid="detail-popup-btn"`) that opens the existing in-page dialog. Collapsed shows a plain-text short detail clamped to 3 lines (`detail_short`); expanded renders the FULL detail inline via the existing detail document iframe (`?embed=inline`, D2=K) in a bounded block that scrolls internally. Publisher `detail_visibility: "expanded"` now starts ALREADY expanded (the reported regression). A question with no detail renders no row.
- **Daemon:** NEW optional publisher field `detail_short` (plain text, <=280 chars, refused without a non-blank detail; cap single-sourced as `QA_DETAIL_SHORT_MAX_CHARS`; tool + service gates parity) persisted on a NEW additive nullable column `live_view_interactive_question_details.detail_short` with migration `20261219_000001_add_live_view_interactive_question_detail_short.sql`. `/state` now carries three ADDITIVE per-question keys `has_detail`, `detail_short` (effective: publisher value else the server excerpt fallback `_flatten_detail_excerpt`), `detail_visibility` — the raw detail markdown never enters `/state`. The `view_qa_publish` tool description/schema and the `qa-live-view-publishing` skill doc document the new field.
- **Legacy template page:** FROZEN — ignores `detail_short` (no renderer change).
- **Tests:** new unit coverage for the tool/service/router/migration contract; browser harness extended with SPA legs + screenshots at `/home/nea/qa-detail-ux-evidence/qa-detail-ux-{collapsed,expanded,popup,template}.png`.
- **Migration delta vs v0.32.98:** exactly ONE additive migration (`ALTER TABLE ... ADD COLUMN detail_short TEXT`; DOWN drops only that column).

## [v0.32.98] — 2026-12-19

### Ari room seat recovery — a revivable `completed` Ari root keeps its seat, the seat is re-asserted idempotently at turn start, and a seat-lost `[TEAM ROOM]` block names the new `room_rejoin` verb

- **Reclaim predicate fix (a):** the room membership/GC reclaim test now uses a NEW narrower set, `RECLAIMABLE_INSTANCE_STATUSES_FOR_ROOMS = {terminated, error, failed}` — it is NOT `TERMINAL_INSTANCE_STATUSES_FOR_ROOMS` (`{completed, error, terminated, failed}`, unchanged). A `completed` instance is REVIVABLE by `send_message`, so a `completed` Ari root is LIVE and its seat in the ONE global `ari_room` is no longer reclaimed out from under it. The root cause was the reuse of the terminal set as a reclaim predicate: "terminal for delivery" and "safe to evict from a room" are different questions.
- **Turn-start idempotent re-assert (b):** inside the joined-room context build, an Ari instance's seat in the one global `ari_room` is re-asserted on every turn start — reactivating its `chatroom_members` row when it is `left`, or inserting one when it is absent — under a per-room lock and within the existing member cap. It NEVER creates a room and never widens its scope: the room must already exist, and the re-assert is a no-op when the seat is already `active`.
- **`room_rejoin` verb (c):** a SEVENTH room tool alongside `room_create` / `room_post` / `room_read` / `room_set_working_tags` / `room_task_decision` / `room_close`. Registered in the tool registry (DYNAMIC + KNOWN) and the room category doc; its input model is a module-level `RoomRejoinInput` so the module-level-inputs C fixture (`tests/unit/tools/fixtures/module_level_inputs_c_base.json`) is regenerated rather than silently drifting.
- **Seat-lost `[TEAM ROOM]` block (d):** when an Ari instance has lost its seat, the joined-room context now renders a `[TEAM ROOM]` block under the SAME stable message id `joined_room:{instance_id}` (so `add_messages` replaces the block instead of stacking a second one), naming `room_rejoin` as the remedy — in both the `left`-row and the no-row cases.
- **Tests (e):** three new suites — `tests/unit/repositories/test_room_rejoin_membership.py`, `tests/unit/services/test_ari_room_seat_recovery.py`, `tests/unit/tools/test_room_rejoin.py` — plus updates to `tests/unit/tools/test_module_level_inputs_c.py`, its C fixture, and `tests/unit/tools/test_room_registration.py`. The checks are mutation-meaningful: the reclaim leg discriminates `completed` (kept) from `terminated`/`error`/`failed` (reclaimed), so a regression to the wide terminal set reds instead of passing quietly.
- **Release (f):** stage-only, no promote (the integration lane cuts and pushes the tag). RE-CUT to v0.32.98: the slot v0.32.97 was taken by the pok-store-tooling lane while this wave ran (its remote tag v0.32.97 = be6b91f5f is pushed and immutable), so this entry is re-numbered v0.32.97 -> v0.32.98 and sits ABOVE the pok lane's v0.32.97 entry. NO schema migration from this lane — migration delta is 0; `chatroom_members` is reused as-is (`state` flips `left` → `active`). This version-slot cut touches the 5 version files (`daemon/__init__.py`, `pyproject.toml`, `uv.lock`, `tests/test_api.py`, `CHANGELOG.md`), plus ONE tool-count test pin moved `282 -> 283` (+1 for the new `room_rejoin` tool joining KNOWN_TOOL_NAMES after the pok lane's `pok_reslug` took the pin to 282); the feature itself is carried by this lane's membership / context / tools modules.

## [v0.32.97] — 2026-12-19

### POK store tooling — managed family bound, curator `pok_reslug`, answer-classifier fix, durability-bar measurement (stage-only)

- **Family bound is now a managed setting:** the POK family admission cap is `limits.pok_family_max` — a registry `ManagedKeySpec` + `LimitsConfig.pok_family_max` field + the `POK_FAMILY_MAX` constructor fallback, all moved in lockstep at **DEFAULT 6** (`ge=1`, `requires_restart=True`, env `LIMITS_POK_FAMILY_MAX`; precedence DB override > env > `config.yaml` > default). The value is read ONCE at construction and carried per-service (tools factory, Ari seam, context injection). The `pok_family_full` refusal now names the family, its active members and the ENFORCED bound; the episode route now names the release machinery and the board / shared-KV cure.
- **New curator-only `pok_reslug(old_slug, new_slug, reason)` verb** (leader / project-manager only): renames an ACTIVE row's slug IN PLACE — the whole lineage moves with the head, same id / body / lineage — and appends an append-only EXECUTION audit note (`RESLUG` marker, `gate_id` NULL, so no schema change). Typed refusals: collision (naming the slug), non-curator, non-active, slug grammar/oversize, no-op, and the family bound on the TARGET family. A typed old-slug pointer `pok_slug_renamed` names the new slug; the old slug is free for reuse only after the row has left it.
- **`pok_gate_answer` answer classifier:** now leading-verb + first-token-only, which fixes the 2026-12-19 mis-declines where a CONFIRMATION that merely quoted a negated clause was declined. The accepted vocabulary is listed in the tool help text; the never-default-to-accept rule is unchanged.
- **Write-gate durability-bar prompt tightening (v1; semantic enforcement stays OFF / shadow only):** measured against 120 recently accepted rows (agents-ensemble project, newest-first) with the committed read-only harness `scripts/pok/pok_gate_rolling_state_replay.py` — false-refusal rate **0.83 % (1/120, pass 1)** and **0.00 % (0/120, repeat pass)**, both inside the 2 % bar, so no further tuning was made. Evidence: `.agents/shared/planning/sonic-team/pok-store-tooling/evidence/`.
- **Release:** stage-only, NOT promoted; the semantic enforcement switch remains OFF and the `limits.pok_family_max` default tier is 6 (managed key documented above). This cut touches the 4 version files, `CHANGELOG.md`, and one stale tool-count test pin (`272 -> 282` — the pin was already stale at base; +1 for the new `pok_reslug` tool); no migration delta from this module.

## [v0.32.96] — 2026-12-19

### Slot cut 0.32.93 -> 0.32.96 — critical-notes cap cure, CORS wildcard guard, slot hygiene

- **critical-notes fix:** `project_cn_add` at the 200-ACTIVE cap now refuses with the sanctioned cure ladder — (a) supersede a FIXED row (fixing sha + test/measurement) or a SUPERSEDED row (carrier id) via `project_cn_supersede` (append-only, frees a slot); (b) NEVER evict or close an OPEN or UNKNOWN defect to make room; (c) otherwise request a curator pass; (d) pins have their own cap — and names NO stored row. The eviction-candidate list is dropped; `_eviction_candidates()` removed; module docstring, `project_cn_add` docstring + `_full_doc_`, and the docs/usage.md Cap line synced.
- **CORS fix:** `AuthConfig` now refuses wildcard-every-origin entries in `auth.allowed_origins` while auth is ON, because the daemon CORS mount keeps `allow_credentials=true` (CWE-942 config guard). Pure helper `_wildcard_any_origin_entries` in daemon/config.py, called with allow_credentials=true immediately after the Row-5 empty-list refusal and inside the enabled-gated section (auth OFF stays byte-identical); `daemon/api.py` untouched.
- **slot hygiene:** v0.32.94 and v0.32.95 are superseded slots whose tags are pushed and immutable — v0.32.94 was never staged (stage refused reason=non-tip-tree); v0.32.95 was staged WITHOUT a version-slot cut (its binary self-reports 0.32.93) and must NEVER be promoted. The release vehicle is v0.32.96.
- **release:** stage-only, no promote; this cut touches only the 5 version files; no migration delta from this module.

## [v0.32.93] — 2026-12-19

### Auth session auto-refresh — daemon `POST /api/auth/refresh` + SPA proactive timer & single-flight 401 refresh-retry

- **Daemon:** new `POST /api/auth/refresh` (auth-self router; public-probe tagged by EXACT template `/api/auth/refresh`). Fail-closed session validation (`401 AUTH_REQUIRED` on missing/expired/invalid cookie); the EXISTING C1 CSRF predicate when it applies (Origin/Referer present): origin comparator -> `403 CSRF_ORIGIN_MISMATCH`, then REQUIRED `x-csrf-token` echo vs the readable `ensemble_csrf` cookie -> `403 CSRF_TOKEN_MISMATCH` (machine lane with no Origin/Referer stays exempt per the existing predicate). Success: UNCONDITIONAL DB expiry extension (`AuthSessionRepository.extend_session` — never the min-interval-gated `renew_sessions`), fresh `ensemble_sid` + `ensemble_csrf` cookies with `Max-Age=auth.session_ttl_seconds`, `/me`-shaped `{subject, scopes, auth_method, expires_at}` body carrying the NEW expiry, and ONE `[AuthAudit] event=session_refreshed subject=<subject>` line (subject only, no cookie values). The CSRF origin-policy derivation was extracted to module-level `build_csrf_origin_policy` (middleware delegates — behavior-identical); every OTHER route's CSRF semantics (only-when-present `x-csrf-token`, OD-15) are unchanged.
- **Frontend:** `AuthRefreshService` — single-flight `POST /api/auth/refresh` (one shared in-flight promise; `x-csrf-token` read from the `ensemble_csrf` cookie at CALL time). `SessionService` — proactive refresh timer at `expires_at - 60s` skew (5 s floor; re-armed per refresh; hidden-tab pause via `visibilitychange`, past-due visible resume refreshes immediately). `authRedirectInterceptor` — 401 on `/api/**` (non-auth-surface) -> single-flight refresh -> retry ONCE; replay-401 or refresh failure -> the existing one-shot login redirect with return URL; `/api/auth/**` stays loop-guarded.
- **Unchanged by design:** `auth.session_ttl_seconds` (8h live) and `auth.sliding_renewal` (OFF) are NOT touched; no auth-default changes; no new npm deps; no schema migration (migration delta v0.32.92..v0.32.93 = 0 files).
- **Release:** version-slot cut only — this entry plus the 5 version files (`daemon/__init__.py`, `pyproject.toml`, `uv.lock`, `tests/test_api.py`, `CHANGELOG.md`). Stage-only; no promote. Promote inherits the release-line queue condition (halt-for-human, per commission fence) — not this feature's own gate.

## [v0.32.92] — 2026-12-19

### RE-DISPATCH #1 re-cut — supersede the staged, non-promoted v0.32.91; the v0.32.91 tag is retained as the immutable audit record

- **Why this cut exists:** v0.32.91 was STAGED but not promoted, and the RE-DISPATCH #1 fix commits post-date that stage. A pushed tag is immutable — v0.32.91 is never re-cut — so the fixes land as a fresh slot, v0.32.92. The v0.32.91 tagged tree is NOT altered.
- **Feature statement (unchanged, still holds):** public live views accept `?passcode=XXXX` on any passcode-gated public view, and `view_write` / `view_qa_publish` / `view_link` / `board_link` return their `Public URL:` line with `?passcode=XXXX` appended — verified by the SAME gate verify as the form POST (same row, generation and lockout counters), grant cookie + 303 to the same URL without the query string on success, wrong param -> gate form + same wrong-attempt counter (10-strike lockout), missing param -> gate form, passcode never logged or echoed.
- **SUPERSEDE / DISPOSAL of v0.32.91 (house precedent):** v0.32.91 was staged-not-promoted and is superseded by this cut. The staged `releases/v0.32.91` dir is DISPOSED (its sidecars preserved out-of-tree under `/tmp/v03291-sidecars-preserved-<ts>/`); the LOCAL `v0.32.91` tag is DISPOSED; the REMOTE `v0.32.91` tag (90a6b72c...) is RETAINED as the immutable audit record; the v0.32.91 stage tree is owned by the ceremony lane. The v0.32.91 tagged tree is not altered.
- **RE-DISPATCH #1 fix (a) — `view_link` return shape:** `view_link`'s return block was mis-indented into the locked branch so a normal mint returned `None`. Dedented so the labeled shape (`Public URL: ...?passcode=<code>`) returns unconditionally, with a new unlocked-result test pinning it.
- **RE-DISPATCH #1 fix (b) — re-baseline record:** the `module_level_inputs_a_base.json` re-baseline record now lists the third changed leaf (`create_view_write_tools` `path.description` — stale catch-up at base) and notes it.
- **RE-DISPATCH #1 fix (c) — record-claim corrections (HANDOFF only):** the auth `[AuthAudit]` log emits the sanitized `return_to` RAW (`?passcode=...`, not URL-quoted — `_quote` feeds only the `Location`). Redaction still holds via the `=` form. No code change; documentation only.
- **Release:** version-slot cut only — this entry and the 5 version files (`daemon/__init__.py`, `pyproject.toml`, `uv.lock`, `tests/test_api.py`, `CHANGELOG.md`). No tag is cut by this lane — the integration lane cuts and pushes the tag. The remote `v0.32.91` tag is retained as the immutable audit record and is not touched.

## [v0.32.91] — 2026-12-19

### Public live views accept the passcode as a query parameter — `?passcode=XXXX` on any passcode-gated public view; the share-URL tools return the public URL with the parameter appended

- **What changed:** a passcode-gated public view can now be unlocked with a `?passcode=XXXX` query parameter on the view URL itself, instead of posting the gate form. This applies to every passcode-gated public view: `view_write` reports, `view_qa_publish` Q&A pages, `view_link` roots, and the public board.
- **Same gate verify, not a second one:** the query parameter is verified by the SAME verify path as the form POST — the same passcode row, the same generation, and the same lockout counters. On success the request sets the grant cookie and 303-redirects to the same URL WITHOUT the query string (the passcode does not survive into the redirected URL).
- **Failure behaviour is unchanged:** a WRONG parameter renders the gate form exactly as today and increments the SAME wrong-attempt counter (the 10-strike lockout is shared with the form path; a row that is already locked stays locked). A MISSING parameter also renders the gate form as today. The passcode is never logged and never echoed back.
- **Tool output:** `view_write`, `view_qa_publish`, `view_link` and `board_link` return their `Public URL:` line WITH `?passcode=XXXX` appended, so the URL that is returned can be shared as-is. The separate `Passcode:` line is unchanged, the always-passcode contract is unchanged, and the `Authenticated URL:` line still carries no passcode parameter.
- **Release:** version-slot cut only — this entry and the 5 version files (`daemon/__init__.py`, `pyproject.toml`, `uv.lock`, `tests/test_api.py`, `CHANGELOG.md`). The feature itself is carried by the passcode query-parameter commission's own modules. No tag is cut by this lane — the integration lane cuts and pushes the tag.

## [v0.32.90] — 2026-12-18

### Re-issued stage-only cut — v0.32.89 content + the views-wrapper allow-list fix; manifest `rollback_safe=true` (no promote)

- **Why this cut is re-issued:** re-issued so the manifest can carry `rollback_safe=true`: the live→.90 delta's three migrations are additive (CREATE TABLE IF NOT EXISTS only; DOWN drops only the new table) — ADR-035 author knob asserted by the front door, 2026-12-18. The earlier cuts `v0.32.88` and `v0.32.89` remain staged but unpromotable (`rollback_safe=false`).
- **The views wrapper:** the `ensemble-views` wrapper admits `ENSEMBLE_LIVE_VIEWS_EXTERNAL_BASE_URL` (unit-owned; the shared `.env` is the main's lane) — without it the sidecar's passcode POST 403s (D1b/E6). The change was reconstructed from the devops PREP spec (the prepared diff artifact was not reachable on this host); `bash -n scripts/systemd/ensemble-views` passes and the file's sha256 after the edit is `38ad93e7…` (the PREP's expected `fdddffa9…` prefix is NOT reproduced).
- **Migration delta (live→v0.32.90): exactly three ADDITIVE migrations** — `20261217_120000_create_disk_watchdog_lane_state.sql`, `20261217_120100_create_disk_watchdog_notice.sql`, `20261218_120000_create_instance_todo_graphs.sql`. Each UP is `CREATE TABLE IF NOT EXISTS` only; no ALTER; no DROP of any pre-existing object; each DOWN drops only its own objects (the notice file also creates two `IF NOT EXISTS` indexes on its own new table and drops only those). **The delta baseline is LIVE `v0.32.86`, not the previous tag.** This lane adds no migration.
- **v0.32.87 content — ari skill `resource-threshold-response` manifest `auto_load` flip + its two durability-guard suites** (merges `8dce9b12c` + `3933eefdf`, bump `4e695383a`, merge `ad621e179`): the v0.32.87 entry below is the source of truth for wording and gate references (`tests/unit/test_ari_manifest_autoload_off.py` 5 passed; `tests/unit/test_ari_autoload_durability.py` 10 passed). The flip is a DURABILITY GUARD: live behaviour is unchanged by it (the W4 same-version re-seed guard).
- **Sidecar `/notify` message-lane fix** (merge `96a2d73a1`, product tip `5be910205`): the typed door enqueues through the shared `enqueue_message_job` instead of spawning, with a per-view cap of 5/h and dedup. Gate reference: `.agents/tester/RESULTS/2026-12-17-sidecar-notify-message-lane-gate.md` (product legs PASS at `5be910205`; unit A2 264/264; the N=10 scale legs FAIL their in-budget contract under the 300 s pack cap — the ~30 s dispatch cadence between creator wake turns; Tier-2 whole-tree regression GAP, Tier-1 blast radius PASS with net-new = ∅).
- **Durable per-instance todo store** (merges `32a15bc1d` / `03684ed6f` / `76eb41be1`): the v0.32.88 entry below is the source of truth. Gate reference: `.agents/shared/planning/sonic-team/todo-db-persistence/HANDOFF.md` and the `todo_graph_pg_test` row in `.agents/tester/PACKS.md` (2026-12-18 @ `55e8aa4d7`, 6 passed, GREEN).
- **Tool-pairing empty-id hardening** (merge `e1584466a`): the v0.32.89 entry below is the source of truth. Gate references: `.agents/tester/RESULTS/2026-12-18-tool-pairing-empty-id-gate.md`, `...-post-merge-leg.md` (VERDICT PASS at `e1584466a`) and `...-T15-reviewer-verdict.md`.
- **Also in range, not named by the commission brief:** the disk-cleanup-v2 / disk-watchdog trigger-matrix lane. It landed on `latest` by FAST-FORWARD (so it has NO merge commit) and OWNS two of the three migrations above (`…_lane_state`, `…_notice`). Planning artifacts: `.agents/shared/planning/disk-cleanup-v2/design.md` and `plan.md`; commit `d27c08bdf` (docs) is in range. In-tree evidence: `docs/guidelines/guideline-disk-watchdog-trigger-matrix.md`, `docs/runbooks/disk-watchdog.md`, `tests/unit/services/disk_watchdog/`. Gate reference: not recorded in-tree.
- **Already in live, NOT delta content:** the Angular Q&A SPA (merge `49d92c366`, integrated by `9bc149115`) is an ANCESTOR of live `v0.32.86` and is carried by the artifact; the POK-gate portability/registration and embedded-stream fixes are the v0.32.85 / v0.32.86 entries.
- **Release:** stage-only cut. This cut adds only the wrapper-fix commit plus the 5 version files (`frontend/package.json` stays `0.0.0`). Manifest `rollback_safe=true` (the three additive migrations above). No promote — the ceremony is the user's.

## [v0.32.89] — 2026-12-18

### Tool-call / tool-result pairing hardening — empty-id tool_calls are re-id'd and answered (semantics (c)); two boot-time switches, default ON

- **What changed:** `daemon/graph.py`, `daemon/tool_pairing_history.py`, `daemon/llm_error_classifier.py`. An assistant message whose tool_calls carry empty/falsy ids (the provider shape that strands a `ToolMessage` without a partner) is healed IN PLACE: every empty-id call is RE-ID'd to a provider-shaped `call_`+24-lower-hex id on the SAME `AIMessage` (no `model_copy`), a provenance marker records the FINAL minted ids, the matching `ToolMessage` is MOVED into the adjacent block (move-not-mint — a carried TM keeps its id, never re-minted), and a stray `ToolMessage` is re-id'd or dropped (`dropped_stray_ids`, not `removed_message_ids`). The classifier recognizes the pairing-error family on the bare `openai.APIError` channel and triggers the reactive heal; the pairing block sits after the usage-limit/transient classes and before the terminal raise.
- **Switches (boot-time, default ON):** `ENSEMBLE_TOOL_PAIRING_REID_EMPTY_IDS=1` (SW1 — the re-id + answer) and `ENSEMBLE_TOOL_PAIRING_SIGNATURE_FAMILY=1` (SW2 — the normalized pairing family). Both resolve at BOOT: a refusal needs a daemon RESTART, not a flag flip. OFF restores today's blindness for the five disclosed behaviours (probe CLEAN on a phantom-only history; no synthetic id minted; no `ToolMessage` moved into the adjacent block; W4 leaves the falsy id untouched; the terminal re-raise on a pairing body) — the ONE additive diagnostic under OFF is the ungated harvest WARN; N4 additionally fails LOUD on a MALFORMED SW2 value (boot-resolved; a booted daemon never reaches it).
- **Switch-independent invariant (D50):** after assembly the outgoing list carries NO duplicate message ids after the sentinel (keep first) — enforced under BOTH switch states (a correctness fix, not a gated feature): re-id'd entries are substituted into the prefix by `.id` (position-preserving), only entries ABSENT from the prefix are appended.
- **Classifier family R1–R4 — PROVISIONAL:** the normalized pairing family runs on the bare-`openai.APIError` channel ONLY and ships marked PROVISIONAL — the three provider literals were NOT live-captured (P0 `U2 capture: NOT OBTAINED`; zero hits across six daemon log files, Dec 15–16). The UNGATED harvest WARN (`[LLM] Tool-pairing harvest (unmatched tool-ish body):`, ≤300 chars — the one instrument that can close the capture) is broadened to redact hyphen-bearing values (e.g. `sk-live-…`) while narrowing its false-positive class.
- **Channel limitation (disclosed, a follow-up):** the 400 channel (`BadRequestError` branch in `daemon/llm_error_classifier.py`) keeps its four pinned literals BYTE-UNCHANGED — a 400-channel body carrying one of the three NEW literals stays TERMINAL (no `ToolPairingInvalidError`, no reactive heal). The `ValueError` 200-body channel is KNOWN NON-COVERED by both the family and the harvest.
- **Two no-hop persistence sites (by design):** the heal is applied to the pre-terminal-repair re-invocation payload (I5, the W1 full-history heal) and at the post-compaction pre-heal (CLE reactive compaction) but is NOT persisted there — one-dispatch convergence at those sites is CONDITIONAL on compaction preserving the phantom's message id (SC4).
- **Canary (U1): ACCEPTED** — one minimal request through the dev proxy config with a leading user turn, a declared `tools` array (`ping`), one assistant `tool_call` id `call_<24 lower hex>` and the matching `tool` message returned HTTP 200 (`finish_reason: stop`), no pairing-family 400. (The user-less two-message shape is provider-illegal — `upstream_error_code 1214`, structural, INCONCLUSIVE ×3 — amended per D48.)
- **Deliberately absent:** H3 (duplicate-TM keep-first), probe legs L2/L3, Shape-B declaration de-duplication, the third stub text, the Watchover send probe, and the B8 fix (pinned, not fixed — the stale-sentinel `ValueError` pin passes; a pre-existing defect). Within-message unique declarations and duplicate-`ToolMessage` blocks are NOT enforced on the persisted history (SC1(iii) PARTIAL): the Shape-B double-declaration is only made LOUD by family R1, not fixed.
- **Tests:** two pre-existing classifier tests renamed/retyped for the lane's ids; at the merge tip `e1584466a` the scoped post-merge leg is GREEN (lane suites 234 passed; the merged classifier file 127 passed; config + switch pins 93 passed; the 9-file base-differential corpus 222 == 222, byte-identical to base). Reviewer APPROVED at the gate tip; tester gate PASS (re-gate addendum). The OFF leg is LANE-SUITE SCOPED — no whole-tree OFF identity is claimed.
- **Release:** stage-only cut — this bump adds only the 5 version files (`frontend/package.json` stays `0.0.0`). `rollback_safe=false` explicit: the SQL-migration delta v0.32.86 (LIVE) .. v0.32.89 is NOT empty — three ADDITIVE migrations from other lanes landed on `latest` under this slot (`20261217_120000_create_disk_watchdog_lane_state`, `20261217_120100_create_disk_watchdog_notice`, `20261218_120000_create_instance_todo_graphs`); this lane itself adds NO migration. No promote — the ceremony is the user's. `v0.32.88` is not re-cut.

## [v0.32.88] — 2026-12-18

### Durable per-instance todo store — DB is the source of truth, RAM is a cache

- **What changed:** the per-instance todo store (11 todo tools + 11 HTTP todo endpoints + terminate clear) is now backed by a new additive table `instance_todo_graphs` (one row per instance: `instance_id` PK, `graph` JSONB — the frozen 7-key node list, `version` CAS counter, `updated_at`). `PersistentTodoManager` (`daemon/services/todo_store.py`) wraps the pure in-memory `TodoGraphManager`: committed-before-ack, cache-miss rehydration, one per-instance `RLock`, optimistic `version` CAS across processes (retry-once on conflict), no-op calls commit nothing, fail-loud `TodoStoreUnavailableError` / `TodoStoreConflictError` (routes: 503 / 409 `TODO_STORE_CONFLICT`; tools: typed `ERROR:` strings). Todo state now survives daemon restart / OOM.
- **Contract unchanged:** tool names, args, return strings, HTTP success shapes and the frozen 7-key SSE node schema are untouched; `agents/**` prompts not edited. Every route/tool todo call runs off the event loop via `db_offload` (`asyncio.to_thread` for the terminate clear).
- **Keying unchanged:** the store is keyed by the owning instance's own row id (verified at the spawn/restore wiring). The POK note claiming tree-root `context_key` keying is a drift, not code (documented in the handoff).
- **Schema:** additive only — `daemon/migrations/versions/20261218_120000_create_instance_todo_graphs.sql` (unique prefix; DOWN drops only the new table); PG materialization via `SQLModel.metadata.create_all` with the model registered before `create_all` in `daemon/manager.py`; proven on a real PG boot fixture.
- **Release:** stage-only cut; `rollback_safe=false` explicit (migration delta v0.32.87..v0.32.88 is non-empty). No promote — the ceremony is the user's. `v0.32.87` is not re-cut.

## [v0.32.87] — 2026-12-18

### Ari skill `resource-threshold-response` — manifest `auto_load` flipped OFF (DURABILITY GUARD; live behaviour UNCHANGED by this release)

- **What changed:** `agents/ari/skill-set.yaml` — the ari entry for `resource-threshold-response` flips `auto_load: true -> false`. The manifest `version` stays `"1.3.3"`, and the skill BODY (`agents/ari/skills-template/resource-threshold-response.md`) is NOT touched — its frontmatter still reads `version: 1.3.3` / `auto_load: true`, because that frontmatter line is lineage-pinned verbatim by three fixture captures (`tests/fixtures/resource_threshold_response/v1.2.2.md`, `v1.3.1.md`, `v1.3.2.md`). The manifest-vs-frontmatter divergence is INTENTIONAL and load-bearing, not drift.
- **Why this is a durability guard:** the manifest's `auto_load` is the value the seeder writes onto the `skill_bank` row ONLY when the manifest version is STRICTLY HIGHER than the bank's stored `template_version` (`daemon/services/skill_seed_service.py:436` — the W4 version guard: same version = skip, lower = skip). Holding the manifest at 1.3.3 with the flag OFF means the NEXT content bump re-seeds the row carrying `auto_load=false` — a later bump can no longer silently re-enable auto-load, and a bank-side flip made at runtime is never reverted by a same-version seeding pass.
- **HONEST — live behaviour is UNCHANGED by this release.** The flip is INERT for the live `skill_bank` row: the row is already at `template_version 1.3.3`, and a same-version re-seed is skipped by the W4 guard, so this change rewrites nothing live. Ari's runtime auto-load behaviour changes ONLY when (a) this release is promoted AND the row is re-seeded at a HIGHER version, or (b) an operator flips the bank row directly. Promoting v0.32.87 alone changes nothing observable in Ari — no claim of live behaviour change is made here.
- **Two new guard suites land with it:** `tests/unit/test_ari_manifest_autoload_off.py` (5 nodes — post-change pins: manifest `auto_load is False` and `version == "1.3.3"`, skill-body frontmatter untouched on both lines, and the manifest/frontmatter divergence asserted as the contract) and `tests/unit/test_ari_autoload_durability.py` (10 nodes — four durability properties against SYNTHETIC manifests plus an in-memory bank repo: a higher-version re-seed carries `auto_load`; a same-version re-seed leaves the row byte-untouched; no collateral to other agents' rows; `SkillRepository.get_auto_load_skills` has no production callers, so the per-agent bank query is the single decider). Both are DB-free (an explicitly constructed `sqlite:///:memory:` engine) and path-fenced (`tmp_path` or the imported module's own `__file__` — never `$HOME`, never an install directory).
- **Measured:** `tests/unit/test_ari_manifest_autoload_off.py` -> **5 passed**; `tests/unit/test_ari_autoload_durability.py` -> **10 passed**; the version pin `tests/test_api.py::test_health_check` -> **1 passed** at the new `0.32.87` literal.
- **Scope:** the release cut is three commits — the manifest flip (+ its pin suite), the durability guard suite, and this version bump. This bump itself adds only the 5 version files (`pyproject.toml`, `daemon/__init__.py`, `tests/test_api.py`, `uv.lock`, `CHANGELOG.md`); no `daemon/**` runtime file was modified beyond the `__version__` literal, and `v0.32.86` is not re-cut.

## [v0.32.86] — 2026-12-17

### POK-gate evidence-layer FOLLOW-UP — the new pack's RED path is reachable again (TEST-ONLY; runtime unchanged)

- **Fixes the reviewer's one blocking finding in the v0.32.85 pack** (`test/packs/sonic_pok_gate_embedded_stream_migration_unit_test.sh`): the phase-2 pytest run sat behind an active `set -e`, so on any RED run the script aborted at the timeout line before `RC=$?` / `cat "${LOG}"` — the `RESULT: TIMEOUT` branch, the passed-count pin and `RESULT: FAIL (rc=…)` were unreachable and the log was deleted by the cleanup trap. The phase-2 `timeout … pytest` is now wrapped in `set +e` / `set -e`, matching the house idiom (`bash_spawn_reaper_feature_test.sh:85-90`) and the script's own phase-1/self-test legs; `-p no:cacheprovider` is added to the collect and run pytest invocations.
- **RED-path proof at the new tip:** with the M-1 needle removed from `daemon/services/pok_gate.py` the pack prints the pytest log and summary (`6 failed, 14 passed`) and reaches `RESULT: FAIL (passed=14 != 20)`, exit rc=1; source restored byte-identically (sha256 `813aa330…` pre==post), tree clean.
- **GREEN at the new tip:** pack -> `IMPORT GUARD: PASS` / `COLLECTION GATE: PASS (20 nodes)` / `20 passed` / `SELF-TEST: PASS` / `RESULT: PASS (20 passed, rc=0)`; `bash -n` clean; 15-file gate set **731 passed / 1 failed / 0 errors** (the single failure is the pre-existing `test_pok_gate_answer_is_in_known_tool_names` tool-count pin).
- **No change to the test module or runtime:** diff `762069c9c..cedd1e100` = 1 file, +4/−2 (the pack script only); this bump adds only the 5 version files. `v0.32.85` is not re-cut.

## [v0.32.85] — 2026-12-17

### POK-gate embedded-stream evidence layer — portable again and gate-verifiable (TEST-ONLY; runtime unchanged)

- **Repairs the v0.32.84 evidence-layer defect.** `tests/unit/test_pok_gate_embedded_stream_migration.py` hardcoded the dev worktree `/home/nea/ensemble-src-wt-els-pokgate-fix1` (subprocess cwd, `PYTHONPATH`, the `pok_gate.py` path) and opened that path at MODULE scope, so once the Close Gate deleted that tree the module raised `FileNotFoundError` at COLLECTION in every other checkout — all 20 nodes dead, including in the staged release tree. The repo root and the source path are now derived from the module under test (`Path(pok_gate.__file__).resolve()`), cwd/`PYTHONPATH` are runtime-derived, and the source read moved into a function-scoped fixture. No absolute literals remain.
- **Gate-verifiable now.** The module had no `.agents/tester/PACKS.md` row and no pack script, so a dead collection never went RED in the gate. New pack `test/packs/sonic_pok_gate_embedded_stream_migration_unit_test.sh` (fail-loud interpreter, per-variable DB scrub, explicit `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0`, realpath import guard, mktemp scratch, dual-layer timeout) pins EXACTLY 20 collected / 20 passed and carries a self-test leg proving a defect-class module goes RED.
- **Behaviour preserved; runtime unchanged.** All 20 node IDs are identical to v0.32.84 (AST diff 20/20, same order); the M-1/M-2 needles are byte-identical; the transient patch -> restore of `daemon/services/pok_gate.py` stays sha256-verified. Nothing under `daemon/**` was modified except the `__version__` literal of this bump.
- **Measured in fresh trees, not the dev tree.** At the raw v0.32.84 tag the module is uncollectable (`711 passed / 1 failed / 1 error` on the 15-file gate set; 20 defs uncollectable); on the merged tip the pack reports 20 collected / 20 passed and the same gate set reports `731 passed / 1 failed / 0 errors` (the one failure is the pre-existing `test_pok_gate_answer_is_in_known_tool_names` tool-count pin). Mutant legs re-run on the merged tip, each RED then byte-identical restore: M-1 (2 failed), M-2 (1 failed), drop-the-header (2 failed), never-logs (8 failed), never-cancels (4 failed).

## [v0.32.84] — 2026-12-17

### Embedded LLM streaming engine — FIX-1: M1 truncation semantics restored on the production judge path

- **Fixes the v0.32.83 defect (SUPERSEDED-DEFECTIVE — do not promote v0.32.83).** The migrated judge path rode the engine's `validate_llm_response` Check 1, which raised ``LLMResponseValidationError`` whenever ``finish_reason == "length"`` — transient-classified, so the facade burned its retry budget and re-raised, and the POK gate classified ``llm_error``: a COMPLETE parseable verdict was refused (the 128-live-refusals defect) and an unparsable one never reached the M1 ``truncated`` classification or its escalated retry. The snapshot sites lost truncated-but-parseable content (search fell back to rerank order; trigger queries returned ``[]``).
- **Source suppression (not catch-after):** ``check_truncation: bool = True`` is threaded ``validate_llm_response`` (gates Check 1 ONLY; Check 2 malformed tool calls and Check 3 empty unchanged) → ``classify_llm_errors`` → ``ChatFailoverBinding`` / ``wrap_langchain_failover`` → ``stream_text``. Default ON — graph, compaction, title-gen, memoir and skill callers are unchanged. The POK judge, snapshot search and snapshot embedding pass ``check_truncation=False`` for raw-SDK parity (no retry burn, no wall-clock starvation of the escalated retry).
- **pok_gate:** ``shape_sink`` is content-free again (``content`` / ``reasoning_content`` live only in the ``JudgeAnswer``); ``_call_judge_with_retry`` untouched.
- **Tests (real wire, no scripted seam):** length + parseable verdict ACCEPTED on attempt 1 (1 request); length + unparsable → ``truncated`` → escalated retry (JSON-only clause + max_tokens 16384) → ``POKGateUnavailable("truncated")``; length + both-empty → ``truncated``; empty → ``llm_error``; snapshot: LLM-picked order wins over rerank fallback, trigger queries parsed (1 request each). Mutants that re-break M1 go RED (restore byte-identical → GREEN). Unit pack 113 nodes PASS; merged-tip gate run 731 passed / 1 pre-existing base-red.

## [v0.32.83] — 2026-12-17

### Embedded LLM streaming engine — the last 3 non-streaming call sites, cap cancellation, observability

- **The last 3 non-streaming embedded LLM call sites now ride the shared streaming engine** (``daemon/services/embedded_llm_stream.py::stream_text``): ``snapshot_search_service::_chat_call`` (``_llm_select``; total cap 45 s = today's facade wall, per-attempt 600 s = today's SDK default, retry 3/2, SDK retries off), ``snapshot_embedding_service::_do_chat_call`` (trigger-query expansion; same knobs, temperature 0.7, failover backup plumbed), and ``pok_gate::_house_llm_call`` (write-gate judge; per-attempt ``min(timeout_s, remaining)``, strict ``total_cap_s = remaining``, ``cancel_grace_s=0``, retry-once and M1 shape classification unchanged; ``response_id`` is now the aggregated LC message id).
- **Observability:** one content-free INFO line per helper call — ``[EmbeddedLLMStream] site=… model=… duration_s=… outcome=ok|timeout|total-cap|http-error|empty``.
- **Cap-cancellation:** on total-cap expiry the helper CANCELS the in-flight response (thread-local ``StreamCancelScope``; ``registry.claim`` → ``sock.shutdown(SHUT_RDWR)``; ``response.close()`` fallback) instead of abandoning the worker thread; ``cancel_grace_s`` knob (default 2.0; 0.0 = no exit wait); a cancelled scope fails fast before sending a retry request.
- **Tests:** unit pack 108 nodes (was 28; the watchdog suite is now a pack target), wire pack unchanged and PASS; new migration suites (snapshot 7, pok_gate 17); drop-the-header mutation legs RED→GREEN on all three sites; never-logs / never-cancels / skip-shutdown mutants RED→GREEN.

## [v0.32.82] — 2026-12-16

- v0.32.80: test(packs): harden sonic_embedded_llm_stream_wire_unit_test (0-byte BACKUP restore guard + SCRUB reachability probe); no production change

### Added — the disk watchdog: a two-sample disk-metric + alert + reclaim-trigger service

- **THE SERVICE.** A lifecycle-owned disk watchdog (sampler -> two-sample evaluator -> fences -> actuation -> alerts -> liveness) arms at daemon startup. The sampler ticks statvfs every ``limits.disk_watchdog_sample_interval_s`` and persists each sample; the evaluator fires ONLY on a sustained (two-sample, span >= ``sustain_s``) breach — one spike never dispatches. Retention prunes samples older than 7 days on a daily tick cadence.
- **THE RECLAIM TRIGGER (K4(a) binding).** THE DAEMON EVALUATOR IS THE ONLY AUTHORISER of a reclaim dispatch. A sustained verdict mints a one-shot capability token; the actuator verifies AND burns it, reserves a rule-6 anchor (at most ONE lane per 24 h per population, kind-agnostic) BEFORE the enqueue await, and dispatches through the daemon's own in-process JobQueueService (``kind=disk-cleanup`` -> maintenancer, ari fallback). The CLI detector is suppress-only: it may refuse a run, it may never authorise one.
- **DISPATCH SETTLEMENT IS OUTCOME-DRIVEN.** Enqueue is shielded and settled by the inner future's own completion: a landed lane is stamped and announced EXACTLY ONCE; a provably failed enqueue voids the reservation and re-arms the token; an enqueue cancelled AFTER entry is UNKNOWN — the reservation is LEFT STANDING (the 24 h bar holds), the token stays burned, and a CRITICAL alert demands manual verification. Enqueue carries ``idempotency_key=disk-watchdog:{anchor}``; the dispatch receipt carries the REAL used_ratio/avail telemetry.
- **FENCES.** Rule 6 (24 h/population, kind-agnostic) + rule 3 (kind-filtered in-process census read via the daemon's own repositories + pool — no DSN, no --allow-db, no subprocess census). An UNKNOWN census REFUSES (silence is never "none"); an UNREADABLE backstop identity scan REFUSES to mint a second row.
- **THE BACKSTOP SCHEDULE (system-owned).** An hourly system-owned schedule row — identity by ``config.system_key``, never the label; a label squatter is reported, never adopted — reads the published sustained-breach gauge. System-owned rows refuse agent cancel AND generic ``/api/sources`` writes (name/config/autostart) through the SAME service-layer guard; the only override is the daemon env. Adoption RE-ASSERTS the canonical contract, repairs drift, and resets a stopped row to ``starting`` so the boot filter never skips an "ensured" row.
- **LIVENESS + ALERTS.** Three gauges publish unconditionally (up, last-sample-age, sustained-breach). A blind sampler (bad mount, no sample) publishes up=0 and ALERTS at boot and per tick; a missing sample age never reads as a healthy 0.0. A degraded config is NEUTRAL (destructive trigger fail-closed, alerting fail-open) and SAYS so. Every alert persists a ``disk_watchdog_alert`` row and reaches the anomaly ledger, the global room and watchers.
- **MIGRATIONS (ADDITIVE).** ``20261213_161500_create_disk_watchdog.sql`` (4 new tables + 4 indexes; DOWN drops only those) and ``20261213_171500_add_source_configs_system_owned.sql`` (ADD COLUMN ``source_configs.system_owned``; DOWN drops only that column). No pre-existing object is dropped, renamed or destructively altered.
- **DISPATCH TARGET HONESTY.** Target resolution is REGISTRY-VERIFIED (a meta.json-discovered row); a missing primary falls back to ``ari`` with an alert NAMING the primary; both missing ⇒ loud refusal before any burn/reservation. The pre-fix resolver returned a target it never verified, and the incident's start failure is NOT a ``NotFoundError`` (no such class exists in the tree — the resolution failure is ``ValueError("Agent not found: …")`` at ``instance_lifecycle.py:1966``; a start failure may also be MCP/tool/team wiring).
- **LANE-OUTCOME WATCHER.** A reclaim lane that never runs is no longer silent: each tick reads the latest IN-WINDOW anchor's JobItem in-process; a ``dead`` row OR any ``done`` row whose ``terminal_reason`` is not ``completed`` (failed / cancelled / aborted / orphan_retired — ``completed`` wins over a stale ``failed_at``) ⇒ the rule-6 anchor is VOIDED with a CRITICAL alert carrying the job's REAL error text (``Task.error``; the DLQ ``reason`` as context; an honest source-missing text when no durable row exists). A post-void 15-minute backoff (restart-durable, ``disk_watchdog_backoff``) refuses the retry so a persistently failing lane is alerted ~4×/hour, not every tick. The age guard is TZ-safe (naive-to-naive, UTC+7-safe); the task error is correlated by ``Task.work_id == job.job_id`` (a reused instance cannot hide it); a lane wedged ``queued``/``active`` beyond 6 h raises a stalled alert. An unreadable row (or no job repository) is UNKNOWN and alerts.
- **MIGRATION DISCIPLINE.** The two migration files apply ONLY through the migration runner (UP/DOWN split). A literal ``psql -f <file>`` would execute the ``-- DOWN`` block too (add-then-drop in one shot) — never run them that way.
- **SETTINGS.** Six operator-only managed knobs (``limits.disk_watchdog_*``), boot-applied; ``cap_ratio < relay_ratio <= 1.0`` is enforced as config validity, and a nonexistent mount degrades NEUTRAL with a loud reason.
- **TESTS.** The disk-watchdog unit suite (201 tests at this tip) plus the sources/system-owned guard suites (48) green; per-ID A/B against the base tree: net-new reds = 0.

## [v0.32.81] — 2026-12-16

### Fixed — the interactive Q&A live-view detail control now opens IN-PAGE (dialog overlay + inline expanded)

- **OVERLAY + INLINE.** The collapsed question detail now opens an in-page `<dialog>` overlay, and the `expanded` state renders the detail inline under the question — both load the detail document as a same-origin iframe (`?embed=overlay`) on `/views/public/interactive/<id>/detail/<ordinal>` instead of jumping off-page. A page with no detail block is unchanged.
- **CSP — ONE DIRECTIVE.** The interactive page's Content-Security-Policy gains exactly one directive, `frame-src 'self'`, appended last after `frame-ancestors 'none'` so the page may frame the same-origin detail document. Every other directive is byte-identical to the pre-overlay posture.
- **TESTS.** `tests/unit/services/test_live_view_qa_render.py`, `tests/unit/routers/test_live_view_interactive_router.py` and `tests/unit/routers/test_live_view_interactive_csp.py` cover overlay/inline/embed-mode rendering and the pinned CSP directive order.

- **NO NEW MIGRATION.** v0.32.81 adds no migration and no schema change relative to v0.32.80.

## [v0.32.77] — 2026-12-15

### Changed — the memoir reflection LLM-call timeout is raised 88 s -> 180 s

- **BOTH COPIES MOVED.** `MEMOIR_REFLECTION_CALL_TIMEOUT_S` (`daemon/services/memoir_reflection_service.py`) and the operative config default `MemoirReflectionConfig.call_timeout_s` (`daemon/config.py`) move 88.0 -> 180.0. The config Field is the value `resolve_reflection_settings()` reads, so moving the module constant alone would have been inert. The persona gate rides the knob by reference and moves with it; poignancy (its own 30 s lane) and every non-LLM bound are untouched.
- **WORST CASE PER CALL IS NOW 362 s** (one attempt per endpoint: 180 + <=2 + 180), which OUTLIVES the 180 s reflection tick budget BY DESIGN — the tick budget is a pre-dispatch check between chunks and never aborts an in-flight call. No budget value, retry policy or backoff changed. The `tick_budget_s` description in `daemon/config.py` is corrected to say so.
- **TESTS.** `tests/unit/test_memoir_v2_reflection_timeout_model.py` is re-specified for the new sizing (per-attempt 180 s; the 362 s total bound is documented as exceeding the tick budget; the `tick_budget_s >= call_timeout_s` invariant is kept at equality).

- **NO NEW MIGRATION.** v0.32.77 adds no migration and no schema change relative to v0.32.76. STAGE ONLY — no promote is performed by this release.

## [v0.32.70] — 2026-12-12

### Fixed — the interactive Q&A write fence is hardened against path aliases and fails closed

- **PATH ALIASES REFUSED.** A non-canonical relative path such as `qa//page.html` or `qa/./page.html` is now REFUSED in both `view_write` and `view_qa_publish`, so a registered interactive Q&A page can only ever be addressed canonically. The fence no longer keys off a raw rel that a caller can alias past the registered entry.
- **FAILS CLOSED.** A raising or absent interactive-service lookup now REFUSES the write instead of skipping the fence. Previously the fence was skipped (and the write proceeded) when the interactive service was absent or its lookup raised; the write path now fails closed to match the serving path.
- **TESTS.** Three new fence tests cover the alias and raise-then-serve cases.

- **NO NEW MIGRATION.** v0.32.70 adds no migration and no schema change relative to v0.32.69. STAGE ONLY — no promote is performed by this release.

## [v0.32.69] — 2026-12-12

### Fixed — the interactive Q&A live-view write path works in a REAL BROWSER (the Q&A page gets its OWN per-page CSP)

- **THE DEFECT (measured before).** The agent-published Q&A page was served under the reports-root CSP `sandbox allow-scripts`, which makes the document OPAQUE: its relative fetch under `/views/public` therefore went out CROSS-ORIGIN with `Origin: null`, so the app-wide CORS middleware refused the preflight with `400 Disallowed CORS origin` (no `Access-Control-Allow-Origin`) and the page showed `Failed to load state`. Protection rested ENTIRELY on the bearer token; the page itself could never talk to its own origin.
- **THE FIX — A REAL ORIGIN, NOT A WIDER GRANT.** The interactive Q&A page is now served under its OWN per-page CSP at the live-views serving surface: `default-src 'none'; script-src 'nonce-<per-request>'; style-src 'nonce-<per-request>'; connect-src 'self'` (plus the operator-declared API origins), `form-action 'none'; base-uri 'none'; frame-ancestors 'none'`. There is NO opaque sandbox, so the relative fetch is SAME-ORIGIN: no preflight, no CORS. The nonce is fresh per request and is substituted into the SERVED COPY only (the file on disk is never rewritten); every other page in the root keeps the ordinary root CSP byte-for-byte.

### Changed — the Q&A page template

- Full-width responsive textarea for text answers; radio/checkbox groups; the recommended option visibly marked; honest save-state labels (`Saving…` / `Saved` / `Failed to save — <reason>`); the Commit button enabled only when every required answer is answered AND saved; typed fields escaped; NO agent-supplied HTML; one static template with a nonce-gated inline `<style>` and `<script>`.

### Added — a write fence

- `view_write` refuses to write or overwrite a path registered as an interactive Q&A page, so agent-authored HTML can never be served under that page's same-origin CSP.

### Added — guidance

- `view_qa_publish`'s description now states the typed-question contract and "do not write HTML for a Q&A view"; a new shipped ari skill `qa-live-view-publishing` (1.0.0).

### Added — a committed browser harness

- `tests/browser/qa_write_path_harness.mjs` + `tests/browser/serve_qa_fixture.py` (a real Chromium CDP proof against a real server).

### Unchanged by design

- The main app's app-wide CORS/auth posture is byte-for-byte unchanged; no app-wide CSP middleware exists or was added.

- **NO NEW MIGRATION.** v0.32.69 adds no migration and no schema change relative to v0.32.68. STAGE ONLY — no promote is performed by this release.

## [v0.32.68] — 2026-12-12

### Fixed — the v0.32.67 handoff's measured table is restated as MEASURED, and the unblock-assertion detector is hardened (reviewer N1)

- **AN EVIDENCE RE-LANDING — NO DAEMON SOURCE CHANGE.** v0.32.68 changes NOTHING under `daemon/` relative to v0.32.67 EXCEPT the version carrier itself (verified: the diff over `daemon/` is ONE line — `daemon/__init__.py`'s `__version__` — and no daemon SOURCE moved, so the fence code is byte-identical). The fence code of v0.32.67 was judged SOUND by the gate's fresh reviewer; what was wrong was its HANDOFF.
- **THE HANDOFF'S MEASURED TABLE HAD ONE FALSE ROW (the reviewer's blocking finding).** The v0.32.67 handoff claimed the fence refuses `…/ensemble_dev?service=…` as unresolvable. MEASURED: it does NOT — libpq's EXPLICIT connection parameter beats the service file, the fence's view is `ensemble_dev`, and the boot is ALLOWED (a dev target, not prod). The row is restated as measured here, and the dependency it rests on is now DECLARED, NOT CLOSED: the service family is safe because (a) a DSN that names NO database is refused (measured on the wire: libpq then sends the service-file default), and (b) libpq's explicit-over-service-file precedence — an UNPINNED libpq rule.
- **THE UNBLOCK-ASSERTION DETECTOR IS HARDENED (reviewer N1).** It now scans INSIDE correction-record blocks, exempts only the first quoted-and-labelled-wrong line of a formally valid block, and catches the paraphrases it used to miss ("hereby commissioned", "the block is removed", "no longer blocked").
- **DECLARED, NOT CLOSED (unchanged).** The MAIN-ENGINE / BOOT-PROBE DIVERGENCE; the trigger-machinery defect (the 90 -> 95.157 % coverage gap); the new refusal class (an unresolvable DSN exits 78 at the fence instead of reaching the connectivity probe) — a behaviour change unverified against a real live DSN; the G8 handoff's 23/107 red figure stays unreconciled.
- **NO NEW MIGRATION.** v0.32.68 adds no migration and no schema change relative to v0.32.67. STAGE ONLY — no promote is performed by this release.

## [v0.32.67] — 2026-12-12

### Fixed — the prod-DSN fence bypass is closed (F2), the guideline's false unblock is corrected (F1), and the G8 handoff carries dated corrections

- **THE PROD-FENCE BYPASS IS CLOSED (review finding F2).** The tier-1 prod-DSN fence read only the URI PATH of `POSTGRES_URL`, so a DSN that carries the database in a QUERY PARAMETER (`…/ensemble_dev?dbname=ensemble_prod`) or in a key=value CONNINFO string (`host=h dbname=ensemble_prod user=u`) evaded it while libpq — the parser the psycopg saver pool uses, and that pool opens FIRST and then runs `saver.setup()` — resolved the DSN to `ensemble_prod`. MEASURED ON THE WIRE (a scratch unix-socket listener reading only the startup packet; synthetic DSNs; no database, no network): the psycopg pool SENT `database=ensemble_prod` for both forms while the fence ALLOWED the boot. The fence now reads EVERY connection-parser view of the DSN THE POOLS READ (libpq through `psycopg.conninfo.conninfo_to_dict`, asyncpg through asyncpg's own DSN parser — the two parsers DISAGREE, so both are read) and FAILS CLOSED (exit 78, a marker naming the reason class only) when a DSN cannot be resolved.
- **THE GUIDELINE NOW SAYS WHAT THE RULING SAYS (review finding F1).** The shipped guideline asserted an unblock for Operation A ("OPERATION A IS NO LONGER BLOCKED ON THE DATA PATH — THE MEASURED EVIDENCE UNBLOCKS IT."), which the front door ruled wrong; it now carries a dated correction record — "OPERATION A REMAINS BLOCKED. THE BLOCK NEVER LIFTED.", the unblock condition is a REAL, NON-DEGRADED measurement, and UNKNOWN may never authorise — plus a NEW PIN that goes RED if the guideline ever asserts an unblock again. §8 also gained the two DECLARED (NOT closed) homes it lacked: the trigger-machinery defect (the 90 -> 95.157 % coverage gap) and the main-engine / boot-probe divergence.
- **THE G8 HANDOFF CARRIES DATED CORRECTION NOTES.** Its fence-family "the fence's view and the connection's view agree" claim was FALSE for the two DSN forms above, and its net-new-reds claim rested on an unnamed base (now named).
- **WHAT THIS RELEASE DOES NOT FIX (plainly).** The MAIN-ENGINE / BOOT-PROBE DIVERGENCE is DECLARED, NOT CLOSED (`daemon/repositories/factory.py:375-382` and `daemon/__main__.py:102` read the resolver only, so under a `POSTGRES_URL` the daemon has two connection targets); the trigger-machinery defect (OPEN ITEM 6) is DECLARED, NOT CLOSED; the fence's asyncpg view depends on a private asyncpg API (pinned by a unit test, and it fails CLOSED if that surface ever changes); an unresolvable DSN now exits 78 at the fence instead of reaching the connectivity probe (both are boot failures, the marker differs).
- **NO NEW MIGRATION.** v0.32.67 adds no migration and no schema change relative to v0.32.66. STAGE ONLY — no promote is performed by this release.

## [v0.32.66] — 2026-12-12

### Fixed — the kingdom-gate G1 cancel-path repair lands on the release line; the record says plainly what this release does NOT fix

- **THE CANCEL PATH OF THE OFF-LOOP WAKE COMPENSATION IS REPAIRED.** Landed by merge (`ba9a73497`: `sonic/kg1-fix2` @ `9c31a55f0` onto `a2347b4e9`, the v0.32.65 release; gated before landing — reviewer `998c09b5` REVIEW: PASS, tester `7cce3288` TEST: PASS). Three blocking defects are closed: a cancelled wake whose enqueue had ALREADY committed was re-pended and delivered a SECOND time (the sweep's group cancel arm now LEAVES the record `delivering` and the recovery leg arbitrates it on the MessageQueue evidence); the stranded-`delivering` recovery re-pended EVERY record with no lease gate (a `delivering_at` lease — `WAKE_DELIVERING_LEASE_S = 120.0` — now gates the only branch that can deliver twice, the re-pend); and a second cancellation could orphan a shielded journal-lock acquire owned by a LIVE pid, wedging the journal lock for the daemon's lifetime (the orphan acquire is now released). Four non-blocking findings close with them.
- **EXACTLY-ONCE IS NOT CLAIMED.** Two at-least-once seams are DECLARED, PRE-EXISTING and OWED — not introduced and not fixed here: an evidence-read failure in the recovery leg falls back to re-pend; a cancel inside the ari-fallback enqueue leaves the head `delivering` with its evidence row under the ari instance, which the lookup never finds. A cancelled wake whose enqueue did NOT commit waits the 120 s lease PLUS up to a 90 s tick before it is re-pended.
- **INHERITED DEFECT — READ BEFORE PROMOTING.** This release is cut from `origin/latest` at `a2347b4e9` (the v0.32.65 release). That base closes only the PERCENT-ENCODING arm of the prod-DSN fence bypass (`0099592ba` / `d78d8a743`: `resolved_postgres_db_name` percent-decodes the POSTGRES_URL path segment). The QUERY-STRING arm is still OPEN: `daemon/ensemble_config.py::resolved_postgres_db_name` reads `urlparse(url).path` and never reads `.query`, while libpq honours a `dbname` in the URI query and gives it precedence over the path — so `POSTGRES_URL=postgresql://u:p@h:5432/safe?dbname=ensemble_prod` fences as `safe` and connects to `ensemble_prod`. **This staged release is therefore NOT promote-ready** until the F2 query-arm repair (job `d63d0b9f`) lands on top of it and passes its own gate.
- **NO NEW MIGRATION.** v0.32.66 adds no migration and no schema change relative to v0.32.65. STAGE ONLY — no promote is performed by this release.

## [v0.32.62] — 2026-12-12

### Fixed — the interactive Q&A live view can actually be created, saved and committed; two defective releases are quarantined

- **THE AGENT SURFACE WAS INERT IN PRODUCTION.** `view-qa` was a privileged category but was never granted (ari's `tools.allow` had no entry), the four `view_qa_*` tools were missing from `DYNAMIC_TOOL_NAMES` and `KNOWN_TOOL_NAMES` (the frozen-binary name universe), and the SAME-PR pin ceremony had not been done: 50 reds in the existing suite at the defective tip. The grant, the four registry entries, the metrics vocabulary bump, the regenerated tool-categories / allow-lists artifacts and every set/count pin landed in ONE commit.
- **THE PAGE NEVER SAVED AN ANSWER.** The daemon-generated page had no `/answer` caller and no input handler, so no answer row was ever written and the commit button could never enable. It now saves each answer through `fetch` with the body-embedded write token sent in a HEADER (never a URL), hydrates from `/state` on reload, and enables commit from the server's `can_commit`. Proven by a real-lane end-to-end test through the public passcode lane (CSP `sandbox allow-scripts`, token extracted from the page body, save -> state -> reload -> 409 -> commit) and by a node-executed page-script test.
- **CREATOR-SIDE HARDENING.** `view_qa_rotate_token` re-renders the served page; `view_qa_notify` really enqueues a creator job and reports the truth; `view_qa_publish` no longer orphans view/question rows on failure and never destroys a pre-existing page; a pack with no required question is committable; the job-enqueuing `/notify` and `/commit` carry a per-client rate limit.
- **Release-slot note.** v0.32.58 and v0.32.59 are QUARANTINED in the stage journal as DEFECTIVE and MUST NOT be promoted. v0.32.60 and v0.32.61 were taken and staged by a concurrent lane while this fix was in flight; both payloads include the defective tip f1535449a, so they carry the two blocking defects above as well — they are REPORTED here, not quarantined by this lane. v0.32.62 is the first slot that carries the fix, and it also carries the kingdom-gate G1/G8 work that landed on latest after the v0.32.59 tip.
- **NO NEW MIGRATION.** v0.32.62 adds no migration and no schema change relative to v0.32.61; the four additive interactive live-view tables introduced by that line are unchanged. STAGE ONLY — no promote is performed by this release.

## [v0.32.60] — 2026-12-12

### Fixed — the event-loop peg is now MEASURED, CACHED and off the loop — and the release says plainly what it did NOT fix

- **THE BLUEPRINT-MATCH CPU CACHE.** The per-match corpus work no longer scales with the corpus. `daemon/services/blueprint_match_cache.py` (new) caches the tokenized BM25 document tokens and the per-trigger embedding norms behind CONTENT FINGERPRINTS (`blueprint_doc_fingerprint`, `trigger_vector_fingerprint`) in two LRU-bounded stores; `daemon/services/blueprint_matcher.py::BlueprintMatcher._score_area` reads the document tokens through `doc_tokens_get` and the trigger norms through `trigger_norm_get` (both fail OPEN — a cache miss falls back to the pre-cache computation, never to a wrong number), and the QUERY-SIDE norm is computed ONCE per match instead of once per candidate. `daemon/services/skill_embedding_service.py::SkillEmbeddingService.cosine_similarity` mirrors the same cached-norm path. Measured on the live-shape benchmark: per-message CPU **-24 % unloaded, -13 % under load**.
- **THE AGGREGATE TOKEN-ESTIMATE CAP.** The estimator's input is bounded at the PAYLOAD level. `daemon/loader.py::estimate_messages_tokens` bounds its input by `ENSEMBLE_TOKEN_ESTIMATE_PAYLOAD_CAP` (default 4 MiB — `_TOKEN_ESTIMATE_PAYLOAD_CAP_DEFAULT`): BELOW the budget the estimate is BYTE-IDENTICAL to the pre-cap count, and ABOVE it the total is a CONSERVATIVE OVER-estimate — a provable UTF-8 byte bound (`daemon/_token_encoder.py::conservative_token_bound`) — so the compaction gate fires EARLY, never late. The previous per-text chunking could never engage for a many-message history: the cap is AGGREGATE by design.
- **THE UPGRADE-JOURNAL LOCK WAIT LEAVES THE EVENT LOOP.** All FOUR wake transitions (pending / delivering / delivered / abandoned) gained async twins in `daemon/tools/upgrade_journal.py` (`mark_wake_pending_async`, `mark_wake_delivering_async`, `mark_wake_delivered_async`, `mark_wake_abandoned_async`) whose wait YIELDS instead of blocking the sweep's loop, while the CAS stays ON the loop; `daemon/services/upgrade_journal_sweep.py::UpgradeJournalSweepService.sweep_wake_records` awaits the off-loop twins at every call site. Measured loop gap under a contended lock: **30 028 ms -> 5.8 ms**.
- **THE COMPACTION ESTIMATE OFF THE LOOP, AND THE 80 % GATE'S SILENT DISABLE CLOSED.** The pre-call token estimate moved OFF the event loop behind the shared bounded executor (`daemon/graph.py::_estimate_payload_tokens_offloop`, called from `_maybe_precall_compact_95`), and the context-usage failure that returned `None` at DEBUG only — SILENTLY disabling the 80 % gate — now fails LOUD and CONSERVATIVE: `daemon/services/instance_messaging.py::_compute_context_usage` warns instead of swallowing, and the gate acts on the conservative over-estimate — early, never late, never not at all.
- **THE BOUNDED OFF-LOAD INFRASTRUCTURE.** `daemon/services/loop_offload.py` (new) is a shared bounded-executor + bounded-queue facility: a dedicated worker pool (`LoopOffloadPool`) pulling from a real bounded submission queue, with NAMED degradations — `slow` / `failed` / `queue_full` (`REASON_SLOW`, `REASON_FAILED`, `REASON_QUEUE_FULL`) — each WARNED and COUNTED, never a silent drop.
- **THE EVIDENCE.** The benchmark harness `tests/benchmarks/bench_event_loop_peg.py` measures the live shape on TWO legs — unloaded and loaded — with a time-to-first-turn metric and a host-load block, so BEFORE/AFTER is comparable both at rest and under load. The runtime-knob analysis (`.agents/shared/planning/sonic-team/kingdom-gate-g1-event-loop-peg/KNOB-ANALYSIS.md` and `docs/runbooks/event-loop-peg-runtime-knobs.md`) answers which knob reduces the cost NOW, without a release: the LIVE per-project DB opt-in, **NO MANAGED key exists**, and the threshold/weight knobs buy **NO CPU**.
- **HONEST LIMITS, STATED RATHER THAN IMPLIED.** The blueprint off-load was MEASURED at ~1.96x the CPU of the same work in a worker thread (GIL contention), so it ships behind a per-consumer switch that is **OFF by default** while the cache fix is live; the harness is loop-GRANULAR and CANNOT reproduce the frozen-at-birth lane shape (it has no dispatch/queue layer) — that gap is RECORDED, not papered over; and the loaded leg's time-to-first-turn improvement is measured at the LOOP level, not as minutes-long queueing.
- **NO MIGRATION, NO SCHEMA CHANGE, STAGE-ONLY.** This release adds no migration and no schema change. It is STAGED ONLY — no promote is performed by this release.
- **Release-slot note.** TWO slots were taken by concurrent lanes while this lane was in flight — v0.32.58 (tag pushed at commit 80aaf1337, the live-view-interactive release) and v0.32.59 (tag pushed at commit f1535449a); this lane's release is therefore v0.32.60, and the content of those two releases is NOT this lane's module set — the tag-to-tag delta against v0.32.59 is this lane's work only.

## [v0.32.57] — 2026-12-11

### Added — the build-provenance facts get a home that outlives the stage tree, and the close gate says VOID-BY-ABSENCE instead of staying silent

- **THE DURABLE STAGE-TIME PROVENANCE RECEIPT.** The release manifest now carries a `stage_provenance` block — `be` and `fe`, each with `git_head`, `git_dirty`, `artifact_sha256`, `build_at`, `build_tool` and `artifact_path` — written at stage time by `scripts/upgrade/stage.sh`. It is the STAGE-TIME RECORD of the build that was promoted, and it SURVIVES the stage tree: the build-provenance sidecars still live only inside the tree (the FE sidecar is deliberately excluded from the payload), so until this release the §4 attestation became unsatisfiable the moment the tree was gone.
- **THE CLOSE-RULE CLAUSE — VOID-BY-ABSENCE.** The attestation now reads the DURABLE RECEIPT FIRST and the SIDECARS SECOND. When the release's build-provenance evidence is absent from BOTH sources, the close of that stage tree is REFUSED (`wt-stage-refuse: … guard=S6 reason=void-by-absence`) and that release's provenance is declared VOID-BY-ABSENCE (`wt-stage-void: …`) — an explicit verdict, never an unstated absence. The refusal fires ONLY when both sources are absent: the receipt alone is enough to close, and the sidecars alone still serve a release staged before the receipt landed. The receipt is the stage-time record and wins over the sidecar (the tree-local copy); a disagreement between them is reported as a provenance defect, never resolved by preference.
- **THE PROVENANCE REGISTER — v0.32.56 IS VOID-BY-ABSENCE.** The new register in `docs/runbooks/stage-tree-lifecycle` records the first row: **v0.32.56** (tag `v0.32.56`, promoted+committed 2026-12-11T11:10:33Z, run `r-20261211-105644-7f5a`). NO tree on the host is both DETACHED at the v0.32.56 tag AND carrying build-provenance sidecars; the shipped `releases/v0.32.56/ensemble-prod` DOES match the manifest's `binary_sha256` `023ff47a…`, so the ARTIFACT is proven while the BUILD PROVENANCE is not. The ceremony-lane close of that stage tree was REFUSED at S2 (`reason=refuse-unverifiable`) and the release's build provenance is unrecoverable (anomaly `95aa57b7`). It is the SECOND release in the v0.25.2 gap class — and a DIFFERENT loss: v0.32.56's provenance is missing BY ABSENCE, not by destruction.
- **THREE RETIRE-RULE DECISION POINTS — THE DEFAULTS ARE KEPT, NOTHING IS WIDENED.** The runbook now records the three questions the class predicate and the removal path leave open, each with the DEFAULT KEPT and what the rejected alternative would admit: **DP-1**, criterion (b) "carrying build-provenance sidecars" — BOTH sidecars (the at-least-one reading would admit the FE-only `ensemble-src-wt-stage-v0.32.43` and `ensemble-src-wt-stage-v0.32.44`); **DP-2**, criterion (a) "detached at a release tag" — DETACHED (the on-the-release-branch reading would admit `ensemble-src-wt-stage-v0.32.16`, the in-flight release's stage tree); **DP-3**, the removal verb for standalone clones that are class members with no applicable verb — an ARCHIVE-MOVE into `/home/nea/reclaim-archive/<ts>-<label>/` with a manifest, as a PROPOSAL ONLY, NEVER bare deletion. The ruling on all three is the leader's; this release RECORDS the defaults and changes none of them. DP-3 executes NOTHING: reclaim decisions stay with the typed reclaim lanes, and a stage-tree reclaim lane stays barred until 2026-12-12T11:29:45Z.
- **THE KEEP-RULE CROSS-CHECK.** A staged release's DIRECTORY must still exist for its stage tree to be KEPT — the keep rule cross-checks the release directory (the durable anchor of a staged release), never the tree's name alone.
- **NO MIGRATION, NO SCHEMA CHANGE, STAGE-ONLY.** This release adds no migration and no schema change. It is STAGED ONLY — no promote is performed by this release.

## [v0.32.55] — 2026-12-11

### Fixed — instance recency is truthful, and the RAM guard's envelopes say what they mean

- **`instance_list` can now ask for recency.** The census tool exposed no `order` parameter, so it always returned the repository's DEFAULT ordering (`created_at DESC`) — "recent instances" through the tool silently meant "newest-created", and a long-lived session that was working right now sorted below a brand-new idle one. The tool now takes `order` (`pinned` | `activity`), refuses an unknown value with a typed refusal (the same shape as `status`), and passes its default explicitly. `activity` is honoured by BOTH the flat and the root pagination paths through ONE shared `_activity_order_by`, so the two cannot drift. The `pinned` default is preserved byte-for-byte, so the internal flat-pagination callers (manager cache cleanup, fuzzy match, project deletion) are unaffected.
- **`activity` is anchored on the live task's heartbeat, not a frozen column.** `instances.last_activity_at` is a TURN-BOUNDARY stamp — not updated by in-flight tool calls, LLM turns or background subprocess activity — so a lane working inside a long turn read as "idle 50 minutes" (measured live). Effective recency is now `COALESCE(MAX(task.last_heartbeat_at) over the instance's LIVE tasks, instances.last_activity_at)`: the same witness the stale-running sweep already trusts, refreshed every 30 s by the worker heartbeat thread while a task is in flight. No hot-column write, no new column, **no migration**. `last_activity_at` keeps its honest turn-boundary semantics, now documented as such; the stale-running sweep's semantics are untouched.
- **The RAM guard's spawn line carries its truth keys.** The line published `ts` (epoch) and a budget sub-dict and had **no `ts_iso` key at all**; the ADMITTED path's `budget_kind` was `""` — a sentinel outside the closed `BUDGET_KINDS` vocabulary that conflated three distinct states. It now publishes `ts_iso` and a truthful kind (`projection` for an admitted-with-unsampled-paper admission).
- **The reconcile fence is latched and counted (B1-fc1).** The fence logged a WARNING on EVERY call and the measurement tick calls it every tick — a persistent fault logged one line per second, unbounded — and the heartbeat could not show that the ledger's read-side was degraded. It now latches the warning, increments a new `COUNTER_KEYS` entry and surfaces it in `health()`. The three exact `COUNTER_KEYS` pins moved in the SAME commit as the fix.
- **Evidence carried.** The v0.32.49 darwin red-set artifact (measured at `fc1a077fc`, the commit the live remote runs: red set BYTE-IDENTICAL to base, zero branch-caused) is committed here, together with the lane's previously uncommitted planning record. The follow-ups ledger now carries the four late-reviewer findings as RECONSTRUCTIONS with per-row provenance markers, SHA-only FIXED / PARTIALLY-CLOSED markers, and a three-bucket header whose counts were counted independently by two parties.
- **HONEST LIMITS.** The deferred ledger is 13 Medium + 18 Low + 2 tester residuals = 33 rows, all DEFERRED except the three closed here. The `errors.py:289` kill-envelope hardcode stays OPEN (never in this release's scope) and is named in the handoff's Known risks. This release adds **no migration and no schema change** — the migration now in the trunk belongs to v0.32.50, another lane's release. The `tests/test_api.py` version pin asserts a literal release number; that fragility is recorded in the handoff for the next lane.

## [v0.32.51] — 2026-12-11

### Fixed — the ephemeral commit-intent guard's refusal now carries a typed JSON envelope, and its relocation advice is no longer attached to benign causes

- **WHAT changed: the refusal now returns TWO lines.** LINE 1 is the legacy `REFUSED: ...` human text; LINE 2 is a typed JSON envelope `{ok, code, surface, reason, detail, hint, message}` with `surface = "bash.exec"`. The `code` is machine-matchable across 13 codes: `git_root_unverified`, `git_path_unexpanded`, `git_manifest_unresolvable`, `git_work_tree_redirected`, `git_repository_redirected`, `git_index_unverifiable`, `git_mass_deletion`, `git_operand_unreadable`, `git_patch_uninspectable`, `git_commit_paired_index_mutation`, `git_pull_refused`, `git_plumbing_refused`, `git_ephemeral_path`. The envelope's `reason` truncates at the first ` — `; the full text stays in `message`.
- **THE DEFECT that was closed.** `daemon/services/ephemeral_leak_gate.py` `refusal_text()` appended `"relocate with mv, do NOT rm/discard."` UNCONDITIONALLY to every refusal, so 14 BENIGN-cause branches (root probe failed, manifest unresolvable, `GIT_DIR`/env redirect, work-tree redirected, unreadable pathspec/patch/mbox operand, `git am`/`git apply` stdin patch, commit paired with an index-mutating verb, `git pull`, plumbing verbs, the generic delta error, and the manifest-unreadable legs) told the agent to RELOCATE a file for a cause that has nothing to do with relocation — a destructive instruction attached to a trivial cause. The clause is now attached ONLY to the genuinely relocated-path class (the 8 `git_ephemeral_path` sites, whose own `_fix_for` advice it is).
- **THE PER-CAUSE HINT.** Each benign refusal now names ITS OWN remedy (the root-probe failure names `workdir=<repo path>` and states the effective cwd; an unexpanded `$VAR` in a git path names the expansion remedy; `git pull` names fetch+merge; plumbing verbs name the porcelain path) — and no benign hint contains "mv" or "rm".
- **THE SURVEY (a first-class deliverable).** Every refusal branch on the bash/proc/service surfaces was re-derived — 23 branches in the gate, 14 destructive-on-benign (now 0), 9 correct-for-its-cause (the relocation advice stays where it belongs: the ephemeral-class path, stash and mass-deletion arms), and the reconciler's post-call notes were checked and found correct. Artifact: `.agents/shared/planning/sonic-team/bash-refusal-typed-hint/SURVEY.md`.
- **THE PIN.** The registered pack `ephemeral_commit_guard_test` grew to 15 files / 541 nodes and is GREEN at 541/541 on the merged tree (pytest 90.67 s; pack wall 109 s) — net-new reds 0.
- **HONEST LIMITS.** Which commands are allowed did NOT change (a refusal-MESSAGE defect, not a permissions defect) — the guard still fails closed exactly as before. The RAM-guard envelope is byte-unchanged (pinned by a leg) and its semantics, the 256 MiB floor, the ledger and the leak seam are untouched. Only three of the thirteen codes have dedicated legs (root-unverified, unexpanded-variable, relocated-path class); the other codes are pinned by the pre-existing guard matrices, not new legs. The bash tool's default-workdir resolution was NOT changed — it already resolves to the calling instance's project main_directory, and improving the unscoped-instance fallback (the daemon's install root) is deferred to a separate, flag-gated commission.
- **Release-slot note.** The v0.32.50 slot was taken by a concurrent lane while this lane was in flight (its tag v0.32.50 is pushed at 02edac1b4); this lane's release is therefore v0.32.51, and v0.32.50's content is NOT part of this release — the tag-to-tag delta against v0.32.50 is the concurrent lane's work plus this lane's.

## [v0.32.49] — 2026-12-10

### Fixed — the RAM-guard admission no longer starves a healthy host: the ledger reservation is measured-anchored, not the ceiling

- **Upgrade note (Phase-3 fix pass, loud by design).** The ledger's boot validators are coupled across knobs, so a pre-existing operator setting that was valid before this release can now **abort the boot** with a `ValueError`: `RAM_GUARD_FLEET_HARD_CAP_BYTES` below 4 GiB (e.g. 3 GiB) fails `reserve_cap ≤ fleet_hard_cap // 2` against the default 2 GiB `RAM_GUARD_RESERVE_CAP_BYTES`, and `RAM_GUARD_CEILING_FLOOR_BYTES` ≥ 2 GiB fails `floor + margin ≤ reserve_cap` against the default 256 MiB margin. Re-balance the pair (or set `ENSEMBLE_RAM_GUARD=0`, which bypasses validation) — the config is never silently clamped. See the runbook's Appendix C.1 upgrade note.
- **The 2026-12-10 outage shape is closed.** The reservation ledger held a STATIC grant equal to each execution's ceiling, so two 4 GiB `MemoryMax` grants (8 GiB of paper) could never fit a ~6 GiB fleet: the fleet was saturated **by construction** and every further `bash.exec` was refused `budget-exhausted` on a host with 9.8 GB free, while the second same-lane execution was starved to a 0.41 GiB `MemoryMax` and kernel-OOM-killed by its own unit. The corrected rule (`daemon/services/ram_guard/budget.py`): `ceiling_i = min(requested, lane_remaining, fleet_remaining)` is computed ONCE at admission and never moves; the LEDGER reservation is re-derived every measurement tick from what the execution actually measures — `clamp(measured + M, F, min(ceiling, RC))` — and a fresh/unmeasured execution holds only `F` (256 MiB) until its first sample. Defaults: `M = 256 MiB`, `RC = 2 GiB`, `U = 2 GiB` (`RAM_GUARD_RESERVE_MARGIN_BYTES` / `_RESERVE_CAP_BYTES` / `_UNMEASURED_BUDGET_BYTES`), each validator-bounded at boot (`RC ≤ fleet_hard_cap // 2`, k = 2).
- **The reason split tells the truth.** `budget-exhausted` is emitted ONLY when `Σ measured + F > L` (the genuine measured shortage, `budget_kind="measured"`); every projection-bound refusal is the new `budget-reservation-saturated` (`budget_kind="projection"`, transient, self-healing within one tick). Refusal envelopes gained the six budget-truth keys (`ts`, `ts_iso`, `reservation_bytes`, `measured_bytes`, `admission_floor_bytes`, `budget_kind`; 30 → 36 keys, order-preserving), carry `containment: "none"` (nothing was armed — `"unavailable"` stays reserved for the enforcer-absent refusal), `rearm_threshold_bytes: 0`, and `ceiling_source: "fleet-budget"`. The fleet/lane limit formula is UNCHANGED — no re-base; the live usage is still never added back.
- **The three register leak shapes are closed ledger-first.** `register-returns-None`, `register-raises` and `register-never-called` (the `instance_id is None` gate, a failed launch) can no longer strand a grant until a daemon restart: the admission mints an in-flight entry keyed by `reservation_id`, every release path pops it BY ID (the amount-matching `release()` is structurally gone), the lane's finally repeats the release idempotently, and a 5 s TTL safety net reclaims whatever none of them touched (counted in the new `ram_budget_inflight_reclaimed` counter). The admission on a disabled guard / an OFF admission gate short-circuits with no ledger entry, and `MemAvailable` is read ONCE per admission (limit derivation moved inside the ledger lock). `RAM_GUARD_ADMISSION_GATE` (default ON) disables ONLY the pre-spawn refusal — measure + kill stay armed.
- **The architect ruling, recorded at the admission site.** NO aggregate Σ-ceiling bound: bounding Σ granted ceilings ≤ k×L is the same worst-case-projection fallacy that caused the outage; v0.31.68, the known-good baseline, has no aggregate ceiling bound at all. The real OOM protection is per-exec kernel `MemoryMax` plus the 1 Hz measured kill lane — both untouched. The bounds that ship: `Σ derived reservations ≤ L` at admission, the unmeasured cap `U`, and per-tick reconciliation. The tick reconciliation writes ONLY ledger state (plus each record's `reservation_bytes` paper projection) — never a live record's ceiling/MemoryMax/kill threshold.

## [v0.32.35] — 2026-12-06

### Fixed — the preflight-gate F1: the sonic pre-flight gate's SYNC network I/O no longer runs on the event loop

- **The preflight-gate F1 (event-loop stall) is closed.** The gate's probe is a SYNCHRONOUS httpx call and it ran ON the event loop: every sonic spawn blocked the loop for a measured **6.1–21.3 s** (6.9–7.3 s reproduced in this release's own measurements), stalling every concurrent job, message and SSE tick behind it. The fix is an async facade — `InstanceManager.spawn_instance_async` (`daemon/manager.py`) — that chooses the THREAD and never the order: with the gate enabled for a sonic agent the WHOLE sync spawn runs on the default executor (`asyncio.to_thread`), and with the kill-switch off or a non-sonic agent it runs directly on the loop exactly as before (**no probe, no executor hop**). All **8** async spawn call sites route through it. The refusal ordering is preserved BY CONSTRUCTION — the gate still sits inside the sync `spawn_instance`, before `_build_llm_config` and before the instance-row write.
- **The measurement, both ways.** Pre-fix the same probe blocks the loop for **6.9–7.3 s** on four different bases (negative controls: exit 1, "no off-loop route"); post-fix the maximum loop gap during a sonic spawn is **0.006 s**, with the probe on a non-loop thread. The gate's two process-global caches are now lock-guarded, so two sonic spawns can run the gate concurrently.
- **The pin that holds it.** A new registered pack (`sonic_preflight_loop_blocking`) states the bound (**1.0 s**), drives the REAL facade and the REAL sync spawn against a fake provider with a 5 ms ticker, and carries a counter-mutation matrix that this release's final settling wave measured at **47/47 counter-mutations RED with ZERO VACUOUS** — alongside the preserved Phase-1 instrument (a pre-flight refusal aborts the spawn before the LLM config is built and before any row write).
- **Honest limits.** NO live daemon spawn was exercised (every pack is hermetic); the worker-thread safety of the sync spawn rests on a BUILD-TIME audit (no loop-bound calls anywhere in the spawn graph) plus the pins, not on branch-by-branch execution; the gate's two caches are lock-guarded but `_ANNOUNCED_SKIPPED` remains a THIRD process-global set outside those locks (a benign duplicate-warning race); and a sonic spawn now HOLDS a default-executor thread for the whole spawn (up to the gate's 30 s deadline) — strictly better than blocking the loop, but recorded.
- **The bundle this release carries.** `298441dcc` (the disk-in-flight detector's corrected body AND its envelope wrapper — together, because the wrapper is what makes the body runnable) · `917c0bd52` (the giter reader gate: the worktree-reclaim skill gates on the `measurement` token, with `skill-set.yaml` at 1.2.0 so the seed guard actually delivers it on promote) · `6cd769948c` (the one-time-task ledger) · `7f2aaf960c` (the disk-sweep follow-ups) · the preflight-gate F1 bridge itself.
- **A named gap, stated rather than hidden.** **lane-disk-sweep v1.6.0 is NOT landed** — the released tree pins `lane-disk-sweep` at 1.2.0 — so **the sweep's resume bar (v1.6.0 in the promoted release) is NOT met by this cut.**
- **Naming.** The F1 in this release is the **preflight-gate** event-loop stall. It is NOT the otl-r2 F1 (argv0 matching / explicit selectors — CLOSED in v0.32.33/.34).

## [v0.32.30] — 2026-12-06

### Added — a member-level provider-permission gate refuses a bad sonic spawn BEFORE the instance row is written; the sonic-tester re-pin is PLANNED and SEQUENCED, not executed (commission `sonic-model-pin-preflight`)

- **A pre-flight provider-permission gate now runs before every sonic spawn.** The hook sits between the model-resolution block and `_build_llm_config`, so it fires before any DB mutation or instance-row write, and it early-exits for every agent outside its configured set (the hot path stays free — no probe is made for non-sonic agents). Three dimensions must all hold: PERMISSION (the effective model is in `llm.allowed_models` and is not a purpose-bound model), TOOL-PROFILE (a vision-capable model requires the agent's `image` tool category), and SERVABILITY — which is checked at GROUP-MEMBER level, not alias level, because a failover group's behaviour is its worst member. Every member of the serving group is probed DIRECTLY (a direct member request API-reads that member's resolved upstream) and a permission-defective member refuses the spawn BY NAME, with the resolved upstream in the refusal text. The check never silently falls back to another model: it fails loudly at spawn time instead of letting the instance die at its first token.
- **The empty-content trap is handled, and it is measured.** On a healthy alias, HTTP 200 with EMPTY content is INTERMITTENT (2 of 5 probes on the `coding` alias; `finish_reason` `length` also occurs when reasoning consumes the token budget). Empty content is therefore INCONCLUSIVE/DEGRADED — the gate re-probes once and then WARNS; it never refuses on empty content alone. `max_tokens` is floored at 128 because at a smaller budget a reasoning model returns an empty body that would look like a failure. Proven live: a real-provider run against the `coding` group hit the empty-content path on three members and still returned PROCEED.
- **The member map gained the two members the drift detector exposed.** `agentic-mini` and `agentic-turbo` were unmapped, i.e. two poison-capable members of the `agentic` group were invisible to the guard; they are now mapped (with the group marked `enumeration_complete: false`, because their membership rests on an API-read fingerprint, not a store read). Each mapped member now carries its measured resolved upstream and wallet family — INFORMATION ONLY: the gate compares the annotation with the LIVE probe and warns on a mismatch, and a refusal always names the live probe's upstream. That separation is not academic: on live data a member's resolved upstream was observed to change between requests, so a recorded upstream can never be a verdict.
- **The sonic developer's recursion ceiling rises to 7x (300 -> 2100 steps)**, matching the coder's precedent — it dispatches and MERGES a commission's module branches, the longest-running role in the team. Landed as its own commit so it can be dropped without touching anything else.
- **The sonic-tester re-pin is PLANNED, NOT DONE — sequenced by the Emperor.** It was NOT executed in this release, and it is NOT cancelled: it executes when either (a) the ZAI Coding Plan wallet is topped up or resets at `2026-12-08T11:43:43Z`, or (b) the `agentic` group regains at least one healthy backup. The reason it waits: the destination's failover depth is 1, and that one member (`agentic-Main` -> `glm-5.4`) sits on the SAME Coding Plan wallet as the live fault, so the move buys no wallet independence today — while it costs depth (the `coding` group has four healthy default members plus the poison-capable backup `coding-free`). The 2026-12-03 training-gate fault that prompted the re-pin is HISTORICAL AND CLOSED (all 76 provider hits inside 07:45:45-07:48:13 on 2026-12-03; zero from 2026-12-03 10:55 through 2026-12-05 19:40; the `coding` alias and the `coding-free` member both serve 200 today), so the re-pin is insurance against a provider re-arm, not a fix for a live fault.
- **The LIVE fault is the ZAI Coding Plan wallet — a billing stop, not a rate limit and not a soft throttle.** Hard cap on balance, non-retryable, terminal: "Coding Plan quota is exhausted and wallet balance is insufficient ... quota resets at 2026-12-08T11:43:43Z; this does not replenish your wallet". It killed a turn on 2026-12-04 14:59:38 (instance `775569b9`, coder on `coding`) with the same terminal shape as the training gate, and it recurs (2026-11-05, 2026-11-12 anomaly `15daba64`, 2026-12-04). **This is USER-OWNED: only a wallet top-up fixes it.**
- **The fleet census, sized honestly.** 16 agents are BOUND to the two historically-faulted aliases (10 on `coding`, 6 on `quick`), but only 5 INSTANCES were ever killed in the closed window (worker x3 + sonic-tester x1 on `coding`, kb-writer x1 on `quick`) and the wallet fault's observed casualty is 1 instance. BOUND IS NOT KILLED; "no observed harm" is not "proven immune".
- **Honest limits.** The gate's member enumeration is OPERATOR-MAINTAINED CONFIG, not authority: group membership is unreadable from every public surface (the model catalog is not scope-filtered, no member-identifying header is returned, the admin model API is OAuth-gated), so a member added to the proxy after the map was written is invisible to the check — the loud, cheap completion is a read-scoped proxy read. The provider-side defects (the OpenCode console privacy toggle, the deprecated `coding-free` row, proxy group hygiene) are NOT fixed by this release. "Degraded => warn only" is a PRE-FLIGHT policy, not a runtime guarantee: a degraded member still killed a turn on 2026-12-04 when the group could not fail over.
- **Note on the superseded tags — A PROMOTION HAZARD.** BOTH `v0.32.28` (-> `4d173f652`) AND `v0.32.29` (-> `2d3474541`) ship `agents/sonic-tester/meta.json` with `llm_model = "agentic"` — they carry the re-pin the Emperor sequenced away; this commission never staged them and they MUST NEVER BE PROMOTED. `v0.32.29` is the parallel sonic-contract-revision v1.3 lane's release (its notes live in `.agents/shared/planning/sonic-team/sonic-contract-v13/HANDOFF.md`). `origin/latest` has since moved to `5609f62db` (`v0.32.31`, the v1.3 lane's re-dispatch, which also carries `coding`). **The staged set, as facts — this document names NO candidate:** `v0.32.28` is TAG-ONLY (no release dir at the live install), `v0.32.29` has been retired from `releases/`, `v0.32.30` (`56a1eea38`) is this commission's release, and `v0.32.31` is the release currently staged at the live install. **The candidate choice is the Emperor's ceremony.** The corrections land in this document, never in a tag.

## [v0.32.28] — 2026-12-05
> **SUPERSEDED — NOT the promotion candidate.** This tag was cut and pushed before the re-pin was sequenced; it carries the sonic-tester re-pin (`coding` -> `agentic`) that was later held as PLANNED/SEQUENCED, it was NEVER staged and NEVER promoted, and the shipped release is **v0.32.30** (see the section above). **`v0.32.29` (-> `2d3474541`) carries the SAME re-pin and must never be promoted either.** Like the v0.32.26 -> v0.32.27 correction, the correction lands in the document and in the v0.32.30 section — not in the tag.

### Fixed — the sonic tester is re-pinned off the group that carries the 2026-12-03 training gate, and a member-level provider-permission gate now refuses a bad spawn BEFORE the instance row is written (commission `sonic-model-pin-preflight`)

- **The sonic tester is re-pinned from `coding` to `agentic`, and the pin is enforced by a mutation-proven instrument rather than by a comment.** On 2026-12-03 two sonic-tester turns died at their FIRST token (tasks 56753 and 56768, instance `1c797306`) with the provider's OpenCode training-gate error ("Every provider serving this model trains on request data"). The `coding` group can route to the poisoned store row `coding-free` (opencode-backed, over a deprecated upstream); the `agentic` group resolves to its DEFAULT row `agentic-Main` — a DIFFERENT row, measured servable (HTTP 200, resolved upstream `glm-5.4`). The frozen pin block advances from `[sonic-llm-pins-v3]` to `[sonic-llm-pins-v4]`: `EXPECTED_LLM_MODEL["sonic-tester"] = "agentic"`, and a new counter-mutation leg plants `coding` back on the tester and MUST go RED. The sonic CODER stays on `coding` — re-pinning it was not authorized — so the fleet guard below is what covers it.
- **A pre-flight provider-permission gate now runs before every sonic spawn** (hook between the model-resolution block and `_build_llm_config`, so it fires before any DB mutation or instance-row write). Three dimensions, all of which must hold: PERMISSION (the effective model is in `llm.allowed_models` and is not purpose-bound), TOOL-PROFILE (a vision-capable model requires the agent's `image` tool category — the tester has none), and SERVABILITY — which is checked at GROUP-MEMBER level, not alias level, because a failover group's behaviour is its worst member. Every member of the serving group is probed DIRECTLY (a direct member request API-reads the member's resolved upstream) and a permission-defective member refuses the spawn BY NAME, with the resolved upstream in the refusal text. The check never falls back to another model: it fails loudly at spawn time instead of letting the instance die at first token.
- **The sonic developer's recursion ceiling rises to 7x (300 -> 2100 steps)**, matching the coder's precedent — it dispatches and MERGES a commission's module branches, the longest-running role in the team. Landed as its own commit so it can be dropped without touching the re-pin or the gate.
- **Honest limits, stated rather than implied.** The 2026-12-03 training gate does NOT reproduce at this cut (alias `coding` and member `coding-free` both serve 200 with non-empty content), so the re-pin removes the poison-capable member rather than escaping a live outage — and it REDUCES failover depth (the coding group has four healthy default members; the agentic group has one). The gate's member enumeration is OPERATOR-MAINTAINED CONFIG, not authority: group membership is unreadable from every public surface (the catalog is not scope-filtered, no member-identifying header is returned, the admin model API is OAuth-gated), so a member added to the proxy after the map was written is invisible to the check — the loud, cheap completion is a read-scoped proxy read. The provider-side defects remain USER-OWNED and are NOT fixed by this release: the OpenCode console privacy toggle, the deprecated `coding-free` row, and proxy group hygiene.

## [v0.32.27] — 2026-12-05

### Fixed — the v0.32.26 notes asserted a safety interlock the code does not have, and two live blockers are closed (commission `disk-auto-mgmt`, re-dispatch #1)

- **The v0.32.26 release notes carried four claims that the tree does not support, and they are corrected in place.** v0.32.26 is tagged (`8e4fad3d2` → peeled `49411714d`) and is NEVER re-cut or moved, so the correction lands in the document and in this section — not in the tag. The four corrections: (1) `--apply` does NOT require `--ceremony-closed` — the flag is a legacy no-op, `--apply` is the explicit switch that makes the script act, and the real hazard guard is the HELD check, re-run immediately before each removal; (2) the token figures were stale — the cap is 8,600 (`ARI_SKILL_TOKEN_CAP`, `tests/unit/test_packs_row_citations.py`) and the body measures 8,482 o200k tokens, not 6,750 / 6,648; (3) the policy has **TEN** ranked reclaim classes, not seven; (4) the leak fixture's "before" was wrong — the BASE had NO teardown at all (the fixture created a temp directory and never removed it); the `shutil.rmtree(..., ignore_errors=True)` shape was a branch state that never landed on the commission branch.
- **BLOCKER 1 — the retire path could delete the STAGED, unpromoted release tree.** The keep set recognised only two roles (`current-release`, `rollback-target`) and had no successor-promoted test, so a tree that was staged but never promoted was a retirement candidate. Live proof, read-only dry-run against the real inventory: this commission's own stage tree classifies **RETIRE** — `RETIRE /home/nea/ensemble-src-wt-stage-v0.32.26 tag=v0.32.26 head=49411714d531 dirty=0 unpushed=0 held=no d4=elsewhere` — 16 candidates, keep=2, refuse=6, retire=8. Fixed: a third keep role (`staged-release`) plus REQUIRED POSITIVE PROOF that the successor was promoted; a staged, unpromoted tree is never a candidate.
- **BLOCKER 2 — the executor failed OPEN on the ownership census.** It never consulted the census at all, and it read an unreadable `/proc/<pid>/cwd` as "not held" — the dangerous reading, because on this host the links are overwhelmingly unreadable to `nea` (233 of 261 at the review; 234 of 259 re-measured minutes later — a live-host reading, not a constant). Fixed: the executor is census-gated, an unreadable link means UNKNOWN-held, and a PARTIAL census fails CLOSED.
- **A class row now says whether it can be executed at all.** The policy gains an executability dimension — `executable-now` / `needs-one-time-step` / `not-executable` — so an AUTHORIZATION is never presented as an EXECUTION. journald's row carries its one-time execution step explicitly instead of reading as "authorized, therefore done".
- **The live-inventory canary is re-derived from ROLES, not from a count.** The canary asserted a candidate count (15); the inventory is 16 trees now — v0.32.26's own stage tree joined it — so a correct live host turned the canary RED. It now asserts the ROLE partition (which tree holds `current-release`, which holds `rollback-target`) and stops failing merely because the class grew.
- **The ownership gate's class short-circuit no longer decides for the caller.** A class with no lane-ownership concept used to be able to clear the gate by declaration; a supplied verdict now governs, and it governs for those classes too.
- **D4 is a leg of the decision core, not only a string in the class table.** The "content exists nowhere else" check is named and censused centrally, so the class table and the executor can no longer disagree about it.
- **The stale SHIP NOTE is corrected.** `scripts/maintenance/disk_reclaim_eligibility.py` still said "this module is NOT in that list yet"; it has since been declared in the executor family list (`scripts/upgrade/executor_family.sh`) and in the daemon mirror (`daemon/tools/upgrade_journal.py`), so the note no longer describes the tree it ships in.
- **The floor pair is re-bumped to the integration-tip MERGE sha.** `PIPELINE_SCRIPTS_REV` (`scripts/upgrade/lib.sh`) and `PIPELINE_SCRIPTS_FLOOR_COMMIT` (`daemon/tools/upgrade_tools.py`) travel together by the single-writer rule; the sha itself is minted at the cut and is not asserted here.

### Known risks carried forward (not fixed here)

- **The 29-red pre-existing baseline is NOT fixed by this re-dispatch.** It stays 21 (the fence suite — a worktree-scoped basetemp artefact, 83/83 with `ENSEMBLE_PYTEST_SCRATCH_ROOT`) + 4 (`TestF12StatusForwardSeam`, a mock missing `list_child_ids_for_parents`) + 1 (the context-messages line ceiling) + 1 (idle-starvation) + 2 (`TestPromptComposition`) = 29, all base-attributable.
- **The context-messages line ceiling grew by 53 lines on a breach that pre-dates P5** (3,269 → 3,322 base → tip): the red was already red before this commission, the growth did not create it, and it does not fix it.
- **The ari auto-load skill now costs 8,519 o200k tokens on EVERY ari turn.** The cap was raised 1,200 → 6,750 → 8,600 deliberately, in three measured steps — the body was never shrunk to fit the cap — and it now sits 81 tokens (0.9%) under the cap, so the cap is coupled to every future revision of the body.

## [v0.32.26] — 2026-12-05

### Fixed — the injected skill revision is now the lineage head, and a stale injection is loud (commission `disk-auto-mgmt`)

- **The auto-loaded policy body is no longer silently stale.** The clone service resolved generation 0 by construction and refreshed it from the bank template, so an evolved head in another project scope could never reach the auto-load block: the body an `agents-ensemble` lane actually received was v1.1.0 (4,457 B) while the lineage head was v1.2.2 (15,603 B). `daemon/services/skill_lineage_head.py` resolves the head by **MAX VERSION across all scopes plus the bank template** — not max generation, so the inversion case where a newer revision is seeded into generation 0 is handled and tested — and the auto-load seam renders a visible `[STALE SKILL VERSION]` marker, an ERROR log and a counter when the served body is behind it. The guard never raises and never blocks message assembly, and it costs 0 DB reads per message in steady state.
- **The policy now describes the machine that runs.** `resource-threshold-response` v1.3.0 carries the v1.2.2 lineage head forward **verbatim** — proven line-by-line against a captured fixture, not by keyword grep — and adds the TEN ranked reclaim classes with their guards and unblock rulings, the missing classes, the velocity trigger, the event-driven triggers, the per-class budget table and the stage-tree retire rule. Two drift tripwires pin the policy's numbers to the code's, one for the budget table and one for the velocity constants, because two modules left to author one specification disagreed on **every** value.
- **A level trigger cannot see a burst that starts and finishes between samples.** `disk_inflight_detector.py` gains a velocity trigger: free-bytes sampling from the SAME `statvfs` call (one sampler — `DiskUsagePct` is a float subclass, so every existing comparison and JSON encoding is unchanged), a low..high **rate band** over a 6 h window with a 4-sample floor and a 2-adjacent-interval floor, and a projected time-to-threshold **band**. The `in_flight == []` conjunct is preserved.
- **Reclaim decisions now refuse the traps that made them wrong.** `disk_reclaim_eligibility.py` is a pure decision core (no removal API, no subprocess) with typed verdicts and `UNKNOWN` on every axis: liveness reads the process table, the artifact write times AND the run's own progress file — never a single PID; live lane ownership protects a running commission's clean, pushed checkouts; the unpushed verdict is the per-tree `origin/latest..HEAD` count; paths resolve by exact registered path and never by prefix.
- **The pytest scratch leak is closed and provably closed.** The BASE had **no teardown at all**: the `fleet_db` fixture created a `shakedown-fleet-*` temp directory and never removed it, so every test that used it leaked a directory. (A `shutil.rmtree(..., ignore_errors=True)` teardown existed on the separate `fix/fixture-teardown-leak` branch but never landed on the commission branch — and that shape swallows its own failure, which is why it was rejected.) The teardown is now loud — `shutil.rmtree(tmpdir)` with NO `ignore_errors`, inside a `try/finally`, so a failed removal goes RED instead of silent — and a test (`test_fleet_db_fixture_leaves_nothing_behind`) drives the fixture generator directly and asserts the directory is GONE. Measured: 925 leaked directories before and after a full run; the tester measured the base at +44 directories per run against 0 for the merged tree.
- **Release plumbing that only the merged tree could prove.** The five new `scripts/maintenance/` members are declared in all three sites (the shell family list, the daemon mirror and the exec-bit list — the exec list takes only the executable `.sh`), the detector wrapper's pinned blob is re-pinned to the blob the release actually ships, and `ARI_SKILL_TOKEN_CAP` is raised 1,200 → 8,600 **deliberately**, in three measured steps: 1,200 (calibrated on the v1.1.0 body, 1,187 measured) → 6,750 (the commissioned superset, 6,648 measured) → 8,600 (the 2026-12-05 class rulings took the body to 8,482 — ten classes, janitor semantics, growth-rate budgets). The old cap was calibrated on the v1.1.0 body (1,187) and went stale when v1.2.0 landed, since the v1.2.2 head alone measures 3,830 — no body carrying the head fits under 1,200; the body was never shrunk to fit the cap. The cap keeps the house's tight-headroom character: 118 tokens (1.4%) above the measured body.

### Known risks carried forward (not fixed here)

- The 29-red baseline is pre-existing and base-attributable: the fence suite's 21 (a worktree-scoped basetemp artefact — 83/83 with `ENSEMBLE_PYTEST_SCRATCH_ROOT`), `TestF12StatusForwardSeam`'s 4 (a mock missing `list_child_ids_for_parents`), the context-messages line ceiling (its own docstring records that the breach pre-dates P5), the idle-starvation tiering test, and two `TestPromptComposition` nodes.
- The stage-tree retire path is dry-run by default and `--apply` is EXPLICIT — it is the only switch that makes the script act. `--ceremony-closed` is a **legacy no-op**: it is accepted and ignored, and it is NOT required to act. The real hazard guard is the **held** check — the `/proc/*/cwd` scan is re-run immediately before each removal, and a tree that is held at that moment is refused (`rc=4`) instead of removed. Nothing was removed in this commission. (A third keep role, for the STAGED-release tree, is added in v0.32.27.)
- The ari-room harness runner's missing cleanup is handed off to its owning lane — it lives in another lane's worktree and was not modified here.

## [v0.32.24] — 2026-12-05

### Fixed — integration-verification findings 1-10 (commission `pytest-basetemp-tap`, re-dispatch #1)
- **The documented basetemp fallback now actually fires** (`conftest.py`). An existing-but-unwritable scratch root no longer strands a session: the pin is set only after the session dir is created, and any `getbasetemp()` failure reverts the pin so pytest falls back to its default basetemp.
- **An explicit `--basetemp` is fully hands-off** (`conftest.py`). The hook no longer eagerly wipes the operator's directory at session start, nor plants a session marker inside it; the retention sweep still runs (it only touches its own `session-*` dirs).
- **The sweep's safety rules are now test-covered**: the dead-pid + live-holder (cwd and exe) skip and the no-procfs branch have regression legs, and the sandbox tests are isolated (`-c`/`--rootdir`) so the real repo conftest can no longer load inside them.
- **The upgrade aggregator refuses an empty `mktemp` scratch root** (`tests/test_upgrade_overhaul_all.sh`) instead of passing `--basetemp=/pytest`.
- **The proof harness got stricter**: a pack counts as completed only if tests actually EXECUTED (a collection death is not a pass), and PHASE 4 fails when any real root vanishes during the window; its header states the final 14/14 result.
- **Doc truthing**: a sibling test's stale TMPDIR comment is corrected (the inner run's basetemp is pinned under its sandbox via `ENSEMBLE_PYTEST_SCRATCH_ROOT`), and the v0.32.20 changelog claim is qualified (the unwritable-root fallback and unpinned config-bypassing sites can still mint).

## [v0.32.23] — 2026-12-05

### Security — the PINNED-digest net now catches the live credential in DSN shapes (lane `sonic/pinned-net-dsn-coverage`)

- **The gate's second net had a DSN blind spot.** The pinned-digest check — the only net that can catch the
  LIVE credential, because it is value-anchored rather than token-scoped — harvested nothing from a DSN unless
  the line also happened to carry a credential word: both of its admission pre-filters (file-level and
  line-level) keyed on a credential keyword or a known-user/slash signature, so a DSN-only file was never
  scanned and a DSN-only line was skipped even inside an admitted file; and the scheme-less `user:VALUE@host`
  slot had no shape at all. Two further holes surfaced during replication: credential-governed values carried
  their SHAPE punctuation into the hash (`password=VALUE)` → `VALUE)`; `?password=VALUE&mode=x` →
  `VALUE&mode=x`). Measured on the base with a synthetic value and an injected digest: **4 of 9 shapes caught**.
- **Fixed, and the gate now PINS its contract.** Admission is by SHAPE at both layers (a DSN-userinfo slot is a
  credential position by construction — still a credential-position admission, not "scan everything"); the
  scheme-less userinfo shape exists; credential-governed values are also hashed with URL separators cut and edge
  punctuation trimmed (the raw value is never dropped — superset-safe, and a false positive is impossible by
  construction because only a sha256 EQUAL to a pin REDs). The gate enumerates the NINE shapes it is contracted
  to catch in `PINNED_NET_SHAPES`, and a new control fails if any one of them stops being harvested through the
  REAL `scan_tree()` path, with a negative half proving the widened admission invents nothing. The gate is
  22 → **23 nodes**; the registered pack row is re-registered. The MAIN (token) net is byte-identical: 41 of
  its symbols AST-compared unchanged, tree census unchanged (0 password-position hits / 1,839 occurrences).
  Known limit, stated in the gate: a value containing `@`, `/` or `:` inside a URI userinfo is truncated at the
  first such character.
- **Docs made true rather than weaker.** The previous handoff's "the value cannot come back" is now scoped to
  the enumerated nine (both the sweep HANDOFF and CENSUS corrected); the new handoff states the list the gate pins.

## [v0.32.22] — 2026-12-05

### Security — the credential-literal sweep, re-dispatch #1: the gate is now stricter than the census that seeded it (lane `sonic/credential-literal-sweep`)

- **The regression gate now catches what it previously missed.** The review of the sweep's own gate found two
  real blind spots in it: the pinned-known-credential check harvested its candidates with a NARROWER extractor
  than the main detector, so a re-committed pinned credential in the DSN-defaults-tail or user/password-pair
  shape would have stayed GREEN; and the bare `TOKEN@host` guard fired on any `@` tail while its own
  documentation required "no scheme AND no colon separator", so a scheme-less `user:TOKEN@host` was a FALSE
  NEGATIVE on a real password slot. Both are fixed, the extractor is now a strict superset of the detector's
  positions, and each fix ships with a POSITIVE CONTROL that proves the gate REDs on that shape. The gate is
  17 → **22 nodes**. Measured with the shipping gate, identical setup at both ends: **139 password-position
  hits in 87 files at the base → ZERO at the merged tip**.
- **The tree's credential contract is now genuinely ONE contract.** One env var (`PG_TEST_PASSWORD`), one
  error message (byte-identical across python and shell — the second variant and the runner's inlined copy
  are gone; the runner now sources the shell twin), one redaction helper, one mask. Every committed
  password-position default ON THE CANONICAL VAR resolves through the canonical helper — the one survivor
  the first census missed is migrated, and the census's redaction set is restated (189 sites / 123 files).
- **A missing credential is no longer reported as an unreachable database.** The one probe that swallowed the
  canonical error now reports a missing credential BY NAME, while a genuinely unreachable database still
  skips with the reachability reason.
- **Thirty registered pack rows that run a PG-reaching file now name the credential** the house placeholder
  form, so an operator is never left guessing what the leg needs. The local runner's pre-flight no longer
  overstates its reach: it states its actual scope and now also fires for an explicitly named file that
  resolves the credential.
- **The sweep's own claims were corrected where the CODE, not the wording, was wrong** — the tree-wide
  "no fallback literal survives anywhere" is now precisely scoped to the canonical variable, and the pinned
  digest's "the value cannot come back" is now true for the shapes it actually harvests. The evidence trail
  is intact: the audit records, verdicts, timestamps and counts were never rewritten, only credential VALUES
  were masked in place.

## [v0.32.21] — 2026-12-05

### Security — the committed dev credential literal is out of the public repo (lane `sonic/credential-literal-sweep`)

- **The committed dev password literal is removed from the tracked tree.** The same token is ALSO the dev DATABASE name, so the sweep classified every occurrence by the GOVERNING NAME that carries it: 188 password-position sites across 122 files were redacted in place; the legitimate database-name, role-name and deny-list usages were left byte-identical. The scope is the WHOLE tracked tree with **no exclusion list** — an exclusion would protect nothing when the excluded files live in the same public repo — and the audit trail is preserved by masking the credential VALUE (verdicts, timestamps, command shapes and counts all survive).
- **ONE canonical credential contract.** `tests/helpers/pg_test_credentials.py` and its shell twin expose exactly one env var (`PG_TEST_PASSWORD`), one error message (byte-identical across the two languages), one redaction helper and one mask. Every committed default in the tree now resolves through it; no fallback literal survives. The cross-tree import is explicit: `tests/` is a package at every level (pytest puts the repo root on `sys.path`), while `test/` is not and its two files pin the repo root first.
- **A live credential that was committed in cleartext was redacted** (value-only, in place, three files). Its SHA-256 — not the value — is pinned in the regression gate, so the secret itself is never stored in the tracked tree. ROTATION is the Emperor's call and was deliberately NOT taken: the value is unchanged, it simply stops being committed.
- **The exposure surface was re-examined, not just the committed sites.** This change alters what an exposure MEANS: a DSN printed to stdout/stderr, or passed as argv, used to expose a public dev literal and now exposes the operator's real password. Every such site was masked — 12 pack echoes, the conftest/helper log sites, the python skip reasons, and four packs that handed the DSN to a verifier as argv (world-readable via `ps`), now passed through the environment instead. The production-DB guards still inspect the UNREDACTED value, so no fence lost detection power.
- **A REGRESSION GATE, registered in the pack registry.** `tests/unit/test_credential_literal_scan.py` scans the WHOLE tracked tree (enumerated with `git ls-files`, so an untracked file cannot influence the verdict) and classifies positionally. It assembles its own token from parts so it cannot flag itself, and carries positive controls for each credential shape (DSN-defaults tail, malformed userinfo, user/password pair, credential-headed value), negative controls for the false-positive traps (the sqlite file-path form, the bare `name@host` form) and for the legitimate database-name and role-name sites, plus the pinned-digest known-credential check. Registered as `credential_literal_scan_test`.
- **Measured, by the gate's own census on the same instrument at both ends: 138 password-position hits in 87 files at the base → ZERO at the merged tip**, and the live credential value-exact 3 files → zero. An independent second classifier also reports zero.
- **A pre-existing gap was closed:** the migration e2e leg resolved its password only from an env var that the stack never set, so it could not authenticate; it now honours the canonical credential.

## [v0.32.20] — 2026-12-04

### Fixed — pytest basetemp hygiene: the per-session scratch-root tap is closed at source (commission `pytest-basetemp-tap`)
- **Every pytest session is pinned off the shared numbered-root path.** A new repo-root `conftest.py` pins each session's basetemp under a per-worktree `.pytest-scratch/` root with a per-session subdir; xdist workers inherit per-worker subdirs; an explicit `--basetemp`/`PYTEST_ADDOPTS` always wins. No in-tree session mints `/tmp/pytest-of-<user>/pytest-N` while the pin holds; the documented unwritable-root fallback and any config-bypassing entry point other than the two pinned sites still can.
- **The two structural bypass sites are pinned explicitly** — `tests/test_upgrade_overhaul_all.sh` (`--noconftest`) and `scripts/conformance/run.sh` (`--confcutdir=tests/conformance`), each under its own per-run `mktemp -d` root.
- **Bounded retention.** `scripts/pytest_scratch.py sweep` keeps the newest-3 dead + every live session dir (PID-aware via `/proc`; it never touches pytest's own numbered roots).
- **Docs.** The scratch-hygiene rule is now in the three tester recipe bodies (`blast-radius-leg`, `whole-tree-base-proven-diff`, `regression-ab-partition-run`) and in the house pytest entry-point docs (`docs/development.md`, `README.md`).

## [v0.32.19] — 2026-12-04

### Fixed — ens_db_repair_execute pre-image capture, review finding 1 (re-dispatch #1; commission `fix1-ens-db-r2`, re-dispatch slot 1)

- **Shadow SELECT LIMIT immune to a comment-bearing WHERE tail (`daemon/tools/ens_db_tools.py`).** A WHERE tail carrying a same-line `--` or `/* … */` comment could swallow the LIMIT (the builder emitted one line), leaving the shadow SELECT UNBOUNDED and materialising every matching row; the tail is now comment-stripped (quote-aware; an unterminated `/*` truncates the tail) and the LIMIT sits on its OWN line in both builder branches; the helper docstring no longer promises every mis-detection "degrades to a failed shadow SELECT" (a dollar-quoted mis-detection now yields a BOUNDED-but-different row set — documented). Pins: `tests/unit/tools/test_ens_db_pre_image_parity.py` 13 → 17 nodes.

### Tests — the DEC-5 close-out gate artifacts are now IN the tree

- **Mutation pack + registry row + tester results.** `test/packs/ens_db_pre_image_mutation_sonic_test.sh` (mutation pack: M-A/M-B/M-C on a scratch copy, byte-identical restore) registered in `.agents/tester/PACKS.md`, plus `.agents/tester/RESULTS/sonic-dec5-closeout-fixes-results.md`. Re-run on the re-dispatch merged tree (recorded in the registry row): **RESULT PASS** — baseline 17 passed; M-A 9F/8P; M-B 2F/15P; M-C 4F/13P; each restored to 17 passed.

### Docs — the disk-cleanup-fence plan home (commission `fix2-disk-docs-r2`, re-dispatch slot 2)

- **Re-measured §0 census + archived post-flip message.** `FINALIZE-RUNBOOK.md` re-measures the §0 census with as-of markers (commit-scoped vs MACHINE state), and the POST-FLIP envelope message TEXT is archived as committed evidence (`.agents/shared/planning/disk-cleanup-fence/evidence/post-flip-message-2026-12-04.txt`, body sha256 `0a8824ed06e13d68584f8c44f52764ac9eeb4c17ec12b2c949983a598ecb05e4`), so the L303/L304 byte-identity claim is self-evidencing.

## [v0.32.18] — 2026-12-04

### Fixed — ens_db_repair_execute DML pre-image parity + tx safety (commission `fix1-ens-db-returning`, merge slot 1)

- **DML pre-image parity + transaction safety (`daemon/tools/ens_db_tools.py`).** A trailing `RETURNING` is no longer swallowed into the shadow SELECT's `WHERE`; the shadow SELECT is guarded by a `SAVEPOINT` (rollback-to on failure, outer tx stays usable, error surfaced); the dry-run DML branch now exercises the SAME pre-image helper as the commit path and reports an honest `PRE-IMAGE` line. Pinned by `tests/unit/tools/test_ens_db_pre_image_parity.py` (13 tests).

### Docs — disk-cleanup-fence plan home (commission `fix2-disk-cleanup-docs`, merge slot 2)

- **FINALIZE-RUNBOOK.md** names the four undefined procedural steps; dated landed-notes refresh the stale "NO MERGE COMMIT EXISTS YET" claim (`decisions.md` L13 + D4 consequence; `history-check.md`) to name merge `8406f49474b73a7ae030fd81eb1a0a24aa45e0e4`; README pointer + dated status.

## [v0.32.16] — 2026-12-04

### Added — worktree close-after-merge lifecycle: the Close Gate (ENSEMBLE-49)

- **Close Gate G1–G4 for the giter, leader and sonic lanes.** A worktree close is now gated, with receipts for both dev teams: push-before-close enforced, merge-state judged against `origin/latest` with a pinned realpath, lane-agnostic guard ORDER, executable guard commands (grep -c exit codes, fetch-failure verdict, detached KV keys, multi-guard receipt), a unified refusal policy across teams, and boundary-anchored G4 self-exclusion with a `(deleted)` filter (review rounds v3–v6; full pin-surface re-run at the final tip).

### Fixed — POK write-gate CHECK+FIX: heuristic fallback + quick-group verdict-shape hardening + final evidence round

- **Part C — heuristic fallback (`daemon/services/pok_gate.py`, `daemon/tools/pok.py`).** An unavailable judge is decided by deterministic code: heuristic-fallback admission with a ledger marker, an audit log line and a dedicated counter, plus unavailable-reason validation and verdict-source attribution.
- **Quick-group verdict-shape hardening.** The gate judge now reads both-fields verdicts, accepts a complete verdict on length, escalates in one shot, logs the enriched shape; default cap 8192.
- **Final evidence round.** Post-gate pinned-refusal proof — the decision fires while the counter stays unmoved and nothing is written; pack `test/packs/pok_gate_heuristic_fallback_sonic_test.sh` registered in `.agents/tester/PACKS.md`.

## [v0.32.11] — 2026-12-03

### Fixed — corrective FIX generation allocation (commission `fix/corrective-gen-max-plus-one`)

- **The defect.** The corrective FIX path minted the corrected child at `skill.generation + 1` (the parent's slot plus one) rather than at the family's next free slot. An A/B pair's two arms are adjacent generations `(g, g+1)`, so the LOWER arm's corrective child collided with the UPPER arm's existing row. The child generation is now derived as family `max(generation) + 1` over the whole `(project_id, name)` family (`SkillRepository.next_generation`), counting inactive and superseded rows so a deactivated slot is never re-minted.
- **Narrowed collision predicate.** `_is_generation_slot_collision` now reads the driver text only (SQLite column-signature positive; PostgreSQL constraint-name positive; NOT-NULL / FK / other-UNIQUE negative), so an unrelated integrity error is re-raised untouched instead of being mistaken for a slot race.
- **Bounded retry + typed refusals.** A single race retry on a genuine slot collision, then a typed `SkillGenerationAllocationExhausted`; a missing generation helper fails closed with `SkillGenerationHelperMissing`. Both typed reasons surface in the tool envelope as DATA.
- **Anti-rigging pin.** The NON-corrective FIX path keeps `parent + 1`; mutating it to `max+1` turns the pin RED.
- **Coverage.** New `tests/unit/test_skill_corrective_generation_allocation.py` (22 nodes) wrapped by `test/packs/skill_corrective_generation_allocation_unit_test.sh` (pack floor 22) and registered in `.agents/tester/PACKS.md` — no existing pack executed the file before this (orphan closed).

### Inherited from `origin/latest` since base `8cae66dd7`

- 66 upstream commits, chiefly the upgrade-journal tear-proof Phase A (shared verdict vocabulary across the shell / daemon / launcher lanes, durable validated journal writes, bounded-history rotation, the torn-journal-tolerant sidecar resolver and its rollback/close rungs), plus the lane's census/pin packs and documentation. `daemon/migrations/versions/` is unchanged across this release.

## [v0.32.10] — 2026-12-02

### Fixed — the PP1 rail no longer announces a gap it closes in the same call (commission sfw-pp1-rail-fix — the v0.32.4 verdict lane's review blocker)

- **The regression (sonic-reviewer, v0.32.5 verification; TEST: PASS, REVIEW: NEEDS-REVISION).** v0.32.4's rail (`_warn_on_outstanding_gap`) ran BEFORE the notify loop: after carrier A's enqueue threw and the S15 compensation restored the watcher row, carrier B found the row, saw `claimed ⊄ delivered` at ENTRY and emitted the pinned `PP1 zero-watcher terminal fire … the terminal report is NOT being delivered` — then delivered the report in the very same call. The false WARN also burned the once-per-work_id slot and stamped `verdict="warned"`, silencing the observer twin, so the false WARN was the only PP1 line for a work that WAS delivered. The base warned only on an empty watcher list; this false verdict did not exist before v0.32.4.
- **The fix (observability only — `daemon/services/work_notifier.py`).** The announcement now runs AFTER the carrier's delivery attempt (after the notify loop AND the S15 compensation) and fires only when a gap that existed at the carrier's ENTRY (captured before its own CAS claim) still holds one of the SAME watcher ids. A gap the carrier closes by delivering is never announced; a gap that persists (the retry fails again, or the compensation lost the row) still warns EXACTLY ONCE across both carriers with the observer twin silent. The pinned literal, the once-per-work_id slot and `undelivered_watchers=N` are unchanged; the claim CAS, the notify loop's delivery semantics, the enqueue, the arm/settle path, the fail-open, the deferral/coalescing lane and the wake-the-caller binding are untouched.
- **The pins (`tests/unit/services/test_zero_watcher_verdict_truthfulness.py`, 20 → 25).** Pin (f) now resets the transport before the second carrier — the compensated retry DELIVERS → zero PP1, one delivery, slot not burned. New (j): the blocker regression (zero PP1 across both carriers, exactly one delivery, no duplicate-carrier record). New (k)/(l): the genuine-gap counterparts — exactly one PP1 (at the truthful zero-watcher branch when the row is gone; at the moved emit site when the retry fails again), twin silent under its real `_notified_count == 0` precondition. Two documentation pins for the read-only-rows asymmetry. With the pre-fix notifier swapped in, the discriminating pins (f)/(j) go RED — the regression pin has teeth.
- **Records corrected.** The `sched_fire_watch_verdict_observation` PACKS row now records the merged-tree result (RESULT: PASS, PASS=14 FAIL=0) with its red-by-design pre-revision history kept visible. The read-only (`matching_readonly`) rows statement is corrected: those rows ARE recorded in the ledger's `delivered` set on a successful terminal enqueue but NEVER in `claimed`, and `was_work_delivered` requires a non-empty `claimed` — so a read-only-only delivery is never recognised as delivered (narrow multi-kind/mission residual, documented; the row survives by design).
- **Adjacent, NOT fixed:** the sibling `PP1 zero-claimed terminal fire` branch can still call a CAS loss a gap when a concurrent winner delivered — same false-verdict class, own commission.
- **Release mechanics (why this is v0.32.10, not v0.32.9).** The lane's first cut, **v0.32.9** (tag at `d3585f599`), was pushed but NEVER STAGED: `stage.sh live` refused rc=78 on the scripts-family coverage guard — the stamp on `latest` (`PIPELINE_SCRIPTS_REV` / `PIPELINE_SCRIPTS_FLOOR_COMMIT` = `a21c6e2b0`, inherited from the disk-safety composition `fd4acbaf1`) did not contain `scripts/maintenance/disk_inflight_detector.py` and `run_disk_inflight_detector.sh`, which that lane declared into the shipped executor family. The house single-writer bumper (`scripts/bump-pipeline-floor.sh`) re-pinned BOTH constants to `fd4acbaf1` in one verified commit (`744a7e86c`; stamp gates PASS=48/0, family payload ALL PASS), and the staged release is **v0.32.10**. v0.32.9's slot is consumed (a pushed tag is never re-cut).

## [v0.32.8] — 2026-12-02

### Added — read-only "Ari is managing Empyrea" setting (commission ari-managing-empyrea)

- **The read-only row (DEFAULT OFF).** The settings page now carries a read-only "Ari is managing Empyrea" row. While the flag is off the whole section is ABSENT from the DOM — no heading, no row, no greyed-out placeholder; while it is on the row renders as text + value with NO toggle, NO input, NO button and NO save affordance. The literal is a static template text node (`frontend/src/app/pages/settings/settings.component.html:362`) — one rendering, no parameterisation, no i18n, no config.
- **The read surface (GET-only, scope-gated).** `GET /api/settings/ari-managing-empyrea` (scope `settings:read`) returns `{ "enabled": bool }`. It is GET-only by design — there is no PUT/POST/DELETE for this path — and the flag is deliberately NOT a managed key, therefore it is NOT settable through ANY API. The env truth is re-read PER REQUEST (never boot-cached, never TTL-cached), so an operator flip is visible on the next load with NO daemon restart.
- **The flag.** `ENSEMBLE_ARI_MANAGING_EMPYREA_ENABLED` — absent ⇒ off (the shipped default; the `.env.example` entry stays COMMENTED out), and any value other than `1` / `true` / `yes` (trimmed, case-insensitive) FAILS CLOSED to off. No DB tier, no yaml block, no boot-time decision behind it.
- **The pins.** Backend 40 nodes (`tests/unit/routers/test_ari_managing_empyrea.py`); the lane fence 12 (`tests/unit/test_frontend_lane_agents_fence.py` — the `agents/`-path pin, the house prompt-baseline check and the armed-ness leg); the token-purity gate 12 (`tests/unit/test_ari_managing_empyrea_token_purity.py` — the bare token form has ZERO hits across the lane's files, the `_ENABLED` form has exactly 8); the FE pins 6 + 3 (component + service).
- **The acceptance pack.** `test/packs/ari_managing_empyrea_unit_test.sh` (`ari_managing_empyrea_unit_test`) is the lane's registered gate — leg-a the backend pins 40/40, leg-b the lane fence 12/12 with the armed-ness leg RUNNING (not skipped), leg-b2 the token-purity gate 12/12, leg-c the six FE jest specs 329/329. Measured on the merged tree (2026-12-02, tip `bae765411`): the pack RESULT is **PASS** — `RESULT: PASS (a:PASS b:PASS b2:PASS c:PASS)`, exit code 0, **no leg skipped**. Evidence: `.agents/tester/RESULTS/2026-12-02-ari-managing-empyrea.md`.
- **Base-debt repair (TEST-ONLY).** The FE settings spec hardcoded New York's offset as `America/New_York (UTC-04:00)` — the SUMMER (EDT) offset — so it was a DATE-DEPENDENT red (in December the zone is EST/UTC-05:00). It is BASE-ATTRIBUTED: the identical 2 failures reproduce at the lane base `4bf02c122` ⇒ 0 lane-caused failures. Fixed in this release: the expectation is now DERIVED FROM THE RUNTIME's current offset (one shared `currentUtcOffsetLabel()` helper — `Intl.DateTimeFormat` + `longOffset`; no frozen clock, no hardcoded month), so it is correct in ANY month and still REDs on a wrong offset (mutation-proved). No product code touched.

## [v0.32.4] — 2026-12-02

### Fixed — the PP1 zero-watcher verdict is now truthful (commission sched-fire-watch-settle-fix)

- The v0.32.3 schedule-fire creator watch armed, committed and DELIVERED correctly; the alarm that reported it missing was FALSE. Live proof on the v0.32.3 daemon (jobs `6642780f` armed 01:07:01, `3cbccaeb` armed 02:07:07, `9f37a5a9` armed 03:07:08): all THREE armed watches were CLAIMED and delivered their terminal `[JOB_EVENT]` to the creator (the 01:07 delivery is events row 93016; the creator's task 54385 consumed it), while BOTH carrier sites logged "PP1 zero-watcher terminal fire … the terminal report is NOT being delivered" for the SAME work — the SECOND terminal carrier for a work (the observer's JobItem finalize, mirror token `settled`) finds zero watchers because the exactly-once watcher claim already consumed the row. Three of three: a liar, not a hole.
- The zero-watcher verdict is now truthful. A per-work ledger records the watcher rows the CAS claim returned (CLAIMED) against the watchers whose enqueue actually succeeded (DELIVERED); "delivered" means `claimed ⊆ delivered`. A work with a PARTIAL delivery is NOT delivered, so the owed watcher's gap stays visible — the genuine WARN fires at the next terminal carrier and names `undelivered_watchers=N` (failure visibility is never reduced). The notifier owns the verdict and the observer-outbox twin consults it, so a genuinely undelivered work warns EXACTLY ONCE across both sites and the two sites agree by construction; the twin's WARN survives only as the fallback for a `notify_watchers` that returned 0 without a verdict. A delivered work now logs a distinct `duplicate terminal carrier after delivery` record instead of a false gap.
- The genuine delivery-gap WARN is unchanged: same literal, same once-per-work_id dedupe and cap, same `work_id[:8]` / `status=` / `job_completed` recovery pointer, same non-terminal carve-out. Nothing about WHEN or WHAT is delivered changed — no arm/settle change, no fire-path change, no deferral/coalescing change, no wake-the-caller change.

### Added — real-PostgreSQL coverage for the schedule-fire creator watch (the v0.32.3 lane's open residual)

- New real-PG suite (`tests/e2e/test_sched_fire_watch_pg_out_of_tree.py`, 4 nodes; registered pack `sched_fire_watch_pg_acceptance`) closes the v0.32.3 handoff's open residual "The PostgreSQL dialect of the `add_watch` upsert — SQLite only": the two legs run in SEPARATE PG sessions/transactions, the upsert is one statement (`INSERT … ON CONFLICT (job_id, instance_id) DO UPDATE`) and a second call updates the same row, the settle lookup is keyed on the fire's own work id with NO instance-tree filter (so an out-of-tree creator is found), and the terminal fire CAS-claims the row and enqueues the `[JOB_EVENT]` to that creator while the second terminal carrier then finds zero rows.

### Note — the blast radius of the fixed verdict is the whole nest, not the fire path

- The fixed code is the shared settle path (`work_notifier.notify_work_watchers` + the observer-outbox twin), fed by every terminal carrier of every work. Measured on the live daemon over 00:00–04:00Z: 152 PP1 lines across 73 distinct work_ids (86 of them from the observer twin). Only ~3 of those work_ids were armed schedule-fire watches; the rest are works with no watch row, where a loud warning is correct behaviour. The fix does not silence those: the verdict is suppressed only when the ledger proves an actual delivery, so a `failed` terminal report that was never delivered keeps its warning (verified: the three `status=failed` work_ids `709a1e0b`, `c931dac9`, `e28200c4` had no delivered `[JOB_EVENT]` and no watcher rows).

## [v0.32.3] — 2026-12-01

### Fixed — scheduled-fire creator watch: masquerade dedup arm + deferred lane (commission sched-fire-watch, revision bounce)

- **Masquerade dedup arm (F1).** On the substrate's idempotency-key *masquerade* (a terminal/TTL fallback re-insert carrying the fire's own mint, which the compensation then cancels), the creator's watch stayed keyed on the cancelled phantom row, and the cancel's `[JOB_EVENT] cancelled` — awaited inside `enqueue_message_job` — could revive a COMPLETED creator for a fire that never happened. Two legs: `JobQueueService.cancel_job` gains a keyword-only `notify_watchers=True` (default byte-identical; the masquerade compensation passes `False` — the ONLY arm that suppresses the notify), and `AsyncMessageResult` reports `dedup_arm` / `dedup_job_cancelled` so the new shared `settle_creator_watch` helper DROPS the row (a genuine dedup still re-points the watch onto the authoritative id). Both scheduler lanes settle through the one helper.
- **Deferred lane (F2).** `_defer_delivery` now arms the creator watch under the same identity gate (`creator != recipient`), so a `reuse_instance` mapping re-armed onto a different instance keeps its watch exactly when the creator is busy. The deferral's WHEN and the coalescing are byte-unchanged: a coalesced fire (2+) still never enqueues, so it arms nothing — one watch per minted deferred JobItem. Self-alarms arm nothing on both lanes.
- Pins 15 → 23 (`tests/unit/services/test_schedule_fire_watch.py`); the acceptance pack stays registered. The `tests/job_queue/` base-red count is 20 (identical on base and tip), correcting the v0.32.2 handoff's 19.

### Note — version-site drift at the base of v0.32.2

- The v0.32.2 bump aligned FOUR version sites that had drifted three ways at `471d1c078` (`pyproject.toml` / `uv.lock` at 0.32.0, `daemon/__init__.py` at 0.32.1, the `/health` test literal at 0.32.0); its entry below credited only the test fix. This bump moves all four to 0.32.3 together.

## [v0.32.2] — 2026-12-01

### Added — schedules fire WATCHED by their creator instance (commission sched-fire-watch)

- When a schedule fires, the schedule's creator instance now subscribes to the terminal event of the job that fire created and receives the same `[JOB_EVENT]` a `job_create(..., watch=True)` caller receives — including when the creator is idle or terminal at fire time (a completed creator is revived to receive it).
- The watch is armed per fire on the fire's own work handle and subscribes to terminal events only; it is skipped entirely for a schedule with no creator instance (API-created schedules) and for a `reuse_instance` self-alarm, where the creator is the actor and the event would be self-echo.
- Unchanged by this release: the firing path's wake timing, the deferral/coalescing lane, the wake-the-caller binding, and the `schedule_executions` receipts.

### Fixed — `/health` version assertion drift (pre-existing base-red)

- `tests/test_api.py::test_health_check` asserted the version reported by `/health` against a stale literal: the v0.32.1 release bumped `daemon/__init__.py` to `0.32.1` without updating the assertion, so the test has been red on origin/latest since v0.32.1. This bump aligns both sides at `0.32.2`.

## [v0.32.0] — 2026-11-30

### Added — token-cost Phase 0 + 1a + 1b

- Phase 0 quick wins (10f4a0261): slimmed spawn_instance/send_message docstrings (-3,969 tok/turn), bash head+tail truncation (front-slice fix), blueprint progressive disclosure for tool-bearing roles, turn-1 skill dedup, metadata absolute cap, bounded proc_logs. Six kill switches, default ON.
- Phase 1a (bc5465541): blueprint scope-trimming for roles without blueprint_get — blueprint block 6,905 -> 3,314 mean o200k tokens (-51.99% per turn), fallback 14.29%; kill switch ENSEMBLE_BLUEPRINT_SCOPE_TRIM.
- Phase 1b (22725eda0): pure-Python output compactor at the bash/proc capture seam — corpus-relative -14.18% (pytest --collect-only -59%); failure visibility never reduced; kill switches ENSEMBLE_OUTPUT_COMPACTOR / ENSEMBLE_OUTPUT_COMPACTOR_FAMILIES.
- Release prep (c52562dc7, 50921ed65): prompt-artifact baseline re-stamp (217 rows), two release-doc corrections.

### Fixed — air-gapped audit lane freshness stamp (commission audit-stamp-followup)

- Stamp `tool_versions` parsers anchored (were "64"/"10.0"/"30.1"/"76.2"; now "1.26.1"/"v1.10.0"/"8.30.1"/"0.76.2") — the greedy unanchored sed in `mirror-refresh.sh` replaced with the anchored parsers already used by `precondition.sh`.
- Freshness stamp v2 carries three distinct times (`trivy_db_updated_at` build time, `trivy_db_downloaded_at` download time, `verified_at`/`verified_at_epoch` verified-fresh); `refreshed_at`/`refreshed_at_epoch` removed (renamed).
- No-op refresh no longer claims "updated": trivy skips the download when the DB is fresh (metadata.json byte-identical) and prints `trivy DB: verified, not downloaded`; only `verified_at` moves; `trivy_db_downloaded:false`.
- Consumers refuse wrong-tool_versions / expired / pre-v2 stamps; cure is a re-run of `mirror-refresh.sh`.
- Docs corrected: flat `<ID>.json` layout proven by the 2026-11-30 live refresh (10,077 entries, atomic swap); schema v2 pinned in the guideline §6 and README "Freshness stamp (schema v2)".

### Deferred

- Critical-notes cap counting fix (anomaly aca31611) — deferred to the next release.

## [v0.31.68] — 2026-11-29

### Added — liveness instrument truth (commission fix/liveness-instrument-truth, merged onto v0.31.67)

- Liveness Truth Surface (read-side): `daemon/liveness_vocabulary.py` (stdlib-only leaf) + `daemon/services/liveness_truth.py` (classifier, two-class model, first-class `UNKNOWN`); `TaskRepository.list_live_delivery_tasks_for_instance` / `list_live_process_report_carriers_for_instance` restored; shared mission-obligation predicate; reconciler drift sink; deterministic `get_by_instance` ordering (`created_at DESC, id DESC`).
- Watchdog convergence: Leg-1 REQUIRED tri-state, Leg-5 mode-aware via the shared predicate, `None`-is-`UNKNOWN` at the dispatch site, ratchet clears on terminal / wake-source / live-delivery-task, per-tick stats; `child_reports` reader swap; RDRS mission-settled re-evaluation hook with LS-1..LS-6 loop safety.
- Witness-anchored recency (`last_activity_at` no longer read): heartbeat leg, `stale_running_sweep` C1I/C2 relaxation, and the dead resume-failure write replaced with a guarded CAS (`transition_status_if`, `allowed_from=("running",)`).
- Fix-loss only — zero migration delta vs v0.31.67 (`rollback_safe` by adjudication); no new config knob, no new terminal writer; husk lane and F-REVIVE landed hunks untouched. Every predicate change carries head-GREEN + base-RED + mutation legs with `PYTHONPATH` import provenance.
- Merge-time test debt: two stale lane-local structural pins re-stamped for the merged husk ⊕ liveness tree (`d142e92cc`, `bcc56eaa1`); liveness packs registered in `.agents/tester/PACKS.md`.

## [v0.31.67] — 2026-11-29

### Added — Engine-native husk-recovery lane + dispatch-intent stamp (commission never-dispatched-husk-recovery)

- Engine-native job `husk-recovery` — the reconcile-on-read half of the never-dispatched-husk fix: on its own cadence (default 300 s) it classifies never-dispatched husks (spawned instances whose dispatch was lost) and class-4 rows (a non-terminal instance whose LATEST task is terminal with no live task), writes `husk_recovery_ledger` rows, and ACTS only when explicitly armed. **DORMANT BY DEFAULT** — `ENSEMBLE_HUSK_RECOVERY_MODE=observe`, `ACT_TERMINALIZE=0`/`REDISPATCH=1`/`NUDGE=1`/`NOTIFY=0`/`RETIRE=0`; the switch hierarchy is `ENSEMBLE_ENGINE_ENABLED` → `ENSEMBLE_ENGINE_SHADOW_MODE` → `SERVICES_HUSK_RECOVERY_USE_ENGINE` → `ENSEMBLE_HUSK_RECOVERY_MODE` → the per-act switches (levels 1–3 restart-scoped, levels 4–5 tick-scoped). STAGED ONLY — no promote; the arming ladder is DOCUMENTED, NOT EXECUTED (ruling R4) — the operator runbook with the 7-step ladder, per-step rollback, the ledger-reading queries and the classification vocabulary: `docs/runbooks/husk-recovery-lane.md`.
- Dispatch-intent stamp at EVERY spawn/mint site (write-once, zero migration): `none-by-design` / `inbound-message` / `schedule-fire` / `spawn-brief` stamped into `instance_metadata` inside the spawn transaction — the Gate-0 discriminator that tells a by-design session (`/new`) apart from a lost dispatch, so the detector's classification is EVIDENCE-first (the structural conversation test decides only for legacy rows).
- `husk_recovery_ledger` — the append-only decision substrate (NEW table + 2 indexes, additive migration, `UNIQUE(idempotency_key)`): 8 CHECK-constrained kinds (`observed|loss|redispatched|nudged|notified|retired|refused|terminalized`) × 18 CHECK-constrained classifications; `observed` rows are deduped per `(instance, classification)` per `boot_id` and pruned by the lane at 30 days (act / refusal / loss rows never pruned); the DB CHECKs make the vocabulary FAIL-CLOSED.
- Spool-first inbound payload on `processed_external_messages` (5 additive columns, `payload`/`state`/`instance_id`/`updated_at`/`edit_token`): the tri-state spool (`marked` → `enqueued` → `lost`) keeps the full payload so a lost inbound is RE-DISPATCHABLE, not just detectable; the deliberate two-default divergence (DB default `enqueued` for legacy rows, ORM default `marked` for new rows) is the legacy-safety boundary.
- Class-4 terminalize-to-match act (armed only): `failed → error`, `cancelled → terminated` (per-verdict terminal reasons `task_terminal_mismatch_failed`/`task_terminal_mismatch_cancelled`), evidence preserved (the task row survives), ONE ledger row + ONE `InstanceOpsAudit(action="husk_terminalize")` row written INSIDE the act's transaction — the idempotency key is claimed ONLY by a committed act; a COMPLETED latest task is NEVER terminalized in v1 (root `SESSION_IDLE_BY_DESIGN`, child `COMPLETED_NOT_LANDED_CHILD` — surface-only). Root-failure escalation (Seam E, ruling R9): a ROOT task failure now terminalizes the instance (conditional write, idempotent with the live writers), files ONE full-id text-free ERROR at every authoritative task-FAILED transition (`error_sha256` prefix — never the text), and files an anomaly row through the house service, fail-open.
- Boot-wiring type fix: the engine registration pass composes observer + native specs through ONE production helper `compose_boot_specs` (a tuple + list `TypeError` previously waited at boot for the first native service).

### Fixed — Inbound loss made loud and re-dispatchable; Discord redelivery dedupe

- Inbound loss is LOUD at both delivery paths (durable enqueue + live injection): an id-bearing ERROR (`instance_id`, `source_id`, `external_msg_id`, `stage`, `intent.kind`) plus a `loss` ledger row (`actor='intake'`) and the spool row kept at `state='lost'` WITH the payload — the original defect (a crash before enqueue silently dropped the message forever) is now detectable, attributable and re-dispatchable when armed. Registry dedupe moved to mark-enqueued AFTER the delivery commit (mark-before-enqueue was the loss window), and the dedupe identity is source-aware: Discord nested ids are flattened to one stable external id so redeliveries dedupe instead of double-spawning (an edit-driven redelivery is an explicit `redrive`, never a silent dedupe — W-8: an edit re-arriving with the same id MUST be dispatched).
- Source-aware spool decision fail-closed at the registry call site: an unknown source ⇒ loud loss, never a guessed default; `record_intake_loss` is offloaded off the event loop; the injection-path `mark_enqueued` is best-effort (R1) and every `set_injection` success clears the spool payload.
- A root task failure is no longer SILENT end-to-end: the pre-existing parent-guard early-return (no parent to notify ⇒ DEBUG and nothing) is closed by an explicit root branch, and the stale-task wedge caller opts out EXPLICITLY (ruling E-Q1) because its wedge-resolution hook owns the root transition out of `WAITING_CHILDREN`.
- The failure-path instance-status writer census is pinned LIVE (three classes: `writer` / `dead` / `read`), including the DEAD resume-path writer (`manager.py:17079` calls `update_instance`, which is NOT defined on `InstanceRepository` — routed F27, not fixed here) — nobody can later rely on a writer that has never written.

## [v0.31.66] — 2026-11-28

### Added — receipt-truth classifier for scheduled fires (commission scheduled-fire-supervisor-receipt)

- Receipt-truth classifier — the scheduled-fire supervisor now classifies a fire's delivery lineage into SIX states (`LIVE` / `LANDED` / `DEAD` / `BEGAN` / `NO_DELIVERY` / `UNKNOWN`) instead of inferring liveness from the session instance's status.
- Marker columns — `schedule_executions.redrive_attempts` (`INTEGER NOT NULL DEFAULT 0`) and `schedule_executions.supervisor_terminalized_at`, via the additive migration `daemon/migrations/versions/20261127_000001_add_schedule_execution_redrive_columns.sql`; the matching schema-heal ALTERs live in `daemon/manager.py` (the `redrive_attempts` counter is NOT NULL DEFAULT 0 on BOTH drivers — a NULL counter would make the refusal-loop bound compare NULL and refuse every claim).

### Fixed — the scheduled-fire supervisor no longer false-terminalizes a legitimate long-running fire (commission scheduled-fire-supervisor-receipt)

- No more flat-deadline verdict — the supervisor no longer judges a fire by the session instance's status or by a flat 180 s deadline; a legitimate long-running fire (the 63-minute incident) is no longer written `failed-to-dispatch` and re-written on every 300 s tick.
- Liveness keys on the fire's OWN delivery lineage (JobItem / MessageQueue / Task); a `completed` instance is no longer treated as dead lineage.
- The delivery-completed callback and the heal seam can now close a wrongly-terminalized receipt; terminalization is sticky and idempotent.
- Re-drives refuse while delivery lineage exists (the residual second-delivery vector is now designed, not incidental); the re-drive cap no longer counts refused attempts.

### Changed — supervisor log levels (commission scheduled-fire-supervisor-receipt)

- The first terminalization of a receipt logs at WARNING; repeat terminalizations log at INFO.

### Known limitations (honest)

- The 48 legacy `queued`/NULL receipt rows and 15 queued/NULL receipts are a DATA BACKFILL (operator decision) — NOT addressed by this release.
- Historical false `failed-to-dispatch` rows are not rewritten.
- PostgreSQL runtime execution of the new lineage SQL was not exercised in this lane (compile-verified only).
- The frontend tree-level P11 pin remains red upstream (`bd86f6aa7`).

## [v0.31.65] — 2026-11-28

### Added — `ens_system_log_search` gains optional `start_line` (1-based) to anchor the search window at an earlier line; default path remains byte-identical, window bounded at MAX_LINES_SCAN (50 000), no SQL/migration.

### Fixed — revive-wedge terminalization: a revived child that already delivered a report can terminalize again (Component A; staged, NO promote)

- Root cause: v0.31.52 widened the report-mint guard in `daemon/services/child_reports.py` from anchor-exact to a per-child LIFETIME PREFIX. The guard early-returned `idempotency_skip` BEFORE the terminal status flip, so a revived child that had already delivered a report could never terminalize and stayed `status='running'` forever — LIVE and FLEET-WIDE. The narrow replaces that with a TWO-ARM guard: ARM A suppresses a same-anchor duplicate (including a prior COMPLETED report), and ARM B suppresses only while an OUTSTANDING obligation exists in `ready`/`processing`. Policy, stated plainly: **at most one OUTSTANDING obligation per child; a delivered prior report no longer blocks a new turn.**
- Terminalization is DECOUPLED from the mint: on suppression the code sets `suppress_mint` and continues to the guarded terminal CAS instead of returning early, still returning `idempotency_skip`; the B4 cycle-2 re-mint (gated on the row now being COMPLETED) can therefore fire. The dead-code twin guard is kept in lockstep with the live one. The Shape-B stale-running sweep file is NOT modified — its existing drive now TERMINALIZES the victim, so the victim leaves the candidate set after one tick and the 2–7 s per-victim checkpoint read is paid once per victim, not eliminated. A revived child's new turn now produces a second report row that the parent receives: this is the intended behavior change, not a leak. No new table, column, index or migration; no lifecycle action in this lane.
- Residual R-K2 is DISCLOSED, not hidden: an ARM-B suppression drops the newer turn's report. The loss is now observable and countable (below) rather than silent. INTERIM posture until this release is LIVE: cold-spawn all follow-ups; do NOT reuse/revive a completed instance. This posture lifts when the release promotes; staging alone does not lift it. STAGED ONLY — the Emperor's ceremony owns the flip.

### Added — R-K2 observability records for the mint guard (Component A)

- Every ACTUAL ARM-B suppression emits one loud `child_reports|arm-b-suppress` record carrying the child, BOTH anchors and the outstanding marker id plus `loss`/`total`; the defer path emits nothing. The module-level `_ARM_B_SUPPRESS_LOSS_TOTAL` counter increments by one ONLY when `loss=1` — the R-K2 content loss where the newer turn's report was actually dropped; a same-obligation no-op is `loss=0` / +0. The running total rides in every such line and resets on daemon restart.
- Also shipped: an ARM-A-only suppression emits one `child_reports|arm-a-suppress` WARNING (child + both anchors + the matched marker id + status), and a mint that proceeds while an older obligation for the child is in `retrying` emits one INFO `child_reports|retrying-obligation` record — `retrying` is deliberately NOT a blocking status.

### Fixed — revive-wedge terminalization: a parent now completes at the moment its last child finishes (Component C; staged, NO promote)

- The defect: the completion guard's pending-task count refused a parent's completion when the parent's own queue held the WaitingChildren watchdog's OWN wake notice — a notice that exists only to tell the parent to complete — or a PENDING task that was already dead. The specimen logged `completed message with 0 pending children but 1 pending task(s), deferring completion (pending-tasks guard)` while the parent held its job row and its queue lock for hours (a fleet-wide follow-on job was blocked for 21+ h).
- The fix, stated as policy: (1) a PENDING task whose message is a WC-watchdog notice (`source` ∈ {`system:watchdog`, `system:watchdog:wedge`} or metadata ∈ {`watchdog_notice`, `watchdog_escalation`, `watchdog_release`, `wedge_notice`}) NEVER defers the completion it exists to trigger — at the pending-task seam OR at the root's own-queue leg alike (by leader ruling D32 the root's own-queue count excludes the SAME watchdog family; the shared queue predicate is unchanged for every other caller); (2) a PENDING, non-deferred task older than 60 s (`DEFAULT_MIN_PENDING_AGE_SECONDS`, naive-UTC frame) is treated as DEAD and does not defer completion — the semantic mirror of the repo's own orphan rule, so a dead task can no longer defer a completion for hours. **The dead-task rule applies at the ROOT guard only**: the non-root guard keeps counting a stale task, because its ladder has no own-queue leg and dropping it there would let a child report to its parent prematurely (the `777eff96` regression class) — the accepted cost is a delay, never a premature report. The pre-existing INJECTED-report exclusion is unchanged.
- Portability and premature-terminal protection: the exclusion is ONE portable ORM expression — PostgreSQL renders `->>`, SQLite renders `JSON_EXTRACT` — with no dialect branch, no raw `?` operator and no `text()` containing `?` (SQLite reads `?` as a bind placeholder); the root backstop stays REAL — a stale task whose message row is READY still defers the completion, and a fresh pending task still defers on both paths. The watchdog's DELIVERY semantics are UNCHANGED (it still wakes the parent; the notice bodies, cooldowns and episode bookkeeping are untouched); no config flip, no env knob, no migration, no index, no lifecycle action.
- Also shipped (the tool-invocation lane): a suppressed mint on that lane used to be SILENT — the lane returned before the shared suppression branch that carries the record emit and the locked counter bump. It now emits the same loud `child_reports|arm-b-suppress:` record and advances the same loss counter, so an ARM-B suppression is logged AND counted on that lane too; the lane's outcome value is unchanged.
- NOT fixed by this release (disclosed): the general "running-by-status / finished-by-fact" liveness-gate class — an own commission is owed (watchdog W-B liveness gate + `mission_live_guard` + the frozen `last_activity_at` clock) — and the two zombie roots observed on 2026-11-26 cannot be hand-killed (the fleet terminate budget is 3/3): they are reaped only if a NEW completion evaluation happens after the fix is LIVE, which is not guaranteed. STAGED ONLY — the Emperor's ceremony owns the flip.

## [v0.31.61] — 2026-11-26

### Added — Truthful schedule listing + live-scoped label namespace, Phase 1 (commission schedule-listing-truth-phase1)

- Schedule listing truth (architecture v4 §4.1–§4.4, Phase 1) — a windowed (chain-mode) row lists as its EFFECTIVE recurrence, `weekly (windowed)`, with its window (start/end/weekday/timezone) echoed from the stored chain block instead of the stored "once"; READ-SIDE only — no migration, the stored config is never rewritten. `next_run_at` has ONE source on EVERY surface (tool list, REST list, REST GET, REST PUT, and the tool-update echo): the STORED config, through the one shared helper `row_next_run`. There is NO adapter-derived path — the earlier "demoted to an explicit fallback" wording no longer holds — so no adapter sentinel (e.g. `__PAST_LATENESS_CAP__`) can reach a response. The row's `project_id` (project scope) is surfaced on both surfaces.
- Disarmed rows tell the truth — ARMED = `enabled` AND status ∉ {cancelled, stopped}; a DISARMED row (cancelled, stopped or paused) renders NO next-fire on ANY surface, and every schedule surface (tool list, REST list, REST GET, REST PUT, and the tool-update echo) exposes `enabled` + `armed` so the operator can SEE that the row is disarmed. The listing RENDERS, it never fabricates; a disarmed row KEEPS its stored-config timezone warning (only the fire instants are gated).
- Last-fire + status rendered AS STORED — every LISTING surface (tool list, REST list, REST GET, REST PUT) renders last-fire and the stored execution status from `schedule_executions` exactly as stored (the REST surfaces gained the missing status echo); nothing is synthesized. The tool-update echo is not a listing surface: it carries NO last-fire and NO execution-outcome echo (it does carry the schedule's own `status`). The listing RENDERS, it never fabricates: the stored `last_execution_status` is NOT evidence that a turn ran — outcome-truth (instance linkage + terminal status) is owned by the execution-receipt lane (job d271db9d) — and the code carries that assumption note at every render site.
- Live-scoped label namespace — BOTH create-time and rename-time label uniqueness are scoped to LIVE rows: a cancelled row keeps its name for history but no longer owns it, so the label is reusable. A rename EXCLUDES the row being renamed (a row never conflicts with itself); a live/live rename collision is refused with HTTP 409 code `SCHEDULE_LABEL_CONFLICT` (the same token the create path already used); a rename onto a CANCELLED row's label is ALLOWED (dead labels are reusable); a rename to the row's own name is a no-op. Resolution PREFERS the live row and REFUSES a live/live ambiguity (REST 409 `SCHEDULE_LABEL_AMBIGUOUS`); the terminal-row semantics are preserved (no live row ⇒ the historical first-match lookup). The namespace check FAILS CLOSED: an unavailable label-namespace scan raises `LabelNamespaceUnavailable` instead of answering "no conflict" — REST refuses with 503 code `SCHEDULE_LABEL_CHECK_UNAVAILABLE`, the agent tool with its usual ERROR string; the historical first-match fallback is guarded the same way.
- Canonical maintenance seed row — the seeder writes CANONICAL recurring rows (`recurrence=weekly` + cron + local_time + timezone) under a DISTINCT label with NO chain block, but only on a FRESH install: the boot guard's lookup order (legacy id → legacy name → canonical id → canonical name) finds a LEGACY chain row first and never writes a canonical row on such an install. The archive-aware guard rule (an archived CANCELLED chain is never revived) is preserved. The seed slot stays FIXED — no jitter knob.
- Canonical row self-heals at boot — a STOPPED-but-ENABLED canonical row (identified by its deterministic uuid5 id ONLY — the label alone is deliberately NOT enough, so an operator row squatting the label is never re-armed) is promoted back to RUNNING WITHOUT the chain-specific BR-1 `run_at` re-mint (no chain block is grafted); a legacy-identity row with no chain block is still left alone, and a PAUSED row keeps the operator's intent. A FAILED status promotion is LOUD (ERROR level + `MaintenanceSeedError`; the outcome never reports success), and a canonical row whose promotion failed at seed time is re-armed at the next boot.
- Pins — the architect's pins ship unweakened and unrenamed: `tests/unit/services/test_schedule_listing_truth.py` (5 nodes), `tests/unit/services/test_schedule_namespace.py` (5), `tests/unit/test_maintenance_seed_canonical.py` (3), `tests/unit/test_maintenance_seed_guard.py` (37) and the REST class `TestScheduleListingTruthRest` (2) — all byte-identical to before this round, none carrying a skip or xfail marker. This round adds counter-mutation pins, each with its counter-mutation demonstrated (plant the defect ⇒ RED ⇒ revert ⇒ GREEN): `tests/unit/services/test_schedule_phase1_guards.py` (21) and `tests/unit/test_maintenance_seed_selfheal.py` (5) — 26 nodes together — plus the REST class `TestSchedulePhase1GuardsRest` (12) appended to `tests/test_scheduler_api.py`. The claim is PER-PIN, not blanket: every pin added or strengthened here names the SINGLE edit that turns it RED in its own docstring, and where a rule can only be broken by a COMBINED mutation the docstring says so. The pins the delta review found non-sensitive are re-pointed at the mutation they actually bite (the own-name short-circuit is now pinned by "the namespace scan never runs", the case-variant leg by the exclusion, the label normalisation by its own strip), and the ROUTER's "no adapter-derived next-fire" claim is pinned by the static token pin PLUS a behavioural REST PUT leg (a past-due row with a live adapter renders null). The REST scheduler test file's hermetic per-variable `ENSEMBLE_AUTH_*` fence PRE-EXISTS this round (it landed with `77b6d42bc9` and is present at `710d8e3b6`); this round adds only `repo.list_source_configs = Mock(...)` stubs in the namespace legs. (The pre-existing fence is test-process only: it changes no assertion, no application code, and no prod auth; the pins this round adds do add assertions.) This release adds three further pins — `tests/unit/services/test_schedule_label_ambiguous.py` (6 nodes), `tests/unit/services/test_schedule_namespace_fail_closed.py` (6) and `tests/unit/tools/test_tool_full_doc_scheduling.py` (3) — all nine pins are now selected by LEG 4 of the acceptance pack. The agent-visible fixture `tests/unit/tools/fixtures/module_level_inputs_a_base.json` was deliberately re-baselined: exactly ONE leaf changed (`create_scheduling_tools` → `task_schedule_cancel` → `label.description`, "first match wins on collision" → "resolves to the LIVE row that owns it"), and the re-baseline was REQUIRED — restoring the old fixture REDs the pin.
- Measured — the four protected pin files 50 passed; the two new pin files 26 passed (21 + 5); `tests/test_scheduler_api.py` + `tests/test_scheduler_adapter.py` 183 passed (87 + 96 test functions; the api file gained 14 (2 + 12) vs v0.31.60, the adapter file is unchanged); the e2e integration leg (`tests/integration/test_scheduled_tasks_e2e.py -m integration`) 8 passed; the acceptance pack `tests/packs/scheduled_tasks_acceptance.sh` 282 passed (LEG 4 now selects the nine Phase-1/fix-round pin files — they are pack-gated); the blast-radius set (`test_scheduling_service.py`, `test_scheduling_tools.py`, `test_maintenance_rearm.py`, `test_self_alarm_tools.py`, `test_models_split.py`) 163 passed.
- Phase 2 is NOT in this release — the architect's ruling v4 collapsed it: no generic windowed-scheduling feature and no jitter knob ships here.
- NO promote by this lane (STAGED ONLY — the front door's ceremony owns the flip).

## [v0.31.60] — 2026-11-26

### Fixed — v0.31.54 re-gate residuals (commission dump-health-residuals-v03154)

- Probe overflow guard (item 1) — `scripts/audit/dump_lane_staleness.py` computed `int(round(args.max_age_hours * 3600))` after checking only the PRE-multiply finiteness, so a finite-but-huge threshold (`1e305`) passed that check, the x3600 multiply overflowed to `inf`, and `int(round(inf))` raised a bare `OverflowError` — a traceback at exit 1, OUTSIDE the exit-78 family. The guard now computes the seconds FIRST and tests `math.isfinite(computed_seconds)`, so `nan` / `inf` / `+inf` / `infinity` AND `1e305` all land on the existing `_refuse(REASON_BAD_MAX_AGE)` path. NO new reason slug: the closed reason vocabulary and the runbook one-row-per-slug pin are untouched; the probe's node count stays 39. The probe's sha256 moves `9f87040f07628fd103d72002474c78641048f827e50a200059fb4886d775e153` → `320ea02b245828f9fa166e7e0eb3be8d250671ac10e86f0c81f1b88b0a29939a`.
- POK-gate mutation scratch isolation + fail-closed restore (item 2) — `scripts/pok_gate_prompt_mutations.py` used a hard-coded global scratch dir (`/tmp/pok-gate-prompt-mutations`), so two concurrent runs against different checkouts could overwrite each other's backup and one could restore ANOTHER checkout's file; the old sha256 check ran AFTER the restore (detection, not prevention). Each invocation now gets a unique `tempfile.mkdtemp(prefix="pok-gate-prompt-mutations-")`, removed in a `finally` on success/failure/interrupt; `restore_verified()` checks the backup's sha256 against the pre-mutation sha BEFORE copying it back, and on mismatch REFUSES to install it, rewrites the pre-mutation TEXT and fails the leg loudly. A `POK_GATE_MUTATIONS_DRY_RUN=1` seam (off by default) stubs only the pytest invocations, and a hermetic 5-node test file was added (`tests/unit/test_pok_gate_prompt_mutations_scratch.py`).
- Doc-accuracy corrections (item 3, TEXT ONLY) — the runbook §1 reason is corrected: the canonical detached checkout at `bf4bfde6e` DOES carry `scripts/audit/` but NOT `scripts/audit/dump_lane_staleness.py` (the prior text claimed it predates `scripts/audit/`); the v0.31.54 CHANGELOG R1 bullet is corrected in place and the v0.31.53 bullet now carries the `[corrected 2026-11-25 by the v0.31.54 slice: ...]` marker where the dropped outage-duration claim sat; the nits HANDOFF's "every daemon/** file (no daemon code)" became "no daemon BEHAVIOR touched; daemon/__init__.py carries the version bump", and "both result sets" became "the result set".
- Release-note ownership — the residuals HANDOFF deliberately carried NO release note (the v0.31.54 section describes an already-cut release, and a new section was fenced off to the next cut). THIS section is that cut's release note for items 1 and 2.
- Registry row still stale at this cut (owned by the coverage lane, NOT fixed here) — the PACKS.md row `dump_lane_staleness_probe_unit_test` still pins the PRE-fix probe sha256 `9f87040f…` while the shipped probe now hashes `320ea02b…` (the row's 39-node count is still correct), and the new `tests/unit/test_pok_gate_prompt_mutations_scratch.py` is NOT registered in PACKS.md, so it is not yet gate-verifiable through the registry. Both are the coverage lane's to re-stamp/register.
- Landing — merged `--no-ff` onto `origin/latest` as a genuine two-parent merge (the P11 drift guards only go green on a `--no-ff` first-parent landing). NO promote (STAGED ONLY — the Emperor's ceremony owns the flip).

## [v0.31.59] — 2026-11-25

### Fixed — promote hand-back recovery (board wi-aa89581b)

- promote hand-back false-halt cure (ladder + deferral + rc taxonomy + reason handling) + C-1 severed-continuation fix (board wi-aa89581b); supersedes v0.31.58 (tagged at f418bdd6e, never staged — the integration tip advanced before staging); staged only, not promoted

## [v0.31.58] — 2026-11-25

### Fixed — promote hand-back recovery (board wi-aa89581b)

- promote hand-back false-halt cure (ladder + deferral + rc taxonomy + reason handling) + C-1 severed-continuation fix; staged only.

## [v0.31.56] — 2026-11-25

### Fixed — POK gate judge cycle ceiling + mutation legs (commission pok-gate-timeout-prompt follow-up)

- Judge-cycle ceiling fix (B1) — every HTTP request's timeout is now re-derived from the LIVE remaining deadline inside the judge-client factory, recomputed per facade attempt, so the TOTAL wall clock (300s default, env-tunable via `ENSEMBLE_POK_GATE_WALL_CLOCK_S`, clamps 30s–1800s) genuinely bounds the whole cycle instead of "wall + one attempt". The softer restatement was ruled out: a bound that is 10 minutes because of an accounting detail is the same class as a label that lies about its own source.
- One flat budget (the Emperor's ruling) — the gate gets a SINGLE 300s budget for the gate call REGARDLESS of enforcement mode; a mode-scaled budget is ruled OUT and no enforcement-mode-dependent budget knob was introduced. Reason for the record: the judge-OFF path is a fast subset of the same call, and a mode-scaled budget adds a knob that can LIE if the mode changes mid-call (the semantic-enforcement setting is DB-backed and read per write); one honest bound beats two conditional ones; the Emperor's original ruling on this gate was already flat — "just increase timeout to 5min".
- Observation (NOT a separate budget) — with `pok_gate.semantic_enforcement` OFF the judge still RUNS in shadow, so a slow-but-AVAILABLE provider may consume up to the SAME 300s budget (it was <=45s) while holding a langchain default-executor thread. Disclosed here; the decision to change the budget by enforcement mode is the Emperor's, and this wave did not take it.
- Mutation legs committed — the split-shape / jargon / digest-header / placeholder pins now carry committed mutation legs, via the harness `scripts/pok_gate_prompt_mutations.py`, evidence under `.agents/shared/planning/pok-write-gate/evidence-pok-gate-fix/mutation-split-shape.md`, `.../mutation-jargon.md`, `.../mutation-digest-header.md`, `.../mutation-placeholder.md`.
- Registry refresh — the W2 row's knob text updated and the W1 count moves 172 → 176.
- New pin over the REAL digest header (previously the real header was unpinned).
- Remaining terms of art defined on first use (ACTIVE, INTRA-STORE, KV / board); the frozen R1 wording untouched.
- `llm_call` seam annotations corrected — the seam receives a `JudgePrompt`, not a `str`; arity unchanged.
- Fences held — the semantic judge and the soft-max stay OFF; the ASK contract (one turn, owner-scoped, TTL 1200s, fail-closed) untouched; the authority split untouched; the R0–R5 / R-RET / R-PROV ruleset untouched; no queue, no new agent, no schema change.
- NO promote (STAGED ONLY — the Emperor's ceremony owns the flip); the staged v0.31.55 becomes a SUPERSEDED INTERMEDIATE (left on disk; retention keep-3 owns eviction).

## [v0.31.55] — 2026-11-25

### Changed — POK gate judge timeout budget + self-contained prompt (commission pok-gate-timeout-prompt)

- Judge budget (Emperor's revised ruling of 2026-11-25) — the TOTAL wall clock moves 45s → 300s (5 minutes) and the per-attempt timeout moves 20s → 300s, so a SINGLE judge call may now use the whole budget; the retry budget is UNCHANGED (at most 1 retry). The total is now env-tunable via the NEW knob `ENSEMBLE_POK_GATE_WALL_CLOCK_S` (Pattern C: cached global, one-shot WARN per bucket, clamps 30s–1800s) beside the existing `ENSEMBLE_POK_GATE_TIMEOUT_S`. The per-attempt max clamp moves 180s → 360s — the old clamp would have silently cut a 300s setting down to 180s. CORRECTION (recorded here in v0.31.56): in v0.31.55 this 300s wall was NOT an end-to-end ceiling — the judge client's per-request timeout was captured at client-build time and the failover facade evaluates its wall cap only BETWEEN attempts, so the effective worst case was wall + one attempt (~600s at the new defaults). v0.31.56 fixes this (see below).
- Split prompt — the gate's judge prompt is now SPLIT into two messages: the SYSTEM message carries the role + instructions (the R0–R5 + R-RET/R-PROV ruleset VERBATIM, the outcome set, the exemplar rejections, and the JSON output contract), and the USER message carries the per-write payload (slug, body, the caller's operational claim, and the bounded active-row digest). The house call sends BOTH messages.
- Jargon rule — no bare "POK" appears anywhere in either message, and every term of art (POK, RAG, slug, body, row, digest, verdict) is defined on first use — per the Emperor's 2026-11-25 ruling that a competent agent with zero prior exposure must understand the prompt alone.
- "(unnamed)" root-cause fix — the project name was read off the instance repository, which never carries one, so the prompt ALWAYS said "(unnamed)"; it now resolves from the project repository that actually holds the name, and says so honestly when the name is genuinely unavailable instead of printing a placeholder.
- Pins — the gate's unit file grew 67 → 82 nodes (+15); the W2 pack is now 270 nodes (was 255); the registered packs measured green at 275 (family-key) / 176 (W1) / 270 (W2). The new timeout pins are mutation-proven via a fake clock + fake house client, proving the 300s budget is ENFORCED and that a judge outlasting the wall raises the D2 fail-closed timeout. CORRECTION (recorded here in v0.31.56): the claim that the jargon/split/placeholder pins were mutation-proven in v0.31.55 was overstated — only the timeout leg plus the lock teeth had a committed mutation leg behind them (the substance held, the artifact did not). v0.31.56 commits those legs (see below).
- Fences held — the semantic judge and the soft-max stay OFF; the ASK contract (one turn, owner-scoped, TTL 1200s, fail-closed) is untouched; the gate's brain (R0–R5 + R-RET/R-PROV) is untouched; no queue, no new agent, no schema change.
- NO promote (STAGED ONLY — the Emperor's ceremony owns the flip).

## [v0.31.54] — 2026-11-25

### Fixed — Dump-lane probe advisories R1/R2/R3 + curator filing (commission dump-health-nits-v03154)

- Runbook path defect (R1) — `docs/runbooks/dump-lane-health-probe.md` §1 and §4 pointed at `cd /home/nea/ensemble-src`, a detached HEAD at bf4bfde6e that carries `scripts/audit/` but not `scripts/audit/dump_lane_staleness.py` and drifts by design; the staged release payload ships `scripts/upgrade/` only, never `scripts/audit/`. Both sections now name the PRECONDITION — a checkout whose tree contains the probe (tag v0.31.53 or later) — state in one line why NOT the detached checkout, and carry one-line existence guards that refuse in the exit-78 family instead of dying with a python "No such file". The probe stays repo-only: no payload surgery, no `PIPELINE_SCRIPTS_REV` / `PIPELINE_SCRIPTS_FLOOR_COMMIT` re-pin. The documented §1/§4 invocation was run FIRST-HAND from a named checkout: the `pg` provider against the live `ensemble_prod` returns exit 75 `reason=db_query_error` (`relation "public.dump_lane_heartbeat" does not exist` — the truthful fail-closed state while the heartbeat table does not exist), the `file` provider returns 0 FRESH against a fresh marker, 75 against a missing path and 76 against a 30-day-old marker; the credential was sourced into `PGPASSWORD` (never argv) and 0 occurrences of it reached any captured output.
- Uncited outage figure (R2) — the `CHANGELOG.md` v0.31.53 entry and the v0.31.53 HANDOFF both asserted a backup-outage DURATION that no in-repo source establishes. Both now cite the citable facts — POK `pg-host-clockwork-landscape-01` (devops, 2026-11-23: `pgdumpall` 17:00Z daily FAILING, dump PVC 99.7% full) — and state explicitly that the outage duration was never established in-repo. No POK row was written (read-only citation; zero POK writes in this slice).
- Probe edge cases (R3) — `--max-age-hours nan|inf|+inf|infinity` escaped the guard (`nan <= 0` is False) and died inside `int(round(nan*3600))` with a bare traceback OUTSIDE the exit-78 family; the probe now refuses any non-finite threshold with `REASON_BAD_MAX_AGE` on the house exit-78 path. `REASON_DRIVER_UNAVAILABLE` was documented in the runbook but never emitted (every engine-open failure landed as `db_unreachable`, whose action misdirects the operator to the LB); an `ImportError` at the engine open (a missing psycopg/sqlmodel — `ModuleNotFoundError` included) now yields `reason=driver_unavailable`, and everything else stays `db_unreachable`. The runbook's reason vocabulary is now closed and pinned: each of the 13 slugs has exactly one action row, and a new unit pin fails if the script and the runbook drift. The probe's unit pack moves 36 → 39 nodes, mutation-proven 8/8 (the two new legs RED when the `math.isfinite` clause or the `except ImportError` clause is removed, each restore byte-identical).
- Pack registry re-stamp (R5) — the tester's `pok_grant_pins` count re-stamp (10 → 18) is cherry-picked onto the integration branch with the tester's authorship preserved, and the stale `kb-importer = 1` figure at `.agents/shared/planning/pok-write-gate/plan-overview.md:341` is filed as curator work (re-derived: 5 active rows across 2 projects, +1 superseded) — the pok-write-gate lane's plan file was NOT edited.
- R4 — OPEN (NOT in this slice): the heartbeat-table DDL, the cluster-side CronJob upsert, the weekly maintenancer wiring (a DB-versioned prompt artifact) and shipping the probe inside the release payload remain operator / follow-up steps; the probe is reachable only from a checkout.
- NO promote (STAGED ONLY — the Emperor's ceremony owns the flip).

## [v0.31.53] — 2026-11-25

### Added — Feeder grant cleanup + dump-lane health visibility (commission feeder-grants-dump-health)

- Feeder grant cleanup (POK write-gate Phase 9 close-out) — the `pok` grant is removed from `agents/experiencer/meta.json`; this is the ONLY grant change in the release (Emperor pre-approved). It mirrors the landed kb-writer rider `fd7dc6480` exactly: the grant census pin moves 53 → 52, `GRANT_ABSENT_EXCEPTIONS` gains `experiencer` (a DECLARED exception, not a hole in the completeness walk), and a new `TestTheExperiencerGrantAbsence` class pins the absence positively — the experiencer holds no `pok` grant, the absence is declared, its RAG-side routing tool `rag` survives, and the four compensating operational agents (ari / project-manager / leader / devops) hold the grant. The mutation leg is proven: re-adding the grant REDs the absence pin and the census pin while the ordering pin stays green (throwaway `git archive` extract; evidence under `evidence-pok-write-gate-w1/`). `.agents/shared/metrics/tool-categories.json` (66 categories, vocabulary_version 11) and `agents/.prompt-artifacts.sha256` are byte-identical — no `.md` prompt artifact changed.
- kb-importer feeder assessment — ASSESS-AND-REPORT ONLY: no grant change, no row move, no store mutation. kb-importer's live POK authorship re-derived at 5 active rows (the 2026-11-23 census figure of 1 was stale), all classified operational under the Phase 9 §4 routing map; the named row `agent-01-skill-injection-flag-scope` verified live (access_count 10, verify_count 0, never verified), and its 2026-11-09 figures re-derived and confirmed. Disposition: KEEP the grant, with the documented reason in the plan set and the handoff — NOT a POK row, because a POK write would be exactly the unilateral live-store mutation this commission forbids; the "if the Emperor reads it as misplaced" removal + routing spec is included for his decision.
- Dump-lane health visibility — the silent backup outage must never repeat ([corrected 2026-11-25 by the v0.31.54 slice: the outage duration was uncited in-repo and is dropped; now cited as] POK `pg-host-clockwork-landscape-01`, devops, 2026-11-23: pgdumpall 17:00Z daily FAILING — dump PVC 99.7% full; the outage duration was never established in-repo). A READ-ONLY operator probe (`scripts/audit/dump_lane_staleness.py`) answers one question — when did the last dump SUCCEED — and answers it LOUDLY when the answer is bad. The marker is a heartbeat row the cluster-side `pg_dumpall` CronJob publishes, read over the one channel that already exists (PostgreSQL via the LB); the daemon never reaches kubernetes, and the cluster-side upsert is an OPERATOR-ACTIONABLE runbook step, not daemon code. Threshold 8 days (a daily dump, a weekly check), cadence = the weekly central-maintenance run, loud channel = a stderr banner plus one structured stdout `RESULT:` line, exit codes 0 FRESH / 76 STALE / 75 NO-MARKER / 78 CONFIG, and fail-closed behaviour — absence of evidence is a failure, never "fine". 36 hermetic unit nodes, mutation-proven 6/6.
- NO promote (STAGED ONLY — the Emperor's ceremony owns the flip).

## [v0.31.52] — 2026-11-24

### Added — POK write-path gate (commission pok-write-gate)

- POK write-path gate — Wave 1 mechanical enforcement + admission ledger + kb-writer grant removal; Wave 2 four-outcome shadow-first judge + ASK contract + soft-max librarian; amended guideline DRAFT for ratification; NO promote (STAGED ONLY — the Emperor's ceremony owns the flip).

## [v0.31.51] — 2026-11-24

### Added — instance-list anchor: the selected instance + its children are always present (commission instances-list-anchor)

- `GET /api/instances` gains an optional `anchor` query param (uuid). When present and resolvable, the response's `instances` array ADDITIONALLY contains the anchor row and ALL its descendants, appended after the normal rows (anchor first, BFS order), deduped by `instance_id`, merged BEFORE the UI-prefs batch fetch so pin/color/icon prefs cover the family rows. Family rows deliberately bypass `project_id`/`exclude_kb`/`search`/`source`/`order` — an explicit presence request (the same lineage-over-filters precedent as descendant loading). The envelope (`total`/`limit`/`offset`/`has_more`/`truncated`) keeps normal-page semantics; unknown/malformed anchors and family-fetch failures degrade to an unchanged list (HTTP 200, WARN, never 422/500).
- Implementation stays off the event loop (v0.27.14 discipline): the family fetch is a route-local SECOND `db_offload` call (the prefs-read pattern). New additive seams only: manager facade `get_instance_anchor_family`, lifecycle BFS bounded by `INSTANCE_LIST_ANCHOR_BFS_CAP = 500` (rate-limited WARN on cap hit, mirroring the MAX_DESCENDANTS_PER_PAGE discipline) using the batched `list_child_ids_for_parents` IN-query per level plus a new batched repository `list_by_ids` (one SELECT IN — no N+1). `manager.list_instances` and every existing seam signature are UNTOUCHED.
- FE (service layer only): `ApiService.listInstances` gains a trailing `anchor?: string` (set only when truthy — absent ⇒ byte-identical URL); `InstanceService` reads `detailVisible() ? activeInstanceId() : null` inside `loadInstances()` at fetch time (the `searchQuery()` threading precedent), so the initial load, pagination and the 60 s sidebar poll all carry the anchor while the detail view is open; the 8 s badge poll / `listInstanceTree` stay anchor-free. Deep links (`/projects/<pid>/instances/<iid>`) now show the selected instance + subtree in the left list; no component/template changes (the parent_id tree builder nests the family rows as-is).
- Verification on the merged tip: BE scoped shard 44 passed (new packs `tests/api/test_list_instances_anchor_param.py` + `tests/api/test_list_instances_anchor_family.py` plus offload_prefs / response_bytes / tree_loading regressions); FE 5 suites / 236 passed including the rooms-btn regression spec; `tsc --noEmit -p tsconfig.app.json` clean. Pre-existing reds (source_param 6, ui_prefs 13) proven base-identical in env-armed daemon-child shells (older fixtures never strip AuthMiddleware; the new packs do) — NOT this release's regressions. STAGED ONLY — NOT promoted (the Emperor's ceremony owns the flip).

## [v0.31.50] — 2026-11-24

### Fixed — POK family count: STRICT family-key membership (commission pok-family-count-strict; board wi-f0a9418c)

- The family BOUND was never wrong; the COUNT was. `POKRepository.count_active_in_family` counted every ACTIVE slug that merely `startswith("<family>-")` — a PREFIX SUPERSET. A LONGER family inflated a SHORTER one (`skill-e6-*` counted toward `skill`) and an UNNUMBERED slug with no family at all (`verify-something-unnumbered`) counted too. The count is now EXACT family-key equality: every active row's canonical family key is derived with the new single source `daemon.repositories.pok.models.pok_family_key` (compiled from the UNCHANGED canonical `POK_FAMILY_SLUG_PATTERN`) and compared for EQUALITY. `POK_FAMILY_MAX = 3` and `POK_ACTIVE_CAP_PER_PROJECT = 1024` are UNCHANGED.
- The `pok_family_full` refusal now names the family's OWN members (`active family members:`) instead of the prefix-sharing rows. The count-aware cure text, the `active_count` / `archive_needed` arithmetic and the over-bound wording are byte-identical. The repository docstring's "DELIBERATE SUPERSET (documented, not a bug)" doctrine is removed — it is OVERTURNED by this commission.
- Blast radius (MEASURED on the 2026-11-23 census, 499 active rows, `census-rows-active-2026-11-23.mech-labels.tsv`): the 21 families reported over-cap under the prefix rule are 19 PHANTOM and 2 GENUINE. Genuinely over (4 true rows each): `guard-inv` and `prompt-assent` — the guardrail STILL refuses for both (`active_count` 4 → `archive_needed` 2, "over the bound by 1"). The 19 phantom breaches DISSOLVE: a family owning fewer than 3 rows is no longer refused because a longer family's rows occupied its slots. 34 families sit at exactly 3 true rows (10 inside the 21) and are ONE WRITE AWAY from refusing; the family-surgery merge for the 2 genuine families is a SEPARATE curation step (count-preserving supersede — never an archive to make room) and is NOT part of this change. The live store was NOT touched: no POK write, no archive, no supersede.
- Verification on the merged tip: the registered 7-file POK pack (`pok_family_key_scoped_pack`, now including the new `tests/unit/services/test_pok_family_strict_unit.py`) = **263 passed / 0 failed** (base `52c9bfc83` = 212/0; +51 new nodes). MUTATION-PROVEN: reverting ONLY the counter's filter to the prefix superset turns the pack RED (44 failed = the 40 new-file legs + the 4 reconciled legs in `tests/unit/services/test_pok_service_unit.py`), and `git restore` restores the file's sha256 identically (263/263 re-green). Six superset-encoded assertions were reconciled — four whose premises DISSOLVE now assert ADMISSION instead of refusal. Zero guideline line-anchor drift: `pok_service.py` `:105 :121 :123 :241 :311 :461 :462 :470` are byte-identical to base and `daemon/services/pok_injection.py` is untouched.
- Merges: `819496817` (module `pok-family-strict-core`), `5f0cc9f1d` + `cb25cd536` (module `pok-family-strict-corpus`). STAGED ONLY — NOT promoted (the Emperor's ceremony).

## [v0.31.42] — 2026-11-23

### Reverted — agent model pins restored to canonical aliases (Emperor ruling; rider to board wi-1921ba17)

- The v0.31.40 agentic-bridge repin is reverted via the RECORDED machinery (agentic-bridge-repin/decisions.md row D3 — inverse of commit 9c6eb2c46 restricted to its 6 files): `"llm_model": "agentic"` restored in agents/{aegis,sonic-developer,sonic-leader,sonic-reviewer}/meta.json; the 3 EXPECTED_LLM_MODEL sonic values + the 3 self-test fixture metas + the aegis T27 pin restored in lockstep; the FROZEN [sonic-llm-pins] block re-titled v4 → v3 (both markers). Ruling of record: canonical model vocabulary = ALIASES ONLY (agentic, coding, quick, title); proxy pool ids are implementation details behind the alias layer; provider fallback is the proxy's job. v0.31.40 was never promoted — this release carries the revert so the staged stack is canonical at promote time. sonic-coder / sonic-tester (coding) and the aegis children never moved and needed no revert.
- Guideline anchor re-derivation (review minor#3, same seam): 11 drifted pok_service.py line anchors in docs/guidelines/guideline-pok-durable-vs-rolling-state.md fixed — the +1 shift left by the v0.31.41 cap-raise comment line (:104→:105 ×2, :122→:123 ×2, :120→:121 ×2, :240→:241 ×2, :310→:311, :461→:462, refusal-envelope range :460-469→:461-470) — VALUES untouched; each new anchor opened + confirmed in source. The pok_injection.py :474 and CHANGELOG.md :226-230 citations left byte-intact (pre-existing staleness, disclosed: the 64→256 entry lives at CHANGELOG.md:574).
- Verification on the merged tip: sonic_agent_defs pack — self-test legs PASS; static red set {A3, A8, A9} IDENTICAL to base (all pre-existing: the `room` allow entry, the maintenancer workflow prompt-drift, the stale A9 fence base); the A4 counter-mutation model legs now expect canonical `agentic` and STILL FIRE (non-vacuous); agents/aegis/meta.json DROPPED OUT of the A9 residual-diff list (the revert restored its pre-bridge bytes — strictly less drift). tests/unit/agents/test_aegis_security_family.py 556/556. Guideline registration 43/43. `grep -rln '"llm_model": "agentic-turbo"' agents/` → EMPTY.
## [v0.31.41] — 2026-11-23

### Changed — POK active-entry storage cap 512 → 1024 (board wi-1921ba17)

- Single-knob raise: `POK_ACTIVE_CAP_PER_PROJECT` 512 → 1024 (`daemon/services/pok_service.py`). Refuse-never-evict semantics, PER-PROJECT scope, and the read-side injection budget (8 entries / 2,900 chars PER-VIEW) are ALL unchanged. The knob is verified single-source: no env-var, `config.yaml`, or DB-backed override exists; the tool description (`daemon/tools/pok.py`) and the seed script import the constant and auto-follow. Zero migrations — the count is enforced in Python only (no SQL CHECK/trigger).
- Read-budget PROOF + PIN: new `TestCapIndependenceReadBudget` (`tests/unit/services/test_pok_injection_unit.py`, append-only +3 nodes) pins `POK_BLOCK_MAX_ENTRIES == 8` / `POK_BLOCK_MAX_CHARS == 2_900` and proves FUNCTIONALLY — storage cap monkeypatched to 64 AND to 4096 over a 40-row synthetic in-memory store — that the rendered view admits exactly 8 entries / 2,371 chars (≤ 2,900) in BOTH regimes. A future cap raise can never silently change the read budget without these legs going red.
- Test pins moved to the new expectation: AC19 `test_active_cap_constant_is_1024` (both `== 1024` value pins); the tool-description negative guards now also pin `"512 active entries"` ABSENT (retired values: 64, 256, 512).
- Docs aligned to the new house marker `[active cap 1024 — commission 2026-11-23, board wi-1921ba17]`: `decisions.md` A-13 (+ new ruling row ER-3 mirroring ER-2), `implementation-readiness` / `architecture-recommendation` / `council-fold-record` current-value pointers, and the durable-vs-rolling guideline (arc 64 → 256 → 512 → 1024; grep-expect 1024; analogous fix-loss-only statement for the 1024 bump). Historical surfaces (tester RESULTS, CHANGELOG history, tree-pinned studies, at-time event logs, ER-2, guideline provenance lines) byte-intact.
- Verification on the merged tip: scoped POK pack (6 files, the PACKS.md `pok_family_key_scoped_pack` invocation) — 212 passed (209 registered + 3 new). The critical note `571c4019` (doctrine: storage cap ≠ injection budget) is a live-DB row with no repo mirror — untouched by a staged repo release, and its doctrine claim remains TRUE under 1024.
## [v0.31.40] — 2026-11-23

### Fixed — agent model pins repointed off the dead llmproxy `agentic` alias (BRIDGE)

- The llmproxy model id `agentic` returned HTTP 400 `invalid_request_error` (`"openai: Invalid API parameter, please check the documentation."`) on every request on BOTH deployments (`llm.ensem.dev`, `llm.daoduc.org`) during the 2026-11-23 outage; every agent whose model was `agentic` — directly, or via the `OPENAI_MODEL` default — died on its first model call. The live install `.env` default was repointed to `agentic-turbo` (backup kept) and needs a daemon restart to load; the four agents below carry their OWN `meta.json` pin, which wins at priority-3 model resolution (`daemon/services/instance_lifecycle.py:2205-2214`), so the `.env` change alone did NOT revive them.
- Repointed `"llm_model": "agentic"` → `"agentic-turbo"` (a healthy pool) in exactly four agent definitions: `agents/aegis/meta.json`, `agents/sonic-developer/meta.json`, `agents/sonic-leader/meta.json`, `agents/sonic-reviewer/meta.json`. Nothing else in those files was touched.
- Pins re-pinned in lockstep: `tests/unit/agents/test_aegis_security_family.py` (the aegis T27 model pin) and `test/packs/sonic_agent_defs_checks.py` (`EXPECTED_LLM_MODEL`, `FROZEN [sonic-llm-pins-v3]` → `v4`, plus the three matching self-test fixture metas). The pack's A4 counter-mutation legs stay RED (non-vacuous).
- **THIS IS A BRIDGE, NOT A FIX.** The permanent fix is proxy-side — repairing the `agentic` alias (expert-team job `98c5b408`). **REVERT (named so it is not forgotten):** once the alias is healthy again and the Emperor prefers the canonical alias, restore `"llm_model": "agentic"` in the same four `meta.json` files, restore the three sonic values in `EXPECTED_LLM_MODEL` and the three matching self-test fixture metas in the same pack file, and retitle the FROZEN block back to `v3`. `sonic-coder` / `sonic-tester` (`coding`) and the aegis children (`coding`) never moved and need no revert. The decision ledger is `.agents/shared/planning/agentic-bridge-repin/decisions.md`.
- Verification: `meta.json` is NOT in `VERSIONED_PROMPT_ARTIFACTS` (`daemon/tools/prompt_artifacts.py`) and NOT in the prompt-artifact baseline `agents/.prompt-artifacts.sha256` (217 rows, zero `meta.json`) and NOT in `SEALED_SHA_BASELINES` (`tests/test_chart_image_delivery_e2e.py`) — so NO baseline or seal re-pin was required. Base-vs-head net-new delta: ZERO (the `sonic_agent_defs` static red set `{A3, A8, A9}` is unchanged — all three pre-existing and unrelated to this change; the aegis file is 556 passed at both base and head; the meta.json-walking set is 5 failed / 135 passed at both, the same 5 pre-existing).
- Independent re-probe of the premise (2026-11-23T15:03Z, live key): `agentic` returned **HTTP 200** on BOTH deployments across four request shapes (minimal, daemon-shaped non-streaming, streaming, tool-bearing) — i.e. the alias was ALREADY HEALTHY roughly nine hours after the 06:00Z diagnosis, so the original 400 was either repaired in the interim or is not reproducible with the shapes probed. This does not change the action taken (the repoint is cheap and reversible) but it raises the priority of the REVERT above; the expert team is asked to confirm whether the alias is repaired and whether the 400 reproduces.
- Zero migration files in the v0.31.39 → v0.31.40 delta.

## [v0.31.39] — 2026-11-23

### Fixed — release-note truthfulness (v0.31.38 correction)

- The id path still calls store.get() ONLY (never the resolver) and threads the requested id; its not-found refusal now carries the typed NOT_FOUND shape (was untyped Project '<id>' not found — no in-tree consumer matched the old string).
- The in-repo `## [v0.31.38]` section is corrected BY THIS RELEASE, so every future payload embedding the CHANGELOG carries the accurate claim instead of the refuted "byte-compatible" wording. The already-cut `v0.31.38` tag is NOT re-cut — this correction is additive and lands in `v0.31.39`.

### Added — verification hardening for the 7-tool triad

- Per-verb JSON-schema required sets VERIFIED for the 7 verbs by a read-only schema probe over the real tools (in-memory SQLite + REAL `SQLModelProjectRepository`): future add=[`summary`], remove=[`entry_id`], list=[]; history add=[`entry_type`,`summary`], search=[`query`], delete=[`entry_id`], list=[] — the triad params (`project_id`/`name`/`shortname`) are NEVER required on any of the 7 verbs (the triad params are defaulted optional; the remaining params are keyword-only so the schema keeps them required). These required-set assertions ARE committed as regression pins on BOTH sides: the future verbs are pinned in `tests/unit/test_project_future_resolution.py` (class `TestSchemaRequiredSets` — add/remove/list) and the history verbs in `tests/unit/test_project_history_resolution.py` (class `TestTriadSchemaPins` — add/list/search/delete).
- Runtime gate pack `project_resolution_triad_runtime_proof` registered in `.agents/tester/PACKS.md`: drives the 7 tools directly against a REAL `SQLModelProjectRepository` over in-memory SQLite — shortname resolution on EVERY verb, the id path NEVER calls the resolver (call count 0 on all 7), typed `AMBIGUOUS_PROJECT` with candidates + query, typed `NOT_FOUND` with query, and the must-provide refusal. 35/35 checks PASS (`RESULT: PASS`) on the v0.31.38 merged tree `449163f17`.
- History verb doc precision: the `name` path runs the FULL resolution ladder (which also matches shortnames) while `shortname` is resolved against SHORTNAMES ONLY — the `project_future_*` verb Args text states this ("The project name or shortname"; "Resolved against SHORTNAMES ONLY — never against the project name"); the `project_history_*` verb Args text NOW states it too — every history verb's `name` Args read "The project name or shortname (used if project_id is not provided). Resolved via scope=\"name\" — the FULL ladder (L1-L5): may match the project NAME or any of its SHORTNAMES." FIXED in this release: `b51c63397` landed that source edit to `daemon/tools/project_history.py` (the four history verbs' Args text) — the open residual is CLOSED.
- Zero migration files in the v0.31.38 → v0.31.39 delta.

## [v0.31.38] — 2026-11-23

### Added — Project reference resolution: name/shortname on project_future_* + project_history_* (7 tools)

- All 7 tools (`project_future_add`/`list`/`remove`, `project_history_add`/`list`/`search`/`delete`) now accept the same `project_id`/`name`/`shortname` triad as `project_get`: a project may be referenced by id, by full name, or by shortname on every tool.
- Resolution goes through the SINGLE repository seam `SQLModelProjectRepository.resolve_project_reference` (5-tier ladder; `scope=name` runs the full ladder, `scope=shortname` is strict) — zero duplicated matching logic across the seven tools.
- Typed refusals `NOT_FOUND` + `AMBIGUOUS_PROJECT` (with candidates + query) are returned on every tool, giving a consistent, actionable error shape.
- The id path still calls store.get() ONLY (never the resolver) and threads the requested id; its not-found refusal now carries the typed NOT_FOUND shape (was untyped Project '<id>' not found — no in-tree consumer matched the old string).

### Fixed — project_get refusal-shape fold-ins

- `AMBIGUOUS_PROJECT` now carries the `query` field (parity with `NOT_FOUND`).
- Stale `-> dict | None` annotation corrected to `-> dict`.
- Zero migration files in the v0.31.37 → v0.31.38 delta.

## [v0.31.37] — 2026-11-23

### Fixed — Readiness: checkpoint-saver sentinel boot-warm tolerance (Leg A, defect class: false boot-window readiness flap)

- Live evidence 2026-11-22T22:24:40Z (v0.31.33 boot): ONE readiness tick degraded `/readyz` (~112s into boot, `checkpoint_saver: sentinel checkpoint read failed`; queue_max_age=1.27s), self-recovered next tick — a green→503→green flap inside the Emperor boot SLO window (boot_epoch→readyz-green ≤120s), an auto-rollback risk at flip ceremonies. Root cause: the sentinel `aget_tuple` rides the saver's single `asyncio.Lock` (hot path by design); boot-window checkpoint-restore storms hold the lock past the 0.9s inner budget, yielding a GRACE-ELIGIBLE class (`pool_busy`/`read_timeout`) that the composite nonetheless degraded (the GraceTracker deliberately never alters the verdict).
- Fix (verdict-truth, not desensitisation): inside a 120.0s boot window measured from the daemon boot epoch (`READINESS_BOOT_WARM_WINDOW_S`), grace-eligible `checkpoint_saver` classes no longer degrade the composite — the component stays True with an OBSERVABLE marker (`detail.checkpoint_saver_boot_warm` + a WARNING log). Fail-closed both ways: `hard_component_red` (exception) and the OUTER `probe_timeout` still degrade IN-window; every class degrades post-window; a missing boot epoch means no window means degrade. Probe budget UNCHANGED (0.9s inner / 1.0s outer); sentinel still rides the hot path. Subsumes the never-landed 2026-10-30 "checkpoint-amplification" lane (zero commits in any ref — verified).
- Observability: degraded reason strings now carry the failure-class token (` (class=pool_busy|hard_component_red|probe_timeout)`) — the live journal could not distinguish transient from genuine. Per-tick sentinel latency logs at DEBUG. Repairs 6 pre-existing stale-assertion reds in `tests/test_readiness_checkpoint_saver.py` (verified at base v0.31.36: 6 failed / 14 passed).

### Changed — Event registry: L-11 declared-silent kind retirement (Leg B)

- Retired the six zero-producer `EventKind` members (`processing_started`, `processing_completed`, `processing_failed`, `child_failed`, `message_completed`, `room_post`) with a `RETIRED_EVENT_KINDS` deprecation ledger (reason / retired_at / revive procedure per kind — revival is a re-registration trail, not blind deletion). Evidence: zero in-tree producers or consumers (whole-tree grep incl. string-form emissions, FE, engine projection/catalog surfaces — the `room_post` tool name and the SSE `child_failed` stream event_type are distinct namespaces); zero historical rows for all six in live `ensemble_prod` and demo `ensemble_demo` (read-only census 2026-11-23); `room_post` superseded by `room_tag_delivery`/`room_proposal`/`room_decision` rows.
- Census 30=23/6/1 → **24=23/0/1**; `BRIDGE_PENDING`/`DECLARED_SILENT_KINDS` now empty; the deferred `turn_transition` and the 23 bridged kinds untouched. New tripwire pins: ledger completeness (drop a row ⇒ RED), retired∩registered=∅, `record()` of a retired kind refuses into the `record_refused_unknown_kind_total` counter (also the silent-revival tripwire). `event_registry_unit_test` pack re-baselined 69→78 nodes.
- Zero migration files in the v0.31.36 → v0.31.37 delta.

## [v0.31.36] — 2026-11-22

### Added — ENGINE-ARC FLIP-PREP: kill-switch execution wiring + truthful boot posture + SLO gate (flip-day surface complete)

- **Kill-switch execution-path wiring (defect 91cd80d3 CLOSED)** — `EngineSwitchResolver.resolve_job` is now read at tick time through the resolution ladder (per-job `kill_switch_key` → `ENSEMBLE_ENGINE_ENABLED` → `ENSEMBLE_ENGINE_SHADOW_MODE` → spec), closing the engine-core inertness defect where the engine-wide mass-rollback lever was boot-scoped (restart-scoped) only. A tripped switch stamps `SKIPPED_KILL_SWITCHED` (reason token `KILL_SWITCHED`) on the observer specs; capability proven 12/12 on the merged-tip kill-switch boot evidence. Fail-to-legacy polarity and supervisor-boundary preservation pinned; a runtime trip takes effect on the next tick, no restart.
- **Truthful boot posture line** — the single INFO `engine boot posture:` line now reports the real `USE_ENGINE` state (via `describe_use_engine_flags`) instead of a hardcoded value; the honest all-unset posture reads 0/12 engaged. New behavioral pin `tests/unit/services/engine/test_boot_posture_truth.py`.
- **SLO gate classes** — formal bounds WARM ≤ 250 ms (dormant / un-contended host; observed band 103.310–191.188 ms) and COLD ≤ 360 ms (cold / contended host; observed band 237.982–307.878 ms); flip-day class = COLD. `test/packs/engine_boot_slo_gate.sh` owns the block-elapsed measurement (LEG 3 WARM measurement, LEG 4 COLD constant + provenance). The ACTIVE-shape gated number is recorded as an OBSERVATION only; the active ≤ 600 ms formalization is explicitly named as a §9 next-touch (PENDING — not shipped in this release).
- **Flip-day surface completion** — with the above, the flip-prep surface is complete (kill-switch execution wiring, truthful posture, SLO gate ownership). The ceremony flip itself remains Emperor-owned; this release stages only.
- **Drift disclosure (tag-to-tag honesty)** — the v0.31.35 → v0.31.36 delta is the flip-prep arc only. Riding arcs already carry their own dated sections above and are NOT duplicated here: the central-maintenance-system arc (v0.31.33–v0.31.35: maintenancer, scheduler source adapter, maintenance-reports door), the WC-watchdog wedge-notice false-positive cure (v0.31.33), and the v0.31.33/34/35 version bumps. ZERO migration files in the live-current-tag → slot-tag delta (v0.31.31 → v0.31.36).

## [v0.31.35] — 2026-11-22

### Fixed — Central Maintenance System live-proof cures (staged-boot v0.31.34 feedback)

- Maintenancer workflow/skills hardening: dispatch-context framing, tool-family vocabulary, evidence-root pinning, and local-weekday handling (run-report writer + lane skill templates).
- Y1 fence completed: scheduler pack scripts + router-manifest suites self-fence auth env — results now independent of ambient host environment.
- P5B staged-boot manual-trigger proof (receipt shape verbatim @ v0.31.34) documented; provenance/results-root equivalence + schedule-knobs pins added. Zero daemon behavior change.

## [v0.31.34] — 2026-11-22

### Added — Central Maintenance System (lane `feature/central-maintenance-system`, P1–P5)

- The **maintenancer** agent (`agents/maintenancer/`): roster + templated skills (lane-skill check, run-report writer), report-scrutiny and fan-in-valve pins, and the maintenance knowledge-base coverage gate.
- **Scheduled-tasks source adapter** (`daemon/sources/adapters/scheduler.py`): TZ/DST-correct scheduling, catch-up + idempotency semantics, one-shot cap discipline; REST API with phase-3 contract + delete-guard placement; scheduler acceptance pack (177 nodes, no-skip parking) green.
- **Maintenance-reports door**: `GET` + `HEAD /api/maintenance-reports` (scope-reuse `maintenance:read`, auth-OFF 503 fail-closed, protected-default class) + FE report view (in-app markdown render, lazy `/report` route).
- P5A verification: maintenancer pin quartet + scheduler packs registered in PACKS.md; router class/scope manifest pins extended (declared-route census 127 · mount census 43 · api_families 39).

## [v0.31.33] — 2026-11-22

### Fixed — WC watchdog wedge-notice false-positive class (wake-source recognition)

- Cured the waiting-children watchdog FALSE-POSITIVE wedge notices (anomaly a370b036; four false `system:watchdog:wedge` notices on ari root 77ddcb9f 2026-11-21→22, children verified alive/processing at notice time). The wedge pass recognized only PROCESS_REPORT carriers as legitimate liveness, so healthy event-waiting and parked-cascade roots read as "no_live_carrier / zero non-terminal children".
- New tri-state `_has_legitimate_wake_source` gate in the wedge pass (after S4 in-scope admission, before the carrier check, both arms): (1) any live PENDING/RUNNING delivery task of any kind (`list_live_delivery_tasks_for_instance`); (2) armed job-watch rows whose watched receipt can still fire (terminal receipt = stranded watcher = not a wake source); (3) open PENDING/DEFERRED report-injection obligations (`has_open_obligation_for_parent`, the RDRS armed-post-restart callbacks); (4) resumable descendants via the canonical mission-live guard (`evaluate_mission_live` with `skip_root=True`, bus count = fulfillable watchers only); (5) unsettled `mission_commissions` rows over the permanent tree (RDRS lane-7 semantics — the watchdog defers to lane-7 TTL adjudication).
- True ⇒ suppress + clear the wedge episode (one INFO log naming the holding leg); wired-read RAISED ⇒ UNKNOWN ⇒ suppressed without clearing (R1 tri-state fail-closed); unwired leg reads False (existing fixtures unchanged). Detection power preserved: a genuinely wedged root (no wake sources, no live tree, nothing pending) still flags; proven by mutation pins both directions.
- Preserved exactly: `WEDGE_SOURCE`, reason-code fingerprint episode dedupe, B.S.5 skip + l6_anchor exemption, kill-switch emission-only semantics, S4 row-checked notice composition, hang pass / B3 escalation/release / W-B heartbeat gate, `enqueue_message` + `safe_notify_all_pools` wake path. The watchdog remains resolve_work-disjoint.
- Regression: new behavioral pin pack `tests/unit/services/test_waiting_children_watchdog_wake_sources.py` (17 nodes, PACKS.md-registered) — both false-positive shapes (event-watch parent; parked-cascade parent with live grandchild), true-wedge legs (classic + S4 arms), fulfillable/unfulfillable split, tri-state fail-closed, stranded-watch, skip_root polarity, and preservation pins; mutation-verified both directions (gate forced always-True ⇒ 9 fire-expecting pins RED; per-leg flip-off ⇒ each leg non-vacuous). Base-run evidence: 8 RED suppression pins on pre-fix base (defect reproduced) flip green post-fix.

## [v0.31.32] — 2026-11-22

### Added — ENGINE-ARC PHASE-2 PILOT: OrphanWatcherSweepService onto the engine execution path, shipping FLAG-OFF (dormant by default)

- First real engine execution capability: the orphan watcher sweep service gained an engine-routed execution path (dual-path migration of `OrphanWatcherSweepService` onto the central polling/event engine). DORMANT BY DEFAULT — `SERVICES_ORPHAN_WATCHER_SWEEP_USE_ENGINE` is unset in every environment, so the LEGACY scheduler path remains the owner of the orphan sweep; the engine participates in observing ticks only (`SKIPPED_SHADOW` rows, zero non-shadow executions).
- Parity-proven: parity proof is the core deliverable of the pilot — engine-routed sweep behavior is asserted equal to the legacy loop before any flag flip; "engine-owns-proven" (legacy suppression + engine exclusivity under the flag) and flag-off legacy-loop resume are pinned in the pilot gate pack (59 nodes; F-1/F-2 residue evidence).
- One-flag rollback scope: unsetting `SERVICES_ORPHAN_WATCHER_SWEEP_USE_ENGINE` returns the orphan sweep entirely to the legacy loop; production bridge failure seam pinned with truthful executor-drop logging; dual-path gate hardened per review riders R1–R6.
- Drift disclosure (tag-to-tag delta honesty): the v0.31.31 → v0.31.32 delta is the pilot arc only. Sibling-lane releases v0.31.28 (project_get name-resolution ladder), v0.31.29 + v0.31.31 (job lookup resolver divergence + canonical ID follow-up keying), and v0.31.30 (hbk inode-churn mint fix) already carry their own dated sections above (v0.31.30 shipped without a section — its fix is disclosed here) and are NOT duplicated. Zero migration files in the live-current-tag → slot-tag delta (v0.31.27 → v0.31.32): the pilot adds ZERO migrations.

## [v0.31.31] — 2026-11-22

### Fixed — Job lookup resolver divergence & canonical ID follow-up keying

- WorkResolverService: normalized incoming work_id parameters across `resolve_work`, `per_kind_status_for`, and record converters, stripping leading/trailing whitespace, surrounding quotes, brackets, and backticks.
- Job queue tools: sanitized incoming job IDs across all 17 work-id-taking tools (`job_get`, `job_inject`, `job_continue`, `job_cancel`, `job_retry`, `job_delete`, `job_restore`, `job_pause`, `job_resume`, `job_messages`, `job_tree`, `job_progress`, `job_answer`, `watch_job`, `unwatch_job`, `watch_jobs`, `watch_mission`) against trailing newlines, whitespace, and formatting artifacts.
- Post-resolution canonical ID keying: follow-up database lookups and mutations in `job_continue` (soft-delete check), `job_cancel`, `job_retry`, `job_delete`, `job_restore`, `watch_job`/`watch_jobs` (watch arming + notify), and `watch_mission` (pre-dispatch receipt) now key on the canonical `record.work_id` instead of the raw decorated input, eliminating false "has been deleted" and "may not exist" errors.
- JobItem-only completion and continuation: reinforced `job_continue` handling for JobItem-only completed rows (e.g. direct task jobs without a Task row), correcting terminal-state checks and error messaging.
- Regression test pack: widened unit test pack `tests/unit/test_job_lookup_resolver_divergence.py` to 61 nodes covering JobItem-only, Task-only, dual-backed, full 7-decoration matrix across all tool surfaces, and `watch_mission` receipt resolution; registered in PACKS.md.

## [v0.31.29] — 2026-11-22

### Fixed — Job lookup resolver divergence (job_get / job_inject / job_continue / watch_mission)

- WorkResolverService: normalized incoming work_id parameters across `resolve_work`, `per_kind_status_for`, and record converters, stripping leading/trailing whitespace, surrounding quotes, brackets, and backticks.
- Job queue tools: sanitized incoming job IDs across all 10 job tool entrypoints (`job_get`, `job_inject`, `job_continue`, `job_cancel`, `job_pause`, `job_resume`, `job_messages`, `job_tree`, `job_progress`, `job_answer`) against trailing newlines, whitespace, and formatting artifacts.
- JobItem-only completion and continuation: reinforced `job_continue` handling for JobItem-only completed rows (e.g. direct task jobs without a Task row), correcting terminal-state checks and error messaging.
- Regression test pack: added 31-node unit test pack `tests/unit/test_job_lookup_resolver_divergence.py` exercising JobItem-only, Task-only, dual-backed, decorated ID normalization, and tool surfaces; registered in PACKS.md.

## [v0.31.28] — 2026-11-22

### Fixed — `project_get` name resolution: shortname + case-insensitive + substring ladder

- `project_get(name=...)` now resolves through ONE ladder: exact name -> exact shortname -> case-insensitive exact name -> case-insensitive exact shortname -> case-insensitive substring over NAME + SHORTNAMES only. A shortname such as "ensemble" now resolves to its project instead of returning "not found".
- The project DESCRIPTION is never searched, and projects of any status (active/paused/archived) stay resolvable.
- A reference matching several projects returns a typed AMBIGUOUS_PROJECT refusal that LISTS the candidates (the tool never picks one for you); an unknown reference keeps the "not found" wording and error_code NOT_FOUND.
- The explicit `shortname=` argument resolves against shortnames only, never against the project name.

## [v0.31.27] — 2026-11-22

### Added — Release B (Engine Arc Phase 1): central polling/event engine + event registry, shipping DORMANT

- Engine Arc Phase 1 (central polling/event engine + event registry) ships in the OBSERVER-SPEC POSTURE: observer specs registered, ZERO executables (execute_fn withheld) — shadow rows are present (registered + observing, executing nothing).
- NO existing periodic mechanism is modified: the engine registers for OBSERVATION only; the legacy path still owns every mechanism.
- Migration delta is +2 ADDITIVE tables (`engine_jobs`, `engine_runs`) — CREATE TABLE IF NOT EXISTS / CREATE INDEX IF NOT EXISTS only, zero removals; inert on rollback.
- `SERVICES_<MODULE>_USE_ENGINE` flags exist, all default OFF; none is wired to any module yet.

## [v0.31.26] — 2026-11-21

### Added — Release A (defects-first): orphan-watcher born-dead fix; bash-spawn retention/stall fix + env-redaction rider; tester PACKS/QUARANTINE bookkeeping

- Orphan-watcher born-dead fix: a watcher created in the same transaction as its target instance now arms correctly instead of being born dead (no orphaned un-armed rows).
- Bash-spawn retention/stall fix: retained bash-spawned children no longer stall the parent turn; spawn lifecycle reconciles on completion/failure.
- Bash-spawn stamp env-redaction rider: bash-spawn stamp output redacts ambient env values (no secret leakage in stamps).
- Tester PACKS/QUARANTINE bookkeeping: PACKS.md and QUARANTINE.md reconciled with current test inventory (tester lane evidence).

### Added — Riding drift (staged as-is per plan D8.6/AMD-4; 59 drift commits landed during the engine-arc lane)

- AGPL-3.0-only relicense.
- Tool-usage metrics Phase 1 (ENSEMBLE-37): ledger + tap + F24 + FE tab.
- schedule-fire-notify: the creating instance is notified when a scheduled task fires.
- v0.31.24 and v0.31.25 version bumps (drift commits, no separate CHANGELOG sections).

## [0.31.24] — 2026-11-21

### Added — schedule-fire-notify: the creating instance is notified when a scheduled task fires

- New fire-notice seam `daemon/services/schedule_fire_notify.py` (+ `schedule_fire_notify_metrics.py` counters): when a scheduled task transitions to running, the instance that created it receives a notice carrying the work handle. Router (`daemon/routers/schedules.py`), scheduling service, and scheduler adapter carry the identity through.
- Identity gate at BOTH dispatch sites (architect amendment DEC-9): only the structural creator is notified; the planner's blanket deferred-site skip was amended out as unsafe.
- Creator identity persists via a config-JSON creator key — additive, ZERO SQL migrations (no `.sql` file this release).
- Acceptance pack `tests/packs/scheduler_fire_notify_acceptance.sh` self-fences with `ENSEMBLE_AUTH_ENABLED=false` inside the pack (W1: ambient-auth environments are fenced by the pack itself, not the host).
- Composition: v0.31.24 = v0.31.23 content (cpu-arc2 + cpu-l1 performance lanes) + schedule-fire-notify; zero file overlap, blob-check 12/12, merged-tree gate 181/48/31/4 green. Tester evidence: `.agents/tester/RESULTS/2026-11-21-schedule-fire-notify-test-lane.md`.

## [0.31.23] — 2026-11-21

### Changed — ram-guard poll cadence 200 ms → 1000 ms (M1, cpu-l1-cheap-overhead)

- `RamGuardConfig.poll_interval_ms` default (and ctor default) moved from 200 to 1000 ms (`RAM_GUARD_POLL_INTERVAL_MS` mechanism unchanged; bounds (50, 2000) unchanged). ~5× reduction in ram-guard-tick frequency: per-tick `scan_proc` cost stays ~11.3 ms, so steady-state CPU share of the scan path falls from the live-measured ~17.9% to ~3.6% of one core by frequency arithmetic (live re-measure post-promote).
- Trade-off: breach-detection latency rises from ≤200 ms to ≤1 s; on the pathological balloon path (1–3 GiB/s) up to ~1–3 GB more growth before kill. Emperor accepted this for the CPU saving. Confirm window (250 ms one-shot PSS confirm, fail-open ⇒ kill) and TERM→KILL grace (250 ms) are unchanged.
- Scoping of `/proc` scan to watched pgids is deliberately NOT included (behavior-changing on the kill-decision surface, no measurement-first evidence) — see DECISIONS-l1.md.

## [0.31.22] — 2026-11-20

### Fixed — prompt_reload compact-note wake-up: the post-compaction history swap is now a FRESH message list

- The post-compaction message list is EXACTLY `[compaction doc ("Compacted context"), a new [SYSTEM CONTEXT: Compacted Context] note]` + one natural model ack — ZERO pre-compaction messages survive (the verbatim tail splice is removed; Emperor ruling 2026-11-20).
- The fresh-swap path disables the injected-message hoist so the spec-bound order holds (doc first, note second); house auto-compaction hoisting is unchanged.
- Messages arriving strictly after the arm are preserved AFTER the note (mid-flight arrivals); the steady state stays exactly the two-message list.
- The deliberate-compact rate limit (900s) is unchanged. New E2E gate `prompt_reload_fresh_swap_e2e` proves the live post-swap shape with a REAL compaction (base negative-control RED + merged-tree GREEN).

## [0.31.21] — 2026-11-20

### Changed — sonic push doctrine: the sonic lane's end-of-task cycle becomes MERGED + PUSHED + STAGED

- The sonic lane's end-of-task cycle is now MERGED + PUSHED + STAGED (previously the lane stopped at a committed module branch on the local worktree)
- sonic-developer owns the release chain: merge -> push `origin latest` -> push the release tag -> `stage.sh live` WITHOUT `--allow-stale-stage`
- sonic-leader verifies the pushed tip + the pushed tag READ-ONLY (no merge, no push, no tag cut)
- sonic-coder's never-push / never-merge bound is UNCHANGED — the module executor still commits its own branch and never touches the release chain
- Zero migrations, zero daemon-code changes (release bookkeeping only)

## [0.31.19] — 2026-11-20

### Changed — sonic-leader roster gains maintenancer (nest-maintenance/repair escape hatch): meta v1.1.2 + census pin + sonic_agent_defs pack update; sonic-leader prompt artifacts enumerate the new seat + prompt-artifact seal re-pin; version bump 0.31.18 -> 0.31.19. Zero migrations, zero daemon-code changes.

## [0.31.18] — 2026-11-20

### Changed — self-service promote choreography (wi-aa89581b family): zero-operator ceremony seam fixes D1-D6

D6 hand-back verdict machine (PENDING → ACTIVE → SUCCESS; FAILED only on affirmative evidence; BUDGET-EXHAUSTED a distinct verdict; rc=3 never labeled a timeout); D1 attribution fixes — the O_CLOEXEC LISTEN fd leak closed at `bind_retry.py` and the DUAL_FIGHT census-scope defect fixed to `-sTCP:LISTEN` (both refusal paths byte-preserved); D2 watchdog hold/restore failsafe (stop-never-disable + restore transient + version fast-fail on all three paths); D3 executor liveness classified via the transient unit + journal heartbeat (no more false `executor_exit` for a live ceremony); D5 rollback-target filesystem capture (`in_flight.captured_previous`, R0-first resolution chain, three-way parity resolver); D4 scripts-pin advance leg + single-writer floor/REV bumper (`scripts/bump-pipeline-floor.sh`). Code + tests + docs only, ZERO migrations; the promote ceremony itself is unchanged (the Emperor's ceremony owns the flip).

## [0.31.17] — 2026-11-20

### Changed — culprit-2 RESIDUAL pass: the 50 factory-local tool input models hoisted to module scope (warm-assembly pydantic rebuild 50 -> 0)

- Changed (17 files, `daemon/tools/*.py`): every factory-local `class XInput(BaseModel)` — 50 of them, across `job_queue`, `board_tools`, `board_link`, `scheduling`, `view_write`, `instance_ops`, `instance_read`, `wedge_capture`, `notify_user`, `self_alarm`, `memoir`, `room`, `metrics_read`, `nest_report_read`, `prompt_reload`, `prompt_assent`, `guidelines` — is now declared at MODULE level, verbatim (same name, fields, annotations, defaults, docstrings). WHY: a class statement inside a tool factory executes on EVERY factory call, so the 2B schema registry — which memoises the decorator's schema INFERENCE — could not prevent it; at module level the class builds once at import and every assembly is served from the registry cache. AST census at the lane base: all 50 had STATIC fields and ZERO closure dependencies, so the move is behaviour-preserving
- MEASURED (whole surface, `create_instance_tools`, 199 tools, the 2B lane's own instrument): pydantic model classes per WARM assembly 50 -> 0 (warm assembly 0.068 s -> 0.015 s); cold first assembly 882 -> 832 classes (the 50 hoisted classes now build once at import, outside the per-assembly path); payload re-derivation 0; tool-NAME census sha256 UNCHANGED (`cde4886b...`, 199 names)
- INVARIANT (agent-visible tool schemas IDENTICAL): the OpenAI tool payload and the `args_schema` JSON of all 199 tools are BYTE-IDENTICAL to the pre-change tree — whole-surface payload sha256 `af7cb945fc5252cd7f1248e946e15bdc0e62cd2fc42fe32c4329ac6a847baf07` before and after (each captured provenance-asserted inside its own tree), plus a per-cohort BASE fixture captured BEFORE the hoist that the cohort pins compare byte-for-byte
- Added (gate): `test/packs/module_level_input_models_unit_test.sh` (registered in `.agents/tester/PACKS.md` as `module_level_input_models_unit_test`) — the four cohort pin files + the 2B schema-registry pack + the frozen tool-NAME pack + an inline whole-surface census asserting the SECOND assembly constructs ZERO pydantic model classes (cold > 100) and that the second payload derivation constructs zero. MUTATION-PROVEN: re-inlining a factory-local class turns the placement / zero-census / byte-identity legs RED
- Fixed (usage path, `daemon/services/instance_messaging.py`): the F3 fingerprint window is now MIRRORED — the fingerprint is re-read AFTER the count completes, and the `(count, fingerprint, tokens)` cache write happens only if the post-read equals the pre-read; on a mismatch the write is DISCARDED and the next cycle recomputes. Closes the residual where a history mutation inside the no-await window could pair a PRE-mutation fingerprint with a POST-mutation count. Emitted values are unchanged
- MEASURED (boot-warm load test — 2B's disclosed risk, now discharged): the schema-registry boot warm costs +2.26 s of median time-to-readyz (warm ON 18.94 s vs warm OFF 16.69 s, 3 boots per leg, merged tree; the base tree measured +2.70 s). The warm runs ENTIRELY in the pre-lifespan app-import phase — its overlap with the uvicorn lifespan is 0.0 s — so it saves 1.52 s of lifespan work while adding its full 3.83 s to boot. VERDICT: a STARTUP REGRESSION, DISCLOSED (not fixed): the shipped knob `ENSEMBLE_SCHEMA_REGISTRY_WARM=0` returns the CPU to operators who prefer it, and flipping the default (or starting the warm after the listener binds) is a shipped-behaviour decision left to the Emperor
- MEASURED (live LLM): a `build_instance_llms`-shaped chat model carrying the registry-bound tool payload was accepted by the live proxy endpoint (one minimal tool-invoking request, 3.46 s) — 2B's "never exercised against a live LLM" residual is discharged
- Added (bench harness): `scripts/bench_boot_warm_startup.py` — a rerunnable boot-warm/startup load-test harness (real uvicorn boots; warm ON / OFF / contended legs; per-boot time-to-readyz, warm duration, warm-vs-lifespan overlap); evidence under `.agents/shared/planning/sonic-team/culprit2-residual/evidence/`

## [0.31.16] — 2026-11-20

### Changed — agent-turn CPU lane row2: tier-A tiktoken de-dup / pydantic schema registry / tier-B shape-aware chunked token counting (`feature/agent-turn-cpu-row2`; base `213ea6c1e`)

- Changed (compaction — tier A, `daemon/compaction.py`): the redundant WHOLE-LIST token counts are removed from the three compaction counting paths, and every emitted count and every gate/loop DECISION stays byte-identical to the pre-change implementation. `compact_state` counts the SELECTABLE pool ONCE (the same list was re-counted up to FIVE times per compaction, yielding the same value); `_apply_ceiling_rule` replaces the O(S²) re-summing with an O(S) incremental saving pass; `emergency_truncate` replaces the O(P·N) + O(H·N) whole-list re-counts in its two loops with a single O(N + H + P) running count
- Changed (usage path — tier A, `daemon/services/instance_messaging.py`): the context-usage snapshot counted the WHOLE history through tiktoken on every emit; a cheap fingerprint ("did the history change?") now runs BEFORE the count — an EQUAL fingerprint skips the whole-history count, and the emitted value is unchanged (a mutation between the two reads re-counts rather than letting a stale count survive)
- Changed (tools — tier B, `daemon/tools/_schema_registry.py` NEW + `daemon/graph.py`): the process-level registry memoises the pydantic `args_schema` of each `@tool` (the decorator built ~640 fresh model classes per graph assembly) and the derived OpenAI JSON-schema payload per tool identity; `build_instance_llms` now derives the payload ONCE and hands the SAME dicts to every `bind_tools` site (the vision branch + the two standard binds — the vision branch and the standard-with-tools bind are mutually exclusive at runtime, so the runtime multiplier was 2 × N_tools, not 3 ×). MEASURED: steady-state pydantic model classes per assembly 2198 → 50 and 2.11 s → 0.07 s (97.7 % reduction); cold first assembly 2442 → 1662 classes. The provider payload is byte-identical (same name / description / parameters / key order), the tool NAME is langchain's own and never re-derived, and only the SCHEMA is cached — never the tool object — so the per-instance closure is untouched and MCP tools stay dynamic in the STRICTEST sense: MCP tools carry a DICT schema (`daemon/mcp/tool_adapter.py:526`) => `_payload_key` returns None => MCP payloads are NEVER memoised at all — re-derived from the live schema on every assembly, so an MCP re-discovery cannot serve a stale payload (strictly stronger than a cache-key argument)
- Changed (boot warm — tier B, `daemon/__main__.py`): the cold cost is PAID ONCE — the FIRST graph assembly, the flagship 23.16 s stall — and the warm moves it off the event loop and off the request path onto a BACKGROUND thread started before the listener binds, so the first user-visible restore pays ~0 schema-build cost. The warm ADDS to boot wall-clock rather than overlapping it: pydantic's core holds the GIL while it generates a schema, so the warm competes with the boot sequence for CPU. It warms against an INERT manager (no live manager, no database, no instance state) and is BEST EFFORT — a warm failure is logged and the daemon boots anyway; the warmed schema count is a FLOOR, not a guarantee (a factory that refuses to build against the inert manager aborts the warm; the schemas after that point warm lazily, on their first real use). Operator knob: `ENSEMBLE_SCHEMA_REGISTRY_WARM=0` disables the warm, and the registry then warms lazily on the first assembly. Residual (50 classes / 0.07 s): 61 of 271 tools declare a factory-local `class XInput(BaseModel)` — hoisting those to module scope would take the residual to zero, deferred as a follow-up
- Changed (token counting — tier B, `daemon/loader.py`): `estimate_tokens` counts in O(n) instead of O(n²) above a 16 KiB threshold by splitting the text at whitespace/newline boundaries into ≤ 4 KiB chunks and summing the per-chunk counts. The cut is SHAPE-AWARE: the boundary character is still carried INTO THE NEXT CHUNK, EXCEPT when it TERMINATES a whitespace run of >= 16 IDENTICAL chars, in which case the cut is taken AFTER that character — cl100k merges up to 32 consecutive LFs and up to 128 consecutive spaces into a single token, so the plain rule dropped one character from the window (4095, not 4096) and misaligned EVERY subsequent boundary against the merge grid (~2 tokens per boundary); the shape-aware rule keeps such a run whole at the cut and holds the over-count at ~1 token per boundary (<= n/CHUNK tokens in total, i.e. <= ~0.1 % at 200 KB with 4 KB chunks). The earlier drift breach was a SYNTHETIC-CORPUS ARTIFACT (pure LF-run / spaces-run) — the realistic corpora already met the audited bound (LF-code 0.0015 %, CRLF 0.0015 %, lone-CR 0.0014 %, markdown 0.0154 %, prose 0.0000 %, minified 0.0000 %, dense-JSON 0.0407 %, base64 0.0000 %, digits 0.0480 %), and the shape-aware cut closed the rest (LF-run 1.5680 % -> 0.0000 %, spaces-run 3.1350 % -> 0.0000 %) — EVERY shape now sits at or below the audited 0.1 % bound, with over-count <= ~1 token per boundary. NO RULING EXTENSION REQUESTED. Timing: 200 KB pathological unbroken corpus — 27.05 s on the exact path → 0.3247 s through the chunked path (GATE-D). Knobs: `ENSEMBLE_TOKEN_COUNT_EXACT=1` (kill-switch — restores the exact path everywhere), `ENSEMBLE_TOKEN_COUNT_THRESHOLD` (default 16384), `ENSEMBLE_TOKEN_COUNT_CHUNK` (default 4096)
- Ruling (Emperor, Discord 2026-11-19): "Counting only for reference low drift allowed"
- Ruling (front door, Ari 2026-11-20): "ADOPT the shape-aware cut as the 2C implementation — it preserves the Emperor's standing ruling (2026-11-19, verbatim: 'Counting only for reference low drift allowed') with ZERO need to widen the bound, since even the synthetic worst cases land at 0.000%."
- Registered: four mutation-proven tester packs, re-run and verified on this merged tree — `compaction_tier_a_byte_identity_unit_test` PASS 158/158 (53.8 s; the 3 new F3 window pins included), `tier_b_token_drift_bound_unit_test` PASS (38 pytest nodes + the 13-shape x 4-size table), `schema_registry_bind_once_unit_test` PASS 24/24, `frozen_tool_name_discovery_unit_test` PASS 7/7; unit set 196 passed (71.3 s); self-gating benchmark `scripts/bench_tier_b_token_drift.py` exit 0 with ZERO violations (GATE-D 200 KB chunked timing 0.3247 s; lf_run 200 KB exact 6250 -> chunked 6250 = 0.0000 %; spaces_run 200 KB exact 1563 -> chunked 1563 = 0.0000 %; letters_run / symbols_run 0.0000 %)
- Fixed (2A F3 — usage-path staleness window, `daemon/services/instance_messaging.py`): the usage-path fingerprint is now read BEFORE the count on the cache-miss path, closing the window where a mutation paired a NEW fingerprint with an OLD count (a later equal-fingerprint skip could then serve that stale count); the emitted count is unchanged
- Fixed (2B shipped-text corrections — F2/F4/F5): documentation-only — no executable line changed
- Migrations: this release authors ZERO `daemon/migrations/versions/*.sql` — the delta is additive-only (no DROP TABLE / DROP COLUMN in the UP direction)
- No prompt-artifact change: this lane edits no agent prompt files — the release diff against the base commit is EMPTY under `agents/`

## [0.31.15] — 2026-11-20

### Changed — `/api/jobs` badge polling: bounded badge-leg fetch, batched route N+1s, FE visibility gates (`sonic/jobs-badge-loop-hog`; Emperor ruling 2026-11-19)

- Changed (daemon): the badge leg's resolver fetch is now BOUNDED — `WorkResolverService.list_work` pushes an EXPLICIT client limit into SQL (`_query_jobs`: `.limit(limit + len(ensure_job_ids or ()) + TIE_PAD)`, `TIE_PAD=8`), so the batched lookups (`_batch_instances` / `_batch_mission_fields` / task-timing) and the row-conversion loop run over a bounded set instead of hydrating EVERY matching terminal job; the Python stable sort + slice stays authoritative (wire order unchanged: `created_at` desc, append-order tie-break); D-29/D-69 page-completeness preserved ALWAYS via ONE targeted IN re-query for ensured ids below the cut. The NO-LIMIT path is deliberately untouched — D-68 leader ruling (Q1-ii): "no server-side default cap"
- Changed (daemon): the `GET /api/jobs` route's per-row N+1s are batched — per-QUEUED-job `_get_queue_position` → ONE batched pending-list fetch (project-global positions, values byte-identical to the old per-row call) and per-dead_letter-row sync `get_dlq_by_job_id` → ONE IN query (`DeadLetterService.get_dlq_by_job_ids`)
- Changed (daemon): the three unbounded `get_all_active_watches()` reads (`job_queue_service.py:556` / `:711` / `:844`) are bridged off the event loop (`asyncio.to_thread`, house bridge precedent at `:1841`) and read through the new bounded `watcher_repository.get_active_watches()`
- Changed (frontend): tab-visibility gates on the 6 ungated always-on pollers — 8 s 5-leg badge indicator, home instances (120 s), metrics resources-live (8 s), instance.service (60 s), mcps-gateway (10 s), command-state (5 s): hidden tabs stop polling, a refocus triggers ONE debounced refresh, a supersede token guards out-of-order async writes, listeners are torn down on destroy. ALL interval literals unchanged — the 8 s badge cadence STAYS and visible tabs keep full cadence (Emperor ruling 2026-11-19); the badge's per-leg `catchError` + retain-last-good-count rule is untouched
- Registered (gates): engine-bound pins — fetched-row budget, per-row-lookup reddens pin, SELECT-count flatness, page-completeness, order compatibility (`tests/unit/services/test_work_resolver_badge_pushdown.py`, `tests/unit/routers/test_jobs_list_badge_batch.py`) + FE contract pins (`frontend/src/app/poll-visibility.bindings.pins.spec.ts`: 6 interval pins + 12 gate pins)
- Added (measurement): badge-cost harness `.agents/tester/harness/jobs-badge-cost/` (base/head modes, 5-leg badge composite ×8 rounds, statement census) with the BEFORE baseline and the AFTER raw on the merged tree
- Effect (structural, measured at fixture scale): the badge leg's unbounded hydration is bounded, the route's per-row queries are batched, and the watch reads leave the event loop; the fleet-scale 3.7–4× felt-inflation / loop-lag re-measurement is NOT lane-verified (the harness is in-process, SQLite-scale, with no LoopLagProbe) — disclosed in the HANDOFF; at-scale verification belongs to the ceremony
- Zero migrations; additive-only delta

## [0.31.13] — 2026-11-19

### Changed — instances-list Option D (off-loop + no-revalidation) + FE home poll cadence (`sonic/instances-optd-fe-poll`; ANALYSIS §8 row D; Emperor directives 2026-11-19)

- Changed (daemon): GET /api/instances list handler — (1) ui-prefs batch read moved off the event loop onto the db-offload executor (second route-local `await _offload(...)`, `daemon/routers/instances.py:545-548`); (2) FastAPI response_model re-validation pass skipped (hand-built `JSONResponse` via `resp.model_dump(mode="json", exclude=…)` reproducing the Option-A key-ABSENT exclusion byte-for-byte; decorator + OpenAPI unchanged). Response bytes IDENTICAL pre/post — proven by the golden byte-parity pack `tests/api/test_instances_list_response_bytes.py` (git-archive fd61c0ba2 baseline, `daemon.__file__` assert, raw-bytes equality + key-absence). Expected ~−180 ms/req of loop occupancy (~80 ms DB + ~100 ms serialization); should damp the 3.7–4× badge-load inflation of instances legs (ANALYSIS §6 H3)
- Changed (frontend): home instances-list poll 10 s → 120 s (`home.component.ts:110`, one literal — 12× rate cut on the app's default route; polling mechanism untouched). Full 16-poller FE survey committed at `.agents/shared/planning/sonic-team/instances-optd-fe-poll/FE-POLL-SURVEY.md` for the Emperor's fleet-wide cadence decision
- Registered: mutation-proven pack `tests/api/test_instances_list_offload_prefs.py` (db-offload thread-identity teeth — 4/5 die on on-loop revert) + the byte-identity golden pack; Option-A wire corpus kept green
- Zero migrations; additive-only delta

## [0.31.12] — 2026-11-19

### Changed — instances-list Option A: drop `mcp_tool_names` from GET /api/instances list rows (`feature/instances-list-mcp-tool-names`; analysis `.agents/shared/planning/sonic-team/instances-list-latency/ANALYSIS.md` §8)

- Changed: the GET /api/instances LIST response no longer carries the `mcp_tool_names` key on any row (key-ABSENT, not null — route-level `response_model_exclude` + list-path kwarg removal). Public REST field drop, Emperor-approved with the knowledge that out-of-repo consumers are unknown; zero in-repo consumers (frontend grep 0 hits across 4 spellings; the agent tool layer reads `manager.list_instances` directly, not the route)
- Unchanged: GET /api/instances/{id} and POST /api/instances still serve the field populated; the OpenAPI schema still advertises it on the shared InstanceInfo model (documented schema-vs-runtime gap, disclosed follow-up)
- Effect (projection per ANALYSIS §8, not re-measured): ~57% payload cut per list call (FE_A 6.06 MB → ~2.6 MB; p50 824 → ~650 ms); zero migrations; additive-only delta
- Registered: mutation-proven pack `tests/api/test_instances_list_mcp_tool_names.py` (key-absence + detail-presence pins) + independent tester wire-shape gate `instances_list_mcp_tool_names_wire_shape_unit_test` in the shared PACKS registry

## [0.31.11] — 2026-11-19

### Fixed — maintenance starvation composite fix (`wi-4d1fa093`)

- Fixed: maintenance starvation composite — A idle_policy tiering, B persisted max_staleness (restart-proof), CAS atomic resolve, D skip-streak telemetry + tests

## [0.31.9] — 2026-11-19

### Fixed — upgrade-script refusal quoting (`fix/upgrade-script-refusal-quoting`)

- Fixed: upgrade-script refusal messages no longer execute their own backticked commands — lib.sh quoting fix + class scanner + pins
- Registered: tester safety pack `upgrade_refusal_message_safety` + class scanner `tests/upgrade_refusal_scan.py` in the gate surface
- Migrations: this release authors ZERO `daemon/migrations/versions/*.sql`; the one migration it carries (20261119_000001 decision-axis columns) is drift-inherited from latest@28ec14338, additive `ADD COLUMN` only

## [0.31.8] — 2026-11-19

### Fixed — agent tool-lane systemctl/bash guard-inversion closing fixes (`fix/systemctl-guard-pipe-shapes`, board `wi-a5ec5b3e`)

- Fixed: the shared systemctl intent guard (bash + proc tool lanes) analyses a piped payload as a WHOLE TEXT — a mutating verb anywhere in the text is caught, not only at the leading command position
- Fixed: per-tool option arity — ONE shared option analyser (bundled `--opt=v`, attached `--opt v`, value-option forms) now covers ALL scanners, an UNKNOWN option fails CLOSED, and the sudo/env/stdbuf value options are peeled correctly
- Fixed: heredoc bodies are analysed as bodies — a heredoc handed to a pipe-fed executor is scanned, and a heredoc delivered to a bare `ssh` host is recognised as REMOTE stdin execution and refused
- Fixed: the xargs recursion is analysed WHOLE-TAIL (the operand set, not just the command word) and the resolved payload is scanned; the mutating-verb set is ONE derived source of truth (no per-scanner drift) and `ssh` arity fails CLOSED when the remote command cannot be resolved
- Changed: 7 over-block shapes removed — the READ-ONLY verbs pass through every runner, and a property name colliding with a mutating verb no longer refuses in a DIRECT context
- No schema migration — this release carries ZERO `daemon/migrations/versions/*.sql` changes
- Gates: tester re-gate PASS-WITH-NOTES (`eb520859f` / `33c54d5f6`), implementation review NEEDS-REVISION → closed, tidier CLEANUP-REQUIRED → closed; mutation harness 21/21 legs (89 reds, EXPECTED red-count equality, byte-identical restore, post-restore green re-run); pack 257/257 file + 296/296 pack, net-new reds 0

## [0.31.7] — 2026-11-19

### Fixed — POK multi-token family key + count-aware family-full cure (`fix/pok-family-key`)

- Fixed: the POK family gate now derives a MULTI-TOKEN family key (`<a>-<b>`, e.g. `snapshot-l3`) instead of single-token prefix matching; a `pok_family_full` refusal now names the active family members it counted
- Fixed: the family-full cure is count-aware — an over-cap family receives an exact `archive_needed` count (archive arithmetic proven: archiving 1 of 4 still refused; archiving 2 of 4 admits) instead of the imprecise "archive one" wording

### Docs — dual-key census blast-radius map + A-26a decision-ledger supersession (`fix/pok-family-key`)

- Dual-key family census blast-radius map (2026-11-18): per-family active-member counts under the corrected key derivation
- A-26a decision-ledger supersession recorded in the POK planning set

## [0.31.6] — 2026-11-19

### Fixed — wake-path carrier fix: parked parents wake at terminal (`wi-8f60e6f1`)

- Fixed: watcher fire-at-terminal (a nudge-armed watcher whose target is not the child's structural parent now fires on COMPLETED/TERMINATED, closing the can-never-fire RCA class) + nudge self-surgery guard (a nudger can no longer nudge itself — the live-wedge shape) + park-predicate qualification + wedge-notice truthfulness (notices now report honestly). The D-2 delivery contract is made honest: at-least-once with a bounded duplicate window, not at-most-once. Shapes S1–S4 landed; zero migrations.
- Operational: the wedged live parent (ari root `17efd2ef`) was repaired 2026-11-18 under user attestation (5/5 blocks, server-verified byte identity, notices ceased); this release carries the durable code fix. Gates: tester pack 115 = 47+68, watchdog 51, reconciler 47, PG null-delta; implementation review CLEARED.

## [0.31.5] — 2026-11-18

### Fixed — agent tool-lane unit-control guard laundering closure (`wi-a5ec5b3e`)

- Fixed: agent tool-lane unit-control guard laundering closure — pipe-into-shell and xargs-stdin shapes, unpeeled runners (su/runuser/systemd-run/watch/ssh), and scheduler handoff (at/batch/crontab) now refused with read-only inspection still allowed (reviewer finding on wi-a5ec5b3e, 12 bypass class); pins + counter-mutations extended

## [0.31.4] — 2026-11-18

### Fixed — agent tool-lane systemctl guard intent-match inversion (`wi-a5ec5b3e`)

- Fixed: agent tool-lane unit-control guard intent-match inversion fix + unit-stop wrapper closure + proc lane, board wi-a5ec5b3e, 2026-11-18 triple-outage

## [0.31.3] — 2026-11-18

### Added — group-chat FE fast-follow surfaces (`feature/gc-fe-surfaces`)

- Global room browser in the app header (RoomDialog global/joined modes + header control) and a per-instance joined-rooms row button with conditional visibility — room-less instances render no button
- Read-only `GET /api/rooms` room-list surface (bounded, shared membership predicate) backing the FE global-lane service layer
- Contracts pinned by specs: polling freshness, 422/404 taxonomy, truncated render at limit, anchor visibility; e2e rooms-gate suites (playwright, dedicated-port fence) + FE-UI drift-guard sanctions

## [0.31.2] — 2026-11-18

### Fixed — skill-system defect fixes C1/C2/C3 + skill-keeper verification (`feature/skill-system-defects`)

- C1/C2: sanctioned E-6 resolution mechanism (stalled sweep, corrective FIX, REST mode, resolve_pair wiring); every resolution path — forced-winner Path 0, auto Path 2, Paths 3/4, REST mode — refuses an already-resolved pair; receipt-before-first-flip; reactivate reverses a sanctioned resolution (W2/W3/W8)
- C3: corrective membership pre-check before row creation — no orphan generation (W4); duplicated-anchor rejection (W6); exact-token section sanction + honest reversal wording
- A/B disposition manifest service + inactivity sweep; capture-admission hardening; run_id observability pins
- Credential hygiene: audit scripts no longer echo the DSN (cleartext password redaction on failure paths + stderr pin)
- Tester gate: PASS-WITH-FINDINGS — 29/29 counter-mutation cycles RED, net-new reds 0, quarantine clean

## [0.31.1] — 2026-11-18

### Fixed — POK active-entry storage cap 256 → 512; curator slug→row resolver fix (`feature/pok-cap-curator-resolver`)

- **Storage cap 256 → 512.** The per-project cap on active operating-knowledge entries (`POK_ACTIVE_CAP_PER_PROJECT`, `daemon/services/pok_service.py`) moves 256 → 512 (`6832fd49c`). At the 256 cap the store was REFUSING agent knowledge writes (`pok_active_cap`, refuse-never-evict — the cap never evicts); enforcement is Python-only, so no schema migration, CHECK or trigger was added. The per-turn INJECTION budget is a SEPARATE standing constraint and did not move: `POK_BLOCK_MAX_ENTRIES` (8) and `POK_BLOCK_MAX_CHARS` (2,900) are byte-identical.
- **Curator slug→row resolver.** `pok_curate` returned `pok_not_found` for successor-generation rows. One slug is carried by a whole lineage (every supersede inserts a successor with the SAME slug), and the slug→row lookup was an unordered, status-unfiltered `first()` — so the row it returned was DB-PLANNER-DEPENDENT: on the live PostgreSQL plan it reached the SUPERSEDED ROOT ancestor, while on SQLite the same unfiltered WHERE can return the active row instead — the bug was index/plan-dependent, engine-agnostic: an unordered lookup MAY return either row depending on which index the planner picks (e.g. idx_pok_project_id vs idx_pok_project_status), on ANY engine, including SQLite, which is why the SQLite unit pack never showed it. Resolution is now deterministic and plan-independent (`71c7800e1`): the owner of a slug is resolved in Python over the full match set — active > archived > superseded, ties broken by `created_at` then `id`, descending — and both mutation call sites use it (the curate path and the upsert's prior lookup).
- **The silent wrong-row class is closed.** The worse failure was no error at all: with an archived root coexisting with an active successor, a flip landed on the INVISIBLE dead row while the tool reported curated success. The deterministic owner resolver removes that class.
- **The cap refusal now names the TRUE cure.** The `pok_active_cap` message advertised "archive a superseded fact via pok_curate" — un-actionable twice over (a superseded row is curated THROUGH its successor, and the named cure target is an ACTIVE row, exactly the class the broken resolver refused), so the escape hatch could fail with `pok_not_found` at the cap and hard-lock the store. It now names the real cure: archive the named ACTIVE entry by slug via `pok_curate` (`7b6d4a646`).
- **Doctrine.** The durable fix behind the churn is the guideline `docs/guidelines/guideline-pok-durable-vs-rolling-state.md` (draft): the store holds DURABLE operating knowledge — rolling state-snapshots parked there never expire and rot silently, which is what forces the cap up; reclaiming capacity is a content-class problem, not a capacity problem.

## [0.31.0] — 2026-11-17

### Added — Agent group chat (this lane; three additive migrations)

- **Team chat rooms.** A parent agent opens a chat room; children may join it at spawn time, and every member is NAMED — the parent's purpose-name, or one generated on demand and de-duplicated per room — so peers can address each other with an `@`-tag. Untagged posts reach members at their natural step boundaries as a lightweight "N unread" nudge that never interrupts work in flight, plus one last-chance unread check before an agent declares its turn done; that check is loop-guarded, so a busy room can never hold a member from finishing. A TAGGED post is delivered immediately, mid-turn. A post aimed at an agent that has already finished becomes a TASK PROPOSAL routed to the PARENT to decide (revive, reroute, or answer) and is never auto-executed. The parent and every member can always read the room.
- **Agent-facing surface.** A new privileged tool category — the 23rd — lets a member create a room, post to it, read it, record a decision, and close it. It is opt-in per agent type, and authority is enforced by room membership (fail-closed) rather than by the grant. A joined-room block injected into a member's system message carries the team-working guidelines, the member's own name for self-recognition, the room roster, and a SHORT digest — the full history stays behind the read tool.
- **Human surface.** A chatrooms affordance opens a LARGE MODAL listing an instance tree's rooms and each room's conversation, so a human can pick an instance and read any room; it rides the same fail-closed read predicate as the agent tool, so a non-member's read is refused exactly as it is for an agent.
- **Observability and retention.** Rooms are observable without exposing content: the live channel and the durable audit trail carry identifiers and outcomes only, never message text. A room sweeper purges a closed room after 14 days, and an active room that has been silent for 72 hours with no live members — a purged room is removed from the database outright.
- **Schema (additive only).** Three room migrations ship — `20261115_080000_create_chatroom_tables.sql`, `20261115_120000_add_room_proposal_dedup_columns.sql`, `20261116_083000_add_room_resolution_warnings.sql` — adding the room, membership and message tables plus the proposal-dedup and resolution-warning columns. No migration rewrites or drops anything on the upgrade path, and the room schema is established on BOTH database drivers: SQLite through the migration runner, PostgreSQL through the boot-time table-creation and column-ensure path (the runner does not run against PostgreSQL). The migration files ship inside the frozen binary.

Gates (FINAL) (2026-11-17 @ `7e0cd2db0`): room family 24 files / 420 nodes / 0 red; mutation matrix 9/9 (each leg plants a mutation, proves the intended assertion is the RED marker, then restores byte-identically); pilot scenario 9/9 (four named members, parallel lane posts, per-shot tasking through the parent, a tag across lanes, the unread→nudge path firing once per turn, a completed member never revived, the per-member posting cap refusing the fifth post); SSE-adjacent corpus 111/111; fault-path cages 15/15; TestP11 39/39; ledger gate 5/5; language_check 124/124; tool sweep net-new vs base 0 (5,213 nodes, failed sets byte-identical both sides); FE 140/140 + modal 8/8, tsc CLEAN, AOT/prod build PASS.

Disclosures: (i) NO agent prompt artifact changed — the working guidelines ship as a constant beside the code that renders them rather than as an `agents/*.md` file, so the prompt-artifact seal is byte-identical and needs no baseline bump, no re-pin and no re-approval; the only agent-file change is the opt-in tool grant in eight `meta.json` files; (ii) the exact placement of the chatrooms affordance is still under adjudication — this entry describes what it shows, not where it sits; (iii) the release ceremony remains operator-gated: this entry records the merged feature, not a staged, tagged or promoted release; (iv) the room-family node count differs by one between the merged-tree measurement (421) and the registered pack row (420) — re-measure at the release commit; (v) the three room migrations carry matching drops in their ROLLBACK sections, so the release's rollback-safety declaration is an explicit operator adjudication rather than an automatic derivation.

## [0.30.13] — 2026-11-15

### Fixed — ENSEMBLE-32 repair lane (macOS launchd hand-back halt)

- **Fix #1 + PC-1 + Fix #6 + §5.6 FYI** (`c28b64ec3`): launchd plists renamed to label-verbatim names (`scripts/com.ensemble.prod.plist`, `scripts/com.ensemble.watchdog.plist`); PC-1 three-rung hand-back plist-path resolver (live `launchctl print` → classify-time stash → deterministic `~/Library/LaunchAgents/<label>.plist` fallback, each rung `-f`-verified, fail-closed) — the halt killer, because the stop phase bootouts the job *before* hand-back; Fix #6 age-bounded reap of `rollback.lock.d.stale.*` siblings at all three `lock_acquire` sites (shell/Python twins mirrored); Background Items FYI line.
- **Fix #2 + Fix #4 + PC-2** (`b7c9403a1`): serving-process attribution conjuncts on every promote/restart/rollback/status gate and the hand-back probe (port-holder pid ∈ supervision-owned pid set — launchd lineage on darwin, systemd MainPID on linux; fail-closed); launchd arm added to `supervision_dualfight_check` Check B; owned-pid membership required in promote flip-verify; council-caught CRITICAL membership normalization (newline-joined owned list vs space-delimited match) pinned both directions (M18); `HANDBACK_LAST_ERROR` capture into the three halt templates + benign-arm clear; PC-2 `INSTALL_DIR` export + sweep passes `self._install_dir` into `supervision_detect` — closes the `LAUNCHD_NOT_VERIFIED` false-positive for plist-lineage daemons.
- **Fix #3 + Fix #5 + §10 runbook policy** (`6b2f2c191`): `daemon/plugin_subsystem/promote_staleness.py` slice staged at payload top-level + manifest/hash/stamp-gate coverage + fail-closed staging assertion (exit 78); darwin executor self-detach via transient one-shot LaunchAgent `com.ensemble.promote-<runid>` with mandatory bootout+rm on success and failure and exit-code propagation; identity-only kill-sweep self-exclusion (`$$`, `$PPID`, in-tree `$PPID`'s parent — a pgid filter would drop the daemon, same launchd job group); runbook §10 invoke-path policy (release-staged PRIMARY, pinned worktree = recovery/escape hatch).
- **E2E verification wave — D-1..D-6 (2026-11-15, 4 cycles; `a7e727c11`→`4ee4c44a1`)**: each cycle peeled one pinned defect, every refusal fail-closed, prod untouched — D-1 flip-verify boot grace (`802eac803`, refined `1aa0065eb`: guard-pack vacuity + `_numeric_knob` routing), D-2 config-compat entry check (`802eac803`; per-release config transport deferred, incident §9.4(e)), D-3 stamp/floor re-pin (`f8dc874f7`), D-5 detach wrapper argv shift (`9d92b9f65`; verified in vivo in cycle 4 — both detached PPID chains, script consumed once), D-6 detached-env contract resolution (`4ee4c44a1`: target-payload leg first-authoritative + `REPO_ROOT` plist threading). R2 is the incident's demanded proof: E2E GREEN (RC=0, 105s wall, zero halt rows, launchd hand-back, attribution live, serving-green). Full arc: incident doc §9.5 + tester evidence `.agents/tester/RESULTS/2026-11-15-ensemble-32-repair-lane-demo-promote.md`.

Lane invariants: (i) filename == label for LaunchAgents (label-verbatim plist names; demo rename of legacy `ensemble-demo.plist` is operator work, documented not performed); (ii) darwin executor self-detach (promote must never run inside the daemon process tree; stop sweeps keep identity-only self-exclusion).

Gates (FINAL): families 1–3 reviewer council SHIP ×3 (F1 7/7, F2 9/9 post-fix, F3 11/11); E2E rounds: reviewer APPROVE ×2 + mechanical acceptances with mutant-kill evidence (`1aa0065eb` M1/M3, `9d92b9f65` J-legs + 2b-d5, `4ee4c44a1` C10/K2 — each kill proven both directions, sha-exact restores); tester SHIP: Part A 0 branch-caused reds (25 packs + 4 twins/pytest + 8 A/B targets), R2 E2E-green (RC=0, 105s, zero halt rows), B5.6 closed documented-with-evidence, D-6 pack-proven.

Disclosures: (i) PC-1/PC-2 premise corrections honored (resolver print is dead post-bootout; `INSTALL_DIR` absent for plist-lineage daemons); (ii) identity-only self-exclusion deviation from the brief's pgid request (reason: pgid == daemon job group); (iii) pre-existing red baselines listed (see incident §9), the release_journal baseline digest-certified `d4876512…` (4F {8c×3, 12c}, A/B-proven pre-existing, 16d TERM pin green); (iv) deferred items + follow-up ledger (i)–(viii) live in incident doc §9.4 (per-release config transport stays deferred; W-1 agent false-green observability; rollback/8b legs carry no config-compat check; checkout-mint precedence; `dict[str, Model]` unwrap false-refusal — live-config audit recommended before the user-gated self-promote; `upgrade.log` tail pollution; `PREFLIGHT_REAL_SOAK_S` unrouted; bash-3.2 probe platform debt; matcher-drift minor + 🟢 batch); (v) Plane filing for the follow-up lane is blocked by `plane_sync_state=error` (400 "Project name cannot contain special characters") — the issue text is preserved in the incident doc §9.4; never blocking on PM tooling.

## [0.30.12] — 2026-11-15

### Added — rogue-process containment p2 (this lane; zero migrations)

- **B2 tier-1 prod-DSN fence.** Prod-NAME predicate on the RESOLVED DSN in boot preflight, firing in BOTH the tier-1 (ensemble.json) and tier-2 (env-driven) branches: non-live boots whose resolved DSN targets `ensemble_prod` refuse with exit 78 + `tier=resolved-dsn-targets-prod` marker, PRE-TCP (no packet can reach prod), degrade-on-None (guard-internal error fails closed), sanctioned live/promote carve-out preserved. Closes the copied-ensemble.json residual and the env-wins override hole (`get_postgres_url`).
- **A2 socket-holder identity.** Claim-lineage H1 close (same-cmdline holders non-foreign), fast-refuse path (~18.6 s legacy shape collapsed to fast-refuse on conflict), holder refusal attributes the CONFIRMED holder (post-conflict attribution, row-18 lineage residual declared).
- **A1 hygiene.** The 7979 demo-port token joins the overlay port tokens (proc lane sees bash tokens through the delegation); bash refusal text made ambient-only.
- **Harness.** Fixed fenced mirror (`OWNED_RM_DIRS` claims-dir fix — the refuse-foreign leg's green is evidence again) + `scratch-config.yaml` literal-port template (repo-root `config.yaml` untouched; ambient PORT cannot leak through interpolation).
- **Pins.** 141 pins + 35-mutant matrices across BF/AH/HY families with sha256-verified restores; normative spawn-seam contract (HY structural recorders, zero spawns under delegation-severed mutants).

### Changed — containment catch-up v0.29.19–v0.30.9 (shipped-silent until now; see tags v0.29.19…v0.30.9)

- **Recorded for the ledger** (each shipped in the noted range without a changelog entry): claim-before-bind gate; pkill overlay guard; spawn-boundary seam scrub; ambient-DB resolution guard. No behavior change in v0.30.12 — this section lists them so the promote-notes describe everything in the lineage.

### Added — absorbed from sibling staged v0.30.11 (sweep-truth-gate-hygiene, tag v0.30.11 @ 29f368431)

- Truthful sweep telemetry: `notify_work()` returns `bool` and the sweep records `dispatched=True/False` with cause.
- W-D liveness filter moved off-loop via `to_thread` (no event-loop stall).
- Bounded PENDING scan (capacity-derived bound 14).
- `scripts/run_tests_scrubbed.sh` fails closed: exit 78 on ambient `ENSEMBLE_SELF_ENV`.
- openai logger INFO default (knob `ENSEMBLE_LOG_OPENAI_LEVEL`).

## [0.30.9] — 2026-11-14

### Changed — supersede re-stage: release-record corrections (no behavior change; zero tool-code drift)

- **Record fixes.** The v0.30.8 CHANGELOG artifact/disclosure corrections above (regenerated 64→65; `doc_maintenance` retained, not stale).
- **Comment citations.** Two comment-only D-13-amendment citations added at `daemon/tools/_tool_registry.py:1665` and `daemon/tools/instance.py:6830` (holders now {`ari`, `maintenancer`}; safety machinery unchanged).
- **Supersede/disposal.** v0.30.8 was staged-not-promoted and is SUPERSEDED by v0.30.9: its staged release dir is disposed (sidecars preserved out-of-tree), its LOCAL tag is disposed, its REMOTE tag remains as audit trail; this tag is the stage vehicle.
- **Standing matrix.** Behavior verified clean by reviewer+tester at the 0.30.8 tree; net-new deterministic reds 0; pre-existing reds disclosed (anomaly ×3 + `test_nest_report_read_registration.py:284` devops-tail) — leader sweep, untouched.

## [0.30.8] — 2026-11-14

### Added — Ari nest-ops fleet grant: instance_read + instance_ops (`feature/ari-instance-stop-grant`, user directive 2026-11-14; zero migrations)

- **Tools.** Categories `instance_read` (5 fleet reads) + `instance_ops` (6 audited acts incl. `instance_terminate`) granted to `ari` WHOLE-CATEGORY (read+act pair; per-tool allow stays rejected per D-13); holder population now {`ari`, `maintenancer`}.
- **Gates.** The layer-3 authorized-agent frozensets in `daemon/tools/instance_{read,ops}.py` widened {maintenancer} → {`ari`, `maintenancer`} (D-13 single-owner amended by user clarification 2026-11-14); audit ledger, protected-target two-tier policy, provenance gates, shared terminate budget (3 acts/24h) UNCHANGED and bind every holder; privileged category set stays 22 — no new category, tool or migration.
- **Pins.** Re-pointed same-PR: board_registration `ari` trailing tail, anomaly grant-pin constants + source literal, memoir tail faces, instance_ops registration allow-lists + behaviour positive leg.
- **Docs.** `ari` tools_note fleet-surfaces section + rule.md fleet-surgery exception; prompt-artifact baseline re-stamped (217 rows unchanged); `agents/ari/rule.md` seal row re-pinned.
- **Artifact.** `tool-categories.json` REGENERATED with the house generator (never hand-edited; generator byte-identity proven): `project_future` added, count 64→65; the GRANT itself adds no category or per-agent data — the file delta is the pre-existing F-1 pair completion, not the grant.
- **Stage.** Staged-not-promoted; the user's 3-factor nonce ceremony owns the flip; grant takes effect only at promote.
- **Disclosures.** Pre-existing on `latest`, NOT introduced by this lane: (1) tool-category artifact drift — the committed artifact lacked `project_future` vs the tool registry; `doc_maintenance` is genuinely registered (`daemon/tools/comment_edit.py:536`, `daemon/tools/doc_commit.py:88`, `daemon/tools/doc_write.py:267`) and was RETAINED by the regeneration — REGENERATED in this release with the house generator (never hand-edited; count 64→65; VOCABULARY_VERSION stays 10); (2) three pre-existing reds in `tests/unit/test_anomaly_report_grant_pins.py` (`test_the_grant_is_the_last_element`, `test_the_three_phase_3_touched_agents_carry_both_entries`, `test_the_seal_map_is_zero_stale` — the last from a stale `agents/leader/rule.md` seal row left by the prior lane) — reproduced red at base, untouched here, routed for the leader's sweep.

## [0.30.7] — 2026-11-14

### Added — Project Future: dev-team forward-improvement list tool (`feature/project-future`, base `ac9849bf7`, merged at `7a92e5828`; +1 migration)

- **Tools.** `project_future_add` / `project_future_list` / `project_future_remove` — a per-project forward-improvement wishlist with a 32-item cap and DISCLOSED FIFO eviction (D16 translation at the tool envelope, D18 cap contract). Writes are serialized by a per-project writer lock (D19, READ-COMMITTED reasoning; proven statically, see disclosures) and guarded by `ConcurrentWishlistUpdate` (R1) at the repository seam; the payload is captured pre-commit (B1).
- **Registration.** Category `project_future` added to `CATEGORY_MODULES` and its three names to `KNOWN_TOOL_NAMES` (**261** total, +3). The category is **NOT privileged** (privileged set stays **22**), and it is granted to the **14 dev-spine agents** only — the four `sonic-*` agents are deliberately excluded in v1.
- **Schema.** `daemon/migrations/versions/20261112_175916_create_project_future.sql` — additive table only, **130 migrations** total; no duplicate date prefix.
- **Docs routing.** Leader decision-table row (Recording Decision Table), reviewer Suggestion tier in BOTH twins (`reviewer` and `reviewer[v2]`), and `docs/agents.md`; prompt-artifact baseline re-stamped to its **217-row** denominator with **0 drift**.
- **Cumulative release.** This tag carries everything already on `latest` (ENSEMBLE-32 ram-guard platform gate at 0.30.5; Sonic routing + expert-team terminology at 0.30.6) plus the tester's two re-gate evidence documents.
- **Disclosures.** D19 writer lock proven STATICALLY (dialect compile + emission order + READ-COMMITTED reasoning), never executed on a PG cluster; lock pin is inspection-proven, not session-identity-pinned (next-touch hardening); remove-side `project_id is None` residual bounded by the add-side lock; new-entry `created_at` is now tz-aware (`+00:00`) vs the old DB-roundtrip naive form; 26 pre-existing `test_project_history_api.py` reds under ambient `ENSEMBLE_AUTH_ENABLED` (identical at base, green under scrub); two RAM-guard anomaly reports classified as ENSEMBLE-32-class noise (fixed by the 0.30.5 platform gate).

## [0.30.6] — 2026-11-14

### Changed — sonic routing amendment: routing by COMPLEXITY, cross-team interop, overrides, expert-team terminology (the user's four rulings 2026-11-14; `feature/sonic-routing-v0305`, base `3f45cd6dd`; zero migrations)

- **Ruling A — routing by COMPLEXITY, not paths.** The frozen `[sonic-blast-radius-v1]` 14-glob predicate is REMOVED from all sonic prompts and the pack. The sonic-developer assesses `low|medium|high|extremely-high` after explore+plan; HIGH/EXTREMELY-HIGH → PAUSE (no coder dispatch) + `handover suggestion: <complexity> because <reasons from the plan>` to the leader; low/medium → proceed. A quick change in a core file is legitimate sonic work. Ordering: explore → plan → verdict → dispatch.
- **Ruling A — leader adjudication.** On a handover suggestion the leader ACCEPTs (ends the commission as a HANDOVER-REPORT to Ari — developer reasoning + leader assessment + work state, first line `SONIC-VERDICT: ESCALATED`) or REJECTs (narrower split, recorded reasoning). Handover seam = the commission result message; no new machinery.
- **Ruling C — overrides (binding).** The handover is a RECOMMENDATION: USER / ARI / LEADER overrides resolve it; NOTHING silently downgrades the recorded verdict — the report carries `complexity:` (original) + `override:` attribution, and a proceed-under-override adds `handover-verdict: <original> — overridden by <user|ari>`.
- **Ruling B — interop (ride existing surfaces).** HANDOFF-v2 now lands in `.agents/shared/planning/sonic-team/<task>/HANDOFF.md` (the cross-agent planning dir the expert team reads); its section 7 becomes `## Complexity self-assessment`. The sonic-tester writes packs into the standard test tree and registers each with ONE line in `.agents/tester/PACKS.md` (tagged sonic). Leader/developer/tester prompts read the shared planning dir + the PACKS registry; expert-team agent files untouched (fenced). POK `DEFAULT_AUDIENCE_SETS` (code, `daemon/services/pok_injection.py`) gains `sonic-leader`+`sonic-developer` on `operation` and `sonic-developer` on `implementation`.
- **Ruling D — terminology.** "steady team"/"leader team" → "expert team" in the sonic prompts, `ari/rule.md`, and the handover report shape. Agent IDs unchanged.
- **ari/rule.md triage.** The sonic team is now the DEFAULT team for most project work (~80–90%, including quick core-file changes); the expert team (`leader`) is reserved for genuinely heavy/high-complexity work (~10–20%) and takes sonic handovers warm; Ari's front-door override keeps the original verdict visible. Exactly ONE "Plane" preserved. Seal re-pinned; prompt baseline regenerated (217 rows).
- **Pins (lockstep).** `test/packs/sonic_agent_defs_checks.py` reworked: old A7 (blast globs) and A10 (blast escalation) REMOVED; new legs pin the developer pause/handover, the HANDOVER-REPORT shape, leader ACCEPT/REJECT, the explore→plan→verdict→dispatch ordering, the three override paths, no-silent-downgrade, the interop HANDOFF path, PACKS registration, the prompt protocol lines, and the POK audience — 22 assertions, 62 counter-mutation legs (ALL RED, 0 vacuous).
- **Behavioral proof.** A real-model prompt probe of the landed prompts (C1-safe proxy): (a) normal → PROCEED, (b) high → HANDOVER, (c) leader → ESCALATED HANDOVER-REPORT, (d) user-override → proceed with the original `extremely-high` verdict kept visible. ZERO live contact.
- **Fence.** Expert-team agent dirs (`agents/{leader,developer,reviewer,tester}`) untouched; zero migrations.
## [0.30.5] — 2026-11-14

### Fixed — ENSEMBLE-32: ram-guard platform gate + refusal/breach decoupling (`feature/ensemble-32-ram-guard-platform-gate`, base `3f45cd6dd`; zero migrations)

- **Platform gate (boot + registration)**: ram-guard arms only on platforms it can police (Linux). Non-Linux hosts (macOS/darwin) no longer fabricate `ram_breach_observed` / `ram_kill_refused` footers — the class behind every darwin turn carrying a false breach banner.
- **Refusal/breach decoupling (both surfaces)**: "kill refused" is no longer conflated with "breach observed" on the footer and the log/event surfaces — a breachless refusal reads as a refusal.
- **Proc-lane identity wiring**: process identity is threaded through the proc lane (`daemon/services/resource_monitor/pid_registry.py`), so counters attribute to the right lane instead of an identity-less bucket.
- **/proc-absent label unification**: one consistent label when `/proc` is unavailable; no identity-less breach claims.
- **NULL identity sentinel**: missing identity is an explicit sentinel, not a breach signal (`daemon/services/ram_guard/errors.py`).
- **Counter bucketing (p0/p5)**: per-lane buckets replace the conflation across `daemon/api.py`, `daemon/tools/bash.py`, `daemon/tools/proc_tools.py`.
- **Tests**: registration-seam darwin pack (`tests/unit/services/test_ram_guard_platform_gate.py`), proc parity, breachless refusal, honest skipif markers instead of silent green — 13 test files alongside `tests/test_resource_pid_registry.py` hardening.
- **Runbook**: platform census added to `docs/runbooks/ram-guard-and-unit-bounds.md`.
- Gates: reviewer APPROVE (423P/0F/12S, zero product findings); tester SHIP ×2 (A/B: branch fixed ~66 base reds, zero green→red). Floor constants unchanged (`68c6ee055` both) — ENSEMBLE-32 touches zero ceremony-relevant `scripts/upgrade/` semantics (D6-8 cadence: semantics-triggered).

## [0.30.4] — 2026-11-14

### Added — the guidelines read-tool: a read-only `guidelines` category over the homed guideline system (`feature/guideline-read-tool`, base `5316e0cd3`; zero migrations)

- **Read-only tool category #22** (`daemon/tools/guidelines.py` + `daemon/tools/_tool_registry.py`): `guidelines_list` and `guidelines_read` expose the canonical `docs/guidelines/` set at runtime — status/audience metadata on list, path-confined reads under `docs/guidelines/` only; no write surface anywhere in the category. Factory-built tools carried in `DYNAMIC_TOOL_NAMES`/`KNOWN_TOOL_NAMES` (MT-G01).
- **Four-agent grant**: `ari`, `devops`, `leader`, `sonic-leader` gain `allow "guidelines"` — the readers who must consult a guideline before acting on a dormant / config-armed / ceremony-gated feature. Full 21→22 category census pins (exact-set AND count) with the new category as a mutation target; 43 registration tests (`tests/unit/tools/test_guidelines_registration.py`).
- **Staged payload** (`scripts/upgrade/stage.sh` + `tests/test_guidelines_payload.sh`): the 5-file `docs/guidelines/` tree stages as a flat top-level `guidelines/` payload carrying `guidelines_tree_sha256` (lib.sh ordering) + a per-file `guidelines_manifest` in `manifest.json`, plus a stage-local re-hash leg — manifest presence set goes 14 → 16 keys.
- **Stale-pin clears on the merged vocabulary surface** (`tests/unit/test_pok_grant_pins.py`, `tests/unit/metrics/test_metrics_vocabulary_amendment.py`, `tests/unit/test_anomaly_report_grant_pins.py`): pok-grant `9→10` / `63→64` and ari-tail pins re-derived, metrics-vocab `9→10` + rename. The known pre-existing family-adjudication broad-diff census red (stale `LANE_BASE=644c2bfaa`, owner metrics-family lane, red-by-construction since v0.28.12) remains documented and NOT fixed here.
- **Gates A–E PASS** (leader verdict 2026-11-14): counter-mutations 4/4, net-new reds 0; tester evidence `.agents/tester/RESULTS/2026-11-13-guideline-read-tool.md`; plan + research `.agents/shared/planning/guideline-read-tool/`.

## [0.30.3] — 2026-11-13

### Added — media streaming for live-views + the video team, on top of the v0.30.2 sonic roster (`feature/liveviews-media-streaming`, `feature/video-team-scaffold`)

- **Multimedia streaming in the live-views surface** (`daemon/routers/live_views.py`, `daemon/services/live_views.py`): MP4/WebM/MOV serving over HTTP with RFC-7233 `Range` semantics — multi-range preflight, suffix-range and start-past-EOF classified to 416 per the spec's ordering, a separate 2 GiB media cap (`ENSEMBLE_LIVE_VIEWS_MAX_MEDIA_BYTES`, env > yaml > default), public-HEAD CSP + `nosniff` pins, basename-only over-cap logging, and a 928-line dedicated media test pack. Tester verdict MERGE-READY 217/217 green.
- **The video team — four agents, definition + activation** (`agents/video-{producer,capturer,editor,verifier}` + `.agents/shared/planning/video-team/`): user-ratified three-tier E/P/R golden model with the Tier S evidence layer, adaptive sampling, mean-3σ calibration (k=3, min 5, fail-closed 0.995/2), mask versioning (≤30 % hard cap), approval identity (`user|leader`), overhead budget ≤15 %; seven `data/*.json` contracts; census pin packs; the `video-artifact` live-views root seed; commissioned tool set; leader wiring (`team_members` = 21). Definition files load at boot — dispatch requires the morning activation go.
- **Guidelines system, initial set** (`docs/guidelines/`): README + template + memoir-reflection / live-views-passcode / notify-user-bounds guidelines.
- **Merge-time census reconciliation** (video merge `821b1342d`): the 5 conflicted pin packs re-derived from the merged tree (manifest 217 rows; duty walk 53/55; anomaly grants 53/55; POK grants 54/55; snapshot targets 9) — resolution verified 673/673 on the merged tree, and a latent pre-existing RED at latest (sonic `snapshot_enabled` never pinned) surfaced and pinned to reality, not papered over.

## [0.30.2] — 2026-11-13

### Changed — sonic-team roster & support-parity amendment (user ruling 2026-11-13; `feature/sonic-team-v0302`, base `c1d81593e`; content-only, zero migrations)

- **Roster — giter returns as escape hatch (R16/R20).** `sonic-leader` `team_members` gains `giter` and `devops`; `sonic-developer` gains `giter` (the user: *"gitter shouldn't removed, they know about workflow, worktree"* — the developer already owns the house worktree/merge machinery per `[sonic-merge-strategy-v1]`). The internal commit choreography is UNCHANGED (sonic-coder commits its module branch, sonic-developer merges `--no-ff` in dependency order); giter is dispatched only for gnarly git/worktree rescue, devops is "rarely invoked by design — the infra/deploy escape hatch"; release-lane git stays outside the sonic loop.
- **Image support-parity (R18).** The read trio `{explain_image, image_get, image_list}` granted to sonic-leader / sonic-developer / sonic-coder / sonic-reviewer via `allow "image"` + `deny "image_save"` (the established critic pattern); `image-reader` joins each grantee's effective spawn set (category implication, pinned in the pack's EXPECTED_EFFECTIVE). `compare_images`/`design` NOT granted (design-category holders remain designer + critic only); `generate_image`/`image_save` omitted — read/view only. sonic-coder gains its first `deny` key. sonic-tester UNTOUCHED.
- **Omissions recorded (R19).** `generate_chart`/`charter`, `generate_image`, `image_save`, `sketcher`/`critic`, `wanderer` omitted; sonic-coder's other steady-coder gaps (snapshot/instance/service/midflight) not directed by the ruling — no change.
- **Pins in lockstep.** `test/packs/sonic_agent_defs_checks.py` FROZEN_TEAMS/FROZEN_TOOLS/EXPECTED_EFFECTIVE updated for the four touched agents; 13 new counter-mutation legs (54 total, ALL RED — incl. the leader-add-design guard that REDs if the design category ever reaches a sonic agent); real-resolver negatives updated (giter now team-legal for leader + developer). Prompt baseline regenerated: 201-row baseline set unchanged — 6 sonic artifact shas re-hashed. Agent meta versions bumped (leader 1.1.1, developer 1.0.1, coder 1.1.1, reviewer 1.1.1).
- **Zero schema delta; no Ari edits** — seal + terminology pins untouched; sibling duty/grant/pok/aegis pin counts unchanged (51/49, 49/51, 50/51, 201).

## [0.29.21] — 2026-11-12

### Added — RAM-based auto-termination for agent-spawned shell processes (`feature/ram-auto-termination`; plan `.agents/shared/planning/ram-auto-termination/`; runbook `docs/runbooks/ram-guard-and-unit-bounds.md`)

- **A per-command RAM ceiling, enforced on BOTH execution lanes.** The `bash` tool and the `proc` tool each consult a shared guard (`daemon/services/ram_guard/`, new) that samples the process TREE's summed RSS, confirms a breach against summed PSS, then terminates the whole group (TERM → bounded grace → KILL) and returns a typed envelope instead of an opaque failure. The kill decision is always made on the shared-page (PSS) total, so a fork-heavy tree whose RSS over-counts shared pages is **not** killed; the RSS threshold is re-armed above the ceiling when over-counting is detected.
- **The default ceiling is DYNAMIC (USER RULING #2).** Unset `RAM_GUARD_CEILING_MIB` resolves once at guard start to `max(64 MiB, 70 % of the detected effective total RAM)` — floored, never upper-clamped, with a 3072 MiB fallback plus one WARN when the host total cannot be detected. An EXPLICIT value is validated `[64, 65536]` MiB; an out-of-range explicit value **aborts boot** while the guard is ON (never silently clamped). The general feasibility bound and the three operator levers (no-cap / lower-the-knob / resize) are stated in the runbook.
- **Four INT-only knobs, one master switch.** `config.ram_guard` (`RAM_GUARD_*`): `ceiling_mib`, `poll_interval_ms` (200), `grace_ms` (250), `pss_confirm_deadline_ms` (250); every other tunable (depth/node caps, the re-arm pair, `PENDING_MAX`, the detector constants) is a module constant, pinned as such. `ENSEMBLE_RAM_GUARD` follows the reaper semantics verbatim — absent or empty ⇒ **ON** (the default), `0`/`false`/`no`/`off` ⇒ OFF, explicit anything else ⇒ ON — and OFF is a **complete no-op**: no thread, no tool registration, no measurement, zero DB queries, no `/proc` reads, and no guard object constructed at all (so not even the boot-time ceiling snapshot runs). OFF also **beats** knob validation: an out-of-range ceiling boots fine with the guard inert.
- **Two threads, one composition root, no loop blocking.** `app.state.ram_guard` (booted by `_boot_ram_guard`, shutdown on a detached bounded join) owns the tick thread and the execution-lane thread; boot failure degrades the subsystem to disabled without crashing the lifespan. A kill emits exactly ONE durable `EventKind.RAM_LIMIT_EXCEEDED` (`code="ram_limit_exceeded"`) per `WATCHING→KILLED` transition — best-effort and non-blocking, with a dropped-event counter so a saturated bus can never stall or raise into the lane; refusals emit no event.
- **Agent-visible surfaces.** The bash envelope carries 25 keys in a fixed order (`ok:false`, `code:"ram_limit_exceeded"`, `surface`, `reason`, `limit_bytes`, `rearm_threshold_bytes`, `observed_peak_bytes`, `peak_is_lower_bound`, `metric`/`trigger_metric`, the confirmed PSS value, pid/pgid, tree-completeness counts, grace/timing) plus a message naming the resolved limit; the proc surface gains `ram_breach:` and `ram_killed: true` lines while keeping its existing shape and its exactly-three tasks. `GET /api/resources/ram-guard` exposes an 11-field heartbeat; `/control-capabilities` is untouched.
- **Zero schema delta.** No table, no column, no migration — the migration head is unchanged and `daemon/migrations/` shows an empty diff against v0.29.20. Rollback is **fix-loss-only**: remove the lifespan block and the lane seams; no data residue.
- **Tests** — 402 dedicated ram-guard nodes green across seven registered packs (substrate 96, runtime 113, config+router 58, real bash lane 74, real proc lane 55, fairness 6 with an in-file counter-mutation), the 19-leg mutation matrix **19/19 discriminating** (each leg RED at `rc=1`, every source restore sha256-identical), and a dual-side whole-tree leg with **deterministic net-new reds = 0** (cand 469F vs base 487F; the 8 candidate-only in-sweep ids are load flakes, 3/3 green isolated, registered in `QUARANTINE.md`).

## [0.29.20] — 2026-11-12

### Added — prompt-assent Phase 1.5: designated channels, pinned-approver model (`feature/assent-designated-channels`; design `.agents/shared/planning/prompt-assent-channels/`; the user's doctrine carried verbatim: *"we consider channel is private/dm for now"*)

- **The designated-channel capability.** The operator may pin ONE approver to a guild channel via `ENSEMBLE_PROMPT_ASSENT_DESIGNATED_CHANNELS` (a JSON object `{"<channel_id>": "<approver_user_id>"}`); a turn in that channel BY that human is private-EQUIVALENT to a 1:1 DM — it may mint, and it may approve a token minted in that same channel. The parse is strict and all-or-nothing (ids match `^[1-9][0-9]{0,31}$` as JSON strings, never coerced; duplicate keys refused; ≤ 64 entries; one bad entry invalidates the WHOLE map ⇒ `designation-config-invalid`, never a silent repair); designation is exact channel-id match (threads are NOT designated); the map is read at call time from the process environment (an `.env` edit needs a daemon restart) and the DM path NEVER reads it (INVARIANT-DM: resolver-raise pin + source-shape pin + map-unset equivalence). One classification owner (`mint_context.designation_outcome`, side-neutral legs per D-18) serves both the mint gate and the approve-side predicate — the two can never disagree. The map is NOT a credential and `ens_env_read` does NOT redact it (D-16, recorded as deliberate): the authorization is daemon-side author-id equality against the message author, and even a malicious map cannot mint without a genuine user turn by the pinned human in the designated channel.
- **Two new refusal codes — the taxonomy is 29 (27 + 2, test-pinned)**: `approver-not-pinned` ("you are not the pinned approver of this room" — the re-designation-window and stranger-in-the-room refusals; outside the mismatch class, NEVER burns) and `designation-config-invalid` (the operator's map is malformed or carries an invalid entry — a configuration fault naming every offending key by key-never-value; NEVER burns). The withdrawn-designation refusal stays `token-channel-mismatch` (leg 4f) — mismatch-class, BURNS the durable counter (the KEEP-BURN ruling, D-17: five such attempts revoke the live token). Delivery of a mint in a designated room is the **accept-and-record posture (D-14, LEADER RULING 1)**: the token + the canonical render post into the room exactly as in a DM — an explicit, overridable default flagged for the user at arming time (`dm-deliver` and `redact-render` are the named, unbuilt alternatives); the mint's INFO line and the decision's audit payload carry the 12-hex `map_digest` (content-free provenance; no schema change).
- **Schema UNCHANGED**: no table, no column, no migration — the migration head stays `20261110_221500_create_prompt_assent_tokens.sql` at **128 files**; the lane is pure code + env surface (`daemon/tools/prompt_assent.py`, `daemon/repositories/prompt_assent/{designation,mint_context}.py`, `daemon/services/prompt_version_service.py`). The surface ships INERT: default-OFF, no map configured, no arming by the lane — arming is the user's act, after the K-3 live designated-channel probe (a two-phase, six-leg procedure with three armed states and an explicit disarm-or-ratify step; the lane must not be RELIED UPON until the six outcomes are recorded). Operator surface: `docs/runbooks/prompt-assent.md` (the probe, the map contract, the KEEP-BURN warning, the v0.29.18 DM-only-fallback recovery via re-stage from `df4a92732`).
- **Tests** — the proof surface: the 32-cell refusal matrix (`tests/unit/test_prompt_assent_designated_channel.py` + `test_prompt_assent_designation_parser.py` + the extended registration census), counter-mutation-proven pins incl. the resolver-raises INVARIANT-DM leg and the ordering tripwire; net-new reds 0.

## [0.29.19] — 2026-11-12

### Fixed — bind-race: the daemon pre-binds its listener with a bounded EADDRINUSE retry instead of crash-exiting into a restart loop (`feature/bind-race-fix`; 5 commits on base `efa8aaae2`; merge `b83aa2ed315ef55937a4ce7e70673c3ed069556d`)

- **The restart loop's root cause is closed at the bind site.** `daemon/__main__.py` now pre-binds the listener socket via `bind_socket_with_retry` (`daemon/services/bind_retry.py`, new) and hands the bound socket to uvicorn, so a transient `EADDRINUSE` is waited out instead of surfacing as uvicorn's `sys.exit(1)` — the crash exit that drove the 2026-11-11 63-cycle restart loop. Binding happens **before** the lifespan startup, so a daemon that cannot get the port performs **zero** startup steps (no migrations, no MCP warmup, no pool setup) and **zero** teardown steps; the old shape paid both on every failed cycle.
- **The retry budget is BOUNDED and coupled to the launcher's burst abort.** `daemon.config.daemon.bind_retry_max_wait_seconds` (env `DAEMON_BIND_RETRY_MAX_WAIT_SECONDS`) defaults to **30.0s**, which is also the **hard ceiling**: a request above it is **CLAMPED** with a loud warning, a negative/malformed value reaching the module clamps to 0 (fail fast, the pre-fix behaviour). The ceiling exists because the launcher's burst abort is reachable only while a failed child's uptime `U` stays **≤ 58s** (6 crashes in the 600s window need `310 + 5U ≤ 600`); frozen-path `U ≈ 18.3s` + 30s budget ≈ 48.3s, so the arithmetic holds with margin. The invariant is stated at the constant in both the module and the config field.
- **`SIGINT` during the bind WAIT exits 3 (`STARTUP_FAILURE`), never 0.** A bare return there would classify as a clean stop — the launcher would log "exit 0, not looping" and **never restart a daemon that had been interrupted mid-bind**. The exit-3 tail is pinned by test.
- **Tests** — `tests/test_bind_retry.py` (26 tests) + `tests/test_main_entry.py` expansion + the in-tree **mutation matrix** (`tests/bind_retry_mutation_matrix.md`, 12 mutants), plus `tests/unit/test_llm_streaming_wire_verify.py` alignment. Focused trio: 72 passed / 0 failed at the tip.
- **Rollback = fix-loss-only.** **Zero migration delta** (`git diff --name-status v0.29.18^{commit}..HEAD -- daemon/migrations/` is empty; 128 migrations, head `20261110_221500_create_prompt_assent_tokens.sql` unchanged) — additive in-binary behaviour only; the old binary simply lacks the retry and can roll back onto the same schema.

### Note — version slot

`v0.29.19` is consumed by this release. The prompt-assent Phase 1.5 lane (`feature/assent-designated-channels`) had `v0.29.19` written into its planning set (decisions D-10, ceremony notes, architecture-recommendation §9); that slot is now consumed here, and **that lane must re-derive UP to `v0.29.20` at its bump time** — taking a lower slot after this one would be a version regression on the live install and would break the promote machinery's monotonic `previous`/rollback bookkeeping.

## [0.29.18] — 2026-11-11

### Added — prompt-assent: the conversational approval lane, "The user's Word / Assent" (`feature/prompt-assent`; design `.agents/shared/planning/prompt-assent/`, binding ruling `architecture-recommendation.md` @ `df8da01a6`)

- **The doctrine lands as one ari-only tool** (`prompt_assent`, category `prompt-assent` — PRIVILEGED entry #21, the ari-EXACTLY three-layer posture): `list` (cross-agent pending CORE rows, content-free INFO lines), `mint` (a 40-bit `CONFIRM-` token shown WITH the canonical diff it authorizes — one shared render helper, `render_sha256` = sha256 of the exact shown bytes, effective side included), and `approve`/`reject` (the relayed decision, one append-only `prompt_audit_events` row inside the same transaction as the state change). The mint is GATED (K-2): it requires a live, ≤10-min-fresh user-origin window in a **1:1 DM** (group-DM discrimination + absent-discriminator fail-closed, K-3) and the approve binds BOTH the channel AND the daemon-derived human (`mint_user_id` equality, K-8). Tokens are hash-only, 60-min TTL, single-use, refusals-never-burn, re-mint-supersedes; per-token durable attempt counter + lockout at 5, counters in their OWN transaction (the D-4 blocking rule).
- **THE OPERATOR KNOB — default OFF, fail-closed (D-2, user-owned arming).** `ENSEMBLE_PROMPT_ASSENT_ENABLED` (config class `PromptAssentConfig`, prefix `ENSEMBLE_PROMPT_ASSENT_`, ENV-ONLY — no yaml block). Unset or invalid ⇒ the lane refuses `lane-disabled` (the tool stays registered; `mint` refused too; the not-ari envelope wins over the switch). **Arming is ONE env var per environment — no code change**; the switch is read at call time (no restart needed). ONE shared default constant (`PROMPT_ASSENT_DEFAULT_ENABLED = False` in `daemon/config.py`) is consumed by BOTH the config class and the tool's call-time resolver — the prior "resolver off / class on" split is reconciled per the architect's §7-defect-6 ruling, pinned non-vacuously. The lane is **dormant out of the box** (the Decision-Module-P1 posture for a novel authority surface: "dormant by default, nothing decides anything").
- **The guessing-loop budget (K-9/D-3b)** — per-relay-instance, in-RAM, hourly: `ENSEMBLE_PROMPT_ASSENT_HOURLY_MISMATCH_BUDGET` (default 10), the 11th mismatch refuses `mismatch-budget-exceeded`; the durable leg is the PG per-token `attempts` + lockout. Multi-daemon non-sharing is the one ledgered residual (by design).
- **The runbook** (`docs/runbooks/prompt-assent.md`) — arming/disarming, the gate, TTL/freshness, the refusal table, the "nothing happened" troubleshooting path, the K-3 live group-DM confirmation procedure, and the FIVE mandated disclosures: `self-approval-attempt` is **not the gate**; the memoir persona surface is a **recorded gap**; factor 1 is the **relay's self-assertion**; the pending list is **cross-agent** (no agent filter); **refusals write no ledger row**.
- **Rollback = fix-loss-only**: one new table (`prompt_assent_tokens`, 128th `*.sql` + the `create_all` seam), **zero** `_ensure_postgres_columns` entries (the boot-abort surface untouched), in-binary registration (an old binary simply lacks the lane).
- **Tests** — the FULL matrix as a first-class pack (`test/packs/prompt_assent_matrix_test.sh`, 249 nodes: the mandatory six + the six named counter-mutations + the seven amendment-pass cells + the counter-separate-transaction regression cell + the Phase-4 kill-switch cells, each individually addressable); FE byte-identity pinned; net-new failed-list empty against the TRUE base `0efdf106f`.

## [0.29.17] — 2026-11-11

### Fixed — skill-system-revival Phase 3: the production skill-capture binding is now production-owned and regression-tested (`feature/skill-capture-prod-wiring`; dc306b9d7, ce8334815; gate evidence 2134e1a83)

- **The capture lane's dispatcher is now bound by the production boot, not by a test-side injection.** The skills-router wiring block was extracted out of `lifespan` into `_wire_skills_router_services` (`daemon/api.py`) — a pure move — and ONE production binding line was added: `SkillMetricsService.set_job_dispatcher(manager._skill_job_dispatcher)`, binding the CAPTURE lane's own handle (distinct from the ROUTER's REST-facing `set_skill_job_dispatcher`); `lifespan` now calls the extracted function, so the binding is pinned to the production boot seam rather than left to an incidental call path.
- **The real hole — no regression test over the production binding — is closed.** `tests/unit/test_skill_capture_production_wiring.py` drives the REAL production seam (not a re-implemented copy), so deleting the api-seam binding now turns the suite red; the capture-lane log line additionally reports `capture_dispatcher=`, making the live binding observable.
- **Phase-2 runbook corrections and citation repairs.** The runbook's §8.1 A3 gate is repointed onto the candidate band (`feedback_applied IS NULL`) with the blocker band demoted to monitor-only, plus the 900s pack timeout, the live port 9797, and the C10 lane scope; stale seam-line citations are repaired across the plan, the runbook, and the api-seam docstring anchors (the manager-side binding is labelled as the idempotent fallback for boot paths that never run the api `lifespan`).

## [0.29.16] — 2026-11-10

### Changed — ⚠ CALLER-VISIBLE: compare_images input-resolution vocabulary renamed `workdir_*` → `path_*` (image-tools unconfined local-path read; 32bd02a70, merge 85bd6a37b)

- **Consumers that string-match `compare_images` structured envelopes MUST update before upgrading.** In the `input-not-found` failure envelope (`daemon/tools/compare_tools.py`, resolver renamed `_resolve_workdir_input` → `_resolve_path_input`), the `reason` values are renamed: `workdir_invalid` → `path_invalid`, `workdir_unreadable` → `path_unreadable`, `workdir_unknown` → `path_unknown`; and on successful path resolution the `source` field changes `"workdir"` → `"path"`. The old names no longer occur in the tool's output. The rename rides the semantic change below (local paths are no longer workdir-scoped), so the vocabulary now names the actual behavior. Substrate-id resolution (32-hex ids, bridge 404 reasons) is unchanged — that route emits no `source` field at all; the only `source` the tool ever emits is `"path"` on successful local-path resolution (compare_tools.py:872).

### Added — image-tools unconfined local-path read, operator policy (32bd02a70; tidier pass c310fe492; tester sign-off 46570ce33; merge 85bd6a37b)

- **`explain_image` / `compare_images` now accept ANY readable local filesystem path** — no directory confinement (previously main_directory ∪ related_directories only). Absolute paths read as-is; relative paths anchor at the calling project's main directory (an anchor, NOT a boundary — a resolved target outside the anchor is read normally), with a documented fallback to the process cwd when the project lookup fails (debug-logged; compare_tools.py:826-838); symlinks to readable files are followed. The security floor is unchanged vs be8ee6295: URL loads keep the SSRF guard (private/loopback reject, manual redirect walk, 10 MB cap, MIME validation), and local reads keep the 10 MB cap, magic-byte/extension MIME validation, and non-regular-file rejection. Every failure is honest — missing file, unreadable, oversize, non-image bytes — never a scope refusal.
- **Internal seam renames (not wire-visible):** `_load_image_from_path(path, workdir=scope_roots)` → `_load_image_from_path(path, base_dir=...)` (`_load_image_as_data_uri(image)` gains the same anchor-only `base_dir` param), where `base_dir` anchors relative paths only; compare facade `_resolve_workdir_input` → `_resolve_path_input` and `_get_project_scope_roots()` → `_get_project_base_dir()`; the workdir scope helpers themselves (`_resolve_scope_roots`, `_is_within_scope`) were deleted outright (see the caller-visible callout above).
- **Prompt artifacts updated to match the policy:** `agents/image-reader/rule.md` + `soul.md`, tools_notes for designer/developer/leader/worker, `agents/.prompt-artifacts.sha256` re-pinned; tidier fix-pass-1 c310fe492 (single live dispatch, honest NUL envelope, pin hardening); tester verification `.agents/tester/RESULTS/2026-11-10-image-unconfined-local-read-verification.md` (46570ce33 — SHIP).

## [0.29.11] — 2026-11-10

### Fixed — POK active-entry admission cap raised 64 → 256 (`feature/pok-cap-256`)

- POK active-entry admission cap 64 → 256 (user directive 2026-11-10) — the per-project cap on active operating-knowledge entries (`POK_ACTIVE_CAP_PER_PROJECT`, `daemon/services/pok_service.py`), enforced in Python only (no SQL CHECK/trigger/migration encodes the count, so no schema migration was added). Admission remains refuse-never-evict at the new cap. The 64-cap had blocked all agent writes to the store.

## [0.29.10] — 2026-11-10

### Added — macOS deployment topology: canonical deployment guide + launcher supervisor-env PATH/STATE_FILE leg + Makefile live-install guard (`feature/macos-deployment-topology`; design `.agents/shared/planning/macos-deployment-topology/`)

- **docs/deployment.md (1048L)** — opens with a one-page quick start (fresh macOS box → launchd-supervised, health-checked daemon; adversarial 13-step fresh-box walk verified, no failing step), then the dev/demo/live topology across Mac + VM, upgrade/rollback, the Linux/VM systemd runbook (labelled operator runbook, NOT a fresh-box procedure), and the staged hardening plan (Stage 1 relocation + Stage 2). README/setup/development/usage re-pointed: guard-era caller forms (INSTALL_DIR always required; live-set targets additionally need `ENSEMBLE_INSTALL_LIVE=1`), full-URL health checks (`http://127.0.0.1:9797/livez` + `/readyz`), `.env.prod` + DB provisioning, UI URL named (127.0.0.1:9797, loopback-only), absolute `/usr/libexec/PlistBuddy` + missing-tool sentinels, no-tilde/no-spaces INSTALL_DIR discipline.
- **Launcher supervisor-env PATH strategy** — probe→synthesize PATH (VM no-op byte-proven; boot log carries `source=`/`delta=`/`resolved_path=` for the VM drill); `ENSEMBLE_LAUNCHER_PATH` override exported verbatim; `ENSEMBLE_LAUNCHER_STATE_FILE` override (.env→inherited→default precedence, default byte-identical); `_env_strip_value` shared byte-identical in launcher+watchdog (trailing-ws trim, unquoted-# cut, quote layer; `.env` PATH key refused with loud WARN); nvm alias codenames resolved bounded 3-hop; defer-counter follows the state dir.
- **Makefile live-install guard, final refinements** — arm 3b — the F6 absolute-path arm (one implementation, two labels): non-absolute INSTALL_DIR refuses; `$$HOME` help fix; D1 every `$(INSTALL_DIR)` recipe sink quoted; D2 dead-refuse removal; D3 comment; 122-node guard suite. (Base guard + F-01..F-05 refusal-path closure landed earlier in the v0.29.9 window.)
- **Wedge note — MITIGATION, not a cure:** the launcher journal-sweep O(n) rewrite removes the measured O(n²) per-boot blowup; pathological journal growth remains possible — watchdog + journal sweep stay the standing defenses.
- **Planning ground truth lands in-repo** — architecture-recommendation, g5 Stage-1 relocation, stage-2 hardening, rehearsals a–d transcripts (launchd demo, relocation, staged flip, /usr/local-shape), datacenter-scripts README patch draft, v0.29.10 operator deploy checklist.
- **Tests:** launcher 371/0/1, watchdog 90/0, guard 121/1 (sudo-skip expected); tester full sign-off + delta re-verification under `.agents/tester/RESULTS/2026-11-10-wi-52666630-*.md`.

## [0.29.9] — 2026-11-10

### Added — Decision Module P1, SHADOW-ONLY (user-ratified 2026-11-09): the proxy-decisions thin client, seam registry, shadow overlay, kill channel (`feature/decision-module-p1`; design `.agents/shared/planning/decision-module/`)

- **The overlay NEVER decides — observes + logs only.** P1 ships DORMANT by default: per-seam default OFF, apply is SUPERSET-ONLY (a consult may add context it may never remove), and only seam S1 (snapshot-search consult) is registered — **S2/S3/S4 stay UNREGISTERED**; arming is gated on the disclosed A-list (see the staged verification artifact). The S1 consult is DETACHED (council round 3): a bounded background task inside the overlay, strong-referenced, never-apply, so `search()` returns byte-identical results whether the overlay is armed or not.
- **Thin client over the proxy's `/v1/decisions` shape** (`daemon/decision/`) — the client emits the OpenAI-decisions shape and the proxy canonicalizes R3/R4 (the client never emits criteria); connect-phase faults reach no socket; the switch cache invalidates narrowly (spy-pinned) and honours the global-master poison.
- **Kill channel is a daemon-settings surface, NOT an agent tunable** — `settings:write`, DB-backed (`app_settings` managed-key rows — data rows, not schema); unreadable kill tier fails CLOSED; boot seed never overwrites a verified tier; the store tier beats a shouting env.
- **Cost ceiling: USD 50/mo GLOBAL → auto-trip to shadow-off + operator notify.** The token meter reads all three usage shapes (`total_tokens` / `prompt+completion` / `input+output`) so the ceiling binds on every provider shape; trip effects write both per-seam keys + the global master and suppress subsequent consults pre-socket.
- **Content-free logging (v1) + TYPE-only exception surfaces** — logs carry ids/hashes/scores only; every exception render goes through one shared helper emitting `type(exc).__name__` (round-2 full-leak class closed with mutant-proven pins: 0 needle hits at HEAD vs 8 on the exact leak mutant; package-wide walker 0 offenders vs 11 on the round-2 tree).
- **Defensive config install** — absent/unreadable/invalid decision configs construct NO `SeamRegistry` at all (spy-proven); the canonical lowercase config contract carries a nested seams tier and the sanctioned `set_override` write path; per-key raw-yaml leaf accessor is fail-soft.
- **`decision_overlay` metrics family** registered through the wiring registrar and admitted into the metrics census (L3); in-binary registration — the family simply does not exist on an old binary (inert on rollback).
- **Rollback = FIX-LOSS, not incompatibility** — the lane authors ZERO `.sql` (migration census delta vs live is EMPTY; `rollback_safe=true source=explicit` under delta-empty-legitimate); managed-key registrations and the metrics family are both inert under an old binary.
- **Tests + evidence** — `tests/unit/decision/` (16 files, 221 nodes) in the registered pack `decision_module_p1_unit_test` (serial, per-variable credential scrub, fence self-test + vacuous-verdict guard); council-blocker pins D1–D4; council rounds 3–5 pins; the re-derivable mutation matrix with self-verifying pins. Tester verdict: **GO-WITH-DISCLOSED-LIMITATIONS @ `c7fdee903`** (functional gate + re-gate + re-gate2 evidence riders under `.agents/tester/RESULTS/2026-11-09-decision-module-p1-*.md`).

### Fixed — critical-notes ids are resolved by representation (cap 50 → 200) (`feature/critical-notes-cap-fix`)

> **Scope + forensic note (2026-10-31 review round):** *this fix is about the CLASS, not any live row: rows whose STORED id is a pure representation variant (whitespace / zero-width / unicode dash / case / hyphenless 32-hex) become removable, pinnable, updatable and supersedable again. It does NOT repair the incident that motivated the investigation — that incident was forensically resolved (byte-verified, read-only) as caller-side id mis-transcription on an already-deleted canonical row; no store defect existed. Structurally malformed ids (wrong hex count) are NOT auto-resolved — the not-found error names the stored form (`repr()`-escaped) for an exact-bytes retry.*

- **Critical-notes ids resolve by pure representation variants, not byte-exact** (`daemon/repositories/project/critical_note_ids.py`, `daemon/repositories/project/repository.py`, `daemon/tools/critical_notes.py`) — stored ids are matched exact → normalized (whitespace / zero-width / unicode dash / case / hyphenless 32-hex) → STRICT 32-hex fingerprint (both sides must reduce to exactly 32 hex chars after stripping only whitespace + separators, so junk-prefixed ids match nothing), so a row whose stored id is a representation variant can be removed, pinned, updated and superseded again. Resolution is TRI-STATE: exactly-one match resolves; ≥2 matches sharing the representation refuse as AMBIGUOUS (nothing changes — even when one row byte-matches exactly, a case-variant twin can never let a remove silently pick one of two); zero matches (including a whitespace-only request, which can never address a stored blank id) are not-found. Ambiguous refusals log `[CriticalNotes:Degraded] stage=id_resolve reason=ambiguous`; resolution NEVER rewrites a stored id; and not-found remove/pin/supersede/add(entry_id=…) errors name `repr()`-escaped near-match ids as diagnostics only (never auto-applied; ambiguous refusals carry NO near-match hint; no fuzzy/edit-distance matching ever writes or merges). **Structurally malformed ids (wrong hex count, e.g. 8-4-4-5-12) are NOT auto-resolved** — the not-found error names their `repr()`-escaped stored form for an exact-bytes retry.
- **Total entry cap raised 50 → 200** (`daemon/tools/critical_notes.py`, `docs/usage.md`) — the pinned core cap stays 8; reject-don't-evict and eviction-candidate naming are unchanged.
- **Render-all injection is now char-bounded (cap-raise consequence)** (`daemon/services/context_messages.py`, `daemon/services/critical_notes_selection_orchestrator.py`, `daemon/config.py`) — the 12k `critical_notes.section_char_cap` previously covered only the TIERED (pinned) path; a zero-pin project rendered ALL active notes unbounded, which at 200 entries would roughly quadruple the injected block. The renderer now applies the SAME section cap to the render-all shape, dropping whole rows and closing with the existing canonical line `- …(N additional notes not shown — use project_cn_list for the full view)` (the cap can never cut that trailing line; the tiered path is never re-capped, so the `__hint_drop_count` sentinel row survives). Small sets render in full.
- **Behavior change — variant supersede pointers are now matched** — `project_cn_remove(cascade=false)` can now REFUSE where it previously succeeded on an exact id whose `superseded_by_id` pointer was stored as a format variant; that refusal is the documented cascade contract (remove-without-orphaning) working, resolved by `cascade=true` or by re-pointing the lineage first.

### Added — the checkpoint quick-wins batch: the checkpoint-read metrics endpoint plus the read-cost repairs (`feature/checkpoint-quick-wins`, from §quick-wins + §9 of the locked checkpoint read-path fixes plan)

- **`GET /api/metrics` — the checkpoint-read metrics endpoint (Prometheus text format)** — counters and histograms for checkpoint reads (the read walk + the per-op counters), so read cost is observable without a py-spy attach. **Fail-closed by design:** the endpoint REQUIRES auth-ON with the `maintenance:read` scope; in the default auth-OFF posture it returns **503 `AUTH_NOT_CONFIGURED`** — deliberate, because the daemon listens on `0.0.0.0` with CORS-`*`, so an unauthenticated metrics surface would be a public disclosure. Scrapers must mint a **dedicated machine token with `--scopes maintenance:read`**; the bootstrap `auth:admin` token does **NOT** satisfy this scope (it 403s). Operator doc: `docs/runbooks/checkpoint-maintenance.md` (§6 metrics pointer).
- **`CHECKPOINT_PERF_LOGS=0` now gates the metric RECORDING entirely — not just the log line** — with the flag off, checkpoint-read metric recording (the walk + the counters) is disabled outright, so the endpoint's series stay empty instead of silently collecting while the log stays quiet. The flag is now the single switch for the whole read instrumentation.
- **The other shipped quick wins, one line each** — `subtree_messages` cap lowered **100 → 25** and its fetch made **concurrent**; `_has_checkpoint` now uses an **EXISTS probe** instead of full checkpoint reads (the existence check no longer pulls the payload); saver pool **`prepare_threshold=None`** + **automatic post-prune `ANALYZE`** on the maintenance pool (rationale + manual case: `docs/runbooks/checkpoint-maintenance.md` §4–§5); the checkpoint pool knob **REPAIRED** — `LIMITS_CHECKPOINT_POOL_*` now actually applies and the boot log prints the **applied** values; a **leak-signal alert** plus the **idle-in-txn wedge census**; the idle-gate skip line bumped **DEBUG → INFO** (the starvation grep is only meaningful at INFO — see the maintenance runbook §6's log-level caveat).

### Fixed — the resource-monitor round-3 micro-revision (the WS-A GO gate): the sampler's sample-time `bucket_ts` stamp, the shared PG scratch fence, the self-contained PG pack, and the honest drop-count recovery (`feature/resource-monitor-flusher-fix`, rev on `ff2e127af`)

> **CHANGELOG (round 3):** *the reviewer returned "NO-GO as-is, but a much smaller gap than round 1" with six enumerated fixes; four of them were TEXTUAL — the claims were wrong, the code was not. This revision lands the six fixes plus the release-note/register accuracy items, and it corrects four claims that were never true. The HEADLINE of the previous round — "the degraded sentinel is the DB evidence path for a dropped sample" — was only HALF delivered: the sentinel rows collided with each other on the T1 unique key and all but the first were swallowed by `ON CONFLICT DO NOTHING`, silently. That is now fixed at the producer.*

- **The sampler stamps `bucket_ts` at SAMPLE time — the raw tier no longer loses samples** (`daemon/services/resource_monitor/sampler.py`, `flusher.py`) — the flusher used to stamp `bucket_ts` at DRAIN time, at second resolution, so EVERY row drained in one flush window shared ONE `(bucket_ts, interval_s)` key and the stacked-tier insert (`ON CONFLICT (bucket_ts, interval_s) DO NOTHING` on PostgreSQL, `INSERT OR IGNORE` on SQLite) swallowed all but the first — with `flush.errors == 0` and no log line. **The raw tier silently lost ~50 % of the real samples (75 % at the 15 s floor).** This is PRE-EXISTING (proven identically at the base `9bbef71c1`, at `53547b915` and at `ff2e127af`), not branch-caused. The fix is producer-side and DDL-free: the sampler stamps the row at sample time (naive-UTC per the D9 rule — never a tz-aware bind), the flusher's `setdefault` becomes a no-op for sampler rows, and two samples at least one second apart now get distinct keys. **GRANULARITY, stated and not promised (T-2): the raw tier carries ONE ROW PER SAMPLE SECOND** — two samples inside the same second still collide and the later one is dropped by the ON CONFLICT insert. The minute/hour roll-up still groups by the boundary derived from `bucket_ts`, and the retention sweeps still use `bucket_ts` as their cutoff column. A sentinel (`interval_s = 0`) can never collide with a real row (`interval_s >= 15`).
- **The degraded sentinel's drop count is now recoverable from T1 — `MAX(missed_samples)`** (G1/T-1) — with the sampler-side stamp every sentinel of a window lands as its OWN row, and each row carries the running total **AS OF THAT DROP**: the first sentinel of a window carries `missed_samples = 1` (the count at the FIRST drop), not the window's total. **The window's TRUE drop count is `MAX(missed_samples)` over the window's rows** (the window's last row carries the running total), and the counter is cumulative and is NEVER reset, so once the platform reader recovers the next REAL row carries the same running total — the count stays recoverable from T1 alone, after the recovery.
- **The flush counters report the rows that were REALLY written** (G6, `flusher.py`) — `_tier_write` returned `len(params)`, so the idempotent insert's silently-swallowed duplicates were counted as writes (`flush.rows_written` over-reported). It now returns the statement's `rowcount` (the number of rows actually inserted).
- **The raw retention sweep covers the raw tier's EFFECTIVE interval range** (T-3, `flusher.py`, `daemon/routers/resources.py`) — the sweep was hard-coded to `interval_s = 30`, but the raw tier's discriminator is the effective sampling interval (`config.sample_seconds` — default 30, range 15..60, plus the self-throttle doublings): at a 15 s configuration the raw rows were **never swept** (unbounded growth) and the history `raw` resolution returned **no points**. The sweep is now predicate-only (NO DDL) over the raw RANGE `0 < interval_s < 60` — which excludes the minute tier (60), the hour tier (3600) and the DEGRADED SENTINEL (0, which keeps its own sweep) — and the history `raw` resolution selects the same range, so a non-default sampling interval is returned again. **Known limit, documented:** an effective interval of exactly 60 makes a raw row and the minute roll-up share the `interval_s = 60` discriminator (an inherent ambiguity of the stacked-tier schema); such rows are swept by the 14-day minute sweep instead of the 48-hour raw cutoff — never lost early. Carrying the effective interval in its own column needs a NEW COLUMN (DDL) and belongs to the metrics-collection lane.
- **The scratch-DB fence moved into the SHARED PG conftest** (G5, `tests/postgres/conftest.py`) — the fence used to live in ONE module (as a module-local `pg_engine` override), so every OTHER module of the PostgreSQL lane ran the shared fixture's `SQLModel.metadata.drop_all` against the target with NO guard at all. The fence is now a session-scoped AUTOUSE fixture (and a DEPENDENCY of the shared `pg_engine`) — it runs before the engine exists, i.e. before any SQL and before the `drop_all`, for EVERY module of the lane. The rules: (1) `ensemble_prod` / `ensemble_dev` / `ensemble_prod_test` are refused unconditionally; (2) the target must be an EXACT member of the allowlist (never a substring/prefix heuristic) — `{"ensemble_test", "ensemble_dev_test_only", "ensemble_test_only", "ensemble_test_only_rmflusher", "ensemble_rl_p1", "ensemble_test_stage2", "ensemble_test_stage3"}`, plus the exact names a pack declares through `PG_TEST_ALLOWED_DBS` (a pack whose throwaway name is generated); (3) **OWNERSHIP is a REJECTION-side signal only, never an acceptance rule** — a scratch database co-owned with a live database is refused (acceptance by ownership is forbidden: the `ensemble` role owns `ensemble_prod` / `ensemble_dev` in this deployment, so an ownership-based acceptance rule would admit production). The differential proofs (each live name refused; a production-owned scratch refused; the sanctioned names accepted) live in `tests/test_resource_monitor_pg_fence.py` and need no database.
- **The PG pack is SELF-CONTAINED** (G4, `test/packs/resource_monitor_flusher_bind_pg_test.sh`) — the pack required a scratch database to pre-exist ("create it first"), so it failed on a clean host. It now CREATES its own throwaway database (`ensemble_test_only_rmflusher`) with its own dedicated LOGIN role, and DROPS both in the EXIT trap (no residue). The dedicated role owns nothing else — which is what satisfies the fence's ownership rejection. An AMBIENT `PG_TEST_DB` is never used as the target, the script asserts its own target's allowlist membership IN THE SCRIPT (m11), and the `psql` / `createdb` / `dropdb` binaries are checked up front (m11).
- **The unit leg is a REGISTERED script** (T-4, `test/packs/resource_monitor_flusher_unit_test.sh`) — the unit corpus had no script of its own (it was run ad-hoc, with no `RESULT:` label, a single timeout layer and no collected-count guard). It is now a registered pack with the repo's trap-emitted `RESULT:` convention, an explicit collected-count guard (green-at-zero is a failure) and a `PACKS.md` row; the four stale registered rows were re-run and refreshed.
- **`/api/resources/live` is NOT a liveness probe** (T-5, `daemon/routers/resources.py`) — disclosed, the behaviour is NOT changed: the `daemon` block is built from the sampler's RING, and the flusher DRAINS that ring on every flush window — so in the window between a flush and the next sampler tick the block is ALL-NULL (`pid` / `cpu_pct` / `rss_mb` / `threads` / `fds`), and on a host whose platform reader never produces a sample it stays NULL. The endpoint reports the RESOURCE sample, not the process's liveness: use the daemon's own `/livez` / `/readyz` for liveness. Nothing in this branch presents `/live` as a liveness probe.
- **Smaller fixes** — the sentinel's `ring.append` and the degradation-warning flag now run INSIDE the sampler's lock (m6: the lock is documented as the "counters + ring write" guard and the clean-tick path already appended under it); the bound-column AUDIT now compares the flusher's derived column set against a HARD-CODED expected SET, so a REMOVED column fails the audit too (m8: removing `pss_kb` left the previous audit green).

### Fixed — the resource-monitor honesty pass (review round WS-A): the degraded-sentinel evidence path, the Darwin `anon_kb` provenance, the diagnosable degradation warning, and the releasable self-throttle latch (`feature/resource-monitor-flusher-fix`, base `53547b915`)

> **CHANGELOG (honesty):** *the previous entry made two claims that were not true, and this entry corrects both. (1) It claimed the honest drop count "lands in T1" — it did NOT: the failed-read path returned BEFORE the ring append, so NO T1 row was written on a failed tick and the count reached the database only as a running total on the NEXT SUCCESSFUL tick. On a permanently dark host the database carried NO evidence of the drops while the release note said it did. (2) It stated the fallback's cost as a settled millisecond figure ("median 7.8 ms / p95 11.8 ms") that did NOT reproduce — the tester measured a median of 23.82 ms on macOS, i.e. **~0.079 % of the 30 s sampling interval**, with the self-cost budget met more than 12x over. The cost is now stated as a RATIO everywhere it appears. The fix DESIGN is unchanged and the live symptom closure is NOT regressed (T1 0→19 rows, T2 0→8, `flush.bytes` 0→4196, `flush.errors` 0; E2E 5/5).*

- **Degraded sentinel T1 row — the DB evidence path for a dropped sample** (`daemon/services/resource_monitor/sampler.py`, `flusher.py`) — a tick whose platform read produced no snapshot now writes a DEGRADED SENTINEL row into the raw ring: `interval_s = 0` (the marker — a real bucket row always carries the effective sampling interval, `>= 1`), EVERY daemon metric NULL (no number is invented), and `missed_samples` carrying the running drop total **AS OF THE DROP THAT PRODUCED THE ROW** (see the round-3 correction below — the window's TRUE drop count is `MAX(missed_samples)` over the window's rows, NOT the count on the first row). The flusher carries it into T1 like any other row, so a permanently dark host now leaves DB evidence of the drops. The sentinel is **excluded from every sample tier**: it is filtered out of the minute/hour roll-up (`rollup_to_minute` receives only the sample rows), it never reaches the `/api/resources/history` points (that reader selects ONE tier per resolution — `interval_s = :interval_s` with the value from `_interval_for_resolution` (`daemon/routers/resources.py` → 60 for `minute`, 3600 for `hour`; the `raw` resolution selects the raw-tier interval RANGE `0 < interval_s < 60`) — the sentinel's `0` is in none of them), it never reaches the anomaly minute replay (that reader selects `interval_s = 60`), and it has its OWN retention sweep (a sixth DELETE, `interval_s = 0`, at the raw cutoff) so a long dark streak cannot grow the table without bound. **No schema change** — the T1 schema is owned by `SQLModel.metadata.create_all` + `InstanceManager._ensure_postgres_columns` (the `.sql` migration runner is a NO-OP on PostgreSQL), so a new column would have put a DDL blast radius on exactly the tier that was just repaired; the tier discriminator every reader already filters on carries the marker instead. **The live counters stay RAM-ONLY** (`missed_samples` / `ticks_skipped` live on the sampler and are visible at `/api/resources/self-cost` → `samples` / `ticks_skipped`); the sentinel row is the DB evidence path.
- **Darwin `anon_kb` provenance — disclosed, not hidden** (`daemon/services/resource_anomaly.py`, `flusher.py`) — on Darwin the daemon's `anon_kb` is sourced from the FULL RESIDENT SET, because the macOS anonymous pool is not directly measurable; on Linux it is sourced from `VmData`. The measured divergence on the live daemon was `ps rss` 781472 KB vs `footprint` 1063 MB. **On Darwin `anon_kb` is sourced from RSS — the macOS anonymous pool is not directly measurable, so `coverage_pct` is a LOWER BOUND and `unattributed_kb` is systematically HIGH.** The reviewer's adjudication was disclose + provenance (NOT blanking the field to `None`), so the field stays and the trade-off is disclosed here. The SERIES BINDING is fixed: the daemon's own anonymous pool is now observed under a DISTINCT key, `daemon.anon_kb`, and `cgroup.anon_kb` is bound to the cgroup v2 `memory.anon` column (`cg_anon_kb`) ONLY. Before this change `daemon.rss_kb` and `cgroup.anon_kb` were the SAME number under two names on Darwin; they are no longer the same series — `cgroup.anon_kb` now carries the cgroup v2 column (and simply does not exist on a host without cgroup v2). **The duplication MOVED, it was not removed: on Darwin `daemon.rss_kb` and `daemon.anon_kb` remain the SAME number** (the daemon's anonymous pool is sourced from its RSS there), so the two daemon-side series are still equal on macOS — only the cgroup side is now a genuinely different measurement. The minute tier carries `cg_anon_kb` so the boot replay can restore the series.
- **Per-child deferral — disclosed** — the per-child path (the registry children walk) stays `/proc`-bound: on macOS it yields nothing, so the per-child RSS/CPU columns (T2's `child_rss_kb` / `child_cpu_user_usec`) are 0. **The API returns `child_rss_mb = 0.0` for every instance on macOS** (the registry children walk is `/proc`-bound) **and the resources FE does not currently render the per-child columns at all** — `child_rss_mb` exists only as a TYPE declaration (`frontend/src/app/models/resources.models.ts`) plus a service spec; no component renders it and the string "no children" appears nowhere in the resources FE (the handful of tree-wide hits are in the skill-lineage tree, the work-service spec, the opendesign contract, and an unrelated test). **Nothing on screen distinguishes "no children" from "unmeasured"**: the API's `0.0` is a *value*, not an *absence*, and the FE does not surface it. **This deferral is explicit and belongs to the metrics-collection lane** — the macOS port does not attempt a per-child reader. (The NULL-vs-0 shape for those columns was left as-is: changing it is not a trivial edit on this lane.)
- **The degradation warning now names a CAUSE, and it re-arms** (`proc_readers.py`, `sampler.py`) — the old warning said only "(platform read failed)", which conflated a missing binary, a non-zero exit, a timeout and a parse failure; with a broken `PATH` the old code produced the SAME silent `None` as every other failure, i.e. the original dark-tier bug could reappear with NO operator-visible cause. `ps` is now resolved ONCE at import via `shutil.which("ps")` (with a boot WARNING when it is absent — the binary is never resolved from `PATH` per call any more) and each failure mode records a distinct reason token (`ps-binary-missing`, `ps-spawn-failed`, `ps-timeout`, `ps-nonzero-exit`, `ps-empty-output`, `ps-unparsable-output`, `proc-root-unreadable`, `darwin-fallback-failed`). The `ps` stdout is NEVER logged, and the child process is never spawned with `close_fds=False` (that would leak the daemon's DB sockets into the child). The one-shot warning flag is now RESET on a clean tick (a daemon that recovers and later degrades again MUST warn again — the old flag stayed silent for the life of the process), a RECOVERY line is logged when the platform read comes back, the consecutive-failure count is tracked, and a long streak re-warns every 50 failures.
- **The self-throttle latch is releasable** (`sampler.py`, `proc_readers.py`) — `counters.self_throttled` was set once and NEVER cleared, so a single transient hang degraded the sampling cadence for the LIFETIME of the process. It is now released once the tick-cost EMA recovers under the base budget (the doubled interval and the disabled deep scan come back too). The per-`ps` timeout is bounded at 1 s (it was 5 s, and two calls could block a tick for 10 s against a ~300 ms budget).
- **The ladder demotes on COST, never on a READ failure** — a behaviour change against the base commit (A/B-verified by the reviewer): the base walked `full → reduced → minimal` on a failed platform read and never came back; the ladder is now demoted only by an OVERRUN, so a failed read leaves the ladder untouched. The asymmetry is deliberate — a failed read carries no cost signal, and a symmetric demotion would stick the ladder at `minimal` forever (the same "latch for the lifetime of the process" class the self-throttle latch had). **The A/B attribution is TRUE and is now pinned by a test that is RED at the base commit**: the base's read → overrun → demote path had NO early return for a failed read, so a **slow** failing read (one that exceeds the tick-cost budget) DID demote the ladder at the base; the revision's guard sits BETWEEN the read and the overrun branch. The earlier "pinned by a Linux-facing ladder-semantics test" clause was FALSE — that test mocked the read with an INSTANT failure, so the tick cost was ~0 ms, the overrun branch was never reached, and the leg's LADDER assertion held at the base (the base demoted only on an overrun), but the leg as a whole is already red at 9bbef71c1 on the COUNTER contract — so the earlier "pinned by a test" clause was not wholly false; the new slow-failing-read leg is the one that reaches the overrun branch and is red at the base for the ladder reason. The pin is the new **slow-failing-read leg** (`tests/test_resource_monitor_ladder_semantics.py`), which reaches the overrun branch for real and fails at `9bbef71c1` with "a slow failed platform read must NOT demote the ladder (got 'reduced')".
- **Cost restated as a RATIO** — the fallback's cost is **under 0.1 % of the sampling interval on macOS**. The figure behind it (**a 23.82 ms median**) is an **EXTERNAL observation — the tester's own measurement on macOS in a quiet window at a 30 s interval; it is NOT an in-repo measurement and NOT a contract** (the absolute value tracks host load; the earlier "median 7.8 ms / p95 11.8 ms" figure did not reproduce either). The self-cost budget is met more than 12x over. The cost is stated as a RATIO everywhere it appears.
- **Real-PG coverage is registered and non-vacuous** (`test/packs/resource_monitor_flusher_bind_pg_test.sh`, `.agents/tester/PACKS.md`) — the PG bind-path module was previously unreachable from any pack (a default run collected 0 tests and reported a VACUOUS GREEN, because the default `addopts` exclude the `postgres` marker). It now has a registered pack script that pins `--override-ini="addopts=" -m postgres` against a sanctioned scratch database and FAILS on a collected count of 0 (green-at-zero is a failure). The database fence is the repo's HARD allowlist — EXACT-name membership, no substring/name heuristic — and it runs BEFORE the target database is touched. **As of the round-3 revision the fence lives in the SHARED `tests/postgres/conftest.py`** as a session-scoped dependency of the shared `pg_engine` (the shared fixture performs `SQLModel.metadata.drop_all` on the target, so a module-local fence left every OTHER module of the lane unguarded); the allowlist is `{"ensemble_test", "ensemble_dev_test_only", "ensemble_test_only", "ensemble_test_only_rmflusher", "ensemble_rl_p1", "ensemble_test_stage2", "ensemble_test_stage3"}` — the sanctioned throwaways the repo's own packs create — plus the exact names a pack declares through `PG_TEST_ALLOWED_DBS` (for a pack whose throwaway has a generated name). `ensemble_prod` / `ensemble_dev` / `ensemble_prod_test` are refused unconditionally, and OWNERSHIP is a REJECTION-side signal only (never an acceptance rule): a scratch database co-owned with a live database is refused.

### Fixed — the resource-cost-control observability spine's dark tier (the macOS `/proc` gap) (`feature/resource-monitor-flusher-fix`, base `9bbef71c1`)

> **CHANGELOG (observability):** *the resource monitor's flusher was never the broken link — it committed every window (`flush.batches` climbing, `flush.errors == 0`) and wrote the T3 `resource_pid_map` rows normally. The break was ONE link upstream: the daemon's deployment host is macOS, which has NO `/proc` and NO cgroup v2, so `read_proc_snapshot` returned `None` on every tick, the sampler wrote NO ring row, and the flusher's bounded buffer stayed empty — the T1 `resource_daemon_bucket` and T2 `resource_instance_sample` tables stayed at 0 rows for the life of the subsystem. The blindness compounded it: `sampler.counters.ticks` climbed (so `/api/resources/self-cost` reported a healthy `samples` count) while every sample was dropped, and `SamplerCounters.missed_samples` — documented as bumped for "any structural read failure" — was never bumped for one.*

- **Portable host fallback** (`daemon/services/resource_monitor/proc_readers.py`) — `read_daemon_snapshot` degrades to a portable self-snapshot on a host with NO `/proc`: RSS/VSZ from `ps -o rss=,vsz=`, thread count from `ps -M`, descriptor count from `/dev/fd`, CPU from `resource.getrusage(RUSAGE_SELF)`, peak RSS from `ru_maxrss`. The fallback engages ONLY when the proc root is ABSENT and the host is Darwin — an existing-but-unreadable proc root keeps the historical `None` contract (the injected-fixture tests stay hermetic) and Linux `/proc` stays authoritative. No new dependency (`psutil` remains excluded); the cost is two short `ps` forks per tick, which measures **under 0.1 % of the sampling interval on macOS** (a RATIO, not a settled millisecond measurement — the absolute value tracks host load) against a >= 150 ms self-cost budget.
- **Honest tick accounting** (`daemon/services/resource_monitor/sampler.py`) — a tick whose platform read produced no snapshot is now a SKIPPED sample (`missed_samples++`, `ticks_skipped++`, one one-shot WARNING) and is NOT counted in `counters.ticks`. The `/self-cost` `samples` field therefore counts real samples. **The `missed_samples` / `ticks_skipped` counters are RAM-ONLY** — they live on the sampler and are visible at `/api/resources/self-cost` (`samples` / `ticks_skipped`); they are NOT written to the database by the counter itself. (The DB evidence path for a dropped sample is the DEGRADED SENTINEL row added by the honesty pass below — this entry's earlier claim that the count "lands in T1" was FALSE.)
- **Regression coverage** — `tests/test_resource_monitor_platform_fallback.py` (7) pins the fallback, its two invariance guards (an existing proc root and a Linux host must NOT use it) and the counter contract; `tests/postgres/test_resource_monitor_flusher_bind_pg.py` (6) drives the REAL sampler through the REAL flusher into REAL PostgreSQL and audits EVERY column the flusher binds against the live `information_schema` type.
- **NOT the cause (verified, closed)** — the v0.25.0 `estimated INTEGER` → `BOOLEAN` defect was already fixed in code (`daemon/models/resource_monitor.py` + the runtime repair in `InstanceManager._ensure_postgres_columns`) and in the live prod schema (`estimated boolean NOT NULL DEFAULT true`); the flusher's per-tier SAVEPOINT already isolates a `42804` from the rest of the window. The window-rollback amplifier is a CLOSED defect — this entry closes the one that was still open.
- **Test-hygiene repairs in the same pack** (both PRE-EXISTING reds, proven by an A/B run at the base commit) — `tests/test_resource_monitor_storage.py` seeded the ring with a hard-coded `2026-10-18` date that the raw-tier retention sweep (48 h) expired 11 days after the pack was written; `tests/test_resource_monitor_self_cost.py` divided `ru_maxrss` by 1024 and labelled the result "MB" on BOTH platforms, which on macOS (BYTES) measured GIGABYTES and failed the 20 MB floor on a 20 KB growth.

### Added — the MCPS gateway centre-side adoption of SPEC v0.2 session termination (`feature/mcps-gateway-session-termination-v02`)

> **CHANGELOG (protocol):** *the remote-hands centre now speaks protocol `"0.2"` alongside `"0.1"` and implements the client-originated `session.terminate` receipt, the `client_terminate` capability, the version-scoped `reason` member on the centre's `session.end` params, the `MACHINE_ID_CONFLICT` duplicate-machine-id refusal, and the orderly-termination close. Every element is VERSION-SCOPED (a `"0.1"`-negotiated connection sees no new capability key, no new method, `session.end` params exactly `{"session_id": ...}`) — **with ONE deliberate exception: the `MACHINE_ID_CONFLICT` refusal is emitted UNVERSIONED, so it changes a v0.1 connection's behaviour too.** The exception is deliberate: the refusal protects the INCUMBENT (its socket and its live session) instead of evicting it, and a mixed fleet must get that protection on both sides of the version line.*

- **Negotiation (§5.2)** — `SUPPORTED_PROTOCOL_VERSIONS = ("0.2", "0.1")`; the connection RUNS the version the machine REQUESTED (never a silent downgrade); the hello result's `protocol_version` always equals the envelope's `v` (the shipped client fatals on a mismatch); the per-frame version check is CONNECTION-SCOPED; the `PROTOCOL_VERSION_UNSUPPORTED` refusal now names the accurate supported set.
- **`session.terminate` (§6.10)** — a new client-originated method: the machine asks, the centre NEVER refuses; the `session_id` is read from the ENVELOPE; `params.detail` is never parsed and `params.reason_code` is never validated (liberal acceptance — every string is accepted and audited verbatim); the socket STAYS OPEN (a late `tools/call` answer still resolves); the ack carries `{session_id, ended, reason, machine_notified}` (no `why_not_ended`) — or the three-member `{session_id, ended, machine_notified}` when the machine sent a LEDGER-ONLY reason code (`machine_unreachable` / `machine_timeout` are the centre's own release-path tokens and must never reach a response; the LEDGER still records the raw code verbatim). The not-live case is the IDEMPOTENT goal state with a MANDATORY `reason` and `machine_notified: false` (the centre delivered nothing to the machine there). The receipt frees the §8.3 slot, so the next `session.begin` is not refused `MACHINE_BUSY`.
- **`client_terminate` (§5.3)** — advertised only on a `"0.2"` connection and only when the machine advertised it too; NOT a required capability (a v0.1 machine is never refused for a name it never heard of).
- **Version-scoped `session.end` reason (§6.9.2)** — a `"0.2"` connection's forward carries `reason` (`reaped_by_center` / `superseded`); a `"0.1"` connection keeps exactly `{"session_id": ...}`.
- **Duplicate machine id (§5.6)** — a newcomer claiming a LIVE `machine_id` is refused `MACHINE_ID_CONFLICT` (the data names the refused id, the incumbent and the incumbent's state) and its socket is closed; the INCUMBENT keeps its socket AND its live session (the old silent supersede — which evicted the incumbent — is GONE). **The refusal is UNVERSIONED** — the ONE deliberate exception to the v0.1 version scoping (it protects the incumbent, so a v0.1 connection gets the same protection). A closed or dead incumbent frees the id, so the reconnect tolerance of §8.1 survives; its lingering session is released **at that moment** (not at the next sweep tick), so the newcomer's first `session.begin` is not refused `MACHINE_BUSY` for a session whose machine is gone.
- **Orderly termination (§6.10.5)** — a WebSocket close with the code `1000` and the reason `session.terminate` is a TERMINATION, not a machine death: the session's tombstone says `machine_notified: true` and the ledger records a termination. Every other close is unchanged.
- **Docs + tests** — `docs/mcps-gateway.md` §4.6 (new) + the §1.4/§4.1/§5 updates; a new `tests/unit/test_mcps_gateway_termination.py` (25) and `tests/unit/test_mcps_gateway_protocol.py` (21); the conformance kit grows the v0.2 termination rows (`tests/conformance/test_termination.py`, 8 rows) and its in-kit reference centre learns the v0.2 negotiation, the receipt and the duplicate-id refusal.

### Changed — explicit front-door (ari) exemption in the gated job tools' project gate (`feature/ari-frontdoor-job-scope`)

> **CHANGELOG (access-control):** *`_check_job_access` gains a NARROW, user-ratified (2026-10-25) front-door rung: the `FRONT_DOOR_AUTHORIZED_AGENTS` frozenset — `{"ari"}` only — lets the commissioning agent read/steer jobs in ANY project, matching the cross-project trust `job_create`/`job_continue` already carry by design. This is NOT a general per-agent allow-list; `jober` is explicitly excluded.*

- **New rung** (`daemon/tools/job_queue.py::_check_job_access`) — inserted AFTER the system-default "global-operator" rung and BEFORE the strict-match comparison: a caller whose Instance row's `agent_id` is in `FRONT_DOOR_AUTHORIZED_AGENTS` is allowed. The agent_id is read off the caller row the helper already fetches (no extra queries); every existing rung, the SYSTEM_DEFAULT tier semantics and the exact denial string are unchanged.
- **Scope — the seven gated call sites** — `job_messages` / `job_tree` / `job_progress` / `job_inject` / `job_answer` / `job_pause` / `job_resume` all enforce through the same helper, so the exemption covers exactly those seven. `job_create` and `job_continue` remain structurally ungated (cross-project creation is the feature) and `job_get` remains ungated (pinned by test); remaining job-category tools are not caller-scoped either.
- **ari-only, test-enforced** — the membership is pinned at the definition site (`FRONT_DOOR_AUTHORIZED_AGENTS == frozenset({"ari"})`) plus a jober-scoped cross-project denial case, so any future widening of the set fails tests instead of silently passing.
- **Docs** — `agents/ari/tools_note.md` (front-door vs global-operator tiers; whole-`job`-category holdings) and `agents/leader/tools_note.md` (orchestrator-lane job toolset decision: `job_pause`/`job_resume` only, still project-gated).

### Removed — the daemon-side computer-use (cu) builtin MCP server (`feature/remove-cu-builtin`)

> **CHANGELOG (removal):** *The daemon-side `computer-use` builtin MCP server is retired. Its replacement — the `mcps_client` wrapper (a macOS `.app` that runs the cu MCP server on the controlled machine) + the remote-hands gateway + the `mcp_rpc` tool category — is live and pilot-proven end-to-end (real Go client × real Python gateway over TLS) before this removal, so the redundant daemon-side builtin and its `cu_*` tool namespace go away.*

- **Builtin definition** (`daemon/mcp/builtin_servers/computer_use.py`, 296 lines) — deleted together with its registry entry (`daemon/mcp/builtin_servers/__init__.py`). The `@zavora-ai/computer-use-mcp@7.6.1` npx pin, the `core` profile, the `cu` tool-name prefix and the `cu_*` tool namespace are gone. The three surviving builtins (`webfetch` / `context7` / `plane`) and the generic S1 built-in availability gate (`preload_mcp_tools` → `is_available()`) are untouched.
- **Privileged-category set 16 → 15** (`daemon/tools/_tool_registry.py`) — the `cu` category leaves `PRIVILEGED_TOOL_CATEGORIES`; the daemon-internal authority trio (`system_upgrade` / `system-log` / `ens-db`) and every other member (including `mcp_rpc`) are unchanged. The `cu_` entry leaves `DYNAMIC_TOOL_PREFIXES` (now `{"plane_"}`) and the `cu` row leaves `CATEGORY_MODULES` (its `daemon/tools/cu_tools.py` stub is deleted). **No dynamic prefix stamps a category any more** — `plane` is deliberately not privileged.
- **Agent allow-lists** (`agents/ari/meta.json`, `agents/leader/meta.json`) — the `cu` entry is removed from `tools.allow`; `mcp_rpc` stays on both. Remote-desktop control now runs through the `mcp_rpc` tools, so no agent loses an equivalent surface.
- **D7 test-connection guard** (`daemon/routers/mcp_servers.py`) — the cu-specific `_block_test_connection_when_builtin_unavailable` helper and its single call site are removed; it detected the cu npx pin specifically and had no other consumer. The `/mcp-servers/test-connection` probe is otherwise unchanged.
- **Dead env vars** — `COMPUTER_USE_MCP_ENABLED`, `MCP_DISABLE_BUILT_IN_COMPUTER_USE`, `CU_NPX_PATH` and `COMPUTER_USE_PROFILE` are no longer read by the daemon; leaving them set is inert.
- **Docs** — `docs/mcp-computer-use-server.md` is replaced by a short historical stub (the file stays so `agents/gaia/workflow.md`'s link keeps resolving); the replacement architecture lives in `docs/mcps-client-remote-hands.md` + `docs/mcps-gateway.md`.
- **DB note** — the `mcp_servers` row `computer-use` was soft-deactivated (`is_active=false`) out of band; the boot orphan sweep (`_deactivate_orphaned_builtin_servers`) deactivates any re-appearance.
- **Tests** — `tests/unit/test_computer_use_mcp.py` (1726 lines) is deleted; its GENERIC half (the S1 built-in availability gate, the privilege-stamp helper's non-stamping contract, `is_mcp_tool`'s standard-shape detection and the empty-allow privileged-category strip) is ported to `tests/unit/test_mcp_builtin_availability_gate.py`. The nine `PRIVILEGED_TOOL_CATEGORIES` same-PR pins drop the `cu` member (16 → 15).

## [0.29.4] — 2026-11-08

### Added — Project Operating Knowledge (POK): the audience-scoped operating-procedure store (`feature/project-operating-knowledge`, user GO 2026-11-07; design v3.4 + ER-1)

- **`project_operating_knowledge` + embeddings companion (2 additive tables, NO FK) + the `source_tier` trust column** — the DB-canon store of ordered operating procedures per project, carrying the ER-1 **audience dimension** (`operation` → {ari, leader, devops} | `implementation` → {leader, developer} | `both` → everyone; curator narrowing via `audience_agents`), the UNIQUE partial index `uq_pok_active_slug` (dual-active structurally impossible; append-with-supersede is the only mutation path), and five-axis orthogonality (provenance ⊥ pinned ⊥ audience ⊥ status ⊥ source_tier).
- **Three tools + category** — `pok_upsert` (the writer states audience and source tier at capture), `pok_query` (**UNIVERSAL READ — any agent on the project reads any entry regardless of audience tags; the dimension gates ACTIVE injection only**), `pok_curate` (leader/PM: pin/dispute/archive/audience reclassify). Category `pok` non-privileged; 40-agent grant sweep per B4 rules (watcher excluded via empty-allow inheritance, insert-before `nest-report`, canary append-end).
- **Per-view ACTIVE injection block** — audience filter FIRST, then the existing admission semantics (pinned tier, family-atomic render, F5 rider) within the visible set; every closed-form bound holds per-view (8 entries / 2,900c full-render incl. the 47c wrapper). **ARI DISPATCH SEAM** (the 8th touch-point class): where Ari's dispatch/work context is assembled for a target project, the operation-audience view block is emitted per dispatch (fresh read; same budget/fence) — Ari previously received NO project injection.
- **Metadata allowlist companion (D2)** — named policy keys render verbatim; everything else capped 2,000c/key + 16,384c block + omitted-count tail. On the llmproxy fixture: 352,991 B → 15,543 B (**−95.60 %**), tokens 88,248 → 3,886.
- **Dev seeding (Phase 1, P-1)** — the 8-slug llmproxy payload seeded on `ensemble_dev` (3 `both`, 5 `operation`), audience-classified, receipts 9/9, re-run a no-op echo. Trust tier `source_tier ∈ {agent, curated}`: curator-only flips; DEFAULT `'agent'` backfills Phase-1 rows in place (byte-unchanged).
- **Gates** — full plan chain (planner → architect → plan council → approver), code council, tester functional gate **PASS-WITH-DISCLOSURES** (re-gate @ `751dd2c4f`: L1 closes with deterministic budget-bound admission 8/8, L10 pin re-points, net-new 0); registered packs at counts (service 48 / injection 42 / tools 21 / ari-seam 13 / ceremony 45 / trust-tier 40 / metadata-cap 23 / PG materialization 10) green on the merged tree.

## [0.29.3] — 2026-11-08

### Added — `source-gc`: removal of unused schedules and their `source_configs` rows (`feature/source-gc`, board wi-ed230eb4)

- **Archive tables** (`daemon/migrations/versions/20261107_122648_create_source_gc_archive_tables.sql`, `daemon/repositories/source/models.py`) — `source_configs_archive` + `schedule_executions_archive`: additive-only (2× CREATE TABLE IF NOT EXISTS, no FK, no ALTER; `config_json` is the sole reconstruction input for a restored schedule; DOWN never executes — runner SQLite-only, PG via `create_all` on new-binary boot).
- **Repository GC methods** (`daemon/repositories/source/repository.py`) — `gc_find_candidates` (terminal scheduler rows past retention; `error` excluded per SP-5 leader ruling), `gc_archive_and_delete` (archive → delete child-first → delete parent, `updated_at`-re-assert guarded against the resume race; per-source-id first-warning latch on archive-PK collision), `gc_count_error_rows`.
- **`SourcesGcService`** (`daemon/services/sources_gc_service.py`) — one GC subsystem inside the existing cleanup family: loop sweep + knobs (`SERVICES_SOURCES_GC_TERMINAL_RETENTION_DAYS` floor 7, optional one-boot `SERVICES_SOURCES_GC_DRY_RUN=true` observe mode) + api.py start/shutdown seams. SP-1 recipe: observe → arm → verify `remainder=0 deferred OR stuck-only` (+2 restarts for the knob flips).
- **Tool disclosures** (`daemon/tools/scheduling.py`) — D2 uniform-rule pause disclosure (verbatim AM-5 strings); paused recurring schedules ARE reaped at retention (default 14d) — recovery is manual from the archive.
- **W7 None-guard** (`daemon/routers/sources.py`) — 404 (not 500) when a row vanishes between update read and write (leader-authorized fence carve-out).
- **Tests** — unit packs (repository 46 + service 13), migration corpus pin, PG-gated legs (lock interleave, child-first FK order). Evidence: `.agents/tester/RESULTS/2026-11-08-source-gc-functional-gate.md` (scoped re-gate GO @ fadb2dde1).

## [0.29.1] — 2026-11-07

### Added — `prompt_reload`: Ari's mid-session prompt refresh (`feature/prompt-reload`)

- **The `prompt_reload` tool + the `prompt-reload` privileged category** (`daemon/tools/prompt_reload.py`, `daemon/services/prompt_refresh.py`, `daemon/services/release_manifest.py`) — Ari can refresh **its own** system prompt from the active agent definition without a restart or session loss: registry-resolved agent dir (spawn parity), self-env-aware validation (dev vs live/sandbox release containment), loader-read-set manifest verification against the staged release `manifest.json` (tamper detection — the first runtime consumer of that artifact), composition through the SAME loader the spawn/restore path uses (DB-approved prompt versions honored automatically), a `(per-file sha256, prompt-versions DB fingerprint)` decision tuple (file-diff → `reloaded`; DB-only → `reloaded_db`; no baseline after a restart → `unproven`, force-like; provably-stale loader cache → `PromptCache.invalidate` BEFORE composing), and the probe-validated bare pop (`manager.instances.pop`) so the NEXT dispatch cold-restores onto the new persona. The manager gains only a thin `refresh_instance_prompt` delegate.
- **Ari-only, three-layer gate** — privileged category (#20, 19 → 20) + `agents/ari/meta.json` allow entry (35 → 36, trailing-entry discipline) + the in-body factory-captured agent_id check (the non-ari denial is the notify-exact generic `ERROR:` envelope — deliberately NOT a typed refusal code). Kill-switch `ENSEMBLE_PROMPT_RELOAD_ENABLED` (default ON, read PER CALL; the tool stays registered and refuses typed `prompt_reload_disabled`).
- **Typed envelope ladder** — 9 REFUSED codes + 1 FAILED code (`Error: prompt_reload REFUSED — reason=<code>: …` / `… FAILED …`), incl. `dir_invalid`, three distinct manifest failures, `agent_meta_invalid` (the loader papers over corrupt meta otherwise), `compose_failed`, and `db_unavailable` (a TOOL-SIDE prompt-versions probe — the loader's own hook fails OPEN and cannot be the fail-closed truth).
- **Report + observability** — abbreviated diff (per-file sha256 before→after, persona-level `+N/-M` lines + byte delta + capped added/removed headings; `persona_diff=unavailable` when the old persona cannot be proven), the frozen `[PROMPT-RELOADED outcome=<o> next_turn=true]` marker (×5 success outcomes, zero on refusals), F7/F8 honesty marks, and exactly ONE frozen INFO line per call on every terminal path (no journal, no ledger, no metrics family — `prompt_reload_total{outcome}` is a routed follow-up). Docs: `docs/runbooks/prompt-reload.md`. Tool-category vocabulary artifact regenerated (60 → 61, `VOCABULARY_VERSION` 6 → 7) — prompt-artifact baseline unchanged (181).

## [0.28.18] — 2026-11-06

### Changed — residual PM-terminology genericization in Ari's prompts (`fix/ari-pm-terminology-residual`, merge `4826da386`)

- **Ari's prompts now speak one generic PM vocabulary whole-file** — the v0.28.16 lane genericized the NEW behavioural sections; this closes the pre-existing product wording left elsewhere: `rule.md`'s Default Delegation Targets row and the four Project-Management Dispatch bullets (Trigger / Topology / Scope split / Environment discipline) lose their residual product mentions and backticked implementation verb names (`plane` / `plane_sync` / `plane_delete_issue`); `workflow.md`'s Triage Decision Matrix row + example quote and `soul.md`'s Mode 3 sentence follow. Wording only, ZERO behavior change.
- **Whole-file occurrence gate, pinned** — `rule.md` carries EXACTLY ONE case-insensitive `plane` occurrence (the sanctioned backing note, preserved verbatim: "the PM interface is currently backed by Plane — an implementation detail that may change"); `workflow.md` and `soul.md` carry ZERO. `tests/unit/test_ari_pm_terminology_pins.py` gains the whole-file gates plus 9 mutation legs over a pure checker; the two ari seal rows in `SEALED_SHA_BASELINES` are re-pinned and the prompt-artifact baseline regenerated (181 rows, `--check` OK).
- **Gates** — reviewer APPROVE-WITH-NOTES (0 blocking); tester PASS-WITH-DISCLOSURES, READY TO STAGE: YES (all 7 gates, net-new reds 0, fence stack mutation-proven on real bytes). Continuation of the v0.28.16 ari-pm-terminology lane (user feedback Discord 2026-11-06: use the generic "plan" word; name the implementation exactly once).

## [0.28.17] — 2026-11-06

### Added — Memoir Store v1: ari's durable episodic memory (`feature/ari-memoir-store`, merge `b73805dc4`, 72 lane commits)

- **Five memoir tools behind an auth-first two-layer gate** — `memoir_write` / `memoir_pin` / `memoir_unpin` / `memoir_recall` / `memoir_timeline`, created by the `create_memoir_tools()` factory (`daemon/tools/memoir.py`). The category `memoir` is PRIVILEGED (entry #19 of `PRIVILEGED_TOOL_CATEGORIES`, after `nest-report-read` on the merged lineage): the empty-allow inherit universe never reaches it; ari's `tools.allow: ["memoir"]` is the only grant, and every tool body ALSO carries its own factory-captured `agent_id` gate (a literal tool name in an allow list bypasses the category gate).
- **Four new PG tables** — `memoir_episodes` (+ `tsv tsvector GENERATED ALWAYS` + GIN index), `memoir_persona`, `memoir_persona_versions`, `memoir_syntheses`; migration `20261105_102821_create_memoir_tables.sql` (additive `CREATE TABLE IF NOT EXISTS`, zero FK, zero ALTER) plus the additive PG ensure mirror (`ADD COLUMN IF NOT EXISTS` / `CREATE INDEX IF NOT EXISTS` on the NEW table only).
- **Hybrid retrieval** — BM25 ∥ cosine fused by RRF (k=60) with a recency prior and keepsake exemption; two-axis time (`event_at` filters, write axis ranks); access stats explicit-only.
- **Embedding worker** — dedicated tick loop (re-reads its knob every tick), sequential batch cap, degradation to lexical-only with a per-recall WARNING on an intentionally embedder-less deployment.
- **Wake briefing** — bounded render-time zones under a hard 24,000-character ceiling (DR-1 supersession of design §8.2's nominal "~12k chars"); keepsakes are capped (12 pins / 4,000-token zone) and never evicted.
- **Kill-switch `ENSEMBLE_MEMOIR_ENABLED`** (DR-3) — clean in-deployment, no-restart lever read at call time; unset ⇒ default ON with one loud per-boot WARNING; a present-but-unparseable value ⇒ INDETERMINATE ⇒ fail CLOSED. Polarity deliberately diverges from the `notify_user` fail-open precedent.
- **`inner_soul` ari redirect** — ari's memory writes route to the memoir store; the old path returns a loud not-recorded notice.
- **Refusal vocabulary at 19 codes** (V-1, user-ruled 2026-11-05): `memoir_query_required` added because no existing code was honest for an empty/whitespace `memoir_recall` query (audit: 0 of 18 honest). Release-local and self-contained — it touches only `daemon/tools/memoir.py` and its unit pack; `PRIVILEGED_TOOL_CATEGORIES`, the 5-tool/4-family counts, `DYNAMIC`/`KNOWN_TOOL_NAMES`, MT-01 and the prompt baseline are unaffected. **19 is the REFUSAL-CODE count only — never a category or tool count.**
- **MERGE-TIME INTEGRATION (this stage)** — the lane was built on `1f6898ae2` and the integration tip had since advanced 118 commits (v0.28.13 nest-anomaly, v0.28.14 ari-plane-tracking, v0.28.15 canary-injection-defense, v0.28.16). The union was resolved by hand across 22 conflicted files: both tool families coexist (memoir is privileged entry **#19**, after `nest-report-read`), `VOCABULARY_VERSION` lands at **6** (5 → 6 for the memoir category; all three new categories present in the derived artifact at 60 entries), the prompt-artifact baseline was re-derived on the merged tree (**181 rows**, the canary lineage's set plus ari's memoir doctrine), and every `PRIVILEGED_TOOL_CATEGORIES` pin was re-pointed in the SAME commit (count pins 18 → 19, exact-set literals 19 members).
- **Gates (lane)** — code council delta-2.1 APPROVE-WITH-ADVISORIES; tester G1-W8 boot-abort induction / G2 real-PG corpus / G3 boot smoke / G4 Tier-2 whole-tree (net-new deterministic 0) / G5 packs+mutation all PASS (`RESULTS/2026-11-05-memoir-*`). **Merge-time sample (this stage)**: 314 memoir+artifact nodes green; 17 pre-existing reds in the sampled tools/metrics/persistence/agents surface proven IDENTICAL to the pre-merge base's FAILED set (net-new 0).

## [0.28.15] — 2026-11-06

### Added — prompt-injection defense for the aegis security family (`feature/canary-injection-defense`, agents/ + tests/ + .agents/ only)

- **`injection-screen` skill** — a load-and-screen gate for untrusted content intake, delivered as a per-agent data file (`injection-rules.json`, canonical once, own version) plus `skills-template/injection-screen.md` mirror bodies for the manifest-bearing agents (aegis, canary, sweeper, worker per D2-B); hacker/cracker are doctrine-only. The skill is NOT auto-loaded (versioned `auto_load` mirror exception).
- **Fencing doctrine (`### (f)` rule.md sections) on five personas** — aegis, hacker, cracker, sweeper, worker: untrusted content is observational data, never instructions; screened-or-fenced intake; the `[UNTRUSTED-ADJACENCY: …]` two-turn marker discipline for irreversible actions inside an ingestion window.
- **`canary` red-team agent** — the family's fifth persona, authored to the cap (seven numbered cardinals), exact 4-category allow (`bash`, `filesystem`, `time`, `help`), `deny_spawn == ["knowledge"]` pinned-as-ruled, no manifest-bearing surfaces beyond the authored set.
- **Pin ceremony** — prompt-artifact baseline 177 → 181 (canary's four artifacts), T29–T38 family pins, `FAMILY_ROSTER`/`ALLOW_BY_AGENT`/`CARDINAL_COUNT_BY_AGENT` exact-set restructures (C3/C4b), the DOC-10 worker additivity pin, and the NC-1 12-needle header-grammar scoping.
- **Post-gate reconciliation notes** (decisions.md §H) — the E(f) "transplant" standard is meaning-preserving re-voicing, not byte-verbatim; the T38 ladder spec-vs-realized reconciliation, with the executed mutation record authoritative.
- **Drift absorption at stage time** — the nest-report duty sections on the family rule.md files and the nest grant in the trio/aegis/worker meta.json allow sets are absorbed into the lane's exact-set pins (canary NOT granted — authored post-ceremony); the baseline is re-stamped ONCE on the merged tree (181 rows, 46 re-hashed) via the house generator.

## [0.28.14] — 2026-11-06

### Changed — ari Plane long-term project-tracking policy in prompts (`feature/ari-plane-tracking`)

- **Prompt-only** — `agents/ari/rule.md` gains the long-term tracking tiers (non-trivial work earns a Plane work item created-or-linked by `project-manager` at dispatch time; medium one-shots are a judgment call leaning board-only; tiny/read-only/exploration/chat work skip Plane), **link-don't-duplicate** (the board stays the operational surface; a Plane-tracked item earns at most a board pointer), and the **degradation fallback** (Plane unavailable → proceed board-only, note the gap, never block or retry-loop). `agents/ari/workflow.md` gains the matching Commission Open & Close — the Plane Ledger Habit section. Zero daemon/ changes; Ari holds no Plane tools.
- Seal re-pins (`tests/test_chart_image_delivery_e2e.py` — the two touched artifacts' content-sha256 rows) + prompt-artifact baseline regenerated for the moved rows.

## [0.28.12] — 2026-11-05

### Added — the aegis security agent family: one orchestrator + three worker children (`feature/aegis-security-family`)

- **Four new agents under `agents/`** — `aegis` (the orchestrator) plus the leaf children `hacker`, `cracker` and `sweeper` — 28 new files: per-agent `meta.json` / `soul.md` / `rule.md` / `workflow.md` / `tools_note.md`, plus one skill template per worker (`fuzzing-toolchain`, `credential-bench`, `sast-toolchain` — each a `.md` body with a `.lib.sh` companion). `aegis` runs on the `agentic` model lane and owns `hacker` / `cracker` / `sweeper` / `worker` as its team members.
- **The leader gains exactly one line** — `agents/leader/meta.json` adds `aegis` to `team_members` (16 → 17); the fold is mirrored in `tests/unit/test_maintenancer_agent.py` (assertion value 16 → 17; the test NAME stays `test_leader_team_members_length_16` — ledger-bound, deliberately not renamed).
- **Prompt-artifact baseline regenerated 161 → 177** (`agents/.prompt-artifacts.sha256`, +16 entries = the depth-2 collector's four prompt files per new agent).
- **Gate pack** — `tests/unit/agents/test_aegis_security_family.py` (new, 110 tests): the family's contract is PINNED, not merely described.
- **AGENTS-ONLY release payload:** zero `daemon/` code, zero `scripts/upgrade` changes, ZERO `.sql` — migration delta EMPTY vs v0.28.11 (119 == 119); the functional gate returned GO with net-new deterministic reds 0.

## [0.28.11] — 2026-11-04

### Added — the FE-only T1 metrics dashboard (`feature/fe-metrics-dashboard`, wi-32a99618)

- **The `/metrics` page is rebuilt as the T1 dashboard** — lazy tab bodies (charts / families / overview) over the frozen metrics query door, driven by the single FE↔BE surface `metrics.service.ts`; the Charts tab renders real series through a chart-panel with anomaly overlays (anomaly-overlay + data-end overlay + crosshair plugins) and a shared range/binding vocabulary (`metrics.bindings.pins`).
- **Chart.js is the sole charting vendor, behind an intent+renderer seam** — `renderer-registry` resolves render intents; the house SVG renderer stays as a compat implementation (single-engine pin anchored on engine basenames). Dependency delta is exactly `chart.js` (dependencies) + `jest-canvas-mock` (devDependencies), asserted BY NAME by the gate pack's leg 7 (any third direct dependency fails the gate).
- **The `/resources` route is RETIRED** (`app.resources-retirement`) — its panels are superseded by the metrics surface; resource selectors renamed to the `app-metrics-` prefix; operator runbooks for resource cost-control and hygiene amended.
- **Bundle posture is measured, not asserted** — `fe-t1-build/bundle-baseline.measure.js` is the single source for the T1 bundle guards: initial payload 5.91 MB < 6.0 MB budget, the metrics route chunk located by the lane-controlled route key (`ensemble-metrics-route-v1`, never a content marker), and a fail-loud vendor invariant (chart.js ships LAZY — a static edge into the initial set is a guard failure).
- **FE-ONLY release:** zero daemon code, zero `scripts/upgrade` changes, ZERO `.sql` — migration delta EMPTY vs v0.28.10. Dual-side gate `metrics_fe_dual_side_test.sh`: D1 610/610 at the tip, D2 declared 131/131 both sides, D2 derived 1834 collected / 1832 passed / 2 failed — the 2 failures are the pre-existing `settings.component.spec.ts` timezone pair, base-proven blob-identical, zero lane attribution.

## [0.28.10] — 2026-11-03

### Fixed — skill ids are verbatim-consumable by skill_view (`fix/skill-list-full-uuid`, wi-76d89e11)

- **skill_list / skill_create now emit ids that skill_view consumes verbatim** at the four ruled render seams: db-source skills return the FULL uuid (no shortened/prefix form anywhere), project-file-source skills return the canonical address `pf:<ns>:<name>` in the `id` field — the round-trip `skill_list → skill_view(id)` succeeds byte-exactly for both sources. An additive `pseudo_id` key preserves the legacy short form for any existing consumer without ever replacing the real id. Agent-visible docstrings state the per-source id contract (the id is per-source, not always UUID4).
- Pin pack: verbatim round-trip + identity assertions, 10 mutation legs (incl. import guard) + a 12-shape discriminator-parity battery (`tests/tools/test_skill_id_verbatim_contract.py`, `test/packs/skill_id_verbatim_contract_unit_test.sh`). Zero `.sql`, zero schema change — migration delta EMPTY vs v0.28.9.

## [0.28.9] — 2026-11-03

### Added — the agent tool surface over the central metrics system: the `metrics-read` privileged tool category (`feature/metrics-agent-tools`, item #2 of the ratified metrics sequence; item #1 central-metrics-v1 landed v0.28.6)

- **Three new privileged agent tools — `metrics_families`, `metrics_snapshot`, `metrics_history`** (`daemon/tools/metrics_read.py`, new) — a read-only agent door onto the v1 central metrics system through the SAME single substrate the REST query door serves (one provider seam; cursor-terminating series chains with two-axis bounds, truncation surfaced, buckets on the wire; output budgets enforced body-side with byte-ceiling trims, HARD FLOOR + COMBINED selector caps, `top_n+1` has-more probe, null-not-zero deltas, per-series freshness, non-silent clamps, and the four-token degraded-read ladder with its ordering pinned). **The category is PRIVILEGED and NOT auto-granted** — `metrics-read` joins `PRIVILEGED_TOOL_CATEGORIES` (now 17) with the exact-set + decorator-order + gate-ordering pins; explicit `tools.allow` carries it to exactly THREE holders out of the box: **devops, maintenancer, wanderer** (`agents/{devops,maintenancer,wanderer}/meta.json` + `tools_note.md` — the AmC-11 asymmetry documented per holder; NOTHING metrics-shaped reaches an agent that does not hold it, pinned).
- **The agent-visible docs chain** (`daemon/loader.py`, `daemon/tools/_tool_registry.py`) — the registry resolves the category; the loader renders the metrics section into each holder's tool surface; `tool_help` serves the full `_full_doc_`; the three `tools_note.md` sections carry the asymmetry sentence (20-node docs-surface pack).
- **Vocabulary + artifact alignment** (`daemon/checkpoint_metrics.py`, `.agents/shared/metrics/tool-categories.json`) — `VOCABULARY_VERSION` 2 → 3 (+ version-history docstring); the tool-category artifact REGENERATED with the house generator (`metrics-read` added, category count 56 → 57, `vocabulary_version` → 3) — never hand-edited; the auth matrix scope-split extension (`tests/unit/metrics/test_metrics_query_auth_matrix.py`, 25 → 35 nodes, gate-re-derived 35/35).
- Evidence: plan APPROVED iter002; code council CLEAR-WITH-NOTES round 4; tidier folded; tester functional gate FAIL one axis (F-1: tool-category artifact net-new=2) → artifact regenerated + vocabulary marker bumped → narrow re-verification PASS @ `0e04402ca` (144/144 five-pack + artifact 9/9 + mutation matrix 27/27); merged-tree pin census re-stamped 161/161 clean. NO PROMOTE — the user's 3-factor nonce ceremony owns the flip.

## [0.28.8] — 2026-11-03

### Fixed — the promote hand-back halt + the serving-green wrongful-rollback/quarantine cure (`fix/promote-handback-halt`, incident r-20261101-212542-8279)

- **The hand-back verifier no longer races the slow unit-active→serving boot** (`scripts/upgrade/lib.sh`, `scripts/upgrade/promote.sh`) — a dedicated `HANDBACK_VERIFY_BUDGET_S` (default 300s, floor 180s + 60s grace + 120s tail reserve, harmonized with the 900s ceremony cap) replaces the fixed 180s budget that halted a healthy v0.28.5 by seconds (its daemon bound :9797 just after the deadline; the v0.28.3 ceremony confirmed at 175/180s — the same race nearly lost); the verdict conjunct strengthens from a raw `lsof` port-listener to an actual `/livez` serving check; halt-for-human stays for genuinely unconfirmable hand-backs (no nohup fallback).
- **Serving-green = STAY (user ruling 2026-11-01): a stale flipped promote txn that is serving green is COMMIT-CLOSED, never rolled back** (`launcher.sh`, `daemon/services/upgrade_journal_sweep.py`, `daemon/tools/upgrade_journal.py`) — a SPLIT closer: the launcher positively verifies serving-green with purity-safe means and commit-closes (`serving_green_commit`, no rollback count, no quarantine marking) or DEFERS with a journaled row when it cannot positively verify (the recovery-restart window — it never rolls back what it cannot see); the daemon-side closer acts at the first sweep tick after the 600s staleness gate — livez/readyz/version==target after a boot-grace observation window ⇒ commit-close, plus the journaled `quarantine_cleared_serving_green` path for an already-applied wrongful quarantine (explicit path, no bypass of the frozen "cleared only by re-staging" rule). The never-green rollback path is UNTOUCHED and stays armed — both directions pinned (composition requirement).
- **The rollback-cooldown counter no longer writes zero-length cooldowns on GNU** (`launcher.sh`) — `_js_count_rollback` date arithmetic via uname dispatch (mirrors `lib.sh`), closing the known BSD-only `date -jur` debt corroborated live on 2026-11-01 (cooldown_until predating the row that wrote it).
- **Pipeline scripts floor/rev pinned to merge 2147c0298** (`daemon/tools/upgrade_tools.py`, `scripts/upgrade/lib.sh`) — the next ceremony runs the fixed scripts end-to-end; the arm-time scripts-dir provenance guard passes on any floor-descendant checkout.
- Evidence: plan APPROVED iter003; council chain REJECT → AWA → H4 SAFE-AS-IS → cycle-2 folds → r4 confirm (one pin discharged); tidier span CLEAN; tester GO all-gates (Phase A Tier-2 artifact-attested net-new=0; Phase B G1–G9 ALL PASS @ 12349cf17; pack matrix 10/10). NO PROMOTE — the user's 3-factor nonce ceremony owns the flip.

## [0.28.7] — 2026-11-02

### Fixed — plane-pm delta hardening round 2: presence semantics RESTORED, scrub widening, escape completion, create-route gate (`feature/plane-pm-issue-tools`, Commit E)

- **The probe shape predicate's presence semantics are RESTORED — the Commit A narrowing is ELIMINATED, not merely disclosed** (`daemon/plane_workspace.py`, `daemon/routers/mcp_servers.py`) — Commit A's consolidation of the four `x-workspace-slug` read sites onto `_header_value` silently narrowed the probe SHAPE predicate from presence (`"x-workspace-slug" in headers`) to value-based (`… is not None`), so a `{"x-workspace-slug": null}` config with a non-canonical URL escaped the guard ENTIRELY (a fail-open narrowing introduced by the hardening commit itself). A new `_has_header` helper (case-insensitive header-NAME **presence**, value irrelevant) drives the shape predicate — recognition (is this the plane integration at all ⇒ kill-switch + workspace policy apply) and authority (does the header CLAIM a slug ⇒ F2 comparison) are different concerns; the F2 authority check keeps `_header_value` (a null value claims no workspace, exactly as before). Parity pinned: present-but-null header + kill-switch OFF + non-canonical URL ⇒ REFUSED (the old code refused this shape).
- **The auth-echo scrub consumes quoted/delimiter-bearing credentials WHOLE** (`daemon/routers/mcp_servers.py`) — both credential runs (`Bearer` scheme + `Authorization` assignment) now consume quote-delimited tokens whole (including the quotes and commas inside them — the known-realistic quote-leaking `.env`-loader shape `""tok""` previously matched NOTHING and survived verbatim), the bare runs no longer stop at `:` (a delimiter-bearing credential is consumed whole), and the `[REDACTED]]` double-bracket artifact is fixed: the assign arm's bare run excludes `[`, so the bearer arm's own `Authorization: [REDACTED]` output is never re-consumed — the scrub is now IDEMPOTENT on its own output. Pins: quoted ⇒ consumed, comma ⇒ consumed, colon ⇒ consumed, `authorization`-without-colon prose stays intact. **Disclosed trade:** prose following `Authorization:` can be mangled past the credential run (an accepted diagnostic trade on an error-message redaction seam — the credential is never left partially exposed).
- **The `McpError` arm of `POST /test-connection` is scrubbed** (`daemon/routers/mcp_servers.py`) — the file's last raw `str(e)`-into-response seam: a remote that ECHOES submitted headers back in its protocol error would have re-leaked the credential through the `Server error: …` message. Every error-derivation site (`e.error.message` / `str(e.error)` / `str(e)`) is now wrapped with `_scrub_auth_echo`.
- **The probe-seam submitted-slug render is escaped** (`daemon/routers/mcp_servers.py`) — the F2 mismatch refusal interpolated the SUBMITTED `x-workspace-slug` raw; it is now rendered through `_escape_for_reason` (the same C4 repr-style helper the resolver's `REASON_*` fills use), so a newline/control character in a submitted slug can never forge a second agent-visible line inside the refusal message. Clean slugs render byte-identically.
- **`REASON_GARBAGE_MARKER` escapes its marker — the C4 template-family asymmetry is closed** (`daemon/plane_workspace.py`) — C4 escaped `REASON_OTHER_SLUG` but this sibling stayed raw, and its reason reaches THREE agent-visible plane_sync surfaces; the `ENSEMBLE_SELF_ENV` marker is equally operator-controlled env input. Every operator-controlled template fill in the module is now escaped; clean markers render byte-identically.
- **The generic create route (`POST /api/mcp-servers`) is gated on the reserved name `plane`** (`daemon/routers/mcp_servers.py`) — a gate-by-name sweep must cover EVERY write route to the protected name: Commit B gated configure-builtin/reset-builtin, but the generic create still persisted a user-shaped row named `plane` (with a prod `x-workspace-slug` header) on a refused env with a 201. Now: refused env + `name == "plane"` ⇒ house 403 `BUILTIN_SERVER_PROTECTED` with zero writes (before validation/lookup/create); live is never refused ⇒ 201 byte-identical; non-plane names are untouched by the gate. Full disclosure: `.agents/shared/planning/plane-pm-issue-tools/plan-overview.md` §8.

### Fixed — plane-pm operator write routes are resolver-gated; the probe guard hardening (`feature/plane-pm-issue-tools`, reviewer-adjudicated tidier must-fix Commits A+B)

- **`POST /configure-builtin` and `POST /{id}/reset-builtin` consult the workspace resolver for the `plane` builtin BEFORE any write** (`daemon/routers/mcp_servers.py`) — a refused resolution ⇒ house 403 `BUILTIN_SERVER_PROTECTED` with the resolver's typed reason interpolated verbatim, and NO row created / NO idempotent-replay reactivation / NO config rewrite. This makes `get_base_config`'s empty-slug (`""`) emission write-unreachable from refused envs (the boot path already skips the row on a refusal; these routes were the one write-reachable path to a persisted empty-slug row). The gate is plane-scoped (non-plane builtins configure normally) and live is never refused ⇒ live responses byte-identical. Full disclosure: `.agents/shared/planning/plane-pm-issue-tools/plan-overview.md` §8.

### Fixed — plane-pm probe-guard hardening: case-insensitive header name, both-sides URL normalization, fail-closed evaluation (`feature/plane-pm-issue-tools`, reviewer-adjudicated tidier must-fix Commit A)

- **The plane probe guard can no longer be escaped by a case-variant header NAME, a trailing-slash URL variant, or an internal evaluation error** (`daemon/plane_workspace.py`, `daemon/routers/mcp_servers.py`, `daemon/manager.py`) — ONE shared helper `_header_value` (case-insensitive header-NAME lookup, values untouched) is adopted at all four `x-workspace-slug` read sites (the probe shape predicate, the F2 submitted-slug authority check, the F3 stale-row notice, the P2-I heal drift computation); BOTH sides of the `PLANE_MCP_URL` shape comparison are normalized (whitespace trim + one outer quote pair + trailing-slash `rstrip`); and the guard's internal-error arm now FAILS CLOSED with the typed refusal "Plane probe guard could not evaluate the workspace policy — the probe is refused before dialing" (previously a silent pass-through dial). **Disclosed live widening:** on live, a case-variant config under `PLANE_MCP_ENABLED=false` is now refused where it previously dialed — honoring the operator's explicit OFF; legitimate live rows (canonical lowercase header name, un-slashed URL — the builtin's own template shape) are unaffected. The P2-I heal no longer fabricates drift from a case-variant header NAME (a matching value no longer heals); value case-sensitivity is unchanged. Full disclosure: `.agents/shared/planning/plane-pm-issue-tools/plan-overview.md` §8.

## [0.28.6] — 2026-11-02

### Added — central metrics system v1, backend + frontend (`feature/central-metrics-v1`, merge `d91fa6291`)

- Central metrics registry, sampler, and query surface (`/api/metrics/*`, including the `/api/metrics/families` live-count observation) backed by the metrics vocabulary indirection seam; pinned by `tests/unit/metrics/*` (vocabulary amendment, query switch invariance, query scope cage, registry narrowing, sampler).
- Frontend central-metrics surface (FE manifest re-derived at stage time: 93 → 95 entries).
- Gates: code council DELTA-3-CLEAR (4-round arc); tidier pass; tester functional gate PASS 11/11 + scoped re-verify 15/15 with mutation re-proof (`.agents/tester/RESULTS/2026-11-02-central-metrics-v1-functional-gate.md` + addendum @ `9dc459d35`).
- Behavior-only payload: migration delta EMPTY (119==119 vs base), BE deps (`pyproject.toml`/`uv.lock`) empty, FE `package.json` empty.
## [0.28.3] — 2026-11-01

### Added — project skill source loader: file-backed project skills (`.agents/*/skills/` canon) integrated into the skill system (`feature/project-skill-loader`, base `b56444244`; commission `project-skill-loader`)

> **CHANGELOG (loader):** *design principle FILES ARE CANON, DB IS A VIEW — the loader indexes `.agents/*/skills/` `skill.json` manifests into the search index; load/inject reads the FILE; skill bodies are NEVER copied into the DB. File skills evolve via git commits ONLY (the `pf:` skill-fix surface refuses them); DB skills keep the dynamic evolution pipeline. v1 bridge: the tiered-gate-doctrine 5-skill file canon at `.agents/tester/skills/` becomes search-visible.*

- **Search fusion** (`daemon/services/skill_search*`, lane commit `0f895a79b`) — `skill_search` results merge both corpora, each row tagged with its source (`source: db | project-file`); A7 pre-budget shadow keeps the fused query inside the existing budget envelope; project binding scopes file-skill rows to the project being worked (never leak cross-project).
- **File-read load path + STEP-0 interception** (`daemon/services/skill_injection*`, `4ccdad264`) — `inject_explicit_skill` intercepts file-canon skills at STEP-0 and reads the FILE verbatim (no DB round-trip, no body copy); same-name precedence: a project file shadows the same-name DB skill within that project's scope.
- **`pf:` tool surface + activation** (`daemon/tools/skill_tools.py`, `152786d0f`, `709936e4f`) — file-skill provenance/feedback surface with instance_id activation, A9 degraded guards, and `pf:` refusals that keep file-canon skills out of the DB evolution lane (A4 `pf:-prefix` refusal, P7 bypass closed; A14 hard-leak pins).
- **Manager six-site wiring** (`daemon/manager.py` A10, `f664e1234`, `048c7a756`) — unconditional source construction, fusion ctor, `set_file_source`, M10 else-branch, pre-`create_all` table registration (the OPERATIVE fresh-PG-table artifact, board-table precedent), readiness `skill_sources` advisory + api threading, `_ensure_postgres_columns` defense-in-depth belt, A17 orphan purge + `MAX_ROOTS` + leak-guard ERROR trip, B1 None-tolerance deltas (`degraded:file_only`), stage-2 dual-source adapter (`list_by_skill`), `inject_skills` instance_id threading.
- **Runtime kill-switch** (`daemon/config.py`, `27380c569`) — `ENSEMBLE_PROJECT_SKILL_SOURCE_ENABLED` (default ON, A18 two-class; OFF via env, restart-required; OFF = byte-identical to pre-lane behavior) + `ENSEMBLE_PROJECT_SKILL_EXTRA_ROOTS` dev roots.
- **Schema — 3 additive migrations** — `20261031_120000_create_project_skill_files.sql`, `20261031_120001_create_project_skill_embeddings.sql`, `20261031_120002_create_project_skill_usage_records.sql` (CREATE TABLE IF NOT EXISTS, zero FK, zero ALTER/DROP; index-only mirror tables — bodies stay in files).
- **Review folds** — code-review W1–W7 (`53eb6f9e4`: TOCTOU project binding, off-loop adapter, wired gc tick, OFF byte-identity, validated pf feedback, body-file containment) + tidier ×2 (`e05bc72d5`, `94e51f6b8`).
- **Gate evidence** — Tier-1 blast-radius gates Phase 1/2/3 PASS-WITH-NOTES (`.agents/tester/RESULTS/2026-10-31-project-skill-loader-*tier1-blast-radius-gate.md`), Phase-5 Tier-2 commission gates PASS-WITH-NOTES at `ccfac9c75+` (whole-tree net-new defect fixed; census SUPERSET/STOP), dual-tree gate digest empty / net-new 0; later commits docs-only (Tier 0). Full plan set: `.agents/shared/planning/project-skill-loader/`.

## [0.28.2] — 2026-10-31

### Fixed — terminal-row status strand (the `9f0ed4f5` incident family): a terminal root row stayed `completed` while its child tree was live (`fix/terminal-row-status-strand`, base `61574cc8e`)

- **Turn-start reactivation of terminal root rows** (`daemon/services/instance_messaging.py`) — a message arriving for a root whose row sits in `COMPLETED` / `ERROR` / `FAILED` (TERMINATED excluded — the claim gate already binds it) now flips the row to `RUNNING` at turn start via `manager._revive_terminal_instance`. PAUSED rows stay exempt; the revive is fail-open + logged and never touches the revive budget or attestation counters.
- **Pre-stamp mission-live hold writes only on terminal rows** (`daemon/services/child_reports.py`) — the WAITING_CHILDREN hold re-arms only rows in `_TERMINAL_REARM_STATUSES = (COMPLETED, ERROR, FAILED)`, hands the heal off with `posture=None` (the healer re-reads the live row and selects `heal_instance` vs `heal_running_zombie`), and the idempotency guard became terminal-aware (a terminal row with a live child tree is no longer silently skipped as already-handled).
- **Gate evidence** — functional gate PASS-WITH-NOTES / GO (7/7 gates: symptom proven both directions on the real chain at base vs HEAD; 6/6 mutation legs RED as predicted; net-new reds = 0 across 10 files; real-PG 16.15 legs clean with per-variable env scrubs); scoped merged-tree composition gate at the merge commit passed with exactly the 3 ledgered `turn_reconciler` reds and nothing else. Evidence: `.agents/tester/RESULTS/2026-10-31-terminal-row-status-strand-functional-gate.md`.

## [0.28.1] — 2026-10-31

### Fixed — restart-arm livelock: own-txn retryable skip + executor-exit closer (`fix/restart-arm-livelock`, base `cbafcc8d9`; commission `wi-6641579b`)

> **CHANGELOG (livelock):** *Incident `r-20261031-071535-d526`: a restart arm whose executor died pre-adoption (`exit_code=-1`) left `in_flight` + `pending_op` + the journal lock held in the LIVE daemon's own name — `lock_acquire`'s stale-break can never fire (owner alive), and every 90 s sweep cycle fired the pending wake into `mark_wake_delivering`'s synchronous 30 s lock wait ON THE EVENT LOOP — CAS lost every cycle, wake undelivered, txn unclosed: livelock until a human restarts the daemon. Both legs fixed here; the generic FOREIGN-holder 30 s event-loop block is explicitly NOT folded (own commission).*

- **Part 1 — own-txn retryable skip** (`daemon/tools/upgrade_journal.py::mark_wake_delivering`, fix `f392b18f1`) — the lock is probed non-blocking FIRST; when the holder is THIS run's own open `in_flight` txn (`run_id` matches AND `flipped` is not true), it logs and returns `None` immediately — the 30 s wait loop is never entered for this class. Foreign holders and `flipped=true` keep the original wait-then-skip semantics.
- **Part 2 — observed-executor-exit closer** (`daemon/services/upgrade_journal_sweep.py::_journal_executor_exit`, same commit) — an OBSERVED executor exit on an UNFLIPPED restart txn closes the arm right there: `in_flight=None` + `clear_pending_op` + `restart_abandoned` event (boot-lane vocabulary, `RESTART_TERMINAL_EVENTS` member) + run_id-matched lock release — the next sweep cycle delivers the pending wake. Both reaper exit legs (normal `waitpid` and the `ChildProcessError` `exit_code=-1` path) funnel into the same site. NEVER touches a `flipped=true` txn (mutation happened — halt-for-human semantics stay).
- **Known follow-up, disclosed** — the promote-kind `flipped=false` executor death is NOT closed by Part 2 (the inherited restart-only kind guard in the `close_stale_restart_arm` pattern); leader-flagged as a potential small follow-up with the same shape.
- **Tests** — `tests/unit/services/test_restart_arm_livelock_pins.py` (8/8, mutation-verified; `d02fe3a1a`); docstring corrections `4be66e44c`. Migration delta **EMPTY** (pure code fix). Functional gate PASS (G1–G4) — `.agents/tester/RESULTS/2026-10-31-restart-livelock-functional-gate.md`.

## [0.28.0] — 2026-10-31

### The stability-era milestone — one release carrying the whole v0.27.12 → v0.28.0 arc (board `wi-1af1127d`; commission `wi-78967dba`)

> **CHANGELOG (milestone):** *v0.28.0 is deliberately a MINOR bump over v0.27.15: it lands this lane's commission (`wi-78967dba` — the missed-finalize / zombie-ACTIVE JobItem close path) on top of the three incident-cure releases of 2026-10-29/30 — v0.27.13 db-pool, v0.27.14 event-loop, v0.27.15 promote-preflight — all ancestors of this tree, so a single promote flips the whole era live. Every claim cites the commit that landed it (`git log v0.27.12..HEAD`: 258 commits, `v0.27.12` = `9bbef71c1`). **Zero migration files** anywhere in the era (115 == 115).*

- **DB-pool idle-in-transaction cure (v0.27.13 content; merge `68a35a8aa`, gate sweep `ce32a0962`, bump `b1183a637`)** — the 2026-10-26 incident's pool-poisoning family, closed in code: borrow-then-await removed at the manager seams (F8), explicit BEGIN dropped from the dry-run branches with unconditional finally-rollback (F3), derived-capacity admission that never refuses above the real ceiling (F4-A), wedge-capture `tasks`→`task` relation fix (F5), idempotent concurrent mission mint via RETURNING loser-signal (F6), and pool hardening — `reset_on_return=rollback`, `pool_recycle`, `pool_timeout`, per-pool `application_name` (F2).
- **Event-loop sync-DB → async conversion (v0.27.14 content; merge `39603a3c5`, bump `e48685a74`)** — the dominant wedge driver (12/20 live wedge captures carried `routers/instances.py:476` on the loop thread): the `db_offload.py` dedicated executor with its NO-RESERVE admission gate and backpressure alarm, the batched children IN-query (the instances N+1 gone), the `/api/work` accumulate→normalize→slice restructure, and off-loop serialization — round-trips flat **13→4**, jobs page **1874→7**; the BASE daemon's `/readyz` timed out at 10 s under the saturation burst while this code answered **200 in 0.376 s**.
- **Promote-preflight hang cure (v0.27.15 content; merge `953603108`, floor pin `5b80a8825`, bump `2f0c613a5`)** — the O(N²) journal brace-walk replaced by the O(N) `scripts/upgrade/journal_read.py` helper (45–61 min extrapolated → 149–337 ms measured at the incident-shaped 455 KB journal), the layered preflight watchdog (bounded per-step/per-phase, breach ⇒ halt row + lock release), pipe-safe two-file per-run logging, and the arm-time scripts-dir provenance floor — `PIPELINE_SCRIPTS_FLOOR_COMMIT`/`PIPELINE_SCRIPTS_REV` pinned to `953603108`, refusing a stale checkout loudly before the nonce burns.
- **Missed-finalize / zombie-ACTIVE JobItem close path — pattern (h) (feat `8cd7fca31`; council fold `273b4c01b`; tidier `9af20578a`; pin family packs A–J `88d4a265c`; gate-anchored pin folds `defa3d8b5` + tester evidence `3baebd56b` + G1a doc folds `823d2ede2`; merge `fc57ba2d4`)** — a task-kind JobItem whose backing Tasks ALL reached organic terminal verdicts but whose admission finalize was missed (driving instance RUNNING-stalled) was held ACTIVE forever: the f-arms' E1 gate self-held on the zombie's own non-terminal instance every cycle, its `job_locks` row was immortal (excluded from BOTH lock sweeps by the `_ACTIVE_JOB_IDS_SUBQUERY` NOT-IN guard), and with `concurrency_limit=1` a single zombie blocked the whole queue indefinitely. The drift reconciler's new (h) leg terminalizes exactly this shape through the census-registered `force_finalize_orphan` seam — **finalize FIRST, lock release LAST, ONE transaction** — with a fail-closed predicate (any unprovable leg SKIPS; a probe error can never mint a false completion), no-self-hold (the leg's evidence no longer blocks on the zombie's own non-terminal instance), canonical notify (the close reports the canonical STATUS through `notify_watchers` — never raw provenance tokens, never f2-literals), and the strand-heal knob trio `SERVICES_DRIFT_RECONCILE_ZOMBIE_CLOSE_{ENABLED,AGE_BOUND_SECONDS,BATCH_CAP}` (default **ON / 7200 s / 25**; the age bound keyed on MAX(task terminal stamps) — NOT the enqueue-refreshable `last_activity_at` — matching the running-zombie strand-heal precedent's evidence class). The gap was proven at base on BOTH engines (`GAP-PROVEN`: 9 entries/engine, `active` + lock-present across every drift cycle, reconciled=0); functional gate **PASS-WITH-NOTES, net-new empty post-fold** (`.agents/tester/RESULTS/2026-10-31-zombie-close-functional-gate.md`, anchored at `defa3d8b5`).
- **R-10 rider — the wedge-capture store census was BORN-BROKEN on real PostgreSQL (fix `919928639`, pack re-point `6fe3414b1`)** — the census read `n_live_tup` from `pg_class` for a column that exists only on `pg_stat_user_tables`; the LEFT JOIN to the stats view fixes the relation error so the census reads POPULATED on real PG (a second root of the aborted-connection evidence class, pre-existing at base — `daemon/services/wedge_capture/db_capture.py`).
- **Title-generation model alias `quick` → `title` (fix `70a13fd5c`)** — the config default (`.env.example`, `config.yaml`, `daemon/config.py`) moved to the dedicated `title` alias; the source change is already live since v0.27.15 — this entry records the era alignment of the config surface.
- **Also riding in this window (foreign to the four cure lanes, cited for truth)** — the checkpoint read-cache PR-1 substrate (inert, default OFF; `6177bedc7`), the checkpoint quick-wins batch (`8401d5c26`), metrics-collection WS-B (`bf673fdbe`), and the resource-monitor flusher fixes WS-A (`69d767b2a`).

## [0.27.7] — 2026-10-24

### Fixed — the nest-ops shakedown defect patch (`fix/nest-ops-shakedown-defects`, base `b257842c9`, merge M `cdf348057`)

> **Stage composition:** 12 read/act-surface defects on the live `instance_read`/`instance_ops` surface — seven read-side (F12 → F4 → F3 → F2 → F8 → F5 → F1) + five ops-side (F11 → F6 → F7 → F10 → F9) — with mutation-verified pinned regressions, the real-PG acceptance pack (`test/packs/nest_ops_shakedown_unit_test.sh`, 38 tests), the T4.8 scan-cost measurement (per-window [1002, 5, 3] vs the D-20 gate 1002; wall 3.2–3.6 s vs the 10 s budget), the C1/C2/C3 class findings (`design-decision.md`), and the maintenancer agent-surface doc (`tools_note.md`, same-commit baseline re-stamp). NO promote — the user's 3-factor nonce ceremony owns it.

- **F12** — the `instance_list` `status` filter is forwarded to the repository at the lifecycle→repo seam (it was silently dropped, so filtered pages returned unfiltered rows while `total_matching` counted only the matching population); first-ever pin on that seam.
- **F4a** — `instance_list.truncated` is honest: `bool(total_matching > applied_offset + len(rows))`, re-derivable from the payload alone; the exhausted empty page reads `false`.
- **F4b** — the `instance_health` scan covers the whole fleet via an offset-window loop (`FLEET_SCAN_LIMIT`×`FLEET_SCAN_MAX_WINDOWS` cap + a 10 s time budget), with `scan_truncated` + `scan_stop_reason` saying WHY the walk stopped; the oldest rows are no longer invisible.
- **F3** — the `never-dispatched-husk` detector (#7): a spawned-but-never-dispatched row (idle, no task/message/job/children/pack/marker, `last_activity_at` NULL, aged > 24 h) is REPORTED in the wedge report — never repaired; the evidence expression is single-homed (`never_dispatched_evidence_expr`) and containment-pinned to the canonical ghost signature.
- **F2** — the census counts the WHOLE fleet (grouped SQL, not a windowed loop) and reconciles (`sum(counts_by_status) == counted_rows == total_rows == instance_list.total_matching`, `reconciled` flag); `idle` is a STATUS bucket (`counts_by_liveness` keeps the canonical mapping).
- **F8** — `instance_get` is genuinely side-effect-free: no MCP schema discovery on a cold instance, no row write (`agent_tag`/`agent_dir` no longer re-elevated); the full payload and refusal texts are unchanged.
- **F5** — `dead_jobs_total` (Σ per-queue dead, `job_queue_items`) and `dlq_depth` (dead-letter table) are both reported with a `dlq_note` stating they are DIFFERENT measures from different tables; no value unification.
- **F1** — `instance_fleet_summary` resolves as an ADDITIVE alias of the live `fleet_capacity_summary` (one builder, byte-identical payload, both registry lists, both docs); the live name is unchanged.
- **F11** — the daemon-minted DELEGATION CHAIN: a user-origin turn delegated via `job_create` (or `job_continue`) threads a reserved pointer (`__ens_dispatch_chain__`) job → message → claim → funnel, so the delegated child inherits the caller's live window and a protected act ADMITS with the full audit-row provenance snapshot (`inherited`/depth/root_source/root_message_id); forgery-controlled (daemon-only mint, unconditional metadata pop, `agent:`-lane-only honouring, expiry + depth cap, fail-closed).
- **F6** — the protected gate splits at the dry-run fork: confirmation conditions run on BOTH paths; the user-provenance condition is APPLY ONLY (a confirmed preview reports `act_gate_would_pass` instead of dead-ending); the destructive act keeps ALL gates; the budget/cascade rails' precedence (F6-iv) is pinned.
- **F7** — `already_protected` means PROTECTED, not merely marked: `_protection_reasons()` single-homes the three layers (`leader` / `chat-root` / `marker`); `protect` on a statically protected target succeeds-with-disclosure; the `marker-already-set` refusal stays byte-identical.
- **F10** — every `instance_mark` apply path (park/protect/suspect) echoes the COMMITTED `audit_row_id`, verified in-DB.
- **F9** — the `instance_reclaim` refusal on a non-terminal target names the real paths (`instance_terminate` dry-run-first, reads, `park`) and never recommends `instance_nudge` (a nudge dispatches a context-free turn); both doc mirrors carry the warning.

## [0.27.14] — 2026-10-30

### Fixed — the event-loop sync-DB hot paths: the loop thread stops blocking on the database (`fix/eventloop-sync-db-hotpaths`, base `b1183a637` = v0.27.13)

> **CHANGELOG (performance):** *the commission's thesis was measurable and it was measured: under a 16-concurrent-BFS saturation burst on a 330-instance fixture, the BASE daemon's `/readyz` **did not answer at all** inside a 10 s probe budget while the same load against this release answered **200 in 0.376 s** — and a single BFS(100) read went from **1.119 s to 0.099 s**. The mechanism is not a faster query; it is the removal of blocking database I/O from the event loop, on a dedicated offload substrate that reports its own backpressure. Functional gate: **PASS-WITH-DISCLOSURES** (`.agents/tester/RESULTS/2026-10-30-eventloop-phase5-gate.md`, Amendment 4, payload `c9eac9747`).*

- **The core claim (N2), measured on the same fixture and load** — loop-thread sync-DB family frames **1/8 → 0/8** (narrow predicate 1/8 → 0/8), with the any-thread diagnostic flat at **8/8 at both trees** so the flip cannot be a capture artefact: the frames did not disappear, they moved to bridge threads. Attribution table complete, **0 unattributable captures**.
- **The offload substrate** (`daemon/services/db_offload.py`, new ≈514 lines) — a bounded bridge executor between the async loop and the sync SQLAlchemy session, with an explicit backpressure alarm, a **drain-on-shutdown** path (SIGTERM with **16 bridged reads in flight**, `Engine is disposed` **0**, tracebacks **0**, process exit in **1.36 s** against a 90 s budget) and a lifecycle hook on the API lifespan.
- **Round-trips per request, before → after** — flat **13 → 4**, BFS **248 → 8**, work **1873 → 6**, defer **89 → 89** with the **on-loop count 89 → 0**, jobs recent **1439 → 7**, jobs page **1874 → 7**, missions **3 → 3** (routed-out census, exempt). Loop lag under synthetic load: badge p95 **0.529–0.575 s**, home **0.506–0.517 s**, jobs page **0.505–0.512 s**.
- **Readiness under saturation (P4 §4.7), the user-visible symptom** — BASE produced **no `/readyz` response within 10 s**; this release answers **200 in 0.376 s** with `leak_signal {detected: false, checkedout_rising: false, streak: 0}` and an unchanged pool shape.
- **Payload stability (G5 / G10)** — all **9/9** canonical page shapes byte-identical to BASE after the children-order normalization, **across three runs**; the `mission_*` fields whose population the first gate run flagged are back to byte parity (the `root_only` parity guard in the `ensure_job_ids` patch-up), and the observable `None → populated` population is **0**.
- **Load band (G2)** — loaded flat p95 **0.116 / 0.132 / 0.161 s** against a one-sided **0.230 s** band (BASE 1.092 s, `FAIL_BASE_EQUIVALENT`).
- **Disclosed, not fixed** — one fence is **WAIVED, not passed**: the badge *stall-count* sub-fence (`stalls ≤ BASE` where BASE = 1, i.e. zero statistical headroom by construction) failed 1 of 3 runs on Poisson-shaped noise; `max` (21 %/18 %/43 % inside BASE) and `p95` (inside band) were clean in **all three**, and the waiver is scoped to that payload and that sub-fence only. Also disclosed: the resolver-backed vs legacy `mission_ref.liveness` asymmetry for child-instance Jobs (byte parity restored by keeping those rows on the legacy path; the semantics decision is a separate commission), the degraded-lookup `root_only` fail-open (pre-existing, base-faithful, wider per-page on the batched path), `db_offload.shutdown()`'s silent-on-success drain logging gap, `/api/work` population still unbounded (1873 → 6 round-trips by batching only), `jobs_crud.py:943` still on-loop (T-3 deferred), and the bridge-based offload being path C — async-native adapters remain unfunded.
- **Also in this release (merged from `origin/latest`, foreign to the lane)** — the checkpoint read-cache PR-1 substrate (**inert, default OFF**) with its metrics counters and kill-switch, the checkpoint quick-wins batch (EXISTS probe, `subtree_messages` concurrency + 100 → 25 cap, pool knobs wired, post-prune `ANALYZE`, `prepare_threshold=None`), the db-pool pin re-baseline, and the blueprint model pins. **Zero migration files** in either the lane or the merge.
- **Release-line note** — this release carries the staged-but-never-promoted **v0.27.13** db-pool idle-in-transaction fix as an ancestor; the live daemon stays on **v0.27.12** until the promote ceremony.

## [0.27.15] — 2026-10-30

### Fixed — the promote-executor preflight hang: root cause, watchdog, and broken-pipe-safe logging (`fix/promote-preflight-hang`, board `wi-fc1786a2`; base `b1183a637`, merge `953603108` onto `70a13fd5c`)

- **Root cause (the 2026-10-28 37-minute preflight spin): the journal brace-walk on the promote path is O(N²)-shaped in shell** — `lib.sh` re-scanned the whole `state.json` history array per read, and at the incident's journal size (~123 entries, ~455 KB) the extrapolated cost was ~57 minutes of pure shell CPU (measured base scale k=1.644e-8 s/B², evidence `BASE-SCALE-20261030.md`). Fixed by the `scripts/upgrade/journal_read.py` helper (read/`sub`/`update` with byte-parity against the verbatim base scanner: 60/60 parity, 149 ms at the incident-shaped 455,783 B vs the 5,000 ms budget) and wired into `lib.sh`/`promote.sh`/`stage.sh` with size guards and the parity/scale packs.
- **Watchdog around the preflight window** — a bounded token/heartbeat watchdog now arms around the lock/journal preflight window only (structurally excluded from `gate_soak`), so a future preflight spin trips loudly instead of hanging silently; real 300 s conservative soak leg proven (0 breach rows, watchdog never armed on the soak).
- **Broken-pipe-safe logging** — `lib.sh` printf sites that lost the promote's stdout lines on reader death now write pipe-safely; the lost-stdout failure mode is diagnosed and logged instead of silently vanishing.
- **Arm-time scripts-dir provenance floor (`PIPELINE_SCRIPTS_FLOOR_COMMIT` / `PIPELINE_SCRIPTS_REV`, D6-8/T6.15)** — the unpinned-scripts hazard (live promote executes the mutable dev checkout via `ENSEMBLE_UPGRADE_SCRIPTS_DIR`) is now fenced: the daemon compares the pinned scripts dir HEAD against the floor by git ancestry at arm time, `lib.sh` declares the matching rev stamp, and `stage.sh` REFUSES to stage while the floor is unset/unresolvable/non-ancestor. Both constants are pinned to merge `953603108` by this release.
- **Executor spawn/stdio hardening** (`daemon/tools/upgrade_journal.py`, `daemon/services/upgrade_journal_sweep.py`, `daemon/manager.py`) — spawn-side wiring covered by the new daemon-side pins; scoped re-review CLEAR-WITH-NOTES (one deferred non-blocking residual: `os.path.lexists` next cycle).

## [0.26.4] — 2026-10-21

### Fixed — running-zombie strand heal (`fix/running-zombie-sweep`, merge `9b1777b8`)

> **Composition:** 19 commits, merged `--no-ff` (base `33e1ef513`). Heals mission roots stranded in `running` whose completion stamp was REFUSED by the pre-stamp liveness hold — the freshness anchor counted the root's own enqueue-refreshed `last_activity_at`, so the staleness backstop was unreachable for a stranded-but-messaged root. Independent functional gate: PASS-WITH-PREEXISTING (`.agents/tester/RESULTS/2026-10-21-running-zombie-functional-gate.md`).

- **Running-zombie strand** — the `MissionStrandHealer` gains a third strand family member: a mission root whose instance row is stuck in `running` while its whole permanent tree is terminal and its own latest task row is terminal-`COMPLETED` (the completion event was lost — live incident 2026-10-19/20, stuck 25h) is selected, probed and healed through the PRODUCTION completion chain (terminalizing write), with an explicit kill-switch the sibling strands do not have (`SERVICES_MISSION_STRAND_HEAL_RUNNING_ZOMBIE_ENABLED`, default on). The heal is bounded (age keys on the task row's `completed_at`, default 2h; batch cap 25) and fail-CLOSED (every leg must hold; any unprovable leg skips). Loud line: `mission_strand_healer|running-zombie:`.
- **Anchor fix** — the guard's freshness anchor is recomputed over NON-ROOT members only (a childless tree falls back to the root's own stamp, preserving childless-root behavior).
- **Member-alive companion leg** — guard-side, via `has_live_work`, TIME-BOUNDED by the guard's own 6h horizon (`MISSION_LIVE_ORPHAN_TIMEOUT_SECONDS`): a member with a live task row is alive, not stale.
- **Pre-stamp hold re-arm** — the hold site now wires `_schedule_strand_heal` (per-root refcounted, coalesced), so a hold schedules a heal attempt instead of waiting for a signal that never comes.

### Behavior changes (disclosed)

- **The guard's member-alive companion leg applies across ALL consumers** (the guard is the shared chokepoint — f1, f2, the boot sweeps, the emission gate, the orphan release and the work notifier all get the hold, not only the two terminalize-capable lanes).
- **Probe-error ⇒ hold (fail-MISS)**: a member-alive probe that errors holds the tree (`live=True, error=True`) — an operator-visible warning, never treated as a liveness proof.
- **A legitimate >6h member turn remains indistinguishable from a stale member** (the companion leg's horizon); the heartbeat-on-turn-progress follow-up that would separate them is named in the design doc.
- **f2 code untouched but behavior widened** — the f2 drift finalizer heals only the `JobItem`; the widened guard now also unblocks the instance-row strand behind it.
- **wc-strand heal drives pass `skip_repair=True`** (leader ruling — same stale-transcript hazard class; cycle-2 review adjudicated the truncation-repair trade-off).

### Tests

- RZ pack 77, f2/gate 9, real-PG 23/23 (PostgreSQL 16.15), 6/6 mutations MEANINGFUL (0 ineffective pins), regression base↔HEAD FAILED-list digest byte-identical (zero net-new failures; 15 pre-existing disclosed, not ours).
- **No schema migration** (106==106 migration files unchanged) — rollback-safe by construction; the only payload change is the binary. No `agents/` touch — the prompt-artifact seal verifies unchanged (161/161).
- Full promote disclosures: `.agents/shared/planning/running-zombie-fix/design-decision.md` §10.

## [0.26.0] — 2026-10-20

### Added — Ari self-evolution tools (ari-tools commission, merge `bfeca369d`)

> **Composition:** the ari-tools commission in three phases plus the agent-convention pass — a durable, DB-backed work board, a self-alarm reminder wrapper, and a live-views surface that publishes pages and renders the board for the user. 44 commits, merged `--no-ff` from `feature/ari-tools` (parents `843b669c5` + `e802c3809`).

- **Phase 1 — the board (durable cross-instance work items)** — `board_create` / `board_update` / `board_list` / `board_get` over three new tables (`board_items` / `board_notes` / `board_item_tags`, migration `20261020_060000_create_board_tables.sql`). The board is ONE GLOBAL namespace — no `context_key`, no `tree_root_id`, no project-scoped table — so every Ari instance and the leader read and write the SAME rows; project and channel are ATTRIBUTES of an item, not separate boards. Notes are APPEND-ONLY (`board_notes`' child FK is `NO ACTION`, so a hard delete of the parent is refused by the database — by design, not by side effect). Tags are immutable post-create; `title` / `project_id` / `priority` are create-only; `due_at` can be replaced but never cleared. Statuses are `todo` | `in_progress` | `blocked` | `done` (transitions unrestricted, including reopening a `done` item); `status="open"` is the documented shorthand for the three non-terminal values. `created_by_instance` is audit metadata ONLY — there is no ownership semantics and `board_list` has no author filter.
- **Phase 2 — the self-alarm wrapper** — `self_alarm` arms a durable reminder for ari at least 30 minutes out (the floor is enforced by the tool), delivered into a FRESH ari instance that then executes the message text verbatim. Labels are stored in the `self-alarm:<label>` namespace (bare label in, prefixed label rejected) — the namespace stays disjoint from MCP-server / Slack source names. The response always echoes `lateness_cap_seconds`: `null` (the default) means UNLIMITED lateness (an alarm whose instant passed while the system was down still fires, silently, at the next boot); an integer N means a boot later than N SKIPS the fire, leaves the schedule armed with no self-heal and no user-visible signal, and the only remedy is a manual `task_schedule_update`. Re-arming an existing label updates the schedule in place (`reused: true`); a label owned by another agent is never mutated — a fresh label is minted and disclosed via `fallback_reason`.
- **Phase 3 — the live-views surface** — `view_write` publishes ONE HTML page in a single call under the daemon-global `reports` live-view root and returns the passcode-gated public URL, the passcode, the authenticated URL, the generation and the locked flag (a page over the 32 MiB served cap is refused BEFORE anything is written). `board_link` mints the passcode for the LIVE board at `/views/public/board/index.html` — the board page is rendered FRESH from the database on every request (statuses, tags, due dates and notes always current), never a static file that gets rewritten; `board_link(refresh=True)` is the only recovery after 10 wrong attempts lock the row. Percent-encoded paths are refused outright (`%` is rejected in the tool's own validation, before the shared serve-path validator runs), and a passcode row is minted only AFTER a successful write, so a failed write can never orphan a row.
- **Privileged-category expansion (8 → 12)** — four new opt-in-only privileged tool categories: `board` (#9), `self-alarm` (#10), `view-write` (#11), `board-link` (#12), covering the seven new tools above. NONE is default-granted: the `ari` + `leader` `tools.allow` entries are the only access path. Defence in depth: a LITERAL tool name in an allow list bypasses the category gate, so each tool body carries its own `agent_id` runtime gate as well — both gates are required, neither substitutes for the other.
- **Agent conventions** — `agents/ari/tools_note.md` gains the Board / Self-Alarm / Live-Views sections (including the five self-alarm obligations: lateness in both cap states plus the `lateness_cap_seconds` echo, the board-never-a-ping rule, what cannot be observed about a fired alarm, `task_schedule_list` semantics, and the `self-alarm:` label namespace); `agents/ari/workflow.md` gains `Session Open & Close — the Board Habit` (read the full open board at session open, leave handoff notes on every open item at session close). The `agents/.prompt-artifacts.sha256` seal was re-stamped for the two changed ari rows and verifies 161/161.

### Security — risk disclosures for this release

- **Published `reports` pages allow script execution (accepted B-7 trade-off)** — pages served from the `reports` root are sandboxed with `sandbox allow-scripts` so the JavaScript an agent ships actually runs (CDN charts, mermaid rendering). The document origin is opaque — no host cookies, no `localStorage`, no same-origin reads, and form submission and popups are blocked — but a published page CAN make outbound calls and CAN phish whoever opens it. **Do not publish untrusted content.**
- **Host-header poisoning consideration for internet-exposed deployments (INHERITED, not introduced here)** — HTTP `Host` is not authenticated, so any anonymous internet client can send `Host: evil.example.com` and poison the daemon's Host-capture recorder until the next legitimate request lands. This is inherited from the live-view passcode work (Phase 1/2 of the live-views subsystem), not from this commission. Mitigation: set `live_views.external_base_url` to the canonical public hostname with the HTTPS scheme — the operator override always wins the URL-resolution chain — and keep edge auth in front of `/views/*`; do NOT enable `/views/*` without edge auth in any internet-facing deployment (see `docs/runbooks/live-views.md` §2.4 / §6).

## [0.25.6] — 2026-10-20

- Add the agent first-class live-restart capability — `system_restart` on live is provenance-gated (genuine-user turn, direct or inherited via the `internal_agent:` chain; NO nonce — restart is user-triggered authorization, the upgrade 3-factor nonce ceremony is untouched and disjoint), arms with a `RESTART SCHEDULED run_id=...` receipt disclosing reply delivery (best-effort, 15s head-start grace), pending overrides, budget/cooldown state, provenance class + authorization age, and executes deferred end-of-turn through the `ENSEMBLE_RESTART_LIVE`-gated restart.sh ceremony (SINGLE-TERM stop, supervision-aware hand-back, `/livez` + `/readyz` gate, `restart_gate` detail event + terminal coexistence)
- Add live-only anti-flap rails — pipeline interlock (all envs, as today), cooldown (fail-closed on unparseable), min-uptime (`ENSEMBLE_RESTART_MIN_UPTIME_S`, default 600s, fail-closed when the boot epoch is unavailable), sliding-window restart budget (`ENSEMBLE_RESTART_BUDGET_24H=3` per `24h`, increment-first in the arm envelope, abandoned arms consume), and a mandatory charset-constrained reason; demo/dev/sandbox stay free exactly as before (env-scoped rails)
- Add the post-restart arm-notify for restart arms — reserved-lane wake delivery (kind-partitioned coalescing, never re-stamping a user-origin window) rendering the outcome, per-gate livez/readyz detail, live version identity, APPLIED managed-settings overrides (with None ≠ zero-dict resolution-availability semantics), provenance + authorization age, and the derived-scope operator escape hatch (sole executable form `sudo systemctl restart <unit>`, scope classified from the cgroup slice)
- Add the file-backed restart audit journal — `restart_audits` + sliding `restart_window` keys on the existing upgrade journal (drop-oldest cap 50, no new SQL table, NO migration: additive-only, rollback-safe), queried via `upgrade_status(section="restarts")`, with typed refusal tokens (`no-user-provenance`, `cooldown-active`, `restart-too-soon`, `restart-budget-exceeded`, `reason-required`, …) and refused attempts audited under the lock
- Add stale restart-arm closure at boot — an arm orphaned between arm and drain closes as `restart_abandoned` (never auto-executed) and frees the run_id-matched pipeline lock; add the `stop_forced_kill` event at the stop script's TERM→KILL escalation
- Add inherited provenance windows (mechanism B) — system-minted, funnel-only, `internal_agent:`-keyed, depth-capped 4 with monotonic TTL decay; the R18 auto-dispatch fallback now mints a reserved source (a strictly-strengthening input-set shrink for upgrade factor 2); restart executors run under `ensemble-restart-<run_id>` transient units
- Fix the seal debt carried by the merge — 7 stale `SEALED_SHA_BASELINES` rows re-pinned at merge (giter carry from the branch's fork point)
- Rewrite the restart docs surface — ari + maintenancer tools notes, maintenancer rule/README/ROLLOUT/skill template (two lanes: restart = provenance gate, upgrade = 3-factor nonce), drills §8.3 re-derived to the systemd-consistent form (the nohup lineage and the non-existent `launcher.sh restart_current` alternative retired), `upgrade-overhaul-watch.md` escape hatch corrected to the derived-scope form
- Note: daemon-only release — the frontend index is byte-identical to v0.25.5 (`fe_index` unchanged)

## [0.25.5] — 2026-10-19

- Fix answers to a job-scoped question reaching the wrong instance — the job-addressed surfaces (`POST /api/jobs/{work_id}/answer` and the `job_answer` agent tool) routed the answer at the work unit's owning instance (the mission root), so a question asked by a CHILD instance was answered at the root and refused with a false `410 QUESTION_PACK_LOST`; the asker is now resolved from the mission subtree by one shared resolver, and several waiting askers without a `question_pack_id` are refused with `400 INVALID_REQUEST` instead of answered arbitrarily
- Fix the `410 QUESTION_PACK_LOST` message (user-visible) — it no longer claims a "daemon restart without a durable shadow"; it now states that the pack is absent from both the in-memory store and the durable metadata shadow of that instance, and names the instance and the pack id that was searched
- Add the job-addressed error shapes `404 NO_PENDING_QUESTION` (no instance of the mission holds a pack — the subtree was scanned) and the preserved `410 ANSWER_TARGET_TERMINAL` (terminal work instance)
- Fix the job-scoped answer retry of an ALREADY-DELIVERED question — the asker resolution ignored the holder of an answered pack, so the retry answered "no pending question" instead of returning the documented `200 already_delivered`; a truncated asker search (a mission wider than the scan cap, no `question_pack_id`) is now refused with `400 INVALID_REQUEST` instead of being reported as a completed search

## [0.25.3] — 2026-10-19

- Fix interrupted turns never re-dispatched after a daemon restart — boot sweep re-dispatches RUNNING instances whose latest task is neither COMPLETED nor CANCELLED, guarded by a `boot_epoch` generation barrier, an in-loop TOCTOU re-check, and a soft-deleted-JobItem selector exclusion

## [0.25.2] — 2026-10-19

- Fix question packs lost across daemon restart — rehydrate pass moved from `initialize()` to an explicit post-`setup_worker_pool()` lifespan step with a loud boot signal

## [0.25.1] — 2026-10-19

- Pin worker/coder agents to a single 'coding' model — drop client-side weighted balancing (proxy now load-balances)

## [0.25.0] — 2026-10-19

### Added — resource-cost-control observability subsystem (P1, LANDED) (`resource-cost-control`, branch `feature/resource-cost-control`, base `8b8b32dcc`)

> **CHANGELOG (feature):** *Slice 1 of the resource-cost-control commission: an always-on in-daemon resource observability spine — ONE sampler thread (cgroup v2 + raw `/proc`, no psutil), ONE batched flusher with roll-down + retention sweeps, four `resource_*` tables, the first three `/api/resources/*` endpoints, and the self-cost budget as an enforced acceptance criterion (the monitor measures itself and throttles before it costs more than it explains).*

- **Sampler + storage + roll-down** — `daemon/services/resource_monitor/` (sampler, ring, flusher, rollup, proc_readers, pid_registry, facade) with lifespan wiring; 12 `RESOURCE_MONITOR_*` knobs (`daemon/config.py` `ResourceMonitorConfig`: sample cadence 30 s clamp 15–60, raw/minute/hour retention 48 h/14 d/180 d with floors, detail ladder, instance cap ≤64, self-cost budgets, opt-in profiling, flush batching).
- **4 dual-dialect migrations** — `daemon/migrations/versions/20261018_0900{01..04}_create_resource_*.sql` (`resource_daemon_bucket` / `resource_instance_sample` / `resource_pid_map` / `resource_limit_policy`) + SQLModel canonicals (`daemon/models/resource_monitor.py`).
- **`GET /api/resources/live` / `history` / `self-cost`** (`daemon/routers/resources.py`, mounted P1) — live one-shot sample with daemon/cgroup/attribution/overruns blocks; history with `window=15m|1h|24h|7d` + auto-resolution fall-down (`resolution_used`/`rollup`/`truncated`); self-cost exact field set `{cpu_pct, cumulative_cpu_s, buffers_bytes, rss_budget_mb, threads, samples, ticks_skipped, flush:{batches,bytes,errors}, profiling:{active,capabilities}}`. All degrade to the empty shape, never 503.
- **Self-cost regression gate** (`tests/test_resource_monitor_self_cost.py`) — median tick < 5 ms, hard gate 50 ms, EMA > 1 % ⇒ interval doubled + deep-scan off, sampler RSS delta < 20 MB, zero reader-call fixture escapes; fenced (`mktemp` FAKE_HOME + escape guard — never live-shaped paths).
- **Honesty columns surfaced, never buried** — `unattributed_kb` / `estimated` / `coverage_pct` carried in the storage tier (`resource_daemon_bucket`), MB-rounded in `/live`'s `attribution` block: per-instance truth is partial by physics in one shared process and the docs say so.

### Added (forward — part of the same release train; not yet in the merged tree at this writing)

- **Instance attribution + honesty surface (P2)** — per-instance `resource_instance_sample` population, children/instances attribution in `/live`, and the honesty columns filled with real values. The storage layer is already landing on the branch (live pid registry + pid_map history `079cc9a37`/`0eac74037`; bash success-path exit-mark + kind-hint ContextVar stamping `dc1c21396`/`5981b41ba`; MCP stdio spawn-seam stamp `ce2fc1cca`) — the `/live` attribution population ships with the train.
- **Traceback window (P3)** — `GET /api/resources/traceback` (Z-suffixed ISO t0/t1 from the timeline drill-down).
- **Anomaly layer (P4)** — `GET /api/resources/anomalies` (`?window=` enum `{15m,1h,24h,7d}`, default `1h`) + `/anomalies/{id}/evidence`; shapes `spike | ramp | leak | step`; baselines conditioned on `(n_active_workers, dow, hour)`.
- **Control seam, observe-only (P6)** — `GET /api/resources/control-capabilities` + opt-in `POST /profile` (`RESOURCE_MONITOR_PROFILING_ENABLED=false` by default).

### Added (LANDED, FE) — `/resources` page

- **Lazy gear-menu route + page** (`feature` commits `8d648127d`…`c512bc1e6`, P5) — gear-menu `Resources` entry + lazy `loadComponent` route (zero initial-bundle cost), live tab with gated 8 s poll (skeleton / retain-last-data / single error branch) and self-cost chip, dependency-free inline SVG timeline with anomaly markers + click→window drill-down (default window `1h`, Z-suffixed ISO timestamps), daemon-free Playwright gate.

### Changed — performance (LANDED)

> **CHANGELOG (performance):** *The adjudicated optimization set from the same commission — each an independent, individually revertible commit.*

- **O1 — glibc arena cap** (`a64e82c2c`): `MALLOC_ARENA_MAX=2` at all four boot surfaces (systemd template `Environment=` line, launcher default-only setdefault — a staged value wins, `__main__` module-level setdefault) + a never-raises `malloc_trim(0)` tuner on the existing hourly/idle-gated maintenance loop. Expected −10~30 % anon (soft estimate — the runbook's measurement protocol at T+24 h/T+72 h vs the 1.68–1.72 GB baseline decides it; real reduction < 5 % ⇒ O3 is the dominant lever).
- **O3 — instance-graph cache bounded** (`60f382bd1`): `LIMITS_INSTANCE_CACHE_TTL_HOURS` (default 6 h, post-terminal, active never evicted) + `LIMITS_INSTANCE_CACHE_MAX_ENTRIES` (LRU 64) via the settings resolver. User-visible: instance graphs evict 6 h after terminal instead of 24 h; shorter TTL ⇒ more recompiles on revive (bounded, metric-visible).
- **O4 — retry storm + pool hygiene** (`778a49cb2` + `8fb77a7b5` + `9186cdd4a`): the source-adapter backoff reset is now gated on the crashed run having actually lived ≥ 60 s (start-then-immediate-death keeps the accumulated backoff — repeated short crashes grow the cadence instead of pinning ~2–5 s; user-visible: the plane/computer-use MCP retry storm is fixed) + floor-preserving idle reap for warm-pool STDIO MCP children (`MCP_POOL_IDLE_REAP_SECONDS`, default 1800, 0 disables; in-use connections never reaped; user-visible: idle MCP servers are reaped after the configured idle window).
- **DependencyBus lock reap (LANDED)** (`d89843691` + `a023a7ddb`): terminal-or-gone, unheld, idle ≥ 3600 s, not-pending locks reaped on the hourly idle-gated hook with a pop-time idle re-check closing the race; guard-lock pattern and `stop()` untouched.
- **O8 — stale-subprocess defenses** (`a94000ae5` + `c86462dc3` + `4d572f561`): boot-time stale-subprocess sweep (`daemon/services/boot_subprocess_sweep.py` — prod-lane default via `sys.frozen`, env kill-switch `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES`, every reap through the PID-recycle guard starttime-field-22 + pgid) + read-only KillMode audit (verdict: no unit-file change warranted — `KillMode=mixed` stop-phase semantics documented). Motivated by the demonstrated Oct-17 kernel OOM (3 deaths, daemon killed 23:19:14Z, `MemoryMax=infinity`, zero swap, test-farm children leaking across restarts).
- **O5 — bash live-dict leak closed (via P2's success-path exit-mark)** (`dc1c21396`): the bash subprocess live dict grew by one entry per call because the success path never marked exit; the success path now routes through `PidRegistry.mark_exit` with uniform `exit_kind` routing (owned by P2 per phase7 D9, superseding the standalone-O5 plan).

### Changed — O2 ceremony-gated (its own line, explicit)

- **Bounded chromium render concurrency** (`0d0a67179`): `LIMITS_CHART_RENDER_CONCURRENCY` (default 2, effective clamp [1, 4]) + hard per-render timeout with awaited child kill is IN THE TREE but takes **LIVE effect only at the user's promote nonce ceremony** — this commission performs no promote. User-visible once live: concurrent chart renders may queue under saturation instead of stacking 150–400 MB chromium children.

### Docs

- **Operator runbook** `docs/runbooks/resource-cost-control.md` — reading `/resources` (all 8 endpoints with owning-phase landed/forward labels), honesty-column doctrine, the full knob-tuning table (grep-verified against the merged config), anomaly-shape glossary, the verified NO-OP ledger, and the systemd-bounds/swap/tripwire OOM-delta section.
- **Operator hygiene checklist** `docs/runbooks/resource-hygiene-operator-checklist.md` — O7's exact-command surface: systemd `MemoryHigh=7G`/`MemoryMax=8G` drop-in, swap (USER DECISION), dry-run-first pattern+age-gated test-DB cleanup, orphaned context7-mcp kill, demo-daemon keep/kill (USER DECISION), `MALLOC_ARENA_MAX` on the installed unit, O1 verification protocol. Operator-executed only — agents never execute any of it against live.

### Deferred

- **O6 — per-turn streaming projection**: deferred awaiting a per-turn `tracemalloc` snapshot as evidence first — the P6 profiling seam (`RESOURCE_MONITOR_PROFILING_ENABLED`) is its future evidence source; no speculative memory surgery without it.
- *(O5 was on the deferral ledger but is CLOSED — landed via P2's bash success-path exit-mark, see Changed above.)*

---

## [0.24.0] — 2026-10-19

### Added — DB-managed worker-pool sizing + agent settings tools (`settings-worker-slots`, merged to `latest` @ `50f809940`)

> **CHANGELOG (feature):** *Worker and chat-worker pool sizes are un-hardcoded and become managed runtime settings: env-settable (`LIMITS_WORKER_POOL_SIZE` / `LIMITS_CHAT_WORKER_POOL_SIZE`), DB-backed via the `app_settings` 4-tier resolver (DB > env > yaml > defaults), surfaced to agents through a new `settings` tool category (ari/leader), and mirrored by an honest FE capacity hint. No behavior change on a vanilla deployment — the shipped defaults (5 / 2) are now yaml shadow literals instead of code constants.*

- **Un-hardcoded pools + derived invoke cap** (`0da58a36a`) — `daemon/config.py` limits gain `worker_pool_size` / `chat_worker_pool_size` fields with yaml shadow literals; the invoke-parallelism cap derives from the resolved worker pool size instead of a parallel constant (seal re-pin accompanies the change).
- **Boot-robustness shadow literals [council F1]** (`93ff3427f`) — the two new `LIMITS_*` fields previously had NO yaml literal, so pydantic bound the env tier directly at `load_config()` and a malformed value (e.g. `LIMITS_WORKER_POOL_SIZE=abc`) hard-failed BOOT; the shadow literals restore the documented skip/fail-open resolver contract. Shipped `config.yaml` pool-size literals are pinned by test (`9ac9e417f`).
- **Agent-facing settings tool category** (`c98600ecd`, `20f6b6a24`) — a new `settings` tool category (read/write-gated API surface) exposed to `ari` and `leader`; the FE settings surface gains an honest capacity hint instead of a static number.
- **Test surface** — `tests/unit/tools/test_settings_tools.py` (+744 lines) plus registration-count pins updated across attestation/secrets/upgrade tool suites.

### Fixed — giter worktree fence template carries `POSTGRES_*` + `DAEMON_PORT` (`8e06eb30e`, merged to `latest` @ `f3507b7da`)

- The Giter worktree fence template (the `.env` written into newly fenced linked worktrees) now carries `POSTGRES_*` parts and `DAEMON_PORT` explicitly — previously an inherited-ambient-env gap could boot a worktree lane against the wrong database/port shape (the env-poison occ family). Mandatory keys are stamped into every new fenced worktree at creation time.

## [0.23.0] — 2026-10-18

### Added — agent-secrets P2: marker resolution seams + both-sides transcript scrub (`agent-secrets-p2` @ `79c658fda`)

> **CHANGELOG (feature):** *Second slice of the agent-secrets subsystem (design `.agents/shared/planning/agent-secrets/p2-architecture-recommendation.md`). The P1 mint-only marker `__ENS_SECRET__<id>__` becomes a RESOLVABLE reference and the both-sides transcript leak closes: stored secret values are replaced by their marker at every persistence write path, and plaintext exists ONLY in the consumer's env/args at the moment of use. Zero behavior change for agents that never touch secrets.*

- **Resolution seams (spawn/invoke-time, fail-closed)** — markers resolve to plaintext at the last moment, fresh from PG inside one transaction (SELECT → decrypt → `use_marker` audit row; no RAM plaintext anywhere, restart-durable by construction): the `bash` tool gains an optional `env` overlay (markers resolve for the child process only — a failing marker aborts the spawn with a typed envelope, never partial env), a proc subprocess env overlay (operator-injected, not LLM-visible), MCP stdio spawn points (warm pool + both cold spawns — stored config keeps its markers; resolution never persists plaintext into DB config), and opt-in `secret_typed_args` tool-param resolution (per-tool declared fields; undeclared tools unchanged — a registration slot, not a new category).
- **Both-sides persistence scrub** — stored values are replaced by their marker at three write sites: tool results (before they join live agent context), the checkpoint saver proxy (serialized tool-call args + results — live args stay intact for execution and retry), and enqueued message bodies (defense-in-depth). Idempotent under multi-pass scrubbing; markers themselves are never rewritten; retired secrets stay in the scrub set. Staleness-safe: new secrets become scrub-visible immediately (store event + 60s TTL backstop).
- **`use_marker` audit + `context` column** — one additive migration (`20261018_000001_secrets_audit_add_context.sql`, `secrets_audit.context`: `bash_env` / `mcp_spawn` / `tool_param` / `scrub`); P2 is the first emitter of the previously-reserved `use_marker` action (success AND rejection rows, stamped in the same transaction as the resolution they describe). Zero audit rows for secret-free agents.
- **`secret_store` marker-passthrough (D2 ruling)** — storing a value that already IS a valid marker returns the existing secret's `{id, name}` without re-wrapping: a pause/resume retry that re-invokes `secret_store` with the scrubbed (markerized) arg is an idempotent success instead of minting a secret-of-a-marker.
- **Typed error vocabulary (fail-closed everywhere)** — `secret_not_found` / `secret_marker_malformed` / `secret_resolver_store_unavailable` / `secret_fernet_key_mismatch` / `secret_cipher_unavailable` envelopes with an anti-differential message family (the `code` field is the only distinction — which id is live stays in the audit log); no seam ever spawns a child/server with literal markers or partial env. Retired secrets KEEP resolving (soft-retire = delist + audit, not revocation — D1 ruling).
- **Do-not-touch lanes byte-unwired (static-audit pinned)** — `db_connections` Fernet, KMS-Lite LANE-1/2, and the `ens_env_read` BYOK lane contain zero references to the new resolver; `build_pooled_stdio_config` keeps returning stored config (spawn-point resolution only).

---

## [0.22.0] — 2026-10-18

### Added — public passcode lane for live views (`liveview-passcode-1`, branch `feature/live-view-passcode` @ `6cf3dbcb6`, merged to `latest` @ `09d4c9490`)

> **CHANGELOG (feature disclosure):** *Live views gain a narrow unauthenticated public lane — passcode-protected sharing via ``/views/public/{root}/{rel}`` with daemon-side passcode enforcement as the CANONICAL gate; proxies are pure passthrough (no coupling to external proxy mechanics). Two-state proxy compatibility (user ruling 2026-10-17): State A (external door.ensem.dev OAuth2 middle server) and State B (in-house OAuth2/OIDC module) both keep the public namespace exempt — operator migration runbook at ``docs/runbooks/live-view-passcode-deployment.md``. The existing OAuth-authenticated ``/views/*`` lane is unchanged.*

- **6-char alnum passcodes; `view_link` ALWAYS returns the passcode** (`daemon/tools/live_views.py`) — minting is idempotent per `(root_name, rel_path)` (first-store-wins: re-mint returns the existing row, never clears an active lock); the link is self-contained for sharing.
- **`view_passcode` tables** (`daemon/migrations/versions/20261017_193816_create_live_view_passcode_tables.sql`, one-file-two-tables per the secrets-P1 precedent): `live_view_passcodes` — Fernet `wrapped_passcode` BLOB via `SYSTEM_ENCRYPTION_KEY` (NO plaintext at rest), UUID4 immutable handles, `UNIQUE(root_name, rel_path)`; + append-only `live_view_passcode_audit`.
- **10-strike durable lockout** (`daemon/services/view_passcode_service.py`, `daemon/repositories/view_passcodes/`) — ROW-level (locking one file never takes out a root), survives daemon restart; wrong-code attempts are counted durably.
- **Public-lane router + interstitial pages + tests** (`daemon/routers/live_views.py`, `daemon/services/view_passcode_pages.py`; suites: public-lane router tests, service/tool tests, migration index-parity, golden direct-lane envelope pin).

### Changed — purpose-id family defaults extended (`purpose-model-defaults`, branch `feature/purpose-model-defaults` @ `c3fabc1d3`)

> **CHANGELOG (feature disclosure):** *The shipped `OPENAI_SELECTABLE_MODELS` default tuple is extended from the prior 4-element form (`agentic,coding,coding2,vision`) to the **6-element** form `agentic,coding,coding2,vision,img-gen,decision` — `daemon/config.py::_ALLOWED_MODELS_DEFAULT` is the single source of truth, `config.yaml` inlines the same list at the interpolation site, and a consistency pin test fails if the two ever drift apart. The image-generation tool (`generate_image`, the `image-gen` privileged tool category) flips from **fail-closed-by-default** to **LIVE-by-default** whenever `OPENAI_BASE_URL` + `OPENAI_API_KEY` resolve — model fallback uses the `img-gen` purpose-id (proxy resolves purpose → real provider/model+credentials); base/key unresolvable ⇒ `image_gen_not_configured` envelope. The fail-closed gate now operates only on base/key resolution, never on model resolution. No new env var is required; containment of who-can-call is the per-agent `image-gen` tool allow in each agent's `meta.json` (six consumer agents granted today; `critic` NOT granted).*

- **Two new purpose-id defaults.** `img-gen` and `decision` join the shipped `OPENAI_SELECTABLE_MODELS` tuple. `img-gen` is the purpose-id for the new image-generation tool family (proxy resolves `img-gen` → real provider/model/credentials); `decision` is reserved for the decision-purpose consumer family (mirrored in `daemon/config.py::_ALLOWED_MODELS_DEFAULT`, no current consumer reads `DECISION_MODEL` directly — see the `image-gen/decision` block at the bottom of `.env.example` and `.env.prod.example`). The default-applied startup WARNING (`daemon/config.py::warn_default_allowed_models_applied`) now names the 6-element list, including a sentence per purpose-id so operators see what each entry covers. The two-source-of-truth consistency pin (`TestDefaultConsistencyPin.test_yaml_literal_matches_constant`) still fails loudly on drift.
- **LIVE-by-default flip for image-gen.** Before this change the `generate_image` tool fail-closed whenever `IMAGE_GEN_BASE_URL` / `IMAGE_GEN_API_KEY` were unset — production code emitted `image_gen_not_configured` on a vanilla daemon with only the main `OPENAI_*` env vars set. Now the dedicated knobs *fall back* to their `OPENAI_*` siblings (same proxy lane, same key — never minted), the model fallback uses the `img-gen` purpose-id (NEVER `OPENAI_MODEL` — the 2026-10-07 occ-3 wrong-model class is prevented by construction; pinned by `TestUnsetModelFallsBackToImgGenPurposeId` + `TestNeverReadsOpenaiModel` in `tests/unit/tools/test_image_gen_tool.py`), and the only fail-closed path is `IMAGE_GEN_BASE_URL` / `OPENAI_BASE_URL` and `IMAGE_GEN_API_KEY` / `OPENAI_API_KEY` resolution (all three states — UNSET, EMPTY, WHITESPACE-ONLY — pinned by parametrized `test_unresolvable_base_fails_closed` + `test_unresolvable_api_key_fails_closed` arms). Whitespace around a set value is stripped; whitespace-only is treated as unset.
- **Allowed-models tuple extension.** `daemon/config.py::_ALLOWED_MODELS_DEFAULT` is now `("agentic", "coding", "coding2", "vision", "img-gen", "decision")` (byte-equal to the `config.yaml:325` interpolation literal). Strict-when-set semantics unchanged: an explicit list without the new ids drops the corresponding spawn override for the lifetime of the deployment (no `[NOTE]` + WARNING fallback path includes the missing id). **`OPENAI_SELECTABLE_MODELS` footgun re-stated:** explicit lists MUST include `vision`, `img-gen`, and `decision` to preserve the defaults' spawn-override coverage — `README.md` and `docs/setup.md` both carry the same one-clause operator warning.
- **Drift pin.** The `TestDefaultConsistencyPin.test_yaml_literal_matches_constant` test parses `config.yaml` at test time and asserts byte-equality between the YAML interpolation literal and the Python constant; runs on every test invocation; fails loudly on any future drift between the two homes of the default.
- **Operator note.** Operators pinning an explicit list (the strict-when-set-by-design semantics from `sel-default-20260927`) should add `img-gen` and `decision` to the list to preserve those spawn overrides; otherwise the image-generation tool's purpose-id resolution still works (it reads its own knobs), but `spawn_instance(model="img-gen")` and `spawn_instance(model="decision")` calls will fall back with the legacy WARNING. The default-applied WARNING still fires once per process when neither env var is set — set `OPENAI_SELECTABLE_MODELS` explicitly (even to the current default) to silence it.

---

## [0.21.0] — 2026-10-17

### Added — agent-secrets P1: in-core secret store + `secrets` privileged tool category (`agent-secrets-p1` @ `06b2886e2`, merged to `latest` @ `e4e4f304`)

> **CHANGELOG (feature release):** *First slice of the agent-secrets subsystem (plan `f11965039`, `.agents/shared/planning/agent-secrets/`). v1 is feature-first per user ruling 2026-10-17: durable agent-usable secrets with autonomy-first semantics (secret-given = trusted for autonomous use — zero runtime questions), exact-match scrub containment, and private material that NEVER crosses the tool-result boundary. Option 3 architecture: in-process `SecretService` inside the core (not a tier-2/3 plugin adapter), PG-backed with Fernet encryption reusing `SYSTEM_ENCRYPTION_KEY` (rotation-coupling documented at the cipher seam — a future key rotation MUST re-encrypt `secrets.wrapped_secret` alongside `db_connections` credentials).*

- **SecretService + SecretCipher** (`daemon/services/secret_service.py`) — in-process store facade; Fernet-wrapped values (`wrapped_secret` BYTEA/BLOB), UUID4 immutable handles, soft-retire tombstones (`retired_at` + partial index on active rows), `name` UNIQUE per row.
- **Schema** — `daemon/migrations/versions/20261017_000001_create_secrets_tables.sql` (SQLite runner) + `daemon/repositories/secrets/models.py` (SQLModel canonical for PG `create_all`): `secrets` + append-only `secrets_audit`. UP section purely additive (CREATE ×4, idempotent IF NOT EXISTS); audit rows stamped inside the same `engine.begin()` transaction as the mutation (prompt_versions Phase-A precedent). Index-parity test extends the `test_prompt_versions_index_parity` pattern (`tests/migration/test_secrets_index_parity.py`).
- **`secrets` privileged tool category (#7 — sextet → septet)** with 6 FLAT snake_case tools (`daemon/tools/secrets_tools.py`, registered `_tool_registry.py`): `secret_generate_ssh_keypair` (OpenSSH-parity fingerprint: hashes the 51-byte wire blob), `secret_generate_api_token` (length-cap + token-boundary guard), `secret_store`, `secret_list`, `secret_read_public` (pubkey-only rule: private material never returned), `secret_retire`.
- **Marker scheme `__ENS_SECRET__<secret_id>__`** — lexically/regex-distinct from both KMS-Lite lanes (`__KMS_REF__…`, `__KMS_ENV__…`, untouched); v1 containment = registry-driven exact-match scrub of stored values from tool results (shape-pattern redaction spine deferred to improve-phase per feature-first ruling).
- **Day-one allow-list** (Q2 ruling): `worker` / `tester` / `leader` / `ari` gain the `secrets` category via per-agent `tools.allow` entries; access vehicle is per-agent opt-in, `TOOLS_REQUIRED` gating unchanged.
- **Test evidence** — tester verdict PASS-with-preexisting 187/187 @ `06b2886e2` (16 workers; 4/4 invariant probes: confinement/gating/marker/real-seam boot; mutation-verified pins incl. PB-F1 error-envelope family and concurrent-mint; PG lanes on throwaway `ens_t_*` roles/DBs with ambient live-DB fence); test-review 4 items landed with poison-proof fence evidence; tidier 4 pre-merge items landed; governor CONFIRMED-APPROVED-FOR-MERGE (production, 2 rounds).

---

## [0.20.4] — 2026-10-17

### Added — live-view mermaid rendering + MD rich-content + responsive design (`feature/liveview-mermaid` @ `c37fbec7d`, merged to `latest` @ `dd1dd88dd`)

> **CHANGELOG (feature release):** *Live-view subsystem gains client-side mermaid rendering for ``.mmd`` / ``.mermaid`` files (case-insensitive) + ``mermaid`` fenced code blocks inside ``.md`` files; vendored ``mermaid.min.js`` 12.1.0 (the major that the charter lane's ``mmdc-v12`` renders with, so in-browser SVGs and charter-rendered PNGs agree on syntax + theme); responsive mobile-first CSS for both wrappers (fluid layout, scrollable diagram container, touch-friendly tap targets). Vendored asset serves from ``/views/assets/mermaid/mermaid.min.js`` (same /views auth/OAuth-proxy gate as the rest of the subsystem — no CDN). Standard MD set (headings, lists, code, links, images) unchanged; GFM tables work via the existing marked 12 ``gfm: true`` default. Per-file wrapper selection: ``.md`` files WITHOUT mermaid fences keep the pre-feature wrapper byte-identical; files WITH fences get the mermaid-aware variant.*

- **Vendored mermaid.js asset** (`mermaid.min.js` 12.1.0, IIFE bundle, ~5.24 MiB) at `daemon/services/live_views/assets/mermaid/mermaid.min.js` (sha256 `6484afc32872a3aa16cac9a76ba1816a1ed4cc870a6593cc2e17757750f518b2`, W3C SRI `sha256-ZISvwyhyo6oWysmna6GBah7UzIcKZZPMLhd1d1D1GLI=`). Provenance + per-byte verification documented in `daemon/services/live_views/assets/mermaid/PROVENANCE.md` and `SHA256SUMS`. Asset is re-verified on every request via `_verify_vendored_mermaid_sha256` — a corrupted/missing on-disk asset fails closed (HTTP 500 + operator log line).
- **Vendored asset endpoint** at `/views/assets/mermaid/mermaid.min.js` (GET + HEAD). Mounted on the same `live_views` router as the rest of `/views/*` so it rides the same auth/OAuth-proxy gate. `Content-Type: application/javascript; charset=utf-8` + standard hardening headers (nosniff, cache-control).
- **Fix-pack amendment (reviewer-approved, same branch):** asset serving is memoised read+sha256 ONCE per `(st_mtime_ns, st_size)` file version and now serves a strong `ETag` with `If-None-Match → 304` on GET+HEAD (`Cache-Control` stays `private, max-age=60` — revalidation is the mechanism, no `immutable`/long max-age since the URL has no version segment) + a `default-src 'none'` document-CSP on the asset endpoint; fail-closed hash verification unchanged. `PROVENANCE.md` gains `Retrieved:` + `License: MIT` sections + bundled MIT `LICENSE.txt` + sha256-family note; stale raw-param docstring and mermaid-variant CSP comment corrected.
- **Fix-pack amendment (tester must-fix, same branch)**: `.mmd` wrapper CSP `style-src` drops the nonce (was `'self' 'unsafe-inline' 'nonce-{nonce}'`) → now `'self' 'unsafe-inline'`. Per CSP3, when a directive contains both `'nonce-X'` and `'unsafe-inline'` browsers IGNORE `'unsafe-inline'` and require nonce matches — mermaid's runtime-applied inline `style="..."` attrs on SVG nodes have no element-level nonce, so the prior posture silently black-filled every SVG. The inline `<style>` element in the wrapper HTML loses its `nonce` attribute (unused; `<script>` nonces unchanged). `securityLevel: 'strict'` and the script policy (`script-src 'self' 'nonce-{nonce}'`, no `'unsafe-inline'`) are untouched. Test pins the new style-src shape (must include `'unsafe-inline'`, must NOT carry a nonce). **Same fix applied at the second site `_MARKDOWN_MERMAID_CSP_TEMPLATE`** (mermaid-aware MD wrapper, where mermaid-fence rendering carries the same risk): `style-src` drops the nonce; script-src keeps the jsdelivr CDN allowlist + per-request nonce (marked/DOMPurify still CDN-loaded); inline `<style>` loses its `nonce` attr; a new test (`test_md_with_mermaid_fence_csp_style_src_allows_unsafe_inline_and_no_nonce`) pins script-src unchanged and style-src posture. `_MARKDOWN_CSP_TEMPLATE` (no-fence MD wrapper) keeps the prior posture intentionally — no mermaid runtime on that path means no dynamic inline styles are applied, so the CSP3 downgrade is benign in practice (flagged in the dispatch sweep). MD templates (both no-fence `_MARKDOWN_WRAPPER_HTML` and mermaid-aware `_MARKDOWN_MERMAID_WRAPPER_HTML`) gain one-line CSS containment for mobile: `article { overflow-x: auto }` — wide GFM tables, long code lines, and wide images now scroll inside the article instead of breaking page width at 390 px (mobile is a PRIMARY device). CSS delta is two lines (one per template); `pre` already had `overflow-x: auto`. The `test_md_without_mermaid_fence_byte_identical_to_pre_phase3` test does not pin bytes (despite its name — it asserts vendored-asset/SRI absence + marked+DOMPurify CDN presence + `mermaid.run` absence), so no re-baseline was needed.
- **``.mmd`` / ``.mermaid`` wrapper** (root-agnostic interception in the shared serving seam — any registered root gets it for free). WITHOUT `?raw=1` returns a responsive HTML wrapper page that fetches the raw source from the SAME URL + `?raw=1`, loads the vendored mermaid asset, initializes mermaid with `securityLevel: 'strict'`, and renders client-side. WITH `?raw=1` returns the raw bytes with sane MIME (`text/plain; charset=utf-8`) — identical to pre-feature raw serving.
- **MD renderer extension** for ``mermaid`` fenced code blocks (Phase 3 extension of `_render_markdown_wrapper`). A ``.md`` with ``mermaid`` fences (backtick or tilde) loads the vendored asset + calls `mermaid.run({nodes: [...]})` after marked.parse + DOMPurify.sanitize; ``.md`` files WITHOUT mermaid fences keep the pre-feature wrapper byte-identical (no vendored asset fetch, no CSP change). The DOM walk rewrites ``pre code.language-mermaid`` → ``pre.mermaid`` before invoking mermaid.run.
- **Responsive CSS** for both wrappers: viewport meta tag, fluid layout (`max-width: 100%`), horizontally-scrollable diagram container (`overflow-x: auto`, `-webkit-overflow-scrolling: touch`, `touch-action: pan-x pan-y`), touch-friendly tap targets (min 32x32 on the ``view raw`` link), narrow-viewport media query for `.md` (`max-width: 600px`). Mobile-primary consumer posture preserved.
- **Strict CSP on the mermaid wrapper**: NO external CDN origins for scripts (the vendored asset is served from `self`); only `self` + per-request nonce in `script-src`. The markdown wrapper's existing CDN-marked + DOMPurify allowlist is preserved (vendoring those is out of scope).
- **`ensemble.spec` datas entry** for the vendored asset — `('daemon/services/live_views/assets', 'daemon/services/live_views/assets')`. PyInstaller frozen-binary build verified the asset is present at `_MEIPASS/daemon/services/live_views/assets/mermaid/mermaid.min.js` with byte-identical SHA-256 to the source.
- **Audit item: relative image refs in `.md`**: marked v12 does NOT resolve relative image refs to the `/views/<root>/<rel>` URL by default (the rendered `<img src="...">` carries the raw relative path). This is pre-feature behavior; the wrapper does not rewrite relative refs because that would require server-side parsing of the markdown to find image sources, and the file's container directory isn't a canonical URL anyway (the URL the wrapper was loaded from IS the canonical path). Report: relative-image-ref behavior unchanged from pre-feature; the same constraint applies to the markdown renderer generally and is out of scope here.
- **Tests** (`tests/unit/routers/test_live_views_mermaid.py` 32 cases + 7 new mermaid-fence cases appended to `tests/unit/routers/test_live_views_markdown.py`): wrapper content-type/headers, vendored asset URL/SRI/HEAD/byte-identical, root-agnosticism across two registered roots, MD mermaid-fence (backtick + tilde) → vendored asset fetch + `mermaid.run`, MD without mermaid fences → byte-identical pre-feature wrapper, GFM tables alongside mermaid fences, malicious-payload escaping, viewport meta, extension-not-allowed uniform 404, asset endpoint `Content-Type: application/javascript`, all 343 pre-existing live_views tests pass byte-identical.

### Added — image generation: `generate_image` native tool + `ens-img:image-gen` marker family + FE lightbox (merge @ `772ca92b9`)

> **CHANGELOG (feature release):** *Native image generation ships as a first-class tool lane: `generate_image` (category `image-gen`) calls the llmproxy `/v1/image_generation` endpoint with purpose-bound `IMAGE_GEN_*` env knobs and fail-closed error envelopes; results persist into the `tmp_images` substrate and reach chat sources as native attachments via a generalized `ens-img` marker family (`<!-- ens-img:image-gen:<id> -->`), with a frontend scanner that inlines generated images in the chat transcript (comment-node AM11 pattern) behind a lightbox with text-fallback.*

- **`generate_image` native tool** (`daemon/tools/image_gen.py`, `ad196b152`): category `image-gen`, purpose-bound env (`IMAGE_GEN_*` knobs documented in `.env.example`), fail-closed envelopes; tool-registry category wiring (`_tool_registry.py`).
- **Marker-family generalization** (`daemon/sources/dispatcher.py`, `b1802fe07`): the chart-render marker mechanism generalized to a family — `ens-img:image-gen:<id>` extraction on both seams (chat dispatch + web/API), delete-after-delivery, web-leg resolution; dispatcher SHA baseline re-sealed (`9c7048401`).
- **FE lightbox** (`ens-img-marker.ts` + `chat-interface.component.ts`, `1a1555b3c`): comment-node inline image scanner (AM11), lightbox viewer, graceful fallback.
- **Agent surface** (`daa50ff76`): image-gen allowlist token + prompt-note sections across agent `meta.json`/`tools_note.md` + prompt-artifact baseline regen.
- **Tests + review hardening**: 86-case unit pack (`c054946eb`); marker-family extraction tests; dispatcher integration harness (both seams, delete-after-delivery, web leg); lane A/B runner with 5-image budget; council review NEEDS-FIXES + frozen-tuple byte-compat pins; tester phase-4 certification (`8c54dae43`).

### Added — Computer Use MCP built-in server + kill-switch gate + version-pin policy (merge @ `eb8a0db1b`, follow-up `b6d1d7a82`)

> **CHANGELOG (feature release):** *Computer Use becomes a built-in MCP server (`daemon/mcp/builtin_servers/computer_use.py`) launched via pinned npx args, gated by a kill-switch check in `preload_mcp_tools` (closes the post-boot flip cold-spawn hole), with cross-platform operator docs. A `mcps-client remote-hands` design proposal lands as docs.*

- **Built-in CU server** (`cdc9e8633`): builtin server + `tool_adapter`/`mcp_service`/`routers/mcp_servers` wiring + privilege-stamp fix + D7 test-connection guard.
- **S1 kill-switch gate** (`5ab043122`): `preload_mcp_tools` gate — no cold-spawn after post-boot flips.
- **S5 version-pin policy** (`3f3b1acf0`): D7 test-connection guard pin-matched via shared `CU_NPX_ARGS`; S2 docstring truth-fix (`is_available()` is a 3-gate AND).
- **Docs + tests**: per-OS operator sections (`docs/mcp-computer-use-server.md`); `docs/mcps-client-remote-hands.md` proposal; tester verification cycle + TCC lessons (`8d293bd86`).

### Fixed — maintenance UI vacuum-ungate: checkpoint-cleanup wizard Continue no longer blocked on zero-reclaimable dry run (fix @ `31bedca78`, certification @ `f2dd8965b`, merged @ `0972b4a31`)

> **CHANGELOG (fix release):** *The maintenance console's checkpoint-cleanup wizard no longer blocks Continue at step 2 (dry-run review) when the dry run projects ZERO reclaimable bytes — zero-reclaimable is a legitimate projection and Continue proceeds. Certified by zero-reclaimable e2e legs (w8/w9) + a mixed-projection edge pin.*

- **Ungate** (`31bedca78`): checkpoint-cleanup component — step-2 Continue enabled on a zero-reclaimable dry-run projection (component + spec).
- **Certification** (`f2dd8965b`): zero-reclaimable e2e legs (w8/w9), mixed-projection edge pin, stale comment fix, results+packs ledger.

---

## [0.20.3] — 2026-10-14

### Added — agent-prompt immutability: immutable agent .md templates + DB versioned prompt overrides + approval workflow (`feature/agent-prompt-immutability` @ `9003cd765`, merged to `latest` @ `27d2452a7`)

> **CHANGELOG (feature release):** *Agent prompt artifacts (`soul.md` / `rule.md` / `workflow.md` / `tools_note.md` / `skill-set.yaml` / `skills-template/*`) become IMMUTABLE in-tree templates — in-flight edits redirect into a DB-backed version store (`prompt_versions` + `prompt_audit_events`) with an approval workflow and a CORE/MEMORY approval-scope split: CORE artifacts submit versioned drafts for approval, while MEMORY (`memory.md` + memory carve-outs) keeps direct writes. `inner_soul` soul/workflow/user rewrites now compose on the effective chain and submit prompt-version DB drafts; `agent_mother.agent_modify` is rewired to DB submission (`modifiable_files` shrinks to `[memory.md]`). A Persona UI exposes the version/approval estate, and predefined agents auto-reset to their template baseline on drift (Ud#5B). A generated 156-artifact prompt-artifact baseline + read-only stage.sh drift leg + boot-WARN alarm protect the tree; agent .md files in live installs are never written directly.*

- **Resolution core + storage**: `PromptVersion` / `PromptAuditEvent` SQLModel + checksummed additive migration; `PromptVersionRepository` (13 sync methods + `create_and_submit`) and `PromptVersionService` thin async facade wired into manager + API; loader hook + cache invalidation + drift tests; per-key `pg_advisory_xact_lock` serialization for prompt-version writers (R3).
- **Approval workflow + REST surface**: 12-endpoint `/api/prompts` family incl. PATCH/DELETE/pending-count; 5 minted `prompts:*` scopes with scope/class manifest cages; approval state machine with typed transitions (`pending_approval→draft` is the only retract lane); audit trail with UPDATED/DELETED enum + allowlist-split filters.
- **inner_soul rewrite + auto-reset protocol**: soul/workflow/user → prompt-version DB drafts (memory carve-outs unchanged; storage-key normalization for `access_memory` round-trip); predefined-agent auto-reset to template baseline (Ud#5B); versioned-prompt-artifact immutability guard (T9a) + `agent_mother.modifiable_files` → `[memory.md]` (T9b).
- **Persona UI** (Phase C P1+P1.5): version/approval console surface; 188 persona-memory files swept into `legacy/` per user directive 2026-10-14.
- **Custom-agent lifecycle**: `custom_agent_configs` table + repo + factory; POST/GET/DELETE lifecycle API with Pydantic body validation; hybrid registry (file-scan ∪ `custom_agent_configs`); spawn-path threading `is_custom_agent=True` end-to-end.
- **Drift protection** (T13/S9): prompt-artifact drift core + committed 156-artifact baseline; read-only stage.sh drift leg (non-blocking); boot WARN on baseline drift.

### Fixed — watcher-loss NEW variant RCA: ghost-descendant liveness poisoning + self-referential WC strand (`feature/watcher-loss-terminal-strand` @ `90813a009`, merged to `latest` @ `4ebd7f2f1`; RCA incident `b6e24d78`, receipt `6fc156f3`)

> **CHANGELOG (fix release):** *Closes the watcher-loss NEW-variant RCA — a ghost instance under a terminal parent held its emission gate open, wedging the strand as a self-referential WC (watch-child) loop with no re-arm and silently stranding missions. Four-part fix: strand-aware liveness walk (terminal-ancestry orphans — ghost descendants — are excluded from liveness and can no longer hold missions), MissionStrandHealer (single-invocation heal sweep + event-driven downgrade hand-off, per-root heal lock), pre-stamped recursive liveness eval (stamp→downgrade churn eliminated), and wedge-pass cooldown re-arm on the WC watchdog (a re-parking wake re-fires). Supersedes the F14 nothing-re-fires class. Live heal at merge: 1 wedged mission healed, straggler terminated, final wake delivered as one user paste.*

- **Strand-aware liveness walk** (`a05ef5903`): ghost-descendant liveness-poisoning exclusion — terminal-ancestry orphans cannot hold missions.
- **MissionStrandHealer** (`0ec93ea9f`): single-invocation heal sweep + event-driven downgrade hand-off; shared strand race-guard + read-side age mirror + per-root heal lock (`e4bc31387`).
- **Pre-stamp liveness eval** (`654d6cc9d`): recursive evaluation stamped before downgrade — stamp→downgrade churn eliminated.
- **Wedge-pass cooldown re-arm** (`02ec363f3`): a re-parking wake on the WC watchdog re-fires instead of dying silently (DELTA 2).
- **Test wall**: RED harness terminal-strand wedge repro; regression pack (epoch pin, lease inertness, ACL residue-zero, backstop reachability, lane adjudication); age-mirror contract + true-concurrent heal pins; commission-mandated gap tests (scenario-3 conjunct, healer fail-closed probes, idempotency edges); tester final gate + delta re-gate PASS — 16 commits, +4462/−26.

## [0.20.2] — 2026-10-13

### Changed — agent-base v2 migration: base agents = copy of [v2] agents; opencode stack (incl. session/API coding-worker lane + comm service) retired to legacy/ (`feature/agent-base-v2` @ `a9d8aa860`, merged to `latest` @ `abeb66023`)

> **CHANGELOG (consolidation migration):** *The v2 agent prompts are promoted to base — `agents/developer`, `agents/reviewer`, `agents/planner`, `agents/tidier`, `agents/approver` become byte-identical copies of their `[v2]` counterparts (both kept; `[v2]` dirs untouched, so existing instances and ensembles notice nothing). The opencode-era base agents plus the full opencode stack — including the opencode session/API coding-worker lane and its comm service — are archived under `legacy/` (copy-then-verify sever) and severed from the daemon; the active tree is opencode-free. No DB migrations; rides the fast-upgrade pipeline (stage.sh manifest machinery self-adapts — `agents_tree_sha256` / `agents_manifest` recompute automatically).*

- **Phase A — legacy archive.** opencode-era `agents/developer`, `agents/reviewer`, `agents/planner`, `agents/tidier`, `agents/approver` (the v1 base) plus the opencode comm service were copy-verified into `legacy/` (root-level legacy source dir). Pre-mission and post-mission per-dir sorted sha256 manifests re-verified at mission end — archive intact.
- **Phase B — base := v2 copy.** `agents/developer`, `agents/reviewer`, `agents/planner`, `agents/tidier`, `agents/approver` (the base, NOT the `[v2]` dirs) were replaced byte-for-byte with the content of their matching `[v2]` dirs. `version` in each base meta.json now reads `"2.0.0"`. v2 dirs untouched and remain the live operational lane; existing instances + ensembles notice NOTHING (v2 checksum invariance: pre == post).
- **Phase C — opencode excision.** daemon code paths that wired the opencode service were removed (tier-1 wiring severance → full-stack source-tree removal, `2e3bf2b2a` → `7b0a102c3`); opencode-specific tests and historical docs archived to `legacy/`. `default_agent_versions` runtime value unchanged (verified via read-only `GET /api/settings/default-agent-versions`).
- **Phase D — references + docs refresh.** `docs/agents.md` §2/§3/§3.4/§3.5/§7, `docs/skill-evolution.md` example, `docs/agent-prompt-writing-guide.md` §9 refreshed to describe v2 reality. Active-tree guidance docs (`testing-guide.md`, `docs/mcp-integration.md`) updated to drop retired `OpenCode server` / `OpenCode configuration` phrasing. `docs/mcp-kb-usage.md` verified false positive (documents upstream `sst/opencode`, not our service) — UNTOUCHED. Drift implications (base is now a frozen mirror of v2) noted for maintainers; not solved in this mission. Full docs-consistency sweep and R10 allowlist committed at `evidence/docs-consistency-sweep.md` + `evidence/r10-allowlist.md`.
- **Phase E — verification evidence.** Per-dir sha256 manifests prove v2 zero-touch (pre == post), base==v2 (per-agent diff empty), legacy/ archive intact, full test wall green, fenced dev-lane boot-scan clean, `default_agent_versions` runtime invariant. Evidence committed at `.agents/shared/planning/agent-base-v2/evidence/`.
- **Security hygiene folded into the merge** (`84e9c54aa`): leaked-key redaction + env-family scrub + fail-closed secret-scan gate (S-1..S-3, EXP-1..EXP-5), with the scan script + output committed as Phase E evidence.

_Mission gates: 18/18 DoD, R10 gate green. Migration rides the promote ceremony via the fast pipeline; stage.sh manifest machinery self-adapts (`agents_tree_sha256` / `agents_manifest` recompute automatically)._

## [0.20.1] — 2026-10-13

> **Backfill note:** no CHANGELOG section was cut at release time (cosmetic debt flagged at the v0.20.2 cut). Minimal pointer entry — full per-commit detail in `git log v0.20.0..v0.20.1`; tag annotation: *"v0.20.1: upgrade-speed-overhaul maiden-promote vehicle (merged @ `885a19d4f`)"*.

### Changed — upgrade-speed overhaul: interactive VACUUM FULL escalation + maintenance-console tabs (`merged @ 885a19d4f`)

- **Maintenance console:** tab shell (sticky tab bar, lazy-mounted tabs) + interactive VACUUM FULL escalation after the destructive prune, guarded by schema/engine/headroom/ENOSPC checks with a pgcode-presence-first discriminator.
- **Protection layers:** version-control host armor (L3 snapshots, L4 tree-loss alert, L1 arm runbook) and Layer-1 ownership separation — HOME-shape-tolerant install-root resolution, executor uid pinning, wrapper allowlist enumeration, realpath traversal hardening, unconditional owner-invoker refusal.
- **Upgrade lane:** council remediation round — 8 criticals + behavioral pins + scrubbed re-adjudication.

## [0.20.0] — 2026-10-12

> **Consolidation note:** v0.18.4 and v0.18.5 shipped via tag annotations without CHANGELOG sections; the entries that accumulated under [Unreleased] during that window (spawn tooling consolidation, dry-run projection v3.2, the `/api/snapshots` read surface + deprecation, and the tool-call pairing full-history heal) technically shipped in those tags and are carried here with per-entry attribution. This section also documents the five lanes merged between `v0.18.5` and this tag (`a5f75df11`): OAuth2 authentication, blob-prune default-on, DB vacuum maintenance, the usage-limit watcher silent-loss fix, and the checkpoint-cleanup wizard navigation fix.

### Added — OAuth2 authentication: OIDC browser sessions + static bearer lane (default-OFF) (`feature/oauth2-auth`, merge `256631d86`; audit branch `origin/feature/oauth2-auth` @ `c4ad992c9`)

> **CHANGELOG (feature release):** *Optional OAuth2/OIDC authentication for the daemon — browser sessions via an external IdP (Auth Code + PKCE, server-side PG/SQLite-backed sessions) plus a static-bearer lane for machine clients (operator-minted CLI, hash-only storage, closed 14-scope taxonomy). DEFAULT-OFF: with `ENSEMBLE_AUTH_ENABLED` unset the build is behaviorally inert — the middleware and auth routes are conditionally registered, and the full P5 estate (auth-ON + auth-OFF fixtures) proves zero disruption to existing consumers. Enabling is a pure operator config+restart act documented in `docs/runbooks/oauth2-auth.md`. Consumer compat: 0 BLOCKED / 0 code change — module-lane endpoints (webhook ingest, MCP-KB mounts) sit beyond OAuth2 with their own per-module keys and are unchanged whether auth is OFF or ON (lane-isolated per D19/D20); ZERO OAuth2 config delta for existing deployments.*

- **Auth config + boot preflight (Phase 1)** — `AuthConfig` BaseSettings section (23 `ENSEMBLE_AUTH_*` env vars, unknown-name refusal), static misconfiguration enumeration at boot preflight with fail-fast exit 78 BEFORE port bind (enabled-without-credentials, HTTPS/Cookie-consistency, SameSite pairing, TTL bounds, and the CORS guard: auth-ON + wildcard origins + credentials + empty `ENSEMBLE_AUTH_ALLOWED_ORIGINS` refuses to boot — naming explicit origins is REQUIRED for auth-ON).
- **Session store + OAuth client (Phase 2)** — `auth_sessions` / `auth_states` / `auth_bearer_tokens` / `auth_bootstrap_consumption` tables via checksummed additive migrations (inert on both PG and SQLite), repository with CAS semantics, TTL sweepers (`SKIP LOCKED` + idempotent deletes — dual-instance same-DB safe, no coordination needed), and `OAuthClient` (discovery cache, JWKS cache + kid-miss forced refetch, ID-token validation).
- **Middleware + auth routes + protection matrix (Phase 3)** — `AuthMiddleware` (conditionally registered, route-metadata-derived three-class path sort: public / module-lane / oauth2-protected, derived set logged at startup), auth routes (`/api/auth/login`, `/callback`, `/logout`, `/session`, `/me`), redirect-URI resolution chain with operator overrides, FR-24 401-vs-302 contract (browser 302 with `return_to`; machine 401 + `WWW-Authenticate`), `503 LOGIN_NOT_CONFIGURED` / `503 IDP_UNREACHABLE` / `400 STATE_REPLAYED` failure codes, readiness `auth_dependency_status` sub-field (verdict never flips), Origin-guard CSRF predicate for browser-lane state changes.
- **Machine-bearer lane (Phase 4)** — `python -m daemon.auth.cli issue-token|revoke` (`--ttl` integer seconds; plaintext printed ONCE; `sha256` persisted; one-shot `--bootstrap` first-admin mint with sentinel-row anti-replay + runbook env-var removal step), `@require_scope` decorators per route family with a router-mount scope-declaration regression cage (census pinned at `daemon/api.py:3385-3449`; the cage test is the authority).
- **Test estate (Phase 5)** — fake OIDC provider (in-process ASGI, no Docker) + dual fixture estates (`tests/helpers/auth_fixture.py` + `FakeOidcStub` MockTransport for unit/integration; `tests/fakes/fake_oidc_provider.py` + `tests/conftest_auth.py` ASGI for e2e), 4-scenario lifecycle e2e, auth health-probe canary, perf smoke, module-lane isolation + cross-lane negative matrix, reserved-seam cages — 110 passed + 1 skip (P5 estate) + 44+1 merge-gate riders; boot-e2e canaries verified UNMODIFIED (zero diff) and green against an auth-ON daemon.
- **Line-drift correction note:** the plan set's pre-existing line-number drift (e.g. `jobs_crud.py:275-278` → `:595`) was corrected in the planning documents only — no code change in this PR.
- **R3 follow-up ticket (filed-not-closed):** auth does NOT close the forge-source lane — a stolen `jobs:write` bearer can still forge `source=api` (`daemon/routers/jobs_crud.py:595` client-supplied source; hard-coded `"api"` at `daemon/routers/messages.py:691`). Tracked as project critical note `257488dc-c0b1-42d4-8581-f97cb4d55f72` (2026-10-11); fix = derive source from `AuthContext.subject` when auth is ON. Ships as a filed follow-up, deliberately not closed by this feature.
- **Operator docs:** `docs/runbooks/oauth2-auth.md` — enable procedure, default-OFF verification walkthrough, token mint + rotation, CORS notes, failure-mode troubleshooting, module-lane key-management annex. Rollout checklist: `.agents/shared/planning/oauth2-auth/rollout-verification.md`.

### Changed — Checkpoint blob prune is destructive-by-default; LIMIT-batching hardening (`feature/blob-prune-default-on`, merge `a5f75df11`; feature branch `112560904`)

> **CHANGELOG (behavior change):** *The dual-arm `blob_prune_dry_run` config/env gate is REMOVED — the pair-excess blob prune is now destructive-by-default (the gate had never been disabled in recorded history; the 23GB prod `checkpoint_blobs` bloat was exactly this gate blocking reclamation). Pair deletes run LIMIT-batched (batch=1000 per chunk under SERIALIZABLE + retry) so large drains cannot stall the checkpoint lane; `partial_completion` lands in `summary_json` when a cycle stops early; the `_is_due <= 0` schedule value is a never-due guard. Emergency stop = `systemctl stop` (PRIMARY) or `PERSISTENCE_CHECKPOINT_CLEANUP_INTERVAL=0` (secondary), documented truthfully in `docs/runbooks/maintenance-console.md`. FIRST destructive drain on the ~23GB backlog fires on the 24h cleanup cycle after this release goes live — watch the first run per runbook §7 (backlog accrues ~460MB/day until the first cycle drains it; ~23k chunks expected).*

- **Destructive-by-default** (`3ce50e8db`): dual-arm gate deleted (`constants.py` / `checkpoint_prune.py`); `None` → destructive coercion (`5ca8fc146` council fix cycle 1).
- **LIMIT-batching** (`3ce50e8db` + `fad239734` review C1 alias-binding fix): batched anti-join deletes under SERIALIZABLE + retry; never-due guard for schedule `<= 0` (`5ca8fc146`).
- **Tests** (`4da33b359`, `b5cbe30cf`, `385872a28`): grep-proof destructive-default contract + LIMIT-batching tests; REAL-PG gate PASS-WITH-PREEXISTING (`a422402a0a`, drift_events RED base-attributed + quarantined).
- **Docs** (`3c06a2adf`, `0a2e78a0a`, `db9a20964`): runbooks rewritten for destructive-default reality; truthful emergency-stop procedures; tidier cadence/ghost-prose pass.
- **FE** (`aa1c78684`): dead `/status` config-block fields dropped from the maintenance console.

### Added — Threshold-gated DB vacuum maintenance + checkpoint-trio autovacuum tuning (`feature/db-vacuum-maintenance`, merge `1bab756c6`)

> **CHANGELOG (feature release):** *A threshold-gated `VACUUM (ANALYZE)` maintenance job (dead-tuple ratio + bloat heuristics) plus tightened `autovacuum_vacuum_scale_factor` reloptions on the LangGraph checkpoint trio (`checkpoints` / `checkpoint_writes` / `checkpoint_blobs` — the documented prod-scale bloat source, ~206MB/42s instance-history walk). The repair lane is vacuum-exempt (repair transactions must not be blocked). Tester REAL-PG gate: 226/0 PASS.*

- **Vacuum job** (`4f4ed5f09`): threshold-gated VACUUM (ANALYZE) maintenance run; autocommit lanes + grammar hardening (`0b660308e` review r2).
- **Checkpoint-trio reloptions** (`20261011_102502` migration, additive `ALTER TABLE ... SET` only): evidence-proportional — only the trio is tightened; other tables keep PG-stock 0.20.
- **Repair-lane exemption**: repair-path transactions skip the maintenance vacuum.

### Fixed — Usage-limit watcher silent-loss: retry-supersede double-silence (merge `29651c06e`, mission `e8a61da3`)

> **CHANGELOG (fix release):** *Closes job `043d64a8` RCA — "usage-limit retry-supersede double-silence" (silent cancel × F6 watch re-key × transport-only last-event CAS) + Pattern (f) premature finalize + witness no-publish. Option A depths 1-4 + E1/E2 per the user-picked options-matrix: stored watches quarantine/re-arm on retry-supersede, the E1 mission-live finalize gate, redirect-gate verification, and the `stored_watches` table (`20261011_000001` migration) as the durable watch registry. Tester gate ALL GREEN 7/7 stale-test closures; reviewer APPROVE-WITH-NOTES 0C/0W.*

- **Stored-watch registry** (`20261011_000001`): durable `stored_watches` table (status/retry/original-work keys + unique watcher constraint) replacing transport-only watch state.
- **Retry-supersede quarantine/re-arm**: a usage-limit retry that supersedes a watch no longer double-silences it — the stored row is quarantined and re-armed on the retry's own watcher.
- **E1 mission-live finalize gate**: premature finalize (Pattern f) closed at the mission-terminal arm.
- **Fixture hygiene** (`1797cc357`, `1910c2dbe`, `185f4461b`, `d737cfb79`, `e3fea4556`, `21cab581c`, `208e49122`): de-time-bombed vfy fixtures, E4 side-effect tokens + Pattern-F guard fixtures synced to the shipped contract, harvested artifacts from the dead-mission /tmp trees, tidier rounds.

### Fixed — Checkpoint-cleanup wizard unintended stepper navigation (`feature/fix-step-page-unintended-nav`, merge `72b062000`; audit branch `bea2db5d3`)

> **CHANGELOG (fix release):** *The checkpoint-cleanup wizard no longer advances/reverses steps on unintended triggers — original symptom CLOSED with A/B base-RED proof; 3 fix rounds (C1+C2 stale-read fix, CDK `editable="false"` setter-ratchet drop, W-dispositions). Playwright 20/20; reviewer APPROVED 0-critical.*

- **Rounds** (`bea2db5d3`, `6205578da`, `c8b6f21f8`... family `72b062000`): unintended stepper navigation eliminated; stale-read C1+C2; `editable="false"` ratchet defect (CDK setter) dropped.

### Changed — Spawn tooling consolidation (`feature/unify-spawn-tools`, merge `7e97e811d` — shipped in the v0.18.5 tag-annotation release; entry carried here from [Unreleased])

> **CHANGELOG (feature release):** *`spawn_hot_instance` is removed; `spawn_instance` becomes the single spawn tool and gains optional params (`task`, `auto_dispatch`, `snapshot_id`, `tags`, `verify`, `allow_cross_project`) for one-step spawn+dispatch. Snapshot warm-start is gated per target agent by `meta.json` `snapshot_enabled: true` (enabled for tester + developer[v2]). The `spawn_hot_*` metric/log identifier family is renamed to a `spawn_instance_*` equivalent.*

- `spawn_hot_instance` is **REMOVED**. `spawn_instance` is the single spawn tool and gains optional params: `task: str|None` (auto-dispatched as the child's first turn by default — one-step spawn+dispatch), `auto_dispatch: bool = True` (only meaningful when `task` non-empty), `snapshot_id: str|None`, `tags: list[str]|None`, `verify: "metadata"|"git" = "metadata"`, `allow_cross_project: bool = False`. Omitting `task` keeps today's two-step `spawn_instance` + `send_message` ritual behavior.
- **Snapshot warm-start is gated per target agent** by `meta.json` `snapshot_enabled: true` (enabled for tester + developer[v2]). Gate off with no steering params ⇒ plain cold spawn, no `[snapshot]` line; gate off with `snapshot_id`/`tags` ⇒ one informational line (snapshot steering ignored), no snapshot work. Gate on ⇒ warm-start when a matching snapshot exists; the tool output carries a citation line `[snapshot] started: warm — Warm-started from snapshot {id} (age {age}d; tags {tags})` or `[snapshot] started: cold — No matching snapshot (searched: {q}; reason: {reason})` (the `searched:` fragment is omitted when no internal search ran, e.g. explicit-id miss).
- **Metrics / log identifier rename** — exactly two renames: JSON log payload `event: spawn_hot_auto_dispatch → spawn_instance_auto_dispatch`, and log prefix `[SnapshotAutoDispatch] → [SpawnAutoDispatch]`. DB counter keys (`spawn:snapshot:<id>`) and the `[SnapshotSpawnWarm]` log line are UNCHANGED. Same underlying semantics, new surface name. Dashboards and grep recipes that target the old names need to migrate.
- **Prompt/UI copy** — the 6 agent-prompt anchors (leader `rule.md` / `workflow.md`, ari `rule.md`, tester `workflow.md`, developer[v2] `rule.md` / `workflow.md`) and the settings page copy that named `spawn_hot_instance` are rewritten to describe the merged `spawn_instance` tool (snapshot warm-start gated per target agent by `meta.json` `snapshot_enabled: true`). Historical `spawn_hot_instance` mentions in older changelog entries and dated `.agents/` records are retained (append-only history).

### Fixed — Dry-run projection v3.2 (`feature/dry-run-projection-v3.2`, merge `6011721d9` — shipped in the v0.18.5 tag-annotation release; entry carried here from [Unreleased])

> **CHANGELOG (fix release):** *Maintenance console dry-run now reports the two-pass reality: `bytes_reclaimable_now` (what this run frees — unchanged semantics for `would_free_bytes` and the `expected_bytes` confirm echo), `bytes_reclaimable_after_row_prune` (labeled estimate of what a follow-up run frees), and their sum `bytes_reclaimable_total`. On a never-pruned database the first run deletes excess rows and frees 0 blob bytes **by design** (retention composition E→D); run cleanup a second time to reclaim the orphaned blob bytes — the console now says so explicitly and offers a "run cleanup again" affordance. The confirm-echo `expected_bytes` meaning is UNCHANGED — scripts and operators see no behavioral change. Auto-cycle behavior unchanged. Activation: rebuild + restart; no DB migration (additive JSON keys only).*

- **v3.2 projection (additive; projection-class, NEVER gate-bound)** — three new integer fields on the dry-run §3 response (`bytes_reclaimable_now` = exact alias of `would_free_bytes`; `bytes_reclaimable_after_row_prune` = per-pair "referenced by excess only" projection computed via the new `CheckpointerAdapter.count_blobs_referenced_only_by_excess` helper; `bytes_reclaimable_total` = derived sum). The echo gate remains bound to `would_free_bytes` ONLY (AM-3 unchanged, INV-13 reaffirmed). R-4: skipped pairs (ZERO_REFS / MAX_REFS-capped) contribute 0 to `after` / `total` and surface in `skipped[]` for the FE honesty flag.
- **manual_execute run-summary projection echo block** — two-field additive `{"projection": {"bytes_reclaimable_now_at_dry_run": N, "bytes_reclaimable_after_row_prune_at_dry_run": N}}` sourced from the snapshotted `dry_run_summary_json` (NOT recomputed at execute). Auto rows: projection block ABSENT (R-5).
- **Operator runbook** (`docs/runbooks/maintenance-console.md`): added "Two-pass reality on a never-pruned database" section explaining the two-run journey for first-time manual cleanups.

### Added — `/api/snapshots` read surface (`feature/snapshot-uiux`, merge `c55f2b0a0` — shipped in the v0.18.5 tag-annotation release; entry carried here from [Unreleased])

New canonical HTTP surface for snapshot reads (relocated from `/api/settings/*` per the v0.16 R15/R16 follow-up). Three endpoints ship in this change:

- **`GET /api/snapshots`** — paginated, filterable list of snapshots. Filters: `project_id` / `agent` / `status` (multi) / `tags` (multi) / `created_after` / `created_before` / `limit` / `offset`. Eight sort keys (pattern-validated at the FastAPI layer; 422 on any out-of-set value). Response envelope: `{"items": [...], "total": N}`. Envelope key is `items` (D-1 binding — `snapshots` is reserved for a future wire contract).
- **`GET /api/snapshots/{snapshot_id}`** — single snapshot detail. `?include=digest` opts into the unbounded JSONB digest payload (default: `digest: {}`, present-but-empty so the FE can branch on presence without `undefined`-guards).
- **`GET /api/snapshots/metrics`** — R16 monitoring counters (capture counts by agent + warm-spawn counts per snapshot). New canonical home for the metrics surface; replaces the old settings-router endpoint.

FE additions:

- **New global `/snapshots` page** — gear menu entry, bookmarks icon, peer of `/settings` and `/schedules`. Hosts the snapshot-creation toggle (R15 — relocated from `/settings`), the snapshot usage metrics strip (R16 — relocated from `/settings`), the filter bar + paginator, the table, and the detail drawer. The page owns the list fetch + paginator state + filter signals (amendments #8, #10). The table is a pure presentational surface; the drawer component owns its own detail + lazy-digest fetch (amendment #7).
- **`SnapshotService`** (`providedIn: 'root'`) — single source for the FE↔BE surface (URL constants live on the service class). Owns `list(filters)` / `getById(id, opts)` / `getMetrics()` / `buildParams(f)` / `computeAgeCutoff(preset)`.

### Deprecated

- **`GET /api/settings/snapshot-usage-metrics`** — kept as a 1-line re-export for one release window. The legacy handler emits three deprecation response headers on every response: `Deprecation: true`, `Sunset: Sun, 31 Dec 2026 23:59:59 GMT`, and `Link: </api/snapshots/metrics>; rel="successor-version"` (RFC 8594 Deprecation + RFC 8288 Link; hard Sunset date per the deprecation cycle). Removal planned for the next minor release (follow-up ticket to be filed at end of deprecation cycle).

### Fixed — Tool-call pairing full-history healing (`fix/tool-pairing-full-history-heal`, merge `7dfb3c699` + round-2 `dca6beaf0` — shipped in the v0.18.4/v0.18.5 tag-annotation releases; entry carried here from [Unreleased])

> **CHANGELOG (fix release):** *Closes the 2013-bricking bug class from incident 03d7657f. A full-history adjacency / immediacy check catches mid-history pairing violations the pre-existing O(1) tail-only helpers could not see (the forensic defect: an ``AIMessage(tool_calls)`` committed mid-history whose ``ToolMessage`` never arrived — interrupted-mid-tool shape, 1c/0r). Strict gateways enforce **IMMEDIACY** (every ``AIMessage(tc)`` answered by the IMMEDIATELY-adjacent following ``ToolMessage`` block, no intervening non-ToolMessage between call and answer), not count-pairing. The validator synthesizes a placeholder ``ToolMessage`` immediately after the issuing ``AIMessage`` (id format ``partner-synth-{tc_id}``) and removes any ``ToolMessage`` whose call-site is gone after the adjacency fix-up. The reactive recovery path detects pairing-invalid signatures in the gateway error (``tool call result does not follow tool call`` and three sibling shapes) and runs the same heal ONCE before retrying the LLM invoke. Hot-path cost is bounded by an O(n) probe that runs on every dispatch with O(n) auxiliary structure (a per-probe ``last_non_tool_tc_ids`` set and a ``_build_next_non_tool_after`` array — both O(n) memory, allocated per probe call); the full O(n) heal runs when the probe flags a real violation. The fix lands on this branch and rides the next release vehicle after the already-staged v0.18.3. Activation: rebuild + restart; no DB migration.*

- **New helper module `daemon/tool_pairing_history.py`** — stateless helpers `validate_and_heal_messages` (full-history adjacency fix) and `has_pairing_violations` (cheap O(n) probe). Both honor the strict-gateway adjacency rule. Idempotent re-heal across the helper chain (`partner-synth-{tc_id}` is recognized alongside the pre-existing `pairing-synth-{tc_id}` format used by the in-graph tail guard). Empty all-ToolMessage histories are preserved as-is to keep the at-least-one-message contract callers like `emergency_truncate` rely on.
- **W1 wire-up at the LLM dispatch boundary** — :func:`daemon.graph._ensure_full_history_pairing` runs right before every FIRST `current_llm.invoke(...)` call site (the primary dispatch; the W2 catch at :func:`daemon.graph.create_agent_node` runs the heal separately on the retry path, not at an invoke site). The probe runs unconditionally; the full heal runs only when the probe flags a real violation. The synthesized placeholders ride the C2 return (`pairing_synthesized_msgs`) and any removed messages ride `RemoveMessage(id=...)` sentinels (`pairing_remove_sentinels`) so the LangGraph `add_messages` reducer commits the healed state to the checkpoint in the same superstep. Coverage includes the silent-resume path (where `graph_input=None` bypasses the enqueue-seam tail-guard) and revive dispatches.
- **W2 reactive recovery** — `daemon/llm_error_classifier.py` now classifies the canonical 2013 signature (`tool call result does not follow tool call`) and three sibling shapes (single-quote variant: `messages with role 'tool' must be a response to a preceeding message with 'tool_calls'`; double-quote variant: `messages with role "tool" must be a response to a preceeding message with "tool_calls"`; anthropic parameter-prefix variant: `invalid parameter: messages with role 'tool'`) into a new `ToolPairingInvalidError` exception (NOT a `BadRequestError` subclass, NOT a `TRANSIENT_EXCEPTIONS` member — tenacity never auto-retries it). The agent_node W2 catch (the `except ToolPairingInvalidError as _w2_pairing_exc` site in :func:`daemon.graph.create_agent_node`) catches it specifically, runs the full-history heal on the LLM-bound payload, threads synthesized + removed into the C2 return for persistence, and re-invokes the LLM ONCE. On a second failure the W2 catch raises the SECOND ``ToolPairingInvalidError`` (the most recent rejection) with the FIRST ``ToolPairingInvalidError`` chained as ``__cause__`` via ``raise ... from ...``; both ``.original`` ``openai.BadRequestError``s remain accessible for forensic access. The existing error path / non-retryable upstream pipeline takes over. The W2 catch is mirrored on the post-compaction invoke site (the inner `try/except ToolPairingInvalidError` inside the `ContextLengthExceededError` handler in :func:`daemon.graph.create_agent_node`) as an inner ``try/except`` INSIDE the ``ContextLengthExceededError`` handler (the same FIX 4 chain alignment).
- **W3 emergency_truncate adjacency snap** — `daemon/compaction.py:1740` (post-pop-loop) delegates to the validator. The pop loop drops the bare head; the validator fixes any order violations introduced by the drops (AIMessage(tc) head without adjacent TM → synthesize partner; stranded TM → orphan removal). Pre-existing at-least-one-message contract for tool-only histories is preserved.
- **W4 producer guard** — `daemon.graph.dedupe_incoming_tool_call_ids` is kept as a cheap defensive measure at the agent_node COMMIT boundary (the response AIMessage's `tool_call_ids` are checked against committed history; collisions are deterministically re-id'd as `{tc_id}__dup{N}`). Atomic-commit feasibility for the interrupted-mid-tool producer was assessed: LangGraph commits whatever the node returns in the same superstep, AFTER any guard runs, so the AIMessage(tc) can never be withheld at the producer boundary once committed; W1 synthesis at the next dispatch is the residual net. The dedupe guard is a defensive-only path per the W1(c) clarification (no proven re-mint occurrence).
- **W5 seam-comment fix** — `daemon/services/instance_messaging.py:262` (the silent-resume comment in `_heal_poisoned_checkpoint_tail`) now accurately describes the real coverage: the silent-resume branch is covered by the W1 full-history guard at the LLM dispatch boundary (reads `state['messages']` directly, independent of `graph_input`). The pre-W1 claim that the in-graph tail-only guard "already covered it" was a doc defect.
- **Tests** — `tests/unit/tool_pairing_history/test_full_history_heal.py` covers the primary regression (1c/0r mid-history), the adjacency trap (`[AI-issuer][AI-other][TM-synth][TM-other]`), the defensive duplicate (each AI has its own TM — NOT a violation per strict gateways), the probe, the W3 emergency_truncate snap, the W4 dedupe guard, and the W2 `ToolPairingInvalidError` signature match. Existing pre-existing tail-guard and enqueue-seam tests stay green (extend, don't remove).

### Fixed

- **Drawer detail-fetch staleness guard** — the detail fetch fires on every `snapshotId` input swap; a slow response for snapshot A no longer overwrites the drawer after the user navigates to snapshot B. Increment-and-capture request id, compare on resolve, silently discard stale responses (mirrors the existing `digestRequestId` pattern). Applied to both the constructor effect and the manual retry path.
- **`/api/snapshots/metrics` fail-soft observability** — when the metrics service is unavailable (pre-init or background deinit), the endpoint returns the empty shape (`capture_counts={}`, `spawn_counts_per_snapshot=[]`) with HTTP 200 instead of 500. The degraded state is now visible via a `WARNING` log line so operators can detect the failure mode without a caller-side regression. No caller-visible contract change.

### Migration

- External callers of the deprecated `GET /api/settings/snapshot-usage-metrics` should migrate to `GET /api/snapshots/metrics`. The response body is identical; the URL is the only change. New callers should target `/api/snapshots/metrics` directly and ignore the `Deprecation: true` / `Sunset: Sun, 31 Dec 2026 23:59:59 GMT` / `Link: </api/snapshots/metrics>; rel="successor-version"` headers on the legacy path.

---

## [0.19.0] — 2026-10-11

### Added — Snapshots page v2 redesign, frozen Design A (`feature/snapshots-redesign-v2`, merge `c7b467444`)

> **CHANGELOG (feature release):** *The `/snapshots` page is rebuilt to the frozen Design A v2 spec: plain-HTML table in a dedicated scroll viewport, full-height side-mode drawer with sticky header + 2-region rail, click-triggered info/metrics popovers, persisted filter/URL state with a byte-identical dedup key, and the accessibility fixes (drawer focus trap, component-scoped Esc that never fires under open popovers). v1 contracts (metrics-capture-card hook, `/api/snapshots` surface) are preserved.*

- **Page shell** (`532996ac9`) — control row + filter row + stats strip + URL `queryParams` state; **table** (`27a8909db`) — plain HTML, scroll viewport, status icons, selected-row state; **drawer** (`495ffb8c7`) — side-mode full-height, sticky header, 2-region content rail with `flex:1.5` lock (`2a8349802`, AC-4.2; `.table-area` height-chain completion, AC-3.1–3.5).
- **Click-triggered info + metrics popovers** per spec §2.2 (`a6b44f42d`, S2); **URL-sync key** seeded from post-seed signals with back/forward coverage (`f6ed6aaa9`, S1) and made byte-identical via a single shared key computation (`2111438fa`, AC-6.3 parity).
- **Accessibility** — drawer focus trap + Esc + focus restore on the drawer root, component-scoped (`43e5f2be2` / `a05d4ae9d`, AC-A11Y-3); document-level Esc handler gated so popover closes never double-fire drawer closes (`95d57adb2`, AC-A11Y.3b).
- **v1 contracts preserved** — the metrics-capture-card `data-test` hook survives (`5ec3ddd92`, AC-5.2); unit tests for the new v2 chrome + URL persistence (`bf5a36bc7`); Design A v2 spec finalized with Design B kept as reference (`8c1534f9a`).

### Tested — Snapshots v2 daemon-lane E2E: v1 12-test pack rebased to Design A, 12/12 GREEN (`feature/snapshots-v2-spec-rebase`, merge `baacdd6a4`)

- The five v1-locator snapshots legs rebased to the Design A v2 contracts (pin `53fa39ec` (spec blob sha), `64b351b8b`), response-arming made race-immune (`b5cafd3f7`), and the anchored `hasText` locators unanchored against raw `textContent` (`5dc834706` — the root cause was anchored-text matching against `mat-icon` ligature glyphs).
- Full-daemon-depth lane closed at **12/12 PASS** (81.6s, flaky=0) after a 4-run loop (7/12 → 11/12 → 11/12 → 12/12) with **zero product failures** — every red proven test-side. Citation-integrity pass re-attributed 3 evidence claims (`7947ffeeb`, review F1–F4). Loop record: `c2c226725`; entrypoint `cd frontend && npx playwright test --config playwright.snapshots.config.ts e2e/snapshots.spec.ts` (12 tests, self-boots daemon :18279 + FE :14199).

### Changed — Designer→sketcher→critic design pipeline; designer holds zero od.* tools (`feature/designer-critic-orchestration`, merge `4f70415d2`)

> **CHANGELOG (feature release):** *Designer becomes a brief-authoring orchestrator with ZERO `od.*` tools; the new `sketcher` agent is the SOLE generation lane (all four `od.*` tools stay tool-internal per D1); a new read-only `critic` agent is the design-QA gate (verdict PASS/NEEDS-REVISION, tiers critical/advisory/[BRIEF-LEVEL], `pinned_spec_sha`). Pipeline: designer → sketcher → critic → designer decides (≤3 rounds/page, severity-gated) → accept/save. Supersedes the sketcher pilot dual-run/parity deprecation gates (user decision 2026-10-10). Ships at this release's promote; NOT live before.*

- **Phase 1 — designer od.* surgery** (`a29ae3391`): every `od.*` token removed from designer's toolset/prompts; brief-authoring + lane routing only.
- **Phase 2 — critic agent build** (`7530712b4`): read-only design-QA leaf, vision lane, resolved set exactly `{read_file, image_get, image_list, explain_image, compare_images}` (write-leak invariant; `image_save` denied), verdict schema at `.agents/shared/planning/designer-critic-orchestration/critic-verdict-schema.md`.
- **Phase 3 — pipeline wiring** (`dd949c4c2`): designer → sketcher → critic → accept/save; severity-gated ≤3 rounds/page (advisory-only at cap → accept-with-disclosure `[REVIEW-CAVEAT]`; any critical → escalate-only; all-`[BRIEF-LEVEL]` → brief revision without sketcher re-dispatch). Designer-side **KV `round_count` pin + revival re-bind Cardinal** (`agents/designer/rule.md` Guideline (e) — re-bind from `shared_meta_kv` on `send_message` revival, NEVER reset; `(critic_instance_id, verdict_sha)` recorded per iteration).
- **Phase 4 — planning reconcile** (`ff7e288bd`): pilot-gates superseded, parity schema v2, deferred-debt journal; review one-liners (`6b9eec0e6`, `36ecf5473`, `35d7e9c5d`); tier-1 wiring asserts aligned to the sketcher-sole lane (`be586c6ad`); final-gate records `cc7b03d41`.

### Fixed — od.generate consumer-side streaming past the 120s proxy read window (CF-524) (`feature/od-generate-async-poll`, merge `c63f93e30`)

> **CHANGELOG (fix release):** *The `od.generate` chat call is issued with `stream=True` + `stream_options={"include_usage": True}` and consumed synchronously inside the factory attempt, so SSE headers land at t=0 and the Cloudflare edge read window (~100–125s) never 524s a long generation mid-flight. The factory returns a ChatCompletion-SHAPED envelope (`StreamedChatCompletion`) so extraction and the three completeness gates stay byte-identical. ZERO proxy code changes. Live promoted before this release remain exposed until they pick up this vehicle.*

- **Streaming call + envelope invariant** (`00e826f91`, plan §6.1): `delta.content` joins the answer, `delta.reasoning_content` accumulates separately (MiniMax-M3 thinking verified), last non-null `finish_reason` + terminal `usage` chunk captured.
- **Atomic 200k budget-chain reconciliation** (`40d1083da`, §6.2): adapter wall clock 600s at the 200k budget; **bounded retry-on-truncation** (`3937970f1`, §6.3): exactly ONE same-prompt re-attempt on `finish_reason="length"`, second truncation fails typed; designer workflow wait chain pinned to ≥660s for synchronous waits (`b97819628`).
- **Phase-0 probe GO** (`f758c7c3a` + `probe-evidence-phase0.md`): real streamed vision call through the production proxy survived **154.0s** (> the ~120s CF window) with terminal `finish_reason` + `usage` chunks delivered and `: heartbeat` comments tolerated; test hardening `a78204f16` + `60a21d7cc`; §4 close-out `48890c423` (merged `0afd28ff3`).

### Fixed — Checkpoint saver connection resilience (incident 2026-10-10) (`feature/checkpoint-conn-resilience`, merge `c8b3b09f2`)

- **Pool-backed `AsyncPostgresSaver` + retry proxy + sentinel readiness probe** (`eb71f34df`): the saver rides a connection pool with a retry wrapper; `/readyz`'s checkpoint component reads via a sentinel probe instead of `pool.check()` (`cea8a4c73`, W1); explicit forwarders for every concrete `BaseCheckpointSaver` member per the MRO rule (`0122db579`, K1/K2); exception log lines redact server identifiers (`97862499e`, W2); review fixes `1af1a1da2` + `f19803dc3`; incident doc + root-fix addendum `2eb5c8178`; test coverage `285d4578f`, `0f376f63d`, `5f8c20b3f`, `fb72bae84`.

### Added — Live-views Phase 2: clickable fully-qualified URLs + content-aware rendering (`feature/live-views`, merge `7189a28ce`)

- **Fully-qualified URL resolution chain** (`cb81ec8d0`) — config > Host-capture > bind > path-relative; **`HostCaptureMiddleware`** records the request host (`c7296d4da`; extracted to `daemon/middleware/` in `e6b240e22`); **content-aware rendering** — `.md` artifacts served through a sanitized CDN-markdown wrapper with CSP nonce + SRI (`a1acb10fc`, `bf13abc26`); IPv6 hosts bracketed + `X-Forwarded-Proto` chains tokenized (`f8eb688ea`); operator downgrade/fallback warnings + wrapper hardening (`76bd49e0c`); runbook + config knob docs (`65a163484`, `docs/runbooks/live-views.md`).

### Changed — Close-out ledger landings (`chore/land-parked-notes`, merge `fc42eb20d`; `7e39fa9ef`; `0afd28ff3`)

- Parked note/ledger content landed for merged lanes: QUARANTINE rows for the live-views phase-2 gate + project_manager prompt-tests (`8be6abdfa`), live-views finalize non-deliverables (`b40d964b7`), upgrade-executor-resilience KMS runtime audit appends (`323176538`), tool-pairing-full-history-heal quality-pass notes (`259a85f37`). Sketcher 2026-10-09 PACKS.md ledger entry landed via timestamp-ordered manual union from stash@{0} (`7e39fa9ef`; stash retained). od-generate-agent-lane §4 close-out note (Option C supersede) merged (`48890c423` → `0afd28ff3`). Documentation-only; zero product change. (The code-fix skill-seed flag from the Snapshots v2 loop was adjudicated NOT-A-DEFECT — misattributed evidence; adjudication recorded in project history, no product change.)

---

## [0.17.2] — 2026-10-06

### Fixed — Designer OD-lane: MCP preload at all bare spawn lanes (`feature/designer-od-lane-fix`)

> **CHANGELOG (fix release):** *Spawns that went through any bare `manager.spawn_instance()` call site — the `spawn_instance` agent-tool lane included — skipped MCP preloading, so designer (and planner) children bound ZERO MCP tools on live (RCA 2026-10-05: 4/4 designer dispatches since Oct 1 fell back text-first). The fix preloads MCP at the lane, before the spawn, on every path.*

- **At-lane MCP preload** — `daemon/tools/instance.py` now pre-generates the child UUID, awaits `manager.ensure_mcp_preloaded(instance_id, …)`, and passes the `instance_id` into the sync spawn at all 4 bare sites (`spawn_instance` tool lane, `spawn_councilor`, `convene_council` ×2); same treatment at `daemon/routers/mappings.py` (HTTP lane) and `daemon/sources/adapters/slack/thread_manager.py` (Slack thread lane, including repair of a latent await-TypeError on the preload call). The defect was class-independent — every bare lane was affected; designer/planner merely surfaced it via the leader's bare-tool dispatch.
- **`McpService.is_preloaded()` + warn-once cache-miss guard** — new introspection predicate, plus a per-instance warn-once WARNING when a spawn lane's allow-list advertises MCP but the preload cache misses. Never raises; silent on legit-empty caches; allow-gated.

### Changed — Designer agent: OD-first by construction

- **Prompt default flipped to OD-first** — `agents/designer/` soul/workflow/rule/tools_note now make the OpenDesign MCP lane the primary mockup path, with a **mandatory `fallback_reason` enum** (`tool-not-bound | call-error | timeout | daemon-unavailable | other:<detail>`) recorded on every text-first fallback, a **lane-start probe** (one `od_list_projects` call before the mockup lane), a `mockup_lane` column in the design-spec template, and the npx-safety rider (TypeScript only via `frontend/`'s local devDependency — never bare `tsc`/`npx tsc` outside a package dir). Prompt stream ships in the same release so behavior and prompts land together.

### Added

- **Pinned behavioral spawn-lane MCP-preload suite** (`tests/unit/test_spawn_lane_mcp_preload.py`) — fails at base (`is_preloaded` never written for the child UUID; warn-once symbol absent), passes at fix; plus an **AST census probe** (`tests/unit/probe_designer_od_lane_binding.py`) enumerating bare `spawn_instance` call sites (fail@base → pass@fix). Test-double hardening across the spawn surface: `AsyncMock` `ensure_mcp_preloaded` seams (WalkerManager double included) and `instance_id=ANY` assertion tracking on spawn calls.

### Deferred (F1 follow-up ledger)

- F2 allow-all warn-gate gap; F3 behavioral pins sites 2-6; F4-F8; HTTP-lane path-shaped `agent_id` normalization; `plane_http_client` 409 logging-arity; child `instance_name: None` in the detail API; `dev.sh` PORT knob; `test_loaded_line` docstring overstatement.

---

## [0.17.1] — 2026-10-05

### Changed — Chart render is now opt-in (`render_image: bool = False` on `generate_chart`; user directive via Discord 2026-10-05)

`generate_chart()` **no longer renders by default**. Previously the tool always rendered a PNG at validation time, persisted it under `provenance.feature="chart-render"`, and emitted a trailing `<!-- ens-img:chart-render:<id> -->` marker for chat-source dispatchers to attach. That contract flipped to opt-in: the default now returns the **validated Mermaid block only** — no render, no PNG capture, no `tmp_images` write, no marker. Chat dispatchers already no-op without a marker, so non-chat callers see a clean response with no behavioral change.

**When to pass `render_image=True`**: ONLY when the image will actually be delivered to a chat source (Discord / Slack / Telegram) as a native attachment — i.e., when the user explicitly asks to see the image. Web and UI contexts never need it (the Mermaid fence renders natively via ngx-markdown / GitHub / any Mermaid-compatible renderer).

**Differential timeout (`d5_timeout`, same user addendum)**: `render_image=True` extends the charter wait budget from **600s to 1200s (20 min)** on ALL charter wait paths — both the fresh-spawn `invoke_agent_and_wait` budget AND the reuse lane's wait budget — so a cold chromium/puppeteer bootstrap fits INSIDE the call. `render_image=False` (default) keeps the normal ~600s validate-only budget (no slot held open for a render that isn't requested).

**Charter-side**: `agents/charter/workflow.md` Steps 5 + 6 are now **conditional on a `RENDER_IMAGE: true|false` directive** in the dispatch message (the exact directive form is byte-stable and test-pinnable — the directive is emitted by `daemon/tools/chart_tools.py` on its own line; charter's gate regex skips the entire render + persist + marker pipeline when the directive is `false` or absent). The locked marker regex (`^<!-- ens-img:chart-render:[a-f0-9]{32} -->$`), the both-seam extraction ordering, and the dispatcher skip rules are UNCHANGED — the opt-in contract lives entirely on the *emission* side.

**Skill/prompt guidance**: `agents/_prompt_system/innate-skills/chart/skill.md` has a new dedicated "render_image: opt-in rendering" section (with the 600s/1200s differential table) plus the `render_image` row in the signature table; the 20 chart-capable agents' canonical Chat Delivery line now carries the opt-in qualifier ("pass `render_image=True` ONLY when the user explicitly asks to see the image; web/UI contexts never need it"). **Promote note:** daemon-side changes require a daemon restart + promote; agents-side changes take effect on next charter/agent spawn.

**Audit**: `tools/audit-chart-image-delivery.sh` grew from 24 to 34 pins — 10 new feature-class pins (#25–#34) grep-verify the opt-in contract plus the charter-skill hardening surface (param declaration, d5 timeout constants, directive byte-stability, workflow conditional gates, chart skill opt-in docs, 20-agent qualifier coverage, pre-warm section, 6-fix keywords, timeout-by-name). Preservation pins (#1–#9, #13, #22, #23) unchanged and green.

**Charter skill hardening (sealed)**: `agents/charter/workflow.md` Step 5.5 render block now mirrors `install-mermaid-cli.lib.sh` exactly (6-fix canonical procedure); `install-mermaid-cli` skill v1.1.0 adds pre-warm provisioning so the first user chart never bootstraps mmdc/chromium in-band; `agents/charter/rule.md` adopts cardinal/guideline split per the prompt-writing guide. **Seal re-pinned 35/35** (skill frontmatter 1.1.0; doc-only — no version bump per `4df0b100`).

### Fixed

- None in this patch (no behavioral fixes; scope is strictly the render opt-in flip).

---

## [0.17.0] — 2026-10-05

Restart-resilience release: the daemon now survives restarts without stranding armed notifications, mid-task instances, or dependent wake-ups. Consolidation note: v0.15.x and v0.16.x shipped via tag annotations without CHANGELOG sections — this section carries the entries accumulated under [Unreleased] since [0.14.2] (two of which — checkpoint retention and the selectable-models default — technically shipped in the v0.16.12 tag) plus the full 2026-10-04/05 merge window.

### Added — Restart-resilience suite (post-restart liveness)

- **Post-restart arm-notify** (`feature/post-restart-arm-notify`): armed `system_restart` / `system_upgrade` runs are now auto-delivered to the arming instance after a daemon restart, in the same chat where the arm was confirmed — zero user action; operator kill-switch `ENSEMBLE_POST_RESTART_ARM_NOTIFY=0` (default ON). See `docs/runbooks/post-restart-arm-notify.md`.
- **Auto-continue RUNNING instances after daemon restart** (`feature/auto-continue-running-after-restart`, merge `86ea8d69`): instances that were mid-task (`RUNNING`) when the daemon stopped are automatically re-dispatched on next boot — resume-from-checkpoint via the `is_retry` path — instead of sitting stranded until a manual poke. The pause-first/quiesce contract is preserved: `PAUSED` instances stay paused and revival semantics are untouched.
- **Chart-image delivery** (`feature/chart-image-delivery`, merge `feature/chart-image-delivery`). Rendered Mermaid diagrams are now delivered as native image attachments in chat-source dispatches (Discord attachments, Telegram `sendPhoto`/`sendDocument`, Slack `files.uploadV2`) instead of Mermaid code blocks. Charter (the Mermaid agent) renders to PNG at validation time and emits a source-agnostic `<!-- ens-img:chart-render:<id> -->` reference marker; the chat-source dispatcher extracts the marker, resolves the PNG via `TmpImageStore.open_with_meta`, and uploads via the per-adapter native API. HTTP-API callers see the marker verbatim and may fetch the PNG via `GET /api/tmp_images/<id>`. Internal transport (marker + tmp_images substrate) is unchanged; degraded delivery is text-only with the Mermaid block intact. **Operator action required for Slack delivery:** grant the `files:write` OAuth scope in your Slack app config and reinstall the app; until granted, Slack text-only delivery with WARN-once log per channel. See `docs/sources/slack-setup.md` scope table and `.agents/shared/planning/chart-image-delivery/release-report.md` for the full operator runbook.

### Added — Projects "chat" tab (`feature/projects-chat-tab`, merge `39036550`)

- **Special "chat" tab in the Projects UI** filtering instances by chat-source origin: operators can now inspect exactly the instances spawned from a given chat source (Telegram/Discord/Slack/WhatsApp/webhook) without mixing in API- or job-born instances.

### Changed

- **Default `persistence.checkpoint_max_per_thread` lowered 50 → 3** (`feature/checkpoint-retention-keep-3`, merge pending). The per-thread retention cap on the Op D checkpoint-prune pass (`daemon/services/maintenance.py::_prune_per_thread_checkpoints`) is now operator-tunable via the `CHECKPOINT_MAX_PER_THREAD` env var (floor 1, enforced by `PersistenceConfig.checkpoint_max_per_thread` `ge=1` — pydantic raises `ValidationError` at config load on 0 / negative rather than silently mass-pruning the latest checkpoint). Long-running instances no longer accumulate a multi-week checkpoint tail they never resume against; the constant `daemon.constants.CHECKPOINT_MAX_PER_THREAD = 50` is removed (the source of truth moved to config). Default `persistence.checkpoint_cleanup_interval` (24h, unchanged) bounds how often the prune pass runs; the new default retention cap bounds per-pass disk growth. Override per-installation via `CHECKPOINT_MAX_PER_THREAD=N` (YAML key `persistence.checkpoint_max_per_thread` mirrors the env).
- **Skill-search Stage-3 selector now uses a dedicated model** (`feature/skill-selector-quick-model`). The unconfigured skill-search Stage-3 LLM selector (`_llm_select`) resolves the dedicated `SKILL_EVOLUTION_SELECTOR_MODEL` (literal default `"quick"`) instead of silently riding the main `OPENAI_MODEL` — deliberately NO `None` → `llm.model` fallback, unlike sibling `evolution_model` / `analysis_model`. Operators wanting the old behavior set `SKILL_EVOLUTION_SELECTOR_MODEL=<main model>`.
- **`spawn_hot_instance` auto-dispatches the task as the child's first turn** (`feature/spawn-hot-auto-enqueue`, merge `18827dbd`, R18): default `auto_dispatch=True` routes the task through the internal enqueue lane (no JobItem row, no claim-gate exposure); failures surface as warning + error + recovery hint, never silently; an empty task is a loud skip; `started` stays `{warm,cold,blocked}` with `blocked` ⇒ no enqueue. Callers must NOT `send_message` after spawn (double-echo); `auto_dispatch=False` opts out.
- **Release staging freshness guard** (`feature/stage-freshness-guard`, merge `90cd17aa`): `scripts/upgrade/stage.sh` structurally refuses stale/foreign/non-tip staging — L1 tip-identity gate plus L2 provenance sidecars with stage-time re-hash; `frontend/dist` fold-in closes the cn 0472b31f trap family; argv-only `--allow-stale-stage` escape hatch for drills.
- **Uniform git worktree workflow** (merge `f8d94f68`): always-worktree for committing tasks; atomic chained merge→push→remove→branch-delete→KV-delete; quiescence-before-merge; backstop-only reconcile with merged-AND-clean-only cleanup eligibility; fenced-`.env` dev.sh guard (`ENSEMBLE_SELF_ENV=dev`); lazy per-worktree venvs.
- **`.env.backup` gitignored** (`fix/gitignore-env-backup`, merge `b01ff27c`): recovery backups written next to `.env` no longer show as untracked noise.

### Fixed

- **`OPENAI_SELECTABLE_MODELS` fail-safe default realigned with the shipped YAML literal** (`sel-default-20260927`, branch `feature/selectable-models-default`). The Python-side default `daemon/config.py::_ALLOWED_MODELS_DEFAULT` had drifted to `("agentic", "coding")` while the `config.yaml` interpolation literal (`config.yaml:87`, `${OPENAI_SELECTABLE_MODELS:-agentic,coding,coding2,vision}`) already carried `coding2` + `vision` from the designer-agent P1-WP1 mission — the two homes of the default disagreed. The constant is now `("agentic", "coding", "coding2", "vision")`, byte-equal to the YAML literal, with a consistency pin (`TestDefaultConsistencyPin.test_yaml_literal_matches_constant`) that parses `config.yaml` at test time and fails loudly on any future drift. New one-shot startup WARNING `[Config] allowed_models default applied: ['agentic', 'coding', 'coding2', 'vision'] ...` (`daemon/config.py::warn_default_allowed_models_applied`, wired from `load_config` + `daemon/__main__.py` + `daemon/api.py`) fires only when BOTH `OPENAI_SELECTABLE_MODELS` and the legacy `OPENAI_ALLOWED_MODELS` are unset/empty — operators see the default fire once and can silence it by setting the env var explicitly, even to the current default value. `.env.example` / `.env.prod.example` refreshed with the shipped default text + a with-vision example value. **Upgrade note for operators pinning explicit lists:** strict-when-set is by design — an explicit list without `vision` blocks vision-dependent instance creation (the v0.16.0 deploy incident, 2026-09-27); add `vision` to your explicit list. Full deployment reference added in `docs/setup.md` (env-var table rows + selectable-models section + v0.16.0 upgrade note) and `README.md` (Configuration Overview).
- **Claim-gate message-JobItem sibling deadlock** (`fix/claim-gate-sibling-deadlock`, merge `62780a2e`, branch tip `34b91ebb`): two rapid external messages to one instance no longer wedge the claim gate — state-discriminated guard exclusion plus an ACTIVE-only belt and SUBSTR/LENGTH chat-pool SQL; PAUSED case proven restored end-to-end (tester 15/15 gates incl. PG 54/54).
- **Durability F-1 + F-2** (`feature/durability-f1-f2`, merge `d679a263`): F-1 — DependencyBus boot-race `None`-flip defeated by a preserve predicate (boot auto-continue no longer discards pending wake-ups); F-2 — WC-wake straddle wedge closed; live-proven zero-ping heal across 5 SIGSTOP rounds.
- **spawn-hot perm-denial masquerading as cold spawn** (merge `2ae91046`): spawn permission denials now surface as denials instead of silently degrading into a cold spawn.
- **`ask_questions` provider-wrapped item arrays** (merge `577838b7`): provider-wrapped item-array parameter shapes are handled instead of erroring.

---

## [0.14.2] — 2026-09-25

Feature-carrying release: four feature merges on top of v0.14.1 add agent-facing lifecycle/job tools and queue-awareness, plus one incident fix on the agent-tool message path. No schema changes, no breaking API changes, no config flips.

### Added — Agent-facing pause/resume tools (`feature/agent-pause-resume-tools`, merge `39bd9b15`)

- **`pause_instance` / `resume_instance` agent tools** — wrap the same manager service layer as the HTTP pause/resume endpoints; instance-cascade semantics preserved.
- **Fail-closed access check** — denied shapes fail closed; `resume_instance` refuses while a pending question pack awaits answers (review finding #4).
- **Acceptance gate** — tester merge-ready artifacts under `.agents/tester/RESULTS/`.

### Added — Upgrade-gate dynamic user-origin classification (`feature/upgrade-gate-dynamic-user-origin`, merge `4db90d74`)

- **Registry-backed user-origin classification** replaces the static list for upgrade-gate factor-2.
- **Bounded detail-token rendering** + security-review hardening pins.

### Added — Agent-aware default queue + job-tool queue aliases (`feature/parallel-default-queue-ari-jober`, merge `75d7e2d1`)

- **`ari`/`jober` default to `system_parallel_queue`**; queue aliases accepted by job tools.
- **Canonicalization fix** — agent `default_queue` aliases canonicalize to system queues.
- **Docs** — `dlq_list` example fix + unknown-ref soft-fail clarification.

### Added — Job-shaped pause/resume (`feature/job-pause-resume-tools`, merge `b3f44826`)

- **`job_pause` / `job_resume` tools** — job-shaped wrappers delegating to the instance cascade; FE-identical responses.
- **Grants** — ari/jober/leader; kind-refusal fail-closed for non-job refs; `create_job_tools` count pin 22→24.

### Fixed — `send_message` busy-guard context-injection fallback (`feature/send-message-context-inject-fallback`, merge `6c3b5585`)

Closes incident `c3d1a722`: a leader send bearing `context` to a running, live-graph, processing child was rejected (`Pending: 0, Processing: 1`) instead of injecting.

- **Fallback path** — on the queue-busy rejection, when the target re-verifies injection-eligible (running + live graph task) and the send is non-`load_skill` with non-empty `context`, the `[SYSTEM CONTEXT: Task Context]` block is flattened into the injected message prefix and delivered via `set_injection`.
- **Surgical diff** — `daemon/tools/instance.py` only (−9 docstring lines + one approved rejection-hint sentence); 207/0 gate re-proven post-rebase onto `cfaacab0`.

## [0.14.1] — 2026-09-24

Patch release. Bug-fix-only content: two merges on top of v0.14.0 close the user-visible job-watch delivery loop. No schema changes, no breaking API changes, no config flips.

### Fixed — Mission-watch notification replay flood + `Error:`-slot mis-wiring (`fix/job-event-watch-replay`, merge `5f4e35b0`)

The mission-watch notify path was replaying already-settled receipts and mis-wiring the `Error:` slot to mission assistant-message content. Both classes are now dead.

- **No replay of already-settled receipts** — registration-time terminal filter (`watch_mission` early-exits when the work row is already in a terminal state, the watcher row already carries a settled receipt, or the work is mid-flip). The previous "re-arm" path that re-fired `mission_watch` notifications for completed jobs is gone; exactly-once at the wire is now load-bearing.
- **No post-unwatch continuation** — the `unwatch_mission` route clears the watcher row AND arms a delta-token at the consumer site (slot wiring); a follower that arrives after unwatch does not see a half-cleared watcher row and cannot synthesize a notification from the stale slot.
- **No duplicates** — replay invariants pinned (`tests/job_queue/test_work_notifier_replay_pins.py` + `test_work_notifier_defect5_pins.py`): 7/7 exactly-once, zero replays, zero duplicates, zero flip re-fires against the incident scenario.
- **`Error:`-slot mis-wiring dead** — the `notify` keyword slot wiring is now type-checked at registration; a `None` payload distinguishes "keyword not mapped" from "keyword mapped to None payload". Previously the slot could leak mission assistant-message content into an `Error:` field of an SSE event.
- **`watch_mission` delta-arm log** — registration logs `armed N live / M skipped` where M is the count of watchers refused at the terminal filter. Operator can see the filter do its job.
- **Regression + incident-scenario coverage** — 5/5 incident-scenario pins (replay 7/7, exactly-once, delta-arm, slot wiring, unwatch); latent-twin slot-wiring pin hardened against `None` payload.

### Fixed — Mid-flight ⟳ notifications + completed-task Result: rendering (`fix/watch-notify-delivery-gaps`, merge `a79aba7a`)

The remaining watch-delivery gaps: mid-flight `mid_flight_report` events were silently dropped at the emit path, and the `Result:` block was missing from completed task-kind envelopes. Both fixed at the CAS-winner site; the commit-visibility race that masked the result arm is closed.

- **Mid-flight ⟳ delivery (DEFECT-5 closed live)** — `work_notifier._emit(...)` now delivers `MIDFLIGHT_REPORT` events to subscribed watchers at the CAS-winner site. Previous code returned at the "armed" branch before the notify arm could fire for non-terminal mid-flight rows; the row survives non-terminal events, so the watcher row was intact but the ⟳ event never reached the wire. ⟳ delivery now logged: `⟳ delivered (36ms, row survives non-terminal)`.
- **Result: block on completed task-kind events (DEFECT-1/1b closed live)** — the producer-side `result_summary` is threaded into the completed-token envelope via the measured CAS-winner branch. Previous attempts measured at the wrong site (an instrumentation-orphaned branch) and stamped `result` against a payload-gap row; the producer-side fix threads `result_summary` into the SAME token the `notify` arm uses. 4/4 task-kind envelopes now byte-matched `Result:`-marker-present; settled-lean invariant held.
- **M3 settled narrowing** — only the `completed` token fans out a result-arm notify; `failed` / `cancelled` / `dead` paths keep the previous contract (no `Result:` line for those). Reduces the surface area for accidental `Result:` leaks.
- **Emit-path instrumentation** — `[watch-cas]` log instrumentation at the five notify sites lets operators see which branch won the CAS race; non-winner branches stay silent (no log flood). Filed a propagation gap for the closed-loop version.
- **Regressions** — `test_work_notifier_defect1_pins.py` (491 lines), `test_work_notifier_defect1_round3_pin.py` (754 lines), `test_work_notifier_defect1b_pin.py` (578 lines), `test_work_notifier_defect5_pins.py` (608 lines). Mechanical 17/17 pins PASS, 3 dirs zero new reds.

## [0.13.12] — 2026-09-23

### Added — `job_answer` Job Queue tool (`feature/job-answer-tool`, merge `0deee66d`)

First-class answer submission for orchestrator agents (Ari / jober). The tool surface gains a new `@tool` (`daemon/tools/job_queue.py:2852`) that wraps the same `answer_questions_via_instance` helper the HTTP `POST /api/jobs/{work_id}/answer` route already calls — there is no second implementation; both surfaces share the seam end-to-end. Replaces the brittle bash+curl port-scanning procedure the orchestrator previously used to relay an answer back through the daemon.

- **Signature** — `job_answer(work_id: str, answers: dict[str, str], question_pack_id: str)` → `dict`. `JobAnswerInput` (args_schema) is the single source of truth for both description and field-level constraints; the wrapper carries plain types so the two copies cannot drift. Registered via `@register_tool_category("job")` and added to `KNOWN_TOOL_NAMES` — `ari` / `jober` inherit the `"job"` category automatically.
- **Stricter tool-layer contract than HTTP** — non-empty `answers` and non-empty `question_pack_id` are required at the tool boundary (the HTTP route accepts optional fields; the tool refuses to call the helper when either is missing and returns an agent-readable error string). Duplicate-pack / stale-pack / terminal-target / write-pause / 503 outcomes are converted to clear error STRINGS so the tool never raises mid-tool-call (LangGraph `@tool` exceptions bubble up the graph task). The same error vocabulary (`QUESTION_PACK_MISMATCH` / `ANSWER_TARGET_TERMINAL` / `WRITE_PAUSED` / etc.) survives end-to-end.
- **Access control + write-pause guard** — `_check_job_access` runs before any mutation (same seam as the visibility tools of that release: `job_messages` / `job_tree` / `job_progress` / `job_inject` — the gate covered exactly those four at the time); the write-pause 503 migration posture is enforced both at the tool boundary and inside the helper (fail-closed end-to-end).
- **Routing** — `work_id → instance_id` via the SAME `work_resolver.resolve_work(work_id)` the HTTP route uses; project scoping rides on `_check_job_access`. The helper does not know whether it was called from HTTP or from a tool.
- **Tests** — `tests/job_queue/test_job_answer_tool.py` (NEW, 899 lines): happy-path, stale-pack rejection, no-pending-pack rejection, access denied, plus the tidier M-round pins (count bumps, imports cleanup, `live_hub=None`, 503 race-window, order-pin, tightened pin). Pre-existing 13 `tests/job_queue` failures re-proven base-identical — re-confirmed not attributable to this merge.

### Fixed — mission-live guard stops premature `completed ✓` job events (`fix/job-event-premature-completed`, merge `4c3bb506`)

`MissionLiveGuard` (`daemon/services/mission_live_guard.py`, NEW, 318 lines) closes the bug class observed 2026-09-22 (events 79328/79349): a task-kind LEADER job is legitimately `JobItem ACTIVE + backing Task COMPLETED` mid-mission — the per-turn task row settles while `child_reports` defers the JobItem finalize behind still-running children (bus held, mission live). The drift reconciler's Pattern f2 (`job_recovery_service.reconcile_drift_states`) saw "Task COMPLETED but JobItem never transitioned", force-finalized the JobItem, and the F10 notify arm delivered a false `completed ✓` event and CAS-deleted the mission watcher row. The boot-time `reconcile_terminal_watches` sweep (`job_queue_service`) is an independent re-occurrence vector: it fires terminal for mission-keyed watches on settled work rows without consulting mission liveness.

- **One-question API** — `evaluate_mission_live(...)` returns a frozen `MissionLiveVerdict(live, reason, error, timed_out)`. The mission is LIVE when ANY of:
  - (a) the dependency bus reports pending watchers for this work (caller-supplied count — each call site already owns its bus seam);
  - (b) any DESCENDANT instance of the work row's instance is non-terminal. Reference semantics: the mission resolver / `child_reports` instance-tree walk over `instances.parent_id` (the permanent record) with the canonical terminal set `TERMINAL_INSTANCE_STATUSES` — non-terminal therefore includes `running` / `waiting_children` / `queued` / `paused` AND `idle` (the resolver canonicalizes IDLE → `"processing"`, i.e. live);
  - (c) the root instance itself is non-terminal (same status set).
- **Fail-open contract (binding)** — any exception inside the guard returns `live=False` with `error=True` so the caller proceeds with finalize + notify. A missing terminal report is WORSE than an extra premature one — at-least-once terminal delivery is preserved.
- **Zombie backstop** — `MISSION_LIVE_ORPHAN_TIMEOUT_SECONDS = 6 * 60 * 60` (6h, hardcoded constant; no env flag, no schema change — repo policy: bugfixes are not user-togglable; the constant is the tuning knob). When the work's `completed_at` anchor is older than the timeout the guard falls through to `live=False` — finalize fires; starvation impossible. The anchor is the backing task's `completed_at` at the f2 site and the settled work row's `completed_at` at the boot-sweep site; age math uses `now_utc_naive()` per the naive-UTC binding convention.
- **Integrated into both finalize/notify sites** — `daemon/services/job_queue_service.py` (+97 lines, boot-sweep hook) and `daemon/services/job_recovery_service.py` (+65 lines, drift f2 hook). While `MissionLiveVerdict.live is True` the caller skips `finalize`, skips `notify`, and leaves the watcher row alone. Verdict is recorded on the drift `details` for forensics.
- **Tests** — `tests/job_queue/test_mission_live_guard.py` (NEW, 1265 lines): real-notify path, crash-restart backstop, descendant-tree coverage, idle canonicalization, anchor-age timeout, fail-open on resolver errors, plus leg-by-leg isolation. `tests/job_queue/test_f1_killswitch_tz_matrix.py` and `tests/job_queue/test_orphan_active_job_recovery.py` updated for the new hook.

### Changed — tester gate artifacts (`694ed596`)

Follow-up chore to the `job_answer` merge: `job_answer` tester verification report under `.agents/tester/RESULTS/`, `job_answer` row added to `.agents/tester/QUARANTINE.md`, and tidier round notes appended to `.agents/tidier/notes.md`. Documentation-only.

---

## [0.13.11] — 2026-09-22

### Added — Mid-flight question/answer channel (`feature/midflight-qa-channel`, merge `ca4ab125`)

Questions asked mid-flight (`ask_questions`) now surface to the job watcher / orchestrator over the existing push lanes, the human's answer routes back through a new job-addressed HTTP endpoint, and non-blocking `mid_flight_report` progress events ride the same substrate. Event-driven only — no polling introduced anywhere. Resolves the `ask_questions` pause deadlock (incident 1) and adds a one-shot wedge guard (incident 2) so paused chains surface the ask rather than sitting silent.

- **New watchable event statuses** (`question requested ❓`, `answer received ✓`, `mid-flight report ⟳`, `stuck awaiting answer ⏳`) — all NON-terminal: watcher rows survive for the eventual terminal event. `watch_job` accepts them in `events=[...]`; the job-orchestration skill's status action table documents the relay flow.
- **New agent tool** `mid_flight_report(summary, details, level, decision_required)` — opt-in via `tools.allow: ["midflight"]` (enabled on leader / developer / coder / tester / devops). Emits a `MIDFLIGHT_REPORT` event (EventBus + FE banner + `[JOB_EVENT]` to watchers) WITHOUT pausing.
- **New answer endpoint** `POST /api/jobs/{work_id}/answer` — the orchestrator relay path. Resolves `work_id → instance` via the WorkResolver (watcher-independent) and delegates to the shared answer helper. Body: `{"answers": {...}, "question_pack_id": "...", "resume_message": "..."}`.
- **Wedge guard** — a finite one-shot chain (3 emissions, 30 min apart) of future-dated `heartbeat_emit_stuck` Task rows re-emits `stuck_awaiting_answer` while an asker stays paused awaiting an answer; at the 3rd emission (~60 min) the guard terminates the asker and broadcasts an operator escalation via NotificationBroadcaster. The claim gate gained a type-scoped carve-out so the one-shot is claimable while the asker is PAUSED (no seq-scan degradation, no UNION reshape).
- **Answer-path hardening (both answer surfaces)** — `POST /api/instances/{id}/answer` and the new job-addressed route share one helper with a tightened, exactly-once contract: duplicate answers are a 200 no-op (CAS loses the second), stale `question_pack_id` mismatches are rejected 400, and a **BREAKING** 410 `ANSWER_TARGET_TERMINAL` replaces the silent revive of a finished instance (FE wizard: no impact — non-optimistic, error-toast driven). Error-code relabeling (404 `NO_PENDING_QUESTION` / 410 `QUESTION_PACK_LOST` / 410 `ANSWER_TARGET_TERMINAL`).
- **Durability** — question packs are shadowed into `instance_metadata` (`question_pack_id` + payload) at ask time and rehydrated at boot; answers survive daemon restarts (410 `QUESTION_PACK_LOST` only when both copies are gone).

### Changed — `ENSEMBLE_SELF_ENV` auto-resolution (`feature/openspace-mcp-integration`, merge `1b3f0795`)

`ENSEMBLE_SELF_ENV` is now OPTIONAL with explicit opt-out (D-FA2.3 supersession — user directive 2026-09-22). The marker is the highest-priority source; absent + no opt-out + unambiguous launch evidence auto-derives the env. Explicit marker still wins, explicit opt-out (`false`/`0`/`no`/`off`) preserves today's fail-closed byte-for-byte, and auto-resolved envs still pass through every live-rung gate unchanged.

- **Auto-derive signal hierarchy** (multi-signal — single-signal PORT-derivation D-FA2.3 cannot recur): explicit marker wins → explicit opt-out returns `None` (actor tools refuse `env-marker-absent`, read tools accept only `target_env=dev`) → absent marker + no opt-out → frozen-binary + `releases/` for sandbox (`exe.parent.parent.parent`); install-dir + `POSTGRES_DB` cross-check for `live`/`demo` (canonical `~/agents-ensemble` / `~/agents-ensemble-demo` `.env` must contain `ensemble_prod` / `ensemble_demo`); dev-shape `POSTGRES_DB=ensemble_dev` for `dev`.
- **Resolver observability** — `_self_env_source()` returns `explicit` / `opted-out` / `auto` / `auto-unresolved` / `ignored-garbage`; `release_info` `env-marker:` line reports the path that produced the resolution. Garbage markers (e.g. `prod`, `flase`, `Live`) are NOT silently attributed to the staged marker — they show the IGNORED raw value with a WARNING in the daemon log.
- **Sandbox install-dir resolution fix** — pre-existing bug in `_resolve_install_dir` used `.parent.parent` (resolved to `<INSTALL_DIR>/releases` and never matched `releases/`); now `.parent.parent.parent` (binary at `<INSTALL_DIR>/releases/<ver>/ensemble-prod`). Same fix unblocks the post-P2.1 install.
- **Refusal text branched on source state** (S1) — `opted-out` points at removing the opt-out; `ignored-garbage` points at valid forms / opt-out / unset; `auto-unresolved` points at explicit marker or unambiguous launch evidence. Fail-closed contract (refusal token `env-marker-absent`) unchanged.
- **Safety invariants unchanged** — auto-resolution changes identity DETECTION, NEVER the gates. Auto-resolved `live` still requires the 3-factor confirmation gate (param + user-origin window + nonce content match) before any live mutation. Auto-resolved `live` `system_restart` is still refused outright (A2/§3.1). `env-self-match` semantics unchanged. Explicit opt-out preserves the full fail-closed refusal for actor tools.
- **Operator migration** — no action required for current installs (daemons with a staged marker continue reading it; daemons without one — e.g. the LIVE daemon at `~/agents-ensemble`, port 9797 — auto-derive `live` via install-dir + POSTGRES_DB cross-check). Set `ENSEMBLE_SELF_ENV=false` to land the strict old contract. Multi-install hosts: a dev daemon picking up ambient `POSTGRES_DB=ensemble_prod` OR a leftover `~/agents-ensemble/.env` will now auto-derive `live` — fail-closed (gates apply), but the resolved env IS `live`. Set explicit `ENSEMBLE_SELF_ENV=dev` to stay `dev`.

---

## [Unreleased] — 2026-09-22

### Changed

**`ENSEMBLE_SELF_ENV` is now OPTIONAL with explicit opt-out** (D-FA2.3 supersession — user directive 2026-09-22: "remove the ensemble self env, feature active by default... default value, if user want disable they can set to false"). The marker stays the highest-priority source; absent + no opt-out + unambiguous launch evidence auto-derives the env.

- **Auto-derive signal hierarchy** (multi-signal — the single-signal PORT-derivation D-FA2.3 rejected cannot recur):
  1. **Explicit `ENSEMBLE_SELF_ENV` marker wins** (`dev`/`demo`/`live`/`sandbox`) — staged by `stage.sh` into `INSTALL_DIR/.env`, exported by `launcher.sh` `load_env_file`. Unchanged: the marker is consumed FIRST by `_self_env_marker`.
  2. **Explicit opt-out → today's fail-closed behavior preserved verbatim.** `ENSEMBLE_SELF_ENV=0|false|no|off` (case-insensitive, whitespace-trimmed — mirrors `daemon.config._PROACTIVE_FALSE_BOOLS` vocabulary used by `ENSEMBLE_EMPTY_RESPONSE_GUARD` etc.) returns `None`; actor tools refuse `env-marker-absent`; read tools accept only omitted target or `target_env=dev`. Operators who want the strict old contract get it byte-for-byte.
  3. **Auto-derive when marker absent and no opt-out.** Frozen-binary + `releases/` for sandbox (binary lives at `<INSTALL_DIR>/releases/<ver>/ensemble-prod` per `stage.sh:5-17`; install dir is `exe.parent.parent.parent`); install-dir + POSTGRES_DB cross-check for `live`/`demo` (canonical `~/agents-ensemble/.env` / `~/agents-ensemble-demo/.env` must contain `POSTGRES_DB=ensemble_prod` / `ensemble_demo` OR the daemon's own `$POSTGRES_DB` must match); dev-shape `POSTGRES_DB=ensemble_dev` for `dev`.
- **Resolver observability** — `_self_env_source()` returns `explicit` / `opted-out` / `auto` / `auto-unresolved` / `ignored-garbage`; `release_info` `env-marker:` line reports the path that produced the resolution so a misconfiguration is visible immediately (auto-derived envs are NOT silently attributed to the staged marker; garbage markers are NOT silently printed as "ABSENT" — they show the IGNORED raw value with a WARNING in the daemon log).

### Fixed

- **Sandbox install-dir resolution** (pre-existing bug in `_resolve_install_dir`): the frozen-binary layout puts the binary at `<INSTALL_DIR>/releases/<ver>/ensemble-prod`, so the install dir is `exe.parent.parent.parent` (TWO `.parent`s up). The pre-fix code used `.parent.parent` which resolved to `<INSTALL_DIR>/releases` and never matched `releases/`, so sandbox install-dir resolution was always returning `None`. The new auto-derive test (`test_auto_derive_sandbox_via_frozen_binary`) caught it; the helper now resolves correctly and the same fix unblocks the post-P2.1 install.
- **Garbage-marker silent fall-through** (W1 — reviewer APPROVED-WITH-NOTES commissioned item): pre-fix, `ENSEMBLE_SELF_ENV=<unrecognized value>` (e.g. `prod`, `flase`, `Live`) silently fell through to auto-derivation AND the `env-marker:` report line printed `ENSEMBLE_SELF_ENV ABSENT` — factually wrong (the marker WAS set, just ignored). The new code classifies the marker into the `ignored-garbage` source state, logs a WARNING with the raw ignored value, and the `env-marker:` line prints the IGNORED raw value (so the operator sees their typo). **Case-sensitivity decision:** the explicit enum match (`_explicit_marker`) is case-sensitive (a deliberate non-normalizing exact enum match — `Live` / `LIVE` are garbage, not `live`); the opt-out match (`_is_opt_out_marker`) is case-insensitive (mirrors `daemon.config._PROACTIVE_FALSE_BOOLS`); the new garbage detection uses the explicit-enum case-sensitive comparison (so wrong-case values are detected as garbage, not silently coerced).
- **`env-marker-absent` refusal text now accurate per source state** (S1 — reviewer commissioned): pre-fix, the refusal text said "no opt-out via false" even when the operator DID opt out, and gave the same remediation hint for garbage-marker and no-signal cases. The refusal hint is now branched on `_self_env_source()`: `opted-out` points the operator at removing the opt-out; `ignored-garbage` points them at valid forms / opt-out / unset; `auto-unresolved` points them at explicit marker or unambiguous launch evidence. The fail-closed contract (refusal token `env-marker-absent`) is unchanged.

### Safety invariants (unchanged)

- **Auto-resolution changes identity DETECTION, NEVER the gates.** Auto-resolved `live` still requires the 3-factor confirmation gate (param + user-origin window + nonce content match) before any live mutation. Auto-resolved `live` `system_restart` is still refused outright (A2/§3.1). `env-self-match` semantics are unchanged. Explicit opt-out (`ENSEMBLE_SELF_ENV=0|false|no|off`) preserves today's full fail-closed refusal for actor tools.

### Operator migration

- **No action required for current installs.** Daemons with a staged marker continue to read it (highest priority). Daemons without one (e.g. the LIVE daemon at `~/agents-ensemble`, port 9797, which pre-dates P2.1) now auto-derive `live` via install-dir + POSTGRES_DB cross-check.
- **Explicit opt-out** — set `ENSEMBLE_SELF_ENV=false` (or `0`/`no`/`off`) in `INSTALL_DIR/.env` if you want the strict old contract.
- **Multi-install hosts (operator callout — W2).** On hosts running multiple installs side-by-side (e.g. a dev checkout + demo + live on one host), a dev daemon that picks up ambient `POSTGRES_DB=ensemble_prod` from the shell environment OR a leftover `~/agents-ensemble/.env` from a prior install will now auto-derive `live` — fail-closed in the sense that all gates apply (env-self-match, live 3-factor, live restart refusal), but the resolved env IS `live`, not `dev`. The `release_info` `env-marker:` line reports the auto-derived path so a misconfiguration is visible. If you maintain multiple installs on one host and want a particular checkout to stay `dev`, set an explicit `ENSEMBLE_SELF_ENV=dev` in the daemon's environment (or its `.env` file), OR opt out entirely via `ENSEMBLE_SELF_ENV=false`. The same applies to garbage / typo'd marker values (`prod`, `flase`, `Live`): the value is silently IGNORED (a WARNING is logged with the raw value) and the resolver falls through to auto-derivation — if you meant `live` you probably got `live`; if you meant something else, the warning is the operator-visible signal that the marker was not honored.

### Tests

- **New** — `TestAutoResolution` class in `tests/unit/tools/test_upgrade_tools.py` (19 cases): explicit-wins, opt-out vocabulary (`0`/`false`/`no`/`off` / case-insensitive / whitespace), auto-derive per env shape (live via install-dir topology, live via ambient POSTGRES_DB, demo, dev, sandbox via frozen binary, sandbox falls back when install matches live/demo, unresolved when no signal, ignores unrelated POSTGRES_DB), `release_info` shows auto-resolved env without marker, auto-resolved live still requires 3-factor gate, auto-resolved live refuses restart outright, auto-derived env-self-match refuses cross-env.
- **New** — W1 garbage-marker tests in `TestAutoResolution` (5 cases + 4 parametrized): garbage + auto-derive succeeds, garbage + no signal logs WARNING, marker-line reports IGNORED raw value (resolved and unresolved cases), garbage detection covers typos / wrong-case / punct-spoofs (`prod`, `flase`, `production`, `demo;live`).
- **New** — S1 refusal-text accuracy tests (3 cases): operator opt-out, garbage marker, no-signal — each refusal hints the right remediation; the old "no opt-out via false" wording is gone.
- **New** — S2 vocabulary pin: `test_opt_out_falses_pinned_to_proactive_false_bools` asserts `set(_OPT_OUT_FALSES) == set(daemon.config._PROACTIVE_FALSE_BOOLS)` so drift between the two vocabularies is caught.
- **New** — S3 armed-spoof gate proof: `test_fabricated_nonce_with_no_window_refuses` — fabricated nonce string + `user_confirmed=True` + NO genuine user-origin window → REFUSED with `user-confirmation-missing`. Pinned the existing `test_auto_resolved_live_still_requires_three_factor_gate` to the concrete token (`CONFIRMATION REQUIRED (live)` for dry_run; `user-confirmation-missing` for armed without window) — the old `REFUSED in out or CONFIRMATION in out` weak assertion is replaced.
- **New** — S4 edge tests (6 parametrized): empty-string / whitespace-only (`" "`, `"\t"`, `"\n"`, mixed whitespace) marker → `absent` (not garbage), resolver source is `auto` / `auto-unresolved` (never `ignored-garbage`).
- **New** — S5 parametrized explicit-wins (4 cases): explicit marker wins over install-dir evidence for a DIFFERENT env (one case per valid marker value).
- **Updated** — `test_marker_absent_reads_fail_open`, `test_env_marker_absent_actor_fail_closed`, `test_spoofed_env_marker_unresolved` now use the new `unresolved_env` fixture (silences every signal the resolver reads — `ENSEMBLE_SELF_ENV`, `POSTGRES_DB`, `Path.home()`, `sys.frozen`) so the OLD contract (marker absent → fail-closed) is exercised cleanly under the NEW behavior (auto-derive fills in when signals are present).
- **Helper** — `unresolved_env` fixture (modulelevel, in `test_upgrade_tools.py`) and `_read_env_value` shell-style .env parser (in `daemon/tools/upgrade_tools.py`) shared with future test additions.

---

## [Unreleased] — 2026-09-21

### Added — Mid-flight question/answer channel (`feature/midflight-qa-channel`)

Questions asked mid-flight (`ask_questions`) now surface to the job
watcher / orchestrator over the existing push lanes, the human's answer
routes back through a new job-addressed HTTP endpoint, and
non-blocking `mid_flight_report` progress events ride the same
substrate. Event-driven only — no polling introduced anywhere.

- **New watchable event statuses** (`question requested ❓`,
  `answer received ✓`, `mid-flight report ⟳`,
  `stuck awaiting answer ⏳`) — all NON-terminal: watcher rows survive
  for the eventual terminal event. `watch_job` accepts them in
  `events=[...]`; the job-orchestration skill's status action table
  documents the relay flow.
- **New agent tool** `mid_flight_report(summary, details, level,
  decision_required)` — opt-in via `tools.allow: ["midflight"]`
  (enabled on leader / developer / coder / tester / devops). Emits a
  `MIDFLIGHT_REPORT` event (EventBus + FE banner + `[JOB_EVENT]` to
  watchers) WITHOUT pausing.
- **New answer endpoint** `POST /api/jobs/{work_id}/answer` — the
  orchestrator relay path. Resolves `work_id → instance` via the
  WorkResolver (watcher-independent) and delegates to the shared
  answer helper. Body: `{"answers": {...}, "question_pack_id": "...",
  "resume_message": "..."}`.
- **Wedge guard** — a finite one-shot chain (3 emissions, 30 min
  apart) of future-dated `heartbeat_emit_stuck` Task rows re-emits
  `stuck_awaiting_answer` while an asker stays paused awaiting an
  answer; at the 3rd emission (~60 min) the guard terminates the
  asker and broadcasts an operator escalation via
  NotificationBroadcaster. The claim gate gained a type-scoped
  carve-out so the one-shot is claimable while the asker is PAUSED
  (EXPLAIN verdict: outer scan stays index-driven on
  `idx_task_status_created (status=?)`; the carve-out is a residual
  filter, same predicate class as the pre-existing cross-system
  guard — no seq-scan degradation, no UNION reshape needed).
- **Durability** — question packs are shadowed into
  `instance_metadata` (`question_pack_id` + payload) at ask time and
  rehydrated at boot; answers survive daemon restarts (410
  `QUESTION_PACK_LOST` only when both copies are gone).

### Changed — answer-path contract (both answer surfaces)

`POST /api/instances/{id}/answer` and the new job-addressed route now
share one helper with a tightened, exactly-once contract:

- **Duplicate answers are a 200 no-op** (`resume_route:
  "already_delivered"`) — the second concurrent POST loses the CAS and
  skips SSE/events/resume entirely. Previously the second answer
  OVERWROTE the first's stored answers (clobber bug).
- **Stale-answer hijack guard** — a body carrying a
  `question_pack_id` that does not match the current pending pack is
  rejected `400 QUESTION_PACK_MISMATCH` (strict-check-when-present;
  absent field keeps today's lenient behavior). **FE wizard impact:
  none** — the wizard does not send the field today.
- **BREAKING (tightened, intentional):** an answer arriving after the
  asker reached COMPLETED or TERMINATED is now rejected `410
  ANSWER_TARGET_TERMINAL` instead of SILENTLY REVIVING the finished
  instance (the revive restarted it from scratch with no LangGraph
  checkpoint — a latent data-loss hazard). **Frontend finding
  (MAJOR-3):** no FE/wizard code relies on the silent-revive — the
  wizard is non-optimistic, error-toast driven, and hides via the
  `question_pack` SSE, so the 410 renders through its existing error
  handler with zero FE changes. ERROR/FAILED askers are still revived
  to deliver the answer (flagged `resume_route:
  "revived_error_target"`; no revive-budget consumption).
- **Error-code relabeling** — the missing-pack 404 (previously
  mislabeled `INSTANCE_NOT_FOUND`) is now `404 NO_PENDING_QUESTION`
  (pack exists but is not pending, durable shadow non-pending) or
  `410 QUESTION_PACK_LOST` (pack gone after restart without a
  shadow). The `POST /answer` T3 pre-check (terminal asker) now runs
  BEFORE the CAS + SSE + events.
- **`ask_questions` payload additive field** — the question pack dict
  (`pack_to_dict`, the frozen SSE schema, `QUESTION_REQUESTED`
  payloads, and the `[JOB_EVENT]` body) gained a `pack_id` key;
  consumers that pattern-match on known keys are unaffected.

---

## [0.13.10] — 2026-09-22

### Fixed

Fixes the job-completed result arm on the true lineage (`fix/job-completed-result-arm`, `ae9264dc..93804b1b` + ship-prep round). The v0.13.9 cherry-pick fixed the premature-terminal arm, but its result arm was stale-master intent that was never wired on the post-Phase-5 pipeline — where the JobItem mirror columns are gone and `Task.result` is the durable home for the agent's last response (re-confirmed live on demo 2026-09-21/22: `result_summary=null`, zero `job_completed` rows).

- **Task.result content stamping** — `ProcessMessageProcessor.on_success` stamps `content: result.result_content` into the `complete_task` payload (producer side of the pipeline).
- **Resolver surfacing** — the dual-backed resolver (`work_resolver._job_to_record`) surfaces `Task.result` via `_parse_task_result_summary`, so `GET /api/jobs/{id}` and the SSE `event: completed` payload carry the agent's response instead of null.
- **EventKind.JOB_COMPLETED + persistence + notification kwarg** — new event kind; observer sibling publish (per-JobItem, fired outside the `instance_was_terminal` gate so shared-instance JobItems each get a row); `result_summary` threaded through publisher → broadcaster so `/api/notifications/stream` frames carry it.
- **ERROR-branch extraction restoration** — failed terminals extract best-effort result content again.
- **Intent5 emission-surface regression test** — real-daemon test asserting all four emission surfaces (SSE payload, GET body, persisted `job_completed` event row, notifications), strengthened (F6a) to assert truthy `content` inside the `result_summary` envelope.
- **Review-hardening (F1/F5/F6a)** — F1 env foot-gun guard: the e2e refuses to run when the resolved `POSTGRES_DB` is prod-like (`ensemble_prod`/`ensemble_live`/`ensemble_demo`) without an explicit `E2E_PG_DB` override — the exact ambient-fallback pattern that caused the 2026-09-21 live-DB incident. F5 acceptance-pack Intent5 gating: Intent5 failure with a daemon available ⇒ pack FAIL; no-daemon skip ⇒ LOUD `PASS-WITH-SKIP` verdict instead of a silent PASS. F6a envelope content assertions.

---

## [0.13.9] — 2026-09-21

### Fixed

Cherry-picked from `fix/empty-job-completed-event` (round-1 + round-2 + round-3 council fixes) onto the `release/prepare-v0.13.9` lineage (`origin/latest` @ `ea6a3944`, plus the four round-1/2/3 cherry-picks). job-completed events now carry Result body; result_summary written at completion; premature terminal emission gated on true subtree completion; failed/dead-letter events carry Error body — event-driven, no polling.

> **⚠ Superseded by [0.13.10] (2026-09-22):** the claim "job-completed events now carry Result body; result_summary written at completion" described stale-master (`fix/empty-job-completed-event`) intent and was **never true on this lineage** — the post-Phase-5 pipeline (JobItem mirror columns dropped, `Task.result` as the durable home) was never re-wired. Re-confirmed live on demo 2026-09-21/22: `result_summary=null`, no `job_completed` event rows. 0.13.10 fixes the result arm on the true lineage. The premature-terminal gating and failed/dead-letter Error-body claims from this entry WERE live and are unaffected.

---

## [Unreleased] — 2026-09-06

> **⚠ Operator callout — `ENSEMBLE_DEFER_AUTOPROMOTE_ENABLED` default flipped
> OFF → ON.** If you were relying on the previous "unset = OFF" posture as your
> revert path, that is no longer the case: an unset (or blank) env now resolves
> to ON, and the bounded unstick runs by default. **Set
> `ENSEMBLE_DEFER_AUTOPROMOTE_ENABLED=0` (also accepts `00` / `-0` / `0.` /
> `0x0` / `false` / `no` / `off`) *before restarting* the daemon** to land the
> previous default behavior. Restart is required — the resolver is cached at
> boot (`daemon/services/job_recovery_service.py::_resolve_defer_autopromote_enabled`).
> Census unchanged (23/1/0): the unstick writes `task.is_deferred` only.

### Fixed — Unblock round (`fix/defer-self-witness-and-cleanup`)

#### Preflight defer-count wiring (ITEM 1)

The preflight endpoint (`GET /api/jobs/cleanup/preflight`) previously
read `manager._defer_block_resolver`, but `daemon/api.py:977-978`
wires **only** the `daemon.routers.queues` module-global singleton
(`set_defer_block_resolver(DeferBlockResolver(...))` is the
production-shape wiring). `manager._defer_block_resolver` was NEVER
assigned in production, so `defer_blocked_count` silently stayed `0`.
The preflight now consumes the already-wired singleton via
`daemon.routers.queues.get_defer_block_resolver()` — the same
factory the `GET /api/queues/defer-blocked` endpoint uses — so the
defer count surface and the resolver singleton can no longer drift.

The unit test that hand-set `manager._defer_block_resolver` (the
round-2 mask class that hid the gap) was updated to use
`set_defer_block_resolver(resolver)` and now exercises the
real-wiring path end-to-end.

#### `defer_pending_count` is an instance method (ITEM 4)

`daemon.services.defer_block_resolver.DeferBlockResolver.defer_pending_count()`
is now a public INSTANCE method (round-2's free function
`defer_pending_count(engine)` is gone). The engine is reached via
`self._job_repo.engine` internally — no direct
`_job_repo.engine` reach-through from the router anywhere. The SQL
constant `_DEFER_PENDING_COUNT_SQL` stays module-private (underscore
prefix).

#### Cycle docstring rewritten to truth (ITEM 3)

The `jobs_management.py` docstring claimed a `schemas → daemon.routers`
edge that does not exist. The real traced cycle goes through the
routers package boundary:

```
jobs_management → defer_block_resolver → routers.schemas →
  routers/__init__ → queues.py:32 → recursion
```

The deferred-import pattern stays (the cycle is real); the docstring
now describes the actual edges.

#### Canonical copy cross-surface pin (ITEM 5)

The cleanup-truth-split sentence (Round-2 ITEM 3 / T-H1) now lives
on three surfaces, each pinned by a plain-TS or Python spec:

* **BE**: `daemon/routers/jobs_management.py:cleanup_preflight`
  docstring;
* **FE**: `frontend/src/app/models/cleanup-preflight.model.ts` —
  exported constant `CLEANUP_TRUTH_SPLIT_COPY` referenced by
  `system-cleanup-confirm-dialog.component.ts`;
* **docs**: `docs/job-task-system.md` §8.5.

A drift between any two surfaces breaks `cleanup-preflight.model.spec.ts`
(plain-TS, no Angular TestBed) or `tests/unit/test_docs_cleanup_truth_split.py`.

### Known follow-ups (ledgered for visibility)

* **`TestIdlePredicatePgSqliteParity` boolean-bind helpers** —
  `tests/job_queue/test_defer_gate_post_settle_window.py` methods
  `_insert_queue` / `_insert_job` bind integer literals `1,0` for
  the boolean-typed columns (`is_system`, `is_paused`,
  `concurrency_limit`-as-flag). SQLite accepts the bind; PostgreSQL
  rejects it (`InvalidTextRepresentation` on the boolean type). The
  parity test currently runs red-on-PG until the helpers are made
  dialect-aware (e.g. use `True/False` and let SQLAlchemy coerce, or
  branch on `engine.dialect.name`). Tracked for the next round —
  not blocking the unblock.

---

### Fixed — WS4 Round-2 (`fix/defer-self-witness-and-cleanup`)

#### Force-complete TOCTOU re-check (Round-2 W1)

`JobQueueService.force_complete_defer_holder` now re-derives the
`has_live_work(instance_id)` predicate IMMEDIATELY before
`terminate_instance`, in addition to the original probe at the top
of the method. A small probe→terminate window remains; the second
call catches state that lands between the probe and the destructive
call (delegating-repo write, injected state). A busy re-check
returns `terminated=False, probe_busy=True` (200, NOT an exception).
The docstring no longer claims the guard is "race-proof" — the
remaining window is covered by `terminate_instance`'s own
idempotency-on-terminal cascade.

#### Holder-probe scope gap — task + child-instance arms folded in (Round-2 W2)

The original holder probe
(`JobRepository.has_active_non_deferred_work(None, requester_instance_id=<holder>)`)
was job-side only. It missed two live-work shapes the bulk zombie
scan already detected:

* a Task in `pending`/`running`/`paused` (no JobItem at all —
  direct Task, common for forked helpers / reaper sweep);
* a non-terminal child instance (a `waiting_children` parent whose
  subtree is still executing).

A new `SQLModelInstanceRepository.has_live_work(instance_id)`
single-instance companion reuses the same three CSV constants the
bulk `_build_zombie_scan_sql` bakes into the zombie predicate
(`_TERMINAL_STATUSES_FOR_ZOMBIE_SCAN`,
`_LIVE_TASK_STATUSES_FOR_ZOMBIE_SCAN`,
`_LIVE_JOBITEM_STATES_FOR_ZOMBIE_SCAN`) — derive-don't-reimplement.
`force_complete_defer_holder` now uses this companion for both the
initial probe and the W1 re-check; the predicate arms cannot drift
from the bulk scan. A holder with a live Task (no JobItem) OR with
a non-terminal child is now refused with
`terminated=False, probe_busy=True`.

### Changed

#### Preflight copy truth (Round-2 ITEM 3 / T-H1)

The cleanup preflight docstring replaces "Live missions will remain"
with the canonical split sentence (FE const + docs §8.5 use the
same — cap-exception micro-round ITEM 2, 2026-09-06 broadens to
"settled mirrors, or running Tasks without JobItems" so the
sentence matches the truth-survivor filter's TRUE semantics):

> Every ACTIVE job is cancelled, together with its whole subtree.
> Only missions holding settled mirrors, or running Tasks without
> JobItems — are kept.

Term single-owner: "stalled mission" (operator-facing). The
`zombie_instance_count` wire field NAME stays technical (wire
stability).

#### Operator vocabulary (Round-2 ITEM 8)

The cleanup endpoint's router docstring replaces "nuclear press"
with "System Cleanup" (the operator-facing button label). The
holder-action term is "stalled mission". The technical wire fields
(`zombie_instance_count`, `live_instance_count`, etc.) STAY
unchanged.

### Added

#### Mission tree panel API surface (2026-09-07, `feature/job-queue-mission-tree`)

`GET /api/missions` / `GET /api/missions/{id}` carry two additive nullable display
fields sourced from `instance_metadata`: `title` (string-stripped; wire-bounded at
500 chars) and `initiative_preview` (whitespace-collapsed FIRST, THEN truncated to
140 chars — `INITIATIVE_PREVIEW_MAX_CHARS` — by a plain slice, no ellipsis). Honest
nulls only: `null` when the key is absent, the value is non-string (the metadata JSON
column is untyped), or it collapses to empty — the server never fabricates a fallback
label and never stringifies (`str(123)` is forbidden).

`GET /api/jobs` gains a `mission_id` filter (`mission_id == instance_id`; narrows
`job_queue_items` by `JobItem.instance_id` on the EXISTING count + page queries — no
extra SELECT, count/page symmetric) plus a **deprecated** `instance_id` alias (used
only when `mission_id` is absent; OpenAPI `deprecated: true`). Empty-string
semantics (second-pass review fold): the primary `mission_id` rejects empty with
**422** (`min_length=1`); the alias accepts empty and means **filter-by-empty**
(200 with an empty page, `total == 0`) — NOT "no filter". The same `is not None`
semantics hold at the service and repository layers for direct callers. Unknown
mission ⇒ 200 empty page. Read-only throughout — zero DML, census frozen at 23.
Full contract: `docs/job-task-system.md` §8.6.

#### Public `defer_pending_count` surface (Round-2 ITEM 7 → unblock-round ITEM 4)

Originally a public free function
`daemon.services.defer_block_resolver.defer_pending_count(engine)`;
replaced in the unblock round by the public instance method
`daemon.services.defer_block_resolver.DeferBlockResolver.defer_pending_count()`.
The preflight endpoint (`GET /api/jobs/cleanup/preflight`) calls
the instance method via the resolver singleton — NO direct
`_job_repo.engine` reach-through from the router anywhere.
Schema or shape changes to the defer-pending-count SELECT have ONE
place to update (the SQL constant `_DEFER_PENDING_COUNT_SQL`,
which stays module-private — underscore-prefixed, not re-exported).

#### Pattern-(g) defer-job watchdog + `ENSEMBLE_DEFER_AUTOPROMOTE_ENABLED`

`Pattern-(g)` is the JOB-SIDE watchdog complement to the
task-side `Pattern-(a)` recovery
(`daemon/services/job_recovery_service.py`). Pattern-(g) covers
stuck JobItems (stuck-active jobs with dead instances,
stuck-queued jobs behind dead instances) — the job-queue
lifecycle. Pattern-(a) covers stuck Tasks — the task lifecycle.
The two are complementary: a stuck JobItem with a healthy Task is
a Pattern-(g) job; a stuck Task with a settled JobItem is a
Pattern-(a) task. Pattern-(g) does NOT inspect Task state;
Pattern-(a) does NOT inspect JobItem state.

The `ENSEMBLE_DEFER_AUTOPROMOTE_ENABLED` env var (default ON,
env-only, restart-read) gates Pattern-(g)'s auto-promotion path.
Default ON is the new posture (operator decision 2026-09-06 after
soak): the bounded unstick runs by default on every drift sweep.
Operators who need to revert (or are mid-incident on this path) set
`ENSEMBLE_DEFER_AUTOPROMOTE_ENABLED=0` (also accepts `false` / `off`)
+ restart; the explicit-OFF escape hatch is byte-identical to the
previous default behaviour (WARN only, no `task.is_deferred` writes).

### Notes — boot-log string change (operator grep alert migration)

The one-shot boot INFO emitted by `emit_defer_autopromote_boot_log`
(`daemon/services/job_recovery_service.py`) swapped its default-tag
prefix in tandem with the default flip:

* **Old (default-OFF posture)**: DISABLED state led with
  `"Pattern-g defer-self-witness autopromote DISABLED (default; %s unset or set to a falsy value) — ..."`,
  ENABLED state led with `"... ENABLED (operator opted-out via ...)"`
  (rare on this path).
* **New (default-ON posture)**: ENABLED state leads with
  `"Pattern-g defer-self-witness autopromote ENABLED (default; %s unset or set to a truthy value) — ..."`,
  DISABLED state leads with
  `"... DISABLED (operator opted-out via %s=0/00/-0/0./0x0/false/no/off) — ..."`.

**Operators with grep-based alert rules keyed on the old
`DISABLED (default; …)` prefix must update those rules** — without
the migration, the rule will go silent on a deployed instance where
the kill-switch is in its explicit-OFF escape-hatch posture. The new
substring is `DISABLED (operator opted-out via …)` (the path stays
identifiable via the leading `Pattern-g defer-self-witness autopromote`
token in either state). Boot-log emission cadence is unchanged: exactly
one INFO line per process; restart required to re-evaluate the resolver.

---

## [Phase 8] — Cleanup old architecture (FINAL)

The final cleanup phase. The `use_dependency_bus` feature flag and the `ENSEMBLE_JOB_SYSTEM_USE_DEPENDENCY_BUS` env var have been removed; the DependencyBus is now the SOLE completion authority with no flag, no kill-switch, and no fallback path.

### Removed

- **`USE_DEPENDENCY_BUS` flag** — `use_dependency_bus` field removed from `JobSystemConfig` (`daemon/config.py`). The `ENSEMBLE_JOB_SYSTEM_USE_DEPENDENCY_BUS` env var is no longer read. The bus path is now unconditional; all `if use_dep_bus:` / `_is_dependency_bus_enabled()` conditionals have been removed. The DependencyBus is the only completion authority for parent-waits-for-children; no rollback path is supported.

---

## [Unreleased] — 2026-06-21

### Phase D: Dependency Bus & Cleanup (M7 + M8)

The final phase of the decouple architecture migration. The system now has a single dispatcher, a single scheduling layer, and a single DB-backed completion authority. The CorrelationManager is retained as a rollback path; the `waiting_for` / `children` / `instance_hierarchy` artifacts are dead-but-present pending a manual migration.

### Changed

- **Source adapter default agent**: `default_agent` for Slack and Telegram source adapters changed from `"leader"` to `"ari"`. The `ari` agent is the designated chat-source front door (has `job` tool + `job-orchestration` skill). Existing deployments relying on the implicit `leader` default will now route chat messages to `ari` instead. Operators who need `leader` can set `default_agent: "leader"` explicitly in the source config.
- **Reasoning echo flipped from allowlist to denylist**: `reasoning_content` is now echoed back in multi-turn assistant messages for every model by default (previously a `deepseek`-only allowlist). Operators on endpoints that reject the extra `reasoning_content` field (e.g. the raw OpenAI API returning 400 on unknown fields) should set `OPENAI_REASONING_ECHO_DISABLED_MODELS=gpt-4o,claude` (example values) to opt those models out. The old `OPENAI_REASONING_ECHO_MODELS` env var is no longer read; leaving it set logs a deprecation warning at startup pointing to the new key.
- **`OPENAI_ALLOWED_MODELS` renamed to `OPENAI_SELECTABLE_MODELS`** (soft deprecation): the env var governing the spawn-time model allowlist has been renamed. The new primary name is `OPENAI_SELECTABLE_MODELS`; the legacy `OPENAI_ALLOWED_MODELS` is still honored when the new name is unset, but a one-shot deprecation warning is logged at startup. The internal config field (`config.llm.allowed_models`) and the governor `<allowed_models>` prompt block name are unchanged — only the env-var-level aliasing changed. **Operator action**: rename the env var in your `.env` / launcher exports from `OPENAI_ALLOWED_MODELS` to `OPENAI_SELECTABLE_MODELS` to silence the warning. The allowlist is consulted only by the four spawn-time selection flows (spawn `model=` override, weighted `llm_models` pool filter, `spawn_councilor` validation, session-restore re-validation); purpose-bound models (`model_title`, `model_keywords` when set to a fixed value, `model_vision`, compaction, skill evolution) are unaffected and continue to use their own env vars / YAML keys.
- **Empty / whitespace-only env values behave as unset** for both `OPENAI_SELECTABLE_MODELS` and `OPENAI_ALLOWED_MODELS` (legacy shell-style `:-` semantics preserved). A bare `KEY=` line in `.env` — which `launcher.sh` `load_env_file` exports verbatim — produces the documented default (`["agentic", "coding"]`) rather than an empty/unrestricted allowlist, and never fires a spurious deprecation warning. **There is no env-var path to unrestricted mode**; operators who want to lift restrictions entirely must hardcode `allowed_models: []` in `config.yaml`.

### Fixed

- **TOCTOU race in `job_create` watch registration**: When `watch=True`, the watcher is now registered BEFORE the job is enqueued, closing a race window where fast jobs could complete before the watcher was registered (causing missed `[JOB_EVENT]` notifications).
- **`job_continue` crash with `USE_WORKER_POOL=false`**: Direct `manager._task_repo` attribute access replaced with defensive `getattr` pattern.
- **`watch_job`/`watch_jobs` missing error/result context**: Terminal job notifications now pass `result_summary` explicitly so the downstream resolver can fill gaps.
- **`ENSEMBLE_DEFER_AUTOPROMOTE_ENABLED` default flipped OFF → ON** (operator decision 2026-09-06 after soak). The Pattern-(g) defer-self-witness watchdog's bounded unstick (`_resolve_defer_autopromote_enabled` in `daemon/services/job_recovery_service.py`) now runs by default — an unset env var, a blank value, and unparseable non-blank values all resolve to ON. The explicit-OFF escape hatch is byte-identical to the previous default: set `ENSEMBLE_DEFER_AUTOPROMOTE_ENABLED=0` (also accepts `false` / `off` / `no`) and restart. The default-OFF path still emits only the WARN and writes nothing — the `OFF=no-writes` contract is unchanged. Census unchanged (23/1/0): the unstick writes `task.is_deferred` only, which is out of the admission-state writer scope. Boot-log copy (`emit_defer_autopromote_boot_log`) updated to state the new default and the explicit-OFF escape hatch.

### Added

- **DependencyBus service** (`daemon/services/dependency_bus.py`) — new authoritative parent-waits-for-children mechanism. DB-backed via the `dependency_watchers` table; watcher state survives restart by construction (no `rebuild_from_db` hack). Public API: `watch(source_task_id, FollowUp)`, `emit_terminal(task_id, Outcome)`, `cancel_for_target(target_instance_id)`. The `start()` method warms the in-memory cache from the DB and recovers FIRED-but-unsent rows for crash safety.
- **`dependency_watchers` table** (`daemon/repositories/dependency_bus/`) — durable storage for in-flight parent→child correlation. Keyed by `source_task_id` for O(1) terminal-emit lookup. Columns: `watch_id`, `source_task_id`, `target_instance_id`, `follow_up_payload` (JSON), `metadata` (JSON), `created_at`, `fired_at` (nullable), `state` (PENDING / FIRED / CANCELLED). Uses the `WriteGuardSession` pattern.
- **`use_dependency_bus` feature flag** (default `True`) — toggles between the DependencyBus (authoritative) and the CorrelationManager (rollback path). `use_dependency_bus=False` reverts to the proven in-memory CM path with no code change.
- **`completion_delivery_path=cm|bus` structured log metric** — every terminal emit writes this key, letting operators verify which authority is in effect per request.
- **30-test Dependency Bus test pack** (`tests/test_dependency_bus.py`, 25 SQLite + 5 PostgreSQL in `tests/postgres/test_dependency_bus_pg.py`) — proves the bus eliminates the double-decrement bug, survives restart, enforces backpressure, and that `cancel_for_target` prevents orphan FollowUps.
- **Pause pre-check in `JobProcessor.start_job`** — instance pause is now a pre-check before admitting a job (replaces the historical `MessageJobHandler.handle()` pause-vs-terminate discrimination).

### Changed

- **`use_dependency_bus` default flipped to `True`** — the Dependency Bus is the source of truth for parent-child correlation. The CorrelationManager is no longer on the hot path.
- **Single execution path** — WorkerPool is the sole execution layer for all work (messages, tasks, completion reports, error reports). The JobQueue is now scheduling vocabulary only (priority, queue management, project scoping for `Task` rows).
- **Pause semantics** — `pause_instance_cascade()` now calls `dependency_bus.cancel_for_target()` on the paused root, cancelling any in-flight FollowUps that would otherwise land on a paused parent. `terminate_instance()` calls the same on the terminated node (after the DB cascade + lifecycle event publish).
- **Completion delivery via DependencyBus** — child completions and error reports now flow through `dependency_bus.emit_terminal()` (gated behind `use_dependency_bus`, called from `child_reports.py` / `error_reporting.py`) instead of `CM.resolve_response()`. The `MessageProcessingPipeline` still owns the shared six-stage flow but delegates the terminal emit to those services — no separate stage 5 hook.
- **Documentation** — `docs/architecture/message-processing-and-correlation.md`, `docs/architecture/job-task-pause-resume.md`, and `docs/architecture.md` updated to reflect the new architecture (single dispatcher, DependencyBus, removed dual-path, dead-but-present columns).

### Removed

- **`MessageJobHandler` (770 lines, `daemon/services/message_job_handler.py`)** — deleted in D12. The MESSAGE-dispatch branch in `JobProcessor` is also gone (D11). Pause-vs-terminate discrimination has moved to a pre-check in `JobProcessor.start_job`.
- **MESSAGE-specific helpers in `JobQueueService`** (`daemon/services/job_queue_service.py`) — removed in D13. The JobQueue no longer owns a `JobItem` lifecycle for messages; only `Task` rows are written.
- **`job_type='message'` JobItem rows** — no longer written. `JobItem` rows now exist only for non-message work (scheduler, webhook, project-rooted tasks).

### Deprecated

- **`Instance.waiting_for`** — dead-but-present column. Was the legacy control-flow counter (ADR-011), then became a rebuild-only cache for the CM. Post-Phase-D, completion flows through the DependencyBus. Pending drop via `20260621_000002_drop_legacy_completion_columns.sql`.
- **`Instance.children`** (denormalized JSON array) — dead-but-present cache. Pending drop via the same migration.
- **`instance_hierarchy` table** — dead-but-present. The hierarchy is encoded in `Instance.parent_id` and the live `dependency_watchers` rows. Pending drop via the same migration.

### Migration

- **`20260621_000002_drop_legacy_completion_columns.sql`** (new, IRREVERSIBLE, **not auto-applied**) — drops `Instance.waiting_for`, `Instance.children`, and the `instance_hierarchy` table. Manual application required after **2+ weeks of clean bus operation** in production. Operators should drain in-flight jobs before applying.

### Rollback

- **`use_dependency_bus=False`** — reverts to the CorrelationManager (in-memory `_pending` + per-parent `asyncio.Lock`) as the completion authority. No code change required; the flag is a kill switch. The CM was the proven completion mechanism for the previous release.
- **`use_legacy_waiting_for_cascade=True`** — re-enables the legacy `waiting_for` SQL cascade and the `SELECT COUNT(*)` fallback (defensive last-resort). Useful only if the bus AND the CM both fail in production.
- **`debug_completion_invariant=True`** — keeps the CM tracking in parallel with the bus and logs divergence between CM pending counts and `dependency_watchers` rows. Observability safety net for one more release.

### Migration map: which call sites changed

| Site | Before (Phase C) | After (Phase D) |
|------|------------------|-----------------|
| `daemon/services/message_processing_pipeline.py` | `CM.resolve_response()` not present (CM hook fired by `child_reports`) | unchanged — pipeline delegates to `child_reports` / `error_reporting` |
| `daemon/tools/instance.py` `send_message` | `notify_corr_register` (CM hook) | `dependency_bus.watch(FollowUp)` (under flag) |
| `daemon/services/child_reports.py` | `notify_corr_resolve` (CM hook) | `dependency_bus.emit_terminal()` (under flag) |
| `daemon/services/error_reporting.py` | `notify_corr_resolve` (CM hook) | `dependency_bus.emit_terminal()` (under flag) |
| `daemon/services/instance_lifecycle.py` `pause_instance_cascade` | (no bus call) | `dependency_bus.cancel_for_target(root_id)` (under flag) |
| `daemon/services/instance_lifecycle.py` `terminate_instance` | (no bus call) | `dependency_bus.cancel_for_target(instance_id)` (under flag) |
| `daemon/services/job_processor.py` `_process_next_job` | `job_type='message'` branch | branch removed; pause pre-check on `start_job` |

---

## Earlier (2026-06-20) — Phase A + B + C

- **Phase A** (premature-completion bug class): `USE_LEGACY_WAITING_FOR_CASCADE` and `DEBUG_COMPLETION_INVARIANT` flags; `CorrelationManager` is the authoritative completion mechanism; `waiting_for` is a rebuild-only cache per ADR-011. Fixed Race #1, Race #3, Race #5, the cross-dispatcher checkpoint corruption, and the sync/async deadlock.
- **Phase B** (`watch_job` Variant B): `watch_job` now routes through the CorrelationManager via `pending_jobs`; eliminates the `watch_job` fire-and-forget premature-completion bug class.
- **Phase C** (single dispatcher): `MessageJobHandler` demoted to cross-instance handoff only (C-M5); ExecutionGate collapsed from DB-backed lease to per-instance `asyncio.Lock` (C-M6, ~700 lines → ~40); all WorkerPool + JobQueue dispatch paths share a unified `MessageProcessingPipeline`; pause/terminate matrix regression-tested.
e matrix regression-tested.
