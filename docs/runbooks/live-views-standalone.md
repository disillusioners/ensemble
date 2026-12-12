# Live-Views Standalone Public Surface — Install / Enable / Flip / Disable / Rollback Runbook

**Commission:** ENSEMBLE-53 — *the public live-views surface moves off the main daemon's port into its own process*, so the main (`www.ensem.dev`) can become private-access only.
**Plan of record:** `.agents/shared/planning/live-views-standalone-public-surface/` — `plan.md` (the master), `phase-a-standalone-role.md` (the standalone process), `phase-b-main-fence.md` (the main-side fence), `proofs-and-release.md` (the D7 proof matrix + the release mechanics).
**Guideline of record:** `docs/guidelines/guideline-live-views-standalone.md` (the standing doctrine; this runbook is the procedure it points at).

**The one-line contract this runbook exists to protect:**

> The public namespace is **exactly `PathPrefix /views/public`** — nothing narrower and nothing wider. It is served by **its own process** (the same promoted artifact under a role marker, bound to `192.168.1.151:9850`), the gate stays **daemon-side**, and the main **refuses** the namespace (410 + a stable token) once the role is configured. **Absence resolves to NEUTRAL**: with no role marker, the main behaves exactly as today.

---

## 0. WHAT THIS RUNBOOK IS — AND WHAT IT IS NOT

**The release lane NEVER applies any of this.** The unit artifact, the exec wrapper, the edge route, the DNS record, the TLS act, the ufw rules and the base-URL flip are all **OPERATOR ACTS** performed at the ceremony. This runbook describes those acts; it does not perform them and it is not a script to paste blindly.

**Every command below is an operator act** and is marked as such. Commands marked *(artifact)* are the contents of files that ship with the release and that the operator installs — they are shown here so the operator can verify what was installed.

**The release ships:** `scripts/systemd/ensemble-views.service` (the unit artifact) and `scripts/systemd/ensemble-views` (the exec wrapper). **The release does not install them, does not enable them, and does not start them.**

---

## 1. PRECONDITIONS (all must hold before §2)

1. **The release that carries the standalone role has been promoted** (the standalone is the same promoted artifact — there is no second binary).
2. **The fix lane's merge has landed** (the main-side fence mounts against the post-fix route table).
3. **The edge route for the public surface is COMMITTED** — the route is applied in §4, BEFORE the flip, because minted links resolve only once the route exists.
4. **The fleet pool has headroom** for a second long-lived process, or the first boot is sequenced after the concurrent fan-out drains. A leg refused by the guard (`budget-reservation-saturated`) is a **fleet-budget fact, not a defect** — report it, do not weaken the leg.
5. **The operator has the five node IPs** (`192.168.1.101` … `192.168.1.105`) — the same five the main's `9797/tcp` rule already admits. Do not invent addresses.

---

## 2. INSTALL (operator act)

1. **Install the unit artifact and the exec wrapper into the install root** — the unit's `ExecStart` points at the install-root wrapper (`/home/nea/agents-ensemble/ensemble-views`), NOT at `current/` (the release pointer moves on every promote and would orphan the wrapper).
2. **Verify the unit parses** *(offline, no daemon needed)*:
   ```bash
   systemd-analyze verify /path/to/ensemble-views.service
   ```
3. **Verify the wrapper's env allow-list** *(artifact)*: an explicit **per-variable** list — no glob, and **no LLM proxy key**. (`env -u POSTGRES_*` is a **silent no-op**: the shell does not glob env names, so a globbed scrub leaves the ambient value visible.)
4. **Do NOT start it yet.** §3 enables it; §4 flips the base URL; §5 verifies.

**The unit's contents that matter** *(artifact — verify what you installed)*:

```ini
[Unit]
Description=Ensemble public live-views surface (standalone role)
After=network-online.target ensemble-main.service
Wants=network-online.target
PartOf=ensemble-main.service          # restart-together, NEVER failure-coupling
# NO Requires=, NO BindsTo=            # those would kill the public surface with the main

[Service]
Type=simple
User=nea
WorkingDirectory=/home/nea/agents-ensemble
ExecStart=/home/nea/agents-ensemble/ensemble-views
Restart=on-failure
RestartSec=10
RestartPreventExitStatus=75 78       # 75 = the DB preflight's tempfail; 78 = a config refusal
SuccessExitStatus=143
KillMode=mixed
TimeoutStopSec=90
Environment=MALLOC_ARENA_MAX=2
Environment=ENSEMBLE_LIVE_VIEWS_STANDALONE_ROLE=public-surface
Environment=ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_HOST=192.168.1.151
Environment=ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_PORT=9850
Environment=ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0   # PINNED EXPLICITLY — never `env -u` it
MemoryHigh=1G
MemoryMax=1600M                       # the cgroup cap IS the reservation
CPUQuota=200%

[Install]
WantedBy=ensemble-main.service
```

**Four things in that block that bite, and why:**

