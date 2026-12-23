# Satellites Cutover — `ensemble-views.service` → kingdom-node start-time satellite ensure

**Status:** procedure only. **Stage only — this change performs NO promote.** The cutover date is the Emperor's decision and is **NOT scheduled**; this document is the operator procedure for when that decision is made.

**Operative procedure:** §4a (Option 1 — Emperor-accepted 2026-12-20). The legacy manual variant is §4 (superseded 2026-12-20).

**Scope:** the live public-views satellite on `192.168.1.151:9850` (`view.ensem.dev`), moving from the static system unit `ensemble-views.service` to the kingdom-node start-time ensure path (`daemon/satellites/ensure.py`), which starts a **USER-bus transient unit** `ensemble-satellite-views@<self-env>.service`.

**Audience:** operator (human). Agents are refused the systemd window verbs (`_systemctl_guard.py`) — the cutover window is operator-only (decision D7).

**Sources:** `.agents/shared/planning/satellites/plan.md` §15a/§15b/§1–§8, `.agents/shared/planning/satellites/decisions.md` E13, D1, D7, D8, §0a (pre-cutover pin, 2026-12-19); `daemon/satellites/{ensure,start_unit,version,manifest,refusals,identity}.py`; `daemon/repositories/satellites/models.py`; `daemon/migrations/versions/20261219_120000_create_satellite_audit_events.sql`; `docs/runbooks/ensemble-views-standalone.md`.

---

## 1. What changes (and what does not)

### Before (today)

- `ensemble-views.service` — a system unit in `/etc/systemd/system/`, installed from the payload template (`scripts/systemd/ensemble-views.service`) plus a drop-in `ensemble-views.service.d/override.conf` (see `ensemble-views-standalone.md` §(c)).
- `ExecStart` points at the **install-root wrapper copy** `/home/nea/agents-ensemble/scripts/systemd/ensemble-views` (not at `current/`).
- Supervised by systemd (`Restart=on-failure`), linked to the main via `PartOf=`, unloaded on the **system bus**.

### After (the ensure path)

- **No static views unit.** At every kingdom-node start (lifespan, immediately after `manager.initialize()` and before `capture_boot_epoch` — `daemon/api.py:1284`, decision D10), a **bounded fire-and-forget task** runs `satellite_ensure`. It does **not** gate readyz.
- The task probes `/views/livez` on the deployment port from the manifest and, per the Emperor's ruling (plan §1):
  > when the kingdom-node starts, check the satellite by HTTP; if it is not living, terminate the port occupant (by port) and start a new one.
- A LIVING satellite on a DIFFERENT release is replaced (E13 — see §2.4).
- The satellite is a **transient unit on the USER bus**: `ensemble-satellite-views@<self-env>.service`, started from **code** via the D-Bus API / `systemd-run --user` (never via the bash tool — the guard treats `systemd-run` as an argv runner and refuses our unit names).
- `ExecStart` is the **release-internal `satellite-exec`** (decision D11) — the wrapper's `while :; do … & … wait` supervisor loop is retired (it was a second supervisor).
- Everything is audited in `satellite_audit_events` (§5).

### Fences

- **Stage only.** No promote is performed by this change.
- **The cutover date is NOT scheduled** — the Emperor decides; this is a procedure, not a plan.
- **The system-bus path is retired.** Its polkit grant is being revoked; the manager must not depend on the system bus.
- The **supervision carve-out** (promote/restart preflight tolerating a surviving satellite) is a **sibling lane** — it is a dependency of the cutover, not part of this lane (see §8).

---

## 2. Mechanism reference

### 2.1 The USER-bus transient unit

| Property | Value |
|---|---|
| Unit name | `ensemble-satellite-views@<self-env>.service` (template `UNIT_TEMPLATE` in `daemon/satellites/start_unit.py:63`) |
| Bus | **USER bus** (`systemd-run --user`, `user@1000.service`; `Linger=yes`) |
| Linger preflight | `loginctl show-user <user> -p Linger` must print `Linger=yes` (see §3). With linger off, the user-bus satellite dies when that user's last session ends. NOT a hard gate: the manager records a loud WARN (a `linger` + `linger_warning` field on the audit-row detail plus a log line) and still starts. |
| `User=` / `--uid` / `--gid` | **ABSENT — never passed.** On the user bus they break the unit with `216/GROUP`; the unit runs as the caller (uid 1000). |
| `--collect` | yes — the unit is unloaded on exit (`LoadState=not-found`); live census reads `/proc/<pid>/cgroup`, not the unit table |
| `Restart=` | **`no`** — no monitoring loop, no crash-restart while running |
| Unit relationships | no `PartOf=` / `BindsTo=` / `Requires=` / `Wants=` toward the main; never enabled at boot |
| Bus env for the call | the daemon's env lacks them → set explicitly: `XDG_RUNTIME_DIR=/run/user/<uid>` and `DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/<uid>/bus` (both names are on the `upgrade_journal` allow-list). The call never inherits the daemon's full environment. |
| Secrets | never on argv or the D-Bus-readable `Environment=` — no `--setenv` for secrets (only the non-secret `ENSEMBLE_SELF_ENV=<resolved>`); `satellite-exec` assembles the child env in-process from `<INSTALL_DIR>/.env` through the allow-list |
| ExecStart argv | systemd 255 `ExecStart` is `a(sasb)` — the FULL argv with `argv[0]` first; a wrong encoding silently breaks the command |

### 2.2 Ports and arming

| Deployment | Port | v1 armed? |
|---|---|---|
| **live** | **9850** | **YES** |
| demo | 9851 | no — refusal-table data only |
| dev | 9852 | no — refusal-table data only |

- **v1 arms LIVE only** (`armed_deployments == ("live",)` in `load_manifest()`, `daemon/satellites/manifest.py:520`). The manifest is **code** (built by `load_manifest()`), not a file on disk.
- The ONLY port the kingdom-node may touch is the port in its **own** deployment row (E11/E12). `demo`/`dev` rows exist so a non-live king can never start or kill on 9851/9852.
- Refusal predicates run before any probe (`daemon/satellites/refusals.py`): `port-unset`, `port-invalid`, `port-below-floor` (<1024), `port-deny-list`, `own-main-listener`, `own-metrics-listener`, `other-deployment-port`, `main-port-ephemeral`. Any refusal audits `refused-predicate:<code>` and ends.

### 2.3 Cgroup leaf — match the LEAF

Observed leaf (Phase-0 tester rig, 2026-12-19; `systemd` inserts an intermediate `app-<escaped-unit>.slice` under `app.slice`):

```
0::/user.slice/user-1000.slice/user@1000.service/app.slice/app-ensemble\x2dsatellite\x2dviews.slice/ensemble-satellite-views@<token>.service
```

- **Match the leaf** (`…/app.slice/app-ensemble\x2dsatellite\x2dviews.slice/ensemble-satellite-views@<token>.service`), **never** a `/system.slice/` prefix and never a parent prefix.
- A carve-out MUST match the LEAF `.service`, never a parent slice.
- While the old unit still runs, its leaf is `/system.slice/ensemble-views.service` — the cutover window is the transition between the two.
- **Operator caveat (N13): a host without IPv6 is refused FOREVER, by design.** `port_ops.listener_inodes_for_port` reads BOTH `/proc/net/tcp` and `/proc/net/tcp6`; a `tcp6`-ABSENT host (IPv6 disabled in the kernel or the netns) returns `unreadable` ⇒ the ensure REFUSES (`refused-predicate:occupant-tables-unreadable`), fail-closed: "cannot prove the port is free" never degrades to "start into it". **Remedy: restore `/proc/net/tcp6`, e.g. enable IPv6 in the kernel/netns** (and re-run). Never bypass the check.

