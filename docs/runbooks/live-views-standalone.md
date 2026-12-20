# Live-Views Standalone Public Surface — Install / Enable / Flip / Disable / Rollback Runbook

**Commission:** ENSEMBLE-53 — *the public live-views surface moves off the main daemon's port into its own process*, so the main (`www.ensem.dev`) can become private-access only.
**Plan of record:** `.agents/shared/planning/live-views-standalone-public-surface/` — `plan.md` (the master), `phase-a-standalone-role.md` (the standalone process), `phase-b-main-fence.md` (the main-side fence), `proofs-and-release.md` (the D7 proof matrix + the release mechanics).
**Guideline of record:** `docs/guidelines/guideline-live-views-standalone.md` (the standing doctrine; this runbook is the procedure it points at).
**Executed-deployment record:** `docs/runbooks/ensemble-views-standalone.md` — where the two differ (the base URL is UNIT-OWNED via the unit drop-in; the main is untouched), the executed record governs.

**The one-line contract this runbook exists to protect:**

> The public namespace is **exactly `PathPrefix /views/public`** — nothing narrower and nothing wider. It is served by **its own process** (the same promoted artifact under a role marker, bound to `192.168.1.151:9850`), the gate stays **daemon-side**, and the main is meant to **refuse** the namespace (410 + a stable token) once the role is configured — **the refusal router ships in this release but its mount is phase B, so until phase B lands the main still serves the namespace**. **Absence resolves to NEUTRAL**: with no role marker, the main behaves exactly as today.

---

## 0. WHAT THIS RUNBOOK IS — AND WHAT IT IS NOT

**The release lane NEVER applies any of this.** The unit artifact, the exec wrapper, the edge route, the DNS record, the TLS act, the ufw rules and the base-URL flip are all **OPERATOR ACTS** performed at the ceremony. This runbook describes those acts; it does not perform them and it is not a script to paste blindly.

**Every command below is an operator act** and is marked as such. Commands marked *(artifact)* are the contents of files that ship with the release and that the operator installs — they are shown here so the operator can verify what was installed.

**The release ships:** `scripts/systemd/ensemble-views.service` (the unit artifact) and `scripts/systemd/ensemble-views` (the exec wrapper). **The release does not install them, does not enable them, and does not start them.**

