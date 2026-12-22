# Fresh-Tester FINAL VERIFICATION — RAG Health Probe Engine Migration (M′)

**Date**: 2026-12-22
**Tester**: fresh tester instance (no prior involvement in the lane) — the F-01 fresh-tester gate, **sixth** strike. Previous gates: `ae9ce51e6` PASS · `d7a5b21c8` PASS + **F12 FAIL** · `346f64cb9` PASS · `be477f70c` PASS (filed **F15** + **F14**) · `797847ea9` PASS (both cures reproduced live).
**Worktree (v2)**: `/home/nea/ensemble-src-wt-rag-health-probe-engine-migration-v2` · branch `feature/rag-health-probe-engine-migration-v2`
**VERIFIED LANDING SHA**: **`0268723849ae7fad5698a6035a79dbd0d75f3852` (M′ = merge of `9a84e971c` (M+5) + `0e941e678` (current origin/latest), clean `ort`, 0 conflicts)**

**Why this is not a re-run:** `origin/latest` moved 20 commits past `ae57716f9`; the giter proved the moved range inert read-only and merged it in. The upstream side touched **`daemon/__init__.py`** (a root import), **`pyproject.toml` + `uv.lock`** (the v0.32.134 dependency vehicle), `tests/test_api.py`, `daemon/satellites/*`, `daemon/services/disk_watchdog/owner_tap.py`, `daemon/tools/upgrade_tools.py`, `scripts/upgrade/lib.sh`, `scripts/systemd/ensemble-views` — so a gate + LEG 8 alone would never exercise the pytest or the harness against the new dependency set ⇒ **the FULL battery was required**, with the environment synced FIRST.

---

## VERDICT

**PASS at `0268723849ae7fad5698a6035a79dbd0d75f3852`.** Full battery executed under the **synced** environment; the lane's code surface is **byte-identical** to what was certified at `797847ea9` (proven, not assumed); **no implementation defect in the lane's core logic**; **LEG 9 remains OPERATOR-GATED / NOT DISCHARGED by design (0 invocations)**.

| Leg | Status | Evidence |
|---|---|---|
| **STEP 0** — environment sync | ✅ **PASS** | `uv sync` at M′ **RC 0** (`Resolved 124 packages`, `Installed 117`, token **`ensemble==0.32.134`**); `uv sync --frozen --check` → *"Would make no changes"*; `pyproject.toml` **0.32.131 → 0.32.134**; **every run used the synced `<WT>/.venv/bin/python` = CPython 3.14.7** (the canonical venv is 3.13.15 and does NOT carry the landed dependency set) |
| (a) gate `--check` | ✅ **PASS** | exit 0 · **10 rules GREEN** · **A=16, B=15** · fixture sha256 `d6ddb35615608949b4eb639f4a209b157cd1d7a31210291c586a191e42aacc1e` ✓ · digest pin at `test_maintenance_fast_tick.py:628` ✓ |
| (b) LEG 8 — the 8 assertions | ✅ **PASS 8/8** | rc 0 · `skipped=true` · `owner_lease` · `check=none` · **`LEG8_REQUESTS=0`** · **`LEG8_STATE_WRITTEN=False`** · no lock taken · no capture · argv from the unit's `ExecStart` read **BY PATH** (`:79`), interpreter/script re-pointed at this tree, `--env-file` re-pointed at the fenced env |
| (c) harness FULL LEG 1–9, ONE invocation | ✅ **EXIT CODE 0** | 39/39 · 4/4 · 8/8 · 9/9 · 6/6 · 4/4 · 27/27 · **8/8** · 9 OPERATOR_GATED (**0 invocations**) · summary `pass=8 fail=0 not_proven=0 safety=PASS proof_complete=False` · safety audit 8/8 · LEG 9 WARNING on stdout **and** stderr |
| (d) 5-file pytest | ✅ **PASS** | **137 passed / 0 skipped / 0 failed** under the synced 3.14.7 venv (per-file 16/31/26/52/12); **identical 137** under the canonical 3.13.15 ⇒ the landed dependency set changed nothing; sole warning on every leg (absent under 3.13): `UserWarning: Core Pydantic V1 functionality isn't compatible with Python 3.14 or greater` |
| (e) **THE PACK** (last, mutating; detached) | ✅ **PASS** | `RESULT: PASS`, rc 0, **10:13.25** (inside the 900 s guard) · `all 17 legs turned RED when planted and GREEN when restored` · `LEG8_STATUS=pass` + `LEG8_REQUESTS=0` + `LEG8_STATE_WRITTEN=False` · baseline **137 passed** + slicing proof (5 files) · gate **10 rules GREEN, A=16/B=15**, fixture `d6ddb356…` · I1E `i1_a_rows` RED→GREEN · **F11: my independent before/after `--ignored` diff EMPTY** (plus a bounded mtime sweep = 0 paths touched) · tree clean, HEAD unchanged |
| **F12 both directions** | ✅ **PASS** | shared-parent lock ⇒ **PASS 8/8**; lock inside `leg8/` ⇒ **FAIL 7/8** on EXACTLY *"the cycle ended at the LEASE (no lock file was taken)"* — **the assertion is NOT weakened** |
| **The anchors** | ✅ **PASS** | the three pack anchors byte-match WITH structure: `owner_lease` (`:370` `if age < OWNER_LEASE_SECONDS:` → `:371 return True, "owner_lease"`) · `busy` (`:422 except OSError:` → `:423 acquired = False  # busy — the peer holds the lock`) · `lease_unreadable` (`:354 except (TypeError, ValueError):` → `:355 return False, "lease_unreadable"`); `pending_awaits_clear` defined `:161`, consulted `:210`; the reason vocabulary `:84-97` intact |
| **The probe unit** | ✅ **ONE source of truth — not a defect** | only `tests/manual/rag-health-probe/ensemble-rag-health-probe.service` (5098 B, sha `e47a3026…`) + the `.timer` exist; **no** copy under `scripts/maintenance/`; the move is commit `6afef7827` *"move the unit pair + proof harness OUT of scripts/maintenance/"*, an **ancestor of both base and tip**; the upstream range added nothing (`--diff-filter=A` EMPTY); the harness reads by path (`UNIT_REL_PATH` `:1934`) and the **runbook install copies from the same path** (`:64-67`) ⇒ harness and operator install the SAME file |

