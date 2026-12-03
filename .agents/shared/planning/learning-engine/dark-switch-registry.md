# Dark-Switch Registry — the seed registry (learning-engine P1)

**Tree:** `/home/nea/ensemble-src-wt-learning-engine` · branch `feature/learning-engine` · base
`4bf02c122a901333321b704fd7abe1b8ebcfac0b` (origin/latest).
**Status:** the report's FIRST SECTION (commission §P1). This is a standalone reference document,
not a phase plan. It is the SEED: every subtype below is **PROVISIONAL** until it is verified at its
read site, and the verification state is carried per row.
**Companion:** `phase1-plan.md` (the phase that turns this seed into a computed registry + a surface
census with per-type read methods).

---

## Authority

- The commission came from the FRONT DOOR (Ari) on the Emperor's STATED GOAL. The Emperor's words are credited ONLY where an in-tree artifact attributes them, or where a passage is explicitly marked EMPEROR VERBATIM; everything else is a front-door instruction.
- Front-door instructions are credited as such. Quoted lines that reach this lane through the front door are credited as **QUOTED BY THE FRONT DOOR**.
- Review content is cited as **"review finding, relayed"**. Probe content is cited as **"probe finding, relayed"**. Neither is upgraded to a code fact.
- Board items / POK rows / plan documents are cited with THEIR OWN stated provenance; never upgraded.
- Every code anchor in this document was read **in the worktree** `/home/nea/ensemble-src-wt-learning-engine` @ `4bf02c122a9`. `/home/nea/ensemble-src` sits detached at `bf4bfde6e720` and yields **false contradictions** — it is not a cross-check source.
- Where a claim is live-DB or live-pid state, it is labelled **"probe finding, relayed"** and is NOT verified by this lane.

---

## 1. THE CENTRAL THESIS

**THE REVIEW WAS ALREADY DONE ONCE.** The PM's POK audit (job `f86519a0`) produced a semantic gate
that **LANDED and was never switched on** (`pok_gate.semantic_enforcement=false`; OFF for the entire
ledger history — probe finding, relayed). The house has built a great deal of machinery with its
**SWITCHES OFF**. The most expensive repeat is **re-doing a remediation that was already built and
left dark**.

Three consequences this registry exists to enforce:

1. **A registry that says "switch off" for all eight mis-prescribes the fix for six.** The fix class
   differs per instance: a key flip, a capability grant, a caller wire, a producer fix, a column
   addition, or *not a switch at all*.
2. **The DECLARED value is not evidence of behaviour.** The effective value is read **at the read
   site**. A switch whose read site is dark is **DARK**, not OFF (the house POK row
   `switch-01-declared-value-is-not-behaviour` is directly on point).
3. **This registry reports ON ITS OWN ACCURACY.** Every row carries a verification state; a
   self-audit row states how many instances were **verified at their read site** versus **inferred**.

---

## 2. THE SEVEN SUBTYPES (closed vocabulary)

| Subtype | Meaning | The fix class it names |
|---|---|---|
| **S-OFF** | The gate is live and load-bearing; the value is OFF/dark | Flip a key (DB row / env / config) |
| **S-UNREACHABLE** | The gate exists but the path to it is not granted | Grant a capability (tool/meta flag) |
| **S-UNCALLED** | The mechanism is defined but nothing calls it | Wire a caller **or** retire with disclosure |
| **S-DEGENERATE** | Real input arrives, but the signal it produces is decorative | Change the signal's definition — **not a flip** |
| **S-UNSHIPPED** | The mechanism exists in the tree but is absent from the release payload | Release-payload change |
| **S-SET-BUT-SOURCELESS** | The artifact/flag/setting exists end-to-end, but nothing populates it | Fix the **producers** |
| **S-UNPERSISTED** | The event happens but leaves no queryable record | Add a column (or a keyed row) |

> **⚠ S-UNSHIPPED HAS NO INSTANCE.** After the revision-3 errata (E3) re-typed the tool-usage
> instance, the eight instances map onto **six** subtypes, and **S-UNSHIPPED is empty**. An empty
> subtype class is itself a finding: it names the exact precedent — the probe's `S-UNSHIPPED`
> classification was **wrong** because the payload ships (see §4, instance 6). The registry keeps
> the subtype in the vocabulary because a FUTURE instance may legitimately be one.

---

## 3. THE EIGHT INSTANCES — summary table

> **Every subtype below is PROVISIONAL until verified at its read site.** The `confidence` column
> says how far the verification went: `HIGH` = the read site was read and the value is
> load-bearing there; `MEDIUM` = the read site was read but a live clause remains unverified;
> `LOW` = the mechanism was located but the effective value could not be established from code.

