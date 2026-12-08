# D2 — Privileged census helper: integration design (DESIGN ONLY)

**Commission:** D2 deployment package — the Emperor-approved narrow-form privileged
census helper (Discord 2026-12-08). **Base:** `origin/latest@db0c61521`, branch
`feature/d2-reclaim-census-helper`. **Status of this document:** DESIGN. The reclaim-lane
code is NOT modified by the D2 package; every code anchor below is read-only and cites
`db0c61521`. The instrument, the unit and the handover runbook are authored (see
§1); the lane-side wiring is specified here for a follow-up code commission.

---

## 1. The package (what is authored, where)

**NAMING (portability seam map, job `df2866c2`):** unit **`ensemble-proc-census.service`**,
script **`ensemble-proc-census.py`**, pin `ensemble-proc-census.sha256`, config
`ensemble-proc-census.env`, trigger rule `40-ensemble-proc-census.rules`, receipt store
`/var/lib/ensemble-proc-census/`. The script's extension is `.py` because the instrument
is Python 3 stdlib (repo convention: `scripts/maintenance/*.py`; the sibling
`scripts/protection/*.sh` artifacts are bash) — the front door's `.sh` example is
illustrative; the distinctness requirement (script name ≠ unit name) and the
consistency requirement are met.

**PLATFORM SPLIT FROM DAY ONE (class-D finding, job `df2866c2`):** the source of the
"held" signal sits behind ONE named interface that lives INSIDE the pinned script, so
the sha256 pin covers the whole script INCLUDING the seam (a platform source added as
a loose import or an env-selected file is exactly the drift the pin refuses):

| Piece | Where | State |
|---|---|---|
| the interface `CensusSource` | `scripts/protection/ensemble-proc-census.py:225` | PRESENT |
| the dispatch `select_census_source()` | `…/ensemble-proc-census.py:253` | PRESENT — by platform NAME (never env, never an external file) |
| `census_source_linux()` | `…/ensemble-proc-census.py:263` | PRESENT |
| `census_source_macos()` | `…/ensemble-proc-census.py:268` | PRESENT as a REFUSING stub |
| `LinuxProcCensusSource` | `…/ensemble-proc-census.py:745` | **IMPLEMENTED** — `/proc` cwd/exe/fd under `CAP_SYS_PTRACE` + `CAP_DAC_READ_SEARCH`; `source_fidelity = "blocking"` |
| `MacosCensusSource` | `…/ensemble-proc-census.py:778` | **DOCUMENTED, NOT IMPLEMENTED** — on darwin: `census_source=macos-unimplemented`, `source_fidelity=unimplemented`, `complete=false`, non-zero exit; NEVER a silent empty holder list |
| `UnsupportedPlatformCensusSource` | `…/ensemble-proc-census.py:845` | refuses (same contract) |

**Why the split exists.** The named-helper-unit closure solves LINUX ONLY, and macOS is
a ruled SUPPORTED PRODUCTION NEST (24/7, its own deployment). A `/proc`-hard-coded
census would make a macOS nest's retire lane **permanently** a no-op — not temporarily
blocked — so reclaim/retire would not exist there and its volume would be a **one-way
ratchet**. The interface therefore exists now; the macOS implementation is the
portability lane's.

**THE FIDELITY ASYMMETRY (it decides safety).** The house macOS idiom is
`lsof -a -p PID -d cwd` / `ps` (`scripts/stop-ensemble.sh:489,498`) — it resolves a
process's **cwd** only. A process holding a file open **NOT as its cwd** is **INVISIBLE**
to it; the Linux `/proc` oracle sees **any open fd pointing at the path**. A macOS
oracle of that shape **CAN MISS a holder**, and a missed holder means freeing something
alive — the double-writer hazard this house has already paid for.

**LEADER RULING (binding): the macOS oracle is ADVISORY-ONLY-AND-ESCALATE — it may
NEVER be the blocking axis for retire-by-rule.** An advisory-fidelity census means
"occupancy NOT proven" ⇒ **refuse to retire** + **surface to the operator** (the same
fail-closed path as helper-absent / incomplete). The portability lane is stating the
same from the seam side; the two agree.

**WHAT A macOS IMPLEMENTATION WOULD NEED (owned by the portability lane; NOT here):**
a different privilege model (no `CAP_SYS_PTRACE` on darwin ⇒ root uid 0 or an entitled
helper); a `launchd`-shaped helper (a LaunchDaemon in the house's `com.ensemble.*`
plist shape, not a systemd unit) whose pin check is the script's own sha (the
`ExecStartPre` equivalent); and — for a BLOCKING rather than advisory source — real fd
enumeration (`lsof -p PID` for all fds, slow and stall-prone on network mounts, or a
compiled helper over `proc_pidinfo(PROC_PIDLISTFDS)` +
`proc_pidfdinfo(PROC_PIDFDVNODEPATHINFO)` + `proc_pidinfo(PROC_PIDVNODEPATHINFO)`, the
darwin analog of `readlink /proc/<pid>/fd/N` and `/proc/<pid>/cwd`), as root.

**THE UNIT IS AN IMPLEMENTATION OF THE INTERFACE, NOT THE INTERFACE.** The systemd
unit is one implementation of `CensusSource` (the Linux one); the interface lives in
the script so the pin covers it.

