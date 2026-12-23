# RAM Guard and Unit Memory Bounds — Operator Memo

Date: 2026-11-11 · Scope: the per-command RAM guard (bash + proc lanes) and the
`ensemble-main.service` memory bounds · Plan: `.agents/shared/planning/ram-auto-termination/`
(arch `§3.3` dynamic default · `§3.4` operator routing · `§3.5` honesty minimum · `§8` item 5)

> **WHO EXECUTES THIS: the human operator ONLY.** Every systemd mutation, restart and host
> change below is operator-lane — agents must never run them against live. This memo records
> **zero** live mutations; every host number is a read-only observation of 2026-11-11.

**The rate.** Every rate-conditional number here uses the **measured** `R = 1187.7 MiB/s =
1.1599 GiB/s` (median of four bounded runs; harness `scripts/ram_guard_measurements.py`;
provenance `phase2-measurements.md` §2 — supersedes the earlier `1177.9 MiB/s / 1.1503 GiB/s`
transcription, ~0.8 % low). A number from another rate says so.

*Sections (a)–(j) are the operator brief (~2 pages, table-first). Appendices A–H carry the
verbatim honesty set, the truth statement, the operator documentation, the durability posture, the
routed follow-ups, the T4 hand-off note, the persistence facts, and the negative claim.*

---

> ## ⚠️ READ THIS FIRST — the 2026-12-08 tool-level rewrite
>
> **This memo's sections (a)–(j), Appendix C and the algebra in (d) describe the guard AS IT WAS
> BEFORE 2026-12-08.** The tool-level lane
> (`.agents/shared/planning/ram-guard-tool-level/`, branch `fix/ram-guard-tool-level`) replaced the
> *per-execution-only, `MemTotal`-derived* guard with three things: an **available-memory** ceiling
> with an absolute cap, a **fleet-wide reservation budget**, and **kernel-enforced containment** in a
> transient systemd unit.
>
> * **Where this memo and Appendix K disagree, Appendix K wins.**
> * The incident history in (b)/(c), the honesty set in Appendix A, the truth statement in Appendix B
>   and the persistence/durability discussion in Appendix G remain **valid history**; read them as
>   the record of *why* this exists, not as the current contract.
> * The **deployment handover** — the ONE privilege, the verify commands, the grant-if-missing rule,
>   the revert, and the measured probe receipts — lives in
>   `.agents/shared/planning/ram-guard-tool-level/handover-deployment.md`. It is **not duplicated**
>   here; §K.5 and §K.12 point at it.
>
> Sections marked `SUPERSEDED` below keep their bodies for the record only.

---

## LIVE MEASURED VALUES (2026-12-21) — read this first

> **THIS BLOCK IS AUTHORITATIVE.** Every pre-D2 figure elsewhere in this memo — §(d), §(i), §(j),
> §C.1, §C.4, Appendix A item 15, Appendix B, Appendix D and the Appendix I Deferral Register — is
> **SUPERSEDED** by this block. Those places keep their bodies **as the record of why the guard
> exists**; every stale number in them carries an inline
> `SUPERSEDED (pre-D2) — live: <value> (<citation>)` stamp. **Where this block and a historical body
> disagree, this block wins.**
>
> **Measured on the LIVE host** (v0.32.114, `ensemble-main.service`, pid 2103) **at
> 2026-12-21T20:28Z–20:33Z**. Every row carries (a) its citation as `file:line` **in this tree**
> (`c6a99ecd7`) and (b) the time it was read. A figure whose value MOVES (the kill count, the
> budget snapshot) carries the time it was sampled.

| # | Live figure | Value | Citation (this tree) | Measured at (UTC) |
|---|---|---|---|---|
| L1 | per-command ceiling fraction | **0.50 × `MemAvailable` AT SPAWN** | `daemon/services/ram_guard/ceiling.py:60`; `daemon/config.py:1930-1939` | 2026-12-21T20:28Z (code) |
| L2 | per-command ceiling FLOOR | **268435456 B = 256 MiB** | `daemon/services/ram_guard/ceiling.py:64`; `daemon/config.py:1940-1949` | 2026-12-21T20:28Z (code) |
| L3 | per-command ceiling HARD CAP | **4294967296 B = 4 GiB** (`RAM_GUARD_CEILING_HARD_CAP_BYTES`) | `daemon/services/ram_guard/ceiling.py:68`; `daemon/config.py:1950-1958` | 2026-12-21T20:28Z (code) |
| L4 | ceiling formula | `clamp(0.50 × MemAvailable-at-spawn, 256 MiB, 4 GiB)` | `daemon/services/ram_guard/ceiling.py:95-110` | 2026-12-21T20:28Z (code) |
| L5 | ceiling sources (the WHOLE set — there are only three) | `{mem-available, floor-fallback, explicit}` | `daemon/services/ram_guard/ceiling.py:71-73` | 2026-12-21T20:28Z (code) |
| L6 | detection-failure fallback | **256 MiB + `ceiling_source="floor-fallback"` + ONE ERROR line** | `daemon/services/ram_guard/ceiling.py:144-152` | 2026-12-21T20:28Z (code) |
| L7 | fleet budget formula | `max(0, min(0.60 × A, A − D − R, 6 GiB))` | `daemon/services/ram_guard/budget.py:471-510` | 2026-12-21T20:28Z (code) |
| L8 | lane budget | `0.75 × fleet_budget` | `daemon/services/ram_guard/budget.py:512-514` | 2026-12-21T20:28Z (code) |
| L9 | the GRANT | `min(requested, lane_remaining, fleet_remaining)` | `daemon/services/ram_guard/budget.py:541-554`; applied at `daemon/services/ram_guard/budget.py:682-688` | 2026-12-21T20:28Z (code) |
| L10 | fleet fraction / reserve / fleet hard cap / lane fraction | `0.60` / `536870912` (512 MiB) / `6442450944` (6 GiB) / `0.75` | `daemon/config.py:1962-1970`, `:1971-1981`, `:1982-1989`, `:1990-1998` | 2026-12-21T20:28Z (code) |
| L11 | poll interval default | **1000 ms** (bounds `[50, 2000]`) | `daemon/config.py:1900-1907` | 2026-12-21T20:28Z (code) |
| L12 | heartbeat field count | **11** (`HEARTBEAT_KEYS`) | `daemon/services/ram_guard/guard.py:269-282` | 2026-12-21T20:28Z (code) |
| L13 | counter key count | **22** (`COUNTER_KEYS`) | `daemon/services/ram_guard/guard.py:215-249`; pin `tests/unit/services/test_ram_guard_kill_ordering.py:317` | 2026-12-21T20:28Z (code) |
| L14 | endpoint body | 11 + 22 = **33 fields** (`{**heartbeat, **counters}`) | `daemon/routers/resources.py:1460-1476` | 2026-12-21T20:28Z (code) |
| L15 | endpoint auth | browser → **302** `/api/auth/login?return_to=…`; machine (`Accept: application/json`) → **401** + `WWW-Authenticate: Bearer realm="ensemble"` | `daemon/middleware/auth.py:574-620` (the location is built at `:602`) | 2026-12-21T20:32:55Z–20:33:01Z (live curl) |
| L16 | `state.json` — the SANCTIONED operator read surface | **12 top-level keys**: `schema_version, generated_at, boot_epoch, instance_id, fleet_limit_bytes, fleet_reserved_bytes, fleet_remaining_bytes, lane_limit_bytes, fleet_measured_bytes, fleet_unmeasured_bytes, lanes, executions` | `daemon/services/ram_guard/snapshot.py:150-167` (the JSON projection) | 2026-12-21T20:28:14Z |
| L17 | `state.json` values at that read | `fleet_limit_bytes` 5,549,803,929 · `fleet_measured_bytes` 1,993,912,320 · `fleet_reserved_bytes` 2,866,110,464 · `fleet_remaining_bytes` 2,683,693,465 · `lane_limit_bytes` 4,162,352,946 · `fleet_unmeasured_bytes` 134,217,728 · 5 executions · 163 lanes | live file `/home/nea/agents-ensemble/.agents/shared/state/state.json` | 2026-12-21T20:28:14Z |
| L18 | the daemon's OWN unit | `MemoryMax=infinity` · `MemoryHigh=infinity` · `MemorySwapMax=infinity` · `OOMPolicy=stop` · `KillMode=mixed` · `ControlGroup=/system.slice/ensemble-main.service` (**SYSTEM bus**) ⇒ the daemon unit carries **NO cap BY DESIGN** | `systemctl show ensemble-main.service` | 2026-12-21T20:28:22Z |
| L19 | the EXEC units | **USER bus**, `Slice=app.slice`, `MemoryMax` = the granted ceiling, `MemoryHigh=infinity` (never set), `MemorySwapMax=0`, `OOMPolicy=stop`, `KillMode=control-group` | `daemon/services/ram_guard/platform/linux_cgroup.py:606-609`; `systemctl --user show ensemble-exec-*.service` | 2026-12-21T20:28:27Z |
| L20 | exec-unit `MemoryMax` observed | 2,615,090,380 / 3,004,968,140 / 3,155,086,336 / 3,976,480,972 / 4,080,360,242 B (2.44–3.80 GiB) — the five LIVE `systemctl --user show` values, unchanged and correct; the probe measured a full observed range of **0.49 (unit UNVERIFIED)–3.83 GiB (max 4,116,003,840 B)** (the probe's HIGH figures were GB, not GiB; the low end `0.49` has no raw bytes — its unit is UNVERIFIED; the probe's raw bytes are PROBE-sourced and NOT independently verifiable from the repo — the probe report is not in the repo, same provenance as L29). With the units right, the true max observed grant is **3.83 GiB, UNDER the 4 GiB hard cap** ⇒ there is NO contradiction between the observed range and the "absolute ceiling". The ONE real exception: the EXPLICIT path is NOT clamped to the 4 GiB hard cap — `daemon/services/ram_guard/ceiling.py:137-138` returns `int(ceiling_mib) * MIB` directly (the explicit-bytes path `:139-143` likewise), overriding the derived value entirely (docstring `:126-127`); the knob's accepted range is **[64, 65536] MiB** (`daemon/config.py:1745-1758` — `ge=64` at `:1747`, `le=65536` at `:1748`, default `None` at `:1746` ⇒ unset ⇒ the dynamic default), and an out-of-range explicit value ABORTS boot while the guard is ON (`daemon/config.py:1753-1755`). The knob is **UNSET live**: 0 occurrences of `RAM_GUARD_CEILING_MIB` in the install `.env` (`/home/nea/agents-ensemble/.env`), the source `.env` (`/home/nea/ensemble-src/.env`), the unit's effective `Environment` (`systemctl show ensemble-main.service -p Environment`, system bus) and both drop-ins (`10-zero-env-reset.conf`, `20-core-capture.conf`) — measured 2026-12-21T23:29:15Z–23:29:25Z; and the live boot line reports `source=mem-available` (not `explicit`) — `journalctl -u ensemble-main.service`, re-read 2026-12-21T23:29:25Z — which independently proves the explicit path was not taken. | `systemctl --user show` (the range is PROBE-sourced) | 2026-12-21T20:28:27Z |
| L21 | `systemctl list-units 'ensemble-exec-*.service'` on the **SYSTEM** bus | **0 units** — they live on the USER bus | `systemctl list-units` | 2026-12-21T20:28:35Z |
| L22 | daemon cgroup `anon` vs `memory.current` | `anon` 1,280,876,544 B · `memory.current` 1,605,394,432 B (**1.25×** the anon) — this is the concrete proof that `D` is NEVER read from `memory.current` | `/sys/fs/cgroup/system.slice/ensemble-main.service/memory.stat` | 2026-12-21T20:28:35Z |
| L23 | host memory | `MemTotal` 12,239,740 kB · `MemAvailable` 9,188,420 kB | `/proc/meminfo` | 2026-12-21T20:28:35Z |
| L24 | the boot line (the ceiling the daemon actually resolved) | `[RamGuard] started (containment=service reason=capability=available per_exec_ceiling=4294967296 bytes source=mem-available fleet=6117976473 bytes poll_ms=1000 grace_ms=250 confirm_ms=250 fail_closed=false snapshot_published=true)` | `daemon/api.py:6350-6366`; `journalctl -u ensemble-main.service` | 2026-12-21T10:09:52Z |
| L25 | the admission-gate boot line | `ram-guard: admission gate on (mode=measured-anchored margin=268435456 cap=2147483648 unmeasured=2147483648)` — **`cap=` here is the LEDGER reserve cap `RC` (2 GiB), NOT the 4 GiB ceiling hard cap** | `daemon/api.py:6370-6377`; `journalctl -u ensemble-main.service` | 2026-12-21T10:09:52Z |
| L26 | a live ADMISSION (the grant, proved) | `limit_bytes` 3,600,796,057 = `min(4,294,967,296 ; 4,056,205,106 ; 3,600,796,057)` — the proof is in §K.2 | `journalctl -u ensemble-main.service` | 2026-12-21T20:19:18.512Z |
| L27 | a live ADMISSION REFUSAL (the fleet budget biting) | `reason=budget-reservation-saturated`, `requested=4294967296`, `lane_remaining=3909679718`, `fleet_remaining=251388723`, `floor=268435456` ⇒ the grant would have been 251,388,723 < the 256 MiB floor ⇒ **REFUSED before the spawn** | `daemon/services/ram_guard/budget.py:737-744`; `journalctl -u ensemble-main.service` | 2026-12-21T20:30:57Z |
| L28 | per-unit kernel kills (user bus) | **32** `Failed with result 'oom-kill'` events since 2026-12-21T00:00Z · **35** since 2026-12-20T00:00Z — **the count MOVES; it is a live figure, not a constant** | `journalctl --user` | 2026-12-21T20:30:16Z |
| L29 | probe-sourced kill count (PROBE — **not** in this repo) | 19 `CONSTRAINT_MEMCG` kills today, 38 since 2026-12-20 — read-only probe `8e4615bc` on LIVE v0.32.114, anomaly `6465a969`. **The probe report is not in the repo and nothing references it.** | probe-sourced | 2026-12-21 (probe) |

**Arithmetic proofs on the LIVE numbers — stated once, so a reader can check them:**

* `state.json` (L17): `fleet_remaining_bytes` = `fleet_limit_bytes` − `fleet_reserved_bytes` **exactly**
  (2,683,693,465 = 5,549,803,929 − 2,866,110,464), and `lane_limit_bytes` = `int(0.75 ×
  fleet_limit_bytes)` = 4,162,352,946 — the 0.75 × term is **floored to an integer**, so it is exact
  only when the product is integral (at the earlier 2026-12-21T20:18:40Z read it was:
  0.75 × 5,400,902,860 = 4,050,677,145 **exactly**).
* The implied `A` at L17: `fleet_limit / 0.60` = 9,249,673,215 B (8,821.2 MiB) ⇒ at that instant the
  **0.60 term bound**, while the 6 GiB hard cap and the `A − D − R` headroom term did **not**.
  *Proof that the headroom term could not have bound:* if it had, `A` would be
  `fleet_limit + D + R` = 5,549,803,929 + 1,280,876,544 + 536,870,912 = 7,367,551,385 B, and then
  `0.60 × A` = 4,420,530,831 B **<** `fleet_limit` — impossible for the `min`. The 6 GiB cap
  (6,442,450,944 B) exceeds `fleet_limit`, so it did not bind either.
* The live admission (L26): `requested` = `clamp(0.50 × A)` = **4 GiB** (the hard cap bound, so
  `A ≥ 8,589,934,592 B`); `lane_remaining` = 4,123,313,970 − 67,108,864 = **4,056,205,106**;
  `fleet_remaining` **before** this admission's 67,108,864 B reservation = 3,533,687,193 +
  67,108,864 = **3,600,796,057**; `min(4,294,967,296 ; 4,056,205,106 ; 3,600,796,057)` =
  **3,600,796,057** = `limit_bytes` **exactly**.

### WHICH INSTRUMENT BITES FIRST — the ordering (read this before any number)

1. **THE FLEET BUDGET bites at ADMISSION.** It shrinks the grant and **refuses new spawns**
   (`budget-exhausted` / `budget-reservation-saturated`, `daemon/services/ram_guard/budget.py:737-744`).
   A refusal happens **before the spawn**: nothing is armed, `containment=none`, and the command
   never starts. **Live proof: L27** — a refusal at 2026-12-21T20:30:57Z.
2. **THE PER-UNIT KERNEL CAP bites at RUNTIME.** `MemoryMax` fires the instant the unit crosses it
   (L19/L20/L28): the kernel kills that cgroup and systemd records `Failed with result
   'oom-kill'` — the daemon's own sampling lane is **not** involved.
3. **THE 4 GiB PER-COMMAND CEILING NEVER binds**, because the grant is
   `min(requested, lane_remaining, fleet_remaining)` and is therefore **always ≤** the derived
   ceiling (`daemon/services/ram_guard/budget.py:541-554`). The 4 GiB hard cap is a ceiling on the
   **REQUEST**, not on the grant: when the fleet is tight the grant is far below it (L27 — the
   request was the full 4 GiB and the grant was refused outright).
4. **THE 512 KB bash / `ng build` kills are the SAME SHAPE** — a small command is **not** the
   cause. Its unit's **granted** cap was already low and a **sibling payload** in the same cgroup
   crossed it. The kill names the **unit**, not the culprit.

**⇒ The operator's first read is `state.json` (L16/L17), not the endpoint.** The endpoint
(L14/L15) is auth-gated and carries the heartbeat + counters that `state.json` **omits** — see §C.4a.

---

## (a) Measured state — no memory cap exists today

`MemoryMax=infinity` · `MemoryHigh=infinity` · `MemorySwapMax=infinity` · `MemoryAccounting=yes`
— **no cap**, still true on 2026-11-11 *after* the deaths in (b). `systemctl show` prints the
**effective** resolved values, so `infinity` on both is the authoritative proof; the only drop-ins
are `10-zero-env-reset.conf` (lone `Environment=`) and `20-core-capture.conf` (`LimitCORE=`),
neither carrying `Memory*`. Observed: `MemoryCurrent` 7.10 GiB, `memory.peak` 9.726 GiB,
`memory.events` all-zero (`low 0 · high 0 · max 0 · oom 0 · oom_kill 0`).
**Verify:** `systemctl show ensemble-main.service -p MemoryMax -p MemoryHigh -p MemorySwapMax` ·
`ls /etc/systemd/system/ensemble-main.service.d/` — the unit file itself is mode 600 root, so
`systemctl show` (not a grep of the unit) is what an unprivileged operator can rely on.
⇒ **Next free drop-in slot is `30-memory-bounds.conf`.** The unit is a **generated artifact**
(`scripts/upgrade/adopt-unit.sh`): a drop-in survives regeneration, a hand-edit does not.

## (b) The kernel OOM deaths — Oct-30 and Nov-09

Every one is a **kernel `oom-kill`** (`global_oom`, `task_memcg=…/ensemble-main.service`), *not* a
cgroup-cap kill — no cap existed to fire. Arch `E3` records a **unit peak of 7.3 GiB** for the
Oct-30 pair it studied. `anon-rss` below is the kernel's `Killed process` line.

| # | Kernel kill | Unit `Failed with result` | Killed task |
|---|---|---|---|
| 1 | `2026-10-30 10:42:41Z` | `10:43:06Z` `oom-kill` | `python3` 1167115 — 10,333,184 kB ≈ 9.85 GiB |
| 2 | `2026-10-30 11:13:24Z` | `11:13:59Z` `oom-kill` | `python3` 1178590 — 11,161,472 kB ≈ 10.64 GiB |
| 3 | `2026-10-30 19:16:12Z` | `19:16:32Z` `oom-kill` | `python` 1677256 — 10,281,088 kB ≈ 9.80 GiB |
| 4 | `2026-11-09 09:26:27Z` | `09:27:38Z` `oom-kill` | `python` 597787 — 10,631,672 kB ≈ 10.13 GiB |
| 5 | `2026-11-09 09:31:47Z` | `09:32:58Z` `oom-kill` | `python` 598669 — 11,191,760 kB ≈ 10.67 GiB |
| 6 | `2026-11-09 09:42:57Z` | `09:44:07Z` `oom-kill` | `python` 599644 — 11,142,700 kB ≈ 10.63 GiB |

**Six deaths in twelve days, the last two days before this memo** — the death class is **current**,
not historical. **Draft-time disclosure:** the plan and arch carry only #1 and #2; #3 was found on
the same Oct-30 day and #4–#6 on a **second incident day (2026-11-09)** that neither document
mentions. Recorded so the memo does not under-report.

**Reproduce with `-b all`:** `journalctl -k --since <date>` returned **zero** entries for both
windows on this host (a boot-boundary trap that reads as "no OOM happened"):

```bash
journalctl -k -b all --since "2026-10-29" --until "2026-11-01" --no-pager | grep 'Out of memory'
journalctl -k -b all --since "2026-11-09" --until "2026-11-10" --no-pager | grep 'Out of memory'
journalctl -u ensemble-main.service -b all --since "2026-10-29" --no-pager | grep 'oom-kill'
```

## (c) The orphan finding (E8)

**The killing memory was untracked/orphaned — largely children of a dead daemon incarnation — so
no per-command guard could have seen it.** Hence the layering: the guard is the **inner,
preventive** layer over live in-flight trees · the **unit cap is the outer layer** covering the
orphan-across-restarts class · the kernel global OOM is last.

> **Re-check status (draft-time).** T20 could not re-derive the historical attribution (no retained
> record for the incident windows; `memory.stat` is a snapshot, not a time-series). At the sampled
> instant: **no orphans** (no unit process with ppid 1), memory **anon-dominated** (78 % —
> page-cache hypothesis refuted), largest consumers **foreign concurrent workloads sharing the
> unit's cgroup**. So E8 stands as the arch's finding *for the incident windows*, **not**
> re-verified today; what today shows is the same class — unit memory no per-command guard owns.

## (d) SUPERSEDED — the interaction table — re-published with the measured R

> **SUPERSEDED 2026-12-08 — see §K.1 and §K.2.** Every term below derives from `MemTotal`
> (`C = 0.7·T`, the `floor` sum, `X ≤ T − 2.79`). The shipped guard derives the ceiling from
> **`MemAvailable` at spawn**, never from `MemTotal`, and the single `X` bound is replaced by the
> fleet/lane reservation ledger. The body is retained as the record of the pre-fix reasoning.
>
> **SUPERSEDED (pre-D2) — live (measured 2026-12-21T20:28Z; the full table is at the top of this
> memo, "LIVE MEASURED VALUES"):** the `C = 0.7·T` ceiling is **`clamp(0.50 × MemAvailable-at-spawn,
> 256 MiB, 4 GiB)`** (`daemon/services/ram_guard/ceiling.py:95-110`; constants `:60` / `:64` /
> `:68`); the `8,367 MiB` derived default and the `70 %` figure **do not exist in the live code**;
> the `3072 MiB` "knob" row is **not** the live fallback — the live detection-failure fallback is
> **256 MiB with `ceiling_source="floor-fallback"` + ONE ERROR line**
> (`daemon/services/ram_guard/ceiling.py:144-152`), while `RAM_GUARD_CEILING_MIB=3072` remains a
> legal **EXPLICIT operator override** (`daemon/config.py:1745-1758`, bounds `[64, 65536]` MiB,
> `ceiling_source="explicit"`) — never a fallback and never a default. The single `X` bound is
> replaced by the fleet/lane ledger: `max(0, min(0.60 × A, A − D − R, 6 GiB))`
> (`daemon/services/ram_guard/budget.py:471-510`) with `lane = 0.75 × fleet`
> (`daemon/services/ram_guard/budget.py:512-514`). **Every figure in the two tables below is
> pre-D2 and is superseded by that pair.** The tables are retained only as the record of the
> pre-fix arithmetic.

`F_max = C + A + Ω` (`A` 0.15625 GiB) · `floor = D_max 3.5 + F_max + O 1.0 + M_c 0.5` ·
`X ≤ T − 2.79` · `Ω_typ/worst/contended(2) = R·0.45 / 0.70 / 1.21 s`. Here `T = 11.67 GiB` ⇒
**`X ≤ 8.88 GiB`**; `C = 0.7·T = 8.171 GiB` (8,367 MiB); at measured R `Ω = 0.522 / 0.812 / 1.403 GiB`.
**SUPERSEDED (pre-D2) — live: the per-command ceiling is `clamp(0.50 × MemAvailable-at-spawn, 256 MiB,
4 GiB)` (`daemon/services/ram_guard/ceiling.py:95-110`), and the live boot line resolved
`per_exec_ceiling=4294967296` bytes = **4 GiB** (`daemon/api.py:6350-6356`;
`journalctl -u ensemble-main.service`, measured 2026-12-21T10:09:52Z).**

| Scenario (`D_max` 3.5) | `C` | floor @ measured R | Feasible unit cap? |
|---|---|---|---|
| **Derived default, this host** | 8.171 | **14.139 GiB** | **NO — at any R** (gap 5.259 GiB here; **4.447 at R = 0**) |
| Knob **3072 MiB** | 3.0 | **8.968 GiB** | **NO at the measured R** — iff `R ≤ 1.034`; measured **1.1599 exceeds** |
| **N = 2 contended** | 8.171 *or* 3.0 | **14.73** *(3072-frame: 9.56)* | **NO — window EMPTY** at every `C`; 3072-frame closes above `R ≈ 0.598` |
| **General bound at the default** | 0.7T | 0.7T + 5.968 | iff **`T ≥ 26.5 + 2.33·R`** ⇒ **29.19 GiB** here (28.82 at R = 1) |

**SUPERSEDED (pre-D2) — live: every cell of the table above is pre-D2.** The live contract has no
`C`, no `floor` sum and no `X` bound: the ceiling is `clamp(0.50 × MemAvailable-at-spawn, 256 MiB,
4 GiB)` (`daemon/services/ram_guard/ceiling.py:95-110`) and the aggregate bound is the fleet/lane
ledger, `max(0, min(0.60 × A, A − D − R, 6 GiB))` with `lane = 0.75 × fleet`
(`daemon/services/ram_guard/budget.py:471-510`, `:512-514`), recomputed **per admission**
(`daemon/services/ram_guard/guard.py:975-980`). The `3072 MiB` knob row is **not** the live
fallback — the live fallback is **256 MiB / `floor-fallback`** (measured 2026-12-21T20:28Z).

*Provenance:* the arch's first-row floor prints `13.44`, but its own frozen frame yields `14.027`
at R = 1 (its `≈4.45` R = 0 gap reproduces exactly) — **the frame is the contract**, so floors
here are frame-derived then evaluated at the measured R. The earlier `14.717` N = 2 figure used the
superseded `R = 1.1503`; at the measured R it is `14.73`, verdict identical.
**Conservative variant (`D_max` 4.5, the T20 fallback):** derived-default floor **15.139 GiB**,
3072-MiB floor **9.968 GiB** ⇒ under that frame **no cap is feasible here at any `C`, any `R`**.
**SUPERSEDED (pre-D2) — live:** this conservative variant is pre-D2 frame arithmetic; the live
contract has no `D_max` variant, no `floor` sum and no `C` at all. Live: the ceiling is
`clamp(0.50 × MemAvailable-at-spawn, 256 MiB, 4 GiB)`
(`daemon/services/ram_guard/ceiling.py:95-110`) and the aggregate bound is the fleet/lane ledger
(`daemon/services/ram_guard/budget.py:471-510`, `:512-514`), recomputed per admission
(`daemon/services/ram_guard/guard.py:975-980`) — measured 2026-12-21T20:28Z.

