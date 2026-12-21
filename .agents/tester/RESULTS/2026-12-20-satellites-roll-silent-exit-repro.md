# Satellites promote-time ROLL silent-exit — REPRO (investigation only, no fix)

- Date: 2026-12-20 (UTC)
- Lane: `feature/satellites-roll-silent-exit` @ base `672022fceb1acc48767fdf877bb6610c0863c7ec` (v0.32.114)
- Worktree: `/home/nea/ensemble-src-wt-satellites-roll-silent-exit`
- Mode: investigation/repro only — no product-code change, no fix, no live act; live views unit `ensemble-satellite-views@live.service` never touched; no main daemon booted.
- Incident: v0.32.114 promote `r-20261220-200341-094a`, views satellite down 20:10:15Z → 20:22:56Z (~12m41s), anomaly 592681d6.

## Verdict

**Silent exit REPRODUCED end-to-end in a fenced fake rig** (`S4-FULL`). Mechanism:

> The roll's kill ladder SIGTERMs the old satellite; its user-bus transient unit is **still registered**
> (deactivating / transient fragment present) when the ensure's START leg calls
> `systemd-run --user --unit=<same name>`. systemd reports **already-exists** →
> `classify_start_failure` → `already-exists` → **G3 rule 1** (`Transient=yes`) →
> audit outcome **`started:lost-race`** — **END, no alarm, no `daemon.satellites.*` log line**,
> no replacement started. The port is free; the old unit ends; nothing takes over.

The lead hypothesis from the incident (`port-holder: fd dir for pid N unreadable` → unresolvable listener
inode) is **a real silent refusal path but is NOT the incident's**:
- `S1` (non-dumpable fake listener, `PR_SET_DUMPABLE=0`) → `refused-version-unestablished` /
  `listener-pid-unresolvable`, **no kill, no alarm**, occupant survives — a different (also silent) shape.
- The incident's `daemon.services.port_holder` warning was **incidental**: `find_listener_holders` walks ALL
  `/proc` pids and warns for ANY unreadable fd dir; the message's `(permission)` label is **hard-coded**
  (`daemon/services/port_holder.py:193-204`, `except (OSError, IOError)`), so a vanished pid / a root process
  is reported as "permission". In the incident, pid **1700963 is not the satellite** (today a kworker); the
  satellite MainPID was **1701887** and its fd dir was readable (20:10:10–14 walks were short = early-break
  match; 20:10:15 walks went full-depth = port already free).

## Observed trigger conditions (rig, full chain)

1. Old satellite is a **manager-owned user-bus transient unit** (`ensemble-satellite-views@<env-token>.service`)
   listening on the sat port (rig: 127.0.0.1:19872).
2. Version verdict `different` (A≠B) → **kill-pending** row (write-ahead) → SIGTERM to the holder pid →
   the old satellite shuts down gracefully (uvicorn: socket closed, process exits 0; `Result=success`).
3. When the ensure's **START leg** runs `systemd-run --user --unit=<same name>`, the unit name is **still
   registered** → `already exists` → `classify_start_failure` → `already-exists` → G3 rules 1/2
   (`Transient=yes` or fragment under the transient root) → `started:lost-race` → **END, no alarm,
   no `daemon.satellites.*` line, no new satellite**.
4. **Necessary condition (observed):** the old unit is still registered at the instant of the start call —
   reproduced with a **lingering cgroup member** (a SIGTERM-ignoring child in the unit's cgroup; unit stays
   `deactivating` up to `TimeoutStopSec`, port already free).
   - `S4c` (no linger child, real satellite as unit, 3×): **0/3** silent END — all `kill-pending → killed → started:ok`.
   - `S4d` (fake listener via king-A exe, `--linger-ms` ∈ {0,300,800,1500}; socket closed on SIGTERM, exit N ms later): **0/4** — a mere delayed socket close is insufficient; the unit GCs within ~4 s.
   - So: **the lingering cgroup member is the necessary condition in the rig; the unresolvable-fd condition is not**.
5. `S1`'s unresolvable-fd path (`refused-version-unestablished` / `listener-pid-unresolvable`) is a separate
   log-silent, **alarm-less** exit — the living-branch refusal has **no alarm** (dispute resolved: the
   alarm-bearing refusal is the version-unestablishable branch, not this one).