### 2.4 E13 versioning (learned locally, never over HTTP)

`/views/livez` carries **no version** (Emperor ruling §15a — the health response stays minimal). At kingdom-node start, in this order:

1. **NOT living** → the approved path: refusal predicates → audit → terminate the port occupant (kill-by-port) → start.
2. **LIVING but NOT on the kingdom-node's release** → graceful shutdown of the old satellite → start the new one → bounded health wait (60 s, polling `/views/livez` every 1 s + unit state) → verify the NEW release answers.
3. **LIVING and on the SAME release** → leave alone (same pid); outcome `left-alone`.

**How the version is learned (local only):**
- **Primary leg:** the listener pid's real executable — `readlink /proc/<pid>/exe` → `…/releases/<ver>/ensemble-prod`. (Not argv / cwd — finding `1d0ab4b6`.)
- **Corroborating leg:** process start time vs the mtime of the release dir the process claims — a process OLDER than the release it claims cannot be running it (inconsistent ⇒ unestablishable).
- **Version unestablishable** (unreadable `/proc`, EACCES, non-standard exe path such as a venv interpreter) → **REFUSE + report, kill nothing — fail safe**; outcome `refused-version-unestablished`.

  **A legitimate re-stage while the satellite is running is this terminal, and
  it is OPERATOR-ACTIONABLE (2026-12-22 roll-repair).** The corroboration is
  PAYLOAD IDENTITY: the running image must BE the file at the claimed path.
  Re-staging the SAME label with a NEW payload (a new inode under
  `releases/<ver>/`) therefore reads as `payload mismatch` — the detail says
  *"the running image is NOT the file at the claimed path (the payload was
  replaced under the process)"* — and the outcome is the designed loud
  terminal `refused-version-unestablished` with an alarm, **nothing killed**.
  Operator action: roll the satellite onto the new payload (stop the transient
  unit; the next ensure starts the current release) — do NOT "fix" it by
  touching the release dir. The same terminal fires for an in-place edit after
  the process start (the ctime/mtime vetoes).
- **Mismatch policy:** replace on **ANY** mismatch — satellite release ≠ kingdom-node release — **including the rollback shape** (main rolled back, satellite newer). Both processes always run ONE release.
- **Graceful shutdown:** SIGTERM → bounded drain (10 s grace; Phase-0 measured teardown median ≈0.22–0.23 s) → SIGKILL only after the bound; in-flight requests must complete; audit before and after.

### 2.5 The ensure sequence (every step audited)

1. Platform seam — unsupported ⇒ `skipped-gate`.
2. Arming gate (five legs incl. the C1 physical-identity leg: frozen binary under `<self_root>/releases/<ver>/ensemble-prod`; non-frozen / pytest / source-mode ⇒ `skipped-gate`, no probe, no signal, no unit) — not armed ⇒ ONE `skipped-gate` row.
3. Pre-probe refusal predicates ⇒ `refused-predicate:<code>`.
4. Probe MY port (the six health shapes).
5. NOT living → tri-state occupancy → kill-pending audit row committed → kill ladder → start → bounded wait.
6. LIVING → E13 versioning (§2.4).
7. Cancellation at shutdown → terminal `ensure:interrupted` row (no run ends on a bare `kill-pending`).

Role-guarded to the FULL main role only.

### 2.6 Sandbox disclosure (stated honestly)

User transient units **skip the mount-namespace sandbox** (Ubuntu `apparmor_restrict_unprivileged_userns=1`). The FULL designed directive list stays in the unit spec — nothing is dropped silently:

- **DROPPED at the call (exec-refused 218 / CAPABILITIES), 4 of 24 designed directives:** `PrivateDevices`, `ProtectKernelModules`, `ProtectKernelLogs`, `CapabilityBoundingSet`.
- **PASSED but NOT ENFORCED (mount-ns), 6:** `ProtectSystem=full`, `ProtectHome=read-only`, `PrivateTmp`, `ProtectKernelTunables`, `ProtectControlGroups`, `ReadWritePaths=<install>/data`.
- **ENFORCED (the remainder):** `NoNewPrivileges`, `UMask=0077`, the seccomp family (`RestrictAddressFamilies`, `RestrictNamespaces`, `RestrictRealtime`, `RestrictSUIDSGID`, `LockPersonality`, `SystemCallArchitectures=native`), `MemorySwapMax=0` / `MemoryHigh=1G` / `MemoryMax=1600M`, `CPUQuota=200%`, `TimeoutStopSec=90`, `StandardOutput=journal`.

**Both sets are disclosed in the audit row** (`detail` carries `disclosure.dropped_exec_refused` with reason `user-bus EXEC-REFUSED 218/CAPABILITIES`, and the not-enforced set).

### 2.7 Pre-cutover guard and operator kill switch (2026-12-19 — decisions §0a)

Two controls added by the pre-cutover pin; both sit in the ensure path BEFORE any probe, signal, or unit start (`daemon/satellites/refusals.py::check_legacy_views_unit`; arming-gate leg 0 in `daemon/satellites/identity.py`).

**Pre-cutover refusal predicate — `refused-predicate:legacy-views-unit-present`.** On the ARMED deployment (`live`) ONLY, while the legacy `ensemble-views.service` is present or enabled — the unit file in a standard system/user unit dir (`/etc`, `/run`, `/usr/lib`, `/lib` systemd dirs; `/etc/systemd/user/`; `~/.config/systemd/user/`), or an enablement `.wants/` marker (`ensemble-main.service.wants/`, `multi-user.target.wants/`) — the ensure REFUSES before any probe/signal/start: ONE audit row (`detail.refusal_detail` names the present path(s)) + a LOUD alarm (`legacy ensemble-views.service present — pre-cutover refusal`). The check is a deterministic file-presence read (`os.path.exists` over a fixed surface list) — no subprocess, no D-Bus, no `systemctl`. File PRESENCE triggers, not active state: an enabled-but-dead unit is still restarted by the next main start via `Wants=`.

> **`refused-predicate:legacy-views-unit-present` is the EXPECTED outcome before cutover — not a fault.** It is the guard doing its job: the legacy unit keeps serving 9850 and the ensure touches nothing. The alarm is expected the FIRST time a manager-carrying release starts pre-cutover (and on each such start until the unit is removed).

**Operator kill switch — `ENSEMBLE_SATELLITES_ENSURE=0`.** Append the line to `<INSTALL_DIR>/.env` and restart the main (house restart form):

```bash
ENSEMBLE_SATELLITES_ENSURE=0
```

House false tokens accepted (`0` / `false` / `no` / `off` — case-insensitive, whitespace-trimmed). The false token short-circuits the arming gate (leg 0) to at most ONE `skipped-gate` audit row per start with reason `disabled-by-operator` in `detail` — no probe, no signal, no unit — and, because the gate never arms, the legacy-unit guard above is silenced too. Absent / empty / any non-false value (incl. `1`) ⇒ unchanged behaviour.

**Do NOT reach for `ENSEMBLE_SELF_ENV=false` as a satellite off-switch** — that is the identity marker's opt-out (it flips identity detection with live side effects), not a satellite control.

**The kill switch MUST be removed after cutover** (delete the line from `<INSTALL_DIR>/.env`): while it is set the ensure never arms — no liveness check, no E13 version roll, no restart of a dead satellite — so hazard b ("a dead satellite stays down until the next kingdom-node start") becomes permanent and silent.

---

## 3. Preflight checks

Run as the operator, **before** the window:

