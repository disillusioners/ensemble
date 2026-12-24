# Phase 3 — Skill Injection vs Admission: the "servable" disagreement

| Field | Value |
|---|---|
| Lane | daily skill-system watch #22, 2026-12-01 ~22:14Z (read-only diagnosis; project agents-ensemble 83da04de) |
| Base SHA | `e1c673d8c7bef80288977cb9ae61fcab14a6de02` ("docs(sched-fire-watch): post-verdict census addendum…", 2026-12-01 22:40:30Z) = origin/latest at cut. **NOTE:** origin/latest moved to `77f40fd11821648f614922b52e78752d22c47478` during the lane. |
| Worktree | `/home/nea/ensemble-src-wt-skill-servable`, branch `feature/skill-injection-servable-diagnosis`. The canonical checkout `/home/nea/ensemble-src` is a DETACHED HEAD at `bf4bfde6e` (~1400 commits behind) and was **NOT** used as a read anchor. |
| Live daemon | v0.32.1, source_commit `2a734280b1867a138863760a51577856f2f0d99b`, binary sha256 `86ad731979b4e58f771b412ee822e2dee199814ea3a1a801144e04d32ede6d49`, staged 2026-12-01T04:13:45Z. Live is 2 commits behind origin/latest. |
| DB | live `ensemble_prod`, role `ensemble`, every session `default_transaction_read_only=on`. Credentials read per-variable from the live daemon's `/proc` environ (names + sha256 prefix only; values never printed). |
| FENCES HELD | read-only; SELECT-only DB; no evolve/resolve/skill_fix/skill_feedback calls; no pair resolutions; no switch flips; no promote; no live DB writes; no instance terminations; no venv/build. The canonical checkout was left untouched. |

---

## Executive summary

- **The brief's central premise is REFUTED: the BM25→embedding→LLM pipeline CANNOT serve a deactivated row.** The servability belt at `skill_injection_service.py:595` drops an explicit `is_active=False` before render, and its single call site (`:444`) is the entire BM25 protection. The actual carrier is **ONE BELT-LESS path — the explicit `load_skill` path** (`skill_injection_service.py:639-823`); the auto-load block is likewise belt-less but **LATENT** (`auto_load=false` on every served row — see §A2b).
- **Path 3 — explicit `load_skill` — carries no activeness check at all, and it is THE CONFIRMED CARRIER.** `inject_explicit_skill` (`skill_injection_service.py:639-823`) resolves the name with `generation` hard-coded to 0 (`skill_clone_service.py:180-184`, `:201-212`; `skill_injection_service.py:750`) and returns the row unchecked. Proof of absence: `awk 'NR>=639 && NR<=823'` over `skill_injection_service.py`, grepped for `filter_stale|_is_servable|is_active` → **zero matches**.
- **Path 4 — the auto-load block — is likewise unfiltered, but it is NOT the carrier today.** `auto_load=false` on all five served rows and `auto_load=true AND is_active=false` = **0 rows** ⇒ latent, blast radius 0. `context_messages.py` contains **zero** `is_active` reads in the entire file; `ensure_auto_load_skills_sync` (`skill_clone_service.py:225`, `:320-324`) resolves `generation=0` and the body is appended raw (`context_messages.py:2003-2013`). The `is_active`-filtering `get_auto_load_skills` (`repository.py:676-712`) is explicitly NOT used there (`context_messages.py:1873-1878`).
- **The "feedback-only" reading is DISJOINT from the deactivated population.** All **43** usage rows on the 5 deactivated skills carry `duration_seconds > 0` ⇒ the completion hook fired ⇒ the runtime had injected the body (`skill_metrics_service.py:384-412`). Feedback-only rows on the deactivated set: **0**. (The 5 feedback-only rows in the union census are all on `is_active=TRUE` + `status='ab_testing'` rows.)
- **The F3 attribution is a hard-coded daemon default, not the caller.** `skill_capture_observability.py:760-761` defaults `agent_id="skill-keeper"` (`:134`) and `instance_id="daemon:skill-capture-observability"` (`:139`); the F3 site passes **no** `agent_id` (`skill_job_dispatcher.py:1030-1041`). **Zero** keeper instances existed at either refusal moment (11 keeper instances ever, all `status='completed'`).
- **The real callers are identifiable.** Instance `03c7ce1d-70d1-42dd-81d6-2e2769749c7b` (agent `worker`) held the skill at 2026-12-01T06:17:08.770930 and filed its own anomaly 39 s later (06:17:47.798998); the 07:06:34 row belongs to instance `9b897510-ebdc-4185-a849-b8ad416ab207` (worker).
- **Why gen0 and not the active gen2:** both belt-less paths pin `generation=0`, so the gen-2 head is **structurally unreachable**; `_select_ab_variant` does **not** re-route — `status='inactive'` ≠ `'ab_testing'` takes the fast path (`:1052-1055`) which returns the row **unchanged**, and a NULL `ab_test_group` never enters the variant set at all (`:1051`). The row survives because *nothing* checks `is_active` — not because an A/B predicate selected it.
- **The body served under e724cc01 is a THIRD body.** `_refresh_from_template_sync` (`skill_clone_service.py:345-426`) overwrites `content` from the live bank template, admits `lineage_origin == 'bank_clone'` (`:392-395`) and **explicitly preserves** `status`/`is_active` (`:361-367`) ⇒ a deactivated row keeps receiving template refreshes. Any gen0-vs-gen2 body comparison is therefore **TEMPLATE vs EVOLUTION**, not two evolutions.
- **The Ruling-F dedupe is NOT the reason gen0 was picked.** `select_canonical_variant` (`skill_identity_dedupe.py:110-136`) keeps the **highest** generation (tie-break id ascending) ⇒ gen0 can never win on the BM25 path; and the dedupe does not touch the explicit path at all. Feature commit is `965a4c1e4` (2026-11-09 18:39:14); `0efdf106f` is only the v0.29.15 version bump that contains it (`git merge-base --is-ancestor 965a4c1e4 0efdf106f` → true).
- **"The keeper minted nothing ⇒ an admission guard refused it" is REFUTED.** `_check_fix_target_servable` **fails OPEN** for unknown targets by design (`skill_job_dispatcher.py:965-969`) ⇒ a job **was** minted and failed downstream. The sibling tool misses are a **FORM mismatch** — every read path is a predicate-free PK lookup (`repository.py:238-249`; `skill_evolution_service.py:2899`; `skill_metrics_service.py:1317`).
- **A second desync row exists, and it is the more dangerous one:** `f1f81682-66d8-407c-ad47-4e8856fc3920` has `is_active=FALSE` but `status='ACTIVE'` ⇒ a **status-only filter would SERVE it** (plus the pre-existing `c1e8694d` at `(f,'ab_testing')`).

---

## A. Which injection path served e724cc01, and from which source?

### A1 The five body-entry paths

| # | Path | Site | Filters `is_active`? | Filters `status`? | Verdict |
|---|---|---|---|---|---|
| 1 | BM25→embedding→LLM injection | `instance_messaging.py:4838` → `skill_identity_dedupe.py:303-334` → `skill_injection_service.py:375`, `:418-435` → `skill_search_service.py:578`, `:651`, `:1180`, `:1240-1245` → `repository.py:280-318` (`:306-307`) | **YES** — SQL `active_only=True` + in-memory belt `:595` | NO (SQL filters `is_active` only) | **FILTERED — cannot serve a deactivated row** |
| 2 | Same pipeline, second resolution site | `context_messages.py:2255` `_run_skill_search` → `:2297` `inject_skills_deduped` | **YES** (identical pipeline) | NO | **FILTERED** |
| 3 | **EXPLICIT `load_skill`** | parse `instance_messaging.py:4338-4346` (`:4345` parse_meta_tag, `:4346` extract_load_skill); call `instance_messaging.py:5059-5062` → `skill_injection_service.py:639` `inject_explicit_skill` (`:699-701` is_pf_address, `:715-737` file-canon STEP-0, `:740-760` Stage 1 resolve, `:742-746` clone_on_miss_sync, fallback `:750-752` `get_by_name(project_id, skill_name, 0)`, `:779` Stage 2, `:798` Stage 3) → `skill_clone_service.py:143` → `:180-184` `get_by_name(..., generation=0)` → `:201-212` | **NO** — proof of absence over `:639-823`: zero matches for `filter_stale\|_is_servable\|is_active` | **NO** — `get_by_name` (`repository.py:251-278`) has no `status` either | **BELT-LESS — THE CONFIRMED CARRIER** |
| 4 | **AUTO-LOAD block** | `context_messages.py:1964` `_build_auto_load_block` → `:1854` `_fetch_auto_load_skills` → `:1917-1921` `clone_service.ensure_auto_load_skills_sync` → `skill_clone_service.py:225` (`ensure_auto_load_skills_sync`) → `skill_bank_repository.py:311` `get_auto_load_by_agent` → `_clone_missing_templates_sync` ≈ `:290-343` → `:320-324` `get_by_name(..., generation=0)` → `:328-337` → `_refresh_from_template_sync` | **NO** — `grep -c "is_active" daemon/services/context_messages.py` = **0** (whole auto-load chain has zero `is_active` reads) | NO | **BELT-LESS — but NOT the carrier today (`auto_load=false` on all served rows); latent, blast radius 0 rows** |
| 5 | Project-file canon (`pf:`) | `skill_injection_service.py:700-703` is_pf_address → `:824` `_step0_pf_address` (FAIL-CLOSED, never touches the DB) → `:711-733` `_step0_resolve` → `:942` `_render_file_skill`; corpus fusion `skill_search_service.py:1323`; post-stage-3 DB/file twin dedupe `skill_injection_service.py:1123-1166` | N/A — no `skills` row involved | N/A | **FILE CARRIER — fail-closed away from the DB; cannot shadow a DB row** |
| 6 | `skill_view` listing surface | `skill_store_service.py:408-447` `view_skill` → `:436` `self._skill_repo.get(skill_id)` → `repository.py:238-249` `session.get(Skill, skill_id)` | **NO** | **NO** | **Serves the FULL `to_dict()` body of a deactivated row** |
| 7 | `skill_roster.py` | `skill_roster.py:91` manifest_path, `:176` derive_roster, `:229` parse_roster_manifest | N/A | N/A | **NOT a body-serving path** — a FILE-based roster manifest with zero repo/session/engine references |

Body render sites: `skill_injection_service.py:1351` `_format_injection` → `:1444-1449` `lines.append(content)`; auto-load raw append at `context_messages.py:2003-2013` (`_content = skill.content`).
`_build_auto_load_block` is called at `context_messages.py:2704` and `:2994`.

