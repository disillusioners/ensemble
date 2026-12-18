# Gates, Release & Plan Conventions — research for lane `feature/tool-pairing-empty-id`

Lane worktree: `/home/nea/ensemble-src-wt-tool-pairing-empty-id` (branch `feature/tool-pairing-empty-id`).
Base asserted by the lane claim: HEAD = `f7149382f` = `origin/latest`, version **0.32.82**.
Version CONFIRMED in-tree: `pyproject.toml:3` → `version = "0.32.82"`.
HEAD sha itself was NOT re-derived by this research lane (no git/bash execution available here) — see "Could NOT verify".

All file:line citations below are relative to the lane worktree unless absolute.

---

## 1. HOUSE GATE — what a feature branch must pass before merge to `latest`

**CONFIRMED.** There is no single doc literally titled "house gate" (that phrase does not appear as a heading in `.agents/**/*.md`; grep was instrument-limited — see caveats). The gate is defined compositionally by two normative documents plus one canon recipe:

### 1.1 The tiered gate contract (authoritative definition)

`.agents/tester/rules/ensure.md` § **Gate Tiers** (`:11-28`):

- **Tier 0** — no regression leg: docs-only / `.agents/` / test-only diffs; changed-pack PASS covers the gate (`:15`).
- **Tier 1** — **DEFAULT for feature lanes**: "Blast-radius leg: scoped dual-side FAILED-list diff over the declared blast radius." Budget **≤ 30 min HARD, fail-loud**; abort + report + ONE auto re-scope attempt (`:16-18`). Recipe: `.agents/tester/skills/blast-radius-leg/`.
- **Tier 2** — **whole-tree dual-side**. Trigger is MECHANICAL: "the diff touches a **core seam** — mechanical path-prefix list: `daemon/graph.py`, `daemon/manager.py`, `daemon/api.py`, `daemon/services/instance_messaging.py`, `daemon/services/task_processor.py`, `daemon/services/job_queue_service.py` (list grows only by amendment here) — OR the gate is promote-blocking (release gate)" (`:19`). Budget ≤ 90 min advisory (`:20`). Recipes: `.agents/tester/skills/whole-tree-base-proven-diff/` or `.agents/tester/skills/regression-ab-partition-run/` (`:21`).
  → **A tool-call/tool-result pairing hardening that edits `daemon/manager.py` lands in Tier 2 by this list.** (Stated as a fact of the list, not as a recommendation.)
- Escalation Tier 1→2 is "MECHANICAL, never a judgment call"; the tier is chosen **BEFORE** the run (`:13`).
- All tiers, non-negotiable (`:23-28`): mandatory recipe load before any leg (no probabilistic `skill_search` discovery); node-cap + measured-rate projection guard (projected OR actual breach → STOP + report + one re-scope); pre-exclusion registry; and the **proof form**:
  > "mechanical derivation → declared set → `--collect-only` slicing proof (executed == declared, counts recorded) → identical commands both legs → red-at-base ≠ net-new → 3× flaky isolation on diff nodes only. FAILED-digest comparison per `.agents/tester/skills/failed-digest-equality-gate/`." (`:27`)
- Pre-exclusion registry, exclusions by default with named compensating pins (`:26`): `tests/performance/test_message_api_cost.py` (pin `regression_performance`), e2e cells requiring a live `:8079` daemon (pin `e2e_workflows_ensure_test`, Release Gate), `tests/packs/g7` `sys.exit(0)` collection trap.
- Other always-on rules: no `-x`; use `--tb=short -q` (`:8`); quarantine-aware (`.agents/tester/QUARANTINE.md` skipped, pre-existing failures must be quarantined) (`:7`); pack-mapped, never bare `pytest tests/` (`:4-6`); per-shard 5-min cap stays for individual packs while gate budgets are the 30/90-min tier budgets (`:28`).

### 1.2 The FAILED-digest canon (the actual comparison procedure)

`.agents/tester/skills/failed-digest-equality-gate/failed-digest-equality-gate.md` v1.0.3 (`:1-24`) — 8 steps, exact commands at `:34-88`:

1. Two **throwaway DETACHED** worktrees, "NEVER the shared dirty checkout" (`:35-37`).
2. Per-tree venv + assert the import resolves INSIDE that tree (`:39-42`).
3. **IDENTICAL command, BASE LEG FIRST, then HEAD, never concurrently**, always under explicit `timeout`; default shape `timeout 300 env -u POSTGRES_USER -u POSTGRES_DB -u POSTGRES_HOST -u POSTGRES_PORT -u POSTGRES_PASSWORD -u DATABASE_URL .venv/bin/pytest <SUITE> -q --tb=short -p no:randomly -n 8 > base.out 2>&1` (`:44-51`).
4. Digest the **sorted failing-node-id** list; capture BOTH `^(FAILED|ERROR)` (a bare `^FAILED ` grep silently drops collection/setup ERROR lines — `:54-57`) and strip the ` - <message>` suffix on both legs (`:58-64`; the suffix trap is recorded at `RESULTS/2026-11-02-handback-halt-tier2.md:46`).
5. Verify BOTH ways: `cmp` (rc=0 == byte-identical), `comm -23` = base-only = **FIXED**, `comm -13` = head-only = **NET-NEW** (`:67-70`).
6. Attribute any collected-count delta per file with `--collect-only` (`:72-74`).
7. **3× isolated sequential re-run of the diff nodes** (no `-n`); classification ladder: byte-identical to base ⇒ pre-existing; order/load-sensitive ⇒ 3× per side; genuinely new ⇒ fix-and-rerun until net-new = empty, with a `+N/-N` fingerprint (`:76-81`).
8. Teardown: `worktree remove --force`, `worktree prune`, `list | grep -c <slug>` expect 0 (`:83-87`).
- Digest FORM is recorded with every sha: `BARE-ID` or `GREP-FULL`; "a cross-form comparison false-mismatches. Record `(form, sha)` pairs, never a bare sha." (`:11-17`, `:90`).
- Scope rule: "The whole-tree form is required for whole-tree net-new claims; a targeted-subset 'zero net-new' claim is only acceptable when the subset IS the declared blast radius" (`:30`).

