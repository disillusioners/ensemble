# guideline-live-views-standalone

**Status:** draft · **Feature:** the live-views public surface as a SEPARATE PROCESS (the standalone `public-surface` role): the same promoted artifact, started under a role marker, running a role-scoped lifespan, bound to `192.168.1.151:9850`, so the main daemon's port can become private-access only. **Audience:** operator / agent

## 1. Purpose & doctrine

The public live-views family (`/views/public/**`) leaves the main daemon's port and is served by its OWN process — the same promoted binary, started under a role marker (`ENSEMBLE_LIVE_VIEWS_STANDALONE_ROLE=public-surface`), running a role-scoped lifespan that starts ONLY the public allow-list, bound to `192.168.1.151:9850`. The main keeps its private views lane and its minting tools; once the role is configured on the main, the main REFUSES the public namespace (410 GONE + a stable token) and the standalone serves it.

**The three doctrines, and they are not negotiable:**

1. **ONE artifact, ONE version, ONE promote.** There is no new packaging and no second binary to release: the standalone is the same promoted `ensemble-prod` under a role marker. A promote moves both processes to the same version; a version skew between them is REFUSED AT THE REQUEST LEVEL (503 `stale-version`), never by exiting.
2. **THE PUBLIC SURFACE IS A SEPARATE PROCESS.** Not a route branch in the main: a different app factory, a different lifespan function (in a different FILE), a different cgroup, a different systemd unit. A service added to the main's lifespan tomorrow cannot leak into the public process.
3. **ABSENCE RESOLVES TO NEUTRAL.** With no role marker, the main behaves EXACTLY as it behaves today: no fence, no second process, no mount change, no route-order change. There is no public default and no "fail-closed" role — the absent key is a no-op, not a refusal.

Plan item: **ENSEMBLE-53**. The plan set lives in `.agents/shared/planning/live-views-standalone-public-surface/` (`phase-a-standalone-role.md` builds the standalone; `phase-b-main-fence.md` builds the main-side fence).

## 2. States

**The role (the per-process marker):**

| Role | What is true | What is INERT |
|---|---|---|
| **absent** (the default) | the main behaves exactly as today; nothing is mounted, refused, or changed | everything standalone: no fence, no unit, no second bind |
| **main-fenced** | the main REFUSES the whole `/views/public` namespace — bare path, trailing slash and subtree, for EVERY method — with `410 GONE`, `no-store`, and the body `{"error":"live_views_public_surface_fenced","reason_token":"LIVE_VIEWS_PUBLIC_SURFACE_FENCED","serving":false}`; the refusal is mounted FIRST, before the interactive include, before the live-views include, before the SPA catch-all | the private views lane, the minting tools, and the main's own health route stay alive |
| **public-surface** | the standalone serves the public half at the SAME `/views/public` prefix and NOTHING else; it serves its own `/views/livez` at the MAIN'S path with the `roots` field DROPPED | the claim surface (no worker pool, no job claimer, no instance manager, no metrics listener, no upgrade sweep, no LLM client) — the started set EQUALS the public allow-list |

**The subsystem (independent of the role):** `live_views.enabled=false` ⇒ NOTHING of the `/views` family is mounted in EITHER process and the health route answers `503 disabled` — not 404 (a 404 is ambiguous for a probe; the uniform-404 lie belongs to the public lane, not to the health surface).

**The version (independent of the role):** `fresh` ⇒ the standalone's `__version__` equals the main's; `stale-version` ⇒ it does not ⇒ the standalone answers `503 stale-version` AT THE REQUEST LEVEL, STAYS ALIVE, and logs loud. It NEVER exits on a skew, and it never exits when the main is unreachable (it holds its own DB handle and keeps serving; the health body says `main_reachable:false`).

**The health body is ONE set, key for key, in BOTH processes:** `{status, role, enabled, stale, serving}` — `stale` on EVERY state — plus EXACTLY two per-state extras (`reason` on the disabled state, `main_reachable` on the main-unreachable state) and NOTHING else. The fence token `LIVE_VIEWS_PUBLIC_SURFACE_FENCED` is NOT a body key: it rides the WARN log line and the refusal envelope's `reason_token`.

## 3. EXACT enablement steps

Ordered. The steps marked **OPERATOR ACT** are performed by the operator at the ceremony — this guideline and its lane never apply them, and no release lane applies them either.

