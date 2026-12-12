# Event-loop peg — runtime knobs (operator runbook)

Covers the runtime levers that reduce the daemon's **event-loop peg cost**
(the per-match blueprint corpus cost and the pre-call compaction estimate)
**without a release**. Every lever here is a config/DB action against the
running deployment — no code change, no tag, no promote.

**Analysis behind this runbook:**
`.agents/shared/planning/sonic-team/kingdom-gate-g1-event-loop-peg/KNOB-ANALYSIS.md`
(base `dbd16a9bd9b0e339a2c04964b13ab39f5d57c5f7`).

⛔ **Read §1 before touching anything.** Three of the five levers change what
the daemon *knows*, not how fast it computes. Only one of them is free.

---

## 1. The short version

| Lever | Restart? | Cost saved | What breaks | Semantics |
|---|---|---|---|---|
| **A.** Per-project `blueprint_active=false` (DB) | **No** | ALL blueprint cost for that project | That project gets **no** blueprint context (core included) | **CHANGES** |
| **B.** `blueprint.max_results: 1` (YAML) | Yes | ALL area-scoring cost (tokenize + cosine + the query embedding call) — **only when the project has a core blueprint** | Every AREA blueprint stops being injected | **CHANGES** |
| **C.** Unset `BLUEPRINT_EMBEDDING_MODEL` (env) | Yes | ALL blueprint cost, both entry points | Blueprint injection AND `blueprint_search` are dead | **CHANGES** |
| **D.** `compaction.enabled: false` (YAML) / `ENSEMBLE_PROACTIVE_COMPACTION=false` (env) | Yes | The pre-call token estimate (the O(total content) encode) | **Reactive pre-call compaction stops** (and, for the proactive flag, the proactive pre-dispatch gate too) ⇒ context grows until the provider rejects it | **CHANGES — dangerous** |
| **E.** Per-agent `blueprint_inactive: true` (`meta.json`) | Yes | ALL blueprint cost for that agent | That agent gets no blueprint block | **CHANGES** |

⛔ **These do NOT work** — they look like cost knobs and are not:
`BLUEPRINT_MATCH_THRESHOLD`, `BLUEPRINT_BM25_WEIGHT`,
`BLUEPRINT_VECTOR_WEIGHT`. See §4.

---

## 2. Lever A — per-project blueprint opt-out (LIVE, no restart)

**What it is.** A project-metadata flag, key `blueprint_active`
(`daemon/constants.py::BLUEPRINT_ACTIVE_METADATA_KEY`). It is read fresh from
the database by
`daemon/services/context_messages.py::assemble_context_messages`
(through `daemon/repositories/project/repository.py::SQLModelProjectRepository.get_metadata`
— a per-call `Session`, no cache). When the flag is absent or false, the
blueprint matcher is **never called** for that project: no corpus tokenization,
no cosine, no query embedding call.

**How to flip it.** The daemon's own route (no SQL by hand):

```
PUT /api/projects/<project_id>/metadata/blueprint_active
body: {"value": false}
```
(route `daemon/routers/projects.py::set_project_metadata`)

**Blast radius.**
* The project loses its blueprint block **entirely** — the project CORE
  blueprint (`core.md`) is included too, not just the area blueprints.
* Only the **once-per-instance injection** path is covered. An instance that
  already received its blueprint block keeps it in its checkpoint history.
* The `blueprint_search` **tool** is NOT covered: it calls
  `manager._blueprint_matcher` directly (`daemon/tools/blueprint.py::blueprint_search`)
  and never reads the opt-in, so an agent that calls the tool still pays the
  corpus cost.

**Revert.** `PUT` the same route with `{"value": true}`.

**Durability.** `daemon/manager.py::InstanceManager._backfill_blueprint_active`
runs at every boot and opts in any project that has an active blueprint and
**no** metadata key. An explicit `false` is respected (the backfill skips
projects whose key already exists), so the opt-out survives restarts.

**Verify (read-only).**

```
SELECT project_id, meta_value FROM project_metadata_records WHERE key = 'blueprint_active';
```

---

## 3. Lever B — `blueprint.max_results: 1` (restart, semantics-losing)

**What it is.** `daemon/config.py::BlueprintConfig.max_results`, default **5**.
Read by `daemon/services/blueprint_matcher.py::BlueprintMatcher.match`, which
computes `max_area = effective_max - len(matched)` and runs the area pass only
`if max_area > 0 and query and query.strip():`.

**Why it buys CPU.** With a core blueprint present, `len(matched) == 1`, so
`max_results = 1` ⇒ `max_area = 0` ⇒
`daemon/services/blueprint_matcher.py::BlueprintMatcher._match_area` is **never
called**: no BM25 pass over the corpus, no `embed_text` call, no cosine loop.

**Two conditions, both real.**
1. The project must **have a core blueprint**. Without one, `max_area = 1`
   and the area pass still runs.
2. Use **`1`**, not `0`. `cfg_max = int(getattr(self._config, "max_results", 5) or 5)`
   — `0` is falsy, so the `or 5` fallback silently restores **5**. `0` is a
   no-op, not an "off" switch.

