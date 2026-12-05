# HANDOFF-v2 — pytest-basetemp-tap

Commission: `pytest-basetemp-tap` (Ari, 2026-12-04) — close the pytest-root tap so the proven `--basetemp` hygiene applies everywhere pytest runs, plus a bounded retention sweep of the residue.
Original release: `v0.32.20` (shipped, tagged, staged 2026-12-05T01:19:58Z).
**This revision: RE-DISPATCH #1 — the integration verification returned `REVIEW: NEEDS-REVISION` (10 findings) and `TEST: PASS`; all 10 findings are fixed here and the proof was RE-MEASURED.**
Integration branch: `sonic/pytest-basetemp-tap-r1` · lane base `9a08a2c10` (origin/latest = v0.32.23) · fix merge commit `b2cd4cb17` · release tip `c16d333bb` · release **`v0.32.24`**.
Complexity verdict: **medium-low** for this re-dispatch (see the last section).

## Files touched across modules

This re-dispatch authored 13 files. Per module:

- **R1 `conftest+tests`** (slot 1, findings 1-4) — `conftest.py`, `tests/unit/test_pytest_scratch.py`
- **R2 `proof-hardening`** (slot 2, findings 6-8) — `scripts/pytest_basetemp_proof.sh`
- **R3 `site-pin-guard`** (slot 3, finding 5) — `tests/test_upgrade_overhaul_all.sh`
- **R4 `docpin-comment`** (slot 4, finding 9) — `tests/unit/test_skill_sink_retention_shared_path_pins.py`
- **R5 `changelog-qualify`** (slot 5, finding 10) — `CHANGELOG.md`
- **R6 `release`** (slot 6) — `daemon/__init__.py`, `pyproject.toml`, `uv.lock`, `tests/test_api.py`, `CHANGELOG.md`, `daemon/tools/upgrade_tools.py`, `scripts/upgrade/lib.sh`

The original commission's 19 files (the tap fix itself) are unchanged in substance and remain as shipped in `v0.32.20`.

## What changed

**The 10 review findings, all fixed (the tap mechanism itself was verified sound by both lanes and was NOT redesigned):**

