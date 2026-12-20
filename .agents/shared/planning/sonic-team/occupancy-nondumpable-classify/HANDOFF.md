# HANDOFF — Occupancy gate instrument fix: non-dumpable same-uid pids are CLASSIFIED by a privileged read-only proof (stage only)

HANDOFF_PATH = .agents/shared/planning/sonic-team/occupancy-nondumpable-classify/HANDOFF.md
ABSOLUTE = /home/nea/ensemble-src-wt-occupancy-nondumpable-classify/.agents/shared/planning/sonic-team/occupancy-nondumpable-classify/HANDOFF.md

- Commission: sonic-leader, 2026-12-20 — `occupancy-nondumpable-classify` (standard path, STAGE ONLY, next free slot ≥ v0.32.110). NO LIVE ACT: gpg-agent untouched, the retire `--apply` NOT re-run (the re-run is the maintenancer's, job a2a5962e).
- Base: `origin/latest` `c7658a5eee0d827b1f27171023f5d89c0c76f662` (live v0.32.109; unchanged at FINALIZE).
- Integration branch: `sonic/occupancy-nondumpable-classify` in `/home/nea/ensemble-src-wt-occupancy-nondumpable-classify`.
- Modules (one dispatch wave, disjoint files): `sonic/occupancy-proof-instrument` tip `47e3c33a9` (slot 1, merged `506b0f785`) · `sonic/occupancy-proof-docs` tip `c8067dfb4` (slot 2, merged `84d7dcc36`). Zero merge conflicts.
- Fix round 1 (integration review bounce to the instrument coder, F1–F4): module commits `188e0b8c4` + `47e3c33a9` — see "Known risks" for the record.

## Files touched across modules

Module `occupancy-proof-instrument` (core + executor + tests + mutation matrices):
- `scripts/maintenance/disk_reclaim_eligibility.py` (+397/−51)
- `scripts/maintenance/retire_stage_trees.sh` (+149/−3)
- `tests/unit/test_disk_reclaim_eligibility.py` (+277 — class `TestPrivilegedPidProof`, 23 tests)
- `tests/unit/test_retire_stage_trees.py` (+181 — 9 `test_nd_*` seam tests)
- `tests/occupancy_nondumpable_core_mutation_matrix.md` (NEW, 9 mutants)
- `tests/occupancy_nondumpable_executor_mutation_matrix.md` (NEW, 4 mutants)

Module `occupancy-proof-docs` (runbooks + doc pins + pack registry):
- `docs/runbooks/stage-tree-lifecycle.md` (+54 — §S4b item 6 amendment note + NEW item 6b, dated 2026-12-20)
- `docs/runbooks/disk-stage-tree-retire.md` (+15 — dated cross-reference)
- `tests/unit/test_stage_tree_lifecycle_docs.py` (+61 — 6 new pins)
- `.agents/tester/PACKS.md` (3 existing rows' description cells refreshed; NO new pack, no command cell changed)

Union: 10 files, +1123/−54 vs base. Release-lane house bump (5 files) lands on top — see "Release".

## What changed

ROOT CAUSE (file:line at base `c7658a5ee`):
- `scripts/maintenance/disk_reclaim_eligibility.py:2348-2386` — `evaluate_occupancy`: a same-uid pid with `leg_errors` is appended to `unknown_reasons` (⇒ UNKNOWN) unless `_pid_is_out_of_scope_by_cgroup` (`:2187-2212`) exempts it; that predicate matches ONLY the owner's `user.slice/user-<uid>.slice/user@<uid>.service/init.scope` leaf (`_user_manager_init_scope` `:2179`). The exemption vocabulary lives there and in the runbook `docs/runbooks/stage-tree-lifecycle.md` §S4b item 6 (base `:498-519`).
- The `PermissionError` tokens are produced by `_scan_pid_legs` (`:3713-3783`) → `_read_link` (`:3451`) / `_read_fd_paths` (`:3465`): a NON-DUMPABLE same-uid process denies `cwd`/`exe`/`fd`/`maps` to its own uid while `status`/`comm`/`cgroup`/`cmdline` stay readable — so the uid IS known, the cgroup is `app.slice/gpg-agent.service` (not the leaf), and the row is UNKNOWN.
- `scripts/maintenance/retire_stage_trees.sh:1900-1913` — the per-removal gate calls `occupancy_merged` (`:1225-1239`) = `merge_occupancy_legs` (core `:2771-2858`), a STRICT merge: lsof leg COMPLETE + holder-free, `/proc` leg UNKNOWN ⇒ merged UNKNOWN ⇒ `REFUSE(now-occupancy-unknown)` rc=4 for every RETIRE tree (incident: 3 trees, pids 993778 / 1007394).

THE FIX (classify, don't refuse — fail-closed unchanged):
- Core (pure, no subprocess): `PROOF_COMPLETE`/`PROOF_ERROR`/`PROOF_VANISHED`; `PrivilegedPidProof`; `privileged_probe_command(pid)` = `("sudo","-n","--","lsof","-a","-p","<pid>","-Fpn")` — the ONE allow-listed READ-ONLY leg (it alone covers all four unreadable leg classes cwd/exe/maps/fd; `ls -l`/`stat` cannot cover maps, so no other command is spawned); `probe_unreadable_pid(pid, run_capture=…)` classifies through the EXISTING `parse_lsof_fpn` contract (rc None ⇒ `sudo-probe-spawn-failed`; rc=1 + EMPTY stderr = no names ⇒ `PROOF_VANISHED` only when the pid dir is gone, else `lsof-no-names-pid-alive` ERROR; rc≥2 / stderr content / timeout ⇒ ERROR); `parse_pid_probe` (test-seam fixture parser; any malformation ⇒ `pid-probe-fixture-invalid`, incl. `complete` with empty paths); `unclassified_unreadable_pids(scan, owner_uid)` (uid KNOWN and == owner, leg errors, NOT cgroup-exempt; uid-unknown rows are never proof-classified); `evaluate_occupancy(..., privileged_proofs=)` consults a proof ONLY inside the same-uid `leg_errors` branch AFTER the cgroup check — a readable pid's own legs decide (a proof NEVER exempts a readable holder). COMPLETE proof: a captured path AT/BELOW the tree's real root ⇒ HELD (`proc:pids:<pid>:proof:<source>`); an unparseable captured name ⇒ UNKNOWN; an empty-path COMPLETE ⇒ UNKNOWN (`…:no-paths`, fail-closed hardening F3); holder-free ⇒ CLEARED (`cleared_pids`/`proof_legs` on the decision; the pid's leg errors never reach the reasons). ERROR ⇒ `proc:pid=<pid>;proof=<source>:<error>` + the existing UNKNOWN path. VANISHED ⇒ counted vanished, contributes nothing. NOT_HELD reason gains `;proc:cleared:pid=<pid>:leg=<source>` only when something was cleared (the bare `proc:no-in-scope-holder` is byte-unchanged otherwise). Shared helper `_evaluate_captured_names` is now the ONE name semantics for the lsof leg and the proof.
- Executor: `--pid-probe-fixture FILE` (CLI-only TEST SEAM, trailing argv slot 14; no env form); `Ctx.pid_proofs(scan, owner_uid)` cached per owner uid, built lazily — no unreadable pids ⇒ no subprocess; participation: VOCAB import failed ⇒ abstain; fixture ⇒ `parse_pid_probe` (unreadable/invalid file ⇒ every pid a NAMED `PROOF_ERROR`); `proc_root != /proc` without a fixture ⇒ ABSTAIN (never a real sudo probe against fixture pids); else the real `sudo -n -- lsof -a -p <pid> -Fpn` (60 s bound; TimeoutExpired/OSError ⇒ timed_out / spawn-failed). ONE new STDERR line `pid-probe telemetry: state=complete(source=sudo|fixture;probed=N;cleared=N;held=N;error=N;vanished=N;elapsed_ms=N)` (exact per-pass counts; `state=abstained(reason=…)` / `state=not-needed`). INVARIANTS KEPT: 7 stdout prints, 15 top-level JSON keys, the `occupancy=` token, the `REFUSE(now-occupancy-unknown) … reason=held:|unknown:` line shape, text stdout byte-identity across runs.
- NO name whitelist: no predicate reads `comm`; the cgroup vocabulary is unchanged; `gpg-agent` appears only in comments/tests. Pinned: `test_comm_never_decides`, `test_readable_holder_not_exempted`.
- Runbook: §S4b item 6 carries an AMENDED-2026-12-20 note beside the 2026-12-16 text (kept verbatim); NEW item 6b documents the leg, scope, completeness contract, outcomes, no-name-whitelist, seams, telemetry and receipt invariants; the retire runbook cross-references it.

## What is UNTESTED

- The `--apply` path on the REAL host (by fence): no real removal was run; the apply-mode behaviour is proven only through the `--proc-root` + `--pid-probe-fixture` seam (`test_nd_proof_clears_dry_run_and_removes_on_apply` removes a synthetic tree; held/error/missing/malformed/abstain each refuse with rc=4 and the tree survives).
- No pytest spawns a REAL non-dumpable process (no `prctl(PR_SET_DUMPABLE,0)` helper): the leg shape is modelled by a chmod-000 `fd` dir (same `PermissionError` tokens for the same uid) + `comm=gpg-agent` + an `app.slice/gpg-agent.service` cgroup. The REAL path is evidenced by the read-only real-host dry-run below (live non-dumpable `gpg-agent` pid 1007394 classified by the real `sudo -n -- lsof -a -p` proof: `probed=1;cleared=1`), not by a pytest.
- The real sudo probe's ERROR branches on the host (timeout / rc≥2 / sudo refused) are exercised only via the fake `run_capture` (core) and the fixture `error` state (executor); the host's sudo is `NOPASSWD: ALL`, so the refusal branch was never reachable live.
- Integration seams created by the merge: none beyond the two modules' contract boundary (docs describe the instrument's tokens; the instrument does not read the docs). The doc pins assert runbook text only.
- Pre-existing, NOT ours: `tests/unit/test_persona_neutrality.py::test_the_shipped_trees_carry_no_persona_lore_titles` fails at base on `tests/unit/tools/test_scheduling_cancel_system_owned.py:105` (untouched by this commission; reproduced at base in a clean base worktree).

## Known risks

- The proof is a POINT-IN-TIME capture: a pid that opens a handle under the candidate between the proof and the `git worktree remove` is not seen (same TOCTOU class as the existing lsof leg; the gate re-decides per removal, fresh pass per tree). A pid recycled between the scan and the probe would be probed under the new owner's identity — not start-time-checked (negligible window; noted).
- A COMPLETE proof trusts lsof's per-pid listing as the full open set (cwd/txt/mem/fd) — the same trust the primary lsof leg already places in lsof. An lsof that silently omits a process's files would under-report; the stderr/rc contract is the guard.
- Proof scope excludes uid-UNKNOWN rows (hidepid shapes): those still rely on the cgroup ruling alone and stay UNKNOWN ⇒ REFUSE (unchanged behaviour; documented).
- Fix round record (honest): the instrument coder's first tip `cbc6b67f6` committed the executor WITH mutant E1 live (malformed fixture ⇒ empty proofs) and inflated telemetry counts; its "336 passed" claim did not hold (I reproduced 1 RED). Bounced F1–F4; fixed tip `47e3c33a9` (`grep -c MUTANT` == 0 on both sources; matrices re-recorded with true pre-edit shas: core `09995411…`, exec `510f7d80…` — equal to the merged files' sha256). E2/E3 mutants trip only the abstain pin (the coder's own note).
- The real-host dry-run below read the LIVE gpg-agent via `sudo -n lsof` (read-only). It is not an apply; the maintenancer's re-run (job a2a5962e) decides the actual retirement.

## How to verify

On the MERGED tree (`/home/nea/ensemble-src-wt-occupancy-nondumpable-classify`, canonical venv, no bytecode):
```
PYTHONDONTWRITEBYTECODE=1 /home/nea/ensemble-src/.venv/bin/python -m pytest \
  tests/unit/test_disk_reclaim_eligibility.py tests/unit/test_retire_stage_trees.py \
  tests/unit/test_stage_tree_lifecycle_docs.py tests/unit/test_packs_row_citations.py \
  -q -p no:cacheprovider --deselect tests/unit/test_retire_stage_trees.py::test_real_inventory_partition_canary
# expect: 373 passed, 1 deselected (245 + 95 + 29 + 4 collected)
grep -c MUTANT scripts/maintenance/retire_stage_trees.sh scripts/maintenance/disk_reclaim_eligibility.py   # 0 / 0
sha256sum scripts/maintenance/retire_stage_trees.sh scripts/maintenance/disk_reclaim_eligibility.py
# 510f7d80a17bd0e622f5c690029c8a24e6814468cb57aa18a0b148deb70d0445  retire_stage_trees.sh
# 0999541131358d1bd38077babcbe2c34979f0bea6c6bc1df3d36cd7aca4071eb  disk_reclaim_eligibility.py
```
Real-host READ-ONLY dry-run (run twice from /tmp; NO `--apply`; inputs = the incident evidence's run-2 census + instance-status):
```
EV=/home/nea/agents-ensemble/data/evidence/stage-tree-retire-20261220-v032109-close
cd /tmp && PYTHONDONTWRITEBYTECODE=1 timeout 300 bash <merged-tree>/scripts/maintenance/retire_stage_trees.sh \
  --repo /home/nea/ensemble-src --install-root /home/nea/agents-ensemble \
  --current v0.32.109 --rollback v0.32.103 \
  --census $EV/60-run2-census.json --instance-status $EV/60-run2-instance-status.json
```
Measured on the merged tree with the live non-dumpable `gpg-agent` (pid 1007394) present: rc=0, `candidates=15 keep=1 refuse=11 retire=3` (same partition as the incident run), and for `wt-stage-v0.32.104-qa`, `wt-stage-v0.32.106`, `wt-stage-v0.32.107`:
`occupancy=not-held reason=lsof:no-all-uid-holder;proc:no-in-scope-holder;proc:cleared:pid=1007394:leg=sudo-lsof-p`
`pid-probe telemetry: state=complete(source=sudo;probed=1;cleared=1;held=0;error=0;vanished=0;elapsed_ms=71)`; stdout BYTE-IDENTICAL across the two runs (`cmp`). The pre-fix instrument (v0.32.109 copy) returned `occupancy=unknown` for the same three trees under the same agent (incident evidence 64-run2-apply-stderr.txt).

## Bash-raises used

none — no foreground command exceeded the 600 s default (baseline suite 83 s; merged verification 111 s; the two real-host dry-runs ~20 s each). The release builds/stage run as background `proc` jobs where long.

## Complexity self-assessment

**medium** — two disjoint modules (instrument: one pure core function family + one executor seam; docs), no schema/daemon/frontend change, the security-sensitive part is a pure classification with explicit fail-closed tests and 13 mutation-proven permissive paths; the risk sat in the seam/telemetry plumbing, which the integration review caught (fix round 1). Verdict reached after explore → plan → split, before dispatch. No handover raised; no override. The instrument module was kept as ONE coder module (core + executor) because the executor's tests import the core contract — a parallel split would have left one coder red until the other merged.

## Release

- **Slot:** `v0.32.110` — free at push time (`git ls-remote --tags origin refs/tags/v0.32.110` = 0 refs; v0.32.109 = live). Resolved at push, never re-cut.
- **Base / FINALIZE:** `origin/latest` = `c7658a5eee0d827b1f27171023f5d89c0c76f662` at merge AND at FINALIZE (`git fetch origin latest` — unchanged; no re-sync merge needed).
- **Bump (slot 3):** `sonic/occupancy-proof-bump` tip `8aee94fed` (`! New version 0.32.110`; 5 files: the CHANGELOG `## [v0.32.110] — 2026-12-20` section inserted above `## [v0.32.109]` + `pyproject.toml` + `daemon/__init__.py` + `tests/test_api.py` + `uv.lock`), merged `da2f67212` = integration tip = tag. `tests/test_api.py -k health_check` → 1 passed.
- **Push order (explicit refspecs, never `--tags`, never force):** `git push origin sonic/occupancy-nondumpable-classify:latest` (ff `c7658a5ee..da2f67212`) FIRST, then `git push origin refs/tags/v0.32.110`. Verified: `git ls-remote --tags origin refs/tags/v0.32.110 'refs/tags/v0.32.110^{}'` → object `dcac9daa60be48afe112e45148f4a05235a29dc9`, peeled `da2f67212cb17b18f88dc9ee5acee684398890c8`; `refs/heads/latest` = `da2f67212…`.
- **Staged:** `v0.32.110` at `/home/nea/agents-ensemble/releases/v0.32.110` (181M), `staged_at=2026-12-20T11:54:19Z`, `source_commit=da2f67212cb17b18f88dc9ee5acee684398890c8`, `binary_version=0.32.110` == `pyproject.toml` == `daemon/__init__.py` == `uv.lock` entry, `binary_sha256=0dc996dbe304cb4d48b358ce9de6e8806c3d38777bf7d7bb66f6d86fa6223caa`, `frontend_tree_sha256=dccc6f832bd6d22956642ce74ba7117578a0d8fbc5383de5d7e7daec7ffa1394`, `known_schema_gen=20261219_120000_create_satellite_audit_events.sql`, `contains_contract_phase=true` (the pre-existing satellites migration, already staged since v0.32.104).
- **rollback_safe=true, source=explicit=true** (`ENSEMBLE_ROLLBACK_SAFE=1`): the migration delta v0.32.109 → v0.32.110 is **EMPTY** (`git diff --name-only v0.32.109 da2f67212 -- daemon/migrations/versions/` = 0 files — this commission adds zero migrations), so `=1` is the rule-letter choice. `stage.sh live` ran WITHOUT `--allow-stale-stage`; no FRESHNESS OVERRIDE fired. Journal (`releases/state.json` history): `stage-scripts-advance` 11:54:50Z + `staged` 11:55:06Z. `current` untouched → `releases/v0.32.109`.
- **Builds in the isolated stage tree (detached at the tag, `dist/`+`frontend/dist/` absent first):** FE `bash scripts/upgrade/_build_frontend.sh` rc=0 (corepack + `npm ci --prefer-offline` + `npm run build` incl. qa-app; sidecar `git_head=da2f67212 dirty=false build_at=2026-12-20T11:48:11Z build_tool=npm run build:frontend artifact_sha256=3b56cfba7c30d7b3adb9d870a3f9a0a4491a0ee3151f12a59276d33959c6a071`); `stage.sh live` rc=0 (PyInstaller via uv; BE sidecar `git_head=da2f67212 dirty=false build_at=2026-12-20T11:52:07Z build_tool=pyinstaller:ensemble.spec artifact_sha256=0dc996db…` == `manifest.binary_sha256`). Daemon-child-shell pins used: `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0`, `ENSEMBLE_RAM_GUARD=0`.
- **Staged payload carries the fixed instrument:** `releases/v0.32.110/scripts/maintenance/retire_stage_trees.sh` sha256 `510f7d80a17bd0e622f5c690029c8a24e6814468cb57aa18a0b148deb70d0445` + `disk_reclaim_eligibility.py` sha256 `0999541131358d1bd38077babcbe2c34979f0bea6c6bc1df3d36cd7aca4071eb` (= the merged files), `--pid-probe-fixture` present. STAGED-COPY read-only dry-run (live gpg-agent pid 1007394 alive): rc=0, `candidates=16 keep=2 refuse=11 retire=3` (`staged=v0.32.110` auto-detected → KEEP), `pid-probe telemetry: state=complete(source=sudo;probed=1;cleared=1;held=0;error=0;vanished=0;elapsed_ms=75)`.
- **NO promote, NO daemon restart, NO live act** (gpg-agent untouched; the retire `--apply` re-run belongs to the maintenancer, job a2a5962e).
- **Stage tree:** `/home/nea/ensemble-src-wt-stage-v0.32.110` — claim row `wt.claim.stage-v0.32.110` written BEFORE `stage.sh` with the WRITTEN FIELDS `release_version=v0.32.110`, `stage_tag=v0.32.110`, `head_sha=da2f67212…`, `state=staged`, `branch=none`, `slug=stage-v0.32.110`; left in place for the ceremony lane (G3-protected release-stage tree).
- **Close Gate receipts (my trees; all four guards evaluated per tree, verbs run per tree):**
  - `wt-close: path=/home/nea/ensemble-src-wt-occupancy-proof-instrument branch=sonic/occupancy-proof-instrument tip=47e3c33a9 guards=G2,G1,G3,G4 rc=0 kv=wt.claim.occupancy-proof-instrument,wt.active.sonic/occupancy-proof-instrument.occupancy-proof-instrument`
  - `wt-close: path=/home/nea/ensemble-src-wt-occupancy-proof-docs branch=sonic/occupancy-proof-docs tip=c8067dfb4 guards=G2,G1,G3,G4 rc=0 kv=wt.claim.occupancy-proof-docs,wt.active.sonic/occupancy-proof-docs.occupancy-proof-docs`
  - `wt-close: path=/home/nea/ensemble-src-wt-occupancy-proof-bump branch=sonic/occupancy-proof-bump tip=8aee94fed guards=G2,G1,G3,G4 rc=0 kv=wt.claim.occupancy-proof-bump,wt.active.sonic/occupancy-proof-bump.occupancy-proof-bump` (branch `-d` after `--set-upstream-to=origin/latest`: an upstream-less branch would check the CURRENT HEAD; set explicitly)
  - `wt-close: path=/home/nea/ensemble-src-wt-occupancy-nondumpable-classify branch=sonic/occupancy-nondumpable-classify tip=da2f67212 guards=G2,G1,G3,G4 rc=0 kv=none` — the integration tree; closed right after this HANDOFF refresh commit is pushed (its receipt is in the leader report).
  - `wt-refuse: path=/home/nea/ensemble-src-wt-stage-v0.32.110 guard=G3 reason=release-stage-tree (detached at tag v0.32.110 + both build-provenance sidecars) — left in place for the ceremony lane; claim row wt.claim.stage-v0.32.110 carries written release_version=v0.32.110 + stage_tag=v0.32.110 and is NOT deleted by this lane`
  - `registry: before=133, after module closes=130, after integration close=129 (+ the stage tree remains as the G3 class member)`