**How to set it.** Edit the deployed `config.yaml`:

```yaml
blueprint:
  max_results: 1
```

⛔ **YAML SHADOWS THE ENV VAR.** `daemon/config.py::load_config` passes the
YAML `blueprint:` section into `BlueprintConfig` as init kwargs, and
pydantic-settings gives init kwargs priority over environment variables. The
shipped `config.yaml` says so itself: *"YAML values take priority over
BLUEPRINT_* env vars. Use null to let env vars decide."* Exporting
`BLUEPRINT_MAX_RESULTS=1` alone changes **nothing** while the YAML keeps
`max_results: 5`. Either edit the YAML literal, or null the YAML key and set
the env var.

**Blast radius.** Area blueprints are no longer injected into agent context —
agents keep the project CORE conventions and lose every area-specific
architectural note. Everything the blueprint system writes still exists; only
the per-turn injection shrinks.

**Revert.** Restore `max_results: 5` and restart.

---

## 4. What does NOT reduce the cost (the trap)

`daemon/services/blueprint_matcher.py::BlueprintMatcher._match_area` computes a
fused score for **every** candidate and applies the threshold only afterwards
(`if final < threshold: continue`). Therefore:

* **`BLUEPRINT_MATCH_THRESHOLD`** (default 0.30) changes WHICH blueprints are
  injected — it does **not** reduce the scoring work.
* **`BLUEPRINT_BM25_WEIGHT`** (default 0.4) / **`BLUEPRINT_VECTOR_WEIGHT`**
  (default 0.6) change the RANKING — they do **not** reduce the work. The
  query embedding is fetched before the per-candidate loop and the cosine loop
  is gated on `query_emb is not None`, **never** on the vector weight; even
  `vector_weight = 0` still pays the embedding call and the cosine pass.

Raising the threshold is a *semantics* lever. If you want the CPU back, use
Lever A, B or C.

---

## 5. Lever C — unset `BLUEPRINT_EMBEDDING_MODEL` (restart)

**What it is.** `daemon/config.py::BlueprintConfig.embedding_model`, default
`None`. When it is `None` the daemon constructs **no** blueprint embedding
service (`daemon/manager.py`, constructor), therefore **no**
`BlueprintMatcher` (`daemon/manager.py`, constructor — the else-branch sets
`self._blueprint_matcher = None` and logs
`"BlueprintMatcher not initialized — BLUEPRINT_EMBEDDING_MODEL not set"`),
therefore no blueprint corpus cost at either entry point.

**Watch the shared fallback.** `daemon/config.py::EmbeddingConfig._shared_embedding_fallback`
injects the bare `EMBEDDING_MODEL` / `EMBEDDING_BASE_URL` / `EMBEDDING_API_KEY`
env vars when the prefix-specific var is unset and the field is still at its
`None` default. So **unsetting `BLUEPRINT_EMBEDDING_MODEL` is not enough if
`EMBEDDING_MODEL` is set** — unset both. (`SKILL_EVOLUTION_EMBEDDING_MODEL`
cannot reach the blueprint path: `SkillEvolutionConfig.embedding_model` has a
non-`None` default, which the shared-fallback validator deliberately skips.)

✅ For this field the env var does bind: the shipped `config.yaml` sets
`blueprint.embedding_model: null`, and `daemon/config.py::load_config` DROPS
the `null`-valued YAML keys before handing the section to `BlueprintConfig`
as init kwargs — so there is no YAML literal to shadow the env var.

**Blast radius.** Blueprint injection stops AND the `blueprint_search` tool
returns "Blueprint search is not available (no embedding service configured)".
Trigger-embedding minting stops too — the blueprint WRITE/scanner lanes lose
their vector side.

**Revert.** Restore the env var / YAML `blueprint.embedding_model` and restart.

---

## 6. Lever D — compaction kill-switches (restart, HIGH blast radius)

**What they are.**
* `COMPACTION_ENABLED` (env) / `compaction.enabled` (YAML) — default **True**,
  `daemon/config.py::CompactionConfig.enabled`. The daemon constructs the
  `ContextCompactor` only when this is true (`daemon/manager.py`,
  constructor); otherwise `self._compactor = None`, and
  `daemon/graph.py::_maybe_precall_compact_95` returns `_PRECALL_NOOP` at its
  very first guard — the O(total content) token estimate never runs.
  ⛔ **The shipped `config.yaml` sets `compaction.enabled: true`, and a YAML
  literal shadows the env var (init kwargs beat env).** Exporting
  `COMPACTION_ENABLED=false` alone changes NOTHING — edit the YAML literal.