**THE ONE SENTENCE THAT GOVERNS EVERY RECEIPT CONSUMER:** *"no holder found" from an
incomplete read is not a finding — it is a blind spot wearing a verdict's clothes.*
Absent helper · missing capability · sha drift · incomplete census · advisory-fidelity
source ⇒ **refuse to retire**, never "no holder found".


| Artifact | Repo path | Host path (devops installs) |
|---|---|---|
| The instrument | `scripts/protection/ensemble-proc-census.py` | `/usr/local/lib/ensemble/ensemble-proc-census.py` — root:root 0755 |
| The sha pin | `scripts/protection/ensemble-proc-census.sha256` | `/usr/local/lib/ensemble/ensemble-proc-census.sha256` — root:root 0644 |
| The privileged boundary | `scripts/protection/ensemble-proc-census.service` | `/etc/systemd/system/ensemble-proc-census.service` — root:root 0644 |
| The config (non-secret paths) | `scripts/protection/ensemble-proc-census.env` | `/etc/ensemble-proc-census.env` — root:root 0644 |
| The narrow trigger (polkit) | `scripts/protection/40-ensemble-proc-census.rules` | `/etc/polkit-1/rules.d/40-ensemble-proc-census.rules` — root:root 0644 |
| Deployment map | `scripts/protection/README.md` (D2 rows + section) | — |
| Handover runbook | `docs/runbooks/ensemble-proc-census-install.md` | — |
| Deployment doc update | `docs/deployment.md` §14 (+ §9 VM quick-ref row) | — |

Why `scripts/protection/`: it is the repo's declared **version-controlled source of truth
for host armor** (README L13-15) — root-owned units and scripts that live outside the
release payload and are installed by devops from a deployment map. The retire gate and
its census core live in `scripts/maintenance/`; the helper is deliberately NOT there: it
is not a maintenance-lane script the daemon runs, it is host armor the daemon can only
*trigger*.

Why the install target is `/usr/local/lib/ensemble/` and not `/usr/local/sbin/` (the
sibling precedent): `/usr/local/sbin` is on the default PATH — a typo away from an
operator shell; the dedicated root-owned dir is on no PATH, so **the unit is the only
invocation path**. Why NOT a user-writable dir (`/home/nea/.local/bin/…`): a root-owned
unit executing a daemon-user-writable script is a privilege-escalation path, not a guard.
The precedent `/home/nea/.local/bin/credential-ref-screen.sh` is cited only for its SHAPE
(sha256 named in every receipt), never for its location.

---

## 2. The integration point, anchored (read-only; `db0c61521`)

The occupancy leg lives in the retire executor and its decision core:

| # | File : lines | What | Role in D2 |
|---|---|---|---|
| A | `scripts/maintenance/retire_stage_trees.sh:296-307` | `scan_proc(root, exclude)` — ONE process-census scan per decision pass; delegates to the core's `read_process_table` | **THE SEAM.** This is the only place the executor reads `/proc`. D2 replaces its *input* with the privileged receipt, never its logic. |
| B | `scripts/maintenance/retire_stage_trees.sh:310-341` | `Ctx.__init__` — `exclude = {os.getpid()}` (L332), `self.proc_table, self.proc_present, self.proc_err = scan_proc(...)` (L333), then `proc_complete / proc_inspected / proc_unreadable` (L334-341) | The decision pass's inputs. The receipt is consumed HERE, before any tree is evaluated. |
| C | `scripts/maintenance/retire_stage_trees.sh:343-356` | `Ctx.held_pids(real_path)` — live pids whose `cwd` is under the tree (`path_is_within(os.path.realpath(row.cwd), real_path)`), `None` when unknowable | The **cwd leg**. Unchanged in logic; fed from the receipt's rebuilt `ProcessTable`. |
| D | `scripts/maintenance/retire_stage_trees.sh:358-364` | `Ctx.proc_reason()` — the named refusal `proc-census-partial(inspected=M/of=P,unreadable=K)+unknown-held` | The fail-closed vocabulary the lane keeps (D2 adds sibling reasons, §8). |
| E | `scripts/maintenance/retire_stage_trees.sh:377-464` | `evaluate_tree` — AXIS 3 at L401-402 (`held = ctx.held_pids(real)`), reasons at L431-437 (`held=unknown(...)`, `held=pids:<pids>`, `ctx.proc_reason()` when `not ctx.proc_complete`), `held_unknown` at L460 | Where holders become REFUSE reasons. D2's fd/exe legs surface HERE (same vocabulary). |
| F | `scripts/maintenance/retire_stage_trees.sh:531-550` | the `--json` output's `proc_census` block (`complete / inspected / present / unreadable / error`) | D2 extends it with the receipt's binding fields (§6). |
| G | `scripts/maintenance/retire_stage_trees.sh:562-591` | `--apply`: the FRESH re-decision (`fresh_ctx = Ctx()`, L569) immediately before each `git worktree remove` | **D2 re-triggers the helper here** — the fresh pass must carry a fresh receipt, not reuse the earlier one. |
| H | `scripts/maintenance/disk_reclaim_eligibility.py:1777-1865` | `read_process_table(proc_root, exclude_pids)` — the core's reader; `ProcessRow` L400-416, `ProcessTable` L419-436 (`complete` ⇔ `visibility == "full"`) | The receipt is rebuilt into THIS type, so `held_pids` and `evaluate_liveness` (L1122-1200) keep their exact semantics. |
| I | `scripts/maintenance/disk_reclaim_eligibility.py:1230-1363`, `:1383-1392` | `evaluate_lane_ownership`, `census_read_is_complete` (completeness = COVERAGE, `bool(rows)`) | The OWNERSHIP leg — not D2's; the receipt only BINDS the census file by sha256 so both legs are provably the same pass. |
| J | `docs/runbooks/stage-tree-lifecycle.md:332-344` | Close Gate **S4 UNOCCUPIED** — the `readlink /proc/*/cwd` scan the unprivileged ceremony runs | The same blind leg at the gate level; the receipt is the evidence S4 consumes once wired. |
| K | `docs/runbooks/disk-stage-tree-retire.md:102-124` | "PROCESS CENSUS COMPLETENESS (fail closed)" — unreadable cwd = UNKNOWN-HELD; partial ⇒ refuse | The documented rule D2 keeps verbatim and makes *satisfiable* under privilege. |

