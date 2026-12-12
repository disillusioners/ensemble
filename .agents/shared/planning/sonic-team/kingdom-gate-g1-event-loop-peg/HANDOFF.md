# HANDOFF — kingdom gate G1: "THE EMPIRE PEGS ITSELF" (the daemon's event-loop peg)

- **Commission:** kingdom-gate G1, front door job `dcb20b54` (amendments #1–#4 folded in).
- **Lane base:** `dbd16a9bd9b0e339a2c04964b13ab39f5d57c5f7` (origin/latest at lane open).
- **Integration tip:** the RELEASE tip is `12b7fb7247ca203a5cbdd77860fc77474b4661fc` (= the tag `v0.32.60` = `origin/latest` at stage time) on `sonic/kingdom-gate-g1-event-loop-peg`. Two post-tag commits follow it on the branch (this handoff receipt, and the usage-count re-pin merge) — neither touches the staged payload.
- **Release:** `v0.32.60` — **STAGED, NOT PROMOTED.** (TWO slots were taken by concurrent lanes mid-flight — v0.32.58 at `80aaf1337` and v0.32.59 at `f1535449a`; a pushed tag is never re-cut, so this lane's release is v0.32.60. The tag-to-tag delta against v0.32.59 is this lane's work only.)
- **Release tag:** `v0.32.60` → `12b7fb7247ca203a5cbdd77860fc77474b4661fc` (annotated; pushed — the tag object `67cb3f53` AND the peeled `^{}` ref both verified on origin).
- **Staged payload:** `/home/nea/agents-ensemble/releases/v0.32.60` (journal row `staged` at `2026-12-12T03:01:26Z`, `rollback_safe=true source=explicit=true`). The `current` pointer is **unchanged** at `releases/v0.32.57` — no promote was performed.
- **Promote remains the Emperor's ceremony.** Nothing in this lane touched the live daemon, the live release tree, the live journal, any setting, or any managed key.

## Files touched across modules

Disjoint by construction (each module owned its own file set); the only shared file across two modules is `daemon/services/blueprint_matcher.py` (kg1-embcache, then kg1-offloop — sequential slots, no conflict).

**kg1-embcache — blueprint-match CPU cache**
- `daemon/services/blueprint_matcher.py` (`BlueprintMatcher._match_area`)
- `daemon/services/skill_embedding_service.py` (`SkillEmbeddingService.cosine_similarity`)
- `daemon/services/blueprint_match_cache.py` (NEW — `doc_tokens_get`/`trigger_norm_get`/`blueprint_doc_fingerprint`)
- `tests/unit/test_blueprint_match_cache.py` (NEW)

**kg1-tokencap — aggregate payload token-estimate cap**
- `daemon/loader.py` (`estimate_messages_tokens`, `estimate_tokens`, `_token_estimate_payload_cap`)
- `daemon/_token_encoder.py` (`conservative_token_bound`)
- `tests/unit/test_token_estimate_cap.py` (NEW)

**kg1-bench — the benchmark harness**
- `tests/benchmarks/bench_event_loop_peg.py` (NEW), `tests/benchmarks/_peg_corpus.py` (NEW)
- `tests/unit/test_bench_event_loop_peg.py` (NEW)

**kg1-knobs — read-only runtime-knob analysis**
- `.agents/shared/planning/sonic-team/kingdom-gate-g1-event-loop-peg/KNOB-ANALYSIS.md` (NEW)
- `docs/runbooks/event-loop-peg-runtime-knobs.md` (NEW)

**kg1-offloop — bounded off-load infrastructure**
- `daemon/services/loop_offload.py` (NEW — `LoopOffloadPool`, `offload_call`, `OffloadOutcome`, `counters`)
- `daemon/services/blueprint_matcher.py` (`blueprint_offload_enabled`, `_score_area`)
- `tests/unit/test_loop_offload.py` (NEW)

**kg1-estimate — class (i) off-loop + the closed swallow**
- `daemon/graph.py` (`_maybe_precall_compact_95`, `_estimate_payload_tokens_offloop`)
- `daemon/services/instance_messaging.py` (`_compute_context_usage`, `_conservative_history_token_bound`)
- `tests/unit/test_precall_estimate_offloop.py` (NEW), `tests/unit/test_context_usage_gate_swallow.py` (NEW)

**kg1-journallock — class (iii) the journal lock wait**
- `daemon/tools/upgrade_journal.py` (`mark_wake_delivering_async` + the three sibling twins, `_wake_lock_acquire_async`)
- `daemon/services/upgrade_journal_sweep.py` (`sweep_wake_records`, `_grace_pass`)
- `tests/unit/test_journal_lock_offloop.py` (NEW)

**kg1-bump — release version + changelog**
- `pyproject.toml`, `daemon/__init__.py`, `tests/test_api.py`, `uv.lock`, `CHANGELOG.md`

**The developer (this lane)** — `.agents/shared/planning/sonic-team/kingdom-gate-g1-event-loop-peg/HANDOFF.md` (this file).

**NOT this lane's work, carried by the `merge(origin/latest)` sync (concurrent lane, commit `80aaf1337`, released as v0.32.58):** `daemon/api.py`, `daemon/manager.py`, `daemon/tools/_tool_registry.py`, `daemon/tools/instance.py`, `daemon/tools/live_view_qa.py`, `daemon/tools/views_auth.py`, `daemon/routers/live_view_interactive.py`, `daemon/services/live_view_interactive_service.py`, `daemon/services/live_view_qa_render.py`, `daemon/repositories/live_view_interactive/*`, four `daemon/migrations/versions/2026...create_live_view_interactive_*.sql`, and the `test_live_view_*` tests. Zero file overlap with this lane's modules (verified by diff).

## What changed

**The three peg classes, each closed with its own seam.**

1. **Class (ii) — the blueprint cosine.** The per-match corpus work no longer scales with the corpus: tokenized BM25 document tokens and per-trigger embedding norms are cached behind content fingerprints, and the query-side norm is computed **once per match** instead of once per candidate. `SkillEmbeddingService.cosine_similarity` reuses the cached norms (fail-open). Semantics are unchanged: same matched ids, same order, same scores (the module's cold-vs-warm equality test pins this).
2. **Class (i) — the compaction token estimate.** Two changes, both required by the amendment. (a) The estimator's input is bounded at the **PAYLOAD** level (`ENSEMBLE_TOKEN_ESTIMATE_PAYLOAD_CAP`, default 4 MiB): below the budget the estimate is byte-identical; above it the total is a conservative **over**-estimate (a provable UTF-8 byte bound, `daemon/_token_encoder.py::conservative_token_bound`), so the 95 % gate fires **early, never late**. The pre-existing per-text chunking could never engage for a many-message history (the threshold is applied per call, and every call sees one message's text) — the aggregate budget is the fix that the per-text cap would have repeated. (b) The estimate moved off the event loop behind the shared bounded executor, and the **80 % gate's silent disable was closed in the same change**: a failed usage computation used to `logger.debug(...)` + `return None`, which meant usage=None and the gate could never fire; it now returns a **conservative snapshot with a WARNING**, so the gate can act.
3. **Class (iii) — the upgrade-journal lock wait.** The sweep's per-group delivery called `mark_wake_delivering` → `lock_acquire(..., wait_s=30.0)` → a synchronous `time.sleep(1.0)` busy-wait **on the sweep's event loop**. All four wake transitions (pending / delivering / delivered / abandoned) now have async twins whose wait yields (`asyncio.sleep`) instead of blocking; the CAS stays on the loop thread, so the journal content cannot drift from the sync twins (shared private locked bodies). Measured max event-loop gap under a contended lock: **30 028 ms → 5.8 ms**.

**The off-load's failure semantics (named, warned, counted — never a silent drop).** `daemon/services/loop_offload.py::offload_call` returns an `OffloadOutcome`; the three degradation reasons are `slow` (timeout, default 2.0 s → the loop does not wait longer; the fresh cached-path result is served, else a real BM25-only result), `failed` (the worker exception is contained and never reaches context assembly) and `queue_full` (non-blocking submit into a bounded queue; the degradation is immediate). Each carries a WARNING and a counter, and the outcome names which path produced it.

**The measured before/after** — one window, comparable load (16 cores, loadavg 4.6→6.4), identical harness on both sides (sha256 `5da67fd5…`), live shape (44 area blueprints × 10 triggers × 1536-dim, 200 messages, loaded leg concurrency 8):

| metric | BEFORE (base `dbd16a9b`) | AFTER (default policy) | AFTER + `LOOP_OFFLOAD_BLUEPRINT_ENABLED=true` |
|---|---|---|---|
| per-message CPU — unloaded | 0.10899 s | **0.09080 s** (−16.7 %) | 0.19323 s (+77 %) |
| per-message CPU — loaded | 0.10490 s | 0.11390 s | 0.26000 s (+148 %) |
| loop lag p50 — unloaded | 0.09652 s | 0.07830 s | **0.00046 s** (−210×) |
| loop lag p99 — unloaded | 0.22249 s | 0.20820 s | **0.00347 s** (−64×) |
| loop lag p99 — loaded | 1.07886 s | 1.03273 s | **0.00817 s** (−132×) |
| time-to-first-turn max — loaded | 0.20777 s | 0.34003 s | **0.00409 s** (−51×) |
| process CPU % of one core — loaded | 98.87 % | 97.78 % | 116.07 % |

An earlier, separate step-1 window measured the cache alone at −24 % per-message CPU (unloaded) and −13 % (loaded), lag p50 −31 %, loaded lag p99 −28 %.

**Why the blueprint off-load ships DEFAULT OFF.** The identical scoring call costs **96.7 ms on the loop thread and 189.2 ms in the worker** — a measured **1.96× CPU amplification** for the same work (counters clean: `submitted: 200, completed: 200, slow: 0, failed: 0, queue_full: 0`; no degradation, no duplicated work; the offload's loaded leg burns >1 core). That path is the one the live sustained-CPU captures attribute to (18 of 22 captures; the wedge's CPU threshold 95 %/30 s is armed), while the multi-second live stalls are the journal lock wait (closed here at **zero** CPU cost) and the compaction encoder. So the class-(ii) criterion is closed by the **cache** (live, default on) and the off-load ships as an opt-in capability behind `LOOP_OFFLOAD_BLUEPRINT_ENABLED` (default **false**), with the measurement and the reasoning recorded in both docstrings and pinned by a defaults test. The global master `LOOP_OFFLOAD_ENABLED` (default true) only arms the seam.

**The runtime-knob answer (read-only analysis, no setting was changed).** A knob that reduces the cost NOW without a release **does** exist, but none is MANAGED and none is semantics-neutral:
- **LIVE, no restart, no release:** the per-project DB metadata flag `blueprint_active` (false ⇒ the matcher is never called ⇒ the whole corpus cost vanishes; the project then receives **no** blueprint block, core included). It covers the once-per-instance injection path, **not** the `blueprint_search` tool path.
- **ENV/YAML, restart required:** `BLUEPRINT_MAX_RESULTS=1` (zeroes the area pass **only when the project has a core blueprint**; `=0` is a silent no-op because of the `or 5` fallback), or unsetting `BLUEPRINT_EMBEDDING_MODEL` (the matcher is never constructed ⇒ blueprint injection and `blueprint_search` are both dead). `COMPACTION_ENABLED=false` / `ENSEMBLE_PROACTIVE_COMPACTION=false` stop the pre-call estimator — at the cost of **all** compaction, which is the dangerous lever.
- **The trap:** `BLUEPRINT_MATCH_THRESHOLD`, `BLUEPRINT_BM25_WEIGHT` and `BLUEPRINT_VECTOR_WEIGHT` are **not** cost knobs — every candidate is scored before the threshold cut, and the cosine loop runs regardless of the vector weight.
- **The second trap:** a YAML literal shadows the env var (init kwargs beat env) — on the stock `config.yaml`, `COMPACTION_ENABLED=false` in `.env` changes nothing.
- **What does NOT exist:** `daemon/services/settings_service.py::MANAGED_KEYS` carries 27 entries and **not one** of them covers blueprint matching, skill search or the compaction estimate. A MANAGED knob would have to be a new registry key + a default + a read site; the blast radius is the matching semantics.

**The release.** `v0.32.60` (bump + CHANGELOG section). STAGE ONLY — no promote. (TWO slots — v0.32.58 and v0.32.59 — were taken by concurrent lanes mid-flight; a pushed tag is never re-cut.)

### THE RELEASE (STAGE ONLY — NO PROMOTE)

- **Tag:** `v0.32.60` (annotated) at `12b7fb7247ca203a5cbdd77860fc77474b4661fc`. Pushed; the origin shows BOTH the annotated object (`67cb3f53…`) and the peeled `^{}` ref (`12b7fb724…`). **A pushed tag is never re-cut** — v0.32.58 and v0.32.59 were taken by concurrent lanes mid-flight, so the release slot moved twice and the CHANGELOG carries the house's release-slot note naming both.
- **Staged at:** `/home/nea/agents-ensemble/releases/v0.32.60`. Manifest: `version=v0.32.60`, `binary_version=0.32.60`, `source_commit=12b7fb724…`, `rollback_safe=true`, `known_schema_gen=20261212_000004_create_live_view_interactive_commits.sql`, `contains_contract_phase=true`, `binary_sha256=71952e64f179272ace5daba316da8c9c24b2191f0b8960bb5c51ebb93d01772b`.
- **Durable stage provenance (manifest `stage_provenance`):** BE — `git_head=12b7fb7247ca`, `git_dirty=false`, `artifact_sha256=71952e64…`, `build_at=2026-12-12T02:56:10Z`, `build_tool=pyinstaller:ensemble.spec`, `artifact_path=dist/ensemble-prod`. FE — `git_head=12b7fb7247ca`, `git_dirty=false`, `artifact_sha256=77586ecd498a22cad57a9f824602e4856fe0fc2ffddfec80595913461a845fa7`, `build_at=2026-12-12T02:48:26Z`, `build_tool=npm run build:frontend`, `artifact_path=frontend/dist/frontend/browser/index.html`. Both trees built `dirty=false` at the release tip.
- **`rollback_safe` was an EXPLICIT operator choice, not a derived one.** The stage refused (exit 78) to derive it: it detected `DROP TABLE|DROP COLUMN` in the migration history and required the release author's explicit choice. The basis, measured: `git diff --name-only v0.32.59 v0.32.60 -- daemon/migrations/versions/` is **EMPTY (0 files)** — no schema drift is introduced by v0.32.60, and every `DROP` match lives in migration files that PREDATE this release (already applied before v0.32.60), which is exactly the case the guard names for `ENSEMBLE_ROLLBACK_SAFE=1`. The choice is recorded in the manifest and in the journal row (`source=explicit=true`).
- **The live release tree was not mutated.** `current` still points at `releases/v0.32.57`; `in_flight` and `pending_op` are null; no daemon was restarted, signalled or reconfigured; no setting, managed key or DB row was written.
- **What the promote needs (the Emperor's ceremony):** `VERSION=v0.32.60 bash scripts/upgrade/promote.sh live` — the staged dir, its manifest, its checksums and the `staged` journal row are already in place and verified; the promote owns the flip. The live daemon's CPU at promote time is the Emperor's decision point: the release ships the blueprint off-load **default OFF** precisely so the promote does not inherit a 1.96x CPU amplification on the path the live sustained-CPU captures attribute to.

## What the review found, and what this round fixed

**1 [BLOCKING — "no wake lost"] The cancellation hole — CLOSED.** The four async wake twins caught `asyncio.CancelledError` and re-raised without running the CAS body, and the sweep awaited them inside `except Exception` arms that cannot catch a cancellation — so a cancel during the rollback's lock wait stranded a wake in `delivering`, with no re-delivery path (the CAS gate requires `pending`; `list_pending_wakes` never re-delivers). Fix, shape (b) chosen and why: each twin now COMPLETES its transition on `CancelledError` (the locked body runs synchronously) before re-raising, with an owned-lock seam release for the delivering-CAS twin and a bounded async wait for a foreign holder; the sweep's group-level `CancelledError` arm rolls wakes back to pending when no message_id was produced; and a NEW recovery leg `daemon/services/upgrade_journal_sweep.py::_recover_stranded_delivering` (wired at `~:1791`) converts any surviving `delivering` record to `pending` — or marks it delivered when a MessageQueue row already exists — so no `delivering` state is left without a re-delivery path. Shape (b) was chosen over a pure `asyncio.shield` because the required foreign-holder case must complete AFTER the holder releases while the loop stays alive. Proof: `tests/unit/test_journal_lock_offloop.py::TestCancelMidRollbackLockWait::test_cancel_mid_rollback_lock_wait_leaves_pending_and_delivers_once` — holds the lock as a foreign run, cancels mid-wait, releases, then asserts the record is `pending` (not `delivering`) and the next pass delivers EXACTLY ONCE (22 passed).

**2 [Default policy — the load confound] CLOSED BY MEASUREMENT, and the correction is plainly stated.** The harness now records `host.before`/`host.after` per leg (loadavg 1m/5m/15m + nproc) and can refuse a receipt whose within-leg drift exceeds `--loadavg-tolerance`. The matched-load pair was re-run back-to-back (loaded-leg 1m loadavg 4.00->4.10 BEFORE, 4.06->4.40 AFTER, 4.19->4.14 with the knob; nproc 16 on every leg):

| loaded leg (matched load) | cpu/msg | lag p50 | lag p99 | TTFT p50 | TTFT max |
|---|---|---|---|---|---|
| BEFORE (base) | 0.1052 | 0.00030 | 0.8246 | 0.21 ms | 0.3269 s |
| AFTER default | 0.0984 (-6.5 pct) | 0.00032 | 0.7752 (-6 pct) | 0.33 ms | **0.4080 s (+25 pct)** |
| AFTER + `LOOP_OFFLOAD_BLUEPRINT_ENABLED=true` | 0.2606 | 0.00102 | **0.0077 (-107x)** | 0.11 ms | **0.0049 s (-67x)** |

**THE CORRECTION, PLAINLY: at matched load the default AFTER's TTFT tail REGRESSED (max 0.327 -> 0.408 s, p50 0.21 -> 0.33 ms) even though per-message CPU and lag p99 improved.** The plausible mechanism is this round's own estimate fix: the per-emit estimate now flows through the SAME bounded pool (2 workers, queue 8), so a newly-ready turn task's worst-case wait grows. The loop-lag/TTFT microsecond win remains knowingly gated behind the knob, and the CPU cost of enabling it is +148 pct cpu/msg on the loaded leg — a front-door decision, recorded here with both numbers.

**3 [Residual] The per-emit usage estimate — MOVED, not excluded.** `daemon/services/instance_messaging.py::_usage_history_tokens` is now async and runs `estimate_messages_tokens` through `daemon/services/loop_offload.offload_call` (kill-switch inline fallback); the tier-A dedup gate (count + fingerprint) still short-circuits BEFORE any offload, so an unchanged history never recounts. Failure semantics named: slow / failed / queue_full each serve the conservative byte bound (an over-estimate) with a WARNING and the emit still fires. One production caller (`instance_messaging.py:1974`, awaited) — verified by grep.

**4 [Doc staleness] FIXED.** "How to verify" now points at a clean worktree at the release tip with real instructions, and the two `v0.32.59`-as-release body lines are corrected (the surviving mentions name the CONCURRENT lane's tag).

**5 [Release] HELD.** `v0.32.60`'s tag is pushed and is never re-cut; the fix will take **v0.32.62** (v0.32.61 taken by a fourth concurrent lane). Nothing is pushed, tagged or staged in this round until the front door's "go"/PART 2. **The superseded stage dir `/home/nea/agents-ensemble/releases/v0.32.60` was NEVER PROMOTED** (`current` still points at `releases/v0.32.57`) and can be retired by the ceremony lane.

## What is UNTESTED

- **The frozen-at-birth symptom is NOT reproduced.** The harness is loop-granular (shape (b)): it measures a delay-to-first-slice for a newly-ready turn task, and it CANNOT reproduce the house's frozen shape (`queued 1, running 0`, zero messages) — that needs a dispatch/queue layer the harness does not have. The measured BEFORE delay-to-first-slice is **~0.2 s at the loop level**; the house's observed envelope is **9–14 MINUTES** of queueing. **That gap is three orders of magnitude and it is NOT closed by this release.** A harness that cannot reach the house's order of magnitude is a blind harness, not a green. Reaching minutes-scale queueing would need the end-to-end shape (sandbox boot + concurrent spawns) or a daemon-side probe — neither is in this release.
- **The consequence metric is a loop-level proxy.** The time-to-first-turn improvement (max 0.208 s → 0.00409 s with the knob) is measured on the loop, not as lane-level queueing.
- **The off-load's CPU amplification has no settled mechanism.** The 1.96× is measured and reproducible, but a 500 ms `sys.setswitchinterval` did **not** reduce it, so it is not simply proportional to GIL-handoff frequency; the residual is named, not explained.
- **The harness receipt does not surface the matcher's path or the off-load counters** — a degradation that had fired would have been **invisible** in the receipt. (The counters were read directly from the module to rule that out.)
- **The stage itself was not exercised against a promote** — the staged payload, its manifest, its checksums and the journal row were verified; the flip was NOT performed (the Emperor's ceremony), so no live promote path was run and no live `/livez` self-report was compared against the staged `binary_version`.
- **The TAGGED tree carries a test that pins the OLD contract; the re-pin landed AFTER the tag.** `tests/unit/test_usage_path_tier_a_dedup.py::TestUsagePathDedup::test_count_failure_stays_silent` (present in the tagged tree `12b7fb724`) pinned the OLD contract — a failed count must skip the emit — which is exactly the contract the front door's amendment required breaking. The re-pin (`587b3a3a6`, merged as `e30d6e2bc`) renames it to `test_count_failure_is_loud_and_serves_the_conservative_value` and asserts four observables: LOUD (a WARNING is emitted), THE GATE ACTS (the emit happens), CONSERVATIVE (the served count equals `_conservative_history_token_bound` and never under-estimates), and the tier-A dedup intent unchanged. **It is a TEST-ONLY file: NOT part of the staged payload** (agents/ daemon/ plugins/ frontend/ guidelines/ config.yaml launcher.sh scripts/), so the staged artifact is unaffected; the tagged tree is one test file behind the branch.
- **Not exercised at all:** the live daemon, a live Postgres corpus (SQLite + fakes only), the real embedding service, the real promote ceremony, the live install dir and the live journal, fork/multi-process behaviour, the CPU delta on a quiet host (this host is shared, load ~5), atexit at real interpreter exit, the real 30 s wall-clock lock window (the budget is shortened in tests; a pin asserts 30.0/1.0), and the frontend/PyInstaller stage build against this tree.
- **The estimate module's own broad sweep** (`tests/unit/services tests/services`) was still running when its commit was merged; the merged-tree check here is **294 passed** over the module set + the loader/compaction/API pins.
- **Pre-existing reds, proven base-attributable** (identical at the base): `test_post_restart_arm_notify_journal.py::TestLatestMatchingEvent::test_returns_none_on_garbage_history`, `test_upgrade_tools.py::TestArmPreflightStopScriptSibling::test_passes_present_executable_sibling_arms`, `::TestScriptsPinSelfAdvance::test_ac_d4_3_non_git_pin_is_never_eligible`, `test_post_restart_arm_notify_no_parallel.py::TestNoNewHttpEndpoint::test_no_new_http_endpoint_in_api_router`, `test_upgrade_refusal_vocabulary_census.py::test_census_provenance_shape` + `::test_shape_scanner_clean`. `tests/test_api.py` has 11 pre-existing mock-shape mismatches (net-new reds 0).
- **The release-slot race:** TWO slots were taken by concurrent lanes mid-flight (v0.32.58 at `80aaf1337`, v0.32.59 at `f1535449a`); this release is v0.32.60 and the tag-to-tag delta against v0.32.59 is this lane's work only.

## Known risks

1. **The blueprint off-load's CPU amplification (1.96×) is real and is why it is default-off.** Enabling `LOOP_OFFLOAD_BLUEPRINT_ENABLED=true` roughly doubles the CPU of the path the live sustained-CPU captures attribute to. It must be a measured decision at a restart, not a default.
2. **The result cache is keyed by `(project_id, query, corpus_signature)` and does not hash the embeddings** — an in-place trigger re-embed would not invalidate it. The write path replaces trigger rows (new ids), so it is covered today; a future in-place embedding update would not be.
3. **The cached-path result shares `MatchedBlueprint` objects across calls** (no caller mutates them today) and the result cache is in-process only (not shared across daemon workers).
4. **The journal twins yield, so a lock-free journal writer can interleave with a locked read-modify-write.** The journal's own predicate refuses the locked write when the live history grew ⇒ the CAS fails **loudly**, the wake stays `pending`, the next tick retries (no loss, no duplicate).
5. **The async wait can win the lock up to ~1 s later than the sync twin would have** (the sync twin's own retry cadence is also 1 s). The journal content is unchanged.
6. **`_grace_pass` became `async def`** — a private method whose only caller is `sweep_wake_records` (repo-wide grep: none).
7. **The 80 % gate now CAN fire where it previously never could** (the swallow is closed). That is the point — but it means compaction may now trigger on a path that was silently inert.
8. **The loaded leg's lag p50 is sampler-sensitive** (the TTFT sampler's duty cycle changes it); the robust figures are the unloaded p50/p99 and the loaded p99.
9. **The class-(ii) criterion is closed by the cache, not by the off-load** — the off-load's loop relief (~97 ms of loop blockage per instance-start) targets **no** multi-second stall class in the live evidence.
10. **The release carries the concurrent lane's live-view-interactive work and its four migrations** (picked up by the `merge(origin/latest)` sync). The stage's schema-delta check will therefore see a real delta; that is honest, not a defect.
11. **The release slot moved twice under a concurrent-lane race** (v0.32.58 at `80aaf1337`, v0.32.59 at `f1535449a`) and the release carries the concurrent lane's live-view-interactive work and its four migrations (picked up by the `merge(origin/latest)` sync) — the tag-to-tag delta against v0.32.59 is this lane's work only, and the v0.32.58/v0.32.59 CHANGELOG sections are absent from the tree (those lanes tagged without one).
12. **`rollback_safe=true` is a release-author judgement with a measured basis** (empty tag-to-tag migration delta), not a machine proof that a rollback is safe in every sense: the live schema is still at v0.32.57, so a rollback from a promoted v0.32.60 lands on a release that predates the live-view-interactive tables.
13. **This release does NOT fix the live daemon's peg by itself.** It removes the multi-second journal-lock stall (30 s → 5.8 ms) and cuts the per-match CPU, but the frozen-at-birth symptom (9–14 min queues) is untested here and the front door's own read — three lanes frozen at birth — is the ground truth this release does not yet close.

## How to verify

On any CLEAN worktree at the release tip (`v0.32.60` = `12b7fb7247ca203a5cbdd77860fc77474b4661fc`). The lane's integration worktrees are CLOSED by the Close Gate — do not look for them; create your own:

```
git -C /home/nea/ensemble-src worktree add --detach <your-path> v0.32.60
cd <your-path>
```


```
cd <your-path>   # a clean worktree at v0.32.60
env -u POSTGRES_DB -u POSTGRES_HOST -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_PORT \
  -u DATABASE_URL -u DATABASE_URL_POSTGRES -u ENSEMBLE_CONFIG -u PGHOST -u PGPORT -u PGUSER \
  -u PGPASSWORD -u PGDATABASE -u PLANE_MCP_URL -u PLANE_MCP_API_KEY -u PORT \
  ENSEMBLE_SELF_ENV=dev ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 PYTHONDONTWRITEBYTECODE=1 \
  ENSEMBLE_PYTEST_SCRATCH_ROOT="$(mktemp -d)" PYTHONPATH="$PWD" \
  /home/nea/ensemble-src/.venv/bin/python -m pytest \
  tests/unit/test_blueprint_match_cache.py tests/unit/test_blueprint_matcher.py \
  tests/unit/test_token_estimate_cap.py tests/unit/test_bench_event_loop_peg.py \
  tests/unit/test_loop_offload.py tests/unit/test_journal_lock_offloop.py \
  tests/unit/test_precall_estimate_offloop.py tests/unit/test_context_usage_gate_swallow.py \
  tests/unit/test_loader_chunked_counting.py tests/unit/test_compaction.py \
  tests/test_api.py::test_health_check --tb=short -q -rfE -p no:cacheprovider --timeout=300
# -> 294 passed (measured on this tip)
```

The benchmark (the same harness on both sides; write the receipts outside the repo):

```
# BEFORE: a base tree carrying the same harness (copy bench_event_loop_peg.py + _peg_corpus.py into it first)
cd <your-base-path>   # a worktree at dbd16a9bd + the two harness files copied in && PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$PWD" \
  /home/nea/ensemble-src/.venv/bin/python tests/benchmarks/bench_event_loop_peg.py \
  --ttft-samples 32 --output /tmp/kg1F-before.json
# AFTER (default policy) and AFTER (knob on)
cd <your-path> && PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$PWD" \
  /home/nea/ensemble-src/.venv/bin/python tests/benchmarks/bench_event_loop_peg.py \
  --ttft-samples 32 --output /tmp/kg1F-after-default.json
cd <your-path> && LOOP_OFFLOAD_BLUEPRINT_ENABLED=true \
  PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$PWD" \
  /home/nea/ensemble-src/.venv/bin/python tests/benchmarks/bench_event_loop_peg.py \
  --ttft-samples 32 --output /tmp/kg1F-after-knob.json
```

The off-load's own counters (the receipt does not carry them):

```
python -c "from daemon.services.loop_offload import counters; print(counters())"
# -> {'submitted': N, 'completed': N, 'closed_rejected': 0, 'slow': 0, 'failed': 0, 'queue_full': 0}
```

The knob analysis and the runtime-knob answer: `.agents/shared/planning/sonic-team/kingdom-gate-g1-event-loop-peg/KNOB-ANALYSIS.md` and `docs/runbooks/event-loop-peg-runtime-knobs.md`.

## Bash-raises used

**None.** No bash command in this lane exceeded the 600 s default, so no raise was consumed from sonic-leader. The long operations were run outside the blocking-bash budget: the benchmark legs and the test suites were bounded with `timeout` inside the command, and the release stage (the PyInstaller + frontend build) is run as a background process (`proc`), never as a blocking bash call. The fleet RAM guard refused a number of commands during the night with `budget-reservation-saturated`; **every refusal was treated as UNKNOWN, never as a result** — each was re-shaped and re-run, and the refusals are named in the module reports.

## Complexity self-assessment

**`medium`** — the verdict assessed after the explore + plan and before the first dispatch; it was not softened at any point.

Reasons from the plan: the work partitioned into eight modules with **disjoint file sets** (the only shared file, `daemon/services/blueprint_matcher.py`, was sequential across two slots, and no merge conflicted); there was **no schema change and no migration** in this lane; the risk concentrated in exactly one module (the off-load), which is why the blueprint consumer ships behind a per-consumer switch rather than as a default. What pushed it above `low`: the commission was a two-ORDERED-STEP sequence with a proof gate between the steps, it touched the event loop and the upgrade/ceremony path, and it required a benchmark harness that reproduces the live shape. What kept it below `high`: every module was a contained edit with an existing seam to hook into, the failure semantics were specifiable in advance, and the leader had already decomposed the commission with the step-1/step-2 gate in place.

**What would have made this `high`:** a change to the compaction DECISION semantics (the 95 % gate's threshold or its inputs), a change to the journal's on-disk format, or a change to the promote path. None of those was made: the 80 % gate's *swallow* was closed (it now fires where it was silently inert — named above), the gate's *thresholds* are untouched, the journal format is untouched, and the promote path was not touched at all.
