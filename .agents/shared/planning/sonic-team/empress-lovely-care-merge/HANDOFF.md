# HANDOFF — Empress_Lovely_Care rename merged onto the skill-load-head-guard trunk

- **Branch:** `integration/empress-lovely-care-merge-20260729`
- **Worktree (DELIVERED VERIFICATION SURFACE):** `/home/nea/ensemble-src-wt-empress-lovely-care-merge`
- **Merge commit:** `795e089222b46f0f8ffb0c822eca385a4e8f6bd5`
- **Merge tree:** `8e60908d297ba20e84fa34121818eabb1ab6d49b` (== the pre-computed expected union)
- **Parents:** `b24eba65a14dc8aaae69da2826842effc623cd27` (trunk) + `ebee0f60e2aa340c0d7e8454534a0c6fac4b67a3` (rename)
- **Merge base:** `1c43437ef595267db6518e6ebeef3eea31b93c86`
- **Strategy:** `git merge --no-ff`, strategy `ort`, **0 conflicts**
- **Pushed:** `refs/heads/integration/empress-lovely-care-merge-20260729` on `origin` (this branch ONLY)
- **NOT pushed / NOT touched:** `refs/heads/latest`, the trunk `b24eba65a`, any tag, any release stage, the Aegis guard branch.

## Files touched across modules

Two modules, each with a disjoint-except-three file set. The three doubly-modified files are the
predicted overlap and are listed under BOTH groups.

### Module A — skill-load-head-guard (trunk side, `1c43437e` -> `b24eba65a`), 29 files, +16021/-18

```
A  .agents/shared/planning/sonic-team/skill-load-head-guard-rescue/HANDOFF.md
M  .agents/tester/PACKS.md                                  <- SHARED (both sides)
M  daemon/manager.py                                       <- SHARED (both sides)
M  daemon/services/context_messages.py                      <- SHARED (both sides)
A  daemon/services/destructive_marker_spec.json
A  daemon/services/skill_class_registry.py
M  daemon/services/skill_clone_service.py
A  daemon/services/skill_head_selection.py
M  daemon/services/skill_injection_metrics.py
M  daemon/services/skill_injection_service.py
A  daemon/services/skill_load_head_guard.py
A  daemon/services/skill_load_head_guard_markers.json
M  scripts/maintenance/disk_class_budget.py
A  test/packs/skill_load_head_guard_base_tip_parity.sh
A  tests/unit/services/fixtures/lane_disk_sweep_head_2f735f66.md
A  tests/unit/services/fixtures/lane_disk_sweep_head_2f735f66.meta.json
A  tests/unit/services/test_context_messages_all_agreement.py
A  tests/unit/services/test_context_messages_refusal_observability.py
A  tests/unit/services/test_destructive_marker_spec.py
A  tests/unit/services/test_guard_log_arity.py
A  tests/unit/services/test_marker_spec_agreement.py
A  tests/unit/services/test_skill_class_registry.py
A  tests/unit/services/test_skill_guard_composed.py
A  tests/unit/services/test_skill_head_belt_at_call_sites.py
A  tests/unit/services/test_skill_head_guard_soundness.py
A  tests/unit/services/test_skill_head_selection.py
A  tests/unit/services/test_skill_injection_no_unwrapped_repo_reads.py
A  tests/unit/services/test_skill_injection_refusal_token.py
A  tests/unit/services/test_skill_load_head_guard.py
```

### Module B — Empress_Love -> Empress_Lovely_Care rename (rename side, `1c43437e` -> `ebee0f60e`), 43 files, +1422/-935