- **`ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0` is pinned EXPLICITLY.** `env -u` on it strips the ambient guard and the boot sweep then KILLS LIVE processes (the 2026-10-31 incident). Pin it; never un-set it.
- **NO `EnvironmentFile=`.** D-Bus exposes every secret in it to any local uid. The secrets come from the wrapper's allow-list; the unit's `Environment=` lines carry only NON-SECRET operational markers.
- **NO `ENSEMBLE_RAM_GUARD` line.** The RAM-guard boot sweep runs inside the MAIN's lifespan and is host-wide — running it here would stop the MAIN's live tool lanes.
- **ONE uvicorn worker.** N workers multiply the passcode rate-limit capacity (5 burst / 5 per minute per IP) by N.

---

## 3. ENABLE (operator act)

**Order matters: firewall → unit → start.**

1. **The ufw allow rules — FIVE, one per node IP (operator act).** `ufw` is ACTIVE with `Default: deny (incoming)`; `9797/tcp` is allowed ONLY from the five node IPs (plus `22/tcp`). **There is no wildcard-port rule**, so `9850` needs one rule per node IP:
   ```bash
   # one rule PER node IP — five in total (the operator's exact ufw form)
   sudo ufw allow from 192.168.1.101 to 192.168.1.151 port 9850 proto tcp
   sudo ufw allow from 192.168.1.102 to 192.168.1.151 port 9850 proto tcp
   sudo ufw allow from 192.168.1.103 to 192.168.1.151 port 9850 proto tcp
   sudo ufw allow from 192.168.1.104 to 192.168.1.151 port 9850 proto tcp
   sudo ufw allow from 192.168.1.105 to 192.168.1.151 port 9850 proto tcp
   ```
   *(the same five sources as the main's `9797` rule; verify the whole set with `sudo ufw status` before continuing.)*

   **Do NOT add a wildcard-port rule.** The port's protection is the edge vhost + the daemon-side passcode gate + the per-view write token — NOT loopback, and NOT a wide ufw hole.

2. **Enable the unit** (operator act):
   ```bash
   sudo systemctl enable ensemble-views.service
   sudo systemctl start ensemble-views.service
   ```
   `WantedBy=ensemble-main.service` means `systemctl start "$ENSEMBLE_RESTART_UNIT"` brings BOTH units onto the new `current/` — the skew window stays closed.

3. **Read the boot evidence** (operator act):
   ```bash
   journalctl -u ensemble-views.service -n 200 | grep -E 'STARTUP-MANIFEST|\[LiveViews\]'
   ```
   Expected: ONE `[STARTUP-MANIFEST] role=public-surface services=[…]` line (the `services=[…]` list is sorted and names ONLY the public allow-list) and ONE `[LiveViews] role=public-surface … bind=192.168.1.151:9850` line.

4. **The main-side role** (operator act — the fence arm): the main must carry the role marker too, or it keeps serving the public namespace itself (which is safe but is not the split). The main's effective environment is emptied by a systemd drop-in, so the main's role comes from the **shared yaml** — the operator's wiring, at the ceremony.

---

## 4. FLIP (operator act — the ceremony)

**Order: the edge route FIRST, then the base URL, then the main restart.**

1. **Apply the edge route** (the data-center-scripts lane's artifact, applied by the operator). It must answer on the public name BEFORE the flip — the minted links resolve only once the route exists.
2. **Set the shared base URL** to the public origin: `live_views.external_base_url` (today's value `https://www.ensem.dev` is the **named rollback**).
   - A **NON-NONE** yaml value beats the environment; an **ABSENT or None-valued** key does not. The key is the shared one — both processes must agree on it.
   - There is NO `live_views.standalone.public_base_url`: a second base key would be a second thing to keep in agreement.
3. **Restart the main daemon** (operator act). The flip takes effect ONLY after a restart — the resolver snapshots the config value at construction and the runtime fallback is populated once at the lifespan.
   ```bash
   sudo systemctl restart ensemble-main.service
   ```
4. **Read the flip's evidence**: the tripwire is **LOUD, NOT BLOCKING** and names the tier it observed. `LIVE_VIEWS_MINT_BASE_MISMATCH` means the running daemon still holds the old value (the restart has not happened or did not pick it up); `LIVE_VIEWS_MINT_BASE_UNSET` means the daemon is minting Host-derived or bind-evidence links (the key is unset in the running process).

**THE FLIP CHANGES WHAT THE DAEMON MINTS, NOT WHAT THE PAGE MAY FETCH.** The page is origin-agnostic by construction; no CSP change and no two-keys-must-agree coupling ride on this.

---

## 5. VERIFY (operator act — the probes)

1. **The health probe — a DIRECT LAN probe** (the edge's `PathPrefix /views/public` never forwards `/views/livez`; it starts `/views/l`):
   ```bash
   curl -sS -i http://192.168.1.151:9850/views/livez
   ```
   Expected: `200` and a body carrying `"status":"ok"`, `"role":"public-surface"`, `"serving":true`, and **NO `roots` field**. Probe the LAN address, not `localhost`.
2. **The state table** (the body is the five base keys on EVERY state): `200` serving · `503` `disabled` · `503` `degraded` · `503` `stale-version` · `503` `db-unreachable` · `200` with `main_reachable:false` when the main is unreachable.
3. **The main's fence** (after the main-side role is configured): `GET http://<main>:9797/views/public/<root>/<rel>` ⇒ `410 GONE`, `no-store`, and the body `{"error":"live_views_public_surface_fenced","reason_token":"LIVE_VIEWS_PUBLIC_SURFACE_FENCED","serving":false}` — for EVERY method (a GET-only refusal would let the POST lane through).
4. **The startup manifest**: `journalctl -u ensemble-views.service | grep STARTUP-MANIFEST` ⇒ the started set equals the public allow-list.
5. **An unrun probe is an OPEN RISK, not a pass.**

---

## 6. DISABLE (operator act — stop the public process, keep the main serving)

1. **Stop the unit**:
   ```bash
   sudo systemctl stop ensemble-views.service
   ```
   The main is unaffected (no `Requires=`, no `BindsTo=`).
2. **Unset the role on the MAIN** so the main returns to the NEUTRAL behaviour and **serves the public surface again** (the fence is a main-side property; stopping the standalone alone does NOT lift it).
3. **Leave the ufw rules in place** unless the port is being closed for good — the rules are inert while nothing listens, and removing them is a separate act.

---

## 7. ROLLBACK (operator act — the full reversal)

1. **Stop the unit** (§6 step 1).
2. **Unset the role** on both processes (§6 step 2) ⇒ the main serves the public surface again, un-fenced.
3. **Restore the base URL** to `https://www.ensem.dev` and **restart the main** — the flip, in either direction, takes effect only after a restart.
4. **What survives:** everything. No migration delta, no schema change, no data loss — the minted passcode rows live in the DB and both processes read them. What is lost is only the second process's uptime.
5. **What must NOT be rolled back:** the promoted artifact itself. The standalone is the SAME binary; there is nothing to un-deploy.

---

## 8. HAZARDS — THE DO-NOT LIST

- **Do NOT hand-start the standalone from a shell** for a quick test: it inherits the main's cgroup and becomes reapable by the main's boot sweep. The unit is the only supported start path.
- **Do NOT `env -u ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES`** — that strips the ambient guard and the sweep kills LIVE processes.
- **Do NOT scrub the environment with a glob** (`env -u POSTGRES_*` is a silent no-op). Scrub per variable, or set it explicitly.
- **Do NOT set `DAEMON_PORT=9850`** in the unit — the install yaml's `daemon.port: 9797` silently shadows it. Use the dedicated `ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_*` keys.
- **Do NOT put the role in the shared install yaml** — both processes would read it.
- **Do NOT mount the app-wide `CORSMiddleware`** on the standalone: the public surface serves NO CORS headers at all.
- **Do NOT add a wildcard ufw rule** for 9850.
- **Do NOT add a second uvicorn worker** — the passcode rate limit multiplies with it.

---

## 9. THE ARTIFACTS (shipped, never applied by the release lane)

| Artifact | Path | What it is |
|---|---|---|
| the unit | `scripts/systemd/ensemble-views.service` | the systemd unit (the contents are quoted in §2) |
| the exec wrapper | `scripts/systemd/ensemble-views` | builds the child env from an **explicit per-variable** allow-list (no glob, no LLM proxy key) |
| the role resolver | `daemon/services/standalone_mode.py` | the role resolution, the mint-base tripwire, the trusted-front anchor |
| the app factory | `daemon/standalone_public_app.py` | the slim app, its own middleware stack (NO CORS), the `PUBLIC_ALLOWLIST` |
| the role lifespan | `daemon/standalone_public_lifespan.py` | the role-scoped lifespan — a SEPARATE FILE from the main's |
| the refusal router | `daemon/routers/live_views_fenced.py` | the main-side fence (mounted FIRST, all methods) |

---

## 10. POINTERS

- `docs/guidelines/guideline-live-views-standalone.md` — the doctrine, the states, the rules that bite, the evidence discipline.
- `docs/runbooks/live-view-passcode-deployment.md` — the passcode lane's deployment states (**its one-line contract is STALE for the standalone state — a THIRD state now exists**).
- `docs/runbooks/live-views.md` — the live-views subsystem (**its §0 edge rule and §9.1 point at the single-port world — STALE for the standalone state**).
- `docs/guidelines/guideline-live-views-passcode.md` — the passcode lane's guideline (**its §2 "State A backend + timeout 5m" is STALE**).
- `.agents/shared/planning/live-views-standalone-public-surface/` — the plan set.
- `docs/deployment.md` — the deployment topology (the ufw posture for `9797/tcp`).
