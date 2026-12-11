# Runtime-knob analysis — event-loop peg (kingdom gate G1)

**Question this document answers:** *is there a RUNTIME KNOB that reduces the
daemon's event-loop peg cost NOW, without a release?*

**Base:** `dbd16a9bd9b0e339a2c04964b13ab39f5d57c5f7` (worktree
`/home/nea/ensemble-src-wt-kg1-knobs`, branch `sonic/kg1-knobs`).
**Method:** read-only source analysis. No source edit, no config/setting
change, no DB write, no daemon restart, no live-tree contact, no network.

---

## 0. Short answer

**A knob exists today — but not the knob most people expect, and none of the
existing knobs is MANAGED (settings-registry) or semantics-neutral.**

Three families exist, in decreasing order of "can I do this right now":

1. **LIVE, no restart, no release:** the per-project DB opt-in
   `blueprint_active` (project metadata) — turning it OFF skips the entire
   blueprint-match path for that project. **It changes SEMANTICS** (that
   project gets no blueprint context at all, core included) and it covers
   only the once-per-instance injection path, **not** the `blueprint_search`
   tool path.
2. **ENV/YAML, restart required, no release:** `blueprint.max_results: 1`
   (zeroes the area-scoring work), unsetting `BLUEPRINT_EMBEDDING_MODEL`
   (removes the matcher entirely), `COMPACTION_ENABLED=false` /
   `COMPACTION_PROACTIVE_ENABLED=false` (the pre-call estimator never runs).
   All three change SEMANTICS.
3. **Per-agent `meta.json` opt-out** (`blueprint_inactive: true`) — needs a
   **daemon restart** (the agent registry is discovered once and cached).

**What does NOT exist:** (a) any MANAGED key for blueprint matching, skill
search, or the compaction estimate — `daemon/services/settings_service.py::MANAGED_KEYS`
carries 27 entries and not one of them is in those three families; (b) any
knob that lowers the peg cost **without changing what the daemon computes**.

**The trap:** `BLUEPRINT_MATCH_THRESHOLD`, `BLUEPRINT_BM25_WEIGHT` and
`BLUEPRINT_VECTOR_WEIGHT` look like cost knobs and are **not**. The scoring
of every candidate happens BEFORE the threshold cut, and the cosine loop runs
regardless of the vector weight. Verified in §3.

---

## 1. Anchor verification (every anchor re-checked at this base)

