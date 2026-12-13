# Independent Verification — restart-executor poison-row + observed-exit lane

- **Date:** 2026-12-13
- **Lane:** `fix/restart-executor-poison-row` @ `07da07c52` (base `d9f740f1d`), worktree `/home/nea/ensemble-src-wt-restart-executor-poison-row`
- **Change set:** 10 files, +2113/−44 (all pre-existing files; no new source files)
  - `scripts/upgrade/journal_read.py` +149, `scripts/upgrade/lib.sh` +215, `scripts/upgrade/restart.sh` +279/−12
  - `daemon/tools/upgrade_journal.py` +95/−9, `daemon/services/upgrade_journal_sweep.py` +74/−10
  - `tests/test_release_journal.sh` +691 (§20), `tests/packs/preflight_journal_parity_test.sh` +156 (+B2), `tests/packs/preflight_census_test.sh` +24/−4
  - `tests/unit/services/test_executor_reaper_classifier.py` +281/−9, `tests/unit/tools/test_upgrade_journal_write_hardening.py` +149
- **Mode:** sandbox only. Pre-fix base frozen by `git archive d9f740f1d` → `/home/nea/rr-poison-base-d9f740f1d` (18,515 files, 430 MB; tar sha256 `7b8a926fec2a78eb1febe75b1375097bf1dc036af6a32725710437e45d4fb9be`). Lane worktree left clean by every leg (only this RESULTS/LESSONS/PACKS docs commit follows).

## Verdict

| Mandated behavior | Verdict | Basis |
|---|---|---|
| 1. POISON-ROW (python + bash): real armed op behind a decoy, executor proceeds, NEVER 78 | **PASS** | independent harness (both read paths, 3 decoy forms + nested depth-2) + §20 T1 RED@base→GREEN@lane |
| 2. RACE: executor starts before the write; bounded retry observes it, NEVER 78; deterministic | **PASS** | reads=2==bound=2 with a write-on-first-retry stub; §20 T2a/T2b RED@base→GREEN@lane |
| 3. RC-TO-JOURNAL (shell + daemon observed-exit closes arm / releases lock) | **PASS** | shell rows carry rc 1 / 78 / 143; daemon 8/8 cases; base flips on the 3 discriminating cells |
| 4. NEGATIVE CONTROL: regression tests RED at base, GREEN at lane | **PASS** | §20 12P/53F → 65P/0F; classifier 18P/8F → 26P/0F; hardening 20P/0F → 20P/0F (dev counts reproduced exactly) |
| **Overall** | **PASS** | **net-new reds = 0 across all 15 pack legs** |

## 1–2. Behavioral proof (independent harness, not the developer's tests)

Harness: `/tmp/bp-restart-exec-harness/harness.py` (shell; real `restart.sh`/`lib.sh`/`journal_read.py`, stubbed systemd/launchd/sleep, mktemp FAKE_HOME) and `/tmp/rr-proof/harness.py` (daemon; real classifier + reconcile functions, product writers for fixtures).

| Leg | Result | Evidence |
|---|---|---|
| M1a python poison-row | **PASS**, executor rc=1 (≠78) | `subq` returned the REAL op (kind=restart, run_id sha256 `f1948c9a6ccc…`, 69 B); all 4 decoy run-ids absent; naive `sub` returned the decoy `r-decoy-bare` (negative control); stop-phase marker present |
| M1b bash poison-row | **PASS**, rc=1 (≠78) | `JOURNAL_READ_HELPER=/nonexistent` forced `_json_sub_legacy_quoted` (warn observed); same op identity; decoys not chosen |
| M2 deterministic race | **PASS**, rc=1 (≠78) | `RESTART_POP_RETRY_ATTEMPTS=2`; read counter 2 == bound 2; trigger counter 1 (write landed on the FIRST retry); no wall-clock logic |
| M2b boundedness | **PASS**, rc=78 | attempts=3 == bound 3; WARN "checked 3 time(s)"; 2.34 s — bounded, no hang |
| M3a rc=1 | **PASS** | JX row `event=executor_exit rc=1 stage=stop source=restart_sh`; 3 splice writes each `lock=present`, owner == adopted executor pid; halt terminal present |
| M3b signal death | **PASS** | SIGTERM → JX row `rc=143` (not 0/empty) |
| M3c no-lock control | **PASS** | write REFUSED rc=78, journal sha `a6d48c170b14707e` byte-identical, 0 JX rows, original rc preserved |