```
A  .agents/shared/planning/sonic-team/empress-lovely-care-rename/HANDOFF.md
M  .agents/tester/PACKS.md                                  <- SHARED (both sides)
A  .agents/tester/RESULTS/sonic-empress-lovely-care-rename-reverify-results.md
M  daemon/api.py
M  daemon/manager.py                                       <- SHARED (both sides)
M  daemon/persistence.py
M  daemon/routers/schemas.py
M  daemon/routers/settings.py
M  daemon/services/context_block.py
M  daemon/services/context_messages.py                     <- SHARED (both sides)
R091 daemon/services/empress_love.py                        -> daemon/services/empress_lovely_care.py
R072 daemon/services/empress_love_context.py                -> daemon/services/empress_lovely_care_context.py
M  daemon/services/env_write_service.py
M  daemon/services/futurer_sweep/sweep.py
M  daemon/services/instance_messaging.py
M  daemon/services/settings_service.py
M  daemon/services/system_schedules/registry.py
M  daemon/tools/settings_tools.py
M  daemon/tools/upgrade_journal.py
M  daemon/tools/upgrade_tools.py
M  docs/agents.md
R078 docs/runbooks/empress-love.md                          -> docs/runbooks/empress-lovely-care.md
R061 test/packs/empress_love_unit_test.sh                  -> test/packs/empress_lovely_care_unit_test.sh
M  tests/conftest.py
M  tests/integration/test_lcancheck_family_separation.py
M  tests/test_settings_resolution.py
M  tests/unit/agents/test_front_door_resolved_surface.py
M  tests/unit/metrics/test_workers_busy_published_at_boot.py
M  tests/unit/routers/test_ari_managing_empyrea.py
M  tests/unit/routers/test_settings_empress_auth_off.py
M  tests/unit/services/futurer_sweep/test_ingest_logging_and_scan.py
M  tests/unit/services/futurer_sweep/test_sweep_tick.py
M  tests/unit/services/test_ari_room_rebuild_integration.py
R073 tests/unit/services/test_empress_love_context_block.py    -> tests/unit/services/test_empress_lovely_care_context_block.py
R068 tests/unit/services/test_empress_love_flag.py            -> tests/unit/services/test_empress_lovely_care_flag.py
R088 tests/unit/services/test_empress_love_schedule.py        -> tests/unit/services/test_empress_lovely_care_schedule.py
M  tests/unit/services/test_env_write_service.py
M  tests/unit/services/test_system_locked_settings_unit.py
R070 tests/unit/test_persistence_context_kind_empress_love.py -> tests/unit/test_persistence_context_kind_empress_lovely_care.py
M  tests/unit/tools/test_settings_env_set_tool.py
M  tests/unit/tools/test_settings_tools.py
M  tests/unit/tools/test_upgrade_empress_arm.py
M  tests/unit/tools/test_upgrade_restart_empress.py
```

### Module C — this lane's handoff (docs only, separate commit on the same branch)

```
A  .agents/shared/planning/sonic-team/empress-lovely-care-merge/HANDOFF.md
```

## What changed

This lane changed NOTHING about the two sides' content. It performed a single `git merge --no-ff`
of the rename branch onto the trunk and proved the result is the byte-exact UNION of the two
histories. The merged tree contains BOTH features, simultaneously and intact:

- **The skill-load-head-guard** (Module A) — the destructive-skill head-selection guard, the
  head-selection resolver, the class registry, the marker spec, and the refusal-token discipline
  that the explicit-load path logs the resolver's TRUE typed reason instead of the stale-token
  constant.
- **The Empress_Lovely_Care rename** (Module B) — the `Empress_Love` -> `Empress_Lovely_Care`
  rename across the service modules, the context block, the settings/managed-key registry, the
  env-write path, the upgrade tools/journal, the runbook, the pack and the test suite. NEW writes
  use the new spelling; historical reads tolerate BOTH.
- **The merge itself** — one `--no-ff` merge commit with two parents, zero conflicts, zero
  conflict markers introduced (the single `=======` line in
  `tests/unit/test_sources_pagination_regression_pin.py:20` is a pre-existing docstring
  separator, byte-identical in `b24eba65a` and untouched by both sides).

Nothing was armed, promoted, staged, tagged, restarted, written to `.env`, or written to any
database. The flag stays OFF.

## What is UNTESTED

Everything below is UNTESTED ON THE MERGED TREE. Do not read the green probe results above as
covering these.

1. **BOTH PACKS WERE NOT RUN.** The sonic-tester owns the pack runs, strictly one at a time
   (fleet RAM ceiling). Specifically NOT run here:
   - `test/packs/skill_load_head_guard_base_tip_parity.sh` — the guard's base<->tip parity pack.
     Its pinned BASE worktree already exists at
     `/home/nea/ensemble-src-wt-int-skill-load-head-guard-base-20261229` @ `1c43437ef`.
   - `test/packs/empress_lovely_care_unit_test.sh` — the renamed Empress pack (renamed from
     `empress_love_unit_test.sh`). The pack's own internal legs did NOT run; only its unit-test
     siblings ran (probe 3).