| # | Anchor (from the brief) | Verdict | Evidence (file identity) |
|---|---|---|---|
| 1 | `daemon/services/context_messages.py` reads the project opt-in LIVE, per message, from project metadata under `BLUEPRINT_ACTIVE_METADATA_KEY` ("blueprint_active"); absent/false ⇒ the whole blueprint-match path is skipped | **VERIFIED, with one correction** | `daemon/services/context_messages.py::assemble_context_messages` reads `BLUEPRINT_ACTIVE_METADATA_KEY` via `asyncio.to_thread(project_repo_for_meta.get_metadata, project_id, BLUEPRINT_ACTIVE_METADATA_KEY)` and only enters the matcher branch when `project_blueprint_active and not blueprint_inactive`. The key constant lives in `daemon/constants.py` (`BLUEPRINT_ACTIVE_METADATA_KEY = "blueprint_active"`). **CORRECTION:** the read is *fresh from the DB on every context assembly that reaches the block*, but the block itself sits inside the `if not project_already_injected:` gate — so it is **once per INSTANCE** (first user turn), not once per message. The read is uncached: `daemon/repositories/project/repository.py::SQLModelProjectRepository.get_metadata` opens its own `Session` per call. |
| 2 | `daemon/manager.py` constructs the `BlueprintMatcher` ONLY when the blueprint embedding service exists; the log line names `BLUEPRINT_EMBEDDING_MODEL`; `BlueprintConfig` carries `env_prefix "BLUEPRINT_"` | **VERIFIED** | `daemon/manager.py` (constructor): `if self._blueprint_embedding_service is not None: self._blueprint_matcher = BlueprintMatcher(repository=self._blueprint_repo, embedding_service=self._blueprint_embedding_service, config=self.config.blueprint)` else `self._blueprint_matcher = None` + the log line `"BlueprintMatcher not initialized — BLUEPRINT_EMBEDDING_MODEL not set"`. The service itself is gated on `getattr(self.config.blueprint, "embedding_model", None) is not None`. `daemon/config.py::BlueprintConfig` → `model_config = SettingsConfigDict(env_prefix="BLUEPRINT_")`. |
| 3 | `daemon/services/blueprint_matcher.py::BlueprintMatcher._match_area` scores EVERY candidate (BM25 + cosine over every trigger) and applies the threshold AFTER scoring; the cosine loop runs regardless of the vector weight | **VERIFIED** | `daemon/services/blueprint_matcher.py::BlueprintMatcher._match_area`: the BM25 loop scores every candidate; the query embedding is fetched unconditionally (`query_emb = await self._embedding_service.embed_text(query)`); the per-candidate cosine loop is gated only on `if query_emb is not None:` — **never on `beta`**; the threshold cut (`if final < threshold: continue`) happens after every candidate is scored and sorted. `daemon/services/skill_embedding_service.py::SkillEmbeddingService.cosine_similarity` recomputes BOTH norms (`norm_a`, `norm_b`) on every call — no norm cache — so the cost is O(candidates × triggers × dims) in pure Python. |
| 4 | `daemon/services/settings_service.py` has NO key for blueprint matching, skill search or the compaction estimate | **VERIFIED** | `daemon/services/settings_service.py::MANAGED_KEYS` carries **27** entries: 20 `limits.*`, three `decision_*`, three `pok_gate.*`, and `wedge_notice_emission_enabled`. No `blueprint.*`, no `skill_search.*`, no `compaction.*`. |
| 5 | `daemon/graph.py::_maybe_precall_compact_95` returns early (no estimate) when `compactor` is None / `proactive_enabled` is false; `CompactionConfig` carries `env_prefix "COMPACTION_"` | **VERIFIED** | `daemon/graph.py::_maybe_precall_compact_95`: `if compactor is None or graph_ref is None or graph_ref[0] is None: return _PRECALL_NOOP` and `if not getattr(compactor.config, "proactive_enabled", True): return _PRECALL_NOOP`. `daemon/config.py::CompactionConfig` → `model_config = SettingsConfigDict(env_prefix="COMPACTION_")`. The O(total-content) encode is `estimate_messages_tokens(full_messages)`, executed inline on the event loop, guarded by the O(1) pre-filter `daemon/compaction.py::ContextCompactor.precall_estimate_needs_refresh`. |
| 6 | The blueprint matcher uses its OWN embedding service; the `SKILL_EVOLUTION_*` family is a different service — VERIFY whether any skill-evolution knob affects the blueprint path | **VERIFIED — no skill-evolution knob touches the blueprint path** | `daemon/manager.py` builds a separate `SkillEmbeddingService` for each family: the skill one with `config=self.config.skill_evolution` and the blueprint one with `config=self.config.blueprint` ("`BlueprintConfig`, NOT skill_evolution"). `daemon/config.py::EmbeddingConfig._shared_embedding_fallback` only injects the shared `EMBEDDING_MODEL` / `EMBEDDING_BASE_URL` / `EMBEDDING_API_KEY` env vars — a subclass with a non-`None` default (that is `SkillEvolutionConfig.embedding_model = "text-embedding-3-small"`) is EXCLUDED from the shared fallback, so `SKILL_EVOLUTION_EMBEDDING_MODEL` can never reach `BlueprintConfig`. **The one shared surface is the bare `EMBEDDING_*` env family, and only when `BLUEPRINT_EMBEDDING_*` is unset.** |

---

## 2. What the peg actually costs (and where)

The planning layer's measured record (shared-context experience file
`kingdom-gate-g1-event-loop-peg-measured-2026-12-11-base-dbd1_20261211_222702_experience.md`,
base `dbd16a9bd`) attributes the per-match corpus cost to
`daemon/services/blueprint_matcher.py::BlueprintMatcher._match_area` —
re-tokenizing every blueprint's full content and recomputing both vector norms
in `daemon/services/skill_embedding_service.py::SkillEmbeddingService.cosine_similarity`
for every (candidate × trigger) pair — and notes that the DB load itself is
already off-loop via `asyncio.to_thread`.

