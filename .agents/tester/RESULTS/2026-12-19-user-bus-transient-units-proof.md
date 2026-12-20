# USER-BUS TRANSIENT-UNITS MIGRATION — FENCED LIVE-HOST PROOF (2026-12-19/20)

**Lane:** `feature/user-bus-transient-units` @ `/home/nea/ensemble-src-wt-user-bus-transient-units`
**HEAD:** `953940fbab0a3636c49e6014cb6761320518e7ac` (tree clean; 26 lane commits on base `e1fc41ff5` + clean merge of `origin/latest` `b8a92c691` + polish)
**Base for the lane delta:** `b8a92c691` — `git diff b8a92c691...HEAD` = **29 files, +4018 / −258**
**Commission:** fenced live-host proof of the user-bus transient-units migration (stage only, no promote): P1–P9.
**Host:** ensemble VM; user manager `user@1000` = `running`, `Linger=yes`, `/run/user/1000/bus` present; zero `ensemble-*` units on the user bus at start. LIVE daemon = OLD code, install dir `/home/nea/agents-ensemble`, main unit `ensemble-main.service` (MainPID 2074665) running its `ensemble-exec-*.service` units on the **SYSTEM** bus. 2 pre-existing FAILED `ensemble-upgrade-r-20261219-*` transients (rc=78) on the system bus (pre-existing residue, anomaly `6caf83d6`, minor).
**Interpreter:** `$WT/.venv` (uv sync; Python 3.14.7, pytest 9.0.2, xdist 3.8.0, pytest-timeout). Never the canonical venv.
**Tester instance:** this instance · **Evidence root:** `/home/nea/ens-scratch/tester-userbus-20261220/` (per-worker scratch dirs; logs kept).

## 0. Verdict (one line)

**Proof: P1 PASS · P2 PASS · P3 PASS · P4 PARTIAL (a,b PASS; c NV-finding) · P5a PASS · P5b PASS · P6 PASS (discrepancy documented) · P7a PASS · P7b PASS (693 pass / 1 pre-existing red attributed / 3 opt-in skips) · P7c PASS · P7d PASS (pre-existing) · P8 PASS (Phase A + gated Phase B). No blocking defect found. Findings below are non-blocking and disclosed.**

## 1. Scope decision (blast radius)

The commission prescribes the proof set (P1–P9). The lane touches 29 files: `daemon/services/ram_guard/platform/{linux_cgroup,systemd_bus,base}.py`, `daemon/services/ram_guard/spawn.py` (no — not touched; only platform), `daemon/tools/upgrade_journal.py`, `daemon/systemd_transient.py`, `daemon/config.py`, `daemon/api.py` (boot-guard gating), `daemon/services/disk_watchdog/owner_tap.py`, `scripts/upgrade/{lib,adopt-unit}.sh`, `scripts/stop-ensemble.sh`, 2 runbooks, `tests/conftest.py`, `tests/helpers/ram_guard_boot_sweep_overlay.py`, 4 packs, 11 pytest files.

**ensure.md tier note (mechanically Tier 2):** `daemon/api.py` is on ensure.md's mechanical core-seam list, so the tier rule would trigger a whole-tree dual-side leg. The commission's gate is narrower (the P7 suite list + base attribution of the one known red). **The whole-tree Tier-2 dual-side leg was NOT run** — flagged to the leader as an open item (§7). Everything else is scoped to the change set's packs.

## 2. Per-item results

### P1 — Exec lane via USER bus (real spawn path) — **PASS** (4/4 legs)
Worker `9f0dbc17-540d-4cd9-9873-a49d5545c708` · scratch `…/p1_dFNRPh`
- **Real call chain** (the same the bash tool uses): `daemon/tools/bash.py:1705 _get_ram_guard()` → `:1706 _prepare_spawn` → `daemon/services/ram_guard/spawn.py:878 prepare_spawn` → `:962 resolve_enforcer` → `LinuxCgroupEnforcer` (`platform/__init__.py:150-153`) → `:1010 MemoryRequest` → `:1025 PreparedSpawn(enforcer=…)`; `bash.py:1741 if prepared.enforcer is not None:` → `:1749 _arm_prepared` → `spawn.py:857` → `LinuxCgroupEnforcer.arm` (`linux_cgroup.py:1721`) → `build_service_argv` (`:541`) → `asyncio.create_subprocess_exec(*argv)`; `bash.py:1931 await proc.wait()` → `:1974 _classify_armed` → `LinuxCgroupEnforcer.classify` (`:1937`) → `read_unit_outcome` (`:1015`); `enforcer.release` (`:1984`) → `cleanup_unit` (`:1243`). **Nothing stubbed** on spawn/classify/release (pass-through recorders only).
- **A1 correction (2026-12-20 close-out):** the P1 rig **enters at `enforcer.arm()`** — it constructs the production enforcer (`platform/__init__.py:150-153`, exactly as `prepare_spawn` would resolve it) and calls `LinuxCgroupEnforcer.arm(...)` directly, thereby **bypassing the `bash.py:1705 → prepare_spawn` admission layer** (no `RamGuard` object: `guard.admit` / ceiling algebra not exercised; the ceiling was passed to `arm()` as production passes `prepared.ceiling_bytes`; `enforcer.probe()` skipped). The **real bash-tool chain** `bash.py:1705 → prepare_spawn → arm → classify → release` is covered end-to-end by **P8** (scratch daemon, real bash-tool call). Nothing on the spawn/classify/release path itself was stubbed.
- **Minted argv** (leg a, verbatim head): `["systemd-run","--user","--unit=ensemble-exec-migprobe-545224-auto.service","--wait","--pipe","--quiet","--property=MemoryMax=268435456","--property=MemorySwapMax=0","--property=OOMPolicy=stop","--property=KillMode=control-group","--working-directory=…","--setenv=…","--","/bin/sh","-c",<payload>]` — `--user`, **no `--uid`/`--gid`**.
- Legs (each a separate `timeout 120` venv-python process):

