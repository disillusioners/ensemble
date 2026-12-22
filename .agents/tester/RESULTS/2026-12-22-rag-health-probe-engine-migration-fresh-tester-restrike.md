# Fresh-Tester RE-STRIKE — RAG Health Probe Engine Migration (new tip)

**Date**: 2026-12-22
**Tester**: fresh tester instance (no prior involvement in this lane) — discharging design §4.5 / §9.4 item 1 (F-01 fresh-gate clause) a SECOND time, against the tip that moved after the first PASS.
**Worktree**: `/home/nea/ensemble-src-wt-rag-health-probe-engine-migration` · branch `feature/rag-health-probe-engine-migration`
**TIP UNDER TEST**: `d7a5b21c86e735c51bfdaf687a76495d6a6ddaac` — 11 commits on base `e877d238db9ee364bb9648ec357afbb6abe89371`, 27 files, +10573/−219, NOT pushed
**Previous tested tip**: `ae9ce51e6` (9 commits, 24 files) — the first gate's report is `RESULTS/2026-12-22-rag-health-probe-engine-migration-fresh-tester-gate.md`
**Fix-pass commits since the previous tip** (19 files modified, **0 files added**): `863dbd2f1` (Part Y — shared-protocol hoist H1 + D1-D16 + C2/C3) and `d7a5b21c8` (Part X — the blast-radius instrument A2 + the LEG 8 proof artifact A1 + C1/C4 + D14/E)
> **Later history (one line, orientation only — this file stays the historical record of tip `d7a5b21c8`):** the lane's unit pair + proof harness were RELOCATED to their census-rule home (`tests/manual/rag-health-probe/`) and the lane was re-derived onto `b8967e2e4` (branch `feature/rag-health-probe-engine-migration-v2`); the FINAL re-strike's verdict is `RESULTS/2026-12-22-rag-health-probe-engine-migration-fresh-tester-final.md`.

---

## VERDICT — RE-STRIKE at tip `d7a5b21c8`