**This analysis did not re-measure anything** (§6). What is verified here is the
SHAPE of the work and which knobs move it:

* `daemon/services/blueprint_matcher.py::BlueprintMatcher.match` offloads the
  two repository calls (`get_core`, `search_candidates`) with
  `asyncio.to_thread`, but calls `self._match_area(...)` **inline** ⇒ the
  tokenization + cosine burn runs **on the event loop**.
* Two entry points reach the matcher:
  `daemon/services/context_messages.py::assemble_context_messages` (once per
  instance, first turn) and `daemon/tools/blueprint.py::blueprint_search`
  (on demand, per tool call — **this path does NOT consult the project
  opt-in**).
* The compaction estimator
  `daemon/graph.py::_maybe_precall_compact_95` runs `estimate_messages_tokens`
  inline on the event loop, but only when
  `daemon/compaction.py::ContextCompactor.precall_estimate_needs_refresh`
  says so (first call for the instance, payload message count grew, or the
  cached estimate already sits in the ≥80 % at-risk band).

---

## 3. The knob table

Legend — **MANAGED** = DB-backed managed key in
`daemon/services/settings_service.py::MANAGED_KEYS`; **ENV** = env var / YAML
read at boot by a pydantic `BaseSettings` (restart-to-flip); **LIVE** = read
fresh at use time (no restart). "Semantics" = does the change alter what the
daemon computes or injects, as opposed to only how much CPU it burns.

