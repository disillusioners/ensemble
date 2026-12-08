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
script **`ensemble-proc-census.py`**, pin `ensemble-proc-census.sha256`, **pin verifier**
`ensemble-proc-census-verify.py` (python3 + hashlib — REV-1), config
`ensemble-proc-census.env`, trigger rule `40-ensemble-proc-census.rules`, receipt store
`/run/ensemble-proc-census/` (**tmpfs** — the census writes NOTHING to the disk volume,
REV-3). The script's extension is `.py` because the instrument is Python 3 stdlib (repo
convention: `scripts/maintenance/*.py`; the sibling `scripts/protection/*.sh` artifacts
are bash) — the front door's `.sh` example is illustrative; the distinctness requirement
(script name ≠ unit name) and the consistency requirement are met.

**PLATFORM SPLIT FROM DAY ONE (class-D finding, job `df2866c2`):** the source of the
"held" signal sits behind ONE named interface that lives INSIDE the pinned script, so
the sha256 pin covers the whole script INCLUDING the seam (a platform source added as
a loose import or an env-selected file is exactly the drift the pin refuses):

| Piece | Where | State |
|---|---|---|
| the interface `CensusSource` | `scripts/protection/ensemble-proc-census.py:352` | PRESENT |
| the dispatch `select_census_source()` | `…/ensemble-proc-census.py:382` | PRESENT — by platform NAME (never env, never an external file) |
| `census_source_linux()` | `…/ensemble-proc-census.py:402` | PRESENT |
| `census_source_macos()` | `…/ensemble-proc-census.py:407` | PRESENT as a REFUSING stub |
| `LinuxProcCensusSource` | `…/ensemble-proc-census.py:924` | **IMPLEMENTED** — `/proc` cwd/exe/fd under `CAP_SYS_PTRACE` + `CAP_DAC_READ_SEARCH`; `source_fidelity = "blocking"` |
| `MacosCensusSource` | `…/ensemble-proc-census.py:957` | **DOCUMENTED, NOT IMPLEMENTED** — on darwin: `census_source=macos-unimplemented`, `source_fidelity="advisory"`, `source_available=false`, `source_error="…"`, `complete=false`, non-zero exit; NEVER a silent empty holder list |
| `UnsupportedPlatformCensusSource` | `…/ensemble-proc-census.py:1025` | refuses (same contract) |

**`source_fidelity` IS A CLOSED VOCABULARY (REV-5): EXACTLY `blocking` | `advisory`.**
There is NO third value — in particular there is no "unimplemented" fidelity. The
closed space is enforced IN CODE (`FIDELITY_VALUES`; `select_census_source()` REFUSES a
source declaring anything else), because a small, closed value space is what makes the
lane's `source_fidelity == "blocking"` assertion a real fence rather than a string
comparison against a value that might mean something else. Unavailability is NOT a
fidelity: an absent/unimplemented source reports `advisory` **plus**
`source_available=false` **plus** `source_error="…"`.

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
| The **pin verifier** (REV-1) | `scripts/protection/ensemble-proc-census-verify.py` | `/usr/local/lib/ensemble/ensemble-proc-census-verify.py` — root:root 0755 — python3 + hashlib; the unit's FIRST `ExecStartPre=`; not pinned by the instrument pin it enforces (circularity), so its OWN digest is pinned OUT-OF-BAND by a SECOND `ExecStartPre=` against a literal in the unit file (`62f868eb…`) |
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