Set semantics, stated twice more: `comm -13 base head` = net_new (red at HEAD, green at base), `comm -23` = fixed; "sets, not counts" (`.agents/shared/planning/designer-od-lane-fix/gate-surface-scope.md:8`; `.agents/shared/planning/nest-ops-shakedown-defects/architecture-recommendation.md:274`).

### 1.3 The Tier-2 whole-tree recipe (mechanics that bite)

`.agents/tester/skills/whole-tree-base-proven-diff/whole-tree-base-proven-diff.md`:

- Collection MUST ignore `tests/packs` (module-level `sys.exit` → INTERNALERROR, the g7 trap) and `tests/e2e/test_context_injection_hybrid.py` (module-IMPORT-time HTTP GET → collection ERROR; markers do not save you) (`:21-28`).
- Build the node list with `grep '::'`, not `grep '^tests/'` (pytest `SyntaxWarning` headers start with `tests/`) (`:29`).
- Measured-rate sharding: default shard ≈ 25-30 min wall, house calibration ≈3300 nodes/shard with per-shard `timeout 1750`; `-n auto` within a leg; PG packs (`-m postgres`) SERIAL; shared-scratch-DB chunks one-leg-at-a-time (DF-4: 9 fabricated reds) (`:32-39`).
- Projection guard with a ≥1,000-node probe floor + shard-0 re-projection checkpoint; a breach verdict before that checkpoint is ADVISORY-ONLY (`:40-41`).
- LLM fence section `:43-58` — contains the in-repo instance of the `#`-inside-continuation hazard (line `:53` is a comment INSIDE the `env -u …` continuation; copied verbatim it becomes a bare `env`).

### 1.4 Who runs it

- The **tester** agent plans and dispatches; it "never execute[s] tests" itself — one worker per pack with exactly ONE skill via `load_skill` (`agents/tester/skills-template/test-strategy.md:11`, `:65-71`).
- Every pack runs the strict single-pack contract with dual-layer timeout (`caller timeout 300` + script-internal ≤5 min), no "discover and run extra tests" (`agents/tester/skills-template/test-pack-execution.md:22-26`, `:30-61`).
- Pack registry: `.agents/tester/PACKS.md`; registration is the gate-verifiability condition — "a pack that is not registered is not gate-verifiable" (`PACKS.md:4`), and rows carry invocation + scope + last-run + status (`PACKS.md:11-13`).
- The **reviewer** gate is a separate artifact with its own verdict vocabulary (`APPROVED` / `APPROVED-WITH-CONDITIONS` / `REJECTED`), BLOCKING findings first (` .agents/reviewer/RESULTS/2026-12-13-phase-a-standalone-perimeter-review.md:3-19`).

### 1.5 Two most recent lane evidence docs that embody it

1. `.agents/tester/RESULTS/2026-12-16-system-schedule-row-class-final-gate-w1.md` — base `origin/latest` `8951d4d9e`, merge-base == BASE: "head 48,508 collected / 47,395 P / 630 F / 109 E …; base 48,329 / 47,136 / 651 / 111 …; BARE-ID digest head 739 / base 762 / both 728 → measured net-new 11, resolved 34 … → **0 lane-caused**; wall 70.8 / 70.7 min" (`:13`), plus per-item static legs: migrations untouched (`:22`), version files byte-identical (`:23`), acceptance pack non-vacuous 13 collected (`:24`).
2. `.agents/tester/RESULTS/2026-12-16-system-schedule-row-class-wave2-delta-gate.md` — base `fca6e4e20`; 65 legs / 1,647 collected / 60 failed **all proven pre-existing by a real base measurement, failing-id sets byte-identical base↔HEAD** (`:16`); FE-drift node adjudicated by measuring a REAL detached base worktree (`:15`); boot smoke pins `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0` + `ENSEMBLE_ORPHAN_F1_ENABLED=0` + `ENSEMBLE_RAM_GUARD=0` (`:18`).

