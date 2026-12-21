# HANDOFF — satellites-roll-silent-exit (v0.32.119; stage-only, no promote)

HANDOFF_PATH = .agents/shared/planning/sonic-team/satellites-roll-silent-exit/HANDOFF.md
Integration branch: `feature/satellites-roll-silent-exit` (task worktree `/home/nea/ensemble-src-wt-satellites-roll-silent-exit`)
Lane base `origin/latest` at plan-open = `672022fce` (= v0.32.114). `origin/latest` MOVED mid-lane — the blueprint-token-cost lane landed **v0.32.115 and v0.32.116** (`origin/latest` → `76fdca5d5`) — and was merged INTO the integration branch as `579d543ae` (ONE conflict: `CHANGELOG.md`, both sides had a top entry under `[v0.32.116]`; resolved by keeping BOTH, ours retitled `[v0.32.119]` above theirs). The lane's first bump `21343c22e` (`! New version 0.32.116`) was therefore SUPERSEDED: the slot was re-derived at the merge moment and the branch re-cut to **0.32.119** as `eff0c96b5` (the 4 version sites; the CHANGELOG entry already existed from the merge resolution — disclosed deviation from the 5-file bump convention).
Content tip (before this HANDOFF commit) = `95a00d2d995cc6ac8fa415a7e08c1332bcbc9132`; this HANDOFF commit lands on top of it; **tag `v0.32.119` is cut at the HANDOFF-inclusive tip** (ADR-009: the tag exists before `stage.sh`; the front door orchestrates tag + stage — this lane owns the commit the tag points at).
Release mode: STAGE ONLY — no promote, no restart, no live act. The live views satellite unit `ensemble-satellite-views@live.service` was OBSERVED read-only (`status`/`list` verbs only, front-door authorized 2026-12-21) and never acted upon.