**WHY THE TWO INPUTS STAY ON THE DISK VOLUME (REV-3) — they are INPUTS, not scratch.**
The census itself writes nothing to the volume; these two files are written by the LANE
*before* the trigger. They cannot live in the unit's `RuntimeDirectory` (systemd
creates it only WHILE the unit runs — the inputs must exist before it starts); they
cannot live in `/dev/shm` (the unit runs with `PrivateDevices=yes`, which gives it a
fresh, EMPTY `/dev/shm` — the lane's files would be invisible); and `/run` itself is a
root-owned 0755 tmpfs the daemon user cannot write into, so there is no lane-writable
tmpfs location that outlives the reboot (a tmpfs dir is wiped at reboot regardless;
the receipt store itself is root-owned and, with `RuntimeDirectoryPreserve=yes`,
persists across unit stops only until the next reboot or the next run). The daemon
user's own 0700 dir is therefore the right home for two small INPUT files.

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

The lane reads the receipt from the fixed path `/run/ensemble-proc-census/latest.json`
(root:ensemble-admins 0640 — readable by the daemon user, writable by nobody but root),
and asserts, IN THIS ORDER, before it reads a single holder.

### 5.0 THE THREE-PART GATE (REV-8) — the assertion is THREE things, not two

**A receipt may be read as evidence ONLY when ALL THREE hold:**

| Part | The check | Named failure |
|---|---|---|
| **1. COMPLETE** | `assertion` matches `^complete\(rows=(\d+)\)$` **and** `complete == true` **and** `refuse_reasons == []` | `proc-receipt-incomplete` (the receipt's own `refuse_reasons[i].check` names WHY) |
| **2. BLOCKING** | `source_fidelity == "blocking"` (the CLOSED vocabulary: `blocking` \| `advisory`) | `occupancy-unproven` |
| **3. NOT STALE** | `now <= window.valid_until` **and** `window.t1 >= t_trigger − 2s` | `proc-receipt-stale` |

**A STALE CENSUS IS AN UNPROVEN CENSUS.** The freshness check is a NAMED check in the
ordered assertions (`proc-receipt-stale`), not a footnote: a census that describes a
window which has closed cannot prove occupancy now, exactly like an incomplete one
cannot prove it at all. Part 3 is checked **before** any holder is read, for the same
reason part 1 is.

### 5.1 THE ORDERED CHECKS

| # | Check | On failure |
|---|---|---|
| 1 | `systemctl start` returned 0 **and** the receipt file exists | `proc-receipt-missing` / `proc-receipt-trigger-failed(rc)` → refuse |
| 2 | `schema == "ensemble-proc-census/v1"`, `unit == "ensemble-proc-census.service"`, `identity.under_unit == true`, `identity.cgroup_unit` endswith `/ensemble-proc-census.service` | `proc-receipt-wrong-origin` → refuse (a hand-run script is not evidence) |
| 3 | **THE THREE-PART GATE (5.0)** — read `assertion` and `complete` FIRST | part 1 → the receipt's own refusal reason; part 2 → `census-source-advisory` + ESCALATE; part 3 → `proc-receipt-stale` (re-trigger) |
| 3b | **`occupancy_status == "proven"` and `holders_known == true`** (REV-9) — the receipt's own statement that the holder set is KNOWN, not merely empty | `occupancy-unproven` → refuse (UNKNOWN ≠ NONE: an empty holder list from an unproven census is not a finding) |
| 4 | `capabilities.missing == []` and `capabilities.bounding ⊆ {CAP_SYS_PTRACE, CAP_DAC_READ_SEARCH}` and `identity.no_new_privs == "1"` and `identity.seccomp_modes == "filter"` | `proc-receipt-boundary-degraded` → refuse |
| 5 | `instrument.sha256 == sha256(/usr/local/lib/ensemble/ensemble-proc-census.py)` **and** equals the first field of the root-owned pin `/usr/local/lib/ensemble/ensemble-proc-census.sha256` **and** equals the value recorded in `docs/runbooks/ensemble-proc-census-install.md`; **and** `pin.status == "match"` (the receipt's own pin verdict — `drift` ⇒ `sha-drift`, `unverifiable` ⇒ `pin-unverifiable`) | `proc-receipt-sha-drift` / `pin-unverifiable` → refuse (loudly — see §9) |
| 6 | `census.sha256 == sha256(--census FILE)` and `census.generated_at` (the file's mtime) is within ±1 s of the lane's write of that file; `census.complete == true` (POK stage-gate-02: rows > 0); **and the census is not older than the TTL** (`census-stale`) | `proc-receipt-census-mismatch` → refuse |
| 7 | `candidates.sha256 == sha256(candidates file)` and `set(candidates.paths) == set(realpath of every non-keep candidate enumerated for THIS pass)` | `proc-receipt-candidates-incomplete` → refuse |
| 8 | `window.t1 ≥ t_trigger − 2s` (the lane stamps `t_trigger` right before `systemctl start`) and `now ≤ window.valid_until` — **the NAMED staleness check** | `proc-receipt-stale` → refuse (re-trigger) |
| 9 | `proc_census.complete == true`, `proc_census.rows == len(processes)`, every `unreadable_*` list empty, `vanished_still_present == []`, `len(vanished) ≤ vanished_max_tolerance`, `excluded_self.pid` not in `processes` | `proc-census-partial(...)` (the existing vocabulary) → refuse |
| 10 | `rows` (from the assertion) `== len(processes)` | `proc-receipt-row-mismatch` → refuse |

**THE REFUSAL NAMES ARE THE RECEIPT'S CHECK NAMES (REV-6).** The receipt's
`refuse_reasons` is a list of OBJECTS `[{"check": "<named check>", "detail": "<what
was observed>"}]` drawn from a CLOSED vocabulary; the lane refuses with the SAME
names, so a receipt reader and the lane speak one language and a refusal never has to
be re-derived. The vocabulary: `helper-absent` · `unit-missing` · `trigger-denied` ·
`pin-unverifiable` · `sha-drift` · `capability-missing` · `boundary-degraded` ·
`census-incomplete` · `candidates-incomplete` · `source-unavailable` ·
`occupancy-unproven` · `proc-unreadable` · `proc-vanished` · `scan-aborted` ·
`census-stale` · `receipt-write-failed` · `unexpected-error`.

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

## 6. RECEIPT SCHEMA (as emitted by `ensemble-proc-census.py` v1.1.0)

Key order is part of the contract: the assertion is the FIRST key.

**The contract CHANGED SHAPE in v1.1.0 (REV-6/REV-9):** `refuse_reasons` is now a
list of OBJECTS (`{"check", "detail"}`) instead of bare strings, and the receipt gained
`occupancy_status` / `holders_known` / `occupancy` / `pin` /
`source_fidelity_vocabulary` / `refuse_check_vocabulary` / `threat_model`. **v1 was
never CONSUMED** — the lane-side code does not exist yet (§5 is a specification) — so
the contract was finalised in place rather than forked. Consumers MUST read
`refuse_reasons[i].check` and `refuse_reasons[i].detail`.

```jsonc
{
  "assertion": "complete(rows=412)",            // or "incomplete(rows=N,reason=<check>)"
  "complete": true,                              // read AFTER assertion, before anything else
  "verdict_disclaimer": "an INCOMPLETE read yields NO holder verdict — 'no holder found' from an incomplete read is not a finding, it is a blind spot wearing a verdict's clothes …",
  "occupancy_status": "proven",                 // "proven" | "unproven"  (UNKNOWN ≠ NONE)
  "holders_known": true,                         // true only when the census is COMPLETE
  "occupancy": {"status": "proven", "holders_known": true,
                "basis": "complete blocking-fidelity census over the sampled window",
                "unproven_checks": []},
  "refuse_reasons": [],                          // STRUCTURED: [{"check": "<named check>", "detail": "…"}]
  "refuse_check_vocabulary": ["helper-absent", "unit-missing", …],   // the CLOSED vocabulary
  "schema": "ensemble-proc-census/v1",
  "unit": "ensemble-proc-census.service",
  "census_source": "linux-proc",                 // the PLATFORM SEAM: which source produced the table
  "source_fidelity": "blocking",                // CLOSED vocabulary: "blocking" | "advisory" — the lane requires "blocking"
  "source_fidelity_vocabulary": ["blocking", "advisory"],
  "platform": "linux",
  "source_available": true,
  "source_error": null,
  "invocation_id": "<systemd INVOCATION_ID>",    // correlatable via journalctl _SYSTEMD_INVOCATION_ID=
  "generated_at": "<iso-utc of t1>",
  "window": {"t0": "…", "t1": "…", "seconds": 3.1, "samples": 2,
             "ttl_seconds": 300, "valid_until": "<iso-utc>"},
  "instrument": {"path": "/usr/local/lib/ensemble/ensemble-proc-census.py",
                 "version": "1.1.0", "sha256": "<64 hex>", "pin": "/usr/local/lib/ensemble/ensemble-proc-census.sha256",
                 "mode_required": "root:root 0755"},
  "pin": {"path": "/usr/local/lib/ensemble/ensemble-proc-census.sha256", "algorithm": "sha256",
          "expected_sha256": "<64 hex>", "observed_sha256": "<64 hex>",
          "status": "match",                     // "match" | "drift" | "unverifiable"
          "error": null,
          "covers": "the WHOLE installed file, INCLUDING the platform seam",
          "verifier": "python3 hashlib in the unit's ExecStartPre — an external hash CLI is a fallback only",
          "invariant": "'cannot verify the pin' is NOT 'the pin matched'"},
  "threat_model": {"sudo_posture": "the daemon user holds (ALL) NOPASSWD: ALL on this host (verified read-only, twice, 2026-12-08)",
                   "assumption": "the polkit narrowing / bounding set / pin check are defense-in-depth against a NON-SUDO-COMPROMISED daemon — not against a sudo-capable one",
                   "operator_decision_outside_this_package": "narrowing the daemon user's sudo is a separate operator-level decision"},
  "identity": {"uid": 0, "gid": 988, "euid": 0, "pid": 1234, "invocation_id": "…",
               "cgroup_unit": "system.slice/ensemble-proc-census.service", "under_unit": true,
               "unit_expected": "ensemble-proc-census.service",
               "no_new_privs": "1", "seccomp": "2", "seccomp_modes": "filter",
               "capabilities": {"required": ["CAP_SYS_PTRACE", "CAP_DAC_READ_SEARCH"],
                                 "effective": [...], "permitted": [...], "bounding": [...], "missing": []}},
  "census": {"path": "/home/nea/.local/state/ensemble/proc-census.json",
             "generated_at": "<mtime of the census file, iso-utc>",
             "sha256": "<64 hex of the file bytes>", "bytes": 812, "rows": 2,
             "mtime_epoch": 1765100000.0,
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
             "target": "/", "probes": [...],
             "block_size_bytes": 4096,
             "total_blocks": …, "free_blocks": …, "avail_blocks": …, "exclusive_blocks": …,
             "root_reserve_bytes": 16777216,
             "statvfs_fields_used": ["f_blocks", "f_bfree", "f_bavail", "f_frsize", "f_bsize"],
             "total_bytes": …, "free_bytes": …, "used_bytes": …, "avail_bytes": …,
             "used_ratio": 0.915917, "used_ratio_pct_exact": "91.59%",
             "used_ratio_pct_df_base_no_roundup": "91.59%",
             "files_total": …, "files_free": …}], "errors": []},
         "after": {…},
         "delta": [{"device": "8:1", "target": "/", "source": "/dev/sda1",
                    "free_before_bytes": …, "free_after_bytes": …, "free_delta_bytes": …,
                    "avail_before_bytes": …, "avail_after_bytes": …, "avail_delta_bytes": …,
                    "used_before_bytes": …, "used_after_bytes": …, "used_delta_bytes": …,
                    "exclusive_blocks_before": …, "exclusive_blocks_after": …, "exclusive_blocks_delta": …,
                    "root_reserve_bytes": 16777216,
                    "used_ratio_before": 0.915917, "used_ratio_after": 0.915917,
                    "used_ratio_pct_exact_before": "91.59%", "used_ratio_pct_exact_after": "91.59%",
                    "total_bytes": …}],
         "note": "VOLUME-LEVEL accounting only, from statvfs: f_blocks (total blocks), f_bfree (free blocks incl. the root reserve), f_bavail (free blocks AVAILABLE TO UNPRIVILEGED processes — what the reclaim lane can actually spend), f_frsize (block size). EXCLUSIVE blocks = f_blocks − f_bfree: the blocks this filesystem's CONTENTS consume, counted ONCE. NEVER a per-path du sum: shared inodes double-count, so a per-path sum OVER-CREDITS the reclaim (house precedent: 826 MB of the pnpm node_modules was shared with the store — a 1.60 GB APPARENT figure freed only 759 MB ≈ 47%). df's Use% is NOT reported: it rounds UP and its denominator is used+avail, not size. Reclaim credit comes ONLY from free_delta_bytes / avail_delta_bytes on the volume; any apparent-size figure quoted anywhere is an UPPER BOUND inflated by shared inodes, never a promise."},
  "processes": [   // the FULL table the lane rebuilds into ProcessTable (one row per live pid, excluding self+descendants)
    {"pid": 1, "ppid": 0, "uid": 0, "gid": 0, "state": "S", "kind": "process|kernel-thread|zombie",
     "start_ticks": 28.0, "cmdline": "<redacted ≤400 chars>", "cwd": "/" | null, "exe": "/usr/lib/systemd/systemd" | null,
     "exe_deleted": false, "cwd_deleted": false, "environ_readable": true|false|null,
     "fd_count": 12, "fd_unreadable": 0, "fd_vanished": 0, "fd_special": 3, "fd_other": 0, "fd_dir_unreadable": false,
     "open_file_count": 9, "open_paths": ["/…"], "namespaced": false, "samples": "AB"}],
  "receipt_store": {"dir": "/run/ensemble-proc-census", "file": "/run/ensemble-proc-census/receipt-<utc>-<inv8>.json",
                    "latest": "/run/ensemble-proc-census/latest.json", "error": null, "pruned": 0}
}
```

Receipt sizes on this host: ~150 KB for ~280 processes (unprivileged smoke, 2026-12-08).
The store is a **tmpfs RuntimeDirectory** with `RuntimeDirectoryPreserve=yes`: it
survives the unit stopping (the directory is NOT deleted when the oneshot exits), so
the lane can read the receipt after `systemctl start` returns; it does NOT survive a
reboot, and the journal's stdout copy is the durable record. Retention: 30 days of
`receipt-*.json` on tmpfs (the only housekeeping write the helper performs;
`latest.json` is never pruned); the practical bound is the next reboot or the next run
overwriting `latest.json`. The stdout copy is identical (minus `receipt_store`)
and lands in the journal under `SyslogIdentifier=ensemble-proc-census`.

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

## 7b. THE ESCALATION MUST REACH AN OPERATOR SURFACE (REV-7) — the BOARD ITEM

**A REFUSAL ONLY A LOG CARRIES IS A REFUSAL THE HOUSE RE-DERIVES BY HAND.** The
journal is evidence, not a surface: nobody reads it. The **board is the always-visible
surface**, so **every refused census — advisory fidelity, incomplete census, drifted
or unverifiable pin, stale receipt, unreadable /proc population — MUST raise a VISIBLE
board item**. The lane creates it (the lane is what refuses); the item's shape is
fixed here so it is never re-invented per caller.

**THE ITEM (one per refused candidate path):**

| Field | Value |
|---|---|
| board key / label | **`proc-census-refused`** |
| title | `retire refused — occupancy NOT proven (<check>): <candidate realpath>` |
| severity | `high` |
| `path` | the candidate realpath the decision was about |
| `population` | the census population: `proc_census.rows`, the holder count, and the four unreadable counts |
| `reason` | the failing **check name** + detail, copied verbatim from `refuse_reasons[i]` (`.check` / `.detail`) |
| `operator_action` | what the operator must DO — e.g. `retire refused — occupancy not proven; a macOS holder may be invisible — re-run under a blocking source, or verify holders out of band before any removal` |
| evidence | the receipt path + its sha256 + `window.t1` + the invocation id |
| owner | the reclaim lane's operator (devops) |

**THE CANONICAL ADVISORY CASE (the one the leader ruled on):** a receipt with
`source_fidelity == "advisory"` (e.g. a macOS `lsof -d cwd` oracle) ⇒ the item's
`operator_action` MUST say, in substance: *"retire refused — occupancy not proven; a
macOS holder may be invisible"* — because that is the exact hazard the advisory
fidelity hides (a holder that does not have the path as its cwd is invisible to a
cwd-only oracle, and a missed holder means freeing something alive).

**THE RULE:** a refusal with no board item is an INCOMPLETE lane action — the same
fail-closed discipline as a refusal with no receipt. If the board cannot be written,
the lane escalates to the operator out of band; it never proceeds silently.

---

## 8. FAIL-CLOSED matrix — the lane REFUSES TO RETIRE on every one of these

| Condition | How it surfaces | Lane behaviour | Named check |
|---|---|---|---|
| Helper script absent on host | `systemctl start` → unit fails at `ExecStartPre` (the verifier cannot read the instrument) | `proc-receipt-trigger-failed` → every non-keep tree REFUSE | `helper-absent` |
| Unit not installed / not loaded | `systemctl start` → "Unit … could not be found" rc 5 | same | `unit-missing` |
| polkit rule absent / denied | `systemctl start` → "Interactive authentication required" rc 1 | same (no fallback to an unprivileged scan) | `trigger-denied` |
| Script drifted from pin | `ExecStartPre` fails (`PIN DRIFT: expected …, observed …`), `ExecStart` never runs | same; **operator-visible**: `journalctl -t ensemble-proc-census` + `systemctl status`; **board item** | `sha-drift` |
| Pin unreadable / empty / malformed / names another artefact | `ExecStartPre` fails (`CANNOT VERIFY THE PIN: …`), exit 78 — **"cannot verify" is NOT "matched"** | same; **board item** | `pin-unverifiable` |
| Capability missing / bounding set wider than declared / NNP off / seccomp off | receipt `complete=false`, `refuse_reasons[i].check == "capability-missing"` / `"boundary-degraded"` | refuse + `proc-receipt-boundary-degraded`; **board item** | `capability-missing` / `boundary-degraded` |
| Script run by hand (not under the unit) | receipt `complete=false` (`boundary-degraded`: `not-under-unit(…)`) | refuse (a manual run is a smoke of the instrument, not evidence) | `boundary-degraded` |
| No census / empty census / unreadable | receipt `complete=false` (`census-incomplete`: `no-census-source` / `empty-read` / `census-unreadable:…`) | refuse — same semantics as the gate's own `OWNERSHIP_UNKNOWN`; **board item** | `census-incomplete` |
| The ownership census is older than the TTL | receipt `complete=false` (`census-stale`) | refuse (a stale census is an UNPROVEN one); **board item** | `census-stale` |
| No candidate list / short list | receipt `complete=false` (`candidates-incomplete`) or check 7 set mismatch | refuse; **board item** | `candidates-incomplete` |
| ANY live pid with unreadable cwd/exe/cmdline/fd | receipt `complete=false` (`proc-unreadable`: `cwd:N …`) | refuse `proc-census-partial(...)+unknown-held` (the gate's existing vocabulary); **board item** | `proc-unreadable` |
| Vanished population beyond tolerance / pid reused mid-scan | receipt `complete=false` (`proc-vanished`: `vanished-beyond-tolerance(…)` / `pid-reused-mid-scan:…`) | refuse; **board item** | `proc-vanished` |
| `TimeoutStartSec` hit (SIGTERM mid-scan) | receipt written with `scan-aborted`, `present_b=0`; exit 3 | refuse; **board item** | `scan-aborted` |
| OOM kill / crash before the receipt | no fresh receipt; `systemctl start` rc≠0 | refuse | `receipt-write-failed` / no receipt |
| Receipt stale (`now > valid_until`) or from an earlier trigger (`t1 < t_trigger−2s`) | check 8 | refuse `proc-receipt-stale` — re-trigger; **board item** | `proc-receipt-stale` |
| Census/candidates changed after the trigger | check 6/7 sha mismatch | refuse — the privileged view and the gate's view must be the same bytes | `census-incomplete` / `candidates-incomplete` |
| The source is ADVISORY-fidelity (`source_fidelity != "blocking"`) | receipt `source_fidelity` (e.g. a macOS `lsof -d cwd` oracle) | **refuse + ESCALATE** (leader ruling: advisory may NEVER be the blocking axis; "occupancy NOT proven"); **board item** with the operator action | `occupancy-unproven` |
| The source is UNAVAILABLE (`macos-unimplemented`, `unsupported-platform(...)`) | receipt `source_available=false` + `source_error="…"` + `source_fidelity="advisory"` (there is NO third fidelity value) | refuse + escalate — a stub is a refusal, never an empty holder list; **board item** | `source-unavailable` |
| The receipt could not be persisted | receipt `complete=false` (`receipt-write-failed`) | refuse (the evidence does not exist for the lane) | `receipt-write-failed` |

Never "no holder found": an absent, unreadable, stale, drifted or incomplete receipt is
UNKNOWN-HELD for every non-keep tree. A census is evidence for an allow-list, never a
licence. **AND EVERY REFUSAL RAISES THE BOARD ITEM OF §7b** — a refusal only a log
carries is a refusal the house re-derives by hand.

---

## 9. sha256 PINNING — and WHO verifies it (REV-1)

- **Pin file:** `/usr/local/lib/ensemble/ensemble-proc-census.sha256` — root:root
  0644, installed by devops; content is one `<64 hex>  <absolute path>` line naming
  the script's absolute path. Repo source of truth:
  `scripts/protection/ensemble-proc-census.sha256`.
- **Enforced by:** the unit's
  `ExecStartPre=/usr/bin/python3 -B /usr/local/lib/ensemble/ensemble-proc-census-verify.py <pin> <script>`
  — a **python3 + hashlib** verifier, NOT a platform hash CLI and NOT the script
  itself. Two things it must not be:
  - **NOT a hash CLI.** The house's hash dialect is inverted (the upgrade ceremony uses
    macOS `shasum`; 15 code sites use GNU `sha256sum`; macOS has no `sha256sum`; a
    minimal Ubuntu may have no `shasum`). A pinned artefact whose verification depends
    on which CLI the host ships is a verification path that can be SKIPPED — and
    "drift ⇒ refuse loudly" is the Emperor's condition. **External hash CLIs are a
    FALLBACK / human cross-check only**: they may CONFIRM the verdict, never BE it.
  - **NOT the instrument.** A drifted script checking itself proves nothing (it could
    simply report success).
- **The verifier FAILS CLOSED, with two distinct messages:** `CANNOT VERIFY THE PIN`
  (missing / unreadable / empty / malformed pin, unreadable instrument, a pin that
  names another artefact, or a python error) and `PIN DRIFT` (expected vs observed).
  Both exit **78**; the unit's `ExecStartPre` therefore fails and **the instrument never
  starts**. *"Cannot verify the pin" is NOT "the pin matched."*
- **The verifier is root-owned and is NOT pinned by the instrument pin it enforces** — a
  verifier pinned by the pin it enforces could not enforce itself (the circularity). So
  its DIGEST is pinned OUT-OF-BAND: a SECOND `ExecStartPre=` re-computes sha256 of
  `ensemble-proc-census-verify.py` and compares it to a literal embedded in the UNIT FILE
  (`/etc`, root-owned) — non-circular (the checker comes from the unit, not the verifier)
  and fails CLOSED (exit 78) on a drift or an uncomputable digest. Its trust basis is the
  same as the other root-owned artefacts around it (the unit file in `/etc`, the pin file,
  `/usr/bin/python3`): the owner and mode of `/usr/local/lib/ensemble/`. What the
  INSTRUMENT pin protects is the INSTRUMENT — the artefact that reads the privileged
  boundary — against drift (an accidental edit, a bad deploy, a mis-pinned release).
- **The digest covers the WHOLE file, INCLUDING the platform seam** (the seam-selection
  logic is part of what is pinned, not a Linux-only fragment).
- **Value of record:** `docs/runbooks/ensemble-proc-census-install.md` (the handover)
  embeds the sha of the script as authored; devops verifies the installed file against
  it and then runs the verifier before writing the pin; the tester re-verifies.
- **Every receipt names the sha** (`instrument.sha256`, computed by the script from its
  own bytes at run time) **and the pin verdict** (`pin.status` = match / drift /
  unverifiable). The lane asserts receipt == pin == installed file (check 5).
- **Drift is refused loudly:** the `ExecStartPre` failure is journald-visible; the
  lane's `sha-drift` / `pin-unverifiable` names the expected and observed values; the
  deploy doc (§14) and the runbook's REVERT say how to re-pin (edit the repo, redeploy
  script + pin together, re-run).
- **Rotation:** a new script version = new repo file + new pin in the SAME commit
  (never one without the other) + devops redeploys both. There is no "update the pin
  to match whatever is on disk" path — that would be the footgun the pin exists to close.

---

## 10. Threat model assumed — WITH THE SUDO POSTURE DISCLOSED (REV-10)

**THE STANDING HOST FACT (verified twice read-only on 2026-12-08): the daemon user
`nea` holds `(ALL) NOPASSWD: ALL` on this host** (`sudo -n -l -U nea`). **THEREFORE THE
PREMISE "A COMPROMISED DAEMON USER CANNOT BECOME ROOT" IS FALSE HERE.** Everything
below — the polkit narrowing, the capability bounding set, the pin check, the sandbox —
is **defense-in-depth against a NON-sudo-compromised daemon**, NOT against a
sudo-capable one: a sudo-capable `nea` bypasses the trigger, the pin check and the
bounding set entirely. **Narrowing `nea`'s sudo is a SEPARATE, OPERATOR-LEVEL DECISION
and is outside this package.** What this package actually guarantees is the narrower
thing it really does: **a census run THROUGH THE UNIT** is observe-only, capped at two
capabilities, pinned and sandboxed — whatever ran before it did.

| Actor | Can | Cannot |
|---|---|---|
| Compromised daemon user (`nea`, member of `ensemble-admins`) | start the unit at will (polkit); read receipts (0640 group) and the pin; write the two input files (its own dir); **and — the standing host fact — run ANY command as root via sudo** | pass arguments or env; alter script / unit / pin / env file (root-owned, `/etc` + `/usr/local/lib` read-only under `ProtectSystem=strict`); write the receipt store (0750 root:ensemble-admins — group r-x); keep the unit running (oneshot, `RemainAfterExit=no`, `Restart=no`); read any file CONTENT through it (the script opens /proc links, the two inputs, statvfs — never a candidate file, never environ content); escalate **through the census itself**: the bounding set = 2 caps, `NoNewPrivileges=yes`, no `CAP_DAC_OVERRIDE`/`CHOWN`/`KILL`/`SETUID`/`SYS_ADMIN`/`MODULE`/`NET_*`/`MKNOD`/`BOOT`/`TIME`. **The sudo path is NOT this package's boundary.** |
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
5. **THE BLIND-POPULATION FIGURE IS A LIVE VARIABLE, AND THE HISTORICAL FIGURES DO
   NOT FULLY RECONCILE (REV-11).** What DOES reconcile: the Close Gate's **240 of 270**
   and the independent census's **29 of 264** are the **same measurement class**
   (a cwd LINK read, over the whole process table, minutes apart) and both land at
   **~89 % blind** — they agree. What does NOT reconcile: the later unprivileged smoke
   measured **55–63 unreadable cwd links** (2026-12-08 06:58Z–07:31Z), and a read-only
   run of the revised instrument on this host measured **54 unreadable cwd links of 264
   rows** — an order of magnitude FEWER than the ~89 % figures, on the same host and
   the same day. The two candidate causes, NOT distinguished by the evidence at hand:
   (a) the smoke counted a **different population** (e.g. only the pids it enumerated,
   or only the processes excluding kernel threads/zombies, or a different uid/session
   scope) than the Close Gate's full-table scan; or (b) it measured a **different
   quantity** (e.g. unreadable cwd links among a filtered subset, not the whole table).
   **THE OPEN ITEM: whoever ran the 06:58Z–07:31Z smoke must re-state its method**
   (population filter + quantity counted), so the two numbers can be reconciled or
   formally declared different. **UNTIL THEN, NO SHIPPED ARTEFACT CARRIES A FIXED BLIND
   FIGURE AS A FACT** — the unit Description, `docs/deployment.md` §14, the instrument's
   docstring and this design all state it as a live variable, and the receipt names the
   per-run counts (`proc_census.unreadable_cwd/exe/cmdline/fd`,
   `proc_census.vanished_count`). The helper does not depend on the number: it
   resolves whatever is unreadable at run time and refuses if anything remains.
6. **Not verified by execution:** the `SystemCallFilter` set under a real system unit
   (authoring could not create one). The set is derived from `systemd-analyze
   syscall-filter` membership and CPython's known syscall profile; the first run under
   devops validates it; the fallback (drop-in to `@system-service`) is documented in the
   runbook.
7. **polkit `subject.local`** is assumed true for the daemon user's processes (the house
   adoption rule relies on the same predicate and works for the promote executor). If a
   host denies it, the start is refused — fail-closed; the sudoers alternative exists.
8. **The macOS seam is NOT implemented here.** On macOS the helper reports
   `census_source=macos-unimplemented`, `source_fidelity="advisory"` (the closed
   vocabulary has no third value), `source_available=false`, `source_error="…"`,
   `complete=false` and exits non-zero — a refusal, not an empty table. A macOS nest
   therefore has NO
   blocking occupancy census from this package: its retire lane stays refused (the
   one-way ratchet the seam map named) until the portability lane lands a source; and any
   macOS oracle built on `lsof -d cwd` alone would be ADVISORY-ONLY-AND-ESCALATE by
   ruling, because it can miss a holder that holds a file open from another cwd.
9. **The df leg is volume-level only.** The receipt's reclaim-relevant numbers are
   `free_before_bytes` / `free_after_bytes` / `free_delta_bytes`,
   `avail_before_bytes` / `avail_after_bytes` / `avail_delta_bytes`, the exclusive-block
   count (`f_blocks − f_bfree`) and the true used/size ratio. **Avail (`f_bavail`) is the
   number the UNPRIVILEGED reclaim lane can actually spend** — on this host it is the
   Free figure minus a 16 MiB root reserve. Per-path `du` figures (the ~40 GiB
   stage-tree class, the >40.9 GiB worktree pool, the 8,282,187,578 B six-tree pool)
   are **APPARENT UPPER BOUNDS inflated by shared inodes** and are never what will be
   freed (house precedent: a 1.60 GB apparent figure freed only 759 MB ≈ 47 %). The
   census window is seconds long, so its own delta is ~0 — the delta that matters is
   measured across the RECLAIM, not across the census.
10. **THE RECEIPT STORE IS tmpfs AND DOES NOT SURVIVE A REBOOT (REV-3).** This is a
    deliberate trade: the disk volume runs 84–94 % used and volatile, so a census that
    cannot RUN because the volume is full is an operational dead-end, while a receipt
    that dies with the boot is a bounded, re-derivable loss (the journal holds the same
    receipt on stdout, and a re-run regenerates it). The unit sets
    `RuntimeDirectoryPreserve=yes` so the directory is NOT removed when the oneshot
    exits — the receipt is readable after `systemctl start` returns, and lives on
    tmpfs until the next reboot or the next run overwrites it. The cost: an audit that
    needs the receipt after a reboot must take it from the journal. The two lane-written
    INPUT files stay on the disk volume (they are inputs, not scratch — §4 says why).
11. **THE INSTRUMENT PIN AND THE VERIFIER'S OWN DIGEST (REV-1 + F3-control).** The
    verifier is root-owned and is NOT pinned by the pin it enforces (a verifier pinned
    by the pin it enforces could not enforce itself — the circularity). So its DIGEST IS
    PINNED OUT-OF-BAND instead: a SECOND `ExecStartPre=` re-computes sha256 of
    `ensemble-proc-census-verify.py` and compares it to a literal embedded in the UNIT
    FILE (`/etc`, root-owned) — non-circular (the checker comes from the unit, not from
    the verifier) and fails CLOSED (exit 78) on a drift or an uncomputable digest. A
    drifted verifier DEPLOYMENT is therefore detected at start. Its trust basis remains
    root ownership of `/usr/local/lib/ensemble/` — the same basis as the unit file, the
    pin file and `/usr/bin/python3`. The INSTRUMENT pin protects the instrument against
    drift; neither pin defends against an attacker who can already write root-owned paths.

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

**Exercisable immediately: YES — AND IT IS SAFE TO RUN ON THE LIVE HOST AS SOON AS IT
LANDS, PRECISELY BECAUSE IT WRITES ZERO BYTES TO THE DISK VOLUME (REV-3).** The unit is
on-demand, oneshot and observe-only — the first run is ~4 s, writes one receipt to a
**tmpfs** `RuntimeDirectory` (`/run/ensemble-proc-census`), touches no tree, needs no
restart of anything, and is reverted by deleting files (§10 of the handover runbook).
No temp file, no staging, no scratch, no `__pycache__` — and the journal keeps the same
receipt on stdout. Nothing on the host depends on it until the lane's code path (a
follow-up commission) consumes the receipt.

**The disk's own clock.** The volume (`8:1`, `/dev/sda1`, 246,918,062,080 B ≈ 230 GiB)
was at **6.1 GB free (~5.7 GiB) at 05:23Z** — the CAUTION band — and falling roughly
**3–5 GiB per hour** while the lanes work (each lane worktree ≈ 0.4 GiB, >100 of them).
Read at **07:31Z**: **20,761,640,960 B free (19.34 GiB)**, true used/size **91.59 %**
(`df` prints `Use%=92%` — it rounds UP, which is exactly why the receipt carries the
TRUE ratio and not df's number). Read again at the revision pass (2026-12-08 ~17:0x
ICT): **39,597,318,144 B `f_bavail` (Avail)**, **39,614,095,360 B `f_bfree` (Free)**,
true used/size **83.96 %** — the volume churns by tens of GiB within hours, which is
precisely why the census must not write to it. The 16 MiB gap between Free and Avail is
the **root reserve**: the reclaim lane runs UNPRIVILEGED and may spend only **Avail**.

**What it unblocks (and how to read every number).** Three classes are in scope of the
sanctioned reclaim, and **every one of them is APPARENT = an UPPER BOUND inflated by
shared inodes** (house precedent: 826 MB of the pnpm `node_modules` was shared with the
store, so a **1.60 GB** apparent figure freed only **759 MB ≈ 47 %**): the **six-tree
closable pool (8,282,187,578 B apparent)**, the **stage-tree class (~40 GiB across 28
trees)**, and the **reclaim lane's own worktree pool (>100 × 419 MiB ⇒ >40.9 GiB; the
"≈42 GiB" figure assumes ~105 trees)**. **THE AUTHORITATIVE NUMBER IS THE VOLUME-LEVEL
`df` DELTA** measured across the reclaim itself:
`df.delta[].free_before_bytes` / `free_after_bytes` / `free_delta_bytes` (plus the
Avail bytes, the exclusive-block count and the true used/size ratio) — **never a
per-path `du` sum** (shared inodes double-count and a per-path sum over-credits). The
census window is seconds long, so the receipt's own delta is ~0 by design: it is a
census, not a reclaim. **AND THE RETIRE IT UNBLOCKS IS THE OPERATOR'S CALL** — this
package supplies evidence, never the decision (§7b: a refusal raises a board item; a
green census raises nothing that authorises a removal on its own).
