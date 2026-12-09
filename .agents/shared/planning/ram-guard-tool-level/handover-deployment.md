# RAM-guard tool-level containment — deployment handover

**Lane:** `fix/ram-guard-tool-level` (task `ram-guard-tool-level-20261208`) · **Worktree:** `/home/nea/ensemble-src-wt-ram-guard-tool-level`
**Audience:** the operator who deploys and operates this daemon on a host.
**Scope:** what ships, the ONE privilege it needs, how to verify that privilege, the exact grant if it is missing, how to revert, and what this lane does not touch.

**Evidence legend — read it before you trust a line:**

| Marker | Meaning |
|---|---|
| `[verified here]` | Confirmed by this document's author against the worktree source or the live host filesystem on 2026-12-08. The file:line or the command is cited. |
| `[lane receipt]` | A receipt handed over by the implementation lane / forensics. Quoted verbatim; **not re-verified by this document**. Reproduce it with the command given before you rely on it. |

**Source of truth:** the code in this worktree — `daemon/services/ram_guard/` (`budget.py`, `publisher.py`, `snapshot.py`, `spawn.py`, `platform/linux_cgroup.py`, `platform/linux_tracked.py`, `platform/__init__.py`) — plus `daemon/api.py` (boot wiring) and `daemon/config.py` (the knobs). The receipts in §3 and §6 come from the lane's forensics; the code anchors in §7/§8 were read directly.

---

## 1. What ships

The daemon's RAM guard on the execution surfaces (`bash.exec`, `proc.exec`) now (a) derives the per-execution ceiling from **AVAILABLE memory at spawn** (never total RAM), (b) enforces a fleet-wide **+ per-lane RESERVATION budget** with **refusal (not queueing)** on exhaustion, and (c) contains each guarded execution in a transient **SERVICE** whose `MemoryMax` equals that execution's reservation — so a runaway execution can no longer take the host down. The enforcement is platform-specific behind one seam; the accounting is portable. Verify the shipped posture at a glance in the daemon's boot log:

```
[RamGuard] started (containment=service reason=capability=available per_exec_ceiling=... bytes source=...
                   fleet=... bytes poll_ms=... grace_ms=... confirm_ms=... fail_closed=false snapshot_published=true)
```

Source: `daemon/api.py:5712-5729` `[verified here]`. `containment=service` means the kernel-enforcing lane is armed; `fail_closed=true` means the guard is refusing everything because no enforcer could be armed; `snapshot_published=true` means the external watchdog has a read-side (§7).

**The knobs the operator may set** (all `RAM_GUARD_*`, `daemon/config.py:1430-1544`) `[verified here]`:

| Knob | Default | Meaning |
|---|---|---|
| `RAM_GUARD_CONTAINMENT` | `require` | `require` (fail closed) · `auto` (service, else stated tracked fallback) · `tracked` (sampling only). An unknown value **aborts boot** — never a silent downgrade (`config.py:1381-1398`). |
| `RAM_GUARD_CEILING_FRACTION` | `0.50` | Per-execution ceiling as a fraction of `MemAvailable`-at-spawn. |
| `RAM_GUARD_CEILING_FLOOR_BYTES` | `268435456` (256 MiB) | Ceiling floor; also the admission floor. |
| `RAM_GUARD_CEILING_HARD_CAP_BYTES` | `4294967296` (4 GiB) | Absolute per-execution cap. |
| `RAM_GUARD_FLEET_FRACTION` | `0.60` | Fraction of the budget base one fleet may reserve. |
| `RAM_GUARD_FLEET_RESERVE_BYTES` | `536870912` (512 MiB) | Safety reserve `R`. |
| `RAM_GUARD_FLEET_HARD_CAP_BYTES` | `6442450944` (6 GiB) | Absolute fleet cap. |
| `RAM_GUARD_LANE_FRACTION` | `0.75` | Fraction of the fleet budget one lane (instance) may hold. |
| `RAM_GUARD_EXEC_SWAP_MAX_BYTES` | `0` | The child unit's `MemorySwapMax` — **keep it at 0** (§8). |
| `RAM_GUARD_BUDGET_SNAPSHOT_PATH` | unset | The durable snapshot path (§7). |
| `ENSEMBLE_RAM_GUARD` | on | Master switch. |