## Scenario matrix (all in `/tmp/satellites-roll-repro-csdPj5`)

| Scenario | Setup | Audit rows (chronological) | Alarm | `daemon.satellites.*` lines | After |
|---|---|---|---|---|---|
| **S4-FULL** (incident) | real sat @A as scratch unit + lingering cgroup child → ensure @B | `kill-pending` (reason `version-mismatch-replace`, occupant_pid 1758702, sat_release v9.9.1, kingdom v9.9.2, corroboration consistent) → `killed` → **`started:lost-race`** (refused_reason `already-exists`, transient `true`, fragment `/run/user/1000/systemd/transient/ensemble-satellite-views@dev-fenced-rig.service`, linger `yes`) | **none** (`[]`) | **zero** | port free; no new satellite; unit deactivating, MainPID gone |
| **S2-FULL** (healthy roll control) | real sat @A as bare Popen → ensure @B | `kill-pending` → `killed` → `started:ok` (`replacement_verified=true`, new_listener_release v9.9.2) | none | — | new unit active @B, livez OK |
| **S3-FULL** (START control, live 20:22:56Z shape) | port free, nothing registered → ensure @B | `started:ok` | none | — | livez OK |
| **S4c** (contrast) | real sat @A as unit, NO linger child, 3× | each: `kill-pending` → `killed` → `started:ok` | none | — | 0/3 silent |
| **S4d** (contrast) | fake via king-A exe, `--linger-ms` {0,300,800,1500} | each: `started:ok` | none | — | 0/4 silent |
| **S1** (lead hypothesis) | non-dumpable fake listener (`prctl(4,0,0,0,0)`) | `refused-version-unestablished` / `listener-pid-unresolvable` | **none** | zero | fake alive, no kill |

Verbatim proof lines (S4-FULL): ensure stderr is 502 `port-holder: fd dir for pid N unreadable — inode
unresolved to pid (permission)` warnings and **nothing else** (no `daemon.satellites.*`, no ALARM).
Old satellite journal: `22:09:25 Bound 127.0.0.1:19872 … 22:09:26 Application startup complete …
22:09:30 Shutting down / Waiting for application shutdown / Application shutdown complete /
Finished server process [1758702]` (Result=success) while the unit stayed registered.

## Pre-start gate map (ensure.py @ 672022fc, verified by the rig worker)

- `:1116-1140` pre-roll living gate (unresolved inode / tables / snapshot) → `refused-version-unestablished` (no alarm).
- `:1245-1273` kill-pending write-ahead → terminate (≠killed rows: `no-occupant`/`refused-occupant`/`port-still-occupied`, no alarm).
- `:1420-1423` reset-failed; `:1426-1441` linger probe.
- `:1478-1547` **G3 already-exists rules 1/2/3** — `Transient=yes` OR transient fragment under our transient root → **benign lost race → `started:lost-race` → END, no alarm**.
- `:1566-1645` bounded wait (living / exited+alarm / unhealthy-after-bound+alarm).
- Unit states: `active/activating/reloading` → normal wait; `deactivating` (mid-teardown, name still registered) → caught by the already-exists collision → rule 1/2 → SILENT; `inactive/failed/dead` → exited+ALARM; `not-found` → normal start.

## Incident re-read (live, read-only; P1c)

- Main sat MainPID **1701887** (user journal 19:58:17Z, `releases/v0.32.112/ensemble-prod satellite-exec`).
- 20:10:12 parity warning (`v0.32.112` vs `vunknown`, 503 at request level, process stays alive — **no self-exit code**).
- 20:10:10–14 short `/proc` walks (holder resolved) → 20:10:15 external SIGTERM (`Shutting down … Finished server process`, Result=success; **no** systemd `Stopping`/`Deactivated` lines → not a `systemctl stop`) → 20:10:15 two full-depth walks (port free; 259 incidental warnings).
- **Boot sweeps refuted as the killer**: `daemon/services/boot_subprocess_sweep.py` requires exact cgroup equality with the main and runs pre-bind (ran 20:09:41); RamGuard boot sweep selects only `ensemble-exec-*` units; zero sweep log lines today; neither uses `port_holder`. Only the ensure's ladder resolves a pid from a port walk and SIGTERMs it.
- Control 20:22:56Z: `reset-failed failed … rc=1` WARNING → `started:ok` (port free, nothing registered).