```mermaid
flowchart TD
    A["context assembly"] --> B["Path 1: BM25 -> embedding -> LLM<br/>FILTERED (belt)"]
    B --> C["search_bm25: SQL WHERE project_id only<br/>no is_active filter"]
    C --> D["_filter_stale_candidates (:444, only call site)"]
    D --> E["_is_servable_skill: belt drops<br/>explicit is_active=False (:595)"]
    E --> F["RENDERED BODY"]
    A --> G["Path 3: explicit load_skill meta-tag<br/>THE CONFIRMED CARRIER - NO FILTER"]
    G --> H["inject_explicit_skill (:639-823)<br/>zero is_active matches"]
    H --> I["clone_on_miss_sync: get_by_name generation=0<br/>no is_active read"]
    I --> F
    A --> J["Path 4: auto-load block<br/>LATENT - auto_load=false on served rows"]
    J --> K["_build_auto_load_block<br/>zero is_active reads in file"]
    K --> L["ensure_auto_load_skills_sync: get_by_name generation=0<br/>no is_active read"]
    L --> F
    A --> M["Path 5: pf: project-file canon"]
    M --> N["_step0_pf_address: fail-closed<br/>never touches the DB"]
    N --> O["_render_file_skill: reads disk,<br/>not a skills row"]
    P["skill_view"] --> Q["view_skill -> session.get(Skill, skill_id)<br/>no is_active filter"]
    Q --> R["serves full body of a deactivated row"]
```

### A2 Why no is_active filter excluded it — the belt is BM25-only

The belt exists, but it has **exactly one call site**. `_filter_stale_candidates` is invoked only from `skill_injection_service.py:444`; its body at `:513` routes through `:565`/`:572` to `_is_servable_skill` at `:579`, whose predicate at `:595` is `if getattr(skill, "is_active", None) is False: return False`.

- **Explicit-False-only by design** (`:591-594`): a duck-typed candidate that does **not** carry the attribute is **not** treated as inactive ⇒ the predicate structurally cannot police the project-file corpus at all.
- Declared-disposition predicate at `:598-606` (source `skill_deactivation_manifest.py:85-95`); R1 open-A/B shadow.
- The explicit path (`inject_explicit_skill`, `:639-823`) and the auto-load path (`ensure_auto_load_skills_sync`) have **no equivalent**, and the explicit path's guard manifest is also not consulted there.

**Important refinement from the second code lane.** `SkillRepository.search_bm25` (`repository.py:735`) has WHERE **only** `(project_id == :pid) | (project_id.is_(None))` at `:789-792` — **no `is_active` filter** — and it reads `skill.content` into the BM25 doc text at `:801`. Consequences:

1. Deactivated bodies sit in the tokenized corpus of **every** query (cost + leak surface).
2. The in-memory belt at `:595` is the BM25 path's **only** protection, and its single call site (`:444`) is the entire BM25 protection.
3. `_is_servable_name` (`:635-637`) returns **True** when **no** active variant exists ⇒ the **name** of an all-deactivated family is still advertised (name leak, not body leak).

**A2b — THE CARRIER IS THE EXPLICIT `load_skill` PATH, NOT AUTO-LOAD (closure leg, 2026-12-02).**

- **BM25 is ALSO not the carrier:** the E4.3 belt **IS in live v0.32.1** (commit `856d9637b`, 2026-11-09). So of the **three** candidate carriers, only **ONE** is live — the explicit path.
- **`auto_load` is FALSE on all five census skills** (`357d3c12`, `e724cc01`, `4574aebc`, `0614b7aa`, `e6a7c0e7`) and on the ACTIVE gen2 `86e6ee2f`; **`auto_load=true AND is_active=false` = 0 rows** ⇒ the auto-load servability gap is **LATENT with blast radius ZERO rows today**.
- **Corroborating evidence:** all five served rows are **GENERATION 0** (exactly what the belt-less lookups pin); recipients are **worker/tester**; `357d3c12`'s usage rows carry a **NULL `ab_test_group`**; the ACTIVE gen2 `86e6ee2f` got **0 loads in 24h (7 all-time)**.
- **Consequence:** the **E-6 resolution machinery IS working** (git-commit resolved: gen2 active, `ab_test_group` cleared, losers inactive) while the **explicit path BYPASSES it**.
- **What is actually live:** E4.3 (`856d9637b`, 2026-11-09), D2a (`80615432d`, 2026-11-17), F2 (`7077bfba1`, 2026-11-26), F3 (`126f34356`, 2026-11-27) are **ALL in origin/latest AND in live v0.32.1**.

### A3 is_active vs status: which column each site reads

| Site | Column(s) consulted | Note |
|---|---|---|
| `repository.py:306-307` (`list(active_only=True)`) | `is_active == True` **only** | `status` never read on the list path |
| `skill_injection_service.py:595` (belt) | `is_active` — **explicit `False` only** | a NULL/absent attribute is admitted |
| `skill_injection_service.py:1080-1086` (A/B variant filter) | **both** — `status in _ACTIVE_AB_STATUSES` (`{"active","ab_testing"}`, `:144`) **AND** `bool(is_active)` | the only site that consults both |
| `skill_injection_service.py:1088-1092` (A/B fallback) | **neither** | returns the INPUT row unchecked when `len(active_variants) < 2` |
| `skill_job_dispatcher.py:981-1003` (F3 gate) | `is_active` **only** | `status` is never consulted for the decision (echoed at `:1007`); an explicit `is_active IS NULL` is falsy ⇒ **REFUSED** |
| `repository.py:391-404` (`deactivate`) | writes **both** (`is_active=False`, `status='inactive'`) | does **not** reset traffic counters |
| `repository.py:306-307` vs `skill_store_service.py:270-271` / `routers/skills.py:537-540` | doc defect — docs claim `status='active'`, code filters `is_active` | see §H |

### A4 skill_list: the real query, and the third listing path

`skill_tools.py:987-991` → `repository.py:280-318` `list()`. The real query is: **project scope (project bucket + global bucket) + optional category**, with `ORDER BY created_at DESC` (`:313`) and `LIMIT` (`:315`, `:317`); `skill_list` hard-codes **limit=100** (`skill_tools.py:988`).

- **106** = 100 project rows (truncated — 410 newer project rows exist) + 6 global. The total is now **506**; **490** was the same total at the reporter's measurement.
- `git-commit` appearing in **neither** list is a **truncation** artefact, not deactivation: at limit=1000 all three `git-commit` rows appear, **including the ACTIVE gen2**.
- **The third listing path** is `skill_view` (`skill_store_service.py:408-447` → `repository.py:238-249` `session.get`) — the only listing surface with **no** predicates, hence the only one that can display a deactivated row's body.

### A5 The `pf:` token — what it really is

`pf:` is **real and specific**:

- `ADDRESS_PREFIX = "pf:"` at `daemon/services/project_skill_source/model.py:67`; `PSEUDO_ID_PREFIX = "pf-"` at `:65`; `mint_pseudo_id = sha256(root_path|project_id|namespace|name)[:16]`.
- Consumed at `skill_injection_service.py:700-703`, `skill_tools.py:1158-1160`/`:1161`, `skill_identity_dedupe.py:355`.
- A `pf:` id is a **project-FILE skill ADDRESS**, never a `skills`-row id. It is **fail-closed** away from the DB (`:824` `_step0_pf_address` never touches the DB) ⇒ it **cannot shadow a DB row**, and it **never** lands in `skill_usage_records` (`skill_metrics_service.py:1022` → `:1023-1027` logs and returns 0).
- The **canon layout** is `<root>/.agents/<ns>/skills/<name>/` (`project_skill_source/manifest.py:205-230`) — a **different species** from the skill-bank seed layout `agents/<agent>/skills-template/*.md` (`skill_seed_service.py:236`, `:348`).

---

## B. Ruling-F injection identity dedupe

### B1 What it dedupes on and where it is installed

- Module `daemon/services/skill_identity_dedupe.py` (434 lines). Feature commit **`965a4c1e4`** — "feat(skill): add the F injection gate — roster manifest, identity dedupe, budget proof" (2026-11-09 18:39:14). `0efdf106f` is only the v0.29.15 version-bump commit that **contains** it (verified: `git merge-base --is-ancestor 965a4c1e4 0efdf106f` → true). *(One lane could not re-confirm the SHA from its own greps; the other verified it directly — record the verified one.)*
- **Identity key:** `skill_identity_key` `:73-91` → the **PAIR `(name, project_id)`** — **not** the skill id, **not** the lineage (`:83-87` explains every project gets its own `bank_clone` gen-0 row, so cross-project same-name rows are different identities).
- **Installed at:** `install_identity_dedupe` `:256-301` replaces `service._search_service` with `_IdentityDedupingSearchProxy` (`:233-254`), whose `search` (`:245-250`) calls `dedupe_search_results` (`:201-229`), which collapses **only** the `injected` list (`:210-215` — `low_match` carries no row so has no identity), then `dedupe_injected_entries` (`:139-198`) groups by identity and keeps the canonical member **in the slot of the first member** (order-stable).
- **Two resolution sites** route through `inject_skills_deduped` (`:303-347`): `instance_messaging.py:4838` and `context_messages.py:2297`. The proxy is installed lazily by `inject_skills_deduped` (`:341`). The **REST search route and the `skill_search` tool hold their OWN reference and are untouched** (docstring `:24-27`).
- **Rendered-form sibling:** `skill_identity_dedupe.py:371-434` `strip_duplicate_skill_sections` (by rendered id / normalised `pf:<ns>:<name>`→name at `:355` / name, vs auto-load ids+names), wired at `context_messages.py:2098-2105` (`turn1_skill_dedup_enabled`).
- `install_identity_dedupe` is imported at `instance_messaging.py:45` and `context_messages.py:72-75`; the explicit path calls `inject_explicit_skill` **DIRECTLY** at `instance_messaging.py:5059-5062`, so it **never passes through `inject_skills_deduped`**.

### B2 Does it cover bank_clone roots?

**YES** — the key's docstring names the per-project `bank_clone` gen-0 rows (`:83-87`). **But** a root only survives if it is the **highest generation in its group**; a surviving root is then handed to the belt and dropped at `:595` if `is_active=False`.

⇒ **It is NOT the reason gen0 was picked.** On the BM25 path the order is: search (unfiltered at the SQL level) → dedupe (highest gen) → `:595` belt → A/B. **gen0 can never win on the BM25 path.** The dedupe also **does not touch the explicit path** (no search involved).

### B3 Which member does it keep?

`variant_generation` `:95-107` + `select_canonical_variant` `:110-136` →

```
min(variants, key=lambda s: (-variant_generation(s), str(getattr(s, "id", "") or "")))
```

= **HIGHEST generation wins**, tie-break **id lexicographically ASCENDING**. Explicitly **not** timestamp-based (docstring `:14-21`).

### B4 Why gen0 and not the active gen2 — the mechanism

Both belt-less paths pin `generation=0` **hardcoded** in the name lookup (`skill_clone_service.py:180-184` and `:320-324`; `skill_injection_service.py:750`), so the **gen-2 head is STRUCTURALLY UNREACHABLE** by them, and the returned row is returned **without any activeness check**.

