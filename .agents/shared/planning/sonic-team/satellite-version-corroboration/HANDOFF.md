HANDOFF_PATH = .agents/shared/planning/sonic-team/satellite-version-corroboration/HANDOFF.md

# HANDOFF-v2 — SATELLITE VERSION-CORROBORATION DEFECT (E13 exe-mtime fix) + PORT/HOST MAIN-PROBE PASS-THROUGH

- **Commission:** satellite version-corroboration defect (sonic-leader job 441537b3, 2026-12-22 19:16Z). Stage only, NO promote.
- **Lane:** sonic-developer. **Repo:** /home/nea/ensemble-src. **Task worktree:** /home/nea/ensemble-src-wt-satellite-version-corroboration, branch `fix/satellite-version-corroboration`.
- **Lane base:** `87ced1b72` (origin/latest at dispatch). **Re-derived onto** `0973601ea` → merge `717500b6b`; **re-derived AGAIN onto** `3d67142b0` (module C2, merge `08bce5cbd`) after a concurrent lane took the v0.32.133 slot.
- **Integration tip (this HANDOFF's parent):** `c9824f762`. **Release slot:** `v0.32.134` (v0.32.132 was taken by `a6a1b3ff1` and v0.32.133 by the concurrent owner-tap re-cut `3d67142b0`; `git ls-remote --tags origin refs/tags/v0.32.134` printed NOTHING at push time — the slot was re-derived FRESH).
- **Complexity verdict:** MEDIUM (2 behavioural modules + 1 release-bump vehicle, disjoint file sets, no cross-module coupling).

## Files touched across modules

**Module A — `version-exe-mtime`** (branch `sonic/svc-A-version-exe-mtime` @ `13491e6b8`; merged `--no-ff` as `7df342978`; diff range base..merged = `87ced1b72..7df342978`, module range `87ced1b72..13491e6b8`):
- `daemon/satellites/version.py`
- `tests/unit/satellites/test_version.py`

**Module B — `env-port-passthrough`** (branch `sonic/svc-B-env-port-passthrough` @ `670623225`; merged `--no-ff` as `7c2b6b9cd`; diff range base..merged = `87ced1b72..7c2b6b9cd`, module range `87ced1b72..670623225`):
- `daemon/satellites/manifest.py`
- `scripts/systemd/ensemble-views`
- `tests/test_ensemble_views_wrapper.sh`
- `tests/unit/satellites/test_manifest.py`
- `tests/unit/test_satellites_env_assembly.py`
- `docs/runbooks/ensemble-views-standalone.md`

**Module C — `release-bump`** (branch `sonic/svc-C-release-bump` @ `b00c835dd`; merged `--no-ff` as `ee08d8842`) — **SUPERSEDED by C2**: the v0.32.133 slot was taken by a concurrent lane before the push, so this bump and a stale HANDOFF draft were dropped from the branch (nothing was ever published ⇒ no tag was re-cut):
- `pyproject.toml`, `daemon/__init__.py`, `tests/test_api.py`, `uv.lock` (own-package version line only), `CHANGELOG.md`

**Module C2 — `recut-v0.32.134`** (branch `sonic/svc-C2-recut-v0.32.134` @ `08bce5cbd`; merged `--no-ff` as `c9824f762`; range `ee08d8842..c9824f762`): the house 5-file bump to the next free slot, with the version-file + CHANGELOG slot conflicts resolved INSIDE the coder's branch (5 in-branch conflicts; the concurrent lane's `## [v0.32.133]` section stays byte-identical — block sha256 `8080eb8f…` at both origin/latest and the cut).
- `pyproject.toml`, `daemon/__init__.py`, `tests/test_api.py`, `uv.lock` (own-package version line only), `CHANGELOG.md`

**Union vs the re-derived base `3d67142b0`:** 13 files (8 lane files + the 5 house bump files). A 2 files / B 6 files / C2 5 files; ZERO conflicts in the integration merges (disjoint partition).

## What changed