**Count caveat (CONFIRMED, load-bearing):** the history figures "45,182 collected" and "760/760" are a whole-tree run and a pack-scoped run respectively. A pack-scoped "net-new 0" is **not** a lane verdict where a touched file belongs to no pack — recorded as BLOCKER-grade in `.agents/shared/planning/ephemeral-split/code-review.md:1199`, `:1432` ("597/0 is true INSIDE the eleven lane packs … but it is NOT a lane verdict: `tests/unit/test_truncate.py` is in no pack").

---

## 2. STAGED RELEASE (bump + tag + stage, NO promote)

### 2.1 Ordering

- POK **`release-01-bump-tag-then-stage-order`** (verbatim): "Order: integration tip -> post-tip BUMP commit -> ANNOTATED tag AT THE BUMP (not the merge) -> push explicit refspecs, never --tags -> stage DETACHED at tag. Floor pair = integration-tip MERGE sha (see release-cut-02)."
- POK **`landing-02-non-tip-tag-stage-gate`** (verbatim): "Tag at the bump commit + a --no-ff merge into latest leaves the tag a non-tip ancestor; stage.sh's L1 gate refuses it. Stage at the integration tip only after proving git diff tag latest is empty; never re-cut a pushed tag."
  → Read together: the bump commit must land **on `latest`** (post-merge bump), the annotated tag sits AT that bump commit (= the tip), and `git describe --tags --exact-match HEAD` must equal `$VERSION` or stage refuses (stage.sh `:205-209`).
- Worked 8-step sequence with commands: `.agents/shared/planning/revive-wedge-terminalization/release-staging.md:21-79` (bump → merge → tag at merge tip → detached stage worktree → build → stage → 4-way sha). Note that doc's variant tags AT THE MERGE TIP; the POK pair above is the newer/canonical order.

### 2.2 Version slot

- **Derive at cut time, never reserve**: "the version slot is claimed by cutting the local annotated tag at the merge tip at stage time — never reserved in advance. A missing release dir does NOT mean a free slot; the tag namespace is the authority." (`release-staging.md:11`).
- Enumeration: `git tag --list 'v*' --sort=-v:refname`; remote truth `git ls-remote --tags origin 'v0.32.*'`; also `releases/`, the journal, `__version__`@HEAD (POK `release-03-never-recut-pushed-tag`: "Derive the slot LIVE at merge (local+origin tags, releases/, journal, __version__@HEAD); a burned slot is cured by a NEW slot.").
- **Never re-cut a pushed tag** (POK `release-03`); superseded lineage adds: "a pushed-but-never-staged tag CONSUMES its slot — take the free slot ABOVE it. Tag HOLES are BURNED, not free."
- **Who owns the cut:** the front door. Recent history (project history, 2026-12-16 milestone): "NOT staged, NOT bumped (slot >= v0.32.82, front door owns the cut)." Next patch after 0.32.82 = **v0.32.83** EXPECTED, not reserved — re-derive live.
- `binary_version` = tag minus leading `v` (`release-staging.md:17`, stage.sh:430).
- Five version-bearing files (older doc): `CHANGELOG.md`, `daemon/__init__.py`, `pyproject.toml`, `tests/test_api.py`, `uv.lock` (`release-staging.md:132`). The most recent gate asserts a differently-shaped set byte-identical to latest: `pyproject.toml uv.lock frontend/package.json frontend/package-lock.json daemon/__init__.py` (`2026-12-16-...-wave2-delta-gate.md:17`). Both are recorded as observed; the invariant is `git describe --exact-match HEAD == VERSION` never going backwards.

### 2.3 The stage command + preconditions

- First stage of a freshly cut tag BUILDS (no `--skip-build`), after `rm -rf dist/` and `bash scripts/upgrade/_build_frontend.sh`:
  `ENSEMBLE_UPGRADE_LIVE=1 ENSEMBLE_ROLLBACK_SAFE=1 VERSION=$V bash scripts/upgrade/stage.sh live` (`release-staging.md:87-92`).
- Re-stage of an ALREADY-BUILT tree only: same + `--skip-build` (`release-staging.md:94-98`).
- Precondition table with anchors: `release-staging.md:159-174` — (1) L1 tip identity stage.sh:92-104,195, override argv-only `--allow-stale-stage`, journaled; (2) L2 provenance (`provenance-missing` / `stale-provenance` / `dirty-build` / `provenance-hash-mismatch` → exit 78); (3) exact tag at HEAD stage.sh:203-209; (4) explicit VERSION stage.sh:86-90,195-199; (5) build-before-stage + `_build_frontend.sh` (stage.sh only VERIFIES `frontend/dist/frontend/browser` + sidecar, `:348-355`); (6) rollback_safe; (7) `ENSEMBLE_UPGRADE_LIVE=1` live guard (stage.sh:190-192, `require_live_guard`); (8) content order + ref contention (claim the ref on the BOARD; ONE lander; re-read and ASSERT the tip immediately before tagging).
- Exit codes: `0` staged (or idempotently re-staged) · `1` stage failure · **`78` config/environment refuse** (missing VERSION / tag mismatch / missing binary / unknown target / unconfirmed live / pipeline-busy / **disk-headroom refusal**) (stage.sh:112-116).
- Standing refusal before the build: any TRACKED `.ephemeral/` path → exit 78 (stage.sh:211-233).
- Stage also REFUSES when the staged plugin-staleness predicate fails its entry check (stage.sh:36-49).

