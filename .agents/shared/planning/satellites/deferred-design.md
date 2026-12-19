# NOT FOR THIS CHANGE — preserved design for the deferred items

**Status:** preserved 2026-12-19, BEFORE the narrowed rewrite. **DESIGN-ONLY** — no code, no build, no stage, no promote, no live change. **Source of record = the wide-scope SATELLITES design** (`plan.md` 643 lines + `decisions.md` 558 lines, base `f77f3bec8`, branch `feature/satellites-design`); it is **superseded for THIS change** by the narrowed `plan.md` + `decisions.md` written after the Emperor's scope ruling (2026-12-19). This file is a preservation, not a plan of record.

**Why this file exists.** The Emperor's SCOPE RULING (2026-12-19) narrows the present change to exactly ONE path: *on kingdom-node start → HTTP liveness check → if not living: terminate the port occupant, start a new satellite.* Everything else in the wide design is DEFERRED — not rejected. The deferred material below is kept so a later lane can resume from it without re-deriving architecture, decision options, verification anchors or negative controls.

**Preservation provenance.** Captured 2026-12-19T04:06Z (UTC) from the worktree at base `f77f3bec8`; `plan.md` md5 `521440294a9493e6bef1e20517fc465d` (643 lines), `decisions.md` md5 `31355945b93c6b3a6441cc734b3cefa2` (558 lines). Content is preserved verbatim where it could be, merged/compressed where the two files said the same thing twice (noted per section). **Every `file:line` anchor is preserved.** Links to `plan.md` §-numbers refer to the SUPERSEDED wide-scope file, not to the narrowed one.

---

## Top index of deferred items

| # | Deferred item | Why deferred (per the 2026-12-19 ruling) | Where it lives below |
|---|---|---|---|
| 1 | **Continuous monitoring loop** — 15 s probe cadence, 3-strike STALE, minor anomaly, six health states acted on | The narrowed change performs **one** HTTP liveness check at kingdom-node start. No polling loop, no STALE state, no probe cadence. | §7, §5.2 |
| 2 | **Crash-restart while running** — restart backoff 10→30→90→300 s, crash-loop cap 5/10 min → FAILED, exit-code mapping 78/75/143, `Restart=on-failure` semantics | Restart is only triggered by the single start-time check. No supervision loop runs while the kingdom-node is up. | §7, §9 |
| 3 | **Version roll / drain after promote** — `strict`/`loose` coupling, ROLLING state, SIGTERM drain, start from new `current/`, verify version parity | The narrowed change does not couple releases: a surviving satellite is left as-is at kingdom-node start unless it is dead. | §8 |
| 4 | **Adoption identity beyond the HTTP liveness check** — stable node id, `satellite_tracking` rows + partial UNIQUE, `(pid, start_time)` token, port-claim file, advisory lock, never-two guarantee | The narrowed change adopts/kills by **port occupancy + liveness only**; the full identity stack is not built. | §3.2 (INV-3, INV-6), §4, §11.2 D2/D13 |
| 5 | **Descriptors / control verbs** — descriptor JSON file, `identity` object in the health body, `satellite list\|status\|restart\|stop\|stop-all` | No operator surface beyond the start-time check is in scope. | §6, §10 |
| 6 | **RAM-guard accounting** — accounting-only registration in the guard/ledger, `/resources` visibility, cgroup-limit stance | Not part of the liveness-kill-start path. | §12 |
| 7 | **Retention hold-file** — `<install>/data/satellites/holds/<release>` written at start, `retention_evict` `held` reason | Only matters once version roll / long-lived release pinning exists (item 3). | §8 (retention interaction) |
| 8 | **The full Empyrea seam** — `satellite-node` / `kingdom-node` topology contract, descriptor-as-seam, negative controls (a)/(b), protocol left to Constella/Empyrea | E6 is the deferred horizon; only naming survives into the narrow change. | §6, §20 (E4/E6), §17 (AC14) |

Also deferred with the above (raw material): the per-OS detachment stance (D1 → transient systemd unit), the release-versioned manifest (D4), the migration-from-`ensemble-views.service` cutover (D10), the portability adapter (D11), the audit table (D9), and the phase/AC/risk/decision scaffolding that gated them.

---

## §0 Executive summary + recommendation (wide scope, superseded)

**The architecture in ten lines.**

1. The operator deploys ONE unit: the ensemble main. It is the **kingdom-node** (`E1`, `E4`).
2. At boot the main's **SatelliteManager** reads a release-versioned **satellite manifest**, then for each entry **adopts** a live process or **starts** one (`E3`).
3. A satellite is a **satellite-node** (`E4`): an independent process in its own cgroup/session, **not** a subprocess; it survives the main's stop/restart (`E2`).
4. On Linux the start mechanism is a **transient systemd service unit** (`systemd-run` over the system bus), carrying the release argv, the manifest's env and cgroup limits, and **no `Restart=`** — the manager is the only supervisor.
5. Adoption is by **stable node identity + DB row + `(pid, start_time)` token + health probe**, under a lock; never two (`D2`).
6. Health is polled on the satellite's own endpoint; crashes are restarted with backoff and a crash-loop cap (`D6`).
7. Version coupling is **strict**: after a promote restart, a satellite runs the old release → the manager performs a **graceful roll** (drain/stop → start from new `current/` → verify version+health) (`D5`).
8. The operator surface is `satellite list|status|restart|stop|stop-all`, **identity-addressed**, through the daemon/CLI, never `systemctl` (`E3`, `D7`).
9. Each satellite-node publishes a **descriptor** (node id, `kind=satellite-node`, role, release, bind, started-at, `manager=kingdom-node:<id>`) at its own health endpoint and as a JSON file — this is **the Empyrea seam** (`E6`), a descriptor, not a protocol.
10. The accepted trade-off: supervision exists only while the kingdom-node is up; the later Empyrea-level outer supervisor covers the gap (`E5`).

**Recommended picks (D-IDs; full options in §20).**

