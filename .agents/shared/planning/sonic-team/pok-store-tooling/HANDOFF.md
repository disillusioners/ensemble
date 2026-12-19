HANDOFF_PATH = .agents/shared/planning/sonic-team/pok-store-tooling/HANDOFF.md
# (repo-root-relative; ABSOLUTE inside the task worktree before the Close Gate: /home/nea/ensemble-src-wt-pok-store-tooling/.agents/shared/planning/sonic-team/pok-store-tooling/HANDOFF.md)

Commission: POK store tooling — three bounded code fixes (job 745208dd, 2026-12-19) + the front-door ruling 2026-12-19 (adjustments 1 & 2). STAGE ONLY, NO PROMOTE. No POK content curation by this lane (read-only on the live store).
Base: origin/latest `e1fc41ff515ae2f5e776856d1eb525617fcab9ae` (at plan-open; highest tag then v0.32.96).
`origin/latest` moved mid-lane to `912fb4c5c6ad7404b4103d82e097caf6f811442d` (sidecar-notify terminated-lane fix, disjoint files) — merged into the integration branch as `32428fd9b883349dbffd0bbf287710a65096077f`.
Integration branch: `sonic/pok-store-tooling` · integration tip: `ebdd16331939351473d3b160617385e38f3a5d26` (the post-tip BUMP commit) · release tag: `v0.32.97` (annotated object `be6b91f5fec3b7c1bc0a5f0656a8fa4c53113ae6` → peeled `ebdd16331…`).
Module branches (all merged `--no-ff`, merge-order slots; the release-cut landed `--ff-only` so the BUMP commit itself is the tip):
- M1 `sonic/pok-store-tooling-family` @ `519ff85fea5e536f8c5540e3c66c085bc751abb1` → merge `26a325935` (slot 1)
- M2 `sonic/pok-store-tooling-gate` @ `0a340cefc8baa8cc721ef79f7af1df1f8b32312c` (`97b0f836b` + bounce fix `0a340cefc`) → merge `77137aef6` (slot 2)
- M5 `sonic/pok-store-tooling-reslug` @ `30fe16b54dd822a0871d51a4233230f8e4bcc639` → merge `4aff50b96` (slot 3; front-door adjustments 1+2)
- M3 `sonic/pok-store-tooling-measure` @ `0d34adfb22ec4fbb3f5ad6976c0a5be595a6ef8d` → merge `30a23f9c7` (slot 4)
- M4 `sonic/pok-store-tooling-release` @ `ebdd16331939351473d3b160617385e38f3a5d26` → ff onto integration (slot 5; BUMP commit 0.32.96 → 0.32.97)
- origin/latest merge `32428fd9b883349dbffd0bbf287710a65096077f`; pushes: `sonic/pok-store-tooling:latest` (ff 912fb4c5c..32428fd9b, then 32428fd9b..ebdd16331), tag `refs/tags/v0.32.97` (both annotated + peeled refs verified via ls-remote).
Foreign content disclosed: commit `912fb4c5c`/its lane files (daemon/routers/live_view_interactive.py, daemon/services/sidecar_message_lane.py, daemon/standalone_public_lifespan.py + tests/docs) arrive from origin/latest 912fb4c5c, not this lane.
Knowledge gap carried: the plan-open `explore()` timed out twice (300 s each) → fell back to `pok_query` (universal read); no stored-experience distillation rode into the briefs.

## Files touched across modules

**M1 `pok-store-tooling-family`** (branch `519ff85fe`, merge `26a325935`)
- `daemon/services/pok_service.py`
- `daemon/services/settings_service.py`
- `daemon/config.py`
- `daemon/services/pok_ari_seam.py`
- `daemon/services/pok_context.py`
- `daemon/tools/pok.py`
- `tests/test_settings_resolution.py`
- `tests/unit/services/test_system_locked_settings_unit.py`
- `tests/unit/services/test_pok_service_unit.py`
- `tests/unit/services/test_pok_family_strict_unit.py`
- `tests/unit/repositories/test_pok_write_gate_phase2_unit.py`
- `tests/unit/tools/test_pok_census_route_unit.py`
- `tests/unit/tools/test_pok_tools_unit.py`
- `tests/unit/services/test_pok_family_cap_setting_unit.py` (NEW)
- `tests/unit/tools/test_pok_heuristic_fallback_contract_pin_unit.py` (NEW)