### 2.4 The disk gate (12 GiB) — do not add a second one

- **CONFIRMED already shipped at this base.** `STAGE_DISK_MIN_AVAIL_BYTES_DEFAULT=12884901888` (`scripts/upgrade/lib.sh:2409`); threshold resolver `_stage_disk_min_avail_bytes` (`lib.sh:2411-2424`); gate `_stage_disk_headroom_gate` (`lib.sh:2426-2500+`); called at stage **ENTRY**, before the freshness guard, before build/frontend work, before the lock, before ANY mkdir or journal write (`stage.sh:235-250`, gate call at `:249` then `export STAGE_ROOT_AVAIL_BYTES` at `:250`).
- Measurement: deepest EXISTING ancestor of `$INSTALL_DIR/releases` via `df -B1 --output=avail,target` (GNU) or `df -kP` (Darwin/BSD) (`lib.sh:2386-2390`, `:2458-2477`).
- Overrides: `ENSEMBLE_STAGE_MIN_AVAIL_BYTES` is **TEST-ONLY** and invalid values fall back to the 12 GiB default, never a zero-gate (`lib.sh:2392-2395`, `:2411-2424`). The operator escape is **`ENSEMBLE_STAGE_ALLOW_LOW_DISK=1`** — explicit, LOUD, and journaled (`STAGE_HEADROOM_BYPASSED=1` → `staged` row carries `headroom_bypassed:true`) (`lib.sh:2397-2398`, `:2430-2435`, `:2482-2486`).
- POK **`qa-spa-03-latest-has-stage-disk-gate`** (verbatim): "origin/latest f7149382f already ships _stage_disk_headroom_gate (12 GiB, exit 78, ENSEMBLE_STAGE_ALLOW_LOW_DISK) in stage.sh+lib.sh; the qna-angular-spa lane base e1cc38123 predates it — do not add a second stage disk gate."
- Precedent for an exit-78 hold at this gate: release slot v0.32.75 "STAGE HELD at the 12 GiB disk gate (avail ~9.2 GB)" (project history, 2026-12-14/15). The documented handling is the loud `ENSEMBLE_STAGE_ALLOW_LOW_DISK=1` bypass; no other cure is documented.

### 2.5 rollback_safe / git_dirty / source=explicit

- **Derive path**: when `ENSEMBLE_ROLLBACK_SAFE` is unset, stage.sh derives it by a **FULL-HISTORY** destructive-DDL grep over `daemon/migrations/versions/*.sql` (stage.sh:106-110, 384-420; `release-staging.md:109-120`). On legacy trees this matches historical DDL and **exits 78**.
- Therefore `stage live` must pass `ENSEMBLE_ROLLBACK_SAFE=1` **explicitly**, and `=1` is legitimate ONLY under an EMPTY tag-to-tag migration delta, which must be computed and disclosed (`release-staging.md:120-132`):
  `PREV=$(git tag --list 'v*' --sort=-v:refname | sed -n '2p')`; `git diff --name-status "$PREV" "$V" -- 'daemon/migrations/versions/*.sql'`.
- Expected receipt state on legacy trees (critical note, verbatim): `rollback_safe=true source=explicit=true … contains_contract_phase=true` — "`contains_contract_phase=true` is EXPECTED"; the receipt line is **stdout-only (not journaled)**.
- `git_dirty` is recorded in the build-provenance sidecar at BUILD time (working-tree state at build, not at stage) (stage.sh:320-326); a dirty build refuses `dirty-build` at stage.

### 2.6 What "staged, NOT promoted" means + `releases/` layout + evidence

- **NO FLIP:** "staging never touches `current` (that is promote.sh)" (stage.sh:78). A staged release exists only as `$INSTALL_DIR/releases/<VERSION>/` and waits for the ceremony (release-staging.md:5, `:81`: "**NO PROMOTE.** … The staged release waits for the Emperor's ceremony.").
- Promote shape (do NOT run): `ENSEMBLE_UPGRADE_LIVE=1 VERSION=$V bash scripts/upgrade/promote.sh live --f2-verified-closed` — TARGET=live requires BOTH the env guard AND the explicit `--f2-verified-closed` operator flag (release-staging.md:81).
- `releases/<ver>/` payload (stage.sh:5-56): `ensemble-prod`, `agents/`, `frontend/dist/`, `launcher.sh` (+ `launcher_sha256` in manifest), `config.yaml`, `scripts/upgrade/*` (the executor script family per `scripts/upgrade/executor_family.sh`), `daemon/plugin_subsystem/` (promote_staleness predicate slice), `manifest.json`. **NO plist ever**; **no `.env` ever** inside the release dir (env marker `ENSEMBLE_SELF_ENV=<dev|demo|live|sandbox>` is staged into `INSTALL_DIR/.env`) (stage.sh:57-76).
- Evidence a stage produces: `manifest.json` (six top-level shas + `pipeline_scripts_floor_commit` + per-file maps, stage.sh:50-55), the build-provenance sidecar (`git_head`/`git_dirty`/`artifact_sha256`, re-hashed by stage and never trusted, release-staging.md:155), the journaled `staged` row (additive `root_avail_bytes`, and `headroom_bypassed:true` on bypass), and the **4-way sha check**: `releases/$V/ensemble-prod` == `dist/ensemble-prod` == `manifest.binary_sha256` == sidecar `artifact_sha256` (release-staging.md:136-153, with precedents v0.29.15 `0d542bd1…8451`).