**What the wrapper's perimeter is — and the bound is the REFUSAL, not the layout.** The wrapper builds the child's environment with `env -i` from an **explicit 18-name allow-list** (`ALLOWED_ENV_NAMES` in the wrapper: no glob, and the LLM proxy key is deliberately not among them — its name is not even spelled in the file). Two guards in the wrapper are fail-closed with **exit 78**: the **role guard** (the raw `ENSEMBLE_LIVE_VIEWS_STANDALONE_ROLE` must equal `public-surface` byte for byte — an absent or wrong role is NEUTRAL, and NEUTRAL would boot the FULL main app on the public port), and the **`.env`-beside-the-binary refusal** (the frozen entry re-reads a `.env` from the binary's own directory *after* exec and restores every key the allow-list dropped; `/proc/<pid>/environ` would not show it — so the wrapper refuses any layout in which that file exists).

---

## 1. PRECONDITIONS (all must hold before §2)

1. **The release that carries the standalone role has been promoted** (the standalone is the same promoted artifact — there is no second binary).
2. **The role is set in the ENVIRONMENT, never the shared yaml** (§3.4). The main-side fence mount is **phase B** and is NOT part of this release — the standalone half is complete without it.
3. **The edge route for the public surface is COMMITTED** — the route is applied in §4, BEFORE the flip, because minted links resolve only once the route exists.
4. **The fleet pool has headroom** for a second long-lived process, or the first boot is sequenced after the concurrent fan-out drains. A leg refused by the guard (`budget-reservation-saturated`) is a **fleet-budget fact, not a defect** — report it, do not weaken the leg.
5. **The operator has the five node IPs** (`192.168.1.101` … `192.168.1.105`) — the same five the main's `9797/tcp` rule already admits. Do not invent addresses.

---

## 2. INSTALL (operator act)

1. **Install the unit artifact and the exec wrapper into the install root** — the unit's `ExecStart` points at **`<INSTALL_DIR>/scripts/systemd/ensemble-views`**, NOT at the install root and NOT at `current/` (the release pointer moves on every promote and would orphan the wrapper). The wrapper's own directory is `scripts/systemd/`, so the unit ALSO states `Environment=ENSEMBLE_INSTALL_DIR=<INSTALL_DIR>`; without it the wrapper resolves its own directory as the install root, finds no `launcher.sh` beside it and refuses (exit 78) before anything else runs. The wrapper alone consumes `ENSEMBLE_INSTALL_DIR` — it is not in the wrapper's allow-list, so it never reaches the daemon.
2. **Verify the unit parses** *(offline, no daemon needed)*:
   ```bash
   systemd-analyze verify /path/to/ensemble-views.service
   ```
3. **Verify the wrapper's env allow-list** *(artifact)*: **18 names**, an explicit per-variable list — no glob, and **no LLM proxy key**. (`env -u POSTGRES_*` is a **silent no-op**: the shell does not glob env names, so a globbed scrub leaves the ambient value visible.) Check that no `.env` exists beside the resolved `ensemble-prod` — if one does, the wrapper refuses (exit 78); that refusal is what makes the allow-list a bound.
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
ExecStart=/home/nea/agents-ensemble/scripts/systemd/ensemble-views
Restart=on-failure
RestartSec=10
RestartPreventExitStatus=75 78       # 75 = the DB preflight's tempfail (the wrapper retries it in-process); 78 = a config refusal
SuccessExitStatus=143
KillMode=mixed
StandardOutput=journal
StandardError=journal
TimeoutStopSec=90

# NON-SECRET operational markers ONLY — never an EnvironmentFile= (D-Bus
# exposes every secret in it to any local uid).
Environment=MALLOC_ARENA_MAX=2
Environment=ENSEMBLE_LIVE_VIEWS_STANDALONE_ROLE=public-surface
Environment=ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_HOST=192.168.1.151
Environment=ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_PORT=9850
Environment=ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0   # PINNED EXPLICITLY — never `env -u` it
Environment=ENSEMBLE_RAM_GUARD=0                       # the guard's sweep is host-wide; run here it would stop the MAIN's live lanes
Environment=ENSEMBLE_INSTALL_DIR=/home/nea/agents-ensemble

# The sandbox — 18 hardening directives (plus the ReadWritePaths= ruling
# above). This unit is INTERNET-FACING and runs as the MAIN's uid (whose
# environment holds the LLM proxy key), so an RCE here would reach the
# MAIN's secrets laterally.
NoNewPrivileges=yes
ProtectSystem=full
ProtectHome=read-only
ReadWritePaths=/home/nea/agents-ensemble/data    # the ONE write the surface needs — see below
PrivateTmp=yes
PrivateDevices=yes
ProtectKernelTunables=yes
ProtectKernelModules=yes
ProtectKernelLogs=yes
ProtectControlGroups=yes
RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX
RestrictNamespaces=yes
RestrictRealtime=yes
RestrictSUIDSGID=yes
LockPersonality=yes
SystemCallArchitectures=native
CapabilityBoundingSet=
UMask=0077
MemorySwapMax=0

MemoryHigh=1G
MemoryMax=1600M                       # the cgroup cap IS the reservation
CPUQuota=200%
# NO WatchdogSec — sd_notify is not wired (the house precedent).

[Install]
WantedBy=ensemble-main.service
```

**Six things in that block that bite, and why:**

- **`ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0` is pinned EXPLICITLY** (the role dispatch also pins it in-process). `env -u` on it strips the ambient guard and the boot sweep then KILLS LIVE processes (the 2026-10-31 incident). Pin it; never un-set it.
- **`ENSEMBLE_RAM_GUARD=0` is stated WITH a value.** The RAM-guard boot sweep is host-wide and prefix-only; run in this unit it would stop the MAIN's live tool lanes. The name is also on the wrapper's allow-list, so the value reaches the daemon (belt-and-braces: a fall-through to the main's path would otherwise inherit the guard's default).
- **`ReadWritePaths=` is load-bearing, not decoration.** `ProtectSystem=full` + `ProtectHome=read-only` make the install hierarchy read-only and the install lives under `/home` — without the write path the daemon's own data dir (`ensemble.json`, `tmp_images/`, `logs/`) is unwritable and the tmp-images substrate cannot be created at boot. One read-write PARENT re-opens its whole subtree.
- **NO `EnvironmentFile=`.** D-Bus exposes every secret in it to any local uid. The secrets come from the wrapper's allow-list; the unit's `Environment=` lines carry only NON-SECRET operational markers.
- **NO `ENSEMBLE_LIVE_VIEWS_TRUSTED_FRONT` line.** The front is host-specific and must reach BOTH processes identically: the operator sets it in the shared `.env` (or a drop-in) and the wrapper's allow-list carries it. A disagreement between the main and the standalone would key the two processes' per-IP passcode buckets on DIFFERENT client IPs.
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
   journalctl -u ensemble-views.service -n 200 | grep -E 'STARTUP-MANIFEST|\[LiveViews\]|\[Standalone\]'
   ```
   Expected, exactly:
   - ONE `[Standalone] role=public-surface source=env serving the public live-views surface on 192.168.1.151:9850 (the main-only boot steps are skipped)` line;
   - ONE `[LiveViews] role=public-surface role_source=env external_base_url=… source=role-overlay bind=192.168.1.151:9850` line (`role_source` is the ROLE's provenance — `env` or `none`, NEVER `yaml`; `source=role-overlay` is the BASE URL's tier, a different key);
   - ONE `[LiveViews] standalone bind host=192.168.1.151 port=9850 (source=env)` line;
   - ONE `[STARTUP-MANIFEST] role=public-surface services=[…]` line (`services=[…]` sorted, naming ONLY the public allow-list).
   - **NO `[LiveViews] … live_views.standalone_bind_* … IGNORED` WARN** and **NO `[Standalone] … live_views.standalone_role … IGNORED` ERROR** — either means the shared `config.yaml` carries one of these keys (§3.4).

4. **The main-side role** (operator act — the fence arm). **The role is ENV-ONLY: a `live_views.standalone_role` in the shared yaml is IGNORED and does not arm anything.** The main's effective environment is emptied by a systemd drop-in, so the main's role must arrive through a **drop-in `Environment=` line** (or the wrapper/launcher path the main uses), never the yaml:
   ```bash
   # /etc/systemd/system/ensemble-main.service.d/20-standalone-role.conf
   [Service]
   Environment=ENSEMBLE_LIVE_VIEWS_STANDALONE_ROLE=main-fenced
   ```
   **And the honest state of the fence in THIS release: the refusal router SHIPS but is NOT MOUNTED yet** (`daemon/routers/live_views_fenced.py` documents that the `install_fence(app)` mount site in `daemon/api.py` is phase B, deferred behind the fix lane's merge). ⇒ with `main-fenced` set today the main boots normally and still serves `/views/public`; nothing is refused. Do not report the fence as armed until the phase-B mount lands. Because the role is env-only, the main's role marker cannot be set by the same `config.yaml` edit that would otherwise silence it — that is the point of the env-only rule.

---

## 4. FLIP (operator act — the ceremony)

**Order: the edge route FIRST, then the base URL, then the main restart.**

1. **Apply the edge route** (the data-center-scripts lane's artifact, applied by the operator). It must answer on the public name BEFORE the flip — the minted links resolve only once the route exists.
2. **Set the shared base URL** to the public origin: `live_views.external_base_url`. **Since the 2026-12-20 flip (ENSEMBLE-53 step 4) the SHIPPED `config.yaml` carries `external_base_url: https://view.ensem.dev`** — the public base the passcode-bearing Public URL is minted on. The direct behind-OAuth lane's Authenticated URL mints on the new optional `live_views.authenticated_base_url` (`https://www.ensem.dev` in the shipped config; falls back to the public base when unset/malformed). `https://www.ensem.dev` is the **named rollback** for the public base.
   - **The install `config.yaml` does NOT travel with releases** (a promote swaps only `launcher.sh` — `scripts/upgrade/lib.sh:5919` — and runs its key-shape compat check against the install config) ⇒ **the operator act at promote time is editing the INSTALL config**: set `external_base_url: https://view.ensem.dev`, and add `authenticated_base_url: https://www.ensem.dev` ONLY once the release carrying the key is staged/promoted — `LiveViewsConfig` is `extra=forbid`, so the OLD daemon refuses to boot on the restart if the key lands early. (Measured 2026-12-20: the install config still carries the pre-flip `https://www.ensem.dev` and no `authenticated_base_url`.)
   - This key is the **shared base**: on the MAIN, the house yaml-beats-env precedence holds (a **NON-NONE** yaml value beats the environment; an **ABSENT or None-valued** key does not — with the role gate off the main resolves from the yaml/init-kwarg tier). The STANDALONE's role-overlay tier resolves the base from its UNIT-OWNED env, and an ENV-vs-yaml DISAGREEMENT is WARNED with the ENV value winning (measured 2026-12-20 boot log: `external_base_url DISAGREEMENT: the ENV tier says https://view.ensem.dev … the install yaml says https://www.ensem.dev … ENV WINS`) ⇒ after the install edit both processes agree and the DISAGREEMENT line disappears. (The role and the bind are a different shape again: ENV-ONLY, yaml IGNORED loudly — §3.4 and §8.)
   - There is NO `live_views.standalone.public_base_url` (no standalone-scoped base key). The flip added exactly ONE base key — `live_views.authenticated_base_url` — and it is a LANE base (the direct behind-OAuth lane's mint), not a standalone knob.
3. **Restart the main daemon** (operator act). The flip takes effect ONLY after a restart — the resolver snapshots the config value at construction and the runtime fallback is populated once at the lifespan.
   ```bash
   sudo systemctl restart ensemble-main.service
   ```
4. **Read the flip's evidence**: the tripwire is **LOUD, NOT BLOCKING** and names the tier it observed. `LIVE_VIEWS_MINT_BASE_MISMATCH` means the running daemon still holds the old value (the restart has not happened or did not pick it up); `LIVE_VIEWS_MINT_BASE_UNSET` means the daemon is minting Host-derived or bind-evidence links (the key is unset in the running process).

**THE FLIP CHANGES WHAT THE DAEMON MINTS, NOT WHAT THE PAGE MAY FETCH.** The page is origin-agnostic by construction; no CSP change and no two-keys-must-agree coupling ride on this.

**MEASURED 2026-12-20 (HEAD-only curls — the flip's edge-state baseline; observation only, no edge change is prescribed or applied by this runbook):**

- **`view.ensem.dev` forwards ONLY `PathPrefix /views/public` → `ensemble-views:9850`.** The direct lane (`/views/<root>/<path>`), `/views/livez` and `/api/*` are **404** there — the direct lane has no route on the public name.
- **`www.ensem.dev` (the private main):** the direct lane is ALIVE — `/views/board/index.html` → **302 → `/api/auth/login?return_to=…`** (behind the daemon's own auth) — but `/views/public/qa-app/entry.js` is **404 `application/json`** on `www` while the same path is `200 application/javascript` on `view.ensem.dev` ⇒ the Angular SHELL Q&A views render ONLY on `view.ensem.dev`; template-rendered pages self-contain their assets and load on both hosts.
- **Repo-vs-live divergence (reported to the edge lane):** the repo manifest's `www` `PathPrefix /views/public` → 9850 rule (data-center-scripts `httproute.yaml:43-53`) is NOT what is live — `www` serves `/views/public` from the main (`9797`). This runbook records the observation; the edge is another lane's.
- **What the flip moves and what it does not.** After the install-config edit (§4 step 2) both processes agree on `https://view.ensem.dev` and the satellite boot's `external_base_url DISAGREEMENT` line disappears (measured 2026-12-20 20:23:05Z, while the install yaml still said `www`: `… the ENV tier says https://view.ensem.dev … the install yaml says https://www.ensem.dev … ENV WINS`). The OIDC callback does NOT move: the boot log's `redirect chain tier-1=set tier-2=set` pins it on tier-1. The auth one-shot copy (auth ON) feeds the CSRF audience + the public pages' CSP origins + the views origin gate — after the flip they anchor on `view.ensem.dev`, and `www` leaves the DECLARED anchor set (`auth.allowed_origins` is the operator's check).

---

## 5. VERIFY (operator act — the probes)

1. **The health probe — a DIRECT LAN probe** (the edge's `PathPrefix /views/public` never forwards `/views/livez`; it starts `/views/l`):
   ```bash
   curl -sS -i http://192.168.1.151:9850/views/livez
   ```
   Expected: `200` and a body carrying `"status":"ok"`, `"role":"public-surface"`, `"serving":true`, and **NO `roots` field**. Probe the LAN address, not `localhost`.
2. **The state table** (the body is the five base keys on EVERY state): `200` serving · `503` `disabled` · `503` `degraded` · `503` `stale-version` · `503` `db-unreachable` · `200` with `main_reachable:false` when the main is unreachable.
3. **The main's fence — NOT ARMED BY THIS RELEASE.** The refusal router ships (`daemon/routers/live_views_fenced.py`) with its refused-response contract: `410 GONE`, `no-store`, body `{"error":"live_views_public_surface_fenced","reason_token":"LIVE_VIEWS_PUBLIC_SURFACE_FENCED","serving":false}`, all methods. But the mount site (`install_fence(app)` in `daemon/api.py`) is **phase B and is not in this tree** ⇒ until phase B lands, the main serves `/views/public` even with `ENSEMBLE_LIVE_VIEWS_STANDALONE_ROLE=main-fenced`. Probe it honestly: expect the public handlers, not the 410. What IS live on the main's boot path: the role log, the loud ERROR for an unknown marker (which resolves NEUTRAL), and the dispatch's fail-closed refusal (exit 78) when the exact env test and the resolver DISAGREE — e.g. `ENSEMBLE_LIVE_VIEWS_STANDALONE_ROLE=" public-surface "` or `PUBLIC-SURFACE`.
4. **The startup manifest**: `journalctl -u ensemble-views.service | grep STARTUP-MANIFEST` ⇒ the started set equals the public allow-list. A service outside it is an ERROR line, not a detail.
5. **An unrun probe is an OPEN RISK, not a pass.**

---

## 6. DISABLE (operator act — stop the public process, keep the main serving)

1. **Stop the unit**:
   ```bash
   sudo systemctl stop ensemble-views.service
   ```
   The main is unaffected (no `Requires=`, no `BindsTo=`).
2. **Unset the role on the MAIN** (drop the drop-in line and `systemctl daemon-reload`). With no role marker the main is NEUTRAL and serves the public surface — **which, in this release, it was serving anyway**: the fence mounts in phase B. Removing the role is still the correct act, so the tree is neutral when phase B lands.
3. **Leave the ufw rules in place** unless the port is being closed for good — the rules are inert while nothing listens, and removing them is a separate act.

---

## 7. ROLLBACK (operator act — the full reversal)

1. **Stop the unit** (§6 step 1).
2. **Unset the role** on both processes (§6 step 2) ⇒ both are NEUTRAL. (The main is serving the public surface throughout in this release — the fence is phase B.)
3. **Restore the base URL** to `https://www.ensem.dev` **and drop the `authenticated_base_url` key** from the install config (or set it equal to `https://www.ensem.dev`), then **restart the main** — the flip, in either direction, takes effect only after a restart. (Dropping the key is the clean rollback shape: the pre-flip release does not know `authenticated_base_url` — `LiveViewsConfig` is `extra=forbid` — and would refuse to boot with a leftover key.)
4. **What survives:** everything. No migration delta, no schema change, no data loss — the minted passcode rows live in the DB and both processes read them. What is lost is only the second process's uptime.
5. **What must NOT be rolled back:** the promoted artifact itself. The standalone is the SAME binary; there is nothing to un-deploy.

---

## 8. HAZARDS — THE DO-NOT LIST

- **Do NOT hand-start the standalone from a shell** for a quick test: it inherits the main's cgroup and becomes reapable by the main's boot sweep. The unit is the only supported start path.
- **Do NOT `env -u ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES`** — that strips the ambient guard and the sweep kills LIVE processes.
- **Do NOT scrub the environment with a glob** (`env -u POSTGRES_*` is a silent no-op). Scrub per variable, or set it explicitly.
- **Do NOT set `DAEMON_PORT=9850`** in the unit — the install yaml's `daemon.port: 9797` silently shadows it. Use the dedicated `ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_*` keys.
- **Do NOT put `live_views.standalone_role` or `live_views.standalone_bind_*` in the shared install yaml.** Both are ENV-ONLY: the yaml value **does not take effect** and the boot reports it LOUDLY (an ERROR for the role, a WARN for each bind key). A yaml role would also be the exact class of accident this rule exists to prevent — the shared yaml is one file both processes read, and its `live_views` block is applied as pydantic INIT KWARGS, which BEAT the environment; one line could turn the MAIN into the slim public app and the operator's env var could not pull it back.
- **Do NOT expect the yaml's `trusted_front` to override the environment.** That anchor is shaped differently ON PURPOSE: the **environment wins**, the yaml serves only as the shared default when the env is silent, and a disagreement is WARNED naming BOTH values. And do not expect it to carry the front's address — the anchor is a BOOL; uvicorn's `FORWARDED_ALLOW_IPS` carries the addresses (see the wrapper's allow-list).
- **Do NOT put the role/bind in the `.env`** as if it could beat the unit: they are on the wrapper's **UNIT-OWNED** list, so the unit's `Environment=` value wins and a `.env` override is discarded.
- **Do NOT mount the app-wide `CORSMiddleware`** on the standalone: the public surface serves NO CORS headers at all.
- **Do NOT add a wildcard ufw rule** for 9850.
- **Do NOT add a second uvicorn worker** — the passcode rate limit multiplies with it.

---

## 9. THE ARTIFACTS (shipped, never applied by the release lane)

| Artifact | Path | What it is |
|---|---|---|
| the unit | `scripts/systemd/ensemble-views.service` | the systemd unit (the contents are quoted in §2) |
| the exec wrapper | `scripts/systemd/ensemble-views` | builds the child env with `env -i` from an **explicit 18-name** allow-list (no glob, no LLM proxy key), refuses a `.env` beside the binary (exit 78), and refuses a role that is not exactly `public-surface` (exit 78) |
| the role resolver | `daemon/services/standalone_mode.py` | the env-only role resolution + the dispatch (exact test, refusal on disagreement), the mint-base tripwire, the trusted-front anchor's proxy-header resolver |
| the app factory | `daemon/standalone_public_app.py` | the slim app, its own middleware stack (NO CORS), the `PUBLIC_ALLOWLIST`, the boot log |
| the role lifespan | `daemon/standalone_public_lifespan.py` | the role-scoped lifespan — a SEPARATE FILE from the main's |
| the refusal router | `daemon/routers/live_views_fenced.py` | the main-side fence — **SHIPS UNMOUNTED; phase B mounts it** |

---

## 10. POINTERS

- `docs/guidelines/guideline-live-views-standalone.md` — the doctrine, the states, the rules that bite, the evidence discipline.
- `docs/runbooks/live-view-passcode-deployment.md` — the passcode lane's deployment runbook; its header and §0 now carry the standalone placement alongside State A / State B.
- `docs/runbooks/ensemble-views-standalone.md` — the executed-deployment record for this surface (unit + drop-in + wrapper install + ufw + edge + probes); where it and this runbook differ (the base URL is UNIT-OWNED via the unit drop-in; the main is untouched), the executed record governs.
- `docs/runbooks/live-views.md` — the live-views subsystem; its §0 and §9.1 carry the standalone placement alongside the single-port default.
- `docs/guidelines/guideline-live-views-passcode.md` — the passcode lane's guideline (**§2 still names only State A / State B and the `ensemble-live:9797` backend — STALE for the standalone placement; not corrected by this pass**).
- `.agents/shared/planning/live-views-standalone-public-surface/` — the plan set.
- `docs/deployment.md` — the deployment topology (the ufw posture for `9797/tcp`).
