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
