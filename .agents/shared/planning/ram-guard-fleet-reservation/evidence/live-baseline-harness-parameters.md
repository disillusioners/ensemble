# Harness Parameters — the golden target for the deterministic before/after

**Lane:** RAM-guard fleet-reservation fix (`fix/ram-guard-fleet-reservation`)
**Role:** the machine-measured production constants and formulas the controlled harness must
replay. **Do not re-key these by hand from a chat message** — consume this file.
**Companions:** `live-baseline-saturated.md` (the "before" reference), `live-baseline-quiesced.md`.

| | |
|---|---|
| Live version | **0.32.62** (v0.32.62 tag) |
| Host | `ensemble-vm` · daemon pid 461969 · `boot_epoch` 1797072819 |
| Measured | 2026-12-12T15:02:23Z → 15:33Z UTC |
| Method | READ-ONLY for every source read. One throwaway `systemd-run` scratch unit per reclaim trial (§E) — NOT through the guard's arm path, NOT `ensemble-exec-` prefixed, no guard state touched |
| Secrets | none in this file. No credential names, values or digests |

---

## §B.1 The constants — production values, with source lines

### ⚠ THE FACT THAT MAKES THESE THE RIGHT NUMBERS

> **The live `.env` sets ZERO `RAM_GUARD_*` variables.** The live `/home/nea/agents-ensemble/.env`
> has **62** environment names total; `grep -E 'RAM|GUARD|LIMIT|MEMORY'` matches only
> `LIMITS_CHECKPOINT_POOL_MAX_SIZE` and `LIMITS_CHECKPOINT_POOL_TIMEOUT_S`.
> **⇒ Production runs EVERY RAM-guard knob at its CODE DEFAULT.**
> The harness must therefore use these defaults, not an operator-tuned variant.

| symbol | value | source line |
|---|---|---|
| **F** — floor / admission floor | **268435456** (256 MiB) | `RAM_GUARD_CEILING_FLOOR_BYTES` — `daemon/services/ram_guard/ceiling.py:64`; `ceiling_floor_bytes` default — `daemon/config.py:1747`; ledger `_ceiling_floor_bytes` — `daemon/services/ram_guard/budget.py:322` |
| **M** — reserve margin | **268435456** (256 MiB) | `DEFAULT_RESERVE_MARGIN_BYTES` — `daemon/services/ram_guard/budget.py:115` |
| **RC** — per-execution ledger cap | **2147483648** (2 GiB) | `DEFAULT_RESERVE_CAP_BYTES` — `daemon/services/ram_guard/budget.py:119` |
| **U** — unmeasured / provisional budget | **2147483648** (2 GiB) | `DEFAULT_UNMEASURED_BUDGET_BYTES` — `daemon/services/ram_guard/budget.py:124` |
| **R** — fleet safety reserve | **536870912** (512 MiB) | `DEFAULT_FLEET_RESERVE_BYTES` — `daemon/services/ram_guard/budget.py:107`; `fleet_reserve_bytes` default — `daemon/config.py:1784` |
| fleet fraction | **0.60** | `daemon/services/ram_guard/guard.py:320`; `daemon/config.py:1774` |
| lane fraction | **0.75** | `daemon/services/ram_guard/budget.py:321`; `daemon/config.py:1799` |
| fleet hard cap | **6442450944** (6 GiB) | `daemon/services/ram_guard/guard.py:322`; `daemon/config.py:1793` |
| per-exec ceiling fraction | **0.50** | `RAM_GUARD_CEILING_FRACTION` — `daemon/services/ram_guard/ceiling.py:60` |
| per-exec ceiling hard cap | **4294967296** (4 GiB) | `RAM_GUARD_CEILING_HARD_CAP_BYTES` — `daemon/services/ram_guard/ceiling.py:68` |
| in-flight TTL | **5.0 s** | `INFLIGHT_TTL_S` — `daemon/services/ram_guard/budget.py:131` |
| sweep period | **25 ticks** | `RAM_GUARD_SWEEP_EVERY_TICKS` — `daemon/services/ram_guard/guard.py:146` |
| `exec_deny_unit_spawn` | **False** (OFF in production) | `daemon/config.py:1878` |

---

## §B.2 How `fleet_limit` is derived — it IS a function of MemAvailable

### The function — `daemon/services/ram_guard/budget.py:423-461`