---

## 2. The only privilege this needs (headline)

Creating a transient unit on the **SYSTEM bus**: D-Bus method `org.freedesktop.systemd1.Manager.StartTransientUnit`, polkit action `org.freedesktop.systemd1.manage-units`.

**NO ambient capability. NO root. NO helper service. NO unit-file change. NO `Delegate=`.** The daemon never runs as root, and the enforcement must never require it to.

**State it plainly:** on the reference host this path needs **NO new capability** — the system-bus right to create a transient unit appears to be **ALREADY GRANTED** to uid 1000 (see §3). The lane ships code; it ships **no** privilege change.

---

## 3. VERIFY — does uid 1000 already hold it?

> "it works" ≠ "it is granted". A capability that is merely *unused* today can be revoked tomorrow; a capability that is *granted* survives a reboot and a session change.

Run each command, compare against the expected result.

### 3.1 The polkit action itself

```
pkaction --action-id org.freedesktop.systemd1.manage-units
```
**Expect:** a listing whose default authorization reads `implicit any: auth_admin`. `[lane receipt — not re-verified here]`

```
pkcheck --action-id org.freedesktop.systemd1.manage-units --process $$ ; echo "exit=$?"
```
**Expect:** `exit=0` and **NO interaction** — no polkit prompt, no password, no agent prompt. `[lane receipt — not re-verified here]`

### 3.2 Behavioural corroboration — the daemon already mints transient units today

The daemon's own transient units (`ensemble-upgrade-detect-*.service`, `ensemble-upgrade-r-*.service`) were **"Started" by `systemd[1]`** in the journal while the daemon ran as uid 1000 — i.e. the daemon already creates transient units on the system bus today, with no prompt. `[lane receipt — not re-verified here]`

Code anchors that make this checkable without the journal `[verified here]`:
- the detect-probe unit name is built at `daemon/tools/upgrade_journal.py:5924` — `ensemble-upgrade-detect-<pid>-<ts>`;
- the executor family runs `systemd-run --unit=ensemble-upgrade-<run_id> --wait --collect` (the transient SERVICE shape), and the whole upgrade lane already depends on that right succeeding.

### 3.3 Enforcement receipt — a disposable probe (the decisive one)

```
systemd-run --unit=probe-<ts> --wait --collect --pipe --uid=1000 --gid=1000 \
    -p MemoryMax=64M -p MemorySwapMax=0 -- python3 -c "<allocate 400 MiB and touch every page>"
```
**Expect:** the kernel logs `oom-kill:constraint=CONSTRAINT_MEMCG … oom_memcg=/system.slice/probe-<ts>.service` and systemd reports `result: oom-kill`. `[lane receipt — not re-verified here]`

Corroborating receipt from the same lane's investigation, already on file in `investigation.md` (probe 2h) `[verified here as a quoted receipt]`: a 400 MiB allocation against a 64 MiB cap produced `Finished with result: oom-kill`, `Main processes terminated with: code=killed/status=KILL`, `Memory peak: 64.0M`, `Memory swap peak: 0B`, `Service runtime: 197ms` — **the host survived**, and the unit's cgroup left no residue.

### 3.4 ON THIS HOST — where the grant comes from

**Read the shipped rule** (it is world-readable):

```
$ cat /usr/share/polkit-1/rules.d/49-ubuntu-admin.rules
polkit.addAdminRule(function(action, subject) {
    return ["unix-group:sudo", "unix-group:admin"];
});
```
`[verified here — file read on 2026-12-08]`