| # | Instance | Declared at | Read site(s) | Reachable? | Observed default | PROVISIONAL subtype | Fix class | Confidence |
|---|---|---|---|---|---|---|---|---|
| 1 | `pok_gate.semantic_enforcement` | `daemon/services/settings_service.py:813` | `daemon/tools/pok.py:237` → `:1544` → `:957`; `daemon/services/pok_service.py:844` | **YES** (branch reached, value load-bearing) | `False` (registry default; DB-only, no env tier) | **S-OFF** | flip a DB row (`settings:write`) | HIGH |
| 2 | `limits.metrics_enabled` | `daemon/services/settings_service.py:550` | `daemon/services/metrics_census.py:355-363` (`:363`); `daemon/services/metrics_listener.py:482-493` (`:497`); `daemon/services/metrics_query/wiring/w5.py:205` | YES for **collection**, never for the door | `False` = the UNOVERRIDDEN default (probe finding, relayed) | **S-OFF** | flip a key — but it is NOT a door flip | HIGH (mechanism) |
| 3 | skill-keeper lacks `skill_injection` ⇒ "the A/B strategy is unreachable" | `agents/skill-keeper/meta.json` (no `skill_injection` key) | `daemon/tools/skill_evolution_tools.py:113` → `daemon/manager.py:8977` → `daemon/services/skill_job_dispatcher.py:255` | **YES** — the A/B paths exist; the **gate** is the Tier-3 lane kill-switch | `evolution_lane_enabled=False` (`daemon/config.py:6819`) | **S-OFF** (re-typed) — the stated MECHANISM is refuted; the historical claim is unexplained in code | flip the lane switch (operator decision) | MEDIUM |
| 4 | POK embedding mint hook | `daemon/services/pok_service.py:1498` | **none** — zero callers | **NO** | n/a (not a switch) | **S-UNCALLED** | wire a caller **or** retire with disclosure | HIGH |
| 5 | `last_verified` refreshed by a no-op echo | `daemon/repositories/pok/models.py:375` | writers: `daemon/repositories/pok/repository.py:1034` (echo) and `:936` (merge verdict only) | YES (real input, decorative signal) | n/a | **S-DEGENERATE** | change the signal — **NOT a flip** | HIGH |
| 6 | tool-usage artifacts | `scripts/upgrade/stage.sh:503` | `daemon/services/tool_usage_digest.py:107` / `:272` / `:375` | YES (payload ships and is read) | `tool-weights.json` = `{}` | **S-SET-BUT-SOURCELESS** (weights leg only) | fix the **producer** of the weights artifact | HIGH |
| 7 | `snapshot_create_enabled` | `daemon/constants.py:724` (**NOT** a managed key) | `daemon/tools/snapshot_tools.py:480` (the only production read) | YES (the gate refuses the tool) | `False` (fail-closed) | **S-SET-BUT-SOURCELESS** (partly) | fix the **producers**; the setting is global | MEDIUM |
| 8 | warm/cold receipt not persisted per instance | — (absent) | `daemon/tools/snapshot_tools.py:752` / `:1139` (rendered) / `:1068` (persisted, warm only) | YES (rendered every spawn) | n/a | **S-UNPERSISTED** (cold leg only) | add a column / a metadata key | HIGH |

---

## 4. THE EIGHT INSTANCES — detail

### 4.1 `pok_gate.semantic_enforcement` — PROVISIONAL **S-OFF** → **CONFIRMED S-OFF**

**Declared at:** `daemon/services/settings_service.py:813` (`ManagedKeySpec`). `config_path=None`
(DB-ONLY), `env_var=""` (the env tier is skipped for an empty `env_var`), `default=False`,
`requires_restart=False`, `sensitive=False`.

**Read sites (the whole chain, read end to end):**

| Site | Role |
|---|---|
| `daemon/tools/pok.py:237` `read_gate_switches(engine)` | reads `SettingsService(engine=engine).get_overrides()` (`:250`); returns `(semantic_enforcement, softmax_tightening)`; a degraded read returns `(False, False)` (`:246-257`) — the fail-open/shadow direction |
| `daemon/tools/pok.py:1544` `enforcement_on, _softmax_tightening = read_gate_switches(engine)` | the ONLY production caller of `read_gate_switches` (the other two hits are test doubles: `tests/unit/tools/test_pok_census_route_unit.py:120`, `tests/unit/tools/test_pok_gate_tool_unit.py:119`) |
| `daemon/tools/pok.py:957` `shadow=not enforcement_on` | the value is passed **into** the judge |
| `daemon/services/pok_gate.py:1438` `shadow: bool = False` (`judge_pok_write`) → `:1507` and `:1817` `advisory=shadow` | the verdict carries the posture |
| `daemon/services/pok_service.py:596` → `:793` `_consult_gate` → **`:844` `if getattr(verdict, "advisory", False): return (None, verdict)`** | **the branch that decides whether the verdict can refuse** |

**Reachable?** **YES — and this is the single most important verification in the document.**
The branch is not merely read-and-logged. The value reaches the refusal decision:

- OFF ⇒ `shadow=True` ⇒ the verdict carries `advisory=True` ⇒ `pok_service.py:844` returns
  `(None, verdict)` ⇒ the write proceeds and the verdict is advisory telemetry. The
  `POKError("pok_gate_reject")` raise at `pok_service.py:848-856` is **never reached**.
- ON ⇒ `shadow=False` ⇒ the verdict is not advisory ⇒ REJECT raises, ASK mints a pending
  confirmation, MERGE executes or asks.

The gate slot itself is reached on the write path: `pok_service.py:596` calls `_consult_gate`
**between** the no-op echo short-circuit (`:588-592`, which returns before the gate) and the
supersede (`:611`). The pure no-op echo is therefore **never judged** — a fact re-stated
identically bypasses the judge entirely (see §4.5).

**Observed default:** `False`. The registry default (`settings_service.py:818`) and the read are
both DB-only; a missing row reads as the registry default.

**PROVISIONAL subtype: S-OFF.** **Confidence: HIGH.** The subtype does **not** flip to
S-UNREACHABLE — the branch is reachable and the value is load-bearing at it.

**Fix class:** flip the DB row. No rebuild, no restart (`requires_restart=False`; the value is
read per write). This is a `settings:write` surface action.

**What it would enable if on:** the semantic judge **gates** POK writes — REJECT refuses (with a
route and a zero-silent-drop parking seam, `daemon/tools/pok.py:1586-1601`), ASK mints a pending
confirmation the caller must answer, MERGE executes or asks. Today, in SHADOW, the judge is still
called and its verdict is still written to the ledger — only the **refusal** is withheld.

**What it costs to turn on:**
- **A new failure mode on the write path.** D2 is fail-closed in ENFORCE mode: an unavailable
  judge raises `POKGateUnavailable` and the write does **not** happen
  (`daemon/tools/pok.py:961-964`).
