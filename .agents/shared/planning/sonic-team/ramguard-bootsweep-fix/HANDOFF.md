HANDOFF_PATH = .agents/shared/planning/sonic-team/ramguard-bootsweep-fix/HANDOFF.md
TASK = ramguard-bootsweep-fix (sonic-team standard path) — RAM-guard boot sweep TypeError on a user-bus lingering exec unit (stage only, NO promote)
BRANCH = sonic/ramguard-bootsweep @ 0faf19254 (integration tip = tag v0.32.112; base origin/latest 9d72d586d = v0.32.111 tag 481893f12 + docs/disk-watchdog)
STATE = merged, pushed to origin/latest, tagged v0.32.112, STAGED /home/nea/agents-ensemble/releases/v0.32.112; NOT promoted; `current` untouched (releases/v0.32.111). Fix round 1 (F1, docs-only CHANGELOG correction) landed on origin/latest 24950b914 — tag v0.32.112 NOT re-cut, staged release and stage tree UNTOUCHED.

## Fix round 1 — F1 (docs-only, reviewer BLOCKING)

Reviewer F1: the `## [v0.32.112]` `**Release pins:**` bullet claimed "ZERO migrations (delta vs v0.32.111 is empty)" — FALSE (`git diff --stat v0.32.111..v0.32.112 -- daemon/migrations/versions/` = `20261220_120000_create_bash_spawn_path_hints.sql` (+65), the disk-watchdog v2.1 lane already on latest; staged manifest `known_schema_gen` proves it). Corrected in module `ramguard-bootsweep-f1` @ 9510e103b (merged 24950b914, CHANGELOG.md one line, following the v0.32.104 precedent): "this commission adds ZERO migrations — the tag-to-tag migration delta vs v0.32.111 is the disk-watchdog v2.1 lane's additive `20261220_120000_create_bash_spawn_path_hints.sql`, already on latest." NO code/test/bump change (reviewer scope block: defect absent; tester PASS). Tag `v0.32.112` (peeled 0faf19254) is immutable and was NEVER re-cut; `CHANGELOG.md` is not in the staged payload — the staged release `/home/nea/agents-ensemble/releases/v0.32.112` and the stage tree `/home/nea/ensemble-src-wt-stage-v0.32.112` were NOT touched (no re-stage, no v0.32.113 bump).

## Files touched across modules

- **Module ramguard-bootsweep-test @ bf5098560 (merged 89cef5af1, slot 1):**
  - `tests/unit/services/test_ram_guard_user_bus.py` (+51): new `TestBootSweepDefaultRunner::test_production_default_runner_resolves_and_cleans` — monkeypatches the module-global `linux_cgroup.run`, calls `boot_sweep(buses=["user"], max_units=8, user_manager_probe=lambda: True)` with NO `runner=` (production default), fixture unit `ensemble-exec-ea6e3d0ada4d4d069a2bd6346e90d038.service` (the live incident unit, no bus on any handle/record). Asserts `(stopped, errors) == (1, [])`, `["systemctl","--user","stop",<unit>]`, `["systemctl","--user","reset-failed",<unit>]`, list-units carries `--user`.
- **Module ramguard-bootsweep-fix @ 05e7e3758 (merged 21397772c, slot 2):**
  - `daemon/services/ram_guard/platform/linux_cgroup.py` (+11): `runner = runner or run` at the top of `boot_sweep()` (now line ~1442) with a comment citing the production caller and the TypeError shape. No signature/semantics change.
- **Module ramguard-bootsweep-bump @ 6a4050e77 (merged 0faf19254, slot 3):**
  - `CHANGELOG.md` (`## [v0.32.112] — 2026-12-20` above v0.32.111), `pyproject.toml`, `daemon/__init__.py`, `tests/test_api.py`, `uv.lock` (`scripts/bump_version.py patch` → `! New version 0.32.112`, 5-file commit).
- **Module ramguard-bootsweep-f1 @ 9510e103b (merged 24950b914, fix round 1):**
  - `CHANGELOG.md` (one line, F1 correction — see above).
