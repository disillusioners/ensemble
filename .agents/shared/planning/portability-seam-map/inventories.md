# Portability Seam Map — Evidence Appendix (raw lane inventories)

**Purpose:** the raw, verbatim evidence backing `seam-map.md`. Every coupling claim in the
seam map carries a `file:line` receipt that resolves against one of the lanes below.

**Tree under inventory:** `/home/nea/ensemble-src-wt-portability-seam-map`
**Commit:** `db0c61521dd5e889d5449f7710cd5fb3ff1adc0a` = tag `v0.32.39` = `origin/latest`
**Branch:** `planning/portability-seam-map` (porcelain clean at capture)
**Mandate:** read-only. No code, no host changes, no release, no live lane's design re-opened.

**Lane roster:**

| Lane | Scope | State |
|---|---|---|
| **Lane A** | lifecycle / containment / census / memory / boot-epoch | ✅ complete (below) |
| **Lane B** | shell substrate + tool vocabulary | ✅ **complete** — appended below under "Lane B — shell substrate + tool vocabulary" (between the `<!-- LANE-B-BEGIN -->` / `<!-- LANE-B-END -->` markers) |
| **Lane C** | paths / temp / global platform-fork census / portable core / deps / Go | ✅ complete (below) |

**Receipt notation:** receipts stamped `<path>@fix/ram-guard-tool-level:70600d6ac` are
BRANCH-RELATIVE (leader decision D1) and MUST be re-stamped after a rebase onto `db0c61521`.
All other receipts are tree-relative at `db0c61521` unless stated otherwise.

---

## Lane A — lifecycle / containment / census / memory / boot-epoch

<!-- LANE-A-BEGIN -->
All three of my workers are terminated and zero remain in my subtree (the other instances are sibling lanes, not mine). Final synthesis.

# Platform Portability Seam Map — Linux / systemd / /proc couplings

**Scope:** `agents-ensemble` @ `db0c61521` (= `origin/latest` v0.32.39), read-only from worktree `/home/nea/ensemble-src-wt-portability-seam-map`. Nothing modified. A9/A10 first, per the addendum.

**Method:** 3 read-only workers (service-lifecycle, /proc-census, RAM-guard) + my own direct reads; every claim carries a `file:line`. **Planning dirs used:** `.agents/shared/planning/ram-auto-termination/` (in-tree), `.agents/shared/planning/macos-deployment-topology/` (in-tree), `.agents/shared/planning/boot-restart-semantics/` (in-tree), `.agents/shared/planning/sonic-team/disk-auto-mgmt/` (in-tree), `.agents/shared/planning/ram-guard-tool-level/` (branch-only), `.agents/shared/planning/auto-continue-running-after-restart/` (in-tree).

---

## A9 — LINUX COVERAGE OF P1–P4 (the stability contract)

| Property | Provided by | Provider | Proof gate | Mock-free? |
|---|---|---|---|---|
| **P1** watchdog (notices breach/absence) | **systemd: NONE.** No `WatchdogSec=`, no `Type=notify`, `sd_notify` unwired — deferred **by design** (`scripts/systemd/ensemble-daemon.service:77-79,122`; `docs/runbooks/systemd-adoption.md:683-686`) | **House code**: readiness composite (`daemon/services/readiness.py`), `/livez`+`/readyz` (`daemon/api.py:7509,7525`), boot sweeps (`daemon/services/boot_subprocess_sweep.py`, `maintenance_boot_sweep.py`) | `tests/packs/watchdog_hold_test.sh` | **NO** for Linux systemd — the privileged leg is `systemd-run`/systemctl **stubs**; gated behind `ENSEMBLE_WATCHDOG_PRIVILEGED_LEG=1` (`:29-31`). No systemd watchdog exists to exercise. |
| **P2** auto-restart on crash | **systemd**: `Restart=on-failure` + `RestartSec=10` + `RestartPreventExitStatus=78` (`ensemble-daemon.service:108-110`); `StartLimitBurst` defaults 5/10s relied upon (`systemd-adoption.md:691-693`) | launcher backoff/burst: `CRASH_BACKOFF_BASE_S=10`, factor 2, cap 300; `BUDGET_MAX_CRASHES=5`/600s (`launcher.sh:52-59`) | `docs/runbooks/upgrade-drills.md` DR-1 (tempfail→recovery) | Operator-run drill, **not** CI-automated against real systemd |
| **P3** restart on OOM | **systemd: no `OOMPolicy=` directive.** But `Restart=on-failure` **does** cover it — a kernel `oom-kill` is a *failure result*, so the unit restarts | same as P2 | `docs/runbooks/ram-guard-and-unit-bounds.md:146-159` — **6 real kernel OOM deaths** (`oom-kill`, `task_memcg=…/ensemble-main.service`), each a *different* PID ⇒ the daemon demonstrably came back each time | **YES — real, observed.** Not a synthetic gate. |
| **P4** auto-start after hardware reboot | **systemd**: `WantedBy=multi-user.target` (`:125`) + `systemctl enable --now` (`scripts/upgrade/adopt-unit.sh:578`) | auto-continue boot pass + MQ boot recovery (`daemon/api.py:1197-1210`) | `test/packs/hard_reboot_drill_e2e_test.sh` (P0–P8: real `systemd` transient unit + real `kill -9` + fresh `systemd-run` restart) **and** `docs/runbooks/hard-reboot-recovery.md` §6 | **YES — mock-free** (real systemd transient, real kill, real PG) |

**Where P1/P2/P4 are NOT proved on Linux:** P1 has no Linux proof (no watchdog exists); P2's proof is an operator drill; P3/P4 are the strongest.

---

## A10 — PRIOR-ART SEARCH: macOS deployment already exists, and it is canonical

**Not absent. The absence hypothesis is wrong.** A full macOS production deployment is already specified in-tree:

| Artifact | What it specifies |
|---|---|
| **`docs/deployment.md`** (canonical since 2026-11-10, commission `wi-52666630`) | "**One model, four deployments, two supervisors**" — macOS launchd + Linux systemd. Topology table `:232-243`: dev/demo/live on Mac + live/demo on VM. §4 `:317-…` is a **launchd↔systemd mapping table with three named gaps** |
| `scripts/com.ensemble.prod.plist` | `Label=com.ensemble.prod`; `ProgramArguments=/bin/bash <INSTALL>/launcher.sh`; `RunAtLoad=true`; **`KeepAlive{SuccessfulExit=false, Crashed=true}`** + `ThrottleInterval=10`; `EnvironmentVariables.PATH` (homebrew+nvm); `WorkingDirectory`; `StandardOut/ErrPath=data/launcher{.,err}.log` (`:101-141`) |
| `scripts/com.ensemble.watchdog.plist` | `Label=com.ensemble.watchdog`; `StartInterval=300` (no `KeepAlive`); `RunAtLoad=true`; stdout+stderr → `data/watchdog.log` (`:55-81`) |
| `scripts/watchdog-watcher.sh` | The P1 observer: probes `/livez` **only**, every 300 s, alerts after 600 s absent, **never restarts, never signals** (`:6-15,404-407`) |
| `Makefile:358-379,426-455` | The deployment path: `make install` stages plists (placeholder substitution) → `make plist-install` → `~/Library/LaunchAgents/` → `launchctl bootstrap gui/$(id -u)` |
| `docs/incidents/2026-11-14-macos-launchd-handback-halt.md` | A real macOS production incident (dual-supervisor race, `EADDRINUSE`, bootout hand-back failure) — macOS is in production |
| `.agents/shared/planning/macos-deployment-topology/` | `architecture-recommendation.md` (35 KB), `g5-stage1-relocation.md`, `stage2-hardening.md`, 4 rehearsals, operator checklist |

**What it gets right:** the launcher stays the in-loop supervisor (exit-code map 0/75/78 + backoff) — one supervisor model, not two wrapping; `KeepAlive`+`ThrottleInterval` correctly maps `Restart=on-failure`+`RestartSec=10`; the watchdog is notify-only and explicitly *not* a restarter.

> ⚠️ **CORRECTION (review round 3, residual 22).** The GAP-1 receipt below cites
> `deployment.md:34-40,553`; **`:34-40` is the clone/checkout section, not GAP-1**. The
> correct anchors are **`docs/deployment.md:346-348`** (the GAP-1 stanza), **`:327`**
> (the mapping row), **`:343`** (the exit-code row) and **`:352-354`** ("did not ship").
> **The seam map is corrected; this appendix preserves lane A's raw text with this note.**

**What it assumes / gaps it names:**
- **GAP-1** — launchd has **no `RestartPreventExitStatus` analog**: exit 78 re-execs every 10 s forever. Mitigation chosen = *observability*, not churn elimination; the refuse-marker + watchdog latch **did not ship** (`deployment.md:34-40,553`).
- **GAP-2** — launchd has no `SuccessExitStatus=143` analog: exit 143 is nonzero ⇒ **KeepAlive re-engages** ⇒ *"Stop on the Mac = `launchctl bootout` ONLY — never a bare SIGTERM"* (`:14,46-67`).
- No launchd `TimeoutStopSec` ⇒ the budget is the launcher's `CHILD_STOP_WAIT_S=70` (`:73`).
- macOS has **no native OOM-kill leg** ⇒ P3 needs a supervisor observing memory — *not present in the plists*.