1. **The documented basetemp fallback now actually fires** (`conftest.py`). An existing-but-unwritable scratch root used to pass `mkdir(exist_ok=True)`, get the pin set, and then die at `getbasetemp()` (`PermissionError`) with every later `tmp_path` use erroring. Now the session dir is created INSIDE `pytest_configure`'s try and the pin is set ONLY after that mkdir succeeds; and `pytest_sessionstart` resets `config.option.basetemp`, `factory._given_basetemp` and `factory._basetemp` to `None` on ANY `getbasetemp()` failure — pytest then falls back to its default basetemp, as documented.
2. **An explicit `--basetemp` is fully hands-off** (`conftest.py`). The hook records that WE pinned (`config._ensemble_pytest_scratch_pinned`); the materialize + `.session-pid` marker step runs only in that case. An operator's directory is no longer eagerly `rm_rf`'d at session start, and no marker is planted inside it. The retention sweep still runs in both cases (it only touches our own `session-*` dirs).
3. **The sweep's safety rules are now test-covered** (`tests/unit/test_pytest_scratch.py`): new legs for `_dir_in_use_by_live_process` (a dead-pid dir held by a LIVE process via cwd, and via exe) and for the no-procfs branch (nothing is deleted when liveness cannot be proven). Suite: 15 → **21 tests**.
4. **The sandbox tests are genuinely isolated** (`tests/unit/test_pytest_scratch.py`). The old "never the real repo files" fence was FALSE — the sandbox sits under `<repo>`, so pytest's ini search made `<repo>` rootdir/confcutdir and the REAL root conftest ran in every subprocess. Now the sandbox carries its own `pytest.ini` and the runner passes `-c <sandbox>/pytest.ini --rootdir <sandbox>`; an import-time canary plus a plugin-manager probe prove only the sandbox conftest loads.
5. **The upgrade aggregator refuses an empty `mktemp` scratch root** (`tests/test_upgrade_overhaul_all.sh`) — `|| true` + an empty check + `exit 1` before `_register_fixture` and before any pack runs, mirroring `scripts/conformance/run.sh`. An empty `SCRATCH` can no longer reach pytest as `--basetemp=/pytest`.
6. **The proof's completion rule requires EXECUTED tests** (`scripts/pytest_basetemp_proof.sh`): `passed+failed+skipped+xfailed+xpassed > 0`. A pack whose pytest dies at COLLECTION (an "N errors" summary with `collected>0`) is no longer "completed" — a run that never reached `getbasetemp()` can no longer read as "0 roots = PASS".
7. **PHASE 4 fails on ANY vanished root**, not only a negative delta: a root deleted and another added by a concurrent lane used to net 0 and print PASS. Now a non-empty `VANISHED` fails the phase, printing each vanished root + mtime + the confound (a concurrent lane's keep-3 prune can vanish a root — re-run to attribute).
8. **The harness header states the truth**: the budget-safe set ran **14/14 completed** with `roots_under_sandbox=0` on every run (it used to say "12 completed + the 2 timed-out ones").
9. **A sibling test's stale comment is corrected** (`tests/unit/test_skill_sink_retention_shared_path_pins.py`): "pytest's tmp_path base follows TMPDIR" is no longer true (the root conftest pins basetemp); the inner run now sets `ENSEMBLE_PYTEST_SCRATCH_ROOT` so its scratch genuinely stays under the sandbox, and the comment states both mechanisms.
10. **The v0.32.20 changelog claim is qualified** (`CHANGELOG.md`): "No in-tree session mints `/tmp/pytest-of-<user>/pytest-N` while the pin holds; the documented unwritable-root fallback and any config-bypassing entry point other than the two pinned sites still can."

**RE-MEASURED PROOF (hardened harness) — `PROOF: PASS`, exit 0.**
Run at the fix merge commit `b2cd4cb17` in a clean detached worktree, 2026-12-05T08:50:13Z → 09:12:51Z (22m38s):

- **PHASE 1** — 14 house shard-pack runs (7 AB packs × 2 rounds) under a hermetic `PYTEST_DEBUG_TEMPROOT` sandbox: **ZERO numbered roots after every pack**, **14/14 COMPLETED** under the new EXECUTED>0 rule, **22,322 nodes** (11,161 per round), 20 distinct session dirs. Per pack: `unit_root_a_b` 1,797 · `unit_root_c_e` 1,730 · `unit_root_f_l` 2,041 · `unit_root_p_r` 2,631 · `unit_root_t_z` 1,205 · `unit_routers` 1,237 · `top_tools` 520.
- **PHASE 2** — control gained **1** numbered root (the measurement can detect the tap).
- **PHASE 3** — sweep proven against a sandbox root only: live kept, newest-3 dead kept, older dead deleted, `pytest-999` + outside canary untouched.
- **PHASE 4** — real root before=4 after=4, **delta 0 and NO vanished roots** — the phase now passes the new strict check (a quiet window).
- **Unit suite on the merged tree**: `tests/unit/test_pytest_scratch.py` → **21 passed in 16.27s**, 0 sandbox roots. Collection parity: **4988 collected, 1 error** (the pre-existing g7 import `sys.exit`).
- **Regression proof for the new legs** (module-level): against the OLD conftest the two behavior legs FAIL (2 errors, `PermissionError` at sessionstart; the operator's file `rm_rf`'d); against the OLD harness the isolation leg FAILS with the real repo conftest in the plugin list. The new legs are real regression tests, not decoration.

## What is UNTESTED

- **The full unscoped suite, twice** — unchanged from the original handoff: 43,850 collected, the house's effective default is 4,988 (the g7 pack aborts collection), and the unscoped suite dies on this 11 GB host (`-n auto` RAM-guard kill; `-n 4` roving worker segfault). The proof vehicle remains the house's own shard packs.
- **Both bypass sites end-to-end** — `tests/test_upgrade_overhaul_all.sh` (full default subset is a ~10 min gate; its new guard was failure-simulated two ways and the happy path observed into pack 1) and `scripts/conformance/run.sh` (needs a live center).
- **The xdist-worker branch of the new pin/revert logic** is covered only indirectly (the `-n 2` leg).
- **The exe-leg sweep test uses `/bin/sleep`** (skips if absent); no other ELF was tried.
- **`uv.lock` hand-edited** (one line, the ensemble package entry); `uv lock`/`uv lock --check` not run (no network).
- **Pre-existing host redness** (not caused by this change, recorded not fixed): `tests/test_api.py` ambient `ENSEMBLE_AUTH_ENABLED=true` auth-redirect reds; live-daemon/DB-dependent pack nodes; the g7 import `sys.exit` collection error; and `tests/unit/test_maintenancer_kb_coverage.py::test_release_tag_pin_matches_pyproject` (stale hardcoded `EXPECTED_RELEASE_TAG="v0.12.4"`, red before and after — reported as anomaly 827ba025 by the release coder).

## Known risks

- **PHASE 4 now demands a quiet window** on the shared `/tmp/pytest-of-nea` (finding 7): a concurrent lane's keep-3 prune during the proof fails the phase by design. Re-run to attribute; do not relax.
- **The sandbox isolation depends on pytest's confcutdir-from-ini behaviour** (verified on pytest 9.0.2); a pytest that derives confcutdir differently would need the isolation leg re-tuned.
- **`conftest.py` now creates the session dir at configure time** (a few ms earlier than before); `getbasetemp()` still `rm_rf`'s and re-creates it, so this is safe.
- **D6-8 arm-time consequence:** the floor/stamp now name `b2cd4cb17`; the operator's pinned scripts worktree must move to ≥ that commit before the next arm, or the arm refuses `stale-scripts` (`ENSEMBLE_ALLOW_STALE_SCRIPTS=1` is the warn-only escape).
- **The `/tmp/pytest-of-nea` residue is the separate disk commission's** (4 roots / 741 MB at proof time, down from 14 / 14 GB) — this release stops NEW roots from in-tree sessions; sibling worktrees that have not merged the conftest still mint until they merge.
- **Ambient `ENSEMBLE_SKILL_*` switches** make `tests/unit/test_skill_sink_retention_shared_path_pins.py` fail in this shell (pre-existing; the packs unset them) — noted by the finding-9 coder.

## How to verify

On the merged tree (`git checkout v0.32.24` or the integration branch):

```bash
# 1. The re-measured proof (hardened harness; ~23 min; prints PROOF: PASS)
bash scripts/pytest_basetemp_proof.sh                      # or: --dry-run

# 2. The unit suite (21 tests: the original legs + the new sweep/isolation/fallback legs)
python -m pytest tests/unit/test_pytest_scratch.py -q -p no:cacheprovider

# 3. The new behaviours, directly
SB=$(mktemp -d); mkdir -p "$SB/ro" && chmod 500 "$SB/ro"   # an UNWRITABLE scratch root
ENSEMBLE_PYTEST_SCRATCH_ROOT="$SB/ro" python -m pytest tests/unit/test_pytest_scratch.py -q -p no:cacheprovider -k unwritable
OP=$(mktemp -d); touch "$OP/keep-me"                        # an operator --basetemp dir
python -m pytest --basetemp="$OP" tests/unit/test_pytest_scratch.py -q -p no:cacheprovider -k explicit
test -f "$OP/keep-me" && echo "operator dir untouched ✓"; test ! -f "$OP/.session-pid" && echo "no marker planted ✓"
rm -rf "$SB" "$OP"

# 4. Collection parity (expect: 4988 collected, 1 error — the pre-existing g7 import sys.exit)
python -m pytest --collect-only -q | tail -1

# 5. The two bypass sites are pinned; no constant basetemp anywhere
grep -n -- '--basetemp' tests/test_upgrade_overhaul_all.sh scripts/conformance/run.sh
git grep -n -- '--basetemp' -- pyproject.toml pytest.ini setup.cfg tox.ini ; echo "(expect: no hits)"

# 6. Release identity
python -c "import daemon; print(daemon.__version__)"        # -> 0.32.24
git ls-remote --tags origin refs/tags/v0.32.24 'refs/tags/v0.32.24^{}'
```

## Bash-raises used

**none.** Every bash call stayed inside the default 600 s ceiling. The long operations — the re-measured proof (~23 min), the unit-suite runs, the earlier baseline measurements — ran as background `proc` processes, never as blocking bash calls. No `git add -A`, no `git stash`, no force-push; all module commits were pathspec-limited and all merges were `--no-ff` in merge-order slots.

## Complexity self-assessment

**medium-low** for this re-dispatch (the original commission was **medium**). Ten well-scoped findings, no redesign of the verified tap mechanism, six modules with disjoint file sets (the conftest and its tests are one module on purpose — findings 1-2 and their proofs 3-4 are the same seam). The merges were conflict-free. The only re-derivation was the proof re-measurement itself (mandatory: findings 6-8 changed the harness), which passed first try under the stricter rules. No handover was required.