```python
def fleet_budget_bytes(self, *, mem_available_bytes, daemon_anon_bytes=None, reserve_bytes=None) -> int:
    """``max(0, min(fraction × A, A − D − R, hard cap))``."""
    available = max(0, int(mem_available_bytes))
    known_footprint = daemon_anon_bytes is not None
    footprint = 0 if not known_footprint else max(0, int(daemon_anon_bytes))
    reserve = self._fleet_reserve_bytes if reserve_bytes is None else max(0, int(reserve_bytes))
    fraction_term = int(self._fleet_fraction * available)          # 0.60 × A
    headroom_term = (0 if not known_footprint
                     else available - footprint - reserve)           # A − D − R
    return max(0, min(fraction_term, headroom_term, self._fleet_hard_cap_bytes))
```

### The three inputs

| symbol | meaning | source |
|---|---|---|
| **A** | `mem_available_bytes` — the platform seam's available-memory figure (`MemAvailable`) | `guard.py:513-520` → `ram_guard/platform/memory_info.py` `available_bytes()` |
| **D** | `daemon_anon_bytes` — the daemon's OWN anonymous footprint, EXCLUDING the live in-cgroup fleet. Read from the daemon cgroup `memory.stat` **`anon`** line (never `memory.current`), with per-pid `RssAnon` exclusion for guarded pids inside the daemon's cgroup | `guard.py:604-662`; `ram_guard/platform/footprint.py:183-241` (`own_anon_bytes`), `:165-181` (`anon_bytes`), `:53-90` (`_read_cgroup_anon`) |
| **R** | fleet safety reserve = **536870912** | `budget.py:107` |

**D UNKNOWN ⇒ headroom term 0 ⇒ `fleet_limit` 0 ⇒ every admission refused `budget-exhausted`** (fail-closed, fix cluster C2 — `budget.py:432-438`).

`lane_limit = int(0.75 × fleet_limit)` — `budget.py:464-466`.

### ⚠ THE EXCLUSION SET IS A NO-OP IN PRODUCTION

`guard.py:585-602` (`_in_cgroup_guarded_pids`) admits ONLY records whose `containment == "tracked"`.
Production runs **7229/7229 spawn events with `containment: "service"`** (measured 2026-12-12) —
and a sibling-unit payload contributes nothing to the daemon cgroup's `anon` anyway. **⇒ D is
the daemon cgroup's `anon` line VERBATIM on this host** (measured exclusion set: empty,
excluded RssAnon = 0).

### WHICH TERM BINDS — MEASURED, not inferred

**D is NOT logged anywhere.** Verified rigorously: **zero** `ram_guard`-logger lines in any
`ensemble.log*` contain the string `footprint`, and no `anon=` / `daemon_anon=` value token
appears on any guard line. (Two plain-string hits for `footprint` and one for `D=0` were
traced to unrelated scheduler prose — `ENSEMBLE_DEFER_AUTOPROMOTE_ENABLED=0` contains the
substring `D=0`.)
D was therefore measured live by replicating the seam exactly.

**D measured, 2026-12-12 ~15:33Z (point) and ~15:34–15:36Z (125 s series), replicating `own_anon_bytes`:**

```
cgroup anon (/sys/fs/cgroup/system.slice/ensemble-main.service/memory.stat)  1098403840
guarded in-cgroup pids (ownership stamp present)                             []
excluded RssAnon                                                               0
D = own_anon_bytes                                                        1098403840   (1.023 GiB)
```

**D time series, 25 samples × 5 s (125 s):**

| | |
|---|---|
| min | 1090048000 (1.0152 GiB) |
| max | 1146507264 (1.0678 GiB) |
| first → last | **−19521536 B (−0.018 GiB)** — net FLAT/slightly DOWN over the window |
| linear slope | +292407 B/sample (≈ +3.5 MB/min) — **reverses within the window**; the values step (1145274368 → 1146507264 → 1145274368 → 1090048000 → 1101811712 → 1113661440 → 1125748736 → 1125752832) rather than trend |
| historical anchor | daemon RSS 981072 kB (1004857728 B) at ~15:03Z — same order; D ≈ 1.0 GiB then |

**⇒ D was ~1.02–1.07 GiB throughout, NOT rising materially. D is NOT the driver.**

**The binding term, decided numerically.** For the headroom term to have bound at each
saturation instant, D would have had to be:

| instant | A | fleet_limit | **D required for headroom to bind** | D measured |
|---|---|---|---|---|
| A · 15:05:00.081Z | 9698750464 | 5819250278 | **3342629274 (3.113 GiB)** | ~1.02 GiB |
| B · 15:05:00.214Z | 9698021375 | 5818812825 | **3342337638 (3.113 GiB)** | ~1.02 GiB |
| C · 15:07:26.618Z | 9566130175 | 5739678105 | **3289581158 (3.064 GiB)** | ~1.02 GiB |

Measured D is **~3× below** what the headroom term would have needed. **The headroom term did
NOT bind at any saturation instant.**

**At the instant D was measured (~15:28Z):**

```
A  = 9890914304
fraction_term 0.60*A  = 5934548582   ← BINDS
headroom_term A-D-R   = 8255639552
hard_cap               = 6442450944
fleet_limit           = min(5934548582, 8255639552, 6442450944) = 5934548582
```

**⇒ The FRACTION term binds. The headroom term does not. The 6 GiB hard cap does not.**

---

## §B.3 The per-execution paper function — `daemon/services/ram_guard/budget.py:244-270`

```python
def _paper_of(*, ceiling_bytes, last_total_bytes, samples, floor_bytes, margin_bytes, reserve_cap_bytes) -> int:
    """Fresh/unsampled ⇒ ``min(F, ceiling)``; sampled ⇒ ``clamp(measured + M, F, min(ceiling, RC))``."""
    ceiling = max(0, int(ceiling_bytes))
    if int(samples) <= 0:
        return min(int(floor_bytes), ceiling)
    measured = max(0, int(last_total_bytes))
    low = int(floor_bytes)
    high = min(ceiling, int(reserve_cap_bytes))
    if high < low:
        low = high
    return min(high, max(low, measured + int(margin_bytes)))
```

---

## §B.4 The EXACT admission formula — `daemon/services/ram_guard/budget.py:508-745` (`admit()`)

```
r_fleet     = Σ paper over (registry view ∪ in-flight entries)
r_lane      = Σ paper over the same set, restricted to the lane
provisional = Σ paper where samples <= 0          → fleet_unmeasured_bytes
measured    = Σ item_measured where samples > 0   → fleet_measured_bytes
floor       = F = 268435456
lane_remaining  = lane_limit  − r_lane
fleet_remaining = fleet_limit − r_fleet
ceiling_i  = min(requested, lane_remaining, fleet_remaining)     # _derived_ceiling, budget.py:493-506

if ceiling_i < floor or ceiling_i <= 0:                            # refusal 1
    genuinely_short = measured + floor > fleet_limit
    → genuinely_short ? REASON_BUDGET_EXHAUSTED ("measured")
                      : REASON_BUDGET_RESERVATION_SATURATED ("projection")

unmeasured_cap = min(U, max(0, fleet_limit − floor))
if provisional + floor > unmeasured_cap:                            # refusal 2
    → REASON_BUDGET_RESERVATION_SATURATED ("projection")

# GRANT: mint the in-flight entry; the grant's own paper = min(F, ceiling_i);
#         published fleet_reserved = r_fleet + paper; fleet_unmeasured = provisional + paper
```

`_derived_ceiling` — `budget.py:493-506`:

```python
def _derived_ceiling(self, *, requested, lane_remaining, fleet_remaining) -> int:
    """``min(requested, lane_remaining, fleet_remaining)`` — the D3 shape."""
    return min(int(requested), int(lane_remaining), int(fleet_remaining))
```

---

## §B.5 Instant A reproduced exactly — the harness's golden target

**Harness input: `A = 9698750464`** (Instant A). Also `A = 9698021375` (Instant B),
`A = 9566130175` (Instant C).

| step | value |
|---|---|
| A (MemAvailable) | **9698750464** |
| D | ~1.05e9 — **not binding** (headroom term would need D = 3342629274) |
| R | 536870912 |
| `fleet_limit` | min(int(0.60×9698750464) = **5819250278**, A−D−R ≈ 8.16e9, 6442450944) = **5819250278** |
| `lane_limit` | int(0.75 × 5819250278) = **4364437708** |
| ledger at that instant | **21 records** — 21 at the floor, measured total **23433216** |
| `r_fleet` | 21 × 268435456 + 23433216 = **5660577792** |
| `r_lane` (refusing lane `dd285861-0933-4684-bddc-4f97711c358f`) | **1610612736** → `lane_remaining` **2753824972** |
| `fleet_remaining` | 5819250278 − 5660577792 = **158672486** |
| `requested` | **4294967296** |
| `ceiling_i` | min(4294967296, 2753824972, 158672486) = **158672486** |
| refusal test | 158672486 < 268435456 ⇒ **REFUSE** |
| `genuinely_short` | (23433216 + 268435456) = 291868672 > 5819250278 ⇒ **FALSE** |
| **verdict** | reason **budget-reservation-saturated**, budget_kind **projection** ✓ |