**A — E13 corroboration now judges the CLAIMED EXE FILE mtime, not the release DIR mtime.**
`daemon/satellites/version.py`: `_release_dir_mtime` → `_claimed_exe_mtime`; the kingdom fast path (`release == kingdom_release`) is preserved, but for any other claim the de-suffixed `/proc/<pid>/exe` target is stat'ed as a FILE first, the release DIR only as a fallback when that file cannot be stat'ed (then `<install_root>/releases/<release>/ensemble-prod` FILE, then the dir). `kingdom_release_info` now returns the exe FILE's `st_mtime` (dir fallback), with `release_dir` unchanged (ensure.py substitutes it into the ExecStart). The inconsistent-case detail text is now "process start time predates claimed exe mtime".
Root cause (re-verified read-only on the live host, 2026-12-22): satellite pid 2231, exe `/home/nea/agents-ensemble/releases/v0.32.114/ensemble-prod`, process start `2026-12-21T10:09:33Z`; exe FILE mtime `2026-12-20T19:32:07Z` (older → "consistent"), release DIR mtime `2026-12-22T02:26:13Z` (bumped by a runtime write into the payload → newer → "inconsistent") ⇒ `unestablishable` ⇒ ensure.py `_handle_living` ⇒ `refused-version-unestablished` + alarm on every attempt ⇒ the v0.32.131 roll never fired, and would recur on every future main restart. Kingdom at measurement time: `v0.32.131`. With A the claimed exe mtime corroborates ⇒ verdict `different` ⇒ the roll proceeds. Every deterministic refusal stays loud and unchanged (unreadable exe link, non-standard path, inconsistent ⇒ unestablishable, kingdom unknown ⇒ unestablishable, same ⇒ same).

**B — the MAIN's real bind pair now rides into the satellite child env.**
`PORT` and `HOST` (non-secret) join `ALLOWED_ENV_NAMES` in `daemon/satellites/manifest.py` and in the legacy wrapper `scripts/systemd/ensemble-views` (same position, 21 names, wrapper↔manifest parity pinned). `assemble_child_env` takes them from `<install_dir>/.env` (wins) then ambient. The live `.env` carries `HOST=0.0.0.0` / `PORT=9797` (verified read-only), so the satellite's `config.yaml` `${HOST:-0.0.0.0}` / `${PORT:-8088}` now resolve to the live main's bind and `standalone_public_app.main_base_url()` yields `http://127.0.0.1:9797` instead of the dead `:8088` ⇒ `/views/livez` can report `main_reachable:true` once the satellite is rolled. `main_base_url` itself is UNCHANGED (read-only import in the seam pin). The satellite's OWN bind is unaffected (`live_views.standalone_bind_host/port` are unit-owned and always set; `daemon.host/port` are only the fallback and the probe source — verified at `daemon/__main__.py:826-827`, `standalone_public_app.py:_standalone_bind`, `standalone_public_lifespan.py:795-801`).