1. **Ensure release staged.** The ensure release (with the supervision carve-out in the scripts pin via the stage-time scripts-pin self-advance) must be staged — the cutover promote carries it.
2. **Current state is the expected one.** Confirm `ensemble-views.service` is active on the system bus and 9850 is served by it:
   ```bash
   systemctl status ensemble-views.service
   curl -sS http://192.168.1.151:9850/views/livez
   ```
   Record the current listener pid and its cgroup leaf (`cat /proc/<pid>/cgroup` → `/system.slice/ensemble-views.service`).
3. **Locate and back up the unit file** (and its drop-in directory if present) — see step 1 below.
4. **Audit table present.** `satellite_audit_events` is created on the first boot of the ensure release (SQLModel pre-`create_all` registration in `daemon/manager.py:1338`; SQLite record: `daemon/migrations/versions/20261219_120000_create_satellite_audit_events.sql`). After the cutover promote, verify the table exists (§4).
5. **No window is zero-downtime — accept it.** Typical window 30–90 s; worst case ≈ drain (≤60 s, `WAIT_S` 70) + main boot (median 13.1 s / p90 22.8 s / max 23.2 s) + probe + satellite start. **Public views are DOWN from step 1's `disable --now` until the satellite answers.**
6. **User-manager preconditions (USER bus).** The satellite runs as a transient unit of `user@1000.service`:
   ```bash
   loginctl show-user <user> -p Linger     # expect: Linger=yes
   systemctl --user is-active user@1000.service   # or: systemctl status user@1000.service
   test -S /run/user/$(id -u)/bus && echo "user bus socket present"
   ```
   Linger is **not** a hard gate: with `Linger != yes` the manager records a loud WARN (an audit-row `linger_warning` field + a log line) and still starts the satellite — but the satellite then dies with the user's last session. Enable it with `loginctl enable-linger <user>` (operator action) before the window.
7. **Promote preflight may halt FIRST (exit 78, pre-TXN).** Until the sibling-lane supervision carve-out lands (§8), a surviving satellite is treated as supervision-owned outside the main's cgroup and the promote/cutover **halts with exit 78 BEFORE any transaction** (no auto-retry). Nothing has been promoted or changed at that point: fix/resume the preflight (or execute the §6 rollback explicitly if the cutover already began) and re-run. Do not treat the halt as a cutover failure to debug in this lane.
8. **Promote-order rule (decisions §0a ruling 3 / D7 / plan §15b).** The legacy unit file AND the `ensemble-main.service.wants/ensemble-views.service` enablement marker must be **gone BEFORE the manager release is promoted**: cutover (§4 step 1) first, the promote (§4 step 2) second — the manager's first live start must come AFTER the legacy unit is removed. If a manager-carrying release must be promoted while the legacy unit still exists, set the kill switch `ENSEMBLE_SATELLITES_ENSURE=0` in `<INSTALL_DIR>/.env` for the window (§2.7) and remove it after cutover. If the order was inverted anyway, the ensure refuses (`refused-predicate:legacy-views-unit-present`, §2.7 — expected, the guard working) instead of racing 9850; the fix is to complete §4 step 1 and re-run.

---

## 4a. Option 1 cutover procedure (OPERATIVE — Emperor-accepted 2026-12-20)

**Option 1 is the operative procedure.** It is the certain, self-contained ≈20–45 s path. The zero-outage orphan variant is REJECTED: it halts the next promote with exit 78, because the C4 carve-out refuses when the unit file is missing (`scripts/upgrade/lib.sh:10379-10386`). The pre-cutover guard predicate `refused-predicate:legacy-views-unit-present` STAYS and becomes a no-op once the four objects are gone. The legacy manual procedure above (§4) is superseded by this section.

Placeholders: `<INSTALL_DIR>` = install root (e.g. `/home/nea/agents-ensemble`); `<USER>` = the user-bus owner (uid 1000); `<PID>` = the orphan satellite's `ensemble-prod` child pid. Every command is copy-pasteable; adjust placeholders only.

### 4a.0 Pre-checks (before touching anything)

- Live main version (the live main binds **9797** on this host — `PORT` in the main unit's environment; config.yaml's `${PORT:-8088}` default is NOT what the live unit binds. Confirm with `ss -ltnp | grep ensemble-prod` first):
  ```bash
  ss -ltnp | grep ensemble-prod          # expect: 0.0.0.0:9797 (main) + 192.168.1.151:9850 (legacy satellite)
  curl -sS http://127.0.0.1:9797/livez
  ```
  Expected: 200 with the running release/version field (e.g. `"version":"0.32.109"`). Record it.
- Install pointer:
  ```bash
  readlink <INSTALL_DIR>/current
  ```
  Expected: a release dir ≥ the one carrying the manager + the pre-cutover guard (§2.7/§8).
- ONE listener on the views port and the legacy unit active (read-only verbs):
  ```bash
  ss -ltnp | grep ':9850'          # expect exactly one listener
  systemctl is-active ensemble-views.service    # expect: active
  systemctl is-enabled ensemble-views.service   # expect: enabled
  ```
- The four placement objects present:
  ```bash
  test -e /etc/systemd/system/ensemble-views.service && echo "1 present: unit file"
  test -e /etc/systemd/system/ensemble-views.service.d/override.conf && echo "2 present: override.conf"
  test -e /etc/systemd/system/ensemble-main.service.wants/ensemble-views.service && echo "3 present: wants symlink"
  test -e <INSTALL_DIR>/scripts/systemd/ensemble-views && echo "4 present: install-root wrapper"
  ```
- Manager's pre-cutover guard row in `satellite_audit_events` (expected outcome — the guard doing its job):
  ```sql
  SELECT ts, outcome, detail FROM satellite_audit_events
  WHERE deployment_name = 'live'
    AND outcome = 'refused-predicate:legacy-views-unit-present'
  ORDER BY ts DESC LIMIT 1;
  ```
  Expected: at least one row; `detail.refusal_detail` names the present path(s).
- Linger:
  ```bash
  loginctl show-user <USER> -p Linger   # expect: Linger=yes
  ```
- Latest staged release is what the restart will run:
  ```bash
  bash <INSTALL_DIR>/scripts/upgrade/status.sh
  ```
  Confirm the staged release matches the intended promote target.

### 4a.1 The cutover

**(a) OPERATOR (root) — removal helper.** The helper is **NOT shipped in the release payload** (it is a one-time cutover tool, registered as a non-shipped sibling in `executor_family.sh`) — run it from a **repo checkout that carries this lane** (e.g. the scripts-pin worktree or `/home/nea/ensemble-src`), pointing it at the real root and install dir explicitly:
```bash
cd <REPO_CHECKOUT>            # a checkout of latest carrying scripts/upgrade/remove_legacy_views_unit.sh
sudo bash scripts/upgrade/remove_legacy_views_unit.sh --dry-run --root / --install-dir <INSTALL_DIR>
```
Expected: prints the plan (the four objects present, backup dir, journal destination, the best-effort daemon-reload step, the stale-transient-units reminder); touches nothing. Review it.
```bash
cd <REPO_CHECKOUT>
sudo bash scripts/upgrade/remove_legacy_views_unit.sh --apply --root / --install-dir <INSTALL_DIR> --yes-i-am-root-on-live-host
```
Expected: backs up + removes the four objects, journals the action, prints the **RESTORE MANIFEST** (paths + modes); best-effort `daemon-reload`. **Views stay UP:** the orphan satellite keeps serving; systemd does not kill it; the unit becomes not-found; the cgroup is retained.