`_select_ab_variant` does **not** re-route:

- `e724cc01`'s `status='inactive'` ≠ `'ab_testing'` takes the **fast path** (`:1052-1055`) which returns the row **UNCHANGED**;
- a row with `ab_test_group` **NULL** (`86e6ee2f`) never enters the variant set at all (`:1051` `if not ab_group … return skill`).

⇒ The row survives because **NOTHING on the explicit/auto-load path checks `is_active`** — **not** because an A/B predicate selected it.

```mermaid
flowchart LR
    P0["explicit load_skill / auto-load"] --> G["get_by_name(project_id, name, generation=0)<br/>hardcoded: skill_clone_service.py:180-184, :320-324<br/>skill_injection_service.py:750"]
    G --> R0["gen-0 bank_clone row returned<br/>NO is_active check"]
    R0 --> AB["_select_ab_variant (:1015)"]
    AB --> FP["status inactive != ab_testing<br/>FAST PATH (:1052-1055)<br/>returns row UNCHANGED"]
    FP --> OUT["gen-0 body rendered<br/>while the gen-2 head is active"]
    AB --> NULL["ab_test_group NULL<br/>never enters variant set (:1051)"]
    NULL --> OUT
```

**Additional finding (not in the brief) — the served body is a THIRD body.** `_refresh_from_template_sync` (`skill_clone_service.py:345-426`) **overwrites** `content` from the live bank template; its lineage guard (`:392-395`) admits `lineage_origin == 'bank_clone'` (`e724cc01` ✓) and **rejects** `'evolved'` (`86e6ee2f` ✗); and the refresh **explicitly preserves** `status`/`is_active` (`:361-367` excludes them from the write set). So **a deactivated row keeps receiving template content refreshes** — the served body is **TEMPLATE**, distinct from both the archived gen-0 body and the evolved gen-2 body. Any gen0-vs-gen2 body comparison is therefore comparing **TEMPLATE vs EVOLUTION**, not two evolutions.

**Also:** `SkillRepository.deactivate` (`repository.py:391-404`) sets `is_active=False`, `status='inactive'` and does **not** reset the traffic counters ⇒ `197/186` on `e724cc01` is its **LIFETIME** count, consistent with it having been the active row before 2026-11-21. **Lifetime counters alone do NOT prove post-deactivation serving.**

---

## C. The sibling lookup-vs-store disagreements

### C1 The lookup-mechanism map

| Surface | Entry | Lookup | Predicates applied | `pf:` handling |
|---|---|---|---|---|
| `skill_view` | `skill_tools.py:1150`; `:1158-1160` pf branch → `:564-594` `_resolve_pf_scope` → `:1177` `file_source.lookup_explicit(skill_id, pid)` | **DISK** (pf branch) | none | resolves |
| `skill_view` (DB branch) | `skill_tools.py:1203-1205` → `skill_store_service.py:408`/`:436` → `repository.py:238-249` `session.get(Skill, skill_id)` | **PK lookup** | **ZERO** — no project scope, no `agent_id`, no `status`, no `is_active`, no lineage, no owner | n/a |
| `skill_get_metrics` | `skill_evolution_tools.py:521`; `:530-531` **REFUSES** `pf:`-shaped ids (`_pf_refusal`); `:532-538` `_invoke_service(manager, "_skill_evolution_service", "get_skill_metrics", skill_id)` → `skill_evolution_service.py:2883` → `:2899` `skill = await asyncio.to_thread(self._skill_repo.get, skill_id)` → `:2900-2901` `{"found": False}` on miss | **PK lookup** | **ZERO** | **refuses** |
| on-miss insert | `skill_metrics_service.py:1321` (inside `_do_feedback`, nested in `record_feedback` def `:1100`) | `usage_repo.get_latest_for_skill_instance(skill_id, instance_id)`; on `record is None` → `:1317` `skill = self.skill_repo.get(skill_id)` → on `skill is None` → `logger.warning("… skill row not found for on-miss insert: id={skill_id}")` → `:1322` `return None` | — | on a **skill-row** miss it **INSERTS NOTHING**; the "on-miss insert" is of the **USAGE RECORD** and happens only **after** the skill row is found (`:1330+`) | — |
| keeper's `skill_fix` guard order | `skill_job_dispatcher.py:1088` `enqueue_evolution` | see §E2 | — | — |

Notes:

- The `id` column is **TEXT** for portability (`models.py:106`) ⇒ **exact string equality**, no coercion. **No prefix/alias normalisation exists anywhere.**
- `skill_get_metrics` and `skill_view` use the **same repo instance** (`manager.py:2248` creates one `self._skill_repo`, injected into `SkillStoreService` `:2778` and `SkillEvolutionService` `:2980`).
- **ASYMMETRY (new):** `skill_get_metrics` has **no pf branch** — a file skill is **REFUSED** there while `skill_view(pf:…)` **RESOLVES** ⇒ a file skill is permanently unviewable-by-metrics. `skill_fix` hard-refuses `pf:` (`skill_tools.py:1460-1461`) while `skill_feedback` routes `pf:` to `project_skill_usage_records` (`:1903-1911`). **FOUR surfaces, FOUR policies.**

**Which guard fires for an unviewable-but-existing target: NONE.** `_check_fix_target_servable` does `reader = repo.get` (`:922`), and on a miss: `:965-969` `if skill is None:` with the comment *"Unknown target: NOT this gate's refusal — the downstream flow already handles a missing skill id (the keeper job fails loudly on read; the service raises ValueError)."* → `return None` (**FAIL-OPEN, BY DESIGN**). So a non-PK id **passes admission untouched**, a `skill_evolution` job **IS minted**, the keeper picks it up, `skill_view`/`skill_get_metrics` return `found=false`, the keeper cannot load the target, and it **mints nothing**. ⇒ **"the keeper minted nothing" is NOT evidence of an admission guard** — Sibling A's outcome is explained by the **id-FORM mechanism alone.** (Also `:994-1019` records `servability_gate_degraded` when the attribute is absent.)

**The three derivable causes of a miss at `:1321`** (F7, 2026-11-26) — preceding name resolution at `:1200` `usage_project_id = project_id or ""`; `:1249` `get(raw_skill_ref)` → else `:1253` `get_by_name(usage_project_id, raw, generation=0)` → else, **only if** `project_id is None`, `:1267` `get_by_name(None, raw, 0)`:

1. **FORM** — the ref is neither a PK nor a gen-0 name (prefix / `pf:` address / pseudo-id / bank id) ⇒ `skill_id` stays the raw ref ⇒ `get()` misses.
2. **SCOPE** — the ref is a name but the caller's project is `None`/`""` while the row is project-scoped (`Skill.project_id == ""` misses; the compat retry queries `project_id IS NULL`, which **also** misses a project-scoped row) ⇒ a name lookup from a scope-less caller can **never** find a project-scoped row.
3. **GENERATION** — `get_by_name(..., generation=0)` is **gen-0-only** ⇒ an evolved gen-1 row is unreachable **BY NAME**.

### C2 One mechanism or several?

| Suspect mechanism | Present at `skill_view` | Present at `skill_get_metrics` | Present at the on-miss insert | Present at the F3 admission gate | Verdict |
|---|---|---|---|---|---|
| Project-scope filter | **ABSENT** | **ABSENT** | partial (name fallback only) | **ABSENT** (PK only, `:947`) | REFUTED |
| `status` filter | **ABSENT** | **ABSENT** | **ABSENT** | **ABSENT** (echoed only, `:1007`) | REFUTED |
| `lineage` / family filter | **ABSENT** | **ABSENT** | **ABSENT** | **ABSENT** | REFUTED |
| `owner` / `agent_id` filter | **ABSENT** | **ABSENT** | **ABSENT** | **ABSENT** | REFUTED |
| `is_active` filter | **ABSENT** | **ABSENT** | **ABSENT** | present but **fail-open** on miss (`:965-969`) | REFUTED as the cause |
| **FORM mismatch** (passed value ≠ the PK) | **present** | **present** | **present** | n/a | **CONFIRMED — the mechanism** |
| **NAME scope/generation ambiguity** | n/a (PK path) | n/a (PK path) | **present** (fallback only) | n/a | second failure mode |