Cross-checks: `int(0.75 × 5818812825) = 4364109618` ✓ (Instant B);
`int(0.75 × 5739678105) = 4304758578` ✓ (Instant C).

---

## §C CONTAINMENT-SHAPE MEASUREMENT (§C)

### C.1 VERDICT: **PASS** for the normal path — the payload IS in the unit's cgroup

### C.2 The `--unit` argv construction — source lines

`daemon/services/ram_guard/platform/linux_cgroup.py:387-460` (`build_service_argv`), quoted:

```python
head: List[str] = [systemd_run_path]
head.append("--unit=" + unit)                 # ensemble-exec-<tracking_id>.service
head.append("--wait")
head.append("--pipe")
head.append("--quiet")
head.append(f"--uid={os.geteuid() if uid is None else uid}")
head.append(f"--gid={os.getegid() if gid is None else gid}")
head.append("--property=MemoryMax=" + str(int(memory_max_bytes)))
head.append("--property=MemorySwapMax=" + str(int(swap_max_bytes)))
head.append("--property=OOMPolicy=stop")
head.append("--property=KillMode=control-group")
if deny_unit_spawn:
    head.append("--property=InaccessiblePaths=-/run/dbus")
    head.append("--property=InaccessiblePaths=-/run/user/%d/bus" % int(resolved_uid))
if working_directory:
    head.append("--working-directory=" + str(working_directory))
for key in sorted(forwarded):
    head.append(f"--setenv={key}={forwarded[key]}")
head.append("--")
head.extend(str(item) for item in argv)
```

**`--scope` appears NOWHERE in the source.** The form is a transient **SERVICE** (`--unit=`).

`linux_cgroup.py:25-38` — the source's own rationale:

> *"A transient SERVICE has NEITHER the daemon's pgid lineage NOR its cgroup: the payload is a
> child of systemd, in its own cgroup, a **sibling** of the daemon unit's cgroup — so an OOM
> kill inside it cannot set the daemon unit's `OOMPolicy`, and the daemon unit's own
> `MemoryMax` is not touched."*

### C.3 MEASURED live — the pid → cgroup table

```
pid      role                                                  cgroup
755670   systemd-run --wait CLIENT (child of the daemon)       0::/system.slice/ensemble-main.service
755674   PAYLOAD  /bin/sh -c cd … && env …                      0::/system.slice/ensemble-exec-proc-5d1a9520.service
755675   GRANDCHILD  python serve_qa_fixture.py                 0::/system.slice/ensemble-exec-proc-5d1a9520.service
461969   daemon main                                           0::/system.slice/ensemble-main.service

systemctl show ensemble-exec-proc-5d1a9520.service -p ControlGroup
  → ControlGroup=/system.slice/ensemble-exec-proc-5d1a9520.service        ← EXACT MATCH with the payload
```

### C.4 Where the unit's cgroup is resolved for the payload

`linux_cgroup.py:534-603` (`_cgroup_dir_for`) — **READ, never derived**:

```python
completed = runner(["systemctl", "show", str(unit), "-p", "ControlGroup", "--value"], timeout=10.0)
if completed.returncode != 0:                      → WARNING "could not read the ControlGroup … treated as NOT alive" → None
raw = (completed.stdout or "").strip()              # tolerant of both "ControlGroup=<v>" and bare "<v>"
if not raw or raw == "/":                           → WARNING "reports NO ControlGroup … the unit may have vanished" → None
candidate = Path(cgroup_root) / raw.lstrip("/")
if not candidate.is_dir():                          → WARNING "does not exist under <root>" → None
```

Cached 1.0 s (`ControlGroupCache`), forked `systemctl` ≈ 10 ms. The docstring records the bug
this replaced: *"The path used to be DERIVED (`/system.slice/<unit>`) and a miss returned
`None` SILENTLY — so … `unit_alive` reported 'gone' and the reservation was released while the
payload ran."*