**PASS on the lane's product behaviour and on the pack gate. ONE FAIL on a committed artifact: the proof harness's end-to-end run is RED at this tip (F12 — LEG 8's order-dependent lock-file assertion ⇒ harness exits 1).** The product behaviour behind that red is proven correct; the defect is in the test harness's assertion, with a one-line-class cure. LEG 9 remains OPERATOR-GATED (never executed).

| Leg | Scope | Status | Worker |
|---|---|---|---|
| 1 | 5-file unit pytest at the new tip | ✅ PASS — **127 passed / 0 skipped / 0 failed** (the commission's "125" is STALE: +2 = two new fix-pass tests, attributed by object-store read) | P1 |
| 4 | Boot gate + fences + loader + H1 hoist + LEG 8/9 disposition + fixture + prod-room fence + pack shape (all static) | ✅ PASS — 10/10 items confirmed, 2 nuances + 1 new advisory | R2 |
| 2 | The pack (17 legs, 5-file baseline) | ✅ PASS — `RESULT: PASS`, rc 0, **17/17 legs RED→GREEN**, `LEG8_STATUS=pass`, 10-rule gate GREEN **A=16/B=15**, fixture sha `5ffb297e…`, 5-file baseline **127 passed** with the slicing proof, **I1E** RED (`malloc_trim`: `none`→`60`) → GREEN; tree clean (a)–(d), no `.packbak`. One Class-3 fence failure: gitignored in-tree pytest residue (F11) | P2 |
| 3 | LEG 8 as the committed harness leg + LEG 9 NOT DISCHARGED | ✅ receipt evidence PROVEN (8/8 in isolation and via the pack's driver) — ❌ **the harness's own full LEG 1–9 pass exits 1** (LEG 8 order-dependent lock-file assertion) ⇒ **F12** | L8 |
| 2b | Independent mutation matrix (17 legs) + the NEW I1E bite | ✅ PASS — **17/17 legs independently reproduced** (plant → RED with the exact assertion → restore → GREEN → tree clean), M6b = the **unlocked-write** assertion | M2 |

---

## LEG 1 — 5-FILE PYTEST (PASS)

`timeout 300 env <fence> PYTHONPATH=$PWD … -m pytest <5 files> -q -rs --tb=short -p no:cacheprovider` → **127 passed in 40.44 s, rc=0**.

| file | measured |
|---|---|
| `tests/unit/services/test_maintenance_fast_tick.py` | 16 passed |
| `tests/unit/services/test_rag_health_job.py` | 23 passed |
| `tests/unit/scripts/test_rag_health_probe_ownership.py` | 26 passed |
| `tests/unit/rag/test_rag_health_probe.py` (M3/M4 home) | 52 passed |
| `tests/unit/scripts/test_rag_health_probe_env.py` (env allowlist) | 10 passed |
| **sum** | **127** — equals the combined run, so all five files demonstrably executed |

**+2 vs the commission's 125 — attributed, not a regression** (object-store def-count diff, no checkout): `test_maintenance_fast_tick.py` 8→9 (`test_rag_health_probe_is_the_only_fast_tick_job` — the "probe is the ONLY fast-tick job" pin) and `test_rag_health_probe_ownership.py` 20→21 (`test_owner_lease_dead_pid_fresh_ts_stands_down` — the dead-pid+fresh-ts pin this tester flagged as F5). Both new tests PASS.

**Skips: NONE.** `-rs` emitted zero skip lines; the 5 `skipif` markers present at the old tip (`:469,478,513,544,583`) are GONE — `grep -E 'skipif|pytest\.skip|@pytest\.mark\.skip'` across all five files returns NONE. **The first round's tidier finding #3 (never-skipping gates) is CLOSED by the fix pass.**

**Tree**: byte-identical before/after (only the two pre-existing untracked `.agents/approver/*` files); a bounded mtime sweep over the run window found ZERO writes inside the worktree.

---

## LEG 2 — THE PACK (PASS)

`time timeout 900 env <fence> bash test/packs/rag_health_probe_engine_migration_unit_test.sh` → **`RESULT: PASS`, rc 0, wall-clock 6:18.26** (under the commission's 900 s cap).

- **Ceremony line, verbatim:** `MUTATION CEREMONY: all 17 legs turned RED when planted and GREEN when restored`.
- **17 legs, each RED planted → GREEN restored:** M1, M1b, M5, I1b (maintenance.py) · M2, M2b, M2c (health_probe_ownership.py) · M6, M6b (rag_health_job.py) · CORRUPT_PENDING_SINCE, DANGLING_MARKER · M3, M4 (health_probe.py) · gate legs I1c, I1C_SIBLING (`i1_a_rows i1_policy_tables`), **I1E** (`i1_a_rows`), I1D (`i1_a_row_count i1_a_name_set i1_registration_files`).
- **LEG 8 (driven by the pack as a harness leg): `LEG8_STATUS=pass`**, all 8 checks `[ok]` — exit 0 · receipt `skipped=true` / `reason=owner_lease` / `check=none` · **`requests=0`** (zero RAG requests reached the host) · **NO state write** · no lock file taken · no notification captured. The argv was the unit's ExecStart SHAPE with interpreter/script re-pointed at this tree, `--env-file` re-pointed at the fenced env file and `--state-file` spelled out, against a synthetic owner heartbeat with a local counting host.
- **LEG 9 note, verbatim:** *"LEG 9 (the REAL send to a TEST room + the operator's ari-seat DM) stays OPERATOR-GATED and is NOT discharged by this pack — THE GATE MUST NEVER CLOSE ON LEG 1–8 ALONE."*
- **5-file baseline + slicing proof:** `--- slicing proof OK (5 files collected) ---`; per-file nodes **16 / 23 / 26 / 52 / 10 = 127 collected** (so `tests/unit/rag/test_rag_health_probe.py` — the M3/M4 home — and `tests/unit/scripts/test_rag_health_probe_env.py` — the env allowlist — **both actually ran**); baseline `127 passed in 40.33s`.
- **Vacuous-verdict guard satisfied:** the baseline summary matches `[0-9]+ passed` and does NOT match `^0 passed`; the guard's FATAL paths were not triggered.
- **Enumerator gate: 10 rules GREEN** — `i1_a_rows`, `i1_a_row_count` (16 == expected 16), `i1_a_name_set`, `i1_b_rows`, `i1_b_row_count` (15 == baseline 15), `i1_registration_files`, `i1_policy_tables`, `i1_files_scanned` (superset, +2 files), `i1_ctor_defaults`, `i1_unresolved_clause`. **A = 16, B = 15.** Fixture sha `5ffb297e239966269340d546a35ab5aa38588a460e1ab5b0fc717e8d1e343b8c` ✓. `compared_fields` include `check_interval_seconds` — the reviewer's B2 blind spot is closed **in the instrument**.
- **The NEW leg (I1E) — the B2 bite:** planted `check_interval_seconds=60` on the existing `malloc_trim` registration in `daemon/manager.py` → **RED**: `i1_a_rows: RED — A row drift: 1 compared field(s) differ`, offender `{"baseline": "none", "current": "60", "field": "check_interval_seconds", "key": "malloc_trim"}` (the other 9 rules stayed GREEN) → restore → all 10 GREEN. **The gate now sees the field the commission named and the old gate could not.**
- **Tree after the run:** `git status --porcelain` clean of tracked changes · `find . -name '*.packbak'` **EMPTY** · `git diff --stat` **EMPTY** · HEAD still `d7a5b21c8` (no commit by the pack).

**F11 — PACK HYGIENE (new, minor): gitignored in-tree pytest residue.** A bounded mtime sweep over the pack's run window found `.pytest-scratch/session-*/…` (3 session dirs) and `.pytest_cache/v/cache/{lastfailed,nodeids}` **inside the worktree**, because neither the pack nor the dispatch fence pinned `ENSEMBLE_PYTEST_SCRATCH_ROOT`. These are gitignored, so `git status --porcelain --untracked-files=all` and `git diff --stat` are both clean — but per the no-write fence an in-tree scratch hit attributable to the run is a Class-3 failure, not an accepted artifact. The pack's own declared scratch root is `/tmp/rag-health-probe-engine-migration-pack`; its internal pytest sessions bypass it. Cure (for the lane owner): have the pack export `ENSEMBLE_PYTEST_SCRATCH_ROOT` (and `-p no:cacheprovider`) for its internal runs so it leaves nothing in the tree.

---

## LEG 3 — LEG 8 AS THE COMMITTED HARNESS LEG (receipt PROVEN; ❌ the harness's own full pass exits 1 — F12)

**LEG 8 run directly through the committed harness** (the harness has NO leg selector — `run_proof` runs a fixed `leg1…leg9` tuple at `:2402-2412` — so the committed `leg8_unit_path_stands_down(ctx)` was invoked with the harness's own Ctx construction; the pack was not involved):

`rag-health-probe-proof: LEG 8 the unit's ExecStart path stands the peer down (synthetic owner heartbeat) -> PASS (8/8 checks)` — all eight:
- the runner exited 0 (a stood-down cycle is not an error) `exit=0 stderr=''`;
- receipt `skipped=true` — `{"ok": true, "reason": "owner_lease", "skipped": true, "check": "none", "transition": "none", "delivered": [], "host": "http://127.0.0.1:44713", "state_file": "/tmp/…/leg8-state.json"}`;
- `reason=owner_lease` · `check=none` (no probe selected) · **`requests=0` (ZERO RAG requests reached the host)** · **NO state write** (the state file was not created) · no lock file taken · no notification captured.
- The invocation was the unit's ExecStart SHAPE with interpreter/script re-pointed at this tree, `--env-file` re-pointed at the harness's fenced env (host = the local counting stub), `--state-file` spelled out.

**LEG 9 — never executed.** Per-leg runner-invocation counts from the evidence JSON: LEG1:11, L2:1, L3:2, L4:7, L5:2, L6:3, L7:25, L8:1, **LEG9:0** (52 total). LEG 9's body (`:2211-2228`) only sets `status="not_proven"` + two notes ⇒ no invocation, no room post, no `notify_audit` row is possible. Notes verbatim: *"NOT PROVEN (OPERATOR-GATED, by design): the real send needs the checkout the unit's ExecStart names to be ADVANCED (design §9.5 step 2), a TEST room + the operator's own ari-seat DM as the target (never the production room), and the dev DB reachable from that path. This lane never writes the production notify_audit ledger and never posts to a production room."* and *"THE GATE MUST NOT CLOSE ON LEG 1–8 ALONE: the real-send proof is a tracked OPERATOR obligation (design §9.4 item 11 + §9.5)."*

**The gate provably cannot close:** `summary = {total 9, pass 7, fail 1, not_proven 1, safety_ok true, proof_complete false}`; the WARNING *"LEG 9 NOT PROVEN"* printed to **stdout AND stderr** (`:2484-2489`). Exit-code nuance (source-verified `:2516`): `return EXIT_OK if summary["fail"] == 0 else EXIT_LEG_FAILED` — a `not_proven` leg is loud but NOT exit-failing; the exit 1 below comes from LEG 8's fail, not LEG 9. **The layer that hard-fails on a not-proven LEG 8 is the PACK** (`LEG8_STATUS != pass` ⇒ `RESULT: FAIL`, pack `:364-378`).

**Safety audit: PASS (8/8)** — 52/52 invocations exited 0; 52/52 carried `--capture-only`; every invocation passed an explicit `--env-file`; every invocation referenced the throwaway tmp dir; none referenced the live capture path `/tmp/rag-health-capture.jsonl` or the live state path; all 52 receipts' `state_file` inside the tmp dir.

**F12 — NEW: LEG 8's 8th assertion is ORDER-DEPENDENT ⇒ the harness's own full pass exits 1 at this tip.** The full LEG 1–9 run reports `LEG 8 -> FAIL (7/8 checks — failed: the cycle ended at the LEASE (no lock file was taken))` and the harness **exits 1**. Cause: LEG 1–7 probe, and `state_lock()` opens the lock file with `O_CREAT` (`health_probe_ownership.py:355`) and **never removes it**; LEG 8 shares `ctx.tmp` and asserts `not lock_file.exists()` (`:2074`, `:2119`, `:2170`). Proof: (i) **timestamps** — the lock file's mtime is LEG 1's first cycle, ~3 minutes BEFORE LEG 8's own files (`leg8-env.env` / `leg8-state.owner.json`), and no `leg8-state.json`/`leg8-capture.log` was created (the stand-down wrote nothing); (ii) **isolation A/B, one variable** — pristine tmp ⇒ `PASS (8/8)`; tmp where one prior runner cycle had run ⇒ `FAIL (7/8)` on exactly that assertion with the other seven still PASS; (iii) the **pack's own leg-2 driver**, extracted verbatim from the committed pack and run alone, **PASSES** (`LEG8_STATUS=pass`, exit 0, 8/8, `LEG8_REQUESTS=0`, `LEG8_STATE_WRITTEN=False`) because its tmp is fresh.
**Classification: a TEST-HARNESS defect, NOT a product defect.** The product behaviour is correct — the receipt proves the lease branch returns before the lock is taken (`skipped=true`/`owner_lease`/`check=none`, 0 requests, no state write, no lock taken). The **pack gate is unaffected** (fresh tmp per leg) — which is exactly why the lane's own gate stayed green and this defect was invisible to it. **Blast radius:** anyone running `scripts/maintenance/rag_health_probe_proof.py` end-to-end sees a red LEG 8 at this tip and a non-zero exit, which reads as "the daemon-down proof failed" when the stand-down proof is in fact green. Cure (lane owner; test-code only): give LEG 8 its own tmp subdirectory, or assert on the lock file's creation/mtime rather than its existence, or have `state_lock` remove the lock file it creates.

---

## LEG 2b — INDEPENDENT MUTATION MATRIX (re-run at the new tip)

**Independently reproduced (not read from the pack's log):** M1 → `test_maintenance_fast_tick.py:174` "the fast lane must tick on its own (>=3 calls in 0.4s); got 0" · M1b → `:221` "the main loop MUST NOT run a fast-cadence job … invoked it 1 time(s)" · M5 → `CancelledError` propagated out of `stop()` · I1b → `:321` "the moved body diverged from the frozen baseline at statement 0" · M2 → `test_rag_health_probe_ownership.py:229` "a fresh daemon heartbeat must stand the peer down (got active=False, reason='lease_unlease_bypassed')" — each restored → GREEN, tree clean after every leg.

The first attempt was cut short by the fleet RAM admission (`budget-reservation-saturated`, ~15 MB remaining against a 268 MB admission floor) from leg M2b onward; the worker reverted its one planted-but-untested mutation with filesystem tools and left the tree clean. **Re-dispatch #1 dispatched with a per-leg degradation rule** (skip a refused leg, continue the matrix, retry the skipped ones at the end) and M6b + I1E prioritised.

**Cross-check:** the lane's own pack ceremony (LEG 2 above) independently proves all **17** legs RED-when-planted / GREEN-when-restored at this tip, naming each leg's failing test — so the matrix is proven; the open question this re-strike must still answer is the **M6b assertion identity** (unlocked-write vs marker) and an **independent** I1E bite.

---

## LEG 2b — INDEPENDENT MUTATION MATRIX (PASS — 17/17 legs reproduced at the new tip)

**Independently reproduced (not read from the pack's log):** every leg planted → RED with the exact assertion named → restored → GREEN → tree clean.

| Leg | RED — test + assertion file:line + message |
|---|---|
| M1 | `test_maintenance_fast_tick.py:174` — "the fast lane must tick on its own (>=3 calls in 0.4s); got 0" |
| M1b | `:221` — "the main loop MUST NOT run a fast-cadence job … invoked it 1 time(s)" |
| M5 | `CancelledError` propagated out of `stop()`'s job-task await |
| I1b | `:321` — "the moved body diverged from the frozen baseline at statement 0" |
| M2 | `test_rag_health_probe_ownership.py:229` — "a fresh daemon heartbeat must stand the peer down" |
| M2b | `:279` — "the peer holding the lock must make the second acquisition report False" (`assert True is False`) |
| M2c | `:319` — "the lease reader is FAIL-OPEN — a corrupt sidecar must NOT read as an owner" — **5 parametrized cases** RED |
| M6 | `test_rag_health_job.py:309` — "the delivered pending must be cleared" (`assert 'alert' == ''`) |
| **M6b** | **`:510` — "a pending cleared WITHOUT the lock would race the peer — the re-lock failure must leave the pending set" (`assert '' == 'alert'`)** — the **unlocked-write** assertion; the marker assertion (`:545-549`) **not reached** ⇒ a **genuine** mutation (the tidier's "worthless mutation" concern is refuted at this tip too) |
| CORRUPT_PENDING_SINCE | `:640` — "a corrupt pending_since must load as the INT default 0 …; got 'not-a-number'" |
| DANGLING_MARKER | `:580` — "a DANGLING marker must not suppress the delivery (a bounded duplicate is the correct failure mode)" (`assert 0 == 1`) |
| M3(a) | `daemon/rag/health_probe.py:402` — `NameError: name 'limit' is not defined` (the 1418b5bf2 shape) |
| M3(b) | `test_rag_health_probe.py:211` — `assert 999 == 120` (the `== 120` pin half) |
| M3(c) | `:218` — `assert 513 == (13 + 120)` (the LENGTH half; the `endswith` half at `:219` is **shadowed** — pytest stops at the first failed assert) |
| M4 | `:162` — `assert 'abcdef0123456789' not in out` → the raw secret leaks |
| I1c (gate) | enumerator **exit 1** — `i1_a_rows` RED, offender `{"baseline":"idle_gated","current":"un_gated","field":"idle_policy","key":"checkpoint_cleanup"}` + `i1_policy_tables` RED; other 8 GREEN → restore → 10/10 GREEN |
| I1C_SIBLING (gate) | **exit 1** — `i1_a_rows` RED, offender `{"baseline":"24.0","current":"48.0","field":"max_staleness_hours","key":"vacuum_maintenance"}` + `i1_policy_tables` RED → restore → 10/10 GREEN |
| **I1E (gate, NEW)** | **exit 1** — `i1_a_rows` RED with exactly ONE offender `{"baseline":"none","current":"60","field":"check_interval_seconds","key":"malloc_trim"}`; the other 9 rules GREEN → restore → 10/10 GREEN. *The first attempt planted the kwarg on its own line, which also produced two spurious `line`-field drift offenders; it was re-planted line-count-preserving so the evidence is exactly the one field.* |
| I1D (gate) | **exit 1** — `i1_a_row_count` RED (17 != 16), `i1_a_name_set` RED (`unexpected: ["rogue_probe"]`), `i1_registration_files` RED → `rm` → 10/10 GREEN |

**STEP 2 confirmations:** `test_rag_health_probe_ownership.py` → **26 passed, 0 skipped**, `-rs` silent ⇒ the skipif gates are confirmed removed (no defect signal). `test_metrics_family_adjudication.py` → **7 failed / 41 passed**: the VOCABULARY_VERSION family (`assert 13 == 11` at `:1088`, plus the F21/F24 band, label-space and total consequences) and the stale-sha confinement guard (`:771` → `:559`, **296 new offenders**, of which only **3** are this lane's own files — the guard's red is dominated by pre-existing debt, so it is not a lane-caused red).

**RAM note:** the first attempt stopped at M2b (`budget-reservation-saturated`, ~15 MB remaining vs a 268 MB admission floor). The re-dispatch used a per-leg degradation rule (skip a refused leg, continue the matrix, retry the skipped ones at the end) and completed every leg.

**Final state:** `git status --porcelain` — only the pre-existing/concurrent untracked files · `git diff --stat` **EMPTY** · `find . -name '*.packbak'` **EMPTY** · HEAD unchanged. Class-3 note: 4 gitignored `.pytest-scratch` session dirs — 2 attributable to this run, 2 to the concurrent lane (tests this worker never ran); scratch artifacts, not failures, and not tracked-tree changes.

---

## LEG 4 — BOOT GATE + FENCES (PASS, static)

| Item | Verdict | Evidence |
|---|---|---|
| Tip identity | CONFIRMED | `d7a5b21c86e735c51bfdaf687a76495d6a6ddaac`, branch ok, 11 commits, `27 files changed, 10573 insertions(+), 219 deletions(-)` |
| Boot gate zero-diff | CONFIRMED | `git diff e877d238d..HEAD -- daemon/rag/config.py daemon/api.py daemon/rag/__init__.py` → EMPTY; `api.py:1251-1253` `RAGRequiredError` → `raise SystemExit(1)`; `rag/config.py:215-222` the `required` branch RAISES before `disable_rag()` ⇒ no degrade path |
| Shared loader byte-identical | CONFIRMED | extracted `load_state` from base and tip blobs → same sha256 `ee849413…` (47 lines each); coercion branches identical; `pending_since: int` (`:207`), `pending_clear_deferred: str` (`:221`), `pending_notice: str` (`:195`) — no float anywhere |
| H1 hoist | **SUBSTANCE CONFIRMED** | the six hoisted symbols are `PENDING_GRACE_ENV`/`PENDING_GRACE_SECONDS_DEFAULT`/`CAPTURE_ONLY_ENV`/`_now_epoch_seconds`/`_pending_since_int`/`_pending_grace_seconds` (`health_probe_ownership.py:388-407`); the ownership module's own note records the drift they caused ("the daemon warned on a malformed grace env, the runner returned the default silently"); ONE shared implementation now (`_pending_grace_seconds` warns on a malformed value), called by the daemon leg (`rag_health_job.py:301`) and the runner (`:669`) through delegating wrappers; the five pending-protocol helpers were ALREADY shared at the old tip; `grep -rn "def <symbol>"` → exactly one definition each |
| Empty `--state-file` | **CONFIRMED fail-closed (runner)** | `scripts/maintenance/rag_health_probe.py:983-984` `parser.error("--state-file must not be empty")` → argparse exit 2, so the `or resolve_state_path()` fallback at `:552`/`:1248` is unreachable for an empty value |
| No unlocked state write | CONFIRMED + residual | all **5** runner saves (`:609,:611,:663,:878,:883`) and all **4** daemon-leg saves (`:343,:363,:419,:567`) sit inside a `with ownership.state_lock(...)` block — counts match the lane's claim |
| LEG 8 / LEG 9 / gate | CONFIRMED | harness legs include `leg8_unit_path_stands_down` (`:2042`) with 8 assertions (exit 0 · `skipped is True` · `reason == "owner_lease"` · `check == "none"` · **`requests == 0`** · **`not state_written`** · no lock file · no capture lines) and `leg9_real_send_operator_gated` (`:2192`) with `status = "not_proven"` (`:2215`) and the note "THE GATE MUST NOT CLOSE ON LEG 1–8 ALONE" (`:2225-2226`); `proof_complete` (`:2433-2437`) requires every leg `pass` AND no leg `not_proven` ⇒ always False |
| Fixture | CONFIRMED | sha256 `5ffb297e239966269340d546a35ab5aa38588a460e1ab5b0fc717e8d1e343b8c`, working tree == committed blob; 15 A rows, all carrying `check_interval_seconds: "none"`; `generated_at_tip` = the pristine base `e877d238d` |
| No prod room / ledger | CONFIRMED (stronger) | harness `--env-file` `required=True` (`:2326-2327`) and the live-env resolver is a RAISING stub (`:368-379`); `--capture-only` is probed first and the harness REFUSES to run if the runner does not accept it (`:501-526`); delivery capture early-return (`rag_health_delivery.py:1619-1637`); prod-room refusal requires `RAG_HEALTH_ALLOW_PROD_ROOM=1` (`:1523-1536`) and **no test/rig/pack/harness file sets it** |
| Pack shape | CONFIRMED | `UNIT_FILES` = **5** files (`:117-123`); **17** legs; the NEW leg is **I1E** (`:857-873`) — the B2 cure: `check_interval_seconds=60` planted on the existing `malloc_trim` registration in `daemon/manager.py` ⇒ `i1_a_rows` RED; restore via `.packbak` + `restore.py` under `trap` (`:437-447`); vacuous-verdict guard `:250-259`; LEG 8 loud failure `:367-380`; RESULT contract `:886-899` |

---

## FINDINGS — disposition of the first round's findings at the new tip

| # | First-round finding | Disposition at `d7a5b21c8` |
|---|---|---|
| F1 | Empty `--state-file` silently fell back to `default_state_path()` | ✅ **CLOSED for the runner** (parse-time `parser.error` → exit 2; the fallback is unreachable for an empty value) — the unit can no longer diverge silently. Nuance: the DAEMON leg has no CLI and still falls back via `resolve_state_path()` (`:201-206`) — that IS the documented shared resolution (both legs must agree), so it is by design, not a defect |
| F2 | "≤60 s takeover" prose unreachable (the rule checks `age < lease` first ⇒ ≈180–240 s) | 🟡 **STILL OPEN** — the contract still promises ≤60 s at `:881` (§9.4 item 5), `:936` (§10), `:1044` (A3), `:1084` (A12), while the normative rule at `:717` is unchanged. The fix pass made the behaviour *pinned by a test* (dead-pid+fresh-ts ⇒ stand-down) — the discrepancy is now sharper, not resolved |
| F3 | Lease knobs named as env vars but hard-coded | 🟡 unchanged (design-doc naming gap; the runbook does not document them as tunable) |
| F4 | Sidecar filename documented nowhere | 🟡 unchanged (code derives `rag-health-state.owner.json` via `with_suffix`) |
| F5 | Dead-pid + fresh-ts path untested | ✅ **CLOSED** — `test_owner_lease_dead_pid_fresh_ts_stands_down` added and passing |
| F6 | Missing ≡ corrupt receipt reason | 🟡 unchanged (by design: both are `lease_unreadable`) |
| F7 | Pack baseline covered 3 of 5 lane test files | ✅ **CLOSED** — `UNIT_FILES` now 5 files; the slicing proof requires each to contribute ≥1 node |
| F8 | Runner `--env-file` live-path default | 🟡 unchanged (pre-existing; the harness always passes one explicitly) |
| F9 | Pack unregistered in PACKS.md | ✅ fixed by the tester (the fix pass also touched PACKS.md) |
| F10 | 7th metric-file red attribution | ✅ **CLOSED** — pre-existing (stale-sha confinement guard, red at base too); base red is 7/48, not 6/48 |
| Reviewer B2 | The enumerator was BLIND to `check_interval_seconds` | ✅ **CLOSED in the instrument** — `A_COMPARED_FIELDS` (`:202-213`) now carries `check_interval_seconds` as the tenth A field; the resolver/emitter exist (`:954-997`, `:1066`, `:1085`); the new **I1E** pack leg proves the gate bites; the fixture's 15 legacy rows all carry `"none"` |
| Tidier #1 | M6b's RED might come from the marker assertion (worthless mutation) | ✅ **CLOSED at the new tip** — the RED fires on the **unlocked-write** assertion (`test_rag_health_job.py:510`, "a pending cleared WITHOUT the lock would race the peer…", `assert '' == 'alert'`); the marker assertion (`:545-549`) is **not reached**. The arm proves what it exists to prove — **not** a worthless mutation |
| Tidier #2 | Pack baseline covers 3 of 5 files | ✅ **CLOSED** (F7) |
| Tidier #3 | Never-skipping `skipif` gates | ✅ **CLOSED** — gates removed, 0 skips |
| **F11** | NEW — pack hygiene: gitignored in-tree pytest residue | 🟠 **OPEN (minor)** — the pack's internal pytest sessions wrote `.pytest-scratch/session-*` + `.pytest_cache/` **inside the worktree** (no `ENSEMBLE_PYTEST_SCRATCH_ROOT` pinned). Invisible to `--porcelain`/`--diff` (gitignored) but a Class-3 no-write failure. Cure: the pack exports `ENSEMBLE_PYTEST_SCRATCH_ROOT` (+ `-p no:cacheprovider`) for its internal runs |
| **F12** | NEW — the proof harness's full pass is RED at this tip | 🔴 **OPEN (the one FAIL)** — LEG 8's 8th assertion (`not lock_file.exists()`) is **order-dependent**: LEG 1–7 probe, `state_lock()` creates the lock file with `O_CREAT` and never removes it, and LEG 8 shares `ctx.tmp` ⇒ the harness's full LEG 1–9 run reports `LEG 8 -> FAIL (7/8)` and **exits 1**. The product behaviour is correct (the receipt proves the lease branch returns before the lock is taken) and the pack's driver passes in a fresh tmp — which is exactly why the lane's own gate stayed green. Cure: give LEG 8 its own tmp subdir, assert on creation/mtime rather than existence, or have `state_lock` remove the lock file it creates |

**NEW ADVISORY (R2) — the reviewer's "fail-open state_lock" item is only HALF-closed.** The 3-state lock now yields `None` when the lock file cannot be opened (`health_probe_ownership.py:330`, `:363`), but both legs' PRIMARY checks are `acquired is False` (`rag_health_job.py:313`, `rag_health_probe.py:583`) — so in the DEGRADED case (`None`) both proceed, and the in-cycle deferred-clear retry paths (`rag_health_job.py:331-345`, `rag_health_probe.py:606-611`) can write WITHOUT cross-process protection. The refusal is honoured only on the post-delivery re-lock paths (`:541`, `:845`). The hoist commit narrowed the daemon leg from `if not acquired:` to `if acquired is False:` (`863dbd2f1`), which is what opens this path. Advisory: the design's "the deferred-clear MUST be refused" is only honoured when the lock file is openable. **Not a claim-breaker** for the "no unlocked write" property in the normal case.

**COMMISSION-FRAMING CORRECTIONS (recorded so the record is not wrong):**
1. "3 files NEW since `ae9ce51e6`" — the fix pass **added 0 files** and modified **19**.
2. "the six pending/lease symbols hoisted" — the six hoisted were the grace/capture constants + clock/int helpers; the five pending-protocol helpers were already shared at the previous tip.
3. "the 15 legacy rows carry 'none' in the fixture and `rag_health_probe` is the only non-'none' row" — the FIXTURE is the pristine **baseline** (15 rows, all `"none"`, `generated_at_tip` = the base); the probe row (60) appears in the **live scan** (A=16) via the `expect_added` rule, not in the fixture.

---

## GAPS — what I could NOT verify, and why (final)

1. **LEG 9 — the real send (TEST room + the operator's ari-seat DM): OPERATOR-GATED, NEVER EXECUTED.** The harness records it `not_proven` with **0 runner invocations**; executing the deployed path would post to the PRODUCTION room and write the PRODUCTION `notify_audit` ledger. `proof_complete` is therefore permanently `false` and the gate cannot close on LEG 1–8 alone.
2. **The harness's full pass is RED (F12)** — LEG 8's lock-file assertion is order-dependent; the *behaviour* is proven correct (receipt + 0 requests + no state write + no lock taken) and the pack's driver passes, but the committed harness's end-to-end run exits 1 at this tip.
3. **Leg A's daemon halves** (live heartbeat, takeover after a real daemon stop, `notify_audit` budget, the metrics door, the 5-metric family) — need a live daemon or the operator; fenced out.
4. **ensure.md Core `concurrency_atomic_unit_test` + the `dev.sh` grep** — outside the commission's scope; the lane touches the job lifecycle ⇒ **recommended pre-promote follow-up**.
5. **Live systemd `${VAR}` expansion** — reasoned from the unit artifact, not exercised (no unit installed; installing/enabling/starting is fenced out). LEG 8 spells the path out instead, so the systemd-side expansion itself remains unproven.
6. **The M3(c) `endswith` half (`:219`)** was never observed as an independent RED — shadowed by the length assert at `:218` (pytest stops at the first failed assert).
7. **The base-leg re-measurement of the 7 metrics reds** was not re-run against base `e877d238d`; attribution rests on the empty diff vs base + the 296-offender-vs-27-file footprint argument (only 3 of the 296 are the lane's).
8. **Concurrent-lane interference**: the fresh reviewer read this tip concurrently; its gitignored `.pytest-scratch` sessions and its RESULTS file appear in the worktree. Recorded as a **process note**, not a code finding — the tracked tree was byte-clean before and after every run.

---
---

# IMPLEMENTER APPENDIX — the F12 / F11 fix pass (NOT a tester verdict)

> **Recorded by**: the implementer (coder), immediately after the tester's re-strike above.
> **The tester has NOT re-struck this tip.** Everything the tester wrote above is left
> **verbatim** — it is their verdict on `d7a5b21c8`, and it stays their verdict. What follows
> is the implementer's own record of the fix pass that answers **F12** and **F11**.
> **Tip**: `1eb5a144efed8e04b4c6f4b7c8da87f304c312c9` (parent `d7a5b21c8`).
> **Files touched**: `scripts/maintenance/rag_health_probe_proof.py`,
> `test/packs/rag_health_probe_engine_migration_unit_test.sh`,
> `tests/unit/scripts/test_rag_health_probe_env.py`. Nothing else.

## F12 — the harness blocker: the cure, and the single-invocation proof

**Cure (option (i), the PREFERRED one): LEG 8 gets its OWN tmp subdirectory.** The lock file
lives in the same directory as the state file (`state_lock_path` = `Path(state).parent /
LOCK_FILENAME`), so LEG 8 now runs in `<ctx.tmp>/leg8/` — a lock file there could only exist
if **LEG 8 ITSELF** had taken the lock. The assertion therefore keeps its MEANING (it is not
merely made order-independent, which is what option (ii) would do) and loses the
order-dependence. **No production code was touched**: `daemon/rag/health_probe_ownership.py`'s
`state_lock` and the shared loader `daemon/rag/health_probe.py` are untouched.

**THE FULL LEG 1-9 RUN, ONE INVOCATION** (no live RAG load — a LOCAL fake good host on
`127.0.0.1` answering `GET /health` 200 + `POST /query/data` 200, plus a fenced env file
whose `DATABASE_URL` names a closed port; `--bad-host http://127.0.0.1:9`):

```
cd /home/nea/ensemble-src-wt-rag-health-probe-engine-migration && timeout 900 env \
  -u POSTGRES_HOST -u POSTGRES_PORT -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_DB \
  -u DATABASE_URL -u OPENAI_API_KEY -u RAG_HEALTH_STATE_FILE -u RAG_HEALTH_CAPTURE_FILE \
  -u RAG_HEALTH_CAPTURE_ONLY -u LIGHTRAG_HOST -u LIGHTRAG_API_KEY \
  ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 ENSEMBLE_RAM_GUARD=0 ENSEMBLE_SELF_ENV=dev \
  PYTHONDONTWRITEBYTECODE=1 HOME=/tmp/rag-hp-proof/fake-home PYTHONPATH="$PWD" \
  /home/nea/ensemble-src/.venv/bin/python scripts/maintenance/rag_health_probe_proof.py \
    --env-file /tmp/rag-hp-proof/fenced.env --host http://127.0.0.1:<port> \
    --bad-host http://127.0.0.1:9 --evidence-dir /tmp/rag-hp-proof/evidence
```

**EXIT STATUS = 0** (run twice: once plain, once with `--keep`; both exit 0).

```
LEG 1  -> PASS (39/39)      LEG 5  -> PASS (6/6)
LEG 2  -> PASS (4/4)        LEG 6  -> PASS (4/4)
LEG 3  -> PASS (8/8)        LEG 7  -> PASS (27/27)
LEG 4  -> PASS (9/9)        LEG 8  -> PASS (8/8)      <-- the blocker, now green
LEG 9  -> NOT_PROVEN (0/0)  (OPERATOR-GATED; exit-neutral by design)
SUMMARY pass=8 fail=0 not_proven=1 safety=PASS proof_complete=False
```

**LEG 8's 8/8 receipt from that single run**: `skipped=true` · `reason=owner_lease` ·
`check=none` · `transition=none` · `delivered=[]` · **requests=0** (the local counting stub saw
none) · **no state write** (`leg8-state.json` was not created) · **no lock taken** · **no
notification captured**.

**THE ORDER DEPENDENCY IS GONE — the filesystem proof.** The same run, repeated with `--keep`
so its throwaway tmp survives:

| path (relative to the harness's tmp dir) | state | who made it |
|---|---|---|
| `<tmp>/rag-health-state.lock` | **EXISTS** | LEGS 1-7 (their cycles took the shared lock; `O_CREAT`, never removed) |
| `<tmp>/leg8/leg8-env.env` | exists | LEG 8 (its fenced env file) |
| `<tmp>/leg8/leg8-state.owner.json` | exists | LEG 8 (the synthetic owner heartbeat) |
| `<tmp>/leg8/rag-health-state.lock` | **ABSENT** | — (LEG 8 took no lock) |
| `<tmp>/leg8/leg8-state.json` | **ABSENT** | — (no state write) |
| `<tmp>/leg8/leg8-capture.log` | **ABSENT** | — (nothing captured) |

The very file that used to make LEG 8 fail is still there, in the directory LEGS 1-7 share —
and LEG 8 passed 8/8 anyway, because it now asserts in a directory **only it** can write to.
That is the "prior-cycle-then-LEG-8" sequence the tester asked for: 51 runner invocations
precede LEG 8 in the run, and LEG 8 is green.

## The exit code — honest, and honest about what it is NOT

Before: `EXIT_OK if summary["fail"] == 0 else EXIT_LEG_FAILED` — a `not_proven` leg was loud
(stdout + stderr + the receipt) but **did not** decide the exit code.

Now: **the harness's OWN legs (LEG 1-8) decide it.** A `fail` **or** a `not_proven` on any of
them is a non-zero exit — the harness says "I could not prove this" instead of exiting 0 on a
leg it never discharged. **LEG 9 is OPERATOR-GATED and is never discharged here, so its
`not_proven` is recorded loudly (stdout + stderr + the receipt + `proof_complete`) but does
NOT decide the exit code.** *Reasoning*: if LEG 9 decided the exit code, the full LEG 1-9 run
could NEVER exit 0 while the real send is still an operator obligation — which would
contradict F12's acceptance criterion ("the full LEG 1-9 run exits 0 in one invocation"). The
lane's own rule "THE GATE MUST NEVER CLOSE ON LEG 1-8 ALONE" is preserved, but it is enforced
where it belongs: **`proof_complete`**, which stays `false` while LEG 9 is undischarged (it
requires every leg to pass and none to be `not_proven`). The exit code and the gate are
different instruments and are now separated.

New `summary` keys: `harness_legs`, `harness_leg_failed`, `harness_leg_not_proven`,
`harness_complete`, `operator_gated_legs`. `LegResult` gained `operator_gated: bool` (LEG 9
sets it), surfaced in the evidence JSON per leg.

## F11 — the pack's write hygiene

**Cure**: the pack pins `ENSEMBLE_PYTEST_SCRATCH_ROOT` to a fresh `mktemp -d` **outside the
worktree** for EVERY pytest invocation (exported to the children), adds `-p no:cacheprovider`
so no `.pytest_cache` is written either, and removes the scratch in the exit trap
(`trap 'restore_all; cleanup_scratch' EXIT INT TERM`; `cleanup_scratch` refuses to delete a
path outside `/tmp`).

**The mechanism, as a one-variable A/B** (same test file, same interpreter):

| run | in-tree residue | where the session dir landed |
|---|---|---|
| CONTROL — pytest WITHOUT the pin | `.pytest-scratch/session-20261222T143012-3711408-d898e0` **CREATED INSIDE the worktree** | inside the tree |
| TREATMENT — pytest WITH the pin | **NOTHING** (`git status --porcelain --ignored` → no `pytest-scratch`, no `pytest_cache`) | `/tmp/rag-hp-pytest-rBHaEx/session-20261222T143042-3712931-97061e` |

Note the verification view: `--porcelain --ignored`, **not** `--porcelain` — the default
porcelain view cannot see a gitignored artefact, which is precisely why the residue was
invisible to the lane's own fence.

## The `--env-file` test — the discrepancy RESOLVED

**The test did NOT exist.** The lane's record claimed *"a bare invocation exits 2 (test
added)"*; the reviewer could not find it, and the reviewer was right — there is no such test
anywhere in the tip. It exists now:

`tests/unit/scripts/test_rag_health_probe_env.py` —
- `test_bare_invocation_without_env_file_exits_2`: a REAL SUBPROCESS (`sys.executable` +
  the runner path, a scrubbed env, `cwd=REPO_ROOT`, no `--env-file`) → **exit 2**, and the
  stderr names `--env-file` and says it is `required`.
- `test_bare_invocation_names_the_missing_argument_only`: the message itself is pinned —
  `the following arguments are required: --env-file`.

A subprocess is the right instrument: the refusal path is argparse's `SystemExit(2)`, which an
in-process call would surface as a raised exception rather than an exit status.
**The file now has 12 tests; all 12 PASS** (`12 passed in 1.81s`).

## NOT RUN / NOT CLAIMED by this appendix

- The **fresh tester has not re-struck `1eb5a144e`** — this appendix is the implementer's
  record, not a verdict.
- **The pack's full run at this tip: `RESULT: PASS`, rc 0.** All 17 mutation legs
  RED-when-planted / GREEN-when-restored; the committed enumerator gate GREEN; the baseline
  **129 passed** (127 + the two new `--env-file` tests) with the 5-file slicing proof; the
  LEG 8 harness leg `LEG8_STATUS=pass` with **8/8 checks OK and 0 FAILED** (receipt
  `skipped=true` / `reason=owner_lease` / `check=none`, requests=0, no state write, no lock
  taken). The ceremony ran in an **EXCLUSIVE throwaway worktree at this tip** (the pack's own
  header requires one — it mutates the source in place, and a concurrent lane editing the
  same files would have had its edit overwritten by the pack's `.packbak` restore and would
  have seen a planted mutation as a false RED). After the run:
  `git status --porcelain --ignored | grep -E "pytest-scratch|pytest_cache"` → **NOTHING**;
  the tracked tree clean; no `.packbak` left; the pack's pytest scratch root (outside the
  tree) removed by the exit trap.
- **LEG 9 remains OPERATOR-GATED and undischarged** — unchanged by this fix pass.
- **Not exercised by this fix pass** (out of the fix pass's scope, unchanged): the live
  systemd `${VAR}` expansion, the real send, the daemon-down drill, the notify_audit write
  path, the 5-metric family. The sibling lane's own edits (both legs' lock checks, the design
  doc, the other test files) are NOT in `1eb5a144e` and were not touched here.