- **Integration & Release Vehicle:** `.agents/shared/planning/sonic-team/ramguard-bootsweep-fix/HANDOFF.md` (this file).
- UNTOUCHED (verified): `daemon/api.py` (production caller `_ram_boot_sweep()` still calls `boot_sweep()` with no args — the fix is in `boot_sweep` itself), all other `ram_guard` files, `tests/conftest.py`, `tests/helpers/ram_guard_boot_sweep_overlay.py`.

## What changed

**Root cause (confirmed at origin/latest 9d72d586d):** `daemon/services/ram_guard/platform/linux_cgroup.py` `boot_sweep()` (line 1390) accepted `runner=None` and never normalized it, while every sibling entry point does (`list_exec_units` line 1345, `stop_unit` 1252, `cleanup_unit` 1283, `kill_unit` 1162, `read_unit_outcome` 1050, `_read_unit_state` 898, `probe_capability` 488). `list_exec_units` normalized internally so the listing worked; the per-unit loop at line 1501 passed the raw `None` into `_cleanup_unit_outcome(unit, runner=None, ...)` → `_stop_unit_outcome` (1223) → `_invoke_runner(None, ...)` (406), where `inspect.signature(None)` raises `TypeError` (caught internally at 417) and the fallback `runner(argv, timeout=timeout)` (424) raises `TypeError: 'NoneType' object is not callable`; boot_sweep's per-unit `except` (1504-1505) records `f"{bus}:{unit}: {type(exc).__name__}"` — exactly the live v0.32.111 boot line `user:ensemble-exec-ea6e3d0ada4d4d069a2bd6346e90d038.service: TypeError`, with `stopped=0`. Production caller: `daemon/api.py:6043` calls `_ram_boot_sweep()` with no runner. Intake correction: existing boot_sweep tests in `test_ram_guard_fix_cycle_c2.py` DO call `boot_sweep()` without a runner (2 nodes), but both monkeypatch `list_exec_units`/`_cleanup_unit_outcome` — so the default-`run` path was never exercised; all other boot_sweep tests inject a runner.
**Fix:** normalize `runner = runner or run` once at the top of `boot_sweep()` (before the bus loop / any use). Fail-closed semantics, cap logic (`BOOT_SWEEP_MAX_UNITS`), stop-confirmation counting and the `{bus}:{unit}: {describe()}` error formats are unchanged. Audit of every `_invoke_runner` call site in the module (fix-coder table): 489 probe_capability (488), 903 _read_unit_state (898), 1052 read_unit_outcome (1050), 1164 kill_unit (1162), 1226 _stop_unit_outcome (internal; callers stop_unit 1252, cleanup_unit 1283, boot_sweep 1442), 1295 _cleanup_unit_outcome (internal; callers cleanup_unit 1283, boot_sweep 1442), 1347 list_exec_units (1345), 1442 boot_sweep (NEW). boot_sweep was the only un-normalized public entry on the sweep path. Reviewer AST audit agrees (12 runner-taking defs; all public entries normalize).
**Task 3 finding (`_handle_bus` INFO line):** the spawn-time journal line `the handle for unit=... carries no bus on the handle or record — assuming the current bus=user (logged once per unit)` is the EXPECTED, DOCUMENTED, LATCHED fallback (`linux_cgroup.py:1648`, resolution order metadata bus → record `unit_cgroup_path` via `bus_from_cgroup_path` → live bus), NOT a second defect for this incident. Synthetic `SpawnRecord` handles (guard.py 6 sites) carry `unit_cgroup_path` metadata, but the record's path is only learned on the first read tick; in the spawn window it is `""`, the fallback picks the current resolved bus, which IS the bus the unit was just minted on (per-spawn resolution, `_bus_value()`), and the INFO is latched once per unit. Residual (pre-existing, NOT changed): a legacy SYSTEM-minted unit whose record path stayed empty across a bus flip could fall back to the wrong manager — hypothesis only, no live evidence; recorded as a known risk.
**Sensitivity proof (integration-level, unfixed code):** merged slot 1 (test only) at 89cef5af1 → `pytest tests/unit/services/test_ram_guard_user_bus.py` = 1 failed / 57 passed, failure `AssertionError: (0, ['user:ensemble-exec-ea6e3d0ada4d4d069a2bd6346e90d038.service: TypeError']) == (1, [])` — the exact live error shape. After merging slot 2 (fix) → 101 passed (user_bus + fix_cycle_c2 + platform_gate, 6.68s); `tests/test_api.py -k health_check` → 1 passed (version 0.32.112). Tester independently reproduced RED by runtime-stripping the normalization line (same exact assertion) and PASS on the merged tree (101 + packs 181/26/171).
**Release:** slot `v0.32.112` (verified free at tag/push time). Base/FINALIZE `origin/latest` = 9d72d586d both at merge and at FINALIZE (unchanged). Push order: `git push origin sonic/ramguard-bootsweep:latest` (ff 9d72d586d..0faf19254) FIRST, then annotated tag `v0.32.112` (object 8969d7847ddf58bd5005519c28bb267214e3eccf, peeled 0faf19254cf741ce13be29e5d1d29d3eb628432b), explicit refspec, never --tags. Staged v0.32.112 at `/home/nea/agents-ensemble/releases/v0.32.112` (181M), staged_at=2026-12-20T15:05:51Z, source_commit=0faf19254cf741ce13be29e5d1d29d3eb628432b, binary_version=0.32.112, binary_sha256=7568029e11190e04c82ba52cd23b340ae68e7c8db0a6e605a41a5e94cccaeb1c, frontend_tree_sha256=dccc6f832bd6d22956642ce74ba7117578a0d8fbc5383de5d7e7daec7ffa1394, known_schema_gen=20261220_120000_create_bash_spawn_path_hints.sql, contains_contract_phase=true. rollback_safe=true source=explicit=true (ENSEMBLE_ROLLBACK_SAFE=1): tag-to-tag delta v0.32.111..v0.32.112 = 1 ADDITIVE migration (20261220_120000_create_bash_spawn_path_hints.sql from disk-watchdog v2.1, already on origin/latest BEFORE this lane), no destructive DDL — DISCLOSE at ceremony. stage.sh live ran WITHOUT --allow-stale-stage; no freshness override; scripts pin advanced 481893f12 → 0faf19254. Provenance sidecars (manifest.stage_provenance): BE git_head=0faf19254cf741ce13be29e5d1d29d3eb628432b git_dirty=false build_at=2026-12-20T15:03:36Z build_tool=pyinstaller:ensemble.spec artifact_sha256=7568029e...; FE git_head=0faf19254... git_dirty=false build_at=2026-12-20T14:57:59Z build_tool=npm run build:frontend artifact_sha256=3b56cfba7c30d7b3adb9d870a3f9a0a4491a0ee3151f12a59276d33959c6a071. Pins used: ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 ENSEMBLE_RAM_GUARD=0. Stage tree `/home/nea/ensemble-src-wt-stage-v0.32.112` (claim row wt.claim.stage-v0.32.112 with written release_version=v0.32.112, stage_tag=v0.32.112) left in place for the ceremony (G3-protected).