---

## STEP 1 — the byte-identity proof (the hinge for the carry-over)

`git diff 797847ea9..0268723849 --stat` over the lane's own surface — the pack, `daemon/rag/health_probe_ownership.py`, `daemon/rag/health_probe.py`, `daemon/services/rag_health_job.py`, `daemon/services/rag_health_delivery.py`, `daemon/services/maintenance.py`, `daemon/manager.py`, `daemon/services/event_registry/catalog.py`, `scripts/maintenance/rag_health_probe.py`, the unit pair, the harness, the enumerator, the fixture, and all the pytest files → **EMPTY**. The **only** lane-surface delta is the **design doc** (3 lines: 2 insertions, 1 deletion — M+4 `a390a4a97`, *"F17 — the PATTERN-test pointer made true (reconstruction, not a committed harness) + the dash group-kill trap"*), i.e. **prose only**.

Total delta **24 files, +2143/−67** = upstream's 23 files (+2141/−66) **plus** that one doc file.

### Carry-over — stated, tied to the proof
The **F15 live reproduction** (process-group SIGTERM mid-mutation ⇒ exit **130**, loud `HARNESS-INTERRUPT`, `RESULT: INTERRUPTED`, 0 × `RESULT: PASS`, no false leg verdict, tree **not** left mutated; strictness **6/6** with `rc 1` excluded from the interrupt family) and the **F14 live reproduction** (monotonic in-process limiter; the cross-process stamp **inside** the file with atomic `os.replace`; a **backwards** clock step warns **more**; `0` ⇒ no limit/always warn; malformed ⇒ **300.0**, never 0; `lock_degraded` rides every degraded receipt; every clear still `acquired is True`; N2 green) were performed at M+3 **against the pack and the ownership module** — both proven **byte-identical at M′** by the diff above. **They therefore carry over on that proof, not on assumption.** *Residual stated for honesty:* the M+3 live exercises ran under the then-current venv; M′ runs the synced **3.14.7** interpreter — but the interrupt path is bash-level (traps, signals, `restore_all`) and the limiter is pure-Python + filesystem semantics, so neither depends on the interpreter; and the M′ pack run (the authoritative PASS) itself ran on the synced venv.

