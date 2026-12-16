HANDOFF_PATH = .agents/shared/planning/sonic-team/embedded-llm-streaming/HANDOFF.md

# HANDOFF — embedded-llm-streaming

Commission: Emperor directive 2026-12-15 (Ari -> sonic-leader) — make EVERY embedded (non-graph) LLM caller use the MAIN agents' engine mechanics (streaming + proxy ping + failover/retry). Route STANDARD, phases A->E.
Base `3549ef811` (origin/latest at dispatch). Task worktree `/home/nea/ensemble-src-wt-embedded-streaming`, branch `feature/embedded-llm-streaming`.

## Phase A — the audit

### The main engine (the reference)
- **client class**: `ThinkingChatOpenAI(ChatOpenAI)` — `daemon/graph.py:4231`.
- **how streaming is requested**: `clean_llm_config` injects `streaming=True` (ClassVar `ThinkingChatOpenAI.default_streaming`, default True, operator knob `OPENAI_STREAMING`) at `daemon/graph.py:4681`, plus `stream_usage=True` at `:4688`.
- **the ping mechanism is NOT a header.** llm-supervisor-proxy writes `: connected` at t=0 and a `: heartbeat` SSE comment every 5 s ONLY when the request body carries `"stream": true` — `pkg/proxy/handler.go:1149-1181` (SSE headers + `: connected` + `startSSEHeartbeat`), `pkg/proxy/heartbeat.go:17,27-57` (5 s interval); `isStream` is read from `requestBody["stream"]` at `pkg/proxy/handler_functions.go:118-120`. A non-streamed request sends zero bytes until generation completes and dies at Cloudflare's ~125 s read window (HTTP 524).
- **headers the daemon does send**: `x-proxy-app: ensemble`, `x-proxy-interleaved-thinking: True`, `X-LLMProxy-Buffer-Response: true` (default-on) — the graph builder's `default_headers` block in `daemon/graph.py`. The buffer header selects BUFFERED delivery (content withheld); the heartbeats still flow.
- **consumption**: the turn streams the graph (`graph.astream`, `daemon/services/instance_messaging.py`) and the LLM node calls `current_llm.invoke(...)`, which with `streaming=True` consumes the SSE stream and aggregates chunks.
- **failover/retry**: `wrap_langchain_failover` — `daemon/services/llm_failover.py:617` (transient_max=3 / timeout_max=2, swap to `base_url_backup` with a reset budget; `wall_clock_cap_s` default 45.0 is a BETWEEN-attempts stop and never cuts mid-flight; HA is carried for `invoke` only).

### The embedded sites (NOT = the migration list)
| # | site | client | streaming | ping | per-call timeout | retries | class |
|---|---|---|---|---|---|---|---|
| 1 | `memoir_reflection_service.py:1450/1464` (reflection + constellation + tier-2) | raw `openai.OpenAI` | no | no | 180 s read (connect 5 s) | SDK 0; facade 1/1 | **NOT — migrated** |
| 2 | `memoir_poignancy_service.py:695/705` | raw | no | no | 30 s | SDK 0; facade 1/1 | **NOT — migrated** |
| 3 | `memoir_persona_gate.py:1105/1111` | raw | no | no | rides the 180 s knob | SDK 0; facade 1/1 | **NOT — migrated** |
| 4 | `skill_search_service.py:190/191` | raw | no | no | SDK default 600 s | SDK default 2 + facade 3/2 | **NOT — migrated** |
| 5 | `skill_evolution_service.py:117/118` | raw | no | no | 600 s | same | **NOT — migrated** |
| 6 | `skill_embedding_service.py:167/168` | raw | no | no | 600 s | same | **NOT — migrated** |
| 7 | `snapshot_search_service.py:853/854` (L3 `_llm_select`) | raw | no | no | 600 s | same | **NOT — NOT migrated (collision)** |
| 8 | `snapshot_embedding_service.py:265/266` (query expansion) | raw | no | no | 600 s | same | **NOT — NOT migrated (collision)** |
| 9 | `pok_gate.py:1329/1335` (write-gate judge) | raw | no | no | re-derived per attempt from a live cycle deadline | SDK 0 | **NOT — NOT migrated (collision + semantic)** |
| 10 | `decision/client.py:394-397` | httpx POST `/v1/decisions` | n/a | n/a | `httpx.Timeout(budget)` | none | out of scope — a different endpoint a chat-streaming helper cannot serve |
| 11 | `plugin_subsystem/opendesign/generate.py:1059` | raw | **yes** (`stream=True`) | yes | explicit | param | SAME-ENGINE |
| 12+ | compaction x2, keyword_extraction, title_generation, attestation_report_judge, child_reports x2, symptom_repair_engine, room_naming, watcher_context_builder, graph loop-repair / eval LLMs | `ThinkingChatOpenAI` via `clean_llm_config` | yes | yes | `request_timeout` 610 s default | facade where wrapped | SAME-ENGINE |
| — | embeddings (`skill_embedding:219`, `snapshot_embedding:293`, `memoir_embedding_worker:245`) | raw | never streamed — the endpoint has no streaming surface | — | — | — | out of scope |

