# HANDOFF — ari: drop `shared_meta_kv` from tools.allow (Emperor ruling 2026-12-21)

Commission: double-check, then remove `shared_meta_kv` from the ARI agent's tool allow-list IF nothing critical depends on it. Stage-only discipline: merged to latest, NOT staged, NOT tagged — the live promote is the Emperor's ceremony (next stage cut from latest carries it; precedent a52485e5b).

- Feature branch: `sonic/ari-kv-allowlist`
- Integration merge: `6e6f091c6` (merge --no-ff of module `5b97a2966` onto base `672022fce` = origin/latest at dispatch)
- Module: `ari-kv-allowlist` (sonic-coder) — worktree `/home/nea/ensemble-src-wt-ari-kv-allowlist-mod`, branch `sonic/ari-kv-allowlist-mod` @ `5b97a2966`
- Diff range (code): `672022fce..6e6f091c6` — 2 files, +37/−9. This HANDOFF lands in the following commit on the feature branch.

## Files touched across modules

- module `ari-kv-allowlist`:
  - `agents/ari/meta.json` — −1 line: `"shared_meta_kv",` removed from `tools.allow` (46 → 45 entries; `version` NOT bumped — house convention, cf. the 2026-11-16 `room` addition).
  - `test/packs/shared_context_tool_filter_check.sh` — +37/−8: `ari` removed from the holders census `AGENTS=()` (22 → 21; `EXPECTED_COUNT` derives from the array); header rewritten to state that `ari` is a DELIBERATE non-holder with the ruling rationale written out; explicit NEGATIVE pin added in the python body (reads `agents/ari/meta.json`, exits 1 if `shared_meta_kv` reappears in `tools.allow`).
- integration (this file): `.agents/shared/planning/sonic-team/ari-shared-meta-kv-removal/HANDOFF.md`

## What changed

Ari (front-door agent; does not spawn instances; the board is its durable surface) no longer receives the `shared_meta_kv` tool category. Measured effect on the rendered tool-schema section (existing harness `tests/benchmarks/measure_tokens.py`, `_build_role_payloads("ari")` + `count_obj_tokens`, cl100k_base): **33,319 → 32,861 tokens (−458)**, tools 168 → 167. Isolated schema: 461 tokens cl100k_base / 473 o200k_base. No daemon code changed. The ambient `[SYSTEM CONTEXT: Shared Meta KV]` injection (`daemon/services/context_messages.py::_fetch_kv_metadata`) is NOT gated on the agent's allow-list and is unchanged — it still renders whatever rows exist under a tree's root key; the store, its data, and every other agent are untouched.

### Double-check verdict (a–e) — CLEARED; the Emperor's decision rule did not fire

(a) Consumer census. Holders: 44 `agents/*/meta.json` carry the category (`sonic-reviewer`, `sonic-tester` deny it). Daemon-side store access besides the tool itself:
  - READ `daemon/services/context_messages.py:2251 _fetch_kv_metadata` → `build_shared_meta_kv_message` (:1637) ambient block; context_key = `_resolve_tree_root_id` (:2207); gated ONLY by `ENSEMBLE_KV_AMBIENT_SYSTEM_DEFAULT_ENABLED` (default ON) and the D3/D4 freshness flags — never by the agent's tool allow-list; returns `None` on an empty partition → no block. Wired via `instance_lifecycle.py:2167/4975`, `instance_messaging.py:5181`, `graph.py:819`, `persistence.py:1464`, `manager.py:1627/4658`.
  - WRITE `daemon/tools/compare_tools.py:666-690 _ensure_monitor_kv_recorded` — daemon-side, under the `compare_images` CALLER's own tree root (key `design.comparator.monitor`; sentinel fallback `compare_tools_module`) — never Ari's tree. WRITE `daemon/services/room_gc.py:205/261` — fixed maintenance key `room_gc_sweeper` (:102), key `dry_run_completed`.
  - POK gate `daemon/tools/pok.py:707` names `("board", "shared_meta_kv")` as a routed destination; `destination_available` (:955) takes the BOARD branch for that tuple (explicit `board` grant + `BOARD_AUTHORIZED_AGENTS = frozenset({"ari"})`, `board_tools.py:104`) — the KV grant is never consulted.
  - `_tool_registry.py:61/2160` are the tool-universe lists (validation + frozen-binary fallback), not agent pins. Hosted-MCP equivalent `ensemble_context_metadata*`: docstring-only (no code path). Scripts (`retire_stage_trees.sh:70-79,937`, `audit/carrier_scan.py`, `disk_sweep_fence.sh`): comments / table-name strings only.
  - Prompt text: NO `agents/ari/*.md`, NO `agents/charter/*.md`, NO skill references the tool. Other agents' prompts (governor, designer, planner, PM, video-*, aegis, sonic-*) instruct their OWN use — observation only.
  - DECISIVE: no reader/writer operates under an Ari root key in a way that depends on Ari holding the category; no cross-root read expects Ari-written rows.