---

## 3. TEST FENCING conventions (canonical examples)

### 3.1 The canonical helper: `tests/helpers/preflight_pack_common.sh`

Fence contract, stated in the header (`:5-14`, CONFIRMED wording):

- "a scratch install root under `mktemp -d` — NEVER a live-shaped path;"
- "a `mktemp -d` FAKE_HOME plus an ESCAPE GUARD on both (the 2026-10-12 incident deleted two live installs from an unfenced fixture);"
- "per-variable POSTGRES_* scrub — the `env -u POSTGRES_*` idiom is a SILENT NO-OP in bash (it unsets nothing: bash does not glob env names) and therefore appears NOWHERE in this lane's test code (grep-asserted);"
- "an explicit PORT, no daemon boot, no live promote, no live install resolution, no `git clean`, no `rm -rf` on a path that was not produced by this helper's own mktemp."

Implementation: `pf_assert_not_live` refuses `/home/nea/agents-ensemble*`, `/home/nea/ensemble-src*`, anything inside `.git`, and `$PF_REAL_HOME/agents-ensemble*` (`:51-71`); `pf_fence_init` makes sandbox + FAKE_HOME, asserts both non-live, per-var unsets (`:81-87`), `export HOME="$PF_FAKE_HOME"`, `PORT=8079`, `INSTALL_DIR="$PF_SB/install"` (`:89-95`), and **self-tests the escape guard** by asserting a live path IS refused (`:97-100`); cleanup only ever removes its own mktemp products (`:104-109`).

Second canonical example: `tests/helpers/soak_gate_pack_common.sh:91-115` — `soak_pack_fake_home()` realpaths the fake home and refuses when it "resolves under the REAL home" or "is shaped like a live install".

### 3.2 Per-variable scrub vs `env -u POSTGRES_*`

- Rule (critical note, verbatim): "⛔ `env -u POSTGRES_*` silently unsets NOTHING (bash does not glob env names) — scrub env vars one-by-one; never trust that idiom as a prod fence". Observed 2026-10-21; an ambient `POSTGRES_DB=ensemble_prod` stayed visible in a "fenced" run.
- Positive example: `scripts/run_tests_scrubbed.sh:53-93` unsets each `POSTGRES_*`, libpq `PG*`, Plane workspace vars, and `PORT`, then **echo-verifies ZERO survivors family-wide** via `compgen -v` (`:95-105+`) and fails closed on any survivor.
- Negative example (in-repo, live): `.agents/tester/skills/whole-tree-base-proven-diff/whole-tree-base-proven-diff.md:48-54` — a `#` comment at `:53` sits INSIDE the `env -u …` continuation.
- POK **`envfence-02-recipe-s3-comment-trap`** (verbatim): "Recipe whole-tree-base-proven-diff.md §3 (:48-54) has a `#` INSIDE the `env -u …` continuation: copied verbatim it becomes a bare `env` (whole-environment print, pytest never runs). Use a ONE-line comment-free sweep fence instead."

### 3.3 The `#`-in-backslash-continuation hazard

- Rule (critical note, verbatim): "⛔ A `#` comment inside a backslash-continued command SPLITS it — `env \` + comment ⇒ bare `env` prints the WHOLE ENVIRONMENT (live keys into transcripts). `bash -n` and grep are blind." Incident 2026-11-25: the leg became bare `env`, pytest unscrubbed and un-timed-out, leaking the live proxy key (`sha256 e33c34f5af4278a0`) + 7 secrets. **Scope corrected 2026-11-26: the live carrier is `tests/packs/soak_gate_mcp_warmup_acceptance.sh:389,:442`** — not the `por_*` packs.

### 3.4 `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0` pin (boot smokes only)

- Rule (critical note, verbatim): "⛔ Frozen-binary boot smokes from daemon-child shells MUST pin `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0` explicitly — `env -u` on it strips the ambient guard and the sweep KILLS LIVE processes". 2026-10-31 10:18:44Z staged-smoke S2: SIGTERM+SIGKILL of the LIVE launcher+ensemble-prod pair; 5 legs all necessary (worker shell = daemon child inherits cgroup; `setsid` ≠ cgroup; `systemd-run` unavailable; frozen binary sweeps ON when the var is absent; `-u` strips the ambient `=0` guard; the walk misclassifies live procs as orphans) → "PIN `=0` EXPLICITLY."
- POK **`e2e-staged-binary-isolated-boot`** (verbatim): "Isolated staged-binary boot: copy the release dir to <tmproot>/releases/<ver>, pin ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0, sandbox self-env, own PG cluster and port; never 9797/9798."
- POK **`stage-02-boot-smoke-copy`** (verbatim): "Staged boot smoke: copy to scratch, pin ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0, isolate HOME+DATA_DIR, SYSTEM_ENCRYPTION_KEY in a 0600 file, fence live state.json PRE/MID/POST. PyInstaller forks the server: find pids via /proc/pid/cwd."
- Recent empirics: the disk-watchdog wave-2 boot smoke also needed `ENSEMBLE_ORPHAN_F1_ENABLED=0` and `ENSEMBLE_RAM_GUARD=0` ("RamGuard boot sweep killed the scratch PG on the first attempt") (`2026-12-16-...-wave2-delta-gate.md:18`).