**M2 `pok-store-tooling-gate`** (branch `0a340cefc`, merge `77137aef6`)
- `daemon/services/pok_gate.py`
- `tests/unit/services/test_pok_gate_unit.py`
- `tests/unit/tools/test_pok_gate_tool_unit.py`
- `tests/unit/services/test_pok_gate_classifier_matrix_unit.py` (NEW)

**M5 `pok-store-tooling-reslug`** (branch `30fe16b54`, merge `4aff50b96`) — front-door adjustments 1 + 2
- `daemon/services/pok_service.py`
- `daemon/repositories/pok/repository.py`
- `daemon/tools/pok.py`
- `daemon/tools/_tool_registry.py`
- `daemon/config.py`
- `daemon/services/settings_service.py`
- `tests/test_settings_resolution.py`
- `tests/unit/services/test_pok_family_cap_setting_unit.py`
- `tests/unit/services/test_pok_family_strict_unit.py`
- `tests/unit/tools/test_pok_tools_unit.py`
- `tests/unit/tools/test_pok_census_route_unit.py`
- `tests/unit/services/test_pok_reslug_unit.py` (NEW)
- `tests/unit/tools/test_pok_reslug_tool_unit.py` (NEW)

**M3 `pok-store-tooling-measure`** (branch `0d34adfb2`, merge `30a23f9c7`)
- `scripts/pok/pok_gate_rolling_state_replay.py` (NEW)
- `.agents/shared/planning/sonic-team/pok-store-tooling/evidence/` (NEW, 11 files): `MEASUREMENT.md`, `per-refusal-table-before.md`, `sample.tsv`, `verdicts-before.tsv`, `verdicts-before-r2.tsv`, `verdicts-refusal-recheck.tsv`, `refusals-before-r2.txt`, `refusals-refusal-recheck.txt`, `summary-before.json`, `summary-before-r2.json`, `summary-refusal-recheck.json`

**M4 `pok-store-tooling-release`** (branch `ebdd16331`, ff tip)
- `pyproject.toml`, `daemon/__init__.py`, `uv.lock`, `tests/test_api.py`, `CHANGELOG.md`
- `tests/unit/tools/test_pok_gate_tool_unit.py` (one-line stale count pin 272 → 282)

**Integration layer (sonic-developer)**
- `.agents/shared/planning/sonic-team/pok-store-tooling/HANDOFF.md` (this file)
- merge commits (listed above); no source edits by the developer.

## What changed

**FIX 1 + front-door ADJ 1 — the POK family admission cap is a managed setting (default 6).**
`POK_FAMILY_MAX` (module fallback) 3 → 4 → **6**; the effective value is the boot-applied managed setting **`limits.pok_family_max`**, resolved by the generic 4-tier ladder and read ONCE at construction:
- key `limits.pok_family_max` · config_path `limits.pok_family_max` · env `LIMITS_POK_FAMILY_MAX` · value_type `int` · **default 6** · `ge=1` · `requires_restart=True` · `sensitive=False` · precedence **DB override > env LIMITS_POK_FAMILY_MAX > config.yaml literal > default**.
- Lockstep trio (pinned by `tests/test_settings_resolution.py`): `ManagedKeySpec.default 6 == LimitsConfig.pok_family_max Field(default=6, ge=1) == pok_service.POK_FAMILY_MAX 6`.
- `POKService(engine, active_cap=None, family_max=None)`: the same validate-before-coerce guard as active_cap (bool/non-int/`<1` → `ValueError` naming `limits.pok_family_max`); `None` falls back to the module constant read at CONSTRUCTION time.
- Threading (guarded `config → limits → field` getattr chain, module-constant fallback inside the factory body): `create_pok_tools` (both construction sites) + `pok_ari_seam` + `pok_context`; never a live re-read.
- Step-8 admission uses `self._family_max` everywhere (comparison, `archive_needed`, `over_by`, head/cure prose): a 5th and 6th member are admitted, the **7th refuses** `pok_family_full` naming the family, its TRUE active members, and the ENFORCED bound; the refusal builder is now shared by the write path and the reslug path.
- Registry census pins re-baselined 43 → 44 (`tests/test_settings_resolution.py`, `tests/unit/services/test_system_locked_settings_unit.py`); key-set pin updated.

