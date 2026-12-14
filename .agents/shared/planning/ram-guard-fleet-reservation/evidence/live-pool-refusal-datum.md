# Live pool-refusal datum — the RAM-guard fleet refuses admissions at 23 MB of real usage

**Recorded:** 2026-12-12T21:06:27Z
**By:** giter (lane git owner, `fix/ram-guard-fleet-reservation`)
**Where:** the running daemon's RAM-guard admission path, observed as `bash.exec` refusals on THIS lane's own read-only merge-prep legs
**Status:** OBSERVATION ONLY — no code changed, no daemon paused/stopped/signalled, nothing armed, nothing killed.

## 1. What was refused

Three of this lane's own bash legs were refused by the RAM guard while doing read-only merge-prep work
(no daemon call, no service, no process target). Every refusal carried the identical reason:

```
{"ok": false, "code": "ram_limit_exceeded", "surface": "bash.exec", "reason": "budget-reservation-saturated",
 "limit_bytes": 0, "rearm_threshold_bytes": 0, "observed_peak_bytes": 0, "peak_is_lower_bound": true,
 "metric": "", "trigger_metric": "", "confirmed_pss_bytes": null, "under_report_bound_bytes": 0,
 "pid": 0, "pgid": 0, "tree_complete": true, "members_total": 0, "members_killable": 0,
 "members_unreachable": 0, "grace_ms": 0, "killed_at": null, "ram_breach_observed": false,
 "coincident_timeout": false, "timeout_seconds": null, "containment": "none", "unit": null,
 "ceiling_source": "fleet-budget", "budget_kind": "projection",
 "admission_floor_bytes": 268435456, "fleet_measured_bytes": 23126016,
 "message": "The execution was REFUSED before it started (reason budget-reservation-saturated). Nothing was armed (containment=none)."}
```

## 2. The three payloads (budget blocks, verbatim)

| ts (iso) | fleet_limit_bytes | fleet_reserved_bytes | fleet_remaining_bytes | lane_limit_bytes | lane_reserved_bytes | fleet_measured_bytes | fleet_unmeasured_bytes | admission_floor_bytes |
|---|---|---|---|---|---|---|---|---|
| 2026-12-12T20:56:15.871Z | 5562637516 | 5391835136 | 170802380 | 4171978137 | 268435456 | 23126016 | 268435456 | 268435456 |
| 2026-12-12T20:56:15.182Z | 5642632396 | 5391835136 | 250797260 | 4231974297 | 268435456 | 23126016 | 268435456 | 268435456 |
| 2026-12-12T20:57:36.986Z | 5572224614 | 5391835136 | 180389478 | 4179168460 | 536870912 | 23126016 | 0 | 268435456 |

## 3. The arithmetic — the defect in one sentence

```
fleet_reserved_bytes = 5391835136
20 x 268435456 (256 MiB floor) = 5368709120
5368709120 + 23126016 (measured) = 5391835136   == fleet_reserved_bytes   EXACT
```

The fleet's entire charged occupancy is EXACTLY twenty 256 MiB paper floors plus 23,126,016 B
(22.05 MiB) of real measurement. `fleet_remaining_bytes` (170-250 MB) sits BELOW the 256 MiB
`admission_floor_bytes` (268435456), so every new execution is refused.

**Cause, in one sentence: the pool refuses admissions at 23 MB of real usage because it charges a
256 MiB floor per record** — the paper floor is charged to records that are finished or stranded, so the
fleet budget saturates while the machine is nearly idle.

Corroboration from the same payloads:

- `fleet_reserved_bytes` is CONSTANT (5391835136) across all three refusals while `fleet_limit_bytes`
  MOVES (5562637516 -> 5642632396 -> 5572224614): the charge is static, the ceiling is not — the reserve
  is held by records that consume nothing.
- The third refusal reports `fleet_unmeasured_bytes = 0` yet the reserve is unchanged => the 5.39 GB is
  neither measured nor unmeasured: it is floor.
- `pid = 0`, `containment = "none"`, `killed_at = null`, `members_total = 0`, `ram_breach_observed = false`
  => nothing was armed, nothing was killed, no process was touched. The refusal is fail-closed at admission.
- `ceiling_source = "fleet-budget"`, `budget_kind = "projection"` => the refusal came from the fleet
  budget gate, not from a memory-enforcer observation.

## 4. Operational conclusion (dispatch shape)

Wide fan-out is the WRONG SHAPE on this host while the pool is saturated: three parallel read-only legs
were dispatched and two were refused outright; the legs then ran SERIALLY and completed. This matches POK
`ram-02-release-refused-while-unit-alive` ("Dispatch serial legs, not wide fan-out") and the 0-25 s
release window of the liveness sweep. This lane's legs have been serial for that reason.

## 5. Provenance