- **A cache mode-match re-judge.** Up to 512 stale LRU entries judged in SHADOW would otherwise
  replay as advisory after the flip and fail OPEN under enforcement; the guard treats a mode
  mismatch as a cache MISS and re-judges (`daemon/services/pok_gate.py:1474-1490`).
- The judge LLM call per write already happens in SHADOW, so the marginal token cost of the flip
  itself is **not** the judge call — it is the **re-judge burst** plus the refusal consequences.

**What depends on it:**
- The POK librarian's `verify_count` trust chain: `verify_count` is stamped ONLY on the no-delta
  MERGE path (`daemon/tools/pok.py:1271` → `:629-651` → `daemon/repositories/pok/repository.py:936`),
  and that path is reached only when the verdict is **not** advisory. ⇒ **With the switch OFF,
  `verify_count` is structurally 0.** This is the mechanism behind §4.5.
- The ledger's disposition rows (`_append_verdict_row`) and the "write gate dark" false-green in
  the review substance (review finding, relayed).

**NOT verified:** the live EFFECTIVE value (is there an `app_settings` row setting this key true?);
the "OFF for the entire ledger history" claim (probe finding, relayed); the live `verify_count`
distribution.

---

### 4.2 `limits.metrics_enabled` — PROVISIONAL **S-OFF** → **CONFIRMED S-OFF**, **RE-TYPED**

> **RE-TYPE (revision 2 §1 + errata E3/E4, both authoritative over the brief's C12).** This key is
> **NOT a door gate**. It is the **census/exposition COLLECTION gate**, and **only F24** ANDs it.

**Declared at:** `daemon/services/settings_service.py:550` (`ManagedKeySpec`).
`config_path="limits.metrics_enabled"`, `env_var="LIMITS_METRICS_ENABLED"`, `default=False`,
`requires_restart=False`.

**Read sites — exactly three behavioural sites:**

| Site | Role |
|---|---|
| `daemon/services/metrics_census.py:355-363` `_gate()` — the call is **`:363`** | the census tick's DB work |
| `daemon/services/metrics_listener.py:482-493` `_gate()` — the `metrics_enabled()` call is **`:497`** | the exposition body |
| `daemon/services/metrics_query/wiring/w5.py:205` `from daemon.services.metrics_gate import metrics_enabled as _global_enabled` (called `:207`) | **F24 only.** `w5.py:55` and `:179` are **DOCSTRING** lines and must not be cited as call sites |

**The three-tier chain:** env `ENSEMBLE_METRICS_ENABLED` (`daemon/services/metrics_gate.py:104`
`ENV_VAR`) overrides managed `limits.metrics_enabled` (`daemon/services/metrics_gate.py:111`
`MANAGED_KEY`).

**Reachable? — the door is NEVER *refusing*-gated:**
- `grep -c metrics_gate daemon/routers/metrics.py` = **0** (verified in this tree).
- The door's own contract: `daemon/routers/metrics.py:213-218` — *"the door is NEVER switch-gated
  (AM-17/AM-18) … the query package never reads the switch (the `census_gated` reason comes from
  the public `CensusSampler.gated` property)"*. (`:226-231` is the error vocabulary, not the
  contract.)
- **NUANCE — the door DOES read the switch TRANSITIVELY (errata E4).**
  `daemon/services/metrics_query/provider.py:119-132` `census_enabled` → `self._census.gated` →
  `metrics_census.py:363`. The switch can only **DARKEN** a family — it produces the availability
  reason `{"state":"dark","reason":"census_gated"}` (`daemon/services/metrics_query/availability.py:99-100`,
  vocabulary at `:9-15`). **It can NEVER refuse a request.**
  ⇒ The registry's wording is **"never refuses on the switch"**, never "never reads the switch".

**Observed default:** `False` — the **UNOVERRIDDEN** default (probe finding, relayed: the key
exists, `app_settings` has 3 rows and no metrics row, env and yaml tiers absent).

**PROVISIONAL subtype: S-OFF. Confidence: HIGH (mechanism).**

**Fix class:** flip the key — **but it is not a door flip.**

**What it would enable if on:** the recurring PG census poller against `ensemble_prod` **+** the
exposition body **+** F24's sink. Global blast radius; **FORWARD-ONLY for F24**
(`durability="process"`).

**What it costs to turn on:** the recurring census + exposition + F24 sink. **It does NOT light the
door — the door is already live**: 21 of 37 families served `state="live"` over HTTP on 2026-12-02
with a scoped bearer that was minted, used and revoked (probe finding, relayed). What is dark is
the census-idiom families, F18/F21/F7, the checkpoint singles, F24, and the exposition body
(200 + valid empty body = **designed** kill-switch behaviour).

**What depends on it:** the census sampler's DB work; the exposition body; F24's sink (the only
family that ANDs the global gate).

**NOT verified:** the live effective value (probe finding, relayed); the 21/37 live count; the
auth posture — the 503 path is **reachable** and is the designed fail-closed contract for the
auth-OFF posture (errata E1: `daemon/api.py:7263` includes the metrics router unconditionally,
`daemon/routers/metrics.py:139-155` raises 503 when `auth_config` is unset, and `auth_config` has
exactly two assignment sites — `daemon/api.py:7140` and `:3828` — both auth-guarded). On live,
`ENSEMBLE_AUTH_ENABLED=true` is present in the env tier (probe finding, relayed), so the door
answers 200/401/302 and never 503.

---

### 4.3 "skill-keeper lacks `skill_injection` ⇒ the A/B strategy is unreachable" — PROVISIONAL **S-UNREACHABLE** → **RE-TYPED: S-OFF (PROVISIONAL)**

> **This instance's stated mechanism is REFUTED by the code.** The commission's premise is that
> `skill_injection` is a **capability** that skill-keeper lacks, and that its absence makes the
> A/B strategy unreachable. Neither half holds. The registry records the refutation rather than
> repeating the premise.