* `ENSEMBLE_PROACTIVE_COMPACTION` (env, **primary name**) /
  `COMPACTION_PROACTIVE_ENABLED` (legacy alias) / `compaction.proactive_enabled`
  (YAML) — default **True**, `daemon/config.py::CompactionConfig.proactive_enabled`.
  Resolved ONCE at boot by `daemon/config.py::_resolve_proactive_enabled`
  (precedence: `ENSEMBLE_PROACTIVE_COMPACTION` > `COMPACTION_PROACTIVE_ENABLED`
  > YAML > default `True`). Read in
  `daemon/graph.py::_maybe_precall_compact_95` and in the pre-dispatch gate in
  `daemon/services/instance_messaging.py`. Per
  `daemon/config.py::CompactionConfig`'s own docstring this single flag governs
  **BOTH** auto triggers. ✅ The shipped `config.yaml` has **no**
  `proactive_enabled` key, so the env var DOES bind here.

**Blast radius — read this twice.** Turning compaction off does not just stop
a cost; it stops the mechanism that keeps a long conversation inside the
model's context window. The reactive pre-call compaction (the 95 % gate) and
the proactive pre-dispatch gate both go away, and a long turn can then exceed
the provider's context window and fail outright. **This lever buys the peg
back with a correctness risk.** Prefer Lever A/B/C for the blueprint half.

**Revert.** Restore the value and restart.

**Note.** The estimator is already guarded by an O(1) pre-filter —
`daemon/compaction.py::ContextCompactor.precall_estimate_needs_refresh` runs
the full estimate only when the payload message count grew since the cached
estimate, or the cached estimate already sits in the ≥80 % at-risk band. So
the estimator is NOT "called before every LLM call" — it fires on the growth
edges, and the growth edges are exactly where a busy turn hurts most.

---

## 7. Lever E — per-agent `blueprint_inactive` (restart)

**What it is.** `daemon/registry.py::AgentMetadata.blueprint_inactive`, default
`false` (the blueprint system is opt-OUT per agent). Set
`"blueprint_inactive": true` in `agents/<agent>/meta.json`.
`daemon/services/context_messages.py::assemble_context_messages` reads it with
`getattr(agent_meta, "blueprint_inactive", False)` and skips the whole
blueprint branch for that agent.

**Reload requirement: a DAEMON RESTART.** `daemon/registry.py::get_registry`
creates the global `AgentRegistry` and calls `AgentRegistry.discover()` **once**;
`daemon/registry.py::AgentRegistry.get_resolved` then serves the in-memory map
and never re-reads `meta.json`. No runtime re-discovery path was found in
`daemon/` (the only `discover()` call sites are `daemon/registry.py::get_registry`
and the startup custom-agent sweep in `daemon/api.py`).

**Blast radius.** That agent receives no blueprint block on its first turn.
Other agents are unaffected.

**Revert.** Remove the key and restart.

---

## 8. What does NOT exist (so you stop looking)

* **No MANAGED (settings-registry) knob exists for any of this.**
  `daemon/services/settings_service.py::MANAGED_KEYS` carries 27 entries —
  20 `limits.*`, three `decision_*`, three `pok_gate.*`,
  `wedge_notice_emission_enabled` — and
  **none** of them is about blueprint matching, skill search, or the
  compaction estimate. Managed keys are applied by
  `daemon/services/settings_service.py::apply_db_settings_overrides` **once at
  boot**, so even adding one would be restart-to-flip unless it is written in
  the DB/ENV-ONLY shape (`config_path=None`) with a write-invalidated cache in
  the consuming service (the `daemon/services/background_admission.py`
  precedent).
* **No knob reduces the peg cost without changing what the daemon computes.**
  Every lever in §1 changes semantics; a semantics-neutral lever would have to
  move the work OFF the event loop rather than skip it. The shape of that knob
  is specified in the analysis document §5.

---

## 9. Verify (read-only) — after any lever

1. Effective config (the YAML is what wins):
   `grep -A12 '^blueprint:' <install>/config.yaml` and
   `grep -A14 '^compaction:' <install>/config.yaml`.
2. Matcher presence, from the boot log:
   `grep -n "BlueprintMatcher not initialized" <log>` — the line means the
   matcher is `None` (Lever C is in force).
3. Per-match cost, from the daemon log (the matcher logs `blueprint_match`
   with `latency_ms`): `grep -n "blueprint_match" <log>`.
4. Project opt-in state:
   `SELECT project_id, meta_value FROM project_metadata_records WHERE key = 'blueprint_active';`

Do not paste daemon logs containing secrets into tickets.

---

## 10. Gaps in this runbook

* **Nothing here was executed against the live deployment.** The deployed
  `config.yaml`/`.env` were deliberately not read; the YAML-shadows-env
  warning in §3 is stated against the **shipped repo copy** of `config.yaml`.
* **No profile was taken.** Every cost claim is a structural reading of the
  code paths named inline, not a measurement.
* **The "core-only ⇒ no area scoring" behaviour of Lever B was not run** — it
  is read off `daemon/services/blueprint_matcher.py::BlueprintMatcher.match`.
* **The context-overflow consequence of Lever D was not reproduced.**
* The analysis document lists the full gap list
  (`.agents/shared/planning/sonic-team/kingdom-gate-g1-event-loop-peg/KNOB-ANALYSIS.md` §6).