> **CORRECTION to the briefed receipt, stated for the record:** the shipped rule uses **`polkit.addAdminRule`**, not `polkit.addRule`. `addAdminRule` is the *admin-identity* rule — it grants **admin identity** to the listed groups, and admin identity is what satisfies an `auth_admin` action outright.

**Group membership** (`/etc/group`, read on 2026-12-08) `[verified here]`:

```
sudo:x:27:nea          ← uid 1000's user IS in group `sudo`  ⇒ the unix-group:sudo arm of the rule applies
admin:x:110:           ← `admin` has NO members on this host
adm:x:4:syslog,nea     ← `nea` is in `adm`, but the shipped rule does NOT name `adm`
```

⇒ The grant rests on the **`unix-group:sudo`** arm of `49-ubuntu-admin.rules`: uid 1000 holds admin identity, so `auth_admin` on `org.freedesktop.systemd1.manage-units` is satisfied outright — **no prompt, no password**.

**CAVEAT — state it plainly:** `/etc/polkit-1/rules.d` is **not readable by uid 1000**:

```
$ ls -la /etc/polkit-1/rules.d
ls: cannot open directory '/etc/polkit-1/rules.d': Permission denied
```
`[verified here — observed as uid 1000 on 2026-12-08]` The briefed mode `root:polkitd 0750` could not be confirmed (the directory is unreadable). **Consequence: a further LOCAL grant cannot be excluded, and cannot be enumerated.** The rule set that actually decided your probe is therefore only *partly* visible to you.

---

## 4. IF IT IS MISSING — the exact grant to add

> **This is an OPERATOR/deployment decision. The lane ships CODE; the grant is applied by the operator.** Nothing in this lane applies it for you.

Create a root-owned, `0644` file in `/etc/polkit-1/rules.d/` — e.g. `50-ensemble-ram-guard.rules`:

```
polkit.addRule(function(action, subject) {
  if (action.id == "org.freedesktop.systemd1.manage-units" && subject.user == "nea") {
    return polkit.Result.YES;
  }
});
```

Then reload polkit:

```
systemctl reload polkit
```
(or: `dbus-send --system --type=method_call --dest=org.freedesktop.systemd1 /org/freedesktop/systemd1 org.freedesktop.systemd1.Manager.Reload`)

Then **re-run the §3 verify commands and the disposable probe** (§3.1, §3.3) and confirm `exit=0` with no prompt.

Notes that matter:
- The rule names **`subject.user`** (`nea`) — the polkit *caller* is uid 1000, so the rule must match the caller, not the payload. The payload's identity is pinned separately by `--uid`/`--gid` (§8).
- **`systemctl reload polkit` is enough** — no reboot, no daemon restart.
- The daemon's own capability probe re-detects the capability (a boot probe **plus** a per-spawn creation), so **no daemon restart is strictly required** — but a restart makes the boot line reflect it (`containment=service reason=capability=available`, §1).

---

## 5. REVERT

Remove the rule file (or the rule block) and `systemctl reload polkit`.

**There is NO state to undo:** no unit file was changed, no data was written, no daemon config was mutated, no unit was installed.

After the revert the guard's capability probe stops finding the capability and the default containment mode **`require`** REFUSES guarded executions with a typed envelope naming the missing capability — **the command is never started**. That is the intended fail-closed posture, **not a regression**.

To restore the previous behaviour instead of refusing, set the mode explicitly: `RAM_GUARD_CONTAINMENT=tracked` (sampling lane only — weaker, operator opt-in) or `auto` (service first, stated tracked fallback).

---

## 6. Why a transient SERVICE and not a delegated subtree — the OOMPolicy probe outcome (measured)

A disposable probe unit with **`Delegate=memory`** + **`OOMPolicy=stop`** + **`MemoryMax=192M`** and a CHILD cgroup capped at 64 MiB:

- child `memory.events`: `max=35 oom=1 oom_kill=1`; the child's `memory.events.local` **the same**;
- the **UNIT's hierarchical** `memory.events`: `max=35 oom=1 oom_kill=1` ← **the child's kill ROLLED UP**; the unit's own `memory.events.local`: `0/0/0` ← the unit's own cgroup had no OOM event; unit `memory.peak` 71.9 MiB (its own 192 MiB limit never approached);
- kernel: `oom-kill:constraint=CONSTRAINT_MEMCG,…,oom_memcg=/system.slice/probe-oomdel2-20261208.service/probechild,task_memcg=…/probechild,task=python3,pid=3675329,uid=1000`;
- systemd: `probe-oomdel2-20261208.service: A process of this unit has been killed by the OOM killer.` → `Failed with result 'oom-kill'`; the payload received **SIGTERM 125 ms after the trigger while still alive** (`Result=oom-kill`, `code=exited/status=143`);
- a **CONTROL leg** (OOM in the unit's OWN cgroup) produced the **identical** systemd reaction, proving the harness could observe the reaction at all.

`[lane receipt — not re-verified here]`

```mermaid
flowchart LR
  subgraph A["REJECTED - Delegate=memory (child cgroup)"]
    direction TB
    A1["ensemble-main.service<br/>the daemon unit<br/>memory.max=max, OOMPolicy=stop"]
    A2["guarded execution<br/>child cgroup, memory.max=64M"]
    A3["unit hierarchical memory.events<br/>max=35 oom=1 oom_kill=1<br/>(rolled up from the child)"]
    A4["THE WHOLE DAEMON UNIT IS KILLED<br/>the whole nest goes down"]
    A1 -->|"contains"| A2
    A2 -->|"OOM kill rolls up"| A3
    A3 -->|"OOMPolicy=stop fires on the unit"| A4
  end
  subgraph B["SHIPPED - transient SERVICE (sibling cgroup)"]
    direction TB
    B1["ensemble-main.service<br/>the daemon unit - untouched"]
    B2["ensemble-exec-ID.service<br/>sibling cgroup<br/>MemoryMax=reservation<br/>MemorySwapMax=0, OOMPolicy=stop"]
    B3["guarded execution<br/>the payload (child of systemd)"]
    B4["only THAT unit dies<br/>Result=oom-kill<br/>daemon unit untouched, NRestarts=0"]
    B2 -->|"contains"| B3
    B3 -->|"CONSTRAINT_MEMCG oom-kill"| B4
  end
  B1 -.->|"sibling under /system.slice/<br/>no roll-up, no blast radius"| B2
```

**⇒ CONCLUSION:** in a `Delegate=memory` shape, an OOM kill of **ANY** guarded execution propagates to the **daemon unit's hierarchical `memory.events`** and `OOMPolicy=stop` takes the **WHOLE daemon unit** down — the exact blast radius this lane closes (on 2026-12-07 the daemon's unit was killed by the OOM killer and the whole nest went down with it). `[lane receipt — not re-verified here]`

**Two further nails:**
1. the delegate shape requires the daemon to move **ITSELF** out of its own unit cgroup before a child's `memory.max` is enforceable at all (`EBUSY`, the no-internal-process rule);
2. `cgroup.subgroup_control` **does not exist on kernel 6.8** — the `+memory` enable needs the unit cgroup drained first.

**Why the transient SERVICE is provably safe:** the transient unit's cgroup is a **SIBLING** of the daemon unit's cgroup under `/system.slice/`, so the daemon unit provably never takes the kill. Reference probe 2026-12-08: a `CONSTRAINT_MEMCG` kill inside `/system.slice/probe-ramguard8-3597477.service` with the daemon unit untouched (`NRestarts=0`, no "killed by the OOM killer" line). `[lane receipt — not re-verified here; the unit name and the oom-kill result ARE corroborated by investigation.md probe 2i/2j, which records `Finished with result: oom-kill`, `Memory peak: 128.0M`, and the cgroup removed afterwards — the "daemon unit untouched / NRestarts=0" half is the lane's claim only]`

