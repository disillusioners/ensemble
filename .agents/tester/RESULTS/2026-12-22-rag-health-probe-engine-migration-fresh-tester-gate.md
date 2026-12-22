# Fresh-Tester Gate — RAG Health Probe Engine Migration

**Date**: 2026-12-22
**Tester**: fresh tester instance, no prior involvement in this lane — discharging design §4.5 / §9.4 item 1 (F-01 fresh-gate clause: *"a fresh reviewer and a fresh tester — NEITHER the implementer — re-run §4.5 and §9.4 against the FINAL TIP … The implementer's own green run is **not** acceptance evidence."*)
**Worktree**: `/home/nea/ensemble-src-wt-rag-health-probe-engine-migration` · branch `feature/rag-health-probe-engine-migration`
**TIP UNDER TEST**: `ae9ce51e66e969cea4ac523f0c417e2bd20da8a4` — 9 commits on base `e877d238db9ee364bb9648ec357afbb6abe89371`, 24 files, +9557/−197
**Design of record**: `.agents/shared/planning/rag-health-probe-engine-migration/architecture-recommendation.md` (revision 3) at that tip
**Workers**: R `5f2f7d88-c10d-4a9d-9fa9-f679879faa09` (read-only) · G `43202985-c8a9-45cc-b6d7-1163b3f189f6` (rig) · D `d1c09b50-0ee9-4131-b138-61f836aadf4d` (developer commands + cadence gate) · M `cde04d9e-d473-4822-a494-1d0b731349da` (mutation matrix)

---

## VERDICT

**PASS — with one exclusion that is NOT a failure of the lane: LEG 9 is OPERATOR-GATED (NOT DISCHARGED, never executed).** All five legs were executed; the mutation matrix ran on a second attempt after the fleet RAM admission cleared. The one metric-file attribution question (F10) is RESOLVED: pre-existing, not lane-caused (the base red is 7/48, not 6/48).

| Leg | Scope | Status | Worker |
|---|---|---|---|
| 1 | BASELINE + CADENCE GATE — enumerator `--check` + bite proofs I1c / I1c-sibling / I1d (+I1) | ✅ PASS | D |
| 2 | MUTATION MATRIX — M1, M1b, M5, I1b, M2, M2b, M2c, M6, M6b (forced re-lock), CORRUPT_PENDING_SINCE, DANGLING_MARKER, M3×3, M4 — **13/13 legs RED→GREEN** | ✅ PASS | M-r2 |
| 3 | LEG B DAEMON-DOWN RIG — LEG 1–8 (loopback only) + LEG 9 assessment | ✅ PASS, **LEG 9 NOT DISCHARGED** (operator-gated) | G |
| 4 | BOOT GATE + FENCES — zero-diff, kill switch, prod-room/prod-ledger hazard | ✅ PASS (1 latent deployment hazard, corrected framing) | R, D |
| 5 | BASE-RED ATTRIBUTION — the `tests/unit/metrics/` red must not be misattributed | ✅ PASS by empty diff + execution (7/48 at tip — F10 open on the 7th) | R, M-r2 |

**Findings**: 10 — none an implementation defect in the lane's core logic: F1 latent deployment hazard (corrected framing, retraction recorded), F2 design-prose-vs-rule, F3 design-doc knob gap, F4/F5 doc+coverage gaps, F6 observability gap, F7 pack-coverage gap (tidier confirmed), F8 runner env-file default (pre-existing), F9 packaging gap (fixed by me), F10 metric-file red RESOLVED pre-existing (base red is 7/48). One earlier headline finding (F1, "non-expanded literal") was **retracted by its own follow-up** — see F1.

---

## Scope Decision

