# RAM Guard — TOOL-LEVEL Fix: Root-Cause Investigation & Containment Feasibility

**Task:** `ram-guard-tool-level-20261208` · **Lane worktree:** `/home/nea/ensemble-src-wt-ram-guard-tool-level`
**Branch:** `fix/ram-guard-tool-level` · **`git rev-parse HEAD` = `acafe86963bb19b8879e5a08df81cc2f28f44428`** (= `origin/latest`; tree clean at start).
**Investigator:** developer[v2] · **Date:** 2026-12-08 · **Step:** DIAGNOSIS ONLY — no code changes, no venv, no pytest/sweep, no DB writes, no unit-file changes.

**Rails honoured:** no venv created; no pytest / sweep / pack executed; no DB write; the daemon unit and every drop-in untouched; no bare `env` ever printed; no `#` comment inside a backslash-continued command (no backslash continuations used at all — the shell here is `/bin/sh` (dash)).

---

## 0. Executive summary (read this first)

| # | Finding | Evidence |
|---|---|---|
| 1 | The 8,773,462,835 B ceiling is **exactly** `int(0.7 × MemTotal_bytes)` on this host. It is **derived from TOTAL RAM, not AVAILABLE RAM**, and is resolved **ONCE AT BOOT**. | §C.1 — reproduced to the byte |
| 2 | The ceiling is **per-execution**. There is **no fleet-wide budget** anywhere in the daemon. The registry is a per-spawn in-memory dict with no global accounting. | §G.1, §F.1 |
| 3 | The guard **samples** RSS at 1 Hz and kills **after** the sample. Worst-case detect→SIGKILL ≈ **1.51 s**. At the measured allocation rate (1,187.7 MiB/s) that is **0.52–1.40 GiB of overshoot** past the trigger. | §E.1–E.3 |
| 4 | At the 70 % default on this host the trigger point (8.17 GiB) is so close to the host total (11.67 GiB) that **the guard fires at-or-after the host's death line**. The daemon's own runbook already says so in as many words. | §E.4, `docs/runbooks/ram-guard-and-unit-bounds.md:262,283` |
| 5 | Membership accounting is **pgid ∪ ppid-descendant-closure**, bounded at depth 32 / 256 nodes. A child that outlives its parent (re-parented to init) **leaves both relations at once** — it escapes accounting *and* the kill. | §F.2 |
| 6 | `xdist` workers do **not** escape by themselves (execnet's popen gateway uses plain `Popen`, no `setsid`/`start_new_session`). The escape must come from a parent dying (closure break) or from the fleet never being registered at all. | §F.3 |
| 7 | Only **2 of ~20** child-spawn sites in the daemon are guarded (bash lane, proc lane). MCP stdio servers, the service spawner, the vscode manager, plugin sync, the upgrade executor and every `subprocess.run` helper are **unguarded**. | §D |
| 8 | **Kernel-level containment IS feasible on this host, proven live.** A per-execution transient systemd unit with `MemoryMax` confines an overrun to that unit: a 400 MiB allocation against a 64 MiB cap produced `oom-kill`, `Memory peak: 64.0M`, **and the box survived**. | §C.2 (probe 2h) |
| 9 | The daemon **already ships a proven transient-unit launcher** (`build_service_argv`) with a real capability detector and a loud-refusal contract — the fix should reuse it, not invent a new one. | §C.3 |
| 10 | The direct sub-cgroup route is **NOT available** to the daemon's uid: `mkdir` under the unit's cgroup is `Permission denied` (root-owned `0755`). Only systemd (root) can create the child cgroup. | §C.2 (probe 4) |
| 11 | A **real escape hole exists in Option A**: an agent command can itself call `systemd-run --scope` and move out of the capped cgroup. This must be closed at the command-parse layer. | §D.2, §D.3 |
| 12 | The unrelated branch `feature/ensemble-32-ram-guard-platform-gate` (7f7cb21fb) is **already merged** (ancestor of `latest`) — **no collision**. | §E.5 |

**Recommended shape:** **Option A (per-execution transient systemd unit with `MemoryMax`) as the primary, with Option B (hardened sampling) as the always-on second line** — plus a **new ceiling derived from `MemAvailable` at spawn** and a **fleet-wide reservation ledger**. Full reasoning and trade-offs in §D.

---

# (A) FINDINGS

## (c) CEILING DERIVATION — where 8,773,462,835 comes from

### C.1 The formula, the inputs, and the arithmetic (reproduced to the byte)

**The resolution contract is frozen in the module docstring** — `daemon/services/ram_guard/ceiling.py:10-17` (verbatim):

```
detect_effective_total_bytes(proc_root: Path, cgroup_root: Path) -> tuple[int, str]
resolved_ceiling_bytes = max(67108864, int(0.7 * effective_total_bytes))
effective_total_bytes = min(MemTotal_bytes, cgroup_limit_bytes) when the cgroup limit is finite, else MemTotal_bytes
ceiling_mib unset ⇒ derived; explicit ⇒ validated [64, 65536] — the clamp NEVER applies to the derived value
detection failure ⇒ resolved_ceiling_bytes = 3221225472 (3072 MiB) + one WARN; never aborts boot
limit_bytes = the RESOLVED ceiling (derived or explicit)
```

**Code sites**

| What | file:line | Detail |
|---|---|---|
| Ratio constant `0.7` | `daemon/services/ram_guard/ceiling.py:45` | `RAM_GUARD_DERIVED_CEILING_RATIO = 0.7` |
| Floor `64 MiB` | `daemon/services/ram_guard/ceiling.py:48` | `RAM_GUARD_DERIVED_CEILING_FLOOR_BYTES = 67108864` |
| Detection-failure fallback `3 GiB` | `daemon/services/ram_guard/ceiling.py:51` | `RAM_GUARD_DETECTION_FALLBACK_BYTES = 3221225472` |
| `MemTotal` reader | `daemon/services/ram_guard/ceiling.py:72-92` | reads `<proc_root>/meminfo`, matches the line prefix **`MemTotal:`** ONLY |
| cgroup-limit reader | `daemon/services/ram_guard/ceiling.py:149-168` | `<proc_root>/self/cgroup` → `<cgroup_root>/<path>/memory.max`; the literal `max` ⇒ unlimited ⇒ `None`; v1 fallback `memory.limit_in_bytes` |
| effective total | `daemon/services/ram_guard/ceiling.py:171-193` | `min(MemTotal, cgroup_limit)`; source = `derived-cgroup` iff `cgroup_limit < MemTotal`, else `derived-meminfo` |
| the multiply | `daemon/services/ram_guard/ceiling.py:196-199` | `max(67108864, int(0.7 * effective_total_bytes))` |
| the resolver (never raises) | `daemon/services/ram_guard/ceiling.py:202-236` | explicit `ceiling_mib` bypasses detection; detection failure ⇒ 3 GiB + ONE WARN |
| the **boot-time snapshot** | `daemon/services/ram_guard/guard.py:202-211` | `resolve_ceiling_bytes(...)` is called **in `RamGuard.__init__` — ONCE per daemon lifetime** |
| composition root | `daemon/api.py:5502-5560` (`_boot_ram_guard`) | constructs `RamGuard(...)` at `:5541-5551`, `start()` at `:5552` |
| **the boot log line** | `daemon/api.py:5555-5559` | `"[RamGuard] started (ceiling=%d bytes source=%s poll_ms=%d grace_ms=%d confirm_ms=%d)"` |

**The `/proc/meminfo` fields used: `MemTotal` ONLY.** `MemAvailable`, `MemFree`, `Cached`, `Buffers`, `SwapTotal` are **never read** by the ceiling detector (`grep -rn "MemAvailable\|MemFree" daemon/` returns **zero** hits in the guard). That is the root of the ceiling's failure mode: a ceiling sized on *total* RAM is a ceiling sized on the machine's *worst case*, not its *current* state.

**THE ARITHMETIC — reproduced exactly.**

Measured on this host (`/proc/meminfo`, probe 1):

```
MemTotal:       12239764 kB
```

```
MemTotal_bytes = 12,239,764 × 1024              = 12,533,518,336 B
effective_total = min(12,533,518,336, cgroup)   = 12,533,518,336 B   (cgroup limit is "max" ⇒ unlimited)
derived ceiling = int(0.7 × 12,533,518,336)     = int(8,773,462,835.2)
                 = 8,773,462,835 B              ← EXACTLY the observed boot-log value
in MiB          = 8,773,462,835 / 1,048,576     = 8,367 MiB  (the runbook's "8,367 MiB", :262)
in GiB          = 8,773,462,835 / 1,073,741,824 = 8.171 GiB
```

**Why the source string was `derived-meminfo`:** the daemon unit's cgroup `memory.max` reads the literal `max` (probe 4) ⇒ `read_cgroup_limit_bytes` returns `None` ⇒ `effective_total = MemTotal` and `source = "derived-meminfo"`. This matches the live boot log `source=derived-meminfo`. ✔ **Hypothesis (1) of the brief is CONFIRMED: the ceiling is ~2/3 of TOTAL RAM (70 %, not 66 %).**

**Why it is ~2/3 of total and not something smaller:** because the ONLY input is `MemTotal`. There is no floor other than the pathological 64 MiB, and — per `ceiling.py:22-28` — the derived value is **deliberately never upper-capped** (capping at 64 GiB "would kill a legitimate 100 GiB job on a 200 GiB host", against USER RULING #1). The design intent was "never constrain legitimate heavy work"; the cost on an 11.67 GiB host is that the guard's trigger is **8.17 GiB of an 11.67 GiB machine**.

### C.2 WHEN it is computed, and the knobs

**Timing: ONCE AT BOOT.** `ceiling.py:30-31` states it: *"ONE boot-time snapshot: the resolved ceiling + the source are stable for the daemon's lifetime; a restart re-derives."* The live daemon booted at 06:54:42Z with `ceiling=8773462835`; the OOM was at 09:50:28Z — nearly **3 hours later**, on a host whose `MemAvailable` had changed by GiB in the interim, with the ceiling **never re-derived**. Hypothesis (2) of the brief is CONFIRMED: the budget is per-execution and static.

**Config keys, defaults, bounds, override path** (`daemon/config.py:1255-1329`, `env_prefix="RAM_GUARD_"` at `:1267`):

| Knob | Env | Default | Bounds | file:line |
|---|---|---|---|---|
| master switch | `ENSEMBLE_RAM_GUARD` | **ON** | off values `0/false/no/off` (case-insensitive) | `daemon/config.py:1208`, `1215-1239`; derived field `ram_guard_derived_switch` at `:7943` |
| `ceiling_mib` | `RAM_GUARD_CEILING_MIB` | `None` ⇒ derived | `[64, 65536]`; empty string ⇒ unset; **out-of-range ABORTS boot while ON** | `daemon/config.py:1278-1290` |
| `poll_interval_ms` | `RAM_GUARD_POLL_INTERVAL_MS` | **1000** | `[50, 2000]` | `daemon/config.py:1303-1310` |
| `grace_ms` | `RAM_GUARD_GRACE_MS` | **250** | `[0, 2000]` | `daemon/config.py:1311-1319` |
| `pss_confirm_deadline_ms` | `RAM_GUARD_PSS_CONFIRM_DEADLINE_MS` | **250** | `[50, 2000]` | `daemon/config.py:1320-1329` |

Override path: `load_config` → `config_dict["ram_guard"] = RamGuardConfig.model_construct(...)` (`:10192`, only when the switch is OFF) → `config.ram_guard.*` → `daemon/api.py:5543-5546` → `RamGuard.__init__`. **There is NO yaml pass-through** — `config.yaml`'s `ram_guard:` block must stay comment-only (`:1194-1198`). All flips are **restart-required** (`:1262`).

**Every other tunable is a module constant, not a knob** (`daemon/config.py:1189-1192`): `RAM_GUARD_REARM_MAX_EXTRA_BYTES` (32 MiB), `RAM_GUARD_REARM_MIN_GROWTH_BYTES` (128 MiB), `RAM_GUARD_PENDING_MAX` (2), `RAM_GUARD_GRACE_POLL_SLICE_SECONDS` (25 ms), `RAM_GUARD_MAX_TREE_DEPTH` (32), `RAM_GUARD_MAX_TREE_NODES` (256), `RAM_GUARD_SWEEP_EVERY_TICKS` (25), `RAM_GUARD_TRANSIENT_BACKOFF_TICKS` (5), `RAM_GUARD_RELEASED_CACHE_MAX` (256).

**No aggregate knob exists.** There is no fleet/lane/host budget key anywhere in `RamGuardConfig` — the config class has exactly **four** fields plus the master switch (`daemon/config.py:1255-1329`).

---

## (d) COVERAGE — every guarded surface and every UNGUARDED spawn site

### D.1 The two guarded surfaces

| Surface | Lane | Spawn site | Spawn mechanism | Guard registration | Ownership stamp |
|---|---|---|---|---|---|
| **`bash.exec`** | `bash` | `daemon/tools/bash.py:1506` (`create_subprocess_exec`) / `:1516` (`create_subprocess_shell`) | `start_new_session=True` (`daemon/tools/bash.py:1418`) ⇒ **new session + new pgid**; PGID == shell PID | `daemon/tools/bash.py:1562-1570` (`_ram_register_spawn`) | `ENSEMBLE_BASH_TRACKING_ID` stamped into the child env at `daemon/tools/bash.py:1490` |
| **`proc.exec`** | `proc` | `daemon/tools/proc_tools.py:1721` (exec) / `:1731` (shell) | `start_new_session=True` (`daemon/tools/proc_tools.py:1710`) | `daemon/tools/proc_tools.py:1794-1799` (`_ram_register_spawn`) | `ENSEMBLE_PROC_TRACKING_ID` via `_build_child_env` (`daemon/tools/proc_tools.py:934-960`, called at `:1717`) |

Surface strings are pinned in `daemon/services/ram_guard/errors.py:93-96` (`SURFACE_BY_LANE = {"bash": "bash.exec", "proc": "proc.exec"}`).
Registration is **fail-open** on error (`daemon/tools/bash.py:1030-1036`; `daemon/tools/proc_tools.py:1779-1784`).
**An instance-less spawn is NOT registered at all** (`daemon/services/ram_guard/guard.py:314-325`: `instance_id=None ⇒ NOT registered`).

### D.2 The UNGUARDED child-process spawn sites (exhaustive sweep of `daemon/`)

| # | Spawn site (file:line) | What it spawns | Guarded? | Surface | Spawn mechanism |
|---|---|---|---|---|---|
| 1 | `daemon/mcp/connection_manager.py:218` and `:499` | **MCP stdio servers** — `uvx` (`daemon/mcp/builtin_servers/base.py:275`, `daemon/mcp/builtin_servers/webfetch.py:36`), `npx` (`daemon/mcp/builtin_servers/context7.py:56`) | ❌ **NO** | — | via the `mcp` SDK `stdio_client(StdioServerParameters(...))` — the SDK owns the `Popen`; the daemon never sees the pid |
| 2 | `daemon/tools/service_spawner.py:196` | long-running **service** processes | ❌ NO | — | `subprocess.Popen(..., start_new_session=True)` |
| 3 | `daemon/services/vscode_server_manager.py:314` | the **code-server** | ❌ NO | — | `asyncio.create_subprocess_exec` (`subproc_kwargs` — session semantics not verified here) |
| 4 | `daemon/tools/upgrade_journal.py:6367` | the `systemd-run --wait` **transient-service client** | ❌ NO (but the payload is in its own unit) | — | `subprocess.Popen(wrapped_argv, ...)` — `start_new_session` stays **False** (`:6373-6375`) |
| 5 | `daemon/tools/upgrade_journal.py:6479` | the **legacy** executor payload | ❌ NO | — | `subprocess.Popen(argv, ..., start_new_session=True)` |
| 6 | `daemon/plugin_subsystem/sync_runner.py:1004`, `:1125`, `:1158` | **git** (plugin sync) | ❌ NO | — | `subprocess.run` |
| 7 | `daemon/services/doc_commit_service.py:297`, `:318` (+5 more) | **git** (doc commit) | ❌ NO | — | `subprocess.run(argv, shell=False)` |
| 8 | `daemon/services/git_diff_service.py:119` | **git** | ❌ NO | — | `subprocess.run(argv)` |
| 9 | `daemon/tools/snapshot_tools.py:382`, `:391`, `:400` | **ps/git** (snapshot census) | ❌ NO | — | `subprocess.run` |
| 10 | `daemon/services/resource_monitor/proc_readers.py:484` | **ps** (resource monitor) | ❌ NO | — | `subprocess.run` |
| 11 | `daemon/services/bash_spawn_reaper.py:328`, `:405`, `:498`, `:609`, `:641`, `:1672` | **ps** (orphan reaper) | ❌ NO | — | `subprocess.run` |
| 12 | `daemon/services/metrics_query/wiring/ws_a.py:39` | a fixed argv | ❌ NO | — | `subprocess.run` |
| 13 | `daemon/tools/bash.py:740` | internal helper | ❌ NO | — | `subprocess.run` |
| 14 | `daemon/tools/proc_tools.py:857`, `:897` | internal helper | ❌ NO | — | `subprocess.run` |
| 15 | **chart renders** (chromium / mmdc / puppeteer) | `daemon/tools/chart_tools.py:19-20` — *"the bash subprocess the charter agent spawns (chromium / mmdc / shell helper) are bash children"* | ⚠️ **indirectly** — inside the bash lane's pgid, so it IS counted by the bash lane's tree — but the concurrency gate is only `limits.chart_render_concurrency` (default 2), `daemon/tools/chart_tools.py:93-110` | `bash.exec` (via the agent's own bash call) | agent-issued bash ⇒ `start_new_session=True` |
| 16 | `daemon/tools/upgrade_journal.py` (13 `subprocess.run` sites) | `systemctl show`, git, etc. | ❌ NO | — | `subprocess.run` |

**Coverage verdict: 2 guarded surfaces out of ≈20 spawn sites.** The two that ARE guarded are the two that carry agent-authored commands. Everything the *daemon itself* spawns — including the **MCP stdio servers** (`uvx`/`npx`, which are themselves node/python processes with non-trivial RSS) and the **service spawner** — is invisible to the guard.

### D.3 Two escape holes that the fix MUST close

**Hole 1 — the lane's own `systemd-run` escape (affects Option A).** The daemon's command-parse guard (`daemon/tools/_systemctl_guard.py`) analyses `systemd-run` argv *as a runner* (`:445-446`, `:2146`, `:2200-2202`) but refuses only **kill-like / systemctl-mutating** shapes. `systemd-run --scope -- <cmd>` is **not** kill-like and is therefore **currently allowed** in an agent bash command. Under Option A the payload would sit inside a `MemoryMax`-capped transient unit — and a nested `systemd-run --scope` would move it into a **sibling scope** under `system.slice/`, **outside the cap**. Probe 2d proved a nested scope really is a sibling cgroup (`0::/system.slice/run-u4056.scope`). ⇒ **Option A requires a command-parse refusal for scope-creating `systemd-run` / `systemctl` while containment is active.**

**Hole 2 — the reaper/registry split.** `daemon/services/bash_spawn_reaper.py` already reaches setsid/job-control escapees by **env stamp** (`:531-610` reads `/proc/<pid>/environ` for `ENSEMBLE_BASH_TRACKING_ID`; Phase 4 enumeration at `:1456-1462`). That machinery is the seed of Option B — but it lives in the **reaper**, not in the **guard**, and it runs on the reaper's cadence, not the guard's 1 Hz tick. The guard's own ownership check (`daemon/services/ram_guard/ladder.py:297-445`, `check_p6_ownership`) reads the env stamp **only to authorise a kill**, never to *enumerate* the population it accounts for.

---

## (e) ENFORCEMENT LAG — the poll / grace / confirm state machine

### E.1 The two threads and the sampling method

| Stage | file:line | Detail |
|---|---|---|
| tick thread body | `daemon/services/ram_guard/guard.py:466-484` | own restart loop; **never logs** (test-plan S17); a failure increments `missed_samples` and backs off 50 ms |
| one tick | `daemon/services/ram_guard/guard.py:486-509` | **ONE `scan_proc()` per tick, shared by every live record** (`:493`) — the expensive part is outside the lock |
| per-record sample | `daemon/services/ram_guard/guard.py:511-605` | resolves members → `read_tree_rss` → peak → breach test → claim |
| **the trigger metric** | `daemon/services/ram_guard/tree_reader.py:438-452` (`read_tree_rss`) | **summed `VmRSS`** over the member set, read from `/proc/<pid>/status`; source constant `SOURCE_RSS = "status:VmRSS"` (`tree_reader.py:62`), metric id `METRIC_RSS = "summed_rss_bytes"` (`:59`) |
| the deciding metric | `daemon/services/ram_guard/tree_reader.py:454-468` (`read_tree_pss`) | **summed `Pss`** from `/proc/<pid>/smaps_rollup`; `SOURCE_PSS = "smaps_rollup:Pss"` (`:63`), `METRIC_PSS = "summed_pss_bytes"` (`:60`) |
| breach predicate | `daemon/services/ram_guard/verdict.py:278` | `breaches(total, ceiling)` — inclusive |
| re-arm threshold | `daemon/services/ram_guard/verdict.py:291` (`compute_rearm_threshold`) | `ceiling + min(summed_rss − summed_pss, 32 MiB)`, ratcheted, never decreases; re-confirms only after 128 MiB further growth (`verdict.py:41-45`) |
| lane thread | `daemon/services/ram_guard/guard.py:699-738` | `lane_poll_seconds = 0.01` (`:187`) ⇒ claims are serviced within ~10 ms |
| the confirm | `daemon/services/ram_guard/guard.py:787-800` (`_run_confirm`) | one `read_tree_pss` over the member set; **FAIL-OPEN** — a failure, an incomplete reading, or a deadline overrun all mean *kill* (`guard.py:753-761`, `:798-799`) |
| the ladder | `daemon/services/ram_guard/ladder.py:529-654` | P0→P7 gates, then TERM → grace → KILL, then the P8 probe |
| the grace | `daemon/services/ram_guard/ladder.py:481-504` | **25 ms slices** (`RAM_GUARD_GRACE_POLL_SLICE_SECONDS`, `:40`); the liveness probe is `os.killpg(pgid, 0)` — signal 0, a probe, not a signal |
| the post-kill probe (P8) | `daemon/services/ram_guard/ladder.py:507-526` | one more `scan_proc`; a scan that did not complete ⇒ `killed:tree-incomplete` |

**Measurement method:** RSS via `/proc/<pid>/status:VmRSS` (kB ⇒ bytes converted in exactly one place, `tree_reader.py:438-452`); PSS via `/proc/<pid>/smaps_rollup:Pss`. **Neither is a cgroup accounting read** — the guard never consults `memory.current` for the tree it watches. (Per the ledger rule `plan-body-ledger-agreement`, the body above is authoritative over any doc.)

### E.2 The kill sequence and its TARGET

`daemon/services/ram_guard/ladder.py:624-654`:

```
TERM   → os.killpg(int(pgid), signal.SIGTERM)          # ladder.py:627
grace  → _grace_wait_for_death(pgid, grace_seconds)    # ladder.py:641  (250 ms, 25 ms slices)
skip   → if post_grace scan finds NO member in that pgid:
            return (killed, "killed:group-dead-after-grace")     # ladder.py:645-646
KILL   → os.killpg(int(pgid), signal.SIGKILL)          # ladder.py:649
finish → _finish_kill(...) → P8 probe                  # ladder.py:654, 657-663
```

**TARGET: the process GROUP only** — `killpg(pgid, …)`. There is no `kill(-sid)`, no per-pid sweep of the member set, and no cgroup kill. Everything outside `record.pgid` is, by construction, outside the kill.

### E.3 Worst-case detect→kill latency

| Leg | Budget | Source |
|---|---|---|
| sample latency (a breach is seen at the next tick) | 0 … **1000 ms** | `poll_interval_ms` default 1000 (`config.py:1303-1310`); live boot log `poll_ms=1000` |
| claim → lane service | ≤ **10 ms** | `lane_poll_seconds = 0.01` (`guard.py:187`) |
| PSS confirm | ≤ **250 ms** (typical far less) | `pss_confirm_deadline_ms` default 250 (`config.py:1320-1329`); a timeout is FAIL-OPEN ⇒ kill anyway |
| TERM → KILL grace | **250 ms** | `grace_ms` default 250 (`config.py:1311-1319`) |
| P8 probe | ~10-15 ms | one `scan_proc` |
| **⇒ worst-case detect → SIGKILL** | **≈ 1.51 s** | |
| **⇒ typical detect → SIGKILL** | **≈ 0.30-0.50 s** | |

**This matches the daemon's own independently-derived overshoot law** (`docs/runbooks/ram-guard-and-unit-bounds.md:220`): *"overshoot law `≈ rate × (poll + confirm + grace)` — typical `R × 0.45 s`, worst `R × 0.70 s`, contended `R × 1.21 s` at two simultaneous breaches, with shipped numbers (≈0.45–1.21 GiB at 1 GiB/s)"*, where the **measured** rate is `R = 1187.7 MiB/s = 1.1599 GiB/s` (`:11-13`, harness `scripts/ram_guard_measurements.py`, provenance `phase2-measurements.md` §2).

⇒ **Overshoot past the trigger: 0.52 GiB (typical) / 0.81 GiB (worst) / 1.40 GiB (two simultaneous breaches)** — the runbook's own numbers (`:83`).

### E.4 THE BURST MODEL — can the guard ever win?

**Model:** a 16-worker xdist fleet ramping to ≈10 GiB.

* **Allocation rate needed.** 10 GiB in 30 s ⇒ `R ≈ 341 MiB/s`. The measured ceiling is 1,187.7 MiB/s, so the fleet can reach 10 GiB in **8.4 s** at full speed. Either way the ramp is *fast relative to the guard's 1.51 s worst case*.
* **The trigger point.** The guard fires when the tracked tree's summed RSS crosses **8,773,462,835 B = 8.171 GiB**.
* **The host's death line.** `MemTotal` = 11.673 GiB. The daemon baseline + `ensemble-prod` + page cache is already 1–4.8 GiB (observed `memory.current` of the unit: **4.76 GB** at idle-with-two-live-sweeps; `memory.peak` **8.54 GB**).
* **The arithmetic.** At the trigger, the tracked fleet alone holds 8.17 GiB of an 11.67 GiB machine ⇒ ≈3.5 GiB left for the daemon, `ensemble-prod`, the kernel and the page cache. The kill then takes **up to 1.51 s** more, during which the fleet keeps allocating at up to 1,187.7 MiB/s ⇒ **+0.5 to +1.8 GiB** ⇒ 8.7–10.0 GiB of *tracked* memory plus the untracked baseline.
* **The verdict.** The kernel's global OOM fires when reclaimable memory is exhausted. At those numbers the host is **already inside the death window when the guard's SIGTERM is delivered** — the guard's overshoot is what tips it over.

⇒ **THE GUARD CANNOT WIN AT THE 70 % DEFAULT ON THIS HOST.** This is not a new conclusion — it is the daemon's own runbook, verbatim:

> *"on this host the derived default (8.17 GiB) **fires at-or-after daemon death** — the guard is then a **disaster line and witness**, which the user's ruling accepts."* (`docs/runbooks/ram-guard-and-unit-bounds.md:283`, `:262`)

> *"**At the 70 % default, no feasible unit cap exists on this host**"* (`:109`); *"no feasible unit cap exists on hosts below ~26.5 GiB"* (`:90`: `T ≥ 26.5 + 2.33·R` ⇒ **29.19 GiB** here).

The Emperor's directive — *the fix belongs at the TOOL level, not at a unit memory ceiling* — is therefore correctly aimed: **the unit ceiling was the layer the runbook had already proven infeasible on this host; the tool level is the layer that was never tried.**

### E.5 COLLISION CHECK (read-only)

```
$ git rev-parse origin/feature/ensemble-32-ram-guard-platform-gate
7f7cb21fb582dbc002728e212b0ef3ac58d06625
$ git log --oneline latest..origin/feature/ensemble-32-ram-guard-platform-gate
        (EMPTY)
$ git diff --stat latest...origin/feature/ensemble-32-ram-guard-platform-gate
        (EMPTY)
$ git merge-base --is-ancestor 7f7cb21fb latest  →  ANCESTOR-OF-LATEST
```

**The branch is already merged into `latest`** — there is **no collision**: its content is already in our HEAD (`git diff --stat 7f7cb21fb HEAD -- daemon/services/ram_guard/` = `guard.py | 6 +++---`, which is *later* work, not a divergence).

**Its intent, in three lines:** it is the **ENSEMBLE-32 platform-gate + census** lane — a hygiene/assertion pass over the *existing* guard (dead-import removal, S4 positive pin, census 9 rows, N1–N6 seam pins, non-vacuous proc-seam assertions) plus the operator memo `docs/runbooks/ram-guard-and-unit-bounds.md`. It **did not** change the ceiling derivation, add a budget, or add cgroup containment — it hardened and documented what was already there.

**Files it touched** (all already in our tree — note the overlap with the test files §G.4 proposes to extend): `daemon/tools/proc_tools.py`, `docs/runbooks/ram-guard-and-unit-bounds.md`, `tests/tools/test_bash_ram_guard.py`, `tests/tools/test_proc_ram_guard.py`, `tests/tools/test_ram_guard_fairness.py`, `tests/unit/routers/test_resources_ram_guard.py`, `tests/unit/services/test_ram_guard_{errors,events,guard,interactions,ladder,phase6,platform_gate}.py`.

⇒ **No conflict. Do NOT use it as a base or source; it is simply already in `latest`.**

---

## (f) ACCOUNTING SCOPE — what is counted, and how processes escape

### F.1 What is counted

**Membership = group relation ∪ bounded descendant closure from the leader pid.** `daemon/services/ram_guard/tree_reader.py:359-432` (`resolve_members`) and `daemon/services/ram_guard/guard.py:607-653` (`_resolve_members`):

1. **Group relation** — every scanned pid whose `pgrp` (stat field 5) equals the captured `record.pgid` (`tree_reader.py:378-391`; `guard.py:645-646`).
2. **Descendant closure** — a breadth-first walk of `table.children` (the **live ppid map**) starting at the leader pid, bounded by `RAM_GUARD_MAX_TREE_DEPTH = 32` levels and `RAM_GUARD_MAX_TREE_NODES = 256` members (`tree_reader.py:72-73`, `:393-419`). Hitting a bound sets `closure_truncated`, which makes `tree_complete` false.
3. **Carry-forward (the C1 rule)** — a pid that was *already an observed member* stays a member even if it later leaves the group (`guard.py:628-629`, `:637-646`). This is what catches a process that calls `setpgid` **after** it was observed.

**What is NOT counted:** cgroup membership (never read), session id (never read), `/proc/<pid>/environ` stamps (read only to *authorise* a kill, never to *enumerate* the population), and any process whose `ppid` link was already broken when the scan ran.

**Bounds that matter:** 32 levels / 256 nodes per record. A 16-worker fleet is ~20 processes — well inside the bounds. **The bounds are not the escape.**

### F.2 How `setsid` / `setpgid` / double-fork children escape — the precise mechanism

Take a child that calls `setsid()`:

1. **Its pgid changes** ⇒ it immediately leaves the **group relation**.
2. **It is still in the descendant closure** — *while its parent is alive*. The closure is a walk of the **current** ppid map (`tree_reader.py:402`, `guard.py:663`), so the child is still `table.children[parent]`.
3. **The moment the parent dies**, the child is re-parented to init (ppid → 1). The ppid map no longer links it to the tracked tree ⇒ the **descendant closure breaks at that edge**. The child is now in **neither** relation.
4. **Consequence (i) — accounting:** its RSS is **not counted** ⇒ the guard's summed-RSS total silently under-reports the true footprint of the execution it was launched to watch.
5. **Consequence (ii) — the kill:** the ladder only ever calls `killpg(record.pgid, …)` (`ladder.py:627`, `:649`). A process that left the pgid is **not signalled**, even if the guard knows about it.

**A double-fork (`fork → fork → exit`) is the same escape with an extra step**: the middle process exits immediately, so the grandchild is re-parented to init *at once* — it is **never** in the descendant closure at all, and never in the group relation if it also called `setsid`.

**A `setpgid` child that does NOT change its session** stays findable through the group relation *only if it joins the tracked pgid*; if it joins a **different** pgid it is in neither relation after its parent dies, exactly like the `setsid` case.

**⇒ The single sentence that explains the incident: the guard's accounting is a *live-tree* accounting, but the processes that kill a host are *orphans*. The moment the tree is broken, the guard is watching nothing.**

### F.3 Why `xdist` / `multiprocessing` workers escape — and whether they do

**Measured, not assumed:**

```
$ grep -rn "Popen(\|start_new_session\|setsid\|preexec_fn" <venv>/lib/python3.13/site-packages/execnet/*.py
execnet/gateway_io.py:34:  self.popen = p = execmodel.subprocess.Popen(args, stdout=PIPE, stdin=PIPE)
```

`execnet`'s popen gateway — which is what `pytest-xdist` uses (`xdist/remote.py` imports `execnet` and builds the gateway from it) — spawns workers with a **plain `Popen`**: **no `start_new_session`, no `setsid`, no `preexec_fn`, no `process_group`.**

⇒ **xdist workers INHERIT the pytest controller's pgid and sid.** They do **not** escape the group relation by themselves. They are counted, and `killpg` reaches them.

**Therefore the escape must be one of three things** (this is the honest reading):

* **(a) The intermediate parent died.** The bash lane spawns `/bin/sh -c "<cmd>"` with `start_new_session=True`; the shell is the group leader. If the shell or the pytest controller exits (a backgrounded command, `cmd &`, or the controller being reaped), the workers are re-parented to init ⇒ **the ppid closure breaks** ⇒ if they were also in a different pgid, they escape both relations. **They stay in the tracked pgid**, so the *group relation* still finds them ⇒ the guard's total stays correct. ⇒ **This alone does not explain the incident.**
* **(b) A `setsid`/`nohup`/job-control wrapper.** A command like `setsid pytest -n auto …` puts the fleet in a **new session and a new pgid**. It is in the descendant closure only while the wrapper lives; when the wrapper exits, the fleet is re-parented to init and **escapes both relations**. **This fully explains the incident.**
* **(c) The fleet was never registered at all** — an unguarded spawn path (§D.2). A pack or service spawned by the daemon's own `subprocess.run` (§D.2 rows 6-16) is **invisible to the guard by construction**.

**The runbook's own independent finding points at (c)-class or (a)+(b):**

> *"**The killing memory was untracked/orphaned — largely children of a dead daemon incarnation — so no per-command guard could have seen it.**"* (`docs/runbooks/ram-guard-and-unit-bounds.md:67-70`)

### F.4 `killed:group-dead-after-grace` and `already-terminal` — the two strings from the front door

**`killed:group-dead-after-grace`** — `daemon/services/ram_guard/ladder.py:74` (constant) and `:643-646` (the decision):

```python
# ── zombie-aware KILL skip ──
post_grace = scan_proc(proc_root)
if post_grace.scan_complete and not post_grace.by_pgrp.get(int(pgid), ()):
    return _finish_kill(STATUS_KILLED, REASON_GROUP_DEAD_AFTER_GRACE, proc_root, pgid, watched_pids)
```

**Meaning:** the ladder delivered `SIGTERM` to the tracked pgid, waited the 250 ms grace, re-scanned `/proc`, and found **no live process in that pgid** ⇒ the group was already empty ⇒ **the SIGKILL leg was skipped** (nothing left to kill) and the outcome is reported as `killed` with that reason. The `killed` status is about the *ladder's* outcome, **not** about the memory being freed: the tracked group had already emptied before the guard could act on it.

**`already-terminal`** — `daemon/tools/bash.py:1169-1189` (`_ram_release_class`), the `already-terminal` branch at `:1183-1184`:

```python
if record is None:            return "absent"
if record.is_terminal:        return "already-terminal"     # ← this one
if record.claim_token is not None: return "claimed"
if record.group_member_count > 0:  return "live-watch"
return "unknown"
```

`SpawnRecord.is_terminal` is `state ∈ {KILLED, REFUSED, RELEASED}` (`daemon/services/ram_guard/verdict.py:60`, `:178-180`). **Meaning:** the bash lane asked the guard to release the watch, and the guard found the record already in a terminal state — so the lane's release was a **no-op**. In the 09:48:20Z sequence the record was **KILLED** (the ladder had just returned `killed:group-dead-after-grace`), which is exactly why the release class was `already-terminal` and not `released`.

### F.5 BEST RECONSTRUCTION OF THE 09:48:20Z EVENT

**PROVEN (from the source + the two log lines):**

1. A bash execution was registered with the guard (tracking id `08485ea5cd1943bfb41cc042103b0dc1`) and its summed RSS crossed the 8,773,462,835 B threshold (or the re-armed threshold above it).
2. The tick detected the breach (`ram_breaches_detected`), the lane claimed it, the PSS confirm ran.
3. The ladder's P0–P7 gates all passed ⇒ `SIGTERM` was delivered to the tracked pgid.
4. After the 250 ms grace, a fresh `/proc` scan found **no member** in that pgid ⇒ the ladder returned `killed:group-dead-after-grace` and skipped the SIGKILL leg.
5. The record was marked `KILLED`; the bash lane then requested release and got `already-terminal`.
6. The 09:50:28Z host-global OOM happened **~2 minutes later**, with 24 python processes at 10,224 MB anon-RSS — a 16-worker fleet.

**INFERRED (not proven):** the memory holders at 09:50:28Z were **not** in the tracked pgid. The most probable mechanism is **(b) a `setsid`-style wrapper** or **(c) an unregistered spawn path**, with the 2-minute gap being the orphaned fleet's continued growth after the tracked group emptied. **I could not determine which** from the retained evidence — the runbook records the same gap for the 2026-10-30 / 2026-11-09 incidents (*"T20 could not re-derive the historical attribution (no retained record for the incident windows)"*, `:72-73`).

**NOT PROVEN, and stated as such:** that the 09:48:20Z kill and the 09:50:28Z OOM are the same population. The log lines are consistent with it but do not establish it. **What IS established, and is sufficient for the fix:** the guard's threshold is 8.17 GiB of an 11.67 GiB host, its accounting is a live-tree accounting, and its kill reaches only one process group.

---

## (g) REGISTRY + ENVELOPE

### G.1 The registry — in-memory only, no durable table

**There is NO database table for live guarded executions.** `ls daemon/migrations/versions/ | grep -i "ram\|guard"` returns **empty**; the migration set is the schema audit trail and contains no ram-guard table. The registry is a **plain in-memory dict**, `daemon/services/ram_guard/guard.py:213-216`:

```python
self._lock      = threading.RLock()
self._registry  : dict[str, SpawnRecord] = {}       # live watches, keyed by tracking_id
self._released  : OrderedDict[str, SpawnRecord]     # recently-released cache, cap 256
self._pending   : list[tuple[str, int]]             # claimed-but-unserviced breaches
```

| Concern | file:line | Behaviour |
|---|---|---|
| **acquire** | `guard.py:298-389` (`register`) | creates the `SpawnRecord`; seeds `ever_members = (pid,)` (`:379`); an unreadable leader identity ⇒ `STATE_REFUSED` / `refused:leader-unreadable` (`:384-387`); an **absent** leader ⇒ **no registration at all** (`:354-355`); a duplicate tracking id overwrites with a WARNING (`:369-376`) |
| **release** | `guard.py:399-424` (`release`) | refuses a **claimed** record (deferred to the lane, `:412-414`); refuses a record whose **group is still live** (`:415-416`); refuses when the scan could not prove emptiness (`:417-420`); `force=True` is the lane's/sweep's own terminal path |
| **liveness sweep** | `guard.py:676-698` | every 25 ticks (`RAM_GUARD_SWEEP_EVERY_TICKS`); **non-lethal** — it never signals; a live-but-unreleased entry is KEPT WATCHING (the safe direction) |
| **released cache** | `guard.py:426-430` | `OrderedDict` capped at `RAM_GUARD_RELEASED_CACHE_MAX = 256` (`:109`) |
| **pending cap** | `guard.py:583-599` | `RAM_GUARD_PENDING_MAX = 2` (`:96`); a previously-claimed record holds at most `PENDING_MAX-1` slots; a pending-full tick is **logged, not counted** |
| **the facade** | `daemon/services/ram_guard/__init__.py:49-86` | `get_ram_guard()` / `set_ram_guard()` / `register()` / `read_verdict()` / `release()`; the module-level `_guard` slot (`:45`) is the composition-root handle |

**⇒ THERE IS NO FLEET-WIDE ACCOUNTING ANYWHERE.** The registry holds per-spawn records; each carries its **own** `ceiling_bytes` (`guard.py:336`, `:364`), each defaulted to the single resolved guard ceiling. **Nothing anywhere sums, compares, or reserves.**

**On daemon restart:** the registry is process memory — it is **gone**. A restart therefore (a) loses every watch, (b) re-derives the ceiling from the *current* `MemTotal` (unchanged, since `MemTotal` is static — the boot snapshot's real flaw is that it reads the wrong field, not that it is cached), and (c) leaves any surviving children **completely unguarded**. The orphan-across-restart class is real and documented (`docs/runbooks/ram-guard-and-unit-bounds.md:67-70`: *"children of a dead daemon incarnation"*).

### G.2 The typed envelope — where it is built and its full schema

**One producer, two surfaces** (`daemon/services/ram_guard/errors.py:10-11`).

| What | file:line |
|---|---|
| the code constant | `daemon/services/ram_guard/errors.py:88` — `RAM_LIMIT_EXCEEDED_CODE = "ram_limit_exceeded"` (identical to `EventKind.RAM_LIMIT_EXCEEDED`) |
| the surface map | `errors.py:93-96` — `{"bash": "bash.exec", "proc": "proc.exec"}` |
| the message clause | `errors.py:100-112` — FIXED TEXT, numeric interpolation only (threshold MiB, limit MiB); **no argv, no env, no stdout, no secret ids, no per-member lists, no host paths** (the negative space, `errors.py:19-27`) |
| **the payload builder** | `errors.py:139-182` (`build_ram_envelope_payload`) — one `dict` literal, key order asserted against `ENVELOPE_KEYS` at `:181` |
| the bash surface | `errors.py:185-210` (`format_ram_envelope`) — `json.dumps(payload)`; **the bash lane returns this string as the tool's whole return value** |
| the proc surface | `errors.py:293-353` (`format_ram_proc_lines`) — additive lines appended to the `proc_status` block: `ram_breach: …` (prefix `errors.py:247`), `ram_killed: true` (`:250`), `ram_kill_refused: {reason}` (`:254`), `ram_breach_observed: true` (`:255`), `ram_observed_peak_bytes: {peak_bytes}` (`:260`); the curated key subset is `PROC_BREACH_KEYS` (`errors.py:272-282`) — 9 keys |
| the event payload | `errors.py:213-245` — `EVENT_PAYLOAD_KEYS = ENVELOPE_KEYS + EVENT_ONLY_KEYS` (`:75-82`); the four event-only keys are `trigger`, `state`, `tracking_id`, `breach_at` |
| the heartbeat | `daemon/services/ram_guard/guard.py:271-294` — **11 fields**, order asserted at `:293`; served by `GET /api/resources/ram-guard` (`daemon/routers/resources.py:1461`) |
| the counters | `daemon/services/ram_guard/guard.py:112-131` — **16 ordered keys**; `counters_snapshot()` at `:266-269` |

**The full envelope schema — exactly 25 keys, in order** (`errors.py:42-68`):

```
 1 ok                       14 pgid                  (pid, pgid)
 2 code                    15 tree_complete
 3 surface                 16 members_total
 4 reason                  17 members_killable
 5 limit_bytes             18 members_unreachable
 6 rearm_threshold_bytes   19 grace_ms
 7 observed_peak_bytes     20 killed_at
 8 peak_is_lower_bound     21 ram_breach_observed
 9 poll_interval_ms        22 coincident_timeout
10 metric                  23 timeout_seconds
11 trigger_metric          24 message
12 confirmed_pss_bytes
13 under_report_bound_bytes
```

**Notably ABSENT from the envelope (and this is the gap the fix must close):** there is **no fleet budget, no reserved/remaining bytes, no lane identity, no instance/job identity, and no cgroup/unit name.** The envelope describes *one execution's* local numbers; it says nothing about the host-wide state that actually killed the box.

### G.3 Where the surfaces return it to the agent

* **bash**: the envelope JSON string **is** the tool's return value (`daemon/tools/bash.py` — the `format_ram_envelope` call site in the tool's return path, after `_await_ram_verdict` at `:1699` and the release sequence at `:1192-1224`).
* **proc**: the verdict is **query-only** — `proc_run` returns a handle long before a breach can exist; the agent sees the RAM verdict only via `proc_status` (`daemon/tools/proc_tools.py:1402-1410`, `:1454`). The daemon's own runbook flags this as honesty item 12 (`docs/runbooks/ram-guard-and-unit-bounds.md:256`).

### G.4 The tests that pin the envelope and the guard

**Unit / router tests** (all under `tests/`):

```
tests/unit/services/test_ram_guard_ceiling.py            ← the ceiling derivation (c)
tests/unit/services/test_ram_guard_tree_reader.py        ← scan_proc, resolve_members, RSS/PSS readers
tests/unit/services/test_ram_guard_verdict.py            ← SpawnRecord, breach predicate, re-arm
tests/unit/services/test_ram_guard_ladder.py             ← P0–P8, the reason set, the grace
tests/unit/services/test_ram_guard_guard.py              ← the two threads, the registry, the counters
tests/unit/services/test_ram_guard_phase6.py             ← tick-path honesty
tests/unit/services/test_ram_guard_errors.py             ← THE ENVELOPE (key set + order)
tests/unit/services/test_ram_guard_events.py             ← the event payload allow-list
tests/unit/services/test_ram_guard_interactions.py       ← lane↔guard interactions
tests/unit/services/test_ram_guard_platform_gate.py      ← the platform registration seam
tests/unit/services/test_ram_guard_breachless_refusal.py ← refuse-on-no-evidence
tests/unit/services/ram_guard_fixtures.py                ← shared fixtures
tests/unit/test_ram_guard_config.py                     ← the four knobs + the master switch
tests/unit/routers/test_resources_ram_guard.py          ← the 11-field heartbeat endpoint
```

**Real-process tool tests** (they spawn actual ballooning trees):

```
tests/tools/test_bash_ram_guard.py        ← the bash envelope + real tree kills
tests/tools/test_proc_ram_guard.py        ← the proc surface
tests/tools/test_ram_guard_fairness.py    ← the RSS-over/PSS-under fork tree (must NOT be killed)
```

**Helpers / packs**:

```
tests/helpers/ram_guard_harness.py        ← the real-tree harness
tests/helpers/ram_guard_fence.py          ← the T2 fence helper (env scrub)
tests/packs/ram_guard_phase6_mutation_matrix.py  ← 19 executable mutation legs M1–M19
```

**The registered pack rows** live in **`.agents/tester/PACKS.md`** (the repo has no `test/packs/PACKS.md`): the fence line at **`:5966`** and the seven ram-guard rows at **`:5970-5977`** — `ram_guard_substrate_unit`, `ram_guard_runtime_unit`, `ram_guard_config_router_unit`, `ram_guard_bash_real`, `ram_guard_proc_real`, `ram_guard_fairness_real`, `ram_guard_mutation_matrix`, `ram_guard_regression_dualside`. All last executed **2026-11-12 @ `2f531319b`**.

**The frozen contract surfaces a new fix must not silently break:**
* the envelope key set is **order-asserted** at `errors.py:181` ⇒ any added key breaks that assertion ⇒ the key set must be extended **deliberately** (and the pins updated);
* the reason code set is **frozen at 15 codes** (`daemon/services/ram_guard/ladder.py:73-88`, *"the 15-code set (§15 B4)"*) ⇒ a cgroup-kill reason is a **contract change**;
* the heartbeat is **11 fields, order-asserted** (`guard.py:293`);
* the counters are an **exact ordered 16-key set** (`guard.py:112-131`) — pinned by `test_ram_guard_phase6.py::test_counter_set_is_the_exact_ordered_set`;
* the mutation pack plants/asserts specific source strings in `ceiling.py`, `guard.py`, `verdict.py`, `ladder.py` (`tests/packs/ram_guard_phase6_mutation_matrix.py:76-167`) ⇒ **edits to those four files will make mutation legs fail to plant** and must be re-cut.

---

# (C) CONTAINMENT FEASIBILITY EVIDENCE — probes 1-5 (verbatim)

All probes were run from a **daemon-child shell** (this shell's own cgroup is `0::/system.slice/ensemble-main.service` — i.e. it IS a child of the daemon unit, exactly the context the tool lanes run in). Every probe is a `true`/tiny allocation that exits immediately; no unit file, no drop-in, and no unit state was modified.

## Probe 1 — identity

```
$ id -u; id -un
1000
nea
$ systemctl --version | head -1
systemd 255 (255.4-1ubuntu8.18)
$ stat -fc %T /sys/fs/cgroup
cgroup2fs
$ nproc
16
$ grep -E '^(MemTotal|MemAvailable|MemFree|SwapTotal|SwapFree):' /proc/meminfo
MemTotal:       12239764 kB
MemFree:        3920840 kB
MemAvailable:   10379956 kB
SwapTotal:      8388604 kB
SwapFree:       7758640 kB
$ command -v systemd-run
/usr/bin/systemd-run
exit=0
```

**Findings:** the daemon runs as **uid 1000 (`nea`) — NOT root**. systemd **255.4**. **cgroup v2 unified** (`cgroup2fs`). 16 cores. `systemd-run` **IS on PATH** — *this reconciles the 2026-10-31 note* ("systemd-run unavailable in a daemon-child shell"): that smoke ran with a **scrubbed environment**, and this probe shows the binary is present and reachable at `/usr/bin/systemd-run` from a daemon-child shell.

## Probe 2 — transient scope / transient unit from a daemon-child shell

### 2a / 2b / 2c — the three requested probes

```
$ systemd-run --scope --quiet true
exit=0
                      ← no stdout, no stderr

$ systemd-run --user --scope --quiet true
Failed to connect to bus: No medium found
exit=1

$ systemd-run --scope -p MemoryMax=64M -p MemorySwapMax=0 --quiet true
exit=0
                      ← no stdout, no stderr
```

**Findings:** the **system** bus scope path **works** and is **silent**; the **user** bus is unavailable on this host (**no user D-Bus** — `Failed to connect to bus: No medium found`). `MemoryMax=64M` + `MemorySwapMax=0` were accepted without complaint.

### 2d — proving membership + the applied limit

```
$ systemd-run --scope --quiet sh -c 'cat /proc/self/cgroup; cat /sys/fs/cgroup$(cut -d: -f3 /proc/self/cgroup)/memory.max'
0::/system.slice/run-u4056.scope
max
exit=0

$ systemd-run --scope -p MemoryMax=64M -p MemorySwapMax=0 --quiet sh -c 'cat /proc/self/cgroup; cat /sys/fs/cgroup$(cut -d: -f3 /proc/self/cgroup)/memory.max; cat /sys/fs/cgroup$(cut -d: -f3 /proc/self/cgroup)/memory.swap.max'
0::/system.slice/run-u4057.scope
67108864
0
exit=0
```

**Findings:** the scope's cgroup is `/system.slice/run-uNNNN.scope` — a **SIBLING of the daemon unit's cgroup, NOT a child**. The applied `memory.max` is exactly `67108864` and `memory.swap.max` is `0`. ⇒ **the execution's memory is NOT charged to the daemon unit's cgroup**, and **an OOM kill inside the scope cannot set the daemon unit's `OOMPolicy`**.

### 2e-2h — transient SERVICE, identity pinning, and the CONTAINMENT PROOF

```
$ systemd-run --unit=probe-ramguard-$$ --wait --collect -p MemoryMax=64M -p MemorySwapMax=0 --property=Restart=no -- sh -c '…'
Running as unit: probe-ramguard-3596947.service; invocation ID: 90e3df6fab1c4598abd18a4a536746b6
Finished with result: success
Main processes terminated with: code=exited/status=0
Service runtime: 36ms
Memory peak: 292.0K
exit=0

$ systemd-run --unit=probe-ramguard2-$$ --wait --collect --pipe -p MemoryMax=64M -p MemorySwapMax=0 --property=Restart=no -- sh -c '…'
Running as unit: probe-ramguard2-3597073.service
cgroup: 0::/system.slice/probe-ramguard2-3597073.service
memory.max: 67108864
swap.max: 0
uid: 0 root                      ← ★ the SYSTEM bus defaults to ROOT
exit=0

$ systemd-run --unit=probe-ramguard3-$$ --wait --collect --pipe --uid=1000 --gid=1000 -p MemoryMax=64M -p MemorySwapMax=0 --property=Restart=no -- sh -c '…'
Running as unit: probe-ramguard3-3597065.service
cgroup: 0::/system.slice/probe-ramguard3-3597065.service
memory.max: 67108864
uid: 1000 nea                   ← ★ pinned to our uid
exit=0
```

**Findings:** a transient **SERVICE** is creatable by uid 1000 **with no polkit prompt**; the cap is applied; and — critically — **the system bus runs the payload as ROOT by default**, so `--uid=<euid> --gid=<egid>` is **mandatory** for an agent-facing path. The daemon's existing `build_service_argv` already implements exactly this pinning (`daemon/tools/upgrade_journal.py:6066-6080`).

### 2h — ★ THE CONTAINMENT PROOF ★

```
$ systemd-run --unit=probe-ramguard5-$$ --wait --collect --pipe --uid=1000 --gid=1000 \
    -p MemoryMax=64M -p MemorySwapMax=0 --property=Restart=no \
    -- python3 -c "<allocate 400 MiB bytearray, touch every page>"
Running as unit: probe-ramguard5-3597241.service
Finished with result: oom-kill
Main processes terminated with: code=killed/status=KILL
Service runtime: 197ms
CPU time consumed: 192ms
Memory peak: 64.0M
Memory swap peak: 0B
exit=1
```

**This is the decisive datum.** A 400 MiB allocation against a 64 MiB cap:
* the kernel's **cgroup** OOM killer fired (`oom-kill`), **not** the global one;
* `Memory peak: 64.0M` ⇒ **the cap held exactly**;
* the run took **197 ms** end-to-end (no sampling lag whatsoever);
* **the host survived** — no other process was touched, and the unit's cgroup was cleaned up (probe 2k confirms no residue).

### 2i / 2j / 2k — fleet containment and the `memory.oom.group` limitation

```
$ systemd-run … --property=MemoryOOMGroup=yes …
Unknown assignment: MemoryOOMGroup=yes
exit=1

$ strings /usr/lib/systemd/systemd | grep -i MemoryOOMGroup
        (empty  ⇒  NOT supported by this systemd 255.4 build)
```

```
$ systemd-run --unit=probe-ramguard8-$$ --wait --collect --pipe --uid=1000 --gid=1000 \
    --property=MemoryMax=128M --property=MemorySwapMax=0 --property=Restart=no \
    -- sh -c 'echo "oom.group=$(cat …/memory.oom.group)"; sleep 30 & sleep 30 & sleep 30 & python3 -c "<alloc 400MiB>"; …'
Running as unit: probe-ramguard8-3597477.service
oom.group=0
Finished with result: oom-kill
Main processes terminated with: code=killed/status=TERM
Service runtime: 323ms
Memory peak: 128.0M
exit=1
$ ls -d /sys/fs/cgroup/system.slice/probe-ramguard8-3597477.service
ls: cannot access '…': No such file or directory
```

**Findings:** `MemoryOOMGroup=` is **unavailable on this systemd build** (`memory.oom.group` stays `0`) ⇒ the kernel kills the **offending process** first, and **systemd then tears down the rest of the unit** (`status=TERM` for the main process = systemd's service teardown). The **whole execution is still contained**, and the unit's cgroup is **removed** afterwards (no residue). ⇒ *Option A does not need `MemoryOOMGroup`; it needs the unit to be torn down, which systemd does.*

### Overhead

```
$ 5× plain `true`                                  → 2 ms total
$ 5× `systemd-run --scope --quiet true`             → 215 ms total
```

⇒ **≈ 43 ms per transient-unit creation.** (The transient-SERVICE path adds the `--wait` client handshake and is of the same order.) Against a bash/proc command budget of 600–1200 s this is ~0.005 % — but it is **~43 ms more per call** than today's zero-cost `start_new_session=True`.

## Probe 3 — precedent in the daemon

**`systemd-run` IS used by the daemon today**, in `daemon/tools/upgrade_journal.py`:

| What | file:line |
|---|---|
| the Option-D design note (transient SERVICE, not scope, and **why**) | `daemon/tools/upgrade_journal.py:5726-5760` |
| the argv builder | `daemon/tools/upgrade_journal.py:6008-6092` (`build_service_argv`) |
| the capability detector | `daemon/tools/upgrade_journal.py:5884-5963` (`_service_detect_real`) |
| the loud-refusal exception | `daemon/tools/upgrade_journal.py:6094-6110` (`ExecutorSystemdUnavailable`) |
| the `Popen` of the `--wait` client | `daemon/tools/upgrade_journal.py:6367-6376` |
| the legacy `setsid` fallback | `daemon/tools/upgrade_journal.py:6479-6489` |
| the systemd-version probe | `daemon/tools/upgrade_journal.py:5691-5715` (`systemd_version_cached`) |

**The argv shape** (`upgrade_journal.py:6059-6092`):

```
systemd-run [--user] --unit=<unit> --wait --collect
            [--uid=<euid> --gid=<egid>]        ← only when bus=system and euid≠0
            --property=Restart=no
            --property=StandardOutput=append:<log>
            --property=StandardError=append:<log>
            --setenv=K=V ... -- <inner argv>
```

**The detector** (`upgrade_journal.py:5915-5949`) already: checks `/run/systemd/system` (PID1), checks `shutil.which("systemd-run")`, then **probes both buses** (`--user` first, then the system bus) with a real transient-unit start, and returns `("service", bus, "")` / `("legacy", …)` / `("unavailable", …)`. **On this host that detector would return `("service", "system", "")`** — the `--user` probe fails ("No medium found") and the system-bus probe succeeds (probe 2e).

**Ruling R6 (`upgrade_journal.py:5757-5760`, `:6094-6110`):** *"FAILURE = LOUD REFUSAL, NEVER a silent setsid fallback: a unit-managed host where the transient start is unavailable … must refuse loudly."* — the precedent this fix should follow.

**★ The precedent also carries the crucial negative lesson** (`upgrade_journal.py:5731-5741`): the transient **SCOPE** was tried and abandoned —

> *"`--scope` shares the CALLER's session/pgroup, so a ceremony launched through an agent bash tool stayed registrable in BashProcessRegistry — the 2026-10-07 v0.18.0 chain killed the 09:28 ceremony exactly that way (the daemon's own graceful stop swept the ceremony's pgroup)."*

and the SERVICE was adopted because —

> *"The unit has NEITHER the daemon's pgid lineage NOR its cgroup: unreachable by BashProcessRegistry.cleanup_all (killpg is pgroup-scoped; the payload is a child of systemd, not of any tracked group) AND by KillMode=mixed straggler sweeps of the daemon's unit (sibling unit, own cgroup)."*

⇒ **Use the transient SERVICE, not the scope.** Probe 2d shows the scope's *cgroup* is a sibling (good), but its **pgid is inherited from the caller** (bad — the BashProcessRegistry killpg sweep would still reach it).

## Probe 4 — the DIRECT sub-cgroup route (no systemd)

```
$ cat /proc/self/cgroup
0::/system.slice/ensemble-main.service

$ grep -E ' /sys/fs/cgroup ' /proc/mounts
cgroup2 /sys/fs/cgroup cgroup2 rw,nosuid,nodev,noexec,relatime,nsdelegate,memory_recursiveprot 0 0

$ ls -ld /sys/fs/cgroup /sys/fs/cgroup/system.slice /sys/fs/cgroup/system.slice/ensemble-main.service
dr-xr-xr-x 12 root root 0 Nov 23 16:39 /sys/fs/cgroup
drwxr-xr-x 36 root root 0 Dec  8 03:00 /sys/fs/cgroup/system.slice
drwxr-xr-x  2 root root 0 Dec  8 01:32 /sys/fs/cgroup/system.slice/ensemble-main.service

$ ls -l /sys/fs/cgroup/system.slice/ensemble-main.service/memory.max
-rw-r--r-- 1 root root 0 Dec  8 02:58 /sys/fs/cgroup/system.slice/ensemble-main.service/memory.max

$ cat /sys/fs/cgroup/system.slice/ensemble-main.service/memory.max
max
$ cat /sys/fs/cgroup/system.slice/ensemble-main.service/memory.current
4558340096
$ cat /sys/fs/cgroup/system.slice/ensemble-main.service/memory.oom.group
0
$ cat /sys/fs/cgroup/system.slice/ensemble-main.service/cgroup.controllers
memory pids
$ cat /sys/fs/cgroup/system.slice/ensemble-main.service/cgroup.subtree_control
        (EMPTY)
$ cat /sys/fs/cgroup/system.slice/ensemble-main.service/cgroup.type
domain

$ mkdir /sys/fs/cgroup/system.slice/ensemble-main.service/probe-tmp-$$
mkdir: cannot create directory '/sys/fs/cgroup/system.slice/ensemble-main.service/probe-tmp-3595196': Permission denied
mkdir exit=1
$ ls -d /sys/fs/cgroup/system.slice/ensemble-main.service/probe-tmp-*
ls: cannot access '/sys/fs/cgroup/system.slice/ensemble-main.service/probe-tmp-*': No such file or directory
```

**Findings — the direct route is NOT available to the daemon's uid:**

1. The cgroup filesystem is mounted **rw**, but **every directory is root-owned `0755`** and the daemon is uid 1000 ⇒ **`mkdir` is `Permission denied`**. Only root (i.e. **systemd**) can create a child cgroup.
2. Even as root it would not work as-is: the unit's **`cgroup.subtree_control` is EMPTY** ⇒ the `memory` controller is **not enabled for the unit's children**, so a child cgroup could not carry a `memory.max` at all. Enabling it would additionally require the unit's own processes to be moved out (the cgroup-v2 "no internal process" constraint for a domain cgroup with `subtree_control`).
3. The unit's `memory.max` is `max` ⇒ **no cap today** ⇒ this is also the direct confirmation of the ceiling's `derived-meminfo` source (§C.1).
4. The mount is **`nsdelegate`** ⇒ the daemon's cgroup-namespace root is the unit's cgroup, which is why only `systemd` (outside that namespace) can place a sibling scope/service beside it.

⇒ **The only viable kernel-containment route for the daemon's uid is to ask systemd for a transient unit.** That is exactly what the daemon already does elsewhere (§ probe 3).

## Probe 5 — how the bash tool spawns, and the child's pgid/sid

**`daemon/tools/bash.py:1402-1524`:**

```python
subproc_kwargs: dict = {}
if sys.platform != "win32":
    subproc_kwargs["start_new_session"] = True          # ← bash.py:1418
…
if isinstance(command, list):
    proc = await asyncio.create_subprocess_exec(*command, …, **subproc_kwargs)   # ← :1506
else:
    proc = await asyncio.create_subprocess_shell(command, …, **subproc_kwargs)   # ← :1516
```

**`daemon/tools/proc_tools.py:1703-1739`** is identical (`start_new_session = True` at `:1710`).

**Consequences (proved by the kernel's POSIX semantics, consistent with the code's own comments at `bash.py:1403-1405` and `:1545`):**

* `start_new_session=True` ⇒ the child calls `setsid()` ⇒ it becomes a **session leader AND a process-group leader**: its **pgid == its own pid**, and its **sid == its own pid**. The daemon captures the pgid with a single `os.getpgid(proc.pid)` right after the spawn (`bash.py:1543-1545`, `proc_tools.py:1762-1767`), falling back to `proc.pid` — **the pgid is captured EAGERLY, never re-derived** (the TOCTOU the code comments call out).
* **Every descendant inherits that pgid and sid** — unless it calls `setsid`/`setpgid` itself.
* **The `bash.exec` lane's tracking id is the pgid** — so the guard's kill is `killpg(pgid)` = "kill the whole session", which is the right blast radius for a *tree* and the wrong blast radius for an *orphan* (§F.2).

---

# (D) DESIGN RECOMMENDATION

## D.1 OPTION A — per-execution transient unit with a kernel-enforced `MemoryMax`

### A.1 The shape

**Use a transient systemd SERVICE per execution — NOT a scope.** The daemon's own precedent (`daemon/tools/upgrade_journal.py:5726-5760`) records precisely why the scope was abandoned and the service adopted:

* a scope **inherits the caller's session and pgid** ⇒ the payload stays reachable by the daemon's `killpg` sweeps ⇒ *not* contained;
* a service has **neither the daemon's pgid lineage nor its cgroup** ⇒ the payload is a child of systemd, in its own cgroup, unreachable by `BashProcessRegistry.cleanup_all` and by the unit's `KillMode` straggler sweep.

**Launch (reusing the proven builder, not a new one):**

```
systemd-run
    --unit=ens-ramguard-<instance_id>-<tracking_id>
    --wait --collect
    --uid=<os.geteuid()> --gid=<os.getegid()>          ← MANDATORY: the system bus defaults to ROOT (probe 2f)
    --property=MemoryMax=<ceil_exec_bytes>
    --property=MemorySwapMax=0                          ← no swap escape (probe 2d: swap.max = 0 honoured)
    --property=Restart=no                               ← the upgrade lane's load-bearing ruling R1
    --property=StandardOutput=append:<stdout_file>
    --property=StandardError=append:<stderr_file>       ← the bash lane already captures to temp FILES
    --setenv=ENSEMBLE_BASH_TRACKING_ID=<tracking_id> …  ← R3: a transient service inherits the MANAGER's env, not the caller's
    -- <argv>
```

This is `build_service_argv`'s exact shape (`upgrade_journal.py:6059-6092`); the fix should **extract and reuse** that builder (or its `_service_detect_real` detector) rather than re-implement it. **Capability detection**: reuse `_service_detect_real` (`upgrade_journal.py:5884-5963`) — it already probes both buses and returns `("service", bus, "")` / `("legacy", …)` / `("unavailable", …)`.

### A.2 How the guard tracks and kills the scope/unit

* **Unit name ↔ tracking id:** embed the tracking id in the unit name (`ens-ramguard-<instance_id>-<tracking_id>`). The record stores `unit_name`; the guard maps a unit back to a record by name, and the daemon's shutdown sweep can `systemctl stop 'ens-ramguard-*'` (a **new** sweep, analogous to the bash reaper's shutdown lane `daemon/services/bash_spawn_reaper.py:1468-1510`).
* **Kill path:** the guard does **not** need to `killpg` at all under Option A — but it must still be able to kill a runaway *before* the kernel does. Two mechanisms, in order:
  1. **Kernel (primary):** the cgroup's `memory.max` ⇒ the kernel's **cgroup** OOM killer fires inside the unit ⇒ only that unit's processes die. Probe 2h: 197 ms, `Memory peak: 64.0M`, host survived.
  2. **Userspace (secondary, for a hung-but-not-allocating child):** `systemctl kill --signal=KILL <unit>` — this kills the whole unit's cgroup, which the `killpg` path cannot do for escapees.
* **Mapping the OOM to the envelope:** the daemon observes the unit's terminal state. Authoritative signals:
  * `systemd-run --wait` exits **non-zero** when the unit fails (probe 2h: `exit=1`);
  * `systemctl show <unit> -p Result` ⇒ **`Result=oom-kill`** (probe 2h printed `Finished with result: oom-kill`);
  * `systemctl show <unit> -p ExecMainCode -p ExecMainStatus` ⇒ `code=killed/status=KILL` (SIGKILL from the cgroup OOM killer);
  * the unit's cgroup `memory.events` ⇒ `oom_kill <N>` and `max <N>`; `memory.peak` ⇒ the observed peak.
  ⇒ **`Result=oom-kill` is the discriminator**; `memory.events`'s `oom_kill` counter is the corroborator; `memory.peak` supplies `observed_peak_bytes` for free (no sampling needed!).
* **The envelope's reason code:** `reason="killed:cgroup-memory-max"` — a **NEW code**. The reason set is frozen at 15 (`ladder.py:73-88`) ⇒ this is a **contract change** that must be extended deliberately (the `REASON_*` constants, `is_transient_refusal`, `is_permanent_refusal`, `refusal_bucket`, and the pinned sets in the tests).

### A.3 Overhead, privileges, availability

| Dimension | Finding | Evidence |
|---|---|---|
| **per-call overhead** | **≈ 43 ms** per transient-unit creation (scope path, measured). The service path adds the `--wait` handshake — same order. Against a 600–1200 s command budget this is ~0.005 %, but it is **43 ms more per call** than today. | probe 2 (215 ms / 5 calls) |
| **privileges** | The daemon needs **no new privilege**: uid 1000 created a transient unit with **no polkit prompt**. BUT the daemon must **pin `--uid`/`--gid`** — the system bus otherwise runs the payload as **ROOT** (probe 2f). | probes 2e/2f/2g |
| **availability** | Available on this host (systemd 255.4, cgroup v2, `systemd-run` on PATH). **The user bus is NOT available** (no user D-Bus) ⇒ the implementation must use the **system** bus and the `--uid/--gid` pinning. The daemon's existing detector already handles both. | probes 2b, 2e |
| **kill containment** | A child OOM-kill inside the unit **cannot** trigger the daemon unit's `OOMPolicy` — the unit's cgroup is a **sibling** of the daemon unit's, and the daemon unit's `memory.max` is `max` (unlimited). | probes 2d, 4 |
| **residue** | The unit's cgroup is **removed** after the run (`--collect`); probe 2k confirmed no leftover directory. | probe 2k |
| **★ the escape hole** | An agent command that itself runs `systemd-run --scope` **moves out of the capped cgroup into a sibling scope** ⇒ it escapes the cap. This MUST be refused at the command-parse layer while containment is active. | probe 2d + §D.2 hole 1 |
| **the survivability trade-off** | Under Option A the payload is **no longer** in the daemon's pgid ⇒ the daemon's graceful-stop `killpg` sweep **no longer reaches it**. That is the POINT (containment), but it is a behaviour change: the daemon's stop no longer kills in-flight bash work. The unit-name sweep (`systemctl stop 'ens-ramguard-*'`) must be built to compensate. | `upgrade_journal.py:5731-5741` (the same trade-off, already reasoned there) |

### A.4 The failure / fallback path when a transient unit is unavailable

Per ruling **R6** (`upgrade_journal.py:5757-5760`): **never a silent downgrade.** Concretely:

* Detection returns `("legacy", …)` (no systemd PID1) or `("unavailable", …)` (systemd present but transient units unavailable) ⇒ the tool lane **does not spawn the command through systemd**. It falls back to **Option B (the hardened sampling guard)** — the *existing* mechanism, with the *new* lower ceiling and the *new* fleet budget — and stamps the envelope with `containment="sampling-only"` plus **one loud warning**. It does **not** fall back to "no guard at all".
* A host without systemd is the only case where the ceiling remains sampling-only; the budget ledger still applies (it is pure Python).

## D.2 OPTION B — hardened process-group tracking (the always-on second line)

**The union, computed per tick:**

```
members(exec) = tracked_pgid(pgid == record.pgid)
             ∪ tracked_sid(sid  == record.sid)                ← NEW: session relation
             ∪ env_stamped(pids whose /proc/<pid>/environ carries ENSEMBLE_EXEC_TRACKING_ID=<id>)   ← NEW: the marker
             ∪ ppid_closure(descendants of every member, depth ≤ 32)   ← EXISTING
```

* **The env marker already exists** in both lanes — `ENSEMBLE_BASH_TRACKING_ID` (`daemon/services/ram_guard/ladder.py:50`, stamped at `daemon/tools/bash.py:1490`) and `ENSEMBLE_PROC_TRACKING_ID` (`ladder.py:56`, stamped via `daemon/tools/proc_tools.py:934-960`). The reaper already reads `/proc/<pid>/environ` for exactly this purpose (`daemon/services/bash_spawn_reaper.py:531-610`). **The marker is the cheap, robust half of the fix.**
* **RSS summed over the union**, not over the group alone.
* **Kill the union:** `killpg(pgid, …)` ∪ `killpg(sid, …)` ∪ `kill(pid, …)` for each env-stamped/closure member — with the existing P5 recycle check (leader start-time identity, `ladder.py:271-295`) applied per member, and the existing P6 ownership check (`ladder.py:378-445`) as the per-member authorisation.

**Residual escapes (Option B cannot close these):**

| Escape | Why it survives |
|---|---|
| `env -i` / `exec -c` | the child clears its environment ⇒ the env stamp is gone ⇒ invisible to the marker relation |
| double-fork + re-parent to init | the ppid closure breaks at the re-parent edge; if the child also `setsid`s it is in neither pgid nor sid |
| `unshare --pid` | a new PID namespace ⇒ the host's `/proc` does not show the processes at all |
| a process that `setpgid`s into a **fresh pgid** before the guard ever observed it | it is never in the group relation, and if its parent dies the closure breaks too |
| a group larger than 256 members / deeper than 32 | the closure bounds (`tree_reader.py:72-73`) truncate ⇒ `closure_truncated` ⇒ `tree_complete=False` |

**Per-poll cost:** the guard ticks at 1 Hz and **already scans all of `/proc`** once per tick (`guard.py:493`, `scan_proc` ≈ 11.3 ms per the CHANGELOG's measured figure). The **extra** cost of Option B is reading `/proc/<pid>/environ` — one open+read per candidate pid. Mitigation: read `environ` **only** for pids that are *not* already covered by the pgid/sid/closure relations (i.e. the candidates), and cap the candidate set. A naive "read environ for every pid" would add ~10-20 ms per tick on a 700-process host.

## D.3 THE RECOMMENDED HYBRID — and why

**RECOMMENDED: A as the primary containment, B as the always-on second line, with a new `MemAvailable`-derived ceiling and a fleet-wide budget on top of both.**

| | Option A alone | Option B alone | **HYBRID (recommended)** |
|---|---|---|---|
| Enforcement | **kernel** (exact, zero lag) | sampling (1 Hz, 0.3–1.5 s lag) | kernel primary, sampling backstop |
| Worst-case overshoot | **0 B** (the cap is the cap) | 0.52–1.40 GiB at the measured R | 0 B when A is available |
| Can the guard ever win against a 10 GiB ramp? | **yes** — the cap fires at the ceiling, in ~200 ms | **no** — the trigger is 8.17 GiB of an 11.67 GiB host | **yes** |
| Kill confinement | the unit's cgroup only | the tracked process group | both |
| Triggers the daemon unit's `OOMPolicy`? | **no** (sibling cgroup) | no (same unit) | no |
| Coverage of escapees (setsid/orphan) | **yes** — the kernel knows every process in the cgroup | partial (marker + closure, with the residuals above) | **yes** |
| Dependency | systemd + transient-unit authority | none (pure `/proc`) | systemd **plus** a pure-`/proc` fallback |
| Per-call overhead | **+43 ms** | ~0 (a few ms per tick) | +43 ms |
| New privilege | none, **but `--uid/--gid` pinning is mandatory** | none | none |
| Availability on this host | **proven** (probe 2e) | proven | both |

**Why the hybrid, in one paragraph:** Option A is the only mechanism that makes the guard *win* the race (probe 2h: a 400 MiB overrun against a 64 MiB cap died in 197 ms with the cap held exactly and the host untouched) — but it depends on the host granting transient-unit authority, and it cannot cover the spawn paths that never go through the tool lanes (§D.2). Option B is host-independent and already has the ownership-stamp machinery, but its sampling lag is exactly what lost the 09:50:28Z race. Together: **A prevents the host from dying (kernel-enforced, confined), B keeps the accounting honest and covers the paths A cannot reach, and the new ceiling + fleet budget make both act *before* the host is at risk instead of *at* it.**

**The trade-offs the Emperor asked for, stated plainly:**

1. **Privileges the daemon user needs:** *none new.* uid 1000 already creates transient units on this host without a polkit prompt. The one hard requirement is that the launcher **pins `--uid=<euid> --gid=<egid>`** — the system bus defaults to ROOT (probe 2f) and an agent-facing path must never run as root.
2. **Availability of transient scopes for this service type:** the **system** bus works; the **user** bus does **not** (no user D-Bus on this host — probe 2b). A `--user`-only implementation would be dead on arrival here; the implementation must use the system bus + uid/gid pinning, exactly as `build_service_argv` already does.
3. **Per-call overhead:** **≈ 43 ms** per execution (measured on the scope path). Acceptable for 600–1200 s commands; it must be amortised for short-lived calls — consider a **scope-per-lane** or **scope-per-instance** variant (one unit per instance rather than per command) if the measured overhead ever matters.

## D.4 CEILING DERIVATION PROPOSAL

**Today:** `max(64 MiB, int(0.7 × MemTotal_bytes))`, resolved once at boot.

**Proposal — derive from `MemAvailable` AT SPAWN:**

```
MemAvailable_at_spawn  = <fresh /proc/meminfo> "MemAvailable:"  (bytes)

ceil_exec = clamp(
    HARD_CAP_BYTES,                                    # 4 GiB  = 4_294_967_296
    FLOOR_BYTES,                                       # 256 MiB=   268_435_456
    int(FRACTION × MemAvailable_at_spawn)              # FRACTION = 0.50
)
```

* **`MemAvailable` is the right input**: it is the kernel's own answer to "how much can I still allocate before reclaim starts hurting" — it already accounts for page cache and reclaimable slab. `MemTotal` does not.
* **Re-derived AT SPAWN, not at boot** — this deliberately reverses `ceiling.py:30-31` ("ONE boot-time snapshot"). The per-spawn value is **already plumbed**: `register(ceiling_bytes=…)` exists (`guard.py:308`, `:336`, `:364`) and the bash lane already passes `ram_ceiling_bytes` (`daemon/tools/bash.py:1569`). Only the *derivation* moves.
* **`MemTotal` is retained** as a secondary bound: `ceil_exec = min(ceil_exec, int(0.35 × MemTotal))` — so on a 200 GiB host the ceiling can never exceed 70 GiB, preserving USER RULING #1's "never constrain legitimate heavy work" intent on large hosts. *(Proposed; the 0.35 fraction is a starting value for operator review.)*

### VALIDATION against the measured data (this host: `MemTotal` 11.673 GiB)

| `MemAvailable` at spawn | derived | after clamp | **-n 4 sweep** typical 1.2 GiB | **-n 4 sweep** worst 4 × 770 MB ≈ 3.1 GiB | **16-worker fleet** 10–12 GiB |
|---|---|---|---|---|---|
| 9.62 GiB (measured idle: 10,085,760 kB) | 4.81 GiB | **4.00 GiB** | ✅ fits | ✅ **fits** (3.08 < 4.00) | ✅ **BLOCKED at 4.00 GiB** |
| 7.5 GiB | 3.75 GiB | 3.75 GiB | ✅ fits | ✅ fits | ✅ BLOCKED |
| 5.0 GiB (busy) | 2.50 GiB | 2.50 GiB | ✅ fits | ⚠️ refused (3.1 > 2.50) — acceptable: the host is already loaded | ✅ BLOCKED |
| 3.0 GiB | 1.50 GiB | 1.50 GiB | ✅ fits | ⚠️ refused | ✅ BLOCKED |
| 0.5 GiB | 0.25 GiB | 0.25 GiB | ⚠️ refused | ⚠️ refused | ✅ BLOCKED |
| 0.2 GiB | 0.10 GiB | 0.25 GiB (floor) | ⚠️ refused | ⚠️ refused | ✅ BLOCKED |

**Requirement-by-requirement:**

* ✅ **"a `-n 4` sweep must FIT on an idle host"** — idle ⇒ 4.00 GiB, and the 3.1 GiB worst case fits with 0.9 GiB of headroom.
* ✅ **"a 16-worker fleet (~10–12 GiB) must NOT"** — the cap fires at 4.00 GiB, i.e. at **~34 % of the host**, long before the 10 GiB the fleet would reach.
* ✅ **"one execution must never be allowed ~2/3 of the machine"** — 4.00 GiB of 11.67 GiB = **34.3 %** (today: 8.17 GiB = **70.0 %** ✗). The proposal is **2.04× stricter** than today on an idle host and **up to 3.3× stricter** as the host fills.
* ✅ **the small-host floor** — 256 MiB keeps a legitimate small command alive on a 1 GiB host.

**Under Option A the ceiling becomes a `MemoryMax` in bytes** (exactly the number computed above); under Option B it is the sampling threshold. **Both must use the SAME number** — one derivation, two consumers.

## D.5 AGGREGATE BUDGET PROPOSAL

**Fleet-wide budget (sized against AVAILABLE memory, never a fixed fraction of total RAM):**

```
fleet_budget = clamp(
    FLEET_HARD_CAP_BYTES,      # 6 GiB = 6_442_450_944
    FLEET_FLOOR_BYTES,          # 1 GiB = 1_073_741_824
    int(0.60 × MemAvailable_now)
)
```

* On this host at idle (9.62 GiB available) ⇒ `0.60 × 9.62 = 5.77 GiB` ⇒ the budget is **5.77 GiB** — sized by what is *free*, not by what exists.
* **Per-lane (per-instance) budget:** `lane_budget(instance) = min(fleet_budget_remaining, LANE_HARD_CAP_BYTES)` with `LANE_HARD_CAP_BYTES = 4 GiB` (the same number as the per-execution hard cap).

**Admission rule (at spawn, BEFORE the child is created):**

```
requested  = ceil_exec                                # the derived per-execution ceiling
admit  ⇔  (fleet_reserved + requested ≤ fleet_budget)
     AND (lane_reserved  + requested ≤ lane_budget)
```

* If the remaining budget is **below the floor** (256 MiB) ⇒ **typed refusal**: `code="ram_budget_exhausted"`, `reason="fleet-budget-exhausted"` or `"lane-budget-exhausted"`, with the `budget` block populated. **The command is never started** — the refusal is at the door, not after the fact.
* Admission is **fail-closed** for the budget (unlike the guard's registration, which is fail-open — registration failure must not break the lane). A budget-ledger failure must NOT silently admit.

**Release:**
* on the lane's release, the liveness sweep, or the record's terminal state (`daemon/services/ram_guard/guard.py:399-424`, `:676-698`);
* on **daemon restart** the in-memory ledger dies with the daemon ⇒ **all reservations are released**. The executions themselves may survive as orphans — that class belongs to the **bash spawn reaper** (`daemon/services/bash_spawn_reaper.py`), not to this ledger. This limitation must be stated in the envelope's documentation, not papered over.

**STATIC reservations at admission + GROWABLE consumption — the choice, and why:**

* **Static (admission-time) reservation** is chosen because it makes the worst case **provable**: if `Σ granted ceilings ≤ fleet_budget`, then **no combination of admitted executions can exceed the fleet budget**, by construction — no runtime re-check needed, no moving target.
* **Growable consumption** (the *actual* measured usage is reported, not enforced) is chosen because the requirement *"a single execution may still grow to the hard cap when the fleet is idle"* is satisfied naturally: the ceiling is **per-execution** (4 GiB), and the fleet budget is an **admission gate**, so with one execution running the remaining budget is large and that execution may consume its full ceiling.
* **Rejected: a runtime-throttle budget** (shrink a running execution's ceiling when the fleet tightens). It would make the kill threshold **move under a running command** — a semantic change to a contract that is currently "the ceiling is fixed at registration" — and it would interact badly with the OVERCOUNTED re-arm (`daemon/services/ram_guard/verdict.py:291`). Not worth it.

## D.6 ENVELOPE + LOG EXTENSION

**Extend the envelope with a `budget` block** (the envelope's key set is order-asserted at `daemon/services/ram_guard/errors.py:181` ⇒ the extension is deliberate and the pin is updated):

```json
"budget": {
  "exec_limit_bytes":      4294967296,
  "exec_reserved_bytes":   4294967296,
  "exec_consumed_bytes":   1234567890,
  "fleet_limit_bytes":     6186594816,
  "fleet_reserved_bytes":  4294967296,
  "fleet_remaining_bytes": 1891627520,
  "lane_limit_bytes":      4294967296,
  "lane_reserved_bytes":   4294967296,
  "lane_remaining_bytes":  4294967296,
  "containment":           "cgroup" | "sampling-only"
}
```

* `containment` makes the **mode** observable — a `sampling-only` verdict must never look like a cgroup verdict.
* `exec_consumed_bytes` is the measured value (0 before the first sample; under Option A it can be read from the unit's `memory.peak`/`memory.current` — **no sampling needed at all**).
* The block carries **numbers and ids only** — no argv, no env, no host paths (the existing negative space, `errors.py:19-27`).

**ONE structured log line** (the guard's tick path never logs — `guard.py:469`; only admissions/refusals log):

```
ram-guard: budget instance=<instance_id> lane=<instance_id|job_id> surface=<bash.exec|proc.exec> bytes=<consumed> limit=<exec_limit> fleet_reserved=<n> fleet_remaining=<n> lane_reserved=<n> state=<admitted|refused>
```

Content-free, ids + numbers only — consistent with the existing refusal log style (`guard.py:592-598`: id + depth + cap).

## D.7 TEST PLAN

| # | Pin the Emperor demanded | Where | New file? | Pack / PACKS.md owed? |
|---|---|---|---|---|
| 1 | **Ceiling derivation independent of total RAM** — the derived value must change when `MemAvailable` changes while `MemTotal` is held constant; HARD_CAP clamps; FLOOR clamps; `MemTotal` is no longer the input | **`tests/unit/services/test_ram_guard_ceiling.py`** (EXTEND) | no | **no** — but the file's existing pins (which assert the 0.7×MemTotal behaviour and the 3072 MiB fallback) **must be re-cut**, and the `ram_guard_substrate_unit` row (`.agents/tester/PACKS.md:5970`) re-dated/re-counted |
| 2a | **Aggregate budget — two concurrent executions share it**; **N lanes cannot exceed the fleet budget**; the admission refusal is typed; the release returns the reservation; a fresh ledger (daemon restart) restores the full budget | **`tests/unit/services/test_ram_guard_budget.py`** (NEW) | **yes** | **YES — a new pack + a PACKS.md row** (house rule: a NEW test file owes a pack + row), in the ram-guard block at `.agents/tester/PACKS.md:5970-5977` |
| 2b | The budget ledger's **unit** tests must use **fakes** (no real cgroup, no real `/proc` in CI) | `tests/unit/services/test_ram_guard_budget.py` | **yes** | (same row) |
| 3 | **Escape containment — a `setsid`/`setpgid` child is still bounded and killed** (Option B: marker + sid relation; Option A: the cgroup) | **`tests/tools/test_bash_ram_guard.py`** (EXTEND — it already has real-ballooning-tree machinery) | no | **no** — extend the `ram_guard_bash_real` row (`:5973`) |
| 4 | **The envelope** — the `budget` block, the new reason code, the key order, the `containment` field | **`tests/unit/services/test_ram_guard_errors.py`** (EXTEND) + **`tests/unit/services/test_ram_guard_ladder.py`** (EXTEND, for the new reason code) | no | **no** — extend `ram_guard_runtime_unit` (`:5971`) |
| 5 | **One opt-in real-scope integration test** — the unit's `memory.max` equals the ceiling; an over-allocation yields `Result=oom-kill`; the host survives; the envelope maps it to `reason="killed:cgroup-memory-max"`; the unit is collected | **`tests/tools/test_ram_guard_scope_real.py`** (NEW) — skipped unless `ENSEMBLE_RAM_GUARD_SCOPE_TEST=1` **and** `systemd-run` is present **and** the run is inside a fenced scratch context (`ENSEMBLE_FENCED_TEST_CONTEXT`, per the reaper's fence convention `daemon/services/bash_spawn_reaper.py:174-199`) | **yes** | **YES — a new pack + a PACKS.md row** |

**House-rule bookkeeping:**
* Extending `tests/unit/services/test_ram_guard_ceiling.py`, `test_ram_guard_errors.py`, `test_ram_guard_ladder.py`, `tests/tools/test_bash_ram_guard.py` ⇒ **no new pack owed**; their existing rows must be re-dated and re-counted (the rows are per-file: `:5970`, `:5971`, `:5973`).
* **NEW** `tests/unit/services/test_ram_guard_budget.py` ⇒ **a new pack + a PACKS.md row is owed.**
* **NEW** `tests/tools/test_ram_guard_scope_real.py` ⇒ **a new pack + a PACKS.md row is owed.**
* **The mutation pack will need re-cutting.** `tests/packs/ram_guard_phase6_mutation_matrix.py:76-167` plants **literal source strings** in `daemon/services/ram_guard/{ceiling,guard,verdict,ladder}.py` and refuses to plant if the site count changes (`_apply`, `:311-320`: `"plant site occurs {count} times (expected {expected}) — refusing to plant blindly"`). Any edit to those four files **breaks the affected legs**; they must be re-cut (M1–M19) as part of the change.

## D.8 WHAT I COULD NOT PROVE

Stated plainly, because the fix's value depends on knowing the shape of the uncertainty:

1. **Which mechanism actually produced the 09:48:20Z / 09:50:28Z population.** A `setsid` wrapper, an unregistered spawn path, or a daemon-restart orphan — **all three are consistent with the evidence, and I cannot discriminate between them.** No retained record exists for that window (the runbook records the same gap for the October/November incidents: *"T20 could not re-derive the historical attribution (no retained record for the incident windows)"*, `docs/runbooks/ram-guard-and-unit-bounds.md:72-73`).
2. **That the 09:48:20Z killed bash execution and the 09:50:28Z OOM victims are the same population.** The 2-minute gap and the `group-dead-after-grace`/`already-terminal` pair are consistent with it, but do not establish it.
3. **That the 24-process fleet was 16 xdist workers + controller + 7 others.** Inferred from the 16-core host, the RSS distribution, and the addendum's measurements — **not** from a retained process census.
4. **That the fleet's escape was a pgid escape at all.** I proved xdist workers *inherit* the pgid (`execnet/gateway_io.py:34`); the escape must therefore have come from a **broken ppid closure** (parent died ⇒ re-parented to init) or from **never having been registered**. The 2026-12-08 addendum's "escape containment" test case covers the pgid escape; the *closure-break* escape is the one I could not exclude.
5. **`MemoryOOMGroup` behaviour** — the property is **not supported** by this systemd 255.4 build, so the atomic-group-kill semantics could not be tested. The observed teardown (`oom-kill` → systemd SIGTERMs the rest) is sufficient but is not the same guarantee.
6. **Whether the transient-unit authorisation is persistent.** `/etc/polkit-1/rules.d` was unreadable (`Permission denied`), so I could not read the rule that authorised the probe. The probe succeeded without a prompt, but a reboot, a session change, or a polkit rule change could alter that.
7. **The per-call overhead of the transient-SERVICE path** — only the **scope** path was timed (43 ms). The service path adds the `--wait` handshake.
8. **The daemon-shutdown behaviour under Option A** — the payload moves out of the daemon's pgid, so the existing `killpg` sweep no longer reaches it. The compensating `systemctl stop 'ens-ramguard-*'` sweep is a **proposal**, not a measured design; its interaction with `BashProcessRegistry.cleanup_all` and the bash reaper's durable rows is unproven.
9. **Whether the `bash_spawn_reaper`'s durable rows need to change** under Option A. The env-stamp reach still works (the marker rides `--setenv`), but the reaper's *pgid* semantics (`os.killpg`, `daemon/services/bash_spawn_reaper.py:736`, `:841-852`) do not.
10. **No test, sweep, or pack was executed** in this step (by rail). The mutation pack's plant sites may not survive the planned edits — I **read** the pack, I did **not** run it.

---

## APPENDIX — file:line index

| Topic | Locations |
|---|---|
| ceiling derivation | `daemon/services/ram_guard/ceiling.py:45,48,51,72-92,149-168,171-193,196-199,202-236` |
| boot-time snapshot | `daemon/services/ram_guard/guard.py:202-211` |
| composition root + boot log | `daemon/api.py:5502-5560` (log at `:5555-5559`) |
| the four knobs | `daemon/config.py:1208,1215-1239,1267,1278-1290,1303-1310,1311-1319,1320-1329,7943,10190-10198` |
| registry | `daemon/services/ram_guard/guard.py:213-216,298-389,399-430,676-698` |
| tick / sample / lane | `daemon/services/ram_guard/guard.py:466-509,511-605,699-738,740-800` |
| kill ladder | `daemon/services/ram_guard/ladder.py:529-694` (TERM `:627`, grace `:641`, group-dead `:645-646`, KILL `:649`, P8 `:507-526`) |
| reason set (15) | `daemon/services/ram_guard/ladder.py:73-88` |
| ownership stamps | `daemon/services/ram_guard/ladder.py:50,56,297-445`; `daemon/tools/bash.py:1490`; `daemon/tools/proc_tools.py:934-960` |
| membership | `daemon/services/ram_guard/tree_reader.py:359-432,302-357,72-73`; `daemon/services/ram_guard/guard.py:607-672` |
| RSS / PSS readers | `daemon/services/ram_guard/tree_reader.py:438-468,515-559` |
| envelope | `daemon/services/ram_guard/errors.py:42-68,88-98,107-112,139-182,185-210,213-245,247-282,293-353` |
| heartbeat + counters | `daemon/services/ram_guard/guard.py:112-131,271-294`; `daemon/routers/resources.py:1461` |
| bash lane | `daemon/tools/bash.py:997-1036,1061-1090,1139-1189,1192-1224,1402-1524,1541-1604` |
| proc lane | `daemon/tools/proc_tools.py:337-360,421-499,934-960,1698-1800` |
| transient-unit precedent | `daemon/tools/upgrade_journal.py:5726-5760,5884-5963,6008-6092,6094-6110,6367-6376,6479-6489` |
| orphan reaper (env reach) | `daemon/services/bash_spawn_reaper.py:124,174-216,531-610,1456-1462,1663-1716` |
| agent command guard | `daemon/tools/_systemctl_guard.py:445-446,1587,2146,2200-2202`; `daemon/tools/bash.py:2029-2044,1390-1401` |
| the operator memo | `docs/runbooks/ram-guard-and-unit-bounds.md:11-13,65-77,79-109,155-161,214-263,279-292` |
| pack rows | `.agents/tester/PACKS.md:5966,5970-5977` |
| xdist spawn mechanics | `<venv>/lib/python3.13/site-packages/execnet/gateway_io.py:34`; `<venv>/lib/python3.13/site-packages/xdist/remote.py:27` |