Entrypoints pinned: `restart.sh:296` (`journal_read`) / `:351` (`_json_sub_quoted`) / retry `:321-322`, clamps `:330-343`, injectable `_retry_sleep :345`, re-read `:362`; JX writer `:147-159` → `journal_history_append` (lib.sh:2365) → `journal_splice.py:1142/:156/:290`; signal hook `:441-453`; `journal_read.py subq :543/:608`; bash fallback `lib.sh:1301`.

**M3 rc nuance (documented, not a defect):** a fake payload rc=7 is not propagated verbatim — `restart.sh:519` hardcodes `_executor_exit_journal 1` on the stop-failure arm; the JX rc vocabulary is {0,1,78,129,130,143}. The mandated property ("the executor's real exit status reaches the journal as a row carrying rc") holds for the executor's own status.

## 3. Daemon-side observed-exit classification

Lane: 8/8 cases PASS. Base: same 5 control cells identical; 3 flips.

| Case | Scenario | Lane | Base |
|---|---|---|---|
| C1 | observed rc=0, unit GC'd | `observed_client_exit` → row rc=0, arm CLOSED, lock RELEASED | `ambiguous`, **no row**, arm open, lock held (FAIL) |
| C2 | observed rc=78, unit GC'd | `observed_client_exit` → row rc=78, arm CLOSED, lock RELEASED | `ambiguous`, **no row**, rc discarded (FAIL) |
| C3a/C3b | rc None / −1, unit gone | `ambiguous` → halt row only; arm open, lock held | identical |
| C4 | ACTIVE unit, rc=143 | `client_exit_alive`; no close | identical |
| C5 | FAILED unit (ExecMainStatus=2) | `unit_terminal` → row rc=2 (NOT 143) | identical |
| C6 | stale hb + cited shell row rc=78 | `dead_terminal_row` → row rc=**78** | row rc=**0** (rc lost) (FAIL) |
| C7 | unit gone + fresh heartbeat | `client_exit_alive`; no lock touch | identical |

Entrypoints: `upgrade_journal.py:5727 classify_executor_exit` (`client_exit_code` :5734, observed arm :5818-5836) → `upgrade_journal_sweep.py:3938 _classify_and_journal_exit` (observed arm :4046-4079) → `_journal_executor_exit :4252` → `close_restart_arm_executor_exit :5874` (in_flight :5942, pending_op :5943, lock release :5966). Lock was acquired with a LIVE owner pid, so release is attributable to the run-id-matched closer, not incidental pruning.

## 4. Negative control (dual-side, executed)

| Pack | BASE (base product + lane tests) | LANE | Base-only | Shared |
|---|---|---|---|---|
| `tests/test_release_journal.sh` §20 (`RJ_ONLY=restart-executor`) | 12P/53F, rc=1, 20 s | 65P/0F, rc=0, 72 s | **53** | 0 |
| `test_executor_reaper_classifier.py` | 18P/8F (26 collected), rc=1, 14 s | 26P/0F, rc=0, 11 s | **8** | 0 |
| `test_upgrade_journal_write_hardening.py` | 20P/0F, rc=0, 15 s | 20P/0F, rc=0, 9 s | 0 | 0 |

- Developer pre-fix claims **verified exactly**: shell 12P/53F, daemon 8F/18P.
- §20 reds by family: T1×13, T2a×5, T2b×1, T3×4, T3a×2, T4a×7, T4b×4, T4c×1, T5×6, T6×2, T6b×3, T7×5.
- Classifier reds (all observed-outcome cells): `test_d3_cited_row_rc_is_parsed_both_shapes`, `test_observed_client_rc_78_is_the_observed_kind`, `test_observed_client_rc_zero_is_also_observed`, `test_observed_precedence_heartbeat_fresh_wins`, `test_observed_precedence_terminal_row_wins`, `test_unobserved_or_negative_rc_stays_ambiguous`, `test_d3_cited_shell_row_rc_propagates_to_daemon_row`, `test_observed_client_exit_closes_restart_arm_and_releases_lock`.
- **Correction to the dispatch expectation:** the 2 new T3b write-hardening tests are GREEN at base — they pin writer primitives that already exist (`_journal_executor_exit` call sites at base). The RED evidence lives in §20 and the classifier family.

## 5. Sweep (15 pack legs, verbatim counts)