- Measured on the running daemon's admission path; the refusals were returned to the agent tool surface
  `bash.exec` (this lane's own read-only merge-prep legs).
- No file was modified by the observation; no daemon was paused, stopped or signalled; no port was probed.
- This file is documentation + one data file: it contains NO credential values, NO keys and NO digests of
  secrets. The numbers above are byte counters and ISO timestamps.
- Third-party corroboration (from the lane's own inputs, not measured here): the devops lane reported 3
  live refusals of the same reason and the base-leg tester reported 2.

## 6. ADDENDUM (2026-12-13) - readings 4 and 5, the observability gap, and the scoped invariance

**Reading 4 - 2026-12-12T21:07:28.060Z** (this lane's own re-preview leg; the next SERIAL leg succeeded - POK `ram-02`):

| fleet_limit_bytes | fleet_reserved_bytes | fleet_remaining_bytes | lane_limit_bytes | lane_reserved_bytes | fleet_measured_bytes | fleet_unmeasured_bytes | admission_floor_bytes |
|---|---|---|---|---|---|---|---|
| 5630462361 | 5399629824 | 230832537 | 4222846770 | 1073741824 | 30920704 | 536870912 | 268435456 |

**Reading 5 - 2026-12-13T01:32:17.682Z** (this lane's post-rework fingerprint preview; refused at admission, nothing executed):

| fleet_limit_bytes | fleet_reserved_bytes | fleet_remaining_bytes | lane_limit_bytes | lane_reserved_bytes | fleet_measured_bytes | fleet_unmeasured_bytes | admission_floor_bytes |
|---|---|---|---|---|---|---|---|
| 5194108108 | 5115400192 | 78707916 | 3895581081 | 268435456 | 15126528 | 268435456 | 268435456 |

### 6.1 The floor count was invariant across the FIRST FOUR readings (an 11-minute window, 20:56:15Z-21:07:28Z) - and it is NOT invariant over time

Reading 4 against readings 1-3: reserve delta 5399629824 - 5391835136 = 7794688 equals measured delta 30920704 - 23126016 = 7794688 EXACTLY, and (5399629824 - 30920704) / 268435456 = 20 UNCHANGED - within that window only the measured part moved.

**Floors do release eventually - the defect is PROMPTNESS plus the 256 MiB floor size.** A later live-snapshot reading (reported via the leader, NOT measured by this lane) showed n = 13 with fleet_remaining_bytes +2,184,890,777 and fleet_measured_bytes 23,089,152; this lane's own reading 5 then measured n = 19 ((5115400192 - 15126528) / 268435456 = 19 EXACTLY). So n moved 20 -> 13 -> 19: it moves BOTH ways as records come and go. The 20 -> 13 drop is the EXISTING sweep/retire path on the UNFIXED live daemon (v0.32.62), not this lane's fix. This agrees with the superseded POK row `ram-guard-01-fleet-ledger-is-per-daemon`: the fleet ledger is in-memory per daemon, a systemd unit is never admitted or refused (only records are), floors release eventually, and the defect is promptness plus the floor size.

### 6.2 Observability gap - the charged paper is invisible in BOTH published sub-totals

| reading | floors charged | visible as fleet_unmeasured_bytes | INVISIBLE |
|---|---|---|---|
| 20:56:15.871Z | 20 | 1 floor (268435456) | 19 floors = 5100273664 B |
| 20:56:15.182Z | 20 | 1 floor (268435456) | 19 floors = 5100273664 B |
| 20:57:36.986Z | 20 | 0 | 20 floors = 5368709120 B |
| 21:07:28.060Z | 20 | 2 floors (536870912) | 18 floors = 4831838208 B |
| 01:32:17.682Z | 19 | 1 floor (268435456) | 18 floors = 4831838208 B |

Across five live readings the pool held 19-20 floors while the published split accounted for 0-2 of them: 4.5-5.0 GiB of charged occupancy appears in NEITHER fleet_measured_bytes NOR fleet_unmeasured_bytes. (1) An operator reading the published snapshot cannot tell what the charge is - an observability gap in the guard's own primary surface. (2) It corroborates, in bytes, that the in-flight window's paper is charged but is not the vanished units' share of fleet_unmeasured_bytes.

### 6.3 Leg framing and the benefit - a function, never a number

LEG B (the paper-floor split, PAPER_FLOOR_CAP_BYTES = 64 MiB) is the SATURATION fix: a record holding no live work charges <= 64 MiB instead of 256 MiB. LEG A (the provable-GONE retirement) is the CORRECTNESS fix - it stops a record being retired while its unit is still alive (paper returned, memory still held), and it is INERT IN PRODUCTION while the deny fence is OFF. Leg A does NOT drain the pool; never write or imply that it does.

Leg B's saving is a FUNCTION: per floor 268435456 - 67108864 = 201326592 B (192 MiB), times n (floor-charged records), and n is DYNAMIC (this lane's readings: 19-20 measured, 13 reported; the lane's readings overall observed 4 to 22). n=13 -> 2.4375 GiB; n=19 -> 3.5625 GiB; n=20 -> 3.75 GiB. Never a frozen total.

### 6.4 Leg A inertness is a gate item, not an assertion

Whether Leg A is inert with the fence unset is the gate's proof (n-legab), not this file's claim. This addendum asserts nothing about it.

### 6.5 The drain actor (verified against the code at the final tip)

The bulk drain is the daemon's own `_liveness_sweep()` (unbounded per pass; emptiness-only decision, guard.py:2238-2241), NOT the boot sweep: boot_sweep touches only systemd units (zero retire/release/reset calls in its body, linux_cgroup.py:865-896) and the ledger is in-memory and empty at boot (budget.py:319-326, which explicitly corrects the old claim). A foreign boot sweep can TRIGGER a burst cross-daemon by stopping up to BOOT_SWEEP_MAX_UNITS = 32 of another daemon's live exec units; the 32 cap bounds the trigger, never the drain. No retirement-reason counter exists (COUNTER_KEYS = 22 keys, guard.py:172-206), so the cause of any given retirement is unrecoverable - the counter must be added. The burst's individual records' provability is OPEN to the follow-up lane.