| Option | `MemoryHigh` / `MemoryMax` | Verdict |
|---|---|---|
| **RECOMMENDED** — lever (b), knob at 3072 MiB | **`7G` / `8700M`** (8.496 GiB) | Frame-feasible; the guard wins the race only **below `R ≈ 0.486`** (0.755 typical; **0.281** contended). Box margin 0.384 GiB. Its real job is the **orphan class** |
| 7G / `8G` | 8.00 GiB | **REJECTED as primary** — under the frame floor 8.156 ⇒ the cap fires before the kill even at R = 0 |
| 7G / `9G` | 9.00 GiB | Rejected — 9 + 1.79 + 1.0 = 11.79 > 11.672 ⇒ kernel OOM first |
| Throttle-only | `8G` / unset | Rejected as primary — does **not** bound the orphan class |
| Any `X ≥ 12G` | — | **Invalid** — kernel OOMs the box first |
| `C = 4 GiB` (raise-path) | — | **VOID on this host** — floor 9.0 > 8.88 ⇒ empty window |
| `C = 8 GiB` + any cap | — | **Invalid here** — needs X ≥ 13 GiB |

**SUPERSEDED (pre-D2) — live: every row of the option table above is pre-D2 and NO row is applied
to any live unit.** The live cap is a **transient per-execution unit on the USER bus** whose
`MemoryMax` is the granted ceiling `min(requested, lane_remaining, fleet_remaining)`
(`daemon/services/ram_guard/budget.py:541-554`;
`daemon/services/ram_guard/platform/linux_cgroup.py:606-609`), observed live at 2.44–3.80 GiB with
`MemoryHigh=infinity`, `MemorySwapMax=0`, `OOMPolicy=stop`, `KillMode=control-group`
(measured 2026-12-21T20:28:27Z). The daemon's own unit carries **no cap by design**
(`MemoryMax=infinity`, measured 2026-12-21T20:28:22Z). The `3072 MiB` knob in the RECOMMENDED row
is **not** the live fallback (the live fallback is **256 MiB / `floor-fallback`**,
`daemon/services/ram_guard/ceiling.py:144-152`) and is only a legal **explicit** override
(`daemon/config.py:1745-1758`).

⇒ **At the 70 % default, no feasible unit cap exists on this host** — see (i) for the three levers.
**SUPERSEDED (pre-D2) — live: there is no `70 %` default in the shipped code.** The live default is
`clamp(0.50 × MemAvailable-at-spawn, 256 MiB, 4 GiB)` (`daemon/services/ram_guard/ceiling.py:95-110`)
and the live containment is a **transient per-execution unit on the USER bus** whose `MemoryMax` is
the **granted** ceiling `min(requested, lane_remaining, fleet_remaining)`
(`daemon/services/ram_guard/budget.py:541-554`; `daemon/services/ram_guard/platform/linux_cgroup.py:606-609`).
Measured 2026-12-21T20:28:27Z: `MemoryMax` 2.44–3.80 GiB, `MemoryHigh=infinity`, `MemorySwapMax=0`,
`OOMPolicy=stop`, `KillMode=control-group`. The "no feasible unit cap" verdict is a property of the
**pre-D2 frame**, not of the live system.

## (e) Vehicle — the drop-in, canary first

> **LIVE STATUS (measured 2026-12-21T20:28:22Z) — this drop-in was NEVER applied.** The daemon's
> own unit still reads `MemoryMax=infinity` · `MemoryHigh=infinity` · `MemorySwapMax=infinity`
> (`systemctl show ensemble-main.service`), and its drop-in directory still carries only
> `10-zero-env-reset.conf` and `20-core-capture.conf` — **neither carries a `Memory*` directive**.
> The `7G` / `8700M` pair below is a **pre-D2 proposal for the daemon's OWN unit** (an
> Emperor-level host change, §K.12) — it is **not** the guard's cap. The guard's live cap is the
> **transient per-execution unit** on the USER bus (§K.3.h), whose `MemoryMax` is the granted
> ceiling. **Nothing below has been applied to the live host and this section mutates nothing.**

`/etc/systemd/system/ensemble-main.service.d/30-memory-bounds.conf` (next free slot; survives
`adopt-unit.sh`):

```ini
[Service]
MemoryHigh=7G
MemoryMax=8700M
```

**Restart-class** — a drop-in edit does nothing to a running unit.

1. **Canary — live, self-reverting, writes no file:**
   `systemctl set-property --runtime ensemble-main.service MemoryHigh=7G MemoryMax=8700M`, then
   `systemctl show ensemble-main.service -p MemoryHigh -p MemoryMax`. Watch one steady-state
   window: `memory.events` `high` (throttle episodes — *rising* means the band is tight),
   `max` / `oom_kill` (**must stay 0**), `/livez` + `/readyz`.
2. **Persist** at a maintenance window: write the drop-in → `sudo systemctl daemon-reload` →
   restart the unit (or the project's restart wrapper).

> **⚠ Re-measure before persisting.** At drafting `MemoryCurrent` was **7.10 GiB** (peak 9.726
> GiB) — **`7G` sits at or below today's steady state**, so the band would bind continuously
> (`7G` was sized against a 5.3–6.0 GiB band, 2026-10-18). If a fresh reading is above ~6 GiB, lift
> `MemoryHigh` toward — never above — `MemoryMax=8700M`: `MemoryMax` contains, `MemoryHigh` only
> buys reclaim time.

## (f) Verify / rollback

```bash
systemctl show ensemble-main.service -p MemoryMax -p MemoryHigh -p NRestarts
cat /sys/fs/cgroup/system.slice/ensemble-main.service/memory.events
journalctl -u ensemble-main.service -b all --since '-1 h' | grep -Ei 'memory-limit|oom-kill|ram-guard:'
```

`MemoryMax`/`MemoryHigh` read back exactly what you set · **`NRestarts` must not increment**
(record the pre-change value — **1 on this host at drafting**; the plan's "stays 0" predates that
restart) · **`max` / `oom` / `oom_kill` must stay 0** (`high` *is expected* to count throttle
episodes; `max` > 0 means the cap fired — a unit kill, not a box death) · the
`memory-limit|oom-kill` grep stays empty for the window you care about.
**Rollback is symmetric** — remove the drop-in → `daemon-reload` → restart. No residue, no schema,
nothing to undo in the database; the canary needs no rollback file (`--runtime` properties
evaporate at the next start).

## (g) Honesty set + truth statement

Both reproduced **verbatim** — all fifteen honesty items in **Appendix A**, the truth statement and
the standing prohibition in **Appendix B**. Carry one sentence away: **the cgroup cap is the
containment layer, and above ~0.5 GiB/s it — not the guard — is the layer that fires.**

> **THE VERBATIM BODIES CARRY CORRECTION LINES.** Appendix A item 15 and Appendix B are the
> **pre-D2** honesty set; each is preserved unaltered and each now carries a
> **`CORRECTION (2026-12-21, live)`** line immediately after it, naming the live value and its
> `file:line`. Read the correction lines with the quoted bodies — the quotes are the history, the
> corrections are the contract (measured 2026-12-21T20:28Z).

## (h) Supersession note — `resource-cost-control` §8.1

> The `MemoryHigh=7G` / `MemoryMax=8G` figures in
> `.agents/shared/planning/resource-cost-control/phase8-plan.md` §8.1 (D9), echoed into
> `docs/runbooks/resource-cost-control.md` §6, were **never applied** to the unit and are
> **superseded**: `8G` is below the frame floor (rejected as primary above) and the recommended
> pair is `7G` / `8700M`.

## (i) SUPERSEDED — the default is dynamic — the fixed 8 GB figure is superseded

> **SUPERSEDED 2026-12-08 — see §K.1.** The *intent* (a dynamic default) survives; the *formula*
> does not. The dynamic default is now `clamp(0.50 × MemAvailable, 256 MiB, 4 GiB)` — a fraction of
> AVAILABLE memory, hard-capped at 4 GiB. `0.7 × MemTotal` is the defect this rewrite removes.

USER RULING #2 supersedes the commissioned fixed ceiling: with `RAM_GUARD_CEILING_MIB` **unset** the
per-command ceiling is **70 % of the detected effective total RAM** (the daemon's cgroup limit when
finite, else host `MemTotal`), resolved **once at boot**, floored at 64 MiB, **never upper-capped**
(USER RULING #1's intent — disaster prevention, not a constraint on legitimate heavy work — carried
by the no-upper-clamp rule). Here: **8,367 MiB = 8.171 GiB**, `ceiling_source = meminfo`.

**SUPERSEDED (pre-D2) — live (measured 2026-12-21T20:28Z):** the paragraph above describes the
**pre-D2** default and **none of its four figures exists in the shipped code**.
* "70 % of the detected effective total RAM" → **`clamp(0.50 × MemAvailable-at-spawn, 256 MiB,
  4 GiB)`** (`daemon/services/ram_guard/ceiling.py:95-110`; the fraction constant at `:60`).
* "resolved once at boot" → **re-derived PER SPAWN** (`daemon/services/ram_guard/guard.py:982` →
  `:859-878`), from the **ONE `MemAvailable` read per admission**
  (`daemon/services/ram_guard/guard.py:975-980`).
* "floored at 64 MiB" → **256 MiB** (`daemon/services/ram_guard/ceiling.py:64`;
  `daemon/config.py:1940-1949`). 64 MiB survives in TWO ceiling-related places: (i) the EXPLICIT
  ceiling knob's **minimum accepted value** (`ge=64` MiB, `daemon/config.py:1747`; field
  `daemon/config.py:1745-1758`) and (ii) the FLOOR knob's **minimum accepted value**
  (`ge=67108864` B, `daemon/config.py:1942`; field `ceiling_floor_bytes`
  `daemon/config.py:1940-1949`) — while the LIVE floor remains **256 MiB**
  (`daemon/services/ram_guard/ceiling.py:64`). (The paper floor `PAPER_FLOOR_CAP_BYTES`
  (`daemon/services/ram_guard/budget.py:131`, used at `:380` as `max(0, min(self._ceiling_floor_bytes,
  PAPER_FLOOR_CAP_BYTES))`) is DERIVED from the ceiling floor — the 64 MiB constant CAPS it — a per-record paper cap, not an independent ceiling floor.)
* "never upper-capped" → **absolutely capped at 4 GiB**
  (`RAM_GUARD_CEILING_HARD_CAP_BYTES = 4294967296`,
  `daemon/services/ram_guard/ceiling.py:68`; `daemon/config.py:1950-1958`) — the config docstring
  says so verbatim: *"never 70 % of MemTotal, never upper-unclamped"* (`daemon/config.py:1752`).
* "8,367 MiB = 8.171 GiB, `ceiling_source = meminfo`" → the live `ceiling_source` vocabulary is
  **`{mem-available, floor-fallback, explicit}`** (`daemon/services/ram_guard/ceiling.py:71-73`);
  `meminfo` is **not** a live value. The live boot line read
  `per_exec_ceiling=4294967296 bytes source=mem-available` (`daemon/api.py:6350-6356`; measured
  2026-12-21T10:09:52Z).

* **General feasibility bound:** a unit cap coexists with the default iff
  **`T ≥ 26.5 + 2.33·R GiB`** (29.19 GiB here at measured R; 28.82 at R = 1).
* **The three levers — there is no fourth:** **(a) no cap** (kernel OOM is the outer layer —
  today's state, disclosed) · **(b) lower the knob** (`RAM_GUARD_CEILING_MIB=3072` restores the
  preventive arithmetic and makes `7G`/`8700M` the recommended pair) · **(c) resize the host**
  (≥ ~29.2 GiB frame / ~32.5 GiB conservative). **3 GiB is guidance under lever (b) only, never a
  default.**

  **SUPERSEDED (pre-D2) — live:** the three-lever frame belongs to the pre-D2 default. `3072 MiB` is
  **not** the live fallback (the live detection-failure fallback is **256 MiB**,
  `ceiling_source="floor-fallback"`, `daemon/services/ram_guard/ceiling.py:144-152`) and the
  `7G`/`8700M` pair is **not** applied to any unit — the daemon's own unit carries
  `MemoryMax=infinity` **by design** (measured 2026-12-21T20:28:22Z) and the live cap is a
  **transient per-execution unit** on the USER bus whose `MemoryMax` is the granted ceiling
  (`daemon/services/ram_guard/platform/linux_cgroup.py:606-609`). `RAM_GUARD_CEILING_MIB=3072`
  remains a legal **explicit** override (`daemon/config.py:1745-1758`) — an operator choice, never a
  default and never a fallback.
* **The pre-freeze gate (b)** — the "3-vs-8 GiB user confirmation" — is **DISCHARGED** by USER
  RULING #1 (intent) + #2 (mechanism).
* **Raising the fixed figure is VOID, not a lever** — subsumed by the dynamic default: the ceiling
  scales with the host.

## (j) Three host-reality items

1. **The cap covers the ORPHAN class, not the guard's backup** — at the measured rates the
   guard-vs-cap race is **lost above ≈0.5 GiB/s** (0.486 worst frame at `8700M`, knob at 3072 MiB).
   The cap's value is containing what no per-command guard sees: orphans from a previous
   incarnation, foreign workloads in the unit's cgroup, the daemon's own growth.

   **SUPERSEDED (pre-D2) — live (measured 2026-12-21T20:28Z):** the pre-D2 `3072 MiB` knob
   guidance is not live — the knob is UNSET (L20) so the derived default applies; the live
   per-unit cap is the transient per-execution unit's `MemoryMax` = the granted ceiling
   (`daemon/services/ram_guard/platform/linux_cgroup.py:606-609`); `RAM_GUARD_CEILING_MIB=3072`
   remains a legal explicit override (`daemon/config.py:1745-1758`), never the default and never
   the fallback; the live fallback is 256 MiB with `ceiling_source="floor-fallback"`
   (`daemon/services/ram_guard/ceiling.py:144-152`).
2. **At the 70 % default, no feasible unit cap exists on this host** — the bound is
   `T ≥ 26.5 + 2.33·R GiB`, the derived default is 8,367 MiB, and the guard **fires at-or-after
   daemon death** (demand ≈ 4.79 + 8.17 = 12.96 GiB > 11.67 physical). **Retained, disclosed and
   user-accepted.** Do not paper over it: at the default the guard is a **disaster line and
   witness**, and the kernel OOM is a peer layer.

   **SUPERSEDED (pre-D2) — live (measured 2026-12-21T20:28Z):** the `70 %` default and the
   `8,367 MiB` derived default **do not exist in the shipped code**. The live derived default is
   `clamp(0.50 × MemAvailable-at-spawn, 256 MiB, 4 GiB)`
   (`daemon/services/ram_guard/ceiling.py:95-110`) and the live boot line resolved
   `per_exec_ceiling=4294967296` bytes = **4 GiB** (`daemon/api.py:6350-6356`; measured
   2026-12-21T10:09:52Z) — i.e. the hard cap bound, on a host whose `MemAvailable` was
   9,188,420 kB at 2026-12-21T20:28:35Z. The live aggregate bound is the fleet/lane ledger
   (`daemon/services/ram_guard/budget.py:471-510`, `:512-514`), not `T ≥ 26.5 + 2.33·R GiB`.
   The "guard as a disaster line" verdict belongs to the pre-D2 frame and does **not** describe the
   live system, whose per-unit `MemoryMax` is the granted ceiling and whose fleet budget refuses
   new spawns instead (live refusal: 2026-12-21T20:30:57Z).
3. **The levers are no-cap / lower-the-knob / resize** (see (i)); 3 GiB is guidance under lever (b)
   only. **"Raise to 4 GiB by the same formula" is void here** — floor 9.0 GiB already exceeds the
   8.88 GiB box bound.

   **SUPERSEDED (pre-D2) — live (measured 2026-12-21T20:28Z):** the "raise to 4 GiB is void"
   verdict is **REVERSED** — 4 GiB is the live hard cap on the DERIVED ceiling (0.50 × MemAvailable-at-spawn, floor 256 MiB, re-derived per spawn); the EXPLICIT `RAM_GUARD_CEILING_MIB` path (row L20) is **not** clamped to it (`daemon/services/ram_guard/ceiling.py:137-138` returns `int(ceiling_mib) * MIB` directly).
   (`RAM_GUARD_CEILING_HARD_CAP_BYTES`, `daemon/services/ram_guard/ceiling.py:68`;
   `daemon/config.py:1950-1958`; boot line `per_exec_ceiling=4294967296`, measured
   2026-12-21T10:09:52Z); the live aggregate bound is the fleet/lane ledger
   (`daemon/services/ram_guard/budget.py:471-510`, `:512-514`); "3 GiB" survives only as guidance
   under the explicit-override lever.

**SUPERSEDED (pre-D2) — live (measured 2026-12-21T20:28Z):** items 1 and 3 above still carry the
pre-D2 `3072 MiB` / `3 GiB` knob guidance and the "raise to 4 GiB is void" verdict. Live:
`RAM_GUARD_CEILING_MIB=3072` is a legal **explicit** override (`daemon/config.py:1745-1758`) but is
**never** the default and **never** the fallback; the live detection-failure fallback is **256 MiB**
with `ceiling_source="floor-fallback"` (`daemon/services/ram_guard/ceiling.py:144-152`); and the
**4 GiB** figure is now the **hard cap on the DERIVED ceiling** (0.50 × MemAvailable-at-spawn, floor 256 MiB, re-derived per spawn); the EXPLICIT `RAM_GUARD_CEILING_MIB` path (row L20) is **not** clamped to it (`daemon/services/ram_guard/ceiling.py:137-138` returns `int(ceiling_mib) * MIB` directly).
(`RAM_GUARD_CEILING_HARD_CAP_BYTES`, `daemon/services/ram_guard/ceiling.py:68`;
`daemon/config.py:1950-1958`) — it is **live and binding** (the boot line resolved
`per_exec_ceiling=4294967296`, measured 2026-12-21T10:09:52Z), so the pre-D2 "4 GiB is void"
verdict is **reversed**.

### The single-tree qualifier (T13)

The `7G` / `8700M` pair is a **SINGLE-TREE claim**. Two simultaneous full-ceiling breaches demand
≈ 6 GiB of trees + a 3.5 GiB daemon ≈ **9.5 GiB on an 11.67 GiB box** — past what per-tree
arithmetic rescues; the N = 2 unit-cap window is **EMPTY** at the measured R (derived floor
14.73 GiB; even the 3072 frame's 9.56 GiB exceeds the 8.88 GiB box bound). In that frame the
**kernel OOM is the residual layer**. **A disclosure, not a design target.**

**SUPERSEDED (pre-D2) — live (measured 2026-12-21T20:28Z):** the `7G`/`8700M` pair is **not applied
to any unit**. The daemon's own unit is uncapped by design (`MemoryMax=infinity`,
`MemoryHigh=infinity`, `MemorySwapMax=infinity`, `ControlGroup=/system.slice/ensemble-main.service` —
SYSTEM bus; measured 2026-12-21T20:28:22Z) and the live cap is a **transient per-execution unit
on the USER bus** whose `MemoryMax` is the **granted** ceiling
(`min(requested, lane_remaining, fleet_remaining)`,
`daemon/services/ram_guard/budget.py:541-554`), observed live at 2.44–3.80 GiB with
`MemoryHigh=infinity`, `MemorySwapMax=0`, `OOMPolicy=stop`, `KillMode=control-group`
(`daemon/services/ram_guard/platform/linux_cgroup.py:606-609`; measured 2026-12-21T20:28:27Z).
The `14.73 GiB` / `9.56 GiB` frame floors above are pre-D2 arithmetic and are superseded by the
fleet/lane ledger.

---

## Appendix A — Honesty minimum: all fifteen items, verbatim

Source: arch `§3.5`. Items **1–9b** are the iteration-002 verbatim bodies (the arch's current
text, which points at them as "unchanged"); items **10–15** are its quoted bodies. Bold lead-in
labels are the only addition — the sentences are unmodified.

**1.** overshoot law `≈ rate × (poll + confirm + grace)` — typical `R × 0.45 s`, worst `R × 0.70 s`, contended `R × 1.21 s` at two simultaneous breaches, with shipped numbers (≈0.45–1.21 GiB at 1 GiB/s)

**2.** setsid escapees are *measured* (descendant closure) but **not killable** by the group kill — the reaper's stamp sweep is the bash-lane backstop, and the proc lane has **no** such net

**3.** **orphans from previous daemon incarnations are not covered — only the unit cap covers that class** (proven Oct-30)

**4.** per-tree scope: aggregate exposure = Σ live ceilings + daemon band

**5.** a killed legitimate heavy command is a real cost — raise by arithmetic, never intuition

**6.** tree-RSS/PSS ≠ cgroup accounting — never cross-compare with `memory.current`

**7.** no unit cap exists by default (present tense + verify command + REGENERATED-unit note)

> **Actualised here:** *"the unit has no memory cap today"* — see (a): `MemoryMax=infinity`,
> `MemoryHigh=infinity`, no `Memory*` directive in the unit or its drop-ins. Verify with
> `systemctl show ensemble-main.service -p MemoryMax -p MemoryHigh` (effective values — the
> authoritative resolution; the unit file is mode 600 root) and
> `ls /etc/systemd/system/ensemble-main.service.d/`. **The unit file is REGENERATED** by
> `scripts/upgrade/adopt-unit.sh`, so a hand-edited unit reverts — put a **drop-in** at
> `30-memory-bounds.conf` instead.

**8.** **swap is not a safety net** — the daemon died with 203 MiB swap used *and* with 7.4 GiB used; swapped-out pages are invisible to an RSS metric (state the scope)

**9.** watchdog liveness is load-bearing — dedicated threads, never coroutines; **a wedged lane (a `/proc` read that never returns) stalls the kill path, never the measurement path — `last_lane_progress_at` frozen is the signal, the unit cap is the backstop** *(iteration 002)*

**9b.** **an instance-less spawn (`instance_id is None`) is not registered with the guard in v1** — a ballooning tree from such a call is invisible to the guard and only the unit cap covers it *(iteration 002, §16.3)*..

**10. The enforced threshold is not the configured ceiling.** The ENFORCED trigger threshold is not the configured ceiling. An over-counted tree (summed RSS over the threshold, summed PSS under the ceiling) is re-armed at `ceiling + min(summed_rss − summed_pss, 32 MiB)` — and the threshold is RATCHETED (it never decreases) — and it re-confirms only after a further 128 MiB of growth. The tree's real (shared-page) footprint can therefore reach `F_max` — ≈3.86 GiB at R = 1 GiB/s, i.e. **≈0.86 GiB (≈29 %) above the configured 3 GiB** — before the kill completes. The envelope reports BOTH numbers: `limit_bytes` (configured) and `rearm_threshold_bytes` (enforced trigger). A bounded re-arm can also MISS a genuinely-bad tree: if the shared double-count shrinks, summed RSS under-reports the real growth and the tree can exceed the configured ceiling before the confirm runs.

> **Arch note (binding):** *"the resolved ceiling"* replaces *"the configured ceiling"*
> throughout. The envelope-side facts live in the Phase 3/4 lane docs
> (`daemon/services/ram_guard/verdict.py`, `daemon/tools/bash.py`) — see Appendix C.4.

**11. The PSS confirm is FAIL-OPEN.** If the confirm fails or exceeds its 250 ms deadline the tree is KILLED on the RSS evidence alone, so a legitimate fork-heavy command can be killed on a confirm timeout. The confirm rate is bounded (one confirm per 128 MiB of growth) to bound that exposure. On this host the confirm costs ≈35 ms median / 130–146 ms p95 at a 3 GiB tree, so a timeout is not expected below ≈20 GiB of tree total — beyond this host's physical RAM. The deadline is a POST-HOC elapsed check — the underlying `/proc` read is uninterruptible (`proc_readers.py:127-133` shape) — so a read that never returns holds the kill path until the daemon restarts; it never holds the tick.

**12. The proc-lane verdict is QUERY-ONLY.** The proc lane's RAM verdict is QUERY-ONLY: `proc_run` returns a process handle before any breach can exist, so the typed `ram_limit_exceeded` envelope is delivered by the BASH lane's return string only. In the proc lane the verdict is surfaced by `proc_status` as a `ram_breach:` line plus a flat `ram_killed: true` (added as lines, never replacing the block). An agent that never calls `proc_status` after a proc run will NOT see the RAM verdict in the `proc_run` result — it must poll `proc_status` (the same obligation it already has for `timed_out` and `user_stopped`).

**13. The daemon is not the reaper of a killed tree's grandchildren.** The guard kills a GROUP. The daemon reaps only its DIRECT child (the pre-existing `await proc.wait()`). Grandchildren are re-parented to init/PID 1, which reaps them; a transient `Z` member of a grandchild is init's business, not the guard's. The guard never forks and never races the direct-child reap.

**14. The typed error is guaranteed only while the tool call is IN FLIGHT.** The typed `ram_limit_exceeded` envelope is delivered by the bash lane's return string only while the tool call is in flight. A breach that fires after the call has returned — the ordinary `cmd &` shape, where the shell exits with `EXIT CODE: 0` and a surviving grandchild balloons — reaches no caller: the tool has already returned. Such post-return kills surface via the DURABLE EVENT and the guard endpoint (`GET /api/resources/ram-guard`), which the agent does not automatically see. **There is NO agent-injection channel for post-return breaches in v1** (a routed follow-up); an agent that backgrounds work and never checks the endpoint will not learn of a post-return kill. The Objective and Success-Criterion-3 assertions are scoped accordingly: the typed error is an IN-FLIGHT guarantee.

