# SATELLITES — NARROWED PLAN: kingdom-node start-time liveness ensure (satellite-node `views`)

**Status:** DESIGN-FOR-APPROVAL (governor-council review folded: 4 CRITICAL + 10 WARNINGS, all accepted) — **DESIGN-ONLY** (no code, no unit/systemd changes, nothing live).
**Date:** 2026-12-19 · **Base:** `f77f3bec8` (origin/latest) · **Branch / worktree:** `feature/satellites-design` @ `/home/nea/ensemble-src-wt-satellites-design`.
**Companion:** `decisions.md` (owns the E1–E12 / D1–D12 blocks — D11 ExecStart = `satellite-exec`, D12 payload location — this file cites IDs, never restates them). **Architect input:** `architecture-recommendation.md` (§8 = the 11 defects folded earlier; its §6 NC1–NC9 extended to **NC1–NC14** by this plan's new NCs).
**Preserved wide-scope design:** `deferred-design.md` ("NOT FOR THIS CHANGE", 986 L). Every DEFERRED marker below resumes from it.
**Supersedes:** the 643-line wide-scope `plan.md` and the earlier ruling (3) on the seam.
**Folded rulings:** **E11** per-environment satellite port ("dev should use another port") · **E12** kill-by-port safe-by-construction · **C3 (recommended default pending the Emperor):** v1 arms LIVE only (option (a)) · **W8:** the stricter E12 reading is the recommended default, PENDING the Emperor.

## §1 Goal — exactly one path (the Emperor's ruling, verbatim)

> "The duty of kingdom-node in this change only: when it start, check satellite (the view process) running or not (liveness check via http), if view process isn't living, terminate by port and start a new one."
>
> **Amendment:** "dev should use another port" — the satellite's port is a **per-deployment configuration value** (E11), and the port-terminate step is **safe by construction** (E12).

Vocabulary: `satellite-node` / `kingdom-node` (`E4`); the single deployment unit's own start path (`E1`); the kingdom-node manages the satellite (`E3`). At its own start, and only then, the kingdom-node (`ensemble` main) runs an **ensure** for the satellite-node `views`:

1. **Arm** only if every gate leg passes (§6) — including the **physical-identity** leg (C1): frozen binary under our own release dir.
2. **Refuse before probing** (bad port / our own listener / another deployment's row) → audit, END.
3. **Probe MY port** — the port in OUR row of the manifest's `deployments:` map (live: `192.168.1.151:9850`), path `/views/livez`.
4. **Living** → leave it alone (`E7`, `E10`). **Not living** → find MY port's listener, refuse on foreign/unresolvable, audit **before** any signal, SIGTERM → grace → SIGKILL, then **start** a fresh satellite (`E2`). Nothing else runs afterward (`E9`).

```mermaid
sequenceDiagram
    autonumber
    participant K as kingdom-node
    participant S as satellite-node (views)
    K->>K: lifespan — full main role; memoised identity; frozen-binary leg (C1) ⇒ arm or skipped-gate
    K->>K: read MY row of deployments: map → MY port (E11; no row ⇒ refuse, never a default)
    K->>K: refuse BEFORE probe: port unset/<1024/deny-list, == own main or metrics listener, == another row
    K->>S: GET /views/livez on MY bind (3 × 2 s, non-blocking)
    alt LIVING (any of the six shapes, incl. 503)
        K->>K: LEAVE ALONE + audit (E10: an old-release satellite answers → left alone)
    else NOT LIVING
        K->>K: tri-state inode lookup + holders; discriminator (unreadable/foreign-uid ⇒ refuse)
        K->>K: normalised attribution pre-check (release dir → install root, containment)
        alt proven another deployment's
            K->>K: REFUSE + REPORT, no signal (E12 recommended default — pending Emperor)
        else ours / unattributable
            K->>K: COMMIT kill-pending audit row (DB write fails ⇒ NO kill)
            K->>K: re-verify (pid, starttime, inode held) before EVERY signal
            K->>S: SIGTERM → 10 s → SIGKILL → poll inodes ≤ 5 s (occupied ⇒ audit, no start)
        end
        K->>K: start ensemble-satellite-views@env.service on the USER bus (NO --uid/--gid, §15b; NO Restart=)
        K->>S: bounded wait ≤ 60 s → audit started | start-refused:<reason> | started:unhealthy-after-bound
    end
```

## §2 The liveness check (D4)

**Exact predicate.** A response within the attempt budget whose body resolves to one of the six documented health shapes of `daemon/standalone_public_app.py` — base keys `status, role, enabled, stale, serving` (`:169-217`), all six carrying `role: "public-surface"` — at HTTP 200 or 503. "Living" answers *is a live OUR-satellite process on the declared bind*, not *is it serving* (acting on states is deferred).

| State | HTTP | Body signal | Verdict |
|---|---|---|---|
| serving / main-unreachable | 200 | `ok`, `serving: true` (+`main_reachable: false`) (`:174-180,:203-210`) | LIVING |
| disabled / db-unreachable / degraded | 503 | `enabled: false` / own DB failed / substrate absent (`:181-195,:211-217`, exception `:724-730`) | LIVING (logged) |
| **stale-version** | 503 | `stale: true` (`:196-202`) | **LIVING — settled: it counts as "answering"** |

**Stale-version settlement (`E10`).** A 503 `stale-version` body proves OUR process answered (only our resolver emits this shape, `resolve_health :691-730`). A surviving old-release satellite after a promote therefore **answers → left alone**; version roll is deferred. **Consequence (W3):** a fresh satellite runs the **KING's** release — so the public surface keeps the PREVIOUS release (including its security fixes) until it dies or an operator stops it and restarts the king. `satellite-exec` retires the wrapper's bounded exit-75 boot-tempfail ladder (6 attempts / 135 s, `ensemble-views:456-475`).

**Parameters.** 3 attempts × 2 s connect+read timeout, `gap_s: 1` between attempts (house probe precedent `VersionParityGate.probe_main` 2 s, `:387-400`). Target = MY bind; a wildcard bind is probed via loopback (`_standalone_bind` `:542-552`; the wildcard→loopback rule for the MAIN's base URL is the sibling helper `main_base_url :529-540`). Plain HTTP (TLS terminates at the edge).

**Edge classification.** Refused → NOT LIVING (nothing listening / not yet bound). Timeout → NOT LIVING (down, or a hung blackhole listener). A response NOT matching one of our six shapes (wrong application, TLS garbage) → NOT LIVING → the kill path with its pre-check.

## §3 Kill-by-port (D5, E12)

**Refuse BEFORE probing** (each ⇒ audit `refused-predicate:*`; no probe, no kill, no start):
(i) MY port unset / non-int / outside 1..65535 / **< 1024 or in the well-known deny-list** (PG, ssh …) — a manifest typo must not target the dev sandbox's same-uid PG port under E8(d);
(ii) MY port ∈ the kingdom-node's OWN listeners = `config.daemon.port` (`daemon/__main__.py:1300-1303`) or the metrics listener **resolved from the inventory** — `derive_metrics_port(config.daemon.port, LIMITS_METRICS_LISTENER_PORT)` (`daemon/services/metrics_listener.py:79`, clamp `:97-118`; caller `daemon/api.py:3318-3321`) — **never "main+1"**;
(iii) MY port ∈ any OTHER deployment row of the `deployments:` map.

**Lookup — TRI-STATE (W1b).** `inodes = listener_inodes_for_port(P)` (PROPOSED thin `/proc/net/tcp{,6}` LISTEN parse) AND `holders = find_listener_holders(port=P, exclude_pid=self)` (canonical call form for the architect to mirror) (`daemon/services/port_holder.py:144`; port match `:158-179`; inode→pid `:193-222`). Tri-state: **tables unreadable/unparseable ⇒ REFUSE** (never "no inodes ⇒ start"; `port_holder.py:175-177` degrades to `[]`) · inodes empty ⇒ port empty · inodes present + holders empty ⇒ an occupant we cannot resolve (EACCES swallowed `:199-204`, `_read_fd_links` `:87-101`) ⇒ REFUSE, never start into it. Address is deliberately NOT part of the match: wildcard `0.0.0.0:P`, specific `<bind>:P` and dual-stack `:::P` rows are all occupants of MY port. Portable fallback `lsof -ti:<port>` (`scripts/stop-ensemble.sh:745-763`).

**Identity pre-check (E12) — normalised, by containment.** `attribute_install_dir` (`port_holder.py:239-278`) returns the RELEASE dir (`releases/<ver>/`; `launcher.sh` ships there, `scripts/upgrade/stage.sh:11,:773`) while `resolve_self_install_dir()` (`daemon/services/port_ownership.py:217-253`) returns the INSTALL root. Normalise: `attribution.parent.name == "releases"` → `attribution.parent.parent`; OURS ⇔ `normalised.resolve().is_relative_to(self_root.resolve())` (both sides `.resolve()`d). A demo root is enumerable via `_install_root_candidates("agents-ensemble-demo")` (`daemon/tools/upgrade_tools.py:399-424`).

| Found on MY port | Action |
|---|---|
| nothing (no inodes, tables readable) | skip the kill (E8b) → start |
| tables unreadable ⇒ unknown | REFUSE + report; no kill, no start |
| inode present, pid unresolvable (foreign uid) | REFUSE + report; no kill, no start |
| attributable, under OUR install root | kill (our dead satellite) |
| attributable, NOT under our root (other install / repo tree) | REFUSE + report (E12 **recommended default — pending the Emperor**) |
| resolvable, attribution None | kill (E8d); audit `unattributable` |

**Audit BEFORE kill.** A `satellite_audit_events` row `kill-pending` is COMMITTED first: declared port + deployment identity, occupant pid/starttime/cmdline/exe/cwd/attribution, probe outcome. **DB write fails ⇒ NO kill.**

**Re-verify before EVERY signal (W1a).** The audit row → signal span includes a DB commit, so PID reuse is possible: immediately before the SIGTERM and again before the SIGKILL, re-check `(pid, starttime, inode still held)`; if any changed ⇒ STOP, audit, do not signal.

**Ladder.** SIGTERM → 10 s grace → SIGKILL → poll inodes ≤ 5 s. Still occupied ⇒ audit `port-still-occupied`, **do not start**. SIGTERM reality: **no explicit SIGTERM handler exists in `daemon/standalone_public_lifespan.py`** — the satellite exits on uvicorn's default teardown (stop accepting → in-flight drain → lifespan shutdown); 10 s is our bound, `TimeoutStopSec=90` the hard cap (`ensemble-views.service:40`); measure at build.

**Agent-kill guard (W2).** `LIVE_NAME_PATTERNS` (`daemon/tools/_systemctl_guard.py:202-209`) genuinely lacks `ensemble-satellite` (`ensemble-satellite-views@live.service` does not contain `ensemble-views`) ⇒ add it + ports **9851/9852** (9850 is ALREADY present at `:216`, range `:212-217` — the earlier "9850 absent" claim was wrong). Separately: `--unit=`/`-u` values are consumed as OPTION VALUES and never analysed against `LIVE_NAME_PATTERNS` (`:2164-2169` value consumption/skip; `_SYSTEMD_RUN_VALUE_OPTIONS` incl. `--unit`/`--setenv`/`--uid` at `:502-507`) ⇒ an agent can mint a transient unit under the king's name ⇒ the next ensure hits `AlreadyExists` ⇒ `started:lost-race`. Add a guard + pinned test.

**Sub-rule interplay (W8).** **E8(d) yields to the pre-check — RECOMMENDED DEFAULT, PENDING the Emperor.** Recommended: a listener attributable to ANY root other than ours is refused-and-reported; killing is reserved for the **unattributable** listener. Alternative (the literal E8(d) reading, "a listener that is NOT our satellite is still terminated"): a foreign-root occupant on MY port would then be KILLED — accepted risk, audit-visible, but it can take down another deployment's satellite. Until the Emperor rules, the plan implements the recommended default.

**Only MY port.** The port the manager may terminate is ONLY the port in ITS OWN deployment's manifest row — never a default, never discovered, never a port named anywhere else. Kills are by pid resolved from that port's listener rows, never by name or scan.

## §4 Start (D6)

**⚠ PIVOT 2026-12-19 — USER BUS (§15b Addendum, devops alignment report 2026-12-19):** the transient unit is created on the **USER bus** (`systemd-run --user`), NOT the system bus, and carries **NO `User=` / `--uid` / `--gid`** (they break the user bus: 216/GROUP). The pre-pivot text below is retained as the historical record — read it with §15b.

**Transient unit.** `ensemble-satellite-views@<self-env>.service` via `systemd-run` (system bus): `--unit=…@<env> --collect -p Restart=no` + the sandbox/limit properties (§5). The `@<self-env>` suffix is a **post-v1 collision guard — kept now so the name never changes** (live and demo are co-hosted, and once demo arms, a bare name collides with `AlreadyExists`; `@` is legal in the house polkit family regex, `docs/runbooks/systemd-adoption.md:429-431`). **NO `PartOf=`/`BindsTo=`/`Requires=`/`Wants=` toward the main; never enabled at boot** (transient units vanish on reboot; `--collect` GCs them).

**User identity (C2) — load-bearing. [SUPERSEDED 2026-12-19 by the USER-BUS pivot, §15b: the user manager runs the unit as the caller (uid 1000); NO `User=` / `--uid` / `--gid` — they return 216/GROUP on the user bus; C2 is satisfied by construction.]** A SYSTEM-bus transient service **defaults to ROOT** (`daemon/tools/upgrade_journal.py:6920-6922`); `--uid/--gid` is pinned there only under `_layer1_service_shape()` (`:6930-6932`), and the live daemon is pre-Layer-1 (`ensemble-views.service:18` `User=nea`). A root-owned satellite would make the first real kill EPERM (signalling a root process) and EACCES on `/proc/<pid>/fd` ⇒ holders `[]` with inodes non-empty ⇒ our own discriminator refuses EVERY kill. **[SUPERSEDED 2026-12-19 by the §15b USER-BUS pivot]** ~~**MUST:** carry `--uid=<daemon runtime uid> --gid=<gid>` (or `User=`) resolved from the daemon's runtime identity; Phase-0 proof that a non-root caller may set `User=` to itself via `StartTransientUnit` on systemd 255; NC asserting **satellite uid == kingdom-node uid**.~~ (Post-pivot: the user manager runs the unit as the caller; NO `--uid`/`--gid`/`User=`; the uid check is satisfied by construction.)

Precedent: the daemon-internal executor `upgrade_journal.py:64-75` ("NEITHER the daemon's pgid lineage NOR its cgroup, so it survives BOTH the bash-tool killpg sweep AND KillMode=mixed unit teardown"), live-proven v0.18.0 (`:6594-6613`); `--scope` REJECTED (`:6583-6592`); spawn/acceptance + `reset-failed` hygiene R1–R6 (`:6615-6665`). Agent-initiated `systemd-run` is refused by the guard — **but** `--unit=` values bypass it (W2), so a dedicated guard + pinned test is required.

**Double start.** `systemctl reset-failed` runs first (D6 requires it); then two kings both see NOT-LIVING → both lookup/kill (idempotent on the same pid) → both start: `AlreadyExists` or the second dies `EADDRINUSE` ⇒ audit `started:lost-race`, END; no locks (`E9`).

**Failed start is a first-class outcome (W10).** Polkit denial, `systemd-run` absent, bus down, unit creation refused ⇒ audit **`start-refused:<reason>`** + the D8 `report_anomaly` alarm — the deadliest outcome (occupant killed, replacement NOT started) must never end as a bare `killed` row.

**No monitoring loop.** Bounded post-start wait (probe until LIVING or 60 s) → log + audit `started:ok` / `started:unhealthy-after-bound` → **END**. **The transient unit's active state is polled during the wait (D):** if the unit EXITS inside the bound — the likeliest post-start failure once the exit-75 ladder is retired — audit **`started:exited:<code>`** and raise the D8 `report_anomaly` alarm when not active at bound. A merely-slow satellite is left running (the next kingdom-node start re-runs the ensure over it).

## §5 Detach mechanism per OS (D1, D9) and ExecStart

- **Linux:** the transient service lives in its own cgroup (**PIVOT 2026-12-19, §15b — USER-bus leaf: `user.slice/user-1000.slice/user@1000.service/app.slice/<unit>.service`, not `/system.slice/<unit>`**) — it survives `systemctl stop/restart ensemble-main` (`E2`), the stale-subprocess boot sweep (cgroup-equality-scoped, `daemon/services/boot_subprocess_sweep.py:31-40`) and the RAM-guard sweep (selects only `ensemble-exec-*`, `daemon/services/ram_guard/platform/linux_cgroup.py:113,:934-945`) (O8 audit `docs/investigations/2026-10-18-o8-stale-subprocess-sweep-and-killmode-audit.md:85-90`). **Never name a satellite with the `ensemble-exec-` prefix.** `setsid`-only and `KillMode=process` are REJECTED (both stay in the main's cgroup).
- **ExecStart = `satellite-exec`** (D11; release-internal mode of the frozen binary): read the manifest row → load `INSTALL_DIR/.env` with the house loader → apply allow-list + precedence in-process → **exec/spawn the satellite ONCE** with an environment built **solely** from `env_allow ∪ env_unit_owned` + an in-process self-assertion of that set (W6) → no loop, no supervisor. The manager passes only the non-secret `--setenv=ENSEMBLE_SELF_ENV=<resolved>` (TOCTOU closure). **NO `--setenv` for secrets** (argv + D-Bus-readable `Environment=` would publish live credentials; rationale `linux_cgroup.py:134-138`); **NO `EnvironmentFile=`** (leaks every `.env` key; NC8 fails). The `.env`-beside-the-binary refusal is kept (`ensemble-views:350-374`; context `:351-359`). The wrapper is NOT ExecStart: `ensemble-views:433-437` is a supervisor loop — the reason is **a second supervisor (`E5`)**, not respawn (the loop retries only exit 75; a killed child ends the wrapper, `:477-478`).
- **Sandbox/limits parity (carry verbatim via `-p`; today `ensemble-views.service:78-153,:157-159`):** NoNewPrivileges, ProtectSystem=full, ProtectHome=read-only, ReadWritePaths=<install>/data, PrivateTmp, PrivateDevices, ProtectKernel{Tunables,Modules,Logs}, ProtectControlGroups, RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX, RestrictNamespaces, RestrictRealtime, RestrictSUIDSGID, LockPersonality, SystemCallArchitectures=native, CapabilityBoundingSet=, UMask=0077, MemorySwapMax=0; `MemoryHigh=1G MemoryMax=1600M CPUQuota=200% TimeoutStopSec=90` + `StandardOutput=journal`. The deliberately-absent trio stays absent (`:72-77`). Per-directive acceptance is EXTERNAL — log refusals honestly, never claim.
- **macOS:** detached double-fork + `os.setsid()` (stock macOS has no `setsid(1)`; `docs/deployment.md:784-790,:923-928,:1033-1037`). Limits declared, not enforced; enforcement-off logged. macOS kingdom-nodes **skip the whole ensure** — logged, fail-closed. **Windows:** unsupported (`.agents/shared/planning/portability-seam-map/seam-map.md:194-195`).
- **Portability doctrine** (`.agents/shared/planning/portability-seam-map/seam-map.md:108-109`): accounting is platform-neutral; OS enforcement sits behind a minimal seam — one module, two functions (`arm_supported`, `start_detached`), mirroring the `ram_guard/platform/` shape; the full adapter class is deferred.
- **Non-blocking I/O (W5).** `create_task` starts at the next `await` during boot ⇒ every ensure I/O is async/non-blocking: async HTTP for the probe; `create_subprocess_exec` / `to_thread` for `systemd-run`, D-Bus and `/proc` reads. NC: boot_epoch→readyz with the ensure armed ≈ unarmed baseline (±N s), and a blackhole listener on MY port never delays readyz.

## §6 The satellite manifest (D3, D12), the port map (E11), the deployment gate (D2)

**Port value = release-versioned manifest, per-deployment map.** The same release ships live AND demo ⇒ ONE `deployments:` map, **NO default port**: the manager selects its OWN row by the memoised identity; unknown self-env ⇒ **refuse + report** (ensure disabled, logged/audited), never a fallback.

```yaml
name: views
kind: satellite-node
command: ["{release}/ensemble-prod", "satellite-exec"]   # D11; exact argv finalized at build
role: public-surface
deployments:                       # the ONLY port the manager may touch is MY row's
  live: {bind_host: 192.168.1.151, bind_port: 9850}       # ARMED in v1 (C3 option (a))
  demo: {bind_host: <demo address>, bind_port: 9851}      # refusal-table data only in v1
  dev:  {bind_host: <dev address>,  bind_port: 9852}      # refusal-table data only in v1
health: {path: /views/livez, timeout_s: 2, attempts: 3, gap_s: 1, post_start_wait_s: 60, poll_interval_s: 1}
env_allow:                         # NAMES only = the wrapper's 19 (scripts/systemd/ensemble-views:137-157)
  [SYSTEM_ENCRYPTION_KEY, POSTGRES_DB, POSTGRES_USER, POSTGRES_PASSWORD, POSTGRES_HOST,
   POSTGRES_PORT, ENSEMBLE_POSTGRES_ENV_OVERRIDE, PATH, HOME, LANG, MALLOC_ARENA_MAX,
   FORWARDED_ALLOW_IPS, ENSEMBLE_LIVE_VIEWS_STANDALONE_ROLE, ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_HOST,
   ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_PORT, ENSEMBLE_LIVE_VIEWS_TRUSTED_FRONT,
   ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES, ENSEMBLE_RAM_GUARD, ENSEMBLE_LIVE_VIEWS_EXTERNAL_BASE_URL]
env_unit_owned:                    # the wrapper's 6 (:178-186) + FORWARDED_ALLOW_IPS value + the pins (:50-60)
  ENSEMBLE_LIVE_VIEWS_STANDALONE_ROLE: public-surface
  ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_HOST: 192.168.1.151
  ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_PORT: "9850"     # LIVE row's value (C3)
  ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES: "0"
  ENSEMBLE_RAM_GUARD: "0"
  MALLOC_ARENA_MAX: "2"        # in the views unit env (`Environment=MALLOC_ARENA_MAX=2` at ensemble-views.service:46; wrapper default `ensemble-views:312-322`) but NOT in UNIT_OWNED_ENV_NAMES — added here so env parity holds
  ENSEMBLE_LIVE_VIEWS_EXTERNAL_BASE_URL: https://view.ensem.dev
  FORWARDED_ALLOW_IPS: <the five proxy IPs>
resources: {memory_high: 1G, memory_max: 1600M, cpu_quota: 200%}
```

**v1 arms LIVE only (C3 (recommended default pending the Emperor) — option (a)).** Per-environment port **ENFORCEMENT is live in v1** (the refusal-table data, the pre-check, the gate); per-environment **ARMING is deferred** (option (b) per-deployment env nesting + per-row edge/ufw/Envoy footprint). The `demo`/`dev` rows exist ONLY as **refusal-table data** (known ports of other deployments). `env_unit_owned` carries the **LIVE row's** values, so a non-live king must never start a satellite ⇒ the manifest carries an `armed_deployments: [live]` selector and a **strict parse refusal** fires if the selected row is not the armed one (ensure disabled + audited). Option (b) — per-deployment env nesting, so each deployment's row carries its own bind/env — becomes a **named DEFERRED follow-up**; the per-row edge/ufw/Envoy footprint is likewise deferred under (a).

**Env reconciliation.** 19 allow-list names + the unit-owned entries above; `EXTERNAL_BASE_URL` and `FORWARDED_ALLOW_IPS` are unit-owned **with values** (drop-in `docs/runbooks/ensemble-views-standalone.md:121-172`) — names-only `.env` allow-listing would lose the proxy IPs and collapse the per-IP passcode buckets. Order preserved: unit-owned > `.env` (allow-listed) > absent (wrapper `:271-272,:295-309`); `.env` beside the binary still refused (`:350-374`). Note: `docs/guidelines/guideline-live-views-standalone.md:62` says "18 names" — the wrapper has 19 (`TRUSTED_FRONT` allow-listed at `ensemble-views:153`, missing from the guideline; guideline not edited here).

**Payload (D12).** Manifest + `satellite-exec` are **embedded in the frozen binary** (`importlib.resources`; the running king IS `current/ensemble-prod`) → zero payload-shape change. Alternative (named): a new top-level `satellites/` payload tree needs a `stage.sh` change (`stage.sh:36` ships only `daemon/plugin_subsystem/` under `daemon/`; `scripts/` is an exact 14-file family).

**Port table (E11) — PROPOSED** (style of `docs/deployment.md:234-237`; "never invent a fifth shape" `:180`; numbers await ratification): live 9850 (existing) · demo 9851 · dev 9852 · sandbox = future row, agreed first. Main ports: 9797 / 7979 / 8079 (`dev.sh:140` — the `PORT=8079` export; `:130` is DATA_DIR). **Conflict checks (PD-6):** D-11 names the MAIN ports only (`proofs-and-release.md:210`) — ≥2 digit positions from 9797/9798/7979 holds for all three; the ephemeral band 32768–60999 excludes all; no listener on 9851/9852 (read-only, this host); 9850 unchanged. (9851/9852 differ from 9850 in one position — the rule does not cover 9850; do not restate it as if it did.) Docs get the new column: `docs/deployment.md` + the runbook.

**Gate legs — all required; any failure ⇒ ensure DISABLED + WARN + audit `skipped-gate`:**
1. **Role**: full main, env-only channel (`daemon/config.py:6589-6599`; `daemon/services/standalone_mode.py:58-77`).
2. **Identity**: `_self_env_marker()` (`daemon/tools/upgrade_tools.py:567-609`: explicit > `false` opt-out > auto-derive; `:501-513` frozen→sandbox, `:536-538` install+DB→live/demo, `:560-562` dev) — auto-derived `live` is ACCEPTED; explicit/derived is recorded in the audit. Re-anchored: the "live boot carries no explicit marker" claim lives at `upgrade_tools.py:573-575` (mechanism) **and** `daemon/ensemble_config.py:676-680` (the ratified 2026-11-14 decision text: refuse-on-None would convert a derive-regression into a live-down at promote); `stage.sh:1542-1609` stages `ENSEMBLE_SELF_ENV` into `INSTALL_DIR/.env`, so post-staging installs likely DO carry an explicit marker — **UNVERIFIED**.
3. **Install layout**: `resolve_self_install_dir()` (`daemon/services/port_ownership.py:217-253`) has `current/` + `releases/` (a source-tree/dev root ⇒ disabled).
4. **Physical identity (C1) — NEW, load-bearing.** `sys.frozen` AND `Path(sys.executable).resolve()` under `<self_root>/releases/<ver>/ensemble-prod` — the frozen shape `_auto_derive_env` already uses (`upgrade_tools.py:501-513`). A non-frozen / pytest / source-mode daemon ⇒ `skipped-gate`: **no probe, no signal, no unit**. Rationale: identity is **HOST-scoped, not process-scoped** (`daemon/ensemble_config.py:694-699`), `resolve_self_install_dir()` resolves BY ENV NAME (`port_ownership.py:217-246`), and `dev.sh:79-117` fences LINKED WORKTREES only (a main checkout passes through unconditionally) ⇒ without this leg a non-live daemon on this host can derive `live` and arm the live kill path. Explicit default-off under pytest (no ambient auto-derive in tests). **NC:** a non-frozen daemon on this host ⇒ `skipped-gate`, no HTTP request, no audit row of any other kind. Boot-smoke hardening: refuse an ephemeral main port (0 / ephemeral range) and require the running exe to be the CURRENT release — `<install_root>/current` (resolved) MUST equal the release dir of `sys.executable` (resolved); a staged, not-yet-promoted release booted from `releases/<candidate>/` is REFUSED (`exe-not-current-release`). **DATED CORRECTION 2026-12-19 (fix round, reviewer-confirmed):** the earlier wording "assert `current` ≠ the release dir of `sys.executable`" was inverted — on a legitimately promoted install `current` == the exe release dir (live evidence: main exe `releases/v0.32.93/ensemble-prod`, `current -> releases/v0.32.93`), so the literal text would never have armed.
5. **Manifest row present AND it is the armed one** ⇒ the E12 asserts apply; memoise the identity once at lifespan start (precedent `daemon/plane_workspace.py:547`; already consumed in-lifespan `daemon/api.py:4095-4098`).

## §7 Boot hook placement (D10) — ONE placement

**Placed immediately after `manager.initialize()`** (`daemon/api.py:1282`), not at the later `SourcesGcService` site (`:2651-2659`): config and the audit DB handle are available there (the later site consumes `manager._source_repository`, also available post-initialize), and the later spot would delay the satellite start by the whole remaining lifespan. Shape: `asyncio.create_task(satellite_ensure(...))` stored on `app.state`, cancelled on shutdown (house pattern `daemon/api.py:1408,:3739-3742`). **readyz is not on the path** (cached composite, zero DB per request `:8239-8262`; independent refresher `:3742`). **`satellite_audit_events` is created BEFORE this task is scheduled** (model registered pre-initialize; §8) — the ensure can never run audit-less. Role gate first, then the D2 gate legs, then the E12 refusals.

## §8 Audit (D8)

`satellite_audit_events` (own migration `.sql`; creation pattern `daemon/api.py:1644-1714`; no satellite audit table exists today). **Created BEFORE the ensure task is scheduled (C)** — the hook at `api.py:1282` precedes that creation pattern, and a fail-closed creation failure must not leave the ensure silently inert losing `skipped-gate` rows; NC: the first audit write on a fresh boot succeeds. One row per ensure run: timestamp, kingdom-node install identity + env (explicit/derived), satellite name, declared port + deployment identity, probe outcome, action vocabulary — `left-alone` · `kill-pending`→`killed` · `refused-predicate:*` · `refused-foreign-deployment` · `unattributable` · `port-still-occupied` · `started:ok` · `started:lost-race` · `start-refused:<reason>` · `started:exited:<code>` · `started:unhealthy-after-bound` · `ensure:interrupted` · `skipped-gate` — occupant pid/starttime/**exe + argv0 + sha256 of the full cmdline (the raw argv is scrubbed/truncated — never write secrets-bearing argv into the audit table)**/cwd/attribution, post-start health, durations. **`kill-pending` is COMMITTED before any signal; DB failure ⇒ no kill.** Task cancellation between kill and start ends the run on a terminal **`ensure:interrupted`** row (H) — no run ends on a bare `kill-pending`/`killed`. A failed start or a unit exit also raises the D8 `report_anomaly` alarm.

## §9 Retirement of `ensemble-views.service` (D7)

**Zero-downtime is NOT feasible** (one port, one live unit holding it, ensure fires only at main start). `PartOf=ensemble-main.service` (`ensemble-views.service:14`) propagates stop AND restart while the unit is ACTIVE; `disable` alone removes only the wants-link (`:165`).

**Cutover (operator-only; agents refused by the guard) — sequenced disable-first → promote → verify (C4):**
1. `systemctl disable --now ensemble-views.service` — the STOP unloads the live `PartOf` — then **back up + remove the unit file** and `systemctl daemon-reload`; `mask` is OPTIONAL and only AFTER removal (masking an EXISTING unit file fails loud — harmless but it stalls the operator; with the file gone a stray re-start cannot find the unit).
2. **Bring the kingdom-node up on the ensure release** — **house form**. If the ensure release is NOT yet live: **promote** it (`scripts/upgrade/promote.sh` after `stage.sh`; its restart is the graceful-drain restart — POK upgrade-01). If the ensure release is ALREADY live (promoted earlier with the carve-out in the pin while the old unit was still active): run the house **`scripts/upgrade/restart.sh`** instead. Bare `systemctl restart` is **NOT sanctioned** in either variant. The main restart MUST be the graceful-drain restart that carries in-flight turns (POK `upgrade-01-promote-auto-resume-no-pause`). **Both restart forms must leave the satellite untouched**: the pid-scoped stop shapes / `restart.sh` stop tiers (`scripts/stop-ensemble.sh:11-25,:35-42`) currently TERM any owned `ensemble-prod` — the Phase-1 carve-out (§13, C4) makes them skip a satellite by **cgroup leaf** (`ensemble-views.service` pre-cutover, `ensemble-satellite-*@*.service` after; never path-based), otherwise the prescribed restart kills the satellite and NC2 fails. **Single carve point (G):** the Tier-1b comm tier (`_classify`, `scripts/stop-ensemble.sh:483-530`) and `_supervision_owned_pids` (`lib.sh:10055`; 11 call sites) — **`restart.sh` has no stop shape of its own** (`:527`,`:582`; it delegates to `stop_via_stop_script`), so carving those two covers every sanctioned form.
3. Verify: `ensemble-satellite-views@live.service` active; `/views/livez` LIVING on 9850; audit `started:ok` (runbook `:251-256` verification, `:444ff` edge objects — reference only).
4. Remove the install-root wrapper (the unit file was already backed up + removed in step 1).
**Docs to update (post-cutover):** runbook, guideline (`:64`), devops handover, the E11 port column in `docs/deployment.md`.

**Scripts-pin delivery + auto-rollback order (B).** The C4 carve-out is merged to the pin **BEFORE** the cutover promote: stage-time scripts-pin self-advance carries it into the pin (`scripts/upgrade/stage.sh:1163-1204`, fail-loud; `promote.sh:71,:123`; `_resolve_scripts_dir` `daemon/tools/upgrade_tools.py:2314-2350`). Run the cutover promote after staging the ensure release. After an in-ceremony auto-rollback (`promote.sh:1252,:1414` → `lib.sh:7534`) the operator re-runs step 2 (the house promote) and step 3 (verify) — step 1 is already done / idempotent — **or executes the rollback sequence instead**. **The cutover promote is then also the first post-cutover promote.**

**Window honesty (W4).** Typical 30–90 s; **worst case ≈ main graceful drain (≤60 s; `WAIT_S` = graceful+10 = 70 — `scripts/stop-ensemble.sh:53-59`, `daemon/config.py:718-719`) + main boot (measured median 13.1 s / p90 22.8 s / max 23.2 s) + probe + satellite boot-to-LIVING**, bounded by drain + boot + probe + the 60 s wait. The boot figures are measured on this host and are indicative, not a guarantee.

**Rollback (ORDER matters — 9850 collision; whichever starts second fails to bind):** (1) `systemctl stop ensemble-satellite-views@live.service` FIRST; (2) restore the backed-up unit file + `daemon-reload`; (3) `enable`; (4) `start ensemble-views.service`; (5) verify 9850 LIVING.

**Install-root wrapper-copy problem: confirmed to disappear** — the wrapper is never refreshed by promote (runbook `:88-106`); with `satellite-exec` in the release, nothing at the install root can go stale.

## §10 Consequences, stated plainly

- **Pre-existing, NOT caused by this change (C4):** the supervision census matches the satellite — Tier-1a `<INSTALL>/current/ensemble-prod`, Tier-1b any `comm=ensemble-prod` whose cwd is the install dir (`scripts/upgrade/lib.sh:10055-10084`) — so `supervision_dualfight_check` Check A faults `owned-pids-outside-unit-cgroup` (`:10979-11005`) ⇒ **halt + exit 78 PRE-TXN** (`:10940-11078`, `:11066-11075`); auto-mode unit resolution takes the LOWEST owned pid (`head -1`, `:10577-10594`; second consumers `lib.sh:10453`, `promote.sh:1015`) ⇒ `SUPERVISION_UNIT` mis-resolves to the satellite unit; the pid-scoped stop shapes (`:11-25`, `:35-42`) would TERM the satellite as owned. Host shape (read-only): live satellite argv `/home/nea/agents-ensemble/current/ensemble-prod`, cgroup `/system.slice/ensemble-views.service`; unit mtime 2026-12-18T22:40Z vs last promote commit 22:33:43Z (run `r-20261218-222845`) ⇒ **the next promote halts at preflight regardless of this feature, and the ensure release cannot be promoted while the old views unit is active.** Hence the disable-first → promote → verify sequence (§9) and the Phase-1 carve-out task (§13; single carve point per G).
- **Hazard a — port collision: closed for LIVE only in v1.** With option (a) (C3) only the live row is armed and the other rows are refusal-table data, so a demo/dev king never starts or kills on 9850; the per-deployment env nesting that would make non-live rows genuinely self-contained is DEFERRED (option (b)), as is the per-row edge/ufw/Envoy footprint. Residual: proposed numbers await ratification; a foreign-uid squatter blocks start until an operator clears it (loud, by design); non-armed kings have no satellite to manage (no demo views unit exists on this host).
- **Hazard b — a crashed satellite stays down.** No monitor loop + transient unit with NO `Restart=` (`E5`) ⇒ a satellite that dies while the kingdom-node is up is down **until the next kingdom-node start**. Today's `Restart=on-failure` + `RestartSec=10` (`:30-31`) is deliberately given up at cutover. Accepted (`E5`); Empyrea covers it later. **Probe false-negative:** a healthy-but-slow satellite (> ~6 s) can be killed + replaced at a kingdom-node start — the tri-state discriminator refuses only on unreadable/foreign-uid; a kingdom-node start that races a slow satellite's boot can therefore replace it.
- **Hazard c — old-release dir vs retention.** Retention's liveness probe (`_retention_liveness_holder`, `scripts/upgrade/lib.sh:12439-12479`) HOLDs a live release dir (`:12704-12728`; fail-closed on unreadable /proc `:12711-12719`); after ~2 promotes it becomes a candidate when total > `RETENTION_KEEP=3` (`:425`); residuals (different uid, unreadable /proc) could break lazy `__file__` reads. Hold-file deferred.
- **Hazard d — `PartOf` propagation.** Handled by the disable-first cutover + unit-file removal + `daemon-reload`.
- **`E10` — promote leaves the old-release satellite alive.** It answers (`stale-version` 503 = answering, §2) → left alone; the public surface keeps the PREVIOUS release, including security fixes, until it dies or an operator stops it and restarts the king; version roll deferred. **DATED NOTE 2026-12-19 (E13, see §15a Addendum): superseded — the promote's own restart of the main now triggers the version roll at the NEW main's start; the old satellite serves during the main's downtime, then is replaced in seconds.**
- **Accepted (S5):** an ours-but-not-satellite same-uid occupant on MY port is killed under E8(d) — the audit makes it visible.
- **Bounded residuals (S6):** cancellation between `kill-pending` and start leaves the port free and the satellite down until the next king start; a booting satellite is indistinguishable from a hung one (two rapid main restarts kill it once per start); retiring `PartOf` removes the public-surface bounce on every promote (a benefit).

## §11 DEFERRED (not for this change — preserved design in `deferred-design.md`)

| Item | Why deferred |
|---|---|
| Monitoring loop (15 s cadence, six states acted on, STALE) | This change performs ONE check at kingdom-node start (`E9`). |
| Crash-restart while running (backoff, crash-loop cap, exit-code mapping) | Only the start-time check triggers restarts (`E5`). |
| Version roll / drain after promote (strict/loose, ROLLING) | A surviving satellite is left as-is unless dead (`E10`). |
| Adoption identity beyond liveness (node id, tracking rows, `(pid, start_time)` token, port claim, lock) | Adopt/kill is by port occupancy + health contract (`E7`). |
| Descriptors / control verbs (descriptor file, identity object, `satellite list\|status\|restart\|stop`) | No operator surface beyond the start-time ensure (`E6` narrowed). |
| RAM-guard accounting registration, `/resources` visibility | Not on the ensure path; cgroup limits are preserved via `-p`. |
| Retention hold-file (`<install>/data/satellites/holds/<release>`) | Matters once version roll / long-lived pinning exists. |
| Full Empyrea seam (topology contract, negative controls, protocol) | Only the free health-response part survives (`E6` narrowed). |
| Full `SatellitePlatform` adapter, macOS enforcement, per-OS conformance tests | Narrow change keeps a minimal seam (`arm_supported` + `start_detached`). |
| **Per-deployment env nesting (C3 option (b)) + per-row edge/ufw/Envoy footprint** | v1 arms LIVE only (leader decision); non-live rows stay refusal-table data. |

## §12 The Empyrea seam — the free part only (`E6`, narrowed)

Exactly what `/views/livez` already exposes for free: `status`, `role`, `enabled`, `stale`, `serving` (base keys, `standalone_public_app.py:169-173`) + the two per-state extras (`reason` on disabled, `main_reachable` on main-unreachable). A future outer supervisor can discover *alive / role / state* with the kingdom-node down (NC9). **Nothing more**: no descriptor file, no stable node id, no `kind`/`manager` fields, no control verbs — all DEFERRED. "Empyrea" names the future outer system only; nothing ships today.

## §13 Phases

| Phase | Objective | Key tasks | Exit criterion |
|---|---|---|---|
| 0 | Preconditions | Emperor approves; **PASS-iff all five Emperor items are ratified:** (1) the port table (live 9850 kept; demo 9851 / dev 9852 proposed; sandbox a future row); (2) v1 arms LIVE only (recommended default); (3) the cutover window + date; (4) ExecStart = `satellite-exec`; (5) the stricter E12 reading (recommended default — pending). Build-time proofs: polkit `StartTransientUnit` coverage, that a non-root caller may set `User=` to itself on systemd 255 (C2 — `systemd-run` restricts `--uid/--gid` to privileged users, so refusal is possible; fallback = `start-refused:<reason>` + D8 alarm, already the design's path), and per-directive sandbox acceptance | Approval + all five rulings + the three build-time proofs answered |
| 1 | Build | Manifest (19 + unit-owned, `deployments:` map, `armed_deployments: [live]`, strict parse) + `satellite-exec` embedded (D11/D12); ensure path (gate legs incl. the **physical-identity** leg C1, refuse-before-probe incl. the privileged floor + resolved metrics port, tri-state inode lookup, normalised pre-check, pre-signal re-verify, audit-before-kill, ladder, transient start on the USER bus (NO `--uid`/`--gid`, §15b), bounded wait, `start-refused:<reason>`); `satellite_audit_events` + migration `.sql`, created before the ensure task is scheduled (C); **supervision-census + pid-scoped-stop carve-out by cgroup leaf** (C4: `ensemble-views.service` pre-cutover, `ensemble-satellite-*@*.service` after — never path-based) **[MOVED to the sibling lane 2026-12-19 (§15b dependency) — NOT this lane]**: the census/DUAL_FIGHT tiers **and** the pid-scoped stop shapes / `restart.sh` stop tiers (`scripts/stop-ensemble.sh:11-25,:35-42`) must skip a satellite sitting in a satellite cgroup — without this the sanctioned house restart TERMs the satellite and NC2 fails; guard additions (9851/9852 + `ensemble-satellite` + the `--unit=` option-value guard) + pinned tests; D10 boot hook (one placement, non-blocking I/O) | NC1–NC14 green **and fenced** + E13 controls V1–V5 (architecture §6) (W9: `mktemp` FAKE_HOME + escape guard; NEVER 9850/9851/9852; injected `proc_root` — `port_holder.py:144` accepts it; house rule: test scripts must never resolve live-shaped paths); new NCs: non-frozen ⇒ `skipped-gate`; satellite uid == kingdom uid; satellite pid + starttime unchanged across `restart.sh`; the pid-scoped stop shapes / `restart.sh` stop tiers leave the satellite untouched (no TERM on its pid); `supervision_preflight` for promote/rollback/`restart.sh` is `conforming` with a live satellite **[NC12 and these three C4 checks: MOVED to the sibling lane 2026-12-19 (§15b dependency)]**; the first audit write on a fresh boot succeeds (NC14; C) |
| 2 | Cutover | §9 disable-first → promote → verify; docs (runbook, guideline, handover, E11 column); rollback drill (satellite-first) | Satellite under the transient unit; old unit disabled + removed; edge unchanged on 9850 |

## §14 Open questions & UNKNOWNs

**Decisions pending for the Emperor** (defaults in brackets): (1) ratify the port table — live 9850 kept, demo 9851 / dev 9852 proposed, sandbox a future row [table as written]; (2) **v1 arms LIVE only (option (a))** — non-live rows as refusal-table data only, option (b) per-deployment env nesting deferred [recommended default, he may override]; (3) the **stricter E12 reading** — any foreign root ⇒ refuse, E8(d) reserved for the unattributable [recommended default — pending; the alternative kills a foreign-root occupant on MY port]; (4) the cutover window + date [one operator window]; (5) confirm ExecStart = `satellite-exec` (secrets never ride the bus) [satellite-exec].

**UNKNOWNs:** polkit `StartTransientUnit` coverage from the daemon (`adopt-unit.sh:247` digest claim; default: proceed on the family name `ensemble-satellite-views@<self-env>.service`, add a rule at install if refused) · whether a non-root caller may set `User=` to itself via `StartTransientUnit` on systemd 255 (C2; default: pin `--uid/--gid` from the daemon's runtime uid, prove at Phase 0) · per-directive sandbox acceptance (carry what it accepts, log refusals) · SIGTERM teardown duration (no explicit handler; measure at build) · whether post-staging installs carry an explicit `ENSEMBLE_SELF_ENV` (`stage.sh:1542-1609` stages it; UNVERIFIED — the audit records explicit/derived either way) · whether the pid-scoped stop tiers can skip a satellite cgroup without weakening the ownership contract (C4 carve-out; default: skip by cgroup leaf, never by path).

**Lane defaults:** probe 3 × 2 s · grace 10 s / verify 5 s / wait 60 s / poll 1 s · payload embedded in the frozen binary · macOS/Windows kingdom-nodes skip the ensure · strict manifest parse (refuse on unknown/missing key).

## §15 Anchor index (cited above; verified in this worktree at `f77f3bec8` unless marked PROPOSED/EXTERNAL)

- **Health:** `daemon/standalone_public_app.py:147,:169-217,:387-400,:529-540` (MAIN base-URL helper), `:542-552` (`_standalone_bind`), `:629-639`, `:691-730`.
- **Port / kill / pre-check:** `daemon/services/port_holder.py:87-101,:144,:158-179,:175-177,:193-222,:199-204,:239-278`; `scripts/stop-ensemble.sh:745-763`; `daemon/__main__.py:1300-1303`; `daemon/services/metrics_listener.py:79,:97-118`; `daemon/api.py:3318-3321`; `scripts/upgrade/stage.sh:11,:773`.
- **Ports per environment:** `docs/deployment.md:16,:32,:180,:234-237`; `dev.sh:130` (DATA_DIR), `:140` (PORT=8079); `.agents/shared/planning/live-views-standalone-public-surface/proofs-and-release.md:210`; `docs/guidelines/guideline-live-views-standalone.md:40,:62,:64`; `docs/architecture/metrics-query-api.md:249`.
- **Unit / wrapper:** `scripts/systemd/ensemble-views.service:14,:18,:22-23,:30-31,:35-37,:40,:50-60,:72-77,:78-153,:157-159,:165`; `scripts/systemd/ensemble-views:137-157,:178-186,:271-272,:295-309,:340-348,:350-374,:351-359,:433-437,:456-475,:477-478`.
- **Executor precedent:** `daemon/tools/upgrade_journal.py:64-75,:6583-6592,:6594-6613,:6615-6665,:6920-6922,:6930-6932`.
- **Supervision (C4):** `scripts/upgrade/lib.sh:425`, `:7534`, `:10453`; `scripts/upgrade/promote.sh:71,:123,:1015,:1252,:1414`; `scripts/upgrade/stage.sh:1163-1204`; `daemon/tools/upgrade_tools.py:2314-2350`;, `:10055-10084`, `:10577-10594`, `:10940-11078`, `:10979-11005`, `:11066-11075`, `:12439-12479`, `:12704-12728`; `scripts/upgrade/restart.sh` (house restart form).
- **Stop shapes (C4):** `scripts/stop-ensemble.sh:11-25` (pid-scoped stop tiers — Tier 1a anchored exe / Tier 1b cwd-in-install-dir), `:35-42` (unit-aware stop), `:53-59` (graceful-drain WAIT budget), `:483-530` (`_classify` Tier-1b comm tier — the carve point); `scripts/upgrade/restart.sh:527,:582` (delegates the stop; no stop shape of its own).
- **Scoping / identity:** `daemon/tools/upgrade_tools.py:399-424,:444-508,:501-513,:560-562,:567-609,:573-575`; `daemon/services/port_ownership.py:173-182,:201-253`; `daemon/ensemble_config.py:676-685,:694-699`; `daemon/plane_workspace.py:547`; `daemon/api.py:4095-4098`; `scripts/upgrade/stage.sh:1542-1609`; `dev.sh:79-117`.
- **Boot / roles / readyz:** `daemon/api.py:972,:1282,:1408,:2651-2659,:3739-3742,:8239-8262`; `daemon/services/standalone_mode.py:58-77`; `daemon/config.py:718-719`.
- **Guard:** `daemon/tools/_systemctl_guard.py:202-209,:212-217,:244-256,:502-507,:747-750,:2164-2169`; `daemon/tools/bash.py:2321-2327`.
- **Misc:** `daemon/services/boot_subprocess_sweep.py:31-40`; `daemon/services/ram_guard/platform/linux_cgroup.py:113,:134-138,:934-945`; `docs/investigations/2026-10-18-o8-stale-subprocess-sweep-and-killmode-audit.md:85-90`; `docs/runbooks/ensemble-views-standalone.md:88-106,:121-172,:251-256,:444ff`; `docs/runbooks/systemd-adoption.md:429-431`; `scripts/upgrade/adopt-unit.sh:42,:247`; `.agents/shared/planning/portability-seam-map/seam-map.md:108-109,:194-195`.


---

## §15a Addendum — E13 VERSIONING (Emperor ruling, 2026-12-19)

**Record:** `decisions.md` E13 (supersedes E10 and the "leave alone" branch above for a LIVING satellite on a DIFFERENT release; the §11 "version roll / drain after promote" item is now IN SCOPE at kingdom-node start). Do NOT re-run the design cycle — this addendum records the ruling only.

At kingdom-node START, TWO triggers, in this order:
1. **NOT living** (the approved path, §1–§5): refusal predicates → audit → terminate the port occupant → start.
2. **LIVING but NOT on the kingdom-node's release**: graceful shutdown of the old satellite → start the new one → bounded health wait → verify the NEW release answers.
3. **Living and on the SAME release**: leave alone (same pid).

**"Version" is learned LOCALLY, never over HTTP.** §15a (Emperor ruling) keeps the health response minimal — NO version in `/views/livez`.
- Primary leg: the listener pid's REAL executable — `readlink /proc/<pid>/exe` → `releases/<ver>/...` (finding 1d0ab4b6: not argv/cwd).
- Corroborating leg: process start time vs the current release's install/promote time (a process older than the release it claims cannot be running it).
- Version unestablishable (unreadable `/proc`, non-standard exe path) → REFUSE + report, kill nothing — fail safe; the audit row says so.

**Mismatch policy (front-door default; the Emperor may overrule):** replace on ANY mismatch — satellite release ≠ kingdom-node release — INCLUDING the rollback shape (main rolled back, satellite newer). Both processes always run ONE release, as `PartOf=` guaranteed until now.

**Graceful shutdown:** SIGTERM → bounded drain (bound informed by the Phase-0 measured teardown duration) → SIGKILL only after the bound; in-flight requests must complete; audit before and after. Bounded waits; a failed start raises an alarm, outcome recorded.

**Cost-list amendment (dated, §10):** "a promote leaves the old-release satellite serving" is no longer the steady state — the promote's own restart of the main triggers the roll at the NEW main's start (old satellite serves during the main's downtime, then is replaced in seconds).

**Negative controls ADDED to the proof gate (architecture §6 NC table):** V1 older release at start → replaced, new one answers, old pid gone · V2 same release → same pid, untouched · V3 newer satellite (rollback shape) → replaced to match · V4 version unreadable → refused + reported, nothing killed · V5 `/views/livez` still carries NO version.


---

## §15b Addendum — PHASE-1 PIVOT: USER BUS (2026-12-19, devops alignment report)

Mechanical amendment of §4/§5 + D1 (no redesign). Source: devops alignment report of 2026-12-19 (A1 user-bus proof; A2 user-manager enforcement table) + Phase-0 measurements.

**Mechanism — USER-bus transient unit.** `systemd-run --user --unit=ensemble-satellite-views@<self-env>.service --collect --property=Restart=no … -- <ExecStart>`. **NO `User=` / `--uid` / `--gid`** — on the user bus they break the unit (`216/GROUP`); the unit runs as the caller (uid 1000). `user@1000.service` is active, `Linger=yes`.
- **Explicit bus env for the call:** the daemon's env lacks `XDG_RUNTIME_DIR` and `DBUS_SESSION_BUS_ADDRESS` → set `XDG_RUNTIME_DIR=/run/user/1000` and `DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus` explicitly for the `systemd-run` call (both names are already in the `upgrade_journal` allow-list).
- **System-bus grant is being REVOKED** ⇒ the manager MUST NOT depend on the system bus.
- **Cgroup leaf changes:** `user.slice/user-1000.slice/user@1000.service/app.slice/<unit>.service` (not `/system.slice/<unit>`). Update the cgroup-leaf logic, the audit rows, and the preflight coordination. **DEPENDENCY:** a sibling lane is adapting the promote/supervision carve-out to the same leaf — the carve-out and this manager must agree on this leaf; the carve-out itself is NOT in this lane.
- **Risk disclosure (user-manager enforcement truth, A2):** user transient units SKIP the mount-namespace sandbox the system manager would apply. ENFORCED: NoNewPrivileges, UMask, seccomp family (`RestrictAddressFamilies`, `RestrictNamespaces`, `RestrictRealtime`, `RestrictSUIDSGID`, `LockPersonality`, `SystemCallArchitectures=native`), MemorySwapMax/MemoryHigh/MemoryMax, CPUQuota, TimeoutStopSec, StandardOutput=journal. ACCEPTED BUT NOT ENFORCED (mount-ns): ProtectSystem, ProtectHome, PrivateTmp, ProtectKernelTunables, ProtectControlGroups, ReadWritePaths. EXEC-REFUSED 218/CAPABILITIES: PrivateDevices, ProtectKernelModules, ProtectKernelLogs, CapabilityBoundingSet. Root cause: Ubuntu `apparmor_restrict_unprivileged_userns=1`. **Keep the designed directive list in the unit spec — do NOT silently drop — and disclose the gap honestly** (dropping the EXEC-REFUSED four at the start call is explicit + audited, never silent).
- **Unchanged:** the arming gate (incl. C1 physical identity), refusal predicates, the audit design, the outcome vocabulary, the 10 s drain grace (Phase-0 measured median ≈0.22–0.23 s).
- **No bash-tool `systemd-run`:** the bash-tool guard treats `systemd-run` as an argv runner and analyses the command tail (live names / verbs; W2 now also analyses the `--unit=`/`-u` value) — the manager never goes through the bash tool: it calls the D-Bus API from code (or the `systemd-run` binary directly from code). [WORDING ALIGNED 2026-12-19, fix round: the guard is not a leading-token refusal.]
- **Phase-0 facts relied on:** user-bus `StartTransientUnit` accepted from `nea`; WITH `User=` → 216/GROUP; WITHOUT → active, uid 1000; systemd 255.4-1ubuntu8.18 / polkitd 124; v255 `ExecStart` property is `a(sasb)` = (binary, full argv incl. argv[0], ignore-failure) — wrong argv encoding silently breaks the command; `ControlGroup` lives on the `.Service` interface (not `.Unit`); the start reply is a job path only; the unit unloads on exit (`LoadState=not-found`) ⇒ live census reads `/proc/<pid>/cgroup`; a carve-out matches the LEAF, not a `/system.slice/` prefix. **Observed leaf (2026-12-19, read-only, tester rig):** `/proc/<pid>/cgroup` = `0::/user.slice/user-1000.slice/user@1000.service/app.slice/app-ensemble\x2dsatellite\x2dviews.slice/ensemble-satellite-views@<token>.service` — systemd inserts an intermediate `app-<escaped-unit>.slice` under `app.slice`; a carve-out must match the LEAF `.service`, never a parent prefix.
