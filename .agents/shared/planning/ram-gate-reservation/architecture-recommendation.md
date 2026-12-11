# Architecture Recommendation — RAM-guard admission: measured-anchored reservations, static ceilings

Date: 2026-12-10 (UTC)
Worktree: `/Users/nguyenminhkha/All/Code/opensource-projects/agents-ensemble-wt-ram-gate-reservation`
Branch / commit: `fix/ram-gate-reservation` @ `c113e00cd14cbf69139633d2778f3ee3b7949b9f` (= remote v0.32.48)
Status: **Complete** — design only; no source edits, no commits.
Analysts: `architect-worker-ram-measured-admission` (c9dea3fe, Approach A) · `architect-worker-ram-bounded-projection` (997cb5d3, Approach B) · `architect-worker-ram-bounded-margin` (4cbe8634, Approach C) — all `resilience-design`.
Companion: `approach-comparison.md` (same directory) — the 5-axis competitive comparison.

---

## 0. Recommendation in one screen

**Adopt Approach C in its corrected form (measured-anchored, registry-derived reservations), folding in two elements from Approach A (an unmeasured-exposure cap and an in-flight TTL safety net).**

One rule replaces the static grant:

> **The per-exec ceiling (`MemoryMax`, the kill threshold) is computed once at admission and never moves. The ledger reservation is NOT the ceiling — it is re-derived every tick from what the execution actually measures: `clamp(measured + M, F, min(ceiling, RC))`, with a fresh execution holding only `F` (256 MiB) until its first sample.**

Consequences on the operator host (12.2 GB total, ≈9.8 GB available, D 1.3–3.0 GB):