2. **The full unit suite did NOT run on the merged tree.** Only four targeted files ran (61 tests
   total, all green). Every other test file in the repo — including the guard's ~20 new unit
   files, the renamed `test_upgrade_empress_arm.py`, `test_upgrade_restart_empress.py`,
   `test_settings_tools.py`, `test_settings_env_set_tool.py`, `test_ari_managing_empyrea.py`,
   `test_settings_empress_auth_off.py`, `test_persistence_context_kind_empress_lovely_care.py`
   and `test_lcancheck_family_separation.py` — is UNTESTED on the merged tree.
3. **The integration seam itself is UNTESTED at runtime.** The merge proves the two histories
   coexist byte-exactly; it does NOT prove they are jointly coherent at runtime. No daemon boot,
   no live arm, no DB contact, no boot-smoke, no live-view passcode exercise, no settings write
   path was executed.
4. **The three doubly-modified files were verified only structurally, not behaviourally.**
   `daemon/manager.py`, `daemon/services/context_messages.py` and `.agents/tester/PACKS.md` were
   modified by BOTH sides and auto-merged at hunk level. For `manager.py` the trunk side adds one
   7-line hunk at ~3256 (`ab_test_repo=self._skill_ab_test_repo`) and the rename side renames the
   Empress identifiers (incl. `EMPRESS_LOVELY_CARE_SWEEP` at ~5014); for `context_messages.py`
   the trunk side adds +228 lines (the skill-head guard) and the rename side renames the Empress
   context kind (import at ~140, `__all__` at ~3732). These two hunks-per-file were NOT
   exercised together by any probe run here beyond import-level smoke.
5. **`daemon/api.py`, `daemon/persistence.py`, `daemon/routers/settings.py`,
   `daemon/routers/schemas.py`, `daemon/services/env_write_service.py`,
   `daemon/services/futurer_sweep/sweep.py`, `daemon/services/instance_messaging.py`,
   `daemon/services/settings_service.py`, `daemon/services/system_schedules/registry.py`,
   `daemon/tools/settings_tools.py`** — renamed by the rename side and NOT exercised by any probe
   in this lane beyond the three registry reads in probe 5/6.
6. **The `authorize_by` refusal branches and the LIVE-only rail** (`upgrade_tools.py:3225`,
   `:3241`, `:3971`, `:3982`) were verified by READING the source on the merged tree, not by
   executing the refusal paths.

## Known risks

1. **A hunk-level union is not a semantic union.** The merge is byte-exact against the
   pre-computed expectation, so nothing was silently dropped — but the pre-computed expectation is
   itself a hunk-level union. If the guard's +228 lines in `context_messages.py` and the rename's
   context-kind rename were each individually correct yet jointly incoherent, the tree check would
   still PASS. The probes cover the refusal-reason invariant and the rename contract; they do NOT
   cover the whole of `context_messages.py` or `manager.py`. This is the single largest residual
   risk and it belongs to the tester, not to this lane.
2. **PERSISTED-STATE RESIDUAL — the journal window key was NOT renamed.**
   `daemon/tools/upgrade_journal.py` still reads and writes the persisted key
   `empress_love_window` (lines 1765, 1774, 2963, 2981, 2997, 3015). Pre-rename rows therefore
   stay visible, but NEW rows are written under the SAME OLD key name — a reader grepping for
   `empress_lovely_care_window` finds NOTHING. The pre-rename journal EVENT names
   (`empress_love_arm`, `empress_love_restart`, `empress_love_env_write`) are likewise retained;
   `docs/runbooks/empress-lovely-care.md:142-149` documents that both spellings must be grepped.
   This is the ruled WRITE-new/READ-both asymmetry, but it is a real grep trap.
3. **THE OLD NAME SURVIVES IN CODE AS INERT COMMENTS.** A name-grep audit will report these and
   they are NOT behavioural: `daemon/checkpoint_metrics.py:313,319`;
   `daemon/manager.py:7806`; `daemon/services/context_block.py:275`;
   `daemon/services/context_messages.py:138,3247,3420`;
   `daemon/services/env_write_service.py:3`; `daemon/services/futurer_sweep/__init__.py:1`;
   `daemon/services/instance_messaging.py:5945,5952`; `daemon/tools/_tool_registry.py:95,257,2196`;
   `daemon/tools/instance.py:3050,7280`; `daemon/tools/upgrade_journal.py:2915,5175`. They are
   provenance comments ("Empress_Love wave 3 Part 4", "Empress_Love Part 2"), not identifiers.