---

## 3. TRIGGER — how the lane starts the unit (narrow, argument-free)

**Mechanism: an exact polkit rule, scoped to ONE unit and ONE verb.**
`scripts/protection/40-ensemble-proc-census.rules` grants a local member of
`ensemble-admins` (the daemon user `nea` is one) exactly
`org.freedesktop.systemd1.manage-units` with `unit == "ensemble-proc-census.service"`
and `verb == "start"`. Everything else about that unit — `stop`, `restart`, `reload`,
`manage-unit-files` (enable/disable/mask/link) — is `NOT_AUTHORIZED` by this rule. The
file sorts BEFORE the house family rule `50-ensemble-units.rules`
(`docs/runbooks/systemd-adoption.md` §4), whose `^ensemble-[0-9A-Za-z@._-]+\.service$`
pattern already matches this unit's name; polkit takes the FIRST non-null verdict in
filename order, so the narrow rule answers first and the family rule can never widen
this unit beyond `start`.

The lane runs, as the daemon user, from a shell:

```bash
systemctl start ensemble-proc-census.service      # blocks until the oneshot exits; rc≠0 on failure
```

Why polkit and not sudo: it is the house precedent for the ensemble unit family (the
adoption lane and the promote executor's transient units); it keeps the setuid `sudo`
binary out of the daemon's path; the start is journalled under
`_SYSTEMD_UNIT=ensemble-proc-census.service`. **Alternative for a host without the
polkit rules engine** (install ONE of the two, never both) — an exact-command sudoers
rule with no arguments:

```
# /etc/sudoers.d/ensemble-proc-census   (root:root 0440, validated with visudo -cf)
nea ALL=(root) NOPASSWD: /usr/bin/systemctl start ensemble-proc-census.service
```

sudoers matches the argv list exactly, so `systemctl start ensemble-proc-census.service
--no-block`, `… start X Y`, `… stop …`, `… edit …` are all refused; `/var/log/auth.log`
records each use. (NOPASSWD is acceptable here ONLY because the command is one fixed,
observe-only start — the pre-C1 NOPASSWD hazard noted in `docs/deployment.md` §8 was
*NOPASSWD to an arbitrary-command wrapper*, not to a single fixed unit start.)

**What the trigger does NOT carry.** No arguments, no environment: systemd ignores the
caller's environment for system units. The only inputs are the root-owned `EnvironmentFile`
(`/etc/ensemble-proc-census.env`, naming two input PATHS and the receipt store) and
the two files those paths name — written by the lane (§4). A compromised daemon user
therefore cannot point the helper at arbitrary files, cannot widen its window, cannot
redirect its receipt store, and cannot run it with a different script.

---

## 4. INPUTS the lane writes BEFORE triggering (two small files, atomic)

Both live under a daemon-owned directory (`nea:nea 0700`, created by devops:
`/home/nea/.local/state/ensemble/`) and are named by `/etc/ensemble-proc-census.env`.
Root reads them through `CAP_DAC_READ_SEARCH` (`ProtectHome=read-only` keeps `/home`
readable, never writable for the unit).

| Input | Path (env key) | Content | Written by |
|---|---|---|---|
| Ownership census | `ENSEMBLE_PROC_CENSUS` = `/home/nea/.local/state/ensemble/proc-census.json` | the SAME JSON object of `wt.active.*` / `wt.claim.*` KV rows the lane passes to `retire_stage_trees.sh --census` | the lane, from the KV export (today a file seam — HANDOFF known-risk) |
| Candidate list | `ENSEMBLE_PROC_CENSUS_CANDIDATES` = `/home/nea/.local/state/ensemble/proc-census-candidates.txt` | one REALPATH per line: exactly the non-keep candidates of THIS pass, from `git worktree list --porcelain` (`retire_stage_trees.sh:467-488`), realpath'd, boundary-exact | the lane |

Write discipline: write to `<name>.tmp-$$` in the same directory, `mv` (rename) over the
final name — never a partial file; the receipt's sha256 of each file is what binds the
helper's view to the lane's view (§5 checks 6-7). The helper hashes and counts these
files; it never interprets the ownership verdicts (that stays in
`evaluate_lane_ownership`) and never trusts the candidate list beyond the lane's own
set-equality assertion.

Why the candidate list is a file and not the census rows: the RETIRE candidates are the
registered stage trees carrying the build-provenance sidecar
(`retire_stage_trees.sh:384-385`) — a tree with NO claim row (`NOT_OWNED`) is exactly the
kind that may be retired, so the ownership census cannot enumerate them. The lane already
enumerates them; it hands the helper the realpath set.

---

## 5. READ + VALIDATE — the lane's contract (every check is a REFUSE on failure)

The lane reads the receipt from the fixed path `/var/lib/ensemble-proc-census/latest.json`
(root:ensemble-admins 0640 — readable by the daemon user, writable by nobody but root),
and asserts, IN THIS ORDER, before it reads a single holder:

| # | Check | On failure |
|---|---|---|
| 1 | `systemctl start` returned 0 **and** the receipt file exists | `proc-receipt-missing` / `proc-receipt-trigger-failed(rc)` → refuse |
| 2 | `schema == "ensemble-proc-census/v1"`, `unit == "ensemble-proc-census.service"`, `identity.under_unit == true`, `identity.cgroup_unit` endswith `/ensemble-proc-census.service` | `proc-receipt-wrong-origin` → refuse (a hand-run script is not evidence) |
| 3 | **Read `assertion` and `complete` FIRST.** `assertion` must match `^complete\(rows=(\d+)\)$`, `complete == true`, `refuse_reasons == []` | the assertion's own `reason=` is the refusal (e.g. `proc:unreadable-cwd:3`, `census:no-census-source`, `aborted:signal:15`) → refuse |
| 3b | **`census_source` and `source_fidelity`:** `census_source == "linux-proc"` and **`source_fidelity == "blocking"`** (an advisory or unimplemented source ⇒ "occupancy NOT proven" ⇒ refuse + escalate — leader ruling) | `census-source-advisory` / `census-source-unimplemented` → refuse + escalate to the operator |
| 4 | `capabilities.missing == []` and `capabilities.bounding ⊆ {CAP_SYS_PTRACE, CAP_DAC_READ_SEARCH}` and `identity.no_new_privs == "1"` and `identity.seccomp_modes == "filter"` | `proc-receipt-boundary-degraded` → refuse |
| 5 | `instrument.sha256 == sha256(/usr/local/lib/ensemble/ensemble-proc-census.py)` **and** equals the first field of the root-owned pin `/usr/local/lib/ensemble/ensemble-proc-census.sha256` **and** equals the value recorded in `docs/runbooks/ensemble-proc-census-install.md` | `proc-receipt-sha-drift` → refuse (loudly — see §9) |
| 6 | `census.sha256 == sha256(--census FILE)` and `census.generated_at` (the file's mtime) is within ±1 s of the lane's write of that file; `census.complete == true` (POK stage-gate-02: rows > 0) | `proc-receipt-census-mismatch` → refuse |
| 7 | `candidates.sha256 == sha256(candidates file)` and `set(candidates.paths) == set(realpath of every non-keep candidate enumerated for THIS pass)` | `proc-receipt-candidates-incomplete` → refuse |
| 8 | `window.t1 ≥ t_trigger − 2s` (the lane stamps `t_trigger` right before `systemctl start`) and `now ≤ window.valid_until` | `proc-receipt-stale` → refuse |
| 9 | `proc_census.complete == true`, `proc_census.rows == len(processes)`, every `unreadable_*` list empty, `vanished_still_present == []`, `len(vanished) ≤ vanished_max_tolerance`, `excluded_self.pid` not in `processes` | `proc-census-partial(...)` (the existing vocabulary) → refuse |
| 10 | `rows` (from the assertion) `== len(processes)` | `proc-receipt-row-mismatch` → refuse |

Only then does the lane rebuild the decision core's type and feed the existing logic:

```python
table = ProcessTable(
    rows=tuple(ProcessRow(pid=p["pid"], cmdline=p["cmdline"], cwd=p["cwd"],
                          exe=p["exe"], start_time=p["start_ticks"]) for p in receipt["processes"]),
    visibility="full",
)
ctx.proc_table, ctx.proc_complete = table, True
ctx.proc_inspected, ctx.proc_present = len(table.rows), len(table.rows)
ctx.proc_unreadable = []
```

`Ctx.held_pids` (anchor C) then runs UNCHANGED on a complete table. **The fd and exe
legs** (new evidence the unprivileged scan never had) are added to `evaluate_tree`
(anchor E) from `receipt["holders"]`:

- `kind == "cwd"` → already covered by `held_pids`;
- `kind == "fd"` → `reasons.append("held=pids:<pids>(fd:<paths>)")` — a process with an
  open file under the tree is a WRITER/holder (the leg a cwd-only scan misses);
- `kind == "exe"` → `reasons.append("held=pids:<pids>(exe)")` — a binary running FROM the
  tree (e.g. `dist/ensemble-prod` of a stage tree) holds it (`ETXTBSY` on removal); the
  gate's old "exe leg is unreliable for venv interpreters" caveat was about *identity*
  heuristics under blindness — a PATH-RESOLVED exe under the tree is a real holder;
- `deleted == true` on any claim → still a holder (an unlinked-but-open file pins the
  inode) — refused with `held=pids:…(deleted)`;
- `namespaced == true` on any claim → `held=unknown(namespaced-claim)` — the kernel
  reported a path inside another mount namespace; the lane cannot map it to a candidate,
  so it is UNKNOWN-HELD, never unheld.

`--json` output (anchor F) gains `proc_census.source = "privileged-receipt"`, `receipt`
(path), `receipt_sha256`, `instrument_sha256`, `census_sha256`, `candidates_sha256`,
`window.t0/t1`, and the named refusal when any check fails.

**The fresh re-decision (anchor G) re-triggers the helper** (§3-§5 again) so the
pre-removal pass carries a receipt whose window closes after the first pass — otherwise
a holder that parked between the first pass and the removal is invisible. The cost is
one extra ~3-5 s oneshot per removal; the alternative is a TOCTOU the gate cannot see.

---

## 6. RECEIPT SCHEMA (as emitted by `ensemble-proc-census.py` v1.0.0)

Key order is part of the contract: the assertion is the FIRST key.

```jsonc
{
  "assertion": "complete(rows=412)",            // or "incomplete(rows=N,reason=…)"
  "complete": true,                              // read AFTER assertion, before anything else
  "verdict_disclaimer": "an INCOMPLETE read yields NO holder verdict — 'no holder found' from an incomplete read is not a finding, it is a blind spot wearing a verdict's clothes …",
  "refuse_reasons": [],                          // named reasons when incomplete
  "schema": "ensemble-proc-census/v1",
  "unit": "ensemble-proc-census.service",
  "census_source": "linux-proc",                 // the PLATFORM SEAM: which source produced the table
  "source_fidelity": "blocking",                // blocking | advisory | unimplemented — the lane requires "blocking"
  "platform": "linux",
  "source_available": true,
  "source_error": null,
  "invocation_id": "<systemd INVOCATION_ID>",    // correlatable via journalctl _SYSTEMD_INVOCATION_ID=
  "generated_at": "<iso-utc of t1>",
  "window": {"t0": "…", "t1": "…", "seconds": 3.1, "samples": 2,
             "ttl_seconds": 300, "valid_until": "<iso-utc>"},
  "instrument": {"path": "/usr/local/lib/ensemble/ensemble-proc-census.py",
                 "version": "1.0.0", "sha256": "<64 hex>", "pin": "/usr/local/lib/ensemble/ensemble-proc-census.sha256",
                 "mode_required": "root:root 0755"},
  "identity": {"uid": 0, "gid": 988, "euid": 0, "pid": 1234, "invocation_id": "…",
               "cgroup_unit": "system.slice/ensemble-proc-census.service", "under_unit": true,
               "unit_expected": "ensemble-proc-census.service",
               "no_new_privs": "1", "seccomp": "2", "seccomp_modes": "filter",
               "capabilities": {"required": ["CAP_SYS_PTRACE", "CAP_DAC_READ_SEARCH"],
                                 "effective": [...], "permitted": [...], "bounding": [...], "missing": []}},
  "census": {"path": "/home/nea/.local/state/ensemble/proc-census.json",
             "generated_at": "<mtime of the census file, iso-utc>",
             "sha256": "<64 hex of the file bytes>", "bytes": 812, "rows": 2,
             "assertion": "complete(rows=2)", "complete": true, "error": null},
  "candidates": {"path": "/home/nea/.local/state/ensemble/proc-census-candidates.txt",
                 "sha256": "<64 hex>", "rows": 13, "paths": ["/home/nea/ensemble-src-wt-stage-v0.32.17", …],
                 "complete": true, "error": null, "dropped_protected": []},
  "proc_census": {"assertion": "complete(rows=412)", "complete": true, "rows": 412,
                  "census_source": "linux-proc", "source_fidelity": "blocking", "sampled": true,
                  "present_a": 411, "present_b": 412,
                  "excluded_self": {"pid": 1234, "tree": {"1233": [1234]}},   // POK stage-gate-04
                  "unreadable_cwd": [], "unreadable_exe": [], "unreadable_cmdline": [], "unreadable_fd": [],
                  "environ_denied": {"a": 0, "b": 0}, "environ_absent": {"a": 412, "b": 412},
                  "vanished": [], "vanished_count": 0, "vanished_still_present": [],
                  "vanished_max_tolerance": 128, "pid_recycled_in_window": [],
                  "fd_special_total": 1803, "protected_holder_claims_dropped": 0},
  "holders": [   // PATH-RESOLVED claims only — a path, never an inode
    {"pid": 991, "ppid": 1, "uid": 0, "kind": "cwd|exe|fd", "path": "/home/nea/ensemble-src-wt-stage-v0.32.17/…",
     "candidate": "/home/nea/ensemble-src-wt-stage-v0.32.17", "fd": 3 | null, "deleted": false,
     "resolved_from": "readlink:/proc/991/fd/3", "exe": "/usr/bin/python3", "cmdline": "<redacted>",
     "start_ticks": 126131406.0, "namespaced": false, "samples": "AB"}],
  "df": {"before": {"at": "…", "filesystems": [{"device": "8:1", "source": "/dev/sda1",
             "target": "/", "probes": [...], "total_bytes": …, "free_bytes": …, "used_bytes": …, "avail_bytes": …,
             "used_ratio": 0.915917, "used_ratio_pct_exact": "91.59%",
             "used_ratio_pct_df_base_no_roundup": "91.59%",
             "files_total": …, "files_free": …}], "errors": []},
         "after": {…},
         "delta": [{"device": "8:1", "target": "/", "source": "/dev/sda1",
                    "free_before_bytes": …, "free_after_bytes": …, "free_delta_bytes": …,
                    "used_before_bytes": …, "used_after_bytes": …, "used_delta_bytes": …,
                    "used_ratio_before": 0.915917, "used_ratio_after": 0.915917,
                    "used_ratio_pct_exact_before": "91.59%", "used_ratio_pct_exact_after": "91.59%",
                    "total_bytes": …, "avail_bytes_after": …}],
         "note": "VOLUME-LEVEL accounting only: free bytes before/after + the TRUE used/size ratio (df's Use% is NOT reported — it rounds UP and its denominator is used+avail). NEVER a per-path du sum: shared inodes double-count, so a per-path sum OVER-CREDITS (house precedent: 826 MB of the pnpm node_modules shared with the store — a 1.60 GB APPARENT figure freed only 759 MB). Reclaim credit comes ONLY from free_delta_bytes on the volume; any apparent-size figure is an UPPER BOUND inflated by shared inodes, never a promise."},
  "processes": [   // the FULL table the lane rebuilds into ProcessTable (one row per live pid, excluding self+descendants)
    {"pid": 1, "ppid": 0, "uid": 0, "gid": 0, "state": "S", "kind": "process|kernel-thread|zombie",
     "start_ticks": 28.0, "cmdline": "<redacted ≤400 chars>", "cwd": "/" | null, "exe": "/usr/lib/systemd/systemd" | null,
     "exe_deleted": false, "cwd_deleted": false, "environ_readable": true|false|null,
     "fd_count": 12, "fd_unreadable": 0, "fd_vanished": 0, "fd_special": 3, "fd_other": 0, "fd_dir_unreadable": false,
     "open_file_count": 9, "open_paths": ["/…"], "namespaced": false, "samples": "AB"}],
  "receipt_store": {"dir": "/var/lib/ensemble-proc-census", "file": "/var/lib/ensemble-proc-census/receipt-<utc>-<inv8>.json",
                    "latest": "/var/lib/ensemble-proc-census/latest.json", "error": null, "pruned": 0}
}
```

Receipt sizes on this host: ~150 KB for ~280 processes (unprivileged smoke, 2026-12-08).
Retention: 30 days of `receipt-*.json` (the only housekeeping write the helper performs;
`latest.json` is never pruned). The stdout copy is identical (minus `receipt_store`) and
lands in the journal under `SyslogIdentifier=ensemble-proc-census`.

What the receipt deliberately NEVER contains: environ CONTENT (a readability boolean
only), fd CONTENT, any file under a candidate, unredacted argv (§7), any claim under the
protected prefixes (counted as `protected_holder_claims_dropped`, never written).

---

## 7. Redaction (the receipt is readable by the daemon user)

argv can carry secrets. By construction, before a cmdline is written: `KEY=VALUE` /
`--key=VALUE` / `key:VALUE` with a secret-shaped key (`pass*`, `pwd`, `secret`, `token`,
`api[-_]key`, `access[-_]key`, `private[-_]key`, `client[-_]secret`, `credential`,
`creds`, `auth*`, `bearer`, `session[-_]id`, `cookie`, `signature`, `sig`, `key`, `salt`,
`otp`, `pin`) → `<redacted>`; a secret-shaped FLAG followed by a value (`--password X`,
`-pX`) → `--password <redacted>`; URL userinfo → `://<redacted>@`; `sk-…` provider keys →
`<redacted-key>`; JWTs → `<redacted-jwt>`; opaque 32+ char tokens → `<redacted-opaque>`;
protected paths → `<protected-path>` / `<protected-name>`; everything truncated to 400
chars. Over-redaction is accepted (identity is carried by exe/cwd/start_ticks, not by
argv). Verified by a 9-case unit check at authoring time (see the report).

---

## 8. FAIL-CLOSED matrix — the lane REFUSES TO RETIRE on every one of these

| Condition | How it surfaces | Lane behaviour |
|---|---|---|
| Helper script absent on host | `systemctl start` → unit fails at `ExecStartPre` (`sha256sum`: No such file) | `proc-receipt-trigger-failed` → every non-keep tree REFUSE |
| Unit not installed / not loaded | `systemctl start` → "Unit … could not be found" rc 5 | same |
| polkit rule absent / denied | `systemctl start` → "Interactive authentication required" rc 1 | same (no fallback to an unprivileged scan) |
| Script drifted from pin | `ExecStartPre` fails ("WARNING: 1 computed checksum did NOT match"), `ExecStart` never runs | same; **operator-visible**: `journalctl -t ensemble-proc-census` + `systemctl status` |
| Capability missing / bounding set wider than declared / NNP off / seccomp off | receipt `complete=false` (`capabilities:missing:…`); check 4 | refuse + `proc-receipt-boundary-degraded` |
| Script run by hand (not under the unit) | `complete=false` (`not-under-unit(…)`) | refuse (a manual run is a smoke of the instrument, not evidence) |
| No census / empty census / unreadable | `complete=false` (`census:no-census-source` / `census:empty-read` / `census:census-unreadable:…`) | refuse — same semantics as the gate's own `OWNERSHIP_UNKNOWN` |
| No candidate list / short list | `complete=false` (`candidates:…`) or check 7 set mismatch | refuse `proc-receipt-candidates-incomplete` |
| ANY live pid with unreadable cwd/exe/cmdline/fd | `complete=false` (`proc:unreadable-cwd:N` …) | refuse `proc-census-partial(...)+unknown-held` (the gate's existing vocabulary) |
| Vanished population beyond tolerance / pid reused mid-scan | `complete=false` (`proc:vanished-beyond-tolerance(…)` / `proc:unreadable(pid-reused-mid-scan:…)`) | refuse |
| `TimeoutStartSec` hit (SIGTERM mid-scan) | receipt written with `aborted:signal:15`, `present_b=0`; exit 3 | refuse |
| OOM kill / crash before the receipt | no fresh receipt; `systemctl start` rc≠0 | refuse |
| Receipt stale (`now > valid_until`) or from an earlier trigger (`t1 < t_trigger−2s`) | check 8 | refuse `proc-receipt-stale` — re-trigger |
| Census/candidates changed after the trigger | check 6/7 sha mismatch | refuse — the privileged view and the gate's view must be the same bytes |
| The source is ADVISORY-fidelity (`source_fidelity != "blocking"`) | receipt `source_fidelity` (e.g. a macOS `lsof -d cwd` oracle) | **refuse + ESCALATE** (leader ruling: advisory may NEVER be the blocking axis; "occupancy NOT proven") |
| The source is UNIMPLEMENTED (`macos-unimplemented`, `unsupported-platform(...)`) | receipt `census_source` / `source_fidelity=unimplemented`, `complete=false`, exit 3 | refuse + escalate — a stub is a refusal, never an empty holder list |

Never "no holder found": an absent, unreadable, stale, drifted or incomplete receipt is
UNKNOWN-HELD for every non-keep tree. A census is evidence for an allow-list, never a
licence.

---

## 9. sha256 PINNING

- **Pin file:** `/usr/local/lib/ensemble/ensemble-proc-census.sha256` — root:root
  0644, installed by devops; content is one `sha256sum -c` line naming the script's
  absolute path. Repo source of truth: `scripts/protection/ensemble-proc-census.sha256`.
- **Enforced by:** the unit's `ExecStartPre=/usr/bin/sha256sum --check --strict <pin>` —
  the verifier is DISTRO coreutils, not the script (a drifted script checking itself
  proves nothing). A mismatch fails the unit BEFORE the script runs, so even a trigger
  by a compromised daemon user cannot execute a drifted script as root.
- **Value of record:** `docs/runbooks/ensemble-proc-census-install.md` (the handover)
  embeds the sha of the script as authored; devops verifies `sha256sum` of the installed
  file against it before writing the pin; the tester re-verifies.
- **Every receipt names the sha** (`instrument.sha256`, computed by the script from its
  own bytes at run time) and the pin path. The lane asserts receipt == pin == installed
  file (check 5).
- **Drift is refused loudly:** `ExecStartPre` failure is journald-visible; the lane's
  `proc-receipt-sha-drift` names the expected and observed values; the deploy doc
  (§14) and the runbook's REVERT say how to re-pin (edit the repo, redeploy script +
  pin together, re-run).
- **Rotation:** a new script version = new repo file + new pin in the SAME commit
  (never one without the other) + devops redeploys both. There is no "update the pin
  to match whatever is on disk" path — that would be the footgun the pin exists to close.

---

## 10. Threat model assumed

| Actor | Can | Cannot |
|---|---|---|
| Compromised daemon user (`nea`, member of `ensemble-admins`) | start the unit at will (polkit); read receipts (0640 group) and the pin; write the two input files (its own dir) | pass arguments or env; alter script / unit / pin / env file (root-owned, `/etc` + `/usr/local/lib` read-only under `ProtectSystem=strict`); write the receipt store (0750 root:ensemble-admins — group r-x); keep the unit running (oneshot, `RemainAfterExit=no`, `Restart=no`); read any file CONTENT through it (the script opens /proc links, the two inputs, statvfs — never a candidate file, never environ content); escalate: bounding set = 2 caps, `NoNewPrivileges=yes`, no `CAP_DAC_OVERRIDE`/`CHOWN`/`KILL`/`SETUID`/`SYS_ADMIN`/`MODULE`/`NET_*`/`MKNOD`/`BOOT`/`TIME` |
| A buggy or hostile INPUT file (census / candidates) | make the run INCOMPLETE (refuse) by being absent/empty/short; inject a bogus path into `candidates` → at most a statvfs on a path the daemon user could stat anyway; protected prefixes are dropped before any stat | make the helper execute, write or delete anything outside its receipt store; make the gate retire a tree (the gate refuses on candidates set-mismatch and on census sha-mismatch) |
| Root on the host | everything (out of scope) | — |

**The one deliberate disclosure:** path-level visibility of root-owned processes (cwd,
exe, open-file paths, redacted argv, uid/ppid) into a receipt readable by the daemon
user. This is the narrow grant the Emperor approved; it is paths, not contents.

---

## 11. Residuals and limits (honest)

1. **Window TOCTOU.** The receipt proves occupancy for `[t0, t1]` only. A holder that
   parks after `t1` is invisible until the next trigger — hence the fresh re-decision
   re-trigger (§5) and the 300 s TTL. A holder that exists for less than the ~1 s a
   sample takes and exits between samples is missed by construction; two samples 3 s
   apart bound but do not eliminate this.
2. **Namespaced paths.** A process in another mount namespace reports paths in ITS
   namespace; the helper flags `namespaced: true` and the lane treats such claims as
   UNKNOWN-HELD (refuse). It does not resolve them.
3. **`hidepid` / LSM.** If a future host mounts `/proc` with `hidepid=2` or an LSM denies
   ptrace-read even to `CAP_SYS_PTRACE`, the affected pids are counted UNREADABLE and
   the run is incomplete — fail-closed, by design.
4. **Kernel threads / zombies** have no cwd/exe (`ENOENT`); they are typed `kernel-thread`
   / `zombie` and are not counted unreadable. A bug that mistyped a live process as a
   kernel thread would be a blindness — the type comes from `PF_KTHREAD` in
   `/proc/<pid>/stat` (flags field), never from a heuristic on an empty cmdline.
5. **The unprivileged smoke measured 55–63 unreadable cwd links** under `nea` on this
   host at 2026-12-08T06:58Z–07:06Z, against the 240/270 (Close Gate) and 264/29
   (independent census) figures that motivate D2. The blind population is a live
   variable (process mix and dumpability change); the helper does not depend on the
   number — it resolves whatever is unreadable at run time and refuses if anything
   remains. The discrepancy is reported, not reconciled.
6. **Not verified by execution:** the `SystemCallFilter` set under a real system unit
   (authoring could not create one). The set is derived from `systemd-analyze
   syscall-filter` membership and CPython's known syscall profile; the first run under
   devops validates it; the fallback (drop-in to `@system-service`) is documented in the
   runbook.
7. **polkit `subject.local`** is assumed true for the daemon user's processes (the house
   adoption rule relies on the same predicate and works for the promote executor). If a
   host denies it, the start is refused — fail-closed; the sudoers alternative exists.
8. **The macOS seam is NOT implemented here.** On macOS the helper reports
   `census_source=macos-unimplemented`, `source_fidelity=unimplemented`, `complete=false`
   and exits non-zero — a refusal, not an empty table. A macOS nest therefore has NO
   blocking occupancy census from this package: its retire lane stays refused (the
   one-way ratchet the seam map named) until the portability lane lands a source; and any
   macOS oracle built on `lsof -d cwd` alone would be ADVISORY-ONLY-AND-ESCALATE by
   ruling, because it can miss a holder that holds a file open from another cwd.
9. **The df leg is volume-level only.** The receipt's reclaim-relevant numbers are
   `free_before_bytes` / `free_after_bytes` / `free_delta_bytes` and the true
   used/size ratio. Per-path `du` figures (the ~40 GiB stage-tree class, the ~40+ GiB
   worktree pool, the 8,282,187,578 B six-tree pool) are **APPARENT UPPER BOUNDS
   inflated by shared inodes** and are never what will be freed (house precedent: a
   1.60 GB apparent figure freed only 759 MB). The census window is seconds long, so
   its own delta is ~0 — the delta that matters is measured across the RECLAIM, not
   across the census.

---

## 12. What this design explicitly does NOT do

- It does not touch `scripts/maintenance/retire_stage_trees.sh` or
  `disk_reclaim_eligibility.py` (a follow-up code commission implements §5 under the
  anchors of §2).
- It does not change the Close Gate S1–S5 (`docs/runbooks/stage-tree-lifecycle.md`) or
  the ownership vocabulary (`OWNED_BY_*`, `census_read_is_complete`).
- It does not retire anything; it does not weaken S4 or the partial-census rule — it
  makes a COMPLETE census obtainable, which is what POK `stage-gate-03` requires.
- It does not reference the Android `system.img`, AVD `qcow2` images or
  `/home/nea/reclaim-archive` beyond the deny-list that keeps them out of every receipt.
- It does NOT implement the macOS census source: the interface and the refusing stub
  ship; the implementation (root/entitlement privilege model, a launchd-shaped helper,
  fd enumeration for blocking fidelity) belongs to the portability lane, and until it
  lands, macOS is advisory-only-and-escalate (never the blocking axis).
- It does NOT move any bytes: the census frees nothing; only the sanctioned reclaim
  does, and its size is the volume-level free delta, not an apparent-size sum.

---

## 13. Operability on the live host as soon as it lands

**Exercisable immediately: YES.** The unit is on-demand, oneshot and observe-only — the
first run is ~4 s, writes one receipt, touches no tree, needs no restart of anything,
and is reverted by deleting files (§10 of the handover runbook). Nothing on the host
depends on it until the lane's code path (a follow-up commission) consumes the receipt.

**The disk's own clock.** The volume (`8:1`, `/dev/sda1`, 246,918,062,080 B ≈ 230 GiB)
was at **6.1 GB free (~5.7 GiB) at 05:23Z** — the CAUTION band — and falling roughly
**3–5 GiB per hour** while the lanes work (each lane worktree ≈ 0.4 GiB, >100 of them).
Read at **07:31Z**: **20,761,640,960 B free (19.34 GiB)**, true used/size **91.59 %**
(`df` prints `Use%=92%` — it rounds UP, which is exactly why the receipt carries the
TRUE ratio and not df's number).

**What it unblocks (and how to read the number).** Two classes are in scope of the
sanctioned reclaim: the **stage-tree class** (~40 GiB across 28 trees) and the
**reclaim lane's own worktree pool** (>100 × ~0.4 GiB ≈ 40+ GiB) — the latter is itself
a reclaim target of exactly this class, and the occupancy census is what currently
blocks it. Every one of those figures is **APPARENT = an UPPER BOUND inflated by
shared inodes** (house precedent: 826 MB of the pnpm `node_modules` was shared with the
store, so a **1.60 GB** apparent figure freed only **759 MB**). **The only number that
counts is the VOLUME-level free delta** measured across the reclaim itself:
`df.delta[].free_before_bytes` / `free_after_bytes` / `free_delta_bytes` on the volume,
with the true used/size ratio before and after — never a per-path `du` sum (shared
inodes double-count and a per-path sum over-credits). The census window is seconds long,
so the receipt's own delta is ~0 by design: it is a census, not a reclaim.