**What `skill_injection` actually is:** a **top-level boolean on `AgentMetadata`**
(`daemon/registry.py:377-380`, default `False`), read from the agent's meta.json as
`meta.get("skill_injection", False)` (`daemon/registry.py:735` and `:801`). It is **not** a tool
and **not** a tool category.

**Verification performed:** every `agents/*/meta.json` was parsed. `skill_injection` appears as a
**top-level key on 34 of the 55 agent directories** (15 `true`, 19 `false`) and **inside
`tools.allow` on ZERO of them**. The
capability string the commission names does not exist in any allow-list — there is no allow-list
from which skill-keeper could be missing it.

**skill-keeper's own meta** (`agents/skill-keeper/meta.json`) declares **no** `skill_injection`
key ⇒ it resolves `False`. That fact is real.

**But the A/B machinery is fully wired:**

| Function | Anchor | Wired? |
|---|---|---|
| A/B **variant selection** (deterministic md5 pick over the active arms) | `daemon/services/skill_injection_service.py:1015` `_select_ab_variant` — called at `:463` (bulk inject) and `:779` (explicit inject) | YES |
| A/B **comparison bump** | `daemon/services/skill_injection_service.py:1110-1112` → `increment_comparison` | YES |
| A/B **resolution decision tree** (forced winner / needs_more_data / threshold_met / force_resolved_max_extensions / extended) | `daemon/services/skill_evolution_service.py:2069` `check_ab_test_resolution` | YES |
| A/B **atomic CAS resolution** | `daemon/services/skill_evolution_service.py:1978` `_atomic_resolve_triple` (called at `:2271` and `:2325`) | YES |
| A/B **tool** the agent calls | `daemon/tools/skill_evolution_tools.py:414` `skill_resolve_ab` → `:472-476` `check_ab_test_resolution` | YES |
| The agent's **grant** for that tool | `agents/skill-keeper/meta.json` `tools.allow` contains `"skill-evolution"` — the category, mapped at `daemon/tools/_tool_registry.py:1628` | YES |
| A **sweep leg** that resolves zero-traffic stalled pairs | `daemon/manager.py:5055-5059` registers `skill_ab_inactivity_sweep`; implementation `daemon/manager.py:8293` | YES |

**What actually gates the resolution tool:** `_evolution_lane_refusal_reason(manager)`
(`daemon/tools/skill_evolution_tools.py:113`) → `manager.is_skill_evolution_lane_enabled()`
(`daemon/manager.py:8977`) → `is_evolution_lane_enabled(configured_default)`
(`daemon/services/skill_job_dispatcher.py:255`) → env `ENSEMBLE_SKILL_EVOLUTION_ENABLED`
(`daemon/services/skill_job_dispatcher.py:222`) else config
`SkillEvolutionConfig.evolution_lane_enabled` (`daemon/config.py:6819`, **default `False`**).
When the lane is closed the tool returns a refusal envelope
(`daemon/tools/skill_evolution_tools.py:108-111`, `:442-444`).

⇒ **The blocker is a kill-switch defaulting OFF — an S-OFF shape — not a missing capability.**

**Re-typed PROVISIONAL subtype: S-OFF. Confidence: MEDIUM.**

**Fix class:** flip the Tier-3 lane switch (env or config). This is **not** a routine flip: the lane
is incident-driven and OFF by default (incident 2026-10-21 — a keeper force-resolved a live
experiment at 2/10 comparisons), so the flip is an **operator decision**, and the flip needs the
forced-resolve guard respected (`daemon/services/skill_evolution_service.py:2204-2252` refuses a
forced winner below the sample size).

**What it would enable if on:** admission of new `skill_evolution` jobs AND execution of queued
ones; the `skill_resolve_ab` tool stops refusing.

**What it costs to turn on:** an agent-authored mutation lane becomes live — the lane's own
confinement controls (sample-size floor, atomic CAS, deviation records) become the only guards.

**What depends on it:** the A/B resolution path; the evolution-job dispatcher; the
`skill_ab_inactivity_sweep` (which is registered outside the lane gate and is therefore
**independent** of it — a second, ungated resolution mechanism already exists).

**NOT verified — and this is the live gap:**
- "A/B never selects a winner" (review finding, relayed) is **NOT explained by this code path**.
  Two candidate causes must be discriminated by a live probe: **(a)** the lane was OFF for the
  whole history, so `check_ab_test_resolution` was never called; **(b)** no `ab_testing` pair ever
  accumulated traffic, so the tree would return `needs_more_data` even if called.
- Whether any A/B pair ever existed, and whether the tool was ever invoked.
- The live value of `ENSEMBLE_SKILL_EVOLUTION_ENABLED` / `evolution_lane_enabled`.

**Registry note:** the instance is carried as **"the A/B resolution is gated by a default-OFF
kill-switch; the historical non-selection is UNEXPLAINED IN CODE"** — not as "skill-keeper lacks a
capability". The historical claim is preserved verbatim as a review finding and flagged for a
live probe; it is not silently re-derived into a mechanism the code does not support.

---

### 4.4 POK embedding mint hook — PROVISIONAL **S-UNCALLED** → **CONFIRMED S-UNCALLED**

**Declared at:** `daemon/services/pok_service.py:1498` `async def ensure_embedding(self, entry_id: str) -> bool`.

**Read sites:** **NONE.** The grep for `ensure_embedding` over the tree returns only the definition
and three prose mentions:
- `daemon/services/pok_service.py:1498` — the definition.
- `daemon/repositories/pok/repository.py:184`, `:209`, `:1003`, `:1007` — documentation of the
  zero-caller fact.

**Zero callers. Verified.**