**(b) Views stay UP here.** The orphan satellite continues to serve `192.168.1.151:9850`; there is ZERO views downtime in the window (a)→(c).

**(c) OPERATOR (root) — stop the orphan satellite PROCESS.** Pid+starttime-guarded SIGTERM of the `ensemble-prod` child in the `ensemble-views.service` cgroup. NEVER a pattern kill; the wrapper exits with the child's code; no restart (the unit is not-found).

Identify the candidate (read-only):
```bash
for p in /proc/[0-9]*; do
  pid=${p##*/}
  if grep -q 'ensemble-views.service' "$p/cgroup" 2>/dev/null; then
    exe=$(readlink "$p/exe" 2>/dev/null || true)
    case "$exe" in
      *"<INSTALL_DIR>/releases/"*"/ensemble-prod")
        st=$(awk '{print $22}' "$p/stat" 2>/dev/null)
        echo "pid=$pid starttime=$st exe=$exe"
        ;;
    esac
  fi
done
```
Verify `readlink /proc/<PID>/exe` resolves under `<INSTALL_DIR>/releases/<ver>/ensemble-prod` and `cat /proc/<PID>/cgroup` contains `ensemble-views.service`. Then guard and terminate:
```bash
set -u
PID=<PID>
test -n "$PID" || { echo "PID is empty — abort (nothing signalled)"; exit 1; }
ST=$(awk '{print $22}' "/proc/$PID/stat") || { echo "cannot read /proc/$PID/stat — abort"; exit 1; }
test -n "$ST" || { echo "starttime unreadable — abort (nothing signalled)"; exit 1; }
# guard: re-read starttime IMMEDIATELY before signalling (one test, no gap)
if [ "$(awk '{print $22}' "/proc/$PID/stat" 2>/dev/null)" != "$ST" ]; then
  echo "starttime changed (pid reused?) — abort (nothing signalled)"; exit 1
fi
kill -TERM "$PID"
# ~0.3 s for 9850 to free
sleep 1
ss -ltnp | grep ':9850' || echo "port 9850 free"
```
Expected: 9850 frees in ≈0.3 s.

**(d) Agent-sanctioned (house form) — graceful main restart.** The agent runs this (not root):
```bash
cd <INSTALL_DIR>
bash scripts/upgrade/restart.sh
```
Expected: graceful restart carrying in-flight turns; the new main's ensure finds the satellite NOT living and the port free, then starts `ensemble-satellite-views@live.service` on the USER bus; satellite boot 6–8 s; audit row `started:ok`.

### 4a.2 Expected downtime

≈20–45 s (main restart 13–34 s measured + satellite boot 6–8 s). The orphan-keeps-serving window (a)→(c) has ZERO views downtime.

### 4a.3 Verification

- USER-bus unit active (read-only):
  ```bash
  systemctl --user is-active 'ensemble-satellite-views@live.service'   # expect: active
  ```
- ONE listener on 9850:
  ```bash
  ss -ltnp | grep ':9850'   # expect exactly one
  ```
- Edge gate 200:
  ```bash
  curl -sS -o /dev/null -w '%{http_code}\n' https://view.ensem.dev   # expect: 200
  ```
- `/views/livez` (body may freeze until the Q1 fix `_refresh_parity` reassign ships and the satellite restarts; a `stale-version`/`main-unreachable` body is NOT a fault until then):
  ```bash
  curl -sS http://192.168.1.151:9850/views/livez
  ```
  Serving truth = the edge 200 + the manager's six-shape LIVING predicate.
- Audit row:
  ```sql
  SELECT ts, outcome, occupant_pid, probe_outcome, detail
  FROM satellite_audit_events
  WHERE deployment_name = 'live'
  ORDER BY ts DESC LIMIT 10;
  ```
  Expected: a `started:ok` row (detail may carry `replacement_verified: true`).
- Supervision census free of DUAL_FIGHT:
  ```bash
  bash <INSTALL_DIR>/scripts/upgrade/status.sh
  ```
  Expected: conforming (no DUAL_FIGHT).
- External (DevOps/front-door) promote-time parity probe contract: treat the six documented shapes incl. 503 `stale-version` as LIVING; do NOT gate the commit on `stale:false` until the Q1 fix ships; evaluate-until-LIVING with an explicit bound (e.g. 60 s) and log `stale-version` as WARN.
- **After the cutover promote commits**, the promote itself verifies the satellite and journals the verdict (`satellite rolled: ok` / `FAILED <reason>`) — read §9 for the line meanings, the audit tail, the re-ensure monitor and the escalation ladder.

### 4a.4 ROLLBACK (satellite-first, written)

```bash
# 1. stop the transient satellite (USER bus; if already exited via --collect it is LoadState=not-found)
systemctl --user stop 'ensemble-satellite-views@live.service'

# 2. restore the backed-up files from the RESTORE MANIFEST (paths + modes)
#    (use the paths/modes printed by remove_legacy_views_unit.sh --apply)
sudo cp -a <BACKUP_PATH> /etc/systemd/system/ensemble-views.service
# and the drop-in dir if it was backed up:
# sudo cp -a <BACKUP_DROPIN_PATH> /etc/systemd/system/ensemble-views.service.d
# and the install-root WRAPPER copy (the unit's ExecStart points at it — the unit cannot start without it):
# sudo mkdir -p <INSTALL_DIR>/scripts/systemd && sudo cp -a <BACKUP_WRAPPER_PATH> <INSTALL_DIR>/scripts/systemd/ensemble-views && sudo chmod 755 <INSTALL_DIR>/scripts/systemd/ensemble-views
#    (the helper prints this exact cp -a line in the RESTORE MANIFEST; the enablement symlink is recreated by step 3's `enable`)

# 3. reload + enable + start
sudo systemctl daemon-reload
sudo systemctl enable --now ensemble-views.service

# 4. verify
systemctl status ensemble-views.service
curl -sS http://192.168.1.151:9850/views/livez
```

### 4a.5 Post-cutover housekeeping

```bash
systemctl reset-failed ensemble-upgrade-r-20261219-103311-7fea.service ensemble-upgrade-r-20261219-185105-b50b.service
```
Reminder only: two stale FAILED transient units from yesterday's halted promotes; they are not satellites.


## 4. (SUPERSEDED 2026-12-20 — see §4a Option 1) Cutover procedure (in order) — legacy manual `disable --now` variant

> **ORDER IS HARD (decisions §0a ruling 3 / D7 / plan §15b): cutover FIRST (step 1 — `disable --now` + remove the unit file + `daemon-reload`), THEN the promote (step 2). The manager's first live start MUST come AFTER the legacy unit is removed.** A manager-carrying release started while the legacy unit still exists refuses the ensure (`refused-predicate:legacy-views-unit-present`, §2.7 — the expected pre-cutover outcome, not a fault); without the guard that same start would restart the legacy unit via `Wants=` and race the transient satellite on 9850.

### Step 1 — Remove the static unit (system bus; operator only)

```bash
sudo systemctl disable --now ensemble-views.service
sudo cp -a /etc/systemd/system/ensemble-views.service /root/ensemble-views.service.bak-$(date +%Y%m%dT%H%M%SZ)
# if /etc/systemd/system/ensemble-views.service.d exists, back it up too:
# sudo cp -a /etc/systemd/system/ensemble-views.service.d /root/ensemble-views.service.d.bak-$(date +%Y%m%dT%H%M%SZ)
sudo rm /etc/systemd/system/ensemble-views.service
sudo systemctl daemon-reload
```

- `disable --now` unloads the live `PartOf` dependency.
- **MASK is NOT used** (masking an existing unit file fails loud; after removal a mask is optional and unnecessary).
- **Public views are DOWN from here.**
- `systemctl disable` also removes the `ensemble-main.service.wants/ensemble-views.service` symlink.