`linux_cgroup.py:52-55`: *"The tool's timeout/kill paths target the **UNIT** (`systemctl kill` /
`systemctl stop`), never only the `--wait` client: killing the client leaves the payload
running."* — the same fact that makes retire-on-vanish sound: the client's death says nothing
about the payload; only the unit's cgroup vanishing does.

### C.5 ⚠ THE LOUD RESIDUAL (full) — carried as a FIRST-CLASS FINDING

**"Unit cgroup absent" establishes THE GUARDED UNIT'S TREE IS GONE — NOT "THE PAYLOAD IS DEAD".**

1. **The tripwire is a TEXT tripwire** — `ram_guard/spawn.py:673-700`:
   > *"The residual is stated, not hidden. This is a TEXT tripwire: an obfuscated payload (a
   > variable, a base64 blob, a shell function, a deeper `-c` nesting) can still smuggle the
   > call past it. The real boundaries are the unit's `MemoryMax` (the cap still applies) and
   > the opt-in `InaccessiblePaths` fence (`RAM_GUARD_EXEC_DENY_UNIT_SPAWN`), which denies BOTH
   > bus sockets … The tripwire narrows one escape; it is not a boundary."*

2. **A smuggled nested `systemd-run` mints a SIBLING unit** — `spawn.py:678-682`:
   > *"…a LIST whose first element was `systemd-run` minted its own unit INSIDE the capped unit
   > — a sibling under `/system.slice/` with no `MemoryMax`: the payload escaped BOTH the cap
   > and the accounting."*

   The payload's descendants then sit in the **nested** unit's cgroup, **outside** the guarded
   unit's cgroup.

3. **⇒ In that case the guarded unit's cgroup CAN VANISH WHILE THE PAYLOAD LIVES ON**, in a
   sibling unit's cgroup. A predicate keyed on the guarded unit's cgroup would read "gone" and
   release the reservation of a live payload.

4. **The fence that would close that route is OFF in production.** `exec_deny_unit_spawn`
   default = **False** (`daemon/config.py:1878`) and the live `.env` sets **zero**
   `RAM_GUARD_*` variables (§B.1) ⇒ **OFF**. `config.py:1885-1889` states the cost of enabling:
   *"systemctl and every other D-Bus client stop working INSIDE the guarded execution. OFF by
   default — it blinds that house workflow."*

**⇒ The fix lane's release predicate must establish PAYLOAD DEATH, not UNIT DEATH.** The
implementer owns how to close it. Shipping the brief's predicate unchanged is not acceptable.
This residual is in the committed record so the predicate is built against it.

---

## §D THE DAEMON-FOOTPRINT D MEASUREMENT (the brief's unmeasured alternative cause)

**Question:** is the pool's decay caused by the daemon's own footprint (D) rather than the
paper floor?

**Answer: NO — measured.** D was **~1.02–1.07 GiB** throughout (§B.2), flat to slightly down
over 125 s, against the **3.06–3.11 GiB** the headroom term would have needed to bind. The
**fraction term binds**; D is not the driver.

**What could NOT be recovered:** the historical D series across the original 15:02–15:13
window. **D is not logged** (no `footprint=` / `daemon_anon=` token in any `ensemble.log*`).
The only historical anchor is the daemon's RSS 981072 kB at ~15:03Z (same order, ~1.0 GiB).

**Method:** replicated `own_anon_bytes` exactly — read
`/sys/fs/cgroup/system.slice/ensemble-main.service/memory.stat` `anon`, subtract `RssAnon` of
guarded pids **inside** the daemon's cgroup (empty set in production, §B.2), and read
`/proc/meminfo` `MemAvailable` for A.

---

## §E UNIT-CGROUP MEMORY RECLAIM — the brief's limit (1) item

**Question:** *"whether a vanished unit's memory was reclaimed was NOT measured."* When a unit's
cgroup vanishes, is its memory returned to the system?

**Answer: YES — reclaimed, at the order-of-magnitude level this box can support.**

### Method (does NOT touch the guard)

- A **throwaway** transient service of my own, named `devops-scratch-reclaim-<epoch>-<trial>`
  — **NOT `ensemble-exec-` prefixed**, so the boot sweep's prefix match cannot collide with it.