## Open gaps / not verified

1. **Live audit row not read**: `satellite_audit_events` (20:09–20:12Z) via the registered `ensemble_prod_ro` connection → `InsufficientPrivilegeError`. Expected per repro: `kill-pending` → `killed` → `started:lost-race`. Needs the main-DB credential (leader/ARI) — the single decisive live artifact.
2. **Production micro-ordering** inside 20:10:15 (second-precision log lines): whether the live unit was still registered at the start instant is inferred, not proven; the rig needed a lingering cgroup member (S4c/S4d 0/7 without it). `journalctl --user -o short-iso-precise` for 20:10:14–16Z on `ensemble-satellite-views@live.service` could tighten it.
3. The rig lives in `/tmp/satellites-roll-repro-csdPj5` (scratch, not committed) — vendor it into the repo when the fix lane adopts it (no worktree writes were made by the tester beyond this `.agents/` doc).

## Recommendation for the fix lane (no fix applied here)

- `classify_start_failure` / the lost-race predicate must **not** treat an existing `Transient=yes` unit as a
  benign "another manager started it" when its state is `deactivating`/`inactive`/not-serving. Verify the
  replacement is ACTIVE with a live MainPID + listener before `started:lost-race`; otherwise emit a loud
  outcome (and/or retry under the re-ensure monitor).
- Optional hardening: after `killed`, wait for the old unit to unload (`systemctl --user show` → not-found)
  or `reset-failed`+`stop` the stale unit before `systemd-run`; re-verify post-start regardless of the lost-race verdict.
- Mid-run re-ensure monitor (Emperor ruling 2026-12-20, default ON): with it, a dropped satellite must get
  exactly N bounded retries then a LOUD terminal state, and a healthy satellite must never be re-ensured —
  both provable with this rig (`drop_satellite.py` helper: `--pidfile` / fenced `--unit` / `--cgroup`).

## Rig artifacts (scratch, /tmp)

- `/tmp/satellites-roll-repro-csdPj5/rig_roll_repro.py` — sha256 `d1687f3b23af53c4efaaf2c88483b5228973fa7f37ac79e3f72b9997981836c0`
- `/tmp/satellites-roll-repro-csdPj5/drop_satellite.py` — sha256 `e2199bda5a079dc191901c12ba4c9cc5018bfbdf30507a78594a7f38302e7801`
- `/tmp/satellites-roll-repro-csdPj5/spec.md` — sha256 `fb9f5895064a29c698d85b0ee453f25f8f4612b66c21edcedf103c10affcb3ee`
- Evidence: `results/RESULTS-SUMMARY.md`, `results/S{4FULL,2FULL,3FULL,4c,4d}.evidence.json`,
  `results/S4FULL.ensure.{stdout,stderr}.txt`, `results/S4FULL.journal.txt`, `results/scenario-evidence.jsonl`,
  audit DBs `audit/S{4FULL,2FULL,3FULL,4c,4d}.db`
- Parameters: release A/B (king binaries), port (10000–19999), scratch unit/env-token, audit DB path, scenario,
  main-port. Flock `/tmp/satellites_proof_rig.lock` held; both sweep pins on every child; fake HOME; escape-guarded cleanup (`CLEANUP: CLEAN`, port 19872 free, live `@live.service` untouched).
- Constraint note: the planted real satellite needs the harness-standard gitignored `<WT>/data/ensemble.json`
  `{}` write (NC12 precedent) to pass the rogue-containment DB gate (`manifest.py:84-104`); removed in cleanup;
  `git status --porcelain --untracked-files=no` empty before and after.

## ensure.md scope

Investigation-only lane, **zero product diff** → Tier 0 (no regression leg). No packs run; no in-scope
ensure.md requirement applies (`.agents/tester/rules/ensure.md` reviewed: Core items are pack-mapped to the
change set; Release Gate only for big/critical/architecture changes — neither applies).