**Code anchors for the shipped shape** `[verified here]`: the transient unit is built with `--wait`, `--pipe`, `--uid=`, `--gid=`, `--property=MemoryMax=`, `--property=MemorySwapMax=`, `--property=OOMPolicy=stop` (`daemon/services/ram_guard/platform/linux_cgroup.py:494-501`); the unit name is `ensemble-exec-<tracking_id>.service` (`:117`, `:462-467`); the kill targets the **UNIT** (`systemctl kill` / `systemctl stop`), never only the `--wait` client (`:635-647`); the unit is read **before** it is garbage-collected (hence **no `--collect`** on the spawn path) and then cleaned up with `reset-failed` (`:57-60`, `:652-655`).

---

## 7. The three roles and the other platforms

### 7.1 ACCOUNTING (portable core)

Ceiling from `MemAvailable` at spawn; the fleet/lane RESERVATION ledger; the kill DECISION; the typed envelope; the structured log line.

The fleet algebra is **corrected** and authoritative as follows `[verified here — `daemon/services/ram_guard/budget.py`]`:

```
A = MemAvailable at spawn            (the host's REAL headroom)
D = the daemon's own ANONYMOUS footprint
R = RAM_GUARD_FLEET_RESERVE_BYTES    (default 512 MiB)

fleet_budget_now = max(0, min( RAM_GUARD_FLEET_FRACTION x A ,
                               A - D - R ,
                               RAM_GUARD_FLEET_HARD_CAP_BYTES ))

lane_budget      = RAM_GUARD_LANE_FRACTION x fleet_budget_now

admission (serialized):
    per_exec_ceiling = clamp( RAM_GUARD_CEILING_FRACTION x A ,
                              FLOOR, HARD_CAP )
    ceiling_i         = min(per_exec_ceiling, lane_remaining, fleet_remaining)
    if ceiling_i < FLOOR:  REFUSE  (reason "budget-exhausted")
```

**D is ANONYMOUS-only** — the daemon's own `anon` footprint (cgroup `memory.stat` `anon` line, or the `/proc` `RssAnon` sum), **never `memory.current`/`MemoryCurrent`**, which includes reclaimable page cache (`budget.py:43-47`, `platform/__init__.py:119-133`). `[verified here]`

**RESOLVED — the stale paragraph is GONE.** This warning used to point at `budget.py:79-87`, which described a base of "MemAvailable + Σ live consumption". That paragraph was **corrected** in commit `a3efd6883` (the `+ Σ live usage` term was removed deliberately: it handed out memory the host did not have). There is no contradictory text left in the module — derive from the corrected algebra above (`budget.py:15-47`), which is the only statement of the base. `[corrected 2026-12-08 — the earlier "[verified here]" stamp on the stale-paragraph claim is withdrawn: the code it described has moved]`

### 7.2 ENFORCEMENT (platform-specific kill, behind ONE seam)

| Enforcer | Status | Mechanism |
|---|---|---|
| `linux-cgroup` | **IMPLEMENTED** (primary) | The transient SERVICE: `MemoryMax` = the execution's reservation, `MemorySwapMax=0`, `OOMPolicy=stop`, sibling cgroup under `/system.slice/`. |
| `linux-tracked` | **IMPLEMENTED** (fallback + always-on second line) | Hardened process/session/env-stamp tracking; **operator opt-in**. |
| `macos-rlimit` | **NAMED, NOT IMPLEMENTED** | `setrlimit(RLIMIT_AS)`, enforced by the parent — **no privilege**. Future leg. |
| `windows-jobobject` | **NAMED, NOT IMPLEMENTED** | `JOB_OBJECT_LIMIT_JOB_MEMORY`, owned by the creating process — **no elevation**. Future leg. |

`[verified here — `daemon/services/ram_guard/platform/__init__.py`, `:72-75`]`