4. **HISTORICAL PLANNING RECORDS WERE NOT RENAMED.** `.agents/shared/planning/empress-love/`
   (plan.md, decisions.md) and `.agents/shared/planning/sonic-team/empress-love-wave-{1,2,3,5}/`
   still carry the old name, as do the `ari-room-rebuild` briefs and the
   `.agents/tester/RESULTS/sonic-empress-love-t3-results.md` record. These are historical records,
   not code — but a reader grepping the planning tree for `empress-lovely-care` will MISS the wave
   records and the wave decisions.
5. **`tests/conftest.py:686` deliberately keeps `"Empress_Love"`** in `_TRACKED_ENV_EXACT` so the
   old name is scrubbed from the ambient env during tests. Do NOT "clean this up" — it is the
   scrub, not an alias.
6. **THE OLD NAME ARMS NOTHING — but the env tier must stay that way.**
   `daemon/services/empress_lovely_care.py`'s env allow-list does NOT contain `Empress_Love`; the
   managed-key registry has no `empress_love.enabled`; no tool parameter accepts `empress_love`.
   The regression proof is `test_empress_lovely_care_flag.py::test_the_old_env_var_names_arm_nothing`,
   which SETS both old names and asserts nothing arms. If any future edit adds an alias to the
   env tier, the managed-key registry or a tool parameter, that test is the tripwire.
7. **THE TRUNK WAS NOT ADVANCED.** `origin/latest` is still `b24eba65a`. This merge lives ONLY on
   `origin/integration/empress-lovely-care-merge-20260729`. Promotion, staging and tagging are the
   NEXT lane's work and were deliberately NOT performed here.
8. **THE AEGIS LANE'S GUARD PUSH WAS NOT TOUCHED.**
   `refs/heads/integration/skill-load-head-guard-20261229` was neither pushed nor modified, and
   `/home/nea/ensemble-src-wt-int-skill-load-head-guard-20261229` (which carries untracked
   in-flight artifacts) was left untouched.
9. **LOCAL `refs/heads/latest` DIVERGES FROM `origin/latest`.** The local `latest` ref is
   `96a2d73a` (held by the worktree `ensemble-src-wt-integrate-v0336`), while `origin/latest` is
   `b24eba65a`. Any verifier MUST measure against `origin/latest` (or the pushed integration
   branch), never against the local `latest` ref or the canonical checkout's HEAD.
10. **THE CANONICAL CHECKOUT IS DIRTY AND WAS NOT READ AS A FACT SOURCE.**
    `/home/nea/ensemble-src` is on `maint/reattach-20261222T064816Z` @ `bd0f0b15` with a dirty
    working tree. This lane read it only through `git -C` object-level queries (refs, merge-tree,
    diff); no fact in this handoff was taken from that working tree.
11. **EVIDENCE-PROVENANCE GAP.** The mandated single knowledge read (`explore()`) timed out twice
    (one logical call per the retry gate) and this lane fell back to `pok_query`, which returned
    the governing rules (`finalize-merge-push-ceremony`, `wt-reclaim-01-worktree-membership-check`).
    The merge was therefore driven by the commission's pre-computed proof plus the POK rules — not
    by stored experience beyond those two entries. This does not weaken the tree-identity proof,
    but it means no additional lane-specific stored experience was consulted.

## How to verify

Run from the delivered worktree. Every pytest leg needs the per-variable env scrub (the
`env -u POSTGRES_*` GLOB IS A SILENT NO-OP — never use it) and the RAM-guard pins.