## What is UNTESTED

- Live daemon boot on the fixed binary: NOT run (stage only, no promote). The next promote/boot is where the sweep actually stops a lingering user-bus unit; the live error stays in v0.32.111 until then.
- Real user-manager `systemctl --user stop/reset-failed` against a real lingering unit: not exercised (tests monkeypatch the module-global `run`; no live unit touched per fence). The lingering unit `ensemble-exec-ea6e3d0ada4d4d069a2bd6346e90d038.service` is left running for the operator to stop by hand.
- `_invoke_runner` signature introspection with the REAL module-global `run`: `run` accepts `env`, so the user-bus client env is passed; exercised indirectly (production-path test calls boot_sweep with module `run` monkeypatched to a fake accepting `env`), not with the real `subprocess.run`.
- Module report claims verified by developer: diffstats, disjoint file sets, merge tree content, 101 passed on merged tip, 1 passed/46 deselected health_check, version strings, tag/remote refs, staged manifest + provenance sidecars.
- Integration seams created by the merge: none beyond the test↔fix contract (sharp: the new test pins the exact `(1, [])` result the fix produces). Merges were conflict-free.
- Fix round 1 (F1): docs-only (CHANGELOG.md one line) — no executable check applies; the corrected wording is verified against `git diff --stat v0.32.111..v0.32.112 -- daemon/migrations/versions/` and the staged manifest `known_schema_gen`.
- Pre-existing, NOT ours (identity proven at base; tester reproduced): `tests/test_api.py -k "not test_port"` shows 11 failed / 36 passed identically on base 9d72d586d and on the merged tip — environment-related (`RuntimeError: Task ...`), untouched by this commission; not adjudicated further.