**Live facts this lane depends on (verified read-only 2026-12-21 ~10:30Z):** the satellites cutover is COMPLETE (the views satellite IS the user-bus transient unit `ensemble-satellite-views@live.service`, active on `releases/v0.32.114`; the legacy `ensemble-views.service` is absent on both buses and from every guard path ⇒ the pre-cutover guard is a no-op on live). The live satellite binds **192.168.1.151:9850** (its own startup line). Live runs **v0.32.114 = the broken ROLL path**; v0.32.115 (fc54e7102) and v0.32.116 (b6bf2987) carry NONE of this work (the token-cost lane's decisions record the monitor as deferred) ⇒ **the next live promote must carry this release (≥ v0.32.119) or it risks another silent satellite drop.**

## Gate on the amended tree (counts)

9/9 scoped packs PASS, run serially from THIS worktree under the fleet RAM saturation (every refusal quoted + timestamped in the lane report; refusals are environment, never reds):
- `satellites_unit_test` **464 passed** (3.13 canonical and 3.14 worktree interpreters)
- `satellites_roll_mutation_test` BASELINE GREEN + **M1 M2 M3 M4 M20 M21 M22 RED→GREEN**
- `satellites_monitor_pins_test` **29 unit pins** + BASELINE GREEN + **M5–M19 RED→GREEN** (15)
- `satellites_promote_handback_test` **53 assertions**; `satellites_promote_handback_mutation_test` control GREEN + **M-A M-B M-C RED** (red-by-contract)
- `satellites_roll_rehearsal_test` S4-FULL loud (`start-failed:unit-busy` + alarm, 7 `daemon.satellites` lines) · S2-FULL/S3-FULL `started:ok` (S2 with the full DD6 tuple) · S1 refusal + alarm
- `satellites_e13_versioning_test` PRE/V2/V1/V3/V4a/V4c PASS · `satellites_nc_lifecycle_test` all PASS (NC13 NV by design) · `satellites_nc_killpath_test` NC3–NC7 PASS — the last three ONLY after the harness portability fix below
- `bash -n` clean on every touched shell file; import smoke resolves `daemon.__file__` INSIDE the worktree
- NOT run (by rule): Tier-2 whole-tree dual-side (`daemon/api.py` core seam ⇒ tester-owned), `satellites_nc_gate_test` G3/G4 (pre-existing FAIL/NV at base ⇒ tester-owned), the rig-level monitor leg (S3-MONITOR recipe ⇒ tester).

## Commits (chronological)

**Phase 1 (on 672022fce):** `63ad0c69f` fix(satellites) roll silent-exit — no silent END; lost-race only for a verified peer; bounded in-roll retry; start-pending write-ahead; verified-before-done; done-callback; port_holder noise · `27f6f8c6f` feat(upgrade) promote hand-back check · `69bd2eaf8` docs plan + decisions §0b/D13 + tester repro · `af39eb328` feat(satellites) default-ON re-ensure monitor · `d5371c09b` docs(tester) raw mutation evidence (*.log.txt) · `56ff84699` chore exec-bit parity · `21343c22e` `! New version 0.32.116` (superseded).
**Re-sync + re-cut:** `579d543ae` merge(origin/latest) · `eff0c96b5` `! New version 0.32.119`.
**Amendment pass (this commit series; subjects):** `test(satellites)` proof harness worktree-portable + tier-file precedent · `fix(upgrade)` hand-back bind-host + env-scope skip + mutation leg · `fix(satellites)` monitor deterministic-refusal stand-downs + ENSURE=0 kill switch + W1/W2/W3/W7 + M5–M19 · `fix(satellites)` DD6 roll-path conformance + vocabulary + G1 log-half + bounded occupancy reads + M20–M22 + `__all__` · `docs(satellites)` registries + runbook + decisions §0c + plan §8 · this HANDOFF.

## What changed

**Root cause (confirmed; Dev Report 2026-12-20 + tester S4-FULL):** the E13 roll killed the old satellite, the immediate `systemd-run --unit=<same name>` collided with the still-registered dying transient unit (`already-exists`), the G3 rule read the collider AFTER the collision and fail-opened to "benign lost race" ⇒ `started:lost-race` with NO log, NO alarm, NO replacement; the boot ensure was fire-and-forget (no done-callback); a second silent path: an unresolvable listener pid ⇒ `refused-version-unestablished`, no alarm. Live incident r-20261220-200341-094a: views down 20:10:15Z→20:22:56Z.

**Fix (G1–G9 → DD1–DD11, decisions §0b/D13):** ONE terminal emitter (`_Auditor.finish`: log + audit, dedupe) on every exit; lost-race only for a verified-serving peer; bounded in-roll retry on the ghost collision (`start-failed:unit-busy` + alarm at the cap); `start-pending` write-ahead with `roll_generation` linkage; verified-before-done; ensure done-callback (`ensure:exception`); loud occupancy refusals; aggregated `port_holder` noise; NEW `backoff.py`; the **default-ON re-ensure monitor** (`monitor.py`: stand-down/act/exhausted/cooldown, `reensure:attempt|recovered|exhausted`, kill switch `ENSEMBLE_SATELLITES_REENSURE=0`); the **promote hand-back check** (`lib.sh` `satellite_handback_check` after `lock_release`, non-fatal, journals `satellite rolled: ok|FAILED <reason>`); runbooks; `ensure.md`/`PACKS.md` mapping.

**Amendment pass (independent review CHANGES-REQUIRED → fixed → APPROVE; decisions §0c):** **C1** the hand-back livez URL targets the deployment's BIND HOST (override → unit `Environment` → manifest default; the full-URL target field still wins; unresolved ⇒ UNDETERMINED, never a loopback probe) — a loopback probe could never go green on live (192.168.1.151). **C3** the monitor never retries deterministic refusals (`skipped-gate`/`refused-predicate:*` stand down, no attempt consumed); `ENSEMBLE_SATELLITES_ENSURE=0` stops the monitor at `start()`; `armed=False` ⇒ stand down. **W1** unit state with `error` ⇒ UNKNOWN ⇒ stand down. **W2** audit write `wait_for`-bounded, read via `to_thread`. **W3** sleeps inside the try + monitor done-callback. **W7** mid-roll guard by roll-generation linkage. **W4** vocabulary single source. **W5** env-scoped hand-back target with a named skip row. **W6** DD6 tuple on the roll path (absent key ≠ proof). **G1 log half** pinned; **#13** occupancy reads bounded. **Test-infra (pre-existing, surfaced by running packs from a non-build worktree):** `satellites_phase1_proof.py` hard-coded `WT` to the build worktree (now derived from the script location, `SATELLITES_PROOF_WT` override) and depended on a leftover tier file (now the NC12 `{}` precedent, rig-created + escape-guarded cleanup).

## Post-merge steps for the front door / giter

1. Merge the branch to `latest` (`scripts/upgrade/lib.sh` + `promote.sh` + `daemon/api.py` are in the change set — expect possible conflicts with the 67-commit advance; this lane already re-synced onto `76fdca5d5`).
2. Re-derive the slot at push time; if 0.32.119 was taken meanwhile, re-bump the 4 sites + the CHANGELOG heading and report the final tag + source sha.
3. Annotated tag `v0.32.119` on the HANDOFF-inclusive tip (house pattern: `v0.32.116` → `b6bf2987`/`76fdca5d5`), pushed.
4. Scripts-pin advance at STAGE (`ENSEMBLE_UPGRADE_SCRIPTS_DIR` → a tree whose HEAD has the merge as ancestor; `docs/deployment.md:605`, hand-back runbook §9.2); §9.1 two-sided `PIPELINE_SCRIPTS_FLOOR_COMMIT == PIPELINE_SCRIPTS_REV` if the ceremony consumes the hand-back check.
5. Tester legs on the exact staged tree: Tier-2 whole-tree dual-side; `satellites_nc_gate_test` G3 (the race loser must now be loud — `peer_verified` lost-race or `unit-busy`, never silent); S3-MONITOR rig leg (`monitor.run_once()` against the port-free shape ⇒ `reensure:attempt` + `reensure:recovered`).
6. Keep `satellite_rolled`/`satellite_handback` UNREGISTERED in `daemon/tools/upgrade_journal.py` `ALERT_KIND_BY_EVENT` (non-fatal check — front-door decision).

## Known risks / deferred / not-verifiables

- Tier-2 whole-tree dual-side, the G3 real-rig leg and the S3-MONITOR rig leg: DEFERRED → tester (this lane may not run them).
- The hand-back check and the monitor run for the first time on the live host only at the next promote/boot — not verifiable from a stage-only lane.
- `CLEANUP: DIRTY` in the rig packs is the census flagging the LIVE satellite unit present on the host (observed only, never touched).
- Cosmetic: one P-j pin docstring overclaims its discrimination; `test_roll_retry.py` lacks a trailing newline; the hand-back coder's report overstated its §9.1 insert (+62 claimed, ~28 actual); it also edited `satellites-cutover.md` against a single-owner instruction (no damage — the three writers' hunks coexist, verified).
- Process: three child instances wedged in bash under the fleet RAM saturation (anomalies a0104d81, cb5337b8, 0899dc3c) — one replaced, two revived once; the environment refusals are quoted in the lane report.