```bash
cd /home/nea/ensemble-src-wt-empress-lovely-care-merge

# 0. identity: the merge commit, its tree, its two parents
git rev-parse HEAD~1^{tree}          # 8e60908d297ba20e84fa34121818eabb1ab6d49b
git log -1 --format='%H %P' HEAD~1   # 795e0892... parents b24eba65a ebee0f60e
git diff --name-only HEAD~1..HEAD   # ONLY .agents/shared/planning/sonic-team/empress-lovely-care-merge/HANDOFF.md

# 1. the union proof (byte-exact, both directions)
git diff --shortstat b24eba65a 8e60908d297ba20e84fa34121818eabb1ab6d49b   # 43 files, +1422/-935
git diff --shortstat ebee0f60e 8e60908d297ba20e84fa34121818eabb1ab6d49b   # 29 files, +16021/-18

# 2. the targeted probes (one suite at a time)
env -u Empress_Lovely_Care -u Empress_Love -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_HOST -u POSTGRES_PORT \
  PYTHONDONTWRITEBYTECODE=1 ENSEMBLE_RAM_GUARD=0 ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 ENSEMBLE_SELF_ENV=dev \
  ENSEMBLE_PYTEST_SCRATCH_ROOT=/home/nea/ensemble-scratch/pytest-empress-love PYTHONPATH="$PWD" \
  .venv/bin/pytest tests/unit/services/test_empress_lovely_care_flag.py::test_the_old_env_var_names_arm_nothing -v

env -u Empress_Lovely_Care -u Empress_Love -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_HOST -u POSTGRES_PORT \
  PYTHONDONTWRITEBYTECODE=1 ENSEMBLE_RAM_GUARD=0 ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 ENSEMBLE_SELF_ENV=dev \
  ENSEMBLE_PYTEST_SCRATCH_ROOT=/home/nea/ensemble-scratch/pytest-empress-love PYTHONPATH="$PWD" \
  .venv/bin/pytest tests/unit/services/test_skill_injection_refusal_token.py -v

env -u Empress_Lovely_Care -u Empress_Love -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_HOST -u POSTGRES_PORT \
  PYTHONDONTWRITEBYTECODE=1 ENSEMBLE_RAM_GUARD=0 ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 ENSEMBLE_SELF_ENV=dev \
  ENSEMBLE_PYTEST_SCRATCH_ROOT=/home/nea/ensemble-scratch/pytest-empress-love PYTHONPATH="$PWD" \
  .venv/bin/pytest tests/unit/services/test_empress_lovely_care_schedule.py tests/unit/services/test_empress_lovely_care_context_block.py -v

# 3. the rename contract (registry reads)
.venv/bin/python -c "import daemon.services.context_messages as m; print(m.CONTEXT_KIND_EMPRESS_LOVELY_CARE)"
.venv/bin/python -c "from daemon.services.settings_service import MANAGED_KEYS as m; print(m['empress_lovely_care.enabled'].env_var)"
.venv/bin/python -c "from daemon.tools import upgrade_journal as uj; print(uj.EMPRESS_AUTHORIZATION_BASES)"

# 4. the packs — OWNED BY THE SONIC-TESTER, one at a time (NOT run by this lane)
#    test/packs/skill_load_head_guard_base_tip_parity.sh   (BASE tree already pinned @ 1c43437ef)
#    test/packs/empress_lovely_care_unit_test.sh

# 5. the delivered tree is clean
git status --porcelain    # MUST be empty
```

Expected probe results on the merged tree: probe 1 = 1 passed; probe 2 = 9 passed; probe 3 = 51
passed, 3 warnings; probe 4 = `empress_lovely_care`; probe 5 = `Empress_Lovely_Care`;
probe 6 = `('empress_lovely_care', 'empress_love')`.

## Bash-raises used

none. No command exceeded the 600 s default. The `git worktree add` checkout ran ~60 s; the
heaviest probe (probe 3) ran 25 s. Suites were run strictly ONE AT A TIME against the fleet RAM
ceiling. The two `explore()` timeouts were knowledge-tool transport failures (one logical call per
the retry gate), not bash raises.

## Complexity self-assessment

**low.** Single-module commission with a pre-computed expected answer: one `--no-ff` merge, one
tree-identity check, one docs-only handoff commit, six cheap probes, one explicit-refspec push.
No source was authored by this lane (the merge is the integration layer's own work; the handoff is
the integration layer's one permitted file write), no coder was dispatched, and the only element
that could have raised the band — the predicted file-level conflict overlap in
`daemon/manager.py`, `daemon/services/context_messages.py` and `.agents/tester/PACKS.md` — was
eliminated in advance by the leader's read-only `git merge-tree --write-tree` proof, which this
lane independently reproduced. The residual risk is verification coverage (the packs and the full
suite), which is a tester-lane concern by design, not a complexity driver.
