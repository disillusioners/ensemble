# HANDOFF-v2 — pytest-basetemp-tap

Commission: `pytest-basetemp-tap` (Ari, 2026-12-04) — close the pytest-root tap so the proven `--basetemp` hygiene applies everywhere pytest runs, plus a bounded retention sweep of the residue.
Integration branch: `sonic/pytest-basetemp-tap` · base `86382d576` (origin/latest) · code tip `c6e82ed69` · release `v0.32.19`.
Complexity verdict: **medium** (see the last section).

## Files touched across modules

Union across 5 modules (19 files, +2000/-9 vs base). Per-module:

- **M1 `class-fix`** (merge slot 1) — `conftest.py` (NEW), `scripts/pytest_scratch.py` (NEW), `.gitignore`, `tests/unit/test_pytest_scratch.py` (NEW)
- **M2 `site-pins`** (merge slot 2) — `tests/test_upgrade_overhaul_all.sh`, `scripts/conformance/run.sh`
- **M3 `docs`** (merge slot 3) — `.agents/tester/skills/blast-radius-leg/blast-radius-leg.md`, `.agents/tester/skills/whole-tree-base-proven-diff/whole-tree-base-proven-diff.md`, `.agents/tester/skills/regression-ab-partition-run/regression-ab-partition-run.md`, `docs/development.md`, `README.md`
- **M4 `proof`** (merge slot 4) — `scripts/pytest_basetemp_proof.sh` (NEW)
- **M5 `version-bump`** (merge slot 5, release) — `pyproject.toml`, `daemon/__init__.py`, `tests/test_api.py`, `uv.lock`, `CHANGELOG.md`, `daemon/tools/upgrade_tools.py`, `scripts/upgrade/lib.sh`

## What changed

**The tap, closed at source.** A pytest session mints `/tmp/pytest-of-<user>/pytest-N` only because `make_numbered_dir_with_cleanup` is the single code path that mints numbered roots, and it is reached only when no basetemp is given (pytest 9.0.2 `_pytest/tmpdir.py` `getbasetemp()`). This release makes the proven per-session hygiene the default for every in-tree pytest session:

- **Class fix — `conftest.py` (repo root).** Pins `config.option.basetemp` to `<repo>/.pytest-scratch/session-<stamp>-<pid>-<6hex>` (per-worktree root, per-session subdir). It runs in `pytest_configure`, which fires BEFORE the tmpdir plugin builds its factory (pluggy LIFO; measured: the factory does not exist yet at that point), so the factory is constructed from the pinned value and `make_numbered_dir_with_cleanup` is never called. An explicit `--basetemp` (CLI **or** `PYTEST_ADDOPTS`) always wins — no session dir is created. xdist workers inherit the controller's per-session basetemp as per-worker subdirs (xdist 3.8.0 `workermanage.py:340` → `remote.py:400`); the hooks gate themselves off on `workerinput`. Concurrent sessions — same worktree or different — cannot collide (the name carries a timestamp, the pid and 6 random hex).
- **The two structural bypass sites** (the class fix cannot reach them): `tests/test_upgrade_overhaul_all.sh` (`--noconftest`) and `scripts/conformance/run.sh` (`--confcutdir=tests/conformance`) each mint ONE per-run `mktemp -d` root, pass `--basetemp="$SCRATCH/pytest"`, and remove the scratch on **both** exit paths (the aggregator via the fixture registry's single EXIT trap; the kit via `remove_scratch()` in `cleanup()` and on the normal trap-clearing exit). Operator-supplied `--basetemp` still wins by argv order.
- **Bounded retention — `scripts/pytest_scratch.py`.** `sweep(root, keep=3)` keeps every live session plus the newest 3 dead ones (by `st_mtime`) and deletes the rest. It is PID-aware in the house style: the `.session-pid` marker must match `^[1-9][0-9]*$` in full, liveness is proven by `/proc/<pid>` existence (never `kill -0`, which conflates EPERM with ESRCH), a dead-pid dir is additionally skipped if any live process holds it as cwd/exe, and without procfs everything is treated as live. It only ever considers `session-*` directories directly under the given root, skips symlinks and resolve-escapees, and **refuses any root named `pytest-of-*`** — it can never touch pytest's own numbered roots. CLI: `python3 scripts/pytest_scratch.py sweep --root R [--keep N] [--dry-run]`.
- **Docs.** The tester's §7 scratch-hygiene fence, verbatim, is now in the three recipe bodies (`blast-radius-leg`, `whole-tree-base-proven-diff`, `regression-ab-partition-run`); `docs/development.md` gains a "Scratch hygiene (mandatory)" subsection and `README.md` points at it.
- **The proof — `scripts/pytest_basetemp_proof.sh`.** A sandbox-hermetic harness (PHASE 0 inventory → PHASE 1 two measured rounds → PHASE 2 control → PHASE 3 sweep-in-a-sandbox → PHASE 4 no-delete fence).
- **Release.** Version 0.32.19 (4 version files + CHANGELOG) and the D6-8 floor pair (`PIPELINE_SCRIPTS_FLOOR_COMMIT` + `PIPELINE_SCRIPTS_REV`) re-pinned to the feature merge commit `d9f68466d0f8d97b3d76e62bad195f780986cb9b`.

**MEASURED PROOF (the deliverable the commission asked for) — `PROOF: PASS`, exit 0.**
Run at the code tip `c6e82ed69` in a clean detached worktree (`/home/nea/ensemble-src-wt-pbt-proof-run`), 2026-12-04T23:07:59Z → 23:28:34Z (20m35s):

- **PHASE 1 — the fix, measured twice.** 14 house shard-pack runs (7 AB packs × 2 rounds) under a private `mktemp -d` sandbox via `PYTEST_DEBUG_TEMPROOT`: **ZERO numbered roots under the sandbox after every pack**; 14/14 packs COMPLETED; **22,264 nodes** collected (11,132 per round); 20 distinct session dirs observed; pack wall 1,151.1 s. Per pack: `roots_under_sandbox=0 collected=… completed=1` — `unit_root_a_b` 1,797 · `unit_root_c_e` 1,707 · `unit_root_f_l` 2,041 · `unit_root_p_r` 2,625 · `unit_root_t_z` 1,205 · `unit_routers` 1,237 · `top_tools` 520 (identical per round).
- **PHASE 2 — the control (the measurement is valid).** A standalone run that DOES honour `PYTEST_DEBUG_TEMPROOT` gained **1** numbered root under its own root. Without this leg, PHASE 1 would prove nothing.
- **PHASE 3 — the sweep, sandbox only.** Live session kept; newest-3 dead kept; older dead deleted **by the landed tool**; a planted `pytest-999` dir inside the sweep root and a canary outside it untouched.
- **PHASE 4 — the real root.** `/tmp/pytest-of-nea` before=14 after=14 **delta=0** — the proof deleted nothing (it never writes, sweeps or prunes that root).
- **Same-tree discriminator (executor, same tree, same scope).** `tests/unit/test_pytest_scratch.py` (15 tests): with the fix **0** numbered roots; with `--noconftest` (mechanism off) **1** numbered root (`pytest-of-nea/pytest-0`). The tap is closed by the conftest, and the measurement can see it when the conftest is off.
- **Pre-fix control (module-level).** The same harness on the pre-fix tree (base + the tool) reported 1 then 2 sandbox roots → "the tap is OPEN". The harness discriminates.

## What is UNTESTED

- **The full unscoped suite, twice.** 43,850 collected with the g7 pack ignored; the house's *effective* default is 4,988 because `tests/packs/g7_unique_index_smoke_test.py` calls `sys.exit(0)` at import and ABORTS collection. On this 11 GB host the unscoped suite dies — `-n auto` ends in a worker segfault + a tree-wide RAM-guard SIGTERM (measured), `-n 4` dies on a roving worker segfault — so it cannot be the proof vehicle. The vehicle used instead is the house's own shard packs (22,264 nodes over 14 runs). The harness keeps a `--vehicle pytest --scope PATH` path for a scoped run; that full-suite mode was **not** run twice.
- **Both bypass sites were smoke-tested, not run end-to-end.** `tests/test_upgrade_overhaul_all.sh` (full default subset is a ~10 min gate) and `scripts/conformance/run.sh` (the kit needs a live conformance center). Their changed lines were exercised, and the teardown was simulated on stubbed children (scratch removed on exit 0, exit 1, and the TERM path).
- **`uv.lock` was hand-edited** (one line — the ensemble package entry, exactly what `scripts/bump_version.py` writes); `uv lock` / `uv lock --check` were NOT run (no network), so the edit is **not resolver-verified**.
- **Sweep edge paths.** The procfs-less-host branch (treat-all-as-live) is unexercised — no such host was available. A session killed between `getbasetemp()` and the marker write leaves an unmarked dir, which the sweep deliberately never deletes (conservative, by design).
- **The conftest's defensive `_tmp_path_factory._given_basetemp` branch is dormant** on pytest 9.0.2 (the factory provably does not exist at conftest-configure time); it exists for other pytest versions.
- **Live concurrency** of two sessions in one worktree was not raced end-to-end; the unique-name scheme, the flock and the PID rules are unit-tested, and the packs ran many sessions per round.
- **`tests/test_api.py` is red in this environment** (ambient `ENSEMBLE_AUTH_ENABLED=true` adds ~30 auth-redirect reds; ~11 more are documented stale/await-rot nodes). Proven red at base too — **not** bump-caused (the bump's own node, `test_health_check`, passes).
- **The e2e import-time HTTP GET to :8079** aborts collection when the daemon is down; the pytest vehicle therefore carries `--continue-on-collection-errors` (documented in the script header; it does not touch the root measurement).

## Known risks

- **The `/tmp/pytest-of-nea` residue is NOT reclaimed here** (14 roots / 14 GB at proof time). This release stops NEW numbered roots from in-tree sessions; pumping the existing residue is a separate, explicit commission and was deliberately not done. Sibling worktrees that have not yet merged this conftest still mint roots until they merge.
- **The pack set's own `timeout 240` ceilings are the binding constraint** for the proof vehicle, not the proof: `unit_root_s` exceeded its own ceiling on this host (240.3 s / 240.5 s — a pre-existing pack-calibration property; the sandbox stayed 0-root during those 240 s) and `unit_root_m_o` had only ~16 s of headroom, so both were dropped from the vehicle (replaced by `unit_routers`, `top_tools`). No assertion was relaxed to make a run pass.
- **A root `conftest.py` now loads for EVERY repo pytest run.** Anything reading `config.option.basetemp` before configure sees the pinned path (none found in-tree). The conformance kit deliberately cuts the root conftest off with `--confcutdir` — which is exactly why its site pin exists.
- **Out-of-tree copies of a tree made before this change** have no conftest and will mint roots until re-copied.
- **D6-8 arm-time consequence:** the floor/stamp now name `d9f68466d`; the operator's pinned scripts worktree (`ensemble-src-wt-scripts-pin` / `ENSEMBLE_UPGRADE_SCRIPTS_DIR`) must move to ≥ that commit before the next arm, or the arm refuses `stale-scripts` (`ENSEMBLE_ALLOW_STALE_SCRIPTS=1` is the warn-only escape). Record this in the ceremony notes.
- **The proof's PHASE 4 fence can false-FAIL** when another lane's pytest prunes the shared root concurrently (it prints the vanished root and its mtime for attribution).
- **Pre-existing suite redness on this host** (live-daemon/DB-dependent tests, ambient auth) is recorded, not fixed, and is unrelated to this change.

## How to verify

On the merged tree (`git checkout v0.32.19` or the integration branch):

```bash
# 1. The measured proof (sandbox-hermetic; ~21 min; prints PROOF: PASS)
bash scripts/pytest_basetemp_proof.sh                      # or: bash scripts/pytest_basetemp_proof.sh --dry-run

# 2. The class-fix unit suite (15 tests: serial/xdist/explicit-basetemp/control/out-of-tree + every sweep rule)
python -m pytest tests/unit/test_pytest_scratch.py -q -p no:cacheprovider

# 3. Collection parity with base (expect: 4988 collected, 1 error — the pre-existing g7 import sys.exit)
python -m pytest --collect-only -q | tail -1

# 4. The same-tree discriminator: the fix pins, --noconftest does not
SB=$(mktemp -d); PYTEST_DEBUG_TEMPROOT=$SB python -m pytest tests/unit/test_pytest_scratch.py -q -p no:cacheprovider
find "$SB" -maxdepth 2 -name 'pytest-[0-9]*' | wc -l        # -> 0
PYTEST_DEBUG_TEMPROOT=$SB python -m pytest --noconftest tests/unit/test_pytest_scratch.py -q -p no:cacheprovider
find "$SB" -maxdepth 2 -name 'pytest-[0-9]*' | wc -l        # -> 1  (the tap is detectable)
rm -rf "$SB"

# 5. The sweep, against a SANDBOX root only (never the real /tmp/pytest-of-nea)
python3 scripts/pytest_scratch.py sweep --root "$(mktemp -d)" --keep 3 --dry-run

# 6. The two bypass sites are pinned
grep -n -- '--basetemp' tests/test_upgrade_overhaul_all.sh scripts/conformance/run.sh

# 7. No constant basetemp anywhere
git grep -n -- '--basetemp' -- pyproject.toml pytest.ini setup.cfg tox.ini ; echo "(expect: no hits)"
```

## Bash-raises used

**none.** Every bash call stayed inside the default 600 s ceiling. The long operations — the two proof runs (~21 min each), the baseline suite measurements, `uv sync`, `npm ci` — ran as background `proc` processes, never as blocking bash calls. No `git add -A`, no `git stash`, no force-push; all module commits were pathspec-limited and all merges were `--no-ff` in merge-order slots.

## Complexity self-assessment

**medium** — and it stayed medium. Five small modules with strictly disjoint file sets; the one genuinely load-bearing seam (pytest's basetemp resolution and xdist's inheritance) was de-risked BEFORE dispatch by reading the installed pytest 9.0.2 / xdist 3.8.0 sources and by a sandbox experiment that confirmed hook order, numbered-root suppression, worker inheritance, explicit-wins and the `--noconftest` control. The merges were conflict-free (0 conflicts across 6 merges). The work that pushed it past "low" was the proof vehicle, not the fix: this host cannot run the unscoped suite twice (43,850 collected; effective default 4,988; `-n auto` RAM-guard kill; `-n 4` worker segfault), so the vehicle had to be re-derived as the house's own shard packs and then re-derived once more when `unit_root_s` exceeded its own 240 s ceiling — each re-derivation was a measured, evidence-backed change, and **no proof assertion was ever relaxed to make a run pass**. The release cycle (version bump + D6-8 floor/stamp) was standard house choreography. No handover was required.
