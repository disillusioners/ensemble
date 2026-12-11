# Approach Comparison — RAM-guard admission reservation fix

Date: 2026-12-10 (UTC) · Worktree `agents-ensemble-wt-ram-gate-reservation` @ `c113e00cd` · Companion to `architecture-recommendation.md`

Method: competitive fan-out, Standard Design — three workers, **same skill** (`resilience-design`), **one approach each**; comparison and synthesis by the architect after total fan-in (3/3 reports, all citations spot-checked against the tree).

| Node | Approach | Worker instance |
|---|---|---|
| A | Measured-based admission gate (projection removed from the gate; ceiling kept only as `MemoryMax`) | `architect-worker-ram-measured-admission` (c9dea3fe-855a-48aa-aa15-171ac6812dac) |
| B | Bounded projection (per-exec reserve cap ≤ fleet_limit / MAX_CONCURRENT + shell headroom carve-out) | `architect-worker-ram-bounded-projection` (997cb5d3-7365-4928-8417-1bf60be4cd93) |
| C | Investigigator's measured + bounded margin / `effective_reserved` | `architect-worker-ram-bounded-margin` (4cbe8634-d2ec-4ca6-89c2-8aab1fbbcc77) |

---

## 1. Five-axis matrix

| Approach | Complexity | Scalability | Maintainability | Risk | Cost | Recommendation |
|---|---|---|---|---|---|---|
| **A — measured gate + re-base** | **Med-High.** Ledger rewrite keyed by `tracking_id`, `A_base = A + Σ measured_rss` re-base, unmeasured budget + TTL + in-flight max, admission-mode enum, admission-time targeted `/proc` re-sample of unsampled records; **supersedes** the pinned contract `test_the_live_usage_is_not_added_back` and redefines refusal `limit_bytes`. | **Med.** One targeted `/proc` read per admission on top of the lock-serialized path; O(registry) sums. | **Med-Low.** Changes the meaning of the fleet budget and of a published envelope field; runbook rewrite (`docs/runbooks/ram-guard-and-unit-bounds.md`); one pin deliberately retired. | **Med.** Loosens the effective measured cap from ≈3.5 GiB to ≈5.6 GiB on a host with 15 kernel OOM events since Dec 1; grants the full 4 GiB ceiling regardless of remaining budget (higher aggregate `MemoryMax` exposure under pressure); 8-deep burst. | **Low-Med.** No infra; one patch; env-only rollback via a 3-value mode enum. | **Not as-is.** Harvest the unmeasured-exposure cap (`U`) and the in-flight TTL + counter. |
| **B — flat reserve cap + shell pool** | **Low.** Smallest diff: `reserve_i = min(ceiling_i, 1.5 GiB)` against the existing ledger; three new knobs. | **Med.** Hard structural ceiling of ~4 concurrent executions per fleet on this host (the 5th is refused whatever the first four use). | **Med.** A "shell pool" knob that no execution can ever draw from (every request is 4 GiB on this host) — a misleading knob is a maintenance trap. | **Low-Med.** Still a projection disconnected from measurement; no measured anchoring; over-refuses under light load, under-counts under heavy load (1.5 GiB paper for a 4 GiB execution). | **Low.** | **Reject.** Fails the constraint's second disjunct: the remaining projection is bounded neither by measured usage nor by a headroom floor that guarantees a shell can start. |
| **C — measured-anchored, registry-derived reservations (corrected)** | **Med.** `reservation_i = clamp(measured + M, F, min(ceiling, RC))`; entries by `tracking_id`; per-tick reconciliation; 6 files + pinned key sets. No re-base, no mode enum, no new sampling work. | **High.** O(N_live) arithmetic per tick (N ≈ tens); no new threads, reads, or polling. | **Med.** One conceptual rule ("reservations are measured-anchored; ceilings are static"); every existing contract kept green, including the no-add-back pin and the `budget.py:92-102` ruling. | **Med.** Provisional paper can transiently saturate (labelled + self-healing); conservative double-charge; reserve-cap under-count compensated by the fraction term. | **Low.** No infra; ~2 new + 3 extended unit files; one patch. | **Recommend** — with A's `U` cap and TTL folded in (the design in `architecture-recommendation.md`). |

**Dominant axis: Risk.** All three satisfy (a)–(d) in their own reports; they separate on what each *loosens*. C loosens nothing that exists — the fleet formula, the ceiling semantics, the kill lane, and two pinned contracts stay byte-identical — while changing the one thing that was wrong (the reservation pretending to be the ceiling). A buys ≈2× measured capacity by re-basing the limit; that is a real benefit but a loosening an OOM-prone host has not earned yet, and it retires a pin. B is cheap and still wrong in kind.

---

## 2. Required-properties scorecard (merged; each row is the analyst's own verdict, cross-checked)