## Known risks

- `runner = runner or run` makes boot_sweep resolve the module-global `run` at call time (same idiom as siblings); if a caller passes a falsy callable it would be replaced (no such caller exists).
- `_handle_bus` residual (see What changed §Task 3): a synthetic SpawnRecord handle whose `unit_cgroup_path` is still empty falls back to the live-resolved bus; benign at spawn (minting bus) — a legacy system-minted unit across a bus flip could theoretically misroute one read/kill. Pre-existing, out of scope, no live evidence.
- `test_the_boot_sweep_is_bounded` / probe tests in c2 still stub `list_exec_units`/`_cleanup_unit_outcome`; only the new pin exercises the default runner end-to-end at unit level.
- Staged release v0.32.112 carries everything on origin/latest since v0.32.111 (disk-watchdog v2.1 + its additive migration `20261220_120000_create_bash_spawn_path_hints.sql` already merged to latest before this lane); explicit `ENSEMBLE_ROLLBACK_SAFE=1` adjudication and `contains_contract_phase=true` (pre-existing satellites migration) must be disclosed at ceremony. The CHANGELOG now states this truthfully (F1).
- Bump module's `uv sync` created a worktree-local `.venv` (gitignored, removed with the worktree; never committed).
- No live act: the leaking unit keeps its MemoryMax reservation until the operator stops it.
- Fix round 1 changed ONLY `CHANGELOG.md`; the tag v0.32.112 does not carry the doc correction (tags are immutable) — the origin/latest tip does. The staged payload never included CHANGELOG.md, so the staged release remains valid as-is.

## How to verify

On the merged tree (checkout of origin/latest tip, or the release tag v0.32.112 for the code):
```
PYTHONDONTWRITEBYTECODE=1 ENSEMBLE_RAM_GUARD=0 ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 /home/nea/ensemble-src/.venv/bin/python -m pytest \
  tests/unit/services/test_ram_guard_user_bus.py tests/unit/services/test_ram_guard_fix_cycle_c2.py tests/unit/services/test_ram_guard_platform_gate.py \
  -q -p no:cacheprovider
# expect: 101 passed (measured on 0faf19254, 6.77s; tester 7.43s on the stage tree)
PYTHONDONTWRITEBYTECODE=1 /home/nea/ensemble-src/.venv/bin/python -m pytest tests/test_api.py -k health_check -q -p no:cacheprovider
# expect: 1 passed, 46 deselected (version 0.32.112)
```
Release evidence:
```
git ls-remote origin refs/heads/latest 'refs/tags/v0.32.112' 'refs/tags/v0.32.112^{}'
# latest >= 24950b914 (fix round 1 + this HANDOFF on top; release tip 0faf19254 is an ancestor);
# tag v0.32.112 object 8969d7847ddf58bd5005519c28bb267214e3eccf, peeled 0faf19254cf741ce13be29e5d1d29d3eb628432b (NOT re-cut)
git diff v0.32.111..v0.32.112 --stat -- daemon/migrations/versions/
# expect: daemon/migrations/versions/20261220_120000_create_bash_spawn_path_hints.sql | 65 (disk-watchdog v2.1, additive, already on latest)
python3 -c "import json;m=json.load(open('/home/nea/agents-ensemble/releases/v0.32.112/manifest.json'));print(m['version'],m['source_commit'],m['binary_sha256'],m['rollback_safe'],m['known_schema_gen'])"
readlink -f /home/nea/agents-ensemble/current   # expect .../releases/v0.32.111 (NO promote)
```
Sensitivity proof (historical, on unfixed base+test tree bf5098560 / integration slot 1 89cef5af1): the new test failed with `(0, ['user:ensemble-exec-ea6e3d0ada4d4d069a2bd6346e90d038.service: TypeError']) == (1, [])`; after the fix merged it passes. Tester reproduced the same RED independently by runtime-stripping the normalization line.