**PRINCIPLE: "enforce WITHOUT privilege" travels; "cgroup" is only its Linux implementation.** A platform with **no enforcer registered** is **REFUSED**, naming the platform — e.g. `containment-unavailable: no memory enforcer for Darwin (macos-rlimit not implemented)` (`platform/__init__.py:39-41`). `[verified here]`

### 7.3 OBSERVATION / SUPERVISION (deployment)

macOS has **NO native per-process OOM kill**, so its leg is **enforce-by-limit + observe-by-watchdog**.

The daemon publishes its budget snapshot **ATOMICALLY** to a file that **SURVIVES the daemon's death**, so an EXTERNAL supervisor can read the last known state and decide a restart or a cleanup of recorded orphaned executions. The daemon remains the **only writer of live state**; the file is **decision support**.

**The published budget snapshot must live on a DURABLE path — the INSTALL TREE**, e.g. `/home/nea/agents-ensemble/.agents/shared/state/ram_guard_budget.json`, configurable via `RAM_GUARD_BUDGET_SNAPSHOT_PATH` — **never inside a release directory and never in `/tmp`**.

- **Precedent 1:** the tool-usage digest was written into `releases/<v>/…` and was **SILENTLY DELETED by retention** (wi-1ca84e44) — **a snapshot that dies with the next release is not a snapshot.**
- **Precedent 2 (house rule D10):** an instrument in `/tmp` is an instrument that dies with the evidence.
- The file must survive **BOTH a daemon death AND a release eviction**, because the observer reads it **WHILE THE DAEMON IS DOWN** — precisely when the daemon's own memory and its in-memory ledger are unreadable.
- The publisher writes **ATOMICALLY**: temp file in the **same directory** → `fsync` → **atomic rename** (`os.replace`) → `fsync` of the directory. A reader sees **either** the complete previous snapshot **or** the complete new one; **a half-written snapshot read by a watchdog is WORSE than a missing one.**
- If the resolved path would land under a release dir or under `/tmp` (or any tmpfs mount), the publisher **REFUSES to write there** — **ERROR log + failure counter + `snapshot_published: false`** — and the **ENFORCEMENT path is unaffected**: the observer's read-side degrades and says so.
- **Freshness triple:** timestamp (`generated_at`) + **boot epoch** + **instance id**. An external watchdog uses it to tell a live snapshot from a stale one and to decide "the daemon died at T".

`[verified here — `daemon/services/ram_guard/publisher.py` (path rules + atomic write contract), `:99-125` (volatile refusal: `releases/`, `/tmp`, `gettempdir()`, every tmpfs mount), `:145-177` (path resolution: configured → `<install_root>/.agents/shared/state/ram_guard_budget.json` → `<data_dir>/…` → none), `:280-294` (mkstemp in the same dir → `fsync` → `os.replace` → `fsync` dir), `:331-338` (**the file is never deleted**), `snapshot.py:114-132` (freshness triple), `config.py:1536-1544` (`RAM_GUARD_BUDGET_SNAPSHOT_PATH`)]`

**The install root is resolved by definition**, not by assumption: the publisher walks up from the running module's file and stops at the first ancestor that **contains** a `releases/` child — that directory is the install root by definition (`publisher.py:128-142`, `_find_install_root`); the fallback is the configured data dir, and no durable location at all ⇒ the publisher stays unpublished and says so (`publisher.py:145-177`). `[verified here]`

---

## 8. Operational notes the operator needs

