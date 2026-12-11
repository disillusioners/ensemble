# Architecture Recommendation — RAM-guard admission: measured-anchored reservations, static ceilings

Date: 2026-12-10 (UTC)
**Version: v3 (amended) — supersedes `architecture-recommendation-v2.md`, which superseded v1 (same date).**
v3 changes (tester finding): **§3.3, two rows corrected.** The fleet-limit arithmetic in the "genuine shortage" row and the "one exec grows to 3 GiB" row ignored the headroom term `A − D − R` (`budget.py:278-281`), which binds in both: **L = 1.8 GiB** (was 2.58) and **L = 2.2 GiB** (was 2.82). Outcomes, reasons and the §9.5 decision record are unchanged.
v2 changes (retained): §0 records the accepted aggregate-ceiling trade-off; §1 adds correction C8 (no fleet-aggregate trigger exists); §9.2 rewritten (v1's "measured aggregate ladder" / "already true today" were false); §9.5 decision record; §10 count-bound property test; §11 OOM watch item; §13 corrected risk statement.

Worktree: `/Users/nguyenminhkha/All/Code/opensource-projects/agents-ensemble-wt-ram-gate-reservation`
Branch / commit: `fix/ram-gate-reservation` @ `c113e00cd14cbf69139633d2778f3ee3b7949b9f` (= remote v0.32.48)
Status: **Complete** — design only; no source edits, no commits.
Analysts: `architect-worker-ram-measured-admission` (c9dea3fe, Approach A) · `architect-worker-ram-bounded-projection` (997cb5d3, Approach B) · `architect-worker-ram-bounded-margin` (4cbe8634, Approach C) — all `resilience-design`; A and C re-dispatched for the Q1 aggregate-ceiling follow-up.
Companion: `approach-comparison.md` (same directory) — the 5-axis competitive comparison and the Q1 follow-up record.

---

## 0. Recommendation in one screen

**Adopt Approach C in its corrected form (measured-anchored, registry-derived reservations), folding in two elements from Approach A (an unmeasured-exposure cap and an in-flight TTL safety net).**

One rule replaces the static grant:

> **The per-exec ceiling (`MemoryMax`, the kill threshold) is computed once at admission and never moves. The ledger reservation is NOT the ceiling — it is re-derived every tick from what the execution actually measures: `clamp(measured + M, F, min(ceiling, RC))`, with a fresh execution holding only `F` (256 MiB) until its first sample.**

**Accepted trade-off (leader decision, Q1 — recorded in §9.2 and §9.5):** the fleet's Σ kernel `MemoryMax` is **no longer bounded by `L`** (the static ledger bounded it by construction). **No separate aggregate-ceiling bound is added.** What remains bounded is the *count* (≤ ⌊L/F⌋ live executions, ≤ U/F fresh per tick) and each unit's cap; the residual host-OOM exposure is the v0.31.68 baseline's own risk class, narrowed.

Consequences on the operator host (12.2 GB total, ≈9.8 GB available, D 1.3–3.0 GB):

| | v0.32.48 (today) | v0.32.49 (this fix, defaults) |
|---|---|---|
| Fleet limit L | 5.5–5.9 GiB (the 0.60 fraction binds; the 6 GiB hard cap never does here) | unchanged |
| 1st exec, same instance lane | ceiling 4 GiB | ceiling 4 GiB |
| 2nd exec, same lane | ceiling **0.1–0.4 GiB** or refused | ceiling **4 GiB** |
| 3rd exec (cross-lane in the brief's envelope) | **refused** `budget-exhausted` | **admitted** (3.9 GiB ceiling) |
| Fresh (unsampled) execs admitted in one tick | ≤2 | 8 (unmeasured cap 2 GiB / 256 MiB each) |
| Live execs (steady state) | ≤2 | ≤ ⌊L/F⌋ = 23 fleet-wide, ≤ 17 per lane |
| Steady state, 8 execs × 300 MiB | impossible | admitted; the 9th refused `budget-reservation-saturated` (paper = 2.4 GiB measured + 8 × 256 MiB margin) |
| Σ kernel `MemoryMax` of live execs | ≤ L by construction | **≤ 23 × 4 GiB; ≈ 32 GiB for one 8-fresh burst** — accepted, §9.5 |
| Genuinely short host (A = 2 GiB, D = 2.8 GiB) | refused `budget-exhausted` | **unchanged** — refused `budget-exhausted` |
| Refusal on projection | labelled `budget-exhausted`, `containment:"unavailable"`, no timestamp | `budget-reservation-saturated`, `containment:"none"`, `ts`/`ts_iso` + 4 budget-truth keys |
| Leaked grant (register None / raise / never called) | stranded until daemon restart | released by `release_grant(reservation_id)`; TTL safety net + counter |

Why not the others (details in `approach-comparison.md`): **B** caps the static reservation at 1.5 GiB but still refuses on projection alone (exec #5) and its "shell pool" is dead code because `ceiling.py` makes every request 4 GiB on this host. **A** is correct in spirit but re-bases the fleet limit on `A + Σ measured` — it supersedes the pinned contract `test_the_live_usage_is_not_added_back` (`tests/unit/services/test_ram_guard_budget.py:141-176`), changes `limit_bytes` semantics, and loosens the measured cap from ≈3.5 GiB to ≈5.6 GiB on a host with 15 kernel OOM events since Dec 1. That loosening is not needed to satisfy the operator contract, so it is deferred (§12.3).

Confidence: **Medium-High.** The assumption that would flip a tuning decision: if ≥8 concurrent bash execs of ≥300 MiB are the *norm* on this host, the default margin `M = 256 MiB` saturates the paper budget at the 9th — set `RAM_GUARD_RESERVE_MARGIN_BYTES=134217728` (128 MiB), which admits ≥10 (§3.3, Decision D1).

---

## 1. Root cause — verified, with corrections to the brief

All three analysts independently re-verified the arithmetic at `c113e00cd`; citations below are tree-checked by me as well.

| # | Brief's claim | Verdict |
|---|---|---|
| 1 | Fleet limit `max(0, min(0.60·A, A−D−512MiB, 6GiB))` at `budget.py:276-284`; defaults `budget.py:199-203`; knobs `config.py:1672-1708` | ✅ verified |
| 2 | Requested ceiling `clamp(0.50·A, 256MiB, 4GiB)` at `ceiling.py:109-110` ⇒ 4 GiB on this host | ✅ verified |
| 3 | `ceiling_i = min(requested, lane_remaining, fleet_remaining)` `budget.py:356-358`; floor refusal `:363`; **static reservation = ceiling** `:390-394`; `fleet_reserved = Σ live grants` `:319-323`/`:223-230` | ✅ verified |
| 4 | Refusal labelled `budget-exhausted` (`budget.py:365-388`, `reasons.py:72`), logged "admission REFUSED … never started" (`guard.py:773-779`) | ✅ verified |
| 5 | `PreparedSpawn.containment` defaults to `unavailable` (`spawn.py:743`); `rearm_threshold_bytes` is a copy of the ceiling (`errors.py:285`), `killed_at` is `None` (`:300`); no timestamp key in `ENVELOPE_KEYS` (`errors.py:42-77`, 30 keys) | ✅ verified |
| 6 | Leaks: admission precedes register (`spawn.py:905`, `bash.py:1603` → `:1697`); `register()` returns `None` with no record (`guard.py:876-881`, `:919-920`); bash discards the result (`bash.py:1697`); `_ram_lane_release` returns `False` when no record exists and deliberately leaves never-sampled records alone (`bash.py:1197-1207`, `guard.py:1034-1037`); registration gated on `instance_id is not None and proc is not None` (`bash.py:1676`) while admission is unconditional (`:1603`); sweep is registry-only (`guard.py:1411-1433`) | ✅ verified |
| 7 | Hygiene: two `MemAvailable` reads per admission (`guard.py:719` inside `resolve_execution_ceiling`, `:759` in `admit`); limit derived outside the lock (`budget.py:309-314` vs `:317`); `release()` amount-matching (`budget.py:419-432`); `admit()` lacks an `_enabled` check (`guard.py:727-788`) | ✅ verified |

**Corrections (the brief is wrong or imprecise on these):**

- **C1 — "guard-off emits `"none"` at `guard.py:902`"** → it is **`spawn.py:899-902`** (`if guard is None: return PreparedSpawn(admitted=True, containment="none")`). The precedent stands; the file did not.
- **C2 — the same-lane shape is worse than stated.** Lanes are **per instance** (`lane_key = instance_id or "daemon"`, `guard.py:746`) with `lane_limit = 0.75 × fleet_limit` (`budget.py:286-288`). On this host `lane_limit ≈ 4.1–4.4 GiB`; after one 4 GiB grant the lane has **0.1–0.4 GiB** left, so the *second* exec in the same instance is either refused (`< 256 MiB`) or granted a **0.4 GiB `MemoryMax`** — a legitimate heavy job is then kernel-OOM-killed by its own unit instead of refused. The brief's `grant2 = 1.85 GB` is the **cross-lane** number (a different instance's fresh lane).
- **C3 — "the 6 GiB hard cap is what blocks two full executions"**: true on *no* host can two full grants fit (2 × 4 GiB > 6 GiB), but **on this host the 0.60 fraction term binds** (5.5–5.9 GiB < 6 GiB). Raising the hard cap would not change anything here — consistent with the "do not raise the limit" constraint, and it is why the fix must change the reservation, not the limit.
- **C4 — the "Option C" one-liner does not exist in `investigation.md`** (grep for `effective_reserved`, `bounded margin`, `reserve cap`, `validator`: no relevant hits). As literally stated — `effective_reserved = Σ grants − Σ measured(live)` — it is **unsafe**: a live execution that grows *frees* paper budget while consuming real memory. It is rejected in §12.1; the corrected form is what this document specifies.
- **C5 — a design ruling already exists against a moving budget.** `budget.py:92-102`: *"A growable (runtime-throttled) budget was rejected: it would move the kill threshold under a running command and would collide with the OVERCOUNTED re-arm's ratchet. The measured consumption is still REPORTED … it is not a second gate."* This design **honours** that ruling rather than reversing it: nothing that feeds a kill threshold moves (§9.3). What changes is that the *ledger* stops pretending to be the ceiling.
- **C6 — `BudgetLedger.reset()` having zero callers is documented-by-design** (`budget.py:181-185`: the ledger is in-memory and dies with the daemon), not a latent bug. The leak is exclusively the three register-failure shapes.
- **C7 — property (a), read literally, is not achievable by any gated design.** Any admission gate that bounds unsampled executions must refuse *someone* when enough of them are in flight; v0.31.68 (no gate) is the only posture where a projection never refuses. All three approaches therefore **bound** the projection and label the residual refusal honestly; (a) is scored PASS in that bounded sense (§3.4).
- **C8 — the "measured-usage guard" is per-record only; there is NO fleet-aggregate trigger.** `_run_ladder(self, record)` (`guard.py:1540`) is single-record; breach is evaluated per record in `_sample_record` (`guard.py:1169`); `effective_threshold_bytes = rearm_threshold_bytes or ceiling_bytes` (`verdict.py:241-243`) is the record's own threshold. Nothing terminates a record because Σ measured exceeded L. Fleet-level protection is **admission-only** — under the static ledger and under this design alike. (Consequence: the aggregate-ceiling exposure in §9.2 is real and is an accepted trade-off, §9.5.)

---

## 2. Design principle — two quantities with different lifetimes

```mermaid
flowchart TD
    A[bash.exec requests spawn] --> B[admit: ONE MemAvailable read]
    B --> C{ceiling_i >= F\nand unmeasured <= U?}
    C -- no --> R[REFUSE: typed reason,\ncontainment none, ts]
    C -- yes --> G[ceiling_i = min requested, lane_rem, fleet_rem\nFIXED for the execution's life = MemoryMax]
    G --> I[in-flight ledger entry: reservation = F]
    I --> S{register}
    S -- ok --> W[registry record: reservation re-derived each tick\nclamp measured + M, F, min ceiling, RC]
    S -- None / raise / never --> L[release_grant reservation_id in bash finally]
    I -. age > TTL, no record .-> T[reclaim + counter]
    W --> K[kill lane: per-record ceiling + rearm ratchet UNCHANGED]
```

| Quantity | What it is | Lifetime | Who reads it |
|---|---|---|---|
| `ceiling_i` | the granted per-exec ceiling = kernel `MemoryMax` = the record's `ceiling_bytes` | computed once at admission, **never moves** | the enforcer, the per-record ladder, `compute_rearm_threshold` (`verdict.py:390-404`) |
| `reservation_i` | ledger **paper** against the fleet/lane budget | **re-derived every tick** from the registry; never accumulated | the admission gate only (no kill-path reader — verified: every `reserved_bytes` reader in `guard.py` is an admit/register/release/state-snapshot site, `:617-650`, `:811`, `:864-945`, `:1001-1022`, `:1776`) |

This separation is the whole fix. The static reservation was defensible only while it equalled a *small* ceiling; with a 4 GiB ceiling it became a worst-case projection that no fleet can carry.

---

## 3. Admission algebra

### 3.1 Constants

| Symbol | Name (home) | Default | Meaning |
|---|---|---|---|
| `F` | `ceiling_floor_bytes` (existing knob, `config.py` D2 block) | 256 MiB | admission floor **and** the provisional reservation of an execution with no sample yet |
| `M` | `reserve_margin_bytes` (**new knob**, `budget.py` default + `config.py` field) | 256 MiB | growth margin carried by a *sampled* execution (covers inter-sample growth paper) |
| `RC` | `reserve_cap_bytes` (**new knob**) | 2 GiB | per-execution **ledger** cap — never `MemoryMax` |
| `U` | `unmeasured_budget_bytes` (**new knob**) | 2 GiB | cap on the total provisional paper (in-flight + registered-unsampled) |
| `TTL` | `RAM_GUARD_INFLIGHT_TTL_S` (**new module constant**, not a knob — DQ7 house rule) | 5.0 s | safety net for an admitted entry that never registers |
| `L`, `lane_limit` | unchanged | `max(0, min(0.60·A, A−D−R, 6 GiB))`, `0.75·L` | **formula and inputs unchanged — no re-base** |

### 3.2 Pseudocode

```python
# budget.py — BudgetLedger (rewritten around per-execution entries)
def reservation_of(item):                       # item = in-flight entry | registry record
    if item.is_inflight or item.samples == 0:   # nothing measured yet ⇒ provisional paper only
        return min(F, item.ceiling_bytes)
    return clamp(item.last_total_bytes + M, F, min(item.ceiling_bytes, RC))

def admit(*, lane_key, requested, available, daemon_anon, reserve):
    with self._lock:                            # the limit is derived INSIDE the lock
        L         = fleet_budget_bytes(available, daemon_anon, reserve)      # unchanged
        lane_lim  = lane_budget_bytes(L)                                     # unchanged
        if any lane is unknown: return refuse(REASON_BUDGET_INCONSISTENT)
        self._expire_inflight(now)               # age > TTL and no record ⇒ drop + counter
        inflight  = self._inflight_entries()     # admitted, not yet registered
        R_lane    = sum(reservation_of(x) for x in records(lane_key) + inflight(lane_key))
        R_fleet   = sum(reservation_of(x) for x in records(all)     + inflight(all))
        provisional = sum(reservation_of(x) for x in (records(samples == 0) + inflight))
        measured  = sum(r.last_total_bytes for r in records(samples > 0))     # guard.py:589-599 field
        ceiling_i = min(requested, lane_lim - R_lane, L - R_fleet)
        if ceiling_i < F:
            genuinely_short = (measured + F > L)            # the MEASURED term alone refuses
            return refuse(REASON_BUDGET_EXHAUSTED if genuinely_short
                          else REASON_BUDGET_RESERVATION_SATURATED)
        if provisional + F > min(U, L - F):                 # unmeasured-exposure cap
            return refuse(REASON_BUDGET_RESERVATION_SATURATED)
        self._inflight[reservation_id] = Entry(lane_key, ceiling_i, admitted_at=now)
        return AdmissionResult(admitted=True, ceiling_bytes=ceiling_i,
                               reserved_bytes=min(F, ceiling_i), budget=snapshot(...))

def release_grant(reservation_id) -> bool:      # idempotent; needs NO registry record
    with self._lock: return self._inflight.pop(reservation_id, None) is not None

# guard.py — _tick_once, after sampling (1 Hz)
def reconcile():
    for id, e in list(ledger._inflight):
        if registry.has(id):        ledger._inflight.pop(id)          # hand-off to the record
        elif e.age > TTL:           ledger._inflight.pop(id); counter("ram_budget_inflight_reclaimed")
    for lane in lanes:              # the ledger is DERIVED from the registry, never accumulated
        lane.reserved_bytes = sum(reservation_of(x) for x in records(lane) + inflight(lane))
```

What is deliberately **unchanged**: `ceiling_i = min(requested, lane_remaining, fleet_remaining)` (the D3 shape, `budget.py:356-358`), the floor refusal (`:363`), the fleet formula (`:276-284`), the lane fraction (`:286-288`), the fail-closed inconsistent-lane refusal (`:324-348`), `resolve_execution_ceiling` (`ceiling.py:94-123`), and the entire kill lane. There is **no** additional term bounding Σ ceilings (§9.5).

### 3.3 Worked numbers — operator host (A₀ = 9.8 GiB, D = 2.0 GiB, R = 0.5 GiB, defaults F = M = 256 MiB, RC = 2 GiB, U = 2 GiB)

Fleet limit in every row is the full formula `L = max(0, min(0.60·A, A − D − R, 6 GiB))` with `A = A₀ − Σ measured` (`budget.py:276-284`). At light load the 0.60 fraction term binds (L = 5.88 GiB, lane_limit = 4.41 GiB); once measured usage is heavy the **headroom term `A − D − R` binds** (the two shortage rows below).

| Step | Provisional paper | Measured | R_fleet | Granted ceiling | Outcome |
|---|---|---|---|---|---|
| exec 1 (same lane) | 0 | 0 | 0 | min(4, 4.41, 5.88) = **4 GiB** | ADMIT |
| exec 2 (same lane, same tick) | 0.25 | 0 | 0.25 | min(4, 4.16, 5.63) = **4 GiB** | ADMIT (today: 0.41 GiB or refused) |
| exec 3 (any lane) | 0.50 | 0 | 0.50 | min(4, 3.91, 5.38) = **3.91 GiB** | ADMIT (today: refused `budget-exhausted`) |
| … exec 8 (same tick) | 1.75 | 0 | 1.75 | min(4, 2.66, 4.13) = **2.66 GiB** | ADMIT — unmeasured cap reached (P + F = 2.0 = U) |
| exec 9 (same tick) | 2.0 | 0 | 2.0 | — | REFUSE `budget-reservation-saturated` (`budget_kind=projection`) — transient, ≤ 1 tick |
| after first samples: exec 1–8 @ 300 MiB | 0 | 2.4 | 8 × 0.55 = 4.4 | A = 7.4 ⇒ L = min(4.44, 4.90, 6) = 4.44; same lane: 4.41 − 4.4 < F; fleet: 4.4 + 0.25 > 4.44 | REFUSE `budget-reservation-saturated` (margin paper) |
| same, with M = 128 MiB | 0 | 2.4 | 8 × 0.425 = 3.4 | min(4, 1.0, 1.04) = **1.0 GiB** | ADMIT |
| genuine shortage: measured 5.5 GiB | 0 | 5.5 | ≥ 5.5 | A = 4.3 ⇒ L = max(0, min(2.58, **1.8**, 6)) = **1.8 GiB** (headroom term `A − D − R` binds); measured + F = 5.75 > L | REFUSE `budget-exhausted` (`budget_kind=measured`) |
| starved host A = 2 GiB, D = 2.8 GiB | — | — | — | max(0, min(1.2, −1.3, 6)) = 0 | REFUSE `budget-exhausted` — **byte-identical to today** (`test_ram_guard_budget.py:93-110` stays green) |
| one exec grows to 3 GiB (others @ 300 MiB) | 0 | 5.1 | min(3.25, 2) = 2 + 7 × 0.55 = 5.85 | A = 4.7 ⇒ L = max(0, min(2.82, **2.2**, 6)) = **2.2 GiB** (headroom term binds); measured + F = 5.35 > L | REFUSE `budget-exhausted` — genuine; running execs keep their fixed ceilings |

Reading of row 6: with the default margin the paper budget is saturated at 8 concurrent 300 MiB executions in one instance. That is 4–8× today's capacity and exactly the contract's "8 live instances" shape, so the default ships conservative. Decision D1 (§13) is whether this host should run `M = 128 MiB`.

Reading of rows 1–3 together with §9.2: Σ kernel `MemoryMax` after row 5 is 27.7 GiB (same lane) / 32 GiB (cross-lane) against L = 5.88 GiB — the accepted trade-off.

### 3.4 Required-properties scorecard

| Property | Verdict | Proof |
|---|---|---|
| (a) A projection can never exhaust the fleet budget by itself | **PASS (bounded)** | Projection paper per execution is ≤ `min(F, ceiling)` when unsampled and ≤ `min(measured + M, RC)` once sampled; aggregate provisional paper ≤ `min(U, L − F)`; the gate refuses when `R_fleet + F > L`, so paper never consumes the last `F` of `L`. Live-execution count ≤ `⌊L/F⌋` (23 fleet-wide, 17 per lane) and ≤ `U/F` (8) fresh per tick. A projection-only refusal exists (rows 5–6) and is typed `budget-reservation-saturated`, transient, self-healing — see C7 for why literal impossibility is not a gated design. |
| (b) A genuine bash.exec is admitted on this host | **PASS** | Rows 1–3: the 2nd and 3rd executions are admitted with full ceilings; the measured term only refuses when Σ measured + F > L (rows 8–10). |
| (c) The envelope tells the truth | **PASS** | `budget-exhausted` is emitted **only** when `measured + F > L`; projection refusals carry the new `budget-reservation-saturated`; the envelope names `reservation_bytes` (paper) vs `measured_bytes` (samples) vs `admission_floor_bytes` vs `budget_kind`; budget refusals carry `containment:"none"`. |
| (d) Timestamp | **PASS** | `ts` (epoch float, the same shape as the spawn log's `"ts"`, `guard.py:1661-1686`) and `ts_iso` are in `ENVELOPE_KEYS`, so every refusal, kill and event payload is orderable. |

---

## 4. Exact change list

| File:site | Change |
|---|---|
| `daemon/services/ram_guard/budget.py:199-203` | Add defaults `reserve_margin_bytes = 268435456`, `reserve_cap_bytes = 2147483648`, `unmeasured_budget_bytes = 2147483648`; module constant `INFLIGHT_TTL_S = 5.0`; `REASON_BUDGET_RESERVATION_SATURATED` is defined in `reasons.py` (see below), imported like `REASON_BUDGET_EXHAUSTED` (`:116`) |
| `budget.py:205-230`, `:319-323`, `:390-394`, `:412-432` | Replace the per-lane amount stacks (`_grants: Dict[str, List[int]]`, `lane.reserved_bytes += ceiling_i`) with `_inflight: Dict[str, _InflightEntry]`; `lane.reserved_bytes` becomes a derived field written only by `reconcile()`; add `release_grant(reservation_id)`; delete amount-matching from `release()` |
| `budget.py:292-317` (`admit`) | New signature: `admit(*, lane_key, requested_ceiling_bytes, mem_available_bytes, daemon_anon_bytes, reserve_bytes, floor_bytes, registry_view)`; derive `fleet_budget_bytes`/`lane_budget_bytes` **inside** `with self._lock`; implement §3.2 |
| `budget.py:286-288`, `:276-284` | **No change** (formula and lane fraction) |
| `budget.py` (`BudgetSnapshot`) | Add `fleet_measured_bytes`, `fleet_unmeasured_bytes` (additive to `as_dict()`) |
| `daemon/services/ram_guard/guard.py:712-725`, `:759` | `resolve_execution_ceiling(available_bytes=…)` takes the one read; `admit()` reads `_available_bytes()` **once** and threads it to both the ceiling resolver and `budget.admit` |
| `guard.py:727-741` | `admit()`: `if not self._enabled:` return an admitted outcome with `reserved_bytes=0`, `containment="none"`, **no ledger entry** (mirrors `register()`'s disabled refusal at `:876-877` and the guard-off posture at `spawn.py:899-902`) |
| `guard.py:759-788` | Pass a registry view (records with `samples`, `last_total_bytes`, `ceiling_bytes`) into `budget.admit`; mint `reservation_id` (= `tracking_id` when non-empty, else `uuid4`); refusal log (`:773-779`) gains `fleet_limit, reserved, measured, unmeasured, floor` fields (level unchanged) |
| `guard.py:855-967` (`register`) | On success call `budget.release_grant(reservation_id)` so the in-flight entry hands off to the record (the record now owns the reservation); refusals unchanged |
| `guard.py:986-1022` | `_release_reservation_once` / `release_reservation` call `release_grant(reservation_id)` first (idempotent), then the existing record retire |
| `guard.py:1116-1152` (`_tick_once`) | Call `budget.reconcile(registry_view)` after sampling — the **1 Hz measurement tick**, not the 25-tick liveness sweep (`RAM_GUARD_SWEEP_EVERY_TICKS = 25`, `:135`; `_liveness_sweep` `:1411`) |
| `daemon/services/ram_guard/ceiling.py:94-123` | Optional `available_bytes` parameter (no behavioural change) |
| `daemon/services/ram_guard/spawn.py:743`, `:756`, `:905-919` | Budget refusal sets `containment="none"`; `PreparedSpawn` gains `reservation_id: str` and `reservation_bytes: int` (the provisional paper); `reserved_bytes` keeps meaning "the granted ceiling" for the record |
| `daemon/services/ram_guard/errors.py:42-77`, `:260-325` | `ENVELOPE_KEYS` += 6 keys (§5.1); `build_refusal_envelope` fills them; `:285` `rearm_threshold_bytes` → `0` on a refusal |
| `daemon/services/ram_guard/reasons.py:72`, `:87-111` | `REASON_BUDGET_RESERVATION_SATURATED = "budget-reservation-saturated"`, appended to `REASON_SET` after `REASON_KILL_FAILED` (`:110`); **not** added to the TRANSIENT/PERMANENT kill-lattice sets; `PRE_SPAWN_REFUSAL_REASONS` (`errors.py:240-246`, worker-reported) gains it |
| `daemon/tools/bash.py:1197-1207`, `:2128` | `_ram_lane_release(tracking_id, reservation_id)`: call `guard.release_grant(reservation_id)` **first and unconditionally**, then the existing record-conditional release |
| `bash.py:1054-1083` (`_ram_register_spawn`) | The `except` arm releases the grant before returning `None` |
| `bash.py:1603-1620` | Capture `prepared.reservation_id`; pass `containment=prepared.containment` (already does) so the `"none"` label flows through |
| `bash.py:1697-1712` | Pass `reserved_bytes=prepared.ceiling_bytes` (unchanged) and hand `reservation_id` to the lane release |
| `daemon/tools/proc_tools.py:≈1795` (proc lane, worker-reported) | Same release-on-failure treatment as bash — verify the proc lane's register path at landing |
| `daemon/config.py` (`RamGuardConfig`, class at `:1451`; D3 block `:1672-1708`) | 3 new INT knobs + 1 gate switch (§7); empty-string default map (`:1560-1573`) += the 3 ints; validator extension (`:1575-1589`) |
| `daemon/services/ram_guard/snapshot.py:70-80` | `ExecutionEntry.reservation_bytes` now carries the derived paper (was the static grant); `BudgetSnapshotDocument` gains the two fleet fields; `SNAPSHOT_SCHEMA_VERSION` unchanged |
| `daemon/services/ram_guard/verdict.py` | **No change** |
| `daemon/services/ram_guard/platform/*` | **No change** |

Not adopted (with reason): moving admission under the `instance_id is not None` gate at `bash.py:1676` (Approach C's shape-3 fix). Skipping admission would also skip the containment decision and `MemoryMax` for instance-less spawns; the leak is closed by the ledger-first release instead, with no change in protection scope.

---

## 5. Envelope schema, reason split, containment honesty

### 5.1 Keys

Insert **after `budget`** and before `capability` (keeps the 2026-12-08 D4 group contiguous; the 3-key prefix and the `message` tail stay in place — the house shape documented at `errors.py:70-76`):

```python
ENVELOPE_KEYS = ( ..., "containment", "unit", "ceiling_source", "budget",
    "ts", "ts_iso", "reservation_bytes", "measured_bytes",
    "admission_floor_bytes", "budget_kind",
    "capability", "message" )            # 30 → 36 keys
```

| Key | Type | Refusal | Kill / event |
|---|---|---|---|
| `ts` | float epoch | build time | breach time (or build time) |
| `ts_iso` | str, ISO-8601 UTC | same instant | same |
| `reservation_bytes` | int | `R_fleet` — Σ ledger paper incl. provisional, at decision time | the record's `reservation_bytes` |
| `measured_bytes` | int | Σ `last_total_bytes` over sampled live records | `observed_peak_bytes` of the record |
| `admission_floor_bytes` | int | `F` | `F` |
| `budget_kind` | `"measured"` \| `"projection"` \| `"inconsistent"` | which term produced the refusal | `"measured"` |

Pins and consumers:

- Runtime asserts `errors.py:199`, `:324` (`== ENVELOPE_KEYS`) and `:342` (`== EVENT_PAYLOAD_KEYS`, which composes as `ENVELOPE_KEYS + EVENT_ONLY_KEYS`, `:94`) — they keep passing once the tuple and the builders are updated **in the same commit**. Test pins to bump in the same commit: `tests/unit/services/test_ram_guard_errors.py` exact-tuple pin (worker-reported lines 64/102/108/170/188) — assert key **order**, never line numbers (content-anchored pins, per the testing blueprint).
- Additive keys are safe for consumers: the envelope's only readers are the agent-facing tool return (`bash.py:1620-1630`, `proc_tools.py`), the event bus `data` (unfiltered), and operator logs; the proc lane's `PROC_BREACH_KEYS` (`errors.py:387-397`, worker-reported) projects breach lines only. All three analysts grepped `frontend/src` and `docs/` and found **no strict parser** of the refusal JSON. The one semantic that must **not** change is `limit_bytes` (granted ceiling; `0` on a refusal) — this design keeps it, and the fleet limit is already visible in the `budget` block (`fleet_limit_bytes`, `budget.py:386-392`).

### 5.2 Reasons

| Predicate (evaluated in this order) | `reason` | `budget_kind` | `containment` | `rearm_threshold_bytes` |
|---|---|---|---|---|
| any lane `unknown` | `budget-inconsistent` (existing, `budget.py:121`) | `inconsistent` | `"none"` | `0` |
| `ceiling_i < F` **and** `measured + F > L` | `budget-exhausted` (existing, `reasons.py:72`) — **reserved for genuine measured shortage** | `measured` | `"none"` | `0` |
| `ceiling_i < F`, measured fits | `budget-reservation-saturated` (**new**) | `projection` | `"none"` | `0` |
| `provisional + F > min(U, L − F)` | `budget-reservation-saturated` | `projection` | `"none"` | `0` |
| enforcer `None` (existing `spawn.py:921-955`) | `containment-unavailable` (existing, `reasons.py:74`) | — | `"unavailable"` (truthful: a capability was required and is absent) | `0` |

- `containment:"none"` on a budget refusal is honest (nothing was armed) and already a legal value (`spawn.py:973-977` pinned set; guard-off emits it at `spawn.py:902`). `"unavailable"` is reserved for the enforcer-absent refusal, which is a different fact.
- `rearm_threshold_bytes = 0` on refusals means "no watch exists" — it stops being a copy of the zero ceiling (`errors.py:285`). Kill envelopes keep the real ratchet value (`verdict.py:15-18`).
- The new reason is appended (order-preserving) and must be added to `PRE_SPAWN_REFUSAL_REASONS` so the refusal keeps its pre-spawn classification.

---

## 6. Leak fixes and reconciliation

| Shape (today) | Fix |
|---|---|
| **register returns `None`** — leader gone (`guard.py:919-920`), disabled guard / missing ids (`:876-881`) | The grant exists as an **in-flight ledger entry keyed by `reservation_id`** from `admit()` on. `_ram_register_spawn` checks the result; on `None` it calls `guard.release_grant(reservation_id)` immediately; the `finally` (`bash.py:2128`) repeats it idempotently. |
| **register raises** (`bash.py:1077-1083` fail-open) | The `except` arm releases the grant before returning `None`. |
| **register never called** — `instance_id is None` or `proc is None` (`bash.py:1676`) while admission ran (`:1603`) | The `finally` calls `release_grant(reservation_id)` **before** the record-conditional `_ram_guard_release` — so a missing record no longer strands the grant. `reservation_id` is minted when `tracking_id` is empty (no `""` key collision). |
| **admit on a disabled guard** (`guard.py:727-788` has no `_enabled` check; `register` refuses disabled guards) | `admit()` short-circuits: admitted, `reserved_bytes=0`, no ledger entry. |
| **Never-registered entry whose release also never ran** | `reconcile()` drops in-flight entries older than `TTL` (5 s) that have no registry record, incrementing `ram_budget_inflight_reclaimed`. This is a safety net only: once the process is registered the **record** owns the reservation, so the TTL can never drop the paper of a live, watched execution. |
| **Ledger truth** | `lane.reserved_bytes` is **re-derived each tick** from `(records ∪ young in-flight)` — never accumulated — so no accounting drift can persist past one tick. `reset()` remains test-only by design (`budget.py:181-185`). |
| Double `MemAvailable` read (`guard.py:719`, `:759`) | One read, threaded. |
| Limit outside the lock (`budget.py:309-314` vs `:317`) | Derived inside `with self._lock`. |
| `release()` amount mismatch (`budget.py:419-432`) | Structurally gone: release is by `reservation_id`; amounts are never matched. |

---

## 7. Configuration, validation, kill-switch

House rules honoured: INT-only knobs, env tier `RAM_GUARD_*`, the yaml `ram_guard:` block stays comment-only (`config.py:1403-1409`), empty string binds the default (`:1560-1573`), inverted bounds are a boot abort and never clamped (`:1575-1589`).

| Env | Field | Default | Bounds |
|---|---|---|---|
| `RAM_GUARD_RESERVE_MARGIN_BYTES` | `reserve_margin_bytes` | 268435456 | `ge=0` |
| `RAM_GUARD_RESERVE_CAP_BYTES` | `reserve_cap_bytes` | 2147483648 | `ge=ceiling_floor_bytes` |
| `RAM_GUARD_UNMEASURED_BUDGET_BYTES` | `unmeasured_budget_bytes` | 2147483648 | `ge=ceiling_floor_bytes` |
| `RAM_GUARD_ADMISSION_GATE` | `admission_gate` | ON | OFF values `0/false/no/off` |

Validator — extend `_the_bounds_are_not_inverted` (`config.py:1575-1589`), each violation a `ValueError` boot abort:

```
ceiling_floor_bytes ≤ reserve_margin_bytes + ceiling_floor_bytes ≤ reserve_cap_bytes   # a margin never exceeds the cap
reserve_cap_bytes ≤ fleet_hard_cap_bytes // 2        # k = 2: two maximally-reserved executions fit the hard cap
ceiling_floor_bytes ≤ unmeasured_budget_bytes ≤ fleet_hard_cap_bytes
```

The validator's operand is the **reserve cap**, not the 4 GiB ceiling hard cap: validating `fleet_hard_cap ≥ 2 × ceiling_hard_cap` would make today's defaults (6 < 8) abort boot. The ceiling cap legitimately exceeds the ledger trust cap because the kernel enforces `MemoryMax` independently of the ledger. Defaults are valid: 6 GiB ≥ 2 × 2 GiB.

Kill-switch recommendation: **the "new gates default OFF" convention does not apply.** The admission lane is already default-ON in production (v0.32.48); a default-OFF switch would make the fix a no-op on every boot. Ship `RAM_GUARD_ADMISSION_GATE` default **ON**: OFF disables only the pre-spawn refusal (the v0.31.68 posture) while registration, measurement and the kill ladder stay armed — the surgical brake for exactly this regression class. The master `ENSEMBLE_RAM_GUARD` switch (`config.py:1416-1440`) is unchanged and remains the full no-op.

No knob is added for the aggregate-ceiling question: by decision (§9.5) there is no Σ-ceiling bound to configure. Operators who want a tighter fresh-execution cap tighten `U` (e.g. 1 GiB ⇒ 4 fresh executions per tick).

---

## 8. Failure-mode matrix

| Mode | Gate | `reason` | Envelope | Log | Recovery |
|---|---|---|---|---|---|
| Projection-only saturation (fresh/margin paper; measured fits) | REFUSE | `budget-reservation-saturated` | `budget_kind=projection`, `measured_bytes < L − F` | `admission REFUSED (… reason=budget-reservation-saturated …)` at today's level | Self-heals ≤ 1 tick as samples land; agent may retry |
| Measured shortage (`measured + F > L`) | REFUSE | `budget-exhausted` | `budget_kind=measured`, `measured_bytes` populated | same site, new fields | Live execs exit ⇒ measured drops; running execs keep fixed ceilings |
| Starved host (`L = 0`) | REFUSE | `budget-exhausted` | `measured_bytes` as sampled | same | Host memory frees — unchanged from today |
| Containment unknown (enforcer `None`) | REFUSE (unchanged) | `containment-unavailable` | `containment="unavailable"`, capability fields | existing | Capability fix; in-flight entry released at `spawn.py:938-942` |
| Ledger inconsistent | REFUSE, fail-closed (`budget.py:324-348`) | `budget-inconsistent` | `budget_kind=inconsistent`, `measured_bytes` null | ERROR | Cleared by reconciliation / lane retire |
| Leaked grant (any register shape) | **no gate effect after the fix** — released at register time | — | — | `ram_budget_inflight_reclaimed` only when the TTL net fires | Immediate (ledger-first release) or ≤ TTL |
| Live execs balloon between samples (accepted, §9.2) | **no gate action** — new admissions stop on measured pressure; running execs are each kernel-capped | n/a | n/a | `cgroup-oom-kill` per unit (`reasons.py:69`) if a unit fills its max | Per-unit kernel OOM + per-record ladder; **no fleet-aggregate trigger exists** |
| Admission gate OFF | no refusal | — | — | boot line `admission_gate=off` | Measure + kill stay armed |

---

## 9. Safety analysis

### 9.1 Why OOM protection cannot regress

The OOM protection is four things, and none of them changes: (1) the D2 ceiling derivation (`ceiling.py:94-123`); (2) the per-exec kernel `MemoryMax` = the granted ceiling, fixed at admission (`containment=require` is the default; `OOMPolicy=stop`, `linux_cgroup.py:424-427`); (3) the per-record measured kill ladder — trigger at `rearm-or-ceiling` (`verdict.py:241-243`), TERM → grace → KILL; (4) the fail-closed starved-host refusal (`L = 0 ⇒ refuse`). The fleet gate is an **admission backpressure** layer on top; this design makes it admit *more* on a healthy host and refuse *the same* on a genuinely short one. The fix does not loosen `L`, the fraction, or the ceiling clamp.

What the design does **not** preserve is the static ledger's aggregate-ceiling bound — that is the explicitly accepted trade-off in §9.2/§9.5, not an oversight.

### 9.2 The 1 Hz sampling gap and the aggregate-ceiling exposure

**Correction (v2).** v1 of this section stated that enforcement was "per unit by the kernel plus the measured aggregate ladder" and that `Σ MemoryMax` exceeding `L` was "already true today". Both statements were **false**. (1) No fleet-aggregate trigger exists: `_run_ladder(self, record)` (`guard.py:1540`) is single-record, breach is evaluated per record in `_sample_record` (`guard.py:1169`), and `effective_threshold_bytes` (`verdict.py:241-243`) is the record's own threshold. (2) Under the static ledger `Σ ceilings ≤ L` **by construction** (`budget.py:356-394`: grant = ceiling, `fleet_remaining = L − Σ reserved`).

**What bounds a fresh execution in the unsampled window:**

- **Count**: each fresh execution holds `F` of paper; the unmeasured cap admits at most `min(U, L − F) / F` = **8 fresh executions per tick** on this host (17 per lane without the cap — which is why the cap is adopted from Approach A). Steady state: every live execution holds ≥ `F` and admission requires `R_fleet + F ≤ L` ⇒ **≤ ⌊L/F⌋ = 23 live executions fleet-wide, ≤ ⌊lane_limit/F⌋ = 17 per lane** (both evaluated at the L in force at each admission).
- **Per unit**: every admitted execution carries `MemoryMax = ceiling_i` (≤ 4 GiB) from its first instruction — the kernel caps it regardless of sampling. A unit filling its max is a **cgroup-scoped** OOM (`OOMPolicy=stop`; `memory.oom.group` is unavailable on this systemd build, the kernel stops the offending process and systemd tears down the unit — `investigation.md:576-599`); the daemon is in a sibling cgroup, so a single overrun cannot reach it.
- **In time**: the per-record ladder acts at the next tick once a record crosses its own threshold (detect → SIGKILL up to ≈1.5 s, with +0.5–1.8 GiB overshoot at the measured 1,187.7 MiB/s stress rate — `investigation.md:214`).

**What is NOT bounded — the accepted trade-off.** Σ granted `MemoryMax` is bounded in *count* but not in *magnitude*: ≤ 23 × 4 GiB fleet-wide in the adversarial all-idle case; **≈ 32 GiB for one 8-fresh burst cross-lane (27.7 GiB same-lane)** against L = 5.88 GiB on a 12.2 GB host. Because each record's threshold is its own ceiling, N executions growing *toward* their caps cross no threshold until each individually arrives — so sustained simultaneous growth can exhaust the host before any ladder rung fires. Quantified (worker-measured rates): 8 executions at the stress rate (≈1.19 GiB/s each) reach ≈9.5 GiB inside one second — before the first sample; at 341 MiB/s each: host OOM ≈3.4 s vs first breach ≈13.2 s; at 100 MiB/s each: ≈11.6 s vs ≈41.5 s. No `OOMScoreAdjust` protection for the daemon was found in tree, so a global OOM can select it.

| | Static ledger (v0.32.48) | **Corrected C (v0.32.49)** | v0.31.68 baseline |
|---|---|---|---|
| Live executions | ≤ ⌊L / ceiling⌋ ≈ 1–2 | ≤ 23 fleet-wide (≤ 17/lane); ≤ 8 fresh/tick | unlimited |
| Per-exec cap | granted ceiling ≤ 4 GiB, kernel-enforced | granted ceiling ≤ 4 GiB, kernel-enforced | ≈8.17 GiB tracked threshold (≈0.7 × MemTotal), **no per-unit kernel cap** (tracked mode) |
| Σ ceilings | ≤ L by construction | ≤ 23 × 4 GiB; ≈ 32 GiB per 8-fresh burst | unbounded |
| Fleet protection | admission (static projection) | admission (measured-anchored) + U + reconciliation | none |
| Fleet-aggregate measured trigger | none | none | none |
| Refusals under light load | yes (the outage) | only on margins/provisional, typed + transient | none |

The exposure is therefore the **same class** as the v0.31.68 baseline (which had unlimited concurrency, a larger per-exec threshold and no kernel caps) and is **narrower** here on every axis. It is wider than v0.32.48's on exactly one axis — Σ ceilings — and that is the trade the operator's contract forces: bounding Σ ceilings means refusing executions on a worst-case projection, which is the outage.

Operators who want a tighter fresh-execution cap set `RAM_GUARD_UNMEASURED_BUDGET_BYTES=1073741824` (4 fresh executions per tick); that is a knob, not a design change.

### 9.3 OVERCOUNTED re-arm ratchet and the ladder

- `compute_rearm_threshold(previous, ceiling_bytes, shared_extra)` (`verdict.py:390-404`) anchors on the **record's** `ceiling_bytes` + ≤ 32 MiB, ratcheted. `ceiling_bytes` never moves in this design, so no live record's threshold changes because an admission occurred, a sample landed, or the ledger was re-derived.
- No kill-path code reads the ledger (verified in §2). The `budget.py:92-102` ruling — no moving kill threshold, no collision with the ratchet — is therefore **preserved**, not reversed: what moves is the ledger's accounting of already-measured consumption, which that same passage says is *reported* rather than gated. The design turns that report into a bounded admission input without touching any threshold.
- The lane release rules are untouched: a lane exit is a notification; a claimed record's release stays with the lane (`bash.py:1190-1196`); the liveness sweep (`guard.py:1411-1433`) still owns the record once registered.

### 9.4 Double-charge — the conservative bias, stated

`L = 0.60 × A` already shrinks as the fleet consumes memory, and the measured term counts that consumption again. Effective measured cap with `n` live executions, while the fraction term binds: `measured ≤ (0.60·A₀ − n·M − F) / 1.6` — on this host with `n = 8`, `M = 256 MiB`: ≈ 2.3 GiB of measured fleet footprint before refusal (≈ 3.5 GiB with no margins). (When measured usage is heavier still, the headroom term `A − D − R` binds and L is lower still — §3.3's two shortage rows.) That is conservative by design: it keeps the pinned contract `test_the_live_usage_is_not_added_back` green and avoids loosening anything on a host with an OOM history. Approach A's re-base would raise this to ≈ 5.6 GiB; it is recorded as a follow-up, not shipped now (§12.3).

### 9.5 Decision record — aggregate-ceiling exposure (ACCEPTED trade-off)

**Decision (leader, 2026-12-10):** ship corrected Option C **without any separate Σ-ceiling bound.**

**Rationale, as ruled:**
1. The operator's contract forbids projection-driven starvation ("a projection must never be able to starve a fleet on a host with 9.8 GB available"). Bounding Σ ceilings is the same worst-case-projection fallacy that caused this outage — it treats every execution as if it will consume its full 4 GiB kill threshold. Both follow-up analysts reached that conclusion independently: because a granted ceiling never shrinks, every ceiling budget refuses the 4th–5th execution for whole lifetimes (two idle 4 GiB executions hold 7.25 GiB of a 7.3 GiB headroom budget).
2. v0.31.68 — the operator's known-good capacity baseline ("bash works normally") — had **no aggregate ceiling bound**: unlimited concurrent executions, a boot-time ceiling ≈ 0.7 × MemTotal each, measure + kill only. Corrected C is **strictly safer** than that baseline (table in §9.2): it adds Σ derived reservations ≤ L at admission, the unmeasured-exposure cap U (≤ 8 fresh/tick), and per-tick reconciliation, while keeping per-exec kernel `MemoryMax` and the 1 Hz measured kill lane untouched.
3. The genuine-OOM protection the operator demanded is the measured-usage guard, which remains intact per record. The residual risk — several executions ballooning simultaneously between 1 Hz samples — is the same class as the accepted v0.31.68 baseline and is bounded per execution by `MemoryMax`.

**Alternatives examined and not adopted (evidence from the two follow-up analyses):**

| Candidate | Result on the operator host | Why not |
|---|---|---|
| Σ live ceilings ≤ k × L, refuse on exceed (k = 2 ⇒ 11.76 GiB) | 4 + 4 + 3.76 GiB; the 4th refused for the live executions' whole lifetime | Projection starvation (ground 1); and global OOM remains reachable (11.76 > headroom 7.3 GiB) |
| Ceiling scaled by a ceiling budget, `min(requested, CB − Σ ceilings)` | same class | same |
| Headroom-charged unrealized potential, `CB = A − D − R`, charge `max(ceiling − measured, 0)` | provably keeps A ≥ D + R at full maxes, no knob — but 2 full-size concurrent executions, relief only via growth or exit | Light-long-lived starvation: today's count with healthier ceilings |
| Lower default derived ceiling for plain bash (1–2 GiB) | — | Would kernel-terminate legitimate heavy jobs mid-run (the reason the 4 GiB cap exists); and 8 × 1.5 GiB still exceeds headroom. The explicit per-call ceiling / `RAM_GUARD_CEILING_MIB` already provide this as opt-in |
| Measured-credit ceiling budget + a **new** fleet-aggregate kill trigger | capacity preserved | A new kill path needs its own soak, and it still leaves the ≥ 1 s stress-rate gap; not a patch-scope change |

**Follow-up candidates (not in v0.32.49):** explicit per-call ceilings for known-light lanes; a soaked fleet-aggregate measured trigger keyed on headroom exhaustion (`A − D − R`), not on Σ > L; upward-only staged ceilings (a small starting `MemoryMax` raised on evidence — never lowered).

**Unverified (non-blocking):** the v0.31.68 ceiling formula's `min(MemTotal, cgroup_limit)` term (worker-cited 8.17 GiB on an 11.67 GiB host, `investigation.md:90`); daemon `OOMScoreAdjust` on the prod unit (no protection found in tree); the `ceiling.py:44-47` citation for the 3.1 GiB `pytest -n4` measurement (moot — a lower default ceiling is not adopted); the source of the 15 kernel OOM events (operator-provided; the Dec-7 incident is documented as an uncontained fleet, `investigation.md:333`).

---

## 10. Test plan (outline)

All unit-level, no PostgreSQL — the `pg_scratch_db_fence` legs are not involved. Runnability: the worktree's `.venv` is gitignored and absent ⇒ `uv sync --frozen`, then `PYTHON_BIN=.venv/bin/python pytest -q tests/unit/services/test_ram_guard_*.py tests/unit/test_ram_guard_config.py`. Repo conventions: census + monolith gate (read the summary, not `rc`; `-m` replaces `addopts`), content-anchored pins, a new test file owes a `PACKS.md` row and a `test/packs/*.sh` script with in-script fence carriage (the existing row is `PACKS.md:6541`, `ram_guard_budget_unit_test`), and `ruff check --select F821` on every changed file.

| Test | File | Asserts |
|---|---|---|
| **RED → GREEN regression, same lane** | **NEW** `tests/unit/services/test_ram_guard_reservation_ledger.py` | Fixture: `A = 9.8 GiB`, `D = 2 GiB`, derived ceiling 4 GiB, one lane. **RED at base**: exec 1 granted 4 GiB; exec 2 granted `< 256 MiB` or refused. **GREEN after fix**: exec 1, 2 = 4 GiB; exec 3 = 3.9 GiB; all `admitted is True`. |
| **RED → GREEN regression, the brief's shape** | same | Fleet hard cap 6 GiB, `A` such that `L = 6 GiB`, two lanes: exec 1 = 4 GiB, exec 2 (other lane) ≥ 1.8 GiB, exec 3 **refused `budget-exhausted` at base**; **admitted after fix**. |
| **NEGATIVE control — measured shortage** | same + extend `test_ram_guard_budget.py` | Records carrying `last_total_bytes` summing to 5.5 GiB with `D = 2 GiB` ⇒ `L = 1.8 GiB` (headroom term binds) ⇒ refused, `reason == "budget-exhausted"`, `budget_kind == "measured"`. |
| **NEGATIVE control — starved host** | keep `test_ram_guard_budget.py:93-110` green, unchanged | `A = 2 GiB, D = 2.8 GiB ⇒ L = 0` ⇒ every admission refused `budget-exhausted`, nothing reserved. |
| Property (a) + **count bound** | NEW file | With `measured = 0`, a single execution's paper is `≤ F`; aggregate provisional paper `≤ min(U, L − F)`; the 9th fresh execution is refused with `budget-reservation-saturated` and admitted after one reconcile with samples. Randomised admission/sample sequences assert the invariants `R_fleet + F ≤ L` and `R_lane + F ≤ lane_limit` after every grant, and `N_live ≤ ⌊L/F⌋` (fleet), `≤ ⌊lane_limit/F⌋` (lane), with L always computed by the full three-term formula. |
| Pinned contract | keep `test_ram_guard_budget.py:141-176` green | `fleet_budget_bytes` unchanged by live usage; reservation accounted exactly once. |
| Reason split | NEW file | Each predicate row of §5.2 maps to exactly one reason; `budget-exhausted` never emitted when `measured + F ≤ L`. |
| Reconciliation | NEW file | Leaked in-flight entry (never registered) reclaimed after TTL with counter; registered entry survives TTL; `lane.reserved_bytes` equals Σ derived reservations after one tick. |
| Tick placement | NEW file | Reconcile runs on `_tick_once` (every tick), not on `_liveness_sweep` (every 25 ticks); a reservation re-derivation never writes `record.ceiling_bytes`. |
| Three register shapes | NEW file + the bash tool's ram-guard tests (`tests/unit/tools/`, grep `_ram_lane_release`) | `register → None`, `register → raises`, `register` never called ⇒ `fleet_reserved` back to its pre-admission value **without** a daemon restart. |
| `admit()` disabled | extend `test_ram_guard_guard.py` | Disabled guard ⇒ admitted, `reserved_bytes == 0`, no in-flight entry. |
| Single read / lock | extend `test_ram_guard_guard.py` | `_available_bytes` called once per admission; limit derived under the ledger lock (threaded race test). |
| Envelope | extend `test_ram_guard_errors.py` | `ENVELOPE_KEYS` == 36 keys in order; `EVENT_PAYLOAD_KEYS == ENVELOPE_KEYS + EVENT_ONLY_KEYS`; refusal: `rearm_threshold_bytes == 0`, `containment == "none"`, `ts`/`ts_iso` present and consistent, `budget_kind` spelling. |
| Config | extend `tests/unit/test_ram_guard_config.py` | Defaults; empty string binds default; each validator row aborts boot; `admission_gate` OFF vocabulary. |
| Ladder / ratchet unchanged | existing `test_ram_guard_ladder.py`, `test_ram_guard_verdict.py` | Run unchanged — must stay green with zero edits. |

---

## 11. Rollout

- **Version:** v0.32.49 (patch bump).
- **Migrations: NONE — confirmed.** `BudgetLedger` is in-memory and dies with the daemon (`budget.py:181-186`); refusal envelopes are tool-return strings and log lines, never persisted; refusals emit no event; the durable observer surface is the `state.json` file (`snapshot.py`), which gains **additive** fields (`SNAPSHOT_SCHEMA_VERSION` unchanged). No `daemon/migrations/versions/*.sql` change.
- **Activation = restart** (pydantic settings are read at boot). Boot log line: `ram-guard: admission gate on (mode=measured-anchored margin=… cap=… unmeasured=…)`.
- **Stage + promote:** standard patch lane. Smoke on the staged host: (1) one `bash.exec` is admitted; (2) a second concurrent `bash.exec` in the same instance is admitted with a 4 GiB ceiling (today it is starved/refused); (3) `snapshot_published=true` boot line; (4) after ≥ 10 ticks, `ram_budget_inflight_reclaimed` has not moved (no leak evidence); (5) the starved-host unit test is green in the pack.
- **Rollback:** `RAM_GUARD_ADMISSION_GATE=0` + restart (measure + kill stay armed), or redeploy v0.32.48 (which re-introduces the starvation — prefer the env brake). `ENSEMBLE_RAM_GUARD=0` remains the full no-op.
- **Watch:** the ratio of `budget-reservation-saturated` to `budget-exhausted` refusals and the `ts`-ordered envelope stream. A sustained `saturated` majority with low `measured_bytes` means `M`/`U` are too tight for the load (Decision D1). **For the accepted aggregate-ceiling exposure (§9.2):** watch `cgroup-oom-kill` events (`reasons.py:69`) and any host-level OOM record; a cluster of per-unit OOM kills inside one tick is the signal that concurrent heavy executions are racing toward their caps — tighten `RAM_GUARD_UNMEASURED_BUDGET_BYTES` (fewer fresh executions per tick) and open the follow-up lane (§9.5).

---

## 12. Trade-off matrix (5 axes) — summary

Full comparison with per-approach scorecards: `approach-comparison.md`.

| Approach | Complexity | Scalability | Maintainability | Risk | Cost | Recommendation |
|---|---|---|---|---|---|---|
| **A** — measured gate + re-base (`A + Σ measured`) + unmeasured cap + TTL + mode enum | Med-High | Med | Med-Low | Med | Low-Med | Not as-is. Harvest the **unmeasured cap** and the **in-flight TTL**. |
| **B** — flat per-exec reserve cap (1.5 GiB) + shell pool | Low | Med | Med | Low-Med | Low | **Reject.** Refuses on projection alone (exec #5); the shell pool is dead code under `ceiling.py`; no measured anchoring. |
| **C** — measured-anchored, registry-derived reservations (corrected) + reserve cap + validator | Med | High | Med | Med | Low | **Recommend**, with A's two elements folded in. |

Dominant axis: **Risk**. C is the only approach that keeps every existing contract (fleet formula, ceiling semantics, the pinned no-add-back test, the `budget.py:92-102` ruling, the kill lane) while making the gate's input the thing the host actually measures. A buys ≈ 2× more measured capacity by re-basing the limit — a loosening this host's OOM history does not justify until the conservative default has soaked.

Q1 follow-up: on the aggregate-ceiling question both follow-up analysts concluded "needs a bound" (no fleet-aggregate trigger exists; global OOM precedes the ladder under sustained multi-execution growth). The leader **overrode** that with the accepted trade-off recorded in §9.5 — the bound variants all reintroduce projection starvation, which the operator's contract forbids. The residual is carried explicitly, not hidden.

### 12.1 Why the literal Option C formula is rejected
`effective_reserved = Σ grants − Σ measured(live)` rewards growth with budget: an execution at 3.9 GiB of a 4 GiB grant would *free* 3.9 GiB of paper. That re-opens the over-commit the static ledger was introduced to close (`budget.py:33-41`, `:92-102`). The corrected form derives the reservation **from** the registry (`clamp(measured + M, F, min(ceiling, RC))`) and subtracts nothing.

### 12.2 Why not B
Smallest diff, but the cap is still a projection disconnected from measurement: on this host it refuses the 5th execution regardless of what the first four use. The "shell-class" carve-out classifies by requested ceiling, and `ceiling.py:109-110` makes every request 4 GiB on a host of this size, so no execution ever qualifies for the pool.

### 12.3 Deferred: Approach A's re-base
`A_base = A + Σ measured_rss` would let the fleet use the full `L` (≈ 5.6 GiB measured vs ≈ 2.3–3.5 GiB). It requires superseding `test_the_live_usage_is_not_added_back`, redefining refusal `limit_bytes`, and documenting a new budget meaning in the runbook. Revisit only if `saturated` refusals dominate under real load **after** `M` tuning (Decision D1) — as its own lane with a soak.

---

## 13. Risks, decisions pending, open questions

**Risks**

- 🔴 **Accepted: aggregate-ceiling exposure (§9.2, §9.5).** Σ kernel `MemoryMax` of live executions is bounded in count (≤ 23 fleet-wide, ≤ 8 fresh/tick), not by `L` (≈ 32 GiB per 8-fresh burst on this host). Executions growing toward their caps in the same 1 Hz interval can exhaust the host before any per-record threshold fires; there is no fleet-aggregate trigger. Accepted by the leader as the v0.31.68 baseline's risk class, narrowed by kernel caps + measured-anchored admission + U. Operator report line: *"Several bash executions growing toward their 4 GiB caps at once can exhaust host memory before the per-execution guard reacts; this is the same exposure the pre-0.32 fleet had, now with fewer concurrent starts and hard per-execution kernel caps."*
- 🟡 **Margin paper vs the 8-instance shape.** At the default `M = 256 MiB`, 8 concurrent 300 MiB executions saturate the paper budget; the 9th waits ≤ 1 tick or until one exits. Not a safety issue; a capacity/tuning one (D1).
- 🟡 **Pinned key-set churn.** `ENVELOPE_KEYS` 30 → 36 touches three runtime asserts and the errors-test pins; all must land in one commit, with order-anchored assertions.
- 🟢 **Reserve cap under-count.** A 4 GiB execution counts 2 GiB of paper; the `0.60 × A` term shrinks by 2.4 GiB as it grows, which covers the under-count in this regime.
- 🟢 **Proc lane parity.** `proc_tools.py` shares the admission path; its register-failure release must get the same treatment (landing-time check).

**Decisions pending**

- **D1 — margin default for this host.** `M = 256 MiB` (ships conservative; 8 concurrent mid-weight execs per instance) vs `M = 128 MiB` via `RAM_GUARD_RESERVE_MARGIN_BYTES=134217728` (≥ 10). I ship 256 MiB in the code default and recommend the operator set 128 MiB on this host if `saturated` refusals with low `measured_bytes` appear in the first day of soak.
- **D2 — unmeasured cap.** `U = 2 GiB` (8 fresh executions per tick) vs 1 GiB (4). I recommend 2 GiB: it matches the 8-instance fleet; halve it only if the staged host shows kernel OOM kills inside the first second after a burst.

**Open questions (non-blocking)**

- Does any remote reader parse the refusal envelope's key **order** strictly? All three analysts found none in `frontend/src` or docs; confirm on the deployed reader during staging.

**Gaps:** none — all approach nodes and both Q1 follow-up nodes reported with tree-verified citations; no re-dispatch was needed.