---

## FINDINGS — disposition across six gates

| # | Finding | Disposition at M′ |
|---|---|---|
| F1 | Empty `--state-file` silently fell back to `default_state_path()` | ✅ CLOSED (parse-time rejection) |
| F2 | "≤60 s takeover" prose unreachable | ✅ CLOSED — four contract sites say ≈180–240 s "(lease checked before the pid test)" |
| F3 | Lease knobs named as env vars but hard-coded | 🟡 OPEN (low) — design-doc naming gap |
| F4 | Sidecar filename documented nowhere | 🟡 OPEN (low) |
| F5 | Dead-pid + fresh-ts untested | ✅ CLOSED |
| F6 | Missing ≡ corrupt receipt reason | 🟡 OPEN by design |
| F7 | Pack baseline covered 3 of 5 lane test files | ✅ CLOSED — 5 files + slicing proof |
| F8 | Runner `--env-file` live-path default | 🟡 OPEN (low, pre-existing) |
| F9 | Pack unregistered in PACKS.md | ✅ CLOSED (registry row carries `PASS\|FAIL\|TIMEOUT\|INTERRUPTED`, exits 0/1/124/130) |
| F10 | 7th metric-file red attribution | ✅ CLOSED — pre-existing; base red is 7/48 |
| F11 | Pack left gitignored in-tree pytest residue | ✅ **RE-EARNED at M′** — the pack's own residue leg passes and the independent before/after `--ignored` diff is EMPTY (a bounded mtime sweep found 0 paths touched) |
| F12 | LEG 8's lock-file assertion order-dependent ⇒ the harness's full pass exited 1 | ✅ **RE-EARNED in both directions** at M′ — not weakened |
| F13 | The design of record omitted the LEG 8 isolation / exit ruling / N1 refusal | ✅ CLOSED — §5.4.1 "THE RIG'S RULINGS" + `V2-4` |
| F14 | NP1's rate limit used wall-clock; `=0` meant silent | ✅ **CLOSED — reproduced LIVE** (carried over on the STEP 1 byte-identity proof) |
| F15 | The pack converted an external signal into a FALSE PIN FAILURE | ✅ **CLOSED — reproduced LIVE** (carried over on the STEP 1 byte-identity proof) |
| F16 | Under dash `/bin/sh`, `kill -TERM -- -<PGID>` silently delivers NO signal | 🟠 OPEN (house-level tooling) — use the `--`-less form or a bash shell; filed as POK `f15-live-group-kill-dash-syntax` |
| F17 | The "PATTERN test" is not committed | ✅ **CLOSED at M+4** — the design doc now states *"reconstruction, not a committed harness"* (honest wording; the rebuilt pattern passes 15/15) |
| **F18** | **NEW (informational, environment): the landed dependency vehicle requires CPython 3.14.7** — `uv sync` at M′ resolves 3.14.7, which emits `UserWarning: Core Pydantic V1 functionality isn't compatible with Python 3.14 or greater` on **every** pytest leg (absent under the canonical 3.13.15). No assertion is affected (137/137 under both interpreters), but the warning is now part of the lane's normal output and would pollute any stderr-matching assertion added later | 🟡 OPEN (informational — worth a note in the lane's docs so a future stderr-matching test is not surprised) |
| NP1 / NP2 | `lock_degraded` + cross-process rate limit; a redundant nested gate removed | ✅ verified (carried over on byte-identity) |
| Reviewer B2 | The enumerator was blind to `check_interval_seconds` | ✅ CLOSED — re-earned (I1E RED naming `malloc_trim`, `none`→`60`) |
| Tidier #1–#3 | M6b RED reason; pack 3-of-5; never-skipping `skipif` gates | ✅ ALL CLOSED |
| Reviewer's "fail-open state_lock" | the degraded lock did not refuse the clear | ✅ CLOSED (N1 + N2) |

**No implementation defect was found in the lane's core logic at this tip.**

---

## GAPS — what I could NOT verify, and why