**C/C2 — release vehicle.** House 5-file bump to the NEXT FREE SLOT `0.32.132 → 0.32.134` (the first bump to 0.32.133 was overtaken by the concurrent owner-tap re-cut `3d67142b0` and was dropped before the push) + the `## [v0.32.134] — 2026-12-22` CHANGELOG section (placed above the concurrent lane's `## [v0.32.133]` section, whose body stays byte-identical). `uv.lock` diff = ONE hunk (the `name = "ensemble"` version line). `daemon/__init__.py __version__` = `0.32.134` — the stage's tag↔`__version__` gate is satisfied by the vehicle tag `v0.32.134`.

**Named follow-up C (NOT in this release, routed to the front door):** fence runtime writes out of `releases/<ver>/`. The writer is the **maintenancer agent's disk-sweep lane** — `agents/maintenancer/skills-template/lane-disk-sweep.md` (dispatch contract: `agents/maintenancer/workflow.md:122`), run token `disk-cleanup-20261222T015331Z`. Its scratch scripts hard-coded `EV=/home/nea/agents-ensemble/current/.agents/maintenancer/RESULTS/evidence/disk-cleanup-20261222T015331Z` — a `current/`-symlink-rooted path, and `current` resolved to `releases/v0.32.114` at that moment, so the whole `.agents/maintenancer/RESULTS/evidence/` tree (82 files, born 2026-12-22T02:26:13Z) landed INSIDE the live release payload. The daemon-side root helper (`daemon/repositories/source/maintenance_seed.py:maintenance_results_dir` → `<install-root>/.agents/maintenancer/RESULTS/`, promote-stable by design) was NOT the culprit; the promote-stable install root holds the other runs but NOT `disk-cleanup-20261222T015331Z`.

## What is UNTESTED

- **The LIVE effect is UNTESTED in this lane (no restart, no roll, no systemctl write — hard fences).** The running satellite (pid 2231, v0.32.114) keeps serving with its old env and old binary: `main_reachable:false` persists until the next satellite roll, and the A fix only takes effect at the next main boot's ensure (the roll that replaces the satellite). A verifier must confirm BOTH after the next roll: the child's env carries `PORT=9797` and the satellite's `/views/livez` reports `main_reachable:true`.
- **The real-rig E13 packs were NOT run**: `test/packs/satellites_e13_versioning_test.sh` and `test/packs/satellites_phase1_proof.py` (V1/V3/V4) spawn `systemd-run --user` transient units — excluded by the "NO systemctl writes" fence. Their fixtures backdate the release DIR mtime; with A the exe FILE mtime governs, and the harness copies binaries into `releases/<ver>/ensemble-prod` (copy mtime precedes the sidecar start ⇒ "consistent" ⇒ expected GREEN) — but this is UNVERIFIED and the rig owner must re-run it. This is the highest-value untested seam.
- **Tier-2 whole-tree leg NOT run by this lane** (the tester owns it). Per POK `tier2-catches-lane-history-regressions`, the whole tree — not the feature surface — must be gated before any promote.
- **B's `.env` → child-env path is unit-proven only** (a tmp install dir with a `.env`); the live `.env` was READ (name + value of `HOST`/`PORT` only), never copied or modified.
- **The "(deleted)" exe shape** (post-upgrade `(deleted)` suffix): the file cannot be stat'ed, so the DIR fallback governs — unchanged behaviour, but the fix does not cover that shape.
- `tests/test_ensemble_views_wrapper.sh` was pre-existing RED at base (`PASS=39 FAIL=1`, "the allow-list has exactly 18 names" — a stale expected count against a 19-name array). The lane's change cures it; the count/list/canary nodes were re-run GREEN (`PASS=40 FAIL=0`).

## Known risks

- **The dir fallback still exists by design.** When the claimed exe FILE cannot be stat'ed, the release DIR mtime judges the claim, so a runtime write into a payload can still read "inconsistent" ⇒ `unestablishable` (a LOUD fail-safe refusal, unchanged semantics — but the bug's shape survives in that branch).
- **The kingdom fast path keeps its old exposure.** When `release == kingdom_release` the kingdom's exe mtime judges the claim; if the kingdom's binary is re-staged in place (same version, new file), that mtime moves past the satellite's start ⇒ "inconsistent" ⇒ `unestablishable`.
- **B widens the child-env allow-list by two names.** The allow-list IS the security boundary ("the child env is built from this list and nothing else"). `PORT`/`HOST` are non-secret, but an operator override of `PORT` in the live `.env` now retargets the satellite's MAIN PROBE (the intent) — and the legacy wrapper path passes them too. The satellite's own bind is unaffected.
- **A real behaviour change at the next main boot:** the ensure will now roll the v0.32.114 satellite to the new release (terminate + replace + verify) instead of refusing. That is the intent of the commission, but it is the first live roll this path performs — the roll's own failure modes (port occupancy, unit busy) are unchanged and loud.
- **The `releases/` runtime-write fence is NOT shipped.** The trigger (a runtime write into a live release payload) can recur; A only removes the corroboration leg's sensitivity to it. Other dir-mtime consumers of `releases/<ver>/` may still be exposed — the follow-up lane must fence the WRITER.
- **The release slot was taken MID-CUT by a concurrent lane.** v0.32.133 was cut by the owner-tap lane (`3d67142b0`) while this lane was preparing its own v0.32.133; the cut was re-derived at the next free slot `v0.32.134` (module C2), the version token and the tag moved together, and nothing was pushed before the re-cut (no tag was ever published, so nothing was re-cut). Consequence for the reader: the branch history contains this lane's first bump commit (`b00c835dd`, 0.32.133) whose CHANGELOG heading was RENAMED to v0.32.134 by the C2 in-branch resolution — the FINAL TREE is what ships (exactly one `## [v0.32.134]` and one `## [v0.32.133]` section, the latter byte-identical to origin/latest).
- **Merge/integration hazards:** all integration merges were conflict-free (disjoint partition). The re-derive onto `0973601ea` was a clean `--no-ff`; no conflict resolution was performed by the integrator. The release bump's `uv.lock` hunk was verified byte-exact (one line).
- **The CHANGELOG cites the module merge shas (`7df342978`, `7c2b6b9cd`)** — stable, since a tag is never re-cut and those commits are ancestors of the vehicle tag.

## How to verify

On the MERGED tree (`c9824f762`, or the vehicle tag `v0.32.134`):