| Property | A | B | C |
|---|---|---|---|
| (a) projection cannot exhaust the fleet by itself | PASS — only `P + I` terms, capped at `L − floor` and `U`; 5 s TTL | PASS by construction (`Σ reserve ≤ fleet_limit`) — **but** refuses on projection alone (exec #5) | PASS (bounded) — paper ≤ `F` unsampled, ≤ `min(measured + M, RC)` sampled, aggregate provisional ≤ `min(U, L − F)` |
| (b) genuine exec admitted on the operator host | PASS — 1–8 admitted; 9th in the same tick refused | PASS — 4 admitted; 5th refused | PASS — 1–8 admitted; the 9th refused only on margins/provisional |
| (c) envelope truth | PASS — `budget-exhausted` only on measured shortage | PASS — reason split + `budget_kind` | PASS — reason split; `reservation_bytes` mirrors `snapshot.py:76`'s `reservation_bytes`/`usage_bytes` duality |
| (d) timestamp | PASS — `ts` + `ts_iso` in `ENVELOPE_KEYS` | PASS | PASS |

Architect's note on (a): read literally ("never refuses on a projection"), no gated design satisfies it — A's own table refuses the 9th fresh execution, B the 5th, C the 9th. The brief's constraint resolves the ambiguity ("bounded by measured usage or by a headroom floor"), and all three are scored against that reading.

---

## 3. What each approach got right — and what the synthesis took

| Taken into the recommendation | From | Why |
|---|---|---|
| Ledger entry minted **at admit()** keyed by `tracking_id`/`reservation_id`; release by id, never by amount | A, C | Dissolves all three register-failure shapes and the `release()` amount-mismatch class structurally. |
| `reservation_i = clamp(measured + M, F, min(ceiling, RC))`; `lane.reserved_bytes` **re-derived** from the registry each tick | C | Self-healing ledger; no drift can outlive a tick; keeps `fleet_budget_bytes` a pure function (pin stays green). |
| Reserve cap `RC` + validator `fleet_hard_cap ≥ 2 × reserve_cap` (operand = reserve cap, **not** the 4 GiB ceiling cap) | C | Validating against the ceiling cap would abort boot on today's defaults (6 < 8). |
| Unmeasured-exposure cap `U` (default 2 GiB) bounding fresh executions per tick | A | C alone admits up to ~21 unsampled executions in one tick (each 256 MiB of paper, each with a multi-GiB `MemoryMax`); `U` bounds the burst to 8. |
| In-flight TTL (5 s) + `ram_budget_inflight_reclaimed` counter | A | Safety net for an entry whose release never ran; cannot touch a registered record. |
| `ts` + `ts_iso`, `reservation_bytes`, `measured_bytes`, `admission_floor_bytes`, `budget_kind`; `rearm_threshold_bytes = 0` on refusals; `containment:"none"` on budget refusals | all three (unanimous) | — |
| Gate-only kill-switch, **default ON**; master `ENSEMBLE_RAM_GUARD` unchanged | A (enum), C (boolean) | The lane is already default-ON in v0.32.48; a default-OFF switch would no-op the fix. The synthesis takes C's simpler boolean. |
| No migrations; in-memory ledger; additive snapshot fields | all three (unanimous, confirmed independently) | — |

| Not taken | From | Why |
|---|---|---|
| Re-base `A_base = A + Σ measured_rss` | A | Supersedes `test_the_live_usage_is_not_added_back` (`tests/unit/services/test_ram_guard_budget.py:141-176`), redefines `limit_bytes`, and loosens the measured cap on an OOM-prone host. Deferred — revisit after soak. |
| Admission-mode enum `measured \| projection \| off` | A | `projection` re-introduces the starvation as a "rollback"; a boolean gate (OFF = v0.31.68 posture) is the only rollback that makes sense. |
| Admission-time targeted `/proc` re-sample of unsampled records | A | Extra per-admission work for a window the provisional `F` and `U` already bound. |
| Static reserve cap 1.5 GiB + shell pool | B | Projection-only refusals; the shell pool is unreachable under `ceiling.py:109-110`. |
| `effective_reserved = Σ grants − Σ measured` (the literal one-liner) | C (rejected by its own analyst) | Rewards growth with budget — unsafe. |
| Moving admission under `bash.py:1676`'s `instance_id is not None` gate | C | Would also skip the containment decision and `MemoryMax` for instance-less spawns; the ledger-first release closes the leak without narrowing protection. |

---

## 4. Deduplicated findings (kept: highest severity + most specific variant)

- ** 🔴 (A) Strict readers of refusal `limit_bytes`.** No consumer found in `frontend/src` or docs by any analyst; the synthesis keeps `limit_bytes` semantics unchanged (granted ceiling, 0 on refusal) so the audit is moot for v0.32.49. Confirm on the deployed reader at staging.
- **🟡 (all) Burst exposure in the 1 Hz gap.** `Σ MemoryMax` can exceed `L` under every approach (already true today). Kept: bounded per unit by the kernel, in count by `U`, in time by the ladder; honest number in `architecture-recommendation.md` §9.2.
- **🟡 (C) Falling-`A` double-count makes the gate conservative** — refusals fire earlier than strictly necessary, never later. Kept as the explicit conservative bias (§9.4).
- **🟢 (B) `ENVELOPE_KEYS` count.** B reported 31 keys; the tuple at `errors.py:42-77` has **30** (24 original + `containment`, `unit`, `ceiling_source`, `budget` + `capability`, `message`). 30 → 36 with the six new keys. B also cited `RamGuardConfig` at `config.py:1510`; the class starts at `:1451`.
- **🟢 (A) Citation fix adopted:** guard-off `"none"` is `spawn.py:899-902`, not `guard.py:902`.

---

## 5. Anomalies observed during the fan-out

None requiring escalation: all three workers loaded the skill (`Skill loaded: resilience-design` first line, 3/3), reported within the line budget, and their citations held under spot-check apart from the two 🟢 drifts above.


---

## 6. Follow-up Q1 — aggregate ceiling bound (2026-12-10)

Question: under corrected C, Σ granted `MemoryMax` ceilings can exceed L (≈ 32 GiB for one 8-fresh burst vs L = 5.88 GiB); today's static ledger bounds Σ ceilings ≤ L by construction. Accept, or bound?

Two follow-up analyses (same skill, different lens): `architect-worker-ram-bounded-margin` (4cbe8634, candidate-bound algebra) and `architect-worker-ram-measured-admission` (c9dea3fe, OOM-mechanics adjudication).

**Facts both established (tree-verified by the architect):**

| Fact | Evidence |
|---|---|
| Today's static ledger: Σ ceilings ≤ L by construction | `budget.py:356-394` (grant = ceiling; `fleet_remaining = L − Σ reserved`) |
| **No fleet-aggregate trigger exists** — the ladder is strictly per-record | `_run_ladder(self, record)` `guard.py:1540`; breach per record `_sample_record` `guard.py:1169`; `effective_threshold_bytes = rearm_threshold_bytes or ceiling_bytes` `verdict.py:241-243` |
| A unit filling its `MemoryMax` is a cgroup-scoped OOM; the daemon is in a sibling cgroup | `OOMPolicy=stop`, `linux_cgroup.py:424-427`; `memory.oom.group` unavailable on this systemd, `investigation.md:576-599` |
| N units filling simultaneously exhaust the host; global OOM can select the daemon | no `OOMScoreAdjust` protection found in tree |
| Under corrected C, global OOM precedes ladder action for sustained multi-execution growth | 8 execs at 1.19 GiB/s ⇒ ≈ 9.5 GiB in 1 s (before the first sample); at 341 MiB/s ⇒ OOM ≈ 3.4 s vs first breach ≈ 13.2 s (`investigation.md:202`, `:210`, `:214`) |
| v0.31.68 baseline: no aggregate bound, tracked mode, ≈ 8.17 GiB legacy boot ceiling, no kernel caps; the Dec-7 global OOM was an uncontained fleet | `investigation.md:90`, `:333` |

**Candidate bounds — both analysts' verdicts converged:**

| Candidate | Starvation | Residual host-OOM | Verdict |
|---|---|---|---|
| Σ ceilings ≤ k×L, refuse on exceed (k = 2) | 4th execution refused for whole lifetimes (ceilings never shrink) | reachable (11.76 > headroom 7.3 GiB) | reject |
| Ceiling scaled by a ceiling budget | same class | same | reject |
| Headroom-charged unrealized potential (CB = A − D − R) | 2 full-size concurrent, relief only via growth/exit | none (proof: Σ ceilings ≤ A₀ − D − R) | safe, but it is today's count with healthier ceilings — projection starvation |
| Lower default derived ceiling (1–2 GiB) | none | partial | kernel-terminates legitimate heavy jobs; opt-in explicit ceilings already exist |
| Measured-credit ceiling budget + NEW fleet-aggregate kill trigger | none | 1 s stress-rate gap remains | new kill path needs a soak; not patch scope |
| Accept, no bound (U cap + count bound) | none | the §9.2 exposure | — |

**Analysts' recommendations:** A-analyst → headroom-charged unrealized-potential bound ("needs a bound"); C-analyst → measured-credit + fleet-aggregate trigger.

**Decision (leader, 2026-12-10):** **accept the trade-off; no Σ-ceiling bound.** Grounds: the operator's contract forbids projection-driven starvation; v0.31.68 had no aggregate bound and corrected C is strictly safer than that baseline; the demanded OOM protection is the per-record measured guard, which stays intact. Recorded in `architecture-recommendation-v2.md` §9.2 and §9.5 (v2 supersedes v1, whose §9.2 wrongly cited a "measured aggregate ladder").

**Count bound that still holds under the decision:** every live execution holds ≥ F and admission requires `R_fleet + F ≤ L` ⇒ ≤ ⌊L/F⌋ = 23 live executions fleet-wide (≤ 17 per lane) and ≤ U/F = 8 fresh per tick. Σ ceilings ≤ 23 × 4 GiB — bounded in count, not in magnitude.