### Step 2 — Bring the kingdom-node up on the ensure release

**House form only — bare `systemctl restart` is NOT sanctioned.**

- Default: the **house promote** (`scripts/upgrade/promote.sh`, after `stage.sh`). Its restart is the graceful-drain restart.
- Variant: if the ensure release is **already live** (promoted earlier with the carve-out in the pin while the old unit was still active), run the house restart `scripts/upgrade/restart.sh`.
- At the main's startup the ensure task runs and starts `ensemble-satellite-views@live.service`.

If an in-ceremony auto-rollback fires, re-run **step 2 (house promote) and step 3 (verify)** — step 1 is idempotent/already done — **or execute the rollback sequence (§6) instead**. The cutover promote is then also the first post-cutover promote.

### Step 3 — Verify (see §5 for commands)

- `ensemble-satellite-views@live.service` active on the **USER bus**;
- `/views/livez` LIVING on port 9850;
- audit row `started:ok` for deployment `live` (with `replacement_verified` as applicable);
- the listener pid's cgroup leaf matches the user-bus leaf (§2.3).

### Step 4 — Remove the install-root wrapper copy

The ensure path executes the release-internal `satellite-exec` and no longer reads the wrapper. Remove the install-root copy:

```bash
rm /home/nea/agents-ensemble/scripts/systemd/ensemble-views
```

(The `scripts/systemd/ensemble-views` template remains in the payload; only the install-root copy is retired.)

---

## 5. Verification

### 5.1 Unit state (USER bus)

```bash
systemctl --user status 'ensemble-satellite-views@live.service'
```

**Note:** the unit is `--collect` — after the process exits it unloads (`LoadState=not-found`). During a healthy run the unit is active on `user@1000.service`. For a *live* process census, read `/proc/<pid>/cgroup` (leaf `ensemble-satellite-views@<token>.service` under `user.slice/user-1000.slice/user@1000.service/app.slice/app-ensemble\x2dsatellite\x2dviews.slice/`).

### 5.2 Health

```bash
curl -sS http://192.168.1.151:9850/views/livez
```

Expected: the view LIVEZ body (any of the six health shapes). `/views/livez` carries **no version** — do not expect one.

### 5.3 Audit rows

In the main database:

```sql
SELECT ts, outcome, occupant_pid, probe_outcome, detail
FROM satellite_audit_events
WHERE deployment_name = 'live'
ORDER BY ts DESC
LIMIT 10;
```

What a successful cutover looks like, in order:
- `started:ok` (detail may carry `replacement_verified: true`);
- possibly the preceding `kill-pending` → `killed` pair if a stale occupant was cleared;
- `left-alone` if the satellite was already living on the same release.

A `skipped-gate` row means the arming gate refused (check `detail` reasons — e.g. pytest, source-mode, non-frozen binary); nothing was probed or signalled. Reason `disabled-by-operator` is the operator kill switch (`ENSEMBLE_SATELLITES_ENSURE=0`, §2.7): at most ONE row per start, no probe/signal/unit — and the legacy-unit guard is silenced with it (the gate never arms).

**Expected BEFORE cutover** (a manager-carrying release started while the legacy unit still exists):
- `refused-predicate:legacy-views-unit-present` — ONE row per start (`detail.refusal_detail` names the present path(s)) plus the loud alarm. **This is the EXPECTED pre-cutover outcome — the guard doing its job, not a fault** (§2.7); the legacy unit keeps serving 9850 and the ensure touches nothing.
- `skipped-gate` with reason `disabled-by-operator` — the kill switch was set for the window; **remove it after cutover** (§2.7).

### 5.4 Listener identity

```bash
readlink /proc/<pid>/exe        # → .../releases/<ver>/ensemble-prod
cat /proc/<pid>/cgroup          # → user-bus leaf (§2.3)
```

The release in the exe path must equal the kingdom-node's release.

---

## 6. Rollback (satellite-first)

**Order is satellite-first:** stop the transient satellite → restore the unit file from backup → `daemon-reload` → `enable` → `start ensemble-views.service` → verify 9850 LIVING.

```bash
# 1. stop the transient satellite (USER bus; if already exited --collect, it is LoadState=not-found)
systemctl --user stop 'ensemble-satellite-views@live.service'

# 2. restore the system unit from the step-1 backup
sudo cp -a /root/ensemble-views.service.bak-<STAMP> /etc/systemd/system/ensemble-views.service
# and the drop-in dir if it was backed up:
# sudo cp -a /root/ensemble-views.service.d.bak-<STAMP> /etc/systemd/system/ensemble-views.service.d

# 3. reload + enable + start
sudo systemctl daemon-reload
sudo systemctl enable --now ensemble-views.service

# 4. verify
systemctl status ensemble-views.service
curl -sS http://192.168.1.151:9850/views/livez
```

The restored unit brings the static system-bus path back; the ensure task will then find the satellite LIVING and, on a release mismatch, would attempt to replace it on the next kingdom-node start — so a rollback should be paired with the matching main release state.

---

## 7. Outcome vocabulary (single source: `daemon/repositories/satellites/models.py`)