## Bash-raises used

none — no foreground command exceeded the 600 s default (longest foreground: ~180 s sleeps; FE build ~4 min and stage.sh live ~5 min ran as background proc jobs; stage ran with ENSEMBLE_UPGRADE_LIVE=1 ENSEMBLE_ROLLBACK_SAFE=1 VERSION=v0.32.112).

## Complexity self-assessment

medium — one production boot-path normalization fix in one file, one regression pin, one version-bump vehicle, plus one docs-only fix-round correction; no schema/config/frontend change, no new knobs; risk sat in the release lane (tag/stage/rollback_safe disclosure) rather than the code. Verdict reached after explore → plan → split, BEFORE dispatch. No handover raised; no override.

## Close Gate receipts

- wt-close: path=/home/nea/ensemble-src-wt-ramguard-bootsweep-test branch=sonic/ramguard-bootsweep-test tip=bf5098560 guards=G2,G1,G3,G4 rc=0 kv=wt.claim.ramguard-bootsweep-test,wt.active.sonic/ramguard-bootsweep-test.ramguard-bootsweep-test
- wt-close: path=/home/nea/ensemble-src-wt-ramguard-bootsweep-fix branch=sonic/ramguard-bootsweep-fix tip=05e7e3758 guards=G2,G1,G3,G4 rc=0 kv=wt.claim.ramguard-bootsweep-fix,wt.active.sonic/ramguard-bootsweep-fix.ramguard-bootsweep-fix
- wt-close: path=/home/nea/ensemble-src-wt-ramguard-bootsweep-bump branch=sonic/ramguard-bootsweep-bump tip=6a4050e77 guards=G2,G1,G3,G4 rc=0 kv=wt.claim.ramguard-bootsweep-bump,wt.active.sonic/ramguard-bootsweep-bump.ramguard-bootsweep-bump
- wt-close: path=/home/nea/ensemble-src-wt-ramguard-bootsweep branch=sonic/ramguard-bootsweep tip=a8109bb11 guards=G2,G1,G3,G4 rc=0 kv=wt.claim.ramguard-bootsweep,wt.active.sonic/ramguard-bootsweep.ramguard-bootsweep (closed right after that HANDOFF commit was pushed)
- wt-close: path=/home/nea/ensemble-src-wt-ramguard-bootsweep-f1 branch=sonic/ramguard-bootsweep-f1 tip=9510e103b guards=G2,G1,G3,G4 rc=0 kv=wt.claim.ramguard-bootsweep-f1,wt.active.sonic/ramguard-bootsweep-f1.ramguard-bootsweep-f1
- wt-close: path=/home/nea/ensemble-src-wt-ramguard-bootsweep-f1-int branch=sonic/ramguard-bootsweep-f1-int tip=<this HANDOFF commit> guards=G2,G1,G3,G4 rc=0 kv=none (integration tree; closed right after this HANDOFF commit is pushed — receipt repeated in the leader report)
- wt-refuse: path=/home/nea/ensemble-src-wt-stage-v0.32.112 guard=G3 reason=release-stage-tree (detached at tag v0.32.112 + both build-provenance sidecars) — left in place for the ceremony lane; claim row wt.claim.stage-v0.32.112 carries written release_version=v0.32.112 + stage_tag=v0.32.112 and is NOT deleted by this lane
- registry: before=134 (after this lane's 4 task trees + stage tree added), after module closes=126, after f1 module close=127 (includes concurrent activity by other lanes); at this writing: stage tree remains as the G3 class member + the f1 integration tree pending close