**15. The default ceiling is dynamic and host-derived.** When `RAM_GUARD_CEILING_MIB` is unset the ceiling is 70 % of the detected effective total RAM (the daemon's cgroup limit when finite, else host MemTotal), resolved once at boot; `limit_bytes` in every envelope is the RESOLVED value. Changing the host's RAM or the unit's memory limit does NOT re-derive a running guard — restart the daemon to re-resolve. On this host the resolved default is 8,367 MiB, at which the guard fires at-or-after daemon death (item above): operators who want prevention, not witness, lower the knob (3072 MiB restores the preventive arithmetic).

> **CORRECTION (2026-12-21, live) — the pre-D2 figure X is superseded: the live value is Y
> (`file:line`).** Item 15 above is the **verbatim** pre-D2 honesty body and is preserved
> unaltered. Its live replacements:
> * "70 % of the detected effective total RAM" → **`clamp(0.50 × MemAvailable-at-spawn, 256 MiB,
>   4 GiB)`** — `daemon/services/ram_guard/ceiling.py:95-110` (the fraction constant at `:60`).
> * "resolved once at boot" → **re-derived PER SPAWN**, from the ONE `MemAvailable` read per
>   admission — `daemon/services/ram_guard/guard.py:982` → `:859-878`, and `:975-980`.
> * "the resolved default is 8,367 MiB" → the live boot line resolved
>   `per_exec_ceiling=4294967296` bytes = **4 GiB** (`daemon/api.py:6350-6356`; measured
>   2026-12-21T10:09:52Z); the hard cap is `RAM_GUARD_CEILING_HARD_CAP_BYTES`
>   (`daemon/services/ram_guard/ceiling.py:68`; `daemon/config.py:1950-1958`).
> * "the guard fires at-or-after daemon death" → **reversed**: the live per-unit `MemoryMax` is
>   the granted ceiling (`daemon/services/ram_guard/budget.py:541-554`) and the live aggregate
>   bound is the fleet/lane ledger (`daemon/services/ram_guard/budget.py:471-510`, `:512-514`),
>   which **refuses new spawns** rather than witnessing a host death (live refusal:
>   2026-12-21T20:30:57Z).
> * "lower the knob (3072 MiB …)" → `RAM_GUARD_CEILING_MIB=3072` is a legal **explicit** override
>   (`daemon/config.py:1745-1758`, bounds `[64, 65536]` MiB, `ceiling_source="explicit"`); it is
>   **never** a default and **never** a fallback. The live detection-failure fallback is **256 MiB**
>   with `ceiling_source="floor-fallback"` + ONE ERROR line
>   (`daemon/services/ram_guard/ceiling.py:144-152`).
> * "Changing the host's RAM … does NOT re-derive a running guard — restart the daemon" →
>   **reversed**: the ceiling is re-derived **per spawn**; no restart is needed.
>   **Measured at: 2026-12-21T20:28Z (code) / 2026-12-21T10:09:52Z (boot line).**

### Lane addition — **not one of the fifteen** (Phase-3 / leader-routed)

**The deferred kill: a tree can outlive the bash timeout by ≤ ~1.31 s** (the §18.4-derived 1308 ms wait). In the narrow window
where the guard holds the episode claim and does **not** kill (a refusal, a transient re-arm, or
a still-pending record), the bash timeout arm **defers its own signal** until after the bounded
verdict wait — so the tree can survive up to **≤ ~1.31 s past the bash timeout**. The *wait* is
B20-pinned (`wait_deadline_ms = RAM_GUARD_PENDING_MAX × T_service_worst_ms + WAIT_SLACK_MS
= 2 × 529 + 250 = 1308 ms`, widening with the installed guard's own grace/confirm knobs); the
*kill latency after that wait is **not** bounded by anything in this design*. Mechanism:
`daemon/tools/bash.py` — `timeout_kill_deferred` is set when `_ram_claim_held(record)`, and the
deferred `_kill_process` runs only after `await _await_ram_verdict(...)` returns (never at all
if that verdict is a RAM kill).

---

## Appendix B — The truth statement (verbatim)

Source: arch `§3.4` — "The truth statement (binding, replaces the withdrawn L110 claim)".

> "The guard completes before the unit cap fires **only while the tree's allocation rate R stays at or below the pair's headroom divided by the overshoot law** — at the lowered 3072 MiB knob and `8700M`, that is ≈0.49 GiB/s (worst frame; ≈0.76 typical; ≈0.28 contended). At the 70 % default no feasible unit cap exists on hosts below ~26.5 GiB, and on this host the derived default (8.17 GiB) fires at-or-after daemon death — the guard is then a **disaster line and witness**, which the user's ruling accepts. **'The guard always completes before a unit kill' must not appear in the memo, the runbook, or any acceptance criterion.** Restoring the preventive layering requires the knob lowered or the host resized — never a different default rule."

> **CORRECTION (2026-12-21, live) — the truth statement above is the VERBATIM pre-D2 binding text
> and is preserved unaltered; its figures are superseded.** Live (measured 2026-12-21T20:28Z):
> * the "lowered 3072 MiB knob" and the `8700M` unit-cap pair are **pre-D2**. The live cap is a
>   **transient per-execution unit on the USER bus** whose `MemoryMax` is the **granted** ceiling
>   `min(requested, lane_remaining, fleet_remaining)`
>   (`daemon/services/ram_guard/budget.py:541-554`;
>   `daemon/services/ram_guard/platform/linux_cgroup.py:606-609`) — observed live at
>   **2.44–3.80 GiB** with `MemoryHigh=infinity`, `MemorySwapMax=0`, `OOMPolicy=stop`,
>   `KillMode=control-group` (measured 2026-12-21T20:28:27Z). The daemon's own unit carries
>   **no cap by design** (`MemoryMax=infinity`, SYSTEM bus, measured 2026-12-21T20:28:22Z).
> * "the 70 % default" and "the derived default (8.17 GiB)" → the live default is
>   `clamp(0.50 × MemAvailable-at-spawn, 256 MiB, 4 GiB)`
>   (`daemon/services/ram_guard/ceiling.py:95-110`), resolved **per spawn**
>   (`daemon/services/ram_guard/guard.py:982` → `:859-878`); the live boot line resolved
>   `per_exec_ceiling=4294967296` bytes = **4 GiB** (`daemon/api.py:6350-6356`; measured
>   2026-12-21T10:09:52Z).
> * "the guard is then a disaster line and witness" → **reversed in the live contract**: the
>   kernel enforces the per-unit cap **before** any sampling verdict, and the fleet/lane ledger
>   **refuses** new spawns when the host is short (`daemon/services/ram_guard/budget.py:737-744`;
>   live refusal at 2026-12-21T20:30:57Z).
> * The **standing prohibition below is unchanged and still binding** — the withdrawn claim must
>   not appear as an assertion anywhere, and this correction does not reinstate it.

**Standing prohibition (binding on this memo, every runbook here, every acceptance criterion):**
the withdrawn claim named inside the statement above must not appear. It does not — the phrase
survives **only** inside verbatim reproductions of the prohibition itself (grep evidence in the
commission report), never as an assertion.

---

## Appendix C — Operator documentation

### C.1 The knobs — the pre-2026-12-08 set (EXTENDED, see §K.1/K.2/K.9)

> **EXTENDED 2026-12-08.** The knobs below are the original set and remain valid; the tool-level fix
> added the ceiling / fleet / lane / containment / swap / snapshot knobs. The **complete and current**
> table (with defaults and meanings) is the handover's §1
> (`.agents/shared/planning/ram-guard-tool-level/handover-deployment.md`) and the source of truth is
> **`daemon/config.py:1655-2116`** (the whole `RamGuardConfig` section — **NOT** `:1400-1560`, which
> was the pre-D2 anchor and is now wrong; the live knob lines are listed per-row below). The bare
> master switch is still `ENSEMBLE_RAM_GUARD`.

| Knob | Default | Bounds | Notes |
|---|---|---|---|
| `ENSEMBLE_RAM_GUARD` | **ON** | absent / empty / whitespace ⇒ ON; `0`,`false`,`no`,`off` (case-insensitive) ⇒ OFF | **Not** a pydantic field — parsed *before* config construction (B26). Restart-required. |
| `RAM_GUARD_CEILING_MIB` | **unset ⇒ `clamp(0.50 × MemAvailable-at-spawn, 256 MiB, 4 GiB)`** | explicit `[64, 65536]` MiB | `daemon/config.py:1745-1758`. An EXPLICIT value is honoured **as asked** (`ceiling_source="explicit"`, `daemon/services/ram_guard/ceiling.py:137-138`) and is **exempt from the admission floor** (`daemon/services/ram_guard/guard.py:985-990`). The DERIVED value is floored at **256 MiB** (`RAM_GUARD_CEILING_FLOOR_BYTES`, `daemon/services/ram_guard/ceiling.py:64`) and **absolutely capped at 4 GiB** (`RAM_GUARD_CEILING_HARD_CAP_BYTES`, `daemon/services/ram_guard/ceiling.py:68`) — the pre-D2 "floored at 64 MiB / never upper-capped" is **superseded**. An out-of-range **explicit** value while ON **aborts boot** (`ValidationError` out of `load_config`) — never silently clamped. |
| `RAM_GUARD_POLL_INTERVAL_MS` | **`1000`** | `[50, 2000]` | `daemon/config.py:1900-1907` — the live default is **1000 ms**, **not** the pre-D2 `200` (the live boot line prints `poll_ms=1000`, measured 2026-12-21T10:09:52Z). Tick cadence; one shared `/proc` scan per tick for all spawns (~9–10 ms at ~251 pids). |
| `RAM_GUARD_GRACE_MS` | `250` | `[0, 2000]` | TERM → KILL grace; `0` is legal and deliberate (hard quarantine). |
| `RAM_GUARD_PSS_CONFIRM_DEADLINE_MS` | `250` | `[50, 2000]` | One-shot PSS confirm deadline; expiry ⇒ kill on RSS evidence (fail-open, item 11). |
| `RAM_GUARD_RESERVE_MARGIN_BYTES` | `268435456` (256 MiB) | `ge=0`; `floor + margin ≤ reserve_cap` (validator, boot abort) | The growth margin `M` a SAMPLED execution carries as ledger paper (v0.32.49): `reservation = clamp(measured + M, floor, min(ceiling, RC))`. |
| `RAM_GUARD_RESERVE_CAP_BYTES` | `2147483648` (2 GiB) | `≤ fleet_hard_cap // 2` (k = 2 — validator, boot abort) | The per-execution LEDGER cap `RC` — never `MemoryMax`; the kernel enforces the ceiling independently of the ledger. |
| `RAM_GUARD_UNMEASURED_BUDGET_BYTES` | `2147483648` (2 GiB) | `[ceiling_floor, fleet_hard_cap]` (validator, boot abort) | The cap `U` on the total PROVISIONAL paper (in-flight + registered-unsampled): a projection can never push the paper past `min(U, L − F)`. |
| `RAM_GUARD_ADMISSION_GATE` | **ON** | empty ⇒ ON; `0`,`false`,`no`,`off` ⇒ OFF | **OFF disables ONLY the pre-spawn refusal** (the v0.31.68 posture) — registration, measurement and the kill ladder stay armed; the surgical brake for exactly the 2026-12-10 starvation class. The master `ENSEMBLE_RAM_GUARD` switch remains the full no-op. |

**The D2/D3 knobs (measured 2026-12-21T20:28Z) — the derived-ceiling and fleet-budget constants.**
Every row below is a **module constant mirrored by a config field**; the module constant is the
authority for the derivation, the config field is the operator's override.

| Knob | Live default | Bounds | Citation | What it is |
|---|---|---|---|---|
| `RAM_GUARD_CEILING_FRACTION` | **`0.50`** | `gt=0`, `le=1` | `daemon/config.py:1930-1939`; `daemon/services/ram_guard/ceiling.py:60` | The fraction of **`MemAvailable`-AT-SPAWN** one execution may hold. **NOT** the fleet fraction, and **never** a fraction of `MemTotal`. |
| `RAM_GUARD_CEILING_FLOOR_BYTES` | **`268435456`** (256 MiB) | `ge=67108864` | `daemon/config.py:1940-1949`; `daemon/services/ram_guard/ceiling.py:64` | The clamp's **LOWER BOUND** and the **admission floor**; also the **stated fallback** when `MemAvailable` is unreadable (`ceiling_source="floor-fallback"`, `daemon/services/ram_guard/ceiling.py:144-152`). |
| `RAM_GUARD_CEILING_HARD_CAP_BYTES` | **`4294967296`** (4 GiB) | `ge=268435456` | `daemon/config.py:1950-1958`; `daemon/services/ram_guard/ceiling.py:68` | caps the DERIVED ceiling (0.50 × MemAvailable-at-spawn, floor 256 MiB, re-derived per spawn); the EXPLICIT `RAM_GUARD_CEILING_MIB` path (row L20) is **not** clamped to it. **Live and binding**: the boot line resolved `per_exec_ceiling=4294967296` (`daemon/api.py:6350-6356`; measured 2026-12-21T10:09:52Z). |
| `RAM_GUARD_FLEET_FRACTION` | **`0.60`** | `gt=0`, `le=1` | `daemon/config.py:1962-1970` | The **`0.60 × A`** term of the fleet budget. **This is the FLEET fraction — it is NOT the per-command fraction (0.50).** |
| `RAM_GUARD_FLEET_RESERVE_BYTES` | **`536870912`** (512 MiB) | `ge=0` | `daemon/config.py:1971-1981` | The safety reserve `R` in `A − D − R`. |
| `RAM_GUARD_FLEET_HARD_CAP_BYTES` | **`6442450944`** (6 GiB) | `ge=1073741824` | `daemon/config.py:1982-1989` | The fleet budget's **absolute cap** — the third member of the `min`. |
| `RAM_GUARD_LANE_FRACTION` | **`0.75`** | `gt=0`, `le=1` | `daemon/config.py:1990-1998`; `daemon/services/ram_guard/budget.py:512-514` | The per-INSTANCE share: `lane_budget = 0.75 × fleet_budget`. |

> **UPGRADE NOTE (v0.32.49, loud by design).** The measured-anchored ledger's boot validators are
> COUPLED across knobs, so a pre-existing operator setting that was valid before v0.32.49 can now
> **abort the boot** with a `ValueError` (never silently clamped): `RAM_GUARD_FLEET_HARD_CAP_BYTES`
> below 4 GiB (e.g. 3 GiB) violates `reserve_cap ≤ fleet_hard_cap // 2` against the default
> `RAM_GUARD_RESERVE_CAP_BYTES` = 2 GiB, and `RAM_GUARD_CEILING_FLOOR_BYTES` ≥ 2 GiB violates
> `floor + margin ≤ reserve_cap` against the default 256 MiB margin. Either shape refuses the boot
> until the operator re-balances the pair (raise the hard cap to ≥ 2 × the reserve cap, or lower
> the floor/margin into the cap) — or sets `ENSEMBLE_RAM_GUARD=0`, which bypasses validation.
> This is the documented fail-closed direction: a config the ledger cannot honour must never be
> guessed into a budget.

**Module constants — not knobs** (no env surface; a change is a code change):
`RAM_GUARD_REARM_MAX_EXTRA_BYTES = 33554432` · `RAM_GUARD_REARM_MIN_GROWTH_BYTES = 134217728` ·
`RAM_GUARD_PENDING_MAX = 2` · `RAM_GUARD_GRACE_POLL_SLICE_SECONDS = 0.025` · `WAIT_SLACK_MS = 250` ·
reader caps `RAM_GUARD_MAX_TREE_DEPTH = 32` / `RAM_GUARD_MAX_TREE_NODES = 256` ·
`RAM_GUARD_SWEEP_EVERY_TICKS = 25` · `RAM_GUARD_RELEASED_CACHE_MAX = 256` ·
the contained-liveness + refusal-view constants (v0.32.75):
`RAM_GUARD_UNIT_EMPTY_TICKS = 2` (the two CONSECUTIVE empty-cgroup observations a contained
execution needs before its liveness flips) ·
`RAM_GUARD_HOLDERS_TOP_N = 8` · `RAM_GUARD_HOLDERS_LINE_MAX_CHARS = 1024` (the refusal's
holder-view bounds — how many holders the refusal carries, and how long the rendered line may be) ·
`NO_CONTROLGROUP_LATCH_MAX = 512` (the NO-ControlGroup WARNING latch's cap — one warning per
unit, not one per second) ·
the in-flight TTL net `INFLIGHT_TTL_S = 5.0` (v0.32.49 — the never-registered
admission's paper is reclaimed by the tick's reconciliation, counted in
`ram_budget_inflight_reclaimed`) ·
the reconcile-fence latch `RAM_GUARD_RECONCILE_LATCH_REARM_SUCCESSES = 10` /
`RAM_GUARD_RECONCILE_LATCH_REARM_SECONDS = 60.0` (v0.32.54 — the two re-arm legs
of the latched WARNING; the failure counter is `ram_budget_reconcile_failures`,
see C.3.c).

**The yaml block is comment-only** — do not add `ram_guard:` keys to `config.yaml`; the env tier
is the contract, and yaml-vs-env precedence has bitten this repo before.

### C.2 Turning the guard off (no code revert)

```bash
# the daemon's environment (the install's .env), then restart the daemon
ENSEMBLE_RAM_GUARD=0
```

**OFF is a complete no-op:** no guard object is constructed, no thread, no registration, no
measurement, **zero DB queries, zero `/proc` reads**, `app.state.ram_guard is None`, and exactly
one INFO line at lifespan start — grep it as proof of intent:

```
[RamGuard] OFF — ENSEMBLE_RAM_GUARD=0 (no thread, no registration, no measurement)
```

The bash and proc lanes then behave byte-identically to pre-feature output.

### C.2b Supported platforms — Linux is the only IMPLEMENTED enforcer (the SEAM is general)

> **UPDATED 2026-12-08 — see §K.7.** Linux is still the only platform with an enforcer
> *implemented*. The difference: the platform is now a **seam**, and a platform with no enforcer is
> **REFUSED by name** (`containment-unavailable: no memory enforcer for Darwin (macos-rlimit not
> implemented)`) instead of the guard being silently inert. The pre-fix "inert on non-Linux"
> behaviour is now reachable only by explicitly setting `RAM_GUARD_CONTAINMENT=tracked`.

The RAM guard is **Linux-only**. On any non-Linux platform (`sys.platform` not starting with
`linux`) the guard is completely inert: `_boot_ram_guard` does **not** construct a `RamGuard`,
sets `app.state.ram_guard = None`, calls `set_ram_guard(None)`, and emits exactly one boot
INFO line:

```
[RamGuard] OFF — platform <sys.platform> unsupported
```

There is no guard thread, no registration, no `/proc` reads, and no footer on bash/proc output —
bash behaves exactly as it did pre-v0.29.21 (unguarded). The belt-and-braces `RamGuard.register`
refuses registration with `refused:platform-unsupported` if a guard is ever constructed manually
on a non-Linux host, but that path is not reachable through the normal boot flow, so
`refused:platform-unsupported` does **not** appear in production output on a Linux daemon.

**OFF beats validation (B26).** `load_config` parses the bare switch **first**; while OFF it
passes a `model_construct`-ed config that bypasses both validation and the settings sources, so
an out-of-range `RAM_GUARD_CEILING_MIB` (env **or** yaml) **does not abort the boot**. Enabling
later with that bad value still aborts at *that* boot — a misconfigured guard cannot be silently
enabled.

### C.3 Counters — the exact ordered set, **22 keys**, **no `p6`, no `p8`**

> **THE HISTORY (append-only).** 16 original keys · **3 APPENDED on 2026-12-08**
> (`ram_kill_failures`, `ram_budget_refusals`, `ram_containment_fallbacks`) · **1 APPENDED by item 4d**
> (`ram_containment_event_failures`) · **1 APPENDED by v0.32.49** (`ram_budget_inflight_reclaimed`) ·
> **1 APPENDED by v0.32.54** (`ram_budget_reconcile_failures`).  Every key keeps its position — the
> set only ever grows at the tail.
> The pin is `tests/unit/services/test_ram_guard_guard.py::test_counter_set_is_the_exact_ordered_set`
> (`daemon/services/ram_guard/guard.py`; `len(COUNTER_KEYS) == 22`). The mutation leg that proves it is `M12`.

```
ram_kills, ram_breaches_detected, ram_kill_refusals_p0, ram_kill_refusals_p1, ram_kill_refusals_p2, ram_kill_refusals_p3, ram_kill_refusals_p4, ram_kill_refusals_p5, ram_kill_refusals_p7, ram_overcounted, ram_rearms, ram_confirm_failures, ram_events_emitted, ram_events_dropped, ownership_unverified, tree_incomplete
# ── APPENDED 2026-12-08 (order preserved above) ──────────────────────────
ram_kill_failures, ram_budget_refusals, ram_containment_fallbacks
# ── APPENDED by item 4d (order preserved above) ──────────────────────────
ram_containment_event_failures
# ── APPENDED by v0.32.49 (order preserved above) ─────────────────────────
ram_budget_inflight_reclaimed
# ── APPENDED by v0.32.54 (order preserved above) ─────────────────────────
ram_budget_reconcile_failures
```

`ram_kill_failures` a kill that could not be delivered · `ram_budget_refusals` an admission refused
by the fleet/lane ledger · `ram_containment_fallbacks` an execution that fell back from the cgroup
enforcer to the sampling lane (`containment=tracked`).

**The two ledger counters, one line each.** `ram_budget_inflight_reclaimed` — the TTL safety net
reclaimed an admitted execution's in-flight paper (it never registered and its release never ran) ·
`ram_budget_reconcile_failures` — the ledger's read-side reconciliation failed (the fence at
`_reconcile_budget`; the counter is bumped on EVERY failure, the WARNING is LATCHED — see C.3.c).

There is **no `ram_kill_refusals_p8`**: the refusal ladder is `p0…p7`, and the pre-kill
predicates map onto the buckets as `p0` = not-registered / guard-disabled (platform-unsupported is
listed here for completeness but is not reachable in production: on non-Linux the guard is never
constructed, so no registration — and no `refused:platform-unsupported` — ever occurs) ·
`p1` = pgid-not-registered · `p2` = pgid-invalid · `p3` = daemon-group · `p4` = pgid-self ·
`p5` = pgid-recycled / leader-unreadable · `p7` = group-unknown. (no `p6`: P6 is ADVISORY — §18.2.)
Ten of the 15 reason codes are `refused:` (eight permanent → terminal `REFUSED`; two —
`leader-unreadable`, `group-unknown` — transient → re-arm to `WATCHING`). The P8 probe is
**post-kill**, not a refusal, which is why no `p8` bucket exists. Semantics in one line each:
`ram_kills` trees killed · `ram_breaches_detected` trigger fires · `ram_kill_refusals_pN`
refusals by classification · `ram_overcounted` PSS-confirmed over-counts (no verdict — the
re-armed threshold is the episode's outcome) · `ram_rearms` re-arms · `ram_confirm_failures`
confirm failures/timeouts (still a kill, item 11) · `ram_events_emitted` / `ram_events_dropped`
the durable event and its drops · `ownership_unverified` identity checks that could not be
proven (**absent ≠ mismatch** — an absent stamp proceeds and bumps this) · `tree_incomplete`
kills where enumeration could not reach every member.

### C.3.b The ledger's `_lanes` growth — a NAMED residual (no code change)

`BudgetLedger._lanes` is a per-lane-key dict that **NEVER EVICTS**: every distinct lane key an
admission ever carried keeps its `_LaneState` for the process's life. The keys are bounded by the
INSTANCE POPULATION, not by the live fleet, so a daemon that cycles through many short-lived
instances accumulates them. At ~140 bytes per entry, **~1,870 distinct lane keys would put the
published `state.json` over the shared channel's 256 KiB cap** — and the channel would then
**REFUSE** the snapshot (the publisher counts the failure and says so; the enforcement path is
unaffected). This is a **known growth vector, named rather than fixed**: the eviction policy (idle
lanes, an LRU bound, or dropping zero-reservation lanes) is a follow-up, and the snapshot's refusal
is VISIBLE (an ERROR + `snapshot_publish_failures`), never silent.

### C.3.c The reconcile fence — the WARNING is LATCHED, the counter is NOT (v0.32.54)

`_reconcile_budget` is the ledger's single reconciliation chokepoint: the 1 Hz measurement tick, the
ADMIT leg and the RELEASE leg all call it. Its fence catches every failure and logs a WARNING. Before
v0.32.54 that WARNING was emitted on EVERY failure — a persistent fault logged one line per second,
unbounded — and NOTHING counted it, so `GET /api/resources/ram-guard` could not show that the
ledger's read-side was degraded.

**The counter is the SIGNAL.** `ram_budget_reconcile_failures` is bumped on EVERY failure: it is
monotonic, so the fault's RATE stays visible even while the WARNING is latched. It rides the
canonical counter surface (`counters_snapshot()` ⇒ the endpoint body).

**The WARNING is LATCHED.** The latch is armed for a fault SIGNATURE (the exception type + its
message):

* the SAME signature ⇒ the latch is armed ⇒ **no** new WARNING (the persistent-fault case: one line,
  not one line per second);
* a CHANGED signature ⇒ a NEW fault ⇒ warn ONCE and re-arm for it (new information is new
  information);
* a success does **not** re-arm. The latch re-arms only after **BOTH** ≥ 10 consecutive successful
  reconciliations **AND** ≥ 60 s since the last warning — then ONE INFO recovery line names the
  episode's failure count and the latch clears (the NEXT failure warns again). A flapping fault
  (fail/success alternating) therefore NEVER re-warns.

The two re-arm legs are MODULE CONSTANTS (not knobs):
`RAM_GUARD_RECONCILE_LATCH_REARM_SUCCESSES = 10` · `RAM_GUARD_RECONCILE_LATCH_REARM_SECONDS = 60.0`.

**The three legs keep their OWN dispositions** — the latch changes the LOG VOLUME and the COUNTER,
never a leg's behaviour: the ADMIT leg still returns the typed `budget-inconsistent` refusal, the TICK
leg still completes without counting a missed sample, the RELEASE leg still swallows the `None`.

The pins: `tests/unit/services/test_ram_guard_reconcile_fence.py` (F-1..F-6) and the three exact
counter-set pins (`tests/unit/routers/test_resources_ram_guard.py`,
`tests/unit/services/test_ram_guard_guard.py`, `tests/unit/services/test_ram_guard_kill_ordering.py`).

### C.4 Endpoint contract — `GET /api/resources/ram-guard`

Additive, read-only. Response = the **eleven-field heartbeat** (verbatim, ordered — arch `§15`
B23) followed by the 22 counters above:

```
enabled, thread_alive, last_tick_at, missed_samples, ticks, registry_depth, lane_alive, lane_pending, last_lane_progress_at, resolved_ceiling_bytes, ceiling_source
```

`ceiling_source ∈ {mem-available, floor-fallback, explicit}` — **the LIVE set, and it has exactly
three members** (`daemon/services/ram_guard/ceiling.py:71-73`, the constants at `:71`, `:72`, `:73`;
the live resolution at `:113-161`). The pre-D2 set `{derived-meminfo, derived-cgroup, fallback,
explicit}` **does not exist in the shipped code** and is superseded (measured 2026-12-21T20:28Z).
The 11 heartbeat fields are `HEARTBEAT_KEYS` (`daemon/services/ram_guard/guard.py:269-282`) and the
22 counters are `COUNTER_KEYS` (`daemon/services/ram_guard/guard.py:215-249`); the handler asserts
both tuples and returns `{**heartbeat, **counters}` = **33 fields**
(`daemon/routers/resources.py:1460-1476`). Frozen `last_tick_at` /
`last_lane_progress_at` is the wedged-lane signal (item 9). Degraded states (OFF, pre-init, boot
failure) return the **EMPTY SHAPE** — `enabled:false` + zeros/nulls, every counter 0 — **never
503**. **Not in `/livez` or `/readyz`** (an observability death must never gate traffic), and
`/control-capabilities` stays byte-identical (fence-pinned). Do not add either.

### C.4a The auth reality — and what `state.json` OMITS

**`GET /api/resources/ram-guard` is AUTH-GATED** (measured 2026-12-21T20:32:55Z–20:33:01Z on the
live daemon, `ENSEMBLE_AUTH_ENABLED=true`):

| Client | Live response |
|---|---|
| a browser (`Accept: text/html`) | **302** → `/api/auth/login?return_to=/api/resources/ram-guard` (→ Casdoor OIDC) |
| a machine (`Accept: application/json`) | **401** + `WWW-Authenticate: Bearer realm="ensemble"` |
| `curl` with no `Accept` (i.e. `*/*`) | **302** — `*/*` is not in the machine-path families, so it takes the browser branch |

The mechanism is **FR-24** in `daemon/middleware/auth.py:574-620` — 302 return `:613`, 401 return
`:620`; the `location` is built at `:602`. The machine-path families that always take the 401
contract are listed at `daemon/middleware/auth.py:84-90` (`/api/auth/`, `/livez`, `/readyz`,
`/api/health`, `/api/info`) — `/api/resources/ram-guard` is **not** one of them, which is why a
bare `curl` gets the 302.

⇒ **THE SANCTIONED OPERATOR READ SURFACE is the durable snapshot**, not the endpoint:

```
<install_root>/.agents/shared/state/state.json
```

where `<install_root>` is the directory that **CONTAINS `releases/`** — on this host
`/home/nea/agents-ensemble` (**NOT** `/home/nea/ensemble-src`, which is a source checkout and
carries no `releases/`). The path rule is §K.9 (`daemon/services/ram_guard/publisher.py:21-26` — the DEFAULT path-rule bullet: `<install_root>/.agents/shared/state/state.json`, resolved by walking up to the ancestor that CONTAINS `releases/`; fallback = the configured data dir — and `daemon/services/ram_guard/publisher.py:166-180` (`_find_install_root`)).

**Say PLAINLY what `state.json` OMITS — it is the BUDGET SNAPSHOT only.** It carries exactly
**12 top-level keys** (`daemon/services/ram_guard/snapshot.py:150-167`):

```
schema_version, generated_at, boot_epoch, instance_id,
fleet_limit_bytes, fleet_reserved_bytes, fleet_remaining_bytes,
lane_limit_bytes, fleet_measured_bytes, fleet_unmeasured_bytes,
lanes, executions
```

It does **NOT** carry:

* **`registry_depth`** — one of the 11 heartbeat fields
  (`daemon/services/ram_guard/guard.py:276`) — **absent**;
* **the ENTIRE 11-field heartbeat** (`daemon/services/ram_guard/guard.py:269-282`) — **absent**
  (`enabled`, `thread_alive`, `last_tick_at`, `missed_samples`, `ticks`, `registry_depth`,
  `lane_alive`, `lane_pending`, `last_lane_progress_at`, `resolved_ceiling_bytes`,
  `ceiling_source`);
* **the ENTIRE 22-key COUNTER set** (`daemon/services/ram_guard/guard.py:215-249`) — **absent**
  (`ram_kills`, `ram_breaches_detected`, the **seven** `ram_kill_refusals_pN` buckets — `p0`, `p1`,
  `p2`, `p3`, `p4`, `p5`, `p7`; **there is no `p6` and no `p8`** — `ram_overcounted`,
  `ram_rearms`, `ram_confirm_failures`, `ram_events_emitted`, `ram_events_dropped`,
  `ownership_unverified`, `tree_incomplete`, `ram_kill_failures`, `ram_budget_refusals`,
  `ram_containment_fallbacks`, `ram_containment_event_failures`,
  `ram_budget_inflight_reclaimed`, `ram_budget_reconcile_failures` — 22 in all).

⇒ **An operator who can only read the filesystem sees the BUDGET, never the HEALTH.** The
heartbeat + counters need an authenticated call to the endpoint.

> **THE COUNTER COUNT IS 22 — the code's number.** The commissioning text said *"25 counters"*;
> that number is **wrong**. `COUNTER_KEYS` has **22** members
> (`daemon/services/ram_guard/guard.py:215-249`) and the tree pins it twice:
> `tests/unit/services/test_ram_guard_guard.py:245`
> (`test_counter_set_is_the_exact_ordered_set`) and
> `tests/unit/services/test_ram_guard_kill_ordering.py:317` (`assert len(COUNTER_KEYS) == 22`).
> §C.3 above already pins 22 with that test — **22 is the code-anchored figure and it is the one
> written here.** (The endpoint's own upstream docstring still says "17 keys" —
> `daemon/routers/resources.py:56-57` — that is a stale comment in the CODE, outside this runbook's
> file fence; the runtime shape is 22 and is asserted at `daemon/routers/resources.py:1475`.)

---

## Appendix D — Durability posture (v1)

**In-process + the durable event as the forensic record. No migration lands in v1 at all.**

* The registry (`SpawnRecord`, keyed by `tracking_id`) is **RAM-only**; a restart loses it — and
  the command it watched died with the daemon anyway.
* The forensic answer to *"why did my command die?"* is the **durable event**
  (`EventKind.RAM_LIMIT_EXCEEDED`, `code="ram_limit_exceeded"`, exactly one per
  `WATCHING→KILLED` transition, emitted by the execution-lane thread). One events query joins
  `event.pgid` ↔ the spawn row's eventual `gc` close.
* **Retention ≈ 24 h** (`EventRepository.cleanup_old(max_age_hours=24)`) — pull it inside the
  operator response window; after that only counters and the endpoint remain.
* **Refusals emit no event** (operational, not forensic — counters + the transition log line).
* **Rollback is trivial:** remove the lifespan block and the lane seams — **zero schema
  residue**; no table, no column, no CHECK to undo.
* The bash lane's `bash_spawn_registry` row is deliberately **left OPEN** on a RAM kill so the
  reaper's env-stamp escapee net stays armed; it closes later via the existing `ram-tier-dedup`
  path at terminal cleanup.
* **Counting note (read the qualifying sentence below as the pin states it, then this line):**
  at the escalation pass the enumeration was **16** members and `ram_limit_exceeded` was the
  **17th**, i.e. a **new** member — the pin's "17th member" means "the member appended to the
  16". In the current tree the enum literal lists **17** names (the 16 pre-existing +
  `ram_limit_exceeded`). The substance is unchanged: **the SQLite CHECK enforces 8, the enum has
  always exceeded it, and the new kind rides the PostgreSQL `create_all` path with no CHECK.**
  Qualifying sentence (arch `§15` B22, verbatim):

```
the SQLite `event.kind` CHECK constraint lists only 8 kinds while `EventKind` has 16 — it is already stale for 8 pre-existing kinds; the production deployment is PostgreSQL (`create_all`; the SQLModel column carries no CHECK — `models.py:86`), so `ram_limit_exceeded` (the 17th member) is unaffected
```

That SQLite-side staleness is **pre-existing house debt, deliberately not fixed here**. On a
hypothetical SQLite-created DB the insert would fail — surfacing as an emitter error log plus
`ram_events_dropped++` (never silent). Production is PostgreSQL, which carries no CHECK there.

**The 3-vs-8 GiB statement.** The commissioned fixed 8 GB figure is **superseded** — the default
is now **dynamic** (70 % of detected effective total RAM; Appendix A item 15 and §(i)), bounded
generally by **`T ≥ 26.5 + 2.33·R GiB`**, with exactly three levers: **no-cap /
lower-the-knob / resize**. 3 GiB survives only as guidance under the lower-the-knob lever. The
pre-freeze user-confirmation gate is **discharged by USER RULING #1 (intent) + #2 (mechanism)**.

> **SUPERSEDED (pre-D2) — live (measured 2026-12-21T20:28Z):** the "dynamic 70 % of detected
> effective total RAM" and the `T ≥ 26.5 + 2.33·R GiB` bound are **pre-D2**. The live default is
> `clamp(0.50 × MemAvailable-at-spawn, 256 MiB, 4 GiB)`
> (`daemon/services/ram_guard/ceiling.py:95-110`) and the live aggregate bound is the fleet/lane
> ledger `max(0, min(0.60 × A, A − D − R, 6 GiB))` with `lane = 0.75 × fleet`
> (`daemon/services/ram_guard/budget.py:471-510`, `:512-514`), recomputed **per admission**
> (`daemon/services/ram_guard/guard.py:975-980`). "3 GiB" survives only as guidance under the
> lower-the-knob lever — and `RAM_GUARD_CEILING_MIB=3072` is a legal **explicit** override
> (`daemon/config.py:1745-1758`), never a default and never the fallback (the fallback is 256 MiB,
> `daemon/services/ram_guard/ceiling.py:144-152`).

---

## Appendix E — Routed follow-ups (recorded, not expanded)

Each names its entry point and why it is out of scope.

1. **Host-wide OOM posture** — the unit drop-in. *Entry:* §(e)/(f) here + the unit's drop-in
   directory. *Out of scope:* operator-gated restart-class host change; this lane executes no
   live mutation.
2. **MCP-server RAM limits** — the same guard over MCP **stdio children**. *Entry:*
   `daemon/mcp/builtin_servers/` + the MCP spawn path. *Out of scope:* different ownership,
   different kill authority; the commission names the bash + proc tools only.
3. **The T4 ceremony path** — promote this enforcement into `resource_limit_policy`. *Entry:*
   `.agents/shared/planning/resource-cost-control/approach-comparison.md` §6 (the adopted
   "seam + dormant table" row) + `daemon/routers/resources.py` `/control-capabilities`. *Out of
   scope:* **user-gated** behind an existing fence; needs the durable enforcement port first.
4. **Dormant-column unfencing** — `resource_pid_map.action` / `action_by` / `acted_at`.
   *Entry:* `tests/test_resource_control_seam.py`
   (`test_no_daemon_file_names_action_by_acted_at`,
   `test_no_resource_pid_map_string_names_action`, the AC5 tokenizer audit). *Out of scope:*
   **DELIBERATELY DEFERRED, not forgotten** — a test-lifting change that must be made
   consciously and user-gated, never as a side effect.
5. **The pre-existing bash generic-exception-arm leak** — the `except Exception as e:` arm
   releases **neither** `BashProcessRegistry` nor `pid_registry` and does **not** kill the child;
   `MemoryError` lands exactly there during a RAM incident. *Entry:* that arm
   (`daemon/tools/bash.py`; the plan cited `:1223-1224`, the current tree is ~`:1742`). *Out of
   scope:* this feature adds the **guard** release there (it does); the two pre-existing
   registry leaks are **DELIBERATELY DEFERRED, not forgotten** — a separate reviewable change.
6. **The proc lane's missing escapee net** — bash has the reaper's env-stamp sweep against
   `setsid` escapees; the proc lane has **no** such net. *Entry:* `daemon/tools/proc_tools.py`
   (spawn path + `ENSEMBLE_PROC_TRACKING_ID`) beside `daemon/services/bash_spawn_reaper.py`.
   *Out of scope:* new reaper surface and ownership rules; disclosed as honesty item 2 instead.
7. **The stale SQLite `event.kind` CHECK** — 8 kinds enforced while the enum has 16 at the pin
   / 17 in the tree (`ram_limit_exceeded` appended). *Entry:*
   `daemon/migrations/versions/20260412_000002_create_event_table.sql`. *Out of scope:* house
   debt deliberately not fixed (no migration in v1); harmless in production.
8. *(arch-named)* **The post-return agent-injection channel** — honesty item 14's "NO
   agent-injection channel for post-return breaches in v1". *Entry:* the event bus + the
   instance-injection path. *Out of scope:* a new delivery lane, not a guard change.
9. *(arch-named)* **Widening the bash registration gate for instance-less spawns** — the capture
   block sits inside `if instance_id is not None and proc is not None:`
   (`daemon/tools/bash.py`, the S1 gate). *Entry:* that gate. *Out of scope:* a restructure the
   commission does not name; disclosed as honesty item 9b instead.

### Phase-4 deviation disclosure (proc-lane registry key)

The proc lane keys its guard record by the **8-hex `process_id`** (its own id space) rather than
a uuid-per-spawn; a collision would **silently overwrite** the earlier watch. The current tree
**warns instead of refusing** — a content-free `logger.warning` naming only the tracking id and
the prior state (no argv, no env values, no counter bump, so B5's frozen set is untouched and
non-colliding keys are unaffected). Recorded because the blast radius is a **lost watch**, not a
wrong kill.

---

## Appendix F — The T4 hand-off note (mental model)

| | **The RAM guard (this feature)** | **The T4 seam (future)** |
|---|---|---|
| Nature | **Safety net** — like the unit cap | **Policy layer** |
| Default | **ON**, in-process, config-driven | `enabled=false`, `user_gated=true` |
| Decided by | operator config / env | a **user-gated ceremony**, per policy row |
| Storage | RAM-only + the durable event | `resource_limit_policy` (dormant, empty) |
| Writer | none — no row written | none in v1 — no CRUD endpoint |

**Disable surfaces:** `ENSEMBLE_RAM_GUARD=0` (C.2) is the **v1 disable** of the whole safety
net; a **per-policy** disable belongs to the future T4 ceremony and does not exist yet.

**Every fence a future ceremony must consciously lift** — this commission lifts **none**:

1. The `/control-capabilities` **`available:false`** shape (every action `alert`/`throttle`/`kill`
   advertised unavailable by construction).
2. The **observe-only fence comment** — the `P6 — observe-only control seam` block in
   `daemon/routers/resources.py` ("ZERO enforcement (phase6-plan D1/D6) … advertises the control
   seam; it never kills, throttles, or enforces anything").
3. `tests/test_resource_control_seam.py` — the dormancy pack: the AC5 tokenizer audit
   forbidding `throttle|kill|enforce` **code** outside docstrings/comments, the two
   dormant-column greps, the empty-`resource_limit_policy` assertions, and the
   "router mutation surface is seam-only" test.

**Status: no fence was modified in this commission.**

---

## Appendix G — Persistence facts for a future table-bearing commission

v1 adds **no** table; the next commissioner will need these. Nothing here is owed by this
feature.

**If a later commission adds a table:**

* Its own `daemon/migrations/versions/<YYYYMMDD>_<HHMMSS>_create_<table>.sql` with `-- UP` /
  `-- DOWN` (the runner raises on a missing `-- UP`; filename regex `^\d{8}_\d{6}_(.+)$`).
* Idempotent `CREATE TABLE IF NOT EXISTS`, and **no semicolons inside SQL comments** — the
  runner strips only *full-line* `--` comments and then splits on `;`, so a semicolon in an
  inline comment mis-splits the batch.
* Index names **byte-identical** to the model's `__table_args__`.
* **A brand-new table needs NO `_ensure_postgres_columns` mirror** (the `bash_spawn_registry`
  precedent); that mirror exists for *column additions to pre-existing tables*.
* Model registration **before** `create_all` (`daemon/manager.py`: registration block →
  `SQLModel.metadata.create_all(...)` → `MigrationRunner(...).run_pending_migrations()` →
  `_ensure_postgres_columns()`).
* A fresh table must work on both boot paths — the SQLite migration runner AND the PostgreSQL
  `create_all` metadata path.

**Current-tree truth about the ensure list** (verified 2026-11-11 — do not assume atomicity):

* `_ensure_postgres_columns` (`daemon/manager.py:8396`) is **NOT one transaction** — it uses
  **many separate `engine.begin()` blocks** (opening at `:10036`, `:10073`, `:10164`, `:10282`,
  `:10375`, `:10583`), one per logical group.
* The `terminal_reason` backfill runs a **per-statement transaction** in a loop
  (`:10162`–`:10192`), each with its own `try`.
* The checkpoint-autovacuum block (`:10575`–`:10634`) is **fail-open by design** — a
  permission-denied `ALTER … SET (autovacuum…)` logs a WARNING and continues; it must never
  brick the boot.
* **There is still an unguarded call site:** `if self._ensemble_config is not None and
  self._ensemble_config.is_postgres: self._ensure_postgres_columns()` at
  `daemon/manager.py:1057-1058` — an exception escaping any block *not* internally guarded
  propagates out of `InstanceManager.__init__` and **aborts boot**.
* **Order is not containment.** "It runs after `create_all`" says nothing about failure
  isolation; each block's blast radius is set by whether *that block* has a `try`.

---

## Appendix H — What this memo does not claim

Not that the box is protected; not that memory is reclaimed instantly; not that other processes
are unaffected; not that a killed command was "the culprit" (a numeric kill can hit a legitimate
heavy command — item 5); **not that the guard always finishes before a unit kill** (Appendix B
quotes the binding prohibition verbatim); not that the derived default is a safe operating point
on this host.

---

## Appendix I — Deferral Register

Every item deferred in fix cycles 1–3, with its reason. Without this
register a silent drop and a deliberate deferral look identical — that is
why it is committed. Each row names the deferring cycle and the reason it
stayed out. Re-entry requires a new commission; nothing here auto-expires.

| Item | Deferred in | Reason |
|---|---|---|
| PSS-confirm early abort (256-member trees: a sequential `smaps_rollup` walk can hold the lane ~23 s before the post-hoc deadline check) | cycle 1 | Requires a deadline parameter threaded through `read_tree_pss` + partial-read semantics; touching the confirm contract mid-cycles was ruled riskier than the bounded exposure (fail-open ⇒ kill still fires; only the lane occupancy is long). |
| `_lane_failures` as a heartbeat/counter key | cycle 1 | Both the §15 B23 heartbeat set (11 keys) and the §15 B5 counter set (16 keys) are pinned EXACT; adding a key breaks the exact-set pins and the M12 mutation leg. The failure signal currently surfaces via the lane's restart-log only. |
| `breach_at` staleness on a re-armed episode | cycle 1 | Cosmetic: `breach_at` keeps the FIRST breach time of the episode rather than the re-arm's re-breach. No consumer keys off it for correctness; changing it would touch the verdict-record semantics for no observable gain. |
| MemTotal 1 kB ⇒ 64 MiB floor instead of the fallback | cycle 1 | **STALE — the pin this row cites NO LONGER EXISTS.** The §18.7/§4.7 case "sub-64 MiB effective total ⇒ the floor" was PINNED by `test_derived_value_is_floored_at_64_mib`; **that test name has no hit anywhere in this tree** (verified 2026-12-21T20:28Z by a whole-tree grep of `tests/` and `daemon/` — the ONLY occurrence of the string in the repository was this runbook line itself). **Live (2026-12-21):** `MemTotal` is **never an input** to the ceiling (`daemon/services/ram_guard/ceiling.py:95-110` derives it from `MemAvailable`); the derived floor is **256 MiB** (`daemon/services/ram_guard/ceiling.py:64`) and the detection-failure fallback is that same **256 MiB** with `ceiling_source="floor-fallback"` + ONE ERROR line (`daemon/services/ram_guard/ceiling.py:144-152`). The pre-D2 "64 MiB floor" is **superseded**; 64 MiB survives in TWO ceiling-related places: (i) the EXPLICIT ceiling knob's **minimum accepted value** (`ge=64` MiB, `daemon/config.py:1747`; field `daemon/config.py:1745-1758`) and (ii) the FLOOR knob's **minimum accepted value** (`ge=67108864` B, `daemon/config.py:1942`; field `ceiling_floor_bytes` `daemon/config.py:1940-1949`) — while the LIVE floor remains **256 MiB** (`daemon/services/ram_guard/ceiling.py:64`). (The LEDGER's paper floor `PAPER_FLOOR_CAP_BYTES` (`daemon/services/ram_guard/budget.py:131`, used at `:380` as `max(0, min(self._ceiling_floor_bytes, PAPER_FLOOR_CAP_BYTES))`) is DERIVED from the ceiling floor — the 64 MiB constant CAPS it; a per-record paper cap, not an independent ceiling floor.) The row is retained as the register's record of the cycle-1 deferral, with the dead pin corrected in place. |
| No re-kill on a KILLED/tree-incomplete record (v1 scope) | cycle 3 (LEADER RULING) | Episodes are contract-scoped ONE-SHOT: a kill that could not verify death (tree-incomplete) never re-fires in v1. Survivor processes are the reaper/orphan net's domain. The record is still retained and watched; the retention bound is member-count-0 on a COMPLETE scan (real since the cycle-3 ever-members fix), at which point the sweep releases it. |
| The KILLED-retention bound itself (no time-based max-watch) | cycle 3 (LEADER RULING) | The bound is exactly member-count-0-on-complete-scan. A time-based cap was rejected: the marginal per-tick cost of a dead-but-unverifiable record is one RSS sum, and the shared scan is O(host pids) regardless — the only forever-watched trees are trees with live members, which is what the guard should watch (disclosed per §18.1). |
| Pending-full blind spot (content-free WARN, no counter) | cycle 3 (code 6dc38a1b3) | The pending slot is full this tick and the breach is not claimed; handled as a content-free `logger.warning` naming only the tracking id + depth + cap (no argv, no env values, no counter bump) so the §15 B5 counter set (16 keys, frozen exact) stays untouched. Code-side pending-full log landed in 6dc38a1b3; this register row is the runbook mirror. |

**Identity classification at spawn (ENSEMBLE-32):** absent leader is never registered (no watch, no counter, no refusal). absent covers both FileNotFoundError and ProcessLookupError (the process is gone). unreadable -> refused:leader-unreadable (p5, fail-closed). platform-unavailable -> refused:platform-unsupported (p0). The kill ladder keeps its own P5 split (absent -> proceed, unreadable -> refuse); both lanes share tree_reader.classify_proc_stat_error, so absent and unreadable can no longer disagree.

**Tick-level skip-fast (ENSEMBLE-32 item 5):** when scan_proc reports scan_complete=False, _tick_once bumps enumeration_failures for every record under a single lock (peak preserved, no breach evaluated, no per-record lock churn).

**Ops note (ENSEMBLE-32):** ram_kill_refusals_p5 will drop for short-lived children post-fix (intended) — dashboards keyed on it see a step.
## Test-platform census (ENSEMBLE-32)

Reconciliation command:
for f in $(grep -rl 'autouse=True' tests/ --include=*.py | sort); do
  grep -q 'setattr("sys.platform"' "$f" && echo "$f"
done
→ 9 files.

Retained by design: the following NINE files carry a whole-module autouse
sys.platform = "linux" re-scope. Kernel-dependent legs are skipif-gated
with honest markers; the fixture exists to exercise the platform-gate
predicate on a darwin host.

| File | Kernel-dependent legs | Gating | Why autouse retained |
|---|---|---|---|
| tests/tools/test_bash_ram_guard.py | yes (/proc/<pid>/stat, /proc/meminfo) | skipif on TestKillSwitch::test_switch_off_is_byte_identical_to_on + inline memory skips | exercises platform-gate predicate |
| tests/tools/test_proc_ram_guard.py | yes (/proc/meminfo; real /proc in non-mocked cases) | skipif on TestLaneShape::test_the_guard_registry_holds_the_entry + inline memory skips | exercises platform-gate predicate |
| tests/tools/test_ram_guard_fairness.py | yes (/proc/meminfo unreadable) | skipif | exercises platform-gate predicate |
| tests/unit/routers/test_resources_ram_guard.py | none (fake procfs trees) | none needed | platform-gate predicate; tmp_path fakes |
| tests/unit/services/test_ram_guard_events.py | none (fake procfs) | none needed | platform-gate predicate; tmp_path fakes |
| tests/unit/services/test_ram_guard_guard.py | one (/proc/<pid>/stat raw bytes) | skipif where needed | platform-gate predicate |
| tests/unit/services/test_ram_guard_interactions.py | none (fake procfs) | none needed | platform-gate predicate |
| tests/unit/services/test_ram_guard_ladder.py | none (synthetic proc root) | none needed | platform-gate predicate |
| tests/unit/services/test_ram_guard_phase6.py | none (fake procfs) | none needed | platform-gate predicate |

---

## Appendix J — The 2026-12-08 tool-level fix: the corrected fleet budget, the three roles and the durable snapshot

> **Status:** the portable core + the platform seam landed in `70600d6ac`;
> this appendix documents the OBSERVATION role (the durable publisher),
> the CORRECTED fleet-budget algebra and the supervisor contract.
> The full runbook update (the ceiling/containment/mode/privilege/overhead
> sections) is the NEXT chunk.

### J.1 The three roles

| Role | What it is | Where it lives |
|---|---|---|
| **ACCOUNTING** | the portable core: the per-execution ceiling, the fleet/lane reservation ledger, the records, the envelope | `daemon/services/ram_guard/{ceiling,budget,verdict,errors,spawn}.py` |
| **ENFORCEMENT** | the platform kill: the transient unit with `MemoryMax` (`linux-cgroup`), the sampling lane (`linux-tracked`); later `macos-rlimit` (RLIMIT_AS set by the parent, no privilege) and `windows-jobobject` (a Job Object owned by the creating process, no elevation) | `daemon/services/ram_guard/platform/` |
| **OBSERVATION / SUPERVISION** | the deployment watchdog + restart; the durable read-side an EXTERNAL watchdog reads while the daemon is down | `daemon/services/ram_guard/{snapshot,publisher}.py` + the operator's watchdog OUTSIDE the daemon |

### J.2 The corrected fleet-budget algebra

```
A = MemAvailable at spawn                       (the host's REAL headroom)
D = the daemon's own ANONYMOUS footprint        (cgroup memory.stat "anon",
                                                 or the /proc RssAnon sum)
R = the safety reserve (RAM_GUARD_FLEET_RESERVE_BYTES, default 512 MiB)

fleet_budget = max(0, min( RAM_GUARD_FLEET_FRACTION(0.6) × A ,
                           A − D − R ,
                           RAM_GUARD_FLEET_HARD_CAP_BYTES(6 GiB) ))
lane_budget  = RAM_GUARD_LANE_FRACTION(0.75) × fleet_budget
```

**The reservation is NOT the ceiling (v0.32.49 — the measured-anchored
ledger).**  The fleet/lane limits above are UNCHANGED (no re-base); what
changed is what the LEDGER holds against them.  Per execution:

```
ceiling_i     = min(requested, lane_remaining, fleet_remaining)   # FIXED at admission = MemoryMax
reservation_i = clamp(measured_i + M, F, min(ceiling_i, RC))      # re-derived per tick
```

**`M` AND `F` ARE TWO DISTINCT KNOBS — the same 256 MiB default, two
different files, two different roles.**  A reader who takes the floor
alone reads the model wrong, so the model is never described by `F`
alone:

* **`M` — the MARGIN** (`RAM_GUARD_RESERVE_MARGIN_BYTES`, default
  `268435456` = 256 MiB — `daemon/services/ram_guard/budget.py`): the
  **ADDITIVE** term a SAMPLED execution carries ABOVE its measured
  usage (`measured_i + M`).
* **`F` — the FLOOR** (`RAM_GUARD_CEILING_FLOOR_BYTES`, default
  `268435456` = 256 MiB — `daemon/services/ram_guard/ceiling.py`): the
  admission floor and the clamp's **LOWER BOUND** — it bounds, it is
  never added.
* **`RC` — the CAP** (`DEFAULT_RESERVE_CAP_BYTES`, default
  `2147483648` = 2 GiB — `daemon/services/ram_guard/budget.py`): the
  per-execution LEDGER cap (never `MemoryMax`).

They merely DEFAULT to the same 256 MiB — `M` is added, `F` bounds.  The
arithmetic lives in ONE place (`_paper_of`, `budget.py`): fresh /
unsampled ⇒ `min(F, ceiling)`; sampled ⇒
`clamp(measured + M, F, min(ceiling, RC))`.

A FRESH execution holds only `F` (the 256 MiB admission floor — the
UNSAMPLED case, `min(F, ceiling)`) until its first sample; from that
sample on its paper is `clamp(measured_i + M, F, min(ceiling_i, RC))` —
the measured usage **PLUS the margin `M`**, floored at `F` and capped at
`min(ceiling_i, RC)`.  The per-tick reconciliation re-derives every lane's
`reserved_bytes` from (records ∪ in-flight) — never accumulated.  The
reason split: `budget-exhausted` is emitted ONLY when
`Σ measured + F > L` (the genuine measured shortage, `budget_kind=
"measured"`); every projection-bound refusal is
`budget-reservation-saturated` (`budget_kind="projection"`, transient,
self-healing ≤ 1 tick).  There is NO aggregate Σ-ceiling bound — bounding
Σ granted ceilings ≤ k×L is the same worst-case-projection fallacy that
caused the 2026-12-10 outage; the real OOM protection is per-exec kernel
`MemoryMax` plus the 1 Hz measured kill lane, both untouched.  The
admission invariant: `R_fleet + F ≤ L` AND `R_lane + F ≤ lane_lim`.

* **The "+ Σ live fleet usage" term is GONE.**  It treated the fleet's own
  consumption as SPENDABLE headroom: at `A = 2 GiB` with a 2.8 GiB baseline
  it computed ~2.9 GiB — MORE memory than the host has free.  **A budget
  that hands out memory the host does not have is worse than no budget.**
  The static reservation ledger already accounts for the fleet's own
  consumption; adding usage back would double-spend it.
* **`D` is ANONYMOUS-only** — the cgroup `memory.stat` `anon` line (or the
  `/proc` `RssAnon` sum).  NEVER `memory.current` / `MemoryCurrent`: that
  includes reclaimable page cache, and a budget that grows as the daemon's
  cache grows is not a budget.
* **The 256 MiB floor is an ADMISSION floor, never a grant.**  Below it the
  spawn is REFUSED (`budget-exhausted`); the floor is never granted anyway.
  On a starved host (`A − D − R < 256 MiB`) EVERY guarded spawn is refused:
  that is the intended fail-closed behaviour.  (The floor `F` is NOT the
  margin `M`: `M` is the ADDITIVE term of a SAMPLED execution's paper,
  `F` is the clamp's lower bound and the admission floor — two distinct
  knobs that merely default to the same 256 MiB.)
* **Saturation:** as the fleet consumes memory `A` falls, so `fleet_budget`
  falls and `Σ reserved` can exceed it ⇒ `fleet_remaining < 0` ⇒ new spawns
  are refused while the existing executions continue (each is kernel-capped
  by its own `MemoryMax`).  The 6 GiB hard cap bounds the fleet's concurrent
  grant regardless of `A`.

Worked example (`D = 2.8 GiB`, `R = 0.5 GiB`):

| `A` | `A − D − R` | `0.6 × A` | hard cap | fleet | outcome |
|---|---|---|---|---|---|
| 2 GiB | −1.3 GiB | 1.2 GiB | 6 GiB | **0** | every spawn refused (`budget-exhausted`) — the HEADROOM term binds, not the cap |
| 4 GiB | 0.7 GiB | 2.4 GiB | 6 GiB | **0.7 GiB** | exactly ONE concurrent execution (per-exec = `min(clamp(2 GiB), 0.7)` = 0.7 GiB, above the floor); a second → remaining 0 → refused |
| 10 GiB | 6.7 GiB | 6.0 GiB | 6.0 GiB | **6.0 GiB** (the hard cap binds) | per-exec = `min(clamp(5 GiB → 4 GiB cap), 6.0)` = 4 GiB → exec A 4 GiB, exec B 2.0 GiB, exec C refused (0 < floor) |

⇒ In all three: `fleet_budget ≤ A − D − R` AND `≤ 6 GiB`.

### J.3 The durable budget snapshot — the schema

**Path:** `RAM_GUARD_BUDGET_SNAPSHOT_PATH`, default
`<install_root>/.agents/shared/state/state.json`, where
`<install_root>` is the directory that CONTAINS `releases/` (resolved by
walking up from the running module's file, then the working directory;
fallback: the configured data dir).  It is NEVER the current release
directory and NEVER under `/tmp`.

**Why those rules.**  The tool-usage digest was written into
`releases/<v>/…` and was **silently deleted by retention** (wi-1ca84e44) — a
snapshot that dies with the next release is not a snapshot; an instrument in
`/tmp` is an instrument that dies with the evidence (house rule D10).  The
observer reads the file WHILE THE DAEMON IS DOWN, so it must outlive the
daemon AND the release.

**A volatile path is REFUSED** (under `releases/`, under `/tmp`, or under a
tmpfs): the publisher logs an ERROR naming the resolved path, counts the
failure and reports itself unpublished (`snapshot_published: false` in the
boot line).  **The enforcement path (admission, ceiling, containment, kill)
is unaffected** — the observer's read-side degrades and says so.

**The write is atomic:** a temp file in the SAME directory → `fsync` →
`os.replace` → `fsync` the directory.  A reader sees either the complete
previous snapshot or the complete new one; a half-written budget snapshot
read by a watchdog is WORSE than a missing one.  The file is **never
deleted** on exit.

**The schema** (every value is a number, a string or null):

```json
{
  "schema_version": 1,
  "generated_at": 1796706227.62,
  "boot_epoch": 1796700000,
  "instance_id": "daemon-12345",
  "fleet_limit_bytes": 6227702579,
  "fleet_reserved_bytes": 1073741824,
  "fleet_remaining_bytes": 5153960755,
  "lane_limit_bytes": 4670776934,
  "fleet_measured_bytes": 0,
  "fleet_unmeasured_bytes": 0,
  "lanes": [
    {"lane": "i-abc", "limit_bytes": 4670776934,
     "reserved_bytes": 1073741824, "remaining_bytes": 3597035110}
  ],
  "executions": [
    {"tracking_id": "t-1", "surface": "bash.exec", "instance_id": "i-abc",
     "lane": "bash", "pid": 4242, "reservation_bytes": 1073741824,
     "usage_bytes": 2097152, "started_at": 1796706227.6,
     "state": "WATCHING", "unit": "ensemble-exec-t-1.service"}
  ]
}
```

**The LIVE schema has TWELVE top-level keys** — the two M6 additions
`fleet_measured_bytes` (Σ `last_total_bytes` over SAMPLED live records) and
`fleet_unmeasured_bytes` (Σ derived paper over UNsampled items — in-flight + registered-unsampled)
were appended after the block above was written
(`daemon/services/ram_guard/snapshot.py:140-144`, the projection at `:150-167`). The example above
now carries them; the authority is the code, not the example.

**THE LIVE FILE ON THIS HOST** (read-only, measured 2026-12-21T20:28:14Z):
`/home/nea/agents-ensemble/.agents/shared/state/state.json` — **12 top-level keys**, 5 executions,
163 lanes, `fleet_limit_bytes` 5,549,803,929 · `fleet_measured_bytes` 1,993,912,320 ·
`fleet_reserved_bytes` 2,866,110,464 · `fleet_remaining_bytes` 2,683,693,465 ·
`fleet_unmeasured_bytes` 134,217,728 · `lane_limit_bytes` 4,162,352,946.

### J.4 The supervisor contract

An external watchdog (outside the daemon) MAY:

1. **Read** `<install_root>/.agents/shared/state/state.json` at
   any time.  A missing file means "never published" (the daemon may be
   down, or the publisher was refused) — never "no executions".
2. **Decide freshness** from the triple: `generated_at` (wall clock),
   `boot_epoch` (the daemon process's boot epoch — it changes on EVERY
   daemon restart) and `instance_id` (the daemon process).  A snapshot
   whose `boot_epoch` no longer matches the live daemon's is STALE; a
   snapshot whose `generated_at` is older than the watchdog's own
   staleness budget is STALE.  ⇒ "the daemon died at T" is decidable from
   `generated_at` + `boot_epoch`.
3. **Act on the recorded executions**: `executions[]` lists the live
   executions with their `tracking_id`, `lane`, `pid`, `unit` and
   `reservation_bytes`.  After a daemon death those rows are the RECORD of
   what was running — the supervisor may use them to decide whether to
   restart the daemon and/or to clean up the recorded orphaned executions
   (the transient `ensemble-exec-<tracking-id>.service` units, which the
   daemon's own boot sweep stops and cleans on the next life).
4. **Never write** the file: the daemon is the only writer of live state.
   The file is DECISION SUPPORT for an observer, not a control surface.

The daemon stays the only writer of live state; the published file is a
durable projection of it, refreshed on every ledger mutation and on a
bounded interval (`RAM_GUARD_BUDGET_PUBLISH_INTERVAL_MS`, default 5000).

---

## Appendix K — The tool-level containment contract (2026-12-08)

> **THIS APPENDIX SUPERSEDES (d), (i) and C.3 where they disagree.** It is the operator contract for
> what shipped. Code anchors are cited so a reader can verify rather than trust.
>
> **Status of the code:** the portable core + platform seam `70600d6ac` · the corrected budget +
> durable publisher `7d9a3d3f8` · the test doubles + real-scope pack `19c362df4` · the handover doc
> `a3efd6883` · the mutation re-cut `8c5f7ac3f` · the kill ordering + the durable append (item 4d).
> **The shared durable-channel seam does NOT exist yet** (§K.8) — that is the turn-budget lane's
> module; until it lands the append runs behind a **MARKED SEAM** (§K.8.1).

### K.0 The three sentences

1. **The ceiling comes from AVAILABLE memory at spawn, never from total RAM**, and it is absolutely
   capped at 4 GiB.
2. **The fleet has a budget** — one execution can be legal while the *sum* of concurrent executions
   kills the host, so admission is serialized and exhaustion is a **refusal, not a queue**.
3. **Each execution runs inside its own transient systemd unit** whose `MemoryMax` is its
   reservation, so the kernel — not a sampling thread — does the killing, and the blast radius is
   that one unit.

The failure that closed all three: on 2026-12-07 a host-global OOM took down the daemon and a
neighbouring service. Root causes, in order: (1) a per-execution ceiling frozen at boot at
`0.7 × MemTotal` = 8,773,462,835 B (8.17 GiB of an 11.67 GiB host); (2) **no bound on the SUM**
across concurrent executions; (3) a take-down that was `PGSID`-scoped while measurement was
tree-scoped — `timeout(1)` calls `setpgid`, so a `timeout 1200 pytest -n auto` sweep moved the whole
fleet out of the tracked pgid, `killpg` reached only the shell, and `members_killable: 0` still
published `KILLED` while the orphaned ~7 GiB counted toward nothing.

### K.1 The per-execution ceiling — `MemAvailable` AT SPAWN, clamped

```
A = MemoryInfo.available_bytes()          # /proc/meminfo "MemAvailable" on Linux
per_exec_ceiling = clamp( 0.50 × A , 256 MiB , 4 GiB )
```

`daemon/services/ram_guard/ceiling.py:95-110` (`derive_ceiling_bytes`), `:113-161`
(`resolve_execution_ceiling`). **The three constants, with their line in this tree:**

| Constant | Value | Citation | Measured at |
|---|---|---|---|
| `RAM_GUARD_CEILING_FRACTION` | **0.50** | `daemon/services/ram_guard/ceiling.py:60`; `daemon/config.py:1930-1939` | 2026-12-21T20:28Z (code) |
| `RAM_GUARD_CEILING_FLOOR_BYTES` | **268435456** (256 MiB) | `daemon/services/ram_guard/ceiling.py:64`; `daemon/config.py:1940-1949` | 2026-12-21T20:28Z (code) |
| `RAM_GUARD_CEILING_HARD_CAP_BYTES` | **4294967296** (4 GiB) | `daemon/services/ram_guard/ceiling.py:68`; `daemon/config.py:1950-1958` | 2026-12-21T20:28Z (code) |

**The ceiling is RE-DERIVED PER SPAWN — never cached, never resolved at boot.** The call chain:

```
RamGuard.admit()                       daemon/services/ram_guard/guard.py:880
  └─ ONE MemAvailable read per ADMISSION   guard.py:975-980   (the read is at :978)
      └─ resolve_execution_ceiling(...)    guard.py:982  →  guard.py:859-878
          └─ ceiling.resolve_execution_ceiling(...)   daemon/services/ram_guard/ceiling.py:113-161
              └─ derive_ceiling_bytes(...)           daemon/services/ram_guard/ceiling.py:95-110
```

⇒ **`A` is read once per admission and threaded to BOTH the ceiling resolver and the ledger**
(`guard.py:978` → `:983`); the fleet budget is **RECOMPUTED per admission** from that same read
(`daemon/services/ram_guard/budget.py:471-510`), never cached.

**The detection-failure fallback is the FLOOR, not unlimited and not the legacy fraction.** When the
platform cannot answer, `available_bytes is None` ⇒ **256 MiB** with
`ceiling_source="floor-fallback"` and **ONE** ERROR-level log line
(`daemon/services/ram_guard/ceiling.py:144-152`; the branch is at `:144`, the log at `:145-151`,
the return at `:152`). The caller may also pass an explicit `ceiling_mib`/`ceiling_bytes`, which
wins entirely and reports `"explicit"` (`daemon/services/ram_guard/ceiling.py:137-143`).

* **`MemTotal` is NEVER an input.** That was the defect: `0.7 × MemTotal` handed ONE execution 70 %
  of the machine, and it was frozen at boot, so it never followed the host down. **SUPERSEDED
  (pre-D2) — live: `MemTotal` is never read on any path**
  (`daemon/services/ram_guard/ceiling.py:95-110`; the live input is `MemAvailable` at spawn,
  measured 2026-12-21T20:28Z).**
* **Three sources, never a silent fallback:**

  | `ceiling_source` | When | Value |
  |---|---|---|
  | `explicit` | the operator set `RAM_GUARD_CEILING_MIB` (or bytes) | exactly what was asked |
  | `floor-fallback` | the platform **cannot** answer | **256 MiB** + ONE ERROR line — a REDUCED ceiling, never unlimited, never the legacy `0.7 × MemTotal` |
  | `mem-available` | normal | `clamp(0.50·A, 256 MiB, 4 GiB)` |

* **Why 4 GiB is the right absolute cap on THIS host.** The measured worst case for a real command
  shape is the `-n 4` xdist sweep: 4 × ~768 MiB workers + controller ≈ **3.1–3.2 GiB**. A 4 GiB cap
  covers it with headroom and is **≈34 % of this host** (4.00 / 11.67 GiB) — against **70 %** before
  (**the pre-D2 value, superseded**: `0.7 × MemTotal`, resolved at boot —
  `daemon/services/ram_guard/ceiling.py:95-110`; the live formula and the live boot line
  `per_exec_ceiling=4294967296` are in §K.1 and at the top of this memo).
  A **16-worker fleet (10–12 GiB) is blocked**: no single execution can be granted it (4 GiB cap) and
  no fleet can be granted it (6 GiB cap, §K.2).
* **The 256 MiB floor is an ADMISSION floor, not a grant** (§K.2).
* **Worked values** (`RAM_GUARD_CEILING_FRACTION=0.50`):

  | `A` (MemAvailable) | `0.50 × A` | ceiling |
  |---|---|---|
  | 512 MiB | 256 MiB | 256 MiB (the floor binds) |
  | 4 GiB | 2 GiB | 2 GiB |
  | 8 GiB | 4 GiB | 4 GiB (the hard cap binds) |
  | 20 GiB | 10 GiB | 4 GiB (**the cap binds — this is the fix**) |

### K.1b The reservation ledger drains (fix cycle C2)

A reservation is taken at **admission** and returned when the execution is gone. Before fix cycle
C2 only one exit path returned it, so the ledger **leaked monotonically** and the lane reached
`budget-exhausted` after ~2–3 executions. Every exit path now funnels through **one idempotent
retire** (the `reservation_returned` flag on the record, set under the lock, so two racing paths
cannot double-release):

| Exit path | What it does |
|---|---|
| `release()` | the normal end — pops the record and returns the grant |
| `release(..., unit_stopped=True)` | the **stop-confirmed fast path** — the lane confirms ITS OWN unit was stopped ⇒ the contained record is retired at once: the grant returns in the SAME call, with no tick and no sweep |
| the **tick-path leg** | the unit's cgroup was seen running and is now EMPTY for two consecutive ticks ⇒ the contained record is retired on the tick (the sweep is not what frees it) |
| the **liveness sweep** | a dead pid ⇒ the record is dropped **and** the grant returned — EXCEPT a never-exec'd contained unit whose cgroup directory is still present: that one is **skipped** (the payload may still exec) and holds its paper until the directory goes away |
| the **lane's terminal pop** | the kill path's release — the grant returns with it |
| a **`register()` overwrite** | the overwritten watch's grant goes back — the overwrite drops the only reference to it |
| the **step-3 refusal** (no enforcer could be armed) | the grant returns **before** the typed refusal is returned — so a `containment-unavailable` refusal is **never masked** as `budget-exhausted` |
| the **spawn failure** (`arm()` raised or returned nothing) | the grant returns — `arm_prepared` does it |
| the **cancel INSIDE `arm()`** (iteration 002 — the spawn-point cancel: the unit was minted, the handle was never returned) | `_abandon_arm` stops the minted unit **BY NAME** (the kill request, then the `systemctl stop` confirmation through `release_armed`) and returns the grant **ONLY on a CONFIRMED stop**; an **UNCONFIRMED** stop **HOLDS** the paper — the grant stays accounted until the `INFLIGHT_TTL_S` net reclaims it — and is logged at ERROR with the unit named (approver note 3). **Two PRE-EXISTING limits of that confirmation:** (1) the **D-Bus in-flight window** — if the `systemd-run` client's `StartTransientUnit` is still in flight when the stop runs, the unit can **START AFTER the stop attempt** (the stop lands on a unit the manager has not created yet); (2) `_stop_ok` (`linux_cgroup.py`) counts rc=5 "not loaded" as a **successful** stop, so a cancel inside `arm()` can report a confirmed stop for a unit that has **not started yet**. On the **lane path** the lane's `finally` (LEDGER-FIRST, by `reservation_id`) still returns the grant when the lane unwinds — the hold binds a direct `arm_prepared` caller and the window before that `finally` |

### K.1c The reservation is held until the CONTAINMENT unit is gone (fix cluster C1)

Under **service** containment the payload lives in the transient unit's cgroup — a different session
and process group from the `systemd-run --wait` **client**. The release predicate used to count
only the CLIENT's group, so the release gates fired **when the client exited**, while the payload
was still running inside the unit: the reservation went back to the fleet budget, a new spawn was
admitted, and the live payload was no longer accounted for — *"the orphaned ~7 GiB counted toward
nothing"*. The `MemoryMax` still capped that execution individually; what was unbounded was the
**SUM** across concurrent executions, which is the thing the aggregate budget exists to bound.

The liveness question is now **containment-aware**: for a service-contained record the **unit's**
liveness decides, and it is judged by the unit's cgroup **procs EMPTINESS** — not by the cgroup
directory's existence (systemd removes the directory lazily, so a finished execution's unit can keep
it for a long time, and that lingering directory used to strand the reservation until the sweep).
Two consecutive empty observations flip the liveness (`RAM_GUARD_UNIT_EMPTY_TICKS = 2` — a
just-created unit's `cgroup.procs` can be transiently empty before the payload execs), and the
contained execution must also have been seen **running** at least once: a unit that never ran is
skipped on every sweep pass and holds its paper until its directory goes away. The pgid/sid/union
predicate still answers the question for the `tracked` lane, which has no unit.

**A refusal names its holders.** The refusal line and the refusal envelope carry `holders_total`
and `holders` — the TOP holders by paper (descending, `tracking_id:lane:unit:reservation_bytes:
measured_bytes:age_s`), bounded by `RAM_GUARD_HOLDERS_TOP_N` and `RAM_GUARD_HOLDERS_LINE_MAX_CHARS`.
Read them as "the records that were holding paper": they come from the registry view and do NOT
include the ledger's in-flight entries, so during an admit→register hand-off they can undercount
against `fleet_reserved_bytes`.

#### K.3.g The fence — its exact scope, and the probes behind it

**Probes (2026-12-08, disposable transient units on this host, ≤ 64 MiB, nothing on the live
daemon):** — *the `64 MiB` here is the deliberate **PROBE cap** of a disposable throwaway unit; it
is **NOT** the derived per-execution floor, which is **256 MiB**
(`daemon/services/ram_guard/ceiling.py:64`; measured 2026-12-21T20:28Z).*

| Probe | Result |
|---|---|
| **P1** `PrivateUsers=yes` | **NOT a boundary.** The payload kept its uid (`id -u` → 1000), so the polkit grant (which rests on the caller's identity) still applied: the unit-minting attempt **succeeded**. Property reads worked. |
| **P2** `InaccessiblePaths=-/run/dbus` **and** `-/run/user/<uid>/bus` | BOTH bus sockets are denied (the probe measured the system bus first: `Failed to connect to bus: Permission denied`; the user bus: `No medium found`). Minting is **denied on both**, and so are `systemctl` property reads (the known cost). |
| **P2b** + `InaccessiblePaths=-/run/user/<uid>/bus` | The **user bus** is denied too (`No medium found` on this host, which has no user D-Bus; the path is denied regardless). |

**P3 — the choice: P2, with BOTH bus paths.** It is the only mechanism that denies unit-minting on
both buses. Its cost is that `systemctl` (and any D-Bus client) stops working *inside* the guarded
execution. `PrivateUsers=yes` was rejected: it does not deny minting at all.

**The knob:** `RAM_GUARD_EXEC_DENY_UNIT_SPAWN` (default **OFF** — the Emperor's ruling: the threat
model is an accidental runaway, and an ON default would break the house workflow of `systemctl`
inside guarded executions). When ON it adds
`InaccessiblePaths=-/run/dbus` **and** `InaccessiblePaths=-/run/user/<uid>/bus` to the transient
unit.

**Exact scope — what is denied:** the **system bus** and the **user bus** sockets. **What remains
uncovered:** `InaccessiblePaths` is a path denial, not a sandbox — a payload that finds another
route to a bus (a different socket, a setuid helper) is not stopped; and the fence says nothing
about the kernel's own `MemoryMax`, which is the real cap.

### K.3.f The `ExecStart` exposure — the command body is world-readable (M5)

**The window.** With the C1 cleanup the transient unit is stopped when the execution
ends, so the exposure is now **the execution's lifetime** — not the daemon's (before
the fix every execution leaked a unit row AND its `ExecStart` for the daemon's whole
life). The unit's `ExecStart=` property is **world-readable**: any local user can run
`systemctl show ensemble-exec-<tracking>.service` and read the command body.

**The rule for operators and agents.** A command must **not** carry a credential
inline. The environment is already allow-listed (`RAM_GUARD`'s `FORWARDED_ENV_NAMES`:
`PATH`, `HOME`, `LANG`, `TMPDIR` plus the guard's own stamps — the daemon's live
credentials never travel into the unit's `Environment=`), so a secret belongs in an
**env var that is not forwarded** or in a **file** (0600, in a private directory), not
in the command line.

**(b) — the 0600 wrapper script — is OWED, and here is why.** The mitigation would write
the command to a daemon-owned 0600 file and make `ExecStart` the interpreter plus that
path. It is **not small for the LIST form**: a list command is an *argv*, and
serialising an argv into a script changes the execution semantics (quoting, `$0`, the
`exec` semantics) and therefore the `ExecStart` shape the guard is built around —
exactly the destabilisation the front door warned against. The **string** form
(`/bin/sh -c "<cmd>"`) could be wrapped without changing semantics, but a half-measure
that protects one command shape and not the other would leave the operator with a
false sense of coverage. **Recorded as future work**, with the string-only variant
named as the candidate.

### K.3e Which kill runs, per containment (fix cluster C1)

| Containment | The kill | Why |
|---|---|---|
| `service` | **the enforcer's `terminate()`** — the unit is stopped, so the whole cgroup goes with it | the sampling ladder's `os.killpg` targets the **CLIENT's** group; under service containment the payload is in the unit's cgroup, so that signal could not stop it |
| `tracked` | the **sampling ladder** — per-pid over the hardened union, then the group | the tracked lane has no unit; the payload is in the tracked group |

The tracked lane's **tool-timeout** kill now reaches the same members the guard's breach kill
reaches: the union (pgid ∪ session ∪ ownership stamp ∪ ppid-closure) is computed and passed to the
ladder, and the leader's start time is captured at arm time — without it the ladder's P5 identity
check REFUSED (`refused:leader-unreadable`), so that kill was a refusal and never a kill.

### K.2 The fleet and lane budget — the corrected algebra

```
A = MemAvailable at spawn                    (the host's REAL headroom)
D = the daemon's own ANONYMOUS footprint     (cgroup memory.stat "anon", or the /proc RssAnon sum)
R = the safety reserve                        (RAM_GUARD_FLEET_RESERVE_BYTES, default 512 MiB)

fleet_budget = max(0, min( 0.60 × A , A − D − R , 6 GiB ))
lane_budget  = 0.75 × fleet_budget

admission (SERIALIZED):
    ceiling_i = min(per_exec_ceiling, lane_remaining, fleet_remaining)
    if ceiling_i < 256 MiB or ceiling_i <= 0:  REFUSE  (reason="budget-exhausted"
        iff the measured term is genuinely short, else
        "budget-reservation-saturated" — the reason split, §5.2)
```

`daemon/services/ram_guard/budget.py:471-510` (`fleet_budget_bytes`), `:512-514`
(`lane_budget_bytes`), `:541-554` (`_derived_ceiling` — the GRANT), with the grant applied at
`:682-688` and the refusal predicate at `:737-744`. **The old `:15-47`, `:70-95` citation was
wrong** (those lines are the module docstring) and is superseded.

**Every term, named (measured 2026-12-21T20:28Z):**

| Term | Meaning | Value / source | Citation |
|---|---|---|---|
| **`A`** | the HOST's `MemAvailable`, **read PER ADMISSION** | the ONE read at `guard.py:978` | `daemon/services/ram_guard/guard.py:975-980` |
| **`D`** | the DAEMON cgroup's **`anon`** from `memory.stat` — **NEVER `memory.current`** | live: `anon` 1,280,876,544 B vs `memory.current` 1,605,394,432 B (**1.25×**) | `daemon/services/ram_guard/budget.py:495-496`; measured 2026-12-21T20:28:35Z |
| **`R`** | the safety reserve | `536870912` (512 MiB) | `daemon/config.py:1971-1981`; `budget.py:497-501` |
| the fraction term | `0.60 × A` | `0.60` | `daemon/config.py:1962-1970`; `budget.py:502` |
| the headroom term | `A − D − R`; **D UNKNOWN ⇒ the term is 0 ⇒ the fleet budget is 0 ⇒ EVERY admission is REFUSED (fail-closed)** | — | `daemon/services/ram_guard/budget.py:495-506` (the docstring states the fail-closed rule at `:478-493`) |
| the hard cap | `RAM_GUARD_FLEET_HARD_CAP_BYTES` | `6442450944` (6 GiB) | `daemon/config.py:1982-1989`; `budget.py:509` |
| the lane split | `lane = 0.75 × fleet` | `0.75` | `daemon/config.py:1990-1998`; `budget.py:512-514` |

* **The fleet budget is RECOMPUTED PER ADMISSION — it is NOT cached.** `A` is re-read at every
  admission (`daemon/services/ram_guard/guard.py:975-980`) and the budget is re-derived from it
  (`daemon/services/ram_guard/budget.py:471-510`). The live admission at 2026-12-21T20:19:18.512Z
  shows the whole chain re-deriving: `fleet_limit_bytes` 5,497,751,961 ⇒ implied
  `A = fleet_limit / 0.60` = 9,162,919,935 B.
* **THERE IS NO FLEET FLOOR.** The floor `F` (256 MiB) is an **ADMISSION floor on the GRANT**, not
  a floor on the fleet budget: if `ceiling_i < 256 MiB` (or `≤ 0`) the admission is **REFUSED** —
  never a partial grant (`daemon/services/ram_guard/budget.py:737-744`; the predicate is
  `ceiling_i < floor or ceiling_i <= 0` at `:737`). **Live proof** (2026-12-21T20:30:57Z):
  `requested=4294967296`, `lane_remaining=3909679718`, `fleet_remaining=251388723`,
  `floor=268435456` ⇒ the grant would have been 251,388,723 < 256 MiB ⇒
  `reason=budget-reservation-saturated`, the execution **REFUSED before the spawn**.
* **`0.60` is the FLEET fraction and is NOT the per-command fraction (0.50).** The per-command
  ceiling is `0.50 × MemAvailable` (§K.1); the fleet budget is `0.60 × A` — two different knobs
  with two different files (`daemon/config.py:1930-1939` vs `:1962-1970`).

* **`D` is ANONYMOUS-only — never `memory.current` / `MemoryCurrent`.** Those include reclaimable
  page cache; a budget that grows as the daemon's cache grows is not a budget
  (`daemon/services/ram_guard/platform/footprint.py`).
* **`D` is the DAEMON'S OWN footprint — not the raw unit-cgroup figure.** This is a measurement
  hazard with a real consequence. `A` (`MemAvailable`) **already excludes every used anonymous
  page** — the daemon's own *and* the live fleet's, whenever the fleet runs inside the daemon's
  cgroup. The unit cgroup's `memory.stat` `anon` **includes** that same in-cgroup fleet. Subtracting
  both from `A` **double-counts the fleet**, and `A − D − R` collapses.

  **Measured on the reference host while the lane's own test fleets were running:** `D ≈ 5.14 GiB`
  against `A ≈ 5.16 GiB` ⇒ `A − D − R < 0` ⇒ a budget of **0** ⇒ **every guarded spawn refused**.

  So `D_own` = the measured figure **minus the anonymous usage (`RssAnon`) of the live guarded
  executions whose payload is INSIDE the daemon's cgroup**. The caller decides which pids those are:
  the `tracked` lane's payloads are in-cgroup and are excluded; the `linux-cgroup` lane's payloads
  live in a **sibling** unit and contribute **nothing** to the measurement, so they are **never**
  excluded — subtracting them would *under-count the daemon* and inflate the fleet's headroom beyond
  what the host has. **The formula is not softened**: `A − D − R` stays, and an unknown `D` still
  REFUSES.

  **On the reference host at rest** (the test fleet gone): `A` = **8.656 GiB**, `D_own` = **1.767
  GiB** (the raw unit anon is the same — no live tracked fleet), `R` = 0.500 GiB ⇒ `A − D_own − R` =
  **6.389 GiB**, the fleet budget = **5.193 GiB** (the `0.60 × A` term binds), the per-execution
  ceiling = **4.000 GiB** (the hard cap binds), the reserved total = **0**. The numbers do **not**
  collapse at rest — the collapse was the fleet's own usage being counted twice.
* **The "+ Σ live usage" term is GONE.** The earlier formula added the fleet's own consumption back
  to the base, i.e. it treated it as *spendable* headroom. Counter-example: at `A = 2 GiB` with a
  2.8 GiB baseline it computed **~2.9 GiB — more memory than the host has free**. The static
  reservation ledger already accounts for the fleet's consumption (a reservation is held until the
  execution is confirmed gone), so adding usage back would **double-spend** it.
* **Worked examples** (`R = 512 MiB`; `D` illustrative at 2.8 GiB — **measure it on your host**, from
  `anon`, never from `MemoryCurrent`):

  | `A` | `A − D − R` | `0.60 × A` | 6 GiB cap | `fleet_budget` | what it means |
  |---|---|---|---|---|---|
  | **2 GiB** | **−1.3 GiB** | 1.2 GiB | 6 GiB | **0** | **EVERY spawn REFUSED** (`budget-exhausted`) — the **HEADROOM term binds, not the cap**; a "6 GiB ceiling" at 2 GiB available is fiction |
  | **4 GiB** | 0.7 GiB | 2.4 GiB | 6 GiB | **0.7 GiB** | exactly ONE concurrent execution (`per_exec = min(clamp(2 GiB), 0.7) = 0.7 GiB`, above the floor); a second → remaining 0 → refused |
  | **10 GiB** | 6.7 GiB | 6.0 GiB | 6.0 GiB | **6.0 GiB** | the **hard cap binds**; `per_exec = min(clamp(5 GiB → 4 GiB), 6.0) = 4 GiB` → exec A 4 GiB, exec B 2.0 GiB, exec C refused (0 < floor) |

* **The two proofs, stated once so they can be checked:**
  * **`fleet_budget ≤ A − D − R` always.** `min` over a set is ≤ each member, and the member
    `A − D − R` is exactly the headroom bound. `max(0, ·)` only *lowers* it. So the fleet can never
    be granted more than the host's headroom after the daemon and the reserve.
  * **`fleet_budget ≤ 6 GiB` always.** The hard cap is the third member of the `min`.
  * **`fleet_budget ≥ 0` always.** `max(0, ·)`.
* **SATURATION is a feature.** As the fleet consumes memory, `A` falls ⇒ `fleet_budget` falls ⇒
  `Σ reserved` can exceed it ⇒ `fleet_remaining < 0` ⇒ **new spawns are refused while the existing
  executions continue** (each is kernel-capped by its own `MemoryMax`). A budget that shrinks as the
  fleet grows is intended, not a defect.
* **The lane split** (`lane_budget = 0.75 × fleet_budget`) is the per-INSTANCE bound: one instance
  cannot consume the whole fleet. An instance's second concurrent execution competes with its own
  lane remainder *and* the fleet remainder.
* **A non-positive ceiling is NEVER a grant (v0.32.49 Phase-3, F10).** The refusal predicate is
  `ceiling_i < floor OR ceiling_i ≤ 0`. The `≤ 0` arm closes a starved-host hole on the
  FLOOR-EXEMPT path (an explicit per-call ceiling, `floor_bytes = 0`): there `ceiling_i = 0` and
  `0 < 0` was false, so a `MemoryMax = 0` execution was ADMITTED on a host with no fleet budget.
  The refusal keeps the reason split — the measured term fits ⇒ `budget-reservation-saturated`
  (projection). The production floor F (256 MiB) is unchanged; only the exempt path tightens.

### K.3 The containment shape — the transient service

Each guarded execution (`bash.exec`, `proc.exec`) runs in **its own transient systemd unit**:

```
ensemble-exec-<tracking_id>.service          # unit name ↔ record map; non-[A-Za-z0-9_.:-] → "-"
```

```
# ── THE LIVE SHAPE (bus = USER, the DEFAULT) ─────────────────────────────────
# There is NO --uid/--gid on the user bus: the user manager already runs as
# this uid, and --uid/--gid there fail 216/GROUP (linux_cgroup.py:579-586).
systemd-run --user --unit=ensemble-exec-<id>.service --wait --pipe --quiet \
    --property=MemoryMax=<the GRANTED CEILING> \
    --property=MemorySwapMax=0 \
    --property=OOMPolicy=stop \
    --property=KillMode=control-group \
    --working-directory=<cwd> \
    --setenv=<allow-listed name>=<value> ...      # PATH, HOME, LANG, TMPDIR + the guard's stamps ONLY
    -- <payload argv>

# ── THE LEGACY SYSTEM-BUS SHAPE (bus = SYSTEM, explicit only) ───────────────
# --uid/--gid are emitted ONLY on the system bus (linux_cgroup.py:603-605):
# a system transient runs as ROOT otherwise.
# The two InaccessiblePaths lines are present ONLY when
# RAM_GUARD_EXEC_DENY_UNIT_SPAWN=1 — they deny BOTH bus sockets, and they are
# SYSTEM-BUS ONLY: on the rootless user manager the mount-ns property family is
# ACCEPTED-but-NOT-ENFORCED, so the deny+user combination FAILS CLOSED
# (linux_cgroup.py:610-625).
systemd-run --unit=ensemble-exec-<id>.service --wait --pipe --quiet \
    --uid=<euid> --gid=<egid> \
    --property=MemoryMax=<the GRANTED CEILING> \
    --property=MemorySwapMax=0 \
    --property=OOMPolicy=stop \
    --property=KillMode=control-group \
    --property=InaccessiblePaths=-/run/dbus \
    --property=InaccessiblePaths=-/run/user/<uid>/bus \
    --working-directory=<cwd> \
    --setenv=<allow-listed name>=<value> ...      # PATH, HOME, LANG, TMPDIR + the guard's stamps ONLY
    -- <payload argv>
```

`daemon/services/ram_guard/platform/linux_cgroup.py:543` (`build_unit_name`),
`daemon/services/ram_guard/platform/linux_cgroup.py:557-656` (`build_service_argv` — the `--user`
flag at `:598`, the `--uid`/`--gid` at `:603-605`, the four properties at `:606-609`); the
spawn-time call at `daemon/services/ram_guard/platform/linux_cgroup.py:1782-1800` and the boot
sweep's unit selector at `daemon/services/ram_guard/platform/linux_cgroup.py:1334-1362`. **The old
`:448-506` / `:667-700` citation was wrong and is superseded.**

* **`MemoryMax` = the execution's GRANTED CEILING**, i.e.
  `min(requested, lane_remaining, fleet_remaining)`
  (`daemon/services/ram_guard/budget.py:541-554`, applied at `:682-688`). The value travels
  `prepared.ceiling_bytes` → `enforcer.arm(request, ceiling_bytes)`
  (`daemon/services/ram_guard/spawn.py:869`) → `memory_max_bytes`
  (`daemon/services/ram_guard/platform/linux_cgroup.py:1785`) → `--property=MemoryMax=`
  (`:606`). The kernel enforces it; there is no sampling thread between the breach and the takedown.
  (The ledger's **reservation** is a separate quantity — the paper the execution holds against the
  fleet budget; the **ceiling** is what the kernel caps. They coincide at admission and diverge
  afterwards as the measurement lands.)
* **`MemorySwapMax=0` is MANDATORY, not cosmetic.** With this host's 8 GiB swap a 200 MiB hog was
  **absorbed into swap** (`peak 146.5M`, `oom_kill=0`, `Result=success`) — **no OOM, no reaction**.
  Without it the breach hides in swap and the guard sees nothing. The knob is
  `RAM_GUARD_EXEC_SWAP_MAX_BYTES`, default `0`.
* **`OOMPolicy=stop` is scoped to the service** — it is set on the transient unit, never on
  `ensemble-main.service`.
* **`--uid`/`--gid` are emitted ONLY on the SYSTEM bus** (`daemon/services/ram_guard/platform/linux_cgroup.py:603-605`):
  on the system bus the payload would default to **ROOT** unless pinned, so the LEGACY system-bus
  shape pins `--uid=<euid> --gid=<egid>`. **On the USER bus — the live default — they are NOT
  emitted at all**: the user manager already runs as this uid and `--uid`/`--gid` there fail
  `216/GROUP` (`linux_cgroup.py:579-586`).
* **No `--collect` on the spawn path** — the unit's `Result` must be read *before* it is
  garbage-collected. After the read: `stop` + `reset-failed`, so no unit rows leak.
* **The cgroup is a SIBLING of the daemon unit's — but the two are on DIFFERENT BUSES.** The
  pre-D2 statement *"both under `/system.slice/`"* is **wrong for the live shape and is
  superseded**:

  | | daemon's OWN unit | the EXEC units |
  |---|---|---|
  | bus | **SYSTEM** | **USER** |
  | cgroup | `/system.slice/ensemble-main.service` | `/user.slice/user-1000.slice/user@1000.service/app.slice/ensemble-exec-<id>.service` |
  | `MemoryMax` | `infinity` (**by design**) | the granted ceiling |
  | `MemoryHigh` | `infinity` | `infinity` (**never set by the guard**) |
  | `MemorySwapMax` | `infinity` | `0` |
  | `OOMPolicy` | `stop` | `stop` |
  | `KillMode` | `mixed` | `control-group` |

  Measured 2026-12-21T20:28:22Z (daemon unit) and 2026-12-21T20:28:27Z (exec units). The
  **safety argument (§K.4) is unchanged and even stronger**: the exec unit's cgroup is on a
  **different manager entirely**, so a takedown there cannot roll up into the daemon's cgroup.
* **Boot sweep:** the daemon stops and cleans any leftover `ensemble-exec-*.service` from a previous
  life (their consumer is gone). **A failed sweep is an ERROR, never silent.**
* **Reading the outcome:** `systemctl show <unit> -p Result` ⇒ **`Result=oom-kill` is the
  discriminator**; the unit's `memory.events` `oom_kill` counter is the corroborator; `memory.peak`
  supplies `observed_peak_bytes` for free (no sampling needed). The envelope maps it to
  `reason="cgroup-oom-kill"`.
* **The known escape hatch, named:** a guarded command that itself runs `systemd-run --scope` moves
  out of the capped cgroup into a **sibling scope** and escapes the cap. The optional fence
  `RAM_GUARD_EXEC_DENY_UNIT_SPAWN=1` denies the child unit **both** bus sockets — `/run/dbus`
  AND `/run/user/<uid>/bus` — so it cannot mint its own scope on either bus — **leave it OFF unless
  needed**, because it also blinds legitimate `systemctl` reads inside guarded executions.

#### K.3.h The per-unit cap — the live shape (measured 2026-12-21T20:28Z)

* **The exec units are TRANSIENT, per-execution units on the USER bus**, minted by
  `systemd-run --user` (`daemon/services/ram_guard/platform/linux_cgroup.py:598`, the argv builder
  `daemon/services/ram_guard/platform/linux_cgroup.py:557-656`, spawned at
  `daemon/services/ram_guard/platform/linux_cgroup.py:1782-1800`). They live in `app.slice`:
  `/user.slice/user-1000.slice/user@1000.service/app.slice/ensemble-exec-<id>.service`
  (measured 2026-12-21T20:28:27Z).
* **`MemoryMax` = the GRANTED CEILING** = `min(requested, lane_remaining, fleet_remaining)`
  (`daemon/services/ram_guard/budget.py:541-554`, applied at
  `daemon/services/ram_guard/budget.py:682-688`; the value path is
  `daemon/services/ram_guard/spawn.py:869` → `daemon/services/ram_guard/platform/linux_cgroup.py:1785`
  → `daemon/services/ram_guard/platform/linux_cgroup.py:606`). It is **not** the 4 GiB hard cap and
  **not** a fixed number: it is re-derived at every admission.
* **`MemoryHigh=infinity` — the guard NEVER sets it.** `MemoryHigh` appears nowhere in the
  emitted property list (`linux_cgroup.py:606-609` emits exactly four properties:
  `MemoryMax`, `MemorySwapMax`, `OOMPolicy`, `KillMode`).
* **`MemorySwapMax=0`**, **`OOMPolicy=stop`**, **`KillMode=control-group`**
  (`daemon/services/ram_guard/platform/linux_cgroup.py:606-609`).
* **Observed `MemoryMax` live (2026-12-21T20:28:27Z): 2,615,090,380 · 3,004,968,140 ·
  3,155,086,336 · 3,976,480,972 · 4,080,360,242 B** (2.44–3.80 GiB); the probe measured a full
  observed range of **0.49 (unit UNVERIFIED)–3.83 GiB (max 4,116,003,840 B)** (probe-sourced — the probe's HIGH figures
  were GB, not GiB; the low end `0.49` has no raw bytes — its unit is UNVERIFIED; raw bytes not independently verifiable from the repo).
* **There is NO template and NO drop-in for these units.** Each one is minted per execution and
  dies with it (the unit is `stop`ped + `reset-failed` after its `Result` is read). The daemon's
  own unit is the only unit with a drop-in directory
  (`/etc/systemd/system/ensemble-main.service.d/` — `10-zero-env-reset.conf`,
  `20-core-capture.conf`; neither carries a `Memory*` directive; measured 2026-12-21T20:28:22Z).
* **The daemon's OWN unit has `MemoryMax=infinity` BY DESIGN** (§K.12: this lane never writes
  unit properties). The daemon unit is on the **SYSTEM** bus
  (`ControlGroup=/system.slice/ensemble-main.service`); the exec units are on the **USER** bus.
* **A SYSTEM-bus `systemctl list-units 'ensemble-exec-*.service'` shows ZERO of these units** —
  they live on the user bus (measured 2026-12-21T20:28:35Z: the system-bus listing returned
  **0**). **This misreading is already on the record**: an operator who concludes "the guard is not
  arming anything" from a system-bus listing is looking at the wrong manager. Use
  `systemctl --user list-units 'ensemble-exec-*.service'`.

#### K.3.i Which instrument bites first — the ordering

1. **THE FLEET BUDGET bites at ADMISSION.** It shrinks the grant and **refuses new spawns**:
   `ceiling_i = min(requested, lane_remaining, fleet_remaining)`, and if that lands below the
   256 MiB floor the admission is REFUSED **before the spawn** — nothing is armed,
   `containment=none`, the command never starts
   (`daemon/services/ram_guard/budget.py:737-744`; the reason split `budget-exhausted` (measured)
   vs `budget-reservation-saturated` (projection) at `:741-744`). **Live proof: 2026-12-21T20:30:57Z**
   — `requested=4294967296`, `lane_remaining=3909679718`, `fleet_remaining=251388723`,
   `floor=268435456` ⇒ refused.
2. **THE PER-UNIT KERNEL CAP bites at RUNTIME.** `MemoryMax` fires the **instant** the unit crosses
   it — the kernel kills that cgroup and systemd records `Failed with result 'oom-kill'`. The
   daemon's sampling lane is **not** involved in this kill. Live volume (measured
   2026-12-21T20:30:16Z): **32** `oom-kill` results since 2026-12-21T00:00Z, **35** since
   2026-12-20T00:00Z on the user bus (**the count MOVES**); the probe counted 19 today / 38 since
   2026-12-20 (`CONSTRAINT_MEMCG`, probe `8e4615bc`, anomaly `6465a969` — **probe-sourced; the
   report is not in the repo and nothing references it**).
3. **THE 4 GiB PER-COMMAND CEILING NEVER binds.** The grant is
   `min(requested, lane_remaining, fleet_remaining)`, so it is **always ≤** the derived ceiling
   (`daemon/services/ram_guard/budget.py:541-554`). The 4 GiB hard cap
   (`daemon/services/ram_guard/ceiling.py:68`) is a ceiling on the **REQUEST**, not on the grant:
   when the fleet is tight the grant is far below it, or refused outright (see 1).
4. **THE 512 KB bash / `ng build` kills are the SAME SHAPE.** A small command is **not** the
   cause: its unit's **granted** cap was already low and a **sibling payload** in the same cgroup
   crossed it. The kill names the **unit**, not the culprit — read the unit's `MemoryMax` and its
   `memory.peak`, not the command's name.

**⇒ Operator order of operations:** read `state.json` (the budget) first — it is the only
unauthenticated read surface (§C.4a); then `systemctl --user show ensemble-exec-<id>.service`
for the unit's `MemoryMax`/`Result`; then the authenticated endpoint for the heartbeat + counters.

#### K.3.d The tripwire — an ACCIDENT guard, NOT a boundary

> **READ THIS BEFORE BELIEVING ANY COVERAGE CLAIM.** The tripwire has been bypassed **three times in
> three cycles** (leading-token only → first-position only → keyword/substitution blind). It is now
> an explicitly-documented **UX/ACCIDENT guard**: it stops the shapes an agent produces *by
> accident*. It is **NOT a security boundary**, and no claim below should be read as one.

**What it actually refuses (fix cluster F1):**

| Refused | Why |
|---|---|
| `systemd-run` in the **command position of any segment** — `echo hi; systemd-run …`, `true && systemd-run …`, `cat f \| systemd-run …` | the shell parses the separator at run time, so the payload really would mint a sibling unit under `/system.slice/` |
| the token after a **wrapper chain** — `sudo`/`env`/`nice`/`nohup`/`stdbuf`/`exec`/`time`/`timeout`/`command`/`xargs` | `sudo -n systemd-run …` is the accidental shape |
| the token after a **KNOWN exec wrapper** — `setsid`, `ionice`, `chrt`, `taskset`, `unshare`, `runuser`, `busybox`, `flock` — looked past **with its flag grammar** (`flock -n systemd-run …`, `chrt 5 systemd-run …`) | the wrapper set is **CLOSED** (fix cluster G): a KNOWN wrapper is looked past; an **UNRECOGNISED** leading token **STOPS the scan** (`mysterybin systemd-run …` is ALLOWED — the false refusal is gone). `su -c 'systemd-run …'` and `flock <file> systemd-run …` were **NOT covered** (executed 2026-12-09, both ALLOWED) — they are now **REFUSED**; the full statement is §K.3.d.1 **F1** |
| a **combined interpreter flag** — `bash -lc "systemd-run …"`, `sh -ec "systemd-run …"` | and the `-c` script's own segments, recursively (depth cap 2) |
| a **command substitution or backtick** — `$(systemd-run …)`, `` `systemd-run …` `` | and `eval '<script>'`, whose argument is a script |

**What it allows (deliberately):** `echo systemd-run` · `grep systemd-run docs.md` ·
`cat docs.md | grep systemd-run` — the word as a plain **ARGUMENT** is not a command position. A
visible false refusal on a read-only grep is worse than the residual it closes.

**The residual classes — NAMED, and made VISIBLE rather than silently unscanned:**

* the **shell keywords** — `if/then`, `elif`, `for/while/until/do`, `case …)`, `{`, `!`, `[[ ]]`,
  `(( ))`. These open nested command contexts the scan does not model. They are **deliberately not
  chased** with more grammar; instead, a command containing one is **ALLOWED and REPORTED** — the
  guard logs the not-modelled classes so the coverage limit is observable.
* a **substitution past the depth cap** (2 levels) — likewise reported.
* the **wrapper grammars** are hand-written, not exhaustive: a wrapper flag whose value-takingness
  is unknown has its next token consumed **and** that token treated as a candidate position — and since
  iteration 005 the candidate is CHASED through the **FOUR payload classes the guard models** (the
  interpreters, the `eval`, the runners, the lock file), so a wrong wrapper grammar **in the UNKNOWN
  direction** no longer hides a payload **that is in one of those four classes**.  **It does NOT follow
  that a wrong grammar hides nothing**: a candidate that is ITSELF a transparent wrapper is not one of
  the four classes, so the chase does not re-read the inner wrapper's flags with the inner wrapper's own
  grammar — `_skip_wrapper_args_with_positions` is called with the **OUTER** wrapper's `base`, and the
  inner wrapper's short flag is classified by the OUTER wrapper's table.  That class is NAMED in "What
  remains open" below, with five measured pairs.  **The VALUE direction is a DIFFERENT class and it is
  still OPEN**: a flag the guard's own table calls value-taking, whose value the binary treats as
  **OPTIONAL**, swallows the payload as the flag's value — the token is consumed and NEVER returned as a
  candidate, so the chase never starts.  What the four classes can still hide is a payload in a shape the
  guard does **not** model at all — an option whose value is a script the guard has no rule for
  (`wrapper --script '…'`): the candidate is a string, and a string is not chased.
* **F1 — an ATTACHED value flag followed by an interpreter / `eval` / substitution chain**
  (`nice -n5 sh -c 'systemd-run --unit=escape true'`) was **ALLOWED**; it is now **REFUSED** — the
  attached-value grammar and the candidate chase are **CLOSED** (measured 2026-12-22: the pre-fix
  module missed **300** of the 416 enumerated rows — 200 root-scan + 100 unit-spawn — and 8 of the
  TWINS; the fixed module misses **0**). The full statement is
  §K.3.d.1 **F1**.
* a **`su`-prefixed payload** — `su -c 'systemd-run --unit=x true'` was **ALLOWED** (executed
  2026-12-09: `su` was an UNKNOWN leading token and the CLOSED set stopped the scan at it); it is now
  **REFUSED** — `su`/`runuser` are payload-carrying wrappers now, aligned with the bash lane's own
  matcher (`daemon/tools/_systemctl_guard.py:450`). The full statement is §K.3.d.1 **F1**.
* a **bare-`flock`-prefixed payload** — `flock /tmp/l systemd-run --unit=x true` was **ALLOWED**
  (executed 2026-12-09: `flock`'s lock-file argument was taken for the payload and `systemd-run` was
  never a position); it is now **REFUSED** — `flock` has its own operand handling (the first operand is
  the lock FILE, the rest is the command). The full statement is §K.3.d.1 **F1**.

**⇒ WITH THE FENCE OFF, THE TRIPWIRE IS THE ONLY BARRIER AGAINST A CONTAINED PAYLOAD MINTING ITS
OWN UNIT — AND IT IS NOT A BOUNDARY.** On this platform there is **no hard boundary** against that
escape unless the fence is ON (§K.3.g). The containment weight therefore rests on the ledger's
fleet cap plus the unit's `MemoryMax`, and the escape risk is NAMED, not closed.

#### K.3.d.1 The root-fs recursive-scan tripwire — the ROOT OPERAND only

> **THE CANDIDATE IS EVALUATED ON THE COMMAND TEXT ONLY.** A command carried in the tool call's
> **`input`/stdin** is **NOT a candidate** — the tripwire reads the `command` field, never the
> bytes the child reads on stdin. (The stdin stream is out of scope by design; the refusal is
> about the command the agent typed, not about what the child later consumes.)

**What it refuses** — a command that names the **ROOT** (`/`) as a recursive traversal root:

| Tool | Recurses by default? | Refused |
|---|---|---|
| `grep` | **NO** — only `-r` / `-R` / `--recursive` / `-d recurse` (combined clusters walked letter by letter) | `grep -rl <pat> /` |
| `rg` / `ag` | YES | `rg <pat> /` |
| `find` | YES (the path operands come first, after the leading no-argument options) | `find / -name x` |
| `du` | YES (it takes no pattern — EVERY non-option operand is a path) | `du -sh /` |

**The ROOT SET IS `/` — ONLY.** `/proc` and `/sys` are **NOT** refused (settled with the
operator: the port_holder's own `/proc/*/fd` walk must stay legal), so `find /proc -name x` and
`du -sh /proc/1234/fd` are **ALLOWED**. A **TARGETED PATH** is allowed whatever the flags:
`du -shx /home/nea/x` is ALLOWED while `du -sh /` is REFUSED — the alternative the refusal names
is a **targeted path**, NOT a flag. (`-x` / `--one-file-system` does **not** make the ROOT operand
legal.)

**THE WRAPPER FLAGS ARE TRANSPARENT — attached or separated (iteration 002, step 2; the nested payload
closed by the payload-grammar lane, §K.3.d.1 F1).** A
transparent wrapper's own arguments never hide the payload: the candidates behind an UNRECOGNISED
flag are COMMAND POSITIONS, so each is checked as one — and CHASED as a payload (F1 below). A value flag written **ATTACHED**
(`nice -n5`, `stdbuf -oL`, `timeout -s9`, `ionice -c3`, `taskset -c0`, `xargs -n1`) is therefore
refused **exactly like its SPACE-SEPARATED twin** (`nice -n 5`, `stdbuf -o L`, `timeout -s 9`,
`ionice -c 3`, `taskset -c 0`, `xargs -n 1`) — the same command must never get two verdicts. Before
this closure the root-scan detector DISCARDED those candidates while the unit-spawn detector in the
same file KEPT them (`positions.extend(extra)`), so the root-scan half under-refused exactly the
attached forms.

**F1 — CLOSED: A CANDIDATE POSITION IS A PAYLOAD POSITION (the payload-grammar lane, 2026-12-22; iteration
005, 2026-12-22).** The attached-flag closure above holds for the **DIRECT** payload (`nice -n5 du -sh /`
is refused). It now holds for the **NESTED** one too. Five halves, each pinned BEHAVIOURALLY and each
wired in **BOTH** detectors unless the half says otherwise:

* **the GRAMMAR** — a wrapper's own flag whose value is GLUED to it (`nice -n5`, `stdbuf -oL`,
  `timeout -s9`, `ionice -c3`, `taskset -c0`, `xargs -n1`) or written with an `=` (`timeout --signal=9`)
  consumes **nothing more**: the token that follows it is the wrapper's **PAYLOAD**, so the payload
  recursion (interpreter `-c` / `eval` / substitution) applies to it. `_wrapper_flag_kind`
  (`daemon/services/ram_guard/spawn.py`) classifies a wrapper flag as value-next / value-attached /
  non-value / unknown, and walks a SHORT cluster letter by letter, the GNU way. Before this the glued
  form was an UNKNOWN flag, so the scanner swallowed the payload as a possible flag VALUE and returned
  it as a bare CANDIDATE — and a candidate was checked as one command word and never chased.
* **the CANDIDATE** — a candidate behind an **unknown** flag is a **payload position**: it is CHASED
  (`_payload_positions` in the unit-spawn detector, `_root_fs_scan_at` in the root-scan detector) through
  the SHARED `_payload_context` — not merely listed as one command word. **Iteration 005 closed the class
  gap**: the chase now covers **every** payload class the detectors chase for a KNOWN wrapper — the
  interpreters, the `eval`, the **runners' command string** (`su -c '…'`, `runuser -c '…'`) and the
  **lock file's command** (`flock <file> <cmd>`, `flock -c '…'`). Before this the chase covered the
  interpreters and the `eval` only, so `nice --unknown su -c "systemd-run --unit=escape true"` was
  ALLOWED while the same command behind a KNOWN wrapper (`sudo -n su -c …`) was REFUSED — the same
  command, two verdicts.
* **the LONG TWIN** — a long option that is the GNU twin of a known short option is classified EXACTLY
  like that short option (`WRAPPER_LONG_FLAG_TWINS`): `sudo --non-interactive` IS `sudo -n`,
  `sudo --login` IS `sudo -i`, `sudo --preserve-env` IS `sudo -E`, `ionice --ignore` IS `ionice -t`. The
  table is ENUMERATED from the guard's own flag tables (never hand-picked) and the long names are the
  GNU ones the binaries carry (`sudo --help`, `ionice --help`, `flock --help`, `xargs --help` on the
  deployment host). Before this the long form was an UNKNOWN flag, so the payload behind it was one
  word further away and the same command got two verdicts.
* **the LONG TWIN IS SINGLE-SOURCED — and the pin ENFORCES it (iteration 003).** A long option is
  spelled in its twin table and NOWHERE else; a short option is spelled in the canonical flag tables
  and is never a key of a twin table. **The runner set was the exception until iteration 003**: its
  17 long forms (`su`: 8, `runuser`: 9) were spelled in BOTH the twin table
  (`RUNNER_LONG_FLAG_TWINS`) and the canonical runner tables (`RUNNER_VALUE_FLAGS`,
  `RUNNER_NON_VALUE_FLAGS`), and the classifier consults the canonical tables FIRST — so the twin
  lookup was DEAD for all 17 and the long form and its short twin agreed only BY COINCIDENCE. The
  canonical runner tables now carry the **short forms only** (`su`: `-g -G -w -s` / `-m -p - -l -f
  -P`; `runuser`: the same plus `-u`), the twin table carries the long forms only, and the twin
  lookup is LIVE for every entry — so the pair is classified identically BY CONSTRUCTION, not by
  coincidence. The disjointness is **PINNED**, not narrated:
  `TestTheRunnerLongFormsAreSingleSourced` in
  `tests/unit/services/test_ram_guard_payload_grammar.py` fails if a long form reappears in a
  canonical table, if a short form becomes a twin-table key, or if a twin stops resolving. The
  ENUMERATED matrix is untouched — it reads `WRAPPER_VALUE_FLAGS` (the wrapper table), which the
  reorg does not touch. **Two qualifications, stated rather than glossed:** (1) the wrapper twin
  table's entries are derived from the guard's own tables EXCEPT `ionice`'s two (`--classdata`,
  `--ignore`), whose SHORT twins are in NEITHER table by design — both sides are UNKNOWN, which is
  the fail-toward-refusal answer, and the pair agrees; (2) the runner set is NOT part of the
  transparent-wrapper ENUMERATION (the runners are not transparent wrappers), so its grammar never
  moves the enumerated matrix.
* **the RUNNERS** — `su` and `runuser` are **payload-carrying wrappers**: their `-c`/`--command` value is
  a COMMAND STRING run by a shell, and the scan chases it (the attached form `su -c<cmd>` too).  This
  mirrors the house's OWN model — the bash lane's pure matcher, which the bash AND proc lanes share,
  carries `_COMMAND_STRING_RUNNERS = {"su", "runuser"}`
  (`daemon/tools/_systemctl_guard.py:450`, chased at `:2200`) — because a guard must not hold two
  disagreeing notions of "a command that carries a payload".  Before this `su` was an UNKNOWN leading
  token (the CLOSED set stopped the scan at it) and `runuser`'s `-c` value was swallowed as an unknown
  flag's: `su -c 'systemd-run --unit=escape true'` minted a unit OUTSIDE the capped cgroup, unrefused.
  **Iteration 005 also closed the BARE USER word**: with no `-u`/`--user`, the runner's first operand is
  the USER and the TAIL is the command line the shell runs (util-linux `runuser`/`su` semantics:
  `runuser [options] [-] [<user> [<argument>...]]`), so `runuser root systemd-run --unit=escape true`
  is REFUSED. The tail is chased in TWO views — the argv (which keeps a quoted script's boundaries) and
  the shell's words (which split a quoted command line) — because neither view alone sees both payloads.
  **THE `runuser` ASYMMETRY (iteration 003, the approver's note N4) — STATED, not unified.** `runuser`
  is the ONLY runner in `TRIPWIRE_TRANSPARENT_TOKENS` (`su` is NOT one — see the comment above the
  runner tables), so it carries **TWO** flag grammars: the transparent-wrapper one
  (`WRAPPER_VALUE_FLAGS["runuser"]`: `-u`/`--user`, `-g`/`--group`; `WRAPPER_NON_VALUE_FLAGS["runuser"]`:
  `--`) AND the runner one (`RUNNER_VALUE_FLAGS` / `RUNNER_NON_VALUE_FLAGS`: the short forms only, plus
  the runner's long twins). `su` carries only the runner grammar. The two `runuser` grammars AGREE on
  every flag they share, so the asymmetry costs no verdict today; it is stated here because a second
  grammar is a liability in a security-sensitive parser — one edit to one of the two tables could
  split a flag's classification, and only the runner table's twin lookup is pinned. **Not unified in
  this iteration**: unifying would MOVE the transparent-wrapper enumeration (the 416-row matrix reads
  `WRAPPER_VALUE_FLAGS`), which the approver's ruling forbids.
* **the LOCK FILE** — `flock <file> <cmd>` is NOT a transparent prefix: the first non-option operand is
  the lock FILE and the REST is the command, so `flock /tmp/l systemd-run --unit=escape true` is
  refused (the file is not the payload).  The file is still CHECKED as a command position — a TEXT
  tripwire cannot know what a file is named, and `flock -n systemd-run true` stays refused (the
  house's own pin).  The wrapper's own flags — the value-taking `-w` (its documented long form is
  `--timeout`; BOTH are read), attached (`-w5`, `--wait=5`) or separated — are consumed first.
  **Iteration 005 also closed the `-c` command string**: `flock -c '…'` and `flock <file> -c '…'` carry
  a COMMAND STRING run by a shell, and it is chased exactly like the runners' `-c`.

**THE HELPER HAS EXACTLY ONE SHAPE — THERE IS NO TOKEN VIEW.**  The wrapper-argument skipper is
`_skip_wrapper_args_with_positions`, which returns **POSITIONS**, because a candidate's own argv is the
tokens that FOLLOW it.  The token-returning twin (`_skip_wrapper_args`) was **DELETED** in this lane
(commit `b71427670`; the lane's commit `218bce2c1` still describes it as *kept*, because that commit
predates the deletion — the SOURCE is the record, and the helper is GONE): a token-only view silently
drops that argv — exactly the defect that let a candidate hide a payload — so a second shape beside the
right one is a liability in a security-sensitive parser.  **Do not re-add a token view**; a source-level
pin fails if one appears.

The flag set is **ENUMERATED from the guard's own tables** (`TRIPWIRE_TRANSPARENT_TOKENS` +
`WRAPPER_VALUE_FLAGS`) — **52 value flags over 11 wrappers (26 short, 26 long)** — never hand-picked; the
payload shapes come from the detectors' own recursion helpers (interpreter `-c`, `eval`, `$( )`, a
backtick). The matrix is 52 flags × 4 shapes × 2 scripts = **416 rows**, each with its SPACE-SEPARATED
twin (832 commands).

**MEASURED.** The pre-fix module missed **300 of the 416 attached rows** (the root-scan detector **200**,
the unit-spawn detector **100**) — `nice -n5 sh -c 'du -sh /'`,
`nice -n5 eval 'du -sh /'`, `nice -n5 $(du -sh /)`, `nice -n5 sh -c 'systemd-run --unit=escape true'` and
the same shapes behind every other enumerated flag — while **every twin was refused** (the same command,
two verdicts). The fixed module misses **0**. **The pre-fix module ALSO missed 8 of the TWINS** — the
SEPARATED lock-file value forms (`flock -w 5 /tmp/l …` and `flock --wait 5 /tmp/l …`, the `sh -c` and
`eval` shapes over the two scripts): the separated value was swallowed and the lock FILE was taken for
the command position, so the payload behind it was never seen. *(The pre-fix module is the carrier's
`7b50b5f98`; the same 300/8 measurement reproduces at `fd6022a20^`, `8c269154f` and `1ccb2d2a7`; the
older `76ccd400c` measures 308.)* The fuzz (**1188 DISTINCT COMMANDS** — see the counting convention
below: the 416-row shape set with its twins, the **329 commands this repository's own packs wrap in
`timeout N`**, and 27 named non-root controls) reports **MISS COUNT 0** and **FALSE-REFUSAL COUNT 0**,
and the repo corpus verdicts are
**IDENTICAL** to the pre-fix module's (**0 changes** of 329) — the fix takes no legitimate command
hostage. The pre-fix module also produced **2 false refusals of its own** (`nice -n5 echo systemd-run`,
`nice -n5 grep systemd-run docs.md`); the fixed module produces **0**.

**THE BASE ASYMMETRY (iteration 003) — the OLDEST pre-fix module is UNIT-SPAWN-ONLY.** The base a
differential is measured against decides what the base half COVERS, so it is stated beside the figures
rather than left to the reader. `449fa5aa1` — the **ORIGINAL** pre-fix module — has **NO root-scan
detector at all** (that tree's `spawn.py` carries `command_mints_unit` and no
`command_is_root_fs_scan`): the tripwire was unit-spawn-only then. A differential against it therefore
measures the **unit-spawn half ONLY**, and its **100** shape-set misses are exactly the unit-spawn half
of the **300** above — the other **200** (the root-scan rows) are invisible to that base. The newer
bases (`7b50b5f98`, `ee418c084`, `fd6022a20^`) DO carry the root-scan detector: against them the
shape-set misses are **300** (the attached-value grammar is not in them yet) and the shape-set TWIN
breaks are **8**, while against `ee418c084` (which already carries that grammar) the shape-set misses
are **8** and the **82-row FAMILY set** still misses **100** (50 attached forms + 50 twins). The
in-repo harness (`scripts/ram_guard_payload_grammar_differential.py`, iteration 003) PRINTS the
asymmetry on its own output — the base's root-scan rows are SKIPPED and the skip is counted — so a
figure is never read against the wrong base. **The counts, stated (iteration 003):** against
`449fa5aa1` the base half skips **258** root-scan rows and **853** verdict slots are NOT COMPARABLE
(one side has no such detector), so **1334** commands are compared and only the unit-spawn half of the
difference is attributable to the base. Against a base that DOES carry the root-scan detector
(`7b50b5f98`, `ee418c084`) the comparable set is the same 1334 commands with **0** not-comparable
slots.

**MEASURED (iteration 004 — the runners and the lock file).** The extended fuzz (**1371 DISTINCT
COMMANDS** — see the counting convention below: the 416-row shape set with its twins, the **82-row
ruling-1 family set** — the `su`/`runuser` runners and the `flock` lock file, each with its twin — the
329 repo pack commands, and 46 named non-root controls)
reports **MISS 0 over BOTH sets** and **FALSE-REFUSAL 0** over both control corpora, with **0 verdict
changes** over the repo corpus. The `su`/`runuser`/`flock` families were **missed in full** by the
pre-fix module (they are the classes the runbook above listed as open residuals) and the mutation
proofs carry one leg per class per detector (interception counter > 0 and > 0 failing pins on every
leg).

**THE CORPORA ARE COMMITTED** (iteration 005). The 46 named controls, the 82-row family set and the
iteration-005 class set live in-repo —
`tests/unit/services/ram_guard_payload_grammar_corpus.py` — and the fuzz test
(`tests/unit/services/test_ram_guard_payload_grammar_fuzz.py`) drives itself from them, so every number
above is re-derivable from the repository and not only from a scratchpad.

**MEASURED (iteration 005 — the candidate chase, the long twins, the bare USER word, the `flock -c`).**
The extended fuzz now carries FIVE corpora (the 416-row shape set, the 82-row family set, the 21
iteration-005 classes, the 329 repo pack commands and the 46 named controls) and reports **MISS 0** over
the shape set, the family set AND the class set, with **FALSE-REFUSAL 0** over both control corpora and
**0 verdict changes** over the 329-command repo corpus. The classes the approver named were **ALLOWED**
at the iteration-004 tip and are **REFUSED** now: the candidate chase through the runners
(`nice --unknown su -c '…'`) and through the lock file (`nice --unknown flock /tmp/l …`,
`nice --unknown flock -c '…'`), the long-flag twins (`sudo --non-interactive su -c '…'`,
`sudo --login …`, `sudo --preserve-env …`, `ionice --ignore …`), the runners' bare USER word
(`runuser root …`, `su root …`) and the lock file's `-c` command string. **The mutation matrix is
EXECUTABLE IN-REPO** — `tests/unit/services/test_ram_guard_payload_grammar_mutations.py` copies the
module to a tmp dir, applies a NAMED textual mutation, imports the COPY (`importlib.import_module` +
`importlib.reload` — never `import daemon.tools.bash as b`, which binds the StructuredTool and yields a
FALSE GREEN), asserts the **interception counter > 0** BEFORE the pin run, and asserts that the
EXPECTED legs fail while the other legs stay GREEN — **per-family discrimination**: a root-scan mutation
does not break the unit-spawn pins and vice versa. One leg per class per detector (13 legs), registered
in the pack `test/packs/ram_guard_fix_cycle_unit_test.sh`.

**THE COUNTING CONVENTION — TWO NUMBERS, TWO MEANINGS, BOTH LABELLED (iteration 003).** The figures
above and in the lane's receipt quote the SAME corpora under two conventions, and a reader who does not
know the convention reads them as a contradiction:

* **DISTINCT COMMANDS** — every distinct command string counted **once**: the runbook's **1188**
  (iteration 003) and **1371** (iteration 004), and **1392** once the iteration-005 class set (21) is
  added.
* **DETECTOR INVOCATIONS** — the same corpora, but the two CONTROL corpora (the repo pack corpus and
  the named controls) are measured against **BOTH** detectors and so are counted **twice**, and the class
  set is added: the receipt's **1767** (832 + 164 + 21 + 658 + 92).

The gap between the two totals is EXACTLY the control corpora counted a second time (329 + 46 = 375).
Both totals are pinned by a test — `TestTheReceiptsNumbersAreReDerivable` in
`tests/unit/services/test_ram_guard_payload_grammar_fuzz.py` — so neither can drift away from the corpora
it describes.

**THE DIFFERENTIAL IS IN-REPO (iteration 003 — the approver's note N5).** The base-vs-tip differential
used to live ONLY in the evidence directory, so the numbers it produced could not be re-derived from the
repository: a number nobody can re-derive is a claim. It is now
**`scripts/ram_guard_payload_grammar_differential.py`** — it reads the CORPORA FROM THE REPOSITORY (the
committed corpus module and the fuzz test), extracts the base module from the git object store
(`git show <base>:daemon/services/ram_guard/spawn.py`, its relative imports rewritten and imported from
a TEMP DIRECTORY — the working tree is never modified), measures both sides and prints the verdict
differences. Run it with the house interpreter:

```
./.venv/bin/python scripts/ram_guard_payload_grammar_differential.py --base 449fa5aa1
```

**THE RECEIPT'S NUMBERS REPRODUCE EXACTLY** against the base `449fa5aa1` (the ORIGINAL pre-fix module —
**unit-spawn-only**, see the base asymmetry above): the shape set misses **100** attached forms and **4**
twins, the class set misses **12** — that is the receipt's "16" (= 12 class + 4 twin) beside the "100" —
and the tip misses **0** of everything. The harness prints the base's uncovered root-scan rows as a
COUNT, not as changes, so no figure is read against a base that could not measure it.

**THE IN-REPO HARNESS IS ALSO A PIN.** `TestTheReceiptsNumbersAreReDerivable` pins the two totals, and
the harness itself exits non-zero if the tip has any miss, any false refusal or any repo-corpus verdict
change.

**THE CONTAINMENT HALF IS CLOSED**: `nice -n5 sh -c 'systemd-run --unit=escape true'` is now REFUSED by
the unit-spawn tripwire (§K.3.d), exactly like its twin — a minted unit can no longer escape the capped
cgroup through an attached value flag.

**WHAT IS STILL A RESIDUAL** (stated, not hidden): the tripwire is a TEXT tripwire — an obfuscated
payload (a variable, a base64 blob, a shell function, a deeper `-c` nesting) still slips past it; the
shell-keyword classes and a substitution past the depth cap are REPORTED by `tripwire_coverage_flags`
rather than chased. **The classes iteration 005 closed are NO LONGER residuals** — the runners' command
string (`su -c …`), the runners' bare USER word (`runuser root …`), the lock FILE (`flock <file> <cmd>`),
the lock file's `-c` command string (`flock -c …`, `flock <file> -c …`) and the long-flag twins
(`sudo --non-interactive …`) are all CHASED, in BOTH detectors. **What remains open, each with its
reason:**

* the **shell keywords** and a substitution **past the depth cap** — REPORTED by
  `tripwire_coverage_flags` rather than chased: the depth cap (`TRIPWIRE_MAX_DEPTH`) is the tripwire's
  documented GLOBAL limit, and the keyword classes would need a shell grammar the guard deliberately
  does not carry.
* the **depth cap is FAIL-OPEN, and that class is UNREPORTED** — a unit-mint nested two `-c` levels
  behind an unknown flag AND a lock-file operand is **ALLOWED** (measured at the tip:
  `nice --unknown flock /tmp/l sh -c "sh -c 'systemd-run --unit=escape true'"`), and — unlike the
  shell-keyword class and the substitution class — this one is **NOT REPORTED**:
  `tripwire_coverage_flags` returns `[]` for it, so the coverage limit is not observable from the
  flags. The cap itself is the documented GLOBAL limit; the missing report is named here. (Without
  the lock-file operand the same nesting IS refused — `nice --unknown sh -c "sh -c '…'"`.)
* the **TRANSPARENT-WRAPPER CANDIDATE (iteration 003 — the escalated pass, B1)** — a candidate behind
  an UNKNOWN flag that is ITSELF one of the 18 transparent wrappers (`TRIPWIRE_TRANSPARENT_TOKENS`) is
  NOT one of the four chased classes, so the scan keeps the OUTER wrapper's `base` and classifies the
  inner wrapper's short flag with the OUTER wrapper's table. When the inner wrapper's short flag
  coincides with the outer wrapper's VALUE flag, the unit-mint token is **swallowed as that flag's
  value**. **Measured at the tip — FIVE pairs, BOTH detectors, every one ALLOWED with
  `tripwire_coverage_flags = []`** (so the class is UNREPORTED, exactly like the depth cap):

  | outer (value flag) | inner (no-value flag) | the shape | unit-spawn | root-scan |
  |---|---|---|---|---|
  | `nice -p` = `--pid` | `xargs -p` = `--interactive` | `nice --unknown xargs -p <script>` | ALLOWED | ALLOWED |
  | `timeout -k` = `--kill-after` | `sudo -k` = `--reset-timestamp` | `timeout --unknown sudo -k <script>` | ALLOWED | ALLOWED |
  | `stdbuf -i` = `--input` | `env -i` = `--ignore-environment` | `stdbuf --unknown env -i <script>` | ALLOWED | ALLOWED |
  | `taskset -p` = `--pid-list` | `xargs -p` = `--interactive` | `taskset --unknown xargs -p <script>` | ALLOWED | ALLOWED |
  | `flock -w` = `--wait` | `setsid -w` = `--wait` | `flock --unknown setsid -w <script>` | ALLOWED | ALLOWED |

  (`<script>` is `systemd-run --unit=escape true` for the unit-spawn column and `du -sh /` for the
  root-scan column.) **The controls are REFUSED**, which is what proves the mechanism rather than a
  general blindness: the INNER wrapper removed (`nice --unknown -p systemd-run …`) and the OUTER
  wrapper removed (`xargs -p systemd-run …`) are both REFUSED by the paired detector. **PRE-EXISTING at
  `449fa5aa1` — NOT a regression**, but a live counterexample to any claim that the candidate chase
  covers "every class". **The product fix is an implementation lane, separately commissioned — it is
  NOT attempted here:** teaching the candidate chase to recurse into `TRIPWIRE_TRANSPARENT_TOKENS`, or
  to stop re-reading an inner wrapper's flags with the outer wrapper's grammar. The five pairs and
  their controls are PINNED in the corpus
  (`ram_guard_payload_grammar_corpus.py`, `TRANSPARENT_WRAPPER_CANDIDATE_PAIRS`) so the residual is
  traceable, not anecdotal.
* a **wrapper nobody knows** — the wrapper set is CLOSED by design (`mysterybin systemd-run` is a DATA
  usage, not an exec): an ACCIDENT-GUARD residual, not a boundary.
* the **VALUE direction** — a flag the guard's own table calls **value-taking**, whose value the binary
  treats as **OPTIONAL**, swallows the payload as the flag's value: the token is consumed and never
  returned as a candidate, so the candidate chase never starts. **LIVE INSTANCE (pre-existing — it is
  in `449fa5aa1:125`, not this lane's):** `xargs --replace systemd-run --unit=escape true` is
  **ALLOWED**. This host's `xargs --help` (GNU findutils 4.9.0) reads `-i, --replace[=R]` — the value is
  **OPTIONAL**, so `systemd-run` is the COMMAND; but the guard's table spells `--replace` as
  value-taking (`WRAPPER_VALUE_FLAGS["xargs"]`), so the guard eats the payload as the flag's value.
  **The same command gets THREE verdicts** (measured at the tip, unit-spawn detector): the
  space-separated long form `xargs --replace systemd-run --unit=escape true` is **ALLOWED**; the
  `=`-attached form `xargs --replace= systemd-run --unit=escape true` is **REFUSED**; and the short
  twin `xargs -i systemd-run --unit=escape true` is **REFUSED** (`-i` is UNKNOWN to the guard, so the
  token is returned as a candidate and the chase finds the payload). **NAMED, not re-classified** —
  the same treatment as the `xargs` eof pair below: moving `--replace` in the guard's own table moves
  the ENUMERATED matrix (the 416 rows this lane pins), and an explicit entry in the guard's own table
  always wins over a twin. **The class is UNREPORTED** (iteration 003, R5 ii): `tripwire_coverage_flags`
  returns `[]` for every shape in it — exactly like the depth cap, the coverage limit is not observable
  from the flags, and that is stated here rather than left to be discovered.
  **THE CONTAINMENT IMPACT (iteration 003, R5 iv).** An ALLOWED unit mint lands **OUTSIDE the capped
  cgroup**: the tripwire is the only barrier against a contained payload minting its own unit when the
  fence is OFF (§K.3.d), so this class is a RAM-BUDGET ESCAPE, not a paper inconsistency. **The
  mitigation is the bus-deny fence `RAM_GUARD_EXEC_DENY_UNIT_SPAWN`** (default **OFF**): it denies the
  child unit access to BOTH bus sockets, so a minted unit cannot reach a manager to mint anything.
  **THE HOST CAVEAT — DO NOT SEND OPERATORS TO A CONTROL THAT CANNOT WORK HERE:** on this host's
  **rootless USER manager the fence is NOT enforceable** — the mount-ns property family
  (`InaccessiblePaths=`) is accepted but NOT enforced there, and the code FAILS CLOSED rather than
  arming a silent control (`UnenforcedDenyFence`,
  `daemon/services/ram_guard/platform/linux_cgroup.py:624-634`). The mitigation is real ONLY where the
  mount-ns family is enforced (the system bus); on the user bus the residual is closed by nothing but
  the tripwire.
* `xargs -e` vs `xargs --eof` — the guard's own tables classify the two forms DIFFERENTLY (`--eof`
  takes a value, `-e` does not) although this host's `xargs --help` reads them as ONE option — and it
  reads the value as **OPTIONAL** (`-e, --eof[=END]`; the separate `-E END` is the one that requires
  its argument). `--eof` is therefore a SECOND instance of the VALUE-direction class above (measured
  at the tip: `xargs --eof systemd-run --unit=escape true` is **ALLOWED**). The pair is **NAMED, not
  re-classified**: moving either flag moves the ENUMERATED matrix (the 416 rows this lane pins), and an
  explicit entry in the guard's own table always wins over a twin.
* `ionice -n` — its meaning is VERSION-DEPENDENT (this host's `ionice --help` reads `-n, --classdata`
  and it takes a class number; the older util-linux reads `-n, --noautotask` and it takes nothing). It
  is therefore **UNKNOWN** — the fail-toward-refusal answer: the token after it is consumed AND
  returned as a CANDIDATE, so the payload behind it is still seen (`ionice -n 3 systemd-run …` is
  REFUSED).
* `env -S` / `env --split-string` — **named like `ionice` (iteration 003).** Both forms are UNKNOWN to
  the guard (`_wrapper_flag_kind("env", "-S")` = `unknown`), so the token after is consumed AND
  returned as a candidate — but the candidate is a STRING (`'systemd-run --unit=escape true'`), and a
  string is not chased. Measured at the tip: `env -S 'systemd-run --unit=escape true'` and
  `env --split-string='systemd-run --unit=escape true'` are **ALLOWED** on both detectors with
  `tripwire_coverage_flags = []`. This is the `wrapper --script '…'` member of the residual list,
  named with its own instance so it is not mistaken for a covered case. The real `env -S` splits its
  argument into arguments — the guard has no rule for it. **UNREPORTED**, like the depth cap.
* **the multi-argument `eval`** (iteration 003) — `_payload_context` takes ONE token as `eval`'s
  script (`tokens[position + 1]`), but `eval` CONCATENATES its arguments and re-parses the result.
  Measured at the tip: `eval foo 'systemd-run --unit=escape true'` is **ALLOWED** on both detectors
  with `flags = []` (the chased script is `foo`), while `eval systemd-run --unit=escape true` is
  REFUSED. **UNREPORTED.**
* **the lock wrapper with FILE + FLAG + COMMAND** (iteration 003) — `flock <file> -n <cmd>`: the
  operand-wrapper tail starts at the token after the file, which is the FLAG, so the flag is taken for
  the command position and the real command behind it is not chased. Measured at the tip:
  `flock /tmp/l -n systemd-run --unit=escape true` and `flock /tmp/l -w 5 systemd-run …` are
  **ALLOWED** on both detectors with `flags = []`. (The flag-BEFORE-file forms ARE refused — the
  residual is specifically file-then-flag.) **UNREPORTED.**
* **the runner's long GROUP/USER form with the bare USER word** (iteration 003) — `su --group root
  systemd-run …`: the long form resolves to its short twin (`-g`, value-taking), the value `root` is
  consumed, and the scan then reads `systemd-run` as the runner's bare USER word rather than as the
  command. Measured at the tip: `su --group root systemd-run --unit=escape true` and
  `runuser --group root systemd-run …` are **ALLOWED** on both detectors with `flags = []`, while
  `runuser --user root systemd-run …` is REFUSED. **UNREPORTED.**

**THE TWO GUARDS IN THIS REPOSITORY DISAGREE on two `xargs` short flags (iteration 003 — STATED, not
fixed).** This module (`ram_guard`) classifies `xargs -L` (`--max-lines`) and `xargs -s`
(`--max-chars`) as **NO-VALUE** flags, so the token after them is NOT consumed and is seen as a
command position. The bash lane's pure matcher (`daemon/tools/_systemctl_guard.py`,
`_XARGS_VALUE_OPTIONS`) classifies the SAME two flags as **VALUE-TAKING**, so it consumes the next
token. **GNU findutils 4.9.0 on this host requires a value for both** (`-L, --max-lines=MAX-LINES`,
`-s, --max-chars=MAX-CHARS`), so the ram_guard side is the one that is wrong about the grammar — but
its error is the **SAFE** direction: it over-refuses (`xargs -L systemd-run …` is REFUSED here), it
does not under-refuse. The disagreement is stated so a reader does not assume the two guards are one
model; aligning them is a follow-up lane (aligning the ram_guard side would MOVE the enumerated
matrix).

**THE PRE-EXISTING BASH ROGUE-CONTAINMENT OVERLAY MASKS THIS MODULE'S TYPED REFUSAL REASON FOR OUR OWN
UNIT NAME (iteration 003 — STATED, not fixed).** In `daemon/tools/bash.py` the rogue-containment
`pkill` overlay guard runs BEFORE this module's tripwire and returns its OWN message
(`ERROR: refused by the rogue-containment pkill overlay guard — …`) as soon as a command matches the
live-ensemble pattern. A command that BOTH names our own unit/install root AND trips this module's
tripwire therefore surfaces the OVERLAY's reason, never this module's typed
`unit-spawn-refused` / `root-fs-scan-refused` — the typed reason is masked, and an operator reading
the tool output cannot tell which control fired. Both refusals are correct; the LOSS is in the
nameability, not the safety. Pre-existing and out of this lane's scope — named here so the next
reader does not read the overlay's message as the tripwire's.

**THE CONTRACT IS TEXTUAL — "a command that NAMES the ROOT (`/`)" (step 3b).** The tripwire reads
the COMMAND TEXT. It resolves **NO** paths and follows **NO** symlinks: a command that names a
symlink pointing at `/` is **NOT** refused (the text names the symlink, not the root), and a command
that names `/` through a variable, a base64 blob, a shell function or a deeper `-c` nesting still
slips past. This is a stated limitation of a TEXT tripwire, not a hidden gap.

**THE AST PIN IS A SECONDARY, NARROWER LAYER (step 3c).** The source-level pin in
`tests/unit/services/test_ram_guard_root_scan.py` re-derives ONE fact from the source — that the
wrapper's candidate positions are carried, not discarded. It is **NOT** a general guard: an
`IfExp` / `if` reintroduction of the discarded shape **evades** it. The BEHAVIOURAL pins (the
refusal pairs above) are the primary proof; the AST pin is the secondary layer that survives a
refactor of the behavioural assertions.

**The refusal is LOUD AND NAMEABLE.** The typed reason is **`root-fs-scan-refused`** (it rides
the same 38-key envelope as every other refusal), the daemon log names the offending **tool**, and
the agent-visible message carries the **SCOPED ALTERNATIVE** — e.g. *"use a TARGETED path instead
(e.g. `du -shx <path>`)"*. A refusal that only says "no" is not actionable.

**What it is NOT:** a boundary. It is a TEXT tripwire — an obfuscated payload (a variable, a
base64 blob, a shell function, a deeper `-c` nesting) can still smuggle the call past it. The
residual is stated, not hidden.

#### K.3.b Why the sampling lane cannot be the primary (the measured burst)

The sampling lane (`linux-tracked`) is the **always-on second line**, not the primary, because it
loses the race:

* the measured allocation burst is **`R = 1187.7 MiB/s`** (median of four bounded runs, harness
  `scripts/ram_guard_measurements.py`);
* the measured detect→SIGKILL latency is **1.51 s**;
* ⇒ an overshoot of **0.52–1.40 GiB** between "the guard decided" and "the process is dead".

**A guard that can be overrun by 1.4 GiB does not prevent a host-global OOM; a cgroup `memory.max`
cannot be overrun at all.** Hence containment is primary, sampling is second.

#### K.3.c The wrapper finding — where the escape really comes from

Both tool lanes spawn with `start_new_session=True` (`daemon/tools/bash.py:1477`,
`daemon/tools/proc_tools.py:1762`), so `PGID == PID`. Neither tool uses `setsid(1)` or
`preexec_fn`, and **the tool timeout is in-process** (`asyncio.wait_for` around `proc.wait()`).
So the tools themselves do not move the fleet out of the tracked group.

**The escape comes from the HOUSE convention:** **517 pack files** wrap their command in
`timeout N` (measured 2026-12-08 across `tests/packs/` + `test/packs/`; the brief said 515 — the
drift is pack churn, the fact stands). **`timeout(1)` calls `setpgid`**, so a
`timeout 1200 pytest -n auto` sweep leaves the tracked pgid and `killpg` reaches only the shell.
That is exactly the 2026-12-07 shape (`members_killable: 0` publishing `KILLED`).

### K.4 Why a delegated subtree was RULED OUT — by measurement

The alternative was `Delegate=memory` + `OOMPolicy=stop` on the **daemon's own unit**, with a child
cgroup per execution. It was measured and rejected:

* the **child** `memory.events`: `max=35 oom=1 oom_kill=1` (and its `.local` the same);
* the **unit's HIERARCHICAL** `memory.events`: **`max=35 oom=1 oom_kill=1`** — **the child's event
  ROLLED UP**, while the unit's own `memory.events.local` stayed **`0/0/0`** (its own cgroup had no
  OOM; its own 192 MiB limit was never approached);
* systemd logged **`A process of this unit has been killed by the OOM killer.`** → `Failed with
  result 'oom-kill'`, and the payload received **SIGTERM 125 ms after the trigger while still alive**
  (`Result=oom-kill`, `code=exited/status=143`);
* a **control leg** (an OOM in the unit's OWN cgroup) produced the **identical** reaction, proving
  the harness could observe it at all.

⇒ **In that shape, ANY guarded execution's takedown takes the WHOLE daemon unit down.** A guard whose
failure mode is "the daemon dies" is **worse than the OOM it prevents** — it reproduces the exact
2026-12-07 blast radius. Two further nails: the delegate shape requires the daemon to move
**itself** out of its own unit cgroup before a child's `memory.max` is enforceable (`EBUSY`, the
no-internal-process rule), and `cgroup.subgroup_control` **does not exist on kernel 6.8** (the
`+memory` enable needs the unit cgroup drained first).

**The shipped shape is provably safe instead:** the transient unit's cgroup is a **SIBLING** of the
daemon unit's, so the daemon unit never takes the hit. Reference probe: a `CONSTRAINT_MEMCG` event
inside `/system.slice/probe-ramguard8-3597477.service` with `Finished with result: oom-kill`,
`Memory peak: 128.0M`, and **no residue** afterwards.

> **LIVE SHAPE (measured 2026-12-21T20:28Z) — the "sibling" claim is STRONGER, not weaker.** The
> probe above was a **system-bus** probe (2026-12-08). The live exec units are on the **USER** bus
> (`app.slice` under `user@1000.service`), while the daemon's own unit is on the **SYSTEM** bus
> (`/system.slice/ensemble-main.service`) — so the two are not merely siblings, they are on
> **different managers**, and an exec-unit takedown cannot roll up into the daemon's cgroup at all.
> Live: 32 `oom-kill` results on the user bus since 2026-12-21T00:00Z, the daemon unit still
> `ActiveState=active` (`systemctl show ensemble-main.service`, measured 2026-12-21T20:28:22Z).
> The pre-D2 "both under `/system.slice/`" wording is superseded — see §K.3.

### K.5 The privilege surface — named

**One right. No ambient capability. No root. No helper service. No unit-file change. No `Delegate=`.**

| What | Value |
|---|---|
| D-Bus method | `org.freedesktop.systemd1.Manager.StartTransientUnit` |
| polkit action | `org.freedesktop.systemd1.manage-units` |
| Granted to uid 1000 by | the **shipped** rule `/usr/share/polkit-1/rules.d/49-ubuntu-admin.rules` → `polkit.addAdminRule(... ["unix-group:sudo","unix-group:admin"])` |
| uid 1000's membership | in **`sudo`** (`sudo:x:27:nea`) ⇒ the `unix-group:sudo` arm applies |
| Write it as | **`unix-group:sudo`** — and **NEVER "sudo/adm"**: the `admin` group has **NO members** on this host, and `adm` (which `nea` *is* in) is **NOT named by the shipped rule** |
| The caveat | `/etc/polkit-1/rules.d` is `root:polkitd 0750` → **unreadable by uid 1000** (observed `Permission denied`). **A further LOCAL grant cannot be excluded, and cannot be enumerated.** The rule set that actually decided a probe is therefore only *partly* visible. |
| The smallest gap-filler | a **polkit/account grant**, narrower than `Delegate=memory` — which is a **unit change** *and* was ruled out by measurement (§K.4) |

`pkcheck --action-id org.freedesktop.systemd1.manage-units --process $$ ; echo "exit=$?"` → expect
`exit=0`, **no prompt**. The verify commands, the exact grant-if-missing rule, and the revert are in
the handover doc §3–§5 — **this appendix does not duplicate them** (§K.12).

### K.6 The modes — `require` (default), `auto`, `tracked`

| Mode | When the cgroup enforcer can be armed | When it CANNOT | Envelope `containment` |
|---|---|---|---|
| **`require`** (default) | the transient service; the kernel enforces | **REFUSE.** Nothing runs unguarded. `reason="containment-unavailable"`, `containment="unavailable"`, `capability=<classification> (platform=<platform>)`, **the command is never started** | `service` / `unavailable` |
| **`auto`** | the transient service | a **STATED** fallback to the sampling lane, with an **ERROR** event and a `ram_containment_fallbacks` bump | `service` / `tracked` |
| **`tracked`** | the sampling lane **always** (weaker; operator opt-in) | — | `tracked` |

* **An unknown mode value ABORTS BOOT** — never a silent downgrade (`daemon/config.py:1381-1398`).
* `require` is the default **because fail-closed is the safe default**: an unguarded execution on a
  host that has already shown the failure mode is the thing this lane removes.
* A platform with **no enforcer** is REFUSED **naming the platform and the missing enforcer**, e.g.
  `containment-unavailable: no memory enforcer for Darwin (macos-rlimit not implemented)`.

### K.7 The three roles, and the other platforms

| Role | What it is | Where it lives |
|---|---|---|
| **ACCOUNTING** (portable) | the ceiling, the fleet/lane reservation ledger, the admission, the takedown DECISION, the envelope, the reason vocabulary | `daemon/services/ram_guard/{ceiling,budget,verdict,reasons,errors,spawn}.py` |
| **ENFORCEMENT** (platform) | the takedown itself | `daemon/services/ram_guard/platform/` |
| **OBSERVATION / SUPERVISION** (deployment) | the durable read-side an EXTERNAL watchdog reads **while the daemon is down** | `daemon/services/ram_guard/{snapshot,publisher}.py` + a watchdog OUTSIDE the daemon |

| Platform | Enforcer | Status | Mechanism |
|---|---|---|---|
| Linux | `linux-cgroup` | **IMPLEMENTED** (primary) | the transient service + `MemoryMax` |
| Linux | `linux-tracked` | **IMPLEMENTED** (fallback + always-on second line) | hardened pgid ∪ sid ∪ env-stamp ∪ ppid-closure tracking |
| macOS | `macos-rlimit` | **NAMED, NOT IMPLEMENTED** | `setrlimit(RLIMIT_AS)` — enforced by the **parent**, **no privilege** |
| Windows | `windows-jobobject` | **NAMED, NOT IMPLEMENTED** | a Job Object (`JOB_OBJECT_LIMIT_JOB_MEMORY`) owned by the **creating process**, **no elevation** |

**PRINCIPLE: "enforce WITHOUT privilege" travels; "cgroup" is only its Linux implementation.** That
is why the accounting is portable and the takedown is behind one `MemoryEnforcer` / `MemoryInfo` seam —
an implementation is slotted under the seam, never a parallel interface.

### K.8 The durable channel — the CONTRACT (and the two-`state.json` trap)

> **The shared seam module HAS LANDED** — `daemon/services/observer_channel/` (the turn-budget
> lane's).  The file names are now DEFINED by the seam: **`state.json`** (this lane's snapshot —
> SINGLE-WRITER, last-write-wins) and **`events.jsonl`** (the event ledger — append-only, fsynced,
> and its ROTATION is the seam's; this lane never truncates and never rotates it).  One directory,
> two members.
>
> **The seam arrives by INJECTION** at the composition root (`daemon/api.py`): the import freeze
> (arch §7) forbids the `ram_guard` package from importing `daemon/`, so the package never names the
> seam.  The publisher writes THROUGH the seam's writer when one is injected, and falls back to its own
> atomic temp→fsync→replace discipline when it is not (the degraded mode).
>
> **The record is MAPPED onto the seam's schema** (ten keys, an ALLOW-LIST): the lane's
> `limit_bytes` → `ceiling`, `reserved_bytes` → `budget`, and the surface/unit/tracking-id/reason
> travel in the `marker` (a bounded string).  The seam's shape check then makes "no environment, no
> command line, no payload" **structural** — an off-list key is REFUSED.

**One directory on the INSTALL TREE.** Two files, deliberately decoupled:

| File | Contract |
|---|---|
| **`state.json`** | the **SNAPSHOT**. Atomic: temp file in the same directory → `fsync` → `os.replace` → `fsync` the directory. A reader sees the complete previous snapshot **or** the complete new one — a half-written snapshot read by a watchdog is **worse than a missing one**. |
| **`events.jsonl`** | **append-only**, `fsync`ed, **BOUNDED to one rotation generation** (rotation is **seam-owned**; this lane NEVER truncates or rotates it). A `kind` field distinguishes record kinds — a containment takedown, a trip, a loop termination. |

* **Metadata only** — no payloads, no command text, no secrets.
* **A reader of one needs NOTHING from the other.** The snapshot never depends on the log; the log
  never depends on the snapshot. Reader-contract separation is the point.
* It must survive **BOTH the daemon's death AND release eviction**, because the observer reads it
  **precisely when the daemon is down** — when the daemon's own memory and in-memory ledger are
  unreadable.
* **The observer ANNOUNCES and never restarts.** It is decision support for an operator, not a
  control surface. The daemon is the only writer of live state.

#### K.8.1 The containment-kill record and THE ORDER (item 4d — implemented)

The kill path writes the durable record **BEFORE** it issues the kill, and **OUTSIDE the lock** —
the same discipline as the `WATCHING→KILLED` emitter call. A dropped trip is an **invisible lane
death**: the in-process bus stays a fast path, but it is never the only surface.

```
_run_ladder(record):
    0. _append_durable(record)      ← WRITTEN AND FSYNCED, outside the lock   (item 4d)
    1. ram_kill_ladder(...)         ← the kill is issued ONLY THEN
    2. mark_killed / the counters   (under the lock)
    3. _emit(record)                ← the in-process bus, outside the lock
```

The record is **metadata only** — never an environment, never a command line, never a payload:

The durable surface is the **shared channel's ten-key schema** (the allow-list), so the lane's
record is **MAPPED** onto it — the surface/unit/tracking-id/reason travel in the `marker`, and the
ceiling/budget travel as integers:

```json
{"ts": "<iso>", "kind": "containment_kill", "event_id": "<32 hex>",
 "instance_id": "...", "lane": "bash", "steps_used": 0, "budget": 0, "ceiling": 0,
 "marker": "surface:bash.exec|unit:ensemble-exec-....service|tracking:<id>|reason:<why>",
 "evidence": "<path-or-ref>"}
```

**THE KIND SLUG IS UNDERSCORED, EVERYWHERE** (fix cluster G, M3): the channel's kind grammar is
`^[a-z][a-z0-9_]{0,63}$` — it has **no hyphen** — so `containment-kill` would be **REFUSED** by
the channel. The vocabulary is `containment_kill` and `containment_kill_unsucceeded`, in the code,
in the pins, in this appendix and in the ledger.

`kind` is a **stable string** — it is what distinguishes a containment kill from a trip or a loop
termination on the channel. `evidence` is a path-or-ref the observer can follow; when the guard
knows of no durable location the appender stamps the file the record lands in.

**The record cannot claim a kill that never happened (fix cycle C1 × 4d).** The pre-kill
record cannot be un-written — writing it before the signal IS the ordering — so when the kill
then could **not** be issued (a refusal, a failed kill, an already-dead group) the guard appends a
**correction** record `kind="containment_kill_unsucceeded"` carrying the outcome (`outcome:<status>:<reason>`,
folded into the `marker`). A reader sees the
decision and the outcome as a pair; the channel never reads as a successful kill that did not
happen. (This mattered: until fix cycle C1 the enforcer's kill was a **no-op in production** — the
handle carried no enforcer — so the durable record would have asserted a kill that never
occurred.)

**THE FAILURE PATH — the ORDER is the guarantee, not the write's success.** If the append fails
(the appender returns `False`, raises, or no appender is wired) the guard logs an **ERROR**,
increments **`ram_containment_event_failures`** (the 20th counter key — appended, the 19
pre-existing keys and their order unchanged) **and STILL KILLS**. A receipt must never withhold the
protective action.

**The append arrives by INJECTION.** `ram_guard` imports nothing from `daemon/` (arch §7), so the
package holds only the `DurableAppend` type alias (`ram_guard/events.py`, beside
`RamBreachEmitter`); the implementation lives outside the package
(`daemon/services/ram_guard_events.py::make_durable_appender`) and is wired at the composition root
(the FastAPI lifespan). The file sits **beside the budget snapshot** — one durable directory on the
install tree.

> **THE SEAM HAS LANDED** (item 4e / fix cluster G). The shared durable-channel module is
> `daemon/services/observer_channel/`, and `make_durable_appender` now writes **through it**: the
> injected channel's `append_record` when one is wired, and — when none is — **the seam's OWN
> primitives** (its metadata-only shape check, its LOAD-BEARING `flock` on the channel directory,
> its rotation rule and its append primitive). **There is no second writer with a weaker
> discipline** (fix cluster G, M1): the old fallback took NO lock, applied NO shape check and
> serialised with `json.dumps(..., default=str)` — a fallback stringifier can only ever leak an
> object's repr — and its docstring claimed "the SAME discipline". It did not have it.
> **Rotation is seam-owned**: the lane NEVER truncates and NEVER rotates the log.

#### ⚠️ TRAP 1 — TWO `state.json` FILES IN THE INSTALL TREE

| Path | What it is | Readers |
|---|---|---|
| `<install_root>/.agents/shared/state/state.json` | **the RAM-guard channel's snapshot** (after the move) | the observer / watchdog |
| `<install_root>/releases/state.json` | **the LOAD-BEARING upgrade/promote journal state** | `daemon/services/promote_txn_hold.py:37,141,172` · `daemon/services/attestation_gate.py:187` · `daemon/services/metrics_query/wiring/sources.py:113` · `daemon/mcp/init_guard.py:79,529` |

⇒ **The seam's path must disambiguate BY PATH, never by filename. The two must NEVER alias.** A
filename-keyed lookup in the install tree is a live-corruption hazard: the promote journal is what
makes a promote resumable, and a RAM-guard snapshot overwriting it would be an outage dressed as an
instrument.

⇒ **This IS asserted** (item 4e): `tests/unit/services/test_ram_guard_channel_4e.py` resolves both
paths and asserts they are distinct, and that publishing the snapshot leaves the promote journal
untouched.

### K.9 The publisher — path rules, the volatile refusal, and the counter

* **Default path:** `<install_root>/.agents/shared/state/state.json`, where
  `<install_root>` is the directory that **CONTAINS `releases/`** — resolved by **definition**: walk
  up from the running module's file (then the working directory) and stop at the first ancestor
  containing a `releases/` child. Fallbacks: the configured data dir, then *no durable location at
  all* ⇒ the publisher stays unpublished and says so.
  `daemon/services/ram_guard/publisher.py:21-26` (the DEFAULT path-rule bullet:
  `<install_root>/.agents/shared/state/state.json`, resolved by walking up to the ancestor that
  CONTAINS `releases/`; fallback = the configured data dir) and
  `daemon/services/ram_guard/publisher.py:166-180` (`_find_install_root`).
  **On this host the resolved install root is `/home/nea/agents-ensemble`** — the directory that
  CONTAINS `releases/` (`current -> releases/v0.32.114`). It is **NOT**
  `/home/nea/ensemble-src`, which is a source checkout with no `releases/` child. The live file is
  `/home/nea/agents-ensemble/.agents/shared/state/state.json` (read-only, measured
  2026-12-21T20:28:14Z).
* **The durable rule:** NEVER the current release directory, NEVER under `/tmp`. Two precedents: the
  tool-usage digest was written into `releases/<v>/…` and **silently deleted by retention**
  (`wi-1ca84e44`) — *a snapshot that dies with the next release is not a snapshot*; and house rule
  **D10** — *an instrument in `/tmp` is an instrument that dies with the evidence*.
* **A volatile path is REFUSED** (under `releases/`, under `/tmp`/`gettempdir()`, or under any
  tmpfs mount): the publisher logs an **ERROR naming the resolved path**, increments
  **`snapshot_publish_failures`**, reports `snapshot_volatile_reason`, and reports itself
  unpublished (`snapshot_published: false`). **The enforcement path — admission, ceiling,
  containment, takedown — is UNAFFECTED.** The observer's read-side degrades and says so.
* **The write is atomic** (§K.8) and **the file is NEVER deleted** on exit.
* **Refresh:** on every ledger mutation and on a bounded interval
  (`RAM_GUARD_BUDGET_PUBLISH_INTERVAL_MS`, default 5000).

### K.10 Measured overhead

| Dimension | Finding |
|---|---|
| **per-call** | **≈43 ms** per transient-unit creation (measured: 5 × `systemd-run --scope --quiet true` = 215 ms total vs 2 ms for 5 × plain `true`). The transient-SERVICE path adds the `--wait` client handshake — same order. |
| **relative** | **~0.005 %** of a 600–1200 s command budget — but it is **~43 ms more per call** than today's zero-cost `start_new_session=True`. |
| **probe runtimes** | a 400 MiB allocation against a 64 MiB cap: `Result=oom-kill`, `Memory peak: 64.0M`, **197 ms**, host survived, no residue. *(the `64 MiB` is the deliberate **PROBE cap**, not the derived floor — the live derived floor is **256 MiB**, `daemon/services/ram_guard/ceiling.py:64`; measured 2026-12-21T20:28Z.)* |

### K.11 Verifying a deployment

The boot line is the at-a-glance posture (`daemon/api.py:6350-6366`; the **old** citation
`:5724-5740` was pre-D2 and is superseded):

```
[RamGuard] started (containment=service reason=capability=available per_exec_ceiling=... bytes source=...
                   fleet=... bytes poll_ms=... grace_ms=... confirm_ms=... fail_closed=false snapshot_published=true)
```

**THE LIVE BOOT LINE** on this host (`journalctl -u ensemble-main.service`, measured
**2026-12-21T10:09:52Z**):

```
[RamGuard] started (containment=service reason=capability=available per_exec_ceiling=4294967296 bytes source=mem-available fleet=6117976473 bytes poll_ms=1000 grace_ms=250 confirm_ms=250 fail_closed=false snapshot_published=true)
ram-guard: admission gate on (mode=measured-anchored margin=268435456 cap=2147483648 unmeasured=2147483648)
```

Read the two lines together: `per_exec_ceiling=4294967296` = **4 GiB** (the hard cap bound —
`RAM_GUARD_CEILING_HARD_CAP_BYTES`, `daemon/services/ram_guard/ceiling.py:68`);
`poll_ms=1000` (the live default, `daemon/config.py:1900-1907`); and on the second line **`cap=`
is the LEDGER reserve cap `RC` (2 GiB), NOT the 4 GiB ceiling hard cap**
(`daemon/api.py:6370-6377`).

| Field | Read it as |
|---|---|
| `containment=service` | the kernel-enforcing lane is **armed** |
| `containment=unavailable` + `fail_closed=true` | **the guard is REFUSING everything** because no enforcer could be armed — the host lacks the capability (§K.5) |
| `source=mem-available` | normal; `floor-fallback` means the platform could not answer and the ceiling was REDUCED to 256 MiB; `explicit` means the operator knob path (NOT clamped to 4 GiB) |
| `snapshot_published=false` | the watchdog has **NO read-side** while the guard still enforces — fix the path / writability (§K.9) |
| `fleet=<bytes>` | the fleet budget at boot |

### K.12 What this lane did NOT change — and where the handover lives

* **`ensemble-main.service` is NOT modified** — no `MemoryHigh` / `MemoryMax` / `OOMPolicy` /
  `Delegate=` change. The unit's memory policy is a separate, Emperor-level decision. The shipped
  code reads the daemon unit's own cgroup only to **MEASURE** its anonymous footprint
  (`platform/footprint.py`); it never writes unit properties.
* **The deployment handover is the file to read before deploying** — it owns the ONE privilege, the
  verify commands, the grant-if-missing rule, the revert, and the measured probe receipts:
  `.agents/shared/planning/ram-guard-tool-level/handover-deployment.md`
  (committed `a3efd6883`). This appendix states the CONTRACT; the handover states the PROCEDURE.
  *(Its §7.1 carries a warning that `budget.py:79-87` still describes the superseded
  "MemAvailable + Σ live consumption" base — that paragraph was CORRECTED in `a3efd6883`; the
  handover was committed verbatim and the warning is now historical.)*
* **No version / release is cut by this lane.** The channel move (4e) has LANDED **in the code**,
  but it ships in the **first batched release cut from `latest` after the v0.32.40 promotion** that
  carries BOTH the turn-budget seam module AND this lane's publisher move — NOT v0.32.40 (staged
  from `310ec5ec6`, which predates both). Until that release is promoted, a nest built from this
  tree has **no durable lane-death surface beyond this lane's own append** — the trip signal rides
  the **in-process bus** only, and the containment-kill record rides **this lane's own
  `events.jsonl` appender** (§K.8.1) — it is fsynced BEFORE the kill, but it is **not** yet the
  promoted shared channel.