## The pick and why

**Option 2 — one shared text-in/text-out helper that REUSES the main agents' streaming client class.** `daemon/services/embedded_llm_stream.py::stream_text` composes `clean_llm_config` + `ThinkingChatOpenAI` + `wrap_langchain_failover`, so streaming, the proxy ping, failover and retry are INHERITED, not re-implemented; it adds only what the main path never needed — a HARD per-call TOTAL cap (default 180 s, per-site override) and a per-site retry policy. Options 1 and 3 were rejected: the audit proves ping requires only `stream:true` on the wire, which the helper delivers, so neither hidden agents nor a blocking sub-agent tool is needed (and neither may add agents to the agents list).

## Files touched across modules

module `els-helper` (branch `sonic/els-helper`, merged slot 1):
- `daemon/services/embedded_llm_stream.py` (NEW, 448 L)
- `tests/unit/test_embedded_llm_stream.py` (NEW, 834 L)

module `els-memoir` (branch `sonic/els-memoir`, merged slot 2):
- `daemon/services/memoir_reflection_service.py`
- `daemon/services/memoir_poignancy_service.py`
- `daemon/services/memoir_persona_gate.py`
- `tests/unit/test_memoir_v2_reflection_timeout_model.py`, `tests/unit/test_memoir_v2_sibling_lane_timeouts.py`, `tests/unit/test_memoir_v2_poignancy_service.py`, `tests/unit/test_memoir_v2_jev_classifier.py`, `tests/unit/test_memoir_v2_reflection_service.py`

module `els-skill` (branch `sonic/els-skill`, merged slot 3):
- `daemon/services/skill_search_service.py`, `daemon/services/skill_evolution_service.py`, `daemon/services/skill_embedding_service.py`
- `tests/unit/test_skill_embedded_stream_migration.py` (NEW), `tests/services/test_skill_search_service.py`, `tests/services/test_skill_embedding_service.py`, `tests/services/test_skill_phase2_integration.py`, `tests/services/test_skill_search_fusion.py`, `tests/tools/test_skill_search_fusion_guard.py`, `tests/unit/test_llm_failover_v2.py`, `tests/unit/test_llm_failover_v2_resilience.py`, `tests/unit/test_llm_request_gzip_edge_cases.py`, `tests/unit/test_embedding_gzip_exempt.py`, `tests/unit/test_project_skill_source_phase4_wiring.py`, `tests/unit/routers/test_skills_search_invisibility.py`, `tests/integration/test_skill_cross_phase_flow_a.py`

module `els-release-bump` (branch `sonic/els-helper`, merged slot 4):
- `daemon/__init__.py`, `pyproject.toml`, `tests/test_api.py`, `uv.lock` (4 files, +4/-4, mirroring `ee6827215`)

integration (this author): `.agents/shared/planning/sonic-team/embedded-llm-streaming/HANDOFF.md`.
Total diff vs base: **30 files**.

## What changed