| Key | Default | Where it is read (file identity) | Class | Reduces cost? | Semantics | Restart? |
|---|---|---|---|---|---|---|
| `blueprint_active` (project metadata, key `"blueprint_active"`) | absent ⇒ **inactive**; boot backfill sets it TRUE for projects that already have ≥1 active blueprint | `daemon/services/context_messages.py::assemble_context_messages` → `daemon/repositories/project/repository.py::SQLModelProjectRepository.get_metadata` | **LIVE (DB)** | **YES — total**: `project_blueprint_active=False` ⇒ the matcher is never called, so the whole corpus cost vanishes | **CHANGES** — the project receives no blueprint block at all (core included) | **No** — write the row (`PUT /api/projects/{project_id}/metadata/blueprint_active`, body `{"value": false}`, route `daemon/routers/projects.py::set_project_metadata`) |
| `BLUEPRINT_EMBEDDING_MODEL` (fallback: bare `EMBEDDING_MODEL`) | `None` ⇒ no blueprint embedding service | `daemon/manager.py` (constructor) → `daemon/config.py::BlueprintConfig` (inherits `daemon/config.py::EmbeddingConfig`) | **ENV** | **YES — total**: unset ⇒ `self._blueprint_embedding_service is None` ⇒ `self._blueprint_matcher is None` ⇒ both entry points skip the matcher | **CHANGES** — blueprint injection AND `blueprint_search` are dead ("Blueprint search is not available"); trigger embedding minting stops | **Yes** — the env var DOES bind here: the shipped `config.yaml` sets `blueprint.embedding_model: null` and `daemon/config.py::load_config` drops the `null`-valued YAML keys, so there is no YAML literal to shadow the env var |
| `BLUEPRINT_MAX_RESULTS` / YAML `blueprint.max_results` | **5** (`daemon/config.py::BlueprintConfig.max_results`) | `daemon/services/blueprint_matcher.py::BlueprintMatcher.match` → `_match_area` gate `if max_area > 0 and query and query.strip():` | **ENV/YAML** | **YES — but conditionally** (see §4) | **CHANGES** — with a core blueprint present, `max_results=1` leaves **core only**; every AREA blueprint is dropped from agent context | **Yes** |
| `BLUEPRINT_MATCH_THRESHOLD` / YAML `blueprint.match_threshold` | **0.30** | `daemon/services/blueprint_matcher.py::BlueprintMatcher._match_area` (the cut, AFTER scoring) | **ENV/YAML** | **NO** — scoring of every candidate happens before the cut | **CHANGES** (which blueprints are injected) | Yes |
| `BLUEPRINT_BM25_WEIGHT` / YAML `blueprint.bm25_weight` | **0.4** | same fusion expression `final = alpha * bm25_norm + beta * vec_score` | **ENV/YAML** | **NO** — the BM25 pass runs over every candidate regardless | **CHANGES** (ranking) | Yes |
| `BLUEPRINT_VECTOR_WEIGHT` / YAML `blueprint.vector_weight` | **0.6** | same fusion expression; the cosine loop is gated on `query_emb is not None`, **never on `beta`** | **ENV/YAML** | **NO** — `embed_text` is called and the cosine loop runs even at `vector_weight=0` | **CHANGES** (ranking) | Yes |
| `blueprint_inactive` (per-agent `agents/<id>/meta.json`) | `false` (opt-OUT) | `daemon/services/context_messages.py::assemble_context_messages` reads `getattr(agent_meta, "blueprint_inactive", False)`; the flag is carried by `daemon/registry.py::AgentMetadata.blueprint_inactive` | **ENV/file (boot-cached)** | **YES — total for that agent** | **CHANGES** — that agent gets no blueprint block | **Yes** — `daemon/registry.py::AgentRegistry.discover` runs ONCE (via `daemon/registry.py::get_registry`); `daemon/registry.py::AgentRegistry.get_resolved` reads the in-memory map, never the file |
| `COMPACTION_ENABLED` / YAML `compaction.enabled` | **True** (`daemon/config.py::CompactionConfig.enabled`) | `daemon/manager.py` (constructor): `if self.config.compaction.enabled: self._compactor = ContextCompactor(...)` else `self._compactor = None` ⇒ `daemon/graph.py::_maybe_precall_compact_95` returns `_PRECALL_NOOP` at its first guard | **ENV/YAML** | **YES — total** for the pre-call estimator (the estimator never runs) | **CHANGES — and this is the dangerous one**: ALL compaction is off (reactive pre-call AND the proactive pre-dispatch gate), so context grows until the provider rejects it | **Yes** — and note the shipped `config.yaml` sets `compaction.enabled: true`, which as an init kwarg **shadows** the env var: the YAML literal is the effective lever |
| `ENSEMBLE_PROACTIVE_COMPACTION` (primary) / `COMPACTION_PROACTIVE_ENABLED` (legacy alias) / YAML `compaction.proactive_enabled` | **True** (`daemon/config.py::CompactionConfig.proactive_enabled`) | resolved ONCE at boot by `daemon/config.py::_resolve_proactive_enabled` (precedence: `ENSEMBLE_PROACTIVE_COMPACTION` > `COMPACTION_PROACTIVE_ENABLED` > YAML > default `True`) and consumed in `daemon/graph.py::_maybe_precall_compact_95` (`if not getattr(compactor.config, "proactive_enabled", True): return _PRECALL_NOOP`) and in the pre-dispatch gate in `daemon/services/instance_messaging.py` | **ENV/YAML** | **YES — total** for the pre-call estimator | **CHANGES** — per `daemon/config.py::CompactionConfig` this single flag governs BOTH auto triggers (the pre-dispatch proactive gate AND the 95 % pre-call reactive hook) ⇒ reactive pre-call compaction stops, exactly as the brief anticipated | **Yes** — and the shipped `config.yaml` has **no** `proactive_enabled` key, so the env var binds (unlike `compaction.enabled`) |
| `skill_injection` / `skill_search_interval` (per-agent `meta.json`) | `false` / `1` | `daemon/services/context_messages.py::assemble_context_messages` (the `project_already_injected` branch) | **file (boot-cached)** | **YES** for the per-turn skill-search cost | **CHANGES** (agents lose skill injection) | **Yes** (registry cache) |
| *(no key)* MANAGED knob for any of the above | — | `daemon/services/settings_service.py::MANAGED_KEYS` — 27 entries, none in these families | — | — | — | — |

---

## 4. The three traps a reviewer must not fall into

