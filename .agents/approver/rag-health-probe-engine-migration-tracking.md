# Approver Tracking — rag-health-probe-engine-migration

Plan: RAG health probe -> centralized polling/event engine migration
Artifact: .agents/shared/planning/rag-health-probe-engine-migration/architecture-recommendation.md
sha256: e31039db7670809f5bd1f815b19118dd6a36bf9f200dacc00078366c1dff4f9b (965 lines)
Worktree tip: e877d238db9ee364bb9648ec357afbb6abe89371 @ feature/rag-health-probe-engine-migration
Mode: Plan Approval (design-of-record; no code until the council clears)

## Iteration 001 — 2026-12-21 — VERDICT: REJECTED

Workers (fresh instances, cold context, one skill each, fan-in via todo_graph):
- w1-leg-a-cadence (6a8ca2c6-e1bd-4136-9e51-fde29f676ecf) — plan-approval — sections 0-4 + 11.1/11.2/12 — APPROVED, 0 blocking, 6 notes
- w2-leg-b-gates-fences (3e0e48d5-6514-47e6-afc6-c6c9d2777717) — plan-approval — sections 5-12 — REJECTED, 5 blocking, 11 notes

### Blocking (all raised by w2; none upgraded by the approver; F-03+F-04 merged as one fence-scope defect)
1. F-01 — commission gate (iv) "fresh reviewer + fresh tester on the final tip" is ABSENT from the plan. Only "fresh" mention is plan:4 (design-council input, about the design). plan:769 "Acceptance criteria (tester)" carries no independence clause; plan:750 calls the pack "the tester's defined RED" with no fresh-tester designation.
2. F-02 — LEG 9 / acceptance item 11 (plan:635, plan:781) executes the deployed ExecStart path = scripts/maintenance/ensemble-rag-health-probe.service:78 -> /home/nea/ensemble-src/scripts/maintenance/rag_health_probe.py --once --env-file  (LIVE env). The stale runner carries NO RAG_HEALTH_TEST_ROOM_ID and NO pending_notice/pending_since (grep 0 hits) => prod-room + prod notify_audit hazard against E6/plan:836 and plan:781, and the assertion pending_notice == "" is VACUOUS on that runner. The lane's code is not present on that path until plan:787-789 step 2.
3. F-03+F-04 (merged) — acceptance items 5 (plan:775) and 12 (plan:782) require acts outside the lane fences without operator-gating: item 5 needs a dev daemon up AND operator-stopped (contradicting plan:594 "optional under the no-boot fence", while item 4 at plan:774 does carry the optionality + P1 substitute); item 12 states the whole plan:789 five-step order (advance the live checkout /home/nea/ensemble-src, promote = daemon restart, live kill-switch removal) as the lane's tester criterion. Fence: origin/latest only, no daemon restart.
4. F-05 — the post-delivery RE-LOCK failure path is undefined (plan:620: the flock is non-blocking and released before delivery, so the peer can hold it at re-take time). No defined behaviour => if the clear is skipped the pending survives and, because Leg B is not cap-bounded (plan:838 N2), the room leg can post once per cycle (~60/h) for a sustained outage whose delivery SUCCEEDED. That contradicts plan:627 ("a sustained outage therefore produces ONE alert when a delivery succeeds") and plan:820 (the dropped shared counter store is justified because the lease + clearing write + grace already bound duplicates). w2 notes this can be a NOTE once F23 discloses it.