| Pack | LANE | BASE | Classification |
|---|---|---|---|
| `test_release_journal.sh` §20 | 65P/0F rc=0 72 s | 12P/53F rc=1 20 s | fixed (53 reds closed) |
| `executor_reaper_classifier` | 26P/0F rc=0 11 s | 18P/8F rc=1 14 s | fixed (8 reds closed) |
| `test_upgrade_journal_write_hardening` | 20P/0F rc=0 9 s | 20P/0F rc=0 15 s | green both |
| `preflight_journal_parity` | **90P/0F rc=0 50 s** | — (green) | PASS; phase B2 20 legs incl. poison-doc + D6 anti-vacuity |
| `preflight_census` | 11P/1F rc=1 5 s | 11P/1F rc=1 5 s | **pre-existing** (SC3 `per-character walk`, identical id) |
| `test_upgrade_preflight_daemon_side.py` | **54P/0F rc=0 13 s** | — | PASS; `client_exit_code=0` legacy leg green |
| `preflight_watchdog` | 67P/1F rc=1 86 s | 67P/1F rc=1 88 s | **pre-existing** (D13a wording; byte-identical id, host-class) |
| `test_supervision_stop_handback.sh` | 232P/33F/1S rc=1 106 s | 232P/33F/1S rc=1 106 s | **pre-existing** (byte-identical 33; matches Wave-4 cell) |
| `journal_write_hardening` | **14P/0F rc=0 2 s** | — | PASS (lib.sh writer contract intact) |
| `journal_tear_class_verdict` | **54P/0F rc=0 28 s** | — | PASS; run-count legs 8 families / 30 variants / 102 lane runs / 102 assertions |
| `journal_defer_kind_nonterminal` | **3P/0F rc=0 20 s** | — | PASS; mutation leg non-vacuous (2F/1P), byte-identity held |
| `release_journal_unit_test` | TIMEOUT rc=124 (121 s inner / 300 s direct) | TIMEOUT rc=124 identical | §1–§5 prefix GREEN both sides; §6+ **unclassified** (see Limitations) |
| `executor_reaper_systemd_live` | **2P/0F rc=0 9 s** | — | PASS with **live systemd substrate** (no skip): real transient, real probe, real classifier |
| `upgrade_alerting` | **72P/0F rc=0 31 s** | — | PASS (coverage gap: zero `executor_exit` assertions — absence, not a red) |
| `upgrade_tool_interlock` | 441P/1F/1S rc=1 87 s | 441P/1F/1S rc=1 77 s | **pre-existing** (`INSTALL_DIR` KeyError in `test_real_spawn_env_and_process_group_independence`, identical) |

## 6. Net-new-reds table (house rule: judge on net-new, never absolute green)

| Pack | BASE FAIL ids | LANE FAIL ids | base-only | lane-only |
|---|---|---|---|---|
| `test_release_journal.sh` §20 | 53 | 0 | 53 (fixed) | 0 |
| `executor_reaper_classifier` | 8 | 0 | 8 (fixed) | 0 |
| `test_upgrade_journal_write_hardening` | 0 | 0 | 0 | 0 |
| `preflight_census` | SC3 walk | SC3 walk | 0 | **0** |
| `preflight_watchdog` | D13a wording | D13a wording | 0 | **0** |
| `test_supervision_stop_handback` | 33 | 33 | 0 | **0** |
| `upgrade_tool_interlock` | INSTALL_DIR spawn | INSTALL_DIR spawn | 0 | **0** |
| `release_journal_unit_test` | prefix 0 | prefix 0 | 0 | **0** |

**Net-new reds at lane: ZERO.**

## 7. Scope decision

- ensure.md Gate Tier = **Tier 1 blast-radius leg**: the diff does not touch any Tier-2 core seam (`daemon/graph.py`, `manager.py`, `api.py`, `instance_messaging.py`, `task_processor.py`, `job_queue_service.py`). No promote-blocking arm.
- 15 pack legs selected as the upgrade/journal/restart/executor surface. **Not run, and why:** whole-tree suite (Tier 1 does not require it); §6+ of `tests/test_release_journal.sh` (runtime > 300 s per leg — see Limitations); `upgrade_db_preflight`, `upgrade_registration`, `frozen_tool_name_discovery` (no DB-preflight or tool-registration reach); `concurrency_atomic_unit_test` (the change touches the upgrade pipeline run-id lock, not the instance/project atomic-lock path the pack covers).
- ensure.md Core: critical #1 (no regressions in changed packs) validated via net-new-reds = 0 with the pre-existing sets explicitly attributed; #2/#3 concurrency not in blast radius; #4 `dev.sh` unchanged by the lane.

## 8. Limitations / gaps

