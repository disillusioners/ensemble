# Sonic tester results — op-instruments-cut (RE-TEST, rev-3/rev-4)

## Verdict
TEST: PASS

No NET-NEW reds inside the declared blast radius. All mandated acceptance packs green; five documented pre-existing reds attributed (not counted); twelve additional pre-existing reds attributed (not lane-caused); one documented inert mutation leg (MT-VQ01) attributed.

## Environment
- worktree: /home/nea/ensemble-src-wt-op-instruments-int (shared; see contamination note)
- branch: feature/op-instruments-cut
- measured HEAD: b16147bbc57923d1a6185f83571703235a421fdf (docs-only advance from the dispatched tip 1bd8a7561976cd6decdea6187842c712ed78ab39; the behaviour/code is identical across the advance)
- origin/latest at measurement time: 178c901334f35d23dd7ca74cabb993da927e30f5 (v0.33.8 consult cut landed; NO trunk merge into this branch yet — a merge is expected to produce a further tip)
- env: ENSEMBLE_SELF_ENV=dev ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 ENSEMBLE_RAM_GUARD=0 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=$PWD; per-variable env scrub (POSTGRES_* glob is a SILENT NO-OP — scrubbed one-by-one); scratch root outside the tree.

## Packs run
1. test/packs/schedule_condition_edit_unit_test.sh → RESULT: PASS
   - LEG 1 (acceptance): 67 passed
   - LEG 2 (regression): 83 passed
   - slicing proof: 150 nodes collected, expected 150, OK
   - exit 0 (at b16147bbc)
2. test/packs/metrics_read_unit_test.sh → RESULT: PASS (6 legs)
   - metrics_read_registration: 31 passed
   - metrics_read_tools: 51 passed
   - metrics_read_personas: 15 passed
   - metrics_read_docs_surface: 23 passed
   - metrics_query_protocol_consumer: 28 passed
   - metrics_read_ari_resolved_surface: 7 passed
   - exit 0 (at b16147bbc)