### 3.5 The unexported-parent FAKE_HOME runner trap

POK **`gate-fence-01-fake-home-runner-trap`** (verbatim): "Runner trap: an unexported parent FAKE_HOME makes HOME= empty (or ambient) inside a bash runner, voiding the leg. Bake the literal mktemp path into run.sh, print HOME= as proof (starts /tmp), re-run fence-clean."

### 3.6 Applicability: PURE-UNIT-TEST lane vs boot-smoke lane

Applies to a pure-unit lane (no daemon boot), per the same sources:
- per-variable env scrub + the `ENSEMBLE_SELF_ENV` entry gate (`scripts/run_tests_scrubbed.sh:43-51` refuse on `live`/garbage, exit 78; `:56-93` unsets);
- no bare `env`; no `#` inside a continuation;
- in-tree interpreter/import assertion (a shared `.venv` pins the other branch via the editable `.pth`) (`failed-digest-equality-gate.md:39-42`);
- scratch root OUTSIDE the tree (`--basetemp` / `ENSEMBLE_PYTEST_SCRATCH_ROOT`, POK `verify-scratch-02-pack-scratch-root`: "run_tests_scrubbed.sh does not set ENSEMBLE_PYTEST_SCRATCH_ROOT, so read-only worktrees require exporting it to $(mktemp -d) at invocation");
- never resolve live-shaped paths; credential printing rule (name + sha256 prefix);
- PACKS registration; dual-layer timeout; `-p no:randomly`.
NOT applicable / boot-only: FAKE_HOME + escape guard, the boot-sweep pin, isolated PG cluster + private port, `livez`/`readyz` SLO, `ENSEMBLE_RAM_GUARD=0`/`ENSEMBLE_ORPHAN_F1_ENABLED=0`, the staged-binary copy.

---

## 4. SUITE INVOCATION + the venv rule

### 4.1 Command shape (the house form)

`cd $WT && ENSEMBLE_SELF_ENV=dev timeout 300 ./scripts/run_tests_scrubbed.sh <files…> -p no:randomly -q` — canonical at `.agents/shared/planning/revive-wedge-terminalization/gate-matrix.md:71`, used at `:113-129` with an extra per-variable `env -u …` prefix.
Raw form when not using the wrapper: `.venv/bin/pytest <SUITE> -q --tb=short -p no:randomly -n 8` under `timeout 300` (`failed-digest-equality-gate.md:48-50`; gate-matrix.md:116-117).

`scripts/run_tests_scrubbed.sh` usage (`:10-14`): `./scripts/run_tests_scrubbed.sh <pytest-args...>`; the scrub is hard-coded, not opt-in (`:16-18`); it resolves `REPO_ROOT` from its own location and cds there before exec'ing pytest (`:22-29`).

### 4.2 The venv rule

- A fresh detached worktree has **NO `.venv`**; a `.venv` SYMLINK is IGNORED because the shared `.git/info/exclude` carries a bare `.venv` line — probe per tree with `git check-ignore -v .venv` (POK `bind-mut-02-venv-symlink-ignored-here`, verbatim).
- Building one: `uv sync --frozen` alone uses the DEFAULT interpreter (3.14.7 observed), not the pinned 3.13 → run `uv venv --python 3.13` FIRST then `uv sync --frozen` (POK `uvsync-01-default-interpreter-drift`, verbatim).
- Packs must resolve an interpreter explicitly and FAIL LOUD: `<repo>/.venv/bin/python` → explicit override (`SONIC_ELS_PACK_PYTHON`) → no silent `python3` fallback; a worktree without its own `.venv` must pass the canonical one explicitly (`.agents/tester/PACKS.md:7`).
- The exact POK slug literally called "lazy venv rule" was **NOT FOUND**; the two entries above plus PACKS.md:7 are the operative statements.

### 4.3 This lane's env fence (from the claim)

`ENSEMBLE_SELF_ENV=dev`, `POSTGRES_DB=ensemble_dev`, `DAEMON_PORT=8079`, `POSTGRES` block byte-identical to the main dev `.env`, mode 600, gitignored (`shared_meta_kv` → `wt.claim.tool-pairing-empty-id.env_fence`). Cross-check: dev/test port 8079 (`.agents/tester/README.md:7`; `preflight_pack_common.sh:92` exports `PORT=8079`).
Factual distinction: `run_tests_scrubbed.sh` **unsets** `POSTGRES_*` unconditionally before exec (`:56-62`), so the `ensemble_dev` values are the fence for non-test shells/dev runs; a test child never inherits them by design.

### 4.4 Pack runner traps (both POK, verbatim)