**FIX 2 — write-gate judge DURABILITY BAR (tightened, measured) + the refusal CURE.**
- `daemon/services/pok_gate.py`: new `DURABILITY_BAR_CLAUSE` in the SYSTEM prompt (TEST 1 applied to the candidate body BEFORE any ACCEPT: a body whose truth depends on today's version/date/count/directory-listing/current-state and whose lesson would not survive those specifics → REJECT family `durability`, confidence ≥ 0.7; ASK only for genuine uncertainty); strengthened durability REJECTION EXAMPLE with concrete snapshot shapes + the cure; `FAMILY_TEMPLATES["durability"]["home_detail"]` extended. `R_PROV_CLAUSE` stays **verbatim** (a date/SHA that is EVIDENCE FOR an operational claim is not rolling and beats a rolling rejection). Parser, ≤2/3 ASK downgrade, cache, timeout, vocabularies untouched; **semantic enforcement switch stays OFF (shadow)** — nothing is enforced live.
- `daemon/tools/pok.py`: the `episode` content-class destination/instruction now name BOTH routed homes per guideline §4 — release/staging inventory & "current version" claims → the release machinery (release dirs, tags, releases/state.json); episode/lane state → the board or the shared KV — so the end-to-end refusal envelope (`route_for_family("durability")` → `route=board_or_kv`) carries the cure. Route key/categories unchanged (bypass + grant reachability depend).
- `build_heuristic_fallback_verdict` keeps failing OPEN on judge unavailability exactly as before — contract pinned in `tests/unit/tools/test_pok_heuristic_fallback_contract_pin_unit.py` (fallback code untouched).

**FIX 3 — `pok_gate_answer` classifier (leading verb + first-token-only).**
- `classify_answer` no longer matches decline tokens anywhere: normalise → tokens `[a-z0-9]+` → skip ONE optional leading `i` → the next token as a leading VERB decides (16 confirm verb forms / 23 decline verb forms) and everything AFTER it is ignored; verbless forms are FIRST-TOKEN-ONLY (`yes/y/ok/okay/approve/approved` → confirm; `no/n` → decline); anything else → `None` → `pok_gate_answer_unrecognized` (never defaults to accept). Owner scoping / expiry / second-answer-audit unchanged.
- Accepted vocabulary is listed in the `pok_gate_answer` tool help text (`daemon/tools/pok.py`).
- Classifier matrix (input → class; committed in `tests/unit/services/test_pok_gate_classifier_matrix_unit.py`, end-to-end in `tests/unit/tools/test_pok_gate_tool_unit.py`):

| input (normalised) | class |
|---|---|
| `confirm the merge — … drops the false 'no autonomous resolver' clause …` (real 2026-12-19 shape 1) | CONFIRM |
| `confirm the merge — … git clone --no-local remedy …` (real 2026-12-19 shape 2) | CONFIRM |
| `confirm` / `confirmed` / `i confirm the merge` / `approve …` / `accept …` / `agree …` / `proceed …` / `merge …` (any of the 16 leading confirm verbs, optional leading `i`) | CONFIRM |
| `decline` / `declined` / `i decline this merge` / `reject …` / `cancel …` / `abort …` / `stop …` / `refuse …` / `disagree …` (any of the 23 leading decline verbs) | DECLINE |
| `decline — the active row already carries this fact …` / `no — decline this merge …` | DECLINE |
| `yes` / `y` / `ok` / `okay` / `approve` / `approved` as the FIRST token (`yes, confirmed`, `yes — confirm …`) | CONFIRM |
| `no` / `n` as the FIRST token (`no, declined`) | DECLINE |
| `hmm, maybe later` / `maybe later` / `do not confirm` / `wrong, decline` / empty / None | `None` → `pok_gate_answer_unrecognized` (or `pok_gate_answer_required` when blank) |

**Front-door ADJ 2 — NEW curator-only `pok_reslug(old_slug, new_slug, reason)` (leader / project-manager only).**
- Tool `pok_reslug(old_slug, new_slug, reason, project_id=None)` (category `pok`, `_scope(tool_name="pok_reslug")`, in-body `is_curator` gate, `POKError` → `_err(code, message, **details)`), appended LAST in `create_pok_tools` (index 5; `tools[0..4]` unchanged) and registered in `KNOWN_TOOL_NAMES` (`daemon/tools/_tool_registry.py`; base was already 281 — the stale 272 count pin was refreshed to 282 in M4).
- Service `POKService.reslug(project_id, old_slug, new_slug, reason, agent_id, project_name=None)`; validator order: default-project → curator (`pok_curator_required`) → non-blank reason (`pok_reason_required`) → new_slug grammar `[a-z0-9-]+` (`pok_slug_invalid`) / `≤ 44` (`pok_slug_oversize`) → `new == old` (`pok_reslug_noop`) → resolve old slug `scope="owner"` (None → typed old-slug pointer below, else `pok_not_found`) → non-ACTIVE (`pok_reslug_not_active`, names archived/superseded) → collision on ANY row carrying new_slug (`pok_slug_collision`, details `colliding_slug/status/id`) → family bound when the target family differs (`pok_family_full` naming bound+members; same-family rename is count-neutral).
- `POKRepository.reslug(entry_id, new_slug, *, ledger_row=None)` — ONE transaction, `_read_for_update` lock, rewrites `slug` + `updated_at` ONLY; `id`, `body`, `content_sha256`, `status`, `superseded_by_id`, counters untouched; unique violation on `uq_pok_active_slug` → `pok_slug_collision`.
- **Documented deviation (lineage-wide move):** the WHOLE supersede lineage sharing the old slug is renamed with the head, because `lineage()` resolves by slug equality — a head-only rename would leave ancestors under the old slug (old slug would still resolve in owner scope) and orphan the chain; statuses are preserved so owner precedence is unchanged.
- **Old-slug resolution design (implemented):** after the rename the row resolves by the NEW slug only (`resolve_slug_row` active AND owner scope on the old slug → `None`); the old slug is FREE for reuse only after the row left it (a later `pok_upsert` on the old slug is a fresh row); a curator lookup (`pok_curate` / `pok_reslug`) on a slug with no row consults the latest RESLUG ledger note (`target_slug`, reason prefix `RESLUG `) and raises the TYPED POINTER **`pok_slug_renamed`** (`old_slug`, `new_slug`; chains followed ≤10 hops); bare `pok_not_found` remains the fallback; the pointer read degrades to "no note" on store error.
- **Append-only audit note:** `POKWriteGateLedger` row — phase `EXECUTION`, `gate_id=None` (no schema change / no migration; the phase CHECK vocabulary is closed and has no RESLUG member), `entry_id=row.id`, `candidate_slug=new_slug`, `target_slug=old_slug`, `reason="RESLUG old=<old> -> new=<new> :: <reason>"[:200]`, `judge_explanation=<full reason>`, `executed=True`, `executed_by=agent_id`, `agent_id`, `executed_body_sha256=content_hash(body)` — committed in the SAME transaction as the rename.
- **FIX 2 measurement evidence (committed):** harness `scripts/pok/pok_gate_rolling_state_replay.py` (read-only, SELECT-only guard, `judge_pok_write` called directly, mode=llm, shadow=True, cache=None, tightening=None, alias `quick`, 8-way threads, 0/246 UNAVAILABLE; NO store writes, NO ledger append, NO daemon boot; credentials read in-process only from `/home/nea/agents-ensemble/.env`, every emitted field `redact_credential_shapes`-scrubbed).
  - Sample: **120** ACTIVE rows of project `83da04de-a410-4fb5-9e92-251a99d28a52` (agents-ensemble; 2005 active at capture), rule `SELECT … WHERE project_id=:p AND status='active' ORDER BY created_at DESC LIMIT 120`; created_at span 2026-12-17T04:22Z → 2026-12-19T13:18Z; 82 families; reason coverage 120/120 (from the write-gate ledger); digest = 2005 active rows mirrored from `active_rows_for_digest`, self excluded.
  - **Pass 1 (tightened-but-untuned): 90 ACCEPT / 25 MERGE / 1 ASK / 4 REJECT → 3 TRUE / 1 FALSE = 0.83 %.** Pass 2 (repeat, same 120 rows): 91 / 27 / 0 / 2 → 2 TRUE / 0 FALSE = **0.00 %**. Diagnostic recheck (6 rows, not part of the rate): 2 TRUE / 0 FALSE. **Bar ≤2 % cleared in both passes; NO TUNING APPLIED — `daemon/services/pok_gate.py` diff-free in M3.**
  - Per-refusal verdict table (full text in `evidence/per-refusal-table-before.md`): `staged-dirs-v0309-inventory` (durability, 0.88) **FALSE** — a durable convention whose body instructs "never store a dated inventory" (also redundant with `pok-scope-01-rolling-state-out`, MERGE in pass 2); `envscrub-01-exit-code-contract` (0.74/0.80/0.78) **TRUE** (unlanded-branch state IS the claim); `env-scrub-01-census-rc2-verbosity-blindspot` (0.86) **TRUE (borderline)**; `tmpclean-02-janitor-import-defect` (0.76) **TRUE (borderline)** (defect narrative + file fingerprint); `executor-family-01-size-and-pin-advance` (0.72/0.75) **TRUE (mixed row: version-pinned count leads)**.
  - Honesty notes: two passes disagree on 21/120 rows (17.5 %, 16 ACCEPT↔MERGE); 5 distinct rows (4.2 %) refused at least once; conservative worst case (all 4 pass-1 refusals ruled FALSE) = 3.33 % — sensitivity recorded in the evidence, classification is the load-bearing evidence. Recall (missed rolling rows) NOT measured.

**Release:** version bump 0.32.96 → 0.32.97 (`pyproject.toml`, `daemon/__init__.py`, `uv.lock` one line, `tests/test_api.py`), CHANGELOG `## [v0.32.97] — 2026-12-19`; stage-only, NO promote.

## What is UNTESTED

- **No daemon boot / no livez/readyz leg; no daemon-graph exercise of `pok_reslug`** — the tool is tested in-process (create_pok_tools + invoke) only; the staged v0.32.97 binary is NOT booted by this lane (ceremony/boot is the promote lane's).
- **No live PostgreSQL run** of `POKRepository.reslug` — the FOR UPDATE path renders only on PostgreSQL; all reslug tests are in-memory SQLite (the unique-violation classifier is unit-tested, not exercised against a real PG `uq_pok_active_slug` race).
- **No live-store row was renamed** — the live `project_operating_knowledge` was read-only (one SELECT sample + ledger reads by the harness); no reslug/curate/upsert was executed against the live DB.
- **The durability-bar measurement is two passes on 120 rows, one selection rule** (newest 120 active rows of the main project; not stratified by family/author) — single-pass resolution ±1 row; judge non-determinism 17.5 %; **recall (false ACCEPTs of rolling rows) is NOT measured**; enforce-mode / ASK round-trip not exercised (replay is `shadow=True`); latency not measured (8-way parallel).
- **The one FALSE refusal persists** (`staged-dirs-v0309-inventory`) — no tuning applied since the bar was met; the "instruction naming snapshot vocabulary" class is a candidate for a future tuning wave (re-measure with `--sample-from evidence/sample.tsv`, ≥3 passes recommended).
- **No whole-repo test sweep** — the scoped POK corpus + settings + health check ran on the tagged tip: **930 passed, 0 failed** (before the origin/latest merge, 1037 passed / 1 stale pin; the pin was refreshed in M4 and the union re-run). The origin/latest-merged tree was run for the POK corpus + the two sidecar-notify-touched test files (1037 passed at that time with the 1 stale pin).
- **`uv.lock` hand-edited** (one version line, no `uv sync`) per precedent.
- **Pre-existing reds outside scope (reproduced at base, NOT fixed):** `tests/unit/test_pok_grant_pins.py` — 3 legs (category-artifact count 69 vs 66, VOCABULARY_VERSION 13 vs 11, ari allow-tail drift); the `KNOWN_TOOL_NAMES` count pin (272) was stale at base (281) and is now refreshed to 282 in M4.
- **Stage provenance / manifest / tag refs** — recorded in the final report to sonic-leader, not here (this handoff is committed before the push; the stage ran at the tag).

## Known risks

- **LLM judge instability dominates the measurement**: 21/120 per-row verdict disagreement between identical passes (16 ACCEPT↔MERGE flips); 5 rows (4.2 %) refused at least once; conservative worst-case reading pushes pass 1 to 3.33 % (>2 %) if all four refusals were ruled FALSE (sensitivity documented in `evidence/per-refusal-table-before.md`). The semantic switch stays OFF (shadow) — the tightened bar refuses nothing live until the Emperor's ceremony.
- **`pok_reslug` lineage-wide rename**: archived/superseded ancestors of the old slug also move to the new slug (documented deviation — head-only rename would leave old-slug rows and orphan the chain). The old slug's history is then only reachable through the RESLUG ledger note; `pok_query` free-text search is unaffected. `reslug` does NOT re-mint embeddings (embedding text includes the slug; a stale vector until the next mint — read path reports bm25-only lag). The old-slug pointer scans the project's ledger EXECUTION rows on a not-found lookup (bounded, read-only, never-raise).
- **Family default 6**: families at 6 are exactly AT the bound (the 7th member refuses; the front-door re-home analysis measured ram-guard at 6, four groups at 5, three at 4 — none over 6 at ruling time). The default lives in three lockstep places (spec / LimitsConfig / POK_FAMILY_MAX) — future changes must move all three (pinned).
- **Pre-existing `FAMILY_TEMPLATES["durability"]` wording wart**: the template ends with the Emperor trace phrase "the information not belong to POK, please use rag tool if it exist for you" (test-pinned `EMPEROR_TRACE_PHRASE`); what an agent sees on a REJECT. Not changed at the front door's/measure module's recommendation — flagged for the owner.
- **`pok_gate_answer` contract note**: "merge …" as a leading verb confirms (a frozen-vocabulary choice; "merge later" classifies CONFIRM); an answer starting with `i` + non-verb stays `None` (conservative).
- **Stale tool-count pins** recur (KNOWN_TOOL_NAMES) — refreshed to 282; the `test_the_registry_has_no_drift` sibling is green (source-discovered set == KNOWN_TOOL_NAMES).
- **origin/latest moved mid-lane** (e1fc41ff5 → 912fb4c5c) and was merged cleanly (`32428fd9b`); a concurrent lane could burn a future slot — v0.32.97 was derived live and pushed; never re-cut.

## How to verify

On a materialized tag (`git -C /home/nea/ensemble-src worktree add --detach /tmp/wt-v03297 v0.32.97`) or the live stage worktree `/home/nea/ensemble-src-wt-stage-v0.32.97` (the task worktree is closed by the Close Gate):

```
cd /home/nea/ensemble-src-wt-stage-v0.32.97
PYTHONPATH=$PWD /home/nea/ensemble-src/.venv/bin/python -c "import daemon; print(daemon.__file__, daemon.__version__)"   # this tree, 0.32.97
env -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_HOST -u POSTGRES_PORT ENSEMBLE_SELF_ENV=dev PYTHONPATH=$PWD \
  /home/nea/ensemble-src/.venv/bin/python -m pytest -p no:randomly -q \
  tests/unit/services/test_pok_*.py tests/unit/tools/test_pok_*.py tests/unit/repositories/test_pok_*.py \
  tests/test_settings_resolution.py tests/unit/services/test_system_locked_settings_unit.py tests/test_api.py::test_health_check
  -> 930 passed (observed on ebdd16331)
git ls-remote --tags origin 'refs/tags/v0.32.97*'   # BOTH annotated object + ^{} peeled (use the * pattern)
  -> be6b91f5fec3b7c1bc0a5f0656a8fa4c53113ae6 refs/tags/v0.32.97 ; ebdd16331… refs/tags/v0.32.97^{}
ls /home/nea/agents-ensemble/releases/v0.32.97/manifest.json   # version/binary_version == 0.32.97
```

- **Managed key**: `Config().limits.pok_family_max == 6`; `ManagedKeySpec` for `limits.pok_family_max` default 6, ge 1, requires_restart True, sensitive False, env `LIMITS_POK_FAMILY_MAX`; `POK_FAMILY_MAX == 6`; a family seeded with 6 members refuses the 7th with `pok_family_full` naming the family, the six members and the bound 6; the 5th and 6th members are admitted.
- **Classifier**: `classify_answer("Confirm the merge — … 'No autonomous resolver' …") == "confirm"`; `classify_answer("… --no-local …")` (leading Confirm) == `"confirm"`; `classify_answer("Decline — …") == "decline"`; `classify_answer("yes") == "confirm"`; `classify_answer("hmm, maybe later") is None`.
- **Reslug**: `pytest tests/unit/services/test_pok_reslug_unit.py tests/unit/tools/test_pok_reslug_tool_unit.py` (rename happy path preserves id/body/lineage, old slug unresolvable, typed `pok_slug_renamed` pointer, collision/non-curator/grammar/non-active/family-bound refusals, audit note `RESLUG old=… -> new=…`).
- **Durability bar + evidence**: `scripts/pok/pok_gate_rolling_state_replay.py --tag check --sample-from .agents/shared/planning/sonic-team/pok-store-tooling/evidence/sample.tsv --out-dir /tmp/recheck` (read-only; needs the live .env and proxy); numbers in `evidence/MEASUREMENT.md` (0.83 % / 0.00 % ≤ 2 %) and per-refusal table in `evidence/per-refusal-table-before.md`.
- **Route cure**: `python -c "from daemon.tools.pok import route_for_family; print(route_for_family('durability'))"` → destination names the release machinery (release dirs, tags, releases/state.json) AND the board/shared KV; `content_class == "episode"`, `route == "board_or_kv"`.
- **Version**: `grep -n '^version' pyproject.toml` → `0.32.97`; `grep -n '__version__' daemon/__init__.py` → `0.32.97`; `grep -n '0.32.97' tests/test_api.py` → present.

## Bash-raises used

none — every bash call ran under the default 600 s cap; the FE build (`scripts/upgrade/_build_frontend.sh`) and `stage.sh live` ran as background `proc` under the same cap.

## Complexity self-assessment

**medium** — unchanged by the folded front-door adjustments: 5 modules across ~15 source/test files (family-cap managed key lockstep + threading; classifier rewrite; judge prompt tightening; curator-only reslug service+repository+tool+audit; read-only measurement harness + evidence; version cut), no schema/migration, no new subsystem; the long pole was the LLM measurement (bounded by the ≤2 % bar, cleared first-pass — no tuning loop). One shared-file bounce (`test_pok_gate_tool_unit.py::family_full` after the default moved) settled in one coder turn; zero merge conflicts; no handover raised; no override applies.