The service's own dormancy marker (`daemon/services/pok_service.py:1491-1497`): *"WIRED-BUT-DORMANT
(M10, council micro-fold 2026-11-07): the embedding hook is design-required (schema + service
presence) but no caller invokes it yet."*

The repository's own disclosure (`daemon/repositories/pok/repository.py:1002-1013`): the embeddings
table is empty, the mint hook has zero callers, **the query seam never passes a
`query_embedding`**, and the injection path never populates `embeddings_map` from the repository.
⇒ The selector degrades to **BM25-only by design** (AC14).

The underlying primitives exist but are unwired: `upsert_embedding`
(`daemon/repositories/pok/repository.py:1075`) and `embeddings_map` (`:1094`).

**Reachable?** NO. **Observed default:** n/a (not a switch).

**PROVISIONAL subtype: S-UNCALLED. Confidence: HIGH.**

**Fix class:** wire a caller (the natural one: after a committed upsert, mint the vector) **or**
retire the hook with disclosure. **The repository has already written the retirement down**:
`POK_STANDING_DEFECTS` records `vector-leg` as `retired-with-disclosure`
(`daemon/repositories/pok/repository.py:190-213`) — so the retirement is the *recorded* disposition
and the wiring is the *open* one.

**What it would enable if on:** the POK selector stops being BM25-only; embedding-backed ranking
becomes possible. **What it costs:** an embedding call per write (or a background mint), plus the
embeddings table's write load.

**What depends on it:** the POK selector's ranking quality; the injection path's `embeddings_map`
(`daemon/services/pok_service.py:1294-1302`).

**NOT verified:** the live embeddings table row count (0 rows — probe finding, relayed); whether the
operator wants the vector leg revived (the repository's own text calls a revive "the
operator-decided follow-up P2").

---

### 4.5 `last_verified` refreshed by a no-op echo — PROVISIONAL **S-DEGENERATE** → **CONFIRMED S-DEGENERATE**

**Declared at:** `daemon/repositories/pok/models.py:375-376` (`last_verified`) and `:378-381`
(`verify_count`).

**Every writer of `last_verified`:**

| Writer | Anchor | What it means |
|---|---|---|
| `stamp_last_verified(entry_id)` | `daemon/repositories/pok/repository.py:1034` (the stamp at `:1044`) — **no count bump** | called from `daemon/services/pok_service.py:584`, on the **no-op echo** path |
| `record_verification(entry_id)` | `daemon/repositories/pok/repository.py:936` — `row.verify_count = (row.verify_count or 0) + 1` (`:1027`) and `row.last_verified = stamp` (`:1028`) | called from `daemon/tools/pok.py:629` `_stamp_target_verification` → `:644`, reached **only** from the no-delta MERGE verdict path (`daemon/tools/pok.py:1271`) |
| Row creation | `daemon/services/pok_service.py:755` `last_verified=_utc_now_iso()` | a brand-new row is born with a fresh stamp — never "unverified" |

**The degeneracy, quoted:** the code says it outright —
`daemon/services/pok_service.py:576-582`: *"the no-op echo **REFRESHES** `last_verified` (the
staleness clock restarts on a re-stated fact) … a row goes stale only if it is never re-echoed for
`POK_VERIFY_WINDOW_DAYS`."* A row that is **re-stated identically** gets a fresh "verified"
timestamp without anything having been verified. **Verification as decoration.**

**The asymmetry — MECHANISM CONFIRMED FROM CODE (this is the evidence the commission asked for):**
`verify_count` is bumped ONLY on the no-delta MERGE path, and that path requires a **non-advisory**
verdict (see §4.1: in SHADOW, `pok_service.py:844` returns `(None, verdict)` and the tool's merge
branch is never entered). ⇒ **With `semantic_enforcement` OFF, `verify_count` is structurally 0
while `last_verified` keeps moving.** That is exactly the probe's asymmetry
(`verify_count` structurally 0 vs `last_verified` live on 983/1057 — probe finding, relayed) — and
it is now explained from code, not inferred.

The librarian already encodes the rule rather than trusting the counter:
`daemon/services/pok_librarian.py:726` — *"verify_count is 0 — the absence is NOT evidence"*;
`:714-718` — *"the gate stamped N verification(s)"*; `:256` — the population note *"verify_count is
structurally 0 before the gate stamps it"*.

**Reachable?** YES — the input is real, the output is decorative. **Observed default:** n/a.

**PROVISIONAL subtype: S-DEGENERATE. Confidence: HIGH.**

**Fix class:** **none of the flip-classes.** Three honest options, all of which are *definition*
changes, not switches: (a) stop the echo from stamping `last_verified`; (b) define a **real**
verification event and stamp that instead; (c) rename the field so it stops claiming to mean
"verified". The registry must **not** prescribe a flip here — flipping `semantic_enforcement` ON
would incidentally raise `verify_count`, but it would NOT make the echo honest, and the echo
remains the dominant writer of `last_verified`.

**What it would enable if on:** (not a switch — a redefinition would enable) an honest staleness
signal. **What it costs:** changing the staleness clock changes what the injection path's
`[stale Nd]` decay reports (`daemon/services/pok_injection.py:172-176`) and what the librarian
surfaces.

**What depends on it:** the POK injection staleness labels; the librarian's row-level decisions
(`daemon/services/pok_librarian.py:782-786`, `:993-995`).

**NOT verified:** the live ratio and the live counts (probe finding, relayed); whether any consumer
currently trusts `last_verified` as a verification claim.

---

### 4.6 tool-usage allow-list artifacts — PROVISIONAL **S-UNSHIPPED** → **REFUTED**; re-typed **S-SET-BUT-SOURCELESS** (weights leg only)

> **The probe's `S-UNSHIPPED` classification is WRONG** (revision 3 E3, authoritative). The
> payload **ships**. What the tree actually shows is a payload that **ships but carries no data** —
> and only for ONE of its two files.