1. **`release_journal_unit_test` §6+ unclassified.** The wrapper caps the inner suite at 120 s (measured: `== stage ==` at the cutoff, rc=124 both sides); the direct form with the 300 s cap reaches §5 (`integrity verify`) green on both sides. The registry discloses a 42F GNU-`date` host-debt set in later sections; classifying it needs a ~1200 s dual-side budget (~34 min) — not authorized under the lean/sequential RAM fence. The lane's own §20 was run to completion separately (65P/0F).
2. **Daemon proof injects unit state at the product's `probe_fn` seam** (no real unit created). The live-systemd path is independently covered by `executor_reaper_systemd_live` (2P/0F, real transient through the same modified classifier).
3. **`upgrade_alerting` has zero `executor_exit` coverage** (by design: non-terminal, observation-class). "No alert fires" is established by absence of coverage, not by an assertion. Optional small negative-emission pin.
4. **Five pre-existing reds are not in `QUARANTINE.md`** (census SC3, watchdog D13a, supervision 33, tool-interlock 1). Per ensure.md they should be quarantined so they cannot permanently red a gate; they are currently carried as PACKS.md "pre-existing set" annotations only.

## 9. Artifacts

- Shell behavioral harness + logs: `/tmp/bp-restart-exec-harness/` (`harness.py`, `run6.log`, `adjudicate.py`, `adjudicate-run3.log`).
- Daemon harness: `/tmp/rr-proof/` (`harness.py`, `results-{lane,base}.json`, `evidence-{lane,base}.json`, `{lane,base}-run.log`).
- Dual-side gate: `/tmp/rr-nc-base` (base scratch, local git), `/tmp/rr-nc-{BASE,LANE}.log`, `/tmp/rr-nc2-*`, `/tmp/rr-nc3-*`.
- Sweep logs: `/tmp/rr-sw{1..12}-*`.
- Frozen base: `/home/nea/rr-poison-base-d9f740f1d` + `.tar` (sha256 above).


---

# ADDENDUM — FINAL TREE RE-RUN (2026-12-13, later)

Lane tip moved to **`704ec29d0`** (5 commits: `03b547514`, `07da07c52`, docs `4825ac32c`, `51dcd5553` DUAL_FIGHT ordering, `704ec29d0` observed-rc preference).
Delta vs base = **13 files, +2684/−46** (verified exact). Frozen base `/home/nea/rr-poison-base-d9f740f1d` unchanged.
Scratch trees: `/tmp/rr2-base` (HEAD `d9f740f1d` + the 5 final lane test files overlaid, `status` = exactly 5 paths) and
`/tmp/rr2-prefix-4825ac32c` (real commit `4825ac32c`, product pre-T8-fix; final tests overlaid for the T8 probe — 3 visible modified paths because 2 of the 5 were already final at that commit).

## Final-tree verdicts