| Outcome | Meaning |
|---|---|
| `left-alone` | LIVING satellite answered; same release; no action |
| `kill-pending` | Write-ahead row **committed before ANY signal** |
| `killed` | Port freed by the ladder (SIGTERM → grace → SIGKILL → verify) |
| `kill-pending-write-failed` | The write-ahead row could not be committed → **no signal**; run ends |
| `port-still-occupied` | Port still held after SIGKILL + verify window; caller must NOT start |
| `no-occupant` | **PATH-DEPENDENT:** the COLD path treats it as a benign pass-through to start (INFO, no alarm); the ROLL path (the old satellite was already killed) is a LOUD down-leaving refusal — ERROR + alarm + summary "old satellite gone — replacement NOT started" (approver iteration 002) |
| `refused-predicate:<code>` | Pre-probe refusal (`refusals.py` codes); `legacy-views-unit-present` = the pre-cutover guard — the EXPECTED outcome before cutover (§2.7) |
| `refused-foreign-deployment` | Occupant attributes to ANOTHER root; no signal. DETERMINISTIC for the monitor (approver finding d): a static fact no retry changes ⇒ the monitor stands down instead of burning a cycle to `reensure:exhausted` every ~11 min |
| `refused-version-unestablished` | E13: occupant's release could not be learned locally; fail safe, kill nothing |
| `unattributable` | Resolvable pid, attribution None — killed under E8(d); row names it |
| `started:ok` | Transient unit answered health within the bound AND the FULL DD6 tuple held: unit ACTIVE + live MainPID + listener + `/views/livez` (the unit half is read on the same tick as the probe; the listener/livez half is the probe's own verdict) AND — on the E13 roll path — the `_verify_new_release` verdict (`replacement_verified: true`). An ABSENT `replacement_verified` key is NOT a proof. A path that cannot prove the tuple never lands here — it lands on `started:unhealthy-after-bound`. |
| `started:lost-race` | **RECLASSIFIED 2026-12-20 (roll-silent-exit fix):** only when the colliding unit is VERIFIED healthy-serving — unit ACTIVE + live MainPID + listener + `/views/livez` (`peer_verified: true` in detail). A deactivating / ghost / inactive / unknown collider is NOT a benign lost race: it goes to the in-roll bounded retry and ends `started:ok` (verified) or `start-failed:unit-busy` — never a silent END |
| `start-pending` | **NEW (write-ahead):** committed BEFORE every start attempt; carries `roll_generation` (= the preceding `kill-pending` row id; `null` for a cold START); terminal rows carry the same linkage |
| `start-failed:unit-busy` | **NEW:** the ghost-window collision survived the in-roll bounded retry (`systemd-run` still refused) — ERROR + alarm; detail carries the last `collider_state_pre`, every failed `systemd-run` rc/stderr and the attempt count |
| `ensure:exception` | A generic ensure FAILURE — committed by the ensure BODY's own catch-all (which returns the result, so the done-callback does NOT double-write) OR by the task-boundary done-callback when the task RAISED; exactly ONE row per failed run; ERROR + alarm — no run ends silently (M27 — `ensure:interrupted` is reserved for cancellation) |
| `reensure:attempt` / `reensure:recovered` / `reensure:exhausted` | **NEW (default-ON re-ensure monitor):** each bounded retry logged + audited; `exhausted` at the attempt cap = the LOUD terminal (ERROR + alarm); healthy ticks reset the counter (§9) |
| `started:exited:<code>` | Unit EXITED inside the wait window |
| `started:unhealthy-after-bound` | Unit not living at the 60 s bound; alarm raised; **unit LEFT RUNNING** (not stopped) |
| `started:replacement-unverified` | **ALARM-ONLY** — never a row outcome: the E13 re-verify failed AFTER the unit answered health. The audit ROW lands `started:unhealthy-after-bound` with `replacement_verified: False` in its detail (DD6 — an unverified post-start path is never `started:ok`); this string names the alarm raised alongside it. |
| `start-refused:<reason>` | The start itself failed (polkit / bus / binary / unit creation) — the deadliest outcome (occupant killed, replacement NOT started); always alarms |
| `refused-predicate:unknown` | The refusal module answered `refused=True` with NO code — a DECLARED tail (`UNCLASSIFIED_PREDICATE`, a member of the closed `PREDICATE_TAILS`), classified TRANSIENT by the monitor (a "no code returned" condition is not a static fact — fail toward action); the outcome string is unchanged |
| `ensure:interrupted` | Task CANCELLED between kill and start (`CancelledError`) — terminal row; no run ends on a bare `kill-pending`; never used for a generic exception |
| `skipped-gate` | An arming gate leg failed; nothing ran. Reason `disabled-by-operator` = the operator kill switch `ENSEMBLE_SATELLITES_ENSURE=0` (§2.7) |

**Audit-before-signal:** the `kill-pending` row is committed before any signal; a failed audit write means **no signal and no start**.

---

## 8. Known gaps and dependencies

- **Supervision carve-out (sibling lane, dependency).** The promote/restart preflight currently treats a surviving satellite as supervision-owned outside the main's cgroup and **halts `exit 78` pre-TXN**. The sibling lane adapts the carve-out to the **same user-bus leaf** (§2.3). Pre-existing note: the next promote may halt at preflight regardless of this feature until the carve-out lands.
- **Bakes into the audit table:** the occupant surface is secret-free by construction — stores `exe`, `argv0`, `cwd`, cgroup leaf and a sha256 of the raw cmdline; never raw argv, never env values.
- **Wrapper retirement:** the wrapper's bounded exit-75 boot-tempfail ladder is retired with the wrapper (decision D11, flagged, not redesigned).
- **Docs updated in this dispatch:** `docs/runbooks/ensemble-views-standalone.md` (the satellite-model addendum + the dated `PartOf=` supersession note) and the `docs/deployment.md` §14.6 pointer to this runbook.

---

## 9. Verify satellites after commit (the promote hand-back check)

**Where this comes from:** the roll-silent-exit fix (2026-12-20) — plan
`.agents/shared/planning/satellites/roll-silent-exit-fix-plan.md` (goals G7/G9, design
DD10/DD11; decisions.md §0b rulings 10–11). The live incident (promote run
`r-20261220-200341-094a`) left the views satellite down ≈12m41s with NO journal line —
the boot-time roll could end silently. The promote now VERIFIES the outcome itself and
says so in the promote journal the next operator reads. Companion runbook:
`promote-handback-serving-green-closer.md` §11.

### 9.1 The promote-journal line (`satellite rolled: …`)

**The verdict is RELEASE-AWARE (2026-12-22 roll-repair).** The check reads the
running satellite's release (from `/proc/<pid>/exe`) and compares it with the
promoted version, so the journal line names the release it verified:
`ok … release=<ver>` · `FAILED stale-release (running=<ver> promoted=<ver>)` ·
`UNDETERMINED release-unresolved` (the running release could not be read) ·
`UNDETERMINED release-unknown` (the promoted version is unknown). A
release-blind `ok` is never written — a satellite still serving an OLDER
release is a NAMED FAILED verdict, and the default-ON re-ensure monitor
retries the roll. The promote exports `ENSEMBLE_SATELLITES_HANDBACK_PROMOTED`
(the promoted version) for the comparison.

The `ENSEMBLE_PROC_ROOT` seam is **TEST-ONLY** — see the hand-back runbook
§11.0 (`docs/runbooks/promote-handback-serving-green-closer.md`): it is
honoured only with `ENSEMBLE_SATELLITES_HANDBACK_TESTMODE=1` AND a non-live
`@<env>.service` token in the target's unit name (the token is the gate — the
target's own identity — and the LIVE comparison is **case-insensitive**); for a
live token it is **disabled with a loud warn** (it can never arm in a live
promote), and an unresolved token (no `@`) fails closed — the target is
skipped. Every row a seam-read produces carries the `testmode=1` disclosure, so
a redirected read can never be mistaken for a production verdict. An **empty**
`ENSEMBLE_SATELLITES_HANDBACK_TARGETS` is not "no targets" (the default falls
back to the live row) and the token is taken after the first `@`, cut at the
first `.` — see the hand-back runbook §11.0.

After every successful promote — post-commit, with the main readyz-green — the promote
executor runs a bounded wait (default **90 s** per managed deployment; the v1 armed
deployment is live: unit `ensemble-satellite-views@live.service`, port 9850,
`/views/livez`) asserting the roll's end-state: unit ACTIVE with a live MainPID
(`systemctl --user show`), exactly ONE listening socket on the declared port, and
`/views/livez` answering 200. The verdict is journaled (event `satellite_rolled`) and
written to the ceremony narrative log (`_log`/`_warn`):

| Journal line | Meaning | Operator action |
|---|---|---|
| `satellite rolled: ok (unit=… port=… pid=… elapsed=…s)` | the roll's end-state verified: unit active + live pid + exactly ONE listener + livez 200 | none |
| `satellite rolled: FAILED unit-inactive (… last_state=<state> …)` | the unit is NOT active (the observed state is named) — the roll did not end in a serving satellite (`Restart=no` means it will not self-heal) | read the audit tail (§9.2); the monitor is retrying (§9.3) |
| `satellite rolled: FAILED no-mainpid (…)` | unit active but MainPID=0 — the main process exited and stays down | read the audit tail; check `journalctl --user -u 'ensemble-satellite-views@live.service'` |
| `satellite rolled: FAILED listener-count=<n> (…)` | the declared port has `n` LISTEN sockets: 0 = the satellite never bound; 2+ = a collision (a ghost of the old unit or a foreign occupant) | `ss -ltnp \| grep ':9850'` — identify the holders; do NOT pattern-kill (§4a.1(c) is the guarded form) |
| `satellite rolled: FAILED livez=<code> (…)` | a listener exists but the edge answers non-200 (`000` = transport failure / timeout) | `curl -sS http://192.168.1.151:9850/views/livez`; a 503 body is the stale-version shape (§4a.3) |
| `satellite rolled: FAILED timeout (… waited=90s)` | the budget expired with NO readable satellite state — **NOT evidence the satellite is down**; the check could not SEE (the user bus / `systemctl` unreachable from the executor's context) | probe manually: `systemctl --user show 'ensemble-satellite-views@live.service' -p ActiveState -p MainPID` |
| `satellite rolled: UNDETERMINED host-unresolved (unit=… port=… — no bind host resolved: set ENSEMBLE_SATELLITES_HANDBACK_HOST or fix the unit Environment)` | NO bind host resolved (no `ENSEMBLE_SATELLITES_HANDBACK_HOST`, no `ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_HOST` in the unit Environment, no manifest row for the unit's `@env`) ⇒ the satellite was NEVER probed — NOT a failure verdict and NOT a timeout; the check FAILS FAST (no 90 s wait, no probe) and stays non-fatal (X4, 2026-12-21) | set `ENSEMBLE_SATELLITES_HANDBACK_HOST` for the promote, or fix the unit's `ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_HOST`; then re-promote (or probe manually: `curl -sS http://<bind-host>:9850/views/livez`) |
| `satellite rolled: FAILED livez-undetermined (…)` | the livez stage could not be READ at all (no probe result — e.g. the `curl` binary was absent) — a named reason, NOT a masquerading `timeout` (X9) | give the executor a `curl` (or `ENSEMBLE_SATELLITES_HANDBACK_CURL`); probe manually: `curl -sS http://<bind-host>:9850/views/livez` |
| `satellite rolled: FAILED listener-undetermined (…)` | the LISTENER CENSUS could not be READ (neither `ss` nor `lsof` usable) — a named reason instead of a stale earlier observation (e.g. a `unit-inactive` that contradicts `last_state=active`) (R2) | give the executor a usable `ss` (or `lsof`), or set `ENSEMBLE_SATELLITES_HANDBACK_SS`/`_LSOF`; probe manually: `ss -ltnp \| grep ':9850'` |
| `satellite rolled: FAILED state-undetermined (…)` | the UNIT STATE could not be READ after a prior poll had produced an observation — a named reason instead of a stale earlier observation (R2). A read that fails on the FIRST poll and never recovers still reports `timeout` (the documented "budget expired with NO readable state" shape) | check the user bus / `systemctl` reachability from the executor's context: `systemctl --user show 'ensemble-satellite-views@live.service' -p ActiveState -p MainPID` |

Three skip lines exist (event `satellite_handback`):
`satellite handback: skipped (manager disabled)` — `ENSEMBLE_SATELLITES_ENSURE` is a
false token (the install `.env` is read WITHOUT printing any value; §2.7) — and
`satellite handback: skipped (check disabled)` — the check's own escape hatch
`ENSEMBLE_SATELLITES_HANDBACK_CHECK=0` — and
`satellite handback: skipped (not armed for env=<env>)` — the deployment's own env
(`_supervision_self_env`: `ENSEMBLE_SELF_ENV`, then `INSTALL_DIR/.env`, then
auto-derive; dev|demo|live|sandbox) is not armed for the satellite (v1 arms LIVE
only — `daemon/satellites/manifest.py` `load_manifest` `armed_deployments ==
("live",)`), so a dev/demo/sandbox promote does NOT burn the 90 s wait or journal a
false `FAILED unit-inactive`; returns 0 WITHOUT polling. An UNRESOLVED self-env
does NOT skip (fail-open to the check).

`satellite handback: skipped (no targets)` — the target spec yielded NO
checkable target (an all-empty `ENSEMBLE_SATELLITES_HANDBACK_TARGETS` —
separators only, e.g. `;;` — or a spec whose every entry is malformed) ⇒
nothing was probed, nothing was waited on, and the promote is untouched;
returns 0 (X8, 2026-12-21 — before this the all-empty spec exited with neither a
log line nor a journal row). An EMPTY variable value is NOT an empty spec — it
falls back to the default live target.

**Host derivation (C1).** The livez probe targets the deployment's BIND HOST — never
loopback by default (the live satellite binds `192.168.1.151:9850`, so a `127.0.0.1`
probe can never go green on the live host). Precedence (first that resolves wins):
(1) the literal `ENSEMBLE_SATELLITES_HANDBACK_HOST` override; (2) the running unit's
`ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_HOST` (from `systemctl --user show <unit>
-p Environment`); (3) the satellite manifest default for that deployment
(`daemon/satellites/manifest.py` `LIVE_BIND_HOST` = `192.168.1.151` for live/demo,
`127.0.0.1` for dev — mirrored in the shell, the daemon module is never imported).
The third target field (a full `http(s)://` URL) still WINS over every host
derivation. When NO host resolves the livez stage is UNDETERMINED (never a
fabricated loopback probe): the target reports the DISTINCT verdict
`satellite rolled: UNDETERMINED host-unresolved (…)`, FAILS FAST (no wait budget
burned, no probe) and stays non-fatal (X4, 2026-12-21; it used to burn the full
90 s and masquerade as `FAILED timeout … host=unresolved`).

**Placement (non-fatal).** The hand-back runs AFTER `lock_release` (outside the
pipeline lock) and is non-fatal by contract: the function always returns 0, never
exits, and the call site is `satellite_handback_check || true` — the promote's exit
codes (0 committed · 1 rolled back · 78 refusal) are UNCHANGED by a FAILED verdict.
The placement is deliberate: the hand-back verifies a COMMITTED promote (it must not
hold the pipeline lock for its bounded wait — concurrent promotes are already
serialized by the commit itself) and it probes the live deployment's bind host.

**The check is NON-FATAL for the promote** (a FAILED verdict never flips the promote's
exit code — the promote stays committed) **and LOUD** (FAILED lines ride the ceremony
log at WARN). The grep token for the ceremony log / journal:

```bash
grep 'satellite rolled' <promote-journal-or-log>
```

### 9.2 The audit tail (`satellite_audit_events`)

The journal line says the promote's VIEW; the audit tail says the manager's. Newest
row per env:

```sql
SELECT ts, outcome, occupant_pid, probe_outcome, detail
FROM satellite_audit_events
WHERE deployment_name = 'live'
ORDER BY ts DESC
LIMIT 10;
```

| Newest row | Reading |
|---|---|
| `started:ok` with `replacement_verified: true` | the roll ended in a VERIFIED replacement (unit + MainPID + listener + livez) — the healthy terminal |
| `started:lost-race` | benign ONLY with `peer_verified: true` in the detail (a genuine peer was already serving). Any other lost-race shape is a fix-plan defect (DD2) |
| `start-failed:unit-busy` | the ghost-window collision survived the in-roll bounded retry — the roll FAILED with an alarm; the monitor takes over |
| `start-pending` (no later terminal row) | a write-ahead row with no terminal after it = a run that died mid-start (task boundary exception ⇒ `ensure:exception`); treat as a down satellite |
| `refused-*` / `start-refused:<reason>` | the manager refused (or the start itself failed) — always alarmed; the deadliest shape is `start-refused:*` (occupant killed, replacement NOT started) |
| `no-occupant` (ROLL path only) | the old satellite was killed and the replacement was NOT started — LOUD (ERROR + alarm + summary). The COLD path's `no-occupant` is a benign pass-through (INFO, no alarm) |
| `reensure:attempt` / `reensure:recovered` / `reensure:exhausted` | the monitor's rows (§9.3) |

### 9.3 The default-ON re-ensure monitor

The boot ensure is no longer the only chance a satellite gets. A monitor loop in the
main daemon (alongside the ensure — same deps, same manifest, same audit ledger;
cancelled at shutdown) re-runs the ensure with BOUNDED backoff when a managed
satellite is not serving while the kingdom-node is up.

**The knobs** (`daemon/config.py` → `services.satellites_reensure_*`, env
`ENSEMBLE_SATELLITES_REENSURE_*`):

| Knob | Default | Meaning |
|---|---|---|
| `satellites_reensure_enabled` (`ENSEMBLE_SATELLITES_REENSURE`) | **true** | the master kill switch (§9.4) |
| `satellites_reensure_initial_delay_s` | 45 | delay before the FIRST tick (the boot ensure gets the head start) |
| `satellites_reensure_interval_s` | 30 | the tick cadence |
| `satellites_reensure_base_backoff_s` | 2 | the first backoff wait; each further attempt doubles it (×2) |
| `satellites_reensure_max_backoff_s` | 120 | the per-wait ceiling |
| `satellites_reensure_max_attempts` | 5 | the bounded attempts per cycle (the cap ⇒ the LOUD terminal) |
| `satellites_reensure_cooldown_s` | 600 | how long the monitor cools down after an exhaustion |

**One tick, one decision.** For the armed deployment of THIS environment:

* **STAND DOWN** (no action; the counters stay untouched): the main is not up
  (boot epoch unset or readiness not green) · the boot ensure task is still in
  flight · the newest audit row is a mid-roll row (`kill-pending` / `killed` /
  `start-pending`) younger than `3 × post_start_wait_s` · the satellite is
  HEALTHY (unit ACTIVE + live MainPID + a listener on the declared port +
  `/views/livez` **200** — a 503-stale satellite is NOT healthy; a healthy tick
  RESETS the attempt counter, the backoff and the cooldown) · the health
  verdict could not be READ (the monitor never acts on a guess) · the
  deployment is inside its cooldown.
* **ACT**: the unit is inactive/not-found while the main is up (`trigger`
  `unit-inactive`), or the unit is up but the satellite does not SERVE
  (`trigger` `unit-not-serving`), or the newest row for the env is a
  non-verified terminal — `started:lost-race`, `start-failed:*`,
  `start-refused:*`, `refused-*`, `ensure:exception`, `ensure:interrupted`,
  `started:unhealthy-after-bound` (`trigger` `unverified-terminal`). One
  attempt = one `reensure:attempt` row (INFO log; the detail carries `env`,
  `deployment`, `trigger`, `attempt` n/N and `delay_s`) + ONE awaited
  `satellite_ensure` call (never two concurrent ensures).
* **RECOVERED**: the attempt ended in a VERIFIED satellite (`started:ok` /
  `left-alone`) ⇒ one `reensure:recovered` row and the counters reset.
* **EXHAUSTED**: the bounded cap (5 attempts; the waits are 2, 4, 8, 16, 32 s
  by default) was burned without a verified satellite ⇒ one
  `reensure:exhausted` row + a LOUD alarm, then a **cooldown** (600 s). After
  the cooldown the monitor starts a FRESH cycle of N attempts (each exhaustion
  alarms again) — so the monitor never becomes a permanent blind spot and never
  thrashes. A healthy tick (or a new boot) resets the counter.

The attempt waits are the shared DD8 schedule (`daemon/satellites/backoff.py`):
the wait for attempt *n* is `base × 2^(n-1)`, capped at `max_backoff_s`.

**Amendment (2026-12-21) — the monitor may never retry a deterministic refusal.**
The stand-down set above is now explicit and complete:
* `skipped-gate` and `refused-predicate:*` are classified by **REASON**, never by
  outcome prefix (re-pass X2): ONLY the arming-gate reasons `platform-unsupported`
  / `disabled-by-operator` / the not-armed shape(s) (`role-public-surface`,
  `env-unresolved`, `install-layout-missing`, `not-frozen`,
  `exe-not-under-releases`, `manifest-row-missing`, `deployment-not-armed`,
  `main-port-ephemeral`, `exe-not-current-release`, `pytest-default-off`), the
  predicate `legacy-views-unit-present`, and the `port-*` predicate family
  (`port-unset` / `port-invalid` / `port-below-floor` / `port-deny-list`) are
  DETERMINISTIC ⇒ the tick stands down — NO attempt consumed, NO
  `reensure:attempt` row, NO `reensure:exhausted` alarm. EVERYTHING else —
  `gate-error`, `occupant-tables-unreadable`, `occupant-unresolvable`, any
  unknown reason, and a refusal with no readable reason — is TRANSIENT ⇒ the
  monitor ACTS (fail toward action, never toward blindness); a `gate-error` row
  also raises an alarm (ERROR). If the ensure itself RETURNS a deterministic
  refusal, the attempt it just consumed is rolled back.
* `ENSEMBLE_SATELLITES_ENSURE=0` STOPS the monitor (§9.4) — the operator's
  "no satellites" switch now reaches the monitor too.
* A gate reporting `armed=False` ⇒ stand down (the gate's `armed` verdict is the
  authority — not the presence of an `env_name`).
* A unit state that carries an `error` (bus/polkit/binary failure — "cannot see
  the unit") is UNKNOWN, not "unit is gone": the tick stands down instead of
  re-ensuring on a guess.
* The mid-roll guard keys on the ROLL-GENERATION LINKAGE (a roll-progress row
  with no newer terminal row of the same generation = an OPEN roll), so a long
  kill ladder or a retry window can no longer outlive the guard; the
  `3 × post_start_wait_s` age window is only a backstop for a progress row
  without linkage.
* The monitor's audit WRITE is timeout-bounded and its audit READ is off the
  event loop — a wedged database can no longer stall readyz or make the safety
  net vanish without a trace. The monitor task also carries a done-callback: an
  unexpected death logs ERROR and alarms; a clean cancel is silent.

### 9.4 Kill switches

| Switch | Side | Effect of `=0` |
|---|---|---|
| `ENSEMBLE_SATELLITES_ENSURE` (house false tokens `0`/`false`/`no`/`off`) | the manager (§2.7) AND the re-ensure monitor | the ensure never arms (one `skipped-gate` row per start) AND the promote's hand-back check skips (`satellite handback: skipped (manager disabled)`) AND the re-ensure monitor NEVER starts (one INFO log at boot, no audit rows, no ensure call) |
| `ENSEMBLE_SATELLITES_REENSURE` (house false tokens `0`/`false`/`no`/`off`; the same rule as `ENSEMBLE_SATELLITES_ENSURE`) | the monitor | the monitor loop NEVER starts — one INFO log at boot, NO audit rows, no ensure call ever |

`ENSEMBLE_SATELLITES_HANDBACK_CHECK=0` (check only): the post-commit satellites
verdict is skipped — the promote journal carries
`satellite handback: skipped (check disabled)`; the manager and the monitor are
unaffected. Escape hatch, never a steady state — the same doctrine as §4's
kill switches.

### 9.5 When to escalate

- **`reensure:exhausted` in the audit tail** — the monitor burned its bounded retries
  without a verified satellite: the satellite is down and automatic recovery gave up.
  Escalate to the cutover runbook's manual forms (§4a verification; the §4a.1(c)
  guarded process form is the ONLY sanctioned way to touch a port holder).
- **A `satellite rolled: FAILED …` hand-back line that persists across two promotes**
  (or any `start-refused:*` / `ensure:exception` row) — investigate the audit tail's
  `detail` before the next promote, not after.
- **`satellite rolled: FAILED timeout`** — not evidence of a down satellite; verify
  the user bus (`loginctl show-user <user> -p Linger`, `systemctl --user show …`)
  before treating it as an outage.