1. **LEG 9 — the real send (TEST room + the operator's ari-seat DM): OPERATOR-GATED, NEVER EXECUTED.** 0 invocations, `operator_gated=True`; executing the deployed path would post to the PRODUCTION room and write the PRODUCTION `notify_audit` ledger. `proof_complete` is permanently false ⇒ the gate cannot close on LEG 1–8 alone. Needs §9.5 step 2 (advance the checkout / repoint `ExecStart`), a TEST room, and the dev DB.
2. **The live deployed unit's own execution** — never touched (fence). LEG 8 proves the *shape* of the deployed invocation against a synthetic heartbeat and a local counting host; the systemd-side `${VAR}` expansion stays unproven, and the unit's ExecStart still names the live checkout.
3. **Leg A's daemon halves** (live heartbeat, takeover after a real daemon stop, `notify_audit` budget, the metrics door, the 5-metric family) — need a live daemon or the operator.
4. **ensure.md Core `concurrency_atomic_unit_test` + the `dev.sh` grep** — outside the commission's scope; the lane touches the job lifecycle ⇒ **recommended pre-promote follow-up**.
5. **F14 under a real NTP clock jump** — exercised with a simulated backwards step and a synthetic future `ts`, not against a live clock discontinuity (carried over on byte-identity).
6. **A live daemon-side `claim_lock_degraded_warning` cycle** — the module was exercised in fresh processes against scratch state paths; the daemon-leg call sites are verified by source location + the N2 pin.
7. **The PID-alone SIGTERM residual** (design §6.1 RESIDUAL 1) — measured at an earlier gate (process-group 0.06 s prompt vs PID-alone 4.60 s late, child NOT killed) and documented; the process-group shape is what the real teardown does and it is proven.
8. **The M3(c) `endswith` half** — shadowed by the length assert at `:218`; never observed as an independent RED.
9. **The base-leg re-measurement of the 7 metrics reds** — not re-run against base; attribution rests on the empty diff + the footprint argument.
10. **The pack's runtime grew to 10:13.25 at M′** (6:22.54 at M+3) on the synced 3.14.7 interpreter — still inside the registered `timeout 900`, but the margin is now ~35 % rather than ~55 %.
11. **Process note:** the tester's own plain pytest legs (run without a scratch-root pin, unlike the pack) created 4 gitignored `.pytest-scratch/session-*` dirs in the worktree; the worker removed exactly those and re-baselined before the pack, so F11's comparison stayed clean. The lesson for future gates: pin `ENSEMBLE_PYTEST_SCRATCH_ROOT` for **plain** pytest legs too, not only for the pack.
12. **The giter's stash-by-sha preservation** of this artefact happens at the Close Gate — outside this run.
13. **RAM** — the fleet stayed RAM-starved; every refusal was retried per protocol and **no leg was ever claimed green on a refused leg**.

---

## OVERALL STATUS

**PASS at `0268723849ae7fad5698a6035a79dbd0d75f3852`** — environment synced at the landed dependency set (`ensemble==0.32.134`, CPython 3.14.7) and every leg run under it; the gate GREEN (10 rules, A=16/B=15, fixture `d6ddb356…`); LEG 8 **8/8** (`LEG8_REQUESTS=0`, `LEG8_STATE_WRITTEN=False`); the harness's full LEG 1–9 run **exit 0** with `proof_complete=False`; the 5-file corpus **137 passed / 0 skipped** under both interpreters; the pack **GREEN (17/17)** with F11 re-earned; F12 re-proven in both directions; the lane's code surface **byte-identical** to the certified M+3 tree; **one** unit artefact (one source of truth) and all three mutation anchors byte-matched. **LEG 9 remains OPERATOR-GATED / NOT DISCHARGED by design.** No implementation defect in the lane's core logic. Open: **F16** (dash `kill -- -PGID` silently no-ops — house-level), **F18** (informational: 3.14's pydantic-V1 warning now in every leg's output), plus carried low-severity **F3/F4/F6/F8**.

**Artifacts**: this file (uncommitted in the v2 worktree; the giter preserves it by stash-by-sha) · `RESULTS/…-fresh-tester-final.md` (the `346f64cb9` gate) · `…-fresh-tester-restrike.md` (the `d7a5b21c8` gate that recorded the F12 FAIL) · `…-fresh-tester-gate.md` (the `ae9ce51e6` gate) · `LESSONS/2026-12-22-rag-probe-gate-fences.md` · `PACKS.md`.