Six embedded chat call sites now stream through the main engine instead of issuing a non-streamed raw-SDK POST. The wire request carries `"stream": true`, so the proxy emits `: connected` + a `: heartbeat` every 5 s and the ~125 s Cloudflare read window can no longer kill a long call. Every migrated site keeps its own parsing, degradation, empty-response guards and error strings; the memoir lanes keep their per-attempt bounds (180 / 180 / 30 s) and their `transient_max=1 / timeout_max=1` ladder, with the hard cap derived as `T + 2.0 + T` (362 / 362 / 62 s at the shipped knobs) so the bound follows an operator knob rather than freezing. The three skill sites gain the proxy identity headers they never had, and lose the SDK's invisible second retry ladder. Embeddings, the opendesign lane and every already-streaming LangChain site are untouched.

## What is UNTESTED

- **No live or networked LLM call was made.** All evidence is network-free (MockTransport / local-socket SSE harnesses). The real llm-supervisor-proxy path, the real Cloudflare 125 s window and the backup-endpoint failover swap were never exercised.
- **No daemon restart, no promote, no live-install verification.**
- **Packs (7 run on the merged tree): 3 PASS, 4 FAIL — every failure is outside this diff.** PASS: `memoir_persona_lane_unit_test.sh` (23), `memoir_budget_unit_test.sh` (10), `skill_evolution_unit_test.sh` (23 + 3 consecutive acceptance runs, 0 reds). FAIL: `memoir_knob_unit_test.sh` (1 failed / 39 passed — `tests/unit/test_memoir_knob_truth_table.py`, NOT in the diff; the module report reproduces it from a pristine base archive, env-dependent), `skill_services_gzip_regression_unit_test.sh` (3 failed / 220 passed — `tests/manager/test_skill_service_init.py`, NOT in the diff), `skill_injection_budget_unit_test.sh` (3 failed / 30 passed — `tests/services/test_skill_roster_manifest.py`, NOT in the diff), `skill_id_verbatim_contract_unit_test.sh` (mutation leg M-B2e `PLANT-FAILED` — the leg plants into `daemon/tools/skill_evolution_tools.py`, NOT in the diff; the plant anchor does not match on this base). **I did not re-run these at base**: no base worktree exists and cutting one is fenced by the disk steer, so "pre-existing" rests on the module reports plus the fact that none of the failing files are in the 30-file diff.
- **Two packs could not run at all, by design:** `embed_gzip_unit_test.sh` and `embed_consumers_unit_test.sh` are branch-pinned to `fix/embedding-gzip-exemption` and refuse any other branch. `sonic_memoir_reflect_timeout_gate.sh` **does not exist on this base** (I had it from a stale checkout).
- **Gzip seam**: `http_client` passthrough is exercised as an argument, not against a live gzip wire.
- **skill evolution's `_resolve_analysis_model` default path (model=None)** is unexercised — only the explicit-model path is tested.

## Known risks

- **Connect-axis regression (accepted knowingly).** The old raw client used `httpx.Timeout(T, connect=5.0)`; the helper feeds `per_attempt_timeout_s` as a single `request_timeout`, so ALL httpx axes are now T. **A dead peer now fails connect at up to 180 s instead of 5 s.** Restoring it would require passing a custom `http_client`, which opts the call out of the daemon's watchdog-wrapped clients — judged the worse trade.
- **Empty-200 semantics shifted.** The LangChain facade runs `validate_llm_response` INSIDE the retry scope, so an empty turn is now retried within the thin ladder and usually surfaces as `EmptyLLMResponseError` before the site's own guard fires; the legacy "no choices" branch is unreachable while the helper returns `str`. Site guards remain as backstops; end states are unchanged.
- **Deliberate skill deltas**: SDK `max_retries` 2 -> 0; per-attempt read 600 s -> 180 s; a NEW hard 180 s mid-flight cap where none existed; the facade's between-attempts cap moves 45 s -> 180 s (looser between attempts, but now genuinely cuts mid-flight).
- **An abandoned call is not cancelled.** On `EmbeddedLLMTimeout` the daemon worker thread keeps running to its own httpx deadline and is killed abruptly at daemon exit.
- **Helper deviation from the brief**: a daemon `threading.Thread` instead of `concurrent.futures` — a non-daemon pool worker pinned interpreter exit until its own httpx timeout (reproduced, `exit=124`). Public contract unchanged; pinned by `test_the_worker_thread_is_a_daemon`.
- **`httpx_timeout()` is kept but now has no in-repo production caller.**
- **Stale doc-only references** to `skill_embedding_service._do_chat_call` remain in `daemon/plugin_subsystem/opendesign/generate.py:1031` and `daemon/services/snapshot_embedding_service.py:253` (files outside the fence; behaviour unaffected).
- **Unmigrated NOT sites (3) — deliberate, reported, not overridden**: `snapshot_search_service.py` and `snapshot_embedding_service.py` are contended by `feature/snapshot-repair-lane` (dirty worktree, 12 commits ahead, 355 + 57 lines on exactly those files); `pok_gate.py` is contended by `feature/v3236-item2-pok-gate` AND its per-attempt deadline re-derivation cannot be preserved on the LangChain facade (the raw facade re-enters a factory per attempt; the LangChain one retries `invoke` on a mutated client). **These three still send non-streamed requests and can still die at the ~125 s window.**
- **Merge/integration**: four `--no-ff` merges, zero conflicts; every module was verified on its own branch and again on the merged tree.