### Notes carried (non-blocking)
- Seam deferral (w1 N1): Leg A registers on MAINT-CORE, which plan:41/section 1(ii) itself calls the LEGACY-generation core, while commission (A) asks for the centralized polling/event engine's own seam; the plan's own D1 names daemon/services/engine/ as that engine. Three code-grounded reasons verified (engine dormant by construction — daemon/config.py:4285-4343 shadow_mode default True; global ENSEMBLE_ENGINE_SHADOW_MODE=false also arms husk-recovery + supersession-reconcile — daemon/api.py:4584/:4641; the engine tick awaits each due job inline). Disclosed at D3 / section 1(iv) / E1 ("Emperor-CONFIRMABLE, not an open blocker") / F4,F13,F20; E2 defers the engine work. w1 classifies it as a disclosed deferral (NOTE) that must be Emperor-confirmed BEFORE implementation. NOT upgraded by the approver.
- w1 N2: anchor drift — MaintenanceJob construction cited :605-618, actual :607-622 (idle_policy default :615 HELD); all other spot-checked anchors HELD.
- w1 N3/N4: fast cadence leaves the 15 existing jobs' interval/idle-policy/start-stop semantics unchanged (the step-5 continue matches only check_interval_seconds is not None; _job_tasks created in start(); CancelledError swallow; register() bool return ignored by the 15 call sites; post-start refusal fires only for fast jobs); the own-tick task is a task inside the same MaintenanceService reusing _is_due/_run_one — not a second scheduler service (F4 fallback disclosed).
- w1 N5 / w2 gate (ii): the 4.1.1 enumerator was NEVER EXECUTED by the architect (plan:8); the BEFORE table is architect-reported, pending enumerator verification at the pristine tip. w2 statically validated the pasted source (ast.parse OK).
- w2 N-02: the recommended SYSTEM-bus timer (plan:681, plan:740, plan:880) omits User= — a root-run Leg B creates root-owned latch/sidecar/lock files under ~/.local/state/ensemble (daemon/rag/health_probe.py:234-243) and breaks the shared latch (the plan's #1 damage mode, plan:862). The house systemd units under scripts/systemd/ carry User=.
- w2 N-04: pending_since declared str but specified epoch float (plan:622, plan:733); load_state coerces via str(value) (daemon/rag/health_probe.py:288) => now - pending_since needs an explicit float(); a missed conversion raises inside the locked region and the clear is skipped (feeds the F-05 storm path).
- w2 N-07: the proof harness appends --capture-only unconditionally (rag_health_probe_proof.py:559-560) and _safety_audit asserts it globally (:1586-1615) — LEG 9 (capture OFF, real DB) needs a separate invocation path and a scoped audit (plan:739).
- w2 N-08: the deployment order never includes install + enable + start the timer (plan:787; F21 records ZERO instrument coverage on 2026-12-21 — the unit was never installed).
- w2 N-10: Leg B's signal is "the RAG dependency is unhealthy", not "the daemon is alive" (plan:598-602) — state the boundary once.
- w2 N-01/N-03/N-05/N-06/N-09/N-11: section 5.2's folding UNKNOWN closed by tree read (the satellites manager is in-daemon); ss -ltn is a non-probative negative control (the structural proof is the real one); fix-regression protection adequate (M3/M4 + MAX_REASON_DETAIL_CHARS pinned behaviourally, not by line); new SYSTEM-bus unit files unnamed in plan:740; seat anchor drift (plan:680 -> the cited :1387-1399 range is the exception branch; target resolution at :503/:840); two UNKNOWNs foldable into the first commit.

### Fence checks (w2, sections 5-12)
- Boot gate UNTOUCHED: clean — plan:6 carries the Emperor ruling verbatim; daemon/api.py:1248-1252 RAGRequiredError -> SystemExit(1); daemon/rag/config.py:222 disable_rag() only on the not-required branch; zero-diff pins at plan:779; no degrade path proposed or built anywhere in the plan.
- READ-ONLY + low rate vs the live RAG host: clean — 1 request/cycle/leg, conditional rate stated, zero writes to the RAG host (plan:777; corroborated by the landed timer/service text).
- Land on origin/latest only: BREACHED AS SCOPED — see blocking 3.
- Probe's fix must never regress: protected.

### Next iteration (002) expectations
The four document cures above (7 short edits, NO redesign) plus w1's N2 one-line anchor correction. Seam choice remains Emperor-confirmable (E1) and must be confirmed before implementation.

---
*Tracking: .agents/approver/rag-health-probe-engine-migration-tracking.md — iteration 001, 2026-12-21*

---

## Iteration 002 — 2026-12-21 — VERDICT: REJECTED

Artifact re-verified: architecture-recommendation.md (1123 lines, Revision 3) @ commit 797f2715967b7894e48e18d1e1957be61aa1eb69 (parent e877d238d = origin/latest tip), with the committed baseline instrument tests/unit/services/_enumerate_maintenance_jobs.py + fixtures/maintenance_jobs_baseline.json (sha256 7dd090b5…dd8d1e0 verified; A=15 / B=15).

Worker: approve-worker-plan (92db0686-bcdd-4f85-a88c-39d06de70443) — plan-approval — whole plan + instrument, cold context — REJECTED, 1 blocking, 5 notes. High-confidence report (file:line evidence throughout; ~30 anchors spot-checked, all accurate or ±1; sha256 and exit codes reproduced).

### Iteration-001 blockers — verified CURED against the DOCUMENT TEXT (not the log)
- F-01 → CURED: §4.5 :669 + §9.4 :863 carry the FRESH reviewer + FRESH tester clause (neither the implementer; both re-run §4.5/§9.4 against the FINAL TIP; verdicts recorded with the tip SHA); change log :1089.
- F-02 → CURED: §9.4 item 11 :876-879 + §5.4 :726 — new symbols asserted ON THE EXECUTED PATH, absent ⇒ NOT DISCHARGED (not PASS, :877); fenced dev env only, never the unit's live --env-file (:878); prod ari-room + prod notify_audit hazard stated, pending_notice=="" called VACUOUS (:879); LEG 8 dischargeable, LEG 9 OPERATOR-GATED (:726, :879). Worker corroborated 0 hits for RAG_HEALTH_TEST_ROOM_ID / pending_notice in daemon/+scripts/ at this tip.
- F-03+F-04 → CURED: §9.4 item 5 :869 daemon halves OPERATOR-GATED with LEG 8 as the lease-evidence substitute; §9.5 steps 2/4/5 :889 labelled [FRONT-DOOR / OPERATOR ACT]; §9.4 item 12 :880 re-scoped — lane evidences only step 3.
- F-05 → CURED: §5.3 item 4 :709 re-lock failure path (do NOT clear; record pending_clear_deferred; retry next cycle; delivery not rolled back); F23 disclosed :993 (≤1 post/cycle while the clear defers; Leg B not cap-bounded); M6 :751 extended with the forced re-lock-failure arm.

### Must-fix notes — 6 of 7 cured
- N-02 CURED (§9.5 :891-900 — User=<daemon uid> + HOME + XDG_STATE_HOME; a SYSTEM-bus deployment without them is NOT acceptable).
- N-07 CURED (§5.4 :728 harness-scoped safety audit; §9.4 item 10 :874; §9.1 row 8 :831).
- N-08 CURED (§9.5 step 0 :887 — INSTALL + ENABLE + START; F21).
- N-10 CURED (§5.1 :688 — RAG-HOST health, NOT daemon liveness).
- w1 N2 anchor CURED (:607-622 verified against maintenance.py; :615 IfExp else-value and :620 staleness lookup exact).
- §4.1.1 never-executed disclosure CURED (:313, banner :311/:335-337, Phase-0 update :220, counts :315).
- N-04 → PARTIAL / DEFECTIVE CURE — blocking 1 below.

### Blocking (raised by the worker; not upgraded by the approver; NOT downgraded — a correctness contradiction between the prescribed mechanism and the code it cites, not a style preference)
1. N-04 cure contradicts the loader it cites — plan :711-712 (§5.3 item 6), :825 (§9.1 row 2), :853/:858 (§9.3), :985 (§12 F15), :1094 (change-log N-04); code daemon/rag/health_probe.py:281-289.
   - Expected: a `pending_since` declaration that survives the save→load round-trip as a number, so `now - pending_since` is valid and the 300 s grace / clearing write functions.
   - Found: load_state's numeric branches are `isinstance(default, bool)` (:281) and `isinstance(default, int)` (:283); every other default — float included — falls to the else at :288-289 (`"" if value is None else str(value)`). `isinstance(0.0, int)` is False ⇒ the plan-mandated `pending_since: float = 0.0` loads as the STRING "1766346000.0" after the first save→load; `now - pending_since` raises TypeError — the exact failure N-04 exists to prevent, in the daemon-down mode Leg B serves (no lease there ⇒ unbounded ~60/h re-delivery of a successfully-delivered alert). The plan's own citation refutes its own cure; only bool/int declarations survive the current loader.
   - Smallest cure: pick ONE mechanism and correct all five text sites so the stated reason matches: (a) `pending_since: int = 0` (whole-second epoch; the 300 s grace needs no sub-second precision; survives the int branch :283-287), or (b) extend load_state's numeric branch to `isinstance(default, (int, float)): float(value)` (2-line edit in no protected range) and state that loader edit in §9.1 row 2, or (c) keep float and mandate explicit `float(...)` at every read site (weakest — relies on the discipline the plan elsewhere refuses). Update §5.3 item 6, §9.1 row 2, §9.3, §12 F15, change-log N-04.

### Commission / gates / fences / E1 — no missing, contradicted or violated item found
- (A) Leg A on the centralized core, 5 METRICS (§2.3) + 3 EVENTS (§2.4), sequenced LAST (E13); early-warning purpose load-bearing (:114, :127; 503 metrics door rejected as early warning). (B) ~60 s via per-job trailing field + own-tick task INSIDE the same MaintenanceService (§3.1), perturbation table (§3.2), no second scheduler (§3.3, §10; option B FAILS the observed-frequency gate); feasible against _run_pending_jobs :752 / idle-gate continue :771 / start-stop :678-717 / _is_due :1054 / unguarded manager.py:5619. (C) Leg B timer+runner kept (§5.2); rig proof §5.4 with the never-stop-the-live-daemon fence (:722), structural daemon-absence + ss -ltn, LEG 8 (dischargeable) vs LEG 9 (operator-gated), A14 limitation carried verbatim (:874).
- Gates: council-before-code (Status :4); every job pinned before/after (§4.2/§4.4 + committed fixture, re-run); mutation-proven fast lane (M1 revert → RED, positive control green, P1); FRESH reviewer+tester on FINAL TIP (F-01); Leg B real-send proof with honest UNPROVEN fallbacks (§9.4 item 11).
- Fences: boot gate untouched (§2.7/D9 zero-diff on daemon/rag/config.py, api.py:1245-1253, daemon/rag/__init__.py; no degrade path); latest-only (promote assigned to the front door, §9.5 step 4; no tag/stage/release/restart proposed); read-only low-rate RAG (§2.6 ~60 req/h healthy, ≤~120 degraded, zero writes); non-regression (M3/M4 + 1418b5bf2 pin :753).
- E1 grounds CONFIRMED with code: JobSpec has no execute_fn (daemon/services/engine/spec.py:42-47; frozen dataclass :256-281); shadow_mode=True default (daemon/config.py:4335-4343, env ENSEMBLE_ENGINE_SHADOW_MODE; shipped posture :4307-4309); the global flag is the ONLY runtime gate on husk-recovery + supersession-reconcile, both attached unconditionally (killswitch.py:10-14; execution.py:438-450; api.py:4579-4594, :4641-4647); serial tick (execution.py:183-198 — due set once, then `await self._dispatch_one` inline per job; the only create_task is the loop itself, engine.py:134-136). Seam deferral stays Emperor-confirmable before implementation (§11.1 :946).

### Baseline instrument — verified
- Effective idle policy genuinely pinned: effective_policy ladder (enumerator :916-930) call-site kwarg → JOB_IDLE_POLICIES/JOB_MAX_STALENESS_HOURS (policy_tables :902-915, AST) → register() default → constructor default (ctor_defaults :862-899 pins value + source text + source line). I1c mutation reasoned from code (no file edited): flipping JOB_IDLE_POLICIES["checkpoint_cleanup"] (maintenance.py:274) to UN_GATED ⇒ i1_policy_tables RED + i1_a_rows RED on that row — the documented signature (:295, :305).
- Two JobSpec factory sites diverted and RECORDED under engine_spec_factory_sites (:1038-1043, :1097; boot.py:228 row.job_id, engine.py:219 job.id) — not silently dropped.
- A=15 / B=15 consistent everywhere; 975 files, 8 registration files, 14 IDLE + 2 STALE rows, 0 errors, schema 3, generator phase0-enumerator/3, generated_at_tip e877d238d.
- files_scanned is a SUPERSET check (:1297-1315 — fails only on MISSING baseline files; additions are evidence only).
- `--check` run from the worktree root: `--expect-added rag_health_probe` → exit 1 RED on i1_a_row_count (15≠16) + i1_a_name_set only, 8/10 rules GREEN = the correct PRE-Phase-1 state (GREEN = post-registration 16 rows, §9.4 item 1); without --expect-added → exit 0 GREEN 10/10 (matches §4.1.1 :315). Exit contract :1433.

### Notes carried (non-blocking)
- Off-by-one anchors: `consecutive_skips` is the field at maintenance.py:519 (trailing position :520+; the non-default-fields-first constraint holds); the loader's str(value) expression is health_probe.py:289 (plan cites :288 = the else:). Stray quote at §9.4 item 5 :869 (`reason=lease_unreadable"`).
- Worktree provenance: HEAD 797f2715967b7894e48e18d1e1957be61aa1eb69, parent e877d238d; source clean; dirty entries only under .agents/approver/ (approver bookkeeping).
- Prod-hazard "0 hits in /home/nea/ensemble-src" honestly marked not-re-verified (stale tree fenced); same shape corroborated in this worktree; the operator-gating cure does not depend on it.
- Implementer risks: the N-04 correction must land in the SAME commit that first writes/reads pending_since; F3 split latch; F14/A15 stale-runner double-alert window (kill switch the only control until §9.5 step 3); F20 fast-task spawn failure; F22 lease regime receipt-only.

### Next iteration (003) expectations
ONE surgical edit set — the five text sites in blocking 1 — choose int-epoch or the loader-branch mechanism and make the stated reason match. NO redesign. Iteration 003 is the LAST before escalation to Leader.

---
*Tracking: .agents/approver/rag-health-probe-engine-migration-tracking.md — iterations 001-002, 2026-12-21*