| leg | env | rc | cgroup path (from inside the unit) | memory.max | classification | cleanup |
|---|---|---|---|---|---|---|
| a auto | `ENSEMBLE_TRANSIENT_BUS` unset; XDG+DBUS exported | 0 | `user.slice/user-1000.slice/user@1000.service/app.slice/ensemble-exec-migprobe-545224-auto.service` | 268435456 | `ok` | both buses empty |
| b strict | `ENSEMBLE_TRANSIENT_BUS=user` | 0 | `…app.slice/ensemble-exec-migprobe-562796-user.service` | 268435456 | `ok` | empty |
| c no-env | `env -u XDG_RUNTIME_DIR -u DBUS_SESSION_BUS_ADDRESS` | 0 | `…app.slice/ensemble-exec-migprobe-564307-noenv.service` | 268435456 | `ok` | empty |
| d exit-3 | `ENSEMBLE_TRANSIENT_BUS=user`, `exit 3` | 3 | `…app.slice/ensemble-exec-migprobe-565705-user.service` | 268435456 | `unattributed` reason `exit:3` | empty |

- Leg c: the lane filled the discovery env itself (`ensure_user_bus_env`, `systemd_bus.py:151`) — client env carried `XDG_RUNTIME_DIR=/run/user/1000` + `DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus` with the ambient vars absent; the payload saw both (user-manager env).
- After each leg `systemctl --user list-units 'ensemble-exec-migprobe*' --all` → empty; system manager → empty.
- Stated limits: OOM/signal classifications quoted from code only (no OOM leg requested); `peak_bytes=null` in every leg (user manager auto-collects within ~1 s, cgroup dir gone at read time — the lane's not-found-AND-empty-Result handling correctly avoided a phantom success; client rc was the authority).

### P2 — Upgrade/restart executor via USER bus — **PASS**
Worker `7c25ba81-d6a4-426d-95b3-889a90d66a90` · scratch `…/p2_NHJaCt`
- **Safety trace:** `journal_path(install_dir)` → `<install_dir>/releases/state.json` (`upgrade_journal.py:522`); all writes redirected to `$S/fixture` (`install_dir` explicit param; `HOME=$(mktemp -d …)`); every leg printed `journal_path_resolved=…/p2_NHJaCt/fixture/releases/state.json`. Live `/home/nea/agents-ensemble` never passed to any function.
- `spawn_executor` (`:7209`): argv `systemd-run --user --unit=ensemble-upgrade-<run_id>.service --wait --collect --property=Restart=no …`; bus env filled via `ensure_user_bus_env` (`:7312-7313`).
- Legs (all `bus=user`):

| leg | unit | payload | recorded exit / classification |
|---|---|---|---|
| A | `ensemble-upgrade-migprobe-p2a-541348.service` | `/bin/true` | `observed_client_exit` 0 · journal `client exited rc=0 fast` |
| B | `ensemble-upgrade-migprobe-p2b-548600.service` | `/bin/sh -c 'exit 7'` | **rc=7** · journal row `run_id=migprobe-p2b-548600 stage=probe rc=7 source=p2-classifier(kind=observed_client_exit; unit-gone; client-observed)` |
| C | `ensemble-upgrade-migprobe-p2c-553987.service` | `cat /proc/self/cgroup; sleep 0.3` | 0 · leaf `0::/user.slice/user-1000.slice/user@1000.service/app.slice/ensemble-upgrade-migprobe-p2c-553987.service` |
| D | `ensemble-restart-migprobe-p2d-559205.service` (restart prefix) | `/bin/true` | 0 |

- **GC'd `--collect` shape re-observed** (leg B, after completion): `LoadState=not-found ActiveState=inactive SubState=dead Result=success ExecMainCode=0 ExecMainStatus=0` while the client log says `Finished with result: exit-code` / `status=7` → `classify_executor_exit` (`:5750`) gates on `LoadState=="loaded"` (`:5800`) and routes to journal-truth (7), never 0. Extra fixture checks: a terminal row `rc=78` parsed (`dead_terminal_row`); newer `rc=7` row wins over client 0.
- Cleanup: all `ensemble-upgrade-migprobe*` / `ensemble-restart-migprobe*` / detector probes empty on both buses; pre-existing `ensemble-upgrade-r-20261219-*` untouched.
- **Fence note (disclosed):** live `releases/state.json` sha moved `8ce8dfbf…` → `10846ea7…` (65453 → 65522 B, mtime 02:43:55Z) during the window. **Attributed to the live daemon's own journal rotation** (byte-ceiling 65536: rows `mcp_server_state` + `history_rotated`, archives `releases/journal-history/2026-12-20T02:41:55Z.000000.json`, `…02:43:55Z.000000-2.json`); zero `migprobe` / run-id tokens in the live state.json, `data/upgrade/*`, or any journal-history archive; all probe writes resolved under `$S/fixture`. File stayed at `10846ea7…` through 02:55Z.

### P3 — cgroup selectors find the new leaf (READ-ONLY) — **PASS**
Worker `997c429a-a031-4e1e-b1e9-5ec569adfbaf`
- `list_exec_units(*, prefix="ensemble-exec-", runner=None, bus=None, env=None)` (`linux_cgroup.py:1311`) — returns unit names only; bus resolved via `_bus_and_env` → `_resolve_bus`; raises `UnitListError` on non-zero rc (never silent empty).
- `unit_in_cgroup_path(cgroup_path, prefixes=None)` (`systemd_bus.py:274`) — deepest-first leaf scan, returns the `.service/.scope` segment (or `""`); `leaf_matches_unit(cgroup_path, unit, *, bus=None, uid=None)` (`:307`) with `bus=None` accepts **both** leaf shapes; `unit_leaf` (`:253`), `unit_name_from_leaf` (`:258`). (Pass the unit WITH the `.service` suffix.)
- Probe `ensemble-exec-migprobe-p3-54321.service` (user bus): `/proc/539135/cgroup` → `0::/user.slice/user-1000.slice/user@1000.service/app.slice/ensemble-exec-migprobe-p3-54321.service`; `list_exec_units(bus="user")` count=1 (the probe); `list_exec_units(bus="system")` count=2 = live `ensemble-exec-27733c…`, `ensemble-exec-b07918…` (READ-ONLY) with literal `/system.slice/<unit>` paths accepted by the matcher.
- Negatives (`ensemble-main.service` user + system leaf, other-unit leaf) all `False`/non-matching. Cleanup: probe pid gone; both buses empty of `migprobe-p3*`.
- ⛔ `boot_sweep` / `stop_unit` / `kill_unit` never invoked.

### P4 — Legacy system-bus path works and is REPORTED — **PARTIAL (a PASS · b PASS · c NV-finding)**
Worker `bd61aa33-50dc-463f-8b8b-d35584da1ed5` · scratch `…/p4_5vF5GK`
- (a) `py_compile` OK on `linux_cgroup.py`, `systemd_bus.py`, `upgrade_journal.py`, `systemd_transient.py`; imports resolve under `$WT`. **Full warning text (verbatim, `systemd_bus.py:92-96`):**
  `LEGACY system-bus transient path: the over-broad polkit grant (46-ensemble-transient-scope.rules) is being revoked and this path will FAIL CLOSED once it is — migrate to the user bus (ENSEMBLE_TRANSIENT_BUS=user)`
  — fail-closed-after-revocation wording present; emitted from `resolve_spawn_bus` (`:201`; explicit opt-in `:225`, auto fallback `:237`) and `_warn_legacy_bus_once` (`linux_cgroup.py:339-346`, once-per-process latch).
- (b) `ENSEMBLE_TRANSIENT_BUS=system`, real spawn entry: unit `ensemble-exec-migprobe-p4-601056-b.service`; argv `["/usr/bin/systemd-run","--unit=…","--wait","--pipe","--quiet","--uid=1000","--gid=1000","--property=MemoryMax=134217728", …]` — **no `--user`** (system manager; `--uid/--gid` only on the system arm); payload `0::/system.slice/ensemble-exec-migprobe-p4-601056-b.service`, `memory.max=134217728`, rc 0; warning emitted (literal line with suffix `(auto fallback: user manager unreachable)` — see finding F1); cleanup both buses empty.
- (c) **NV / FINDING (F2):** with `ENSEMBLE_TRANSIENT_BUS` unset and a sandboxed `XDG_RUNTIME_DIR=$S/nonexistent-xdg` + `DBUS_SESSION_BUS_ADDRESS=unix:path=$S/nonexistent-xdg/bus` (process-scoped), `auto` did **not** fall back to the system bus: `user_manager_available()` (`systemd_bus.py:121`) stats the uid-derived `/run/user/1000/bus` (`user_runtime_dir:111` = `/run/user/%d`), ignoring env ⇒ still selects `user`. The real spawn then failed closed (`dbus-unavailable`, `containment='unavailable'`, no unit minted, 0 legacy warning lines). The auto-fallback arm is unreachable on this host without removing the real socket (forbidden); its logic is covered by the unit suite (P7a G2, 149/149).

### P5a — Sudo-route boundary pack — **PASS**
Worker `587eae2b-f64e-47ab-9798-8fee1265a07a` (skill `test-pack-execution`) · scratch `…/p5a_DUBff5`
- `tests/packs/system_unit_manage_boundary_test.sh`: **`PASS=59 FAIL=0`**, rc 0, **26 s**, 10 sections (B1…B8 + summary), hermetic (stubbed `sudo`/`systemctl` functions + real stub executable for the exec leg, fixture-only unit names, fake HOME with `/home/nea` escape guard, tripwires in every leg). No `SKIP` concept.
- **Maintenance finding (F5):** the pack has **no script-internal timeout** (dual-layer = command-level wrapper only; header comment documents `timeout 120 bash …`). Not patched — commission says "commit only the proof doc". Recommend an internal guard.
- Cleanup: user bus empty; system bus no `migprobe` residue; pack's `/tmp` fixtures torn down by its EXIT trap.

### P5b — Sudo route (bounded live integration) — **PASS**
Worker `d97604ba-3aac-4ccd-9008-a9be2191fbcd` · scratch `…/p5b_idAkh7`
- Preflight: `systemctl status ensemble-migprobe-nonexistent.service` → "Unit … could not be found." rc 4; `sudo -n -l` filtered → `(ALL) NOPASSWD: ALL` — precondition PRESENT.
- Code shape (`scripts/upgrade/lib.sh`): verb allowlist `SC_MANAGE_VERBS=" stop start kill reset-failed "` (`:7891`); unit family `ensemble-*.service|ensemble-*.timer` (`~:7983`), charset `[0-9A-Za-z@._-]` (`~:8005`); host-binary identity guard `_sc_is_host_systemctl` (`:7915-7950`, pristine `PATH=/usr/bin:/bin type -P systemctl`, physical-path equality); sudo argv `sudo -n /usr/bin/systemctl <verb> <unit>` (`:8064-8089`); fail-closed rc 70 when sudo absent (`:8048`), rc 65 when `SYSTEMCTL_BIN` unresolvable (`:8040`).
- Hermetic argv trace (shimmed `sudo`): `-n /usr/bin/systemctl reset-failed ensemble-migprobe-nonexistent.service`.
- Negatives (hermetic; argv file empty = no sudo): `restart ensemble-main.service` → rc 64 ("verb 'restart' is not allowlisted"); `daemon-reload` → rc 64; `enable ensemble-x.service` → rc 64; `reset-failed sshd.service` → rc 64 (outside family); `reset-failed 'ensemble-x.service; id'` → rc 64 (whitespace).
- **Live leg** (the only real sudo; non-root `nea` before/after): `sc_manage reset-failed ensemble-migprobe-nonexistent.service` → rc 1 with systemctl's own `Failed to reset failed state of unit …: Unit … not loaded.` (sudo ran as root); bare corroboration same; `systemctl list-units 'ensemble-migprobe*'` still empty.
- **Finding (F4, by design):** the unit allowlist is family-wide — no code-level deny for `ensemble-main.service` (verb allowlist is the gate; `stop` on `ensemble-main.service` would invoke sudo). Operational discipline required; not a defect for the stop-ensemble flow.

### P6 — keepdog-restore user-bus mint (`sc_user_systemd_run`) — **PASS (discrepancy documented)**
Worker `57a04276-f53b-4783-acd2-0244a9818edf`
- Function: `lib.sh:8119-8133` — `_sc_user_env() { env XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}" DBUS_SESSION_BUS_ADDRESS="${DBUS_SESSION_BUS_ADDRESS:-unix:path=$rt/bus}" "$client" --user "$@"; }`; `sc_user_systemctl` (`:8132`), `sc_user_systemd_run` (`:8133`); `SYSTEMD_RUN_BIN="${SYSTEMD_RUN_BIN:-systemd-run}"` (`:14372`). Keepdog-restore call site: `_watchdog_rt_arm` (`:14717-14729`) `sc_user_systemd_run --on-active=… --unit=… --setenv=… -- bash "$libpath" --watchdog-restore`; `_watchdog_rt_rearm` (`:14858`) identical.
- Live observation: `ensemble-keepdogprobe-p6-537270.service` — `ControlGroup=/user.slice/user-1000.slice/user@1000.service/app.slice/ensemble-keepdogprobe-p6-537270.service`, MainPID 537313, active, result success 3.015 s; payload printed `XDG_RUNTIME_DIR=/run/user/1000`, `DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus`; argv trace: `--user --unit=… --collect --wait --pipe -- …`; cleanup: both buses empty of `ensemble-keepdogprobe*`.
- **Discrepancy (F3):** the task's assumed contract `--setenv=XDG_RUNTIME_DIR=…` / `--setenv=DBUS_SESSION_BUS_ADDRESS=…` is **not** present — discovery env is delivered as the systemd-run client's own env; the unit payload sees the vars because user@1000's manager environment carries them. Works on this host; if an injected contract is wanted, the function needs the `--setenv=` pair added.

### P7a — Targeted pytest set — **PASS**
Worker `ccd91b0d-ad2f-45c5-bc60-89eb46db378c` (skill `test-pack-execution`) · scratch `…/p7a_TLVaJc`
| leg | collected | passed/failed/skipped/error | runtime | rc |
|---|---|---|---|---|
| G1 `tests/unit/services/test_ram_guard_tree_reader.py -k import` | `1/17 collected (16 deselected)` | 1/0/0/0 | 6 s | 0 |
| G2 six-file targeted set | `149 tests collected` | 149/0/0/0 | 11 s | 0 |
| G3 `tests/unit/tools/test_supervision_python.py` (pytest form) | `no tests collected` | 0/0/0/0 | 7 s | 5 |
| G3 (registered standalone form, PACKS.md:4351) | n/a | **136 pins passed**, 0 failed | <1 s | 0 |

G2 files: `tests/unit/test_systemd_transient.py`, `tests/unit/services/test_ram_guard_user_bus.py`, `tests/unit/tools/test_system_unit_manage_route.py`, `tests/unit/tools/test_upgrade_user_bus.py`, `tests/unit/services/test_ram_guard_fix_cycle_c2.py`, `tests/unit/tools/test_upgrade_executor_systemd_service.py`.
G3 is registered as *standalone, NOT pytest-collectable* (`timeout 300 .venv/bin/python tests/unit/tools/test_supervision_python.py`) — the mandated pytest form is vacuous by design; the registered form is authoritative: `=== ALL PYTHON SUPERVISION PINS PASSED (136) ===`.
Note F7: PACKS.md:4351's "PASS 97" annotation is stale (136 pins today).

### P7b — `-k ram_guard` over `tests/unit` — **PASS (1 pre-existing red attributed; 3 opt-in skips)**
Worker `3b9a9e2f-eab6-4fe9-b2d6-e4ec814b582d` (skill `test-pack-execution`) · scratch `…/p7b_Gloexa`
- Collect: `697/37863 tests collected (37166 deselected) in 77.56 s` — 37 files (31 `tests/unit/services/test_ram_guard_*`, plus `tests/unit/routers/test_resources_ram_guard.py`, `tests/unit/test_ram_guard_config.py`, `tests/unit/test_satellites_env_assembly.py`, `tests/unit/tools/test_git_refusal_envelope.py`, `tests/unit/tools/test_instance_tools.py`, `tests/unit/tools/test_privileged_category_system_log.py`). N=697 > 500 → split into 4 legs, each under its own `timeout 300`:

| leg | scope | collected | passed/failed/skipped/error | runtime | rc |
|---|---|---|---|---|---|
| A1-services-1 | 17 services files | 322 | 322/0/0/0 | 9.88 s | 0 |
| A2-services-2 | 14 services files | 289 | 286/0/3/0 | 12.17 s | 0 |
| B-tools-pinned | `tests/unit/tools` | 1 | 0/1/0/0 | 15.13 s | 1 |
| C-rest-pinned | rest of `tests/unit` | 85 | 85/0/0/0 | 53.83 s | 0 |

**Total: 693 passed, 1 failed, 3 skipped, 0 errors** (executed 697 == collected 697).
- The 1 failure: `tests/unit/tools/test_git_refusal_envelope.py::test_l4_the_ram_guard_refusal_envelope_is_byte_unchanged` — the pre-existing red (P7d). Also fails with `ENSEMBLE_RAM_GUARD=0` → not switch-dependent.
- The 3 skips: `tests/unit/services/test_ram_guard_scope_real.py::{test_the_armed_payload_runs_in_the_units_cgroup, test_the_cgroup_capability_is_present_or_the_test_skips_cleanly, test_the_kernel_cap_stops_the_hog_and_the_verdict_is_attributed}` — opt-in `ENSEMBLE_RAM_GUARD_REAL_SCOPE=1` (mints a real unit + memory hog; deliberately NOT armed at the fence). Re-verified with the bus env added: identical 3 skips; full A2 re-run `286 passed, 3 skipped`.
- **Accident disclosed (F12):** the first B/C invocations omitted `-k ram_guard`, ran whole directories and hit rc=124 at 23 % / 4 %; both were re-run pinned — the table is from the pinned runs. Cleanup: no units minted by the suite; tree clean.

### P7c — Shell suites + `bash -n` — **PASS**
Worker `1a9abf22-81d9-4be3-a705-d84ea1b2e2a6` (skill `test-pack-execution`) · scratch `…/p7c_kruuti`
| leg | script | tally | runtime | rc | internal timeout |
|---|---|---|---|---|---|
| S1 | `tests/test_adopt_unit.sh` | `PASS=80 FAIL=0` | 48 s | 0 | 240 s self-interrupt (`:56-64`) + outer 300 |
| S2 | `tests/packs/watchdog_hold_test.sh` | `PASS=31 FAIL=0` | 7 s | 0 | per-leg `timeout 60` stubs; no top-level timer (outer 300) — privileged-systemd leg SKIP by design (no opt-in) |
| S3 | `tests/packs/handback_verify_budget_test.sh` | `PASS=120 FAIL=0` | 176 s | 0 | no inner layer (outer 300) — disclosed L8b flake did NOT reproduce |
| S4 | `tests/test_satellite_carve.sh` | `PASS=155 FAIL=0` | 92 s | 0 | no inner timer (outer 300); self-fenced with both pins |

S5 `bash -n` on touched shells: **9 OK / 0 FAIL** (`scripts/stop-ensemble.sh`, `scripts/upgrade/adopt-unit.sh`, `scripts/upgrade/lib.sh`, `tests/packs/system_unit_manage_boundary_test.sh`, `tests/packs/watchdog_hold_test.sh`, `tests/test_adopt_unit.sh`, `tests/packs/handback_verify_budget_test.sh`, `tests/test_satellite_carve.sh`).
Cleanup: user bus empty; system bus identical to prep inventory; nothing of the suites' own naming remains; tree clean.

### P7d — Known red attribution — **PASS (PRE-EXISTING)**
Worker `78748c2d-5f88-45a3-a760-df5d7c0c4dde` · scratch `…/p7d_iIGMeH`
- Node: `tests/unit/tools/test_git_refusal_envelope.py::test_l4_the_ram_guard_refusal_envelope_is_byte_unchanged` (line 294; imports `daemon.services.ram_guard.errors` + package `__init__`; `_load()` loads `daemon/services/ephemeral_leak_gate.py` by path).
- **HEAD leg** (rc=1): `AssertionError: the RAM-GUARD refusal envelope drifted (byte-for-byte pin)` at `:319` — pin expects `"budget_kind": "hard"`, `build_refusal_envelope` emits `"budget_kind": ""` + `"holders_total": 0, "holders": ""`.
- **BASE leg** (`git archive b8a92c691` → `$S/pristine`, import proven under `$S/pristine`): rc=1, **identical digest**.
- Byte-compare: `git diff --stat b8a92c691 HEAD -- <test file> daemon/services/ram_guard/errors.py daemon/services/ram_guard/__init__.py daemon/services/ephemeral_leak_gate.py` → empty; none in the 29-file lane delta.
- Verdict: **pre-existing** (test-debt pin drift; `errors.py` drifted before this lane). Not a net-new red.

### P8 — END-TO-END bash-tool call through a real scratch daemon — **PASS (Phase A + gated Phase B)**
Worker `87c1160f-2d38-474b-a5b2-f7dae15c6e7e`
- Setup: `git archive 953940fba` → scratch tree; worktree dev `.env` copied 0600 (ENSEMBLE_SELF_ENV=dev, POSTGRES_DB=ensemble_dev); secrets in a 0600 env file sourced by the launcher (never on argv/D-Bus); `PORT=18079` (free, re-checked); fake `HOME`; `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0`; `ENSEMBLE_ORPHAN_F1_ENABLED=0`. The daemon ran as a **user-bus transient unit** `ensemble-migprobe-p8-main-18079.service`; `/proc/<pid>/cgroup` = `0::/user.slice/…/app.slice/ensemble-migprobe-p8-main-18079.service` (NOT `ensemble-main.service`).
- **Phase A (guard OFF, baseline; `ENSEMBLE_RAM_GUARD=0`):** boot 38.3 s, livez/readyz 200, `[RamGuard] OFF` in log, DB `ensemble_dev` confirmed. One bash-tool call (`echo P8-MARKER-PHASEA; cat /proc/self/cgroup; sleep 2`) via the daemon's agent-job route (instance `8e9a86ee…`): output = marker + the daemon's own cgroup; **max user exec units seen = 0** — guard off ⇒ no mint. Honest baseline (the mint cannot be observed under the mandatory pin).
- **Phase B (guard ON; gated):**
  - G1 caller analysis PASS — `boot_sweep` is the only prefix-wide kill path (`list_exec_units` called only inside `boot_sweep` at `linux_cgroup.py:1460`; `bash_spawn_reaper` is DB-row based; `ServiceReconciliationService` = MCP services; arm/release per-handle).
  - G2: `boot_sweep` walks BOTH buses, prefix-wide; `api._boot_ram_guard` uses a **function-local** `from daemon.services.ram_guard.platform.linux_cgroup import boot_sweep as _ram_boot_sweep` inside `if config.ram_guard_derived_switch:`.
  - G3 dry-run interception PASS — `intercepted: True` (`x is noop`), source shape matches.
  - G4 boot with guard ON via the scratch-only wrapper (`$S/tree/scratch_boot.py` — disclosed deviation, NOT in the worktree): boot log carries `SCRATCH-BOOT-SWEEP-NOOP` (positive proof the boot sweep call hit the noop), no sweep log line, livez/readyz 200, cgroup under `user.slice`, system-bus inventory unchanged (live exec units alive).
  - One bash-tool call (`echo P8-MARKER-PHASEB; cat /proc/self/cgroup; sleep 3`, instance `26d5ed9e…`) → **ONE minted exec unit on the USER manager**: `ensemble-exec-57f859c8a12345e3af681b61e1a67f75.service`, MainPID 618703, `ControlGroup=/user.slice/user-1000.slice/user@1000.service/app.slice/ensemble-exec-57f859c8a12345e3af681b61e1a67f75.service`, `MemoryMax=4137832857` (guard per-exec ceiling; boot log `per_exec_ceiling=4294967296`), ActiveState=active, LoadState=loaded; tool output cgroup = the same user-bus unit; unit collected after completion.
- Teardown: scratch daemon unit stopped (MainPID 0), reset-failed; scratch tree/data/fakehome removed; port 18079 free; user bus empty; system bus unchanged. Live `state.json`: no scratch tokens; PRE/MID/POST `10846ea7…` → `3b37c914…` → `a4969ca7…` — live-daemon's own byte-ceiling rotation only (attributed).

## 3. ensure.md validation (Core, scoped to the change set)

`rules/ensure.md` read (read-only; never modified). Scope evidence: `git diff --name-only b8a92c691...HEAD | grep -E 'dev\.sh|daemon/services/instance_messaging|daemon/services/task_processor|daemon/services/job_queue_service|daemon/graph.py|daemon/manager.py'` → empty (none of the named files changed; the `daemon/api.py` change is the boot-guard gating only).

### Critical
- ✅ **No regressions in changed packs** — PASS: P5a boundary pack 59/0; P7a 1/1 + 149/149 + 136 pins; P7b 693 pass / 1 pre-existing red (P7d) / 3 opt-in skips; P7c 80/31/120/155 + `bash -n` 9 OK; P7d pre-existing attribution.
- ✅ **Deadlock / concurrency integrity** — pack `test/packs/concurrency_atomic_unit_test.sh`: **173 collected · 94 passed / 5 failed / 74 skipped in 132.01 s** (wall 139 s, rc 1, dual-layer confirmed: script `:74 timeout 280s .venv/bin/pytest` + caller `timeout 300`). The 5 failures are **node-for-node the QUARANTINE.md:157 row** (`tests/test_instance_metadata_atomic.py` `DetachedInstanceError`, deterministic pre-existing, red at base `f49006b92`; same 5F/94P/74S as-run; lane reach into the file = 0) → **QUARANTINE-adjudicated PASS** (no new concurrency/deadlock regressions).
- ✅ **No sync DB calls on the asyncio event loop** — covered by the same `concurrency_atomic_unit_test` run (same quarantine-adjusted verdict).
- ✅ **`dev.sh` includes `--timeout-graceful-shutdown 10`** — PRESENT (`dev.sh:159` `… --no-access-log --timeout-graceful-shutdown 10`; comment `:156`).

### Important
- ⚪ "All callers of converted async functions properly await (`_get_system_prompt_tokens`, `_compute_context_usage`, `get_queue_stats`)" — out of blast radius (the named functions' files are unchanged vs base; `daemon/api.py` only gates the boot guard).
- ✅ "Original deadlock scenario (parent→child→complete) works without blocking" — covered by the `concurrency_atomic_unit_test` run (quarantine-adjusted).

### Nice-to-have
- ⚪ "No dead code from the fix" — N/A for this change set (not assessed).

### Pack-script observation (F15, maintenance)
`test/packs/concurrency_atomic_unit_test.sh` is `set -euo pipefail` with an **unguarded `EXIT_CODE=$?`** (script `:75`) → on pytest red the FAIL branch is unreachable and **no `RESULT:` line is emitted** (raw rc 1). Reported; not patched (out-of-lane test infra; commission: commit only the proof doc).


## 4. Findings & disclosures (non-blocking)

| # | Item | Finding | Severity |
|---|---|---|---|
| F1 | P4b | Explicit `ENSEMBLE_TRANSIENT_BUS=system` warning carries the wrong cause suffix `(auto fallback: user manager unreachable)` — `_resolve_bus` (`linux_cgroup.py:348-370`) latches that cause regardless of explicit opt-in; core warning text correct | 🟢 cosmetic |
| F2 | P4c | `auto` availability probe is uid-derived (`user_runtime_dir:111` → `/run/user/<uid>/bus`), ignores `XDG_RUNTIME_DIR`/`DBUS_SESSION_BUS_ADDRESS`; env-sandboxed "socket unavailable" does not trigger the system fallback (lane fails closed `dbus-unavailable`, no unit minted). Fallback arm unreachable on this host without removing the real socket → live NV; covered by unit suite (P7a G2) | 🟢 design note |
| F3 | P6 | `sc_user_systemd_run`/`_sc_user_env` delivers discovery env as the systemd-run client's own env, **not** `--setenv=` into the unit; payload sees the vars via user@1000 manager env (works on this host; no injected contract) | 🟢 robustness note |
| F4 | P5b | Unit allowlist is family-wide (`ensemble-*.service|timer`) — no code-level deny for `ensemble-main.service`; the verb allowlist is the gate; protection is operational | 🟢 by design |
| F5 | P5a | New boundary pack has **no script-internal timeout** (dual-layer = command-level only; header documents `timeout 120`) — recommend an internal guard; not patched (commission: commit only the proof doc) | 🟢 maintenance |
| F6 | P2/P8 | Live `releases/state.json` rotates under its own 65536-byte ceiling (`mcp_server_state`/`history_rotated`); checksum fences on it must attribute, not require equality | 🟢 environment |
| F7 | P7a | PACKS.md:4351 `supervision_python_unit_test` annotation stale ("PASS 97" → 136 pins) | 🟢 maintenance |
| F8 | P8 | Phase B used a disclosed **scratch-only** boot-sweep interception wrapper (`scratch_boot.py`) after gates G1–G3 proved boot_sweep is the sole prefix-wide kill path; marker in boot log; live exec units untouched | 🟢 disclosed deviation |
| F9 | P8 | Minted unit `MemoryMax=4137832857` vs boot-log `per_exec_ceiling=4294967296` (headroom arithmetic in the guard) — recorded as observed | ℹ️ informational |
| F10 | env | Daemon-child shell `systemctl --user` / bare `systemctl` intermittently "Failed to connect to bus: No medium found" unless the discovery env is exported explicitly | 🟢 gotcha |
| F11 | P7a/P7b | Transient gitignored artifacts (`daemon/**/__pycache__/*.cpython-312.pyc`, `data/logs/ensemble.log` growth) written by sibling legs; worktree tracked state clean throughout | ℹ️ informational |
| F12 | P7b | First B/C invocations omitted `-k ram_guard` → rc=124 at 23 % / 4 % on whole directories; verdicts from the pinned re-runs | ℹ️ informational |
| F13 | env | Two pre-existing FAILED `ensemble-upgrade-r-20261219-103311-7fea` / `-185105-b50b` transients (rc=78) on the system bus — untouched; anomaly `6caf83d6` (minor) filed by prep | 🟢 pre-existing |
| F14 | P7b | 3 `test_ram_guard_scope_real.py` nodes are opt-in (`ENSEMBLE_RAM_GUARD_REAL_SCOPE=1`; real unit + memory hog) — skipped at the fence | ℹ️ coverage note |
| F15 | P7-ensure | `test/packs/concurrency_atomic_unit_test.sh` `set -euo pipefail` + unguarded `EXIT_CODE=$?` (`:75`) → FAIL branch unreachable, no `RESULT:` line on red (rc 1 only) | 🟢 maintenance |
| F16 | P7-ensure | The concurrency pack wrote `.pytest_cache/v/cache/{lastfailed,nodeids}` (gitignored, pre-existing dir) under `$WT` — the only in-window write attributable to that run | ℹ️ informational |

## 5. PACKS.md registration (tester bookkeeping; committed with this doc)

PACKS.md got a new newest-first block `<!-- user-bus-transient-units-proof-20261220-begin -->` (before the satellites block) registering the lane's previously-unregistered suites:
- `system_unit_manage_boundary_test` — lane-added pack (had **no row**); invocation with the three env pins + `timeout 300`; last run PASS 59/0, 26 s; notes the missing script-internal timeout.
- `ram_guard_user_bus_unit_test` (new) — the four new lane pytest files + `test_systemd_transient.py` + `test_ram_guard_fix_cycle_c2.py` + `test_upgrade_executor_systemd_service.py`; invocation with the 20-name per-var scrub + three pins + `-p no:cacheprovider`; 149/149 in 11 s (+ import pin 1/1).
- `supervision_python_unit_test` — registered standalone form reconfirmed (136 pins); the row :4351 "PASS 97" annotation flagged stale.
- `user_bus_ram_guard_k_unit_test` (new) — `tests/unit -k ram_guard` (697 nodes, 4 legs, 693 pass / 1 pre-existing red / 3 opt-in skips).


## 6. Fence compliance & cleanup

- No live unit stopped/killed/reset/modified anywhere (live `ensemble-main`, live `ensemble-exec-*`, views/satellite units, the two failed upgrade transients, timers — all untouched; only each worker's own uniquely named probes were started and cleaned up).
- No polkit/sudoers/`/etc` change. No `sudo` except P5b's single `reset-failed` on a NON-EXISTENT unit + read-only `sudo -n -l`.
- No push/merge/switch; no canonical-checkout / other-worktree / satellites-build contact; `/tmp/tmp.YdAEIwlEMC` untouched.
- Every probe unit cleaned; user bus empty after every item; system bus identical to the prep inventory.
- Worktree tracked state: clean before and after (`git status --porcelain` = 0 lines); no files written under `$WT` (all artifacts under `/home/nea/ens-scratch/tester-userbus-20261220/`).

## 7. Gaps & open items for the leader

1. **ensure.md Tier-2 trigger not executed:** the lane touches `daemon/api.py` (mechanical core-seam list). The commission's gate (P7 suites + base attribution) was executed; the whole-tree dual-side leg was not run. Decide whether the promote gate requires it.
2. **P4c live NV:** the auto-fallback-to-system arm cannot be exercised on this host without removing `/run/user/1000/bus` (forbidden). Unit-suite coverage only.
3. **P6 `--setenv` contract:** if the keepdog-restore path is expected to inject discovery env into the unit payload (`--setenv=`), `_sc_user_env` needs that change; today it relies on the user manager environment.
4. **P5a pack internal timeout:** boundary pack lacks a script-internal guard (dual-layer is command-level only) — recommend adding one (test-code change; not committed here).
5. **Live `state.json` churn:** fences must treat it as live-daemon-owned (byte-ceiling rotation) — a future boot-smoke recipe update (POK `stage-02-boot-smoke-copy`).
6. **P8 Phase B deviation:** the mint was proven through a scratch-only wrapper that neutralized the boot sweep (the only way, since `ENSEMBLE_RAM_GUARD=0` is a complete no-op and there is no boot-sweep-only switch). Acceptor should note the disclosed deviation.

## 8. Evidence index

`/home/nea/ens-scratch/tester-userbus-20261220/`: `prep_ejiksb`, `p5b_idAkh7`, `p1_dFNRPh`, `p2_NHJaCt`, `p4_5vF5GK`, `p5a_DUBff5`, `p7a_TLVaJc`, `p7b_Gloexa`, `p7c_kruuti`, `p7d_iIGMeH`, plus the P3/P6/P8 scratch dirs (per-worker logs, argv traces, boot logs, JSON leg records).
---

## ADDENDUM — close-out on the synced tip `6f579ba62` (2026-12-20)

**Tip:** `6f579ba62` = proof-doc commit `00ef7ff1c` + developer B1/B2 fix `0963295bd` (`fix(ram_guard): carry the mint bus on synthetic handles; split the explicit-system warning`) + merge of `origin/latest` `0cbf93bef` (12 upstream commits: docs/frontend/QA tests). Product surface touched since the proof tip: `daemon/__init__.py`, `daemon/services/ram_guard/guard.py`, `daemon/services/ram_guard/platform/{linux_cgroup,systemd_bus}.py`. Venv re-synced at this tip (`ensemble 0.32.104`). Evidence root unchanged; close-out scratch dirs `close_*`.
**Workers:** close-prep/receipt `5a212248` · A2 `29c59281` · B1 `276f7cf6` · S1 `fa3d55b0` · S2 `e6509409` · S3 `f3764028` · S4 `a7e459d2`.

### B1 — kill-path bus fix — **PASS** (code + pins + mutation + live fenced demo)
- **Code:** `bus_from_cgroup_path` (`systemd_bus.py:307-336`) derives the bus from the shared leaf shapes (user leaf `…/app.slice/<unit>` vs `/system.slice/<unit>`; `None` when unrecognised). `_handle_bus` (`linux_cgroup.py:1648`) order = metadata `bus` → `bus_from_cgroup_path(metadata["unit_cgroup_path"])` → live fallback, logged `"ram-guard: the handle for unit=%s carries no bus on the handle or record — assuming the current bus=%s (logged once per unit)"`. Callers: `:1867` usage · `:1895` unit_alive · `:1914` unit_cgroup_empty · `:1936` unit_state · `:1965` terminate · `:1981` classify · `:2030` release. `LinuxCgroupEnforcer.terminate` (`:1956`) → `kill_unit(handle.unit, signal="KILL" if force else "TERM", bus=self._handle_bus(handle))` (`:1148`) → `systemctl [--user] kill --signal=<S> <unit>` (`--user` only for the user bus; client env `None` on the system bus). The fleet-pressure route `guard._terminate_service` (`guard.py:3472`) builds the handle from the record and calls `enforcer.terminate(handle, force=True)` (`:3512`) — no ledger registration required. All six `ArmedExecution(...)` sites carry `metadata={"lane": record.lane, "unit_cgroup_path": str(getattr(record, "unit_cgroup_path", "") or "")}` (`guard.py:2078/2082-2089`, `:2233/2237-2244`, `:2294/2298-2305`, `:2720/2724-2731`, `:3039/3043-3050`, `:3494/3501-3508`). B2 constants `LEGACY_BUS_CAUSE_EXPLICIT="explicit bus=system"` / `LEGACY_BUS_CAUSE_AUTO_FALLBACK="auto fallback: user manager unreachable"` (`linux_cgroup.py:359-360`). **Kill path acts on the single `handle.unit` only**; `list_exec_units` has exactly one consumer (`boot_sweep`, `:1476`) and the kill path never reaches it.
- **Pins:** `tests/unit/services/test_ram_guard_user_bus.py -k "TestRecordDerivedBus or TestKillPathBus or TestLegacyBusCause"` → **21 passed, 36 deselected** (9 pin functions expanded by parametrization).
- **Mutation check** (scratch copy of `6f579ba62`, import provenance asserted under the copy; `$WT` untouched): baseline 21 passed → after replacing `bus_from_cgroup_path`'s body with `return BUS_USER`: **7 failed, 14 passed** — killed `test_a_system_record_path_targets_the_system_bus_under_a_user_live_bus` (`assert 'user' == 'system'`), `test_an_unrecognised_record_path_falls_back_with_an_accurate_label` (`assert []`), and 5 parametrized cases of `test_bus_from_cgroup_path_uses_the_shared_leaf_shapes`. `TestKillPathBus` stayed green by design (it pins the metadata step, not the derivation).
- **Live fenced demo (probe only):** minted `ensemble-exec-migprobe-b1-829916.service` on the SYSTEM bus through the lane with `ENSEMBLE_TRANSIENT_BUS=system` (argv: `systemd-run --unit=… --wait --pipe --quiet --uid=1000 --gid=1000 --property=MemoryMax=134217728 --property=MemorySwapMax=0 --property=OOMPolicy=stop --property=KillMode=control-group … -- /bin/sh -c 'cat /proc/self/cgroup; sleep 60'`, no `--user`; `probe()` skipped ⇒ no `ensemble-exec-probe-*`). While active: `MainPID=829987`, `ControlGroup=/system.slice/ensemble-exec-migprobe-b1-829916.service`, `MemoryMax=134217728`, `ActiveState=active`. Kill process with `ENSEMBLE_TRANSIENT_BUS` unset: `resolve_spawn_bus()=('user','')` (live default USER) and `bus_from_cgroup_path('/system.slice/…')='system'`; synthetic handle via `guard._terminate_service` from a `SpawnRecord(unit=…, containment="service", unit_cgroup_path="/system.slice/…")` with NO bus key → `TERMINATE_SERVICE='killed' 'killed:ladder'`; captured kill argv **`['systemctl','kill','--signal=KILL','ensemble-exec-migprobe-b1-829916.service']`**, `ENV: None` (system bus — no `--user`); label `(explicit bus=system)`, no "carries no bus" fallback line; payload dead on the first poll after the kill (0 s); unit `Result=signal LoadState=loaded ActiveState=failed`; the `--wait` client returned rc=255 classified `ExitClass(kind='unattributed', reason='exit:255')` — a killed class, not ok; `systemctl --user list-units 'ensemble-exec-*'` stayed empty. Cleanup: `reset-failed` on the probe only → empty; `ensemble-exec-probe-*` none on either bus. (An earlier arm attempt `…-828230.service` with `sleep 25` ran out naturally and was garbage-collected — no residual.)
- **Residual (acknowledged, not a defect):** a never-observed unit (empty `unit_cgroup_path`) still falls back to the live bus — now with the accurate label above.

### A1 — wording fix — **DONE**
§P1 now states the rig enters at `enforcer.arm()` (bypassing `bash.py:1705 → prepare_spawn`; admission layer not exercised), with P8 covering the real bash-tool chain end-to-end.

### A2 — Phase-B wrapper source — **PASS-RECONSTRUCTED**
The original `$S/tree/scratch_boot.py` was removed by the Phase-B teardown and is unrecoverable (the marker string exists only in `boot_b.log`). Verbatim survivors (`gate3.py`, the `boot_b.sh` exec line, the `boot_b.log` marker excerpt at line 237) plus a clearly-labelled reconstruction are archived in **`RESULTS/2026-12-19-user-bus-transient-units-proof.phase-b-wrapper.md`**.

### A3 — widened emptiness receipt (read-only, close-prep) — **PASS**
| pattern | SYSTEM bus | USER bus |
|---|---|---|
| `ensemble-exec-*` | 2 live units of the live daemon (`ensemble-exec-53092a5c…`, `ensemble-exec-e149b765…`) — untouched | none |
| `ensemble-exec-probe-*` | **none** | **none** |
| `ensemble-exec-migprobe*` / `ensemble-migprobe*` | none | none |
| `ensemble-upgrade-*` | 2 pre-existing FAILED `ensemble-upgrade-r-20261219-103311-7fea` / `-185105-b50b` (rc=78; not ours) | none |
| `ensemble-restart-*` / `ensemble-keepdog*` | none | none |

**`ensemble-exec-probe-601056.service` is absent on both managers.** Live `state.json` at close-prep: sha `30b73718…`, 65458 B, mtime 05:44:05Z (self-rotating at its byte ceiling). Re-verified after B1/S1–S4: user bus empty; no probe-named unit remains (B1's `migprobe-b1-829916` reset-failed → empty; `migprobe-b1-828230` GC'd).

### Suites on `6f579ba62` — exact counts
| leg | result | runtime |
|---|---|---|
| S1 import-freeze pin (`test_ram_guard_tree_reader.py -k import`) | 1/1 (16 deselected) | ~6 s |
| S1 targeted six-file set (incl. the 9 new B1/B2 pins; `test_ram_guard_user_bus.py` 57 nodes) | **170/170** | ~13 s |
| S1 `test_supervision_python.py` (standalone) | **136 pins**, 0 failed | <1 s |
| S2 `tests/packs/system_unit_manage_boundary_test.sh` | **59/0**, rc 0 (9 section headers + summary) | 25 s |
| S3 `tests/unit -k ram_guard` (legs 383 / 249 / 1 / 85 = **718 = collected**) | **714 passed · 1 failed (pre-existing `test_l4`) · 3 skipped (opt-in `ENSEMBLE_RAM_GUARD_REAL_SCOPE=1`) · 0 errors** | ~21 / 10 / 15 / 56 s |
| S4 `tests/test_adopt_unit.sh` | 80/0 | 52 s |
| S4 `tests/packs/watchdog_hold_test.sh` | 31/0 (privileged leg SKIP by design) | 7 s |
| S4 `tests/packs/handback_verify_budget_test.sh` | 120/0 | 175 s |
| S4 `tests/test_satellite_carve.sh` | 155/0 | 100 s |
| S4 `bash -n` on the 10 touched shell files (incl. upstream `test/packs/satellites_nc12_joint_test.sh`) | **10 OK / 0 FAIL** | <1 s |

Attribution: the single red is the known `tests/unit/tools/test_git_refusal_envelope.py::test_l4_the_ram_guard_refusal_envelope_is_byte_unchanged` (pre-existing per §P7d — identical digest at pristine base; file + `ram_guard/errors.py` byte-identical; not net-new). No other failures, no timeouts, both buses clean after every leg, only the accepted gitignored `data/logs/ensemble.log` writes in-tree.

### Final verdict (close-out)
**On the synced, final tip `6f579ba62`: B1/B2 verified (code, 21 pin cases, mutation-killed, live fenced system-bus kill through the record-derived bus while the live default is USER); A1–A3 closed; all suites green except the one pre-existing `test_l4` red (attributed). No blocking defect. READY for leader adjudication.** Open items unchanged from §7: ensure.md Tier-2 mechanical trigger via `daemon/api.py` not executed; P4c live NV; P6 `--setenv` contract; P8 Phase-B disclosed deviation.