## How to verify

```
cd /home/nea/ensemble-src-wt-embedded-streaming
git diff --stat 3549ef811..HEAD                      # 30 files
/home/nea/ensemble-src/.venv/bin/python -m pytest tests/unit/test_embedded_llm_stream.py -q   # 24 passed
/home/nea/ensemble-src/.venv/bin/python -m pytest tests/unit/test_skill_embedded_stream_migration.py tests/unit/test_memoir_v2_reflection_timeout_model.py -q   # 19 passed
/home/nea/ensemble-src/.venv/bin/python -m pytest tests/unit/test_memoir_v2_reflection_timeout_model.py tests/unit/test_memoir_v2_sibling_lane_timeouts.py tests/unit/test_memoir_v2_poignancy_service.py tests/unit/test_memoir_v2_jev_classifier.py tests/unit/test_memoir_v2_reflection_service.py tests/unit/test_embedded_llm_stream.py -q   # 170 passed
/home/nea/ensemble-src/.venv/bin/python -m pytest <the 12 touched skill unit/service suites> -q   # 258 passed, 1 pre-existing red
grep -rn "chat.completions.create(" daemon/services/memoir_*.py daemon/services/skill_*.py   # expect NO hits on the migrated chat paths
```
Packs need `.venv` in the worktree (this tree symlinks the canonical `/home/nea/ensemble-src/.venv`) and `uv` on PATH.

**Test evidence — counts.** helper 24; memoir 6 suites 170; skill 12 suites 258P/1F (the 1F is pre-existing and reproduces in a tree WITHOUT this module); merged-tree smoke 43; memoir broad sweep 944P/1 pre-existing env red (module report).
**Mutation legs (verbatim, from the module reports).** Helper: dropping the header + forcing `streaming=False` -> `8 failed, 16 passed`; the RED assertion reads `the outbound POST body must carry stream:true (got False) — a non-streamed request sends zero bytes until generation completes and dies at Cloudflare's ~125 s read window (HTTP 524)`; restored -> `24 passed`. Memoir: forcing `total_cap_s` to the helper default -> 2 red; poignancy `temperature` 0.0 -> 0.2 -> 1 red; both restored. The helper mutation is also pinned permanently in-suite (`test_d1_dropping_the_header_and_streaming_injection_turns_leg_a_red`).

## Bash-raises used

none. No raise was requested or consumed. Note for the record: the `els-memoir` module declared three bash calls with tool timeouts above 600 s (900/950/1250 s) without an explicit raise; actual runtimes were 17 s / 19 s / 339 s, all inside the 600 s command rule.

## Complexity self-assessment

**medium** — the audit was clean and bounded (9 NOT sites, one shared shape), the reference engine was reused rather than modified, and the fences held. Raised-band triggers that were considered and rejected: the migration does not touch `llm_failover.py` / `graph.py` / any budget or concurrency cap, and every site kept its own semantics. Two collision-blocked sites and one semantic-incompatibility were left as explicit open items rather than forcing the fleet.