**The stage-time derivation:** `scripts/upgrade/stage.sh:503` `_stage_tool_usage_artifacts_generate()`
**derives** the payload and **refuses (rc 78)** when an input is missing:

| Guard | Anchor | Behaviour |
|---|---|---|
| generator missing + committed artifact present | `:512` | **rc 78** — "the shipped allow-lists are DERIVED; a tree that ships the committed artifact must ship a derived payload" |
| no generator AND no committed artifact | `:510-522` | stages an **EMPTY** payload dir, loudly warned — a **lane-less tree**, not a missing payload |
| no python interpreter | `:525` | **rc 78** — "the allow-lists are GENERATED at stage time, never copied" |
| weight artifact missing | `:529` | **rc 78** |
| generation failure | `:535` | **rc 78** — "shipping a stale copy is not an option" |
| success | `:533` copies `tool-weights.json`; `:534` generates `allowlists.json` from `$repo_root/agents` via `scripts/gen_tool_usage_allowlists.py` | payload staged |

**The live installs carry it** (verified on this host):
`/home/nea/agents-ensemble/releases/v0.32.5/tool-usage-artifacts/` holds **both** files
(`allowlists.json` 41,132 bytes with **55 agents**; `tool-weights.json` **3 bytes = `{}`**). The same
directory exists in `releases/v0.31.67/`.

**READ SITE — who consumes them, and what an empty `{}` does (the question the commission posed):**

| Consumer | Anchor | Behaviour on an empty/absent artifact |
|---|---|---|
| artifact dir resolution | `daemon/services/tool_usage_digest.py:107` `_artifact_dir()` — frozen ⇒ `Path(sys.executable).parent / "tool-usage-artifacts"` (`:113`); non-frozen ⇒ the repo's `.agents/shared/planning/tool-usage-metrics-p1` (`:114`) | — |
| **allow-lists** | `:272` `allowlist_source()` → `AllowSource(state=…)`; missing ⇒ `"absent"`, unreadable ⇒ `"unreadable"`, malformed ⇒ `"malformed"`, each with a WARNING and the allow-list dimension **disabled**; `:399` `allowlists()` then returns an **empty** `_GrantMap` | **degrades with a warning**, not a refusal |
| **weights** | `:375` `tool_weights()` via `_load_json_artifact` (`:117`) — **any** failure returns `{}` | — |
| weight lookup | `:425-430` `_weight_for(tool_name)` — every tool falls back to `FALLBACK_WEIGHT` (230) | — |
| weight disclosure | `:431-462` `_weight_section` — the disclosure **variant is decided by the artifact's own emptiness**: `:451` *"the per-tool schema-weight artifact (`tool-weights.json`) is currently empty"* | — |

⇒ **REPORTED VERDICT: an empty `{}` DEGRADES THE CONSUMER WITH AN IN-BAND DISCLOSURE — it does NOT
refuse loudly and it does NOT fail silently.** The digest's Weight column becomes constant (230),
the ranking becomes frequency-only, and the digest **says so in its own body** (`:451-453`). The
allow-list half is **healthy**: it is derived from the staged tree's `agents/` directory at stage
time and carries 55 agents.

**PROVISIONAL subtype: S-SET-BUT-SOURCELESS — for the WEIGHTS LEG ONLY.** The source artifact
`.agents/shared/planning/tool-usage-metrics-p1/tool-weights.json` is itself `{}` (3 bytes), so the
payload faithfully carries an empty source. The **allow-lists leg is not dark** and must not be
reported as such.

**Fix class:** fix the **producer** — populate the source weights artifact from the real per-tool
schema sizes. The release-payload machinery is already correct and needs no change.

**What it would enable if on:** a weight-discriminating digest (the ranking stops being
frequency-only).

**What it costs:** measuring per-tool schema token sizes — a build-time cost with no runtime cost
(the digest already reads the artifact).

**What depends on it:** the digest's Weight column and its ranking; the "no per-tool schema weights
are available" heading (`daemon/services/tool_usage_digest.py:40`).