| | v0.32.48 (today) | v0.32.49 (this fix, defaults) |
|---|---|---|
| Fleet limit L | 5.5–5.9 GiB (the 0.60 fraction binds; the 6 GiB hard cap never does here) | unchanged |
| 1st exec, same instance lane | ceiling 4 GiB | ceiling 4 GiB |
| 2nd exec, same lane | ceiling **0.1–0.4 GiB** or refused | ceiling **4 GiB** |
| 3rd exec (cross-lane in the brief's envelope) | **refused** `budget-exhausted` | **admitted** (3.9 GiB ceiling) |
| Fresh (unsampled) execs admitted in one tick | ≤2 | 8 (unmeasured cap 2 GiB / 256 MiB each) |
| Steady state, 8 execs × 300 MiB | impossible | admitted; the 9th refused `budget-reservation-saturated` (paper = 2.4 GiB measured + 8 × 256 MiB margin) |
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
    W --> K[kill lane: ceiling + rearm ratchet UNCHANGED]
```

| Quantity | What it is | Lifetime | Who reads it |
|---|---|---|---|
| `ceiling_i` | the granted per-exec ceiling = kernel `MemoryMax` = the record's `ceiling_bytes` | computed once at admission, **never moves** | the enforcer, the ladder, `compute_rearm_threshold` (`verdict.py:390-404`) |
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

What is deliberately **unchanged**: `ceiling_i = min(requested, lane_remaining, fleet_remaining)` (the D3 shape, `budget.py:356-358`), the floor refusal (`:363`), the fleet formula (`:276-284`), the lane fraction (`:286-288`), the fail-closed inconsistent-lane refusal (`:324-348`), `resolve_execution_ceiling` (`ceiling.py:94-123`), and the entire kill lane.

### 3.3 Worked numbers — operator host (A = 9.8 GiB, D = 2.0 GiB, R = 0.5 GiB ⇒ L = 5.88 GiB, lane_limit = 4.41 GiB, defaults F = M = 256 MiB, RC = 2 GiB, U = 2 GiB)

| Step | Provisional paper | Measured | R_fleet | Granted ceiling | Outcome |
|---|---|---|---|---|---|
| exec 1 (same lane) | 0 | 0 | 0 | min(4, 4.41, 5.88) = **4 GiB** | ADMIT |
| exec 2 (same lane, same tick) | 0.25 | 0 | 0.25 | min(4, 4.16, 5.63) = **4 GiB** | ADMIT (today: 0.41 GiB or refused) |
| exec 3 (any lane) | 0.50 | 0 | 0.50 | min(4, 3.91, 5.38) = **3.91 GiB** | ADMIT (today: refused `budget-exhausted`) |
| … exec 8 (same tick) | 1.75 | 0 | 1.75 | min(4, 2.66, 4.13) = **2.66 GiB** | ADMIT — unmeasured cap reached (P + F = 2.0 = U) |
| exec 9 (same tick) | 2.0 | 0 | 2.0 | — | REFUSE `budget-reservation-saturated` (`budget_kind=projection`) — transient, ≤ 1 tick |
| after first samples: exec 1–8 @ 300 MiB | 0 | 2.4 | 8 × 0.55 = 4.4 | same lane: 4.41 − 4.4 < F; fleet: 4.4 + 0.25 > 0.6 × 7.4 = 4.44 | REFUSE `budget-reservation-saturated` (margin paper) |
| same, with M = 128 MiB | 0 | 2.4 | 8 × 0.425 = 3.4 | min(4, 1.0, 1.04) = **1.0 GiB** | ADMIT |
| genuine shortage: measured 5.5 GiB | 0 | 5.5 | ≥ 5.5 | L = 0.6 × 4.3 = 2.58 < measured + F | REFUSE `budget-exhausted` (`budget_kind=measured`) |
| starved host A = 2 GiB, D = 2.8 GiB | — | — | — | L = 0 | REFUSE `budget-exhausted` — **byte-identical to today** (`test_ram_guard_budget.py:93-110` stays green) |
| one exec grows to 3 GiB (others @ 300 MiB) | 0 | 5.1 | min(3.25, 2) = 2 + 7 × 0.55 = 5.85 | L = 0.6 × 4.7 = 2.82 | REFUSE `budget-exhausted` — genuine; running execs keep their fixed ceilings |

Reading of row 6: with the default margin the paper budget is saturated at 8 concurrent 300 MiB executions in one instance. That is 4–8× today's capacity and exactly the contract's "8 live instances" shape, so the default ships conservative. Decision D1 (§13) is whether this host should run `M = 128 MiB`.

### 3.4 Required-properties scorecard

| Property | Verdict | Proof |
|---|---|---|
| (a) A projection can never exhaust the fleet budget by itself | **PASS (bounded)** | Projection paper per execution is ≤ `min(F, ceiling)` when unsampled and ≤ `min(measured + M, RC)` once sampled; aggregate provisional paper ≤ `min(U, L − F)`; the gate refuses when `R_fleet + F > L`, so paper never consumes the last `F` of `L`. A projection-only refusal exists (rows 5–6) and is typed `budget-reservation-saturated`, transient, self-healing — see C7 for why literal impossibility is not a gated design. |
| (b) A genuine bash.exec is admitted on this host | **PASS** | Rows 1–3: the 2nd and 3rd executions are admitted with full ceilings; the measured term only refuses when Σ measured + F > L (rows 8–9). |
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
| `guard.py:1116-1152` (`_tick_once`) | Call `budget.reconcile(registry_view)` after sampling |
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
| Admission gate OFF | no refusal | — | — | boot line `admission_gate=off` | Measure + kill stay armed |

---

## 9. Safety analysis

### 9.1 Why OOM protection cannot regress

The OOM protection is four things, and none of them changes: (1) the D2 ceiling derivation (`ceiling.py:94-123`); (2) the per-exec kernel `MemoryMax` = the granted ceiling, fixed at admission (`containment=require` is the default); (3) the measured kill ladder — trigger at `rearm-or-ceiling` (`verdict.py:243`), TERM → grace → KILL; (4) the fail-closed starved-host refusal (`L = 0 ⇒ refuse`). The fleet gate is an **admission backpressure** layer on top; this design makes it admit *more* on a healthy host and refuse *the same* on a genuinely short one. The 15 kernel OOM events are addressed by containment and the ladder, which the regression fix leaves intact; the fix does not loosen `L`, the fraction, or the ceiling clamp.

### 9.2 The 1 Hz sampling gap

A fresh execution has no sample for up to one tick. What bounds the exposure in that window:

- **Count**: each fresh execution holds `F` of paper and the unmeasured cap admits at most `min(U, L − F) / F` = 8 fresh executions per tick on this host (21 without the cap — which is why the cap is adopted from Approach A).
- **Per unit**: every admitted execution carries `MemoryMax = ceiling_i` from its first instruction — the kernel caps it regardless of sampling.
- **In time**: the ladder detects at the next tick (≈1.5 s detect → SIGKILL worst case, worker-cited from `investigation.md`).

Stated honestly: 8 fresh executions growing at the measured stress rate (≈1.19 GiB/s) could touch ≈9.3 GiB inside one second — the same exposure class as v0.31.68 (which had no gate at all), bounded per unit by `MemoryMax`. An operator who wants a tighter bound sets `RAM_GUARD_UNMEASURED_BUDGET_BYTES=1073741824` (4 fresh executions per tick).

`Σ MemoryMax` may exceed `L` (e.g. 4 + 4 + 3.9 GiB): that is deliberate and already true today (two grants sum to 5.85 GiB against a 6.14 GiB limit while the host has 10 GiB). Enforcement is per unit by the kernel plus the measured aggregate ladder — not Σ promises.

### 9.3 OVERCOUNTED re-arm ratchet and the ladder

- `compute_rearm_threshold(previous, ceiling_bytes, shared_extra)` (`verdict.py:390-404`) anchors on the **record's** `ceiling_bytes` + ≤ 32 MiB, ratcheted. `ceiling_bytes` never moves in this design, so no live record's threshold changes because an admission occurred, a sample landed, or the ledger was re-derived.
- No kill-path code reads the ledger (verified in §2). The `budget.py:92-102` ruling — no moving kill threshold, no collision with the ratchet — is therefore **preserved**, not reversed: what moves is the ledger's accounting of already-measured consumption, which that same passage says is *reported* rather than gated. The design turns that report into a bounded admission input without touching any threshold.
- The lane release rules are untouched: a lane exit is a notification; a claimed record's release stays with the lane (`bash.py:1190-1196`); the liveness sweep (`guard.py:1411-1433`) still owns the record once registered.

### 9.4 Double-charge — the conservative bias, stated

`L = 0.60 × A` already shrinks as the fleet consumes memory, and the measured term counts that consumption again. Effective measured cap with `n` live executions: `measured ≤ (0.60·A₀ − n·M − F) / 1.6` — on this host with `n = 8`, `M = 256 MiB`: ≈ 2.3 GiB of measured fleet footprint before refusal (≈ 3.5 GiB with no margins). That is conservative by design: it keeps the pinned contract `test_the_live_usage_is_not_added_back` green and avoids loosening anything on a host with an OOM history. Approach A's re-base would raise this to ≈ 5.6 GiB; it is recorded as a follow-up, not shipped now (§12.3).

---

## 10. Test plan (outline)

All unit-level, no PostgreSQL — the `pg_scratch_db_fence` legs are not involved. Runnability: the worktree's `.venv` is gitignored and absent ⇒ `uv sync --frozen`, then `PYTHON_BIN=.venv/bin/python pytest -q tests/unit/services/test_ram_guard_*.py tests/unit/test_ram_guard_config.py`. Repo conventions: census + monolith gate (read the summary, not `rc`; `-m` replaces `addopts`), content-anchored pins, a new test file owes a `PACKS.md` row and a `test/packs/*.sh` script with in-script fence carriage (the existing row is `PACKS.md:6541`, `ram_guard_budget_unit_test`), and `ruff check --select F821` on every changed file.

| Test | File | Asserts |
|---|---|---|
| **RED → GREEN regression, same lane** | **NEW** `tests/unit/services/test_ram_guard_reservation_ledger.py` | Fixture: `A = 9.8 GiB`, `D = 2 GiB`, derived ceiling 4 GiB, one lane. **RED at base**: exec 1 granted 4 GiB; exec 2 granted `< 256 MiB` or refused. **GREEN after fix**: exec 1, 2 = 4 GiB; exec 3 = 3.9 GiB; all `admitted is True`. |
| **RED → GREEN regression, the brief's shape** | same | Fleet hard cap 6 GiB, `A` such that `L = 6 GiB`, two lanes: exec 1 = 4 GiB, exec 2 (other lane) ≥ 1.8 GiB, exec 3 **refused `budget-exhausted` at base**; **admitted after fix**. |
| **NEGATIVE control — measured shortage** | same + extend `test_ram_guard_budget.py` | Records carrying `last_total_bytes` summing to 5.5 GiB on `L = 5.88 GiB` ⇒ refused, `reason == "budget-exhausted"`, `budget_kind == "measured"`. |
| **NEGATIVE control — starved host** | keep `test_ram_guard_budget.py:93-110` green, unchanged | `A = 2 GiB, D = 2.8 GiB ⇒ L = 0` ⇒ every admission refused `budget-exhausted`, nothing reserved. |
| Property (a) | NEW file | With `measured = 0`, a single execution's paper is `≤ F`; aggregate provisional paper `≤ min(U, L − F)`; the 9th fresh execution is refused with `budget-reservation-saturated` and admitted after one reconcile with samples. |
| Pinned contract | keep `test_ram_guard_budget.py:141-176` green | `fleet_budget_bytes` unchanged by live usage; reservation accounted exactly once. |
| Reason split | NEW file | Each predicate row of §5.2 maps to exactly one reason; `budget-exhausted` never emitted when `measured + F ≤ L`. |
| Reconciliation | NEW file | Leaked in-flight entry (never registered) reclaimed after TTL with counter; registered entry survives TTL; `lane.reserved_bytes` equals Σ derived reservations after one tick. |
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
- **Watch:** the ratio of `budget-reservation-saturated` to `budget-exhausted` refusals and the `ts`-ordered envelope stream. A sustained `saturated` majority with low `measured_bytes` means `M`/`U` are too tight for the load (Decision D1).

---

## 12. Trade-off matrix (5 axes) — summary

Full comparison with per-approach scorecards: `approach-comparison.md`.

| Approach | Complexity | Scalability | Maintainability | Risk | Cost | Recommendation |
|---|---|---|---|---|---|---|
| **A** — measured gate + re-base (`A + Σ measured`) + unmeasured cap + TTL + mode enum | Med-High | Med | Med-Low | Med | Low-Med | Not as-is. Harvest the **unmeasured cap** and the **in-flight TTL**. |
| **B** — flat per-exec reserve cap (1.5 GiB) + shell pool | Low | Med | Med | Low-Med | Low | **Reject.** Refuses on projection alone (exec #5); the shell pool is dead code under `ceiling.py`; no measured anchoring. |
| **C** — measured-anchored, registry-derived reservations (corrected) + reserve cap + validator | Med | High | Med | Med | Low | **Recommend**, with A's two elements folded in. |

Dominant axis: **Risk**. C is the only approach that keeps every existing contract (fleet formula, ceiling semantics, the pinned no-add-back test, the `budget.py:92-102` ruling, the kill lane) while making the gate's input the thing the host actually measures. A buys ≈ 2× more measured capacity by re-basing the limit — a loosening this host's OOM history does not justify until the conservative default has soaked.

### 12.1 Why the literal Option C formula is rejected
`effective_reserved = Σ grants − Σ measured(live)` rewards growth with budget: an execution at 3.9 GiB of a 4 GiB grant would *free* 3.9 GiB of paper. That re-opens the over-commit the static ledger was introduced to close (`budget.py:33-41`, `:92-102`). The corrected form derives the reservation **from** the registry (`clamp(measured + M, F, min(ceiling, RC))`) and subtracts nothing.

### 12.2 Why not B
Smallest diff, but the cap is still a projection disconnected from measurement: on this host it refuses the 5th execution regardless of what the first four use. The "shell-class" carve-out classifies by requested ceiling, and `ceiling.py:109-110` makes every request 4 GiB on a host of this size, so no execution ever qualifies for the pool.

### 12.3 Deferred: Approach A's re-base
`A_base = A + Σ measured_rss` would let the fleet use the full `L` (≈ 5.6 GiB measured vs ≈ 2.3–3.5 GiB). It requires superseding `test_the_live_usage_is_not_added_back`, redefining refusal `limit_bytes`, and documenting a new budget meaning in the runbook. Revisit only if `saturated` refusals dominate under real load **after** `M` tuning (Decision D1) — as its own lane with a soak.

---

## 13. Risks, decisions pending, open questions

**Risks**

- 🟡 **Margin paper vs the 8-instance shape.** At the default `M = 256 MiB`, 8 concurrent 300 MiB executions saturate the paper budget; the 9th waits ≤ 1 tick or until one exits. Not a safety issue; a capacity/tuning one (D1).
- 🟡 **Provisional burst window.** Up to 8 unsampled executions per tick with 2.7–4 GiB ceilings each; bounded per unit by `MemoryMax` and in time by the ladder (§9.2). Tightenable via `U`.
- 🟡 **Pinned key-set churn.** `ENVELOPE_KEYS` 30 → 36 touches three runtime asserts and the errors-test pins; all must land in one commit, with order-anchored assertions.
- 🟢 **Reserve cap under-count.** A 4 GiB execution counts 2 GiB of paper; the `0.60 × A` term shrinks by 2.4 GiB as it grows, which covers the under-count in this regime.
- 🟢 **Proc lane parity.** `proc_tools.py` shares the admission path; its register-failure release must get the same treatment (landing-time check).

**Decisions pending**

- **D1 — margin default for this host.** `M = 256 MiB` (ships conservative; 8 concurrent mid-weight execs per instance) vs `M = 128 MiB` via `RAM_GUARD_RESERVE_MARGIN_BYTES=134217728` (≥ 10). I ship 256 MiB in the code default and recommend the operator set 128 MiB on this host if `saturated` refusals with low `measured_bytes` appear in the first day of soak.
- **D2 — unmeasured cap.** `U = 2 GiB` (8 fresh executions per tick) vs 1 GiB (4). I recommend 2 GiB: it matches the 8-instance fleet; halve it only if the staged host shows kernel OOM kills inside the first second after a burst.

**Open questions (non-blocking)**

- Does any remote reader parse the refusal envelope's key **order** strictly? All three analysts found none in `frontend/src` or docs; confirm on the deployed reader during staging.

**Gaps:** none — all three approach nodes reported with tree-verified citations; no re-dispatch was needed.