| Item | Verdict | Evidence |
|---|---|---|
| 1. T8 DUAL_FIGHT three-tree | **PASS** | **Lane `704ec29d0`: 77P/0F rc=0 76 s.** Base `d9f740f1d` (+final tests): **22P/55F rc=1 23 s** — JX absent family-wide (`T1 exactly ONE executor_exit row expected 1 actual 0`; `T4a JX=-1 TERM=-1`; `T5 signal JX row actual: <empty>`; `T7 expected 1 actual 0`). Prefix `4825ac32c` (+final tests): **72P/5F rc=1 77 s** — **the inversion**: `T8 JX row OLDER than halt expected JX_IDX<TERM_IDX actual JX=1 TERM=0`; `wake … expected halt actual executor_exit`; `label expected halted-for-human actual "executor exited (pre-mutation)"`; plus `T8 wrapper branch=0 emitters=3` and `T6c pre-clamp absent (999999)`. Lane T8 assertions: exit 78, fault journaled, 0|1 JX rows, **JX older than halt**, halt newest, **wake=halt**, **halted-for-human**, recovery composition line, **lock released**, 3-emitter wrapper. |
| 2. Changed-unit suites | **PASS** | `RJ_ONLY=restart-executor` **77P/0F** rc=0 76 s (lane) · `preflight_journal_parity` **95P/0F** rc=0 (`/tmp/rr2-pack1.log`) · `executor_reaper_classifier` **28P/0F** rc=0 10 s · `test_upgrade_journal_write_hardening` **20P/0F** rc=0 10 s · `test_upgrade_preflight_daemon_side` **54P/0F** rc=0 12 s. **All five match the developer's claims exactly.** |
| 3. Collateral net-new-reds re-check (9 packs) | **NOT RE-VERIFIED on the final tree — BLOCKED** | Five consecutive child executions (4 distinct instances, including a previously healthy one) died with the same upstream error before completing a single command: `openai: Upstream request failed: [validation_error] Validation failed: input/N/output: must be string; must be array; must match a schema in anyOf`. No log artifact was produced (`/tmp/rr2c-*.log` absent); `/tmp/rr2-base` untouched (5 overlays). The last measurement of these 9 packs remains the **v1 sweep on `07da07c52`** (census 11P/1F=base, watchdog 67P/1F=base byte-identical, supervision 232P/33F/1S=base byte-identical, tool_interlock 441P/1F/1S=base identical, release_journal §1–§5 prefix green both, tear_class 54P/0F, defer_kind 3P/0F, systemd_live 2P/0F, alerting 72P/0F). Residual risk: `51dcd5553` adds lib.sh (+40) and restart.sh (+77), and `704ec29d0` adds upgrade_journal.py (+51) / sweep (+22) — so collateral re-verification on the final tree is a genuine, unclosed gap. |
| 4. M3 observed-rc fallback | **PASS (lane) / partial (base)** | Lane: classifier **28P/0F** includes `test_m3_dead_row_rc_fallback_chain` (`:300`, chain cited → observed 1/78/−1/None) and `test_m3_halt_row_without_rc_falls_back_to_observed_client_rc` (`:683`) — green. Source: `upgrade_journal.py:5810-5836` (cited rc → `client_exit_code` → None, with `rc_src` provenance) and `upgrade_journal_sweep.py:4016-4037` (`cited_rc = cls.exit_code or 0` + `rc_frag`). Base-side reproduction of the fallback RED was blocked with item 3; the v1 base-vs-lane classifier diff (18P/8F → 26P/0F) remains the base-side evidence for the observed-exit family. |
| 5. JX-ordering invariant | **PASS (exercisable subset)** | Lane 77P/0F covers the script paths: T3 success (`JX before restart_gate before restart, before the lock release`) + T3 gate-fail (`JX before restart_gate before halt`) + T3a + T4a (`JX older than restart`) + T4b (`JX older than restart_gate/halt`) + T4c (`JX before halt`) + T5 (`JX older than the signal halt`) + T7 (`JX older than the refusal terminal`) + T8 (DUAL_FIGHT). Enumeration lives at `restart.sh:115-131` (grep tokens `JX_ORDER`/`12/12` do not exist — the 12-path list is prose). **Launchd twins `_df_launchd_check_a/_b` are static-only** (Darwin-unreachable); the T8 wrapper assert is a static grep (`branch=1` + `emitters=3` at lane) and covers them — not counted as a failure. `_refuse` shadow = T7, green. |
| 6. No spurious JX rows on NORMAL restart paths | **PASS** | Lane T4a `REAL green restart exits 0` + `exactly ONE executor_exit row` + T3 success path, all green in the 77P/0F run; T8's oracle accepts `0|1` rows only for the fence-refused DUAL_FIGHT case. The unconditional-shadow hazard is pinned by the `exactly ONE` assertions. |

**Overall final-tree verdict: PASS on items 1, 2, 4(lane), 5, 6; item 3 NOT RE-VERIFIED (systemic child-LLM blocker).**
Net-new reds on everything actually measured at `704ec29d0`: **0** (lane green on all five suites; T8 base/prefix reds are the intended negative-control reds, all absent at the lane).

## Blocker (reported upward)

`report_anomaly` filed — category `llm-provider`, severity `major`: every child instance spawned/revived for the collateral leg failed with the same `validation_error` on the tool-call output schema (`input/N/output: must be string|array|anyOf`) before executing a command; 5 failures / 4 instances / 0 artifacts. Retrying was stopped per the watchdog recovery guidance (2 replacements already failed).

## Docs
Final-tree numbers are in this addendum; the diagnosis/records above remain valid for `07da07c52`. PACKS.md rows added earlier describe the `07da07c52` measurements and are unchanged by this addendum (final-tree counts for the five changed suites: 77/0, 95/0, 28/0, 20/0, 54/0).


## ADDENDUM 2 — COLLATERAL GATE ON THE FINAL TREE (retry, 2026-12-13 20:30–20:56Z)

Head run against: **`d7e482d8a`** (lane; product identical to `704ec29d0`). Base: `/tmp/rr2-base` @ `d9f740f1d` + 5 overlays.
The provider killed the worker's final reporting turn, but the per-pack checkpoint `/tmp/rr2-gate.tsv` plus every log survived — **all 9 packs executed**. Instance that died: `6d637d7e-4506-44ef-b39e-c13042a543dc` (same `validation_error` signature; no duplicate anomaly filed).