- **Default containment mode is `require`** (fail closed); `auto` (service → **stated** fallback to the tracked enforcer) and `tracked` are **explicit operator opt-ins**. An unknown mode value **aborts boot** — never a silent downgrade. `[verified here — `daemon/config.py`, `:1502-1514`]`
- **`MemorySwapMax=0` is MANDATORY, not cosmetic:** with this host's 8 GiB swap a 200 MiB hog was **absorbed into swap** (`peak 146.5M`, `oom_kill=0`, `Result=success`) — **no OOM, no reaction**; without it the breach hides in swap. `[lane receipt — not re-verified here]` The knob is `RAM_GUARD_EXEC_SWAP_MAX_BYTES`, default `0`; the shipped unit sets `--property=MemorySwapMax=` from it (`linux_cgroup.py:500`, `config.py:1516-1522`). `[verified here]`
- The per-execution ceiling and the fleet budget are derived from **AVAILABLE memory at spawn**; the fleet budget is bounded by **`MemAvailable − the daemon's own ANON memory − a safety reserve`** and by an **absolute hard cap** (§7.1). **Reclamation is not a claim on RAM: only anonymous memory counts, never `MemoryCurrent` (page cache is reclaimable).**
- **`--uid`/`--gid` pinning is MANDATORY:** system-bus payloads run as **ROOT** unless pinned. The shipped path pins `--uid=<euid> --gid=<egid>` (`linux_cgroup.py:497-498`). `[verified here; the ROOT default is the lane's measured receipt (investigation probe 2f)]`
- **Do NOT put a `--` separator before the payload.** The house bash overlay guard's `systemd-run` option table has **no `--` entry**, so its arity is unknown and the scan **fails closed** as `unresolved-unit`. `[verified here — `--` is in neither `_SYSTEMD_RUN_VALUE_OPTIONS` (`daemon/tools/_systemctl_guard.py:500-505`) nor `_SYSTEMD_RUN_FLAG_OPTIONS` (`:587-592`); the fail-closed token is `UNRESOLVED_UNIT_TOKEN = "unresolved-unit"` (`:276`); the unknown-arity rule is documented at `:583-586` and `:633-643`]`
  *(The daemon's own transient-unit path is unaffected — it is not parsed by the agent-command guard.)*
- The daemon **creates and cleans up its own transient units** (**no `--collect`**, so the unit `Result` can be read before it is garbage-collected; then `stop` + `reset-failed` so no unit rows leak), and a **boot sweep stops any leftover `ensemble-exec-*.service`** from a previous daemon life (their consumer is gone); a failed sweep is an ERROR, never silent. `[verified here — `linux_cgroup.py`, `:117`, `:652-655`, `:665-700`]`
- **The snapshot path is configurable; the publisher refuses volatile paths (release dirs, `/tmp`) by design.** If the boot line shows **`snapshot_published=false`**, the watchdog has **no read-side while the guard still enforces** — fix the path (or the directory's writability) before you rely on external supervision. `[verified here — `publisher.py` (`status()`), `:252-269` (refusal + ERROR), `api.py:5711-5729` (the boot line)]`
- **Optional fence:** `RAM_GUARD_EXEC_DENY_UNIT_SPAWN` (default **OFF**) denies the child unit access to **both** bus sockets (`/run/dbus` and `/run/user/<uid>/bus`) so a guarded execution cannot mint its own scope on either bus. Leave it OFF unless you need it — it blinds legitimate `systemctl` reads inside guarded executions. `[verified here — `config.py`]`

---

## 9. What this lane does NOT touch

- **`ensemble-main.service` is NOT modified:** no `MemoryHigh` / `MemoryMax` / `OOMPolicy` / `Delegate=` change. The unit's memory policy is a **separate, Emperor-level decision**. `[verified here — the shipped code reads the daemon unit's own cgroup only to MEASURE its anonymous footprint (`platform/footprint.py`); it never writes unit properties]`
- The **shared linux/ubuntu deployment document** is owned by **another lane** (the D2 census-helper job `90d5e723-35f3-4a9a-998c-1a939252874j`); this handover is the file the front door points at. **Do not edit the shared document from this lane.**
- **This lane DOES edit the runbook** — `docs/runbooks/ram-guard-and-unit-bounds.md` grew a full **Appendix K** (the tool-level containment contract: the ceiling, the fleet algebra, the containment shape, the privilege surface, the modes, the roles, the durable channel, the overhead). The earlier "no runbook edit" line was **false** and is withdrawn.
- **No unit-file edit**, and no source edit beyond the guard's own modules (plus the composition-root wiring in `daemon/api.py` and the two tool lanes' call sites).
- **No version/release is cut** by this lane.

---

## Capability → status → verify → grant → revert

| Capability | Status on the reference host | Verify command | Grant if missing | Revert |
|---|---|---|---|---|
| `org.freedesktop.systemd1.manage-units` (create a transient unit on the **system** bus) | **ALREADY GRANTED** to uid 1000 — admin identity via `sudo`; the right is exercised by the daemon's own upgrade lane every promote `[lane receipt]` | `pkcheck --action-id org.freedesktop.systemd1.manage-units --process $$ ; echo "exit=$?"` → `exit=0`, no prompt | `/etc/polkit-1/rules.d/50-ensemble-ram-guard.rules` (`polkit.addRule`, `subject.user == "nea"` → `polkit.Result.YES`) + `systemctl reload polkit` | remove the file / block + `systemctl reload polkit` |
| Transient **SERVICE** creation with `MemoryMax` + `MemorySwapMax=0` + `OOMPolicy=stop` | **AVAILABLE** — probe: `Result=oom-kill`, `Memory peak: 64.0M`, 197 ms, host survived | `systemd-run --unit=probe-<ts> --wait --collect --pipe --uid=1000 --gid=1000 -p MemoryMax=64M -p MemorySwapMax=0 -- python3 -c "<alloc 400MiB>"` → kernel `oom-kill:constraint=CONSTRAINT_MEMCG oom_memcg=/system.slice/probe-<ts>.service`, systemd `result: oom-kill` | same grant as above (one right, both legs) | same as above |
| Payload identity pinning (`--uid`/`--gid`) | **AVAILABLE** — no privilege needed; **mandatory** because the system bus defaults the payload to **ROOT** | inspect the probe unit: `--uid=1000 --gid=1000` in the argv; the payload's `id -u` is `1000` | none — it is a launch-argument obligation, not a capability | n/a |
| System **bus** reachable from a daemon-child shell | **AVAILABLE** (systemd 255.4, cgroup v2); the **user** bus is NOT available on this host | `systemd-run --scope --quiet true` → exit 0; `systemd-run --user --scope --quiet true` → "Failed to connect to bus: No medium found" | n/a — use the system bus + uid/gid pinning | n/a |
| Direct **child cgroup** creation under the daemon unit's cgroup | **NOT AVAILABLE** to uid 1000 (root-owned `0755`; `mkdir` → Permission denied) — this is WHY the transient SERVICE is used | `mkdir /sys/fs/cgroup/system.slice/ensemble-main.service/probe-tmp` → `Permission denied` | n/a — do **not** grant it; the transient service is the supported route | n/a |
| `Delegate=memory` + `OOMPolicy=stop` on the daemon unit | **REJECTED — DO NOT ENABLE**: the child's OOM kill rolls up to the unit's hierarchical `memory.events` and takes the WHOLE daemon unit down | (the probe in §6) `probe-oomdel2-20261208.service` → unit `memory.events` `oom_kill=1`, unit `memory.events.local` `0/0/0` | **none — never grant this** | n/a |
| Durable budget-snapshot path | **AVAILABLE** — `<install_root>/.agents/shared/state/ram_guard_budget.json` by default; volatile paths (release dirs, `/tmp`) are REFUSED by design | boot line `snapshot_published=true`; `ls -l /home/nea/agents-ensemble/.agents/shared/state/ram_guard_budget.json` | set `RAM_GUARD_BUDGET_SNAPSHOT_PATH` to a durable, writable directory | unset the knob (the default resolves again); the file is never deleted by the daemon |
| `macos-rlimit` / `windows-jobobject` enforcers | **NOT IMPLEMENTED** — a platform with no enforcer is REFUSED, naming the platform | the refusal text: `containment-unavailable: no memory enforcer for Darwin (macos-rlimit not implemented)` | n/a — implement the enforcer on the seam, not a privilege | n/a |
