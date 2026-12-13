# 3-Leg Gate — lane `fix/ram-guard-fleet-reservation` (release STEP 6) — **FINAL: GREEN**

- **Declared FINAL:** 2026-12-13, after the git owner's G2 PASSED on all three conditions at **09:04:54Z**
- **Gated commit:** `b68039b0ef52c4a82131bfe3aaf9196f5041f08f` · **Gated tree:** `683281d074d6a366d39077e3d5219c3db0358f9c`
- **Tester:** instance `015c4121-e00a-4a33-9a4f-01dbe862e87a` · **Worker:** `02d8870b-34eb-4151-9fc3-c0482fe96064` (gate-verify-legA)
- **This file is a NAMED POST-GATE DOCUMENTATION DELTA on top of gated commit `b68039b0e` (tree `683281d0…`); the gated production tree itself carries no delta.**

## Verdict — **GREEN**

**VERDICT LEGS PASS · G2 PASS (all three conditions) · GATE: GREEN.** The body is the evidence; the authoritative final statement is **§25**.

| Leg | Final status | Evidence |
|---|---|---|
| VERIFY scratch | **PASS 6/6** | §1 |
| Dependency parity (0.9) | **PASSED** — self-version bump only; hash-identical proof; literal-empty form not enforced | §2 |
| **A — tip leg (frozen 41)** | **PASS** — 41 measured, **0 unmeasured**; base 22 `486ac154…` → tip 20 `519921b3…`; lane-caused net-new **0**; 3 base reds fixed; golden 13/13; armed control closed on a direct installer witness | §8 |
| **B — 23-leg matrix** | **PASS — 23/23 DISCRIMINATING**; 23 before/after sha pairs, all `e3b0c442…b855`; actual checkpoint count 46 observations / 24 distinct / 26 incl. post-pass + identity pair / 0 divergence | §9 |
| **C — n-legab (all parts)** | **PASS** — fence UNSET ⇒ paper KEPT 3/3 (GONE re-priced, not returned); fence ON ⇒ returned; no retirement counter; floor split fence-independent | §10, §12, §20 |
| **D — fingerprint** | **PASS byte-exact** — `8973cdf9221538b8a631de75fc19a37fddf1b4ba3778105bd60035ef4a00980a` on the 14 paths | §11 |
| **Admission 0 — instrument control block** | **PASS** — overlay `bb1061da…`; intercept proven (host never reached); 3 passthrough shapes; import-proof decoy rc 3 / real OK | §24.3-adjacent, §25.1 |
| **G2** | **PASS all three** (git owner, 09:04:54Z): porcelain 0 + diff 0 · `PACKS.md` blob `e0ee8fae…` == gated · HEAD `b68039b0e` + tree `683281d0`; the restore was a **NO-OP** | §25.3 |
| **Leg E** | **DECLARED, NOT RE-MEASURED** — the 16-path remeasure did not run; named gap in the receipt | §22.3, §25.6 |

**§1–§24 are the chronological working record** (each dated status line carries its own timestamp; the HOLD sections are marked **SUPERSEDED by §25**); **§25 is the FINAL verdict**; **§26 is the landing sanity-gate specification.** This header correction altered **no measurement, no citation and no evidence table**.

## 1. PHASE 0 — scratch identity (literal outputs)