**NOT verified:** the live digest output (whether the "currently empty" disclosure actually renders
on live); the intended derivation for the weights (the planner's §3.3 fallback is referenced in the
code's own strings but the derivation is not in this tree).

---

### 4.7 `snapshot_create_enabled` — PROVISIONAL **S-SET-BUT-SOURCELESS** → **CONFIRMED IN PART**

**Where it is stored — and it is NOT a managed key.** `daemon/constants.py:724`
`SNAPSHOT_CREATE_METADATA_KEY = "snapshot_create_enabled"` — a row in **`project_metadata_records`
keyed to `SYSTEM_DEFAULT_PROJECT_ID`** (`daemon/constants.py:663`). It does **not** appear in
`MANAGED_KEYS` (the 26-key registry) and is **not** on the `settings:write` managed surface.

**Read sites:**

| Site | Role |
|---|---|
| `daemon/services/snapshot_settings_utils.py:47` `get_snapshot_create_enabled(repo)` | reads the record for `SYSTEM_DEFAULT_PROJECT_ID`; missing / unset / unknown ⇒ `False` (fail-closed) |
| **`daemon/tools/snapshot_tools.py:480`** | **the ONLY production read** — `if not await get_snapshot_create_enabled(...)` ⇒ returns `{"disabled": True, "error": "snapshot_create disabled by settings toggle"}` |
| `daemon/routers/settings.py:738-757` | the settings SURFACE (get/set) — **not** the gate |
| `daemon/tools/snapshot_tools.py:171` `is_snapshot_create_enabled` | a **sync stub that always answers `False`**; explicitly **not** on the tool path (its own docstring at `:175-186` says the async util is the only real path) |

**Reachable?** YES — the gate at `snapshot_tools.py:480` is live and load-bearing: it refuses the
tool outright.

**Declared vs effective.** The house POK rows are directly on point and this lane confirms them
from code: **`switch-01-declared-value-is-not-behaviour`** ("`snapshot_create_enabled` defaults
False yet captures demonstrably happen") and **`switch-03-snapshot-create-global`** (it reads ONE
row keyed to `SYSTEM_DEFAULT_PROJECT_ID`, never the caller project, so per-project tuning does
nothing). ⇒ **the declared value is not evidence of behaviour; the effective value must be read at
`snapshot_tools.py:480`.**

**The "granting families cannot produce" clause — the grant surface is THIN and SEPARATE:**
- The `snapshot_create` **tool** is granted to exactly **three** agents — `agents/coder`,
  `agents/tester`, `agents/worker` (the only `tools.allow` entries naming `snapshot_create` /
  `snapshot_search`, verified by parsing every `agents/*/meta.json`).
- The **warm/consume** gate is a different flag entirely: the **target** agent's `snapshot_enabled`
  meta flag (`daemon/registry.py:381-397`; nine agents carry it) — `daemon/tools/instance.py:3762`
  `_target_snapshot_enabled(agent_id, version_tag)`.
- ⇒ The capture gate and the consume gate are **independent axes**, and a family with the tool but
  without `snapshot_enabled` can capture but not be warmed.

**PROVISIONAL subtype: S-SET-BUT-SOURCELESS — confirmed in part.** The setting is settable and read;
the producer side is thin (three granting agents) and the store is global-by-design.

**Fix class:** fix the **producers** (grant `snapshot_create` to the families that should capture)
and record the global-store design as a deliberate fact. **The setting is not the defect.**

**What it would enable if on:** `snapshot_create` stops being refused.

**What it costs:** capture volume (each capture writes a snapshot row and a digest), plus the
checkpoint window it depends on.

**What depends on it:** the snapshot capture lane; the FE settings toggle; the review's snapshot
acceptance row.

**NOT verified:** the live value of the metadata row; whether captures are actually blocked for the
non-granting families (a live traffic probe); the "captures demonstrably happen" clause (review
finding, relayed) against the "default False" default — **these two are in tension and the live
value decides it.**

---

### 4.8 warm/cold receipt not persisted per instance — PROVISIONAL **S-UNPERSISTED** → **CONFIRMED, COLD LEG ONLY**

**Where the receipt is computed:** `daemon/tools/snapshot_tools.py:752-755`
`SpawnSnapshotResolution.started` ⇒ `"warm" if self.consumed is not None else "cold"`.
The cold reason vocabulary is `no-hit` / `expired` / `verify-failed`
(`daemon/tools/snapshot_tools.py:739`, produced in `resolve_spawn_snapshot`, `:766`).

**Where it is rendered:** `daemon/tools/snapshot_tools.py:1139` `format_snapshot_citation(resolution)`
⇒ the `[snapshot] started: warm|cold — …` line, appended to the **spawn tool's string return**
(`daemon/tools/instance.py:3952`).

**Where it is persisted — the WARM leg only:** `daemon/tools/snapshot_tools.py:1068`
`finalize_spawn_snapshot` → `manager.set_metadata_many(new_instance_id, {"snapshot_digest": …,
"spawned_from_snapshot_id": …})` (`:1091-1098`). **But** the function returns **early** when
`resolution.consumed is None` (`:1087-1088`) ⇒ **on the cold path nothing is written.**

**Counters:** `_safe_inc_spawn` (`daemon/tools/snapshot_tools.py:1230`, called `:1111`) fires only on
the warm path; the `[SnapshotSpawnWarm]` structured log line (`:1116-1130`) is warm-only and is a
**log**, not a row.

**The third case — no receipt at all:** when the target agent's `snapshot_enabled` is false,
`resolution` stays `None` (`daemon/tools/instance.py:3762`) ⇒ **no receipt is produced at all**, not
even a citation line.

**Candidate tables and their columns:**
- `instances` (`daemon/repositories/instance/models.py:42-118`) — **no warm/cold column.** Its
  `instance_metadata` JSON dict (`:64-68`) carries `snapshot_digest` + `spawned_from_snapshot_id`
  on the warm path only.
- `engine_runs` (`daemon/repositories/engine/models.py:339-424`) — **13 columns**
  (`job_id`, `service_tag`, `started_at`, `finished_at`, `outcome`, `skip_reason`,
  `duration_seconds`, `attempt`, `error_class`, `error_digest`, `boot_id`, `host_pid` `:421`, plus
  `id`) — **no `instance_id`, no receipt column.**
- `engine_jobs` (`daemon/repositories/engine/models.py:110-`) — job definitions, not receipts.

**⇒ CONFIRMED: there is NO per-instance queryable record of a cold receipt, and no record at all
when the target's `snapshot_enabled` is false.** The commission's flat claim is **partly refuted**:
the **warm** receipt IS persisted (implicitly, in `instances.instance_metadata`) and IS queryable by
a metadata key; the **cold** receipt is not.

**PROVISIONAL subtype: S-UNPERSISTED (cold leg). Confidence: HIGH.**

**Fix class:** add a per-instance receipt. Two honest options: a **new column on `instances`**
(+ its own migration file — the house rule "every new TABLE gets its own `.sql` file", and a new
COLUMN on an existing table wants the same discipline), or an `instance_metadata` key written on
**both** paths. The metadata-key route is cheaper and matches the existing warm-path shape; the
column route is queryable without a JSON scan.

**What it would enable if on:** the census could count warm vs cold starts per instance and the
report could state a warm-start rate instead of an anecdote.

**What it costs:** one write per spawn (cheap), plus a migration if a column is chosen.

**What depends on it:** the report's warm/cold posture line; the review's snapshot acceptance row
(the "warm/cold receipt is NOT in a queryable per-instance column" — review finding, relayed).

**NOT verified:** whether any live instance carries `snapshot_digest` (a live metadata probe); the
live warm/cold distribution.

---

## 5. THE TWO REGISTRY METRICS

### 5.1 `switches_off_count`

**Definition:** the count of registry instances whose **EFFECTIVE** value — read **at the read
site** — is off/dark. **NOT** the count of instances whose *declared* value is off.

**Denominator rule:** the metric is a **count over the registry's own instance set**, so there is no
fraction denominator. But the *self-audit* companion is a fraction, and it is defined as:

> `switches_off_count` **+** `switches_unverified_count` **=** the registry's instance count.

An instance whose effective value **could not be read at its read site** is counted in
`switches_unverified_count`, **never** in `switches_off_count`. (An unreadable switch is not an
off switch — that is the S6 false-dark shape: a key queried by the wrong name reads as absent.)

**Current provisional reading (from §4, code-verified only):** of the eight instances,
**5 carry an effective-off switch** (1 `semantic_enforcement`, 2 `metrics_enabled`, 3 the Tier-3
lane switch, 7 `snapshot_create_enabled` — whose live value is unverified; 6's weights artifact —
whose emptiness is verified but which is a *producer* defect, not a switch) and **3 carry no
switch at all** (4 uncalled, 5 degenerate, 8 unpersisted). **The live counts are NOT computed
here** — P1 computes them with the read methods.

### 5.2 `gated_mechanisms_disabled_fraction`

**Definition:** `(mechanisms whose gate is EFFECTIVELY OFF) ÷ (mechanisms that HAVE a gate)`.

> **⚠ THE DENOMINATOR RULE — STATED EXPLICITLY BECAUSE IT IS THE S5 FALSE-DARK SHAPE.**
> **A mechanism with NO gate is NOT in the denominator.** A gateless mechanism contributes
> **nothing** to the fraction — not to the numerator and not to the denominator. If gateless
> mechanisms were admitted to the denominator, "no gate" would silently read as "gate off", and the
> fraction would report the ABSENCE OF A GATE as the PRESENCE OF A DARK GATE. The two are
> different facts with different fixes.

**Therefore the registry schema carries TWO separate columns per mechanism:**
`has_gate` (bool) and `gate_effective_state` (`on` / `off` / `dark` / `unknown` / `not-applicable`).
Only rows with `has_gate == true` enter the denominator; a row with `has_gate == false` gets
`gate_effective_state = "not-applicable"` and is counted in a **separate** `gateless_mechanisms`
figure.

**Also stated:** a mechanism whose gate read site is **dark** is **DARK**, not OFF (the
load-bearing invariant of this phase). "Dark" means the gate exists and the value is off **and**
something downstream of it is therefore unreachable in the same way; the registry distinguishes it
so the fix class can differ.

---

## 6. WHAT IS NOT VERIFIED (the registry's own accuracy statement)

**Verified at the read site, from this tree (code):** instances 1, 2, 4, 5, 6, 8 — and instance 7's
read site (its *value* is not verified).

**Not verified (live-DB / live-pid — cited as "probe finding, relayed"):**
- The live effective value of every switch in §4.
- "21 of 37 families served live over HTTP" (instance 2).
- "`verify_count` structurally 0 while `last_verified` live 983/1057" (instance 5 — **mechanism now
  explained from code**, the counts remain relayed).
- "A/B never selects a winner" (instance 3 — **mechanism NOT explained from code**).
- "the embeddings table holds 0 rows" (instance 4).
- "`snapshot_create_enabled` defaults False yet captures demonstrably happen" (instance 7 — **in
  tension with the fail-closed default**).
- "the warm/cold receipt is not in a queryable per-instance column" (instance 8 — **refuted for the
  warm leg**).

**Method-level gaps P1 must close:** the registry has **no read method yet** for four of the eight
instances' *effective* values (they need the daemon env / the live DB / the install tree). The
per-type read methods are specified in `phase1-plan.md` §3.

**The registry's self-audit row (to be computed by P1, not asserted here):**

| Instances | Verified at read site | Inferred only | Re-typed from the brief | Refuted outright |
|---|---|---|---|---|
| 8 | (to be computed) | (to be computed) | 1 (instance 6) | 1 mechanism (instance 3's stated cause) |

---

## 7. THE CENTRAL THESIS, RE-STATED AS THE REMEDIATION ORDERING

**The review was already done once.** The single most expensive repeat in this programme is
**re-doing a remediation that was already built and left dark**. Concretely:

- **Instance 1** is a remediation that **LANDED** (the semantic judge, the verdict types, the
  routes, the parking seam, the ledger, the atomic CAS) and is sitting behind a **single DB
  boolean** that has never been set. The fix is a **flip**, and its price is a **new fail-closed
  failure mode on the POK write path** — a price the operator should see, not a surprise.
- **Instance 3** is a remediation that **LANDED** (A/B selection, resolution, atomic CAS, the
  sanctioned resolver, the stalled-pair sweep) and is sitting behind a **kill-switch defaulting
  OFF** — *not* behind the missing capability the probe named. Fixing the wrong thing here would
  have been a capability grant that changes nothing.
- **Instances 4, 5, 8** are **not switches at all.** A registry that offers them a "flip" would be
  prescribing a fix that cannot work.
- **Instance 6** was **already fixed at the release layer** and the remaining defect is a **missing
  producer**, one layer down.
- **Instance 7** is a **global store** pretending to be a per-project setting, with a **thin
  producer** surface (three agents).

**⇒ The registry's first job is to STOP THE PROGRAMME FROM RE-DOING WORK THAT IS ALREADY DONE.**
That is the whole point of the subtypes, and the whole point of carrying the verification state on
every row.