**(a) Threshold / weight knobs do NOT buy CPU.**
`daemon/services/blueprint_matcher.py::BlueprintMatcher._match_area` computes a
fused score for **every** candidate and only then applies
`if final < threshold: continue`. Raising `BLUEPRINT_MATCH_THRESHOLD` removes
results from the OUTPUT, not work from the CPU. Setting
`BLUEPRINT_VECTOR_WEIGHT=0` does not skip the embedding call: the query
embedding is fetched before the loop (`query_emb = await
self._embedding_service.embed_text(query)`) and the per-trigger cosine loop is
gated on `if query_emb is not None:` — never on `beta`. Both knobs are
**semantic** knobs only.

**(b) `BLUEPRINT_MAX_RESULTS` is the ONE cost-bearing blueprint knob — with
two conditions.**
In `daemon/services/blueprint_matcher.py::BlueprintMatcher.match`,
`effective_max = max_results if max_results != 5 else cfg_max`, and the
caller (`daemon/services/context_messages.py::assemble_context_messages` and
`daemon/tools/blueprint.py::blueprint_search`) calls
`matcher.match(project_id=..., query=...)` **without** `max_results` ⇒ the
parameter default `5` applies ⇒ `effective_max = cfg_max` ⇒
`config.max_results` really does govern.
Then `max_area = effective_max - len(matched)`, and the area pass runs only
`if max_area > 0 and query and query.strip():`.
* **Condition 1:** the project must HAVE a core blueprint. `matched` then
  holds 1 element ⇒ `max_area = 1 - 1 = 0` ⇒ `_match_area` is **never
  called** ⇒ no tokenization, no `embed_text`, no cosine. With NO core
  blueprint, `max_area = 1` and the area pass still runs.
* **Condition 2:** `max_results=1` is the value that zeroes the work.
  `max_results=0` does **not**: `cfg_max = int(getattr(self._config,
  "max_results", 5) or 5)` — `0` is falsy, so the `or 5` fallback silently
  restores **5**. Setting 0 is a no-op, not a "turn it off" switch.
* **Cost of the flip:** every AREA blueprint stops being injected into agent
  context. The project CORE blueprint (`core.md`) is still injected — it is
  the reserved slot 1.

**(c) YAML SHADOWS the env var for the blueprint family.**
`daemon/config.py::load_config` passes the YAML `blueprint:` section into
`BlueprintConfig` as **init kwargs** (dropping only the `null`-valued keys).
pydantic-settings gives init kwargs priority over environment variables, and
`config.yaml` documents this at its own `blueprint:` section: *"YAML values
take priority over BLUEPRINT_* env vars. Use null to let env vars decide."*
The shipped `config.yaml` sets `blueprint.max_results: 5`,
`blueprint.match_threshold: 0.30`, `blueprint.bm25_weight: 0.4`,
`blueprint.vector_weight: 0.6` — so **an operator who only exports
`BLUEPRINT_MAX_RESULTS=1` changes nothing at all.** The effective lever is
the YAML literal (or nulling the YAML key first). The compaction family has
the same shape with one asymmetry: the shipped `config.yaml` sets
`compaction.enabled: true` (⇒ `COMPACTION_ENABLED` in the env is shadowed —
the YAML literal is the lever) but has **no** `compaction.proactive_enabled`
key (⇒ `ENSEMBLE_PROACTIVE_COMPACTION` in the env DOES bind, because that
field is resolved explicitly by `daemon/config.py::_resolve_proactive_enabled`
rather than by pydantic-settings). Always check the deployed `config.yaml`,
not the repo copy.

---

## 5. What a MANAGED knob would have to look like

The registry shape is `daemon/services/settings_service.py::ManagedKeySpec`
(`key`, `env_var`, `value_type`, `default`, `ge`/`gt`/`le`,
`allowed_values`, `requires_restart`, `sensitive`, `description`,
`raw_yaml_section`, `config_path`). The ladder is
**DB override > env var > yaml literal > registry default**
(`daemon/services/settings_service.py::resolve`), and
`daemon/services/settings_service.py::apply_db_settings_overrides` applies it
**ONCE at boot** ("restart-required semantics by construction").
The LIVE precedent is `limits.background_admission_bound`
(`daemon/services/settings_service.py::MANAGED_KEYS`): `config_path=None`
(DB/ENV-ONLY, no backing `Config` field) plus a **write-invalidated cache** in
the consuming service (`daemon/services/background_admission.py::resolve_background_bound`
/ `::invalidate`), so the next read observes the new bound **without a
restart**.