- `runner-02-dry-argv-proof`: "Ad-hoc pytest pack runner: inline the file list as a SCALAR (FILES=a b c); array tokens arrive EMPTY, pytest then collects the worktree root and dies in test/packs (rc=3, 0 executed). Add a DRY=1 branch printing ARGV before the run."
- `packdrift-01-detached-head-pin-false-red`: "Pack drift pins that assert a branch name (git rev-parse --abbrev-ref HEAD == literal) fire on a DETACHED-HEAD worktree and run ZERO tests: same false red on base and HEAD legs, so the pack adds nothing to a net-new-reds diff."

### 4.5 Existing red-set diff tooling

The only in-repo executable helper found for this purpose is `.agents/tester/skills/whole-tree-base-proven-diff/sweep_digest_verdict.sh` (digest/verdict over the two legs). General-purpose "collect failing node ids at base vs fix" scripts beyond it: **NOT FOUND**.

---

## 5. PLAN FORMAT conventions

### 5.1 Blueprint "Plan Contract & Planning Conventions" (v10) — the normative text

- **Layout**: `.agents/shared/planning/<feature>/`: `plan-overview.md` (objectives, phases, risks) plus per-phase files on a branch. Dispatch prompts carry an ABSOLUTE WORKDIR with cd-first; stray-write claims are re-verified independently, never from self-report. Worktree identity is disk/git truth (`git worktree list`, the `.git` marker, `git rev-parse`) BEFORE acting on any child-deletion claim; an unregistered path is an ORPHAN, not a deletion.
- **Structural invariants (REJECT-grade)**: *Single-ownership* — each file edit claimed by one phase task. *Symbol-creation ordering* — phase exit-criterion symbols are created by that phase; no forward references. *State-carriage* — `plan-overview` fixes GET/reporting carriage.
- **Sweeps and residue**: sweep presence/numbering/duplicated ownership across disjoint phase files; post-fold the recurring defect is RESIDUE, not omission → "grep PER REQUIRED LOCATION, not keyword-across-set"; diff binding rows VERBATIM against the ruling's tables; multi-file findings need per-file proof; delta checks grep the OLD claim's tokens; pseudocode is the LAST artifact edited in an ordering fold; count amendments against the source's enumerated ids — "each pin id needs a phase home — zero hits is an orphan."
- **Closure protocol**: "The plan BODY is authoritative; every ledger or decision-log row mirrors the body's string CHARACTER-IDENTICALLY. A row claiming FIXED over a stale body is ITSELF the defect; no marker grep detects it — a status word is not evidence." Items close on pasteable grep evidence (old 0 hits, new N) plus a self-referential check (a token hitting only the ledger row proves nothing). "Self-verification is insufficient — an INDEPENDENT verifier re-runs the reviewer's own repair list, authoritative over its summary."
- **Verification (REJECT-grade)**: grep the BANNED pattern across all artifact types; badges are not evidence; "ASSERT THE RELATION, NOT THE NUMBER" (a derivation mandate beside a hardcoded absolute is self-contradictory); producer-before-consumer (a gate fed by a later phase is circular); assert ancestry, not pinned-SHA equality.
- **Owned elsewhere**: instrument admissibility → `verification-instrument-semantics`; "suite provisioning, fencing and attribution is `ab-regression-verification`".
- Related POK: `plan-body-ledger-agreement` (verbatim) — "A plan's ledger can assert FIXED while the BODY still gates on the old predicate. Diff body vs ledger every cycle: body wins; predicate strings must match character-for-character — no marker-grep check detects this mismatch."

### 5.2 Canonical worked example (multi-artifact lane)

`.agents/shared/planning/revive-wedge-terminalization/` — artifact index at `plan.md:8-18`: `plan.md` (entry point, §1-§11 + planner rulings + gaps) · `design.md` (mechanism/decisions D1-D19) · `observability.md` · `gate-matrix.md` (legs L0-L7 + nets, harness commands, PACKS rows, ownership chains, collision table) · `release-staging.md` (slot, build+stage, rollback proof, 4-way sha, release-notes outline) · `decisions.md` (decision log, risk register, CLAIMS CORRECTED, collision verdict, repair records) · `research-findings-*.md`.
Smaller lanes use the spine `plan-overview.md` + per-phase `phaseN-plan.md` + `test-plan.md`/`decisions.md` (file refs of the blueprint: `.agents/shared/planning/prompt-assent/{plan-overview,phase1..4-plan,decisions}.md`, `.agents/shared/planning/ram-auto-termination/{phase2-plan,test-plan}.md`).

### 5.3 Mutation-proofing convention (guards)

