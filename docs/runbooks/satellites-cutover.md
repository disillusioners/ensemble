# Satellites Cutover — `ensemble-views.service` → kingdom-node start-time satellite ensure

**Status:** procedure only. **Stage only — this change performs NO promote.** The cutover date is the Emperor's decision and is **NOT scheduled**; this document is the operator procedure for when that decision is made.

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

## 4. Cutover procedure (in order)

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
| `refused-predicate:<code>` | Pre-probe refusal (`refusals.py` codes); `legacy-views-unit-present` = the pre-cutover guard — the EXPECTED outcome before cutover (§2.7) |
| `refused-foreign-deployment` | Occupant attributes to ANOTHER root; no signal |
| `refused-version-unestablished` | E13: occupant's release could not be learned locally; fail safe, kill nothing |
| `unattributable` | Resolvable pid, attribution None — killed under E8(d); row names it |
| `started:ok` | Transient unit answered health within the bound (`replacement_verified: False` when the E13 re-verify could not confirm the new listener's release) |
| `started:lost-race` | Double start (`AlreadyExists` / `EADDRINUSE`) |
| `started:exited:<code>` | Unit EXITED inside the wait window |
| `started:unhealthy-after-bound` | Unit not living at the 60 s bound; alarm raised; **unit LEFT RUNNING** (not stopped) |
| `started:replacement-unverified` | **ALARM-ONLY** — never a row outcome: the row stays `started:ok` with `replacement_verified: false` in detail; this string only names the alarm |
| `start-refused:<reason>` | The start itself failed (polkit / bus / binary / unit creation) — the deadliest outcome (occupant killed, replacement NOT started); always alarms |
| `ensure:interrupted` | Task cancelled between kill and start — terminal row; no run ends on a bare `kill-pending` |
| `skipped-gate` | An arming gate leg failed; nothing ran. Reason `disabled-by-operator` = the operator kill switch `ENSEMBLE_SATELLITES_ENSURE=0` (§2.7) |

**Audit-before-signal:** the `kill-pending` row is committed before any signal; a failed audit write means **no signal and no start**.

---

## 8. Known gaps and dependencies

- **Supervision carve-out (sibling lane, dependency).** The promote/restart preflight currently treats a surviving satellite as supervision-owned outside the main's cgroup and **halts `exit 78` pre-TXN**. The sibling lane adapts the carve-out to the **same user-bus leaf** (§2.3). Pre-existing note: the next promote may halt at preflight regardless of this feature until the carve-out lands.
- **Bakes into the audit table:** the occupant surface is secret-free by construction — stores `exe`, `argv0`, `cwd`, cgroup leaf and a sha256 of the raw cmdline; never raw argv, never env values.
- **Wrapper retirement:** the wrapper's bounded exit-75 boot-tempfail ladder is retired with the wrapper (decision D11, flagged, not redesigned).
- **Docs updated in this dispatch:** `docs/runbooks/ensemble-views-standalone.md` (the satellite-model addendum + the dated `PartOf=` supersession note) and the `docs/deployment.md` §14.6 pointer to this runbook.