**Recommended knob (cost-only, semantics-neutral):**

| Field | Value |
|---|---|
| Key | `blueprint.match_offload_enabled` |
| Registry entry | `daemon/services/settings_service.py::MANAGED_KEYS` → `ManagedKeySpec(key="blueprint.match_offload_enabled", config_path=None, env_var="BLUEPRINT_MATCH_OFFLOAD_ENABLED", value_type="bool", default=False, requires_restart=False, sensitive=False, description="...")` |
| Default | **`False`** — the deploy is inert until an operator arms it (same posture as `limits.background_admission_bound`) |
| Where it would be read | `daemon/services/blueprint_matcher.py::BlueprintMatcher._match_area` — resolve through the shared resolver over a write-invalidated cache (the `daemon/services/background_admission.py` pattern), and when ON, run the scoring body in `asyncio.to_thread` so the tokenize + cosine burn leaves the event loop. The matcher would need the settings service handed to it (the `daemon/manager.py` constructor already has the wiring point). |
| Blast radius | **Cost only, ZERO semantic change** — the same candidates are scored and the same results are returned; only the thread the CPU runs on changes. Failure mode if the offload is broken: an exception inside the thread must degrade to the inline path (the same fail-soft posture the repository calls already use). |

**Alternative knob (semantics-changing, cheaper to land):**
`blueprint.max_candidates_scored` (int, default `0` = unlimited) read in
`daemon/services/blueprint_matcher.py::BlueprintMatcher._match_area` — caps how
many AREA candidates are scored per match. Blast radius: candidates beyond the
cap are NOT considered ⇒ **matching results change** (an area blueprint that
would have been injected is silently dropped). This is a semantics knob, not a
cost knob, and must not be sold as one.

**For the compaction half:** the parallel knob is
`compaction.precall_estimate_enabled` (bool, default `True`), read in
`daemon/graph.py::_maybe_precall_compact_95` immediately before
`estimate_messages_tokens(full_messages)`. Blast radius when OFF: the 95 %
pre-call reactive compaction never fires ⇒ a long turn can overflow the model
context window mid-turn; the pre-dispatch proactive gate is unaffected if the
knob gates ONLY the pre-call estimate.

---

## 6. Honest gaps (what this analysis did NOT verify)

* **No measurement was taken.** Every cost claim is a structural reading of
  the code, not a profile. The peg numbers themselves come from the planning
  layer's record, not from this lane.
* **The live deployment's effective values were NOT read.** The deployed
  `config.yaml` and `.env` of the live install were deliberately not touched
  (§ fence). §4(c) is therefore a hazard statement about the shipped repo
  copy, not a statement about the live tree.
* **`BLUEPRINT_MAX_RESULTS=1` was not executed.** The "core-only ⇒ no area
  scoring" conclusion is read off
  `daemon/services/blueprint_matcher.py::BlueprintMatcher.match` /
  `::_match_area`; it was not run against a live corpus.
* **The registry-cache claim for `meta.json` was not exercised at runtime.**
  It rests on `daemon/registry.py::get_registry` (single `discover()`),
  `daemon/registry.py::AgentRegistry.discover` and
  `daemon/registry.py::AgentRegistry.get_resolved` (in-memory read). No
  runtime re-discovery path was found in `daemon/` — the only `discover()`
  call sites are `daemon/registry.py::get_registry` and
  `daemon/api.py` (startup custom-agent discovery) — but a reload route
  outside `daemon/` was not exhaustively ruled out.
* **The compaction blast radius was not measured.** That a disabled
  compaction engine eventually overflows the provider context window is a
  reading of the design, not a reproduced failure.
* **The `blueprint_search` tool path was not exercised.** That it ignores the
  project opt-in is read off `daemon/tools/blueprint.py::blueprint_search`
  (it calls `manager._blueprint_matcher` directly, with no metadata read).