3. tests/unit/agents/test_ari_metrics_read_resolved_surface.py (direct) → 7 passed
4. tests/test_api.py::test_health_check → 1 passed (version 0.33.11)
5. generate_prompt_artifact_baseline.py --check → OK (253 artifacts); sha256sum -c → 253 OK / 0 failed
6. Blast-radius file list (23 files) → 17 failed / 547 passed / 9 deselected (the 17 are pre-existing; NET-NEW REDS 0)
7. tests/unit/metrics/ (base + tip) → 13 failed / 710+ passed both (pre-existing, attributed)
8. test/packs/metrics_read_mutation_legs.sh → RESULT: FAIL (1 leg) — solely the documented inert MT-VQ01 (target node test_the_count_is_twenty_four does not exist; live node is test_view_qa_count_pin). All other legs RED/GREEN OK and restored byte-identically; post-run manifest clean.
9. tests/unit/tools/ (three named hanging files, per-file cap) →
   - test_critical_notes_lifecycle.py: 44 passed in 48.92s (did NOT hang)
   - test_dbpool_census_families.py: 2 failed / 3 passed in 35.43s (did NOT hang)
   - test_git_commit_guard_bypass_matrix.py: 233 passed in 61.03s (did NOT hang)
   (the handoff's hanging list is a lower bound; these three did not hang in this run)

## Pre-existing reds verified at BASE (c55cf0ef0a839e23413cc431a32ebbbf2d677398, archived read-only)
- tests/unit/test_scheduling_registration.py::test_scheduling_category_resolves_with_four_tools (4 cases): RED at base and at tip. Not lane-caused. (documented #1-4)
- tests/unit/test_anomaly_report_grant_pins.py::TestTheSealMapAfterTheGrant::test_the_seal_map_is_zero_stale: RED at base and tip; stale row daemon/constants.py (baseline 83c480df66f3, actual 1f702ba6f025), file identical hash at base and tip. Not lane-caused. (documented #5)
- tests/unit/metrics/: 13 failures at base and at tip (identical set). Not lane-caused. (documented category)
- MT-VQ01-view-qa-count-pin: inert at base and tip (target node absent). Not lane-caused. (documented)
- tests/test_api.py: 11 failures at base and at tip (identical set). Not lane-caused. NOT in the documented list of 5 — additional pre-existing (finding).
- tests/integration/test_maintenancer_spawn_resolves_tools.py::TestRealMaintenancerMetaShape::test_real_meta_allow_is_exact_category_set: 1 failure at base and at tip. Not lane-caused. NOT in the documented list of 5 — additional pre-existing (finding).

## Pre-fix RED verification
- test_schedule_condition_edit.py (tip's file) copied into an archive at ee6ec5ab3 (pre-revision tip): 2 failed / 65 passed — exactly the two NEW legs RED, the 65 rev-2 legs staying green. Matches the handoff's claim (2 failed / 65 passed).
- At base c55cf0ef0 the whole file is 53 failed / 12 passed.

## Sensitivity (mutations planted, shown RED, restored byte-identically)
1. _condition_present gate (daemon/services/scheduling_service.py, FIX 2): removed the gate → BOTH new legs RED (2 failed). Restored byte-identically (sha256 2d978634… matches HEAD; git diff empty).
2. Tool success-receipt condition_tier gate (daemon/tools/scheduling.py, FIX 3): forced the tier unconditional → tool-path leg RED (1 failed); the REST-agreement leg stayed green (it pins REST-vs-service, not the tool tier). Restored byte-identically.
3. REST surface condition_tier gate (daemon/routers/schedules.py, the other half of the agreement): forced the tier unconditional → REST-agreement leg RED (1 failed); the tool-path leg stayed green. Restored byte-identically. Together, (2) and (3) prove BOTH halves of the tier agreement are independently pinned.
4. _update_verb fence (daemon/services/scheduling_service.py, older load-bearing pin): removed the condition check → 7 tests RED (refusal-family + verb-derivation legs). Restored byte-identically.
5. METRICS_AUTHORIZED_AGENTS (daemon/tools/metrics_read.py, module B older load-bearing pin): dropped "ari" → 6 tests RED (resolved-surface + registration + tools). Restored byte-identically.
All restores verified: sha256 == HEAD version, git diff --stat empty, git status --porcelain clean.

## Positive control (Item 2, independent standalone script)
- Freshly spawned ari resolves all three metrics-read tools and CALLS metrics_families → REAL answer: registry_read_ok=True, fixture family job_queue present, value 3; provider was actually read. "metrics-unavailable" (the SUBSTRATE refusal) is NOT the answer.
- Outside agent (coder): refused AT THE CATEGORY LAYER (tools do not resolve; "## Metrics" absent from rendered doc) AND, when the tool is HANDED to it (literal-name bypass), still refused AT THE IN-BODY LAYER with the AUTHORIZATION token "not-authorized" — DISTINCT from "metrics-unavailable"; provider never read.
- The same body gate ADMITS ari (control).
- Result: POSITIVE CONTROL: PASS (all checks green).

## PACKS.md registration
- schedule_condition_edit_unit_test: registered (1 row), pack + registry changed in the SAME commit (0c1ec4c3e) that added the pack; re-stamped in each subsequent revision commit.
- metrics_read_unit_test / metrics_read_mutation_legs: registered rows present (re-pointed).
- All new packs gate-verifiable.

## Fences verified
- No promote/arming, no env/DB write, no restart.
- daemon/services/futurer_sweep/* untouched (none in the diff).
- daemon/services/system_schedules/{registry,seeder}.py not edited (none in the diff).
- git diff --name-only shows no fenced paths.
- version sites: daemon/__init__.py, pyproject.toml, uv.lock, tests/test_api.py all 0.33.11; daemon.__version__ = 0.33.11.

## Contamination / isolation note (per the leader's hazard notice)
I ran test/packs/metrics_read_mutation_legs.sh in the SHARED worktree — that pack mutates daemon/tools/metrics_read.py IN PLACE (plant → RED → restore). It restored byte-identically (post-run manifest: "every touched file is byte-identical"; I independently verified sha256 == HEAD and git diff empty). I did NOT create an isolated worktree (the re-test was already in flight when the hazard notice arrived); I stopped mutating after the notice and restored everything. The shared worktree is byte-identical to HEAD b16147bbc when finished (git status --porcelain empty; git diff --stat empty; no stray untracked files except a pre-existing legacy/.../*.bak).

## Shared-worktree byte-identical proof (final)
- HEAD: b16147bbc57923d1a6185f83571703235a421fdf
- git status --porcelain: (empty)
- git diff --stat: (empty)
- sha256 of the four mutated files == git show HEAD:<file> (verified earlier; unchanged since)
- No untracked files except a pre-existing legacy/*.bak

## not-verifiables
- Live-daemon / live-DB end-to-end fire not exercised (hermetic only), per handoff.
- Live ari does not see Item 2 docs (DB-versioned artifact, human-session approval lane not done) — per handoff, not claimed.
- Rev-0/rev-1 intermediate tips not separately checked (only ee6ec5ab3 and base c55cf0ef0 checked).
- The trunk merge (origin/latest 178c90133) has NOT been merged into this branch, so my measurements are against b16147bbc, not the eventual merged tip. The behaviour (code) is identical (the delta 9af61a97..b16147bbc is docs-only — HANDOFF.md only; rev-4's code changes were docstrings/_full_doc_ text only, "NO BEHAVIOUR CHANGED"), but the FINAL commission verdict will come from a fresh tester against the merged tip.
- The dispatched tip (1bd8a7561) was stale by the time I finished (advanced to b16147bbc via doc-only commits + merges). I measured against the tip as it advanced; the behaviour is unchanged.
- The 12 extra pre-existing failures (test_api.py 11 + the integration file 1) were not in the documented list of 5; I verified them pre-existing at base but did not investigate their root cause (out of scope for this lane).
- The hanging-files inventory: I ran only the 3 named files, not all 218 in tests/unit/tools/. The handoff says the list is a lower bound; those 3 did not hang in this run.
- I did not create an isolated worktree (per the hazard notice's "move to an isolated worktree"); I restored and verified byte-identical in the shared tree instead.