- Spawned with `systemd-run --unit=<scratch> --wait --pipe --quiet -- <payload>` — **not**
  through the guard's arm path, so **the fleet accounting was not perturbed** (the scratch
  unit is never registered with the guard).
- Payload: `python3 -c "b=bytearray(256*1024*1024); b[::4096]=…"` — allocate **268435456 B
  (256 MiB)** of anonymous memory and **touch** every page (so it is really faulted in), then
  hold 3 s.
- `MemAvailable` sampled every 250 ms from a parallel thread during the run; read immediately
  after `systemd-run` returned, and again after a 2 s settle.
- **5 trials.**

### Raw numbers

| trial | unit rc | before | during (min) | after | settled (+2 s) | Δ after−before | Δ settled−before | peak drop during |
|---|---|---|---|---|---|---|---|---|
| 1 | 0 | 9855066112 | 9360420864 | 9793032192 | 9796362240 | **−62033920 (−59.2 MiB)** | −58703872 (−56.0 MiB) | −494645248 (−471.7 MiB) |
| 2 | 0 | 9813700608 | 9284182016 | 9837568000 | 9845403648 | **+23867392 (+22.8 MiB)** | +31703040 (+30.2 MiB) | −529518592 (−505.0 MiB) |
| 3 | 0 | 9852084224 | 9344184320 | 9906614272 | 9898975232 | **+54530048 (+52.0 MiB)** | +46891008 (+44.7 MiB) | −507899904 (−484.4 MiB) |
| 4 | 0 | 9829687296 | 9337208832 | 9892810752 | 9896361984 | **+63123456 (+60.2 MiB)** | +66674688 (+63.6 MiB) | −492478464 (−469.7 MiB) |
| 5 | 0 | 9874853888 | 9289515008 | 9831563264 | 9833570304 | **−43290624 (−41.3 MiB)** | −41283584 (−39.4 MiB) | −585338880 (−558.2 MiB) |

**Summary:** peak drop during each run **−470 to −558 MiB** (the 256 MiB allocation is plainly
visible in `MemAvailable` — it was really faulted in). Post-exit delta vs before:
**mean +6.9 MiB, range −59.2 → +60.2 MiB**; settled delta **mean +8.6 MiB**. All five trials
returned to baseline; **none retained 256 MiB.**

### The caveat — stated, because it bounds what this can prove

- **Concurrent allocation noise on this live box is ±60 MiB on the post-exit delta**, and
  `MemAvailable` itself wandered **9.53–9.92 GB** during the test. A **single** trial could
  NOT resolve a 256 MiB leak — the signal would be within ~4× the noise. The evidence is the
  **consistency across 5 trials**, not any one trial: had the memory NOT been reclaimed, every
  post-exit delta would sit near **−256 MiB**; the observed values are all near zero and half
  are **positive**.
- The 2 s settle did not move the numbers materially (settled ≈ after in every trial) — the
  reclaim is **prompt**, not deferred.
- This measures the **kernel reclaim on unit-cgroup removal**. It does **NOT** measure the
  guard's accounting of that reclaim (the ledger's paper release is a separate question — see
  `live-baseline-saturated.md` §4: the paper is held **1–30 s, mean 17.71 s**, after the
  process is gone).
- **Cleanup:** all five scratch units verified `inactive`/`dead` with an empty `ControlGroup`
  (collected). Nothing left behind; no `ensemble-exec-*` unit was created or touched.

**⇒ FACT THE LANE MUST CARRY: the kernel DOES return the memory promptly when the unit's
cgroup vanishes. Any residual paper the guard holds after that point is the guard's accounting,
not unreclaimed host memory.**

---

## §F Provenance

- Snapshot: `/home/nea/agents-ensemble/.agents/shared/state/state.json` (live, republished ~1 s)
- Logs: `/home/nea/agents-ensemble/data/logs/ensemble.log{,.1,.2,.3,.4}`
- Release state: `/home/nea/agents-ensemble/releases/state.json` (`current: v0.32.62`, `in_flight: null`)
- Version: `GET /livez` → `0.32.62`; `GET /api/info` → `0.32.62`
- Source: **v0.32.62 tag** — `daemon/services/ram_guard/{budget,guard,ceiling}.py`,
  `daemon/services/ram_guard/platform/{linux_cgroup,footprint,memory_info}.py`,
  `daemon/services/ram_guard/spawn.py`, `daemon/config.py`