| Pack | LANE | BASE | FAIL-id identity | Classification |
|---|---|---|---|---|
| `preflight_census` | **11P/1F rc=1** | 11P/1F rc=1 | **IDENTICAL** (single id `a per-character walk exists outside the legacy fallbacks (SC3)`) | pre-existing |
| `preflight_watchdog` | **67P/1F rc=1** | 67P/1F rc=1 | **IDENTICAL** (`D13a the row does not name the real reason …`) | pre-existing |
| `test_supervision_stop_handback` | **232P/33F/1S rc=1** | 232P/33F/1S rc=1 | **IDENTICAL** (33 ids, `diff` empty) | pre-existing |
| `upgrade_tool_interlock` | **440P/2F/1S rc=1** | 440P/2F/1S rc=1 | **IDENTICAL** (`TestArmPreflightStopScriptSibling::test_passes_present_executable_sibling_arms`; `TestScriptsPinSelfAdvance::test_ac_d4_3_non_git_pin_is_never_eligible`) | pre-existing |
| `release_journal_unit_test` | **TIMEOUT rc=124**, reached `== integrity verify ==` (§1–§5), 0 FAIL lines | TIMEOUT rc=124, same section | both prefix-green | limitation (§6+ unclassified per Q1 ruling) |
| `journal_tear_class_verdict` | **54P/0F rc=0** | — (green; base skipped) | n/a | PASS |
| `executor_reaper_systemd_live` | **2P/0F rc=0** (1.72 s, live substrate, no skip) | — (green) | n/a | PASS |
| `journal_defer_kind_nonterminal` | **INVALID** (rc=1, 1P/2F) | INVALID (same) | n/a | **harness defect** — `No module named pytest`: the pack's inner `python3` resolved to `/usr/bin/python3` because the dispatch omitted the venv PATH prefix |
| `upgrade_alerting` | **INVALID** (rc=1, 37P/35F) | not run | n/a | **harness defect** — same cause (driver emitted empty scenario output; the pack's `PY=.venv/bin/python || python3` fell back to system python3) |

**Net-new reds on the 7 measured packs: 0.** The two INVALID legs are not product evidence and are not counted as reds.

### Note on `upgrade_tool_interlock` instability
v1 measured `441P/1F/1S` with a different failing node (`test_real_spawn_env_and_process_group_independence`, `INSTALL_DIR` KeyError); the final-tree run measures `440P/2F/1S` with two different failing nodes. Both runs are base↔lane identical, so net-new = 0 either way — but the failure set is NOT stable across runs for this pack. Flaky/environment-sensitive; flagged for the retry-budget rule rather than treated as a lane signal.

### Carried forward
`journal_defer_kind_nonterminal` and `upgrade_alerting` still need one valid final-tree measurement each (venv-first PATH). v1 numbers on `07da07c52` were 3P/0F and 72P/0F.

## ADDENDUM 3 — FINAL STATE OF THE COLLATERAL GATE (2026-12-13 21:0xZ)

The authorized 2-leg fix run (`journal_defer_kind_nonterminal` + `upgrade_alerting`, venv-first PATH, lane + base) could **not** be executed: two consecutive child executions — spawn `4692824e-bcad-45da-a76d-4718ef4af841` and its single revive — both died with the same provider error **before running any command** (`/tmp/f-*.log` absent, `/tmp/rr2-fix.tsv` empty). No duplicate anomaly filed (`bb46ddbe` carries the signature). Retrying was stopped per the standing instruction.

### Final net-new-reds table — all 9 packs at `d7e482d8a`

| # | Pack | LANE | BASE | FAIL-id identity | Net-new |
|---|---|---|---|---|---|
| 1 | `preflight_census` | 11P/1F rc=1 | 11P/1F rc=1 | IDENTICAL (SC3 walk) | **0** |
| 2 | `preflight_watchdog` | 67P/1F rc=1 | 67P/1F rc=1 | IDENTICAL (D13a wording) | **0** |
| 3 | `test_supervision_stop_handback` | 232P/33F/1S rc=1 | 232P/33F/1S rc=1 | IDENTICAL (33 ids, diff empty) | **0** |
| 4 | `upgrade_tool_interlock` | 440P/2F/1S rc=1 | 440P/2F/1S rc=1 | IDENTICAL (2 ids) | **0** |
| 5 | `release_journal_unit_test` §1–§5 | TIMEOUT rc=124, prefix green, 0 FAIL | TIMEOUT rc=124, same | both prefix-green | **0** |
| 6 | `journal_tear_class_verdict` | 54P/0F rc=0 | — (green; skipped) | n/a | **0** |
| 7 | `executor_reaper_systemd_live` | 2P/0F rc=0 | — (green; skipped) | n/a | **0** |
| 8 | `journal_defer_kind_nonterminal` | **NOT MEASURED on final tree** (attempt INVALID: system python3, no pytest; re-run blocked) | same | — | **unverified** (v1 @ `07da07c52`: 3P/0F) |
| 9 | `upgrade_alerting` | **NOT MEASURED on final tree** (INVALID: same cause; re-run blocked) | not run | — | **unverified** (v1 @ `07da07c52`: 72P/0F) |

**Net-new reds on the 7 measured packs: 0. Two packs remain unmeasured on the final tree** (provider blocker, not product evidence).

### Flag for the record — `upgrade_tool_interlock` is run-unstable
Its failure set differs between runs (v1 `441P/1F/1S` failing `test_real_spawn_env_and_process_group_independence`; final-tree `440P/2F/1S` failing `TestArmPreflightStopScriptSibling::test_passes_present_executable_sibling_arms` + `TestScriptsPinSelfAdvance::test_ac_d4_3_non_git_pin_is_never_eligible`). Base↔lane identical **within each run** (net-new 0 both times), but the red set is not reproducible run-to-run. **Treat its reds as flaky signal only: apply the 3× retry budget (no code change) before anyone reads them as a regression.**

## ADDENDUM 4 — COLLATERAL GATE CLOSED (2026-12-13 21:2xZ)

Path (c) per the orchestrator: the two remaining legs were executed **directly in the tester's own turn** (no child dispatch — the child spawns were dying on the provider schema-validation signature). Disclosed as a deliberate, one-time deviation from dispatch-only execution.

| Pack | LANE (`e1e44a6fa`, product = `704ec29d0`) | BASE (`/tmp/rr2-base` @ `d9f740f1d`) | FAIL-id identity |
|---|---|---|---|
| `journal_defer_kind_nonterminal` | **rc=0, `PASS=3 FAIL=0`, `RESULT: PASS`** — leg 1 `3 passed in 0.54s`; leg 2 mutation `2 failed, 1 passed in 0.98s` (non-vacuous); leg 3 sha256 `93218473…` **identical** | **rc=0, `PASS=3 FAIL=0`, `RESULT: PASS`** — leg 1 `3 passed in 0.47s`; leg 2 `2 failed, 1 passed in 0.71s`; leg 3 sha256 `e7cfe6e3…` identical | both green — no reds to compare |
| `upgrade_alerting` | **rc=0, `== summary: 72 passed, 0 failed ==`, `RESULT: PASS`** | **rc=0, `== summary: 72 passed, 0 failed ==`, `RESULT: PASS`** | both green |

Fences held: `/tmp/rr2-base` exactly 5 overlays after the run; lane worktree clean (`git status --porcelain --untracked-files=all` = 0). Logs `/tmp/f-{dk,al}-{lane,base}.log`.

### FINAL collateral table — 9/9 measured at the final tree, net-new reds = 0

| Pack | LANE | BASE | Identity | Net-new |
|---|---|---|---|---|
| `preflight_census` | 11P/1F | 11P/1F | IDENTICAL (SC3) | 0 |
| `preflight_watchdog` | 67P/1F | 67P/1F | IDENTICAL (D13a) | 0 |
| `test_supervision_stop_handback` | 232P/33F/1S | 232P/33F/1S | IDENTICAL (33) | 0 |
| `upgrade_tool_interlock` | 440P/2F/1S | 440P/2F/1S | IDENTICAL (2) — **run-unstable, apply 3× retry budget** | 0 |
| `release_journal_unit_test` §1–§5 | TIMEOUT rc=124, prefix green, 0 FAIL | TIMEOUT rc=124, same | both prefix-green | 0 |
| `journal_tear_class_verdict` | 54P/0F | green (skipped) | n/a | 0 |
| `executor_reaper_systemd_live` | 2P/0F | green (skipped) | n/a | 0 |
| `journal_defer_kind_nonterminal` | **3P/0F** | **3P/0F** | both green | 0 |
| `upgrade_alerting` | **72P/0F** | **72P/0F** | both green | 0 |

**Net-new reds across all 9 collateral packs: 0. Gate CLOSED.**

## ADDENDUM 5 — STEP B: COMPOSITION RE-PROOF ON THE MERGED TREE (2026-12-13, pre-push)

Merged head **`db227c9f2`** = `ae2b5cf38` (reviewed lane tip) + `3be491bd2` (origin/latest), parents `ae2b5cf38 3be491bd2`, **zero conflicts**; worktree clean before and after. Executed in the tester's own turn (no child dispatch, per instruction).

### 1. Five changed suites at MERGED (`db227c9f2`) — exact-match check

| Suite | Expected | Measured | Match |
|---|---|---|---|
| `RJ_ONLY=restart-executor` (`tests/test_release_journal.sh`) | 77P/0F | **77 passed, 0 failed** (rc=0) | ✅ exact |
| `preflight_journal_parity` | 95P/0F | **95 passed, 0 failed** (rc=0) | ✅ exact |
| `executor_reaper_classifier` | 28P/0F | **28 passed** (rc=0, 2.61 s) | ✅ exact |
| `test_upgrade_journal_write_hardening` | 20P/0F | **20 passed** (rc=0, 2.37 s) | ✅ exact |
| `test_upgrade_preflight_daemon_side` | 54P/0F | **54 passed** (rc=0, 3.55 s) | ✅ exact |

**Zero deviation — no STOP condition triggered.**

### 2. Auto-merged `.agents/tester/PACKS.md` — coherent
- **No conflict markers** (`<<<<<<<`/`=======`/`>>>>>>>` = 0).
- Our block `restart-executor-poison-row-verification-20261213-start/end` appears **exactly once each**; the section heading once; **17 table rows intact**; the file still ends on our `end` marker.
- Incoming side preserved: `ram_guard` entries present (20 mentions), including the new rows `ram_guard_mutation_matrix`, `ram_guard_scope_real_test`, `ram_guard_reservation_unit_test`, `ram_guard_fleet_harness_unit_test`.
- Incoming PACKS.md delta is small and additive: **+4 / −3 lines** (`ae2b5cf38..db227c9f2`).
- The only duplicated `## ` heading in the file (`Lane plane-pm-issue-tools — Phase-4 static packs REGISTERED`) **pre-exists at BOTH parents** (2 occurrences at `ae2b5cf38` and at `3be491bd2`) — not introduced by the merge.

### 3. Composition-risk triage
**(a) Our delta onto the merged tree:** `git diff --name-only 3be491bd2..db227c9f2` = **exactly our 13-file change set**:
`.agents/tester/LESSONS/2026-12-13-restart-executor-verification-method.md` · `.agents/tester/PACKS.md` · `.agents/tester/RESULTS/2026-12-13-restart-executor-poison-row-verification.md` · `daemon/services/upgrade_journal_sweep.py` · `daemon/tools/upgrade_journal.py` · `scripts/upgrade/journal_read.py` · `scripts/upgrade/lib.sh` · `scripts/upgrade/restart.sh` · `tests/packs/preflight_census_test.sh` · `tests/packs/preflight_journal_parity_test.sh` · `tests/test_release_journal.sh` · `tests/unit/services/test_executor_reaper_classifier.py` · `tests/unit/tools/test_upgrade_journal_write_hardening.py`

**(b) Incoming shared test infrastructure — PRESENT** (`d9f740f1d..3be491bd2`, 37 files total):
`tests/conftest.py` · `tests/helpers/ram_guard_boot_sweep_overlay.py` · `tests/helpers/ram_guard_fleet_harness.py` · `test/packs/ram_guard_fleet_harness_unit_test.sh` · `test/packs/ram_guard_reservation_unit_test.sh` · `tests/packs/ram_guard_phase6_mutation_matrix.py`
(`tests/conftest.py` is session-wide — it is the reason the collateral re-run below was required.)

**(c) Affected collateral packs — MERGED vs origin/latest (`3be491bd2` as the base side):**
the conftest consumers are the three pytest suites; the bash packs do not load `tests/conftest.py`.

| Pack | MERGED `db227c9f2` | BASE `3be491bd2` | FAIL sets | Net-new |
|---|---|---|---|---|
| `executor_reaper_classifier` | **28P/0F rc=0** | **17P/0F rc=0** | 0 vs 0 | **0** |
| `test_upgrade_journal_write_hardening` | **20P/0F rc=0** | **18P/0F rc=0** | 0 vs 0 | **0** |
| `test_upgrade_preflight_daemon_side` | **54P/0F rc=0** | **54P/0F rc=0** | 0 vs 0 | **0** |

Node growth 17→28 (+11) and 18→20 (+2) is our lane's own added tests, not a composition effect. The ram-guard helper/pack files are the incoming lane's own test material and are not imported by any of our suites.

### Verdict: **COMPOSITION PASS**
- 5/5 changed suites exact at merged (77/0 · 95/0 · 28/0 · 20/0 · 54/0).
- PACKS.md auto-merge coherent; both sides preserved; nothing scrambled/duplicated/truncated.
- Our delta onto the merged tree is exactly the 13 files; incoming shared-infra present (`tests/conftest.py` + 5 ram-guard files) and **net-new reds = 0** on the conftest consumers.
- Fences held throughout: lane worktree clean, `/tmp/rr2-base` untouched (5 overlays), no live daemon/release-state/promote/stage/push/merge, per-variable scrubs, scratch only under `/tmp`.