## Release state (Phase E)

- Version bumped `0.32.77 -> 0.32.78` (4 canonical files, mirroring `ee6827215`).
- Tag slot **v0.32.78**, derived LIVE from origin tags at tag time (origin's highest was v0.32.77; free on origin and locally).
- **STAGING WAS NOT EXECUTED — fenced by the front door** (Ari steer `de5a9be1`: the 12 GiB stage gate is shut, staging fenced until it reopens or the Emperor says "cut now"). No stage path, no `releases/` write, no live-install write. Verbatim disk read at the fence: `/dev/sda1 246918062080 237500727296 9400557568 97% /` (9,400,557,568 B free). No promote was run.
- **Worktree close receipts** are delivered in the integration report, not here: by protocol the Close Gate runs AFTER the push (merge -> push latest -> push tag -> stage -> Close Gate), so they cannot be inside a file that is itself part of the pushed tip. At handoff time the two landed module trees were still open and REFUSED on G1 (`wt-refuse: path=/home/nea/ensemble-src-wt-els-helper branch=sonic/els-helper tip=ae7dccc30 guard=G1 reason=not-merged-into-origin/latest`; `wt-refuse: path=/home/nea/ensemble-src-wt-els-memoir branch=sonic/els-memoir tip=a49f2a1ee guard=G1 reason=not-merged-into-origin/latest`) — G2/G3/G4 all passed, the tips are not orphaned (contained by `feature/embedded-llm-streaming`), and they close immediately after the push.

## Collisions (one writer per file — reported, never overridden)

- `feature/snapshot-repair-lane` — dirty worktree, 12 ahead, touches `snapshot_search_service.py` (355 lines) + `snapshot_embedding_service.py` (57) => those two sites NOT migrated.
- `feature/v3236-item2-pok-gate` — 1 ahead, touches `pok_gate.py` => POK judge NOT migrated (also semantically incompatible, see Known risks).
- `origin/feature/llm-retry-resilience` — checked per the dispatch note; last commit 2026-04-04 (dead), touches `graph.py`/`config.py`/`api.py`, NOT `llm_failover.py` => no overlap with this diff.
- `sonic/pok-gate-judge-cap` (+m1/m2), `sonic/compact-fresh-swap`, `feature/snapshot-guardrails` — touch tests/planning/scripts only => no overlap.

---

# FIX ATTEMPT (re-dispatch 1) — supersedes `## Release state (Phase E)` and `## What is UNTESTED` above where they conflict

The commission's ONE fix attempt (leader rule 6) after `REVIEW: PASS` + `TEST: FAIL` on tip `06d80bba1` (tag v0.32.78). A FRESH reviewer + FRESH tester re-verify the new tip; if that fails the commission closes `SONIC-VERDICT: FAIL`.

**Fix range**: `06d80bba1..` the commit tagged **v0.32.79** — module `els-fix` (branch `sonic/els-fix`: `c7ed296c9` fix + `ed5af989e` registry rows), 9 files, +832/-21.

## Defect A closed — the 7 net-new adversarial reds

Cause (tester; I reproduced the counts myself): the migration removed the module-level `import openai` from `daemon/services/skill_search_service.py` and `daemon/services/skill_evolution_service.py` (1 at base / 0 at tip in BOTH), and `tests/unit/test_llm_failover_v2_adversarial.py::_patch_raw_openai` reads `module.openai` -> AttributeError. A merge seam no per-module report could see.

Fix: `_patch_raw_openai` now resolves `getattr(module, "openai", openai)` — the site symbol when present, else the `openai` PACKAGE, which is the exact seam `langchain_openai` builds `ThinkingChatOpenAI` clients from. The 2 stale nodes now assert exactly ONE call through the site's `stream_text` and feed the backup leg a proxy-shaped SSE chunk stream, keeping every original assertion.

**DEVIATION (accepted, with the measurement that forced it):** the brief said to re-add `import openai` to the two service modules. The module measured it — that turns `tests/unit/test_skill_embedded_stream_migration.py::test_no_raw_sdk_chat_construction_left_on_migrated_modules` RED (mutant 1 failed / restored 1 passed): a net-new red against the same brief's zero-net-new-reds gate, and it would rewrite a design pin authored by the migration in a file outside the module's file list. The two brief deliverables cannot both hold, so the test-side seam was chosen — no dead production import, every production pin intact, all 7 reds closed on the NEW path. The alternative stays available if the leader rules otherwise: add the import and relax that pin to construction-only.

### Red-vs-base table (B8 + B9) at the new tip
| surface | base `3549ef811` | tip `06d80bba1` | new tip (tag v0.32.79) |
|---|---|---|---|
| `test_llm_failover_v2_adversarial.py` | 48 passed | 7 failed / 41 passed | **48 passed** |
| `llm_failover_v2_adversarial_unit_test` pack | — | 7F / 41P | **PASS (48P)** |
| `buffer_response_header_family_unit_test` pack | 1 failed / 160 passed | 1 failed / 160 passed | **1 failed / 160 passed — unchanged** (the pre-existing `test_skill_search_falls_back_to_degraded_select_when_facade_exhausts`) |

Mutation legs for the 2 updated nodes (each RED -> byte-identical restore -> GREEN): drop `base_url_backup` from skill_search `failover_config`; the same in skill_evolution; short-circuit before the `stream_text` call in both.

## Defect B closed — the gate-coverage gap

`tests/unit/test_embedded_llm_stream.py` (24 nodes) and `tests/unit/test_skill_embedded_stream_migration.py` (4 nodes) were in NO registered pack. Two packs landed and are registered in `.agents/tester/PACKS.md`:
- `sonic_embedded_llm_stream_wire_unit_test` (adopted from the tester's draft, sha `9f65bc29...`) — LEG A wire identity + `stream:true`, LEG B interleaved heartbeats, LEG C deadline separation, plus a discriminating mutation leg.
- `sonic_embedded_llm_stream_unit_test` (new) — the 28 unregistered nodes.

Both rows carry the verdict actually OBSERVED on the tip they cite, never a copied one. The stale uncommitted row in the shared checkout — which claimed PASS at `06d80bba1` / v0.32.78 and was written against a detached HEAD — was deliberately NOT carried.

## Reviewer disclosures (REVIEW: PASS, non-blocking — now recorded)

1. `daemon/services/sonic_preflight.py:963-976` — `default_probe` issues a raw NON-streamed httpx POST to `{base}/chat/completions`; it is the one embedded chat caller absent from the audit table. NOT a miss: the deadline is `min(probe_timeout_s, 5.0, remaining)` at :1434 and `interpret_response` (:900-940) needs the non-streamed JSON shape.
2. `embedded_llm_stream.py:431-443` — the abandoned worker is not cancelled, and with a `: heartbeat` every 5 s the read deadline never fires, so a never-completing heartbeating stream leaks one daemon thread + socket until daemon exit (bounded by call rate; `daemon=True` pinned).
3. `daemon/llm_error_classifier.py:988` runs `validate_llm_response` INSIDE the retry scope -> `response_validation.py:455-462` now RAISES on `finish_reason == "length"` where the raw SDK returned partial text.

## Release state (fix attempt)

- Version `0.32.78 -> 0.32.79` (4 canonical files, +4/-4).
- Tag slot **v0.32.79**, derived live from origin tags. v0.32.78 is PUSHED and is never re-cut.
- **Staging still FENCED** (Ari steer `de5a9be1`): not staged, no promote, no artifact sha256. The disk read is reported verbatim in the integration report.
- The tester's `RESULTS/sonic-embedded-llm-streaming-results.md` is carried into the tip VERBATIM — this house keeps RESULTS under version control (2,574 tracked files under `.agents/tester/RESULTS/`). It records `TEST: FAIL` on `06d80bba1`; that is the honest history this fix supersedes.
- **Lint could not be run**: no Python linter exists in this repo (no ruff/flake8, no lint target, no CI workflow). The substitute evidence is `py_compile` rc=0 on the touched files plus both service modules byte-identical to base.