(b) Charter. `agents/charter/meta.json:11` holds the category (untouched); zero charter prompt references; `generate_chart` (`daemon/tools/chart_tools.py`) hands off via `manager.enqueue_message(message=…)` — self-contained in the call/return; the reuse design ADJUDICATED AWAY the KV pointer (`.agents/shared/planning/generate-chart-charter-reuse/decisions.md:25`, `phase1-plan.md:34`: "the reuse path never touches the KV repo under pure query-discovery"); discovery is instance-query-based (`_find_reusable_charter` :325 — parent_id + agent_id + invoked_as_tool). No chart dependency.
(c) context_key. Resolved lazily in the tool body (`shared_meta_kv_tools.py:113`) via `manager._instance_repository.get_tree_root_id(current_instance_id)`, fallback to the caller's own id (:114-122). Job-dispatched instances are tree ROOTS: `daemon/services/job_processor.py` spawn sites :1307 / :1413 / :1723 call `spawn_instance_with_mcp(...)` with NO `parent_id` (the file contains zero `parent_id` references) → `spawn_instance_async` → `spawn_instance(parent_id=None)` (`manager.py:12622`). Front-door-dispatched lanes never share Ari's partition (matches the mission-graph evidence: lanes read `parent_mission_id: null`).
(d) Pins. Census pin `test/packs/shared_context_tool_filter_check.sh` (registered `.agents/tester/PACKS.md:4813`) — UPDATED in this change (never weakened/deleted; the exception is written down and negatively pinned). Per-category ari pins unchanged and green: `tests/unit/test_ari_user_ruling_allow_sets.py`, `test_board_registration.py`, `test_self_alarm_registration.py`, `test_memoir_about_tool.py`, `test_ari_agent.py`, `tests/unit/tools/test_pok_census_route_unit.py:298` (`destination_available("ari", ("board", "shared_meta_kv")) is True` — board branch, unaffected). No exact-set pin of Ari's whole allow-list exists (contrast maintenancer's `MAINTAINER_META_ALLOW`). Prompt-artifact seal: `agents/.prompt-artifacts.sha256` covers ari `rule.md`/`soul.md`/`tools_note.md`/`workflow.md` ONLY — `meta.json` is not in the versioned set → no baseline regen, no re-pin, no seal trip (`tests/test_prompt_artifact_baseline.py` 19 passed on the merged tree; the diff touches no `.md`).
(e) Data. SKIPPED — the store is the `shared_context_metadata` table in `ensemble_prod` (PostgreSQL); no sanctioned credential-free read path from this lane; live contact fenced. The front-door evidence (4) ("a fresh Ari root key read {}") stands as the commissioner's observation, not independently verified here. No rows read; none deleted; orphan rows untouched by design.

## What is UNTESTED