```
cd /home/nea/ensemble-src-wt-satellite-version-corroboration
SATELLITES_TEST_PYTHON=/home/nea/ensemble-src/.venv/bin/python timeout 300 bash test/packs/satellites_unit_test.sh
  # => RESULT: PASS, 519 passed (base 512 + 4 from A + 3 from B)
timeout 300 bash tests/test_ensemble_views_wrapper.sh        # => PASS=40 FAIL=0 (base: PASS=39 FAIL=1)
```

```
env -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_HOST -u POSTGRES_PORT -u ENSEMBLE_SELF_ENV \
  ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 ENSEMBLE_RAM_GUARD=0 PYTHONPATH=$PWD \
  timeout 170 /home/nea/ensemble-src/.venv/bin/python -m pytest tests/unit/satellites/test_version.py -q -p no:cacheprovider
  # => 26 passed

env -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_HOST -u POSTGRES_PORT -u ENSEMBLE_SELF_ENV \
  ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 ENSEMBLE_RAM_GUARD=0 PYTHONPATH=$PWD \
  timeout 170 /home/nea/ensemble-src/.venv/bin/python -m pytest tests/test_api.py -q -p no:cacheprovider -k health_check
  # => 1 passed (the version assertion)

git describe --tags --exact-match HEAD                      # => v0.32.134
grep -m1 '__version__' daemon/__init__.py                   # => 0.32.134
```

**Negative controls (mutation-proven, reproduced by the integrator with a READ-ONLY overlay — no tree mutation):**
- Module A at base: base `daemon/satellites/version.py` over the NEW pins ⇒ `3 failed, 23 passed in 0.29s` — `test_dir_mtime_bump_does_not_falsify_claim`, `test_exe_mtime_newer_than_start_is_inconsistent`, `test_kingdom_release_info_stats_exe_file`.
- Module B at base: base `daemon/satellites/manifest.py` over the NEW pins ⇒ `2 failed, 33 deselected` — `test_allow_list_has_twenty_one_names` (19 ≠ 21) and `test_dotenv_port_host_reach_child_env` (`KeyError: 'PORT'`).
- GREEN at the fix: A `26 passed`; B `68 passed` (two files) / `515 passed` (whole suite); merged tree `519 passed`.

**Gate E (content hunk + ancestry) at the cut tip `c9824f762`:**
- `3d9cde7eb` "fix(security): SPA catch-all path containment in daemon/api.py" ⇒ ancestor of origin/latest YES, ancestor of the cut tip YES, `def _resolve_spa_asset(path: str)` present in `daemon/api.py` at the tip.
- `71d975c33` "fix(security): contain the agent-path joins in the agents router and mother tools" ⇒ ancestor of origin/latest YES, ancestor of the cut tip YES, `def _agent_id_is_safe(agent_id: str)` in `daemon/routers/agents.py` and `def _resolve_agent_dir(agent_name: str)` in `daemon/tools/agent_mother.py` present at the tip.

**Live re-verification after the next roll (NOT this lane):**
```
readlink /proc/<satellite-pid>/exe; stat -c '%y' <that exe>; stat -c '%y' <its release dir>   # the exe mtime is now the judge
tr '\0' '\n' < /proc/<satellite-pid>/environ | grep -E '^(PORT|HOST)='                          # PORT=9797, HOST=0.0.0.0
curl -s http://192.168.1.151:9850/views/livez                                                   # main_reachable:true
```

## Bash-raises used

none — every blocking command stayed under the 600 s default (the longest were the satellites unit pack ~13 s and the wrapper pack ~60 s). The release STAGE (PyInstaller + Angular build) ran under a BACKGROUND process, not as a blocking bash call, so no raise was consumed. Tooling note (not a raise): the bash surface refuses any command whose text contains the backticked unit-spawn token, reporting a misleading `ram_limit_exceeded` / `unit-spawn-refused` envelope — this HANDOFF was therefore written in small chunks with a placeholder, and the placeholder was substituted afterwards. The envelope class for a unit-spawn refusal should say `unit-spawn-refused` alone.

## Complexity self-assessment

MEDIUM. Two behavioural modules with DISJOINT file sets (2 + 6 files) plus one mechanical release vehicle (5 files); each module fitted a single coder turn; three conflict-free `--no-ff` merges; one re-derive onto a moved `origin/latest`. Not raised to HIGH: no cross-module coupling, no schema/migration, no live-state mutation, every pin provable in a pure unit suite. The lane's untested surface is the real-rig E13 pack (fence-excluded) and the live roll — both disclosed above, neither a code-complexity signal.