The commission named five legs; I ran exactly those, plus the tidier's three verification obligations and the two rig follow-ups. **No full-suite run** — the change set is 24 files but the commissioned gate is scoped to the enumerator/cadence gate, the mutation matrix, the Leg-B rig, the boot-gate diffs and the base-red attribution; the whole-tree regression tiers were not warranted by the commission's scope and were not affordable (fleet RAM admission). ensure.md's Core concurrency pack (`concurrency_atomic_unit_test`) and the `dev.sh --timeout-graceful-shutdown` grep were **not run** — they are outside the commission's scope but the lane DOES touch the job lifecycle in `daemon/services/maintenance.py`, so the concurrency pack is a **recommended pre-promote follow-up** (disclosed, not silently omitted).

---

## LEG 1 — BASELINE + CADENCE GATE (PASS)

**Import resolution** (developer's command 1): `daemon` resolves INSIDE the worktree ✅

**5-file pytest** (developer's command 2): **125 passed, 0 skipped** ✅ — and this run, not the pack, is the evidence for `tests/unit/rag/test_rag_health_probe.py` (the M3/M4 home) and `tests/unit/scripts/test_rag_health_probe_env.py`, which the pack's baseline does not cover (see F7).

**Pack** (developer's command 3): `rc=0`, `RESULT: PASS`, wall-clock **5:13.21** — all 16 legs RED when planted and GREEN when restored ✅. After the run: `git status --porcelain` clean apart from the two pre-existing untracked `.agents/approver/*` artifacts (a sibling lane's), `git diff --stat` empty, **no `.packbak` residue** ✅. *Note: the pack's runtime exceeds the tester's 5-minute standard pack cap; it was run under the commission's explicit `timeout 900`, and it is a 16-leg mutation ceremony rather than a single unit pack.*

**Enumerator gate** (developer's command 4): **exit 0 GREEN, 10 rules, A rows = 16, B rows = 15**, the 15 baseline rows unchanged, fixture sha256 `5ffb297e239966269340d546a35ab5aa38588a460e1ab5b0fc717e8d1e343b8c` ✅  *(RE-PINNED by the Part X fix pass: the 10th compared field ``check_interval_seconds`` was added to the enumerator, so the fixture gained one field per A row and the digest moved from `7dd090b531bc7fa98a2319b55077b1aa5d8b04c1dd3f77bda5c1e4968dd8d1e0` to the value above.)*

**§9.5 step-3 greps** (developer's command 5): `owner_lease` = 6 ✅, `pending_awaits_clear` = 2 ✅ (both ≥ 1)

**Bite proofs** (design §6 — the gate BITES):

| Recipe | Planted | RED | Restored |
|---|---|---|---|
| I1c | `JOB_IDLE_POLICIES["checkpoint_cleanup"]` → `UN_GATED` | ✅ RED — resolved `idle_policy` drift (source `table`) | ✅ GREEN (exit 0), tree clean |
| I1c-sibling | `JOB_MAX_STALENESS_HOURS` 24.0 → 48.0 | ✅ RED — staleness drift | ✅ GREEN, tree clean |
| I1d | new registration file under `daemon/` | ✅ RED — A count 17 + `registration_files` changed | ✅ GREEN, tree clean |
| I1 (bonus) | `min_interval_hours=0.5` → `0.25` on the `blueprint_lease_sweep` registration | ✅ RED — baseline-row cadence drift | ✅ GREEN, tree clean |

---

## LEG 2 — MUTATION MATRIX (PASS — 13/13 legs, independent re-run)

Re-dispatch #1 of the matrix (the first attempt was refused by the fleet RAM admission: every bash invocation `budget-reservation-saturated`). Legs: **13/13 executed**, every leg planted → RED with the exact assertion named → restored → GREEN → tree clean. No leg NOT RUN.

| Leg | Target | RED assertion (file:line) |
|---|---|---|
| M1 | maintenance.py (`_job_loop` returns before delay) | `test_maintenance_fast_tick.py:170` — `assert 0 >= 3` (fast lane ticked 0 times) |
| M1b | maintenance.py (fast-job `continue` → `pass`) | `:217` — `assert 1 == 0` (main loop ran a fast job once) |
| M5 | maintenance.py (drop `CancelledError` swallow in `stop()`) | CancelledError escapes at `asyncio/tasks.py:720`; sentinel never reached |
| I1b | maintenance.py (`_run_one` token changed) | `:317` — "diverged from the frozen baseline at statement 2" |
| M2 | health_probe_ownership.py (early lease return) | `test_rag_health_probe_ownership.py:243` — fresh heartbeat did not stand peer down |
| M2b | health_probe_ownership.py (busy branch → True) | `:293` — `assert True is False` |
| M2c | health_probe_ownership.py (fail-closed on corrupt) | `:333` — `assert True is False` (4 of 5 params RED) |
| M6 | rag_health_job.py (post-delivery clear disabled) | `test_rag_health_job.py:309` — `assert 'alert' == ''` |
| **M6b** | rag_health_job.py (re-lock branch disabled) | **`:510` — "a pending cleared WITHOUT the lock would race the peer…" `assert '' == 'alert'`** — the **unlocked-write** assertion; the marker assertion (`:545-549`) was **never reached** ⇒ the arm is a **VALID** mutation (tidier concern refuted by execution) |
| CORRUPT_PENDING_SINCE | health_probe.py (loader int branch) | `test_rag_health_job.py:640` — corrupt `pending_since` did not load as INT 0 |
| DANGLING_MARKER | health_probe_ownership.py (`pending_awaits_clear` returns True) | `:412` — `assert True is False` (marker `alert:99` vs pending `alert:42` suppressed) |
| M3a | health_probe.py (bare `limit`) | `health_probe.py:402` — `NameError: name 'limit' is not defined` |
| M3b | health_probe.py (`MAX_REASON_DETAIL_CHARS = 999`) | `test_rag_health_probe.py:212` — `assert 999 == 120` |
| M3c | health_probe.py (truncation removed) | `:217` — `assert 513 <= (13 + 120)` |
| M4 | health_probe.py (`sanitize_reason` returns raw) | `:163` — raw secret `'abcdef0123456789'` leaked |

Gate legs I1c / I1c-sibling / I1d were proven separately in Leg 1 (same enumerator, same RED signatures).

STEP 2 confirmations: `test_rag_health_probe_ownership.py -rs` → **25 passed, 0 skipped** (consistent with the never-skipping-gate proof — any skip would have been a defect signal). `test_metrics_family_adjudication.py` → **7 failed, 41 passed** — see F10 (one extra red beyond the known base-red 6/48).

---

## LEG 3 — LEG B DAEMON-DOWN RIG (PASS; LEG 9 NOT DISCHARGED)

**Fences honoured**: no daemon started, no `systemctl` verb, nothing on 8088, no live RAG load (every host loopback: `127.0.0.1:18090` counting stub as the good host, `127.0.0.1:9` as the bad host), every run capture-only (`--capture-only` CLI + `RAG_HEALTH_CAPTURE_ONLY=1` in a fenced env file with a nonexistent DSN), no production room post, no production `notify_audit` write, no timer installed/enabled/started. The runner's `--env-file` was **always** passed explicitly (it has a live-path default — see F8).

**LEG 8 — the dischargeable stand-down proof**, real runner from the lane tree:

| case | receipt reason | host hits | verdict |
|---|---|---|---|
| fresh heartbeat + live pid | `owner_lease`, `skipped=true` | **0** | ✅ |
| ts = now−240 + live pid (pid-alive OR-branch) | `owner_lease`, `skipped=true` | **0** | ✅ |
| ts = now−400 + live pid (past hard-stale) | `lease_stale` → probes | +1 | ✅ |
| dead pid + ts = now−240 | `owner_dead` → probes | +1 | ✅ |
| corrupt sidecar (`not json`) | `lease_unreadable` → probes | +1 | ✅ |
| missing sidecar | `lease_unreadable` → probes | +1 | ✅ |
| held `flock` (LOCK_EX, 20 s) | `busy`, `skipped=true` | **0** | ✅ |

**Harness LEG 1–7**: exit 0 — LEG 1 38/38, LEG 2 4/4, LEG 3 8/8, LEG 4 9/9, LEG 5 6/6, LEG 6 4/4, LEG 7 27/27; summary pass=7 fail=0 not_proven=0 safety=PASS ✅. 8 good-host cycles against the loopback stub; 43 bad-host cycles against `127.0.0.1:9`.

**N3 claim verified**: 11 cycles against a steady bad host → the capture file grew 0→3 lines ONCE at the alert transition (cycle 4) and stayed at 3 for cycles 5–11 — one line per surface per TRANSITION, not per cycle ✅.

**LEG 9 — ASSESSED, NOT DISCHARGED** (F-02): base `e877d238d` runner carries **0** hits for `pending_notice|RAG_HEALTH_TEST_ROOM_ID|pending_since`; HEAD carries **14**. The deployed `ExecStart` path runs the stale checkout ⇒ executing it verbatim would post to the **PRODUCTION ari room** and write the **PRODUCTION `notify_audit` ledger**, and its `pending_notice == ""` assertion would be VACUOUS. **LEG 9 stays operator-gated (§9.5 step 2).** Caveat carried verbatim: the deployed checkout's exact sha is unknown — `e877d238d` is the proxy.

**Honest limit carried verbatim**: *"whether a daemon was running during the recorded proof runs is not establishable from the tree"* — what WAS asserted: no listener on the test `DAEMON_PORT` 18079; the rig started no daemon; the runner imports only the two sibling modules.

**Live vs simulated vs captured**: LIVE = the real runner process, the real state/lock files (scratch), the loopback stub as the good host. SIMULATED = `127.0.0.1:9` bad host, the partial-outage stub. CAPTURED = every delivery (capture-only ⇒ no DB connection, no room post, no seat post).

---

## LEG 4 — BOOT GATE + FENCES (PASS)

- `git diff e877d238d..HEAD -- daemon/rag/config.py daemon/api.py daemon/rag/__init__.py` → **EMPTY** ✅ (`RAG_IS_REQUIRED` stays strict: `api.py:1251` catches `RAGRequiredError` → `:1253 raise SystemExit(1)`; `disable_rag()` reachable only on the not-required branch `rag/config.py:214-222`).
- `daemon/services/maintenance.py`: 12 hunks, 48 `-` lines, all classified — **zero** removed/modified lines inside `__init__`, `_loop`, `_is_due`, `JOB_IDLE_POLICIES`, `JOB_MAX_STALENESS_HOURS` or the existing `register` params. The moved block is 44 old ↔ 44 new lines with **exactly one differing token** (`continue` → `return`) ✅. `JOB_IDLE_POLICIES` (14 rows) and `JOB_MAX_STALENESS_HOURS` are sha-identical base↔HEAD ✅.
- `daemon/manager.py`: **1 hunk, 80 insertions, 0 deletions**; the new `register(name="rag_health_probe", …)` at `:5597` sits after `anomaly_retention` (`:5547`) and before `await self._maintenance_service.start()` (`:5699`) ✅.
- Kill switch: `manager.py:5580` `if _env_flag("ENSEMBLE_RAG_HEALTH_PROBE_ENABLED", default=True):` → **default-on** ✅; the unit header and runbook document `=0` as deployment step 1 and its removal as step 5 ✅.
- Production room / ledger: the proof harness's `--env-file` is `required=True` with no live default (`rag_health_probe_proof.py:1933-1937`); capture-only is appended on EVERY harness invocation (`:558`, audited `:1590-1592`); the delivery module returns before either leg opens a DB (`rag_health_delivery.py:1597` → `:1613`) ✅. The lane tests monkeypatch delivery (`test_rag_health_job.py:163-167`) — no test calls a real delivery or DB path ✅.
- Base-red attribution: `git diff --stat e877d238d..HEAD -- tests/unit/metrics/ daemon/services/metrics_query/ daemon/checkpoint_metrics.py` → **EMPTY** ✅ ⇒ the `tests/unit/metrics/test_metrics_family_adjudication.py` 6/48 red (VOCABULARY_VERSION 13/70-vs-11/67, anomaly `021d9864`) is pre-existing by construction and NOT lane-caused.

---

## FINDINGS (reported, not fixed — the tester does not implement)

**F1 — CORRECTED (the first framing was WRONG; retracted). Deployment hazard, NOT a non-expanded literal.** The initial claim — "systemd does not expand `${VAR}` in `ExecStart` from `EnvironmentFile=` ⇒ a literal string reaches the runner" — is **false on the mechanics**: systemd.exec(5) says variables used in command-line expansion "may be defined through `Environment=` **and `EnvironmentFile=`**", and upstream `exec-invoke.c` merges the file env into the expansion environment (`exec_context_load_environment` → `accum_env` → `replace_env_argv`). So `${RAG_HEALTH_STATE_FILE}` **is** expanded.
The corrected, sharper hazard: the unit's `[Service]` block has **no `Environment=` line and no identity block** (`User=`/`HOME=`/`XDG_STATE_HOME=` appear only in the header comment, L64–L79, and runbook §12.2, L538–L555); `RAG_HEALTH_STATE_FILE` reaches the unit only through `EnvironmentFile=-/home/nea/agents-ensemble/.env` (L145), and is **absent from that live env file** (per a worker name-count probe — see the fence note below; UNVERIFIED by the tester). A variable that is unset at expansion time becomes an **empty string** ⇒ `--state-file ""` (L148) is falsy ⇒ the runner's `state_file = args.state_file or ownership.resolve_state_path()` (`rag_health_probe.py:565`) silently falls back to `default_state_path()` (`$XDG_STATE_HOME/ensemble/rag-health-state.json` else `~/.local/state/ensemble/rag-health-state.json`). The daemon leg resolves the same fallback against the daemon's own env/HOME. Under the shipped **user-bus** unit both legs share `HOME=/home/nea` ⇒ **same path, no split today**; the F3 split (root's default ≠ daemon's) materialises only under the **recommended SYSTEM-bus** deployment without the identity block — a shape the runbook §12.2 already declares "NOT an acceptable deployment". So: **latent, documented-and-forbidden hazard, not a live defect**. Residual gap: the fallback is **silent** — an empty `--state-file` produces no error and no warning. The shape is **inherited from the design** (§9.1 row 9 mandates `--state-file "${RAG_HEALTH_STATE_FILE}"` and declines a third unit file, keeping the variant as a documented block) ⇒ any correction belongs in design + unit together (promote the identity block into `[Service]`, and/or make an empty `--state-file` fail loud). Live impact now: **NONE** (unit never installed — §9.5 step 0).
*Fence note: the "absent from the live env file" datum came from a worker's count-only name probe of `/home/nea/agents-ensemble/.env` (no values printed). That read crossed the tester fence; I cannot re-verify it under my own fences. The rest of F1 is read from the repo artifact and does not depend on it.*
*Corroboration (independent read-only worker fbd92503, filesystem-only): `[Service]` = L143–153; `EnvironmentFile=-/home/nea/agents-ensemble/.env` L145; `ExecStart` with `--state-file "${RAG_HEALTH_STATE_FILE}"` L148; no `Environment=` / `User=` / `WorkingDirectory=` / `[Install]` anywhere in the unit; the SYSTEM-bus identity block exists only as header comments L72–75; runbook §11.1 (L376–387) mandates the SAME value in the daemon env AND the unit's `EnvironmentFile=` (the same live env file), §12.2 (L538–555) forbids a SYSTEM-bus deployment without the identity block; runner `--state-file` default `None` (L935–942), `state_file = args.state_file or ownership.resolve_state_path()` (L565), parent `mkdir(parents=True)` (L673–676), no other path validation; exactly two unit files (`.service`, `.timer`).*
*Disagreement resolved: the read-only worker asserted "systemd does not expand `${VAR}` from `EnvironmentFile=`" — but that is the dispatcher brief's premise echoed back with no source cited. D's follow-up cites systemd.exec(5) ("Variables to be used in this fashion may be defined through `Environment=` and `EnvironmentFile=`") + upstream `exec-invoke.c` (`exec_context_load_environment` → `accum_env` → `replace_env_argv`) + the everyday Debian `EnvironmentFile=/etc/default/x` + `$DAEMON_ARGS` pattern. The correction stands; the echo is not evidence.*

**F1b — PACKAGING: the unit passes `--env-file /home/nea/agents-ensemble/.env` (the LIVE env), verbatim (L148).** This is the design's deployed path ("the unit's live env"); a rig/LEG-9 run must never inherit it (F-02b) — the harness always takes an explicit `--env-file`, which is why the rig stayed fenced. Noted as a deployment-shape fact, not a defect.

**F2 — DESIGN PROSE vs RULE (not an implementation defect). Takeover after a daemon death is ≈180–240 s, not the ≤60 s the prose promises.** `daemon/rag/health_probe_ownership.py:317-323`: `if age < OWNER_LEASE_SECONDS: return True, "owner_lease"` — the age branch is checked FIRST and never consults the pid, so a **dead pid with a fresh heartbeat still stands the peer down**; `owner_dead` appears only once age ≥ 180 s. The implementation matches design §5.3 item 3's formula exactly; the same section's prose ("the pid is dead ⇒ Leg B probes at its next tick (≤60 s)") and §9.4 item 5's bound are optimistic by up to the lease window. The cannot-boot case (no heartbeat ⇒ missing sidecar) probes **immediately** ✅. The runbook's "a dead pid … means probe" carries the same optimism.

**F3 — the lease knobs are not knobs.** `RAG_HEALTH_OWNER_LEASE_SECONDS` / `RAG_HEALTH_OWNER_HARD_STALE_SECONDS` are named as env vars by design §5.3 item 3, but the module reads **no** env for them: hard constants `OWNER_LEASE_SECONDS = 180` (`:57`), `RAG_HEALTH_OWNER_HARD_STALE_SECONDS = 300` (`:62`), clamp 5 (`:68`); the module's only `os.environ` read is `STATE_FILE_ENV` (`:203`). The **runbook does not document them as tunable** ⇒ this is a **design-doc** naming gap (the design implies tunability the code never honours), NOT an operator-facing runbook defect. Either make them env-tunable or rename the constants and fix the design text.

**F4 — DOC GAP: the sidecar file name is documented nowhere.** The code derives it with `Path.with_suffix(".owner.json")` ⇒ `rag-health-state.owner.json` (the `.json` suffix is **replaced**, not appended). Neither the runbook (all 604 lines) nor the unit file names it; only the code and `ownership.owner_sidecar_path()` know it. A wrong guess (`rag-health-state.json.owner.json`) reads as `lease_unreadable` ⇒ **fail-open**: the runner probes while the daemon leg thinks it holds the lease — and a stale-but-fresh sidecar with a wedged pid keeps the stand-down active until the 300 s hard-stale bound. The exact name must be documented in the runbook.

**F5 — TEST-COVERAGE GAP: the dead-pid path is only ever exercised with a STALE sidecar.** `tests/unit/scripts/test_rag_health_probe_ownership.py:360-372` uses `"ts": clock.time() - 1000` (past both bounds) for the `owner_dead` assertion. There is **no test** pinning dead-pid + FRESH ts — the exact case that produces the F2 blind window.

**F6 — OBSERVABILITY GAP: missing and corrupt sidecar share one reason.** Both return `lease_unreadable` (`:290-293` vs `:294-302`), so the two regimes are indistinguishable from the receipt.

**F7 — PACK-COVERAGE GAP (tidier, CONFIRMED): the pack's baseline covers 3 of the 5 lane test files.** `test/packs/rag_health_probe_engine_migration_unit_test.sh:99-103` lists only `fast_tick`, `rag_health_job`, `ownership` in `UNIT_FILES`, while the header claims the rag sanitiser tests (M3/M4) and the env allowlist. The green baseline, the collect-only slicing proof and the vacuous-verdict guard therefore **never run `tests/unit/rag/test_rag_health_probe.py` or `tests/unit/scripts/test_rag_health_probe_env.py`** ⇒ a red sanitiser or env test would NOT fail the pack's baseline. **A pack PASS is weaker than advertised** — those two files are evidenced by my explicit 5-file run (125 passed / 0 skipped), not by the pack.

**F8 — the runner's `--env-file` has a live-path default (pre-dates the lane).** `scripts/maintenance/rag_health_probe.py:930-931` `default=str(REPO_ROOT / ".env")`. Confirmed pre-existing at base (not lane-introduced). Path-relative, so from the lane tree it resolves to the worktree's fenced `.env`; from a live-shaped checkout it inherits that checkout's env. The harness always passes an explicit `--env-file` and the rig always did too. Fold-in candidate: require it or warn loudly when defaulted.

**F9 — PACKAGING GAP (mine, now fixed): the pack was NOT registered in `PACKS.md`.** Registered by the tester on 2026-12-22 with its invocation, scope, the coverage boundary above and the restore caveat below.

**F10 — RESOLVED (B) PRE-EXISTING/UNRELATED — the 7th red is a stale-sha confinement guard, red at base too.** `TestNoProducerInstrumentation::test_the_daemon_diff_is_confined_to_the_allowed_files` (`tests/unit/metrics/test_metrics_family_adjudication.py:747-773`) runs `git diff --name-only 0b5624dc9d57fe…` (two-dot against the WORKING TREE, no HEAD, no merge-base) with `LANE_BASE = 0b5624dc9…` hardcoded at `:74` — a sha from the metrics-query lane, an **ancestor of our base `e877d238d` 3411 commits behind**. At **BASE**: 415 changed daemon paths → **294 offenders** ⇒ `assert new_offenders == []` (`:559`) fails ⇒ base is RED by construction. At **TIP**: 417 paths → 296 offenders — the only delta is the lane's 2 new daemon files (`daemon/rag/health_probe_ownership.py`, `daemon/services/rag_health_job.py`), which are NEW offenders in the count (they would be flagged if this guard is ever re-pinned) but do not cause the pass→fail transition. **The commission's "6/48 on base" undercounts: the base red is 7/48** (6 VOCABULARY_VERSION-family + this stale-sha guard). The lane never edited the test file. No lane-caused metric red.

**Tidier claim #3 — CONFIRMED (static proof): the "might skip" gates can never skip.** `_runner_has_the_lease_contract()` (`test_rag_health_probe_ownership.py:138-148`) is True iff the runner source contains `health_probe_ownership` AND `owner_lease` AND `state_lock` — the runner imports `daemon.rag.health_probe_ownership` (≈:440) and calls `ownership.owner_lease_active` (≈:572) and `ownership.state_lock` (≈:595) ⇒ every `@pytest.mark.skipif(not …)` gate (`:478-486,513-516,544-547,583-586`) is permanently False ⇒ the hedges are dead code. Consequence: if the runner ever DROPS the lease contract, those tests will **silently skip instead of failing**. My 5-file run recorded **0 skipped**, consistent with the proof.

---

## GAPS — what I could NOT verify, and why

1. **LEG 2 was NOT RUN on the first attempt; it was re-dispatched once and COMPLETED (13/13).** The first attempt's session was refused by the fleet RAM admission (`budget-reservation-saturated`, fleet_remaining −502,721,741 B, 6 foreign holders; anomaly `4bc2138a-…`) — every bash call refused before start. The single re-dispatch ran after admission cleared: 13/13 legs RED→GREEN, all restored, tree clean (see LEG 2). The gate-leg recipes I1c/I1c-sibling/I1d were proven in Leg 1 instead. The 16 "legs" = 13 unit-mutation legs + 3 gate legs; all 16 have now been independently proven RED→GREEN by the tester.
2. **The tidier's M6b RED-reason dispute is SETTLED — the mutation is VALID.** On execution the RED fired at `test_rag_health_job.py:510` ("a pending cleared WITHOUT the lock would race the peer…", `assert '' == 'alert'`) — the **unlocked-write** assertion; the `pending_clear_deferred` marker assertion (`:545-549`) was never reached. The "worthless mutation" concern does not apply.
3. **`tests/unit/metrics/test_metrics_family_adjudication.py` — executed at the tip: 7 failed / 41 passed** (the base red is **7/48**, not the stated 6/48 — F10). The 6 are the known VOCABULARY_VERSION red; the **7th** is `TestNoProducerInstrumentation::test_the_daemon_diff_is_confined_to_the_allowed_files` — **F10 RESOLVED (B) — PRE-EXISTING/UNRELATED**: a stale-sha confinement guard, already red at base (294 offenders at base, 296 at tip). Not lane-caused. The file itself and its modules are byte-unchanged vs base (empty diff); the lane never edited the test file, and both reds are pre-existing by construction.
4. **LEG 9 real send (test room + operator ari-seat DM)** — operator-gated; the deployed path would hit production (F-02c) and must not be executed from the test lane.
5. **Leg A's daemon halves** (live heartbeat, takeover after a real daemon stop, `notify_audit` budget, the metrics door, the 5-metric family) — need a live daemon or the operator; fenced out. The lane's substitute (LEG 8) was delivered.
6. **ensure.md Core `concurrency_atomic_unit_test` + the `dev.sh` grep** — outside the commission's scope and unaffordable under the RAM refusal; the lane touches the job lifecycle, so this is a **recommended pre-promote follow-up**.
7. **Live systemd `${VAR}` expansion** was reasoned from the unit artifact, not exercised (no unit installed; installing/enabling/starting is fenced out).

---

## Scope & Documentation Updated

- [x] `PACKS.md` — registered `rag_health_probe_engine_migration_unit_test` (newest-first block) with invocation, scope, the 3-of-5 coverage boundary, the per-variable env fence, the two mandatory sweep pins and the `.packbak` restore caveat.
- [x] `RESULTS/2026-12-22-rag-health-probe-engine-migration-fresh-tester-gate.md` — this file.
- [x] `LESSONS/2026-12-22-rag-probe-gate-fences.md` — the four reusable traps this lane exposed.
- [ ] `rules/ensure.md` — untouched (user-owned, read-only).
- [ ] `QUARANTINE.md` — nothing to quarantine: no flaky test was observed (0 skips; single clean run; each mutation leg was deterministically RED planted / GREEN restored).

## Overall status

**Legs 1–5 executed: PASS.** LEG 2 completed (13/13 mutation legs RED→GREEN); LEG 9 is OPERATOR-GATED and NOT DISCHARGED (never executed — F-02). The lane's core logic shows no implementation defect at tip `ae9ce51e6`; the findings are latent-deployment/doc/test-coverage class, with one attribution open (F10 — the extra metric-file red). The F-01 fresh-gate is discharged for §4.5/§9.4 items 1–3, 5 (LEG 8 substitute), 10 (LEG 1–8), 12 (documented order + step-3 grep), 13 (precheck by inspection); items 11 (LEG 9) and 4/5 (live daemon halves) remain operator-gated.