**REASONING (platform semantics, not repo receipts):** launchd `KeepAlive` covers P2 (crash-restart, throttled) and `RunAtLoad` covers P4 only as far as *job load* (a `LaunchAgent` is per-user and does not start at boot without a LaunchDaemon — the Mac row is `gui/501`, i.e. **per-user, not per-boot**; the P4-after-reboot property for the Mac is therefore **weaker than the VM's** `multi-user.target`). launchd has no watchdog-notify ⇒ P1 needs the external `/livez` watcher (which exists, notify-only). Windows SCM: recovery actions ≈ P2/P3 (failure-trigger, not OOM-trigger), auto-start at boot = P4, no watchdog ⇒ P1 needs a supervisor.

---

## A1 — The systemd unit

**Defined at `scripts/systemd/ensemble-daemon.service` — a TEMPLATE, never installed as-is.** `scripts/upgrade/adopt-unit.sh` splices `__GENERATED_NOTE__`/`__UNIT_LABEL__`/`__USER__`/`__WORKING_DIRECTORY__`/`__LAUNCHER__` (`:401-419`) with a torn-substitution guard (`:413`). Naming rule `ensemble-<slug>.service` → `agents-ensemble` ⇒ **`ensemble-main.service`** (`:36-47`).

| Directive | Value | Line |
|---|---|---|
| `Type=` | `simple` | 104 |
| `User=` | `__USER__` ⇒ `SUDO_USER` else invoking user — **never root by default** (`adopt-unit.sh:295`) | 105 |
| `WorkingDirectory=` | `__WORKING_DIRECTORY__` (`%h`-relative when under `$HOME`) | 106 |
| `ExecStart=` | `__LAUNCHER__` (absolute `launcher.sh`) | 107 |
| `Restart=` / `RestartSec=` | `on-failure` / `10` | 108-109 |
| `RestartPreventExitStatus=` | `78` | 110 |
| `SuccessExitStatus=` | `143` | 111 |
| `KillMode=` | `mixed` | 112 |
| `StandardOutput/Error=` | `journal` | 113-114 |
| `TimeoutStopSec=` | `90` | 115 |
| `Environment=` | `MALLOC_ARENA_MAX=2` (the only one; zero-env contract) | 121 |
| `[Install] WantedBy=` | `multi-user.target` | 125 |
| `After=` | `network-online.target`, `postgresql.service` | 96,100 |

**ABSENT (the finding):** `Group=`, `Delegate=`, `CapabilityBoundingSet=`, `AmbientCapabilities=`, `OOMPolicy=`, `MemoryMax=`, `MemoryHigh=`, `MemoryAccounting=`, `EnvironmentFile=`, `Slice=`, `WatchdogSec=`, `StartLimitBurst=`, `StartLimitInterval=`. Live effective values are `MemoryMax=infinity · MemoryHigh=infinity · MemoryAccounting=yes` — **no cap** (`docs/runbooks/ram-guard-and-unit-bounds.md:132-134`). Drop-ins referenced: `10-zero-env-reset.conf`, `20-core-capture.conf`, `30-memory-bounds.conf` (free slot), `50-layer1-user.conf`; the only in-repo candidate is `scripts/protection/ensemble-layer1-unit-drop-in.candidate.conf` (`User=ensemble`, `Group=ensemble`).

**D-class:** deployment closure = **YES, config-only** (a drop-in under `/etc/systemd/system/ensemble-*.service.d/`, root-owned, existing operator path; the unit file is 600 root so `systemctl show` is the unprivileged read). Principle portable to macOS (`KeepAlive`) and Windows (SCM). Code closure = **YES**, a `ServiceLifecycle`/`WatchdogAdapter` (sd_notify + restart + OOM observation), ~1 adapter per OS + a test seam; cost **MEDIUM**. Platform-only tooling: `systemctl`/`journalctl`/`systemd-run`/`loginctl` — irreducible, only abstractable.
**BLAST RADIUS:** `WatchdogSec` (P1) needs `sd_notify` **in the daemon process** + a directive on `ensemble-*.service`. `OOMPolicy=` (P3) needs **only** a drop-in — no code. Neither needs privilege beyond the existing unit owner; the drop-in install needs root in `/etc/systemd/system/`.

---

## A2 — systemctl / systemd-run / journalctl call sites

| file:line | verb | owning path | boot-critical |
|---|---|---|---|
| `scripts/upgrade/adopt-unit.sh:568` | `systemctl daemon-reload` | adopt-unit | no |
| `scripts/upgrade/adopt-unit.sh:578` | `systemctl enable --now $UNIT` | adopt-unit | no |
| `scripts/upgrade/adopt-unit.sh:251,274` | **polkit gate — REFUSE exit 78** if no `ensemble-*.service` rule | adopt-unit | no |
| `scripts/stop-ensemble.sh:753,757,783,819` | `is-active` / `show -p MainPID` / `stop` / `kill` (escalation) | stop | no |
| `scripts/upgrade/lib.sh:7166` | `show -p MainPID` | promote prestop | no |
| `scripts/upgrade/lib.sh:8509,10744` | `show -p ControlGroup` | promote cgroup guard | **preflight** |
| `scripts/upgrade/lib.sh:8560,8565,9054,9464` | `stop` / `start` | promote hand-back | no |
| `scripts/upgrade/lib.sh:8899` | `reset-failed` | promote hand-back | no |
| `scripts/upgrade/lib.sh:9412,8951` | `is-active` | promote hand-back | no |
| `scripts/upgrade/lib.sh:13111,13346,13386` | probe read / `stop`+`start` **timer** | watchdog timer | no |
| `scripts/upgrade/boot_smoke.sh:385,389,426,441,447` | `systemctl --user show/stop/is-active` | staged boot smoke | **YES** |
| `scripts/upgrade/boot_smoke.sh:438-439` | **`systemd-run --user --collect --unit=… -p WorkingDirectory=…`** | staged boot smoke | **YES** |
| `daemon/tools/upgrade_journal.py:4876` | `subprocess.run(["systemctl", (--user), "show", unit, -p …])` | executor probe | no |
| `daemon/tools/upgrade_journal.py:5520,5529,5563` | `shutil.which("journalctl")` + bounded excerpt | journal capture | no |
| `daemon/tools/upgrade_journal.py:5927-5928` | `systemd-run --user --unit=… /bin/true` **and** system-bus variant | bus probe | no |
| `daemon/tools/upgrade_journal.py:6017-6092` | `build_service_argv` — the **executor cgroup** (`--unit=`, `--wait`, `--collect`, `--uid/--gid`, `--property=`) | promote executor | **YES** |
| `daemon/services/upgrade_journal_sweep.py:805,857` | `systemctl_bin` default `"systemctl"` | probe | no |
| `daemon/services/upgrade_journal_sweep.py:812` | `<pid>/cgroup` | probe | no |

**Bus split (load-bearing):** `boot_smoke.sh` uses the **user** manager (`--user`); the daemon's own units live in the **system** manager (`/etc/systemd/system`) — `systemctl --user` cannot see them. `loginctl` and `sd_notify`: **zero call sites** — which is exactly why `WatchdogSec` is deferred.

---

## A3 — Log retention / reclaim class

**There is no journald-retention code in the daemon or scripts. The absence is the finding.**

| file:line | what it measures | what it drives |
|---|---|---|
| `scripts/maintenance/disk_class_budget.py:287-300` | `journald-vacuum-keep-1GiB`: measured 4,664,066,048 B over `/var/log/journal` (2026-12-05); `journalctl --disk-usage` recorded 3.7 G (`:295`) | **Advisory only.** `guard="none — outside every fence class"` (`:291`); `needs="one-time step — set SystemMaxUse=1G in /etc/systemd/journald.conf and restart systemd-journald; until then the 1 GiB budget is NOT enforced"` (`:292`); `executability=NEEDS_ONE_TIME_STEP` |
| `docs/runbooks/ram-guard-and-unit-bounds.md:132-134` | live effective `MemoryMax/MemoryHigh/MemorySwapMax` | the "no cap" record |

No `--vacuum-size`/`--vacuum-time` anywhere; no `journald.conf` write in the repo. **Live-host context (today, from `.agents/maintenancer/RESULTS/evidence/journald-cap-20261208T035155Z/` — ⚠️ **OUT-OF-TREE**: that path is **NOT in this worktree** (`ls .agents/maintenancer/RESULTS/evidence/` = ENOENT); it is a live-host artefact and cannot be read from this tree):** journald was at **3.8 G** with the volume at **98 %**; `SystemMaxUse` was commented out; the maintenancer set `SystemMaxUse=1G` and restarted journald → 997 M, volume 97 %. That was a **host mutation, not a repo mechanism** — a `LogRetention` adapter has no in-repo home.

**D-class:** deployment closure = **YES** (`SystemMaxUse=` drop-in for journald, root, outside the daemon unit). Principle portable (every OS has a log-retention knob). Code closure = **YES**, a `LogRetention` adapter reading platform-native usage + a reclaim action; cost **LOW** (advisory-only today, no mutation path to port). Platform-only tooling: `journalctl --disk-usage`, `journald.conf`; macOS = `logrotate`/`newsysd`.
**BLAST RADIUS:** **journald config only — root on the host, no daemon unit, no daemon privilege.**

---

## A4 — The privileged /proc scan ("the D2 grant")

**The scan exists. The grant does not.**

**Scan** — `read_process_table()` at `scripts/maintenance/disk_reclaim_eligibility.py:1777-1865`: walks every numeric pid (`:1799`), reads `cmdline` (`:1811`), `cwd`+`exe` via `readlink` (`:1831-1834`), `stat` for start time (`:1848`→`:1875`). Also `scripts/upgrade/lib.sh:12044-12080` (`_retention_liveness_holder`: `cwd`, `exe`, `root`, `cmdline` — `root` is the repo's only `root` reader), `daemon/services/port_holder.py:87-101` (`fd/*` — the only fd-walker), `daemon/services/port_ownership.py:358-413`.

**Grant hunt — every avenue, with receipt:**

| Avenue | Result |
|---|---|
| root-run unit | **NONE** for /proc. The two `scripts/protection/*.service` oneshots have **no `User=`** ⇒ root-by-default, but they do **no /proc reads** (`ensemble-treecheck.service:11-13`, `ensemble-install-snapshot.service:11-13`) |
| `Delegate=` / `CapabilityBoundingSet=` / `AmbientCapabilities=` / `ProtectProc=` | **ABSENT** from all four unit files (grep exit 1) |
| setuid helper | **NONE** — the root surface is a non-setuid 755 wrapper (`scripts/protection/README.md:21-23`) |
| sudoers | **No sudoers file in the repo.** Two documented facts only: the *intended, scoped, NOT-installed* `nea ALL=(root) NOPASSWD: /usr/local/bin/ensemble-promote` (`scripts/protection/ensemble-promote:60`; `install-dir-protection-layer1-arm.md:243-246`), and the VM's blanket `NOPASSWD:ALL` (`docs/deployment.md:970`) — **corroborated by today's live host evidence**: `sudo -n -l` ⇒ `(ALL) NOPASSWD: ALL` for `nea` |
| polkit | **EXISTS but grants unit MANAGEMENT, not /proc**: `manage-units`+`manage-unit-files`+`reload-daemon` for regex `^ensemble-[0-9A-Za-z@._-]+\.service$`, group `ensemble-admins`, local subjects only (`systemd-adoption.md:423-441`) |
| Linux capability | **NONE anywhere** (no `Capability` line in any unit/conf) |

> ⚠️ **SUPERSEDED (closure pass).** The cwd figure in the paragraph below is the **raw lane-A text** and is **superseded**: the correct reading is **`224 of 283`** `/proc/*/cwd` links unreadable to `nea`, per the docstring at `scripts/maintenance/disk_reclaim_eligibility.py:1784-1787`. The raw text is preserved below for provenance.

**Under what privilege it runs today:** the ordinary service user. The kernel denies cross-uid `/proc/<pid>/{cwd,exe,fd,environ}` (REASONING — PTRACE_MODE_READ; the repo records the *consequence*): **233–239 of 259–283 cwd links unreadable to `nea`** (`disk_reclaim_eligibility.py:1784-1788`; `agents/giter/skills-template/worktree-reclaim.md:193,398`; `.agents/shared/planning/sonic-team/disk-auto-mgmt/HANDOFF.md:325`). The Close Gate therefore **refuses every non-keep tree** — *"NOTHING CLASSIFIES RETIRE ON THIS HOST TODAY (`retire=0`)"*.

> ⚠️ **SUPERSEDED IN PART (review round 3, residual 21).** The sentence below recommends
> that the helper emit a census file "into the file census seam". **That is CONFLATED:**
> `--census FILE` / `ENSEMBLE_WT_CENSUS` is the **OWNERSHIP axis (KV)**; the **LIVENESS**
> axis is the proc-shaped **`CensusSource`** snapshot consumed via `PROC_ROOT` / `--proc-root`
> (`scripts/maintenance/retire_stage_trees.sh:97,110`). **The raw lane-A text is preserved
> verbatim below for provenance; the seam map §4 B4 is authoritative.**

**Answer to the deployment-closure question: YES, and the container already exists twice** — `ensemble-treecheck.service` / `ensemble-install-snapshot.service` are armed root `Type=oneshot` units. A `ensemble-proc-census.service` of that exact shape emitting a **census file** fits the seams already in place: the injectable `proc_root` (`disk_reclaim_eligibility.py:1778`, `scripts/maintenance/retire_stage_trees.sh:97,110`, `lib.sh:12090 ENSEMBLE_RETENTION_PROC_ROOT`) and the **file** census seam (`--census FILE` / `$ENSEMBLE_WT_CENSUS`, `scripts/maintenance/retire_stage_trees.sh:96,109,282-293`). `CAP_SYS_PTRACE` is the minimal capability but also grants `ptrace()` — a materially larger surface than a plain read (REASONING; no in-repo precedent).

**D-class:** deployment closure = **YES** — new named one-shot helper unit, root, gated by the existing polkit pattern. Principle (a destructive reclaim must *prove* no live holder) is portable; the mechanism (procfs+ptrace) is not. Code closure = **NO new adapter** (the injectable seams suffice) — work is *wiring*; cost **LOW**. Platform-only tooling: procfs; macOS equivalent `ps -axo` + `lsof -a -p PID -d cwd` (the idiom already in `scripts/stop-ensemble.sh:489,498`).
**BLAST RADIUS:** privilege lands on a **NEW named one-shot helper unit**, **NOT** the daemon unit (`ensemble-daemon.service:103-121` stays `User=__USER__`, capability-free). Helper = read-only /proc enumeration → one file; never mutates; invocation gated by polkit + the `ensemble-promote` C1-hardening recipe (`:110-137`).

---

## A5 — Ownership/occupancy census + live holder/writer sampler

| file:line | /proc members | decision fed | when /proc absent |
|---|---|---|---|
| `disk_reclaim_eligibility.py:1777-1865` | `cmdline`, `cwd`, `exe`, `stat` | `OWNERSHIP_UNKNOWN` + `LIVENESS_UNKNOWN`; `visibility="partial"` (`:1859`) ⇒ `complete` False (`:435`) ⇒ **REFUSE** (`:1146-1151`) | `os.listdir` OSError → `ProcessTable(visibility="partial")` (`:1800-1801`) — **fail closed**; `PermissionError` on `cwd`/`exe` → `unreadable_cwd` (`:1837-1841`) |
| `scripts/maintenance/retire_stage_trees.sh:296-307` → core | same | `proc-census-partial(...)` + `unknown-held` refusal (`:344-365`) | OSError → `proc-census-unreadable:<Exc>` (`:302-303`) — **fail closed** |
| `scripts/upgrade/lib.sh:12044-12080` | `cwd`, `exe`, `root`, `cmdline` | live-holder ⇒ HOLD the release dir (`:12326-12333`) | proc root missing → **rc 2** (`:12046-12047`) ⇒ `retention_refuse reason=live-process-holding-release` — **fail closed**; but **per-link** readlink failure → `target=""` → skipped (`:12056-12057`) = a per-link blind spot **not** completeness-gated |
| `daemon/services/port_holder.py:87-101` | `fd/*` | listener-holder **attribution only** | `os.listdir` OSError ⇒ logs + `continue` (`:200-204`) — **fail open** (documented, `:9-12`) |
| `daemon/services/port_ownership.py:358-413` | `exe`, `cwd`, `cmdline`, `stat` | foreign-owner refusal (exit 78) **only on positive proof** (`:3-6`) | each reader → `"<unreadable>"` (`:361-362`) — **fail open** (degrade, never refuse) |
| `daemon/services/maintenance_task_verifiers.py:353-371` | `environ` | daemon-env resolution | OSError → None ⇒ `"daemon-env unresolvable"` (`:557`) — **fail closed** |
| `daemon/tools/proc_tools.py:721-760` | `environ` | agent-facing PID ownership | PermissionError/OSError → None — **fail open** (pinned `tests/tools/test_proc_tools.py:2184-2200`) |
| `daemon/services/bash_spawn_reaper.py:554-580` | `environ` | PID-recycle check | unreadable → None + WARNING (`:533-538`) — fail open |

**Aggregate posture:** the **destructive** seams are fail-closed; the **attribution** seams are fail-open by design. **"writer-present" does not exist as a product term** (0 hits) — the three real samplers are the occupancy census, the release-dir liveness probe, and the listener-holder sampler.

**KV census (`ENSEMBLE_WT_CENSUS`, `wt.active.*`/`wt.claim.*`):** read at `scripts/maintenance/retire_stage_trees.sh:96,109,282-293` (`read_census`: absent ⇒ `None,"no-census-source"`; unreadable ⇒ `census-unreadable:<Exc>`; non-dict ⇒ `census-not-a-json-object`) and consumed by `disk_reclaim_eligibility.py:1394,1234-1357`. Stored in `shared_context_metadata` (`daemon/repositories/shared_meta_kv/models.py:49`); written **only** by the agent-facing `shared_meta_kv` tool (`daemon/tools/shared_meta_kv_tools.py:49`). **No daemon-side reader of `wt.active.*`/`wt.claim.*` exists** (0 hits in `daemon/`+`tools/`) — the retire path reads a **file**, not the DB (`sonic-team/disk-auto-mgmt/HANDOFF.md:314-315`).

**PRIMARY or FALLBACK? NEITHER — they are ORTHOGONAL AXES, both fail-closed.** Axis 1 = liveness (`/proc`), Axis 2 = ownership (KV). A missing census ⇒ `OWNERSHIP_UNKNOWN` ⇒ refuse (`:1341-1357`); a partial /proc census ⇒ `LIVENESS_UNKNOWN` ⇒ refuse. **Closing the KV axis does not close the liveness axis.** Two independent unblocks, not alternatives.

**D-class:** census deployment = **YES, no privilege** — a DB-backed caller writes the `--census FILE` the path already consumes; **no new unit, no new account**. Code closure = **YES**, a `CensusSource` adapter (`rows()` + `complete`), cost **LOW** (~30-60 lines; the decision core is unchanged). Platform-only tooling: **NONE** for the KV axis (DB+JSON); the /proc axis is the platform-bound half.
**BLAST RADIUS:** census = **no privilege, no new unit** (existing DB credential). The /proc privileged half = new named one-shot helper unit (see A4).

---

## A6 — The RAM guard

**In the tree at `db0c61521` — CONFIRMED.** `daemon/services/ram_guard/` = 8 modules. But the *enforcement* is branch-only.

**(a) ACCOUNTING**
- Ceiling: unset ⇒ `max(64 MiB, 70 % of effective total)`, floored, never upper-clamped — `ceiling.py:196-199`, ratio `:45`, floor `:48`. Explicit ⇒ validated `[64, 65536]` MiB (`daemon/config.py:1278-1290`); **out-of-range aborts boot while ON**.
- Effective total = `min(MemTotal, cgroup_limit)` — `ceiling.py:171-193`.
- 3072 MiB fallback + exactly one WARN, never raises — `ceiling.py:51,226-235`.
- Resolved **once** at `RamGuard.__init__` — `guard.py:202-211`.
- **Host-memory source: `/proc/meminfo` → `MemTotal`** (`ceiling.py:72-92`) — **not** psutil, **not** `os.sysconf`, **not** `MemAvailable`. The branch **reverses** this to `MemAvailable` and says why (`platform/memory_info.py:8-10`: *"MemTotal … is the machine's WORST case"*).
- **NO fleet-wide aggregate budget exists** — every concurrent execution gets the *same* resolved ceiling (`guard.py:364`); the sum is unbounded. The branch's `daemon/services/ram_guard/budget.py` is the fix, and names the defect (`:8-14@fix/ram-guard-tool-level:70600d6ac`). `resource_limit_policy` is **empty by design** in v1 (`daemon/models/resource_monitor.py:41`).
- Kill decision: threshold `total >= ceiling` **inclusive** (`verdict.py:278-285`); PSS confirm from `smaps_rollup` on the **kill path only** (`tree_reader.py:454-467`); confirm is **fail-open** (`guard.py:799`); deadline is **post-hoc** (`:795-799`); **re-arm** = `max(prev, ceiling + min(shared_extra, 32 MiB))` with a **ratchet** (`verdict.py:291-305`, consts `:41,:45`); re-confirm governor needs **+128 MiB** growth (`verdict.py:308-320`); transient backoff 5 ticks (`guard.py:104`); grace 250 ms sliced at 25 ms (`ladder.py:40,481-504`).
- Exemptions: absent leader ⇒ **no record at all** (`guard.py:354-355`); unreadable leader ⇒ `refused:leader-unreadable`, measure-only (`:384-387`); PENDING_MAX=2 (`:96`); P0–P8 ladder (`ladder.py:199-526`).

**(b) ENFORCEMENT — in tree: NOTHING.** Zero `subprocess`, zero `systemd-run`, zero `MemoryMax`, zero `setrlimit`/`RLIMIT_` in the package. The daemon unit carries **no** cap. Kill delivery = **`os.killpg`**: SIGTERM `ladder.py:627` → grace `:640-641` → rescan `:644-646` → SIGKILL `:649`; `killpg(pgid, 0)` is a liveness probe (`:499`). **Not** a pid kill, **not** a cgroup kill. ⇒ *the documented three-layer protection has only its inner layer built* (`ram-guard-and-unit-bounds.md:177-180`).

**(c) THE PROVEN ESCAPE — the `timeout(1)`-setpgid hypothesis is NOT FOUND.** The documented/tested escape is **`setsid`**:
- Documented: `tree_reader.py:129-146` — `descendant_only_pids` are *"the `setsid` escapee shape: MEASURED but counted in `members_unreachable`, never in `members_killable`"*.
- Tested: `tests/tools/test_auto_kill_integration.py:1821-1831` (*"`killpg` cannot reach a setsid escapee"*), `:1837-1911` (`test_setsid_orphan_reaped_by_stamp_sweep`), `:1918-1970` (detach *during* the timeout).
- Closed **by the bash spawn reaper's env-stamp sweep, NOT by the RAM guard**.
- Branch analysis (`ram-guard-tool-level/investigation.md:260-297`): xdist workers use a plain `Popen` ⇒ they **do not** escape the group relation by themselves; the real escape is a `setsid`/nohup wrapper, or the parent dying (re-parent to init breaks the ppid closure).

**(d) THE DEPLOYMENT GRANT.** The in-tree grant is the pattern-restricted polkit rule (`systemd-adoption.md:423-441`), enforced as a 🔴 blocker by `adopt-unit.sh:247-277`. **`probe-ramguard*` does NOT match that regex** — the in-repo grant does not authorize it; the probe was authorized by something out-of-repo (branch `investigation.md:967` could not read `/etc/polkit-1/rules.d`). Branch probes proved: uid 1000 (not root) can mint a transient unit **with no polkit prompt**; the **user bus is unavailable** (must use the system bus); the payload defaults to **root** ⇒ `--uid/--gid` pinning mandatory; a 64 MiB cap against a 400 MiB allocation fired `oom-kill:constraint=CONSTRAINT_MEMCG` in **197 ms** with the host surviving; the direct sub-cgroup route is **denied** (root-owned 0755 cgroup dirs, empty `cgroup.subtree_control`).

**(e) PLATFORM-SPECIFIC CALLS.** The guard package imports **no** Linux-only module except `os`/`signal`/`sys` in `ladder.py` and `os` in `tree_reader.py`; **zero** `fcntl`/`resource`/`pwd`/`grp`/`psutil`/`subprocess`. The only `sys.platform` gate is `ladder.py:195-196` (`platform_supported`), shared by boot and registration so they cannot drift (`api.py:5546`).

**Branch `fix/ram-guard-tool-level` (DIVERGENT, not merged; 1 commit `70600d6ac`, merge-base `acafe86963`, 37 files +6012/−712) is the whole portability seam:**
- NEW `daemon/services/ram_guard/platform/` — `base.py` (**`MemoryInfo` + `MemoryEnforcer`**), `linux_cgroup.py` (sibling-transient-service), `linux_proc.py` (+`by_sid`), `linux_tracked.py`, `memory_info.py` (`MemAvailable`), `__init__.py` (`resolve_enforcer`). **All six are BRANCH-ONLY paths — `@fix/ram-guard-tool-level:70600d6ac`.**
- NEW `daemon/services/ram_guard/budget.py` (fleet/lane reservation ledger), `spawn.py` (`systemd-run` tripwire), `support.py`, `reasons.py` — **BRANCH-ONLY paths, `@fix/ram-guard-tool-level:70600d6ac`.**
- `platform/base.py:49-68@fix/ram-guard-tool-level:70600d6ac` states the portable principle verbatim: *"enforce WITHOUT privilege … The privilege required is a property of the DEPLOYMENT (an account, a group, a service identity), never of the code. The interface is what travels; the mechanism behind it is per-platform."* macOS = `RLIMIT_AS` by the parent; Windows = a Job Object owned by the creating process.
- **The branch has no macOS or Windows enforcer either** — `resolve_enforcer` REFUSES non-Linux (`platform/__init__.py:131-143@fix/ram-guard-tool-level:70600d6ac`). The seam interface exists; two of three platforms are unimplemented.

**D-class per sub-part:**
- (a) accounting — deployment **YES, no privilege** (the daemon's uid already reads those files); principle portable; code closure **YES**, `HostMemorySource`/`MemoryInfo` (the branch already defines it), cost **MEDIUM**; platform-only tooling `/proc/meminfo`, `/sys/fs/cgroup`. **BLAST: privilege NONE; the daemon unit itself.**
- (b) enforcement — deployment **YES**: a named one-shot transient **sibling** service with `--property=MemoryMax=`, `--uid/--gid` pinned; principle portable; code closure **YES**, `MemoryEnforcer`, cost **HIGH** (the wrapper must live *inside* the handle; the kill becomes a `force` **boolean**, not a signal; the reason vocabulary and envelope are pinned by exact-set tests). **BLAST: transient-unit authority on the system bus granted to the daemon's service account (never root); the payload pinned to the daemon's uid/gid; a NEW named one-shot unit, NOT the daemon unit — the daemon unit needs no `Delegate=`, no `MemoryMax=`, no edit (it is a generated artifact).**
- (c) escape — deployment **YES** (cgroup closes it completely); code closure **YES**, add `by_sid` + env-stamp + per-pid kill, cost **MEDIUM**. **BLAST: NONE for the /proc closure (daemon unit); the cgroup closure inherits (b).**
- (d) grant — deployment **YES**, and the shape is already in-tree (pattern-restricted polkit + `ensemble-admins` + `subject.local`); the gap is the **regex** (needs a `ens-ramguard-*.service` family); code closure **LOW-MEDIUM** (mostly policy; reuse `build_service_argv` rather than re-implement). **BLAST: `org.freedesktop.systemd1.manage-units` scoped to a named regex, granted to a local group; the daemon unit file stays unchanged and fenced.**
- (e) — deployment **YES**; code closure **MEDIUM** (the `sys.platform` gate is a single source of truth shared by boot + registration — it must not drift). **BLAST: NONE — all inside the daemon process.**

---

## A7 — Boot epoch / boot-recovery scope key

**HOW IT IS CAPTURED — and this is the correction that matters.** `daemon/services/boot_epoch.py:91-133`: `SELECT now()` (PG) / `SELECT CURRENT_TIMESTAMP` (SQLite) from the daemon's **own database** — `boot_epoch.py:106-110`. Stored as naive-UTC digits in a **process-global** `_boot_epoch` (`:67`); `None` = never captured, and every consumer then falls back to stricter pre-amnesty behaviour (`:42-45`, `:115-124`).

**CRITICAL DISTINCTION — does the epoch change on a DAEMON RESTART or only on a HOST BOOT?**
**It changes on EVERY DAEMON RESTART.** The source is a DB clock read at *daemon process start* — not `/proc/sys/kernel/random/boot_id`, not `$INVOCATION_ID`, not `/proc/uptime`, not a PID start time. Capture sites: `daemon/api.py:1197-1199` (lifespan, before any heartbeat writer) and `daemon/manager.py:1778-1783` (before the boot wipe). The docstring names it *"Process-wide daemon boot epoch"* (`:1`) and *"the FIRST successful capture wins (the epoch of a process is fixed at its boot)"* (`:99-100`).

**Consumers:** readiness `queue_freshness` (pre-epoch beats invisible, `:23-25`); StaleTaskRecovery — `find_cancellable_tasks`/`find_stale_running_tasks` clamp the stale clock to `max(beat, boot) < threshold` (`repository.py:6573`, `:5037`), and a daemon younger than the threshold short-circuits to no stale tasks; the auto-continue boot pass (`auto_continue_boot_pass.py:568-572` skips on `boot_epoch=None`); `mark_task_auto_continued(task_id, boot_epoch)` CAS-stamps `auto_continued_at` (`repository.py:2346-2400`); the boot-wipe preservation arms (`manager.py:1782-1826`, `:1949`); the restart min-uptime rail (`daemon/tools/upgrade_tools.py:1666-1681`).

**Is the "write-side heartbeat + bounded 20-min exemption; classifier class 1c" design in the tree or plan-only?**
**NOT IN THE TREE, and NOT IN ANY PLAN FILE I CAN FIND.** `git log --all -S 'class_1c'` ⇒ **empty**; `git log --all -S 'class 1c'` ⇒ **empty**; no `1c` in the classifier; the in-tree classes are **1a / 1b / 2 / 3** (`repository.py:64-81`, `auto_continue_boot_pass.py:1262-1263,1365-1367`). The nearest precursor **is** in-tree: the Δ3/D24 "OPTIONAL mitigation — extend `mark_task_auto_continued` to also stamp `last_heartbeat_at = :boot_epoch` in the same atomic UPDATE", currently a **SHOULD, deferred** (`auto-continue-running-after-restart/risk-register.md:26`; `decisions.md:244`), with a leader-ratified escalation flip-condition (*"if LIVE/E2E shows continued turns routinely exceed 10 min → R20 escalates to 🔴, heartbeat stamp becomes mandatory"*). The plan dir is `.agents/shared/planning/auto-continue-running-after-restart/`. The 2026-12-08 ruling itself exists only in project history — **no artifact file carries it**.

**Linux/systemd-specific assumption in that design:** **none.** The scope key is a **DB-clock timestamp**, so it is platform-neutral; the write-side heartbeat is a column write. This is the one seam in the whole map that is *already* portable.

**D-class:** deployment closure = **N/A — no privilege, no unit, no OS facility.** Principle portable. Code closure = **YES**, a `BootIdentity` adapter (if the epoch ever needs a host-boot source); cost **LOW**. Platform-only tooling: **none**.
**BLAST RADIUS: NONE — a DB read inside the daemon process; the daemon unit.**

---

## A8 — Platform-specific imports/calls, per module

| Pattern | Modules |
|---|---|
| `/proc` literals | **25 files** in `daemon/` — `ram_guard/ceiling.py:80`, `ram_guard/tree_reader.py:53,251`, `resource_monitor/proc_readers.py:171,305,630,698,762`, `resource_monitor/pid_registry.py:211,408`, `boot_subprocess_sweep.py:257,292,311`, `bash_spawn_reaper.py:284,314,556`, `port_holder.py:70,77,93,147`, `port_ownership.py:355,360,367,401`, `wedge_capture/sampler.py:152,343`, `maintenance_task_verifiers.py:199,234,356`, `proc_tools.py:733`, `bash.py:464,494`, `stdio_wrapper.py:148,163`, `service_spawner.py:296,413`, `vscode_server_manager.py:1261`, `upgrade_journal.py:6648`, `upgrade_journal_sweep.py:812`, `watcher_context_builder.py:94`, `models/resource_monitor.py`, `repositories/*` |
| `sys.platform` | **10 files** — `ram_guard/ladder.py:195` (the gate), `bash.py:461,491,735,827,1417`, `proc_tools.py:705…2256`, `bash_spawn_reaper.py:281…926`, `service_spawner.py:268…398`, `vscode_server_manager.py:54,299,1176,1260`, `upgrade_journal.py:5906,6791,6856,6910`, `resource_monitor/proc_readers.py:620`, `daemon/api.py:5546` |
| `os.killpg` / `os.getpgid` / `start_new_session` | **10 files** — `ram_guard/ladder.py:499,627,649`, `bash.py:736,822,833,841,852,1543`, `proc_tools.py:357,1581,1859`, `bash_spawn_reaper.py:736,760,789,829,881`, `stdio_wrapper.py:906`, `service_spawner.py:196,203`, `mcp/*` |
| `os.getuid`/`geteuid` | **2** — `port_ownership.py:142,157,565` (per-uid claims namespace — POSIX-portable), `upgrade_journal.py:6076-6077,6705` |
| `import fcntl` | **4** — `comment_edit.py:32`, `doc_write.py:26`, `inner_soul.py:92`, `retry_scheduler.py:6` (the file-locking layer — **not** the /proc seam) |
| `import resource` | **4** — `routers/resources.py:110`, `resource_monitor/proc_readers.py:52`, `wedge_capture/collector.py:57`, `resource_anomaly.py:1047` |
| `pwd` / `grp` | **0 files** |
| `signal.SIGKILL/SIGHUP/SIGUSR*` | **8 files** — `ram_guard/ladder.py:627,649`, `bash.py:736,852`, `proc_tools.py:1333…2259`, `bash_spawn_reaper.py:789`, `stdio_wrapper.py:906`, `boot_subprocess_sweep.py:577`, `vscode_server_manager.py:449,471`, `upgrade_journal_sweep.py:69` |
| `subprocess` → `systemctl`/`journalctl`/`ps`/`lsof`/`pgrep` | `upgrade_journal.py:4876,5520,6133`, `upgrade_journal_sweep.py:805,857`, `service_spawner.py:343,444`, `proc_tools.py:690,858,898`, `bash_spawn_reaper.py:329,406,499,610,642,1673`, `vscode_server_manager.py:1273`, `upgrade_journal.py:5927-5928` (`systemd-run`), `scripts/stop-ensemble.sh:479-552` (`pgrep`/`ps`/`lsof`) |
| `uname -s` dispatch (the house's existing cross-platform idiom) | `scripts/upgrade/lib.sh:524,961,4362,7296,7513,9384,10051,10174,10561,12230`; `stat -c`↔`stat -f` in `pointer-alias-repair.sh:77,85,112`, `executor_family.sh:623-632` |

**Notable:** `scripts/stop-ensemble.sh` reads **no /proc at all** — deliberately `pgrep`/`ps`/`lsof` (header `:731`: avoids "/proc or /run/systemd reads on ANY platform"). `scripts/install-dir-guard.sh` reads **no /proc**. `disk_reclaim_eligibility.py` has **zero** platform-specific imports — the purest module in the seam.

---

## Hypothesis corrections

1. **`ensemble-main.service` is a GENERATED artifact**, not a repo file — the repo holds a *template* (`scripts/systemd/ensemble-daemon.service`) + a generator (`adopt-unit.sh`). The unit is mode 600 root; `systemctl show` is the only unprivileged read.
2. **`OOMPolicy=` / `MemoryMax=` / `MemoryHigh=` / `MemoryAccounting=` / `Delegate=` are all ABSENT** — the hypothesis read them as present. Live effective values are `infinity`.
3. **`journalctl` is NOT a log-retention reclaim class** — there is **no** reclaim code at all; only an advisory budget entry (`disk_class_budget.py:287-300`) whose `needs` says the 1 GiB cap is **not enforced**.
4. **There is no privileged /proc scan and no "D2 grant" in the tree.** No sudoers file, no setuid helper, no capability, no root unit doing /proc. The scan runs as the ordinary service user and is **blind to root-owned processes** (233–239 of 259–283 links unreadable). The polkit rule grants *unit management*, not /proc. → The "D2 grant" is a live *commission* (a leader lane is building it right now: `ensemble-proc-census`-style, one named one-shot helper unit, one capability), not an existing artifact.
5. **The RAM guard IS in the tree** at `db0c61521` (8 modules) — the hypothesis allowed branch-only. But **enforcement** (cgroup/`MemoryMax`/`systemd-run`) is **branch-only** (`fix/ram-guard-tool-level`), and **no fleet/aggregate budget exists in tree at all**.
6. **The `timeout(1)`-setpgid escape is NOT documented or tested anywhere.** The documented+tested escape is **`setsid`** (`tree_reader.py:129-146`; `test_auto_kill_integration.py:1837-1970`), and it is closed by the **bash spawn reaper's env-stamp sweep**, not by the RAM guard. (A *closely related* case exists: detach *during* the timeout.)
7. **The `CONSTRAINT_MEMCG` / `probe-ramguard*` proof is branch-only.** The kernel proof (`oom-kill:constraint=CONSTRAINT_MEMCG`, 64 M cap vs 400 MiB alloc, 197 ms, host survived) lives in `ram-guard-tool-level/investigation.md:551-571`, not in tree. `probe-ramguard*` also does **not** match the in-repo polkit regex `^ensemble-[0-9A-Za-z@._-]+\.service$`.
8. **`boot_epoch` is NOT a host-boot identity** — it is a DB-clock timestamp captured at **daemon process start**, so it changes on **every daemon restart**. The hypothesis's "host boot only" framing is wrong; the practical consequence is that a *restart*-relative scope key already works without any Linux-specific assumption.
9. **The "class 1c / write-side heartbeat / 20-min exemption" design is not in the tree and not in any plan file** — only the precursor Δ3 mitigation exists (a SHOULD, deferred, with a flip-condition). The in-tree classifier has 1a/1b/2/3.
10. **`macOS deployment artifacts DO exist** — the hypothesis allowed "maybe a doc"; in fact there is a **canonical deployment guide** (`docs/deployment.md`), **two launchd plists**, a watchdog agent, a Makefile path, four rehearsals, and a real production incident. The macOS row is a **live** deployment, not a sketch.
11. **The `lib.sh:346-347` "60 s boot grace" pointer is wrong** — `lib.sh:346-347` is `GRACE_EXTENSION_CAP_S`; the 60 s boot grace is `BOOT_GRACE_S` at **`lib.sh:365-366`**. The daemon-side boot-warm window is `READINESS_BOOT_WARM_WINDOW_S=120.0` (`daemon/constants.py:228`).
12. **`RAM_GUARD_POLL_INTERVAL_MS` default is 1000 ms, not 200** — the plan docs (and the hypothesis's inherited CHANGELOG wording) are stale; `daemon/config.py:1303-1306` is authoritative (`CHANGELOG.md:673` records the move).
13. **P3 is not "unprovided."** There is no `OOMPolicy=` directive, but `Restart=on-failure` covers an `oom-kill` failure result — and the 6 recorded OOM deaths are *sequential with different PIDs*, i.e. the unit demonstrably restarted each time.

---

## Could not determine

1. **Which polkit rule authorized the `probe-ramguard*` probe** — `/etc/polkit-1/rules.d` was unreadable to an unprivileged observer; the in-repo rule does not match the probe's unit name.
2. **Whether the transient-unit authorization is persistent** across reboot / session change / polkit change (explicitly unproven on the branch).
3. **Whether the host's `NOPASSWD:ALL` for `nea` is intended or a drift** — corroborated live today (`sudo -n -l`), but its provenance is out-of-repo.
4. **The `MemoryOOMGroup=` atomic-group-kill guarantee** — unsupported by this systemd 255.4 build, so untestable.
5. **The per-call overhead of the transient-SERVICE path** (only the scope path was timed, ~43 ms).
6. **Which mechanism produced the Dec-7 OOM population** — a `setsid` wrapper, an unregistered spawn path, and a restart orphan are all consistent.
7. **The live unit's current `MemoryMax`** — the runbook records `infinity` as of 2026-11-11; I ran no `systemctl`.
8. **Whether `wt.active.*`/`wt.claim.*` DB rows are bridged to the census file** — the bridge does not exist in-repo.
9. **The exact owner of the 2026-12-08 class-1c ruling** — it exists only in project history; no plan file, no ref, no commit.
10. **Whether the branch's macOS/Windows enforcers are planned or aspirational** — `base.py:61-64` names them, `platform/__init__.py:131-143` refuses them.

---

## Open questions (for the owner)

1. **Should the RAM-guard portability seam (`fix/ram-guard-tool-level`, 1 unmerged commit, +6012/−712) be promoted as the seam-map's reference implementation?** It already names `MemoryInfo`/`MemoryEnforcer` and states *"enforce WITHOUT privilege … the privilege required is a property of the DEPLOYMENT, never of the code."* If yes, the seam map should cite it rather than re-derive the interfaces — but its receipts are branch-relative and must be re-stamped after a rebase onto `db0c61521`.
2. **Is P3 (OOM-restart) in scope for the stability contract, given it works only *incidentally* via `Restart=on-failure` and there is no memory cap on the unit?** A `MemoryMax=`/`OOMPolicy=` drop-in on `ensemble-main.service` is config-only — but the runbook's own arithmetic says **no cap is feasible on this host at any `C`, any `R`** (`ram-guard-and-unit-bounds.md:238-239`). So the honest answer may be "P3 is a *cap* problem, not a *restart* problem."
3. **Does the stability contract want a P1 *watchdog* (which does not exist on Linux, and on macOS exists but is notify-only), or is "readiness probes + boot sweeps" accepted as the absence-detector?** This decides whether `sd_notify`/`WatchdogSec` (code + unit) is in the portability lane's scope at all.
(Leader decisions D1–D4 above answer these — apply them.)
<!-- LANE-A-END -->

---

## Lane C — paths / temp / global platform-fork census / portable core / deps / Go

<!-- LANE-C-BEGIN -->
# Platform Portability Seam Inventory — agents-ensemble
**Tree:** `/home/nea/ensemble-src-wt-portability-seam-map` @ `db0c61521dd5e889d5449f7710cd5fb3ff1adc0a` = tag `v0.32.39` = `origin/latest`. Branch `planning/portability-seam-map`, porcelain clean (0).
**Method:** 6 read-only worker lanes + independent recompute + ~30 spot-checks. Nothing modified; one worker wrote scratch files under /tmp (outside the repo).
**Legend:** 🟢 confirmed (≥2 independent sources) · 🟡 likely (single source) · 🔴 uncertain/undetermined.

## Headline
**The hypothesis is half right, and the half that is wrong is the half that matters.** The daemon's *logic* is genuinely OS-agnostic — but the *house* (deployment, process containment, service manager, release tooling) is Linux-bound, and the portability-relevant surface is **not** where the hypothesis points at it.
| Claim | Verdict |
|---|---|
| "daemon logic is OS-agnostic Python" | 🟢 Confirmed for the core (0 hits in claim path, boot pass, Memoir, POK, compaction). 🟡 2 latent defects + a Postgres-dialect seam that is NOT an OS seam. |
| "/home/nea hard-codes" | 🔴 Materially overstated. 4128 lines / 1044 files — but only 121 lines / 29 files are production-path and daemon/ functional hits = 0 (6 lines, all comments). |
| "/tmp literals" | 🟡 Right answer, wrong reason. Only 7 daemon files contain a literal /tmp and one is a runtime write — but tempfile.gettempdir() puts /tmp on the runtime write path in 13 daemon modules. The literal census UNDERCOUNTS. |
| "mcps_client is already cross-platform" | 🔴 Unproven and macOS-leaning. Source not in this repo; no goreleaser, no GOOS matrix, no release notes naming darwin/windows anywhere. |
| "the MCP/llmproxy side is Go" | 🟡 Correct only about the side. This repo contains zero .go files; the daemon never execs mcps_client — the Remote Hand dials IN over WebSocket. |

## C1 — Path semantics
### C1.1 /home/nea census (two independent methods)
| Area | Files | Lines | Classification | Receipts |
|---|---:|---:|---|---|
| .agents/shared/planning/ | 738 | 3183 | plan/artifact (not enumerated) | — |
| .agents/ (rest) | 128 | 403 | tracking/RESULTS | .agents/tester/PACKS.md; .agents/tester/RESULTS/sonic-preflight-f1-bridge-wavec/instruments/wavec_registered_packs.sh |
| tests/ | 93 | ~93 | test | tests/fakes/f1_premark_helper.py:12 |
| test/ (packs) | 36 | 36+ | test — host-pinned pack paths | test/packs/credential_literal_scan_test.sh:58 (/home/nea/ensemble-src/.venv/bin/python); test/packs/compaction_unit_test.sh:33 (PATH="/home/nea/.local/bin:…") |
| scripts/ | 16 | 69 | shell + ~20 functional lines | scripts/maintenance/disk_sweep_fence.sh:657-660; scripts/protection/ensemble-promote:83-84; scripts/upgrade/lib.sh:7408 |
| docs/ | 15 | 15+ | docs | docs/deployment.md:485 |
| agents/ (runtime skill/prompt artifacts) | 6 | 42 | RUNTIME BEHAVIOUR CONFIG | agents/giter/skills-template/worktree-reclaim.md:26 hits; agents/ari/skills-template/resource-threshold-response.md:31,39,110,117; agents/maintenancer/skills-template/lane-disk-sweep.md |
| daemon/ | 5 | 6 | comments/docstrings only — ZERO functional | daemon/plugin_subsystem/opendesign/compose_brief.py:11; .../lint.py:11; .../sync_runner.py:988; daemon/services/live_views/assets/mermaid/PROVENANCE.md:13; daemon/tools/upgrade_tools.py:371-372 |
| tools/ | 2 | 4 | docstring — portability-positive ("no host-specific default for portability") | tools/vendor/od_vendor.py:38,44-46,347-349 |
| plugins/, frontend/, RESULTS/, CHANGELOG.md | 6 | ~20 | manifest / test fixture / prose | plugins/opendesign/MANIFEST.yaml:222; frontend/e2e/snapshots-v2-gate.spec.ts:114 |
Production-path count: files=29 lines=121 across daemon scripts tools agents launcher.sh dev.sh Makefile ensemble.spec start.sh — 2.9% of the mass. The remaining 97% is docs/plans/tests.
The one genuinely hard-coded host path in the whole tree: scripts/protection/ensemble-promote:83-84 — INSTALL_DIR="/home/nea/agents-ensemble", DEV_LANE="/home/nea/ensemble-src/scripts/upgrade"; plus scripts/maintenance/disk_inflight_detector.py:612 (DEFAULT_PATH="/home/nea"), scripts/upgrade/pointer-alias-repair.sh:10, scripts/protection/ensemble-install-snapshot.sh:50-51 (SNAP_ROOT=/home/nea/.install-snapshots), scripts/protection/ensemble-layer1-unit-drop-in.candidate.conf:29 (Environment=HOME=/home/nea/agents-ensemble).

### C1.2 Where every runtime root is resolved
| Root | Resolver | Env override | Default | Home-derived? |
|---|---|---|---|---|
| INSTALL DIR (launcher) | launcher.sh:163-195 resolve_install_dir() | ENSEMBLE_INSTALL_DIR | script's own symlink-resolved dir | No |
| INSTALL DIR (upgrade shell) | scripts/upgrade/lib.sh:989-1031 | INSTALL_DIR, UP_TARGET | $HOME/<name> (lib.sh:1030) | Yes |
| INSTALL DIR (daemon tools) | daemon/tools/upgrade_tools.py:394,407-440 | ENSEMBLE_SELF_ENV, INSTALL_DIR | canonical names ("agents-ensemble","agents-ensemble-demo") :376; frozen → exe.parent.parent.parent :496-510 | Yes (Path.home()) |
| agents/ definitions | daemon/loader.py:445-449 (also manager.py:5483-5488, routers/agents.py:20-22, registry.py:1584) | — | __file__/exe-relative | No |
| DATA DIR | daemon/api.py:947-951 | ENSEMBLE_DATA_DIR > DATA_DIR | ./data (CWD-relative) | No |
| CONFIG | daemon/config.py:9570 | ENSEMBLE_CONFIG | ./config.yaml (CWD-relative) | No |
| ensemble.json | daemon/ensemble_config.py:55-69 | inherits DATA DIR | <data_dir>/ensemble.json | No |
| SQLite DBs | daemon/ensemble_config.py:33-36 | PERSISTENCE_DB_PATH (config.py:1337) | ./data/instances.db, ./data/checkpoints.db | No |
| Logs | daemon/logging_setup.py:81 | DAEMON_LOG_DIR | ./data/logs | No |
| RELEASES root / journal | daemon/tools/upgrade_journal.py:509-511; scripts/upgrade/lib.sh:1547 journal_path() | INSTALL_DIR | <install>/releases/state.json | Indirectly |
| current pointer | scripts/upgrade/lib.sh:7308-7315 | — | releases/<ver> (relative symlink) | No |
| ARCHIVE root | 🔴 NO RESOLVER — none (RECLAIM_ARCHIVE/ARCHIVE_ROOT = 0 hits repo-wide) | 🔴 none | literal /home/nea/reclaim-archive at scripts/maintenance/disk_sweep_fence.sh:657-660 | No |
| metrics textfile dir | daemon/config.py:917-921 | yaml | literal $INSTALL_DIR token (resolved by the exporter) | No |
Structural finding: every runtime root resolves env override → CWD/script-location default. There is NO Path.home() default in the core config chain — portability rests on CWD DISCIPLINE (launcher.sh:6102 cd $INSTALL_DIR; dev.sh:13-16 cd SCRIPT_DIR). Makefile:11-16,22 keeps INSTALL_DIR EMPTY BY DEFAULT ("INERT BY DEFAULT, incident 2026-11-09") and refuses rather than guess — a portability-positive precedent.

### C1.3 HOME-derived expansion inventory
~30 real sites (expanduser 27 lines, Path.home() 10; ≈21 daemon / 9 scripts). Per file: daemon/tools/filesystem.py ×7 (:255,550,618,635,701,939,1031 — tool-arg ~ expansion), workspace_guard.py ×3, image_tools.py ×2, upgrade_tools.py ×2 (:394), vscode_server_manager.py ×2 (:752 ~/.local/bin/code-server), project.py / wedge_capture/config.py / maintenance_task_verifiers.py / upgrade_journal.py / metrics_query/wiring/vocab.py ×1; scripts: disk_inflight_detector.py:1831 (~/.local/state XDG fallback), upgrade/ledger_check.py:109,133, upgrade/journal_splice.py:209,1273,1278.

### C1.4 Other absolute-home assumptions
| Pattern | Verdict | Receipts |
|---|---|---|
| /root | 🟢 comments only | daemon/tools/upgrade_journal.py:5997; scripts/upgrade/lib.sh:12059 |
| /Users/ | 🟢 macOS-aware production code + 🔴 one foreign-user hard-code | scripts/install-dir-guard.sh:554 (dscl … /Users/$SUDO_USER NFSHomeDirectory); 🔴 scripts/e2e_pause_resume_test.py:84 (cwd="/Users/nguyenminhkha/All/Code/…") |
| C:\ | 🟡 docstring only, NO Windows resolver exists | daemon/tools/filesystem.py:177 |
| /opt/ensemble | 🟢 production script logic — "Stage-1 Mac relocation target" | scripts/install-dir-guard.sh:106,644,777 |
| /opt/homebrew | 🟢 production macOS node discovery | launcher.sh:474 |
| /home/<other-user> | 🟢 portable fallback chain | scripts/install-dir-guard.sh:141,544,557 (getent → dscl → /home/$SUDO_USER) |

## C2 — Temp semantics
### C2.1 Literal /tmp — files with ≥1 hit
.agents 330 · tests 310 · test 127 · scripts 19 · frontend 19 · docs 10 · legacy 8 · daemon 7 · agents 6 · tools 4 · spike 2 · conftest.py 1 · RESULTS 1 · Makefile 1 · CHANGELOG.md 1 · .gitignore 1.
Every daemon/ non-test /tmp site (7 files): daemon/services/port_ownership.py:20,131,142 (THE ONLY RUNTIME WRITE) · daemon/plugin_subsystem/opendesign/generate.py:626 · daemon/tools/_systemctl_guard.py:101 · daemon/tools/_truncate.py:186 · daemon/tools/bash.py:806,1949 · daemon/tools/filesystem.py:204,1254-1259 · daemon/tools/image_tools.py:655 — the last six are docstrings/examples.

### C2.2 /tmp IS on the runtime write path — via tempfile (13 daemon modules)
daemon/services/context_tools.py:36 + daemon/tools/knowledge_tools.py:537,625 → <gettempdir()>/ensemble/context/<key> (durable artifacts, NO TTL/cleanup) · daemon/tools/bash.py:1428-1440 (stdin/stdout/stderr tmpfiles; cleaned in finally :1936-1940) · daemon/tools/proc_tools.py:1122 (log spill; cleaned + boot sweep :1035) · services/vscode_server_manager.py:887,1211 · plugin_subsystem/sync_runner.py:1524,1700 · services/workspace_guard.py:135,143-144 · tools/inner_soul.py:517 · tools/doc_write.py:209 · tools/comment_edit.py:207 · tools/view_write.py:486 · routers/workspace.py:280 · services/skill_deactivation.py:670.
mktemp: 0 in daemon/; 12 shell scripts (mostly trap … EXIT cleanup).
The one true POSIX-absolute runtime write: daemon/services/port_ownership.py:142 → Path(f"/tmp/ensemble-port-claims-{os.getuid()}") — precedence ENSEMBLE_PORT_CLAIMS_DIR (:135-137) → XDG_RUNTIME_DIR (:138-141) → /tmp/… (:142). TWO SEAMS IN ONE LINE: a POSIX path AND os.getuid() (absent on Windows → AttributeError).

### C2.3 /tmp/shakedown-fleet-* — a TEST-FIXTURE leak, not a daemon seam
Mint: tests/unit/test_instance_read_shakedown_defects.py:788 (tempfile.mkdtemp(prefix="shakedown-fleet-")). Consumer: the fleet_db fixture. Cleanup: 🟢 exists at :795-804 (engine.dispose() then loud shutil.rmtree in finally); the CHANGELOG records the base had NO teardown; the merged tree fixed it. Backstop: scripts/maintenance/disk_class_budget.py class shakedown-fleet-tmp (925 dirs / 1.76 GB measured); enumerated in agents/giter/skills-template/worktree-reclaim.md + agents/maintenancer/skills-template/lane-disk-sweep.md; sampled among 15 leak families by tests/unit/test_fixture_tempdir_teardown_gate.py. Verdict: harness seam.

> ⚠️ **CLASS-1 RECONCILIATION (closure pass).** Two different measurements of the `shakedown-fleet-tmp` class exist; **both are retained and labelled with source + date**:
> (a) **the map — 973 dirs / 1,851,035,648 B — FRONT-DOOR measurement, 2026-12-08** (seam map §4 B5 / §8.4; POK `disk-churn-03-stage-worktree-per-release`);
> (b) **this inventory — 925 dirs / 1.76 GB — lane C's EARLIER census** (the figure in the paragraph above).
> They are **two readings at different times, not a contradiction** — and neither is presented as the other.

### C2.4 ENSEMBLE_PYTEST_SCRATCH_ROOT — a TEST-HARNESS seam
Read: root conftest.py:57-59 (SCRATCH_ROOT_ENV) and conftest.py:88-93 (_scratch_root()) — os.environ.get(SCRATCH_ROOT_ENV) else <conftest dir>/.pytest-scratch. 🔴 HYPOTHESIS CORRECTION: tests/conftest.py does NOT read it (0 hits) — the cited tests/conftest.py:50 is wrong. Threaded into config.option.basetemp only when no explicit --basetemp/PYTEST_ADDOPTS (root conftest.py ~:132-177); .session-pid planted; on failure the pin is reverted so pytest falls back to /tmp/pytest-of-<user>/pytest-N numbered roots (the leak class). Mirror: scripts/pytest_basetemp_proof.sh:430.

### C2.5 Path-containment checks (macOS /tmp→/private/tmp + Windows case trap)
| Site | Expression | Root resolved? | Candidate resolved? | Kind |
|---|---|---|---|---|
| daemon/services/live_views.py:1334-1335 _resolve_under_root | root.resolve() → (root/rel).resolve() → candidate.relative_to(root) | yes | yes | component-aware ✅ |
| daemon/tools/view_write.py:437-438 | same pattern | yes | yes | component-aware ✅ |
| daemon/tools/access_memory.py:210 🔴 | str(filepath).startswith(str(memories_dir.resolve())) — NO trailing separator | yes | yes | PREFIX-STRING — UNSAFE (/memories-other passes a /memories root) |
| daemon/tools/doc_write.py:147-149, daemon/tools/comment_edit.py:153 | os.path.commonpath([target_abs, workdir_abs]) == workdir_abs | yes | yes | component-aware ✅ |
| daemon/tools/wedge_capture.py:247-248 | resolved_root not in capture_dir.parents | yes | yes | component-aware ✅ |
| daemon/tools/system_log_tools.py:165,202 | resolved.relative_to(log_dir) + dir_fd/O_NOFOLLOW TOCTOU defence :239-249 | yes | yes | component-aware ✅ |
| daemon/tools/prompt_artifacts.py:223-233 | normcase(resolve(strict=False)) + relative_to | yes | yes | component-aware + normcase ✅ |
| daemon/services/workspace_guard.py:120-144 | normcase(resolve()) + relative_to; temp allowlist resolves /tmp, /private/tmp, /var/tmp (:136-138) | yes | yes | component-aware + normcase + macOS-aware ✅✅ |
| daemon/services/maintenance_task_verifiers.py:309-310 | realpath(argv0) vs install_root + os.sep | realpath | realpath | prefix+sep, Linux-only derivation |
| daemon/services/project_skill_source/manifest.py:197 | expected_real.startswith(expected_prefix + os.sep) | realpath | realpath | prefix+sep |
| daemon/routers/maintenance_reports.py:200-201 | candidate_real.startswith(root_real + os.sep) | realpath | realpath | prefix+sep |
| scripts/maintenance/disk_reclaim_eligibility.py:843 | component-wise c.startswith(p + "/") | n/a | n/a | component-aware ✅ |
Key: os.path.normcase is used in EXACTLY 2 modules (workspace_guard.py:124-125, prompt_artifacts.py:232-233) — and those two already carry the macOS /private/tmp allowance. The house ALREADY OWNS a macOS/Windows-aware containment helper (_normed_contains, landed under feature/windows-path-fix, 2026-05-16 — .agents/tester/LESSONS/windows-path-testing.md); the gap is ADOPTION, NOT INVENTION.

### C2.6 The "two-dot-separated settings/env conventions" — confirmed, with one correction
| Piece | Finding | Receipt |
|---|---|---|
| Managed dotted keys | MANAGED_KEYS: dict[str, ManagedKeySpec]; ManagedKeySpec class | daemon/services/settings_service.py:253, :139 |
| 🔴 dotted → env mapping | NOT DERIVED. Each spec declares its OWN env_var explicitly (env_var="LIMITS_WORKER_POOL_SIZE" at :287; "" for DB-only keys :816,835,852) — the hypothesis that limits.worker_pool_size ↔ LIMITS_WORKER_POOL_SIZE is CONVENTIONAL, MANUAL | daemon/services/settings_service.py:287 |
| Override resolution | tiered: yaml → os.environ.get(spec.env_var) (Tier 2) → live DB row (Tier 1) | daemon/services/settings_service.py:1100-1150 (env read :1132) |
| ${VAR:-default} idiom | 🟢 IN PYTHON, regex r'\$\{([^}:]+)(?::-([^}]*))?\}' | daemon/config.py:66-67 substitute_env_vars |
| os.environ override block | 🟡 hypothesis line OFF BY ~50; daemon/config.py is 10,590 lines | daemon/config.py:8756 _resolve_proactive_enabled (env reads ≈:8794-8810) |
| POSIX env semantics | .env parsing is IN SHELL, not Python: line-by-line, strips "export ", validates ^[A-Za-z_][A-Za-z0-9_]*$, strips one quote layer, then export "$key=$value" | launcher.sh:213 load_env_file() |
| | Python config uses pydantic-settings with env_prefix= and NO env_file= — .env never reaches Python directly | daemon/config.py (no env_file= in any SettingsConfigDict) |
| | shlex.split only for a build command | daemon/services/build_system_detector.py:51 |
| MCP config heals quote-leaking values | a quote-leaking shell `.env` loader (`export $(cat .env \| xargs)`) leaks the wrapping quotes into `os.environ`, and a poisoned value persisted to `mcp_servers` carries literal `"` — a quoted URL is scheme-less to httpx, killing the MCP transport's task group and surfacing as `McpError: Connection closed`. The MCP config layer strips **ONE** layer of matching wrapping quotes (URL + header values) so an already-persisted poisoned row heals at session-creation time — no operator DB surgery | daemon/mcp/config.py:67-101 |

### C2.7 File locking + atomic writes
POSIX-only (fcntl) — 4 daemon sites + 1 harness: daemon/tools/doc_write.py:176 · daemon/tools/comment_edit.py:179 · daemon/tools/inner_soul.py:491 · daemon/services/retry_scheduler.py:45 — all fcntl.flock(fd, LOCK_EX|LOCK_NB) with LOCK_UN release; plus root conftest.py:269 (.sweep.lock) and shell fd-9 guards (scripts/upgrade/boot_smoke.sh:231, scripts/protection/ensemble-install-snapshot.sh:64). NO third-party lock lib (portalocker/filelock/fasteners = 0). lockf unused.
Portable atomic-write idiom (write-tmp → fsync → os.replace): context_tools.py:66 · doc_write.py:218 · comment_edit.py:216 · view_write.py:494 · inner_soul.py:522 · skill_deactivation.py:681 · vscode_server_manager.py:1224 · ensemble_config.py:106 · port_ownership.py:708,790 · tmp_image_store.py:406 · sync_runner.py:1637,1639,1652,1706 · routers/workspace.py:289 · upgrade_journal.py:1236 · scripts/upgrade/journal_splice.py:708 + more.
Flags: O_NOFOLLOW — routers/live_views.py:505,642, tools/system_log_tools.py:239-249, services/project_skill_source/service.py:1061 (getattr(os,"O_NOFOLLOW",0)). O_DIRECTORY — system_log_tools.py:239. O_EXCL (portable) — tools/filesystem.py:1837,1934, tmp_image_store.py:369, port_ownership.py:588, upgrade_journal.py:1034. O_CLOEXEC — NEVER used explicitly.
DB-level locking (portable across dialects, PG-specific semantics): pg_advisory_xact_lock — repositories/prompt_assent/repository.py:320, prompt_version/repository.py:1010,2017. with_for_update — instance/repository.py:2090,2229,3575,3797, project/repository.py:1824,1938, source/repository.py:412,786,841,873,1115, task/repository.py:3225, pok/repository.py:505, dead_letter_service.py:122,260,405,412; skip_locked=True at auth_session/repository.py:390.

## C3 — Global platform-fork census of daemon/ (tests excluded)
Set: 818 non-test .py files, 628,405 LOC (daemon/tests/ 5 files / 585 LOC excluded; daemon/_archived/event_bus.py included, 0 hits).
| # | Family | Hits | Files | Representative receipts |
|---:|---|---:|---|---|
| 1 | fcntl/resource/pwd/grp/termios/pty/readline | 6 | 6 | services/retry_scheduler.py:6, tools/comment_edit.py:32, tools/doc_write.py:26, tools/inner_soul.py:92, services/resource_monitor/proc_readers.py:52 (GUARDED try/except → _resource_mod=None, use-site :575-577), services/wedge_capture/collector.py:57 (UNGUARDED bare import) |
| 2 | os.getuid/geteuid/getgid/getegid/setsid/setpgid/killpg/fork/setpgrp/getpgid/getsid | 41 | 10 | mcp/stdio_wrapper.py:906 killpg(getpgid(pid), SIGKILL); services/bash_spawn_reaper.py:789; services/port_ownership.py:142 os.getuid(); tools/upgrade_journal.py:6076 os.geteuid() |
| 3 | signal.SIGKILL/SIGHUP/SIGUSR1/SIGUSR2/SIGCHLD/SIGSTOP/SIGCONT/SIGQUIT | 22 | 8 | mcp/stdio_wrapper.py:906; services/bash_spawn_reaper.py:789; services/boot_subprocess_sweep.py:577; tools/proc_tools.py:1333 |
| 4 | sys.platform/platform.system/os.name/platform.machine/os.uname | 67 | 12 | api.py:5547; services/bash_spawn_reaper.py:281,309; tools/system.py ×4 |
| 5 | /proc/ /sys/ /dev/shm /tmp/ /run/ /etc/ | 170 | 39 | services/bash_spawn_reaper.py:284,314; services/maintenance_task_verifiers.py:199; services/ram_guard/guard.py:184 Path("/sys/fs/cgroup"); services/ram_guard/tree_reader.py:166,199,252 |
| 6 | subprocess naming bash/sh/systemctl/journalctl/lsof/ps/du/stat/find/timeout/pgrep/pkill/kill/fuser/readlink/realpath | 10 filtered / 51 calls | 4 | services/bash_spawn_reaper.py:328,405,498,609,641,1672 (ps ×6); 🟡 tools/bash.py:740 taskkill — WINDOWS, outside the named list |
| 7 | os.symlink/readlink/link | 15 | 7 | services/port_holder.py:70; services/port_ownership.py:360; tools/upgrade_tools.py:892,5421; util/tz.py:93 |
| 8 | O_NOFOLLOW/O_DIRECTORY/O_CLOEXEC | 23 | 3 | routers/live_views.py:505; tools/system_log_tools.py:239,247 |
| 9 | os.replace/os.rename | 28 | 17 | services/context_tools.py:66; tools/view_write.py:494 |
| 10 | select.poll/epoll | 0 | 0 | — |
| 11 | socket.AF_UNIX | 0 | 0 | — |
| 12 | resource.getrlimit/setrlimit/RLIMIT_ | 0 | 0 | — (the import resource sites use getrusage only) |
| 13 | multiprocessing./set_start_method/get_context | 0 | 0 | — (comment only: services/bind_retry.py:420) |
| 14 | os.exec*/os.fork | 1 (comment) | 1 | services/bind_retry.py:420 — no real call |
| 15 | shutil.which | 10 | 5 | routers/settings.py:184,194 (code-server); tools/upgrade_journal.py:5520,5563,5916,6697 (journalctl/systemd-run); services/resource_monitor/proc_readers.py:410 (ps) |
| 16 | psutil | 1 (comment) | 1 | services/resource_monitor/proc_readers.py:15 "NO psutil" |
| 17 | fcntl.flock/lockf | 9 | 4 | services/retry_scheduler.py:45,61; tools/comment_edit.py:179,190; tools/doc_write.py:176,187; tools/inner_soul.py:491,501 |
| 18 | watchdog/inotify/pyinotify | 664 raw / 3 real | 1 | services/file_change_monitor.py:19-20 — the ONLY watchdog library import in the daemon |
| 19 | os.getlogin/getpass.getuser/pwd.getpwuid | 0 | 0 | — |
| 20 | os.statvfs/shutil.disk_usage | 5 | 1 | services/maintenance.py:4030 |
> ⚠️ **WITHDRAWN (closure pass).** The **per-group numbers in the line below are NOT REPRODUCIBLE** and are **WITHDRAWN as a claim**. They are preserved verbatim for provenance only. The reproducible, rule-published figures are the filter table in §C4 (`raw` / `comments` / `code` / lane C's published) — not these per-group groupings.

Grouping: (a) core-runtime 19 files / 81,261 LOC — 1 hit-carrying (manager.py, COMMENT ONLY) → 22.5%; (b) persistence 153 / 76,730 — 2 (comments only) → 0.6%; (c) memory/compaction 9 / 14,309 → 1.9%; (d) MEMOIR 20 / 17,789 → 0.0%; (e) POK 8 / 10,522 → 0.0%; (f) live-views/board 10 / 10,114 → 66.0%; (g) INFRA TOOLS 11 / 26,543 → 8 files → 88.7%; (h) other 588 / 391,137 → 53 → 19.0%. Biggest (h) offenders: daemon/config.py (10,590), tools/instance.py (8,145), api.py (7,759), services/maintenance.py (4,485), upgrade_journal_sweep.py (4,078), bash_spawn_reaper.py (2,424), _systemctl_guard.py (2,278), inner_soul.py (2,187), plugin_subsystem/sync_runner.py (1,804), ram_guard/{guard,ladder,tree_reader}.py, resource_monitor/*, boot_subprocess_sweep.py, port_ownership.py, release_pointer_check.py, file_change_monitor.py.

## C4 — Portable-core verification + the honest share
| Subsystem | Files | OS hits | Verdict |
|---|---:|---:|---|
| Claim path (job_processor.py, job_state_machine.py, repositories/job_queue/**) | 13 | 0 | 🟢 PORTABLE-AS-IS — no POSIX-only env, no CWD-relative file reads, no process/fork code, no path assumptions. 🟡 time.time() at job_processor.py:637 (wall-clock for the child-timeout escape hatch — monotonic would be correct). SQL explicitly DUAL-DIALECT: JSONBType (repositories/job_queue/models.py:18,365,568), _get_dialect_insert (repository.py:440-459), engine.dialect.name branches (repository.py:248,456,498, lock_repository.py:224-234), jsonb_build_object vs json_set (repository.py:463-507) |
| Boot pass (auto_continue_boot_pass.py) | 1 | 0 | 🟢 PORTABLE-AS-IS except 🔴 auto_continue_boot_pass.py:1432 out_path.write_text(json.dumps(payload, indent=2, default=str)) OMITS encoding= → locale-dependent (Windows code pages). Latent only because json.dumps defaults ensure_ascii=True. Env reads :157/:215 not POSIX-only; timing uses time.monotonic() throughout |
| Memory accounting / compaction (9 modules) | 9 | 1 | 🟢 PORTABLE-AS-IS — the single hit is context_tools.py:66 os.replace (portable API). All reads/writes use explicit encoding="utf-8" (context_tools.py:65,97; context_injection.py:241,651,673,696,764); datetime.now(timezone.utc)/time.monotonic(); ensure_ascii=True (context_messages.py:1248,1374,1438,1670); threading.Lock (context_messages.py:2428). 🟡 context_tools.py:39 fallback Path("/unknown") maps to the drive root on Windows |
| Memoir (memoir_*.py, repositories/memoir/**, routers/memoir.py, tools/memoir*.py) | 20 | 0 | 🟢 OS-PORTABLE — no XDG_*/HOME/TMPDIR/TZ/SHELL/PWD/PATH reads; time.monotonic() + datetime.now(timezone.utc); ThreadPoolExecutor fixed worker counts (memoir_embedding_worker.py:216, memoir_poignancy_worker.py:138, memoir_reflection_worker.py:70). 🟡 PG-only lexical ranker ts_rank_cd(tsv, plainto_tsquery('english',:q)) (repositories/memoir/repository.py:598-601) — a DB-DIALECT seam (SQLite has a BM25 branch :1420-1432), not an OS one |
| POK (services/pok*, tools/pok*) | 8 | 0 | 🟢 PORTABLE-AS-IS — env reads only (pok_gate.py:363,403,2410; pok_gate_timeout_resolver.py:364,381,465; tools/pok.py:1863); time.monotonic(); dual sqlite_where/postgresql_where constraints (models.py:303-304,539-540); no filesystem writes |
| Checkpoint adapter + Postgres repos | 154 | 4 (COMMENTS) | 🟢 checkpoint_adapter.py itself 0 hits; the 4 are comment lines (repositories/bash_spawn/models.py:30,116; repositories/service_tool/models.py:162,186). 🟡 PG-only SQL in the PG branch only: ANY($3::text[]) (checkpoint_adapter.py:1775,1815,1848,2050,2058), jsonb_each_text/jsonb_typeof (:1966-1970), pg_total_relation_size/pg_relation_size (checkpoint_prune.py:847-852); SQLite has a separate adapter path (checkpoint_adapter.py:1582-1586). 🟡 CWD-relative SQLite defaults "./data/instances.db"/"./data/checkpoints.db" (daemon/ensemble_config.py:35-36, consumed daemon/persistence.py:620) with no data_dir anchoring |

Method: find daemon -name '*.py' -not -path 'daemon/tests/*' -not -name 'test_*.py' -not -name '*_test.py' → 818 files; a file is "hit-carrying" if it appears in the union of the 20 families' file sets; LOC via wc -l.
| Bucket | Files | LOC | % |
|---|---:|---:|---|
| Files with ≥1 platform-API hit (STRICT) | 65 | 121,281 | 19.3% |
| Files with 0 platform hits | 753 | 507,124 | 80.7% |
| Total (non-test daemon/) | 818 | 628,405 | 100% |
| (loose bound: token "watchdog" counted as a platform token) | 124 | 224,364 | 35.7% |
Adjudication: the census lane reported 68 files / 123,351 LOC (19.6%); independent recompute gives 65 / 121,281 (19.3%) — a 3-file delta explained by the watchdog-library module counted separately. Every per-family file count re-sampled matched exactly (6/10/8/12/39/17/5/4/1). The 35.7% loose bound is a COMMON-NOUN TRAP: "watchdog" is a house noun (boot sweep, defer-self witness) in 59 files; only services/file_change_monitor.py:19-20 imports the library. A code-only (non-comment) filter would push the share below ~15%.

## C5 — Dependencies, startup, signals
C5.1 pyproject: runtime (:8-72) + dev (:84-94). MEDIUM risk: uvicorn[standard] :14 (pulls uvloop — Windows-excluded), pydantic :15 (pydantic-core Rust wheels), watchdog :17 (inotify/FSEvents/ReadDirectoryChangesW — daemon uses only the generic Observer, file_change_monitor.py:19-20,167), tiktoken :19 (BPE cache lands in a platform default — NO TIKTOKEN_CACHE_DIR set in code), aiohttp :22, cryptography :23, psycopg[binary] :33 (per-platform libpq), asyncpg :34, brotli :50, orjson :71. HIGH risk: pyinstaller>=6.0.0 :91 — BUILD HOST == TARGET OS, CANNOT CROSS-COMPILE (frozen entry run_app.py, hooks rthook_tiktoken.py/rthook_ssl.py, ensemble.spec:114). CONFIRMED ABSENT: uvloop (as a direct dep), psutil, python-magic, gunicorn, portalocker, filelock, gevent.
C5.2 uv.lock — 14 platform-gated packages: colorama (win32 :376,1129,1761,2309,2392) · win32-setctime (win32 :1130) · pywin32 (win32 :1226) · uvicorn (≠emscripten :1231) · tzdata (win32 :1548) · psycopg-binary (≠pypy :1557) · macholib (DARWIN :1707) · pefile (win32 :1709) · pywin32-ctypes (win32 :1711) · greenlet (platform_machine == AMD64|x86_64 :2171) · uvloop (≠PyPy and ≠cygwin and ≠win32 :2396) · pycparser :290 · cffi :410 · orjson :1110. NO separate Windows-only dependency group — only conditionals. No fork/resolution-markers top-level key.
C5.3 Startup — daemon/__main__.py:967-975 uvicorn.Config("daemon.api:app", …, reload=False, access_log=False, timeout_graceful_shutdown=…): NO loop= (auto uvloop if present), NO workers= (1), NO uds=/fd= (TCP only), no proxy_headers/lifespan overrides; listener pre-bound in-process and handed over via Server.run(sockets=[sock]) (daemon/__main__.py:598-600). daemon/api.py has NO uvicorn bootstrap. ZERO os.fork/set_start_method/multiprocessing in daemon/ (comment only at bind_retry.py:420).
C5.4 Signals — uvicorn owns the lifecycle: daemon/ registers ZERO signal.signal(...) handlers (grep empty across all non-test files); daemon/__main__.py:856 "uvicorn handles SIGTERM and SIGINT automatically" → lifespan shutdown → manager.shutdown(). POSIX-only signals (SIGHUP/SIGUSR1/SIGUSR2/SIGCHILD/SIGQUIT/SIGSTOP/SIGCONT) are NEVER registered. But the POSIX-only KILL LADDER is pervasive: tools/bash.py:736,841,845,852 (with is_unix = sys.platform != "win32" at :827 and taskkill at :740 as the WINDOWS branch) · tools/proc_tools.py:1953,2256 (same guard) · services/bash_spawn_reaper.py:760,789,1977,2001 · services/ram_guard/ladder.py:627,649 · services/boot_subprocess_sweep.py:534,577 · mcp/stdio_wrapper.py:906,909 · services/vscode_server_manager.py. Windows has only SIGINT/SIGTERM → the SIGTERM→SIGKILL escalation needs a TerminateProcess branch.
C5.5 Other: SQLite WAL (daemon/repositories/factory.py:226 PRAGMA journal_mode=WAL + busy_timeout/synchronous/foreign_keys) — assumes a local FS. /proc reads guarded (tools/bash.py:461-491; services/service_spawner.py _get_start_time_linux). macOS case flag: tools/filesystem.py:1740 _LOCK_KEY_CASE_INSENSITIVE = sys.platform == "darwin". os.sep containment at routers/maintenance_reports.py:206. DB URL is TCP postgresql+asyncpg://… with default host localhost (daemon/ensemble_config.py:25,130) — NO unix-socket default. os.startfile, signal.set_wakeup_fd, event-loop policy overrides: NONE.

## C6 — Go side and Remote Hand
C6.1 Go build sites in this repo — NONE: git ls-files '*.go' = 0; no .goreleaser*, no Taskfile, no Go build steps in dev.sh/ensemble.spec/Makefile/scripts/. shutil.which sites expect code-server (routers/settings.py:184,194; services/vscode_server_manager.py:724,743), journalctl/systemd-run (tools/upgrade_journal.py:5520,5563,5916), ps (services/resource_monitor/proc_readers.py:410) — NEVER a Go binary. The daemon does not exec any Go artifact.
C6.2 mcps_client (the Remote Hand) — SOURCE NOT IN THIS REPO; cross-platform claim UNPROVEN. MCPS_GATEWAY_PATH is an HTTP/WS PREFIX, not a binary path: daemon/services/mcps_gateway/config.py:12 = /api/mcps-gateway/ws; siblings :11 MCPS_GATEWAY_ENABLED (false), :13 MCPS_GATEWAY_TOKENS, :14 heartbeat 15000 ms, :15 timeout 45000 ms. The daemon-side gateway is pure Python (daemon/services/mcps_gateway/{protocol,service,sessions,store,tombstones,audit,config}.py; protocol.py:1,5 names mcps_client as the remote-side wrapper). In-repo evidence is ALL macOS-leaning, NO GOOS matrix: .agents/shared/planning/mcps-gateway-interop/research-spec-go.md §D.1 — Makefile:23-24 go build -trimpath -ldflags "-X main.version=$(VERSION)" -o dist/mcps-client ./cmd/mcps-client; Go 1.26 (go.mod:3); deps gorilla/websocket v1.5.3, modelcontextprotocol/go-sdk v1.8.0, yaml.v3; NO vendor/, no build tags, no GOOS/GOARCH in the Makefile. §D.2 — -print-launchagent/-launchagent-* flags; scripts/install-launchagent.sh; make app → .app bundle. research-go-recon.md — config path ~/Library/Application Support/mcps-client/config.yaml. docs/mcps-gateway.md:1553 — go build / go test -c ./internal/adversarial. 🔴 NOT FOUND ANYWHERE IN THIS REPO: a goreleaser config, a GOOS target list, a release note naming darwin/windows, or any statement that the client is cross-platform; the client repo was not locally available. VERDICT: macOS-leaning, Windows-unevidenced — the daemon↔hand seam is a WebSocket protocol (portable), but the hand's own build matrix is an OPEN QUESTION.
C6.3 llm-supervisor-proxy — largely cross-platform Go, Linux-targeted container: /home/nea/Code/opensource-projects/llm-supervisor-proxy, module github.com/disillusioniers/llm-supervisor-proxy, Go 1.26. Makefile: build → go build -ldflags "-X main.Version=$(VERSION)" -o llm-supervisor-proxy ./cmd/main.go; install → sudo install into /usr/local/bin; test → go test ./... + import guards. Dockerfile: golang:1.26-alpine builder, CGO_ENABLED=0 GOOS=linux go build, alpine:3.21 runtime, NO GOARCH pin. verify.sh: go build -o bin/proxy cmd/main.go, go build -o bin/mock test/mock_llm.go (no GOOS/CGO). Deps: jackc/pgx/v5 v5.8.0, modernc.org/sqlite v1.46.1 (pure Go → no CGO), golang.org/x/sys v0.37.0 (indirect). Platform-specific Go code: ONLY signal.Notify(quit, syscall.SIGINT, syscall.SIGTERM) (cmd/main.go:480-481) — both cross-platform-representable. No x/sys/unix import, no os/exec, no /proc reads, no net.Listen("unix"), no os.Getuid; build tags limited to //go:build ignore + live_decision/live_imggen/pg_integration test gates. NET: the Go code is portable; the assumptions are the LINUX CONTAINER target and the Unix-flavoured install (sudo, /usr/local/bin).

## C7 — Seam closure table
| # | Seam | (i) Deployment closure possible? Portable principle? | (ii) Code closure (adapter + cost) | (iii) Platform-only? | BLAST RADIUS |
|---|---|---|---|---|---|
| S1 | Runtime path roots (install/data/config/releases) | 🟢 YES — ALREADY DONE. Every root is env-override-first (ENSEMBLE_DATA_DIR/DATA_DIR/ENSEMBLE_CONFIG/INSTALL_DIR/ENSEMBLE_SELF_ENV). Principle portable; only the DEFAULTS are CWD-relative | Paths adapter: one resolver object (install/data/config/releases) — S (1 module, ~10 call sites) | No | A host can relocate everything by env today. CAVEAT: CWD-relative defaults mean a daemon started from the wrong cwd silently writes a second ./data tree |
| S2 | Archive root /home/nea/reclaim-archive | 🔴 NO RESOLVER — no env var, no derivation; the contract lives in agent skill docs. Principle portable; the binding is PROSE | ARCHIVE_ROOT resolver + rewrite of disk_sweep_fence.sh:657-660 + the 3 skill templates — S (but crosses code↔prompt ⇒ a seal/re-pin is owed) | No | Reclaim/archive is a SAFETY surface: a wrong archive root means deletes land in the wrong place. Low frequency, high consequence |
| S3 | Release pointer (current symlink → releases/<ver> + releases/state.json) | 🟢 Partly done. macOS-AWARE ALREADY: scripts/upgrade/lib.sh:7283-7301 dispatches uname -s → mv -h -f (BSD/macOS) vs mv -T -f (GNU/Linux). state.json schema is a clean JSON contract (lib.sh:1530-1545: current/previous/in_flight/rollback_window_count/cooldown_until/quarantined/history) | ReleasePointer adapter over (pointer path, flip primitive, read) — M; Windows needs a JUNCTION or a pointer-file redesign (release_pointer_check.py:118-125 assumes symlink via is_symlink()/os.readlink) | 🟡 WINDOWS-ONLY problem (symlink privilege); macOS is FINE | The release/rollback machinery is the house's crown jewel; a bad flip is unrecoverable. Non-blocking (warning token release-pointer-drift :45) — by design, it does not stop a drift |
| S4 | File locking (fcntl.flock, 4 daemon sites) | 🟢 YES. Principle ("exclusive lock on a sibling file") is portable. No third-party lock lib in-tree; portalocker would be the drop-in | FileLock adapter: fcntl.flock → msvcrt.locking/portalocker — S (4 sites: doc_write.py:176, comment_edit.py:179, inner_soul.py:491, retry_scheduler.py:45) | 🟡 WINDOWS-ONLY problem (no fcntl); macOS fine | Silent on Windows = lost mutual exclusion on memory/doc writes. Blast radius = CORRECTNESS UNDER CONCURRENCY, not availability |
| S5 | Atomic writes (os.replace + fsync) | 🟢 ALREADY PORTABLE — os.replace/os.fsync/O_EXCL are portable APIs used consistently across ~15 modules | None needed; keep the idiom | No | None. O_NOFOLLOW (3 modules) is the only POSIX-only piece here |
| S6 | Containment checks (realpath/relative_to) | 🟢 YES — the macOS/Windows-aware helper ALREADY EXISTS (_normed_contains + os.path.normcase at workspace_guard.py:124-125, prompt_artifacts.py:232-233; temp allowlist already lists /tmp AND /private/tmp AND /var/tmp at :136-138). Principle (resolve both sides, compare component-wise) is portable | PathResolver/is_within(base,target) helper + adopt at ~10 sites — S mechanically, but 🔴 ONE SITE IS A LIVE DEFECT TODAY: daemon/tools/access_memory.py:210 prefix-string startswith WITHOUT a trailing separator | No — but case-insensitivity and symlink aliasing are OS-level | Containment is an ESCAPE FENCE: access_memory.py is the memories-dir fence; a prefix match lets /memories-other pass a /memories root. Also os.path.normcase is a NO-OP on Linux (case-sensitive) — so macOS/Windows behaviour is only exercised on those hosts |
| S7 | Process containment (/proc, /sys/fs/cgroup, os.killpg) — RAM guard, bash reaper, boot sweep, resource monitor | 🔴 NO — /proc/<pid>/stat parsing and cgroup v2 paths have NO portable equivalent; the RAM guard is DEFINED as a Linux/cgroup mechanism (ram_guard/ladder.py:188-194 gates on platform.startswith("linux"); guard.py:184 Path("/sys/fs/cgroup"); tree_reader.py:166-252 stat parser; ladder.py:499,627,649 killpg) | Not a port — a REPLACEMENT (per-OS accounting backend). Windows needs Job Objects; macOS needs a different cgroup story entirely | 🟢 LINUX-ONLY BY CONSTRUCTION | THE BIGGEST SINGLE BLAST RADIUS and the reason a Windows target is not a port but a REDESIGN. daemon/api.py:5547-5551 shows the guard is simply INERT off Linux — i.e. macOS today runs WITHOUT the memory ceiling |
| S8 | Service manager (systemd units → launchd) | 🟢 macOS: YES, ALREADY IN-TREE — scripts/com.ensemble.prod.plist + scripts/com.ensemble.watchdog.plist (INSTALL_DIR_PLACEHOLDER, staged by make install, installed to ~/Library/LaunchAgents by make plist-install); scripts/install-dir-guard.sh:544 resolves a user's home via getent → dscl → /home/<user>; /opt/ensemble relocation target (:106). Systemd side: 5 descriptors — scripts/systemd/ensemble-daemon.service:96-125 (After=network-online.target+postgresql.service, Restart=on-failure, RestartPreventExitStatus=78, SuccessExitStatus=143, KillMode=mixed, StandardOutput/Error=journal, TimeoutStopSec=90, Environment=MALLOC_ARENA_MAX=2) + 2 protection oneshot units with .timers (OnCalendar=*:0/30 + Persistent=true, OnBootSec=60 / OnUnitActiveSec=60) | ServiceManager adapter — M (unit semantics: RestartPreventExitStatus/SuccessExitStatus/KillMode/TimeoutStopSec/Persistent=true catch-up have NO launchd equivalent; logger -p daemon.crit → os_log) | 🟡 macOS = different manager, same descriptors; Windows = GREENFIELD (no winsw/nssm/.wxs artifact anywhere in the tree) | Deploy-time coupling. A macOS port inherits launchd's weaker "catch-up after downtime" semantics — the Persistent=true guarantee would be LOST unless re-implemented |
| S9 | Temp / scratch root | 🟢 YES. ENSEMBLE_PYTEST_SCRATCH_ROOT already env-overridable (conftest.py:57-59,88-93); tempfile.gettempdir() is portable by definition; ENSEMBLE_PORT_CLAIMS_DIR already overrides the one POSIX-absolute runtime write (port_ownership.py:135-137) | ScratchRoot adapter — S; also fix os.getuid() in the fallback (port_ownership.py:142) → os.getpid()/uid via getpass | 🟡 The /tmp NAME is POSIX; the os.getuid() call is the WINDOWS BLOCKER | Low. The one durable-artifact-in-temp case (context_tools.py:36, knowledge_tools.py:537,625) has NO TTL/sweep — an unbounded-growth risk on a long-lived daemon, INDEPENDENT of platform |
| S10 | Go binaries + Remote Hand | 🟡 Partly. The daemon never execs Go — the seam is a WEBSOCKET PROTOCOL (/api/mcps-gateway/ws), portable by construction. mcps_client's own build matrix is UNVERIFIED (no goreleaser, no GOOS list in-repo). llm-supervisor-proxy is portable Go (CGO_ENABLED=0, pure-Go sqlite) with only a Linux container target | GOOS matrix + release artifacts for the hand — M, and it lives in the OTHER repo | 🟡 The daemon side is portable; the hand side is a separate build contract | Low for the daemon. The Remote Hand's portability is a CROSS-REPO question this inventory could not close |
| S11 | Settings / env conventions | 🟢 YES — already an explicit contract (ManagedKeySpec.env_var at settings_service.py:287 + tiered override :1100-1150). NO POSIX-env parsing in Python (.env parsing is shell-only, launcher.sh:213) | None | No | None |
| S12 | DB dialect (Postgres vs SQLite) | 🟡 NOT an OS seam, but a real portability constraint. The portable core is deliberately dual-dialect (job_queue/repository.py:248,456,498; memoir/models.py:40-45 keeps the PG tsv generated column out of the SQLModel metadata so SQLite boots). 🟡 PG-only fragments remain in the PG branches (checkpoint_adapter.py:1775…, memoir/repository.py:598-601, checkpoint_prune.py:847-852) | Dialect abstraction (already half-built) — M | No | Blocks "run on SQLite" (e.g. a Windows box without Postgres), NOT macOS |

## Hypothesis corrections (lane C)
1. "/home/nea hard-codes" → 🟡 Overstated by ~35×: production-path 121 lines / 29 files, daemon/ functional = 0. The hard-coding is concentrated in this host's maintenance/protection ops tooling (scripts/maintenance/*, scripts/protection/*) and AGENT SKILL/PROMPT ARTIFACTS (agents/*/skills-template/*) — the latter are RUNTIME BEHAVIOUR, not documentation.
2. "/tmp literals" → 🟡 Right conclusion, wrong instrumentation: 7 daemon files contain a literal /tmp; 1 is a runtime write. But tempfile.gettempdir() puts /tmp on the runtime write path in 13 modules — the literal census UNDERCOUNTS. The true runtime /tmp seam is port_ownership.py:142, a COMPOUND seam (/tmp + os.getuid()).
3. "/tmp/shakedown-fleet-*" → 🟢 A TEST-FIXTURE class, not a daemon seam (minted tests/unit/test_instance_read_shakedown_defects.py:788, cleaned :795-804).
4. "ENSEMBLE_PYTEST_SCRATCH_ROOT" → 🟢 Confirmed, but a HARNESS seam (root conftest.py:57-59,88-93); 🔴 tests/conftest.py does NOT read it (cited :50 is wrong).
5. "two-dot-separated settings/env conventions" → 🟡 Half right: ${VAR:-default} is real and IN PYTHON at config.py:66-67 ✅; the dotted managed-key namespace is real (settings_service.py:253) ✅; but 🔴 NO automatic dotted→env mapping (each ManagedKeySpec declares its own env_var at :287) — the mapping is a MANUAL CONVENTION. The os.environ block is at config.py:8756, NOT :8805. NO POSIX env-semantics parsing in Python — .env parsing is shell-only (launcher.sh:213).
6. "daemon logic is OS-agnostic" → 🟢 Confirmed for the core (claim path, boot pass, compaction, Memoir, POK all 0 platform hits; verified twice — regex census AND an adversarial read lane). Two latent defects: 🔴 auto_continue_boot_pass.py:1432 (locale-dependent write_text without encoding=) and 🟡 ensemble_config.py:35-36 (CWD-relative SQLite defaults). The claim path's SQL is deliberately DUAL-DIALECT; three subsystems carry PG-only SQL in their PG branch — a DB seam, not an OS seam.
7. "the DB is Postgres" → 🟢 Confirmed (TCP postgresql+asyncpg://, default host localhost, ensemble_config.py:25,130), AND SQLite is a supported alternate with a separate adapter path (checkpoint_adapter.py:1582-1586) and dual sqlite_where/postgresql_where constraints (pok/models.py:303-304,539-540).
8. "the MCP/llmproxy side is Go" → 🟡 Correct only about the side: zero .go files in this repo; the daemon NEVER execs mcps_client; the hand dials in over WebSocket (mcps_gateway/config.py:12). The daemon-side gateway is pure Python.
9. "mcps_client is already cross-platform" → 🔴 NOT ESTABLISHED: in-repo evidence is macOS-leaning (LaunchAgent install, .app bundle, ~/Library/Application Support config, -print-launchagent) with NO goreleaser, NO GOOS matrix, NO darwin/windows release note. The client repo was not locally available.
10. "file locking, atomic writes" → 🟡 Atomic writes: portable and consistent (os.replace+fsync, O_EXCL). File locking: POSIX-biased — fcntl.flock at 4 daemon sites, no portable abstraction, no third-party lock lib.
11. "Windows has no /tmp / macOS /tmp→/private/tmp" → 🟢 Both real, but the house is ALREADY HALF-AWARE: workspace_guard.py:136-138 resolves /tmp AND /private/tmp AND /var/tmp; prompt_artifacts.py/workspace_guard.py apply os.path.normcase; filesystem.py:1740 carries a darwin case flag; lib.sh:7283-7301 dispatches uname -s for the pointer flip; install-dir-guard.sh:544 resolves macOS homes via dscl. WINDOWS IS THE GREENFIELD TARGET, NOT macOS.
12. "the daemon's Linux coupling" → 🟡 The real coupling is NOT in the daemon's logic but in its CONTAINMENT AND DEPLOYMENT LAYER: ram_guard (cgroup + /proc), bash_spawn_reaper, boot_subprocess_sweep, resource_monitor, _systemctl_guard, upgrade_journal (journalctl/systemd-run), and the systemd unit/timer descriptors. 19.3% of LOC, ~65 files, ~88.7% of the infra-tools group.

## Could not determine (lane C)
1. mcps_client's GOOS matrix / goreleaser targets — client repo not on this host; only planning-doc evidence (.agents/shared/planning/mcps-gateway-interop/). The one real question — DOES THE REMOTE HAND BUILD AND RUN ON macOS/Linux/Windows — is UNANSWERED.
2. Windows feasibility, exhaustively — beyond the C:\ refusal-guard docstring (tools/filesystem.py:177) and service_spawner.py:268 NotImplementedError, no exhaustive Windows sweep was run. Absence of evidence is not proof of absence.
3. Code-only (non-comment) hit counts — grep cannot separate comments/docstrings; raw counts reported and comment-only families flagged. A per-line AST filter would put the platform LOC share below ~15%.
4. O_CLOEXEC exposure — never used explicitly; whether any FD leaks across exec was not audited (subprocess uses close_fds=True).
5. Exact count of DB with_for_update sites — representative list only (~12 files).
6. metrics_textfile_dir's $INSTALL_DIR token resolution — exporter site at config.py:917-921 not read down.
7. Whether disk_class_budget.py's shakedown-fleet-tmp reclaim actually executes in production — class definition mapped, execution path not traced.
8. RUNTIME BEHAVIOUR on non-Linux hosts — nothing was executed, imported, or installed (read-only mandate). macOS/Windows semantics are INFERRED from source + upstream library behaviour, not observed.
9. dev.sh / dev_with_mock.sh / scripts/deploy.sh — not read in full; deploy.sh shows no direct systemctl use (grep) but its delegation was not traced.
10. Sibling-lane overlap — the RAM-guard / /proc / boot-epoch and upgrade-shell facets are owned by the two sibling wanderer lanes.

## Provenance & adjudication (lane C)
| Lane | Scope | Verdict |
|---|---|---|
| W1 portmap-c1-paths | C1 | 🟢 verified (production-path count reproduced exactly: 29 files / 121 lines) |
| W2 portmap-c2-temp-primitives | C2 | 🟢 verified with ONE CORRECTION: the unsafe prefix check is daemon/tools/access_memory.py:210 (its Q4 table mis-attributed it to filesystem.py; its own gaps section named it correctly) |
| W3 portmap-c3c4-census | C3+C4 | 🟢 confirmed — independent recompute 65 files / 121,281 LOC (19.3%) vs its 68 / 123,351 (19.6%); every sampled per-family count matched exactly |
| W4 portmap-c5c6-deps-go | C5+C6 | 🟢 verified (uvicorn config, zero signal.signal, WAL pragma, darwin flag, NotImplementedError, uv.lock:2396 confirmed verbatim) |
| W5 portmap-deploy-substrate | deployment descriptors + pointer layout | 🟢 verified (unit directives, state.json schema, mv -h/-T dispatch, "no Windows service artifact") |
| W6 portmap-portable-core-adversarial | adversarial re-test of the core claim | 🟢 verified (locale write :1432, SQLite defaults :35-36, ANY($3::text[]) :1775, ts_rank_cd :598-601, dialect branches) |
Extra precision: daemon/services/resource_monitor/proc_readers.py:52 is a GUARDED try/except ImportError import of resource (Windows-safe, _resource_mod=None at :54, use-site guarded :575-577) — whereas daemon/services/wedge_capture/collector.py:57 is a BARE, UNGUARDED import resource (hard Windows ImportError), lazily reached via daemon/services/metrics_query/wiring/w1.py:535. The census treated both as one family; only one is a real import-time blocker, and it is DEFERRED TO THE METRICS PATH, NOT BOOT.
Recorded: POK seam-map-01-census-baseline, seam-map-02-path-resolver-chain, seam-map-03-census-watchdog-noun-trap; RAG doc PROJECT_RAG_KB/agents-ensemble/docs/architecture/portability-seam-baseline-2026-12-08.md (track insert_20261208_052957_52a16c6e).
Recommended next step for the leader: the seam map's spine is the CONTAINMENT + DEPLOYMENT LAYER (S7/S8), not the path layer — and the three cheapest high-value closures are (a) adopt the existing _normed_contains helper at the ~10 remaining containment sites including the live access_memory.py:210 defect, (b) a FileLock adapter over the 4 fcntl sites, (c) a Paths/ReleasePointer adapter to convert CWD-relative defaults and the symlink pointer into explicit, overridable roots. The Windows target remains a REDESIGN (S7), not a port.
<!-- LANE-C-END -->

---

## Census method — PUBLISHED (architect's re-derivation, review round 2)

**Reviewer finding R6, accepted.** Lane C published **token names only** — no regexes,
no word-boundary rules, no raw-vs-code-only filter for families 6/13/16/18 — so the
headline **65 files / 121,281 LOC / 19.3 %** could not be re-derived. The architect
re-ran the census from a **published, reproducible rule** and measured **three** filter
readings on the **same** regex set.

**The published rule (verbatim):**

```python
# FILE SET — the strict scope
ROOT = pathlib.Path("daemon")
files = [p for p in ROOT.rglob("*.py")
         if "/daemon/tests/" not in "/"+str(p)          # exclude daemon/tests/
         and not p.name.startswith("test_")            # exclude test_*.py
         and not p.name.endswith("_test.py")]          # exclude *_test.py
# => 818 files (matches lane C exactly)

# LOC — wc -l equivalent (splitlines)
loc(p) = len(p.read_text(encoding="utf-8", errors="replace").splitlines())

# The 20 FAMILY REGEXES (applied to the file body; a file is "hit-carrying"
# if it matches the UNION of the families)
NAMES = ["bash","sh","systemctl","journalctl","lsof","ps","du","stat","find",
         "timeout","pgrep","pkill","kill","fuser","readlink","realpath"]
IMP   = r"(?m)^\s*(?:import\s+(fcntl|resource|pwd|grp|termios|pty|readline|psutil|"
        r"inotify|pyinotify|watchdog)\b|from\s+(fcntl|resource|pwd|grp|termios|pty|"
        r"readline|psutil|inotify|pyinotify|watchdog)\b)"
FAM = {
 "01-posix-modules":  IMP + r"|\bfcntl\.(flock|lockf)\b",
 "02-posix-proc-api": r"\bos\.(getuid|geteuid|getgid|getegid|setsid|setpgid|killpg|fork|setpgrp|getpgid|getsid)\b",
 "03-posix-signals":  r"\bsignal\.(SIGKILL|SIGHUP|SIGUSR1|SIGUSR2|SIGCHLD|SIGSTOP|SIGCONT|SIGQUIT)\b",
 "04-platform-probe": r"\b(sys\.platform|platform\.system|platform\.machine|os\.uname)\b",
 "05-fs-paths":       r"[\"'](/proc/|/sys/|/dev/shm|/tmp/|/run/|/etc/)",
 "06-subproc-names":  r"(?m)^.*(subprocess|Popen|check_output|check_call|shutil\.which).*[\"'](?:" + "|".join(NAMES) + r")[\"'].*$",
 "07-symlink":        r"\bos\.(symlink|readlink|link)\b",
 "08-open-flags":     r"\b(O_NOFOLLOW|O_DIRECTORY|O_CLOEXEC)\b",
 "09-atomic-rename":  r"\bos\.(replace|rename)\b",
 "10-select-poll":    r"\bselect\.(poll|epoll)\b",
 "11-unix-socket":    r"\bsocket\.AF_UNIX\b",
 "12-rlimit":         r"\bresource\.(getrlimit|setrlimit|RLIMIT_)",
 "13-multiproc":      r"\bmultiprocessing\.|set_start_method|get_context\(",
 "14-exec-fork":      r"\bos\.(exec[a-z]*|fork)\b",
 "15-shutil-which":   r"\bshutil\.which\b",
 "16-psutil":         r"(?m)^\s*import\s+psutil\b",
 "17-fcntl-lock":     r"\bfcntl\.(flock|lockf)\b",
 "18-watchdog-lib":   r"(?m)^\s*(?:import|from)\s+(watchdog|inotify|pyinotify)\b",
 "19-user-identity":  r"\b(os\.getlogin|getpass\.getuser|pwd\.getpwuid)\b",
 "20-disk-usage":     r"\b(os\.statvfs|shutil\.disk_usage)\b",
}
```

**The three FILTER READINGS (the "raw-vs-code-only" rule the reviewer asked for):**

| Filter | What it does | Strict files | Strict LOC | Strict % | Clean files | Clean LOC | Clean % |
|---|---|---:|---:|---:|---:|---:|---:|
| **`raw`** | body = the file as-is | **52** | **91,860** | **14.62 %** | 766 | 536,617 | 85.38 % |
| **`comments`** | `tokenize` drops COMMENT tokens; **docstrings retained** | **50** | **86,317** | **13.73 %** | 768 | 542,160 | 86.27 % |
| **`code`** | `tokenize` drops COMMENT **and** docstring-only STRING tokens | **50** | **86,317** | **13.73 %** | 768 | 542,160 | 86.27 % |
| **lane C's published** | (its rule was not published) | 65 | 121,281 | 19.30 % | 753 | 507,124 | 80.70 % |
| *broad token-name reading* | *no import anchoring, docstrings kept* | *188* | *299,047* | *47.58 %* | *630* | *329,430* | *52.42 %* |

> ⚠️ **SUPERSEDED (closure pass) — the `code` row above is WRONG and is superseded.** The `code` filter's published figures are **45 strict files / 64,037 strict LOC / 10.19 %**. The raw `code` row above still carries the **`comments`** values (50 / 86,317 / 13.73 %) — it had duplicated the `comments` row. **The raw table is preserved verbatim for provenance; the corrected `code` reading is 45 / 64,037 / 10.19 %.**

> ⚠️ **SUPERSEDED (closure pass) — the loose-bound figures below are superseded.** Under the **`raw`** filter the loose bound is **114 files / 222,056 LOC / 35.33 %**. The raw text below (112 / 216,513 / 34.45 %, and lane C's 124 / 224,364 / 35.7 %) is preserved verbatim for provenance only.

**The `watchdog` noun trap, measured (reviewer R7 correction applied):**
the token `watchdog` appears in **72 files** (substring) / **66 files** (word-bounded),
with **707 raw substring hits** / **454 word-bounded hits** — the earlier "664" was a raw
*hit* count, not a file count, and is itself superseded by the measured 707. The **loose bound** adds the noun files **beyond** the strict
set: under this published rule that is **62 files / 130,196 LOC** (loose total
112 / 216,513 / **34.45 %**); lane C's published loose delta was **59 files /
103,083 LOC** (124 / 224,364 / 35.7 %). The **single real importer** is
`daemon/services/file_change_monitor.py:19-20` (confirmed in both).

> ⚠️ **WITHDRAWN IN PART (closure pass).** The **HEADLINE range below, and its closing claim that the coupling is "concentrated in the infra-tools group", are WITHDRAWN** — the per-group numbers behind them are **NOT reproducible**. The reproducible figures are the filter table above (under the published `raw` / `comments` / `code` rules) and the corrected `code` reading (**45 / 64,037 / 10.19 %**). The raw text is preserved verbatim for provenance.

**HEADLINE (method-sensitive, stated as a range):**
**50–65 files carrying ≥1 platform-API hit = 13.7 %–19.3 % of 628,477 LOC**; the clean
share is **80.7 %–86.3 %**. Across **all** defensible readings (raw token names, no
import anchoring) the band is **13.7 %–47.6 %**. **The conclusion is INVARIANT across the
whole range: the platform coupling is a minority of the daemon's code, concentrated in
the infra-tools group.**

*Measured totals differ from lane C by **72 LOC** (628,477 vs 628,405) — a `splitlines`
vs `wc -l` edge on files without a trailing newline. The **818-file** count reproduces
exactly.*

**Per-family file counts under the published `code` filter (for the receipts index):**
`01` 7 · `02` **9** · `03` 7 · `04` 10 · `05` **17** · `06` 2 · `07` 7 · `08` 3 · `09` **17** ·
`10` 0 · `11` 0 · `12` 0 · `13` 0 · `14` 0 · `15` **4** · `16` 0 · `17` 4 · `18` 1 ·
`19` 0 · `20` 1. ⚠️ **Corrected (closure pass):** four families — `02`, `05`, `09`, `15` — previously carried the **`comments`** readings (10 / 19 / 19 / 5) under a `code` label. The bolded values are the true `code` readings.

> ⚠️ **WITHDRAWN (closure pass).** The **per-group file lists below are NOT REPRODUCIBLE** and are **WITHDRAWN as a claim** — the group table they were published to make auditable does not reproduce. Preserved verbatim for provenance only.

**Per-group file lists (published so the group table is auditable):**
`live-views/board` (group f, 2 hit-carrying of 10 files): `daemon/routers/live_views.py`,
`daemon/services/live_views.py`. `MEMOIR` (group d, 0 of 20): `daemon/services/memoir_*.py`,
`daemon/repositories/memoir/**`, `daemon/routers/memoir.py`, `daemon/tools/memoir*.py`.
`POK` (group e, 0 of 8): `daemon/services/pok*`, `daemon/tools/pok*`.
`infra-tools` (group g, 8 of 11): `daemon/services/bash_spawn_reaper.py`,
`daemon/services/boot_subprocess_sweep.py`, `daemon/services/resource_monitor/*`,
`daemon/tools/_systemctl_guard.py`, `daemon/tools/upgrade_journal.py`,
`daemon/services/upgrade_journal_sweep.py`, `daemon/services/wedge_capture/*`,
`daemon/services/port_ownership.py`, `daemon/services/port_holder.py`.

---

## Lane B — shell substrate + tool vocabulary

<!-- LANE-B-BEGIN -->
# Platform Portability Seam Map — LANE B: Shell Substrate + Tool Vocabulary (B1–B9 + addenda B10/B11)
**Tree:** worktree @ db0c61521 (branch planning/portability-seam-map = origin/latest v0.32.39). **Read-only:** porcelain empty at every check. **Receipt discipline:** every file:line below was read directly at db0c61521. 🟢 = line read; 🟡 = inferred/single-source; 🔴 = unresolvable.

## B1 — Shell substrate map
| File | Shebang :line | Purpose | Platform primitives (file:line) | uname dispatch | Win |
|---|---|---|---|---|---|
| scripts/upgrade/promote.sh | #!/bin/bash :1 | ceremony driver | Darwin branch :177 (executor self-detach); systemctl via lib.sh:123 | YES :177 | none |
| scripts/upgrade/lib.sh | #!/bin/bash :1 | shared lib (13,514 lines) | systemctl ×16 · systemd-run ×2 · launchctl ×6 · lsof ×7 · /proc/ ×10 · nohup :9506 · id -u :7519,:8179 · shasum :978 | YES :524 :961 :4362 :7296 :12230; host guards :7484-7488 (Linux+systemd) :7512-7514 (Darwin) | none |
| scripts/upgrade/stage.sh | #!/bin/bash :1 | stage release into releases/ | mv -f :1368,:1387 · python3 :472,:870,:1321 · readlink | no (delegates) | none |
| scripts/upgrade/rollback.sh | #!/bin/bash :1 | manual rollback | readlink :85; systemctl via lib.sh:58 | no | none |
| scripts/upgrade/restart.sh | #!/bin/bash :1 | execute armed pending_restart | readlink :239,:361; via restart_via_launcher (lib.sh:9218, called :279) | no | none |
| scripts/upgrade/status.sh | #!/bin/bash :1 | report current/previous | readlink :98,:117; lsof via lib.sh:11201 | no | none |
| scripts/upgrade/adopt-unit.sh | #!/bin/bash :1 | adopt systemd unit | daemon-reload :568 · enable --now :578 · Linux-only REFUSE :232-235 | YES :232 | none |
| scripts/upgrade/executor_family.sh | #!/bin/bash :1 | executor transient-unit family | stat -f %m :632 → stat -c %Y :634 (numeric-validated ladder, not uname) | no | none |
| scripts/upgrade/boot_smoke.sh | #!/usr/bin/env bash :1 | boot smoke in cgroup | systemctl --user ×5 (:385,:389,:426,:441,:447) · systemd-run --user :438 · flock -x 9 :231 · setsid :478 · /proc/$PID/cgroup :445,:450 | no | none |
| scripts/upgrade/_build_frontend.sh | #!/bin/bash :1 | npm run build + sidecar | npm PATH-resolved :66,:85 | no | none |
| scripts/upgrade/pointer-alias-repair.sh | #!/usr/bin/env bash :1 | repair releases/current | chained stat -c … \|\| stat -f :78,:86,:113 · sha256sum :72,:108 · mv :92-95 | YES :92 | none |
| scripts/upgrade/journal_read.py | #!/usr/bin/env python3 :1 | read state.json | none | n/a | none |
| scripts/upgrade/journal_splice.py | #!/usr/bin/env python3 :1 | atomic splice | os.replace :708 (portable) | n/a | none |
| scripts/upgrade/ledger_check.py | #!/usr/bin/env python3 :1 | ledger/journal check | none | n/a | none |
| scripts/stop-ensemble.sh | #!/bin/bash :1 | ownership-scoped stop | is-active :753 · show -p MainPID :757 · stop :794 · kill :820 · lsof :498,:552,:701,:759 · pgrep -f :479-481 · ps -axo :489 | YES :770 | none |
| scripts/install-dir-guard.sh | #!/bin/bash :1 | install-dir guard | getent :551 → dscl :554 → /home/<u> :557 · Darwin case-fold :503 | YES :503 | none |
| launcher.sh | #!/bin/bash :1 | supervisor wrapper (6,177 lines) | awk ×81 · /dev/tcp :3047+ · date -u :587,:598 · stat -f/-c :3323-3324 · date -j/-d :620,:623,:2303,:2306,:4176,:4179 · mv -h/-T :3472 | YES :618 :2301 :3322 :3472 :4174 | none |
| dev.sh | #!/bin/bash :1 | local dev server | venv + uvicorn :159 | no | none |
| scripts/bump_version.py | #!/usr/bin/env python3 :1 | version bump | subprocess uv :117 · git :135,:148,:149 | n/a | none |
| scripts/bump-pipeline-floor.sh | #!/bin/bash :1 | bump REV+FLOOR | git :68-76,:136 · sed -i.bump-tmp :111,:119 | no | none |
| scripts/deploy.sh | #!/bin/bash :1 | install release tree | lsof :209,:221,:438 · nohup :387,:393 · mv -f :284 | no | none |
| scripts/watchdog-watcher.sh | #!/bin/bash :1 | out-of-band watchdog | id -u :336 · mv -f :369,:446 | no | none |
| scripts/maintenance/retire_stage_trees.sh | #!/usr/bin/env bash :1 | retire stage trees | PROC_ROOT="/proc" :97 · readlink -f :121 · os.listdir :301-303 · os.readlink cwd/exe :1829-1846 · <pid>/stat :1868-1885 · git worktree remove :582 | no | none |
| scripts/maintenance/disk_sweep_fence.sh | #!/bin/sh :1 (**closure pass C-2: the earlier "(USES [[ ]])" was FALSE** — only `[[:space:]]` classes at :954,:956,:957; `dash -n` parses clean; runtime audit OPEN) | disk sweep fence | timeout :840,:862,:1087 (fail-closed rc=124 if absent :865-873,:1080-1086) · sha256sum :1226-1227 · realpath/readlink ladder :199-204 | no | none |
| reclaim-archive | NOT A SCRIPT | — | protected PATH + skill procedure (see B5-5) | n/a | n/a |
| ensemble.spec | no shebang (line 1 `# -*- mode: python -*-`) | PyInstaller spec | see B3 | n/a | none |
Totals: 16× #!/bin/bash, 3× #!/usr/bin/env bash, 1× #!/bin/sh (disk_sweep_fence.sh — dash -n clean; closure pass C-2 corrects the earlier 18/2/1/3 count and the "with bashisms" label), 4× #!/usr/bin/env python3. ZERO Windows arms anywhere.
uname-dispatch precedent (exact shape, 13 sites): `case "$(uname -s)" in Darwin|*BSD*|*bsd*) <BSD form> ;; Linux|GNU*|*GNU*) <GNU form> ;; *) refuse (fail-closed, "BSD or Linux required") ;; esac` — sites lib.sh:524 _cooldown_until_iso, :961 _iso_to_epoch, :4362 _lock_mtime_epoch, :7296 atomic_flip, :12230 retention mtime; launcher.sh:618 _js_iso_to_epoch, :2301 _js_count_rollback, :3322 mtime, :3472 _js_flip_current, :4174 epoch→ISO; pointer-alias-repair.sh:92; adopt-unit.sh:232; stop-ensemble.sh:770; install-dir-guard.sh:503; promote.sh:177. Rationale in-code (lib.sh:505-511, :953-958, :7287-7292): families are SELECTED never `||`-chained, because a chain turns "wrong family ran" into "the stamp silently became NOW" (a disarmed anti-flapping window). One test-only override: _COOLDOWN_DATE_UNAME (lib.sh:513-524).
Surviving CHAINED forms (3 sites, outside the ceremony core): pointer-alias-repair.sh:78, :86, :113 (stat -c … || stat -f … — GNU-first, so GNU correct, BSD falls through; noisy but functional). executor_family.sh:630-641 is a LADDER not a chain (BSD stat -f %m first, numerically validated, GNU fallback) 🟢 safe.
Stale POK refs — all four corrected: lib.sh:86 → the stamp region comment; _iso_to_epoch moved to :961-973 — CLOSED (uname dispatch + fail-closed). lib.sh:709 → _run_bounded_step(); the cooldown arm moved to :519-545 (_cooldown_until_iso) — CLOSED (two-arm + _COOLDOWN_DATE_UNAME). lib.sh:7361 → an `fi` inside atomic_flip pointer-alias asserts; retention stat dispatch moved to :12230-12236 — CLOSED (stat -f '%m'/stat -c '%Y' selected). launcher.sh:1227 → `if [ "$rc" -ne 0 ]` inside the journal awk heredoc; the launcher dispatches live at :618/:2301/:3322/:3472/:4174 — ref INVALID; the launcher has FIVE dispatches.

## B2 — systemctl / systemd-run / journalctl / loginctl / launchctl
Executed counts: lib.sh systemctl 16 · systemd-run 2 · launchctl 6 · journalctl 0 (6 log-string mentions) · loginctl 0. boot_smoke.sh systemctl 5 · systemd-run 6. stop-ensemble.sh systemctl 5. adopt-unit.sh systemctl 4. promote/rollback/restart/status/executor_family/install-dir-guard/launcher/watchdog-watcher/protection/*/deploy.sh: 0 each.
| file:line | verb | owning path | boot-critical |
|---|---|---|---|
| lib.sh:7166 | show -p MainPID --value | pre-stop MainPID capture | no |
| lib.sh:7869 | show -p ActiveState -p SubState -p MainPID | hand-back unit-state probe | no |
| lib.sh:8509 | show -p ControlGroup --value | unit cgroup lookup | no |
| lib.sh:8560 | stop | unit stop before pointer flip | YES (promote) |
| lib.sh:8565 | start | unit start after pointer flip | YES (promote) |
| lib.sh:8899 | reset-failed | hand-back pre-start | no |
| lib.sh:8951 | is-active | hand-back liveness | no |
| lib.sh:9054 | start | hand-back service restore | YES (post-flip) |
| lib.sh:9412 | is-active | restart_via_launcher no-op detect | YES (restart) |
| lib.sh:9464 | start | scope-arm start (ENSEMBLE_RESTART_UNIT) | YES (restart) |
| lib.sh:10480 | $@ (_df_systemctl) | supervision dual-fight probe | no |
| lib.sh:10744 | show -p ControlGroup | preflight self-cgroup containment | no |
| lib.sh:11434 | show -p MainPID --value | gate attribution | no |
| lib.sh:11444 | show -p ControlGroup --value | gate attribution | no |
| lib.sh:13111 | $@ (_watchdog_probe_read) | watchdog timer probe | no |
| lib.sh:13346 | stop (timer) | watchdog-hold pause | no |
| lib.sh:13386 | start (timer) | watchdog-hold re-arm | no |
| lib.sh:13395 | stop ($rt_unit.timer) | restore-transient cleanup | no |
| adopt-unit.sh:568 | daemon-reload | adopt-unit | no |
| adopt-unit.sh:578 | enable --now | adopt-unit | no |
| stop-ensemble.sh:753 | is-active | stop pre-probe | no |
| stop-ensemble.sh:757 | show -p MainPID --value | stop pre-probe | no |
| stop-ensemble.sh:794 | stop | unit-owned stop | no |
| stop-ensemble.sh:820 | kill | SIGKILL escalation to unit cgroup | no |
| boot_smoke.sh:385,:389,:426,:441,:447 | --user show -p ExecMainStatus / --user stop / --user is-active / --user show -p MainPID / --user … | smoke | no (test) |
| systemd-run lib.sh:13298 | --on-active=<ttl> --unit=<u> | watchdog-hold timer arm | no |
| systemd-run lib.sh:13428 | same (restore) | watchdog-hold restore | no |
| systemd-run boot_smoke.sh:438 | --user --unit=… | smoke cgroup | no (test) |
| systemd-run upgrade_journal.py:6017-6060 | [--user] --unit=<u> --wait --collect [--uid/--gid] --property=Restart=no --property=StandardOutput=append:<log> --setenv=K=V -- <argv> | upgrade executor (self-service promote) | YES (tool lane) |
| systemd-run upgrade_journal.py:5927-5928 | --user --unit=<probe> /bin/true | executor probe | no |
| launchctl lib.sh:7556 | list | _supervision_launchd_detect label dump | no |
| launchctl lib.sh:7568 | print gui/<uid>/<label> | per-job program-ownership probe | no |
| launchctl lib.sh:7603 | bootout <domain>/<label> | _supervision_launchd_bootout (pre-flip stop) | YES (Darwin promote) |
| launchctl lib.sh:7927 | bootstrap <domain> <plist> | _supervision_launchd_bootstrap (post-flip start) | YES (Darwin hand-back) |
| launchctl lib.sh:7992 | print gui/<uid>/<label> | live plist-path probe | no |
| launchctl lib.sh:8214 | command -v "$LAUNCHCTL_BIN" | executor detach: resolve binary by PATH | no |
| launchctl lib.sh:8247 | bootout <domain>/<label> (inside the generated wrapper plist) | executor self-detach teardown | no |
| launchctl lib.sh:8285 | bootstrap <domain> <plist> | executor detach launch | no |
| launchctl lib.sh:9805-9810 | print | _supervision_launchd_job_pid | no |
| journalctl upgrade_journal.py:5516-5540 | --no-pager --output=short-iso -n N [-u <unit>] | arm-time evidence capture (shutil.which probe; None if absent) | no |
| loginctl | 0 OCCURRENCES TREE-WIDE 🟢 | — | — |
Boot-criticality: launcher.sh invokes ZERO systemctl/systemd-run/journalctl/launchctl. Its port probe is a bash builtin (/dev/tcp, :2944-3047); liveness is kill -0 (:3251-3290); symlink resolution is a readlink loop, not readlink -f (:164-176); locking is mkdir-CAS (:3170). All restart policy lives inside the launcher — the supervisor adds a second policy layer only.
Unit ↔ plist mapping: systemd (scripts/systemd/ensemble-daemon.service) → macOS (scripts/com.ensemble.prod.plist):
Type=simple/ExecStart :103-106 → ProgramArguments=[/bin/bash, INSTALL_DIR_PLACEHOLDER/launcher.sh] :105-109 (same shape); Restart=on-failure :109 → KeepAlive{SuccessfulExit=false, Crashed=true} :120-125 (equivalent); RestartSec=10 :110 → ThrottleInterval=10 :129-130 (equivalent); RestartPreventExitStatus=78 :110 → NO ANALOG (plist :59-65 documents it) = GAP-1 (exit 78 re-execs one no-op pass per interval); SuccessExitStatus=143 :111 → INVERTED (143 nonzero ⇒ restart) = GAP-2 (stop = bootout, never bare SIGTERM); TimeoutStopSec=90 :112 → no knob = GAP-3 (budget carried by launcher CHILD_STOP_WAIT_S=70); KillMode=mixed :112 → launchd default TERM→KILL (equivalent); StandardOutput/Error=journal :113-114 → StandardOutPath/StandardErrorPath :134-138 (file, not journal); Environment= (zero-env contract :20-26) → EnvironmentVariables{PATH=…} :111-115 (macOS must POSITIVELY SUPPLY PATH); WantedBy=multi-user.target :116 → RunAtLoad=true :117-118 (session-scoped, no boot catch-up); — → watchdog com.ensemble.watchdog.plist StartInterval=300 :71-72, RunAtLoad=true :73-74 (macOS-only twin).

## B3 — Release layout, pointer, PyInstaller, frontend, Go
Layout (stage.sh:5-40): releases/<ver>/{ensemble-prod, agents/, frontend/dist/, launcher.sh, config.yaml, scripts/upgrade/*, daemon/plugin_subsystem/} + provenance sidecars dist/ensemble-prod.build-provenance.json (:685) and frontend/dist/frontend/browser/index.html.build-provenance.json (:360-363). Build: stage.sh:269-284 (rm -rf build/ + uv run python -m PyInstaller ensemble.spec); NEVER make build/make pyinstaller (:83 — ensure-latest would yank the branch). Frontend via _build_frontend.sh (npm run build + sidecar); stage refuses a UI-less release (:351-354).
`current` pointer flip: atomic_flip lib.sh:7293-7310 → ln -sfn "releases/$ver" "$INSTALL_DIR/current.new.$$" (:7308) → mv -h -f (BSD) / mv -T -f (GNU), uname-selected (:7296-7304). Launcher carries a byte-identical standalone twin _js_flip_current launcher.sh:3467-3489. A SECOND alias releases/current is ceremony-owned: lib.sh:7326, maintenance :7320-7365, repair CLI pointer-alias-repair.sh. Reads use BARE readlink (no -f): lib.sh:4728,:6240,:7348,:7373,:12129,:12132,:12153,:12750; rollback.sh:85; launcher.sh:4537,:5039,:5580.
state.json schema (lib.sh:1527-1555, journal_path() :1527): {"current": "<ver>|null", "previous": "<ver>|null", "in_flight": null, "rollback_window_count": {"24h": 0, "window_start": null}, "cooldown_until": null, "quarantined": [], "history": []}. `previous` is a JOURNAL FIELD, not a symlink. Retention RETENTION_KEEP=3 (lib.sh:422); retention_evict :12086+; rollback reads readlink (:85) + journal previous (rollback.sh:428, :438), then launcher_swap (:359) + journal_set_current (:438).
Install-dir derivation (mostly NOT hard-coded): upgrade_tools.py:376 _LIVE_INSTALL_DIR_NAMES, :384-398 _normalized_home() (Path.home() + trailing-slash strip), :400+ _install_root_candidates, :427+ _canonical_install_root; shell twin lib.sh:1002-1015 _install_dir_candidates (HOME-derived, Layer-1-tolerant). Launcher derives from its own symlink-resolved location launcher.sh:179-193 (ENSEMBLE_INSTALL_DIR override). ONLY 2 hard-coded /home/nea literals in the machinery: lib.sh:7408, pointer-alias-repair.sh:10.
PyInstaller: ONE-FILE EXE(pyz, a.scripts, a.binaries, a.zipfiles, a.datas, [], name='ensemble-prod', …) ensemble.spec:132-152; console=True :146, upx=True :142, runtime_tmpdir=None :144, runtime_hooks=['rthook_tiktoken.py','rthook_ssl.py'] :114, binaries=[] :8, datas= :9-41, hiddenimports= :42-113, excludes= :115-123. NO Linux-only artifact; NO arch gate (0 hits for uname -m/uname -p/dpkg --print-architecture). Built PER-HOST, never cross-built (stage.sh:272). rthook_ssl.py re-points _ssl at bundled certifi on both macOS and Linux.
Frontend: Node toolchain (npm install && npm run build, Makefile:201-203) → frontend/dist/frontend/browser/.
Go: NOT IN THIS REPO. 0 .go files; 0 go build/GOOS/CGO_ENABLED in Makefile/scripts/launcher/dev/deploy. llmproxy appears only as a POK payload target (scripts/pok/payload_llmproxy.py:69, seed_llmproxy_payload.py:2). 🔴 The Go build surface belongs to the related project /home/nea/Code/opensource-projects/llm-supervisor-proxy — outside this worktree.

## B4 — Scripts-pin / ARM-CLEAN / worktree census / Option B / locked
| Item | Receipts | Verdict |
| Floor-commit guard | const upgrade_tools.py:4932; shell twin lib.sh:105; consumers :4273,:4338,:4362; vocabulary :4973 Literal["arm","warn","refuse"]; arm-time guard :5100-5175; ancestry = git merge-base --is-ancestor at upgrade_tools.py:5139-5140, :5529-5530, :5569-5570, lib.sh:802, executor_family.sh:677; supporting rev-parse --verify :5100, diff-index --quiet :5115, cat-file -e <sha>^{commit} :5564/lib.sh:763, cat-file -e <t>:<path> :5581 | PURE GIT — portable 🟢 |
| ENSEMBLE_UPGRADE_SCRIPTS_DIR | upgrade_tools.py:2314-2350 (env → Path(__file__).parents[2]/scripts/upgrade → <install>/scripts/upgrade; first with lib.sh); executor_family.sh:426-437 (env → .env pin → EMPTY, no fallback) | no hard-coded fallback 🟢 |
| wt.active.*/wt.claim.* census | writers = AGENTS ONLY (agents/leader/workflow.md:94; agents/sonic-leader/rule.md:33 + tools_note.md:14; agents/giter/workflow.md:79,:95,:97; agents/sonic-developer/tools_note.md:13 + workflow.md:118); 0 daemon writers; readers scripts/maintenance/retire_stage_trees.sh:283-294,:96, disk_reclaim_eligibility.py:1395,:1383,:1244-1258; disk_sweep_fence.sh:471 EXPLICITLY EXCLUDES it | PRIMARY input, not fallback 🟢 |
| Census fail-closed rule | scripts/maintenance/retire_stage_trees.sh:39-42 (header), :326-331 (ownerships=(), census_complete=False), disk_reclaim_eligibility.py:1250-1258, :1383-1392 (census_read_is_complete = bool(rows)) | missing/empty ⇒ OWNERSHIP_UNKNOWN ⇒ REFUSE 🟢 |
| Option B "remove-at-stage-success" | 0 code hits for `Option B\|remove-at-stage-success\|stage-success` in scripts/, upgrade_tools.py, upgrade_journal.py, test/packs/; SPEC ONLY: docs/runbooks/stage-tree-lifecycle.md:1,:12,:417-421, disk-stage-tree-retire.md:154,:165-177, agents/ari/skills-template/resource-threshold-response.md:164,:285 ("UNIMPLEMENTED") | SPEC ONLY — NOT IMPLEMENTED 🔴 |
| Option B's instrument (exists) | scripts/maintenance/retire_stage_trees.sh ships in the payload (executor_family.sh:122,:178; upgrade_journal.py:5298); promote_outcome.py 188 lines, TERMINAL_EVENT_NAMES :36, NO /proc, NO subprocess, NO lsof | exists; no promote-success hook calls it 🟡 |
| S3 exclusions (spec) | stage-tree-lifecycle.md:288-331 — canonical checkout; -base trees (*-base, *-base2, *-base-<sha>, *l3base); agents-ensemble; any tree holding latest; any locked tree | spec |
| `locked` refusal | parsed scripts/maintenance/retire_stage_trees.sh:484-485; recorded :458; APPEARS IN NO reasons.append (:412-445) — independently verified | SPEC-VS-CODE DIVERGENCE 🟡 |
| ARM-CLEAN | token exists ONLY IN PROSE (PACKS.md:1224,:1232,:1261,:1269,:1417; RESULTS/2026-11-09-v0297-staging.md:25,:176; RESULTS/2026-11-08-v0293…:20,:33); no code computes it; the rc is merge-base --is-ancestor rc=0; "arm" = the verb arm (upgrade_tools.py:4973); NO architecture probe anywhere | MISNOMER 🟢 |
| git worktree verbs | list --porcelain scripts/maintenance/retire_stage_trees.sh:467-486, disk_sweep_fence.sh:1087; remove <path> :582 NO --force (header :65-68); add NOT in scripts/ or daemon/ (agent verb — agents/giter/workflow.md:79); prune NEVER in live code (only prohibitions :67, disk_reclaim_eligibility.py:94); lock NEVER called | portable 🟢 |
| Locks | flock ABSENT from scripts/maintenance/ (0) and from the ceremony path (lib.sh:71, executor_family.sh:473,:604 are comments saying NOT used); real locks are mkdir-CAS: executor_family.sh:492-495, :538-545 (ln CAS steal), :614 (kill -0), launcher.sh:3170, upgrade_tools.py:5628-5640 | portable 🟢 |

## B5 — Retire census, ownership, D4, /proc, held axis
1. Every /proc read: scripts/maintenance/retire_stage_trees.sh:97 (PROC_ROOT="/proc"), :110 (--proc-root TEST SEAM only), :296-307 (scan_proc; os.listdir :301-303 → proc-census-unreadable:<ExcType>), :333, :341, :345-347, :361-364, :428-437; disk_reclaim_eligibility.py:1799-1808 (os.listdir), :1800-1801 (OSError ⇒ visibility="partial"), :1813 (<pid>/cmdline), :1829-1846 (os.readlink <pid>/cwd + <pid>/exe), :1868-1885 (<pid>/stat field 22), :1859-1865 (full|partial). disk_sweep_fence.sh: 0 /proc reads. promote_outcome.py: 0 /proc, 0 subprocess. lsof/fuser in retire/reclaim: 0 🟢 (lsof lives elsewhere: lib.sh:8106, stop-ensemble.sh:498/552, deploy.sh:209).
2. Ownership tests — PURE KV, no filesystem uid: grep "getuid|st_uid|stat -c %u|ls -ld|test -O|id -u|geteuid" → 0 ACROSS ALL THREE FILES. lane_ownerships_from_kv_rows :1395-1431 (state ∈ {active,claimed,running,open} ⇒ ALIVE; {closed,released,done,retired,merged} ⇒ DEAD; else UNKNOWN; owner_pid always None :1424); evaluate_lane_ownership :1230-1281; constants :292-296, :341-348; executor IMPORTS the vocabulary scripts/maintenance/retire_stage_trees.sh:157-175 (failed import ⇒ fail closed), :369-374.
3. Behavior when /proc is ABSENT — PERMANENT NO-OP ON macOS: os.listdir("/proc") → FileNotFoundError ⊂ OSError → caught :303 ⇒ (None,None,"proc-census-unreadable:FileNotFoundError") ⇒ proc_table=None (:333) ⇒ proc_complete=False (:341) ⇒ held_pids→None (:345-347) ⇒ "held=unknown(proc-census-unavailable)" (:433) ⇒ proc_reason() (:437) ⇒ verdict="REFUSE" (:441). Refusal strings: proc-census-unavailable(ownership-vocabulary-import-failed) :299 · proc-census-unreadable:<Exc> :303 · proc-census-partial(inspected=<n>/of=<m>,unreadable=<k>)+unknown-held :363-364 · held=unknown(proc-census-unavailable) :433 · ownership=OWNED_BY_LIVE_LANE|OWNERSHIP_UNKNOWN|unavailable(…) :369-374 · no-census-source :285 / census-unreadable:<Exc> :290 / census-not-a-json-object :292 · D4-protect(commits-nowhere-else:<n>) :418 · unpushed=unknown(cannot-verify-origin/latest) / unpushed=<n> :419-421 · dirty=<n> :422 · successor-unproven(…) :266-274. NET: --apply removes NOTHING. The visibility="partial" path at :1800-1801 is UNREACHABLE from the executor (the OSError is caught at :302 BEFORE read_process_table).
4. D4 protect class — PURE GIT: definition disk_reclaim_eligibility.py:108-116; vocabulary D4_ELSEWHERE :367, D4_NOWHERE_ELSE :371, D4_UNKNOWN :375, D4_REFUSAL_REASON :382; D4 ≠ unpushed (:355-360); COMPUTATION scripts/maintenance/retire_stage_trees.sh:404-406 `git rev-list --count <head> --not --branches --tags --remotes` ⇒ refusal :417-418; absolute exceptions (a) D4 :30-32, (b) UNPUSHED :33-34; unpushed axis :392-398, dirty axis :391 — all pure git. The core never runs git ("purity pin (no subprocess, no shutil, no removal API)" :127; reachability evidence is an INPUT :126).
5. reclaim-archive — NOT A SCRIPT: git log --all -S"reclaim-archive" -- scripts daemon/tools → 1 commit 127af7fc4 (adds skill templates only); git log --all --name-only | grep -i reclaim-archive → EMPTY. Protected path + skill procedure: worktree-reclaim.md:58, :104-108 (Android system.img 4,306,501,632 B; AVD qcow2 2,082,471,936 B; /home/nea/reclaim-archive), :119, :404-408 (mode 700); resource-threshold-response.md:110,:117; lane-disk-sweep.md:60,:80. GNU-ONLY IDIOMS IN SKILL TEXT: worktree-reclaim.md:112 → `… | xargs -0 -I{} stat -c %Y "<t>/{}"` + `find <t> -newermt '<now-14d>'`; lane-disk-sweep.md:162 → `find <p> -newermt <now-48h> -print -quit`. THE SCRIPTS SOLVE THIS (executor_family.sh:630-641, lib.sh:4358-4366) — THE SKILLS DO NOT 🔴.

> ⚠️ **SUPERSEDED (closure pass) — the retire VERDICT line number.** Item 3 above cites the verdict as `:441`. **`:441` is the OWNERSHIP gate** (`if own_reason: reasons.append(...)`); **the verdict line is `:446`** — `verdict = "REFUSE" if reasons else "RETIRE"`. The raw item text is preserved verbatim for provenance; `:446` is authoritative.

## B6 — Release/promote shell primitives beyond the pointer flip
| Primitive | Sites (code lines) | Portable? |
| stat -c ↔ stat -f | lib.sh:4364 / :12232 (INSIDE uname dispatch); executor_family.sh:632/:634 (LADDER); UNCONDITIONAL/CHAINED: pointer-alias-repair.sh:78,:86,:113; scripts/protection/ensemble-promote:129-130 (stat -c '%A'/'%U') | 🟡 4 unconditional GNU-only sites |
| date -j debt | lib.sh:519-545 _cooldown_until_iso (two-arm); lib.sh:961-973 _iso_to_epoch; launcher.sh:618-627, :2301-2315, :4174-4179 | CLOSED 🟢 |
| shasum vs sha256sum | lib.sh:978 _sha256() { shasum -a 256 … } (macOS-native, NO GNU fallback — :5288 "broader sha256sum/openssl capability-detection is a follow-up"); batched lib.sh:5080 xargs -0 -n 500 shasum -a 256; GNU sha256sum (15 code sites): pointer-alias-repair.sh:72,:108, disk_sweep_fence.sh:1226-1227, run_disk_inflight_detector.sh:118,:138, security-audit/{scan-offline:92,provision:45,mirror-refresh:63} | 🔴 the ceremony hashes with shasum; macOS lacks sha256sum; minimal Ubuntu may lack shasum |
| readlink -f | scripts/maintenance/retire_stage_trees.sh:121, scripts/protection/ensemble-promote:101 (code avoids it elsewhere: lib.sh:984-985 _canon_dir) | 🟡 2 sites |
| timeout | AVOIDED in the ceremony core by _run_bounded (lib.sh:6680-6760, "Why NOT GNU timeout(1)") and _js_run_bounded (launcher.sh:3199+); used unconditionally in disk_sweep_fence.sh:840,:862,:1087 (fail-closed when absent) and security-audit/mirror-refresh.sh | 🟡 |
| flock | boot_smoke.sh:231 (flock -x 9), protection/ensemble-install-snapshot.sh:64 (flock -n 9) — BOTH Linux-only; ceremony uses mkdir-CAS | 🔴 2 sites |
| setsid | boot_smoke.sh:478; Python upgrade_journal.py:6479-6489 (start_new_session=True ≡ setsid) | 🟡 |
| mv -h/-T | lib.sh:7296-7310, launcher.sh:3472-3489, pointer-alias-repair.sh:92-95 | 🟢 dispatched |
| lsof | lib.sh:7023,:8734,:8738,:9438,:9778-9790 (lsof -ti:$PORT -sTCP:LISTEN); stop-ensemble.sh:498,:552,:701,:759; deploy.sh:209,:221,:438 | 🟡 (present on both; absent in minimal containers) |
| getent/dscl | install-dir-guard.sh:551 (getent) → :554 (dscl) → :557 (/home/<u>) | 🟢 3-way ladder |
| nohup | lib.sh:9506, deploy.sh:387,:393 (fresh-install unsupervised) | 🟡 |
| id -u | lib.sh:7519 (launchd domain gui/$(id -u)), :8179; watchdog-watcher.sh:336 | 🟢 POSIX-ish |
| bash-4+ constructs | declare -A 4 (pytest_basetemp_proof.sh:538,:539,:857,:858 — TEST HELPER only); BASHPID 9 use-lines + 2 comment lines (executor_family.sh:540,:546,:565,:588,:698 — 5 explicit `${BASHPID:-$$}`; lib.sh:1987,:3855, launcher.sh:1519,:1827 — 4 bare `$BASHPID`; the 2 comment lines are lib.sh:1985, launcher.sh:1517) ⇒ all degrade on bash 3.2; mapfile/readarray/coproc/local -n/wait -n/read -N/${x@Q}/${var,,} 0 EACH | house targets bash 3.2 🟢 (lib.sh:984,:1000; launcher.sh:634,:2855,:3032) |
| [[ ]] / (( )) / =~ / pipefail / PIPESTATUS | ~113 / 72 / 8 / 3 / 2 (scripts/) | bash-only, not POSIX |
| Shebangs | #!/bin/bash 162 · #!/usr/bin/env bash 87 · #!/bin/sh 10 · #!/usr/bin/env python3 76 · #!/usr/bin/env python 4 · other 1 | — |
| #!/bin/sh files (closure pass C-2 correction) | scripts/maintenance/disk_sweep_fence.sh — the ONLY #!/bin/sh file of the three named here; tests/test_boot_sweep_commit_and_continue.sh and tests/test_launcher.sh are #!/bin/bash (mislabelled above as #!/bin/sh) | disk_sweep_fence.sh parses clean under dash -n (no [[ ]]; the [[:space:]] tokens are POSIX classes) — runtime audit under dash OPEN; no file here relies on /bin/sh=bash |
Userland counts (scripts/ | tests/, code lines): systemctl 98|531 · systemd-run 21|105 · journalctl 10|28 · launchctl 47|87 · timeout 193|6251 · lsof 50|197 · flock 5|12 · setsid 6|69 · getent 4|1 · fuser 1|12 · readlink -f 5|8 · realpath 7|66 · stat -c 10|3 · stat -f 12|4 · sha256sum 16|49 · shasum 23|71 · date -d 2|9 · date -j 12|33 · date -v 1|1 · date +%s 15|119 · pgrep/pkill 15/0|35/145 · id -u 17|15 · du -s 0/5/0 · nproc 0|42 · free 33|315 · ps -o/ps eww 9/0|11/6 · mktemp -d 20|356 · xargs -r/-0/-P 0/1/0|1/3/0 · sed -i 3|25 · /dev/shm/loginctl/md5sum/install -D/cp -c 0|0.

## B7 — Bash/userland assumption counts
| Class | Count (scripts/ code lines) | Verdict |
| bash-only syntax ([[, ((, =~, pipefail, PIPESTATUS) | ~198 | requires bash, not POSIX sh |
| bash-4+ syntax | 4 (declare -A, test helper) + 9 (BASHPID, degrading) | bash 3.2-SAFE BY DESIGN |
| systemd family (systemctl+systemd-run+journalctl) | 129 | Linux-only |
| launchd family (launchctl) | 47 | macOS-only |
| GNU coreutils (timeout, stat -c, sha256sum, readlink -f, sed -i, xargs -r) | ~225 | needs shim/ladder on macOS |
| BSD/macOS (stat -f, date -j, shasum) | ~47 | needs dispatch on Linux |
| util-linux (flock, setsid, getent, fuser) | ~13 | Linux-only |
| procps (free, nproc, pgrep/pkill) | ~48 | Linux-leaning |
| /proc reads | ~30 (lib.sh ×10 + retire/reclaim + boot_smoke) | Linux-only |
| POSIX-portable (mktemp -d, id -u, date +%s, nohup, readlink, lsof) | ~130 | both |

## B8 — Tool vocabulary: daemon/tools/bash.py + shell-outs + test-pack harness
daemon/tools/bash.py (2,073 lines) — spawn shape: exec vs shell — create_subprocess_exec for list :1506; create_subprocess_shell for string :1516; SHELL RESOLVED = /bin/sh (dash), NO executable= override (0 hits), NO login shell; session — start_new_session=True only when sys.platform != "win32" :1416-1418; stdio — temp FILES via tempfile.mkstemp :1427-1443 (not pipes); env chain — _apply_spawn_boundary → _resolve_secret_markers → _kms_resolve_env → reaper stamp → foreign-stamp strip :1467-1481; rlimits — NONE (0 hits for preexec_fn/RLIMIT/resource./prlimit/nice/ionice); Windows arm — only `taskkill /F /T /PID` in BashProcessRegistry._kill_group :735-745; /proc touch — :1541-1556 → os.getpgid :1543-1545 → _read_proc_start_time (/proc/<pid>/stat f22) :439-470 → _read_proc_vm_hwm_kb (/proc/<pid>/status VmHWM) :482-500; NONE on macOS/Windows (:1353-1358); NEVER reads /proc/<pid>/environ; the claimed bash.py:414 is inside _sanitize_command_for_registry :352-437 — a STRING field, NOT the /proc touch.
THE GUARD IS A DENY/INTENT GUARD — NO ALLOW-LIST EXISTS: 0 hits for ALLOWED_COMMANDS/allowed_commands/command_allowlist/shell_vocabulary across daemon/. daemon/tools/_systemctl_guard.py: LIVE_NAME_PATTERNS :202-209 (ensemble-prod, ensemble-daemon, ensemble-main, ensemble-demo, agents-ensemble, ens); MEANINGFUL_PATH_PATTERNS :211-217; SYSTEMCTL_READONLY :219-240 (status show is-active is-enabled is-failed is-system-running cat list-units list-unit-files list-sockets list-timers list-jobs list-machines list-dependencies list-automounts list-paths get-default show-environment help); SYSTEMCTL_MUTATING :242-283 (stop restart kill disable mask reload daemon-reload enable start try-restart isolate clean freeze thaw preset preset-all revert link edit import set-property unset-property add remove reload-or-restart try-reload-or-restart reenable unmask reset-failed daemon-reexec set-environment unset-environment add-wants add-requires); PROTECTED_WRAPPER_NAMES :284 ("stop-ensemble.sh"); SUPERVISION_MARKER_VAR/_MANAGED_PREFIX :291/:294 (ENSEMBLE_SUPERVISION_RESULT / UNIT_MANAGED:); OPTION GRAMMARS :300-311, tables :446-560 (systemd-run :500, watch, xargs :453, ssh :480, env :513, sudo/doas :528, timeout :546, nice :548, ionice :550, stdbuf :552); _WRAPPER_WORDS :429 (sudo doas env command exec nohup setsid stdbuf nice ionice time builtin busybox chronic unbuffer); _WRAPPER_ARG_WORDS :434 (timeout nice ionice stdbuf); _COMMAND_STRING_RUNNERS :442 (su runuser); _ARGV_RUNNERS :446 (systemd-run watch); _SCHEDULERS :476 (at batch crontab); _SHELLS :432 (bash sh zsh dash ksh ash fish mksh); pkill overlay bash.py:1388-1394, :2053-2073 (kill-like refusal unless ENSEMBLE_FENCED_TEST_CONTEXT, ambient-only); launchctl IN GUARD = 0 (Linux-only concept, no launchd analogue).
Other shell-outs (argv + gate): proc_tools.py:857-863 ["ps","eww","-p",pid] (darwin/freebsd :707-708); proc_tools.py:897-903 ["ps","-p",pid,"-o","command="] (darwin heuristic); proc_tools.py:705-706 /proc/<pid>/environ (linux); :713-716 fail-open None; :1709-1735 spawn (start_new_session when ≠ win32); service_spawner.py:196-203 Popen(start_new_session=True) (POSIX); service_spawner.py:268-283 get_process_start_time — WIN32 raises NotImplementedError :268-270, linux :274-276, darwin :276-282; service_spawner.py:342-349 ["ps","-o","lstart=","-p",pid] (darwin); :443-450 ["ps","-o","stat=","-p",pid] (darwin); bash_spawn_reaper.py:326-345 ["ps","-o","lstart=","-p",pid] (darwin/freebsd); :496-530 ["ps","-axo","pid=,pgid=,state="] (darwin/freebsd); :309-324,:386-402,:462-495 /proc/uptime, /proc/<pid>/stat, /proc/* scan (linux); :556 /proc/<pid>/environ (the daemon's only environ read, linux); proc_readers.py:410,:469-500 shutil.which("ps") → _run_ps (darwin fallback); :507,:523,:541 ps -o rss=,vsz= / ps -M / /dev/fd (darwin); :600-640 read_daemon_snapshot dispatch (linux /proc+cgroup vs darwin ps); port_holder.py:105-176 /proc/net/tcp{,6} parse — NO non-/proc arm (no lsof, no ss) 🔴; boot_subprocess_sweep.py:358,:344-347,:401 /proc census (no /proc ⇒ no-op); upgrade_journal.py:4876-4900 ["systemctl",("--user")?,"show",unit,"-p",LoadState,…] (linux); :5516-5540 journalctl (shutil.which probe); :6017-6060 systemd-run (linux); :6367-6381 / :6479-6489 Popen(start_new_session=False/True) fallbacks; upgrade_tools.py NO direct subprocess; system_log_tools.py NO journalctl/subprocess (file reads); stdio_wrapper.py:96,:205-215,:783 _PROC_ROOT=Path("/proc"), scan_mcp_child_pids → [] when absent, registry.register — SILENT NO-OP, not a break; filesystem.py:1740 _LOCK_KEY_CASE_INSENSITIVE = (sys.platform == "darwin"); workspace_guard.py:140 os.name == "nt" arm (Windows); repo-wide taskkill|wmic|powershell|cmd.exe → only bash.py:741 + workspace_guard.py:140.
Test-pack harness: scripts/run_tests_scrubbed.sh (370 lines) is the ONLY scrubbed runner (NO tests/packs/run_tests_scrubbed.sh — verified by ls); per-var env -u scrub :56-93 (not env -i), leak gate via compgen -v :112-144, scratch root .pytest-scratch/ENSEMBLE_PYTEST_SCRATCH_ROOT :315; root conftest.py + tests/conftest.py carry scratch-root logic. 55 .sh packs (72 files in dir). GNU-only hits ≈427 comment-inclusive; code-line-only recount top packs: handback_verify_budget_test 12 · rollback_target_chain_parity 24 · preflight_watchdog 13 · promote_handback_halt_serving_green 3. ONLY 3 PACKS uname-dispatch: handback_verify_budget_test.sh, preflight_base_scale_measure.sh, watchdog_hold_test.sh. stat -c in 2 packs; sha256sum in 5 packs (journal_sidecar_unit ×5, rollback_target_chain_parity ×6, journal_tear_injection_unit ×4, journal_defer_kind_nonterminal_unit ×2, soak_tick_counter_unit ×2).
The 12g/12h legs: in tests/test_release_journal.sh (pack row shell_release_journal, PACKS.md:2746); 12g = verify-fail ⇒ 8b routing with the LAUNCHD reason intact; 12h-A..E = the five 8b disarm arms (A no-previous, B prev-quarantined, D prev-unsafe, E F2-arm1 rollback-stop-failure via RJ_LAUNCHD_BOOTOUT_FAIL_NTH=2, C prev-missing via RJ_LAUNCHD_BOOTOUT_RM). PACKS.md:6088 records them as a "likely Darwin-only launchctl host-arch class".

## B9 — Existing capability-probe / shim patterns (the portable-vocabulary host)
| Layer | Pattern | Receipts |
| L1 | *_BIN env-override → PATH-default | SYSTEMCTL_BIN="${SYSTEMCTL_BIN:-systemctl}" lib.sh:7469 (twin stop-ensemble.sh:742, adopt-unit.sh:95); LAUNCHCTL_BIN="${LAUNCHCTL_BIN:-launchctl}" :7495; SYSTEMD_RUN_BIN="${SYSTEMD_RUN_BIN:-systemd-run}" :12956 — "PATH-resolved default so a PATH-injected stub drives scripted sequences (the mac-side test seam); env override remains for absolute pinning" :7491-7493 |
| L2 | fixture PATH shim (emulator) | tests/test_release_journal.sh:326-327 ($FIXTURE/launchctl-bin/), :437 (writes launchctl emulator: list/print/bootout/bootstrap), :342-343 (rj-stub.py daemon), :608 (chmod +x), :611-613 (export PATH="$RJ_LAUNCHD_BIN_DIR:$PATH") — the REAL _supervision_launchd_detect gate decides |
| L3 | inline command -v probes (93 across scripts/upgrade + maintenance + launcher; 34 in lib.sh) | lib.sh:854 (python3), :1847 (awk→rc 2), :2166-2168, :5049 (pgrep), :7023/:9778 (lsof), :9899 (ps), :13291/:13425 (systemd-run→"degrading to containment"), install-dir-guard.sh:551/:554 (getent/dscl) |
| L4 | capability LADDER (degrade, don't fail) | disk_sweep_fence.sh:199-204 (realpath→readlink hoisted) + :414-422 (realpath→realpath -m→readlink -f→raw); executor_family.sh:630-641 (BSD stat -f %m → GNU stat -c %Y, numerically validated); lib.sh:985-986 _canon_dir (cd+pwd -P, "no readlink -f on stock macOS"); lib.sh:6680-6760 _run_bounded + launcher.sh:3199+ _js_run_bounded (replaces GNU timeout) |
| data file | NONE — no allow-list / per-platform flag set exists | 0 hits for ALLOWED_COMMANDS/command_allowlist/shell_vocabulary; no shims/, bin/, wrappers/, platform/ dir; no platform knob in config.py/settings_tools.py |
Sketch — portable flag set / capability probe (≈10 lines, no implementation): probe once, hoist, cache: has_timeout | has_sha256 | has_stat_gnu | has_mv_nofollow | has_flock | has_proc | has_portowner | has_supervisor; resolve: timeout→ GNU timeout | gtimeout | python-wrapper; sha256→ sha256sum | shasum -a 256 | hashlib; stat_mtime→ stat -c %Y | stat -f %m | os.stat; mv_nofollow→ mv -T -f | mv -h -f | os.replace; flock→ flock(1) | mkdir-CAS (house default); proc→ /proc | ps arm | UNAVAILABLE→refuse; portowner→ /proc/net/tcp | lsof -ti: | ss | UNAVAILABLE→refuse; supervisor→ systemd | launchd | none (launcher self-contained); collapse every GNU/BSD dialect in scripts/ + packs/ to: stat_mtime() sha256() bounded() atomic_symlink_flip() read_current_pointer() proc_cwd_of() port_holders(); the ONLY missing artifact today is the per-platform FLAG TABLE (one row per primitive × platform).

## B10 — macOS launchd lifecycle of the substrate (addendum)
| Question | Answer | Receipts |
| How is the launcher started on macOS? | A gui LaunchAgent com.ensemble.prod runs /bin/bash <INSTALL_DIR>/launcher.sh; installed by make plist-install (copies to ~/Library/LaunchAgents/, prints the bootstrap/bootout recipe) | scripts/com.ensemble.prod.plist:102-109; Makefile:426-440 (plist-install → :432 mkdir -p ~/Library/LaunchAgents, :433 cp, :437 launchctl bootstrap gui/$(id -u) …, :440 launchctl bootout gui/$(id -u)/com.ensemble.prod) |
| How is it kept alive? | RunAtLoad=true (:117-118) + KeepAlive{SuccessfulExit=false, Crashed=true} (:120-125) + ThrottleInterval=10 (:129-130); logs to data/launcher.log / data/launcher.err.log (:134-138); PATH positively supplied (:111-115) | same |
| Deliberate-stop | launchctl bootout ONLY — never bare SIGTERM (143 is nonzero ⇒ KeepAlive re-engages) | plist :52-67 (ADR-010 note); lib.sh:7587-7680 _supervision_launchd_bootout |
| Watchdog | separate com.ensemble.watchdog.plist: StartInterval=300 (:71-72), RunAtLoad=true (:73-74) — macOS-only twin of the Linux watchdog timer | same |
| Does promote/restart have a Darwin branch? | YES — a full parallel seam: supervision_classify lib.sh:10000+ yields LAUNCHD_MANAGED for launchd/auto (:10095-10110, :10130-10135); on Darwin script/nohup is REFUSED ("Darwin is fail-closed: declare 'launchd' (or 'auto') … preflight must refuse (78)" :10023-10028, :10037-10039); hand-back start arm LAUNCHD_MANAGED ⇒ _supervision_launchd_bootstrap (:9228-9270); pre-flip stop via _supervision_launchd_bootout (:7587+); executor self-detach promote.sh:177-192 re-execs the promote in a transient one-shot LaunchAgent (_executor_detach_in_tree/_executor_detach_self, lib.sh:8170-8300) | all cited |
| Detection contract | _supervision_launchd_detect (:7547-7580): launchctl list 3-col dump (:7556) → per-label launchctl print (:7568) → WHOLE-DUMP SUBSTRING match *"<install_real>/launcher.sh"* (:7527-7535, F9 documented at :5189); EXACTLY ONE job ⇒ LAUNCHD_MANAGED:<label>; zero/multiple/unresolvable ⇒ rc 1 refuse | cited |
| Drained predicate | _supervision_launchd_drained (:7019-7045) + _supervision_launchd_job_pid (:9805-9810); crash-looping job answers pid = 4294967295 (:9800 note) | cited |
P1–P4 split (substrate provides vs delegates to the service manager): P1 exit-code classification (0 clean / 75 tempfail / 78 refuse / other crash) = SUBSTRATE (launcher.sh classify_exit); P2 within-life supervision (tempfail pacing, burst abort, exit-78 refusal) = SUBSTRATE; P3 crash-level revival = DELEGATED (Restart=on-failure :109 / KeepAlive :120-125); P4 unit-inert ruling (the unit adds NO second supervisor around the launcher; NO WatchdogSec — sd_notify not wired) = DELEGATED shape, SUBSTRATE-owned policy; stop contract (single TERM) = SUBSTRATE (CHILD_STOP_WAIT_S=70) preserved by KillMode=mixed :112; env supply = SUBSTRATE (launcher.sh load_env_file; the unit carries ZERO .env-derived Environment= — the zero-env contract).

## B11 — Confirmation of the six headline corrections
1 No bash-tool allow-list exists — the vocabulary is a distributed deny/intent guard, not a policy file — CONFIRMED (0 hits for any allow-list symbol; guard tables at _systemctl_guard.py:202-560; vocabulary is implicit in prompts/skills/packs). 2 ARM-CLEAN is a misnomer — CONFIRMED (prose-only token; rc is merge-base --is-ancestor upgrade_tools.py:5139-5140; "arm" = verb :4973; 0 uname -m/uname -p). 3 reclaim-archive is a protected path + skill procedure with GNU-only stat -c %Y — CONFIRMED (no executable on any ref; worktree-reclaim.md:112 uses stat -c %Y + find -newermt). 4 Option B is spec-only; the `locked` refusal is parsed-but-unenforced — CONFIRMED (0 code hits for Option B; `locked` parsed :484-485/recorded :458, absent from every reasons.append :412-445). 5 Ownership pure-KV; D4/unpushed/dirty pure-git; only the /proc "held" axis blocks retire — PERMANENT NO-OP ON macOS — CONFIRMED (0 uid checks; git rev-list --count :404-406; macOS trace ⇒ verdict="REFUSE" :441 for every non-keep tree). 6 The *_BIN seam is the portable-vocabulary host — CONFIRMED (lib.sh:7469/:7495/:12956 + stop-ensemble.sh:742 + adopt-unit.sh:95 with the in-code "PATH-injected stub … mac-side test seam" rationale :7491-7493; exercised end-to-end by the fixture shim tests/test_release_journal.sh:326-327,:437,:608,:611-613).

> ⚠️ **SUPERSEDED (closure pass).** Item 5 above cites the retire verdict as `:441`; **`:441` is the ownership gate — the verdict line is `:446`.** The raw text above is preserved verbatim for provenance.

## Could not determine (lane B)
1 🔴 Go build surface — no Go code in this tree; llm-supervisor-proxy lives outside the worktree. 2 🔴 Windows — no prior art beyond bash.py:741 (taskkill) and workspace_guard.py:140 (os.name=="nt"). 3 🟡 Whether the missing `locked` refusal is deliberate or a defect. 4 🟡 Whether an Option B promote-success hook exists outside this repo (scheduler/timer/ari turn instruction). 5 🟡 Which "3 exclusions" was meant — 3-member protected set, 5-item S3 list (stage-tree-lifecycle.md:304-312), or 6-item RULE-3(c) list (worktree-reclaim.md:112); all three reported. 6 🟡 What "D14" denotes — every hit is the tool-layer/repository boundary; no worktree-lane D14. 7 🟡 disk_inflight_detector.py /proc — 36 "proc" substring hits are job-state vocabulary; absence recorded on a partial read. 8 🟡 D4 × dirty-tree interaction — D4 computed from porcelain HEAD sha (:404-406) while dirtiness is a separate axis (:391,:422); interaction unstated in code. 9 🟡 Per-pack GNU counts are substring-based; the code-line recount (12/24/13/3) is the stricter figure. 10 🟡 tests/packs/run_tests_scrubbed.sh does NOT exist (the scrubbed runner is scripts/run_tests_scrubbed.sh) — flagged as a dispatch discrepancy, not a gap.
<!-- LANE-B-END -->