**VERDICT: ONE mechanism class, two failure modes** — **M1 FORM MISMATCH** (the value reaching the reader is not the PK; identical at all three sites) and **M2 NAME SCOPE/GENERATION AMBIGUITY** (only at `record_feedback`'s fallback). The brief's implicit hypothesis (a scope/status/lineage/owner filter) is **REFUTED BY CODE**: every one of those suspects is **ABSENT**.

### C3 The stale-anchor hypothesis — tested

- The **DB branch reads NO FILES** (`session.get`) ⇒ a stale tree **CANNOT** explain a `found=false` on a UUID lookup.
- The **pf branch DOES read disk**, and its root **IS** the stale tree: `_resolve_pf_scope` (`skill_tools.py:564-594`) → `ProjectSkillSourceService.resolve_active_project` → `_resolve_roots` (`project_skill_source/service.py:341-391`) `:364` `main_dir = getattr(project, "main_directory", None)` → `:373` `roots.append(os.path.realpath(main_dir))`; `discover_skill_dirs` (`project_skill_source/manifest.py:205-230`) is a **depth-exact** scan of `<root>/.agents/<ns>/skills/<name>/`. For project `83da04de`, `main_directory = /home/nea/ensemble-src` — the **detached stale checkout** ⇒ a pf canon present only at origin/latest is **INVISIBLE**, and a pf lookup legitimately returns `found=false` while a DB row exists. **The branch is decided entirely by the id's PREFIX.**
- **CANON-FILE SEARCH:** exactly one hit for the three names — `agents/blueprinter/skills-template/explore-for-incremental.md` (present in both trees). **NO** file for `mutation-prove-pin-teeth-readonly-worktree` or `blueprint-content-and-anchor-verification`. **IMPORTANT:** that hit is a **DIFFERENT SPECIES** — `agents/<agent>/skills-template/*.md` seeds `skill_bank` (`skill_seed_service.py:236` *"Seeds skill_bank from agents/\*/skill-set.{yaml,md} + skills-template/"*, `:348`), whereas the pf canon layout is `<root>/.agents/<ns>/skills/<name>/` (`manifest.py:205-230`). The only real pf canons in either tree are **five dirs under `.agents/tester/skills/`**. ⇒ for these three names **NO pf canon exists**.

### C4 `pf:` — found, and what it means

See §A5 for the full definition. The decisive properties for this diagnosis: `pf:` is a **project-FILE ADDRESS**, it is **fail-closed away from the DB** so it **cannot shadow a DB row**, and it **never** lands in `skill_usage_records`. The `pf:` branch is therefore **not** a carrier of a `skills`-row body, but it **is** a candidate explanation for a *pf-shaped* `found=false` — a distinct failure mode from M1/M2, decided by the **prefix** of the id.

---

## D. Blast-radius census

### D1 Connection receipt + schema as measured

- `current_database()=ensemble_prod`, `current_user=ensemble`, `SHOW default_transaction_read_only = on`.
- Daemon unit `ensemble-main.service`, MainPID `1644234`, direct child PID `1644393` = `/home/nea/agents-ensemble/current/ensemble-prod`.
- Credentials read **per-variable** from `/proc/1644393/environ`; **names + sha256 prefix(16) + length only**; `DATABASE_URL`/`PGPASSWORD`/`PG*` **ABSENT**.
- **`skills` schema — 21 columns:** `id, project_id, name, description, content, category, is_active, status, lineage_origin, generation, ab_test_group, auto_load, source_skill_bank_id, total_selections, total_applied, total_completions, total_fallbacks, consecutive_failures, created_at, updated_at, last_used_at`.
  - **NO `agent_id` column** (`agent_id` exists only on `SkillUsageRecord` `models.py:391` and `SkillBankItem` `:765`).
  - `created_at`/`updated_at` are **VARCHAR** holding ISO-8601 strings; **4 of 941** `updated_at` values use **SQL-space, not ISO-T** (one of them is `cf078f85`, the git-commit gen1 whose deactivation timestamp **is** the A/B-resolution instant) ⇒ lexical ordering mis-orders those 4.
- **`skill_usage_records` — 19 columns:** `id, skill_id, project_id, instance_id, agent_id, task_message, selected, applied, task_succeeded, iterations, duration_seconds, fallback, feedback_applied, feedback_note, created_at, ab_test_group, superseded, feedback_usefulness, feedback_improvement`. All **14,340** rows ISO-T ⇒ string and cast comparison agree.
- A sibling table **`project_skill_usage_records`** (15 cols) exists and is **EMPTY (0 rows)** — the `pf:` lane is unused; **100%** of traffic is in `skill_usage_records`.
- **TOTALS** (snapshot 2026-12-01 23:02:14.824141+00): `skills` rows **941**; `is_active=false` **79**; `status<>'active'` **129**; union **130**.

### D2 The census table (the 5 skills / 43 usage rows)

Deactivated (`is_active=false`) **AND** used in the rolling 24h = **5 skills / 43 usage rows**.

| skill_id | name | project | lineage_origin | gen | ab_test_group | sel/appl | usage_24h | fb_true | completion_hook_fired | agents |
|---|---|---|---|---|---|---|---|---|---|---|
| `357d3c12-997f-41d2-b544-dd9b65aa9a77` | test-pack-execution | 83da04de | bank_clone | 0 | NULL | 2302/2182 | 26 | 20 | 26 | worker |
| `e724cc01-f850-4db3-bf05-04f3a1db8755` | git-commit | 83da04de | bank_clone | 0 | b37b9f0e… | 197/186 | 7 | 7 | 7 | worker |
| `4574aebc-f1b1-4cdf-a40a-fe28f0720fe5` | test-pack-execution | 54debc61 | bank_clone | 0 | 02844086… | 191/186 | 6 | 6 | 6 | worker |
| `0614b7aa-7a02-4e5a-b413-f1f461ec04ce` | council-readonly-evidence-gathering-protocol | 83da04de | imported | 0 | 92b1af9e… | 5/3 | 2 | 1 | 2 | worker |
| `e6a7c0e7-6bcb-42f3-9c7a-b333fbb658ae` | fe-ship-gate-tsc-vitest-vite | 54debc61 | imported | 0 | f3639bb1… | 3/3 | 2 | 2 | 2 | worker |

- **Totals: 43 usage rows / 36 `feedback_applied=true`.**
- Breakdown: **39** on 3 `bank_clone` roots (26+7+6) + **4** on 2 `imported` roots (2+2) = 43. **All by workers.**
- `4574aebc` is in project **54debc61**, **NOT** 83da04de.
- **Row count is 42 vs 43 depending on the window boundary** — `created_at` is a **varchar**; a cast/boundary difference. **Immaterial to the verdict.**

### D3 The split — injection-served vs feedback-only, and how it was derived

**Why `applied` is NOT a valid injection signal.** `SkillRepository.update_feedback` (`repository.py:1480-1485`) **mirrors** `feedback_applied=True` onto `applied=True` (*"The record is created with applied=False at insertion time (we don't know yet if the skill was actually used); worker feedback is the confirmation signal."*). Measured: `applied=true AND feedback_applied=true` = **8493**; `applied=true AND feedback_applied NOT true` = **6**; `feedback_applied=true AND applied=false` = **0**; `selected=true, applied=false, feedback_applied=NULL` = **5227**. `selected=true` is also **non-discriminating** — **BOTH** write paths set it.

**The VALID discriminator is the completion hook.** `SkillMetricsService.record_task_completion` (`skill_metrics_service.py:384-412`) reads `last_injected_skill_ids` from the instance metadata and **no-ops** if the key is missing/empty ⇒ it records usage **only** for skills the runtime actually injected into that instance, and writes `iterations`/`duration_seconds`/`task_succeeded`. The on-miss feedback insert (`:1327`) writes `iterations=0, duration_seconds=0, task_succeeded=False`.

**SPLIT RULE:**

- `duration_seconds > 0` (or `task_succeeded = true`) ⇒ completion hook fired ⇒ the skill was in `last_injected_skill_ids` ⇒ **INJECTION SERVED THE BODY**.
- `duration_seconds = 0 AND task_succeeded = false AND feedback_applied = true` ⇒ on-miss feedback insert, completion hook never fired ⇒ **FEEDBACK-ONLY** shape.

**RESULT:**

| Population | Skills | Usage rows | Injection-served | Feedback-only |
|---|---|---|---|---|
| `is_active = false` (N_total_inactive = 79) | **5** | **43** | **43 (100%)** — all 5 skills | **0 (0%)** |
| Union (`is_active=false OR status<>'active'`), N = 130 | 15 | 70 | **65** | **5** — all on `is_active=TRUE` `ab_testing` rows (`78e95935`, `108c0e9e`, `06478457`, `ea2545b6`, `749c6d31`) |

**CAVEATS:**

1. `duration_seconds=0` is **consistent-with** feedback-only, but an injected-then-terminated-before-completion task would also show 0; this does **not** touch the headline because **all 43** rows on the 5 deactivated skills have `duration_seconds > 0`.
2. The injection receipt itself (`instances.metadata->'last_injected_skill_ids'`) is **NOT** usable as a post-hoc census discriminator — the completion hook **CLEARS** it (step 3 of the same method), and only **1 of 69** census instances still carries the key. **The durable proof is the usage-row shape.** **The receipt has THREE writers** (constant `INJECTED_SKILLS_METADATA_KEY`, `skill_metrics_service.py:105`): `instance_messaging.py:175-200` (read-merge-write **DEDUP-MERGE** helper — *"No filtering is applied here"*), `:5149-5153` (**REPLACE** writer inside `_finalize_and_replace` — the explicit `<meta> load_skill` path; dropped ids → `explicitly_replaced_ids`), and `:5486-5511` (auto-load merge). Reader/clear: `skill_metrics_service.py:384-412`. **Only the BM25 path's write is filter-aware.**

**WINDOW BOUNDS.** The brief's stated window `[2026-11-30T23:35:00Z, 2026-12-01T12:35:00Z]` yields **6** rows on `e724cc01`, **not 7** — the 7th is at `2026-12-01T12:35:30.208685Z`, **30 s past** the stated end (and matches `skills.last_used_at = 12:35:30.271852`). The rolling 24h window used for all census figures is `[2026-11-30T22:52:13.258985+00, 2026-12-01T22:52:13.258985+00]`.

### D4 The (is_active, status) crosstab and the desync rows

**CROSSTAB** (total 941):

| `is_active` \ `status` | active | ab_testing | inactive | total |
|---|---|---|---|---|
| **TRUE** | 811 | 51 | 0 | 862 |
| **FALSE** | **1** | **1** | 77 | 79 |
| **total** | 812 | 52 | 77 | 941 |

- **The KNOWN desync row still exists:** `c1e8694d-c33f-4e21-9394-6ef72576ed5b` (`staged-binary-boot-smoke`, 83da04de, `is_active=false`, `status='ab_testing'`, `lineage_origin=imported`, gen 0, `ab_test_group=dcaca9a1-2336-4bba-9c5a-a8c9444d6d85`, created 2026-10-20T00:42:23.735487, updated 2026-10-21T10:50:48.591603) — usage **0** in 24h, **6** all-time.
- **NEW, and the opposite and arguably MORE dangerous:** `f1f81682-66d8-407c-ad47-4e8856fc3920` (`pinned-clone-for-contaminated-gate-reruns`, 83da04de, `is_active=FALSE` but `status='ACTIVE'`, `lineage_origin=evolved`, gen 1, `ab_test_group=NULL`, created 2026-11-17T11:16:59.669030, updated 2026-11-22T05:27:17.380896) — usage **1** row, **1** in 24h. **A status-only filter would SERVE this row; an `is_active` filter correctly drops it.**

### D5 The SQL to reproduce it

```sql
WITH win AS (SELECT now() - interval '24 hours' lo, now() hi)
SELECT s.id, s.name, s.project_id, s.is_active, s.status, s.lineage_origin,
       s.generation, s.ab_test_group, s.total_selections, s.total_applied,
       count(u.id) AS usage_24h,
       count(u.id) FILTER (WHERE u.feedback_applied)      AS fb_true,
       count(u.id) FILTER (WHERE u.duration_seconds > 0) AS completion_hook_fired,
       count(u.id) FILTER (WHERE u.duration_seconds = 0 AND u.task_succeeded = false) AS feedback_only_shape,
       string_agg(DISTINCT u.agent_id, ',')               AS agents
FROM skills s
JOIN skill_usage_records u ON u.skill_id = s.id
CROSS JOIN win w
WHERE (s.is_active = false OR s.status <> 'active')
  AND u.created_at::timestamptz >= w.lo
  AND u.created_at::timestamptz <= w.hi
GROUP BY 1,2,3,4,5,6,7,8,9,10
ORDER BY usage_24h DESC;
```

And the **reach-predicate** (deactivated AND still servable), which uses `generation=0` because **THAT** is what the belt-less paths pin:

```sql
SELECT s.id, s.project_id, s.name, s.generation, s.status, s.lineage_origin,
       s.ab_test_group, s.auto_load, s.source_skill_bank_id,
       CASE WHEN s.generation = 0
            THEN 'gen0 name lookup (explicit load_skill + auto-load): NO is_active filter'
            ELSE 'bm25 pool (search_bm25 has no is_active filter)' END AS reach_path
FROM skills s
WHERE s.is_active IS NOT TRUE
  AND (s.generation = 0 OR s.project_id = '83da04de-a410-4fb5-9e92-251a99d28a52' OR s.project_id IS NULL)
ORDER BY s.name, s.generation;
```

*(Credentials redacted; connect as role `ensemble` against `ensemble_prod` with `default_transaction_read_only=on`.)*

---

## E. The F3 refusal, its attribution, and the servable-head proposal

### E1 The refusal template and the exact predicate

**Origin.** The refusal originates in the `skill_fix` **TOOL** (`skill_tools.py:1426`, `:1477-1487`; caught structurally at `:1474-1476`) calling `SkillJobDispatcher.dispatch_fix` (`:1463`) → `enqueue_evolution` (`skill_job_dispatcher.py:1088`, `:1463-1520`).

**Exact predicate** (`skill_job_dispatcher.py:981-1003`): refuse **iff** the row **HAS** an `is_active` attribute **and** it is falsy.

```
is_active_value = getattr(skill, "is_active", _MISSING)
```

- **predicate (`:981`)**: the attribute is **present-and-falsy** ⇒ **REFUSE**; `:1002-1003` truthy ⇒ **ADMIT**; `status` is **informational only** (echoed at `:1007`);
- attribute **MISSING** ⇒ **DEGRADED leg** (`:982-1001`): warn + `servability_gate_degraded` with `degraded_reason="missing_is_active_attribute"` + **ADMIT**.

An explicit `is_active IS NULL` is falsy ⇒ **REFUSED**. The row is read by **PRIMARY KEY ONLY** (`repo.get` at `:947`) — no lineage/family resolution. **Execution-time backstop** with the same `non_servable_target` reason: `skill_evolution_service.py:1015-1042`.

**Exact refusal template** (`skill_job_dispatcher.py:1007-1012`; the observability block is `:1016-1043` — the string is **NOT** at `:1020-1032`):

```
f"refused: non-servable target — skill {short_id} is NOT "
f"servable (is_active=False, status={status!r}). The "
"evolution lane does not admit FIX jobs against a "
"deactivated skill. NO skill-keeper job was created."
```

where `short_id = _short_skill_id(skill_id) = skill_id[:8]` (`:94-100`).

**Tool-level envelope** (`skill_tools.py:1647-1663`) also does **not** name a servable head:

> ⛔ NOT dispatched: the target skill is NOT SERVABLE (it was deactivated — is_active=False; reason={non_servable_refusal.reason}). The evolution lane refuses FIX admissions against a deactivated skill — NO skill-keeper job was created and NOTHING will be picked up. If the skill should be fixable, re-activate it first.

⇒ **NO re-route capability exists today.** The message names only the truncated id, the `is_active` flag and the `status` string — **no family member, no head id, no generation.** The message **IS asserted by tests** (the burst-cap sibling pins the `refused: ` prefix; the F3 prefix `refused: non-servable target` is likewise asserted) ⇒ a `servable_head=` addition must be **APPENDED, not substituted**.

### E2 The guard order

`enqueue_evolution` (`skill_job_dispatcher.py:1088`), **in CODE order** (the docstring lists cooldown as #2, but the code runs servability FIRST):

| # | Guard | Site | Behaviour |
|---|---|---|---|
| 1 | Lane-off `_resolve_evolution_enabled` | `:1170` (return `None` `:1199`) | returns `None` (token `evolution_lane_off`) |
| — | `cooldown_key` computed | `:1203` | (input to the cooldown guard) |
| 2 | **F3 target servability** | `:1216-1221` | **RAISES** `SkillNonServableTargetRefused` (reason `non_servable_target`) |
| 3 | RAM FIX cooldown (`fix_cooldown`, 1800s) | `:1223-1240` | returns `None` (token `fix_cooldown`) |
| 4 | Durable FIX burst cap (3/24h) | `:1273-1274` | **RAISES** `SkillFixBurstCapRefused` |
| — | Idempotency key `skill_fix:<project>:<skill_id>` | rides the **enqueue** | **NOT a pre-guard** — it collapses onto the live job |

**Which guard fires for an unviewable-but-existing target: NONE** — see §C1 (`:965-969`, fail-open by design).

### E3 The attribution — where `agent_id=skill-keeper` comes from

The anomaly rows are **DAEMON-AUTHORED**:

- `skill_capture_observability.py:134` `SKILL_KEEPER_AGENT_ID = "skill-keeper"`;
- `:139` `DAEMON_REPORTER_INSTANCE_ID = "daemon:skill-capture-observability"` — comment: *"Synthetic instance id for DAEMON-AUTHORED anomaly rows. The anomaly service requires a non-empty instance id; a daemon-side report has no instance of its own, so it names its own surface."*;
- `:760-761` `emit_lane_anomaly(..., agent_id: str = SKILL_KEEPER_AGENT_ID, instance_id: str = DAEMON_REPORTER_INSTANCE_ID, ...)` — **HARD-CODED DEFAULTS**;
- `:779` docstring *"instance_id: The reporting instance id (synthetic for daemon rows)"*.

The F3 site calls `emit_lane_anomaly` at `skill_job_dispatcher.py:1030-1041` and passes **NO `agent_id`** ⇒ the defaults apply. Also `:662` — **every** job the dispatcher mints is enqueued with `agent_id=SKILL_KEEPER_AGENT_ID` (`:287`), so *"skill-keeper"* is the **LANE's** identity throughout, **not** evidence a keeper instance existed.

**The three refusal anomaly rows** (`anomaly_reports`):

| anomaly id | timestamp | agent_id | instance_id | category | severity | job_id | target |
|---|---|---|---|---|---|---|---|
| `59a45aa1-641b-41a8-b0b8-497f5ec06b15` | 2026-12-01T06:17:09.233882Z | skill-keeper | daemon:skill-capture-observability | tool-failure | minor | NULL | e724cc01 |
| `e3322e6e-bd37-4ad1-b48c-8b13e5a7c20e` | 2026-12-01T07:06:48.617456Z | skill-keeper | daemon:skill-capture-observability | tool-failure | minor | NULL | e724cc01 |
| `427948a6-32a2-41f8-bf72-3be5c4d6c5c9` | 2026-12-01T17:35:29.304018Z | skill-keeper | daemon:skill-capture-observability | tool-failure | minor | NULL | e6a7c0e7 |

**Journal corroboration** (`journalctl -u ensemble-main.service --since "2026-12-01 00:00"`, read-only): 6 lines, **two per refusal** — *"SkillJobDispatcher.enqueue_evolution: refused: non-servable target — skill e724cc01 …"* and *"skill_fix non-servable target refused for skill e724cc01-f850-…"*.

**KEEPER-ALIVE CHECK.** All skill-keeper instances ever = **11** rows, **all** `status='completed'` (earliest 2026-11-27T06:13:24, latest 2026-12-01T20:59:57); `created_at < 2026-12-01 AND status <> 'completed'` → **0** rows. Instances created 05:00–08:00Z on 12-01: worker 30, kb-writer 15, wanderer 5, explorer 5, maintenancer 4, leader 3, developer 3, ari 3, project-manager 3, coder 2, reviewer 2, giter 2, tester 1, devops 1 — **NO skill-keeper.** ⇒ at **06:17:09Z** and **07:06:48Z** **NO keeper existed** (nearest preceding keeper `3f4eda79` created 2026-11-30T17:32:32, completed 17:56:05 that day — a ~12.4 h gap; next keeper `6aff0ed2` created 2026-12-01T17:37:17).

**THE REAL CALLERS ARE IDENTIFIABLE.** `skill_usage_records` shows instance `03c7ce1d-70d1-42dd-81d6-2e2769749c7b` (agent `worker`) held the skill at 2026-12-01T06:17:08.770930 — and the anomaly filed **39 s later** at 06:17:47.798998 by agent `worker`, instance `03c7ce1d-…`, anomaly id `49c3f5e1-a844-4692-8971-ee8febd6d2ec` (category `other`, severity `major`, job_id `bee6f354-9f60-448f-ac1b-65751749334b`) — **THE SAME INSTANCE.** The 07:06:34.061882 usage row is instance `9b897510-ebdc-4185-a849-b8ad416ab207` (worker).

### E4 Why 1 of 2 refused callers re-routed and 1 did not

**KEEPER-JOB CHECK** (`job_queue_items`): 4 `skill_evolution` jobs on 2026-12-01, **NONE** for the git-commit family —

| job id | instance | created | target |
|---|---|---|---|
| `2b1717e4` | `6aff0ed2` | 17:36:58.502926 | `247394cf-…` = **gen1** of fe-ship-gate |
| `44bc7c2e` | `fb838b0b` | 18:30:25 | `78e95935` |
| `927cba2a` | `d51e2ec3` | 19:24:02 | `ea2545b6` |
| `67a82878` | `077b9b8d` | 20:59:46 | `27ca967e` |

**THE `e6a7c0e7` CHAIN — the keeper DID re-route:**

```
refusal 427948a6            17:35:29.304018
  → keeper job 2b1717e4     17:36:58.502926   (Δ = 89.2 s)
  → keeper instance 6aff0ed2 17:37:17.001104
  → gen2 d9fa03fb-71c5-47e7-af00-d9d4e0f4d6c1 minted 17:42:40.869109
     (fe-ship-gate-tsc-vitest-vite, lineage_origin evolved, gen 2,
      is_active=true, status=ab_testing, ab_test_group ed5bacb8-…)
  → lineage edge d9fa03fb ← 247394cf written 17:42:41.296901
```

Family: `e6a7c0e7` (gen0, **imported, INACTIVE**) → `247394cf` (gen1, evolved, created 2026-11-17T05:44:09) → `d9fa03fb` (gen2). ⇒ the keeper evolved from the **ACTIVE gen1**, not the deactivated gen0 — **that is WHY it re-routed**, and that is exactly what the git-commit refusal did **not** do.

**THE GIT-COMMIT FAMILY:** keeper jobs exist **ONLY BEFORE** deactivation — `6e63d4f6-7570-4e4a-8fa5-24fb589e532e` (skill-keeper, 2026-10-19T16:54:51.102695, instance `118f6bc3`, *"Evolve skill e724cc01… Type: FIX."*) and `6f71dd43-f022-493d-821f-ec494111cf03` (2026-10-19T17:11:12.752652, instance `8a77ca42`, target `cf078f85`). ⇒ **AFTER the 06:17 and 07:06 refusals on 2026-12-01: NO evolution/fix job for `e724cc01`, `cf078f85`, or `86e6ee2f` — EVER.** All-time `skill_evolution` jobs: **171** (first 2026-08-24T21:21:53, last 2026-12-01T20:59:46).

### E5 Should the refusal name the family's servable head? (analysis of feasibility)

**Feasibility: yes — and the plumbing ALREADY EXISTS.**

- `SkillRepository.get_active_variant(project_id, name) -> Skill | None` **EXISTS** at `daemon/repositories/skill/repository.py:606-636` (`is_active == True`, `.first()`, **NO ORDER BY** — *"newest wins"* is asserted, not guaranteed).
- Also available: `list_all_active` `:637`, `get_ab_variants` `:542`, `get_by_group` `:2274`, lineage `get_parents`/`get_children` `:1031`/`:1046`, `resolve`/`resolve_atomic` `:2347`/`:2391`, and `disposition_winner(skill_id)` in `skill_ab_disposition_manifest.py:411`.
- **The refusal site already holds the `skill` object** (`repo.get` at `:947`) ⇒ appending `servable_head=<id>, gen N` to the refusal is a **~2-3-line addition** (one `get_active_variant` call + an f-string), **NOT new plumbing**.
- **Caveat — the pick is undefined when two active rows share a name** (the E-6 hazard; prod currently has 1 `(is_active=f, status=active)` + 1 `(is_active=f, status=ab_testing)` desync row).
- **Message compatibility:** the refusal text and the tool envelope are **asserted by tests** ⇒ the addition must be **APPENDED**, not substituted (`skill_job_dispatcher.py:1007-1012`; `skill_tools.py:1647-1663`).
- **Caller identity is structurally unavailable today** (§I.12) — so the refusal cannot name *who* asked, only *what* to fix next.

---

## F. R2-membership split

### F1 The held R2 group — the "NOT FOUND" reading was a FALSE NEGATIVE

The prior leg searched the repo plan set and reported the R2 group, the 9-row repair, and D1/D2 as **NOT FOUND**. That reading is a **FALSE NEGATIVE for the roster**: the **F-1..F-27 roster IS in the repo** at `.agents/shared/planning/skill-system-revival/plan-review-council.md:54-166` (hyphenated; council findings on `phase1-plan.md`, 2026-11-09). Two of its members touch THIS diagnosis's own subjects:

- `plan-review-council.md:54` — **"F-1 — A3: wrong premise, no-op fix, vacuous pins."** Demands: A3's repoint to `applied` is a no-op (≤4 rows; **`applied` mirrors `feedback_applied`**); either (a) drop A3's code change and pin the label, or (b) add the missing writer (completion hook sets `applied=True` when in context) as its own ruling; delete M-A3a; re-derive acceptance so it fails pre-fix.
- `plan-review-council.md:76` — **"F-4 — A4: the described fix misstates the on-miss insert and would suppress the first legitimate bump."** Demands: read `prev_applied` from the pre-call lookup only; treat on-miss as `prev_applied=False` (one bump); add a pin leg for the on-miss path.

**LANDED/HELD per the approver's re-check table (`plan-review-council.md:230-241`):** F-2 **CLOSED**, F-17 **CLOSED**; **F-1, F-3, F-8, F-9, F-13, F-14, F-15 STILL-OPEN (HELD)**; F-16 **UNVERIFIED**; F-4..F-7, F-10..F-12, F-18..F-27 **UNKNOWN** (below the approver's bar *"repair F-1, F-2, F-8/F-9, F-13..F-16"*). Council `:267` flags the section-19 ledger asserting **FIXED** for F-3/A3/E1 while the bodies are unchanged.

⇒ **The brief's "HELD R2 group (F1/F4)" MAPS ONTO THIS ROSTER, and both members touch this diagnosis's own subjects** — F-1 IS the finding that `applied` mirrors `feedback_applied` (the census discriminator in §D); F-4 IS the finding that the on-miss insert was MISSTATED (the brief's own on-miss premise, corrected in §C). **So those two of our findings are NOT new.**

**Critical note 21c58062 — anchors STALE, defect PARTLY FIXED (verified at HEAD):**

- `skill_evolution_service.py:1023-1035` is now the `non_servable_target` **EXECUTION refusal** (*"skill is not servable (is_active=False) — the plain FIX path refuses a deactivated source"*).
- `skill_evolution_service.py:1054-1061` is the `ab_testing` guard carrying the **"SANCTIONED CORRECTIVE path (D2a, 2026-11-17)"** carve-out (`corrective=True` → fix-first-then-resolve).
- `repository.py:2391-2510` is `resolve_atomic` (the old `:2343-2450` anchor is stale); loser write `:2476-2477` (`is_active=False`, `status="inactive"`); winner write `:2488-2499` **NOW sets `winner.is_active = True`** (*"F2 (2026-11-26): the winner write MUST also restore servability… historically wrote ONLY ab_test_group/status"*).

⇒ **VERDICT:** the *"winner.is_active not set"* half of 21c58062 is **FIXED at HEAD and in live v0.32.1** (F2, commit `7077bfba1`, 2026-11-26). The *"corrective child outside the pair"* half is **ADDRESSED** by the D2a corrective path (commit `80615432d`, in v0.32.1) — and the git-commit family in prod shows a **completed resolution** (gen2 active, `ab_test_group` cleared, losers inactive). **Residual** per `plan-light.md` W5: a corrective dispatch **NOT** paired with its resolution leaves a documented intended-temporary duplicate-active.

### F2 The 9-row repair

The *"9-row repair"* is **NOT FOUND in the repo**: `9-row`/`nine-row` have **zero** hits in `skill-system-revival/` and `skill-system-defects/`. The earlier *"9 row"* hits were **substring false-matches** — on *"29 rows"* (`approver-verdict-002.md:17`) and *"43/529 … rows"*; whole-`.agents/` hits are unrelated. The nearest real artefact is the **E4 repair set**, whose verdict is **NOTHING TO REPAIR** (`decisions.md:705`):

> *"R2 (6 captured) = already inactive, NO-OP …; R3 (gate-runner copies) = DO NOT EXIST (0 rows) … 9e79ccad = active … → NOT stale … do not flip; 76e3e1a7a = NOT FOUND. Substantive flips = 0 pending a ruling on R4."*

The only literal *"9 rows"* datum is a **SHAPE PROOF, not a repair**: *"code-fix = 9 rows across 7 distinct project_ids"* (`decisions.md:619`, `phase1-plan.md:195`) — cited to prove `skills.name` is intentionally non-unique.

### F3 D1 / D2

**D1/D2 in `skill-system-revival/` are DIFFERENT rulings** — not the brief's corrective-child ruling:

- `skill-keeper-confinement/decisions.md`: **D1 = evolution-lane gate default OFF**, **D2 = FIX-abuse controls** (idempotency key + 1800s cooldown); also `phase0-facts-extract.md:553`, `:563`; `findings/lane2-…:149-154`; plus `phase1-plan.md:388` *"D1 — refusal-semantics rule"* and `:397` *"D2 — What lands (per capture run)"*. (The separate **F1..F16 metric families** — `phase0-facts-extract.md:151-152`, `phase0-investigation.md:950-951` — are unrelated to skill rulings.)

**The brief's CORRECTIVE-CHILD ruling IS in the repo under other labels** — `.agents/shared/planning/skill-system-defects/plan-light.md` (on origin/latest: `ef2e70df1`, `9361b66e9`, `59514bee7`):

- `:53` **"D1 — description-freeze on FIX generations"**;
- `:89` **"D2 + C2 — ONE sanctioned resolution mechanism"** (E-6 stall resolver + `evolve_skill(..., corrective=True)` — the **"D2a path"** `:133-139`);
- `:175` **"C1 — sanctioned corrective/retirement for verified-defective arms"**;
- **W5** `:561-568` (*"duplicate-ACTIVE post-corrective is intended-temporary… a corrective dispatch ALWAYS pairs the corrective FIX with its corrective resolution"*);
- **E-6 encoding** `:600-605`.

The label **"D2 bank-duplicate identity" is NOT FOUND anywhere in the repo.**

### F4 The membership table

| candidate finding | membership | grounding |
|---|---|---|
| `applied` mirrors `feedback_applied` (so `applied` is not an injection signal) | **IN THE HELD GROUP — F-1** (`plan-review-council.md:54`, STILL-OPEN). Not new: the council already ruled A3's repoint a no-op and required either dropping it or adding the missing writer. | `plan-review-council.md:54`; approver table `:230-241`; `repository.py:1480-1485` |
| the brief's on-miss-insert premise is misstated (on a skill-row miss nothing is inserted) | **IN THE HELD GROUP — F-4** (`plan-review-council.md:76`). Our measurement CONFIRMS the council's reading. | `plan-review-council.md:76`; `skill_metrics_service.py:1317-1322` |
| the injection path serves a DEACTIVATED skill row (belt path-incompleteness) | **NEW and independent** — not F-1 (a metric-label ruling), not F-4 (an on-miss ruling), not E-6 (a winner decision). A THIRD class. | `skill_injection_service.py:444`/`:595` vs `:639-823`; `skill_clone_service.py:180-184` |
| skill_list omits a family from BOTH active_only modes | **NEW and independent** | `repository.py:290`/`:302-306`/`:313`; `skill_tools.py:988` |
| the F3 refusal does not name the family's servable head | **NEW and independent** | `skill_job_dispatcher.py:947`/`:1007-1012` |
| the F3 refusal anomaly is filed under agent_id=skill-keeper though the caller was a worker | **NEW and independent**, code-proven | `skill_capture_observability.py:760-761`; `skill_job_dispatcher.py:1030-1043`; `:1514` |
| sibling lookup misses on existing rows | **NEW for the FORM-mismatch mechanism** — note the overlap with F-4's subject (on-miss semantics); flag it explicitly | §C; `plan-review-council.md:76` |

> **CAVEAT (explicit, not a closure):** a repo absence is **NOT** ledger absence — Plane ENSEMBLE-27, project history and the critical notes are **DB-backed and not grep-able**. But what a project-manager read would settle is the **2026-11-17..12-01 ruling LABELS** (*"R2"*, *"D1 corrective-child"*, *"D2 bank-duplicate identity"*, *"9-row repair"*), **NOT** whether F-1/F-4 are held: **those ARE resolved in the repo.**

---

## G. Ranked fix options (smallest first)

> Diagnosis only — **no fix is implemented here.** The Emperor/PM owns the decision.

### G1 — Extend the servability belt to the two belt-less paths (SMALLEST, highest value)

- **Change:** apply the existing `_is_servable_skill` predicate (`skill_injection_service.py:579`/`:595`) inside `inject_explicit_skill` (`:639-823`) and in the auto-load resolution (`skill_clone_service.py:320-324` / `context_messages.py:1917-1921`). The predicate already exists; the change is to **CALL it in two more places**.
- **Blast radius:** closes both belt-less paths (only the explicit path is a live carrier today); affects every explicit `load_skill` and every auto-load turn.
- **Risk:** an explicit load of a legitimately-inactive row would now be refused — decide whether an explicit load should **OVERRIDE** activeness (arguably yes: the caller named the skill). **THAT IS THE KEY DESIGN QUESTION and it is the Emperor's call.**
- **Proof:** a mutation-proven pin that a deactivated row is not served on either path, plus a live re-run of the census showing **zero** deactivated rows in the 24h usage window.

### G2 — Make the two paths resolve the SERVABLE HEAD instead of the gen-0 root

- **Change:** `get_by_name(..., generation=0)` is hardcoded in **three** places (`skill_injection_service.py:750`; `skill_clone_service.py:180-184`, `:320-324`). Preferring the family's **highest-generation ACTIVE** member (the Ruling-F rule already exists: `skill_identity_dedupe.py:110-136`) would serve gen2 rather than gen0.
- **Blast radius:** changes which body is served for **every** family with a deactivated gen0.
- **Risk:** it changes behaviour for the **51** `is_active=true` + `status='ab_testing'` A/B rows, which are a **DIFFERENT case** — the A/B routing must keep owning those.
- **Proof:** the census re-run shows the git-commit family served as `86e6ee2f`.

### G3 — Name the servable head in the F3 refusal

- **Change:** append `servable_head=<id>, gen N` to the refusal template (`skill_job_dispatcher.py:1007-1012`) and to the tool envelope (`skill_tools.py:1647-1663`). The plumbing **already exists** — `SkillRepository.get_active_variant(project_id, name)` (`repository.py:606-636`) — and the refusal site already holds the `skill` object (`:947`) ⇒ this is a **~2-3-line addition** (one call + an f-string), **NOT new plumbing**.
- **Blast radius:** refusal text only; makes the **1-of-2 re-route rate 2-of-2** by giving the refused caller a one-step target.
- **Risk:** the message is **asserted by tests** ⇒ **APPEND, do not substitute**; the pick is undefined when two active rows share a name (A/B families / the desync row).
- **Proof:** a pin on the appended segment plus a live re-run of the two refusals showing the head named.

### G4 — Fix the is_active/status desync at the WRITE path

- **Change:** `SkillRepository.deactivate` (`repository.py:391-404`) must set **BOTH** columns; the `(f,'active')` row `f1f81682` shows a status-only filter would **SERVE** a deactivated row.
- **Blast radius:** the deactivate path plus a **one-row repair** for `f1f81682` (and the pre-existing `c1e8694d`).
- **Risk:** low; but it must not collide with the E-6 / `resolve_atomic` path (`repository.py:2391-2510`).
- **Proof:** the crosstab re-run shows **zero** rows with `is_active=false AND status='active'` or `status='ab_testing'`.

### G5 — Fix the listing-surface doc defects + the silent truncation

- **Change:** `skill_store_service.py:270-271` and `daemon/routers/skills.py:537-540` both claim `active_only` filters `status='active'` while the code filters `is_active` (`repository.py:306-307`); and `skill_list` hard-codes `limit=100` (`skill_tools.py:988`) with `ORDER BY created_at DESC` (`:313`) so a family can vanish from **BOTH** modes.
- **Blast radius:** docs + a limit/pagination change.
- **Risk:** low. **High operator value** — this is what produced the brief's *"106 of 490"* confusion.
- **Proof:** at limit=1000 all three `git-commit` rows appear (including the ACTIVE gen2); a pin on the docstring text.

### G6 — Fix the daemon-authored anomaly attribution

- **Change:** `skill_capture_observability.py:760-761` hard-codes `agent_id="skill-keeper"` and `instance_id="daemon:skill-capture-observability"` as **DEFAULTS** for daemon-authored rows. Either add a **distinct lane id**, or plumb the caller through (blocked by `dispatch_fix`'s `del current_instance_id` at `skill_job_dispatcher.py:1514`).
- **Blast radius:** anomaly rows only.
- **Risk:** low, but the lane-identity convention is used elsewhere (`:287`, `:662`).
- **Proof:** a live refusal showing the anomaly row attributed to the calling lane, not `skill-keeper`.

### G7 — Filter the BM25 corpus at the SQL level

- **Change:** `search_bm25` (`repository.py:789-792`) has no `is_active` filter and reads `skill.content` into the doc text (`:801`) ⇒ deactivated bodies sit in the tokenized corpus of **every** query. Adding `is_active` to the WHERE removes both the **leak** and the **token cost**.
- **Blast radius:** the search query; **must not change A/B candidate semantics** (`:1080-1086`).
- **Risk:** medium — it changes the BM25 candidate pool and therefore which rows reach the belt at `:595` and the A/B variant set.
- **Proof:** a token-cost measurement before/after, plus a mutation-proven pin that a deactivated body never enters the corpus.

---

## H. Corrections to the brief

| brief claim | measured truth | receipt |
|---|---|---|
| The BM25→embedding→LLM pipeline served the deactivated row | **REFUTED** — the BM25 path **cannot** serve a deactivated row (the belt at `:595` drops it). The carriers are the **belt-less** explicit-load and auto-load paths. | `skill_injection_service.py:444`/`:595`; `:639-823` zero `is_active` matches; `context_messages.py` `is_active` count = 0 |
| total skills 490 | **941** rows in `skills` (490 was the project+global filtered total) | live SELECT; `skill_store_service.py:295-319` |
| `skill_list(active_only=false)` returns 106 of 490 | 106 is right (100 project bucket capped at `limit=100` + 6 global); the total is now **506**; 490 was the same total at the reporter's measurement | `skill_tools.py:988`; `repository.py:302-306` |
| `git-commit` appears in NEITHER `skill_list` list | Factually true, but the **INFERENCE is wrong**: it is `limit=100` + `ORDER BY created_at DESC` truncation (410 newer project rows), **NOT** deactivation. At limit=1000 all three `git-commit` rows appear **including the ACTIVE gen2**. | `repository.py:313`; live re-query |
| `e724cc01` "deactivated when pair b37b9f0e resolved" | **WRONG PAIR** — deactivated when pair `7f8a8863` resolved 2026-11-21T03:05:36 (winner `86e6ee2f`). In `b37b9f0e` (resolved 2026-10-19T17:21:27) `e724cc01` was the **WINNER**; the row deactivated then was `cf078f85`. | `skill_ab_tests` rows |
| live tip `247394cf` | `247394cf` is **NOT a commit** (0 matches in `git rev-list --all`) — it is the skill-UUID prefix of **gen1** of `fe-ship-gate-tsc-vitest-vite`, the keeper job's **TARGET**. Live = v0.32.1 at source_commit `2a734280b`. | `manifest.json`; `git rev-parse --verify 247394cf` → fatal |
| 7 usage rows on `e724cc01` in `[2026-11-30T23:35Z, 2026-12-01T12:35Z]` | that window yields **6** rows; the 7th is at 12:35:30.208685Z, **30 s past** the stated end | live SELECT with the stated bounds |
| `skills` has an `agent_id` column | it does **NOT** (21 columns; `agent_id` exists on `SkillUsageRecord` and `SkillBankItem` only) | `models.py:147-200` |
| "the callers were workers but the anomalies are filed under skill-keeper" | **CONFIRMED and STRONGER** — it is **not an accident**: the F3 site passes **no** `agent_id`, so the **daemon-authored defaults** apply. **Zero** keepers existed at either moment. | `skill_capture_observability.py:134`/`:139`/`:760-761`; `skill_job_dispatcher.py:1030-1041`; `instances` rows |
| "the on-miss insert path … what does it insert, and with which id?" | On a **skill-row** miss it inserts **NOTHING** and returns `None`; the on-miss insert is of the **USAGE RECORD** and happens only **after** the skill row is found | `skill_metrics_service.py:1317-1322`, `:1330+` |
| the tool-level misses are caused by a scope/status/lineage/owner filter | **REFUTED BY CODE** — all four read paths are **predicate-free PK lookups**; a `found=false` proves the passed value ≠ the PK (an identity-**FORM** bug) | `repository.py:238-249`; `skill_evolution_service.py:2899`; `skill_metrics_service.py:1317` |
| "the keeper minted nothing ⇒ an admission guard refused it" | **REFUTED** — the servability guard **FAILS OPEN** for unknown targets by design (`:965-969`), so a job **WAS** minted and failed downstream | `skill_job_dispatcher.py:965-969` |
| Ruling-F dedupe merged at `0efdf106f` | `0efdf106f` is the **v0.29.15 version bump**; the feature commit is **`965a4c1e4`** | `git merge-base --is-ancestor 965a4c1e4 0efdf106f` → true |
| the Ruling-F dedupe keeps the `bank_clone` root | **REFUTED** — `select_canonical_variant` keeps the **HIGHEST** generation; it would keep gen2 | `skill_identity_dedupe.py:110-136` |
| the `ab_test_group` explains why the deactivated row was picked | **REFUTED** — `status='inactive'` takes the `_select_ab_variant` **fast path**, which returns the row **UNCHANGED**; the row survives because **nothing checks `is_active`**, not because an A/B predicate selected it | `skill_injection_service.py:1052-1055`, `:1088-1092` |
| the auto-load path filters `is_active` | **REFUTED at this tip** — it does **not**; the `is_active`-filtering `get_auto_load_skills` is **explicitly not used** there — and it is **not the carrier today** (`auto_load=false` on all served rows) | `context_messages.py:1873-1878`; `skill_clone_service.py:320-324`; §A2b |
| `skill_roster.py` is a body-serving path | **REFUTED** — it is a **file-based roster manifest** with zero repo/session/engine references | `skill_roster.py:91`/`:176`/`:229` |
| `skill_list` filters `status='active'` hard-coded | **REFUTED in code** (it filters `is_active`); **only the DOCSTRINGS** claim `status` — a **doc defect in two places** | `repository.py:306-307` vs `skill_store_service.py:270-271` and `routers/skills.py:537-540` |
| `skill_list` lists per-AGENT rows | **REFUTED** — no `agent_id` column on `skills`; scoping is project + global + category | `models.py:147-200`; `skill_tools.py:987-991` |
| `pf:` may be invented | **`pf:` IS REAL** — `ADDRESS_PREFIX` at `project_skill_source/model.py:67` — but it is a **project-FILE address**, never a `skills`-row id, **fail-closed** away from the DB, and it can **never shadow a DB row** | `skill_injection_service.py:700-703`; `skill_metrics_service.py:1022` |
| a canon file for `mutation-prove-pin-teeth-readonly-worktree` / `blueprint-content-and-anchor-verification` | **NONE exists.** The one hit (`blueprinter/skills-template/explore-for-incremental.md`) is a **skill_bank SEED**, not a pf canon (different layout) | `skill_seed_service.py:236`/`:348` vs `manifest.py:205-230` |
| the R1 lane's F1..F10 roster and the "9-row repair" are in the repo | **PARTLY:** the hyphenated **F-1..F-27 roster IS in the repo** (`plan-review-council.md:54-166`); the **"9-row repair" is NOT FOUND** — see §F | `plan-review-council.md:54-166`; grep of the plan set |
| "D1 = the E-6 corrective-child adjudication" | E-6 is the **A/B WINNER DECISION** over the 27 stranded pairs, **not** a corrective-child adjudication | `decisions.md:707`, DS-44 |
| 197 selections / 186 applications proves the row was served post-deactivation | **REFUTED** — `deactivate` does **NOT** reset counters, so 197/186 is the **LIFETIME** count; the code establishes which paths **COULD** serve it, not that they did | `repository.py:391-404` |
| "`skill_usage_records.applied` as an injection signal" | `applied` **MIRRORS** `feedback_applied` — **NOT** an injection signal (8493 both-true, 0 feedback-without-applied) | `repository.py:1480-1485` |
| critical note 21c58062's anchors (`skill_evolution_service.py:1023-1035`, `:1054-1061`, `repository.py:2343-2450`) | **STALE / PARTLY FIXED** — `:1023-1035` is now the `non_servable_target` EXECUTION refusal; `:1054-1061` carries the D2a corrective carve-out; `resolve_atomic` is `:2391-2510` and the winner write `:2488-2499` **NOW sets `winner.is_active = True`** (F2, `7077bfba1`, 2026-11-26, in live v0.32.1) | HEAD verification; §F1 |

---

## I. New findings not in the brief

1. **The E4.3 servability belt is BM25-only:** `_filter_stale_candidates` has exactly **ONE** call site (`:444`). The explicit `load_skill` path and the auto-load path have **no equivalent** — and the explicit path's guard manifest (`skill_deactivation_manifest.py:85-95`) is also **not** consulted there. *(§A2)*
2. **The belt's predicate is an EXPLICIT-False test** (`:595`), so it structurally cannot police a duck-typed candidate lacking the attribute (`:591-594`) — it **cannot police the project-file corpus at all**. *(§A2)*
3. `SkillRepository.get_by_name` (`repository.py:251-278`) has **no** `is_active` filter and its `generation` parameter **DEFAULTS TO 0** (`:254`); all three callers hardcode `generation=0` ⇒ every clone-on-miss / explicit / auto-load lookup is pinned to the **OLDEST** row of the family. *(§A1, §B4)*
4. `_select_ab_variant` has **TWO unchecked returns** (`:1052-1055` fast path; `:1088-1092` fallback) — the A/B desync protection is **asymmetric**: the `active_variants` **list** is filtered, the **fallbacks** are not. *(§A3)*
5. `_refresh_from_template_sync` (`skill_clone_service.py:345-426`) **overwrites** the `bank_clone` row's `content` from the template while **EXPLICITLY PRESERVING** `status`/`is_active` (`:361-367`) and **skipping** evolved rows (`:392-395`) ⇒ a deactivated row keeps receiving template refreshes, and the served body is a **THIRD body (template)**, distinct from gen0's archived body and gen2's evolved body. *(§B4)*
6. `search_bm25` (`repository.py:789-792`) has **no** `is_active` filter and reads `skill.content` into the doc text (`:801`) ⇒ **deactivated bodies sit in the tokenized corpus of every query** (cost + leak surface). *(§A2)*
7. `SkillRepository.deactivate` (`repository.py:391-404`) **does not reset traffic counters** ⇒ a retired row keeps advertising its lifetime 197/186 — exactly the shape that makes a stale row look *"served"* in a census. *(§B4)*
8. `skill_store_service.view_skill` (`:408-447`) serves the **FULL body** of a deactivated row via `session.get` ⇒ `skill_view` can surface a retired body. *(§A1 path 6)*
9. `_is_servable_name` (`:635-637`) returns **True** when **no** active variant exists ⇒ the **NAME** of an all-deactivated family is still advertised. *(§A2)*
10. **A SECOND desync row, the opposite and MORE dangerous:** `f1f81682` (`is_active=FALSE`, `status='ACTIVE'`) — a **status-only filter would SERVE it**. (Plus the pre-existing `c1e8694d` at `(f,'ab_testing')`.) *(§D4)*
11. **The F3 anomaly attribution is hard-coded, not accidental:** `skill_capture_observability.py:760-761` defaults; the F3 site passes **no** `agent_id`. *(§E3)*
12. **Caller identity is structurally unavailable:** `dispatch_fix:1514` `del current_instance_id`. *(§E3, §E5)*
13. **`applied` is a mirror of `feedback_applied`** (`repository.py:1480-1485`); `selected` is set by **BOTH** write paths — **neither** is an injection signal. *(§D3 — this is council finding **F-1**, HELD; see §F4.)*
14. **The injection receipt is CLEARED on use** (`record_task_completion` step 3) — only **1 of 69** census instances retains it ⇒ post-hoc proof must use the **completion-hook row shape**. *(§D3 caveats)*
15. **4 of 941** `skills.updated_at` values use **SQL-space, not ISO-T** — one is `cf078f85`, the row whose `updated_at` **is** an A/B-resolution instant ⇒ lexical ordering mis-orders it. *(§D1)*
16. **Counter-vs-row drift:** `total_completions` > usage_rows for **42** skills (`e724cc01`: 206 vs 197 = **+9**); `357d3c12`: `total_selections` 2302 vs 2303 usage rows (**−1**) — an independent confirmation that the two write paths are **distinct** (the on-miss insert creates a usage row **without** bumping the counter). *(§D3)*
17. `lineage_origin` has exactly **FOUR** stored values: `imported`, `bank_clone`, `evolved`, `captured` (**FIX/DERIVED/CAPTURED** are evolution **TIERS**, not lineage values). *(§D1)*
18. **A skill NAME is ambiguous BY DESIGN** — `explore-for-incremental` = 10 rows, `code-fix` = 9 across 7 projects; `get_by_name` is pinned to `(project_id, generation=0)` so an evolved gen-1 row is unreachable by name, and the global compat retry (`skill_metrics_service.py:1259-1273`) fires **only when `project_id IS NULL`** and queries `project_id IS NULL` — so it can **never** reach a project-scoped row. *(§C1)*
19. **FOUR surfaces, FOUR policies for `pf:`** — `skill_view` resolves it, `skill_get_metrics` refuses it, `skill_fix` refuses it, `skill_feedback` routes it to `project_skill_usage_records`. *(§C1)*
20. The brief's *"43 usage rows / 36 feedback_applied=true"* figure is **CONFIRMED exactly**, including the 39+4 root breakdown — but it is **NOT** *"callers handing a root id to `skill_feedback`"*: all 43 are **injection-served** and the feedback-only population is **disjoint**. *(§D3)*

---

## J. Open questions / not determined

| question | what was tried | what would settle it |
|---|---|---|
| What the caller actually passed for `27ca967e` / `b48dd5c3` / `66dd40cb` (the **single decisive datum**) | the read paths are **predicate-free**, so only the **passed VALUE** can distinguish form-mismatch from engine divergence | `SELECT job_id, job_type, metadata->>'skill_id', message FROM job_queue_items WHERE metadata->>'skill_id' LIKE ANY (ARRAY['27ca967e%','b48dd5c3%','66dd40cb%'])` — **full UUIDs, not prefixes**; plus the keeper instance's tool-call transcript |
| Whether the keeper's daemon reads the **same** `skills` table | not determinable read-only | compare `instances.project_id` with the keeper host's `POSTGRES_DB` |
| Whether the three brief UUID prefixes match the rows the reporter found | the brief gives only 8-hex prefixes | `SELECT id, name, project_id, generation, is_active, status, lineage_origin FROM skills WHERE id::text LIKE ANY (ARRAY['27ca967e%','b48dd5c3%','66dd40cb%','e724cc01%'])` |
| Whether `e724cc01` was served **AFTER** its 2026-11-21T03:05:36Z deactivation | the code establishes the only two possible paths, **not** which ran; the counters are lifetime and non-resetting | `SELECT skill_id, instance_id, created_at FROM skill_usage_records WHERE skill_id IN ('e724cc01-…','cf078f85-…','86e6ee2f-…') ORDER BY created_at DESC` — and compare against the deactivation timestamp |
| Whether the auto-load block renders the **DEACTIVATED gen0 body** in practice | the code path says yes | a live read of `build_auto_load_skills_message` (`:1768-1841`) body-join for a family whose gen0 is deactivated |
| Which **daemon binary** served the 43/43 observation | E4.3 landed 2026-11-09 | the deployed version of the observing daemon |
| Whether anything in the **HELD R2 group** (in the PM ledger) already covers these findings | the repo **DOES** contain the F-1..F-27 roster (`plan-review-council.md:54-166`); the PM ledger is DB-backed and **not greppable** | a PM-ledger read by the project-manager (**ENSEMBLE-27**) — to settle the 2026-11-17..12-01 ruling **LABELS**, not whether F-1/F-4 are held (those ARE resolved in the repo) |
| **RESOLVED — auto_load carrier census:** `auto_load=false` on all five served rows ⇒ the carrier is the **explicit `load_skill` path**; the auto-load gap is latent (blast radius 0) | closure leg measured the `auto_load` column and `auto_load=true AND is_active=false` (= 0 rows) | §A2b; §A1 table |
| **RESOLVED — the E-6 anchors in critical note 21c58062:** **STALE**, and the defect is **PARTLY FIXED** (F2 + D2a) | HEAD verification of `skill_evolution_service.py:1023-1035`/`:1054-1061` and `repository.py:2391-2510` | §F1; §H |
| Which code path wrote each usage row | **inferred, not proven** — usage rows carry no path marker | a daemon-log grep for *"[MetaTag] Extracted load_skill='<name>'"* / `inject_explicit_skill` in the 24h window (a maintenancer log-forensics lane), or a unit test driving `inject_explicit_skill` against an inactive gen-0 row |
| Whether BM25 search candidates carry `is_active` | not read | if the search returns DTOs **without** the attribute, the explicit-False-only predicate at `:595` keeps them and the belt is **silently ineffective** there too — read the search service's result type |
| Per-finding LANDED/HELD for F-4..F-7, F-10..F-12, F-18..F-27 | only the approver's 2026-11-09 table (`plan-review-council.md:230-241`) was read | diff `phase1-plan.md` against the council's pinned rev-4 sha, or per-finding `git log --grep` |
| Whether the 24h census is exactly 42 or 43 | `created_at` is a **varchar**; cast/boundary difference | **immaterial to the verdict** — state both and move on |

---

## Standing rule compliance

The root cause sits in the **SKILL INJECTION SERVICE** and the **SKILL CLONE SERVICE** — `daemon/services/skill_injection_service.py`, `daemon/services/skill_clone_service.py`, `daemon/services/context_messages.py` — **named by name** per the standing board rule `wi-942c1844`. That rule binds any later **FIX** that modifies a service; **no fix is implemented here** (this lane was read-only).

**Collision-check requirement:** if a later fix lands in `daemon/tools/filesystem.py` or `daemon/tools/instance.py`, **R1's F9 lives there** and a **collision check is required**. Note that the explicit `load_skill` **producer** IS `daemon/tools/instance.py:4876-4880`, so a fix on that path touches a **contended file** — **file-ownership must be re-measured at edit time** per the house rule that the skill-system tip **MOVES**.

---

## Report prepared by

The skill-system watch #22 diagnosis lane, read-only, 2026-12-01; findings from four investigator legs at origin/latest `e1c673d8c`; no code changed, no live DB writes, no promote.
