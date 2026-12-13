# Live Baseline — QUIESCED state (companion; NOT the "before" reference)

**Read-only companion to `live-baseline-saturated.md`.** The controlled before/after is
anchored to the **saturated** snapshot; this file records the quiet state only so the fix
lane can see the pool's dynamic range. **A quiesced fleet never exercises the refusal
path — it cannot demonstrate the fix.**

Live version **0.32.62** · host `ensemble-vm` · daemon pid 461969 ·
window 2026-12-12T15:02:23Z → 15:13:24Z UTC · READ-ONLY.

---

## 1. One quiesced instant — `generated_at` 2026-12-12T15:13:02Z

```
fleet_limit_bytes        5768326348
fleet_reserved_bytes     1350008832
fleet_remaining_bytes    4418317516
lane_limit_bytes         4326244761
fleet_measured_bytes       7831552
fleet_unmeasured_bytes           0
records                      5   (zero-usage 4, non-zero-usage 1)
```

`fleet_remaining_bytes` (4.12 GiB) is ~20× the saturated value (75–151 MiB) and the
`fleet_reserved_bytes` (1.26 GiB) is ~4.2× the saturated value (5.28 GiB) — with a fleet
**measured** usage of 7.47 MiB against the saturated 22.4 MiB. **The pool's occupancy is
paper, not memory** (POK `ram-01`).

Ledger at this instant: 1 live proc record (`proc-5d1a9520`, reservation 276267008,
usage 7831552, unit `active`) + **4 bash records with process DEAD, unit `inactive`, each
holding 268435456 B with `usage_bytes = 0`**.

---

## 2. The `fleet_reserved_bytes` family — PROVED structure

```
fleet_reserved_bytes = n × 268435456 + fleet_measured_bytes
```

held in **every** sample of the window (15 instants; see the table in
`live-baseline-saturated.md` §6). n observed range **4 → 21**.

### Distinct `fleet_reserved_bytes` values observed — 13

> Divergence from the brief: it lists **8** distinct values; **13** were observed.

| # | fleet_reserved_bytes | fleet_measured_bytes | n | source |
|---|---|---|---|---|
| 1 | 1089359872 | 15618048 | 4 | snapshot 15:09:38Z |
| 2 | 1350008832 | 7831552 | 5 | snapshot 15:13:02Z (quiesced) |
| 3 | 1626230784 | 15618048 | 6 | series T=0 |
| 4 | 2707808256 | 23453696 | 10 | series T=2 / T=4 |
| 5 | 2976243712 | 23453696 | 11 | series T=8 |
| 6 | 3236843520 | 15618048 | 12 | snapshot 15:06:15Z |
| 7 | 3244679168 | 23453696 | 12 | series T=12 |
| 8 | 3513114624 | 23453696 | 13 | series T=14 |
| 9 | 3781550080 | 23453696 | 14 | series T=16 |
| 10 | 4318420992 | 23453696 | 16 | series T=18 |
| 11 | 4855291904 | 23453696 | 18 | series T=22 |
| 12 | 5660577792 | 23433216 | 21 | refusal 15:05:00.081Z / .214Z |
| 13 | 5660598272 | 23453696 | 21 | refusal 15:07:26.618Z |

The brief's headline **805306368** = the `n = 3`, `fleet_measured_bytes = 0` member of this
family — **structurally reachable, never observed** at any sampled instant.

---

## 3. Provenance

Same sources as the saturated artifact: live published snapshot
`/home/nea/agents-ensemble/.agents/shared/state/state.json`; release state
`/home/nea/agents-ensemble/releases/state.json` (`current: v0.32.62`); `/livez` and
`/api/info` → `0.32.62`. No credentials in this file.
