# Decisions: SATELLITES — narrowed to the Emperor's 2026-12-19 scope ruling

**Commission:** SATELLITES — narrowed scope. DESIGN-ONLY: no code, no unit/systemd changes, nothing live.
**Date:** 2026-12-19 · **Base:** `f77f3bec8` (= `origin/latest`) · **Branch / Worktree:** `feature/satellites-design` @ `/home/nea/ensemble-src-wt-satellites-design`
**Author:** planning worker (decisions.md); sibling owns `plan.md` (same brief + ID scheme).
**Companion:** `plan.md` (cites D-IDs) · **Deferred:** `deferred-design.md` · **Architect review:** `architecture-recommendation.md` (§2 depth, §6 NC1–NC14, §7 pending).
**Status:** DESIGN-FOR-APPROVAL — the Emperor approves before any build lane starts.

---

## §0 THE EMPEROR'S DECISIONS (binding) — E1–E13

Verbatim scope ruling (Emperor, 2026-12-19): *"The duty of kingdom-node in this change only: when it start, check satellite (the view process) running or not (liveness check via http), if view process isn't living, terminate by port and start a new one."*

| ID | Ruling | Note |
|---|---|---|
| **E1** | ONE DEPLOYMENT UNIT — operator installs/starts the ensemble main only; the main starts+manages satellites at its own start. | standing |
| **E2** | A SATELLITE IS AN INDEPENDENT PROCESS, NOT A SUBPROCESS — survives main stop/restart; not in the main's session/process group; no main signals. | standing |
| **E3** | AMENDED — duty is EXACTLY ONE PATH: on kingdom-node start → HTTP liveness check → if not living: terminate the port occupant (by port), start a new satellite. | supersedes the earlier "adopt-or-start + monitor + roll" duty |
| **E4** | Vocabulary: satellite = **satellite-node**, main = **kingdom-node**. | standing |
| **E5** | TRADE-OFF ACCEPTED — "supervision only while the kingdom-node is up" is covered by the LATER Empyrea-level outer supervisor. NO local workaround: no extra watchdog, no second supervisor. | standing |
| **E6** | NARROWED — the Empyrea seam is ONLY what the health response already exposes for free (status/role/enabled/stale/serving). Node id, descriptor file, control verbs join the DEFERRED list. | supersedes the earlier E6 seam |
| **E7** | The check is HTTP, NOT a pidfile. "Living" = a good HTTP response from the declared bind, not a pid match. | scope ruling |
| **E8** | Kill-by-port: (a) only that declared port's listener is ever touched; (b) nothing listens ⇒ skip kill, just start; (c) audit row names occupant (pid/cmdline) + liveness-failure reason BEFORE the kill; (d) a listener NOT our satellite is still terminated. **AMENDED by E12:** a listener proven to belong to ANOTHER deployment is refused-and-reported, not killed. | scope ruling |
| **E9** | Everything else DEFERRED: monitoring loop, crash-restart while running, version roll/drain, adoption identity beyond the liveness check, descriptors/control verbs, RAM-guard accounting, retention hold-file. | scope ruling |
| **E10** | Consequence accepted: a promote leaves a surviving old-release satellite alive (it answers → left alone). Version roll deferred. **SUPERSEDED by E13 (2026-12-19)** — the roll now happens at the next kingdom-node start. | scope ruling |
| **E11** | PER-ENVIRONMENT SATELLITE PORT — his words: "dev should use another port". LIVE keeps 9850; every non-live deployment on a shared host uses a DIFFERENT port, carried per-deployment in the manifest + deployment docs. | ruling on hazard (a) |
| **E12** | KILL-BY-PORT SAFE BY CONSTRUCTION — the only port the manager may terminate is the port in ITS OWN deployment's manifest (never a default, never discovered). REFUSE (and report) before any kill when: (i) the declared port is unset; (ii) it equals the kingdom-node's own listener port(s); (iii) it equals a port another deployment on this host is known to use (listener's install root ⇒ different ⇒ refuse-and-report). Audit records declared port + deployment identity next to what was terminated. **The stricter reading (any foreign root ⇒ refuse; E8(d) only for the unattributable) = recommended default, PENDING (Emperor).** | ruling on hazard (a) |
| **E13** | **VERSIONING (Emperor, 2026-12-19)** — at kingdom-node START, TWO triggers in this order: **(1) NOT living** (the approved path) → refusal predicates → audit → terminate the port occupant → start. **(2) LIVING BUT NOT on the kingdom-node's release** → graceful shutdown of the old satellite → start the new one → bounded health wait → verify the NEW release answers. **(3) Living and on the SAME release** → leave alone (same pid). **"Version" is learned LOCALLY, never over HTTP:** §15a (Emperor ruling) keeps the health response minimal — NO version in `/views/livez`. Primary leg: the listener pid's REAL executable — `readlink /proc/<pid>/exe` → `releases/<ver>/...` (resolve the real exe; finding 1d0ab4b6: do NOT repeat the argv/cwd weakness). Corroborating leg: process start time vs the current release's install/promote time (a process older than the release it claims cannot be running it). Version unestablishable (unreadable `/proc`, non-standard exe path) → **REFUSE + report, kill nothing — fail safe**; the audit row says so. **Mismatch policy (front-door default; the Emperor may overrule):** replace on ANY mismatch — satellite release ≠ kingdom-node release — INCLUDING the rollback shape (main rolled back, satellite newer); both processes always run ONE release, as `PartOf=` guaranteed until now. **Graceful shutdown:** SIGTERM → bounded drain (bound informed by the Phase-0 measured teardown duration) → SIGKILL only after the bound; in-flight requests must complete; audit before and after; the kingdom-node's start must not block unboundedly (bounded waits; a failed start raises an alarm, outcome recorded). **Supersedes E10** — the promote's own restart of the main triggers the roll at the NEW main's start (the old satellite serves during the main's downtime, then is replaced in seconds). | ruling (Emperor, 2026-12-19) — supersedes E10; proof gate adds V1–V5 (architecture §6) |

**Hard limits:** no second supervisor ⇒ NO `Restart=` on the transient unit; no `systemctl` as the supported control surface (E3); no local workaround for the main-down gap (E5); the seam is only what the health response exposes for free (E6).
**Evidence convention:** every claim cites `file:line` (index §5); UNKNOWNs are listed, not guessed.

---

## §1 Lane decisions D1–D12

Each block: **Q**uestion · **Options** · **Pick** · footer (Reversibility · default-if-silent · owner).

### D1 — Detach mechanism / transient-unit shape per OS
**⚠ PIVOT 2026-12-19 — USER BUS** (devops alignment report 2026-12-19; mechanical; full text plan §15b): Linux = `systemd-run --user --unit=ensemble-satellite-views@<self-env>.service --collect --property=Restart=no … -- <ExecStart>` with **NO `User=` / `--uid` / `--gid`** (they return 216/GROUP on the user bus); the daemon env lacks `XDG_RUNTIME_DIR` / `DBUS_SESSION_BUS_ADDRESS` → set `XDG_RUNTIME_DIR=/run/user/1000` + `DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus` explicitly for the call; system-bus grant being revoked ⇒ no system-bus dependence; cgroup leaf = `user.slice/user-1000.slice/user@1000.service/app.slice/<unit>.service` (sibling lane adapts the promote carve-out to the same leaf — dependency); user transient units skip the mount-ns sandbox (A2 table: ENFORCED vs ACCEPTED-NOT-ENFORCED vs EXEC-REFUSED 218/CAPABILITIES; keep the designed directive list, disclose the gap). Pre-pivot text below is the historical record; the `User=` bullet is superseded.
**Q:** How does the satellite survive the kingdom-node's stop? **Options:** (a) transient systemd service via `systemd-run`; (b) `setsid`-only; (c) `KillMode=process`.
**Pick:** Linux = `systemd-run --unit=ensemble-satellite-<name>@<self-env>.service --collect -p Restart=no -p User=<install user> -p <sandbox…> -p WorkingDirectory=<install> -- <command>` (no `--wait`). **[SUPERSEDED 2026-12-19 by the USER-BUS pivot above: `--user` on the user bus, no `User=`/`--uid`/`--gid`]**
- **`@<self-env>` MANDATORY:** post-v1 collision guard (live and demo are co-hosted; under C3 only live arms in v1) — kept now so the name never changes; a bare name would collide (`AlreadyExists`, EXTERNAL); `@` is legal in the house polkit family regex (`docs/runbooks/systemd-adoption.md:429-431`).
- **`User=<install user>` MANDATORY (C2) — [SUPERSEDED 2026-12-19, USER-BUS pivot: no `User=`/`--uid`/`--gid`; the user bus runs the unit as the caller (uid 1000), C2 by construction]:** a SYSTEM-bus transient service defaults to ROOT (`upgrade_journal.py:6920-6922`); `--uid/--gid` are pinned only under `_layer1_service_shape()` (`:6930-6932`) and the live daemon is pre-Layer-1 (`ensemble-views.service:18` `User=nea`). Without it the first start hides the defect and the first kill dies: EPERM signalling root + EACCES on `/proc/<pid>/fd` ⇒ holders `[]` with inodes non-empty ⇒ the discriminator refuses EVERY kill. Phase-0 proof that a non-root caller may set `User=` to itself via `StartTransientUnit` on systemd 255; NC: satellite uid == kingdom-node uid.
- No `PartOf=`/`BindsTo=`/`Requires=`/`Wants=` toward the main; never enabled at boot; `--collect`; `Restart=no`.
- Sandbox/limits verbatim via `-p` (NoNewPrivileges, ProtectSystem=full, ProtectHome=read-only, ReadWritePaths=<install>/data, PrivateTmp, PrivateDevices, ProtectKernel{Tunables,Modules,Logs}, ProtectControlGroups, RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX, RestrictNamespaces, RestrictRealtime, RestrictSUIDSGID, LockPersonality, SystemCallArchitectures=native, CapabilityBoundingSet=, UMask=0077, MemorySwapMax=0, MemoryHigh=1G, MemoryMax=1600M, CPUQuota=200%, TimeoutStopSec=90, StandardOutput=journal). The deliberately-absent trio stays absent (`ensemble-views.service:72-77`); per-directive acceptance EXTERNAL — log refusals honestly.
- Precedent (transient SERVICE): `upgrade_journal.py:64-75` (live-proven `:6594-6613`; `--scope` rejected `:6583-6592`; operative spawn/acceptance `:6638-6651`, R1–R6 `:6615-6665`).
- macOS = detached double-fork + `os.setsid` (D9); Windows unsupported.
**Footer:** Reversibility medium (behind platform seam) · default-if-silent: transient unit on Linux · owner: lane (Emperor ratifies any polkit rule).

### D2 — Deployment scoping gate (fail-closed) + physical identity
**Q:** Which deployments arm the ensure path; which port may the manager touch? **Options:** (a) all, shared default; (b) fail-closed gate + OWN manifest row; (c) opt-in flag.
**Pick:** Gate legs (any failure ⇒ ensure DISABLED + WARN + audit `skipped-gate`):
1. role = full main, env-only channel (`daemon/config.py:6589-6599`; `standalone_mode.py:58-77`);
2. identity = `_self_env_marker()` (`upgrade_tools.py:567-609`: explicit > false opt-out > auto-derive). Auto-derived `live` is ACCEPTED: the live boot carries no explicit marker (`upgrade_tools.py:573-575`) and refuse-on-None would convert a derive-regression into a live-down at promote (ratified 2026-11-14, `ensemble_config.py:676-680`); record explicit/derived in the audit. NOTE: `stage.sh:1542-1609` stages `ENSEMBLE_SELF_ENV`, so post-staging installs likely DO carry the marker (UNVERIFIED);
3. **PHYSICAL-IDENTITY LEG (C1):** `sys.frozen` AND `Path(sys.executable).resolve()` under `<self_root>/releases/<ver>/ensemble-prod` (both sides `.resolve()`d; the shape `_auto_derive_env` already uses, `upgrade_tools.py:501-513`). Non-frozen / pytest / source-mode ⇒ `skipped-gate`: no probe, no signal, no unit. **Explicit default-off under pytest.** Why: `resolve_self_install_dir()` resolves the root BY ENV NAME (`live` → `~/agents-ensemble`, `port_ownership.py:217-246`) and `ensemble_config.py:694-699` auto-derives `live` for ANY daemon whose ambient `.env` carries `POSTGRES_DB=ensemble_prod`; `dev.sh:79-117` fences LINKED WORKTREES only. Without this leg a main checkout / `uv run python -m daemon.main` / in-process pytest under HOME=/home/nea passes all four legs and can kill 9850's occupant when the live satellite is slow (>~6 s) or hung. NC reference: NC10 (pytest/source-mode ⇒ no probe, no signal, no unit);
4. `resolve_self_install_dir()` (`port_ownership.py:217-253`) has `current/` + `releases/` (a source-tree/dev root resolves a worktree root ⇒ disabled);
5. manifest row present for the identity AND it is the armed row (D3/C3) → E12 asserts.
Memoise identity ONCE at lifespan start (precedent `plane_workspace.py:547`; already consumed in-lifespan `api.py:4095-4098`). Install topology = `upgrade_tools.py:399-495` (`_install_root_candidates` `:399-424`). REFUSE before probing: (i) port unset/non-int/outside 1..65535; (ii) port ∈ own listeners (`config.daemon.port` `__main__.py:1300-1303` + the RESOLVED metrics port, W1d); (iii) port ∈ any OTHER deployment row of the `deployments:` map ⇒ audit `refused-predicate:*`; no probe, no kill, no start. Boot-smoke hardening: refuse an ephemeral main port (port 0) and require the running exe to be the CURRENT release — `<install_root>/current` (resolved) MUST equal the release dir of `sys.executable` (resolved); a staged, not-yet-promoted release booted from `releases/<candidate>/` is REFUSED (`exe-not-current-release`). **DATED CORRECTION 2026-12-19 (fix round, reviewer-confirmed):** the earlier wording "assert `current` ≠ the release dir of `sys.executable`" was inverted (a legitimately promoted install has `current` == the exe release dir). Non-armed kings have no satellite to manage (no demo views unit exists on this host).
**Footer:** Reversibility low · default-if-silent: disabled (fail-closed) · owner: lane.

### D3 — Satellite manifest (per-deployment map)
**Q:** Manifest schema + location. **Options:** (a) release-versioned YAML read from `current/`; (b) DB-stored; (c) wrapper env lines.
**Pick:** Required keys: `name`, `kind: satellite-node`, `command` (release-relative), `role`, `armed_deployments` (which rows the king arms in v1 — LIVE only; see below), **`deployments: {<env>: {bind_host, bind_port}}`** (one release ships live AND demo ⇒ the map replaces a scalar bind; **NO default port**), `health: {path: /views/livez, timeout_s: 2, attempts: 3, gap_s: 1, poll_interval_s: 1, post_start_wait_s: 60}`, `env_allow` (NAMES only = the wrapper's **19**, `ensemble-views:137-157`, incl. `ENSEMBLE_LIVE_VIEWS_TRUSTED_FRONT` `:153`), `env_unit_owned` (map = the wrapper's **6** `:178-185` + `MALLOC_ARENA_MAX=2` from the views unit env `ensemble-views.service:46` — it is NOT in the wrapper's `UNIT_OWNED_ENV_NAMES` — + the unit pins `ensemble-views.service:50-60`), `resources`. Optional `port_policy`.
- **v1 ARMS LIVE ONLY (C3, leader decision; recommended default pending the Emperor):** demo/dev rows stay in `deployments:` purely as REFUSAL-TABLE data (known ports of other deployments); per-environment port ENFORCEMENT is live in v1, per-environment ARMING is deferred. `env_unit_owned` values are explicitly the LIVE row's; a strict-parse refusal fires if the selected row is not the armed one. The per-deployment env nesting and the per-row edge/ufw/Envoy footprint are a named DEFERRED follow-up.
- `EXTERNAL_BASE_URL` and `FORWARDED_ALLOW_IPS` are **unit-owned with VALUES in the manifest row** (names-only `.env` allow-listing loses the proxy IPs ⇒ per-IP passcode buckets collapse; drop-in `docs/runbooks/ensemble-views-standalone.md:121-172`). NOTE: `docs/guidelines/guideline-live-views-standalone.md:62` says 18 names — the wrapper has 19 (guideline not edited here).
- Order: unit-owned > `.env` (allow-listed) > absent (wrapper `:271-272`, `:295-309`). Strict parse: unknown/missing key or non-int port ⇒ refuse ensure (manifest and code ship in one release ⇒ no skew). Unknown self-env ⇒ refuse + report, never a fallback. Manifest is the only env source; main env never gains surface markers. Secret surface unchanged in v1 (`SYSTEM_ENCRYPTION_KEY` + `POSTGRES_*` flagged, not widened).
**Footer:** Reversibility medium (data) · default-if-silent: as recommended · owner: lane.

### D4 — Liveness check
**Q:** Probe URL, timeout, retries, exact "living" predicate (E7). **Options:** (a) HTTP GET with short timeout; (b) pidfile; (c) TCP connect only.
**Pick:** HTTP GET `http://<bind>/views/livez` (`HEALTH_PATH`, `standalone_public_app.py:147`), **3 attempts × 2 s timeout, ~1 s gap**, at start (no loop). "Living" = a good HTTP response carrying our base keys (status, role, enabled, stale, serving) with `role=public-surface` — NOT a pid match. A **503 from our own process** still counts as living (alive, not serving) → left alone. Only transport failure / wrong body / hung listener (blackhole) = not living → kill-by-port + start. Wildcard bind probed via loopback (`:536-539`). Bind = the manifest row for the memoised identity.
**Footer:** Reversibility low · default-if-silent: 3 × 2 s attempts · owner: lane.

### D5 — Kill-by-port (safe by construction)
**Q:** Listener lookup, kill sequence, audit, safety (E8, E12). **Options:** (a) `/proc` inode→pid + `lsof` fallback; (b) `ss`/`psutil`; (c) pidfile.
**Pick:** Ordered, fail-closed (a raising check ⇒ refuse + audit, never proceed):
1. **Refuse before probing** = D2 (i)–(iii).
2. **Probe** MY bind, 3 × 2 s; LIVING ⇒ audit `left-alone`, END (D4).
3. **Lookup:** `inodes = listener_inodes_for_port(P)` **TRI-STATE** (W1b: raw `/proc/net/tcp{,6}` LISTEN parse; tables unreadable ⇒ REFUSE, never "no inodes ⇒ start" — `port_holder.py:175-177` degrades to `[]`) AND `holders = find_listener_holders(port=P, exclude_pid=self)` (canonical keyword form; the positional form binds `P` to `proc_root` and leaves `port=0` ⇒ `[]` on every call — `port_holder.py:144`). **Discriminator:** inodes non-empty AND holders empty ⇒ foreign-uid owner whose fd dir raised EACCES (`:199-204`; `_read_fd_links` `:87-101`) ⇒ **REFUSE + report, never start into it**. No inodes ⇒ skip kill (E8b). `lsof -ti:<port>` = portable fallback. Address is NOT in the match (wildcard / specific / dual-stack rows are all occupants of MY port).
4. **Identity pre-check (E12), normalised by containment:** `attribute_install_dir` (`:239-278`) returns the **RELEASE** dir (`launcher.sh` ships at `releases/<ver>/`, `stage.sh:11,:773`) while self root is the **INSTALL** root (`port_ownership.py:217-253`) ⇒ normalise `attribution.parent.name == "releases"` → `.parent.parent`; OURS ⇔ `is_relative_to(self_root)`. Demo root enumerable via `_install_root_candidates("agents-ensemble-demo")` (`upgrade_tools.py:399-424`).

| Found on MY port | Action |
|---|---|
| nothing (no inodes) | skip kill → start |
| inode present, pid unresolvable (foreign uid) | REFUSE + report; no kill, no start |
| attributable, under OUR install root | kill (our dead satellite) |
| attributable, NOT under our root (other install / repo tree) | REFUSE + report (E12) |
| resolvable, attribution None | kill (E8d); audit `unattributable` |

5. **Audit BEFORE kill:** `kill-pending` row COMMITTED (declared port + deployment identity + occupant pid/starttime/cmdline/exe/cwd/attribution + probe outcome); **DB write fails ⇒ NO kill**.
6. **Re-verify before EVERY signal (W1a):** `(pid, starttime, inode still held)` re-read immediately before each SIGTERM/SIGKILL (the audit row → signal spans a DB commit; PID reuse).
7. **Port floor (W1c):** refuse `<1024` or a deny-list (PG/ssh) port, so a manifest typo cannot target a same-uid PG under E8(d).
8. **Metrics port (W1d):** from the RESOLVED inventory `derive_metrics_port(config.daemon.port, LIMITS_METRICS_LISTENER_PORT)` (`metrics_listener.py:97-118`; caller `api.py:3318-3321`), never main+1.
9. **Ladder:** SIGTERM → **10 s** → SIGKILL (bounded by `TimeoutStopSec=90`) → poll inodes **≤ 5 s**. Still occupied ⇒ audit `port-still-occupied`, do not start. NOTE: no explicit SIGTERM handler exists in `daemon/standalone_public_lifespan.py` (uvicorn default teardown) — measure at build.
10. **Guard (build task, W2):** 9850 is ALREADY in `MEANINGFUL_PATH_PATTERNS` (`_systemctl_guard.py:216`, range `:212-217`). Add only `ensemble-satellite` to `LIVE_NAME_PATTERNS` (`:202-209`) and **9851/9852** to the port patterns. ALSO: `--unit=`/`-u` values are consumed as option values (`_SYSTEMD_RUN_VALUE_OPTIONS` `:502-507`; skip logic `:2167-2169`) and never checked against `LIVE_NAME_PATTERNS` ⇒ an agent can mint a transient unit under the king's name → next ensure hits `AlreadyExists` → `started:lost-race`. Add the guard + a pinned test.
**Footer:** Reversibility medium · default-if-silent: 10 s grace / 5 s verify · owner: lane.

### D6 — Start + bounded post-start wait (NO monitoring loop)
**Q:** Start mechanism + verification; explicitly no loop. **Options:** (a) start, wait bounded, log, done; (b) start + monitor; (c) no wait.
**Pick:** Start the transient unit from the manifest row, then wait **60 s** polling `/views/livez` every 1 s AND the transient unit's active state. Success = our body present (any of the six states). Unit exits during the wait ⇒ audit **`started:exited:<code>`** and raise the D8 alarm. Timeout ⇒ log + audit **`started:unhealthy-after-bound`**, raise the D8 alarm when the unit is not active at the bound, and **LEAVE RUNNING** (do NOT stop the just-started unit — it may simply be slow; the next kingdom-node start re-runs the ensure over it). Double start: best-effort `systemctl reset-failed` before start; second `StartTransientUnit` → `AlreadyExists` (EXTERNAL) or the second satellite dies on `EADDRINUSE` ⇒ audit `started:lost-race`, END (no locks, E9). NO monitoring loop, NO crash-restart while running (hazard b: down until next kingdom-node start; today's `Restart=on-failure` retired at cutover). NO `Restart=` on the unit.
**Footer:** Reversibility low · default-if-silent: 60 s wait · owner: lane.

### D7 — Cutover from `ensemble-views.service`
**Q:** Exact cutover + rollback (hazard d). **Options:** (a) mask-first window — REJECTED (masking an existing unit file fails loud); (b) zero-downtime (not feasible); (c) keep both.
**Pick:** Window (operator-only; agents refused, `_systemctl_guard.py:202-209,:244-256`):
**Pre:** the ensure release is staged (the C4 carve-out is in the pin via the stage-time scripts-pin self-advance).
1. `systemctl disable --now ensemble-views.service` (the STOP unloads the live `PartOf` dep) → back up the unit file → remove it → `systemctl daemon-reload`. **Mask is NOT used** (masking an existing unit file fails loud; after removal a mask is optional and unnecessary); public views DOWN from here.
2. Bring the kingdom-node up on the ensure release through the house form: **the house promote** (`scripts/upgrade/promote.sh` after `stage.sh`; its restart is the graceful-drain restart — POK upgrade-01). **Variant:** if the ensure release is ALREADY live (promoted earlier with the carve-out in the pin while the old unit was still active), step 2 is the house `scripts/upgrade/restart.sh`; bare `systemctl restart` is NOT sanctioned.
3. Verify: `ensemble-satellite-views@live.service` active, `/views/livez` LIVING on 9850, audit `started:ok`.
4. Remove the install-root wrapper copy.
**Rollback (satellite-first):** stop the transient satellite → restore the unit file from backup → `daemon-reload` → `enable` → `start ensemble-views.service` → verify 9850 LIVING.
**Delivery ordering (B):** the C4 carve-out is merged to the scripts pin BEFORE the cutover promote; the cutover promote runs after the ensure release is staged (stage-time scripts-pin self-advance carries the carve-out into the pin, `scripts/upgrade/stage.sh:1163-1204`, fail-loud; `scripts/upgrade/promote.sh:71,:123` + `_resolve_scripts_dir` `daemon/tools/upgrade_tools.py:2314-2350`). After an in-ceremony auto-rollback (`promote.sh:1252`/`:1414` → `scripts/upgrade/lib.sh:7534`) the operator re-runs **step 2 (house promote) and step 3 (verify)** — step 1 is idempotent/already done — **or executes the rollback sequence instead**. The cutover promote is then also the first post-cutover promote.
**Window honesty (W4):** typical 30–90 s; **worst case ≈ drain (≤60 s graceful, `WAIT_S` 70 — `stop-ensemble.sh:53-59`, `config.py:718-719`) + main boot (measured median 13.1 s / p90 22.8 s / max 23.2 s) + probe (3 × 2 s) + satellite start**. Zero-downtime NOT feasible.
**Supervision census (C4):** **[PIVOT 2026-12-19 — USER BUS: the satellite leaf is `user.slice/user-1000.slice/user@1000.service/app.slice/<unit>.service`; a sibling lane adapts the promote carve-out to that leaf — dependency, not this lane.]** the promote/restart pipeline HALTS on a surviving satellite: `_supervision_owned_pids` Tier-1a matches `<INSTALL>/current/ensemble-prod` (Tier-1b any `comm=ensemble-prod` with cwd in the install dir), `scripts/upgrade/lib.sh:10055-10084`; `supervision_dualfight_check` `:10940-11078`, Check A `:10979-11005` faults `owned-pids-outside-unit-cgroup` ⇒ `halt` + `exit 78` PRE-TXN `:11066-11075`; auto-mode unit resolution takes the lowest owned pid (`head -1`, `:10577-10594`; second `head -1` consumer `lib.sh:10453` + `promote.sh:1015`) so `SUPERVISION_UNIT` can mis-resolve to the satellite unit, and pid-scoped stop shapes (`stop-ensemble.sh:11-25,:35-42`) would TERM it as owned. **HOST SHAPE (given):** live satellite argv `/home/nea/agents-ensemble/current/ensemble-prod`, cgroup `/system.slice/ensemble-views.service`, unit mtime 2026-12-18T22:40Z vs last promote `r-20261218-222845` (commit 22:33:43Z) ⇒ **PRE-EXISTING: the next promote halts at preflight regardless of this feature, and the ensure release cannot be promoted while the old views unit is active.** Phase-1 build task: an explicit satellite carve-out **by cgroup leaf** (`ensemble-views.service` pre-cutover, `ensemble-satellite-*@*.service` after) at the SINGLE carve point — `_supervision_owned_pids` (`scripts/upgrade/lib.sh:10055`, 11 call sites) plus the Tier-1b comm tier of the stop sweep (`_classify`, `scripts/stop-ensemble.sh:483-530`) — never path-based. `restart.sh` has no stop shape of its own (`scripts/upgrade/restart.sh:527`, `:582` — it delegates to `stop_via_stop_script`). Without the carve-out the sanctioned `restart.sh` TERMs the satellite on every restart (NC2 fails under the sanctioned form). NC: "with a live satellite, `supervision_preflight` for promote/rollback/`restart.sh` is `conforming`; satellite pid + starttime unchanged across `restart.sh`; pid-scoped stop shapes leave it untouched."
**Footer:** Reversibility medium (rollback exists) · default-if-silent: one window · owner: lane (operator executes).

### D8 — Audit table
**Q:** Audit for kill/start actions. **Options:** (a) new SQLModel table + own migration `.sql`; (b) reuse `report_anomaly`/`service_tracking`; (c) log-only.
**Pick:** New table **`satellite_audit_events`** + its own `daemon/migrations/versions/*.sql` (repo rule). The table is CREATED BEFORE the ensure task is scheduled (or the SQLModel registered pre-initialize) — the boot hook at `api.py:1282` precedes the table-creation pattern (`api.py:1644-1714`), and otherwise a fail-closed ensure goes silently inert and loses `skipped-gate` rows; NC: the first audit write on a fresh boot succeeds. Columns: declared port, deployment identity (env explicit/derived + install root), verb, occupant pid/starttime/**exe + argv0 + sha256 of the full cmdline** (the raw cmdline is SCRUBBED/truncated — never write secrets-bearing argv), cwd, attribution, probe outcome, actor, result, ts; no secrets. **[AMENDED 2026-12-19 (N12): the implemented table `daemon/repositories/satellites/models.py:130-241` (the `SatelliteAuditEvent` model; its docstring `:136-138` states the rationale) carries NO from/to-state columns — the action is carried by `outcome` (verb is always `ensure`); this is a documented deviation from the original column list above.]** `kill-pending` committed BEFORE any kill; **DB write fails ⇒ NO kill**. Outcomes: `left-alone`, `refused-predicate:*`, `refused-foreign-deployment`, `unattributable`, `port-still-occupied`, `started:ok|lost-race|unhealthy-after-bound|exited:<code>`, **`start-refused:<reason>`** (W10: polkit denial, `systemd-run` absent / bus down, unit creation refused — the deadliest outcome: occupant killed, replacement NOT started), **`ensure:interrupted`** (H: task cancellation is audited terminally, so no run ends on a bare `kill-pending`/`killed` row). Creation pattern `api.py:1644-1714`; `report_anomaly` keeps the operator-visible alarm.
**Footer:** Reversibility low (schema) · default-if-silent: dedicated table · owner: lane.

### D9 — macOS stance / portability
**Q:** macOS enforcement scope. **Options:** (a) declared-only; (b) defer macOS; (c) full enforcement.
**Pick:** One module, two functions: `arm_supported(platform)` + `start_detached(...)` (PROPOSED `daemon/services/satellites/platform.py`, mirroring the `ram_guard/platform/` shape; no adapter class). macOS = detached double-fork + `os.setsid()` (`docs/deployment.md:784-790,:923-928,:1033-1037`), limits declared-only (`limits_supported=False`, logged), and macOS kingdom-nodes SKIP the whole ensure this change (logged). Windows unsupported (stated).
**Footer:** Reversibility medium · default-if-silent: documented-only · owner: lane.

### D10 — Boot hook placement
**Q:** Where the ensure-on-start runs. **Options:** (a) after `load_config` `:977`; (b) after DB preflight `:1182-1187`; (c) lifespan after `manager.initialize()` `:1282`; (d) pre-bind `:1237-1311`.
**Pick:** ONE placement (W7): lifespan, immediately AFTER `manager.initialize()` (`daemon/api.py:1282`) and BEFORE `capture_boot_epoch` (`:1295`) — verified: the DB engine and config are available there, and the later placement would delay the satellite by the whole lifespan. Shape: `asyncio.create_task(satellite_ensure(...))` stored on `app.state`, cancelled on shutdown (house pattern `:1408`, `:3739-3742`); `SourcesGcService` (`:2651-2659`) is cited as the task-SHAPE precedent only, not a placement. A **bounded fire-and-forget task that does NOT gate readyz** (a satellite is not a boot dependency; today's unit has no `Requires`/`BindsTo`; readyz serves a cached composite with zero DB access per request `:8239-8262` from an independent refresher `:3742`). Precondition: DB preflight (`__main__.py:1182-1187`) + config loaded (`:977`). Role-guarded to the FULL main role only.
**Non-blocking constraint (W5):** pin every ensure I/O non-blocking (async HTTP; `create_subprocess_exec`/`to_thread` for `systemd-run`, D-Bus and `/proc` reads). NC: "boot_epoch→readyz with the ensure armed ≈ the unarmed baseline (±N s); a blackhole listener on MY port does not delay readyz."
**Footer:** Reversibility low · default-if-silent: lifespan after `manager.initialize()` · owner: lane.

### D11 — ExecStart = `satellite-exec` (release-internal mode)
**Q:** What does the transient unit execute, and how is the child env assembled without widening secrets? **Options:** (a) the wrapper; (b) `systemd-run --setenv=KEY=VALUE`; (c) `EnvironmentFile=`; (d) release-internal `satellite-exec`.
**Pick:** (d). **Wrapper REJECTED:** `scripts/systemd/ensemble-views:433-437` is a `while :; do … & … wait` **supervisor loop** → a second supervisor (E5). (W3: the loop retries only exit 75; a killed child ends the wrapper `:477-478` — the reason is E5, not respawn.) **`--setenv` REJECTED:** secrets would ride argv + the D-Bus-readable `Environment=` (rationale `daemon/services/ram_guard/platform/linux_cgroup.py:134-138`). **`EnvironmentFile=` REJECTED:** leaks every `.env` key (NC8 fails; the unit avoids it deliberately, `ensemble-views.service:46-47`, context `:22-23`).
`satellite-exec` = read the manifest row → load `<INSTALL_DIR>/.env` with the house loader → apply allow-list + precedence in-process → run the satellite ONCE (no loop). **Safe form (W6):** exec/spawn with env built solely from `env_allow ∪ env_unit_owned` + an in-process self-assertion; keep the `.env`-beside-binary refusal (`ensemble-views:350-374`, context `:351-359`). The manager passes only the non-secret `--setenv=ENSEMBLE_SELF_ENV=<resolved>` (TOCTOU closure); NO `--setenv` for secrets. **Consequence (W3):** `satellite-exec` retires the wrapper's bounded exit-75 boot-tempfail ladder (6 attempts / 135 s, `ensemble-views:456-475`). FLAGGED, not designed: systemd credentials (`LoadCredential=`, ≥ v247) as a later alternative.
**Footer:** Reversibility medium · default-if-silent: (d) · owner: lane default, Emperor confirms (pending).

### D12 — Payload location
**Q:** Where do the manifest and `satellite-exec` live? **Options:** (a) `daemon/satellites/manifests/`; (b) new top-level `satellites/` payload tree; (c) embedded in the frozen binary.
**Pick:** (c) embedded in the frozen binary via `importlib.resources` (the running king IS `current/ensemble-prod`) ⇒ zero payload-shape change. (a) would NOT reach `releases/<ver>/`: `stage.sh:36` ships only `daemon/plugin_subsystem/` under `daemon/`, and `scripts/` is an exact 14-file family. Alternative named: (b) a new `satellites/` payload tree (stage.sh change) if manifest-only edits without a release are later wanted. Phase-0 decision.
**Footer:** Reversibility medium · default-if-silent: (c) · owner: lane.

---

## §2 What is now moot / pruned

The wide-scope questions (agent verbs, version roll, RAM-guard budget, strict/loose, operator surface, tracking rows, descriptor/control verbs) and wide-scope D-blocks (adoption/single-instance, version roll, monitoring loop, control verbs, RAM accounting, full portability, node identity, state store) are **moot for this change** → `deferred-design.md` (§3, §7–§13, §19). Only the start-time slice survives: D1–D12, gated by the architect's NC1–NC14 (`architecture-recommendation.md` §6) rather than restated here.

---

## §3 Pending for the Emperor, then remaining open questions

**Pending for the Emperor (do NOT decide these):**
1. **"v1 arms LIVE only"** (C3) — recommended default pending the Emperor; he may override (then per-deployment env nesting returns as a follow-up).
2. Ratify the port table — live 9850 kept; demo 9851, dev 9852 proposed; sandbox = future row agreed first (`docs/deployment.md:180,:234-237`).
3. The cutover window and its date (operator-executed; typical 30–90 s, worst case drain + boot + probe + start).
4. Confirm ExecStart = `satellite-exec` (D11) rather than `systemd-run --setenv` — "secrets never ride the bus".
5. **The stricter E12 reading** (E12 row): **recommended default**, pending. If he declines, E8(d) governs every resolvable listener and only the unresolvable one is refused.

**Remaining open questions (defaults chosen; silence = accept):**

| # | Question | Default |
|---|---|---|
| Q1 (D4) | Does a 503 from our own process count as "living"? | **Yes** — 503 with our body = living; only transport failure / wrong body / hung = not living |
| Q2 (D5) | Kill grace (SIGTERM→SIGKILL)? | **10 s** |
| Q3 (D4) | Probe shape? | **3 attempts × 2 s, ~1 s gap** |
| Q4 (D8) | Audit table name? | **`satellite_audit_events`** |
| Q5 (D2/D3) | Manifest active deployment(s) + port values? | **v1 live only**; proposed live 9850 · demo 9851 · dev 9852; conflict checks: ephemeral band 32768–60999 excludes all, no listener on 9851/9852, ≥2 digit positions from the MAIN ports holds (`proofs-and-release.md:210` names the MAIN ports only); unknown env ⇒ refuse |
| Q6 (D9) | macOS arm in this change? | **Documented-only** (`limits_supported=False`) |
| Q7 (D10) | Boot hook placement? | **After `manager.initialize()`, before `capture_boot_epoch`** (W7) |
| Q8 (D5) | Post-kill port-free verify? | **≤ 5 s** |
| Q9 (D5) | Pre-check attribution mechanism? | **`attribute_install_dir` first; `/proc/<pid>/{cwd,exe,cmdline}` fallback** |

**Phase-0 PASS-iff:** ALL FIVE Emperor items ratified — (1) port-table ratification; (2) v1 arms LIVE only; (3) the cutover window + date; (4) ExecStart = `satellite-exec`; (5) the stricter E12 reading — plus the build-time proofs: polkit `StartTransientUnit` coverage; a non-root caller setting `User=` to itself on systemd 255 (**`systemd-run` restricts `--uid/--gid` to privileged users, so refusal is possible** — fallback = `start-refused:<reason>` + D8 alarm, already the design's path); per-directive sandbox acceptance.

---

## §4 Risks / consequences cross-ref

- **Unit-name collision (live vs demo co-hosted):** fixed by `@<self-env>` (D1).
- **Root-owned satellite:** fixed by `User=<install user>` (D1/C2); NC uid equality.
- **Host-scoped identity leak:** fixed by the physical-identity leg (D2/C1); pytest default-off.
- **Supervision census halt (C4):** PRE-EXISTING on this host (unit mtime after the last promote) ⇒ the next promote halts at preflight regardless; carve-out by cgroup leaf is a Phase-1 task; cutover sequenced **disable-first → promote → verify**. Probe false-negative: a healthy-but-slow satellite (> ~6 s) is killed + replaced at a kingdom-node start.
- **Hazard b (no monitor + no `Restart=`):** a crashed satellite is down until the next kingdom-node start (E5; no local workaround).
- **E10, corrected (W3):** the public surface keeps the PREVIOUS release — including security fixes — until the satellite dies or an operator stops it and restarts the king. Not "it would restart the same old release anyway": a fresh satellite runs the KING's release.
- **Hazard c (retention):** a surviving old-release satellite's dir can later be evicted; normally HELD via `_retention_liveness_holder` (`lib.sh:12439-12479`, `:12704-12728`); residual different-uid / unreadable `/proc` / lazy `__file__` reads.
- **Hazard d (PartOf):** cutover disables + removes the unit in a window (mask NOT used); rollback satellite-first (D7). Benefit: retiring `PartOf` removes the public-surface bounce on every promote.
- **Foreign-uid squatter:** blocks every start until an operator clears it (loud by design; D5).
- **Ours-but-not-satellite same-uid occupant on MY port:** killed under E8(d) (S5) — accepted.
- **Cancellation between `kill-pending` and start (S6):** bounded — port free, satellite down until the next king start. A booting satellite is indistinguishable from a hung one ⇒ two rapid main restarts kill it once per start.
- **Secrets on the bus:** avoided by D11; flagged until the Emperor confirms.
- **Agent kill / unit minting:** guard lacks `ensemble-satellite`, 9851/9852, and `--unit=` value checking (D5/W2).

---

## §5 Anchors index (verified vs UNKNOWN)

**Verified (this session):** `port_holder.py:87-101` (`_read_fd_links`), `:144` (`find_listener_holders`, injectable `proc_root`), `:175-177` (degrades to `[]`), `:199-204` (EACCES swallowed), `:239-278` (`attribute_install_dir`); `standalone_public_app.py:147,:536-539,:629-639,:691-730`; `standalone_public_lifespan.py` (no SIGTERM handler); `metrics_listener.py:79-95,:97-118`; `api.py:1282,:1295,:1408,:1644-1714,:2651-2659,:3318-3321,:3739-3742,:4095-4098,:8239-8262`; `_systemctl_guard.py:202-209,:212-217,:244-256,:502-507,:747-750,:2164-2169`; `upgrade_journal.py:64-75,:6583-6592,:6594-6613,:6615-6665,:6920-6932`; `upgrade_tools.py:399-495,:427-441,:444-493,:501-513,:567-609`; `port_ownership.py:217-253`; `plane_workspace.py:547`; `ensemble_config.py:676-685,:694-699`; `config.py:6589-6599,:718-719`; `standalone_mode.py:58-77`; `ensemble-views.service:14,:18,:22-23,:30-31,:35-36,:40,:46-47,:50-60,:72-77,:165`; `ensemble-views:137-157,:151,:178-185,:271-272,:295-309,:340-348,:350-374,:433-437,:456-478`; `stage.sh:11,:36,:773,:1542-1609`; `lib.sh:10055-10084,:10577-10594,:10940-11078,:10979-11005,:11066-11075,:12439-12479,:12704-12728`; `stop-ensemble.sh:11-25,:35-42,:53-59`; `dev.sh:79-117,:130,:140`; `docs/runbooks/systemd-adoption.md:429-431`; `docs/runbooks/ensemble-views-standalone.md:121-172,:232-247,:444`; `docs/deployment.md:180,:234-237`; `docs/guidelines/guideline-live-views-standalone.md:62`; `linux_cgroup.py:134-138`.

**UNKNOWN (carried, not guessed):** polkit `StartTransientUnit` coverage for `ensemble-satellite-*` (incl. a non-root caller setting `User=` to itself); XFF topology (runbook UNVERIFIED); exact sandbox directives accepted on systemd 255 (per-directive acceptance EXTERNAL); retention liveness-probe residual; ratification of the non-live port numbers (9851/9852 proposed); whether post-staging installs carry an explicit `ENSEMBLE_SELF_ENV` marker.

---

**End of decisions.md.**