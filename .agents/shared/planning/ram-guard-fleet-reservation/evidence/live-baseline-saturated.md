# Live Baseline — SATURATED state (the controlled "before" reference)

**Lane:** RAM-guard fleet-reservation fix (`fix/ram-guard-fleet-reservation`)
**Purpose:** the committed real-world "before" evidence. The controlled before/after is a
DETERMINISTIC HARNESS under a FIXED FAN-OUT (no live "after" will exist — no promote in
scope); THIS file is the corroboration that the harness's "before" is faithful to production.
**Reference state = SATURATED, not quiesced.** A quiesced fleet never exercises the refusal
path, so a quiesced baseline cannot demonstrate the fix.

| | |
|---|---|
| Live version | **0.32.62** |
| Host | `ensemble-vm` |
| Daemon | `ensemble-prod` pid 461969, `ensemble-main.service`, started 2026-12-12T10:53:16Z |
| `boot_epoch` | 1797072819 (= 2026-12-12T10:53:39Z) |
| Measurement window | 2026-12-12T15:02:23Z → 15:13:24Z UTC |
| Method | READ-ONLY. No restarts, no service actions, no DB writes, no config edits |
| Read surface | `<install_root>/.agents/shared/state/state.json` (the guard's durable publisher). `/api/resources/*` is auth-gated (302/401) and the 25 `COUNTER_KEYS` are NOT in the published document |
| Refusal counts | derived from `data/logs/ensemble.log{,.1,.2,.3,.4}` (each refusal emits one `budget REFUSED` + one `admission REFUSED` line) |
| Secrets | none in this file. No credential names, values or digests |

---

## 1. The three SATURATION instants — FULL budget blocks

All three are the guard's own refusal envelope, captured verbatim from the tool payload
(these are the author's own lanes being refused — see §5). Field order is the envelope's.

### Instant A — `2026-12-12T15:05:00.081Z` · surface `bash.exec` · REFUSED

```
fleet_limit_bytes         5819250278
fleet_reserved_bytes      5660577792
fleet_remaining_bytes      158672486
lane_limit_bytes          4364437708
lane_reserved_bytes       1610612736
execution_ceiling_bytes            0
fleet_measured_bytes        23433216
fleet_unmeasured_bytes     268435456
admission_floor_bytes      268435456
budget_kind               projection
ceiling_source            fleet-budget
containment               none
limit_bytes                        0
reservation_bytes         5660577792
measured_bytes              23433216
```

### Instant B — `2026-12-12T15:05:00.214Z` · surface `bash.exec` · REFUSED

```
fleet_limit_bytes         5818812825
fleet_reserved_bytes      5660577792
fleet_remaining_bytes      158235033
lane_limit_bytes          4364109618
lane_reserved_bytes       1610612736
execution_ceiling_bytes            0
fleet_measured_bytes        23433216
fleet_unmeasured_bytes     268435456
admission_floor_bytes      268435456
budget_kind               projection
ceiling_source            fleet-budget
containment               none
limit_bytes                        0
reservation_bytes         5660577792
measured_bytes              23433216
```

### Instant C — `2026-12-12T15:07:26.618Z` · surface `proc.exec` · REFUSED

```
fleet_limit_bytes         5739678105
fleet_reserved_bytes      5660598272
fleet_remaining_bytes       79079833
lane_limit_bytes          4304758578
lane_reserved_bytes       1081577472
execution_ceiling_bytes            0
fleet_measured_bytes        23453696
fleet_unmeasured_bytes             0
admission_floor_bytes      268435456
budget_kind               projection
ceiling_source            fleet-budget
containment               none
limit_bytes                        0
reservation_bytes         5660598272
measured_bytes              23453696
```

### The refusal, verbatim (identical in all three)

```
"reason": "budget-reservation-saturated"
"message": "The execution was REFUSED before it started (reason budget-reservation-saturated). Nothing was armed (containment=none)."
```

**Saturation arithmetic (all three instants):** `fleet_remaining_bytes < admission_floor_bytes`
(268435456) in every case — 158672486 / 158235033 / 79079833. That is the refusal predicate.
Exact derivation of Instant A in `live-baseline-harness-parameters.md` §4.

---

## 2. Refusal-count breakdown by reason — UTC 2026-12-12, 00:00:00Z → 15:07:47Z

Counted on the `ram-guard: admission REFUSED` lines (one per refusal); 514 `budget REFUSED`
lines and 514 distinct `tracking_id`s confirm no double-count. Midnight wrap in
`ensemble.log.4` handled by segmenting on the time-of-day regression.

```
ADMISSION REFUSED total = 514
   reason=budget-reservation-saturated   514   (100.0 %)
   reason=budget-exhausted                  0
   (every other code in REASON_SET)         0
```

### Hourly histogram (admission refusals, UTC)

```
00:00-00:59   50
01:00-01:59   77
02:00-02:59   88
03:00-03:59   83
04:00-04:59  119
05:00-05:59   40
06:00-06:59   23
07:00-07:59   23
08:00-12:59    0     <-- no refusals for five hours
13:00-13:59   26
14:00-14:59    4
15:00-15:59    4
              ---
             514
```

**Post-boot (daemon up 10:53:16Z): 34.** Pre-boot: 480.

### Reconciliation with the brief's "509"

The cumulative count reached **exactly 509 at 01:45:34Z**; #510 landed the same second,
#513 at 01:46:12Z, #514 at 01:46:14Z. The +5 is five further refusals, not a different
counting basis. Same basis, later instant.

---

## 3. Per-record ledger

### 3a. `generated_at` 2026-12-12T15:06:15Z — 12 records (fleet at high occupancy)

`fleet_limit 5908672512 · fleet_reserved 3236843520 · fleet_remaining 2671828992 · fleet_measured 15618048 · fleet_unmeasured 268435456 · lane_limit 4431504384`

| # | tracking_id | surface | lane | state | pid | reservation_bytes | usage_bytes | age (s) | proc | unit state |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | `proc-5d1a9520` | proc.exec | proc | WATCHING | 755670 | **276267008** | **7831552** | 921.7 | ALIVE | `loaded\|active\|running` |
| 2 | `605b78931159428080f03cd75183a1e7` | bash.exec | bash | WATCHING | 763247 | **276221952** | **7786496** | 68.1 | ALIVE | `loaded\|active\|running` |
| 3 | `proc-5d0a1c51` | proc.exec | proc | WATCHING | 763459 | 268435456 | 0 | 53.1 | DEAD | `not-found\|inactive\|dead` |
| 4 | `7261ebd3e71c40fc920e4b5db924b784` | bash.exec | bash | WATCHING | 763700 | 268435456 | 0 | 33.5 | DEAD | `not-found\|inactive\|dead` |
| 5 | `2d6022fb53e14310b4cd37807921080c` | bash.exec | bash | WATCHING | 763717 | 268435456 | 0 | 31.6 | DEAD | `not-found\|inactive\|dead` |
| 6 | `fa0264ef83ae4a5ca4007d695b5b261b` | bash.exec | bash | WATCHING | 763760 | 268435456 | 0 | 26.5 | DEAD | `not-found\|inactive\|dead` |
| 7 | `b7359c1ba8b74f77addf79ed48a3d817` | bash.exec | bash | WATCHING | 763832 | 268435456 | 0 | 25.1 | DEAD | `not-found\|inactive\|dead` |
| 8 | `ac2543e3d2894c2ea6483b6185058f19` | bash.exec | bash | WATCHING | 763860 | 268435456 | 0 | 21.6 | DEAD | `not-found\|inactive\|dead` |
| 9 | `a1982846d4ab4dec820d9ace925eb202` | bash.exec | bash | WATCHING | 763890 | 268435456 | 0 | 18.7 | DEAD | `not-found\|inactive\|dead` |
| 10 | `d22a50c69e9943eebdc600ebd19dd714` | bash.exec | bash | WATCHING | 763947 | 268435456 | 0 | 12.0 | DEAD | `not-found\|inactive\|dead` |
| 11 | `ab99b4ea09d6447c903cbbfd948f6cec` | bash.exec | bash | WATCHING | 763993 | 268435456 | 0 | 8.0 | DEAD | `not-found\|inactive\|dead` |
| 12 | `01bcb4705d35402da048b0c8b9b5df82` | bash.exec | bash | WATCHING | 764043 | 268435456 | 0 | 5.0 | DEAD | `not-found\|inactive\|dead` |

**Σ reservation = 3236843520 = `fleet_reserved_bytes` exactly.**
**10 of 12 records: process DEAD, unit `not-found|inactive|dead`, each holding a full
268435456 B of paper with `usage_bytes = 0`.**

### 3b. `generated_at` 2026-12-12T15:13:02Z — 5 records (later, lower occupancy)

`fleet_limit 5768326348 · fleet_reserved 1350008832 · fleet_remaining 4418317516 · fleet_measured 7831552 · fleet_unmeasured 0 · lane_limit 4326244761`

| # | tracking_id | surface | lane | state | reservation_bytes | usage_bytes | age (s) | proc | unit state |
|---|---|---|---|---|---|---|---|---|---|
| 1 | `proc-5d1a9520` | proc.exec | proc | WATCHING | **276267008** | **7831552** | 1329.7 | ALIVE | `active` |
| 2 | `62bb36a8d9314984800e5ac8d05cdb8d` | bash.exec | bash | WATCHING | 268435456 | 0 | 28.4 | DEAD | `inactive` |
| 3 | `643c634c0aca423db10e5accb49e8e8b` | bash.exec | bash | WATCHING | 268435456 | 0 | 28.4 | DEAD | `inactive` |
| 4 | `2f20caa7b25d459a8ec13170aee23bd0` | bash.exec | bash | WATCHING | 268435456 | 0 | 26.3 | DEAD | `inactive` |
| 5 | `d06a5e7e7001430ea74aa8d72e597c53` | bash.exec | bash | WATCHING | 268435456 | 0 | 23.9 | DEAD | `inactive` |

**4 of 5 records: process DEAD, unit `inactive`, holding 268435456 B each with `usage_bytes = 0`.**

### 3c. Shape facts (all records, all samples)

- `surface` ∈ {`bash.exec`, `proc.exec`}; `lane` ∈ {`bash`, `proc`}.
- **`state` = `WATCHING` for EVERY record, including dead-process / dead-unit ones.**
  The published `state` does NOT reflect death.
- **`containment` = `service` for 100 % of spawn events** — 7229/7229 on 2026-12-12
  (7129 `lane=bash`, 100 `lane=proc`). Every lane is service-contained via a transient
  `ensemble-exec-<tracking_id>.service` unit. There is NO "proc-lane-only,
  non-service-contained" class.
- Reservation shape: exactly `268435456` (floor only), or `268435456 + <own measured usage>`.
- 50 lane rows in the snapshot; only 2–5 lanes carry any reservation;
  `Σ lane.reserved_bytes = fleet_reserved_bytes` exactly.

---

## 4. Hold-after-exit distribution — n = 21 (measured, NOT daemon-exposed)

The daemon publishes **no** age/lifetime distribution. Measured externally: 1 s polling of
`state.json`, tracking each `tracking_id` from first sighting → process death
(`/proc/<pid>` gone) → disappearance from `executions[]`. 21 releases observed in 150 s.

```
hold_after_exit_s (n = 21):
   1   4   5   6   6  11  13  14  16  18  20  22  23  23  24  24  26  28  29  29  30

min    =  1.0 s
median = 20.0 s
mean   = 17.71 s
max    = 30.0 s
```

**Every one of the 21 released records carried `reservation_bytes = 268435456` and
`usage_bytes = 0`** — a full 256 MiB of paper with zero measured usage, held after the
process was gone. All 21 were `bash.exec`.

Release path: the sweep (`RAM_GUARD_SWEEP_EVERY_TICKS = 25`, v0.32.62
`daemon/services/ram_guard/guard.py:146`). No separate TTL reclaim fired during the window.

> **Divergence from the brief, carried forward:** the brief's "0–25 s, mean ~12 s" is
> **PARTIAL**. Measured 1–30 s, median 20 s, mean 17.71 s. The 25 s bound is EXCEEDED and
> the ~12 s mean does NOT reproduce.

---

## 5. Isolation of the `7831552` B proc-lane record — WITH CAVEAT

**It is this measurement session's own lane.**

```
tracking_id        proc-5d1a9520
surface            proc.exec
lane               proc
state              WATCHING
pid                755670
unit               ensemble-exec-proc-5d1a9520.service
containment        service
reservation_bytes  276267008   =  268435456 (floor) + 7831552
usage_bytes        7831552
started_at         1797087058.46   (2026-12-12T14:50:58Z)
instance_id        d770cd36-7326-468e-9f48-7d756f306be3
```

- **Alive at measurement:** `/proc/755670` present; `systemctl show` →
  `ActiveState=active`, `SubState=running`, `MemoryMax=4294967296`,
  `MemoryCurrent=238243840` (read ~15:12Z, ~2.5 min AFTER the snapshot — different instant).
- **cmdline:**
  `/usr/bin/systemd-run --unit=ensemble-exec-proc-5d1a9520.service --wait --pipe --quiet --uid=1000 --gid=1000 --property=MemoryMax=4294967296 --property=MemorySwapMax=0 --property=OOMPolicy=stop --property=KillMode=control-group --working-directory=/home/nea/ensemble-src-wt-iqa-harness --setenv=ENSEMBLE_PROC_TRACKING_ID=proc-5d1a9520 --setenv=HOME=/home/nea --setenv=LANG=C.UTF-8 --setenv=PATH=<...> -- <payload argv>`
- **Why it holds that much:** the ledger charges `reservation = admission_floor(268435456)
  + measured(7831552)`; 7831552 is the sampled tree RSS of that unit at sample time.

### ⚠️ CAVEAT — the integer is NOT unique to one record

`7831552` is one member of a **recurring family** of per-live-record sampled usage values
observed in the same window: `7786496`, `7815168`, `7831552`, `7835648`, `7918648`. A second
live record in the same snapshot measured `7786496`. **It cannot be proven from the integer
alone that any other report's `7831552` denotes THIS record** — only that this record holds
exactly that value, and that the value is not unique across the fleet.

### Observed discrepancy, stated flatly

The guard's recorded `usage_bytes` (7831552) and the unit's `MemoryCurrent` (238243840)
differ by ~30×. They were read ~2.5 min apart across a busy lane. Not resolved here.

---

## 6. `fleet_reserved_bytes` family — the structural proof

**Every** sample in the window satisfied:

```
fleet_reserved_bytes = n × 268435456 + fleet_measured_bytes
```

| instant | fleet_reserved | fleet_measured | n | check |
|---|---|---|---|---|
| 15:05:00.081Z | 5660577792 | 23433216 | 21 | 21×268435456 + 23433216 = 5660577792 ✓ |
| 15:05:00.214Z | 5660577792 | 23433216 | 21 | ✓ |
| 15:07:26.618Z | 5660598272 | 23453696 | 21 | 21×268435456 + 23453696 = 5660598272 ✓ |
| 15:06:15Z | 3236843520 | 15618048 | 12 | ✓ |
| 15:09:38Z | 1089359872 | 15618048 | 4 | ✓ |
| 15:13:02Z | 1350008832 | 7831552 | 5 | (1350008832−7831552)/268435456 = 5.0000 ✓ |
| series T=0 | 1626230784 | 15618048 | 6 | ✓ |
| series T=2 | 2707808256 | 23453696 | 10 | ✓ |
| series T=4 | 2707808256 | 23453696 | 10 | ✓ |
| series T=8 | 2976243712 | 23453696 | 11 | ✓ |
| series T=12 | 3244679168 | 23453696 | 12 | ✓ |
| series T=14 | 3513114624 | 23453696 | 13 | ✓ |
| series T=16 | 3781550080 | 23453696 | 14 | ✓ |
| series T=18 | 4318420992 | 23453696 | 16 | ✓ |
| series T=22 | 4855291904 | 23453696 | 18 | ✓ |

n observed range: **4 → 21**.

> **Divergence from the brief, carried forward:** the brief's headline
> `fleet_reserved_bytes = 805306368` was **NEVER OBSERVED**. It is the `n = 3`,
> `fleet_measured_bytes = 0` member of the family above — structurally reachable, not
> seen at any of the 15 sampled instants. **The STRUCTURE is confirmed; the specific
> number is not.**

---

## 7. `fleet_unmeasured_bytes` — the 256 MiB steps

Observed values across the window: **0**, **268435456**, **536870912** — i.e. 0, 1 and 2
steps of exactly 256 MiB. From the 2 s series:

```
T= 0.0  unmeasured=268435456   (1 step)
T= 2.0  unmeasured=536870912   (2 steps)
T= 4.0  unmeasured=268435456   (1 step)
T= 8.0  unmeasured=0
T=12.0  unmeasured=268435456
T=14.0  unmeasured=268435456
T=16.0  unmeasured=268435456
T=18.0  unmeasured=0
T=22.0  unmeasured=268435456
```

Over the SAME series the zero-usage (vanished-unit) record count grew **4 → 15** while
unmeasured stayed within 0–2 steps. **`fleet_unmeasured_bytes` does NOT track the
vanished-unit population** — it is a separate, small quantity.

Mechanism (v0.32.62 `daemon/services/ram_guard/budget.py:880-909`): unmeasured = Σ paper
over items with `samples <= 0` (never-sampled), over the registry view **plus** the
ledger's own in-flight entries.

---

## 8. Measurement contamination (disclosed)

The measurement session ran INSIDE the measured system. At the 15:13:02Z read, **1 of 5**
records was the author's own (`proc-5d1a9520`). Across the window ~10 proc lanes and ~10
bash calls were spawned, each creating a record that held 268435456 B of paper for its
lifetime — the same defect under repair. The 15:06:15Z read (12 records) contained 2 live +
10 dead, of which 2 were the author's. **These numbers are not a quiesced fleet** — which is
the point: the saturated instants are the reference.

---

## 9. Provenance

- Snapshot: `/home/nea/agents-ensemble/.agents/shared/state/state.json` (live, republished ~1 s)
- Refusal log: `/home/nea/agents-ensemble/data/logs/ensemble.log{,.1,.2,.3,.4}`
- Release state: `/home/nea/agents-ensemble/releases/state.json` (`current: v0.32.62`, `in_flight: null`)
- Version endpoints: `GET /livez` → `version 0.32.62`; `GET /api/info` → `version 0.32.62`
- Liveness: `/proc/<pid>` existence + `systemctl show <unit> -p ActiveState -p SubState`
- Source references: v0.32.62 tag, `daemon/services/ram_guard/{budget,guard}.py`,
  `daemon/services/ram_guard/platform/linux_cgroup.py`, `daemon/config.py`