- Gate-matrix **L2 mutation legs**: apply mutation → scrubbed pytest → RED for the exact reason → restore **byte-identically (sha256 printed + compared)** (`.agents/shared/planning/revive-wedge-terminalization/gate-matrix.md:20`, `:47-60`).
- In-repo execution shape: "The WIRE pack mutates `daemon/services/embedded_llm_stream.py` for its mutation leg and restores it BYTE-IDENTICALLY (sha256 printed + compared, the run aborts if the restore differs)" (`.agents/tester/PACKS.md:8`); the hardened variant adds BACKUP NEGATIVE/POSITIVE controls plus "GUARD MUTATION LEGS m1..m4 (each guard reverted in a THROWAWAY COPY: RED for that exact reason, restored GREEN)" (`PACKS.md:12`).
- **Stay-GREEN net**: six pre-existing files run with an IDENTICAL command on both trees, `grep '^(FAILED|ERROR)'` expecting NO output and `cmp` of the sorted `PASSED` sets expecting rc=0 (byte-identical PASSED set) (`gate-matrix.md:123-133`).
- Mutation harness also exists at `.agents/tester/mutation/` (directory present).

---

## 6. CONSTRAINTS — verbatim quotes the plan can carry

1. **Boot sweep pin** (critical note): "⛔ Frozen-binary boot smokes from daemon-child shells MUST pin `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0` explicitly — `env -u` on it strips the ambient guard and the sweep KILLS LIVE processes." PIN =0 EXPLICITLY.
2. **`env -u` glob is a no-op** (critical note): "⛔ `env -u POSTGRES_*` silently unsets NOTHING (bash does not glob env names) — scrub env vars one-by-one; never trust that idiom as a prod fence."
3. **`#` in a backslash continuation** (critical note): "⛔ A `#` comment inside a backslash-continued command SPLITS it — `env \` + comment ⇒ bare `env` prints the WHOLE ENVIRONMENT (live keys into transcripts). `bash -n` and grep are blind."
4. **FAKE_HOME / never resolve live-shaped paths** (critical note): "⛔ Test scripts must NEVER resolve live-shaped paths (HOME-derived install dirs) — fence via mktemp FAKE_HOME + escape guard; 2 live-install deletions 2026-10-12 before this rule."
5. **Credential printing** (POK `test-fence-grep-must-not-print-db-password`): "Never grep POSTGRES_PASSWORD out of a .env into a transcript — the fence grep leaks the DB password in cleartext. Grep only ENSEMBLE_SELF_ENV, POSTGRES_DB, POSTGRES_HOST, POSTGRES_PORT, POSTGRES_USER; report secrets as a sha256 prefix."
6. **Ref contention** (release-staging.md:170): read the CURRENT local `latest` tip before merging; claim the ref on the BOARD (lane, target commit, window); ONE lander at a time; re-read and ASSERT the tip equals this lane's merged commit immediately before the tag.
7. **Never re-cut a pushed tag** (POK `release-03`): "Never re-cut a pushed tag. A brief's version slot is NOT a reservation … a burned slot is cured by a NEW slot."
8. **No second stage disk gate** (POK `qa-spa-03`): the 12 GiB gate ships in stage.sh+lib.sh at `f7149382f`.

---

## Could NOT verify

- **No document literally titled/headed "house gate"**: grep for `house gate` over `.agents/**/*.md` returned no match; the search timed out mid-read and 2 oversized files were skipped (`>1.4MB`), so the negative is **instrument-limited**. The operative definition is reconstructed from `.agents/tester/rules/ensure.md` § Gate Tiers + the failed-digest canon + the two 2026-12-16 gate reports.
- **A POK entry literally named "lazy venv rule"**: NOT FOUND. Closest are `bind-mut-02-venv-symlink-ignored-here`, `uvsync-01-default-interpreter-drift`, and `.agents/tester/PACKS.md:7`.
- **Worktree HEAD == `f7149382f`**: not re-derived by this lane (no git/bash execution surface). The read/search surface reported anchor commit `bf4bfde6e720` for `/home/nea/ensemble-src`; `pyproject.toml:3 = "0.32.82"` was read from the lane worktree and matches the claim.
- **Current free disk at the stage target**: not measured (no `df` execution here). The exit-78 threshold (12 GiB) and the sanctioned bypass are confirmed from `lib.sh`/`stage.sh` only.
- **The "45,182 collected" figure**: NOT FOUND verbatim in any in-tree artifact; the two most recent whole-tree runs measure 48,508 (head) / 48,329 (base) at `2026-12-16-system-schedule-row-class-final-gate-w1.md:13`. The 45,182 number exists only in project history prose.
- **A general-purpose "collect failing node ids at base vs fix" script**: NOT FOUND beyond `.agents/tester/skills/whole-tree-base-proven-diff/sweep_digest_verdict.sh`.
- **`.agents/shared/planning/ram-guard-sweep-failopen/` and `.agents/shared/planning/system-schedule-row-class/` as directories**: NOT FOUND in this worktree (the blueprint file-refs and recent history name them; the directories are absent at this base), so plan-format evidence was taken from `revive-wedge-terminalization/` (present) plus the blueprint text.
- **Release-order single truth**: two in-repo statements coexist — POK `release-01` ("tag AT THE BUMP (not the merge)") and `revive-wedge-terminalization/release-staging.md:54-61` ("ANNOTATED TAG AT THE MERGE TIP"), with POK `landing-02` describing the failure mode of the bump-on-branch variant. This document reports all three verbatim rather than declaring one; the invariant both share is `git describe --tags --exact-match HEAD == $VERSION` at stage time (stage.sh:205-209).