- No booted-daemon run of Ari's tool surface after the change (config-level change; the effect was verified through the harness's real `create_instance_tools` → `openai_tool_payloads` path — the same builder graph assembly uses — not through a live graph).
- Data leg (e) not exercised (no sanctioned path) — rows under Ari root keys unknown; harmless by design and not deleted.
- The census pack remains RED on latest for a PRE-EXISTING reason outside this scope: `gaia: 'shared_meta_kv' not in tools.allow` (gaia's entry left exactly as-is; adjudicating gaia is not this commission's call).
- o200k_base whole-section "before" was not captured directly (only the cl100k before/after pair was measured on the identical harness); the o200k saving is approximated from the isolated schema (473 tokens).

## Known risks

- Behavioural: none found that depends on Ari holding the category. Ari's single historical use (2026-12-12, front-door evidence — not independently verified) was a redundant second copy of lane handles beside a board note; the board remains its durable surface.
- Regression guard: a future template sweep re-adding the category to ari trips the new negative pin in the census pack (intended, loud).
- Registry drift: `.agents/tester/PACKS.md:4813` still describes the pack as covering "22 agent meta.json files (20 active + _baby_template + _mother)" — tester-owned file carrying other lanes' uncommitted edits; NOT edited here. The tester lane should refresh that description when it re-runs the pack.
- Cosmetic: the negative pin reads `ari_data.get("tools", {})` — a non-dict `tools` would raise AttributeError (still a non-zero exit; fail-loud, never a silent pass).
- Rollout: the live daemon applies the allow-list change only at its next restart/promote (Emperor's ceremony); until then live Ari still carries the schema.
- Integration seams: none — single module, two disjoint files; origin/latest did not move during the lane (672022fce at dispatch and at merge); the token-cost lane's worktree (`ensemble-src-wt-btcost`) was checked twice and is not touching `agents/ari/meta.json`.

## How to verify

From a clean checkout of the feature-branch tip, with the project venv (`PY=.venv/bin/python`), env-fenced — scrub `POSTGRES_*` per-variable (never `env -u POSTGRES_*`), pin `ENSEMBLE_RAM_GUARD=0 ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0` in a daemon-child shell:

1. `"$PY" -c "import json;a=json.load(open('agents/ari/meta.json'))['tools']['allow'];print('shared_meta_kv' in a,len(a))"` → `False 45`
2. `git diff --name-only 672022fce HEAD` → exactly `agents/ari/meta.json`, `test/packs/shared_context_tool_filter_check.sh`, and this HANDOFF.md
3. `bash test/packs/shared_context_tool_filter_check.sh` → FAIL with EXACTLY one line `- gaia: 'shared_meta_kv' not in tools.allow` and NO ari line (pre-existing gaia red; the ari negative pin passes)
4. `env -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_HOST -u POSTGRES_PORT ENSEMBLE_RAM_GUARD=0 ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 "$PY" -m pytest -q -p no:cacheprovider tests/unit/test_ari_user_ruling_allow_sets.py tests/unit/test_board_registration.py tests/unit/tools/test_pok_census_route_unit.py tests/unit/test_mcp_tool_filter.py tests/unit/test_ari_agent.py tests/unit/test_self_alarm_registration.py tests/unit/test_memoir_about_tool.py tests/unit/test_ari_pm_terminology_pins.py` → `179 passed` (baseline before the change on the first five files: 104 passed)
5. `… "$PY" -m pytest -q -p no:cacheprovider tests/test_prompt_artifact_baseline.py` → `19 passed` (seal intact)
6. Token check (existing harness, nothing new built): `python -c "import sys;sys.path.insert(0,'.');from tests.benchmarks.measure_tokens import _build_role_payloads,count_obj_tokens;print(count_obj_tokens(_build_role_payloads('ari')))"` → `32861` (before: `33319`; 167 tools, before 168)

## Bash-raises used

none — every command ran under the 600 s default; no raise consumed.

## Complexity self-assessment

low — a one-line JSON allow-list removal plus one census-pack update; no daemon code, no migration, no sealed file, a single module with disjoint files and no merge conflicts. The bulk of the commission was the read-only census (a–e), which is planning evidence, not change surface. No handover was raised; no override applies.