1. **Install the unit artifacts** (**OPERATOR ACT**). `scripts/systemd/ensemble-views.service` and its exec wrapper `scripts/systemd/ensemble-views` are ARTIFACTS: the release ships them, the operator installs them into the install root. The unit is `PartOf=ensemble-main.service` and `WantedBy=ensemble-main.service` — NO `Requires=`, NO `BindsTo=` (those would kill the public surface with the main).
2. **The role env** (**in the unit artifact, no separate act**). `Environment=ENSEMBLE_LIVE_VIEWS_STANDALONE_ROLE=public-surface`. The role MUST be per-process: the install `config.yaml` is shared by the main and the standalone, so a yaml-only role could never tell them apart.
3. **The bind** (**in the unit artifact**). `Environment=ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_HOST=192.168.1.151` and `Environment=ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_PORT=9850` — the dedicated `live_views.standalone_bind_*` keys, NEVER `DAEMON_PORT`. A `127.0.0.1` bind is unreachable by the edge (the edge reaches this host as a LAN peer). The fallback for an absent bind is the main's host/port, and two processes cannot share a port.
4. **The fleet reservation** (**in the unit artifact**). The containment is the unit's OWN kernel cgroup: `MemoryHigh=1G` / `MemoryMax=1600M`. There is NO cross-process pre-registration API, so the cgroup cap IS the reservation. The unit's FIRST BOOT must be sequenced after the concurrent fleet fan-out drains the shared pool. **A leg refused by the guard (`budget-reservation-saturated`) is a FLEET-BUDGET FACT, not a defect in the work** — report it; never weaken the leg to "fix" it.
5. **The ufw allow rules** (**OPERATOR ACT** — FIVE PER-NODE ALLOW RULES). `ufw` is ACTIVE with `Default: deny (incoming)`; `9797/tcp` is allowed ONLY from the five node IPs `192.168.1.101-105` (plus `22/tcp`). There is NO wildcard-port rule ⇒ **9850 needs one allow rule per node IP** (five rules), each from a node IP to `192.168.1.151` on `9850/tcp`. The port's protection is the edge vhost + the passcode gate + the per-view write token — NOT loopback.
6. **The flip + the main restart** (**CEREMONY ACT**). Set the shared `live_views.external_base_url` to the public origin (today's value `https://www.ensem.dev` is the named ROLLBACK) and RESTART the main daemon. The flip takes effect ONLY after a restart (the resolver snapshots the config value at construction; the runtime fallback is populated once at the lifespan). **The edge route must be APPLIED BEFORE the flip** — the minted links resolve only once the route exists. The restart is a production act, not a lane's.

**What NOT to do:** do not hand-add a `standalone:` block to the install `config.yaml` (there is no `env_nested_delimiter` in this config — a nested sub-model reads NO env var); do not set `DAEMON_PORT=9850` in the unit (the install yaml's `daemon.port: 9797` silently shadows it); do not `env -u` `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES` (that strips the ambient guard and the boot sweep then kills LIVE processes — the unit pins `=0` EXPLICITLY).

## 4. The rules that bite

Each entry: the wrong move, the silent consequence, the signal.

- **The yaml-beats-env precedence is NOT "any yaml value beats env".** A **NON-NONE** yaml value beats the environment; an **ABSENT or None-valued** yaml key does NOT (the config loader strips the None-valued keys of the `live_views` block before applying it, so the env tier — else the default — fills it). *Wrong move:* put the role in the shared install yaml. *Consequence:* both processes read the same role; the standalone cannot be distinguished from the main. *Signal:* the boot log's `role=` field on BOTH processes.
- **The role and the bind live in a documented POST-MERGE tier.** They are per-process and read AFTER the yaml merge. *Wrong move:* assume an env var can beat a yaml literal. *Consequence:* the bind silently lands on the main's 9797, and the second process either fails to bind or fights the main for the port. *Signal:* the boot log's `bind=` field.
- **The tripwire reads the RUNTIME value, NEVER the file.** A tripwire that reads `config.yaml` would read the NEW value and call the flip applied while the running daemon still holds the OLD one. *Wrong move:* diagnose the flip from the file. *Consequence:* a false "flip is live" reading. *Signal:* the tripwire WARN tokens `LIVE_VIEWS_MINT_BASE_MISMATCH` / `LIVE_VIEWS_MINT_BASE_UNSET`, each naming the tier it observed.
- **The boot log is the evidence, never the file.** One line per process, in the existing source-tier shape: `[LiveViews] role=public-surface external_base_url=https://view.ensem.dev source=role-overlay bind=192.168.1.151:9850`. *Wrong move:* treat the install file as the running configuration. *Consequence:* the operator debugs a value the process never held. *Signal:* the boot line itself.
- **The guard tables must carry the new unit name and the new port.** `ensemble-views` and `9850` belong in the guard's name/port/token tables. *Wrong move:* leave the public surface out of them. *Consequence:* the public surface becomes the least-protected live unit in the estate — an agent can stop it or kill on its port. *Signal:* the guard refuses `systemctl stop ensemble-views.service` and a kill on 9850.
- **ONE uvicorn worker.** N workers multiply the passcode rate-limit capacity (5 burst / 5 per minute per IP by default) by N. *Wrong move:* "scale" the standalone with workers. *Consequence:* the per-IP rate limit is multiplied, silently. *Signal:* the unit's `ExecStart` (no `--workers`); the process count.
- **The env allow-list is PER-VARIABLE, never a glob.** The exec wrapper builds the child environment from an explicit list; `env -u POSTGRES_*` is a SILENT NO-OP (the shell does not glob env names), so a globbed scrub leaves the ambient value visible. The LLM proxy key is kept OUT of the public process — it is not needed at boot. *Wrong move:* scrub with a glob, or ship the proxy key in the unit. *Consequence:* a secret reaches the public process, or a "scrubbed" run is not scrubbed. *Signal:* the wrapper's allow-list (no glob, no proxy key) — there is no runtime signal for a bad scrub, so the mitigation is prevention discipline.
- **The public surface serves NO CORS headers at all.** The standalone mounts NO `CORSMiddleware` ⇒ the foreign-origin deny posture is STRUCTURAL (there is nothing to grant) rather than incidental. *Wrong move:* add the app-wide CORS stack to the standalone for "compatibility". *Consequence:* the CWE-942 pairing (`allow_origins=["*"]` with credentials) is recreated on the public listener. *Signal:* the absence of any `access-control-*` header on a public response.
- **The unit is the only supported start path.** A hand-started standalone from a daemon-child shell inherits the main's cgroup and becomes reapable by the main's boot sweep. *Wrong move:* start it by hand for a quick test. *Consequence:* the main's sweep can kill it. *Signal:* none at start time — the mitigation is prevention discipline (use the unit).

## 5. Verification & probe

- **The health probe is a DIRECT LAN probe** (the edge's `PathPrefix /views/public` never forwards `/views/livez` — it starts `/views/l`):
  ```bash
  curl -sS -i http://192.168.1.151:9850/views/livez
  ```
  Expected: `HTTP/1.1 200` and a body carrying `"status":"ok"` and `"serving":true`, with `role":"public-surface"` and NO `roots` field. Probe the LAN address, not `localhost`.
- **The health states** (the body is the five base keys on EVERY state): `200` serving · `503` `disabled` · `503` `degraded` (cipher or DB absent) · `503` `stale-version` · `503` `db-unreachable` · `200` with `main_reachable:false` when the main is unreachable.
- **The startup manifest** (the observable half of the "starts nothing else" proof):
  ```bash
  journalctl -u ensemble-views.service | grep 'STARTUP-MANIFEST'
  ```
  Expected: one line `[STARTUP-MANIFEST] role=public-surface services=[board_service,host_recorder,job_queue_service,live_view_interactive_service,live_views_service,tmp_image_store,verify_rate_limiter,view_passcode_cipher,view_passcode_service] version=<runtime:__version__>`. The `services=[…]` list is SORTED and names every service the role started. A service in that list that is NOT in the public allow-list is a defect.
- **The tripwire tokens**: `LIVE_VIEWS_MINT_BASE_MISMATCH` and `LIVE_VIEWS_MINT_BASE_UNSET` — LOUD, NOT BLOCKING, and NEVER raising (the main's minting is legitimate work during the transition).
- **The boot line**: `[LiveViews] role=public-surface external_base_url=… source=… bind=192.168.1.151:9850`.
- **An unrun probe is an OPEN RISK, not a pass.** If the health probe was not run against the LAN address, the surface is UNPROVEN.

## 6. Evidence discipline

**The boot log is the evidence of record — never the file.** What the operation leaves behind, and where:

| Evidence | Where | What it proves |
|---|---|---|
| the `[LiveViews] role=… external_base_url=… source=… bind=…` line | the process's boot log (one line per process) | the role, the effective base and its SOURCE TIER, and the effective bind |
| the `[STARTUP-MANIFEST] role=… services=[…]` line | the public process's journal | the started set == the public allow-list |
| the tripwire WARN lines | the process's log | the mint base's observed tier and the flip's state |
| the health body | the LAN probe | the surface's own state (five keys, no disclosure beyond them) |
| the fence WARN line + the 410 refusal envelope | the main's log / the refused response | that the main refused the namespace and why |

**What is deliberately NOT recorded:** no key material, no credential, no DSN, no root names. The `roots` field is DROPPED from the public health body (the enumeration oracle is the FIELD, not the route), and no public response carries a `Set-Cookie` the page's script can reach — the only cookie is the path-scoped `view_grant`, and the only credential a write carries is the per-view bearer token (in the `X-View-Write-Token` header — never in a URL).

**Troubleshooting "nothing happened":** the public surface answers a uniform 404 for a path outside its allow-list (the bare `/views/public` and `/views/public/` are inside the forwarded prefix and are answered with that uniform 404) — the health route is at `/views/livez`, outside the prefix, and is the operator's probe.

## 7. Rollback

- **Stop the unit** (**OPERATOR ACT**): `systemctl stop ensemble-views.service`. The main is unaffected by the stop (no `Requires=`, no `BindsTo=`).
- **Unset the role** (**OPERATOR ACT**): with no role marker the main returns to the NEUTRAL behaviour — it serves the public surface again and the fence is lifted. (The fence lives on the main side; the standalone's absence alone does not restore the main's public lane if the main is still fenced.)
- **The base-URL rollback**: restore `live_views.external_base_url` to `https://www.ensem.dev` and RESTART the main — the flip, in either direction, takes effect only after a restart.
- **The cost:** no migration delta (the passcode tables are the existing ones and are shared by both processes); no data loss — the minted passcode rows live in the DB, not in the process; the lost thing is only the second process's uptime. The old binary coexists with the schema (nothing schema-side changed).

## 8. First real use

**Has not happened yet.** The feature is a plan + artifacts: the unit is never applied by the release lane, the flip and the main restart are the operator's ceremony acts, and the edge route is another lane's artifact. **This guideline must not be relied upon until the standalone has actually answered a LAN health probe in a real deployment.** The plan set was approved (approver iteration 002) but nothing is promoted.

## 9. Status

**draft** · 2026-12-12 · the plan set (`phase-a-standalone-role.md`, `phase-b-main-fence.md`, `plan.md`) approved at `df76754df`; the code half is in flight on the feature branch.

**The honest gap line:**
- **UNVERIFIED — the standalone's RSS under the trimmed lifespan.** The `MemoryMax=1600M` is sized from an ESTIMATE; measure `MemoryCurrent` at the first boot and tighten.
- **UNVERIFIED — the fleet reservation headroom.** The reservation pool leaks (reservations for units whose cgroup vanished are never released), so the budget tightens monotonically while the memory frees up.
- **UNVERIFIED — the edge artifacts** (the server block / ingress stanza, the DNS record, the TLS act) belong to the data-center-scripts lane and the operator; this guideline states the REQUIREMENTS they must satisfy.
- **UNVERIFIED — the operator wiring for the main-side fence arm** (the main's effective env list is emptied by a systemd drop-in, so the main's role must come from the shared yaml).

## 10. Source-of-truth pointers

- **Runbook:** `docs/runbooks/live-views-standalone.md` — install / enable / flip / disable / rollback; the operator acts.
- **Passcode deployment runbook:** `docs/runbooks/live-view-passcode-deployment.md` — the passcode lane's deployment states. **STALE for the standalone state**: its one-line contract says the namespace is exactly `PathPrefix /views/public` "in BOTH deployment states"; there is now a THIRD state (the standalone's own port). Reported, not edited, by this lane.
- **Live-views runbook:** `docs/runbooks/live-views.md` — the live-views subsystem. **STALE for the standalone state**: its §0 "the single edge rule" and its nginx block point at `127.0.0.1:9797`, and its §9.1 names the existing `ensemble-live:9797` Service; both describe a single-port world. Reported, not edited, by this lane.
- **Passcode guideline:** `docs/guidelines/guideline-live-views-passcode.md` — **STALE**: its §2 describes "State A backend + timeout 5m". Reported, not edited, by this lane.
- **Absent-config ledger:** `docs/guidelines/guideline-absent-config-neutral.md` — rows 12-15 carry the four new knobs (each absent ⇒ NEUTRAL) and their TOKEN pins.
- **Planning dir:** `.agents/shared/planning/live-views-standalone-public-surface/` — `plan.md` (the master), `phase-a-standalone-role.md` (the standalone), `phase-b-main-fence.md` (the main-side fence), `proofs-and-release.md` (the D7 matrix and the release mechanics), `architecture-recommendation.md` (the architecture record; `plan.md` governs where the two differ).
- **Primary source files:** `daemon/services/standalone_mode.py` (the resolver, the tripwire, the trusted-front anchor) · `daemon/standalone_public_app.py` (the slim app factory, the `PUBLIC_ALLOWLIST`) · `daemon/standalone_public_lifespan.py` (the role-scoped lifespan) · `daemon/routers/live_views_fenced.py` (the refusal router) · `daemon/config.py` (the four `live_views` knobs) · `scripts/systemd/ensemble-views.service` + `scripts/systemd/ensemble-views` (the unit artifact + the exec wrapper).
- **Board item:** ENSEMBLE-53 (the plan's ledger item; the board links here, this file never duplicates board content).