| ID | Pick |
|---|---|
| **D1** | Linux: transient systemd service unit `ensemble-satellite-<name>.service` created by the kingdom-node via `systemd-run` (system bus; the existing polkit `manage-units` rule for `ensemble-*.service` covers it, `adopt-unit.sh` §polkit). Rejected: `setsid`-only (does NOT leave the cgroup; the boot sweep is cgroup-scoped, `boot_subprocess_sweep.py:31`), `KillMode=process` (process stays in the main's cgroup). macOS: detached-session double-fork + `os.setsid` (stock macOS has no `setsid(1)`, `docs/deployment.md:786,:1035`); launchd deferred. Windows: unsupported. |
| **D2** | Stable derived node id + `satellite_tracking` row (partial UNIQUE on name for active states) + `(pid, start_time)` token (reuse the pattern of `service_reconciliation.py:148-149`, `service_spawner.py:235`) + health probe + port-claim (`port_ownership.py:19-20`), all decided under one advisory lock. |
| **D3** | Manager lives in the main daemon (`daemon/services/satellites/`), started from the lifespan after the DB is ready; it is role-guarded to the FULL main role (never the public-surface role). Boot wiring = the main unit's own start. |
| **D4** | Manifest shipped in the release (`daemon/satellites/manifests/views.yaml`), read from `current/`. The wrapper's per-variable allow-list logic moves HERE (`scripts/systemd/ensemble-views:137-157`). |
| **D5** | `strict` default (satellite release == main release); `loose` reserved. Roll runs AFTER the promote health gate/commit, bounded, never blocks promote. |
| **D6** | Probe 15 s / 2 s timeout / 3 strikes → STALE; restart backoff 10→30→90→300 s cap; crash-loop 5 restarts / 10 min → FAILED + anomaly + audit; exit 78 = FAILED immediately, exit 75 = retry without crash-loop count; transient unit carries NO `Restart=`. |
| **D7** | Verbs `satellite list|status|restart|stop|stop-all`. Agent tool surface = list/status by default, mutating verbs gated (leader-class / explicit allow) and audited; `stop-all` operator-only. `scripts/satellite.sh` gives read/status with the kingdom-node DOWN. |
| **D8** | Per-satellite cgroup limits in the manifest (defaults `MemoryHigh=1G`, `MemoryMax=1600M`, `CPUQuota=200%` from `ensemble-views.service:157-159`). RAM guard = accounting-only registration, never admission-budgeted; keep the two pins `ENSEMBLE_RAM_GUARD=0` + `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0`. |
| **D9** | Same OS user as today (`User=nea`, `ensemble-views.service:18`). Transient unit carries the sandbox properties it honestly can; unsupported directives are listed as gaps, not claimed. New audit table. Env-isolation invariant + a NEW main-side assertion (none exists today). |
| **D10** | One maintenance window at cutover; **zero-downtime is NOT feasible** (a live process cannot move cgroups; a unit that is active keeps `PartOf` even when disabled). Docs: runbook + guideline + devops handover. |
| **D11** | `SatellitePlatform` adapter interface: ACCOUNTING portable (DB, descriptor JSON, node identity, state machine), ENFORCEMENT behind the interface (Linux transient unit; macOS declared-no-enforcement; Windows no arm). |
| **D12** | Names: `views` today, `mcp-client` later. Node id `sat-<name>-<12hex>`; kingdom id `kdg-<12hex>`; descriptor fields exactly per `E6` (+ operational extras). |
| **D13** | NEW table `satellite_tracking` (+ migration `.sql`); reuse the adopt-by-`(pid,start_time)` reconciliation PATTERN, not the `service_tracking` table itself (different lifecycle semantics). |

**Security / approval gate.** The wide design grants no new OS privilege: same user, same cgroup-limit family, and the agent-facing satellite tool is gated and audited (§11). The build lane may not start before the Emperor approves.

**The accepted trade-off (named once, `E5`).** Supervision exists only while the kingdom-node is up. A satellite that crashes while the main is down stays down until the main returns. The Emperor RULED this accepted: the later Empyrea-level outer supervisor across nodes covers it. No workaround is built (no extra watchdog, no second supervisor). §16 repeats it once and stops.

---

## §1 Verified baseline (evidence for every deferred choice)

### 1.1 Today's main unit model

| Fact | Anchor |
|---|---|
| Main template: `Type=simple`, `User=__USER__`, `ExecStart=__LAUNCHER__`, `Restart=on-failure`, `RestartSec=10`, `RestartPreventExitStatus=78`, `SuccessExitStatus=143`, `KillMode=mixed`, `TimeoutStopSec=90`, `WantedBy=multi-user.target` | `scripts/systemd/ensemble-daemon.service:92-125` (re-checked: `:107` ExecStart, `:108` Restart, `:125` WantedBy) |
| Installed as `/etc/systemd/system/ensemble-<slug>.service`; one-time script→service migration; refuses if owned pid alive / non-Linux / no systemd / no polkit pattern | `scripts/upgrade/adopt-unit.sh:96,:159,:230,:236,:247` |
| Install root: `INSTALL_DIR/current` → `releases/<VERSION>/`; `ExecStart` points at the absolute install-root `launcher.sh`, not under `current/` | `adopt-unit.sh:299` |
| Promote: preflight → stop → swap launcher/current → restart → health gate (livez/readyz/version/soak) → commit → `retention_evict()`; auto-rollback on gate failure | `scripts/upgrade/promote.sh` (pipeline `:1-33`; `retention_evict` `:1241,:1520`) |
| Retention: keep 3 releases, previous pinned; evicts oldest non-pinned by manifest `staged_at` | `scripts/upgrade/lib.sh:425` (`RETENTION_KEEP=3`), `:12481` (`retention_evict`); `rollback.sh:464` |
| Stop: unit-aware `systemctl stop <unit>` bounded (120 s budget) → poll → cgroup SIGKILL + grace; `KillMode=mixed` = TERM to launcher only, SIGKILL stragglers after 90 s | `scripts/stop-ensemble.sh:765-836`; unit `TimeoutStopSec=90` |

### 1.2 The public-views sidecar = today's reference satellite

| Fact | Anchor |
|---|---|
| `After=network-online.target ensemble-main.service`, `Wants=network-online.target`, `PartOf=ensemble-main.service` (NO `Requires`/`BindsTo`), `WantedBy=ensemble-main.service` | `scripts/systemd/ensemble-views.service:8,:9,:14,:165` |
| `Type=simple`, `User=nea`, `WorkingDirectory=/home/nea/agents-ensemble`, `ExecStart=<install-root>/scripts/systemd/ensemble-views`, `Restart=on-failure`, `RestartSec=10`, `RestartPreventExitStatus=75 78`, `SuccessExitStatus=143`, `KillMode=mixed`, `TimeoutStopSec=90` | `ensemble-views.service:17,:18,:19,:29,:30,:31,:35,:36,:37,:40` |
| Sandbox directives (`NoNewPrivileges=yes`, `ProtectSystem=full`, …), `ReadWritePaths=…/data`, `PrivateTmp=yes` | `ensemble-views.service:78-153` (re-checked `:78,:79`) |
| Cgroup limits `MemoryHigh=1G`, `MemoryMax=1600M`, `CPUQuota=200%` | `ensemble-views.service:157-159` |
| Pins `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0` + `ENSEMBLE_RAM_GUARD=0` (unit-owned, explicit) | `ensemble-views.service:50-60` |
| Wrapper allow-list (19 names at v0.32.90): `SYSTEM_ENCRYPTION_KEY`, `POSTGRES_{DB,USER,PASSWORD,HOST,PORT}`, `ENSEMBLE_POSTGRES_ENV_OVERRIDE`, `PATH`, `HOME`, `LANG`, `MALLOC_ARENA_MAX`, `FORWARDED_ALLOW_IPS`, `ENSEMBLE_LIVE_VIEWS_*`, `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES`, `ENSEMBLE_RAM_GUARD`, `ENSEMBLE_LIVE_VIEWS_EXTERNAL_BASE_URL`; unit-owned set wins over `.env`; `.env` re-read refused | `scripts/systemd/ensemble-views:137-157,:178-185,:282-303,:350-374`; runbook `:275-281` |
| Wrapper resolves `INSTALL_DIR` from `ENSEMBLE_INSTALL_DIR`; refuses (exit 78) if no `launcher.sh` beside it | `ensemble-views:194,:212,:225-227,:245,:248` |
| Wrapper is installed at the INSTALL ROOT (not `current/`) because the release pointer moves; **no promote/adopt step refreshes it**; `adopt-unit.sh` has NO views arm | `docs/runbooks/ensemble-views-standalone.md:88-106` |
| Health: `HEALTH_PATH="/views/livez"`; six states (disabled / db-unreachable / degraded / stale-version 503; main-unreachable 200 `main_reachable:false`; serving 200); bind from its own keys else daemon host/port | `daemon/standalone_public_app.py:147,:171-217,:542-552,:629-639,:691-730` |
| Main-down behaviour: `main_reachable` from `VersionParityGate.probe_main` (GET `{main}/livez`, 2 s timeout), refreshed every 15 s; reads served from its own DB pool (main not on the read path) | `standalone_public_app.py:387-400,:889-912` |
| Its own engine/pool (`STANDALONE_POOL_SIZE=5` + overflow), `create_tables=False` | `daemon/standalone_public_lifespan.py:58-75,:662-667,:850-855` |
| Drop-in carries only `ENSEMBLE_LIVE_VIEWS_EXTERNAL_BASE_URL` + `FORWARDED_ALLOW_IPS` | runbook `:121-172` |

### 1.3 What exists to build on

| Primitive | Anchor | Reuse |
|---|---|---|
| `service_tracking` table + partial UNIQUE on name for active states | `daemon/repositories/service_tool/models.py:124,:133,:142-158,:173` | Schema pattern for `satellite_tracking` (D13). |
| Reconcile sweep adopting rows by `(pid, start_time)`; marks dead/recycled EXITED | `daemon/services/service_reconciliation.py:148-149,:232-248,:283` | Adoption algorithm (D2). |
| Detached spawn `start_new_session=True` + pid start-time token + log file | `daemon/tools/service_spawner.py:123-227,:235` | Detach primitive (D1 macOS arm), identity token. |
| Port claim files (`$XDG_RUNTIME_DIR/ensemble-port-claims`, `/tmp/ensemble-port-claims-<uid>`, 0700) | `daemon/services/port_ownership.py:19-20,:131` | Single-bind guarantee (D2). |
| `systemd-run` used internally (executor, RAM guard cgroups) while agent-initiated `systemd-run` is refused | `daemon/tools/_systemctl_guard.py:158,:448`; `daemon/manager.py:7446,:7494` | D1 mechanism; D9 containment. |
| Rogue containment: `LIVE_NAME_PATTERNS` includes `ensemble-main`/`ensemble-views`/…; agent `systemctl` mutations refused; `stop-ensemble.sh` refused | `_systemctl_guard.py:202-209,:244-256` | The satellite unit names must remain in this family (§10). |
| RAM guard / `BudgetLedger` fleet formula and admission | `daemon/services/ram_guard/budget.py:18-28,:330` | D8 accounting stance. |
| Boot epoch (process-scoped, portable) | `daemon/services/boot_epoch.py:70,:79`; POK `portability-02-boot-epoch-is-process-scoped` | `started_at` in the descriptor. |
| Audit-table pattern (`prompt_audit_events`, `secrets_audit`, `instance_ops_audit`, `notify_audit`, `mcp_gateway_audit`) | `daemon/api.py:1644-1714` | D9 audit trail (D13 migration). |
| Boot stale-subprocess sweep is cgroup-membership-based | `daemon/services/boot_subprocess_sweep.py:5-20,:31` | Why `setsid` alone is insufficient (D1). |
| Version identity | `daemon/__init__.py:3` (`__version__`), `daemon/standalone_public_app.py` health body `version` | D5 detection. |
| Empyrea is an env-gated capability today | `daemon/services/ari_managing_empyrea.py`; `daemon/routers/settings.py:1112-1133` | Naming only; no topology code exists. |

### 1.4 What does NOT exist (at base `f77f3bec8`)

- No `satellite` / `kingdom-node` vocabulary anywhere in `daemon/` (grep count 0, verified in the wide-scope session).
- No satellite manager, no satellite manifest, no satellite state table, no satellite audit table.
- No main-side assertion that the main's env lacks public-surface markers (isolation is by construction) — **verified gap**.
- No views arm in `adopt-unit.sh` (grep 0).
- No `ens` CLI binary in the repo for operator verbs (`scripts/` carries shell only) — D7 must define the surface.

### 1.5 Front-door hypotheses: VERIFIED vs CORRECTED

| Hypothesis | Verdict |
|---|---|
| `PartOf` couples versions today (promote restart stops views) | **VERIFIED** (`ensemble-views.service:14`; stop path `stop-ensemble.sh:765-836`). |
| A satellite must be a non-subprocess to survive | **VERIFIED** by construction: same cgroup + `KillMode=mixed` → stop SIGKILLs the cgroup after 90 s. |
| `setsid` is enough to detach | **CORRECTED / REJECTED**: `setsid`/`start_new_session` does NOT leave the cgroup; the sweep and unit stop are cgroup-scoped (`boot_subprocess_sweep.py:31`; O8 audit `docs/investigations/2026-10-18-o8-stale-subprocess-sweep-and-killmode-audit.md:39,:85,:90`). |
| Disabling the unit neutralizes `PartOf` | **CORRECTED**: `systemctl disable` only removes wants-symlinks; an ACTIVE unit keeps its `PartOf` until it is stopped/removed. This drives the D10 honesty (§13). |
| The views unit already runs the RAM guard | **CORRECTED**: it pins `ENSEMBLE_RAM_GUARD=0` (`ensemble-views.service:50-60`). |
| `main_reachable` is computed per request | **CORRECTED**: cached, refreshed every 15 s (`standalone_public_app.py:889-912`). |
| Wrapper copy can go stale on promote | **VERIFIED** (runbook `:88-106`). |
| Agent `systemctl` on ensemble units is refused | **VERIFIED** (`_systemctl_guard.py:202-209`). |
| The exact wrapper exec line (what it execs at the end) | **UNKNOWN** — not re-opened; the design does not depend on it (§18 Q4). |
| Polkit `manage-units` implicitly covers `StartTransientUnit` | **UNKNOWN until build** (digest claim from `adopt-unit.sh:247`; must be proven in Phase 1, §18 Q3). |

---

## §2 Architecture (wide scope)

### 2.1 Components

| Component | Where | Responsibility |
|---|---|---|
| **Satellite manifest** | release: `daemon/satellites/manifests/<name>.yaml` (D4) | The ONLY source of argv, env allow-list, unit-owned env, bind, health probe, restart policy, version policy, cgroup limits. |
| **SatelliteManager** | `daemon/services/satellites/` (manager, supervisor loop, adoption, roll, control service) | Owns the lifecycle state machine; the single supervisor. |
| **Platform adapter** | `daemon/services/satellites/platform/` (D11) | `spawn / adopt / probe / stop / describe / limits_supported`. Linux transient-unit arm; macOS detached-session arm; Windows none. |
| **Identity + descriptor** | satellite health body + `<install>/data/satellites/<name>.json` (D12, E6) | The Empyrea seam: discoverable without the kingdom-node. |
| **State store** | `satellite_tracking` (+ `satellite_audit_events`) tables, migration `.sql` (D13, D9) | Durable lifecycle rows, adoption evidence, audit. |
| **Operator surface** | agent tool `satellite_*`, daemon REST route, `scripts/satellite.sh` (D7) | Identity-addressed control; never `systemctl`. |
| **Migration path** | one maintenance window (D10) | Retire `ensemble-views.service`, adopt/start under the manager. |

### 2.2 Invariants (INV-1 … INV-8)

- **INV-1 (not a subprocess, E2).** A satellite is in a different cgroup AND a different session/process group from the kingdom-node; it receives none of the main's signals; main stop/restart leaves it running.
- **INV-2 (one supervisor).** The transient unit carries **no `Restart=`**; only the SatelliteManager restarts satellites. (E5: no second supervisor anywhere.)
- **INV-3 (never two, E3).** At most one live process per satellite name per host: `satellite_tracking` partial UNIQUE + `(pid, start_time)` token + port claim + health probe, all decided under one lock.
- **INV-4 (env source).** The satellite's environment is built ONLY from the manifest's allow-list + unit-owned values read from the install `.env`; the main's `os.environ` is never copied wholesale, and the main's own env never gains public-surface markers.
- **INV-5 (manifest non-secret).** The manifest names env variables, never values (except non-secret unit-owned markers). No secret is ever written to the manifest, descriptor or audit row.
- **INV-6 (identity stable).** Node id derives from install-dir slug + host + satellite name (hash), never from pid; it survives restarts and is the address of every control verb.
- **INV-7 (accounting portable).** All state, identity and descriptor code is platform-neutral; OS enforcement lives behind `SatellitePlatform` (D11).
- **INV-8 (no silent privilege).** Agent control of live surfaces is gated and audited; the OS-level guard keeps refusing raw `systemctl` on the satellite units.

### 2.3 Coupling map

| Satellite manager ↔ | Coupling | Direction / strength |
|---|---|---|
| **Promote / rollback** | Main restart triggers version detection → roll; roll must finish within the promote window; retention may evict a running release | promote → manager (STRONG, timing-bounded) |
| **Retention (`retention_evict`)** | A running satellite may hold an old release dir; add a hold reason (D5) | manager → retention (STRONG for files) |
| **Boot sweep** | The satellite unit is outside the main cgroup (sweep safe); the RAM-guard boot sweep is host-wide prefix-only → keep `ENSEMBLE_RAM_GUARD=0` pinned | pins → sweep (MEDIUM) |
| **RAM guard / BudgetLedger** | Satellite in own cgroup: not in daemon anon, not in the ledger; limits are the real bound (D8) | accounting-only (MEDIUM) |
| **Rogue guard (`_systemctl_guard`)** | Satellite unit names stay in the ensemble family; agents never get raw systemctl | guard → agents (STRONG) |
| **Database** | `satellite_tracking` + audit tables; the satellite itself keeps its own pool (unchanged) | manager ↔ DB (STRONG) |
| **Stop script** | `stop-ensemble.sh` stops only the main; the satellite survives by design; a new all-stop verb stops satellites (D7) | stop → main only (WEAK by design) |

---

## §3 Lifecycle state machine (deferred in full; the narrow change uses only the first three rows of the boot path)

**States:** `ABSENT`, `STARTING`, `ADOPTING`, `RUNNING`, `STALE`, `ROLLING`, `STOPPING`, `STOPPED`, `CRASHED`, `RESTART_BACKOFF`, `FAILED`.

| From | Trigger | To | Side effects |
|---|---|---|---|
| ABSENT | manager boot, no row/process | STARTING | acquire lock; build env; spawn |
| ABSENT | manager boot, live process matches identity | ADOPTING | probe + token check |
| STARTING | health 200 (any of the six health states that answers) | RUNNING | persist pid/start_time/release; write descriptor |
| STARTING | process exits (backoff/cap logic) | CRASHED | read exit code: 78 → FAILED; 75 → RESTART_BACKOFF without crash-loop count |
| ADOPTING | `(pid, start_time)` matches row AND health answers | RUNNING | persist adopted=true; audit `adopted` |
| ADOPTING | mismatch / dead / probe fails | ABSENT → STARTING | mark row EXITED; never double-spawn |
| RUNNING | 3 consecutive probe failures | STALE | anomaly (minor); keep process |
| STALE | probe answers again | RUNNING | clear |
| STALE | pid dead / start_time recycled | CRASHED | audit |
| RUNNING / STALE | process gone (exit) | CRASHED | audit exit code |
| CRASHED | policy allows and backoff window elapsed | RESTART_BACKOFF | persist `restart_count` |
| RESTART_BACKOFF | backoff elapsed | STARTING | next backoff step 10→30→90→300 s |
| RESTART_BACKOFF | crash-loop cap (5 / 10 min) | FAILED | terminal; anomaly (major); audit; no more retries |
| RUNNING / STALE | satellite `version` ≠ main release (strict) | ROLLING | stop → start new release → verify |
| ROLLING | new release healthy and version matches | RUNNING | audit `rolled` |
| ROLLING | new release fails | RESTART_BACKOFF (old release kept) | anomaly; retry |
| RUNNING / STALE / FAILED | operator `stop` | STOPPING | SIGTERM, drain ≤ `TimeoutStopSec` |
| STOPPING | exited | STOPPED | clear row to EXITED; descriptor marks stopped |
| STOPPED | operator `start` | STARTING | |
| FAILED | operator `stop`/`restart` | STOPPING / STARTING | explicit operator action only |

```mermaid
stateDiagram-v2
    [*] --> ABSENT
    ABSENT --> STARTING: boot, nothing live
    ABSENT --> ADOPTING: boot, live process found
    ADOPTING --> RUNNING: identity and health confirmed
    ADOPTING --> STARTING: no match
    STARTING --> RUNNING: health answers
    STARTING --> CRASHED: process exited
    RUNNING --> STALE: 3 failed probes
    STALE --> RUNNING: probe recovers
    RUNNING --> CRASHED: process gone
    STALE --> CRASHED: process gone
    CRASHED --> RESTART_BACKOFF: policy allows
    RESTART_BACKOFF --> STARTING: backoff elapsed
    RESTART_BACKOFF --> FAILED: crash-loop cap
    RUNNING --> ROLLING: release differs from main
    STALE --> ROLLING: release differs from main
    ROLLING --> RUNNING: new release healthy
    ROLLING --> RESTART_BACKOFF: new release failed
    RUNNING --> STOPPING: operator stop
    STALE --> STOPPING: operator stop
    FAILED --> STOPPING: operator stop
    STOPPING --> STOPPED: exited
    STOPPED --> STARTING: operator start
    STOPPED --> [*]
```

---

## §4 Sequence diagrams (wide scope)

### 4.1 Boot — start-or-adopt

```mermaid
sequenceDiagram
    participant K as kingdom-node
    participant M as SatelliteManager
    participant D as satellite_tracking
    participant S as satellite-node
    participant SD as systemd
    K->>M: lifespan start (full-main role only)
    M->>M: read manifest from current/
    M->>M: acquire satellite lock
    M->>D: read active row for name
    alt row exists and process alive
        M->>S: GET /views/livez
        S-->>M: 200 identity body
        M->>M: verify pid and start_time token
        M->>D: ADOPTING to RUNNING (adopted=true)
    else no row, dead, or recycled
        M->>SD: systemd-run transient unit (no Restart=)
        SD-->>M: unit active
        loop until healthy or timeout
            M->>S: GET /views/livez
            S-->>M: 200
        end
        M->>D: STARTING to RUNNING (pid, start_time)
    end
    M->>M: write descriptor file
    M->>M: release lock
```

### 4.2 Crash while the kingdom-node is up (DEFERRED)

```mermaid
sequenceDiagram
    participant M as SatelliteManager
    participant S as satellite-node
    participant SD as systemd
    participant A as audit and anomaly
    M->>S: probe
    S--xM: no answer (3 strikes)
    M->>M: STALE then detect pid gone
    M->>A: audit crashed (exit code)
    alt crash-loop cap not reached
        M->>M: RESTART_BACKOFF (10, 30, 90, 300 s)
        M->>SD: start transient unit again
        SD-->>M: active
        M->>S: probe until healthy
        S-->>M: 200
        M->>M: RUNNING
    else cap reached (5 in 10 min)
        M->>A: anomaly major + FAILED
        Note over M: no more retries until operator action
    end
```

### 4.3 Promote — main restarts on the new release, the satellite is stale and rolls (DEFERRED)

```mermaid
sequenceDiagram
    participant P as promote.sh
    participant KO as kingdom-node old
    participant S as satellite-node old release
    participant KN as kingdom-node new
    participant M as SatelliteManager
    P->>KO: stop main
    Note over S: satellite stays up (no PartOf after cutover)
    P->>P: swap current to new release
    P->>KN: start main
    KN->>KN: health gate (livez, readyz, version, soak)
    P->>P: commit and retention
    KN->>M: boot manager
    M->>S: probe /views/livez
    S-->>M: 200 version=old stale=true
    M->>M: ROLLING (strict)
    M->>S: SIGTERM drain
    S-->>M: exited
    M->>M: start from current/ (new release)
    M->>S: probe version equals main
    S-->>M: 200 version=new
    M->>M: RUNNING, audit rolled
```

### 4.4 Main shutdown — the satellite stays

```mermaid
sequenceDiagram
    participant O as operator
    participant K as kingdom-node
    participant S as satellite-node
    O->>K: systemctl stop ensemble-main
    K->>K: manager stops, satellites are NOT stopped
    K-->>O: main exited
    Note over S: still serving /views/livez
    O->>S: discover via descriptor file or health endpoint
    S-->>O: 200 identity, main_reachable false
```

### 4.5 Operator stop/restart by identity (DEFERRED)

```mermaid
sequenceDiagram
    participant A as operator (satellite.sh or agent tool)
    participant M as SatelliteManager
    participant S as satellite-node
    A->>M: satellite restart views (node id)
    M->>M: authorize and audit
    M->>S: STOPPING (SIGTERM, drain)
    S-->>M: exited
    M->>S: STARTING from current/
    S-->>M: healthy
    M-->>A: result plus audit row
```

Optional sixth flow (the accepted gap): a satellite crash while the kingdom-node is down is not detected until the main returns; no diagram is needed beyond §16's single statement.

---

## §5 The Empyrea seam — descriptor / identity / control verbs (DEFERRED, `E6`)

`E4` names the topology: a satellite is a **satellite-node**, the ensemble main is the **kingdom-node**. `E6` asks for the MINIMAL seam now: a descriptor, not a protocol.

**What the descriptor exposes (exactly).**

| Field | Value / format | Why |
|---|---|---|
| `node_id` | `sat-<name>-<12hex>` (hex = sha256 of install slug + host + name) | Stable address across restarts; verbs address it. |
| `kind` | `satellite-node` | Topology discriminator. |
| `role` | e.g. `public-surface` | What the node does. |
| `release` / `version` | release dir basename + `__version__` | Version coupling evidence (D5). |
| `bind` | `host:port` | Reachability (e.g. `192.168.1.151:9850`). |
| `started_at` | UTC ISO | From the process start/boot epoch. |
| `manager` | `kingdom-node:<id>` | Who supervises. |
| Operational extras (allowed, not required) | `pid`, `start_time`, `health`, `last_probe_at`, `manifest_sha256` | Adoption + debugging. |

**Where it is exposed.**
1. The satellite's own health body at `/views/livez` (additive `identity` object; existing keys unchanged, `standalone_public_app.py:147,:171-217`).
2. A descriptor JSON file `<install>/data/satellites/<name>.json`, written by the manager on every transition AND by the satellite itself at boot (so it exists when the kingdom-node is down).
3. The manifest-derived static descriptor inside the release.

**Identity verbs.** `satellite status|restart|stop <name | node_id>`; on-host the name is sufficient, the node id is the cross-node address.

**What is NOT defined here.** The transport and protocol between nodes, discovery beyond the descriptor location, authentication between an outer supervisor and a node, event/telemetry format, and any Empyrea-level scheduling. **Constella/Empyrea owns the protocol**; this seam only guarantees the descriptor's fields and the verbs' identity addressing so the future outer supervisor can discover, adopt and restart a satellite-node without redesign.

**Negative controls (must pass; AC14).**
- **(a) Descriptor discoverable with the kingdom-node DOWN.** With the main stopped: read `<install>/data/satellites/views.json` and GET `/views/livez` → identity present; no DB, no main, no `systemctl`.
- **(b) Restart by identity works against an ADOPTED node.** Start the satellite outside the manager (or leave it running across a main restart), let the manager ADOPT it (`adopted=true`), then `satellite restart <node_id>` → stop + start succeed, proving identity addressing is independent of spawn provenance.

---

## §6 Environment isolation & the satellite manifest (D4)

### 6.1 Manifest schema

```yaml
# daemon/satellites/manifests/views.yaml  (release-versioned; read from current/)
name: views
kind: satellite-node
role: public-surface
argv: ["{release}/.venv/bin/python", "-m", "daemon"]   # release-relative; resolved at start
bind: {host: 192.168.1.151, port: 9850}
env_allow:                     # NAMES only; logic moved from ensemble-views:137-157
  [SYSTEM_ENCRYPTION_KEY, POSTGRES_DB, POSTGRES_USER, POSTGRES_PASSWORD, POSTGRES_HOST,
   POSTGRES_PORT, ENSEMBLE_POSTGRES_ENV_OVERRIDE, PATH, HOME, LANG, MALLOC_ARENA_MAX]
env_unit_owned:                # from ensemble-views:178-185 + the drop-in (:121-172)
  ENSEMBLE_LIVE_VIEWS_STANDALONE_ROLE: public-surface
  ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_HOST: 192.168.1.151
  ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_PORT: "9850"
  ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES: "0"
  ENSEMBLE_RAM_GUARD: "0"
  ENSEMBLE_LIVE_VIEWS_EXTERNAL_BASE_URL: https://view.ensem.dev
  FORWARDED_ALLOW_IPS: <the five proxy IPs>
health: {path: /views/livez, interval_s: 15, timeout_s: 2, stale_after: 3}
restart: {policy: on-failure, backoff_s: [10, 30, 90, 300], crash_loop_max: 5, crash_loop_window_s: 600}
version_policy: strict         # loose reserved (D5)
resources: {memory_high: 1G, memory_max: 1600M, cpu_quota: 200%}
unit: {name_template: "ensemble-satellite-{name}.service", kill_mode: mixed, timeout_stop_s: 90}
```

### 6.2 Rules

- The manifest is the **only** env source. Main env is never copied wholesale (INV-4).
- `.env` values win over inherited values for allow-listed names; unit-owned names win over `.env` (today's house rule, `ensemble-views:282-303`).
- The main's own `os.environ` must NOT gain public-surface markers. **There is NO main-side assertion today (verified gap).** Recommend: at the main's lifespan start, if any manifest `env_unit_owned` key is present in the main's env, log an anomaly (warn, not refuse — refuse could brick a boot).
- **Secret-handling surface (flagged).** Today's allow-list includes `SYSTEM_ENCRYPTION_KEY` and `POSTGRES_*`: the satellite can decrypt the DB credential store. Per-satellite credentials (KMS handle / env-ref) are a LATER seam; this design only states the exposure and does not widen it.

---

## §7 Version coupling, roll policy & retention (DEFERRED, D5)

**Today.** `PartOf=ensemble-main.service` (`ensemble-views.service:14`) couples the versions by restarting the views unit with the main. After migration this coupling is gone: the satellite survives the promote restart and can run the OLD release.

**Detection surface.** `/views/livez` exposes `version` and `stale`; the version-parity gate answers **503 `stale-version` at the request level and stays alive** (`standalone_public_app.py:360-363,:691-730`). The satellite is never exited for skew (guideline non-negotiable: skew is refused at request level, never exit).

**Policy.** `strict` is the default: a satellite's release must equal the main's release. `loose` is a reserved manifest field (no behavior in v1).

**Graceful roll.**

1. Trigger: manager observes `satellite.version != main.__version__` (or release dir differs).
2. State → `ROLLING`; audit opener.
3. Drain/stop: SIGTERM, uvicorn graceful shutdown, bounded by `TimeoutStopSec=90`.
4. Start from the NEW `current/` (manifest argv resolves `{release}` at start time).
5. Verify: health 200 AND version == main AND descriptor rewritten. Failure → keep/restart the old release, anomaly, backoff, retry.

**Timing relative to promote.** Promote stops the main, swaps `current`, starts the main, runs the health gate, commits, then retention (`promote.sh:1241`). The roll starts only after the main's readyz is green and the promote has committed: the roll is bounded (default 5 min) and **never blocks the promote gate**.

**Retention interaction (RS2).** `RETENTION_KEEP=3` protects the `current` target and the journal `previous` (`lib.sh:425`, `promote.sh:1241,:1520`, `rollback.sh:464`). A running satellite can be executing release N−1 while the main is N: a lazy import from an evicted dir would crash it. Strict roll bounds the lag to one promote, but retention runs before the roll completes → a race. **Recommendation (deferred item 7):** the satellite writes a hold file `<install>/data/satellites/holds/<release>` at start and removes it at exit; `retention_evict` gains a `held` reason for it (it already reports `held`/`held_reasons`, `lib.sh:12682`). That is a small promote-side change in Phase 2.

**Migration side-benefit.** The install-root wrapper copy staleness gap (`docs/runbooks/ensemble-views-standalone.md:88-106`) disappears: the wrapper logic lives in the daemon code read from `current/`.

---

## §8 Health, supervision & crash handling (DEFERRED, D6)

| Parameter | Value | Rationale |
|---|---|---|
| Probe | GET `/views/livez`, 2 s timeout, every 15 s | Same cadence as today's `main_reachable` refresh (`standalone_public_app.py:889-912`). |
| Healthy | 200 (serving / main-unreachable / degraded) | The endpoint answers → the process is alive. |
| Degraded | 503 (`db-unreachable`, `disabled`, `stale-version`) | Mark STALE; **do not restart**: skew is a request-level refusal by doctrine. |
| Stale | 3 consecutive transport failures | Anomaly (minor), keep the process. |
| Crashed | pid dead OR `(pid, start_time)` mismatch | Authoritative over probes. |
| Restart backoff | 10 → 30 → 90 → 300 s cap | Maps today's `RestartSec=10` (`ensemble-views.service:31`). |
| Crash-loop | 5 restarts / 10 min → FAILED | Terminal; anomaly (major) + audit; operator only. |
| Exit-code mapping | 78 → FAILED immediately (config refusal, today `RestartPreventExitStatus=78`); 75 → retry without crash-loop count (today `RestartPreventExitStatus=75`); 143 → clean stop (`SuccessExitStatus=143`) | Preserves today's unit semantics (`ensemble-views.service:31,:35,:36`). |
| Restart policy | `on-failure` | Same as today. |

The transient unit carries **no `Restart=`** (INV-2): the manager is the only supervisor. `systemd` only owns the cgroup and the process's unit membership.

---

## §9 Operator control surface (DEFERRED, D7)

| Verb | Address | Effect | Who |
|---|---|---|---|
| `satellite list` | — | Table: name, node id, state, version, pid, bind, health, manager | Any authorized agent / operator |
| `satellite status <name\|node_id>` | identity | Descriptor + last probe + row | Any authorized agent / operator |
| `satellite restart <id>` | identity | Stop + start, audited | Leader-class agent / operator |
| `satellite stop <id>` | identity | Stop, audited | Leader-class agent / operator |
| `satellite stop-all` | — | Stop every satellite for host maintenance; the main keeps running | Operator only |

**Surfaces.** (1) The agent tool `satellite_*` (same authorization family as the service tools: team-membership gate `daemon/tools/_auth.py:90`; mutating verbs restricted further, §11). (2) A daemon REST route for the CLI/scripts. (3) `scripts/satellite.sh` for the operator: `status`/`list` MUST work with the kingdom-node DOWN by reading the descriptor file and probing the satellite's health endpoint directly (D7 discovery requirement); `restart`/`stop` require the main (they are manager operations).

**What `systemctl stop ensemble-main` leaves running.** The satellite, serving `/views/livez` (200 with `main_reachable:false`), reachable on its bind. Discovery: descriptor file + health endpoint; the OS-level `systemctl status ensemble-satellite-views.service` is an honest fallback view but NOT the supported surface.

**Rogue-containment parity.** The satellite unit name (`ensemble-satellite-…`) must be added to `LIVE_NAME_PATTERNS` (`_systemctl_guard.py:202-209`) so agents remain refused raw `systemctl` on it; the only agent path is the gated `satellite_*` tool. The tool must never shell out to `systemctl` with agent-supplied names, and must refuse names outside the manifest set.

**Authorization.** Default agent surface = `list`/`status` only. `restart`/`stop` require leader-class or an explicit allow-list entry (Q1). `stop-all` is operator-only. Every mutating call writes an audit row.

---

## §10 Security, privilege & audit (DEFERRED, D9)

| Topic | Today | Satellite design |
|---|---|---|
| OS user | `User=nea` (`ensemble-views.service:18`) | Same user; no privilege change. |
| Cgroup limits | `MemoryHigh=1G`, `MemoryMax=1600M`, `CPUQuota=200%` (`:157-159`) | Same values as manifest defaults, applied as transient-unit properties (D8). |
| Sandbox | Full `[Service]` sandbox block (`:78-153`) | A transient unit can carry many of the same properties (`ProtectSystem=full`, `NoNewPrivileges=yes`, `PrivateTmp`, `ReadWritePaths=…/data`); each directive must be verified at build time and unsupported ones listed as **honest gaps** — never claimed. |
| Rogue containment | Agent `systemctl` refused on ensemble units (`_systemctl_guard.py:202-209`); `systemd-run` refused to agents (`:448`) | Same guard; add the satellite unit family; satellite control only through the gated tool. |
| Audit trail | No satellite/service lifecycle audit table; `service_tracking` rows only | NEW `satellite_audit_events` (pattern: `daemon/api.py:1644-1714`): node id, verb, from/to state, pid, start_time, release, actor, result, ts. No secrets. |
| Env isolation | Isolation by construction; NO main-side assertion | INV-4 + the new assertion (§6.2). |
| Secrets | `SYSTEM_ENCRYPTION_KEY` + `POSTGRES_*` in the allow-list | Unchanged in v1; per-satellite credentials = later seam (KMS handle / env-ref pattern exists). |

---

## §11 Resource accounting (DEFERRED, D8)

- **The real bound** of a satellite is its own cgroup (`MemoryMax=1600M`, `CPUQuota=200%`): the kernel enforces it; the daemon does not need to.
- **The RAM-guard gap (verified).** A satellite in its own cgroup is NOT in the daemon's anon footprint and NOT in the guard's registry/ledger unless registered (`ram_guard/guard.py:649-666`); the views unit pins `ENSEMBLE_RAM_GUARD=0` (`ensemble-views.service:50-60`). Today the RAM guard simply does not see the views process.
- **Recommended treatment.** (1) Keep the cgroup limits. (2) Register an **accounting-only** record so `/resources` and dashboards can see the satellite; never put it in the fleet admission budget (a permanent 1.6 GB resident would permanently shrink spawn headroom by exactly that much). (3) Keep `ENSEMBLE_RAM_GUARD=0` and `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0` pinned as unit-owned values (the boot sweep is host-wide prefix-only and has reaped sibling lanes).
- If a future ruling wants satellites inside the fleet budget, it is a separate D ruling (Q2) because it changes the admission math for every agent.

---

## §12 Migration from `ensemble-views.service` (DEFERRED, D10)

**The release that ships the manager**: installs the manifest; the main adopts/starts the satellite; `ensemble-views.service` is retired.

**Zero-downtime feasibility: NOT feasible. Be honest.**
- A running process cannot be moved between cgroups.
- `systemctl disable` removes wants-symlinks only; an ACTIVE unit keeps `PartOf=ensemble-main.service`, so the next main restart would still stop it.
- Stopping the old unit tears down its cgroup → the process dies.

**Procedure (one maintenance window, ~30–90 s of public-surface downtime).**
1. Operator (agents are refused, `_systemctl_guard.py`): `systemctl disable --now ensemble-views.service`.
2. Main is already running the new release with the manager: it sees ABSENT and STARTS the satellite (transient unit).
3. Verify: `/views/livez` 200 + `version` == main + edge probe `https://view.ensem.dev/views/public/...` + descriptor file.
4. Remove/mask the old unit file, `daemon-reload` (so nothing re-wants it).
5. Update docs and the handover.

**What stays unchanged.** The edge objects (selectorless Service `ensemble-views`, Endpoints `192.168.1.151:9850`, two HTTPRoutes for `view.ensem.dev`), the ufw five rules 9850 from 192.168.1.101-105 (`docs/runbooks/ensemble-views-standalone.md:235-247`), the bind `192.168.1.151:9850`, and the env facts (allow-list values).

**Docs to update.** `docs/runbooks/ensemble-views-standalone.md`; `docs/guidelines/guideline-live-views-standalone.md` (its rule "The unit is the only supported start path" `:64` must be rewritten; the non-negotiable "separate process" `:9-14` stays); the devops handover.

**Install-root wrapper.** The staleness problem (`ensemble-views:88-106`) disappears with the wrapper.

**Rollback of the migration.** Re-enable the old unit and stop the satellite (the release is still on disk until retention).

---

## §13 Portability (DEFERRED, D11)

The rule from the seam map: *"Any mechanism landing now keeps its ACCOUNTING portable and puts platform-specific ENFORCEMENT behind an interface"* (`.agents/shared/planning/portability-seam-map/seam-map.md:108-109`).

| Platform | Adapter | Enforcement |
|---|---|---|
| **Linux** | Transient systemd service unit (`systemd-run`), properties for cgroup limits/sandbox | Full: cgroup limits, unit ownership, journal |
| **macOS** | Detached session via python3 double-fork + `os.setsid()` (stock macOS has no `setsid(1)`, `docs/deployment.md:786,:1035`; launchd child-process death incident `docs/incidents/launchd-service-child-process-death.md`; detach-before-stop helper `docs/deployment.md:925`) | None: limits declared, `limits_supported=False`, logged; accounting only |
| **Windows** | No arm | Declared unsupported by the seam map (`seam-map.md:194-195`: ZERO Windows arms; B2 is a redesign) |

The interface: `SatellitePlatform.spawn(spec) -> Handle`, `adopt(identity) -> Handle | None`, `probe(handle) -> Health`, `stop(handle)`, `describe() -> Descriptor`, `limits_supported -> bool`. All state, identity, descriptor and control logic above it is platform-neutral (INV-7).

---

## §14 Phases (wide scope — the narrowed change covers only the start-time slice of Phase 1)

| Phase | Objective | Tasks | Gate / evidence | Rollback |
|---|---|---|---|---|
| **0** | Preconditions and seams | Manifest schema; node identity + descriptor fields; `SatellitePlatform` interface; the state machine as a spec; confirm polkit `StartTransientUnit` coverage (Q3); confirm the wrapper exec line (Q4) | Design review by the Emperor; no behavior change | n/a (design) |
| **1** | Manifest + manager core + public-views cutover | `satellite_tracking` + audit migration `.sql`; manager (adopt/start/probe/stop) with lock; Linux adapter; manifest for views; migration procedure (§12); docs | AC1–AC6, AC12; rollback = re-enable the old unit | re-enable the old unit |
| **2** | Version roll on promote + retention coupling | Version detection; graceful roll; hold file + `retention_evict` held reason; bounded roll | AC7, AC8; no eviction of a running release | policy flag back to loose |
| **3** | Operator surface + audit + security parity | `satellite_*` tool; REST route; `scripts/satellite.sh`; audit rows; guard name family; authorization | AC9–AC11; rogue-containment tests | remove the tool surface |
| **4** | Portability adapter + macOS stance | macOS detached-session arm; `limits_supported` honest reporting; platform conformance tests (Linux) | AC13; macOS documented as accounting-only | drop the macOS arm |

---

## §15 Risks & the accepted trade-off (wide scope)

**The accepted trade-off (`E5`):** supervision exists only while the kingdom-node is up. A satellite that crashes while the main is down stays down until the main returns. The Emperor ruled this accepted; the later Empyrea-level outer supervisor across nodes covers it. Nothing is built for it now. Today's `ensemble-views.service` would have restarted it (`Restart=on-failure`, `RestartSec=10`); under this design it does not, because there is no supervisor running.

| ID | Risk | Impact | Mitigation |
|---|---|---|---|
| RS1 | Roll timing vs the promote window (roll not finished → old version serving) | Medium | Strict policy; bounded roll after commit; `stale-version` 503 keeps the surface honest meanwhile |
| RS2 | Retention evicts a release a running satellite is executing (lazy import → crash) | High | Hold file + `retention_evict` held reason (Phase 2); strict roll bounds lag |
| RS3 | Double-spawn race (manager + operator or two managers) | High | Lock + partial UNIQUE + `(pid, start_time)` token + port claim (INV-3) |
| RS4 | Detachment failure (`setsid`-only) → satellite dies with the main | High | Transient unit on Linux (cgroup leaves the main tree); tests assert main stop leaves the satellite |
| RS5 | Rogue-guard interaction: agents must not regain raw `systemctl` via the new tool | High | Guard family includes the satellite units; tool never forwards raw names; gated verbs |
| RS6 | Env isolation drift (main env gains public markers) | Medium | INV-4; manifest-only child env; new main-side assertion |
| RS7 | Sandbox parity: transient units cannot express every `[Service]` directive | Medium | Verify each; list honest gaps; no over-claim |
| RS8 | RAM ledger blind spot (satellite invisible to the guard) | Low | Accounting-only registration; cgroup limits are the bound |
| RS9 | Migration downtime at cutover | Medium | One window; documented; rollback re-enables the unit |
| RS10 | macOS/Windows gap | Low | Accounting portable; enforcement behind the adapter; declared unsupported (D11) |

*(RS numbering is descriptive; it maps to D-IDs in §20.7.)*

---

## §16 Success criteria / verification (wide scope)

- **AC1** Main stop leaves the satellite serving: after `systemctl stop ensemble-main`, `GET /views/livez` → 200 within 2 s, and the process's cgroup path is not the main's.
- **AC2** Single instance: N concurrent manager boots / operator starts → exactly one active `satellite_tracking` row and one live pid.
- **AC3** Adoption: a satellite started outside the manager is adopted (`adopted=true`) and is NOT spawned a second time.
- **AC4** Health: killing the satellite while the main is up → restart within backoff + 60 s, audit row present.
- **AC5** Crash-loop: 5 failures / 10 min → FAILED, anomaly, no further restarts.
- **AC6** Config refusal: exit 78 → FAILED immediately (no retry storm).
- **AC7** Stale roll within the promote window: after a promote, the satellite's `version` equals the main's within the roll deadline (default 5 min), with audit `rolled`.
- **AC8** Retention safety: `retention_evict` never removes the release a running satellite holds.
- **AC9** Operator verbs: `list/status/restart/stop/stop-all` behave as specified; every mutation has an audit row.
- **AC10** Discovery with the kingdom-node down: descriptor file + health endpoint answer; `scripts/satellite.sh status` works with no daemon.
- **AC11** Rogue containment: an agent's `systemctl stop ensemble-satellite-views` is refused exactly as `ensemble-views` is today.
- **AC12** One deployment unit: a fresh host installs/starts ONLY the ensemble main; the satellite appears with no second unit or script.
- **AC13** Portability: the platform-neutral test suite passes with a fake adapter; the Linux adapter passes the real-arm tests; macOS reports `limits_supported=False` honestly.
- **AC14** Empyrea seam negative controls: (a) descriptor readable with the kingdom-node down; (b) restart-by-identity works on an adopted node.
- **AC15** Env isolation: the main's env contains no manifest unit-owned public marker (assertion fires in a negative test).

---

## §17 Open questions & UNKNOWNs (wide scope)

| # | Question | Under answer A | Under answer B |
|---|---|---|---|
| Q1 | Who may call mutating satellite verbs from an agent? (D7) | Leader-class only (default here) | An explicit allow-list; the tool checks it and audits |
| Q2 | Should satellites count against the RAM-guard fleet budget? (D8) | No (default here): cgroup limits only, accounting-only | Yes: the fleet formula must reserve ~1.6 GB permanently; needs a new D ruling |
| Q3 | Does the existing polkit `manage-units` rule cover `StartTransientUnit` for `ensemble-satellite-*`? | Yes → no polkit change | No → add a rule at install time (adopt-unit pattern `:247`) |
| Q4 | What exactly does the wrapper exec at the end? | If it execs `launcher.sh`, the manifest argv must replicate the pins (it does) | If it execs the daemon module directly, argv is `python -m daemon` |
| Q5 | Does the 15 s `main_reachable` refresh stay after migration? | Yes, unchanged | If the main probe is dropped, the descriptor's `manager` field carries the identity |
| Q6 | macOS enforcement scope (D11) | Declared-only, logged (default here) | Defer macOS entirely; document it |
| Q7 | Satellite name choice beyond `views` (D12) | `views` now, `mcp-client` later (Emperor names each new satellite) | — |
| Q8 | Strict vs loose version coupling (D5) | Strict (default here) | Loose: satellite may lag; not recommended |

**UNKNOWNs:** the wrapper exec line (Q4); polkit transient coverage (Q3); XFF topology (runbook says UNVERIFIED); the exact sandbox directives a transient unit accepts on systemd 255 (verify at build); whether `systemd-run` over the system bus is covered by the existing polkit `manage-units` rule for `ensemble-*.service` (`adopt-unit.sh:247`).

---

## §18 THE EMPEROR'S DECISIONS (binding) — E1–E6

These are **HIS decisions**, taken from his words. They are not re-litigated; every D-block below operates inside them. E4 and E5 are quoted verbatim.

| ID | Ruling | His words where verbatim |
|---|---|---|
| **E1** | ONE DEPLOYMENT UNIT — the operator installs/starts the ensemble main only; the main starts+manages satellites at its own start. | "ensemble-view as service have good but bad also, it make user need to deploy 2nd service (3rd service...). Actually I want it a process started/managed by ensemble when ensemble start (later will have mcp_client run too)." |
| **E2** | A SATELLITE IS AN INDEPENDENT PROCESS, NOT A SUBPROCESS — survives main shutdown/restart; not in the main's session/process group; no main signals. | "Note that they won't shutdown when ensemble shutdown, a process not a sub process." |
| **E3** | THE MAIN MANAGES THEM — adopt-or-start at boot (never double-spawn), health-monitor, restart on crash, operator control (list/status/restart/stop) through the daemon/CLI — not `systemctl`. | (paraphrase of the requirement; the words above are his) |
| **E4** | satellite = **satellite-node**, main = **kingdom-node**. Use these names throughout. | "we will make them become a part of empyrea anyway. satellite still a node (satellite-node), ensemble is (kingdom-node), it a bigger system later and will cover the trade-off when implemented." |
| **E5** | TRADE-OFF ACCEPTED: "supervision only while the kingdom-node is up" will be covered by the LATER Empyrea-level system (an outer supervisor across nodes). NO local workaround now — no extra local watchdog, no second supervisor. State the gap once, cite the ruling, stop. | "supervision only while the kingdom-node is up" (trade-off accepted; the outer system covers it later) |
| **E6** | THE EMPYREA SEAM — each satellite-node carries a stable node identity + a discoverable health/descriptor: at minimum node id, `kind=satellite-node`, role, release/version identity, bind, started-at, `manager=kingdom-node:<id>`; control verbs (status/restart/stop) are expressed against that identity so a future outer supervisor can discover, adopt and restart a satellite-node WITHOUT redesign. This is a descriptor, NOT a protocol. Negative controls: (a) descriptor discoverable with the kingdom-node DOWN; (b) restart by identity works against an adopted node. | (paraphrase of the requirement; the words above are his) |

**Vocabulary consequence (E4).** Every identifier, log line, table, tool name and descriptor field uses `satellite-node` / `kingdom-node` (and the short forms `satellite` / `kingdom`). No "slave", "child", "worker-service" or "sidecar" vocabulary is introduced. "Empyrea" appears only as the future outer system; it is not a shipped component today (`daemon/services/ari_managing_empyrea.py` is env-gated).

**Hard limits these impose on the lane (D-blocks may not violate).**
- No `systemctl` as the supported control surface (E3) — the daemon/CLI is the surface.
- No local workaround for the main-down supervision gap (E5) — no watchdog, no second supervisor.
- The seam is a descriptor, not a protocol (E6) — Constella/Empyrea owns the protocol.

---

## §19 The lane's decisions D1–D13 (options → recommendation → reversibility)

### 19.1 Summary table

| ID | Question | Recommended pick | Reversibility | Default if silent | Owner | Deferred? |
|---|---|---|---|---|---|---|
| D1 | Detachment mechanism per OS ("not a subprocess") | Linux: transient systemd service unit via `systemd-run` (system bus); macOS: detached double-fork + `os.setsid` (limits declared, not enforced); Windows: unsupported | Medium (behind `SatellitePlatform`) | Transient unit on Linux | Lane (Emperor ratifies) | **Partially** — a start mechanism is needed by the narrow change; the per-OS stance/limit story is deferred |
| D2 | Adoption & single-instance guarantee | Stable derived node id + `satellite_tracking` row (partial UNIQUE on name for active states) + `(pid, start_time)` token + health probe + port claim, all under one advisory lock | Low (schema + state machine) | As recommended | Lane | **YES** (deferred item 4) |
| D3 | Manager placement + boot wiring | Manager in the main daemon (`daemon/services/satellites/`), started from the lifespan after the DB is ready; role-guarded to the FULL main role (never the public-surface role) | Low | As recommended | Lane | **No** (placement survives; DB-row/role machinery deferred) |
| D4 | Satellite manifest | Release-versioned YAML in `daemon/satellites/manifests/<name>.yaml`, read from `current/`; allow-list + unit-owned env move from the wrapper into the manager; main env never gains surface markers; secret surface flagged, unchanged in v1 | Medium (manifest is data) | As recommended | Lane | **YES** (the 19-name allow-list + full schema) |
| D5 | Version coupling & roll timing | `strict` default (satellite release == main release); `loose` reserved; roll runs AFTER the promote health gate/commit, bounded, never blocks promote; retention hold file | Medium (policy flag) | `strict` | Emperor (policy) | **YES** (deferred items 3 and 7) |
| D6 | Supervision / restart + crash-loop | Probe 15 s / 2 s timeout / 3 strikes → STALE; backoff 10→30→90→300 s; crash-loop 5 / 10 min → FAILED; exit 78 → FAILED immediately, 75 → retry without crash-loop count; transient unit carries NO `Restart=` | Low (lifecycle semantics) | As recommended | Lane | **YES** (deferred items 1 and 2) |
| D7 | Operator control surface + discovery with kingdom-node down + auth/rogue containment | Verbs `satellite list\|status\|restart\|stop\|stop-all`; list/status default for agents, mutating gated (leader-class or explicit allow) and audited; stop-all operator-only; `scripts/satellite.sh` reads descriptor + probes with main down | Medium | Leader-class only for mutating (Q1) | Emperor (Q1) | **YES** (deferred item 5) |
| D8 | Resource accounting | Per-satellite cgroup limits in the manifest (defaults 1G / 1600M / 200%); RAM guard = accounting-only registration, never admission-budgeted; keep the two pins | Medium | Accounting-only (Q2) | Emperor (Q2) | **YES** (deferred item 6) |
| D9 | Security & audit | Same OS user (`User=nea`); transient unit carries sandbox directives it honestly supports (gaps listed, never claimed); NEW `satellite_audit_events` table; env-isolation invariant + a NEW main-side assertion (none exists today) | Low (audit schema) | As recommended | Lane | **YES** (audit table + assertion) |
| D10 | Migration from `ensemble-views.service` | One maintenance window at cutover; zero-downtime is NOT feasible; docs + handover; rollback re-enables the old unit | Medium (rollback exists) | One window | Lane (operator executes) | **YES** |
| D11 | Portability seam | `SatellitePlatform` adapter: ACCOUNTING portable (DB, descriptor JSON, node identity, state machine), ENFORCEMENT behind the interface (Linux transient unit; macOS declared-no-enforcement; Windows none) | Low (interface contract) | As recommended | Lane | **YES** (full adapter; the narrow change may inline Linux) |
| D12 | Naming & node identity | Names: `views` today, `mcp-client` later. Node id `sat-<name>-<12hex>`; kingdom id `kdg-<12hex>`; descriptor fields exactly per E6 (+ operational extras) | Low (identity format) | As recommended | Lane (Emperor: name choice) | **Partially** — vocabulary survives; node/kingdom ids + descriptor deferred (item 4/8) |
| D13 | Runtime state store | NEW table `satellite_tracking` (+ migration `.sql`); reuse the adopt-by-`(pid, start_time)` reconciliation PATTERN, not the `service_tracking` table itself (different lifecycle semantics) | Low (schema) | As recommended | Lane | **YES** (deferred item 4) |

### 19.2 D1 — Detachment mechanism per OS ("not a subprocess" enforced)

**Question.** How do we make a satellite a *non-subprocess* that survives the main's stop/restart, leaves the main's session/process group, and receives none of the main's signals — on Linux, macOS and Windows?

**Options.**
- **A. `setsid`-only / `start_new_session=True`.** Rejected: `setsid` does NOT leave the cgroup; the boot sweep and unit stop are cgroup-scoped (`boot_subprocess_sweep.py:31`; O8 audit `docs/investigations/2026-10-18-o8-stale-subprocess-sweep-and-killmode-audit.md:39,:85,:90`). A satellite started this way dies with the main.
- **B. `KillMode=process` on the main unit.** Rejected: the process stays in the main's cgroup; the sweep still reaches it; and `KillMode=mixed` (today's) already only TERMS the launcher.
- **C. Linux: transient systemd service unit `ensemble-satellite-<name>.service` created by the kingdom-node via `systemd-run` (system bus).** The unit is in its own cgroup/session; the main's stop does not touch it; no `Restart=` (INV-2 — the manager is the only supervisor). The existing polkit `manage-units` rule for `ensemble-*.service` is expected to cover it (`adopt-unit.sh:247`) — **UNKNOWN until build (Q3)**.
- **D. macOS: detached-session double-fork + `os.setsid`** (stock macOS has no `setsid(1)`, `docs/deployment.md:786,:1035`); launchd deferred. Limits declared, not enforced (`limits_supported=False`).
- **E. Windows: unsupported** (seam map `seam-map.md:194-195`: ZERO Windows arms).

**Facts/evidence.** `scripts/systemd/ensemble-views.service:14` `PartOf=ensemble-main.service` is what couples versions today; `scripts/stop-ensemble.sh:765-836` stops via unit → cgroup SIGKILL; `boot_subprocess_sweep.py:5-20,:31` is cgroup-membership-based; `systemd-run` is already used daemon-internally (`_systemctl_guard.py:158,:448`; `manager.py:7446,:7494`) while agent-initiated `systemd-run` is refused; transient scopes outside the unit cgroup survive unit stops (O8 audit). `docs/deployment.md:925` macOS detach-before-stop helper.

**Recommendation.** **C on Linux, D on macOS, E on Windows — behind the `SatellitePlatform` interface (D11).** The transient unit is the only mechanism that actually leaves the main's cgroup on Linux; `setsid`-only and `KillMode=process` are both insufficient and are rejected for that reason.

**Reversibility.** Medium — the mechanism sits behind `SatellitePlatform`, so a future mechanism (e.g. a launchd arm on macOS) is a new adapter, not a rewrite. The Linux arm is load-bearing for AC1.

**Default if silent.** Transient unit on Linux; declared-no-enforcement on macOS; unsupported on Windows. **Owner.** Lane (Emperor ratifies the OS-support stance).

### 19.3 D2 — Adoption & single-instance guarantee

**Question.** How do we guarantee at most one live process per satellite name per host, and adopt an already-running one instead of spawning a second?

**Options.**
- **A. Process scan + spawn if absent.** Rejected: race-prone; no identity token; double-spawn under concurrent boots.
- **B. Pidfile only (`VSCodeServerManager` style).** Rejected: pidfiles go stale; no start-time token; no health proof.
- **C. Stable derived node id + `satellite_tracking` row (partial UNIQUE on name for active states) + `(pid, start_time)` token + health probe + port claim, all decided under one advisory lock.** Recommended. Reuses the proven reconciliation pattern (`service_reconciliation.py:148-149,:232-248,:283`) and the port-claim primitive (`port_ownership.py:19-20,:131`); the partial-UNIQUE shape is the `service_tracking` one (`models.py:124,:133,:142-158,:173`).
- **D. Reuse `service_tracking` itself.** Rejected: different lifecycle semantics (satellites survive the main; service_tracking rows are daemon-scoped). D13 keeps them separate.

**Facts/evidence.** `service_tracking` partial UNIQUE `idx_service_tracking_name_active` on name for active states (`models.py:142-158`); reconciliation adopts rows by `(pid, start_time)` and marks dead/recycled EXITED (`service_reconciliation.py:148-149,:232-248`); `get_process_start_time` cross-platform token (`service_spawner.py:235`); port claim files at `/tmp/ensemble-port-claims-<uid>` (`port_ownership.py:19-20`); lock discipline is the house pattern for exactly this race.

**Recommendation.** **C.** Adoption is by identity + token + probe, never by "is a process running"; the lock + partial UNIQUE + port claim close the double-spawn race (RS3).

**Reversibility.** Low — the state machine, the table shape and the lock discipline become load-bearing; changing them later is a migration. **Default if silent.** As recommended. **Owner.** Lane.

### 19.4 D3 — Manager placement + boot wiring

**Question.** Where does the SatelliteManager live, and how is it wired into boot — including the rule that it must not start on the public-surface role?

**Options.**
- **A. A separate daemon process / sidecar.** Rejected: contradicts E1 (one deployment unit) and re-introduces a second supervisor (E5 forbids).
- **B. Inside the main daemon, started from the lifespan after the DB is ready; role-guarded to the FULL main role.** Recommended. The manager needs the DB (`satellite_tracking`, audit) and the install root; it must never run on the public-surface role (which has no DB ownership of this kind and would double-manage).
- **C. Started before the DB.** Rejected: the manager cannot adopt/start without the durable row.

**Facts/evidence.** `daemon/manager.py` coordinates lifecycle, repositories, queues; the lifespan mounts services after DB readiness (the house pattern); the public-surface role is a different process (`standalone_public_app.py`); §1.4 confirms no satellite vocabulary exists in `daemon/` today, so this is greenfield placement.

**Recommendation.** **B.** Boot wiring = the main unit's own start; the manager is role-guarded so a misconfigured public-surface process never manages satellites.

**Reversibility.** Low — placement determines ownership of the durable rows. **Default if silent.** As recommended. **Owner.** Lane.

### 19.5 D4 — Satellite manifest (release-versioned)

**Question.** Where does a satellite's argv, env, health, restart, version policy and limits live, and who owns the env-isolation invariant?

**Options.**
- **A. Hard-coded in the daemon.** Rejected: per-satellite values (bind, limits) and version coupling need release-versioned data; hard-coding loses the release pointer.
- **B. In the unit file / wrapper (today's model).** Rejected: the wrapper-copy staleness gap (`docs/runbooks/ensemble-views-standalone.md:88-106`) is exactly what this design removes; unit files cannot carry release-relative argv.
- **C. Release-versioned YAML manifest `daemon/satellites/manifests/<name>.yaml`, read from `current/`.** Recommended. The ONLY source of argv, env allow-list, unit-owned env, bind, health probe, restart policy, version policy, cgroup limits (INV-4/INV-5).
- **D. Move the allow-list logic but keep `.env` re-read.** Rejected: today's wrapper refuses `.env` re-read (`ensemble-views:350-374`); the manager must build env from the manifest + install `.env` once, not re-read at runtime.

**Facts/evidence.** Wrapper `ALLOWED_ENV_NAMES` (`ensemble-views:137-157`), `UNIT_OWNED_ENV_NAMES` (`:178-185`), env loop (`:282-303`), role guard exit 78 (`:325-338`), `.env` re-read refused (`:350-374`); drop-in carries `ENSEMBLE_LIVE_VIEWS_EXTERNAL_BASE_URL` + `FORWARDED_ALLOW_IPS` (runbook `:121-172`); cgroup limits `MemoryHigh=1G`, `MemoryMax=1600M`, `CPUQuota=200%` (`ensemble-views.service:157-159`); sandbox block `:78-153`.

**Env-isolation invariant (INV-4).** The satellite's env is built ONLY from the manifest's allow-list + unit-owned values read from the install `.env`; the main's `os.environ` is never copied wholesale, and the main's own env never gains public-surface markers. **There is NO main-side assertion today (verified gap, §1.4).** Recommend: at the main's lifespan start, if any manifest `env_unit_owned` key is present in the main's env, log an anomaly (warn, not refuse — refuse could brick a boot). AC15 pins this.

**Secret surface (flagged, not widened).** Today's allow-list includes `SYSTEM_ENCRYPTION_KEY` + `POSTGRES_*`: the satellite can decrypt the DB credential store. Per-satellite credentials (KMS handle / env-ref, `kms_attach` LANE-2) are a LATER seam; this design states the exposure and does not widen it.

**Recommendation.** **C.** The wrapper's per-variable allow-list logic moves HERE (`ensemble-views:137-157`); the install-root wrapper copy problem disappears (§7 migration side-benefit).

**Reversibility.** Medium — the manifest is data, but the env-isolation invariant and the secret-surface stance are load-bearing and must be preserved across any manifest change. **Default if silent.** As recommended. **Owner.** Lane.

### 19.6 D5 — Version coupling & roll timing

**Question.** How tightly is a satellite's release coupled to the main's, and when does a roll run relative to a promote?

**Options.**
- **A. Loose coupling (satellite may lag indefinitely).** Rejected: drift accumulates; the public surface serves stale code; today's `PartOf` existed precisely to prevent this.
- **B. Strict default: satellite release == main release; `loose` reserved as a manifest field with no v1 behavior.** Recommended.
- **C. Roll blocks the promote gate.** Rejected: promote windows are already tight; the roll must not extend them.
- **D. Roll runs before the promote commits.** Rejected: if the roll fails, the promote would have committed a broken state; rolling after commit keeps the promote's health gate authoritative.

**Facts/evidence.** Today `PartOf=ensemble-main.service` (`ensemble-views.service:14`) couples by restarting views with the main; `/views/livez` exposes `version` and `stale`; the version-parity gate answers 503 `stale-version` at the request level and stays alive (`standalone_public_app.py:360-363,:691-730`); skew is refused at request level, never exit (guideline non-negotiable); promote pipeline `promote.sh:1241` (commit then retention); `RETENTION_KEEP=3` (`lib.sh:425`); retention evicts by `staged_at` (`promote.sh:1241,:1520`); rollback `rollback.sh:464`.

**Roll procedure (strict).** Trigger: `satellite.version != main.__version__` (or release dir differs). State → `ROLLING`; drain/stop SIGTERM, uvicorn graceful, bounded by `TimeoutStopSec=90`; start from NEW `current/` (manifest argv resolves `{release}` at start time); verify health 200 AND version == main AND descriptor rewritten. Failure → keep/restart old release, anomaly, backoff, retry.

**Timing.** Promote stops the main, swaps `current`, starts the main, runs the health gate, commits, then retention (`promote.sh:1241`). The roll starts only after the main's readyz is green and the promote has committed. Bounded (default 5 min); **never blocks the promote gate**.

**Retention interaction (RS2).** A running satellite can execute release N−1 while the main is N; retention runs before the roll completes → a race where an evicted dir is still in use → crash. Recommendation: the satellite writes a hold file `<install>/data/satellites/holds/<release>` at start and removes it at exit; `retention_evict` gains a `held` reason for it (it already reports `held`/`held_reasons`, `lib.sh:12682`). Small promote-side change in Phase 2. AC8 pins "retention never removes a release a running satellite holds."

**Recommendation.** **B + D ordering + hold-file retention coupling.** Strict default; loose reserved; roll after commit; never blocks promote.

**Reversibility.** Medium — the policy is a manifest field (`version_policy: strict|loose`), so flipping to loose later is a data change; the hold-file/retention coupling is the part that needs a promote-side edit. **Default if silent.** `strict`. **Owner.** Emperor (policy stance; lane recommends strict).

### 19.7 D6 — Supervision / restart + crash-loop policy

**Question.** How does the manager probe, restart and give up on a satellite, and what exit codes are special?

**Options.**
- **A. Rely on systemd `Restart=`.** Rejected: violates INV-2 (one supervisor); the manager must own restarts; a transient unit carrying `Restart=` would let systemd and the manager both restart, racing.
- **B. Manager-owned probes + backoff + crash-loop cap + exit-code mapping.** Recommended.
- **C. Immediate restart on any probe failure.** Rejected: flapping; a transient DB blip would thrash the process.

**Facts/evidence.** Today's unit: `Restart=on-failure`, `RestartSec=10`, `RestartPreventExitStatus=75 78`, `SuccessExitStatus=143` (`ensemble-views.service:30,:31,:35,:36`); `main_reachable` refreshed every 15 s (`standalone_public_app.py:889-912`); health six states (`standalone_public_app.py:147,:171-217`); stale-version 503 is a request-level refusal, never an exit (guideline non-negotiable).

**Parameters (recommended).** Probe GET `/views/livez`, 2 s timeout, every 15 s · healthy 200 · degraded 503 (`db-unreachable`, `disabled`, `stale-version`) → STALE, no restart · stale = 3 consecutive transport failures → anomaly (minor), keep the process · crashed = pid dead OR `(pid, start_time)` mismatch · backoff 10 → 30 → 90 → 300 s · crash-loop 5 / 10 min → FAILED + anomaly (major) + audit, operator only · exit 78 → FAILED immediately, 75 → retry without crash-loop count, 143 → clean stop · policy `on-failure`.

**Recommendation.** **B** with the parameters above. The transient unit carries **no `Restart=`** (INV-2).

**Reversibility.** Low — lifecycle semantics and exit-code contracts become observable behavior. **Default if silent.** As recommended. **Owner.** Lane.

### 19.8 D7 — Operator control surface

**Question.** What verbs exist, who may call them (agent vs operator), how is discovery done with the kingdom-node down, and how is rogue containment kept?

**Options.**
- **A. `systemctl` as the supported surface.** Rejected: violates E3; agents must never get raw systemctl on ensemble units (rogue-containment).
- **B. Daemon/CLI verbs, identity-addressed, with a down-main discovery path.** Recommended.
- **C. Mutating verbs open to any agent.** Rejected: a runaway agent could stop the public surface; mutating verbs must be gated.

**Verbs.** `satellite list` (table: name, node id, state, version, pid, bind, health, manager) · `satellite status <name|node_id>` (descriptor + last probe + row) · `satellite restart <id>` (stop+start, audited) · `satellite stop <id>` (stop, audited) · `satellite stop-all` (stop every satellite for host maintenance; main keeps running).

**Surfaces.** (1) Agent tool `satellite_*` (same authorization family as the service tools: team-membership gate `daemon/tools/_auth.py:90`; mutating verbs restricted further). (2) Daemon REST route for CLI/scripts. (3) `scripts/satellite.sh` — `status`/`list` MUST work with the kingdom-node DOWN by reading the descriptor file and probing the satellite's health endpoint directly; `restart`/`stop` require the main.

**Discovery with main down.** Descriptor file `<install>/data/satellites/<name>.json` + GET `/views/livez` → identity present; no DB, no main, no `systemctl`. OS-level `systemctl status ensemble-satellite-views.service` is an honest fallback view but NOT the supported surface.

**Authorization (Q1).** Default agent surface = `list`/`status` only. `restart`/`stop` require leader-class or an explicit allow-list entry. `stop-all` is operator-only. Every mutating call writes an audit row.

**Rogue-containment parity.** The satellite unit name (`ensemble-satellite-…`) must be added to `LIVE_NAME_PATTERNS` (`_systemctl_guard.py:202-209`) so agents remain refused raw `systemctl` on it; the tool must never shell out to `systemctl` with agent-supplied names, and must refuse names outside the manifest set.

**Recommendation.** **B**, with mutating verbs gated to leader-class by default (Q1 default A).

**Reversibility.** Medium — the verb set and the gating policy are contract; changing them later is a compatibility break for operators. **Default if silent.** Leader-class only for mutating verbs (Q1 option A). **Owner.** Emperor (Q1).

### 19.9 D8 — Resource accounting

**Question.** How are a satellite's resources accounted for, and does it count against the RAM-guard fleet budget?

**Options.**
- **A. Count the satellite in the fleet admission budget.** Rejected (default): a permanent 1.6 GB resident would permanently shrink spawn headroom for every agent by exactly that much; the cgroup already bounds the satellite.
- **B. Cgroup limits only, no accounting.** Rejected: operators lose visibility; dashboards can't see the satellite.
- **C. Keep cgroup limits (the real bound) + register an accounting-only record; never put it in the fleet admission budget; keep the two pins.** Recommended.

**Facts/evidence.** A satellite in its own cgroup is NOT in the daemon's anon footprint and NOT in the guard's registry/ledger unless registered (`ram_guard/guard.py:649-666`); the views unit pins `ENSEMBLE_RAM_GUARD=0` (`ensemble-views.service:50-60`); the guard's `_in_cgroup_guarded_pids` skips non-`tracked` records precisely so a sibling unit's payload is not double-counted; cgroup limits `MemoryHigh=1G`, `MemoryMax=1600M`, `CPUQuota=200%` (`ensemble-views.service:157-159`) are the kernel-enforced bound.

**Recommendation.** **C.** The kernel enforces the cgroup; the daemon only needs to see the satellite, not budget for it. If a future ruling wants satellites inside the fleet budget, it is a separate D ruling (Q2) because it changes admission math for every agent.

**Reversibility.** Medium — moving to option A later is a new D ruling (Q2), not a config flip. **Default if silent.** Accounting-only (Q2 option A). **Owner.** Emperor (Q2).

### 19.10 D9 — Security, privilege & audit

**Question.** What OS user, sandbox, containment and audit trail does a satellite get, and what is the env-isolation assertion gap?

**Options.**
- **A. New dedicated user / privilege.** Rejected: no privilege change is granted by this design (security/approval gate, §0); a new user breaks the existing file ownership and the DB credentials layout.
- **B. Same user, honest sandbox parity, new audit table, env-isolation assertion.** Recommended.

**Facts/evidence.** Today: `User=nea` (`ensemble-views.service:18`); full sandbox block `:78-153`; cgroup limits `:157-159`; agent `systemctl` refused on ensemble units (`_systemctl_guard.py:202-209`); `systemd-run` refused to agents (`:448`); audit tables created in `daemon/api.py:1644-1714` (`prompt_audit_events`, `secrets_audit`, `instance_ops_audit`, `notify_audit`, `mcp_gateway_audit`, `maintenance_runs`); no satellite audit table today; no main-side assertion today (verified gap, §1.4).

**Design points.** OS user same as today (`User=nea`), no privilege change · cgroup limits same as manifest defaults, applied as transient-unit properties · sandbox: a transient unit can carry many of the same properties (`ProtectSystem=full`, `NoNewPrivileges=yes`, `PrivateTmp`, `ReadWritePaths=…/data`); each directive verified at build time, unsupported ones listed as **honest gaps** — never claimed; the exact set systemd 255 accepts for transient units is `UNKNOWN` until build · rogue containment: same guard; add the satellite unit family to `LIVE_NAME_PATTERNS`; control only through the gated tool; the tool never forwards raw names · audit trail: NEW `satellite_audit_events` (pattern `daemon/api.py:1644-1714`): node id, verb, from/to state, pid, start_time, release, actor, result, ts; no secrets · env isolation: INV-4 + the new main-side assertion (§6.2 / D4) · secrets: `SYSTEM_ENCRYPTION_KEY` + `POSTGRES_*` stay in the allow-list in v1; per-satellite credentials are a later seam.

**Recommendation.** **B.** **Reversibility.** Low — the audit schema and the containment family are load-bearing. **Default if silent.** As recommended. **Owner.** Lane.

### 19.11 D10 — Migration from `ensemble-views.service`

**Question.** How do we move from today's `ensemble-views.service` to a manager-managed satellite, and is zero-downtime feasible?

**Options.**
- **A. Zero-downtime cutover (move a live process between cgroups).** Rejected — NOT feasible: a running process cannot be moved between cgroups; `systemctl disable` only removes wants-symlinks and an ACTIVE unit keeps `PartOf=ensemble-main.service`, so the next main restart would still stop it; stopping the old unit tears down its cgroup → the process dies.
- **B. One maintenance window at cutover; retire the old unit; rollback re-enables it.** Recommended.

**Procedure, unchanged-objects list, rollback.** See §12 (preserved in full there). **Side-benefit.** The install-root wrapper copy staleness gap (`ensemble-views:88-106`) disappears.

**Recommendation.** **B**, with the procedure in §12. Zero-downtime is honestly NOT feasible and must not be promised.

**Reversibility.** Medium — rollback re-enables the old unit; the release stays on disk until retention. **Default if silent.** One window. **Owner.** Lane (operator executes).

### 19.12 D11 — Portability seam

**Question.** How much of this design is portable, and where does OS enforcement live?

**Options.**
- **A. Portability as an afterthought (Linux-only code paths throughout).** Rejected: violates the seam-map rule and strands macOS/Windows.
- **B. `SatellitePlatform` adapter: ACCOUNTING portable, ENFORCEMENT behind the interface.** Recommended (house rule: `.agents/shared/planning/portability-seam-map/seam-map.md:108-109`).

**Interface.** `SatellitePlatform.spawn(spec) -> Handle`, `adopt(identity) -> Handle | None`, `probe(handle) -> Health`, `stop(handle)`, `describe() -> Descriptor`, `limits_supported -> bool`. All state, identity, descriptor and control logic above it is platform-neutral (INV-7). Platform stance: Linux full enforcement / macOS none (`limits_supported=False`, logged) / Windows no arm (`seam-map.md:194-195`: ZERO Windows arms; B2 is a redesign) — details in §13.

**Recommendation.** **B.** Accounting portable (DB, descriptor JSON, node identity, state machine); enforcement behind the interface.

**Reversibility.** Low — the interface contract becomes load-bearing; a new OS arm is a new adapter. **Default if silent.** As recommended. **Owner.** Lane.

### 19.13 D12 — Naming & node identity

**Question.** What are the satellite and kingdom names, the node id format, and the descriptor fields (the Empyrea seam)?

**Options.**
- **A. Pid-derived or host-derived ids.** Rejected: not stable across restarts; verbs could not address a node by identity.
- **B. Stable derived ids + the E6 descriptor field set.** Recommended.

**Names.** `views` today, `mcp-client` later (the Emperor's "later will have mcp_client run too"). The satellite unit name is `ensemble-satellite-<name>.service`. **Node id.** `sat-<name>-<12hex>` (hex = sha256 of install slug + host + name) — stable address across restarts. **Kingdom id:** `kdg-<12hex>`. Full descriptor field table and exposure points: §5.

**What is NOT defined here.** Transport and protocol between nodes, discovery beyond the descriptor location, authentication between an outer supervisor and a node, event/telemetry format, Empyrea-level scheduling. Constella/Empyrea owns the protocol. **Negative controls (must pass; AC14)**: (a) descriptor discoverable with the kingdom-node DOWN; (b) restart by identity works against an ADOPTED node.

**Recommendation.** **B.** **Reversibility.** Low — the id format and the descriptor field set become the cross-node contract. **Default if silent.** As recommended (name choice is the Emperor's: `views` vs anything else). **Owner.** Lane (Emperor: name choice).

### 19.14 D13 — Runtime state store

**Question.** New table, reuse `service_tracking`, or file/in-memory state?

**Options.**
- **A. Reuse `service_tracking`.** Rejected: different lifecycle semantics (satellites survive the main; service_tracking rows are daemon-scoped and get reaped by the service reconciliation sweep). Coupling them would make the sweep kill satellites.
- **B. File / in-memory only.** Rejected: adoption after a main restart needs durable rows; in-memory state dies with the main and defeats adoption.
- **C. NEW table `satellite_tracking` (+ migration `.sql`) + `satellite_audit_events`; reuse the adopt-by-`(pid, start_time)` reconciliation PATTERN, not the table.** Recommended. Every new SQLModel table requires its own `*.sql` file in `daemon/migrations/versions/` (the runner is SQLite-only; the file is the persistent record).

**Facts/evidence.** `service_tracking` schema pattern (`models.py:124-167`); partial UNIQUE on name for active states; migration file convention (`daemon/migrations/versions/`); audit-table pattern (`daemon/api.py:1644-1714`); `project_blueprints`/etc. are SQLModel-created (no migration) — satellites are NOT in that exempt set, so a `.sql` is required.

**Recommendation.** **C.** New table + migration; reuse the reconciliation algorithm only.

**Reversibility.** Low — schema is load-bearing. **Default if silent.** As recommended. **Owner.** Lane.

---

## §20 Impact map, risk cross-ref, disagreement check

### 20.1 What each choice changes (impact map)

| D-ID | Surfaces / artifacts constrained |
|---|---|
| D1 | Linux arm only viable mechanism; macOS declared-no-enforcement; Windows no arm; `SatellitePlatform` interface (D11); rogue-guard family name (`_systemctl_guard.py`) |
| D2 | `satellite_tracking` schema + partial UNIQUE; adoption algorithm; lock discipline; port-claim reuse; AC2/AC3 |
| D3 | Manager location `daemon/services/satellites/`; lifespan wiring; role guard; no public-surface management |
| D4 | Manifest file location and schema; env-isolation invariant + new assertion; secret-surface stance; wrapper logic moves into daemon code |
| D5 | `version_policy` manifest field; roll procedure + timing; hold file + `retention_evict` held reason; AC7/AC8 |
| D6 | Lifecycle state machine transitions; probe/backoff/crash-loop constants; exit-code mapping; no `Restart=` on the transient unit |
| D7 | Verb set + authorization matrix; agent tool `satellite_*`; REST route; `scripts/satellite.sh`; rogue-containment parity; AC9/AC10/AC11 |
| D8 | Cgroup limits in manifest; accounting-only RAM registration; two pins stay; (Q2) fleet-budget question deferred |
| D9 | OS user unchanged; sandbox honest-gaps list; `satellite_audit_events` table; env-isolation assertion; secret stance unchanged |
| D10 | Cutover procedure; downtime window; docs rewrite list; rollback path |
| D11 | Platform adapter interface; Linux full / macOS declared-only / Windows none; AC13 |
| D12 | Node id + kingdom id formats; descriptor field set; health-body additive change; negative controls AC14 |
| D13 | New `satellite_tracking` + `satellite_audit_events` tables + migration `.sql`; reconciliation pattern reuse |

### 20.2 Risk → D-ID that mitigates

| Risk (§15) | Mitigating D-ID |
|---|---|
| RS1 Roll timing vs promote window | D5 (roll after commit, bounded, never blocks) |
| RS2 Retention evicts a release a running satellite holds | D5 (hold file + `retention_evict` held reason) |
| RS3 Double-spawn race | D2 (lock + partial UNIQUE + token + port claim) |
| RS4 Detachment failure (`setsid`-only) | D1 (transient unit leaves the cgroup) |
| RS5 Rogue-guard interaction | D7 (guard family + gated verbs, no raw names) |
| RS6 Env isolation drift | D4 (INV-4 + new main-side assertion) |
| RS7 Sandbox parity gaps | D9 (honest gaps, never claimed) |
| RS8 RAM ledger blind spot | D8 (accounting-only; cgroup limits are the bound) |
| RS9 Migration downtime | D10 (one window, documented, rollback) |
| RS10 macOS/Windows gap | D11 (adapter; declared unsupported) |
| Accepted trade-off (E5) | §15 (stated once; no local workaround) |

### 20.3 Precedence and disagreement record

**Rule of precedence (both wide-scope files).** Where a D-block disagreed with an assumption written into `plan.md` §1, the D-block wins and the disagreement is listed so the planner can reconcile. **No such disagreement was known at capture time**; the D-picks were the same ones `plan.md` §1 assumed. If a future ruling changes any D, the D-block and the plan's §1/§18 must be reconciled together.

---

## §21 Anchor index + glossary (preserved verbatim from both source files)

**Anchors cited (verified in the wide-scope session unless marked).**

- `scripts/systemd/ensemble-views.service:8,14,17,18,30,31,35,36,37,40,50-60,78-153,157-159,165`
- `scripts/systemd/ensemble-views:137-157,178-185,194,212,225-227,245,248,282-303,325,350-374`
- `scripts/systemd/ensemble-daemon.service:92-125,107,108,125`
- `scripts/upgrade/adopt-unit.sh:96,159,230,236,247,299` (views arm: grep 0)
- `scripts/upgrade/lib.sh:425,12481,12682`; `scripts/upgrade/promote.sh:1241,1520`; `scripts/upgrade/rollback.sh:464`
- `scripts/stop-ensemble.sh:765-836`
- `daemon/tools/_systemctl_guard.py:158,202-209,244-256,448`
- `daemon/repositories/service_tool/models.py:124,133,142-158,167,173`
- `daemon/services/service_reconciliation.py:148-149,232-248,283`
- `daemon/tools/service_spawner.py:123-227,235`
- `daemon/standalone_public_app.py:147,171-217,360-363,387-400,542-552,629-639,691-730`; `daemon/standalone_public_lifespan.py:58-75,662-667,850-855`
- `daemon/services/boot_epoch.py:70,79`; `daemon/__init__.py:3`
- `daemon/services/ram_guard/budget.py:18-28,330`; `daemon/services/ram_guard/guard.py:649-666`
- `daemon/services/boot_subprocess_sweep.py:5-20,31`
- `daemon/services/port_ownership.py:19-20,131`
- `daemon/api.py:1644-1714`; `daemon/routers/settings.py:1112-1133`
- `daemon/manager.py:7446,7494`; `daemon/tools/_auth.py:90`; `daemon/services/ari_managing_empyrea.py`
- `daemon/migrations/versions/` (one `*.sql` per new SQLModel table; runner SQLite-only)
- `docs/runbooks/ensemble-views-standalone.md:88-106,121-172,235-247,275-281`
- `docs/guidelines/guideline-live-views-standalone.md:9-14,22-28,36-46,48-64`
- `docs/deployment.md:786,925,1035`; `docs/incidents/launchd-service-child-process-death.md`
- `.agents/shared/planning/portability-seam-map/seam-map.md:108-109,194-195`
- `docs/investigations/2026-10-18-o8-stale-subprocess-sweep-and-killmode-audit.md:39,85,90`

**Anchors spot-checked specifically in `decisions.md` (not already in `plan.md` §19).**

- `daemon/tools/_systemctl_guard.py:202-209` — `LIVE_NAME_PATTERNS` tuple (includes `ensemble-views`, `ensemble-main`, etc.; `ensemble-satellite-*` not yet present — must be added in build).
- `daemon/tools/_systemctl_guard.py:244-256` — `SYSTEMCTL_MUTATING` frozenset.
- `daemon/services/ram_guard/guard.py:649-666` — `_in_cgroup_guarded_pids` skips non-`tracked` records.
- `daemon/repositories/service_tool/models.py:124-173` — partial UNIQUE on name for active states.
- `daemon/tools/service_spawner.py:235` — `get_process_start_time` (file is under `daemon/tools/`, not `daemon/services/`).
- `daemon/services/service_reconciliation.py:148-149,:232-248` — adopt-by-`(pid,start_time)`.
- `daemon/api.py:1644-1714` — audit-table creation block (cited from `plan.md` §2.3; not re-opened, treated as verified by the plan lane).
- `scripts/systemd/ensemble-views.service:14,18,30,31,35,36,37,40,50-60,78-159,165` — cited from `plan.md` §2.2.
- `scripts/systemd/ensemble-views:137-157,178-185,282-303,325-338,350-374` — cited from `plan.md` §2.2.

**Glossary.**

| Term | Meaning |
|---|---|
| **satellite-node** | An independent ensemble process started and managed by the main (E4). |
| **kingdom-node** | The ensemble main daemon that manages satellite-nodes (E4). |
| **satellite** | Short for satellite-node. |
| **manifest** | The release-versioned YAML that declares a satellite's argv, env, health, restart, version policy and limits (D4). |
| **descriptor** | The identity/health record (node id, kind, role, release, bind, started_at, manager) exposed at the health endpoint and as a JSON file (E6). |
| **Empyrea seam** | The minimal descriptor + identity contract that lets a future outer supervisor discover, adopt and restart nodes without redesign (E6). |
| **adopt** | Take ownership of an already-running process after verifying identity (never spawn a second). |
| **roll** | Graceful stop of the old release + start of the new release after a promote. |
| **kingdom id** | `kdg-<12hex>`; **node id** `sat-<name>-<12hex>` (D12). |

---

## §22 What this file is NOT

- It is **not** the plan of record for the current change. The narrowed `plan.md` + `decisions.md` are.
- It is **not** a licence to build any deferred item. Every item above needs an Emperor ruling + a fresh scoped plan when it is picked up.
- It does **not** modify `plan.md` or `decisions.md`; both were read-only for this preservation pass.

**End of deferred-design.md.**