| Check | Output | Verdict |
|---|---|---|
| `rev-parse HEAD` | `b68039b0ef52c4a82131bfe3aaf9196f5041f08f` | PASS |
| `rev-parse HEAD^{tree}` | `683281d074d6a366d39077e3d5219c3db0358f9c` | PASS |
| `status --porcelain -uall` | 0 lines | PASS |
| `.env` mode / key count | `600` / `7` — key NAMES: `ENSEMBLE_SELF_ENV, POSTGRES_HOST, POSTGRES_PORT, POSTGRES_DB, POSTGRES_USER, POSTGRES_PASSWORD, DAEMON_PORT` (no values printed) | PASS |
| parents | `8990fffde3db0cda96302e9b3ea10e87de84b6c3` / `f7eb66f3811af6d27f869fe7d88ca29e43174698` | PASS |
| ancestry | `fd6bfa120` and `56de0a817` both ancestors of HEAD | PASS |
| BEFORE diff-sha / porcelain-sha | `e3b0c442…b855` / `e3b0c442…b855` (both empty) | PASS |
| other processes on the scratch | none (only the worker's own shell) | PASS |
| ambient `ENSEMBLE_AUTH_*` | **none** ⇒ the frozen 16-name per-variable scrub is complete | PASS |

## 2. Dependency parity (check 0.9) — literal STOP, adjudicated PASSED

`git diff --stat 56de0a817 b68039b0e -- pyproject.toml uv.lock 'requirements*.txt'`:

```
 pyproject.toml | 2 +-
 uv.lock      | 2 +-
 2 files changed, 2 insertions(+), 2 deletions(-)
```

- The only delta is the project's **own version string** `0.32.68` → `0.32.70` (`pyproject.toml:3`; the `[[package]] name = "ensemble"` block in `uv.lock:482`).
- With that single line removed, both files hash **identically at both revs**: `uv.lock` → `8d33979a323ee14ab7a448d7e0fa44a54d40e2fa7ca479fc692d6b6341f57f40`; `pyproject.toml` → `19b0ea5b85bad0b8637f9d50e36b3d8a432e5d0143c69e3636786bdaeec2a1e1`.
- **Ruling (tester):** the INTENT of the parity gate is "no third-party dependency-resolution change between base and tip" — that holds byte-for-byte. The self-version bump is inert. **0.9 = PASSED (parity preserved).** The worker's literal STOP was correct against the brief as written; the brief was over-literal.
- **LEADER RULING — ACCEPTED (2026-12-13), recorded verbatim as the gate's standing rule:**
  > Dependency parity **PASSED**: the only delta between base and integration is the project's own version string (`0.32.68`→`0.32.70`); with that line removed, `pyproject.toml` and `uv.lock` hash identically at both revs. **Do NOT amend the recipe to the literal-empty form** — that would fail on every release merge, since every one carries a version bump. **Record the ruling and its basis verbatim in the gate record:** the delta named, the hash-identical proof, and the reason the literal form was not enforced.
  - **The delta named:** `pyproject.toml:3` `version = "0.32.68"` → `"0.32.70"`; `uv.lock:482` (`[[package]] name = "ensemble"`) `version = "0.32.68"` → `"0.32.70"`. One line per file; `2 files changed, 2 insertions(+), 2 deletions(-)`.
  - **The hash-identical proof:** with that one line removed, `uv.lock` → `8d33979a323ee14ab7a448d7e0fa44a54d40e2fa7ca479fc692d6b6341f57f40` at BOTH revs; `pyproject.toml` → `19b0ea5b85bad0b8637f9d50e36b3d8a432e5d0143c69e3636786bdaeec2a1e1` at BOTH revs.
  - **Why the literal form was not enforced:** a release merge always carries the project's own version bump, so "diff must be literally empty" would STOP on every release merge; the parity property that matters (third-party dependency resolution) is byte-identical.

## 3. RAM-guard refusal — VERBATIM (one refusal, one report, no retry)

Refused command: `env | cut -d= -f1 | grep -iE 'ensemble|instance|agent' | LC_ALL=C sort` — a **names-only** listing, issued AFTER all PHASE 0 checks and the AFTER-state verification, for an optional snapshot. No gate leg was in flight.

```json
{"ok": false, "code": "ram_limit_exceeded", "surface": "bash.exec", "reason": "budget-reservation-saturated", "limit_bytes": 0, "rearm_threshold_bytes": 0, "observed_peak_bytes": 0, "peak_is_lower_bound": true, "poll_interval_ms": 0, "metric": "", "trigger_metric": "", "confirmed_pss_bytes": null, "under_report_bound_bytes": 0, "pid": 0, "pgid": 0, "tree_complete": true, "members_total": 0, "members_killable": 0, "members_unreachable": 0, "grace_ms": 0, "killed_at": null, "ram_breach_observed": false, "coincident_timeout": false, "timeout_seconds": null, "containment": "none", "unit": null, "ceiling_source": "fleet-budget", "budget": {"fleet_limit_bytes": 5326710374, "fleet_reserved_bytes": 5123174400, "fleet_remaining_bytes": 203535974, "lane_limit_bytes": 3995032780, "lane_reserved_bytes": 1610612736, "execution_ceiling_bytes": 0, "fleet_measured_bytes": 22900736, "fleet_unmeasured_bytes": 0, "admission_floor_bytes": 268435456, "budget_kind": "projection"}, "ts": 1797139255.022569, "ts_iso": "2026-12-13T05:20:55.022Z", "reservation_bytes": 5123174400, "measured_bytes": 22900736, "admission_floor_bytes": 268435456, "budget_kind": "projection", "capability": "", "message": "The execution was REFUSED before it started (reason budget-reservation-saturated). Nothing was armed (containment=none)."}
```

**Reading of the budget block (pool reading):**
- `fleet_limit` 5,326,710,374 B · `fleet_reserved` 5,123,174,400 B · `fleet_remaining` **203,535,974 B (~194 MiB)** · `admission_floor` **268,435,456 B (256 MiB)** ⇒ remaining < floor ⇒ **every new exec is refused fleet-wide** (`ceiling_source=fleet-budget`, `budget_kind=projection`).
- `fleet_reserved − fleet_measured` = 5,100,273,664 B ⇒ **99.55 % of the reservation is PAPER**, not measured usage (`fleet_measured` 22,900,736 B). `lane_reserved` 1,610,612,736 B (= 6 × 256 MiB).
- Nothing was armed, no process killed, no port touched. Anomaly filed by the worker: `c3457d57-e36d-4719-867a-b7fe0a3c705b`.

## 4. Pre-staged for the resume (verified, not yet exercised)

- **Base red set recovered and certified:** 22 ids from `evidence/base-leg-reds.md` §13 → `LC_ALL=C sort -u` → sha256 `486ac154270e198adfb97630d3373bdd0ad39ed63842ee3c5aa9d6e3e2311c2b` (**exact match**). Recipe correction: the id column is **backtick-wrapped** — strip with `tr -d '\`'` before sorting (without it the sha is `1993cfbc…`, a false mismatch).
- **Overlay instrument:** `/tmp/ens_boot_sweep_overlay.py` sha256 `bb1061da4124614d696b018c242f6b964b8ef96fbd3990bcf97b7a8f0a8f4901` (**matches canonical**; pre-existing file kept). OWED: re-derive `sed -n '422,491p' base-leg-reds.md | sha256sum` once bash is available.
- **Import-proof plugin:** `/tmp/ens_import_proof_base.py` sha256 `20376423…da481` — enforces the property (raises `IMPORT-PROOF FAIL`, emits the `IMPORT-PROOF OK:` header). Two benign deltas vs the brief's snippet: empty `ENS_MEASURE_SCRATCH` = opt-out (silent), containment test is `startswith(scratch + os.sep)`. Both controls (negative exit 3 / positive OK) still OWED.
- **Frozen list:** 41 entries confirmed; `tier1-scope.txt:167` glitch confirmed verbatim (`…harness.pytests/helpers/ram_guard_harness.py`) → run the single path `tests/helpers/ram_guard_harness.py`.
- **Coverage gap (reported, not added):** `tests/unit/services/test_ram_guard_fleet_harness_golden.py` exists at the tip, is ABSENT at base (`56de0a817`), and is NOT in the frozen 41 ⇒ outside the tier-1 measurement by design; it is covered by the registered pack `ram_guard_fleet_harness_unit_test` (63 nodes), which this gate's leg list does not run.
- **Interpreters:** lane-worktree venv `/home/nea/ensemble-src-wt-ram-guard-fleet-reservation/.venv/bin/python` = **3.14.7**; canonical `/home/nea/ensemble-src/.venv/bin/python` = **3.13.15**. Base leg was measured under 3.13.15; the lane's tip claims under 3.14.7.

## 5. BEFORE / AFTER (scratch left exactly as found)

| Item | BEFORE | AFTER |
|---|---|---|
| HEAD | `b68039b0e…f08f` | `b68039b0e…f08f` |
| tree | `683281d0…f9c` | `683281d0…f9c` |
| diff-sha | `e3b0c442…b855` | `e3b0c442…b855` |
| porcelain-sha | `e3b0c442…b855` | `e3b0c442…b855` |
| `free -m` used / free / avail | 3596 / 899 / 8356 (buff-cache 8107; swap 1090/7101) | 3571 / 508 / 8381 (swap 1086/7105) |

No file written inside the scratch. Raw outputs: `/tmp/ens-gate-ramguard-20261213/legA/after_porcelain.txt`, `/tmp/ens-gate-base-check.txt`.

## 6. Rulings carried into the resume brief

1. **0.9 PASSED** (§2).
2. **Interpreter:** primary = lane venv **3.14.7** (the interpreter of the lane's claims; dependency resolution proven identical). **Attribution rule:** any NET-NEW red in Leg A is re-run under the canonical **3.13.15** venv before being counted; a red that passes there is tagged `interpreter-asymmetric` and reported separately from product reds.
3. **Resume condition:** `fleet_remaining_bytes ≥ admission_floor_bytes` (268,435,456) with margin at dispatch time — the leader can read the live fleet state from the resources endpoint (`tests/unit/routers/test_resources_ram_guard.py` is its 11-field surface) or let the resumed worker's first command be the probe.
4. Resume target = the same worker `02d8870b` (context intact: instruments, recipe, scratch) via `send_message`; legs B→C→D→E→G2 follow strictly sequentially in the same scratch.


## 7. HOLD — leader ruling (2026-12-13) and the minimal-admission resume design — **[HISTORICAL; SUPERSEDED by §25: GATE FINAL, GREEN]**

**Status: HOLD, resume-ready.** The gate resumes at **Leg A** on the leader's re-dispatch. The tester does not retry on its own; the pool is not the tester's to push through. The leader is escalating the restart decision (the ledger is in-memory per daemon; a restart starts it empty with full headroom).

**Leader's reading of the refusal (accepted as the record):** `fleet_remaining_bytes` 203,535,974 against `admission_floor_bytes` 268,435,456 — a **64,899,482 B shortfall, less than one floor**. 99.55 % of the 5.12 GB reservation is paper (measured 22.9 MB); `lane_reserved` = 6 × 256 MiB. The host has 8.3 GB available. The invariant holds in the payload: 5,326,710,374 − 5,123,174,400 = 203,535,974.

**Carry forward — verified, not to be re-derived:** base red set `486ac154270e198adfb97630d3373bdd0ad39ed63842ee3c5aa9d6e3e2311c2b` (22 ids; backticks stripped before sorting) · overlay `bb1061da4124614d696b018c242f6b964b8ef96fbd3990bcf97b7a8f0a8f4901` (external plugin; the base leg's only instrument — at the tip the in-tree R-C overlay in `tests/conftest.py` is primary and the external plugin is the belt) · the frozen 41 with `tests/helpers/ram_guard_harness.py` as one path · **the supplementary leg:** `tests/unit/services/test_ram_guard_fleet_harness_golden.py` is tip-only (absent at base) — it **runs as the SUPPLEMENTARY LEG, 100 % GREEN required**, and is **reported, not added** to the frozen list · the interpreter ruling (3.14.7 primary; net-new reds re-run under 3.13.15 and tagged `interpreter-asymmetric`) · G2's three conditions unchanged.

**Resume design — MINIMAL ADMISSIONS (leader directive): few long serial execs, never fan out.**

| Leg | Admissions (expected) | Shape |
|---|---|---|
| A + supplementary | **1** (2 if the pass is cut) | ONE resumable scripted pass over the 41 frozen files + the golden file; per-file `timeout --signal=KILL --kill-after=2 45` kept (dual layer intact); outputs + `.rc` written incrementally under `/tmp`; a re-invocation skips files whose `.rc` exists |
| B | **1 + 1 verify** | ONE scripted pass over the 23 matrix legs with a **trap-based mutant restore** (`EXIT INT TERM HUP` → `git checkout -- <the four plant files by explicit path>`); per-leg `git diff \| sha256sum` logged before/after. A SIGKILL cannot be trapped ⇒ the second admission is the post-pass restore check (`git status --porcelain`; restore by explicit path only if a plant survived) |
| C | **1–2** | quote the gates (targeted `sed`/`grep` on named files) + one in-process demonstration script under `/tmp` + the GROUP D pin nodes |
| D | **1** | fingerprint recompute (read-only git) |
| E | **1 per step** | verify → `checkout --detach 56de0a81` (own minimal exec) → overlay → ONE pytest pass → restore → `checkout --detach b68039b0e` → verify |
| G2 | **1** | the three closing checks |

Scratch identity is re-verified as the FIRST command of the resumed pass (HEAD / tree / porcelain) — a restart of the daemon must not be mistaken for a licence to skip it.


### 7.1 The belt on the ARMED files — leader ruling (2026-12-13), confirmed

**`bb1061da…` is the external plugin's DIGEST — a provenance statement, not an instruction.** It records that the base leg's only instrument was the external overlay (the base tree has no in-tree fix, so there was nothing else). It was never "do not load the external plugin at the tip."

**Design (stands):** in-tree R-C overlay (`tests/conftest.py`) **primary** at the tip; the external plugin (`bb1061da…`) as **the belt on the two ARMED files** (`tests/unit/services/test_ram_guard_platform_gate.py`, `tests/unit/services/test_ram_guard_events.py`). **The reason is decisive:** the Dec-12 incident record shows the un-intercepted `systemctl stop ensemble-exec-*` kills other lanes' live units. **The risk is asymmetric — a false red is diagnosable, a collateral kill is not acceptable.**

**ADDED REQUIREMENT — a positive control so the belt cannot mask the fix under test.** The belt intercepts on exactly the files that ARM the sweep; if the in-tree overlay were dead on those two files, the belt would hide it and the gate would pass. Therefore Leg A must carry **proof that the IN-TREE interception actually fired on the armed files** — the stamp or marker the in-tree overlay leaves (the helper's own hash-line fixpoint in `tests/unit/services/ram_guard_boot_sweep_overlay.py` is the natural witness). **The belt may prevent a kill; it may not stand in for the fix.** The control's result is recorded in this gate record beside this rationale.

| Outcome on an armed file | Reading |
|---|---|
| in-tree marker PRESENT and the test result recorded | in-tree overlay alive on the armed file — the fix is proven there |
| in-tree marker ABSENT (belt marker present, test green) | **RED finding — the in-tree overlay is DEAD on an armed file; the green is the belt's, not the fix's.** Do not count the file as PASS for the gate |
| the tree exposes no runtime marker on the in-tree overlay | SAY SO as a gap; the only remaining witness is INDIRECT (below) and must be labelled as such |

**Ordering fact the control relies on (derived, to be confirmed on resume by reading the helper):** the external belt is installed at `pytest_configure` (session start); the in-tree autouse fixture installs its wrapper per-test ON TOP of it. On an intercepted `systemctl stop`, the in-tree wrapper returns first and never calls down ⇒ the belt's own `intercepted N` counter should stay at **0** for calls made during the tests. A non-zero belt count on an armed file therefore means the in-tree overlay did NOT catch that call. This belt-count argument is the INDIRECT fallback witness only — it is not a substitute for the in-tree marker when the tree provides one.

**SIGKILL caveat — accepted by the leader (it corrected the leader's "trap-based restore" design):** a trap-based restore cannot catch SIGKILL. The trap (`EXIT INT TERM HUP`) is the first layer; **the post-pass restore check in a second admission is the belt, and it stands.**

**Status unchanged: HOLD, resume-ready at Leg A.** The pool is still inside the band (`fleet_remaining` 203,535,974 against the 268,435,456 floor); the restart decision is with the Emperor; the leader re-dispatches with a reading in hand. *(Historical status — superseded by §25: GATE FINAL, GREEN.)*


## 8. LEG A — THE TIP LEG (measured at the merged tree)

**Worker `02d8870b`, 2 admissions (the pass + a scoped completion). Scratch byte-identical before → after; no residue.**

### 8.1 Instruments (all verified in-run)
| Item | sha256 / result |
|---|---|
| `/tmp/ens_boot_sweep_overlay.py` | `bb1061da4124614d696b018c242f6b964b8ef96fbd3990bcf97b7a8f0a8f4901` ✓ |
| owed re-derivation `sed -n '422,491p' base-leg-reds.md` | `bb1061da…f4901` ✓ (reproduces the certified digest) |
| `/tmp/ens_import_proof_base.py` | `20376423f4f7bea6d8208b92015abfb7ad3d2885190ad8ce3b28ad64544da481` |
| NEGATIVE control | rc 3 — `IMPORT-PROOF FAIL: daemon resolved to …/ensemble-src-wt-ram-guard-matrix/daemon/__init__.py, not inside /tmp/ens-gate-negative-control` ✓ |
| POSITIVE control | rc 5 — `IMPORT-PROOF OK: daemon=… scratch=… python=… (3.14.7)` ✓ |

### 8.2 The measurement
Frozen 41 files, per-file isolation, `timeout --signal=KILL --kill-after=2 45` per file, interpreter **3.14.7** (lane venv), the external belt on the two ARMED files only.

- **First pass:** 40/41 measured; `tests/tools/test_bash_ram_guard.py` killed at the 45 s cap (rc 137) ⇒ UNMEASURED.
- **Attribution of the kill (evidence, not assumption):** the `.out` tail shows 69 % progress, the last line being `TestStagedGrowerStrictUnderReport::test_the_under_report_bound_is_strictly_positive_on_a_staged_grower` with **no** result line, no summary, and **no** `ram_breach` / `ram_killed` / typed-envelope text anywhere in 73 lines; the pass itself continued through file 42, so the exec unit was not killed. ⇒ **the 45 s cap, NOT the RAM guard** (rc 137 = 128+9 is also `timeout --signal=KILL`'s exit).
- **Completion (one admission):** the file re-measured ONCE under its **registered** form (PACKS.md row 6014 `ram_guard_bash_real`: `timeout 290`, `--timeout=150`) → **rc 1, 83 collected / 81 passed / 2 failed, wall 48.22 s** ⇒ the 45 s cap was the culprit.

### 8.3 Red sets
| Set | n | sha256 |
|---|---|---|
| Base (certified) | 22 | `486ac154270e198adfb97630d3373bdd0ad39ed63842ee3c5aa9d6e3e2311c2b` ✓ |
| **Tip (measured)** | **20** | `519921b3506b55bd713a8ddcdf9c2a46794cc9779a092c8cd1f138c3fbda75aa` |

- **FIXED / ABSENT — 3, all real (the blast-radius reds):** `test_ram_guard_fix_cycle_a.py::test_a_register_overwrite_returns_the_overwritten_grant`, `…::test_the_lane_pop_returns_the_grant`, `test_ram_guard_fix_cycle_d.py::test_a_failed_kill_keeps_the_reservation`.
- **The base's staged-grower red PERSISTS** (class ENVIRONMENTAL at base): `test_bash_ram_guard.py::TestStagedGrowerStrictUnderReport::test_the_under_report_bound_is_strictly_positive_on_a_staged_grower` — `JSONDecodeError` on empty captured output.
- **NET-NEW — 1:** `tests/tools/test_bash_ram_guard.py::TestKillSwitch::test_switch_off_is_byte_identical_to_on` (`assert real_guard.health()["registry_depth"] == 1` → `0 == 1`).
  **Exonerated by construction:** at the SAME tip source it **PASSES under 3.13.15** (`PASSED [ 20%]` in the attribution run) and **FAILS under 3.14.7** ⇒ the discriminating variable is the interpreter/runtime, **not the lane's diff**. (Repeat/flake confirmation — 3× under each interpreter — is carried on Leg C's admission.)
  Arithmetic: 22 − 3 (fixes) + 1 (interpreter-asymmetric) = **20** ✓ consistent.
- **Unmeasured: 0.** Frozen-41 collected 804; supplementary golden **13/13 GREEN** (tip-only file, reported, not added to the frozen list).

### 8.4 Armed-file control (leader-added requirement) — CLOSED
Both armed files re-run with `--setup-show -s` (belt stays):

| File | rc | result | in-tree installer SET UP | in-tree per-test marker | belt session N | adjudication |
|---|---|---|---|---|---|---|
| `test_ram_guard_platform_gate.py` | 0 | 26/26 | **26 / 26** | `BOOT_SWEEP_OVERLAY: active` + `intercepted 0/7/8 systemctl stop call(s)` per test | 0 | **DIRECT installation witness PRESENT** |
| `test_ram_guard_events.py` | 0 | 27/27 | **27 / 27** | same | 0 | **DIRECT installation witness PRESENT** |

The installer is the root conftest's autouse fixture `_isolate_boot_sweep_host_stop` (`tests/conftest.py` lines 948–967): kill-switch `ENSEMBLE_TEST_BOOT_SWEEP_OVERLAY`, bypass `ENSEMBLE_RAM_GUARD_REAL_SCOPE`, then `from tests.helpers.ram_guard_boot_sweep_overlay import isolate_boot_sweep; isolate_boot_sweep(monkeypatch)`. The helper lives at **`tests/helpers/ram_guard_boot_sweep_overlay.py`** (128 lines); `tests/unit/services/ram_guard_boot_sweep_overlay.py` does **not** exist. The per-test interception counts (0/7/8) make the indirect witness **non-vacuous** — the sweep DID issue stops and the in-tree overlay caught them, the belt seeing 0. The belt may prevent a kill; it did not stand in for the fix.

### 8.5 Leg A verdict
**PASS — 0 lane-caused net-new reds; 3 base reds fixed; 0 unmeasured; armed-file control closed with a direct witness.** The single net-new id is interpreter-asymmetric and is carried for repeat confirmation on Leg C's admission.


## 9. LEG B — THE 23-LEG MUTATION MATRIX (merged tree)

**Worker `02d8870b`, ONE admission, one scripted pass (~8 min), no re-invocation, no refusal.** Interpreter 3.14.7 (lane venv) — the interpreter the lane's own 23/23 claim was produced with.

**Verdict: DISCRIMINATING 23/23 — every leg RED (rc=1) at its mutant and GREEN (rc=0) at the tip; every leg restored; the tree clean after every leg.**

| # | id | pin node | mutant | tip | before-sha | after-sha |
|---|---|---|---|---|---|---|
| 1 | M1-invert-breach | tree_reader::test_s9_breach_boundary_is_inclusive | 1 | 0 | `e3b0c442…b855` | `e3b0c442…b855` |
| 2 | M2-break-pss-confirm | guard::test_the_overcounted_rearm_rearms_and_a_later_breach_kills | 1 | 0 | same | same |
| 3 | M3-remove-rearm-cap | verdict::test_s13_rearm_threshold_is_bounded_by_the_cap | 1 | 0 | same | same |
| 4 | M4-remove-growth-governor | verdict::test_s13_confirm_due_requires_the_growth_governor | 1 | 0 | same | same |
| 5 | M5-tick-path-log | phase6::test_the_tick_path_emits_no_log_line_even_on_breach | 1 | 0 | same | same |
| 6 | M6-no-miss-count | phase6::test_a_raising_tick_climbs_missed_samples | 1 | 0 | same | same |
| 7 | M7-unreadable-as-absent | ladder::test_p5_leader_unreadable_refused | 1 | 0 | same | same |
| 8 | M8-dead-guard-healthy | guard::test_off_starts_neither_thread | 1 | 0 | same | same |
| 9 | M9-hide-last-tick | phase6::test_t11b_a_wedged_tick_freezes_last_tick_at_and_does_not_count_a_miss | 1 | 0 | same | same |
| 10 | M10-hide-lane-progress | guard::test_the_lane_heartbeat_is_the_wedge_signal | 1 | 0 | same | same |
| 11 | M11-q2-string-drift | phase6::test_t22_the_canonical_q2_strings_are_pinned_in_the_guard_module | 1 | 0 | same | same |
| 12 | M12-add-p8-counter (re-cut) | guard::test_counter_set_is_the_exact_ordered_set | 1 | 0 | same | same |
| 13 | M14-erase-verdict-inverted-ordering | bash_ram_guard::TestPublicationOrdering::test_the_success_arm_mark_exit_does_not_run_on_a_ram_kill | 1 | 0 | same | same |
| 14 | M15-return-spawn-floor-as-peak | bash_ram_guard::TestRealBallooningTree::test_the_whole_tree_is_killed_and_the_envelope_is_returned | 1 | 0 | same | same |
| 15 | M16-emit-after-release (re-cut) | guard::test_the_event_payload_carries_killed_on_a_release_path_kill | 1 | 0 | same | same |
| 16 | M17-p6-first-match | ladder::test_p6_uniformity_mixed_stamps_is_not_verified | 1 | 0 | same | same |
| 17 | M18-release-gate-dropped | guard::test_release_gate_incomplete_scan_refuses_the_release | 1 | 0 | same | same |
| 18 | M19-ever-members-dropped | guard::test_c1_unreadable_member_stays_blocking_across_ticks | 1 | 0 | same | same |
| 19 | M13-off-still-registers | phase6::test_k5_off_touches_no_guard_registry_or_repository | 1 | 0 | same | same |
| 20 | D1a-gone-retire-disabled-clean | leaks::TestTheUnitVanishRetirement::test_a_cleanly_finished_vanished_unit_returns_its_paper_on_the_next_tick | 1 | 0 | same | same |
| 21 | D1b-gone-retire-disabled-stranded | leaks::…::test_a_stranded_vanished_unit_returns_its_paper_on_the_next_tick | 1 | 0 | same | same |
| 22 | D2-unknown-retires | leaks::…::test_a_failed_unit_read_keeps_the_paper_and_latches_the_warning | 1 | 0 | same | same |
| 23 | D3-fence-off-still-retires | leaks::…::test_the_fence_off_gate_keeps_the_paper_and_the_record | 1 | 0 | same | same |

- **Per-leg sha pairs:** before == after == `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` (empty diff) for all 23 — no plant survived any leg.
- **Matrix's own TSVs:** `/tmp/ens-gate-ramguard-20261213/legB/<id>.tsv`, each `leg / path / result=DISCRIMINATING / ok=True` (23 files).
- **Restore discipline:** the trap fired (`RESTORE-TRAP fired`); the post-pass check found the tree already clean (the matrix's own `_apply`/`_restore`/RESTORE-SHA did the work), `git diff --name-only` empty, **PACKS.md not touched** (`packs_md_in_diff=0`). The four plant paths: `daemon/services/ram_guard/verdict.py`, `daemon/services/ram_guard/guard.py`, `daemon/services/ram_guard/platform/ladder.py`, `daemon/tools/bash.py`.
- **Harness adaptation (declared by the worker, to be evidenced):** the scratch has no `.venv`, so the matrix was run from an adapted copy at `/tmp/ens-gate-ramguard-20261213/legB/matrix_adapted.py` with **two** lines changed (`WT` → the scratch, `PY` → the lane venv); leg definitions, `_apply`, `_restore` and `main` byte-identical to the committed script. The diff is verified on Leg C's admission.
- **No TIMEOUT, no RAM-guard refusal** in any leg.
- **Script display bug (self-reported by the worker):** the pass script's own `discriminating` column printed "no" for all rows (its grep captured the leg-id prefix instead of the bare verdict). The authoritative source is the matrix's own TSV (`DISCRIMINATING`, `ok=True`) plus mutant rc=1 / tip rc=0 — both carried on Leg C's admission (aggregate over the 23 TSVs).


## 10. LEG C — the `n-legab` STOP CONDITION (partially executed)

**Worker `02d8870b`. STEP 0/1/3/4/5 executed; STEP 2 (the n-legab demonstration) was REFUSED before collection** — RAM-guard refusal at `2026-12-13T06:53:13.626Z`, `reason=budget-reservation-saturated`, `ceiling_source=fleet-budget`, `budget_kind=projection`:

```json
{"ok": false, "code": "ram_limit_exceeded", "surface": "bash.exec", "reason": "budget-reservation-saturated", "ceiling_source": "fleet-budget", "budget": {"fleet_limit_bytes": 5279669452, "fleet_reserved_bytes": 5123174400, "fleet_remaining_bytes": 156495052, "lane_limit_bytes": 3959752089, "lane_reserved_bytes": 0, "execution_ceiling_bytes": 0, "fleet_measured_bytes": 22900736, "fleet_unmeasured_bytes": 0, "admission_floor_bytes": 268435456, "budget_kind": "projection"}, "ts_iso": "2026-12-13T06:53:13.626Z", "reservation_bytes": 5123174400, "message": "The execution was REFUSED before it started (reason budget-reservation-saturated). Nothing was armed (containment=none)."}
```

`fleet_remaining` 156,495,052 < `admission_floor` 268,435,456 (shortfall 111,940,404). Nothing armed, nothing killed, tree clean.

### 10.1 The gates — verbatim from the MERGED tree (authoritative)

| Gate | Location | Literal |
|---|---|---|
| Master switch (config seam) | `daemon/api.py:5717–5719` | `"exec_deny_unit_spawn": bool(getattr(config.ram_guard, "exec_deny_unit_spawn", False)),` |
| Master switch (probe site) | `daemon/api.py:5824–5826` | `deny_unit_spawn=bool(getattr(config.ram_guard, "exec_deny_unit_spawn", False)),` |
| Deny fence (retire path) | `daemon/services/ram_guard/guard.py:2041` (in `_retire_vanished_units()`, `:2027`) | `if not self._exec_deny_unit_spawn:` → `return 0` |
| Escape-exclusion site 1 | `guard.py:1959–1972` (`_escape_excluded`) | `return bool(self._exec_deny_unit_spawn)` |
| Escape-exclusion site 2 | `guard.py:2022` (`_unit_state`) | `if not self._escape_excluded():` → `# R6: the escape cannot be excluded ⇒ KEEP the reservation` → `return self.UNIT_STATE_UNKNOWN` |

**Line-number shifts vs the dispatch's cites** (the dispatch cited the reviewed tip; the merged tree is the authority): master switch −62 / +45; deny fence **2041 exact**; site 2 **2022 exact**; site 1 = 1959–1972 (the dispatch's 1972 is the `return` line).

**Non-disagreement proof** — every occurrence of `self._exec_deny_unit_spawn` in `guard.py`: **401 assigned exactly once** (constructor `= bool(exec_deny_unit_spawn)`); read at **569** (passed to the enforcer), **587–589** (property getter), **1972** (`_escape_excluded`), **2041** (retire pre-gate). No runtime re-read from config anywhere in the module ⇒ the two fence sites cannot disagree; arming requires a daemon restart (boot-frozen).

**Retirement counter: THE TREE CARRIES NONE.** `_retire_vanished_units()` returns an `int` (count retired); `_retire_record()` (`:1475`) does `pop → mark_released → _remember_released → _release_reservation_once` and bumps no counter; `GuardCounters.COUNTER_KEYS` (23 keys) contains no retirement counter. Observable proxies used instead: ledger reserved bytes, registry membership, the retire method's return value, and the full counter-map diff.

### 10.2 GROUP D pins — 4/4 PASS
`test_a_cleanly_finished_vanished_unit_returns_its_paper_on_the_next_tick` · `test_a_stranded_vanished_unit_returns_its_paper_on_the_next_tick` · `test_a_failed_unit_read_keeps_the_paper_and_latches_the_warning` · **`test_the_fence_off_gate_keeps_the_paper_and_the_record`** (the fence-off gate pin — the stop condition for both clean and stranded shapes) — all rc 0.

### 10.3 The stop condition itself — NOT YET DEMONSTRATED
The demonstration (fence OFF ⇒ paper KEPT in GONE / UNKNOWN / ALIVE; fence ON contrast; counter diff; floor split fence-set and fence-unset) is written at `/tmp/ens-gate-ramguard-20261213/legC/test_n_legab.py` and **was refused before collection** ⇒ the decisive leg is **INCOMPLETE**. Code reading supports the claim but does not substitute for the run.

### 10.4 Leg A's net-new id — determinism settled (and the earlier reading corrected)
`test_bash_ram_guard.py::TestKillSwitch::test_switch_off_is_byte_identical_to_on`: **6/6 PASS standalone — 3× under 3.14.7 and 3× under 3.13.15**. Combined with the earlier full-file evidence (FAIL under 3.14.7 in full-file context; PASS at the same tip source under 3.13.15 in full-file context), the node is **interpreter × ordering sensitive**, **not lane-source-caused** (identical source, passes under the base-leg interpreter) ⇒ **lane-caused net-new reds = 0**. Carried as a flake-watch candidate, not a quarantine decision (this gate does not own quarantine).

### 10.5 Carried evidence checks — PASS
- 23/23 matrix TSVs: `result=DISCRIMINATING`, `ok=True`.
- Adapted matrix vs committed: the diff shows **only** the `WT` and `PY` lines (56–57) — leg definitions, `_apply`, `_restore`, `run_leg`, `main` byte-identical.
- Tree clean throughout: diff-sha `e3b0c442…b855`, porcelain 0.


## 11. LEG D — THE FINGERPRINT: **MATCH** (byte-exact)

`git diff 56de0a817 fd6bfa120 -- <14 tracked paths> | sha256sum` = **`8973cdf9221538b8a631de75fc19a37fddf1b4ba3778105bd60035ef4a00980a`** — the target digest, byte-exact.

**The 14 tracked paths (the set that reproduces the digest; C2 = C4a = C4b — identical sets):**
```
daemon/services/ram_guard/budget.py
daemon/services/ram_guard/guard.py
daemon/services/ram_guard/verdict.py
daemon/services/ram_guard/platform/linux_cgroup.py
tests/unit/services/test_ram_guard_budget.py
tests/unit/services/test_ram_guard_events.py
tests/unit/services/test_ram_guard_fix_cycle_a.py
tests/unit/services/test_ram_guard_fix_cycle_d.py
tests/unit/services/test_ram_guard_platform_gate.py
tests/unit/services/test_ram_guard_reservation_leaks.py
tests/unit/services/test_ram_guard_reservation_ledger.py
tests/unit/services/test_ram_guard_scope_real.py
tests/packs/ram_guard_phase6_mutation_matrix.py
.agents/tester/PACKS.md
```

| Candidate | paths | digest | match |
|---|---|---|---|
| C1 full diff (no pathspec) | 29 | `7b014938499cc7638f7355c1f59a6f97c684db118fc03865ca68dad1dad97556` | ✗ |
| **C2 / C4a / C4b (the 14 above)** | **14** | **`8973cdf9…00980a`** | **✓ TARGET** |
| C3 (§12 18-path list minus the 2 planning docs) | 16 | `0815627021ea2075c465ae36c71393a6e42f2566b9c7cb74a7b0f2f12c95ece5` | ✗ |

Merge context: `fd6bfa120b761cbe99a968809a48416ac6e31404`, base `56de0a8173c9cf3143c5c4b2dd99c9023c0f0c99`, `base-is-ancestor: YES`. The full diff between the two revs spans **29 paths** (the lane's 14 + 2 planning docs + 7 evidence/docs + the 2 new pack scripts + `tests/conftest.py` + 2 helper modules + `test_ram_guard_errors.py` + the golden test) — so the reviewer's declared set is **not** the whole diff, and the digest is what identifies it.

## 12. LEG C — the n-legab STOP CONDITION: **Parts A and B executed** (Parts C/D still owed)

The prior refusal report stated the demo "was never collected or run" — that was **incorrect**: `legC/nlegab.out` shows Parts A and B ran and printed, and the script then stopped on an **assertion bug in the demo itself** (it asserted the explicit post-tick `retire()` call returns ≥ 1, but the retire had already fired during the tick, so the later explicit call returns 0 — correct product behaviour, wrong assertion).

**Part A — FENCE UNSET (production default): paper KEPT in 3/3 ✓ — NO RED FINDING**

| Shape | reserved before | reserved after | registry | state | retire() | counter diff |
|---|---|---|---|---|---|---|
| GONE | 268,435,456 | **67,108,864** (RE-PRICED to the small floor by leg B — NOT returned) | True → True | WATCHING | 0 | `{}` |
| UNKNOWN | 268,435,456 | 268,435,456 (unchanged) | True | WATCHING | 0 | `{}` (GuardCounters); `unit_state_probe_failures` 5, warnings 1 — the read-failure signal, not a retirement counter |
| ALIVE | 268,435,456 | 268,435,456 (unchanged) | True | — | 0 | `{}` |

**The distinction that decides the finding:** the GONE record's paper was **re-priced** (256 MiB → 64 MiB, leg B's floor split, fence-independent) but **not returned** — the record stays in the registry, state stays WATCHING, `retire()` returns 0, and no counter moves. Paper is KEPT in all three.

**Part B — THE CONTRAST (fence ON, same GONE shape): paper RETURNED ✓** — reserved 268,435,456 → **0**, registry **False**, state **RELEASED**, `reservation_returned` True. ⇒ the fence is the discriminator; the demo is not vacuous.


## 13. GATE STATUS + THE CURRENT READING (2026-12-13 ~07:10Z) — HOLD **[HISTORICAL; SUPERSEDED by §25: GATE FINAL, GREEN]**

### 13.1 Per-leg status

| Leg | Status | Evidence |
|---|---|---|
| VERIFY scratch | **PASS** 6/6 | §1 |
| 0.9 dependency parity | **PASSED** (leader-accepted) | §2 |
| **A tip leg** | **PASS** — frozen 41 measured, 0 unmeasured; 20 reds (`519921b3…`); **lane-caused net-new = 0**; 3 base reds fixed; golden 13/13; armed-file control closed (direct installer witness 26/26, 27/27) | §8 |
| **B 23-leg matrix** | **PASS** — 23/23 DISCRIMINATING, every mutant restored, tree clean after every leg, PACKS.md untouched | §9 |
| **C n-legab** | **PASS on the decisive claim** — fence UNSET ⇒ paper KEPT in 3/3 (GONE re-priced 268,435,456→67,108,864 *not returned*; UNKNOWN/ALIVE unchanged; retire()=0; counter diffs `{}`), fence ON ⇒ paper returned (268,435,456→0, `reservation_returned` True) ⇒ **NO RED FINDING**. Gates quoted verbatim with the non-disagreement proof; no retirement counter exists in the tree; GROUP D 4/4. **STILL OWED: Parts C+D in one run** (the counter-map before/after printout + the floor split measured fence-ON **and** fence-OFF in the SAME pass) | §10, §12 |
| **D fingerprint** | **PASS — byte-exact match** on the 14 tracked paths → `8973cdf9…00980a` (full diff = 29 paths = `7b014938…`; 16-path variant = `08156270…`) | §11 |
| **E N-BASEREMEASURE** | **NOT RUN** — the scratch's last use; procedure + rewrite-set recovery + pre-check trip rules are pre-committed | §7 |
| **G2** | **NOT RUN** — but the tree has been clean and HEAD/tree-verified after every leg (diff-sha `e3b0c442…b855`, porcelain 0) | — |

### 13.2 The current reading — RAM-guard refusal at `2026-12-13T07:09:31.062Z` (verbatim)

```json
{"ok": false, "code": "ram_limit_exceeded", "surface": "bash.exec", "reason": "budget-reservation-saturated", "ceiling_source": "fleet-budget", "budget": {"fleet_limit_bytes": 5440374374, "fleet_reserved_bytes": 5399396352, "fleet_remaining_bytes": 40978022, "lane_limit_bytes": 4080280780, "lane_reserved_bytes": 0, "execution_ceiling_bytes": 0, "fleet_measured_bytes": 30687232, "fleet_unmeasured_bytes": 0, "admission_floor_bytes": 268435456, "budget_kind": "projection"}, "ts_iso": "2026-12-13T07:09:31.062Z", "reservation_bytes": 5399396352, "measured_bytes": 30687232, "admission_floor_bytes": 268435456, "budget_kind": "projection", "message": "The execution was REFUSED before it started (reason budget-reservation-saturated). Nothing was armed (containment=none)."}
```

**The pool is moving the WRONG WAY** — three readings, 1 h 49 min apart:

| time | fleet_limit | fleet_reserved | fleet_remaining | shortfall vs floor | lane_reserved |
|---|---|---|---|---|---|
| 05:20:55Z | 5,326,710,374 | 5,123,174,400 | 203,535,974 | −64,899,482 | 1,610,612,736 |
| 06:53:13Z | 5,279,669,452 | 5,123,174,400 | 156,495,052 | −111,940,404 | 0 |
| 07:09:31Z | 5,440,374,374 | **5,399,396,352** | **40,978,022** | **−227,457,434** | 0 |

`fleet_remaining` fell **4.96×** while `fleet_reserved` GREW by 276,221,952 B ⇒ **the fleet is not draining — it is filling** (other lanes' paper reservations), so no "natural window" is coming. Measured bytes stay negligible (30,687,232). ⇒ **the restart (or an explicit fleet drain) is REQUIRED for the remaining legs, not merely preferable.**

### 13.3 Report-accuracy correction (accepted from the worker; recorded so no stale envelope stands)
The prior turn's report framed one refusal envelope as belonging to the exec that produced the fingerprint — it did not. Corrected sequence: **(i)** the `legD_pass.sh` exec was ADMITTED and produced the fingerprint, the carried checks AND the demo's Parts A/B (`nlegab.out` header: `platform linux -- Python 3.14.7, pytest-9.0.2, pluggy-1.6.0`, `collected 1 item`); **(ii)** the 06:53:13Z envelope belongs to a SEPARATE later demo attempt; **(iii)** the 07:09:31Z envelope is this turn's demo attempt. The gate record therefore carries **two refusals (06:53:13Z, 07:09:31Z)** and **one admitted exec** between them — no envelope is attributed to the wrong exec.

### 13.4 Resume brief (3–4 admissions, when the pool admits)
1. **Leg C Parts C+D** — the fixed demo script is on disk (`/tmp/ens-gate-ramguard-20261213/legC/test_n_legab.py`): Part B's assertion corrected (assert the RECORD's outcome, not the later `retire()` call), Part C's counter-map printout added, Part D fixed to use an unsampled ALIVE execution. One exec, ~1 min.
2. **Leg E N-BASEREMEASURE** (the scratch's LAST use) — verify clean at `b68039b0e` → `checkout --detach 56de0a81` → overlay the rewrite set from the integration commit with a per-path blob-differ report → pytest per file → restore exactly those paths → `checkout --detach b68039b0e` → verify. **NO `reset --hard`, NO `--force`, NO `clean`**; the checkout must be its own minimal exec (a full checkout charges ~430 MB of page cache to the cgroup — `anon` does not count against the fleet budget, so it is admissible, but it must not share an exec with the pytest pass); the exec must begin by restoring `b68039b0e` if it is not there (idempotent) and end by returning to it.
3. **G2** — three conditions: every mutant restored (`git diff` empty); no PACKS.md write (porcelain 0, `git diff --name-only` never lists it); `HEAD` == `b68039b0e` **and** `HEAD^{tree}` == `683281d0`.


## 14. HOLD — the admission order (leader ruling, 2026-12-13 ~07:15Z) — **[HISTORICAL; SUPERSEDED by §25: GATE FINAL, GREEN]**

**Accepted: 4 of 6 legs PASS. HOLD confirmed. The remaining ADMISSIONS are the scarce resource** — the pool is filling, not draining (restart escalated as REQUIRED: shortfall now 227,457,434 B). Spend them in this order and no other:

| # | Admission | Content | Cost |
|---|---|---|---|
| **1** | **Leg C Parts C+D** | the counter-map printout for the fence-OFF GONE drive + the floor split **measured** fence-ON **and** fence-OFF in the SAME pass. Script fixed and ready: `/tmp/ens-gate-ramguard-20261213/legC/test_n_legab.py` (Part B's assertion corrected to the RECORD's outcome; Part C's counter printout added; Part D fixed to use an unsampled ALIVE execution) | ~1 min |
| **2** | **Leg E N-BASEREMEASURE** | its own minimal exec: verify clean at `b68039b0e` → `checkout --detach 56de0a81` → overlay the rewrite set from the integration commit (per-path blob-differ report) → pytest per file → restore exactly those paths → `checkout --detach b68039b0e` → verify. **No `reset --hard`, no `--force`, no `clean`**; idempotent restore at both ends; the checkout must not share an exec with the pytest pass (~430 MB of page cache to the cgroup — `anon` does not count against the fleet budget, so it is admissible, but keep it isolated) | 1–2 |
| **3** | **G2** | **PACK IT INTO Leg E's FINAL VERIFICATION if the state allows** — the G2 is a *verification*, not a mutation: HEAD + tree + porcelain + every mutant restored + `PACKS.md` reverted. Carried inside Leg E's ending check it costs **no** admission. If it cannot ride along, it is one more | 0 or 1 |

**After Leg E the scratch must sit at `b68039b0e` with tree `683281d0` and porcelain clean** — that is exactly what the Close Gate checks.

### 14.1 Leg E — the pre-committed procedure (no re-derivation at resume)
- **Rewrite set** = the lane's test-side paths in `git diff --name-only 56de0a817 fd6bfa120 -- tests/ test/`, with a **per-path blob-differ report**: base blob id vs integration blob id (`git rev-parse 56de0a817:<path>` / `git rev-parse fd6bfa120:<path>`), and `ABSENT-AT-BASE` where the path does not exist at the base.
- **Pre-check (a TRIP is a STOP inside the leg — never a reason to pre-stage a fourth tree):** (i) every rewrite-set path exists in the integration commit; (ii) **no `daemon/` or `scripts/` path in the set** — the overlay is test-side only (a production path in the set = trip); (iii) each path's base blob resolvable or reported ABSENT-AT-BASE.
- **Execution:** `git -C $SCRATCH checkout --detach 56de0a81` (own minimal exec) → `git -C $SCRATCH checkout b68039b0e -- <rewrite set>` (overlay) → per-file pytest over the overlaid set with the standard fence, per-file `timeout --signal=KILL --kill-after=2 45` (the registered 290/150 form for `test_bash_ram_guard.py` if it is in the set) → `git -C $SCRATCH checkout 56de0a81 -- <exactly those paths>` (restore) → `git -C $SCRATCH checkout --detach b68039b0e` → verify HEAD/tree/porcelain.
- **Forbidden throughout:** `git reset` (incl. `--hard`), `git clean`, `--force`, `git worktree add`, `git archive`, `tar -x`, `git checkout-index`, `du`, `find`, `grep -r`.
- **Idempotence:** the exec's FIRST command restores `b68039b0e` if HEAD is not already there (so a kill mid-leg cannot strand the scratch at the base), and its LAST command returns to `b68039b0e`.

### 14.2 The G2 checklist (to be carried in Leg E's final verification)
1. **Every mutant restored** — `git diff` empty (`e3b0c442…b855`), `git status --porcelain --untracked-files=all` empty.
2. **No `PACKS.md` write** — `git diff --name-only` never lists `.agents/tester/PACKS.md`; the status cells are hand-written and no pack run writes it.
3. **`HEAD` == `b68039b0ef52c4a82131bfe3aaf9196f5041f08f`** **AND `HEAD^{tree}` == `683281d074d6a366d39077e3d5219c3db0358f9c`** — a scratch left at `56de0a81` after the base re-measure would otherwise pass, and the Close Gate would close a tree that is not the tree that lands.

### 14.3 What a completed gate reports
Verdict **GREEN/RED** · the `n-legab` result · the 23-leg discriminating result · the per-leg sha pairs · the G2 verification · every pool reading observed (this gate: `free -m` at each leg's start/end, plus the three RAM-guard budget blocks at 05:20:55Z / 06:53:13Z / 07:09:31Z).


## 15. §14 ADDITIONS (leader ruling, 2026-12-13 ~07:20Z) — the rewrite set, the registry row, and the post-gate delta

### 15.1 The rewrite set is computed against the TREE UNDER TEST
Leg E's rewrite set = `git diff --name-only 56de0a81 **b68039b0e** -- tests/ test/`, and the overlay content is taken from **`b68039b0e`** — **set and content from the SAME commit**. The two revs (`fd6bfa120` vs `b68039b0e`) differ by the evidence commit, which touched no test path, so the sets happen to be identical — but a set computed against one rev and content taken from another is the same class of error as attributing a refusal envelope to the wrong exec (a read-surface mismatch). **If the two sets ever diverge, that divergence is a FINDING to report, not to smooth over.** Both sets are therefore computed and compared during Leg E, and the comparison is reported either way.

### 15.2 NO `PACKS.md` WRITE AFTER THE G2 — the row hygiene is CARRIED as an OPEN item
`PACKS.md` sits **inside** the 14-path fingerprint set ⇒ a row edit would move the certified fingerprint `8973cdf9221538b8a631de75fc19a37fddf1b4ba3778105bd60035ef4a00980a`. **What was gated is what ships.** So: **no registry row refresh after the G2** (G2 condition 2 also requires `PACKS.md` untouched). The receipt carries the row-hygiene item as an **OPEN item**, quoting the count **verified by this gate** — not the row's own phrase.

**THE VERIFIED CHECKPOINT COUNT (what the receipt must quote — measured by this gate):**
- The matrix was run **leg-by-leg**: for each of the **23 legs** the tree's `git diff | sha256sum` was recorded **before** the leg and **after** it ⇒ **23 before/after pairs = 46 observations**, every one of them reading `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` (empty diff).
- Counting **distinct consecutive tree states** (before leg 1, then after each of the 23 legs) = **24 checkpoints**; adding the post-pass restore check and the final identity pair = **26 observations, 0 divergence**.
- The trap fired (`RESTORE-TRAP fired`), the post-pass check found the tree already clean, `git diff --name-only` empty, **`PACKS.md` untouched** (`packs_md_in_diff=0`).
- **The row's phrase "sha identical at all six checkpoints" is the LANE's grouped run** (BEFORE / after A / after B / after C / after D / after FULL) and is **NOT what this gate verified** — the receipt must not repeat "six" until someone confirms it against this gate's count.

**OPEN ITEM (carried, not fixed):** `PACKS.md` row `ram_guard_mutation_matrix` — the "Last run" cell still reads `2026-11-12 @ 2f531319b` while its status cell describes the later 2026-12-12 fleet-reservation run, and it asserts the unverified "six checkpoints" phrase. **One date cell + one unverified phrase.** It can ride any later commit to the registry; it does **not** need a re-gate.

### 15.3 Any post-gate file is a NAMED POST-GATE DOCUMENTATION DELTA
The gate validates the **production** tree at **`b68039b0e`** (tree `683281d074d6a366d39077e3d5219c3db0358f9c`). Anything written afterwards — this gate report, the receipt, the registry row hygiene — is a **post-gate documentation delta** and must be **named as such with the gated commit stated beside it**: *"post-gate documentation delta on top of gated commit `b68039b0e` (tree `683281d0…`); the gated production tree itself carries no delta."* **What it may not do is carry an unnamed delta.** (This report file lives in the canonical checkout `/home/nea/ensemble-src/.agents/tester/RESULTS/` — it is **not** in the gated tree and does not touch it.)


## 16. FLEET-DEPENDENCE AUDIT (per leg, admission-free — from this gate's own records)

**Question the Emperor's restart decision turns on:** does any leg's evidence depend on a **saturated live snapshot**? **Answer: NO.** The saturation was an **admission-side** obstacle (the guard refused my execs), never an **evidence-side** dependency — every passed leg reads the tree or a constructed ledger **in-process**.

| Leg | Verdict | Because (one clause) |
|---|---|---|
| **A** tip leg (frozen 41) | **fleet-independent** | every assertion in the 41 is a POSITIVE in-process one (constructed guard/ledger state), and the two armed files contain **no** assertion on host units — `base-leg-reds.md` §12.2: *"the file contains no assertion on `systemctl` output, stopped counts or host units"* ⇒ the overlay changes no assertion's value |
| **B** 23 mutants | **fleet-independent** | each mutant's RED is a change of in-process verdict/ledger state (breach boundary, re-arm cap, counter set, retire gate, publication ordering…), and **none** discriminates by attempting an admission against the live fleet ledger; the only host coupling is M15's real ballooning tree, which the guard kills **in-process under an injected MiB-scale ceiling** (house rule) — the test's OWN tree, not the fleet's |
| **C** n-legab (+Parts C+D) | **fleet-independent** | the GONE/UNKNOWN/ALIVE shapes are injected by the demo's own reader double (the lane's own note on GROUP D: *"the new-leg tests inject their own reader ⇒ no host path is involved"*), and the assertions are ledger-level (reserved bytes, registry membership, state, `retire()` return, counter-map diff) |
| **E** N-BASEREMEASURE | **fleet-independent RESULT / execution hazard neutralised by the instrument** | the base red set is a set of node ids from in-process assertions, BUT the base tree predates the in-tree R-C overlay ⇒ its boot-sweep path reaches real systemd, and on 2025-12-12 it killed another lane's live unit (`ensemble-exec-84eae80d`, iqa-harness) ⇒ **Leg E as EXECUTED carries a collateral-kill hazard that the EXTERNAL overlay + its controls neutralise** (leader's reading CONFIRMED, with one refinement below) |
| **G2** | **fleet-independent** | git state only (HEAD, tree, porcelain, diff, `PACKS.md`) |

### 16.1 The explicit list of NEGATIVE assertions: **NONE**
No leg contains an assertion of the form *"no live unit was stopped"* / *"the sweep touched nothing"* / *"no unit vanished"* — such an assertion would be vacuous under a quiesced fleet (green either way, demonstrating nothing). **No such assertion exists in A, B, C, E or G2.**

**The only live-state QUANTITIES recorded — none of them is an assertion:**
- the armed files' per-test interception counts **0 / 7 / 8** and the belt's session count **0** — the base leg's own artifact states the count varies with other lanes' activity (7 vs 11 observed) and is *"host state, NOT a measurement constant"*;
- `free -m` readings and the RAM-guard budget blocks.
⇒ Under a quiesced fleet those counts would fall toward zero **without changing any verdict**; the direct armed-file witness (the in-tree installer SET UP for 26/26 and 27/27 tests) and the belt's N=0 are themselves fleet-independent.

### 16.2 Refinement on Leg E's hazard
The hazard is a function of the **INSTRUMENT's liveness**, not of the fleet's saturation: a quiesced fleet only **reduces** the number of *foreign* units the base tree's sweep could stop — the base tree still issues `systemctl stop ensemble-exec-probe-…` against **its own** probe unit (self-harmless; the base leg counted it inside the 7). So the quiesce makes Leg E *safer*, never *unprovable* — but the **external overlay must be proven live**, or the base's armed files must not run at all.

### 16.3 THE PRECONDITION — the instrument control block (leader's ruling) and its cost
**The external overlay's negative + positive controls must PASS before Leg E runs; if they cannot, Leg E does NOT run, the base red set stands as certified (22 ids, `486ac154270e198adfb97630d3373bdd0ad39ed63842ee3c5aa9d6e3e2311c2b`), and the gap is named in the receipt.**

| # | Control | What it proves | Mechanism | Cost |
|---|---|---|---|---|
| 1 | **Overlay identity** | the instrument is the certified one | `sha256sum /tmp/ens_boot_sweep_overlay.py` == `bb1061da4124614d696b018c242f6b964b8ef96fbd3990bcf97b7a8f0a8f4901` (and the `sed -n '422,491p'` re-derivation, already verified) | instant |
| 2 | **Overlay POSITIVE** | a target-shaped stop IS intercepted and never reaches the host | in-process: patch `linux_cgroup.run`, call it with `["systemctl","stop","ensemble-exec-<x>"]` → synthetic `CommandResult(returncode=0, stdout="", stderr="")`, original `run` NOT called | instant, no pytest |
| 3 | **Overlay NEGATIVE** | the patch is MINIMAL — non-target shapes still reach the original `run` unchanged | in-process: `systemctl list-units`, `systemctl reset-failed <unit>`, and a non-systemctl argv all pass through (the base leg's §12.1c inventory) | instant, no pytest |
| 4 | **Import-proof negative + positive** | `daemon` resolves inside the scratch (the base leg's own HARD GATE) | two tiny pytest runs: decoy scratch ⇒ exit 3 + `IMPORT-PROOF FAIL: daemon resolved to … not inside …`; real scratch ⇒ `IMPORT-PROOF OK:` header | ~10 s |

**Cost: ONE admission, ~20 s wall, no checkout and no base measurement before all four pass** (the controls ride their own exec and Leg E's exec starts only on a PASS). **Ordering:** Admission 0 = this control block → Admission 1 = Leg C Parts C+D → Admission 2 = Leg E (G2 packed into its final verification). *(Zero-admission variant, if admissions get scarcer: fold controls 1–4 into Leg E's exec with a HARD ABORT — no checkout, no base measurement — if any control fails. Same ordering guarantee inside the exec, 0 extra admissions. The leader's ruling was the separate admission; the variant is recorded for the Emperor's option.)*


## 17. SCOPE CLOSURE FOR THE LANDING TREE `f4218d81…` — no re-gate leg is owed

### 17.1 The membership question, answered from the frozen list alone
The frozen 41 = `evidence/tier1-scope.txt` lines 167–207 (41 entries, read verbatim). **NEITHER upstream path is in it:**
- **`daemon/sources/adapters/scheduler.py`** — the frozen list contains **only test files** (plus 3 zero-node helper modules); it holds **no production path at all**, so a `daemon/` path cannot be in it.
- **`tests/unit/test_scheduler_cron_slot_no_refire.py`** — the list's `tests/unit/`-top-level entries are exactly two (`tests/unit/test_ram_guard_config.py`, `tests/unit/tools/test_git_refusal_envelope.py`); there is **no `test_scheduler_*` entry**. Corroboration: the file **does not exist in the gated scratch at all** (`read_file` → *"File does not exist"*) — it is an upstream path that arrived after the gate.

⇒ **The landing tree adds NO unmeasured file to the frozen scope ⇒ NO re-gate leg is owed at `f4218d81…`.** The git owner may proceed with its landing pre-flight.

*Secondary confirmation (rule, not re-derivation):* the scope's own derivation rule (`tier1-scope.txt` lines 37–40) is *"(all tests/\*\*/\*.py referencing "ram_guard" at the rev, EXCLUDING tests/packs/) ∪ (branch-diff-modified test files present at both revs) MINUS (zero-node helper modules)"* — the upstream paths are neither ram-guard-referencing nor branch-diff-modified (intersection 0 against the lane's paths). The frozen list remains authoritative; it is not re-derived per leg.

### 17.2 Could the scheduler delta touch the RAM guard's behaviour at all? — **NO**
- The lane's blast radius is `daemon/services/ram_guard/{budget,guard,verdict}.py` + `daemon/services/ram_guard/platform/{linux_cgroup,ladder}.py` + `daemon/tools/bash.py` (+ the `daemon/api.py` config read). `daemon/sources/adapters/scheduler.py` is **outside** it, and the two upstream paths are **disjoint** from the lane's paths (intersection 0).
- The guard's machinery keys on **exec admission** (fleet budget), the **unit's cgroup** and the **env stamp**; a scheduler adapter's cron-slot anchor has **no path** into any of them.
- **The one coupling is repo-level, not behavioural** — and it is CLOSED by the tree's own literal: `tests/unit/services/test_engine_diff_audit.py`'s `EXPECTED_DAEMON_PATHS` **already sanctions the scheduler path**:
  `"daemon/sources/adapters/scheduler.py",  # central-maintenance scheduler adapter re-arm seam c191074b6 (stage-2 drift addendum 2026-11-23)`  (**line 202**)
  ⇒ the landing tree introduces **NO new offender** for the engine-arc ownership-map audit (which diffs `8894f86a..HEAD -- daemon/`, i.e. HEAD-anchored, so the landing tree's HEAD adds exactly that one already-sanctioned path).
- The residual coupling is with the **three audit-shaped scope files** whose assertions read the REPO diff or the broad API surface rather than the guard's logic: `tests/test_api.py`, `tests/unit/services/test_engine_diff_audit.py`, `tests/unit/metrics/test_metrics_family_adjudication.py`. All three were **already RED at base and at the gated tree with the SAME node ids** ⇒ their contribution to the red set cannot change by addition.

### 17.3 TRANSFERABILITY — the receipt's sentence (my judgement, my wording)
> The "frozen 41 measured, 0 unmeasured" property is a property **of the gated tree `683281d0…`**, and it **transfers to the landing tree `f4218d81…`** on three grounds: **(i) scope closure** — the landing tree's only new paths are `daemon/sources/adapters/scheduler.py` and `tests/unit/test_scheduler_cron_slot_no_refire.py`, and **neither is inside the frozen 41**, so no unmeasured file enters the scope; **(ii) content identity** — every file of the frozen 41 is byte-identical between the two trees, and the lane's 14-path fingerprint is byte-identical on both (`8973cdf9221538b8a631de75fc19a37fddf1b4ba3778105bd60035ef4a00980a`); **(iii) exercised-code identity** — the RAM-guard modules the 38 ram-guard-scoped files exercise are byte-identical, and the scheduler adapter is outside the guard's blast radius with no behavioural path into it. The transferability is **bounded by the three audit-shaped scope files** whose assertions read the repo diff / broad API surface rather than the guard's logic; for the engine-arc audit the bound is closed by the tree's own ownership-map literal (line 202 sanctions the scheduler path), and all three were already red with identical node ids at base and at the gated tree. **Residual OPEN item, carried not re-gated:** `tests/test_api.py`'s green nodes — the scheduler delta could in principle flip one — is not established by evidence; that file is a darwin-comparability member (the scope list says so), not a RAM-guard file, and it stands in the receipt as an open item.

### 17.4 Contingency only (NOT started, NOT owed): if a landing-tree measurement were ever ordered
The landing tree does not exist in the scratch and G2 condition 3 forbids a HEAD move, so it cannot be measured here. If it were ever ordered: the **git owner** materialises it (they own the merge) as a second detached scratch at `f4218d81…`, clean, `.env` copied at mode 600, **no venv** (lane venv + `PYTHONPATH` + the import-proof plugin); cost = **one materialisation** (~430 MB of page cache charged to that exec's cgroup — `anon` does not count against the fleet budget, so it is admissible) + **1 admission** (~1 min: the three audit-shaped files only, per-file protocol) + it must **not** touch the gated scratch. **Not started; not owed.**

### 17.5 Control (4): the decoy can be a decoy PATH — no materialisation, no extra admission
**A decoy PATH suffices; no tree, no materialisation, no page-cache charge.** The import-proof's property is "the resolved `daemon.__file__` lies inside `ENS_MEASURE_SCRATCH`". The negative control points `ENS_MEASURE_SCRATCH` at a path that is **not** the scratch root and does not contain the daemon package (e.g. `/tmp/ens-gate-negative-control` — it need not even exist: `realpath` of a non-existent path is harmless and `daemon.__file__` cannot start with it) ⇒ the plugin raises ⇒ pytest exits 3 with `IMPORT-PROOF FAIL: daemon resolved to … not inside …`. The `mkdir -p` used in the Leg A run was belt-and-braces, not a requirement. Controls (1)–(3) likewise need no tree: (1) is a sha of a /tmp file (recreatable from `sed -n '422,491p'` if /tmp was wiped — a /tmp write, no tree), (2) and (3) call the patched function in-process with a stub. ⇒ **The admission count does NOT change: control 4 rides the control block's own admission.**


## 18. THE CITATION, SETTLED FROM THE COMMITTED BLOB — and the scope-list parse rule

### 18.1 `EXPECTED_DAEMON_PATHS` — **both addresses are correct; they address DIFFERENT things**
The file read is `tests/unit/services/test_engine_diff_audit.py` (367 lines) **in the scratch at the gated tree `b68039b0e…`** — the scratch's porcelain is 0, so the working-tree file **is** that commit's blob (no local edit).

| what | full path | line | literal text |
|---|---|---|---|
| **the symbol's DECLARATION** (the git owner's address) | `tests/unit/services/test_engine_diff_audit.py` | **73** | `EXPECTED_DAEMON_PATHS: frozenset[str] = frozenset({` — the literal's **span is lines 73–238** (closing `})` at line 238; the schema comment at lines 62–72 states its provenance: *"74 declared paths (48 program rows + 6 P2-pilot stage-1 drift-arc addendum rows + 14 P2-pilot stage-2 sibling-lane drift addendum rows + 1 FOREIGN path re-anchored … + 5 stage-3 foreign-lane absorb rows …"*) |
| **the scheduler's SANCTIONING ENTRY** (my address) | `tests/unit/services/test_engine_diff_audit.py` | **202** | `    "daemon/sources/adapters/scheduler.py",  # central-maintenance scheduler adapter re-arm seam c191074b6 (stage-2 drift addendum 2026-11-23)` |

⇒ **Neither address is wrong.** The git owner's `:73` is the literal's *declaration*; my `:202` is the *scheduler's entry inside it* — the fact the landing-tree argument actually uses. My earlier phrasing ("`test_engine_diff_audit.py:202` for `EXPECTED_DAEMON_PATHS`") was **imprecise** and is corrected here. **The receipt must carry BOTH**: the symbol at `tests/unit/services/test_engine_diff_audit.py:73` (span 73–238) and the scheduler's sanctioning entry at **`tests/unit/services/test_engine_diff_audit.py:202`** — the latter is the citation that closes the engine-arc audit for the landing tree.

**The substance is unchanged:** the literal sanctions `daemon/sources/adapters/scheduler.py` ⇒ the landing tree's HEAD-anchored daemon diff (`git diff --name-only 8894f86a..HEAD -- daemon/`, `BASE_SHA` at line 60, diff helper at 308–320, containment assertion at 290–305) adds **no new offender** ⇒ the audit's offender set is unchanged ⇒ that node's red/green status is unchanged (it is already RED at base and at the gated tree, same node id).

### 18.2 How the frozen scope list is parsed — reproducible by a reader who has never seen the file
Committed scope list = `evidence/tier1-scope.txt`, **lines 167–207** (41 physical lines; blob `3aa223e5`, identical at both trees per the git owner's git-objects-only measurement). **Line 167 is one physical line carrying the same path twice with no separator:**
```
167: tests/helpers/ram_guard_harness.pytests/helpers/ram_guard_harness.py
```
**THE PARSE RULE (deterministic, no hard-coded quirk):**
1. Take the block `167 → EOF` (41 physical lines).
2. For each line: if the line is exactly **two concatenated copies of some non-empty prefix** (i.e. `line[:n//2] == line[n//2:]`), keep **ONE** copy — this is the de-duplication that resolves line 167; otherwise keep the line as-is.
3. Strip trailing whitespace; drop empty lines. **Each remaining line is exactly one repo-relative path.**
4. Assert: count **== 41**; all 41 **distinct**; every path exists under the scratch (`[ -f "$SCRATCH/$p" ]`).
5. Result: **41 distinct paths** (line 167 contributes `tests/helpers/ram_guard_harness.py` — one path, not two).

⇒ **"41 measured, 0 unmeasured" is reproducible**: a reader takes lines 167–207, applies rule 2, and lands on the same 41 paths. (The scope header at lines 35/56 independently states *"TOTAL: 41 files"* and *"38 node-bearing"*.)
⇒ **The file is NOT edited** — it is tester-authored committed evidence outside the 14-path set, and editing it would alter evidence the gate cites. Both the git owner and this gate leave it alone.

### 18.3 Second, independent confirmation of the scope-closure grounds (git owner, git objects only, scratch untouched)
`scheduler_in_list=0` · `daemon_paths_in_list=0` (every entry line starts `tests/`) · scope-list blob **identical (`3aa223e5`) at both trees** · ground (ii) **same=41, differs=0, missing=0** by blob id per path · the adapter really changed: `daemon/sources/adapters/scheduler.py` `19127f7b` → `c7498a83`. ✓ This corroborates §17 independently (and strengthens the transferability statement's ground (ii) from "my measurement" to "two independent measurements, one of them from git objects only").


## 19. CORRECTIONS (2026-12-13 ~07:40Z): a date, a third-party verification, and a tool defect ban

### 19.1 The date — CORRECTED (the slip was MINE, not the relay's)
The committed blob at the gated tree reads, verbatim (line 202, and lines 201 and 203 carry the same date):
```
    "daemon/sources/adapters/scheduler.py",  # central-maintenance scheduler adapter re-arm seam c191074b6 (stage-2 drift addendum 2026-11-23)
```
**This gate record had typed `2026-12-23` in TWO places (§17.2 and §18.1)** — a transcription slip of mine (the blob text was in front of me when I wrote it). Both are now corrected to **`2026-11-23`**. **The blob is the authority; the receipt quotes the blob.** A third-hand copy of a literal is not the literal — the same read-surface discipline this lane exists to enforce, applied to a date.

### 19.2 The parse rule — third-party verified, applied literally
The git owner re-implemented §18.2's rule in Python with the slice semantics exactly as written: **41** non-blank lines in the block; **exactly one** line halved by the rule (line 167 → `tests/helpers/ram_guard_harness.py`, n=68); **41/41** count and distinct; **all 41 existing** at the gated tree; the node-bearing split **38 + 3 helpers** (2 under `tests/helpers/` + `ram_guard_fixtures.py`), matching the header's `TOTAL: 41 files`; **no scheduler paths** in the result. ✓ The rule is reproducible by a reader who has never seen the file — which was the point.

### 19.3 ⛔ TOOL DEFECT — `${#var}` is EMPTY in this daemon's `bash.exec` shell (anomaly `2fc4e82c`, project critical note)
`${#var}` returns an **empty string** at **all four invocation levels** (top-level, `bash -c`, stdin, script file). Empty length ⇒ arithmetic sees 0 ⇒ **a length-guarded branch silently takes the false path with no error raised.** The git owner caught it only because an independent `awk` cross-check disagreed (`lines_halved=0`, a false `NOT_FOUND`).

**BINDING ON THIS GATE'S REMAINING LEGS (control block, Leg C Parts C+D, Leg E):**
- **NEVER `${#var}` in a length-guarded branch.**
- Use **`len()` in Python**, **`length()` in awk**, or **`wc -c`** — and **cross-check any length/emptiness decision with a second, independent mechanism** where the decision guards a path-existence or count assertion (the failure mode is exactly the one that would make a gate report a path missing that is present).
- Any worker brief for the remaining legs carries this ban verbatim.


## 20. LEG C — COMPLETE (Parts A–D in ONE run, rc=0, 10.26 s)

**The demo (final script) ran to completion: `1 passed`, rc 0, 10.26 s.** All four parts executed and printed. **NO RED FINDING.**

| Part | Result |
|---|---|
| **A — fence UNSET** | **PAPER KEPT 3/3**: GONE `268,435,456 → 67,108,864` (**re-priced** to the small floor by leg B — **NOT returned**), registry `True→True`, state `WATCHING`, `retire()` `0→0`, counter diff `{}`; UNKNOWN `268,435,456 → 268,435,456`, registry `True`, `WATCHING`, `retire()` 0, counter diff `{}` (+ `unit_state_probe_stats failures=5 warnings=1` — the read-failure signal); ALIVE `268,435,456 → 268,435,456`, registry `True`, `retire()` 0, counter diff `{}` |
| **B — fence ON (contrast)** | reserved `268,435,456 → 0` (**RETURNED**), registry `False`, state `RELEASED`, **`reservation_returned: True`**, retire fired during the tick ⇒ **the fence is the discriminator**; the demo is not vacuous |
| **C — counter demonstration (fence OFF)** | **NO retirement counter exists** in `GuardCounters` (23 keys, none a retire counter); `_retire_vanished_units()` bumps **no** GuardCounters key; Part A's counter diffs are all `{}`; the UNKNOWN case moves `unit_state_probe_failures` — a **read-failure** signal, explicitly distinguished from a retirement counter |
| **D — Leg B's floor split, fence ON **and** OFF in the SAME run** | fence **ON**: paper `67,108,864`, admission floor `268,435,456`; fence **OFF**: paper `67,108,864`, admission floor `268,435,456` ⇒ `PAPER_FLOOR = min(F=268,435,456, CAP=67,108,864)`, **fence-INDEPENDENT** (leg B always on) |

**After-state:** HEAD `b68039b0e…`, tree `683281d0…`, diff-sha `e3b0c442…b855`, porcelain 0, `PACKS.md` untouched (0 in diff), no residue. `free -m`: used 2,247 / free 2,632 / avail 9,705 · swap 651 / 7,540 — **the host pool has recovered.**

**Dispatch episode (recorded for accuracy):** this run happened on the **Admission-0 dispatch** — the worker executed the *previous* (Leg C completion) brief instead of the control block; the fingerprint was also re-executed (read-only). **The control block did NOT run.** One admission was re-spent on read-only/demo work; **no harm to the scratch** (identity unchanged, porcelain 0). The control block is re-dispatched with the task line and an explicit exclusion list.

⇒ **Leg C is COMPLETE.** The gate now needs: **Admission 0 (control block)** → **Leg E (+G2)**.


## 21. LEG E — E1 PASS / E2 REFUSED; the scratch is left dirty; a DIVERGENCE FINDING

### 21.1 E1 — checkout + overlay: **PASS**
- **Idempotent preamble:** HEAD was already `b68039b0e…`; porcelain 0; diff-sha `e3b0c442…b855`.
- **BEFORE identity:** HEAD `b68039b0e…` · tree `683281d0…` · porcelain 0 · `free -m`: used 3,291 / free 446 / avail 8,661 · swap 653/7,538.
- **Rewrite set (b680-based): 26 paths.** **Rewrite set (fd6bfa120-based): 16 paths.**
- **⇒ DIVERGENCE FINDING (as pre-committed, reported not smoothed):** the b680-based set has **10 extra paths** — all **live-view / QA** test-side files that arrived between `fd6bfa120` and `b68039b0e`, i.e. **from `origin/latest` (the merge parent `8990fffde`), NOT from this lane**:
  `tests/browser/README.md`, `tests/browser/qa_write_path_harness.mjs`, `tests/browser/serve_qa_fixture.py`, `tests/unit/routers/test_live_view_interactive_csp.py`, `tests/unit/services/_live_view_qa_page_harness.js`, `tests/unit/services/test_live_view_qa_render.py`, `tests/unit/tools/test_live_view_qa_tool.py`, `tests/unit/tools/test_view_write_interactive_fence.py`, `tests/unit/tools/test_view_write_tool.py` (+ one more browser asset). They are **not this lane's re-cuts.**
- **Pre-check:** PASS on its own terms (all 26 integration blobs resolve; all paths under `tests/` or `test/`; no TRIP; 26/26 differ from base).
- **Checkout:** HEAD = `56de0a8173c9cf3143c5c4b2dd99c9023c0f0c99`, tree = `bb39b9be49f5460a862f369a78e3edeb51466c10`, porcelain 0.
- **Overlay:** `git checkout b68039b0e -- <26 paths>` → `git diff HEAD --name-only` = the 26 paths, set-match by `diff`; porcelain lists all 26 (A/M). `free -m`: used 2,349 / free 1,093 / avail 9,603.

### 21.2 E2 — **REFUSED** (verbatim, `2026-12-13T08:41:54.980Z`)
```json
{"ok": false, "code": "ram_limit_exceeded", "surface": "bash.exec", "reason": "budget-reservation-saturated", "ceiling_source": "fleet-budget", "budget": {"fleet_limit_bytes": 6237641932, "fleet_reserved_bytes": 6174015488, "fleet_remaining_bytes": 63626444, "lane_limit_bytes": 4678231449, "lane_reserved_bytes": 536870912, "execution_ceiling_bytes": 0, "fleet_measured_bytes": 0, "fleet_unmeasured_bytes": 536870912, "admission_floor_bytes": 268435456, "budget_kind": "projection"}, "ts_iso": "2026-12-13T08:41:54.980Z", "reservation_bytes": 6174015488, "measured_bytes": 0, "message": "The execution was REFUSED before it started (reason budget-reservation-saturated). Nothing was armed (containment=none)."}
```
`fleet_remaining` 63,626,444 < `admission_floor` 268,435,456 (shortfall 204,809,012). Nothing armed. **No measurement ran.**

### 21.3 The scratch state — **NOT CLEAN** (must be restored before G2)
- HEAD `56de0a8173c9cf3143c5c4b2dd99c9023c0f0c99` (base), tree `bb39b9be49f5460a862f369a78e3edeb51466c10`, **porcelain 26 lines** (the overlay: 10+ paths are `A` = absent at base, the rest `M`).
- **Restore is the next admission's FIRST business**, before any measurement:
  1. for each of the 26 paths: `git cat-file -e 56de0a81:<p>` resolves ⇒ `git checkout 56de0a8173c9cf3143c5c4b2dd99c9023c0f0c99 -- <p>`; else (absent at base) ⇒ **`rm <p>` by explicit path** (never `rm -rf`, never `git clean`);
  2. verify porcelain 0 + `git diff` empty at HEAD = 56de0a81;
  3. `git checkout --detach b68039b0ef52c4a82131bfe3aaf9196f5041f08f`;
  4. verify HEAD/tree/porcelain/`PACKS.md`.

### 21.4 My ruling on the divergence (flagged for the leader; the measurement uses the LANE's set)
The remeasure's stated purpose is **"the base source with THE LANE'S RE-CUT TESTS"** — so the set must be **the lane's 16 test-side paths** (`git diff 56de0a81 fd6bfa120 -- tests/ test/`), content taken from `b68039b0e` **after verifying per path that the `fd6bfa120` blob == the `b68039b0e` blob** (the leader's own statement: the lane's content is byte-identical on both trees; this makes "set from one rev, content from another" moot for these 16 paths and the check is recorded).
**The 10 other-lane live-view/QA paths are EXCLUDED** from the measurement: they are not this lane's re-cuts, and overlaying them onto a base tree that predates their production code would guarantee artifact failures (other lanes' tests vs a source tree without their modules) — exactly the class of red that must not enter a gate's comparison. They are named in §21.1 so the exclusion is auditable, not silent. *If the leader rules the 26-path set must be used anyway, say so and the measurement will be run on it with the 10 paths' outcomes classified separately as out-of-lane artifacts.*


## 22. RULING ACCEPTED (leader, 2026-12-13 ~08:50Z) — 16-path set, restore recipe, and Leg E's receipt-binding status

### 22.1 The 16-path ruling — ACCEPTED, and the contamination's source acknowledged
- **The set is the LANE's own test-side delta** — `git diff --name-only 56de0a8173c9cf3143c5c4b2dd99c9023c0f0c99 fd6bfa120b761cbe99a968809a48416ac6e31404 -- tests/ test/` (**16 paths**).
- **Content from the tree under test only after per-path blob-equality verification**: for each path, `git rev-parse fd6bfa120:<p>` == `git rev-parse b68039b0e:<p>` — **checked, never assumed**.
- **The 10 excluded paths are NAMED** (§21.1) so the exclusion is auditable. **The 26-path set is NOT used.**
- **Root cause, acknowledged by the leader:** an integration tree contains every upstream lane's changes since the base, so `git diff 56de0a81 b68039b0e -- tests/ test/` returns this lane's test files **plus all of `origin/latest`'s**; overlaying other lanes' live-view/QA tests onto a base tree that predates their production code would **manufacture artifact failures**. The instruction's *intent* (no mixed surface without verification) is preserved by the accepted formulation: **set from the lane's own delta, content from the tree under test, equivalence verified per path.**

### 22.2 The restore recipe — CONFIRMED (it is the next admission's FIRST business)
1. per path of the 26 overlaid: `git cat-file -e 56de0a81:<p>` ⇒ `git checkout 56de0a8173c9cf3143c5c4b2dd99c9023c0f0c99 -- <p>`, else **`rm <p>` by explicit path** — **never `rm -rf`, never `git clean`**;
2. verify **porcelain 0** and an **empty diff** at HEAD = 56de0a81;
3. `git checkout --detach b68039b0ef52c4a82131bfe3aaf9196f5041f08f` → verify HEAD / tree (`683281d0…`) / porcelain / `PACKS.md` untouched;
4. then the **corrected 16-path** remeasure → restore → return → **G2-1/2/3**.

### 22.3 Leg E is OWED — it is BINDING ON THE RECEIPT
For the **verdict**, A–D plus C's decisive claim are the whole of it and they are all PASS. **But Leg E is binding on the receipt**, because the intended base restatement (**22 → 19**) is a claim the receipt would carry, and the plan's rule is **"measured, not arithmetic."** ⇒
- If Leg E runs: the receipt quotes the **measured** base-under-recut red set + sha256 + the PERSIST / FIXED-ABSENT / NEW lists (which either substantiates or corrects the 22 → 19 claim — the measurement is the authority, not the arithmetic).
- If the pool never admits and it cannot run: the receipt carries **"DECLARED, NOT RE-MEASURED"** beside the base restatement — **named as a gap, never silently upgraded to a measurement.**

### 22.4 The one-admission resume brief (ready; runs when the pool admits)
One exec, ~1–2 min: **(a) restore** (§22.2 steps 1–3, idempotent: if HEAD is already b68039b0e with porcelain 0, skip to (c)); **(b) verify** the restored base identity; **(c) overlay the 16 lane paths** from b68039b0e after the per-path blob-equality check (print all 16 rows); **(d) per-file pytest** over the 16 (belt loaded on every file — the base has no in-tree overlay; 45 s KILL cap; the golden classified separately as tip-only); **(e) classify** vs the certified 22 (`486ac154…`): PERSIST / FIXED-ABSENT / NEW; **(f) restore the 16** exactly (`git checkout 56de0a81 -- <p>` for existing, `rm <p>` for absent-at-base), verify clean at 56de0a81; **(g) `checkout --detach b68039b0e`**; **(h) G2-1/2/3** printed PASS/FAIL; `free -m` at both ends. `${#var}` ban applies; no `reset --hard` / `--force` / `clean` / `grep -r` / `find` / `du`.
*Addresses: base `56de0a8173c9cf3143c5c4b2dd99c9023c0f0c99` (tree `bb39b9be49f5460a862f369a78e3edeb51466c10`) · integration `b68039b0ef52c4a82131bfe3aaf9196f5041f08f` (tree `683281d074d6a366d39077e3d5219c3db0358f9c`) · lane tip `fd6bfa120b761cbe99a968809a48416ac6e31404`.*

### 22.5 Status: HOLD (at that point) — **SUPERSEDED by §25: GATE FINAL, GREEN**
Last refusal `2026-12-13T08:41:54.980Z` (`fleet_remaining` 63,626,444 vs floor 268,435,456; `fleet_limit` 6,237,641,932 grown with `fleet_reserved` 6,174,015,488). **The window has not opened.** One refusal, one report — no retry. The gate record carries the dirty state + the recipe + this brief, so a future lane can resume from the record if this one ends first.


## 23. INCIDENT (2026-12-13 ~08:55–09:10Z): worker lane failure — the RESTORE + G2 could not be executed

### 23.1 What failed
Two worker instances, **three consecutive upstream model errors of the same class**, each an `execution_error` / `openai: Upstream request failed: [validation_error] Validation failed: input/<N>/output: must be string; input/<N>/output: must be array; input/<N>/output: must match a schema in anyOf`:
1. `02d8870b` (the gate's long-lived worker) — failed on the Admission-A dispatch (`input/11`);
2. `02d8870b` — the **one permitted revive** — failed again (`input/11`);
3. `4e949a99` (the fresh, compact-context replacement) — failed (`input/8`).
**Recovery protocol exhausted** (revive once → replace once → stop). No further spawns. The failing index differing (`8` vs `11`) indicates a request-position-dependent rejection of the model's output/tool-call shape by the upstream provider, **not a repo-side defect**.

### 23.2 Consequence — the gate's closing conditions are OPEN
- **The scratch is left at the BASE with the 26-path overlay** (last VERIFIED state, from E1: HEAD `56de0a8173c9cf3143c5c4b2dd99c9023c0f0c99`, tree `bb39b9be49f5460a862f369a78e3edeb51466c10`, porcelain 26) — **and that state is now UNVERIFIED** (the failed turns may or may not have changed it; no exec could confirm).
- **G2 was NOT CLOSED at that moment** — none of its three conditions had been verified then. **SUPERSEDED: the git owner's G2 PASSED all three at 09:04:54Z (§25.3).**
- **Leg E's E2 (the 16-path remeasure) did not run** ⇒ the receipt carries **"DECLARED, NOT RE-MEASURED"** beside the base restatement (22 → 19), per §22.3.
- **The gate file was NOT FINAL at that moment.** It was an **INTERIM** record pending the restore + G2. **SUPERSEDED: the G2 closed at 09:04:54Z (restore was a NO-OP) and the file is FINAL (§25).**

### 23.3 The resume recipe (self-contained; any lane can execute it)
Worktree `/home/nea/ensemble-src-wt-ram-guard-matrix`; 26-path list recoverable from `git diff --name-only 56de0a8173c9cf3143c5c4b2dd99c9023c0f0c99 b68039b0ef52c4a82131bfe3aaf9196f5041f08f -- tests/ test/` (or `/tmp/ens-gate-ramguard-20261213/legE/rewrite_set.txt` if /tmp survives).
1. **State check first** (read-only): HEAD, `HEAD^{tree}`, `status --porcelain --untracked-files=all` (count), `git diff | sha256sum`, `git diff --cached --name-only`.
2. If HEAD == `b68039b0e` and tree == `683281d0` and porcelain 0 and diff-sha == `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` ⇒ **already restored**; go to G2.
3. If HEAD == `56de0a81`: per path — `git cat-file -e 56de0a81:<p>` ⇒ `git checkout 56de0a8173c9cf3143c5c4b2dd99c9023c0f0c99 -- <p>`; else `git rm --cached <p>` + plain `rm <p>` (explicit path, never `rm -rf`, never `git clean`). Verify clean at the base (porcelain 0, `git diff` empty, `git diff --cached` empty), then `git checkout --detach b68039b0ef52c4a82131bfe3aaf9196f5041f08f`.
4. **Any other HEAD** ⇒ stop and report; do not guess.
5. **G2:** G2-1 diff-sha `e3b0c442…b855` + porcelain empty; G2-2 `.agents/tester/PACKS.md` in neither `git status --porcelain` nor `git diff --name-only`; G2-3 HEAD == `b68039b0e` AND `HEAD^{tree}` == `683281d0` (a scratch left at `56de0a81` must NOT pass).
6. Optionally then Leg E's 16-path remeasure per §22.4 (binding on the receipt; declarable as a gap).

### 23.4 The gate's verdict-leg status at the point of the incident (all verified, none affected by the failure)
VERIFY 6/6 PASS · 0.9 PASSED · **A PASS** (frozen 41, 0 unmeasured, 20 reds `519921b3…`, lane-caused net-new 0, 3 base reds fixed, golden 13/13, armed-file control closed on a direct installer witness) · **B PASS** (23/23 discriminating; 23 before/after sha pairs all `e3b0c442…b855`) · **C PASS on all parts** (fence UNSET ⇒ paper KEPT 3/3 — GONE re-priced not returned; fence ON ⇒ returned; no retirement counter moves; floor split fence-independent, measured fence-ON and fence-OFF in one run) · **D PASS** (fingerprint byte-exact `8973cdf9…00980a` on the 14 paths) · Admission 0 PASS (four controls verified). **Only the restore + G2 (and optionally E2) remain — they are execution, not evidence.**


## 24. RULINGS + THE SUBSTANTIVE CONFIRMATION (2026-12-13 ~09:15Z)

### 24.1 The three rulings (recorded)
- **Q1 — the restore + G2 goes to the GIT OWNER** (its exec lane works; pure git surgery). The tester **independently confirms from read surfaces** and **names what it could not check** (§24.2). **Until the G2 closes, the Close Gate must not close this tree.**
- **Q2 — disposition: "VERDICT PASS (conditional on G2 closure)"** — verdict legs PASS, closing conditions open; **NOT "GREEN"** (GREEN requires the G2); Leg E **DECLARED, NOT RE-MEASURED**; row hygiene carried; `tests/test_api.py` green nodes carried; **the push stays gated.**
- **Q3 — NO retry on the worker lane.** The stop at the protocol limit was correct; anomaly `ad296a3e` (cluster `4bcd3311`) stands.

### 24.2 The tester's independent read-surface confirmation of the scratch (no exec)
| Check | Evidence |
|---|---|
| worktree gitdir | `.git` is a **file**: `gitdir: /home/nea/ensemble-src/.git/worktrees/ensemble-src-wt-ram-guard-matrix` |
| **HEAD** | `<gitdir>/HEAD` = **`b68039b0ef52c4a82131bfe3aaf9196f5041f08f`** ✓ |
| **the trajectory (reflog)** | `<gitdir>/logs/HEAD`, 3 lines: (creation) `0000… → b68039b0e`; `b68039b0e → 56de0a81` at ts `1797151070` (2026-12-13T08:37:50Z, the E1 checkout); **`56de0a81 → b68039b0e` at ts `1797151871` (2026-12-13T08:51:11Z)** — **the return checkout HAPPENED** during the failed worker turns (or by the git owner) |
| **worktree content = integration** | `daemon/services/ram_guard/guard.py`: `_retire_vanished_units` at **:2027** and the fence gate `if not self._exec_deny_unit_spawn:` at **:2041** — **the lane's code, absent at base** (design §13.6: at base `_retire_vanished_units` occurs 0 times) ⇒ the file is the integration blob at the exact recorded lines |
| **tree sha** | **bound to the commit**: `HEAD` == `b68039b0e` ⇒ `HEAD^{tree}` == `683281d074d6a366d39077e3d5219c3db0358f9c` (a commit's tree is immutable; verified at this commit during the run) |

**WHAT I COULD NOT CHECK (named):** porcelain/diff emptiness (the index state and any untracked residue), the exact index contents, and that `.agents/tester/PACKS.md` is untouched — **none of these is readable without a git exec.** ⇒ **G2-3 (HEAD/tree) is CONFIRMED by read surface; G2-1's porcelain half and G2-2 (PACKS.md) are NOT confirmed by me — the git owner's mechanical report must carry them.** The state *looks* clean (the checkout succeeded, which normally requires the conflict-free path, and the lane's files are at integration content); **"looks" is not "verified".**

### 24.3 The substantive confirmation — the ADMISSION FLOOR IS UNCHANGED; the band does NOT narrow
**CONFIRMED from the merged tree's code** (`daemon/services/ram_guard/budget.py`, read-only):

| # | literal | what it proves |
|---|---|---|
| 1 | `:131` `PAPER_FLOOR_CAP_BYTES = 67108864` (docstring `:126–130`: *"The PAPER floor's CAP — the per-execution paper an UNMEASURED execution holds. The effective paper floor is DERIVED from F (the admission floor) at the ledger's construction (`min(F, this)`)"*) | the 64 MiB is the **PAPER** floor |
| 2 | `:352` `ceiling_floor_bytes: int = 268435456` | the **ADMISSION floor** default — unchanged (design B9/§10.4: `config.py` untouched; the hardcoded literal left alone) |
| 3 | `:667–669` `floor = (self._ceiling_floor_bytes if floor_bytes is None else int(floor_bytes))` | **the gate's `floor` IS the admission floor** |
| 4 | `:725` `if ceiling_i < floor or ceiling_i <= 0:` → `_refuse(...)`; `:729` `genuinely_short = measured + floor > fleet_limit` | the refusal is charged against the **ADMISSION floor** |
| 5 | `:736–740` `unmeasured_cap = min(self._unmeasured_budget_bytes, max(0, fleet_limit - floor))` / `if provisional + floor > unmeasured_cap:` | the unmeasured cap also reads the **ADMISSION floor** |
| 6 | `:756–760` the grant's `paper = _paper_of(..., floor_bytes=self._paper_floor_bytes, ...)` | **the paper floor is used ONLY where the paper is computed** |

**⇒ THE MECHANISM (confirmed):** the admission floor stays at **268,435,456 B** and the refusal band `0 < remaining < floor` keeps its **width**. Leg B lowers the paper each **unmeasured** record holds from **268,435,456 → 67,108,864 B (Δ 201,326,592 B per record)**; for a population of n floor-charged records the pool's remaining **rises by n × 201,326,592 B**. **The fix reduces OCCUPANCY, not the band's width.** My own Part-D measurement (paper `67,108,864` / admission floor `268,435,456`, fence ON **and** OFF, one run) corroborates the code exactly.

**⇒ THE RECEIPT'S TWO CLAIMS ARE WRONG AND ARE REPLACED:**
- **"the band narrows 4×"** → **withdrawn.** The 4× applies to the **per-record PAPER**, not the band. Replacement sentence: *"Leg B reduces the per-record paper 4× (268,435,456 → 67,108,864 B; Δ 201,326,592 B per unmeasured record); for a population of n floor-charged records the pool's remaining rises by n × 201,326,592 B. The ADMISSION floor — and therefore the refusal band's width — is unchanged: the fix reduces occupancy, not the band."*
- **the `22,640,231` shortfall** → **WITHDRAWN.** It was computed against a 64 MiB floor: **22,640,231 + 44,468,633 = 67,108,864 exactly** ⇒ the paper floor, not the admission floor. The correct formula is **268,435,456 − observed_remaining** (at a remaining of 44,468,633 that would be 223,966,823, not 22,640,231).
- **Illustrative arithmetic — a PREDICTION, NOT an observation:** the 08:41:54Z block showed `fleet_unmeasured 536,870,912` = **2 × 268,435,456** (two floor-charged records at the pre-fix paper). **On a FIXED daemon** those two would hold 2 × 67,108,864 = 134,217,728 ⇒ remaining would rise by **402,653,184 B** (from 63,626,444 to 466,279,628), clearing the 268,435,456 floor. **The live daemon is v0.32.62 (UNFIXED) and still refuses at 63,626,444 B — this arithmetic predicts what the fix would do; it is NOT an observation of this daemon.**
- **STATUS OF THE FLOOR QUESTION: SETTLED** — by the six literals above: **the ADMISSION floor is 268,435,456 B; the PAPER floor is 67,108,864 B** (`min(F, PAPER_FLOOR_CAP_BYTES)`); the band's width is unchanged; the fix reduces occupancy by 201,326,592 B per unmeasured record. **This is not an open question.**


# 25. FINAL — GATE VERDICT (lane `fix/ram-guard-fleet-reservation`, release STEP 6)

**GATE FILE: FINAL.** Declared FINAL 2026-12-13 after the git owner's G2 PASSED on all three conditions at **09:04:54Z**.

- **Gated commit:** `b68039b0ef52c4a82131bfe3aaf9196f5041f08f`
- **Gated tree:** `683281d074d6a366d39077e3d5219c3db0358f9c`
- **Gate file (this file):** `/home/nea/ensemble-src/.agents/tester/RESULTS/2026-12-13-ram-guard-fleet-reservation-3leg-gate.md` — **FINAL**
- **Disposition: **GREEN** — verdict legs PASS and the G2 closed (the lane's own landed commits are unchanged; nothing further is owed by this gate).**

## 25.1 THE VERDICT (per leg)

| Leg | Verdict | Evidence |
|---|---|---|
| VERIFY scratch | **PASS 6/6** | HEAD/tree/porcelain/.env/parents/ancestry |
| Dependency parity (0.9) | **PASSED** | only the project's own version string `0.32.68→0.32.70`; with that line removed both files hash identically at both revs (`8d33979a…` / `19b0ea5b…`); the literal-empty form is NOT enforced |
| **A — tip leg (frozen 41)** | **PASS** | 41 files measured, **0 unmeasured**; base **22** reds `486ac154270e198adfb97630d3373bdd0ad39ed63842ee3c5aa9d6e3e2311c2b` → tip **20** `519921b3506b55bd713a8ddcdf9c2a46794cc9779a092c8cd1f138c3fbda75aa`; **3 base reds fixed** (all inside the blast radius: `fix_cycle_a::test_a_register_overwrite_returns_the_overwritten_grant`, `fix_cycle_a::test_the_lane_pop_returns_the_grant`, `fix_cycle_d::test_a_failed_kill_keeps_the_reservation`); **lane-caused net-new = 0** — the single net-new id (`test_bash_ram_guard.py::TestKillSwitch::test_switch_off_is_byte_identical_to_on`) is interpreter×ordering sensitive: **6/6 PASS standalone under BOTH interpreters** (3× 3.14.7 + 3× 3.13.15); supplementary golden `test_ram_guard_fleet_harness_golden.py` **13/13 GREEN** (tip-only, reported not added to the frozen list); armed-file control closed on a **DIRECT installer witness** (`_isolate_boot_sweep_host_stop` SET UP **26/26** and **27/27**; in-tree per-test markers `BOOT_SWEEP_OVERLAY: active` + `intercepted 0/7/8`; belt session N = 0) |
| **B — 23-leg mutation matrix** | **PASS** | **23/23 DISCRIMINATING** — every leg RED (rc 1) at its mutant, GREEN (rc 0) at the tip; **per-leg before/after sha pair = `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` on BOTH sides for ALL 23 legs**; **ACTUAL CHECKPOINT COUNT: 23 before/after pairs = 46 observations; 24 distinct consecutive checkpoints; 26 observations including the post-pass restore check and the final identity pair; 0 divergence** (the row's "six checkpoints" is the lane's grouped run, NOT what this gate verified); matrix TSVs 23/23 `DISCRIMINATING`/`ok=True`; the adapted matrix copy differs from the committed script by the `WT`/`PY` lines ONLY |
| **C — n-legab stop condition (all parts)** | **PASS** | **fence UNSET ⇒ PAPER KEPT 3/3**: GONE `268,435,456 → 67,108,864` (**re-priced** to the small floor by leg B — **NOT returned**; registry `True→True`; `WATCHING`; `retire()` 0→0; counter diff `{}`), UNKNOWN `268,435,456 → 268,435,456` (registry `True`; `retire()` 0; counter diff `{}`; probe `failures=5 warnings=1` — the read-failure signal), ALIVE `268,435,456 → 268,435,456` (`retire()` 0; `{}`). **fence ON ⇒ PAPER RETURNED**: `268,435,456 → 0`, registry `False`, `RELEASED`, **`reservation_returned: True`** ⇒ the fence is the discriminator; the demo is not vacuous. **No RED finding.** Group D pins 4/4 PASS. |
| **D — fingerprint** | **PASS byte-exact** | `git diff 56de0a817 fd6bfa120 -- <14 paths> | sha256sum` = `8973cdf9221538b8a631de75fc19a37fddf1b4ba3778105bd60035ef4a00980a` — the target; the 14-path set is the one reproducing it (full diff = 29 paths = `7b014938…`; 16-path variant = `08156270…`) |
| **Admission 0 — instrument control block** | **PASS** | ① overlay sha `bb1061da4124614d696b018c242f6b964b8ef96fbd3990bcf97b7a8f0a8f4901`; ② POSITIVE: target-shaped `systemctl stop ensemble-exec-*` intercepted → synthetic `CommandResult(rc 0, "", "")`, original **NOT** called (sentinel calls 0); ③ NEGATIVE: `systemctl list-units`, `systemctl reset-failed <unit>`, `echo hello` all pass through unchanged (sentinel called, rc 42 / "ORIGINAL") ⇒ the patch is minimal; ④ import-proof: decoy path ⇒ **rc 3** + `IMPORT-PROOF FAIL: daemon resolved to … not inside …`; real scratch ⇒ `IMPORT-PROOF OK` (3.14.7), rc 5 |
| **G2** | **PASS — all three** (git owner, 09:04:54Z) | see §25.3 |

## 25.2 THE LEG A GATES — VERBATIM (merged tree) + COUNTER DEMONSTRATION + ENUMERATION
- **Master switch (config seam)** `daemon/api.py:5717–5719`: `"exec_deny_unit_spawn": bool(getattr(config.ram_guard, "exec_deny_unit_spawn", False)),` — and the probe site `:5824–5826`: `deny_unit_spawn=bool(getattr(config.ram_guard, "exec_deny_unit_spawn", False)),`.
- **Deny fence** `daemon/services/ram_guard/guard.py:2041` (in `_retire_vanished_units()`, `:2027`): `if not self._exec_deny_unit_spawn:` → `return 0`.
- **Escape-exclusion** `_escape_excluded()` `guard.py:1959–1972`: `return bool(self._exec_deny_unit_spawn)`; and `_unit_state()` `guard.py:2022`: `if not self._escape_excluded():` → `# R6: the escape cannot be excluded ⇒ KEEP the reservation` → `return self.UNIT_STATE_UNKNOWN`.
- **THE ENUMERATION — every gate on the Leg A path:** master switch (`api.py:5717–5719` / `:5824–5826`) → deny fence (`guard.py:2041`) → escape-exclusion (`guard.py:2022` / `:1959–1972`).
- **NON-DISAGREEMENT PROOF:** `self._exec_deny_unit_spawn` is **assigned exactly once** at `guard.py:401`; read at `:569` (passed to the enforcer), `:587–589` (property getter), `:1972` (`_escape_excluded`), `:2041` (retire pre-gate); **no runtime re-read from config anywhere** ⇒ the two fence-reading sites cannot disagree; arming requires a daemon restart (boot-frozen).
- **COUNTER-BASED DEMONSTRATION:** **no retirement counter exists** in the tree — `GuardCounters.COUNTER_KEYS` has 23 keys, none a retire counter; `_retire_vanished_units()` and `_retire_record()` bump **no** GuardCounters key. With the fence OFF, every drive's **counter-map diff is `{}`** (GONE / UNKNOWN / ALIVE); the UNKNOWN case moves `unit_state_probe_failures` — a **read-failure** signal, explicitly distinguished from a retirement counter. Observable proxies: ledger reserved bytes, registry membership, `retire()` return value, full counter-map diff.

## 25.3 G2 — THE THREE CONDITIONS (git owner's measurement, 09:04:54Z)
| condition | evidence | verdict |
|---|---|---|
| **(1) every mutant restored** | `status --porcelain` = **0**; worktree diff = **0**; the 26 dirty paths (incl. the 10 `A`) are gone | **PASS** |
| **(2) any `PACKS.md` write reverted** | worktree blob **`e0ee8fae…`** == the blob at `b68039b0e`; diff vs gated = **0 lines** | **PASS** |
| **(3) HEAD == gated commit, tree unchanged** | HEAD `b68039b0ef52c4a82131bfe3aaf9196f5041f08f`; tree `683281d074d6a366d39077e3d5219c3db0358f9c` | **PASS** |
Plus: **index (staged diff) = 0** · reflog confirms both checkouts (`08:37:50Z b68039b0e→56de0a81`, `08:51:11Z 56de0a81→b68039b0e`) · the lane's code present at HEAD · `free -m` available **9052 MB**. **The restore was a NO-OP — the git owner executed no restore commands because there was nothing to restore; it touched nothing.**
**The tester's independent read-surface confirmation (§24.2) was right:** HEAD read from the worktree's gitdir = `b68039b0e`; reflog return checkout at `08:51:11Z`; `guard.py` carries `_retire_vanished_units` `:2027` + the fence gate `:2041` (integration content); tree bound to the commit = `683281d0`. **The three things the tester could not check (porcelain/index, `PACKS.md`, untracked residue) all PASS in the git owner's report.**

## 25.4 THE FLOOR QUESTION — SETTLED
Six literals in `daemon/services/ram_guard/budget.py`: `:131` `PAPER_FLOOR_CAP_BYTES = 67108864` (+ `:126–130` derived from F at construction) · `:352` `ceiling_floor_bytes: int = 268435456` · `:667–669` `floor = self._ceiling_floor_bytes …` · `:725` `if ceiling_i < floor or ceiling_i <= 0:` / `:729` `genuinely_short = measured + floor > fleet_limit` · `:736–740` `unmeasured_cap = min(U, max(0, fleet_limit - floor))` / `if provisional + floor > unmeasured_cap` · `:756–760` the grant's paper uses `floor_bytes=self._paper_floor_bytes`.
⇒ **ADMISSION floor = 268,435,456 B (unchanged); PAPER floor = 67,108,864 B.** The refusal band's width is **unchanged**; Leg B reduces **occupancy** by **201,326,592 B per unmeasured record**. Receipt claims `"the band narrows 4×"` and the `22,640,231` shortfall are **WITHDRAWN** (the latter = `67,108,864 − 44,468,633`, i.e. computed against the paper floor; the correct formula is `268,435,456 − observed_remaining`). The 2-floor arithmetic (`466,279,628 B` would clear) is a **PREDICTION for a FIXED daemon** — the live daemon is **v0.32.62 (UNFIXED)** and still refuses at `63,626,444 B`.

## 25.5 EVERY POOL READING OBSERVED
| source | fleet_limit | fleet_reserved | fleet_remaining | floor | kind |
|---|---|---|---|---|---|
| refusal 05:20:55Z | 5,326,710,374 | 5,123,174,400 | 203,535,974 | 268,435,456 | projection |
| refusal 06:53:13Z | 5,279,669,452 | 5,123,174,400 | 156,495,052 | 268,435,456 | projection |
| refusal 07:09:31Z | 5,440,374,374 | 5,399,396,352 | 40,978,022 | 268,435,456 | projection |
| refusal 08:41:54.980Z (E2) | 6,237,641,932 | 6,174,015,488 | 63,626,444 | 268,435,456 | projection |

`free -m` pairs (used / free / avail, MiB): VERIFY 3596/899/8356 → 3571/508/8381 · A pass 3306/1211/8646 → 3340/693/8612 · A completion 4252/530/7700 → 4270/762/7682 · B 3797/828/8047 · C demo 2247/2632/9705 · Admission 0 3097/933/8855 → 2167/1617/9785 · E1 3291/446/8661 → 2349/1093/9603 · G2 9052 avail.

## 25.6 DECLARED GAPS AND OPEN ITEMS (carried, not hidden)
1. **Leg E — DECLARED, NOT RE-MEASURED.** E1 ran (checkout + 26-path overlay; the **divergence finding**: the integration range adds 10 other-lane live-view/QA paths — the remeasure set is the LANE's 16, content from the tree under test after per-path blob equality). **E2 (the 16-path remeasure) never ran** (refusal 08:41:54Z; then the worker lane failed). ⇒ the receipt carries **"DECLARED, NOT RE-MEASURED"** beside the base restatement (22 → 19) — **a named gap, never upgraded to a measurement.**
2. **Registry row hygiene — OPEN, not fixed:** `PACKS.md` row `ram_guard_mutation_matrix` (row 6017) — the "Last run" cell still reads `2026-11-12 @ 2f531319b` while its status describes the 2026-12-12 run, and it asserts the unverified "six checkpoints" phrase. **No row refresh after the G2** (a row edit would move the certified fingerprint `8973cdf9…`). Rides any later registry commit; no re-gate.
3. **`tests/test_api.py` green nodes — OPEN, not re-gated:** the landing tree's scheduler delta could in principle flip one; not established by evidence; that file is a darwin-comparability member, not a RAM-guard file.
4. **Landing tree `f4218d81…`:** **no re-gate leg is owed** — neither upstream path is in the frozen 41; transferability holds on scope closure + content identity (same=41 / differs=0 / missing=0 by blob id; scope-list blob `3aa223e5` identical at both trees) + exercised-code identity; the engine-arc audit is closed by `EXPECTED_DAEMON_PATHS` (`test_engine_diff_audit.py:73`, span 73–238; the scheduler entry at **`:202`**, date **`2026-11-23`** per the blob).
5. **Scope parse rule (for reproducibility):** lines 167–207; for each line, if it is exactly two concatenated copies of a non-empty prefix, keep ONE copy (resolves line 167's doubled path); strip/drop empties; assert 41 distinct, all existing. The file was **not edited**.
6. **Post-gate documentation delta:** this gate file (and the receipt) are a **NAMED POST-GATE DOCUMENTATION DELTA on top of gated commit `b68039b0e` (tree `683281d0…`)**; the gated production tree itself carries no delta.

## 25.7 FINAL STATEMENT
**This gate result file is FINAL:** `/home/nea/ensemble-src/.agents/tester/RESULTS/2026-12-13-ram-guard-fleet-reservation-3leg-gate.md`
**Verdict legs PASS · G2 PASS (all three) · GATE: GREEN.** The landing proceeds on the front door's word. The git owner may copy this file and record its sha256.


## 26. SPECIFICATION — THE SCOPED SANITY GATE for the landing (defined from this record; NOT a re-gate)

**Context:** the landing merges the THEN-CURRENT `origin/latest` (now `d9f740f1d` = the interactive-Q&A fence fix: 8 files — `live_view_interactive_service.py`, `view_write.py`, 3 test files, 3 docs) into this lane's tree. The receipt must name **the exact base sha merged**.

### 26.1 THE ANSWER TO THE CENTRAL QUESTION: yes, it can honestly be narrower — to ONE test file
**The 40 of the frozen 41 are excluded by the FINAL file's own transferability grounds** (gate record §25.6 item 4 / §17.3): *"this lane's content transfers by **scope closure + content identity + exercised-code identity**, and that the bound is the **audit-shaped scope files** whose assertions read the repo diff."* The fence fix's 8 paths are live-views and docs — **outside the guard's blast radius** (`daemon/services/ram_guard/**` + `daemon/tools/bash.py`), and intersection 0 against the lane's paths. Re-running the 38 ram-guard-scoped files would re-execute **unchanged code against unchanged assertions** = theatre.

**The bound, applied:** of the three audit-shaped scope files, **two cannot change a verdict** — `test_engine_diff_audit.py` (2 nodes: a single containment assertion + a self-proof) and `test_metrics_family_adjudication.py` (its diff-confinement node) are **already RED with the SAME node ids at base and at the gated tree**; a composition break can only grow their failure MESSAGE, not add a node id. **The one file where a red-set change is possible is `tests/test_api.py`** (47 nodes, **11 red + 36 green** at both base and the gated tree): its 36 green nodes are the only frozen-scope members whose outcome could flip if the fence fix changes a surface it reads.

| tier | files | why | nodes / cost |
|---|---|---|---|
| **T1 — REQUIRED, discriminating** | `tests/test_api.py` | the only frozen-scope file with **green** nodes whose assertions can read a surface the fence fix touches; a composition-induced red here would be a **new node id** | 47 nodes, ~13 s |
| **T2 — RECOMMENDED, same admission, direct composition check (fence side)** | the **3 test files** of the fence fix — enumerated as `git diff --name-only fc11e0aec… d9f740f1d… -- tests/` (never retyped) | the fence fix's own pins, never yet run against this lane's code; catches a merge-level break in the fence lane's behaviour | ~3 files, ~20–60 s |
| **T3 — OPTIONAL, documentary only** | `test_engine_diff_audit.py` + `test_metrics_family_adjudication.py` | re-confirm their already-red node ids persist (a composition break cannot add a node id here; the value is the message-level evidence) | 50 nodes, ~5 s |
| **NOT included** | the other 40 frozen files | exercised-code identity (the FINAL file's ground iii) — running them would be a **re-gate in disguise** | — |

### 26.2 THE MECHANICAL COMPOSITION PROOFS (T0 — zero marginal tester admissions)
These are read-only `git` readings. **The GIT OWNER produces them (its exec lane works) and the TESTER ADJUDICATES from the record** — exactly the G2 cross-check pattern (§25.3), so they cost **0 tester admissions**:
1. **The landed commit + tree** (the landing worktree's identity) and **the exact base sha merged** (the then-current `origin/latest`) — both named in the receipt.
2. **Intersection 0, computed against ENUMERATED sets, never assumed:** lane set = `git diff --name-only 56de0a8173c9cf3143c5c4b2dd99c9023c0f0c99 fd6bfa120b761cbe99a968809a48416ac6e31404` (**report the count — 29 or 30; do not hard-code it**); fence set = `git diff --name-only fc11e0aec… d9f740f1d…` (8 paths, enumerated); **upstream delta** = `git diff --name-only 8990fffde… <landing>` — print all three sets and their pairwise intersections (all must be empty for production/test paths).
3. **The 14-path fingerprint, re-verified per path:** for each of the 14, `git rev-parse <landing>:<p>` == `git rev-parse b68039b0e:<p>` (blob equality — catches any upstream edit to `PACKS.md` or any of the 14); then recompute `git diff 56de0a817 fd6bfa120 -- <14 paths> | sha256sum` and require `8973cdf9221538b8a631de75fc19a37fddf1b4ba3778105bd60035ef4a00980a`.
4. **The audit-literal pre-check (a REPORT, not a failure):** for each of the fence fix's production paths, is it present in `EXPECTED_DAEMON_PATHS` (`test_engine_diff_audit.py:73`, span 73–238)? Print yes/no. **An absent path is EXPECTED to enlarge the already-red audit's message and MUST NOT be counted as a new red id** — the audit is one assertion and its node id is already red.
5. The landing worktree's porcelain (read-only): report it; the landing belongs to the git owner, so a non-clean landing tree is a **stop** for the gate, not a restore.

### 26.3 ADMISSIONS
- **T0: 0 tester admissions** (git owner reports; tester adjudicates).
- **T1 (+T2 if taken): 1 admission**, one exec, ~30–60 s: identity → the pytest runs (T1 `test_api.py` under the standard fence, `timeout --signal=KILL --kill-after=2 45`, plus T2's files if taken) → red-set extraction (`^FAILED` only) → after-state. **No checkout, no materialisation, no base tree, no external overlay** (the landing tree carries the in-tree R-C overlay; `test_api.py` does not arm the sweep).
- **Total: 1 admission** for the full definition; **0** if the front door rules T0 alone sufficient.

### 26.4 WHAT IT DOES **NOT** ESTABLISH — say it in the definition so nobody later cites it as a re-gate
- **It is a SANITY GATE, NOT A RE-GATE.** It does **not** re-establish *"frozen 41 measured, 0 unmeasured, 20 reds"* at the landing tree; it does **not** re-run the frozen 41; it does **not** re-run Leg B (the 23-leg mutation matrix), Leg C (the n-legab demo) or Leg A's tip measurement.
- It does **not** establish the fence fix's own correctness beyond its 3 test files (its lane/release owns that).
- It does **not** establish the base restatement — **Leg E remains DECLARED, NOT RE-MEASURED**.
- It does **not** extend the certified fingerprint beyond the 14 paths (the merge may add upstream paths; the fingerprint is over the 14, and the test-side content is re-verified per path).
- It does **not** rule out a composition break **outside the frozen scope** (unrelated modules, the fence fix's internals) — the red-set claim stays scoped to the frozen 41 + the fence fix's 3 test files.
- **If the front door wants "a scoped sanity gate" to mean a re-run of the frozen 41, that is a RE-GATE and must be called one** — the tester will not label it a sanity gate.

### 26.5 HONEST MINIMUM / RECOMMENDATION
- **The fingerprint + intersection 0 (+ the per-path blob equality) IS the sanity gate for 40 of the 41** — any test run on them would be theatre.
- **The single residual that a run can close is `tests/test_api.py`** — 1 admission, ~13 s.
- **Recommendation: T0 + T1** (and T2 if the window is open — it is cheap and closes the fence side). **T3 optional.** **Do not turn it into a re-gate.**
- The gate file for this sanity check is a **NEW, dated RESULTS file**, declaring itself a **sanity gate on <landed commit> (base merged: <exact sha>)** — a **named post-gate documentation delta** relative to the gated `b68039b0e`; it must NOT be appended to the FINAL file (whose verdict is bound to `b68039b0e`).
