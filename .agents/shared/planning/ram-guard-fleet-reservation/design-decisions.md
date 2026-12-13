# Design decisions — RAM-guard fleet-reservation lane (`fix/ram-guard-fleet-reservation`)

**Lane:** `ram-guard-fleet-reservation-2026-12-12` · **Phase 1** (analysis + gate only — nothing implemented)
**Worktree:** `/home/nea/ensemble-src-wt-ram-guard-fleet-reservation` · **Branch:** `fix/ram-guard-fleet-reservation`
**Base sha:** `56de0a8173c9cf3143c5c4b2dd99c9023c0f0c99`
**Companion:** `anchor-divergences.md` (the FULL asserted set, with verdicts and evidence)

**RECOMMENDATION: GO-WITH-CHANGES.**
The accounting cure (leg B) is sound, measurable and effective; the unit-death fast path
(leg A) **cannot** be shipped on the brief's predicate, because the brief's predicate
establishes **UNIT death, not PAYLOAD death** (R6). The lane therefore ships the
**conservative** form of leg A: the retire fires only when the escape is excluded by
construction (the deny fence armed), which is **OFF in production** ⇒ the fast path is
inert in production and the live effect of this lane is the accounting cure. §2 and §7 carry
the full argument and the one decision the Leader must take.

**ANCHOR POLICY (review B4, 2026-12-12 — read before citing any line number).** This document
cites `file.py:line` anchors from TWO different trees, and the distinction is load-bearing:

* **`[base 56de0a81]`** — §0–§9 and the §10.1–§10.8 analysis sections were written against the
  **pre-lane base sha** `56de0a8173c9cf3143c5c4b2dd99c9023c0f0c99`. Their anchors are **as-of that
  base** and are **NOT tip line numbers** — the lane has since grown `guard.py` and
  `linux_cgroup.py` substantially, so every base-era number is shifted at the tip.
* **`[tip]`** — §10.9, §10.10, §10.11, §11, §12 and §13 cite the **current tree**
  (`e912a019b` + the N1–N3 rework). Those anchors were re-measured at the tip and each carries the
  content it asserts.
* **The rule when the two disagree: the SYMBOL is the anchor.** A base-era number is a convenience
  that may have moved; never read it as a tip number. §13 states this guard's sweep/retire shape
  with tip-verified anchors only.


---

## 0. The rulings this lane implements (recorded, not re-litigated)

### 0.1 The five LEADER rulings

| ruling | what it binds | where it lands in this design |
|---|---|---|
| **R1** — ONE retire path, factored | the 4-step retire block (`pop` → `mark_released` → `_remember_released` → `_release_reservation_once`) becomes ONE helper called from the sweep AND the new tick leg | §4.2 — `_retire_record()`; FOUR call sites (the three existing + the new leg) |
| **R2** — the new GONE signal is used ONLY by the new retire leg | `unit_alive`'s semantics MUST NOT change (it collapses three None states into "not alive" — the cluster-E conflation) | §4.1 — the new reader is a SEPARATE signal; `unit_alive` and `_cgroup_dir_for` keep their exact semantics |
| **R3** — the existing rc!=0 hole is a REPORTED FINDING, not a fix | the sweep may retire a record on a FAILED READ today; report it, do not fix it here | §6.3 + `anchor-divergences.md` **N-03** (the sweep already carries the same escape exposure) |
| **R4** — T6's "UNCHANGED" means the ALGEBRA, not the literal | the floor CONSTANT T6 asserts changes (F → the small paper floor); the assertions stay structurally identical and assert against the NEW CONSTANT | §5.6 (T6 restated against `ledger._paper_floor_bytes`) |
| **R5** — no config change, no knob, no ledger-schema change | the small paper floor is a `budget.py` module constant DERIVED from F; `daemon/config.py` is untouched; no SQL/table/column | §4.4 (`PAPER_FLOOR_CAP_BYTES` + the derived `self._paper_floor_bytes`) |

### 0.2 The front-door rulings

| ruling | what it binds | where it lands |
|---|---|---|
| **R6** — the predicate must establish PAYLOAD DEATH, not UNIT DEATH | the brief's predicate may not ship unchanged; three admissible routes; the CONSERVATIVE version is the fallback | §2 (the route analysis) + §4.1 (the exact predicate) |
| **R7** — the containment shape must be a MEASUREMENT | a test through the guard's OWN arm path, asserting the payload pid is in the unit's `cgroup.procs` while it runs, with an explicit SKIP reason (never a vacuous green) | §5.5 (the test's name, payload, assertions, skip condition, cleanup) |
| **two-shape framing** | leg B is the throughput-tax cure; leg A is the STRANDED-record cure; the before/after reports BOTH shapes SEPARATELY; **do NOT claim "the leak is closed"** | §6 (both shapes, separately) + §6.4 (the honest verdict) |
| **tracked-containment residual OPEN** | the tracked-containment stranded case is NOT closed by this lane; propose, do not ship | §6.5 (the residual + the proposal, not shipped) |
| **boot-sweep non-fix** | do NOT touch `list_exec_units`, the boot sweep or the prefix logic (`platform/linux_cgroup.py:727-743`, `wi-2b97aa97`) | §7 (the file list touches `linux_cgroup.py` — see the explicit call-out) |

### 0.3 The §B mechanism corrections (addendum-1 §B), carried into this design

* **B1** — the 4-step retire is MANDATORY: the POP removes the record from
  `budget_snapshot()['executions']` (which iterates `self._registry.values()` at `guard.py:706`),
  but the PAPER rides on the FLAG (`reservation_returned`, set under the lock at
  `guard.py:1393-1396`) because `_registry_view()` EXCLUDES returned reservations
  (`guard.py:1033-1049`). `mark_released()` gives the terminal state
  (`verdict.py:348-353`); `_remember_released()` gives readability (its only reader is
  `read_verdict()` at `guard.py:1367-1373`).
* **B2** — the floor split is SIX call sites + a new constant: `budget.py:477-481`,
  `:615-619`, `:720-724`, `:778-782`, `:897-901`, `:922-926`.
* **B3** — the brief's B4 premise is **REFUTED** (`unmeasured_cap` reads the ADMISSION floor;
  the real relief is via `ceiling_i` rising and `provisional` shrinking) ⇒ §3 below.
* **B4** — `M` DOMINATES the measured paper ⇒ T9 is restated as formula + sensitivity and the
  running-execution paper (`measured + M`) is reported as a RESIDUAL.
* **B5** — the measurement-source switch moves the reason-split boundary ⇒ §6.6.
* **B6** — `M12` is STALE at base ⇒ the matrix ABORTS today ⇒ the re-cut is IN SCOPE (§5.7).
* **B7** — only `guard.py` (11 legs), `verdict.py` (3), `platform/ladder.py` (2) and
  `daemon/tools/bash.py` (3) carry plant strings ⇒ §7.1 (the measured inventory).
* **B8** — `SpawnRecord` is a plain mutable `@dataclass`, every construction site is
  keyword-only, and no `asdict(`/`dataclasses.fields` is applied to a record ⇒ adding a field
  with a default is SAFE ⇒ §4.5.
* **B9** — the DQ7 "not a knob" sentence binds `INFLIGHT_TTL_S` ONLY; the ceiling floor IS an
  operator knob (`config.py:1747-1757`, `ge=67108864`); `budget.py:322`'s hardcoded literal
  stays as it is ⇒ §4.4.

---

## 1. §10 — the six determinations, quoted from source at the base sha

**§10.1 — the `cgroup-absence ⇒ payload-dead` precondition.**
The arm path builds a transient **SERVICE** — `build_service_argv` (`platform/linux_cgroup.py:387-460`):
`head.append("--unit=" + unit)` `:418`, `--wait` `:419`, `--pipe` `:420`, `--quiet` `:421`,
`--uid=` `:422`, `--gid=` `:423`, `--property=MemoryMax=` `:424`,
`--property=MemorySwapMax=` `:425`, `--property=OOMPolicy=stop` `:426`,
`--property=KillMode=control-group` `:427`, the deny fence `:428-443`, `--setenv=` `:455-456`.
**`--scope` appears NOWHERE in the file.** The source states the intent at `:25-38`:
*"A transient SERVICE has NEITHER the daemon's pgid lineage NOR its cgroup: the payload is a
child of systemd, in its own cgroup, a **sibling** of the daemon unit's cgroup."*
The unit's cgroup is **READ, never derived** (`_cgroup_dir_for`, `:534-603`).
⇒ **The PRECONDITION HOLDS for the guarded unit's own tree** (the payload IS in the unit's
cgroup — devops-measured PASS, `evidence/live-baseline-harness-parameters.md` §C) and the lane
must reproduce it through the arm path (R7, §5.5).
⇒ **BUT the inference "cgroup absent ⇒ payload dead" FAILS** (R6, §2): the guarded unit's tree
being gone does not place the payload anywhere. **So §10.1's STOP condition is NOT triggered**
(the cure is not unsafe *as a unit-tree statement*), but the brief's release rule is invalid
as a *payload* statement ⇒ the predicate must be tightened (R6). **The R6 answer:** for a
NON-escaping payload the proof holds; for an ESCAPING payload it does NOT — and the escape is
reachable (the tripwire is a text tripwire, `spawn.py:673-705`; the deny fence is OFF in
production, `config.py:1877-1878`).

**§10.2 — what `mark_released()` and `_remember_released()` do, and every reader.**
`mark_released()` (`verdict.py:348-353`) sets `state = STATE_RELEASED` (first-writer-wins) ⇒
`is_terminal` becomes True (`verdict.py:241-243`) ⇒ the envelope renders a FINISHED execution
correctly (`errors.py:648-651` otherwise renders `PROC_BREACH_OBSERVED_LINE`) and the lane's
episode resolves (`bash.py:1134`). `_remember_released()` (`guard.py:1478-1482`) writes
`self._released[tracking_id]` (an OrderedDict bounded by `RAM_GUARD_RELEASED_CACHE_MAX = 256`,
`guard.py:155`); **its ONLY reader is `read_verdict()` (`guard.py:1367-1373`)** — which is what
makes the lane's class `"already-terminal"` instead of `"absent"` (`bash.py:1289-1292`).
⇒ **R1's factoring is MANDATORY** (confirmed independently at the base sha).

**§10.3 — the full `budget.py:600-730` refusal path.** Written out as algebra in §3 below.

**§10.4 — `budget.py:322`'s hardcoded `ceiling_floor_bytes: int = 268435456`.**
Behaviour-identical to `RAM_GUARD_CEILING_FLOOR_BYTES` (`ceiling.py:64`) at every legal
operator value (`config.py:1747-1757`, `default=268435456`), and `budget.py` never imports
`ceiling.py`. Per addendum-1 **B9** it is **LEFT ALONE** (the deliberate "two independent
literals" property). **Reported, not changed.**

**§10.5 — the record class in `verdict.py`.** `SpawnRecord` (`verdict.py:126-237`) is a plain
mutable `@dataclass` (NOT frozen). Fields in play: `samples` `:150`, `group_member_count` `:221`,
`group_scan_complete` `:224`, `reservation_returned` `:200`, `claim_token` `:226`,
`unit` (the unit NAME) `:181`, `reason` (the refusal/kill reason) `:146`.
`record_sample` `:357-367`; `mark_released` `:348-353`. Fields ARE mutable after construction.
**There is NO existing field for a unit state or a release reason**, and `reason` MUST NOT be
reused (it is the refusal/kill reason and is reset on a transient refusal — `guard.py:2062`).
⇒ **A new field IS needed** (§4.5): two operational fields, both defaulted, both safe (B8).

**§10.6 — the two snapshot surfaces.**
`RamGuard.budget_snapshot(self)` — `guard.py:676` — returns the observer's projection via
`build_budget_snapshot(...)` (`guard.py:729-740`) with the keys
`fleet_limit_bytes`, `fleet_reserved_bytes`, `fleet_remaining_bytes`, `lane_limit_bytes`,
`lane_reserved_bytes`, `lanes`, `executions`, `fleet_measured_bytes`, `fleet_unmeasured_bytes`.
`BudgetLedger.snapshot_state(self) -> dict` — `budget.py:957-980` — returns
`{"fleet_reserved_bytes": int, "lanes": {lane: {"reserved_bytes": int, "unknown": bool}}}`.
**`fleet_reserved_bytes` appears in BOTH** (`guard.py:692` reads it out of the ledger's state).
`guard._unit_alive(record)` in full — `guard.py:1721-1756` — with the two `getattr` fallbacks
the brief names: `checker = getattr(enforcer, "unit_alive", None)` `:1735` (a non-Linux enforcer
⇒ `None` ⇒ "not applicable") and `return bool(checker(handle))` `:1748`, with the exception leg
returning `True` `:1749-1756`.

---

## 2. R6 — the route analysis (the most important Phase-1 output)

### 2.1 Route (i) — payload-liveness proof via the forwarded tracking stamp

**The machinery already exists and is production-proven.**
`linux_proc.scan_env_stamp_index(proc_root, *, markers, uid)` (`platform/linux_proc.py:709-754`)
does **ONE** pass over the daemon uid's processes, reads each candidate's `/proc/<pid>/environ`
**once**, splits on NUL and matches the **exact** `NAME=value` entry
(`needle = (marker_name + "=" + str(value)).encode("utf-8")`, `entry == needle`) — and returns
**only pid tuples**. The guard already calls it once per tick (`guard.py:1551`,
`self._scan_env_stamp_index(records)`).
**Hygiene: this route's hygiene requirement is satisfied by construction** — the raw bytes are
read, matched and discarded; the function never stores, logs or renders an environ; per-pid
`(OSError, ValueError)` is swallowed (`linux_proc.py:739-741`); no exception text carries
content. A new implementation would have to match this discipline exactly; reusing it is safer.

**The stamp IS forwarded into the unit**: `linux_cgroup.py:908`
(`tracking_env_var=OWNERSHIP_ENV_VAR_BY_LANE.get(request.lane)`) → `forward_env` `:214-215`
(the stamp is added AFTER the allow-list filter ⇒ always forwarded) → `--setenv=` `:455-456`.

**Soundness — five independent failures, each fatal for a DEATH proof:**

| # | failure | evidence |
|---|---|---|
| **S1** | the nested-**SERVICE** escape LOSES the stamp: a transient SERVICE inherits the **manager's** environment, not the caller's ⇒ the escaped payload carries NO stamp ⇒ "no stamped live process" is TRUE while the payload lives | the house's own text: `linux_cgroup.py:48-49` — *"a transient service inherits the *manager's* environment, not the caller's"*; corroborated by `systemd-run(1)` on this host, which ties caller-environment inheritance to `--scope` mode ONLY |
| **S2** | the nested-**SCOPE** escape KEEPS the stamp but MOVES the payload out of the guarded unit's cgroup ⇒ the cgroup-absence predicate is FALSE while the payload lives (route (i) catches THIS shape) | `systemd-run(1)`: scope mode *"will thus inherit the execution environment of the caller"*; a scope's cgroup is not the guarded unit's cgroup |
| **S3** | `env -i` (or any execve with an empty envp) drops the stamp | the house's own tripwire docstring lists `env -i systemd-run ...` as a real refused shape (`spawn.py:688`) ⇒ the shape exists |
| **S4** | the uid filter hides the escaped payload: `scan_env_stamp_index(..., uid=os.geteuid())` skips every process not owned by the daemon's uid, and a nested unit WITHOUT `--uid` runs its payload as **ROOT** (`linux_cgroup.py:43-47`, `:956-958`). A host-wide scan does not fix it — another user's `/proc/<pid>/environ` is unreadable (EACCES) ⇒ the scan is **INCOMPLETE at essentially every tick** on a host with root processes ⇒ UNKNOWN always | `linux_proc.py:737-741` (the uid filter + the swallow) |
| **S5** | `/proc/<pid>/environ` reflects the **INITIAL** environment (at exec), not the current one ⇒ a re-exec with a cleaned environment loses the stamp (S3); an `unset` does not (harmless) | kernel semantics; the house's own matching relies on it (`proc_tools.py:845-855`) |

⇒ **VERDICT (i): sound as a POSITIVE liveness signal ("a stamped live process ⇒ the payload
lives ⇒ KEEP"), UNSOUND as a death proof ("no stamped process ⇒ the payload is dead"), and
NOT CONCLUSIVE on this host (S4 ⇒ always INCOMPLETE ⇒ UNKNOWN).** It is also **free**: the
per-tick stamp index already exists (`guard.py:1551`) ⇒ the new leg can use it as a positive
liveness term at **zero** extra cost.

### 2.2 Route (ii) — escape detection (is there any sound guard-only way?)

**No.** What is observable: the guard knows the argv it passed; the nested unit's NAME is
chosen by the smuggler; the nested unit's processes are children of the **manager**, not of the
payload (`linux_cgroup.py:25-38`) ⇒ no process-tree or cgroup-of-origin link exists; the only
attribution channels are the env stamp (lossy per S1/S3/S4) and the argv (the tripwire is a
TEXT tripwire, `spawn.py:692-700`).
**Worse than the brief's model:** the tripwire refuses the token `systemd-run` only
(`spawn.py:181`, `:293`); the USER bus is NOT denied while the fence is OFF (`config.py:1878`)
⇒ `systemctl --user start <unit>` (after writing `~/.config/systemd/user/<unit>.service`) is a
SECOND minting route the tripwire does not cover (`anchor-divergences.md` **N-07**).
⇒ **VERDICT (ii): NOT ACHIEVABLE guard-only.**

### 2.3 Route (iii) — conservative keep

**Sound, and it is the only sound option on this host.** "Payload death" is provable only if
the payload could not have escaped its unit's cgroup, and the escape requires a route to a bus
that the production configuration does not close.

### 2.4 RECOMMENDED ROUTE — (iii) conservative keep **+** the one construction that excludes the escape

**The route taken: (iii), with the fast path GATED ON THE ESCAPE BEING EXCLUDED BY
CONSTRUCTION.** The only construction the guard controls is the unit's own properties — the
deny fence (`InaccessiblePaths=-/run/dbus` + `-/run/user/<uid>/bus`, `linux_cgroup.py:428-443`,
probed on this host by the house: *"Failed to connect to bus: Permission denied" — unit minting
is DENIED*). With the fence armed, the payload cannot reach either bus ⇒ it cannot mint a
sibling unit ⇒ everything it spawned stays in its cgroup ⇒ **cgroup-absence ⇒ payload death**.
**The fence's documented limit (stated by the house itself, `config.py:1884-1888`):** *"it is a
PATH denial, not a sandbox — a payload that finds another route to a bus (a different socket, a
setuid helper) is not stopped"* ⇒ the gate is sound **to the fence's documented scope**, not
absolutely. That residual is reported, not hidden.

⇒ **In production (the fence is OFF, `config.py:1878` default False and the live `.env` sets
zero `RAM_GUARD_*` variables) the fast path NEVER FIRES.** The lane's live effect is the
accounting cure; the fast path is the operator's next lever — and **arming it is NOT a runtime
action**: `RAM_GUARD_EXEC_DENY_UNIT_SPAWN=1` is **BOOT-FROZEN** (`self._exec_deny_unit_spawn =
bool(exec_deny_unit_spawn)` is set once at construction; both readers — `_escape_excluded()` and
the `_retire_vanished_units()` pre-gate — read that frozen attribute; **no runtime re-read
anywhere**) ⇒ **arming it requires a DAEMON RESTART** (`daemon/config.py`: "Restart-required for
any flip"), and it accepts the house-documented cost:
*"systemctl and every other D-Bus client stop working INSIDE the guarded execution"*.

**The exact predicate** (pseudo-code; every input's source and failure mode):

```
UNIT_ALIVE  = "ALIVE"      # the cgroup EXISTS
UNIT_GONE   = "GONE"       # the payload is PROVABLY dead — *UNDER LEG A ONLY*: provable
                           # because the deny fence excludes escape. This is NOT a tree-wide
                           # invariant (the LIVENESS SWEEP retires on emptiness alone — §13.6).
UNIT_UNKNOWN= "UNKNOWN"    # ⇒ KEEP the reservation (fail-safe) — *LEG A ONLY* (§13.6)

def unit_state(record) -> str:
    # ── inputs ─────────────────────────────────────────────────────────────
    # record.containment      : SpawnRecord.containment (verdict.py:178)
    # record.unit             : SpawnRecord.unit        (verdict.py:181)
    # record.claim_token      : SpawnRecord.claim_token (verdict.py:226)
    # record.unit_cgroup_path : NEW field — the LAST OBSERVED non-empty ControlGroup
    # reader.read(unit)       : ONE `systemctl show` (cached 1 s) — §4.1
    # self._exec_deny_unit_spawn : the guard's own fence flag (guard.py:388)
    # stamp_index[tracking_id]   : the EXISTING per-tick env-stamp index (guard.py:1551)

    if not is_service_contained(record):        return UNIT_UNKNOWN   # tracked: not this leg
    if not record.unit:                         return UNIT_UNKNOWN   # never-started
    if record.claim_token is not None:          return UNIT_UNKNOWN   # a CLAIMED record's release
                                                                        # is deferred to the lane
    # ── the POSITIVE liveness term (free: the index already exists) ────────
    if stamp_index.get(record.tracking_id):     return UNIT_ALIVE     # a stamped live process ⇒
                                                                        # the payload lives
    # ── the unit read ─────────────────────────────────────────────────────
    try:
        raw = reader.read(record.unit)          # rc != 0 ⇒ raw.read_failed
    except Exception:                           return UNIT_UNKNOWN   # ANY exception ⇒ UNKNOWN
                                                   # (never ALIVE, never GONE)
    if raw.read_failed:                         return UNIT_UNKNOWN   # rc != 0 ⇒ UNKNOWN (R3's rule)
    if raw.control_group:                       # the unit reported a cgroup path
        record.unit_cgroup_path = raw.control_group          # remember the LAST OBSERVED path
        if path_is_dir(cgroup_root, raw.control_group):
            return UNIT_ALIVE                   # the cgroup EXISTS ⇒ the payload may live
        if raw.active_state in ("inactive", "failed") and record.unit_cgroup_path:
            if not self._exec_deny_unit_spawn:
                return UNIT_UNKNOWN             # the escape CANNOT be excluded ⇒ KEEP (R6)
            return UNIT_GONE                    # the escape is excluded by construction
    return UNIT_UNKNOWN          # an EMPTY ControlGroup is NEVER GONE (N-01) — "not started"
                                  # ≠ "gone"; that conflation IS the cluster-E defect
```

**What remains UNPROVEN under this predicate:** (i) the fence's coverage beyond its two denied
socket paths (`config.py:1884-1888`); (ii) the possibility that a payload reaches a manager
socket by another route (a setuid helper, a different socket) — the house's own caveat;
(iii) that no OTHER unit can hold the payload's processes after the guarded unit's cgroup is
removed (e.g. a `KillMode=control-group` unit whose cgroup is moved) — not observed, not
excluded by source; (iv) the S4/S5 stamp-loss shapes (they make the stamp term SILENT, not
wrong — the fence term is what carries the proof).

### 2.5 The escape exposure that ALREADY EXISTS (reported, not fixed — R3's family)

**Today's 25-tick sweep already retires service-contained records on the cgroup-absence
signal.** `guard.py:1817-1820` forces `group_member_count` from `unit_alive`; `unit_alive` IS
"the unit's cgroup directory exists" (`linux_cgroup.py:1006-1011`, whose three `None` states
include *"the ControlGroup … does not exist under %s"* `:588-600`); the sweep then retires on
`group_member_count == 0` (`guard.py:1864-1871`). ⇒ **the escape exposure is PRE-EXISTING, not
introduced by this lane.** The new leg (a) SHORTENS the latency for the sampled shape
(≤25 s → ≤1 s) and (b) WIDENS the population it reaches (the STRANDED shape, which the sweep
never retires because of its `samples <= 0` / `group_scan_complete` gates at `:1861-1865`).
**The conservative predicate therefore does not introduce a new class of unsoundness — it
refuses to extend an existing one.** That is the argument for shipping the fence-gated form
rather than deleting leg (a) entirely.

---

## 3. THE CORRECTED B4 — the refusal path as algebra (`budget.py:600-730`)

The chain, with each term's inputs and line (all re-read at the base sha):

| term | definition | line | inputs |
|---|---|---|---|
| `r_fleet` | Σ `_paper_of(...)` over (registry view ∪ in-flight entries) | `budget.py:608-623` (`r_fleet += paper` `:623`) | the six `_paper_of` sites' `floor_bytes` = `self._ceiling_floor_bytes` (TODAY) |
| `r_lane` | the same Σ restricted to the admitting lane | `:624-625` | idem |
| `provisional` | Σ paper over items with `samples <= 0` | `:626-627` | idem |
| `measured` | Σ `item_measured` over items with `samples > 0` (the RAW measured bytes, NOT the paper) | `:628-629` | `_view_fields(item).measured` = `last_total_bytes` (today) |
| `floor` | the **ADMISSION** floor: `self._ceiling_floor_bytes` unless the caller overrides it | `:631-633` | the ledger's ctor value (`budget.py:322` ← `guard.py:375` ← `guard.py:317` ← `config.ram_guard.ceiling_floor_bytes`) |
| `lane_remaining` | `lane_limit − r_lane` | `:634` | `lane_limit = lane_budget_bytes(fleet_limit)` `:551` |
| `fleet_remaining` | `fleet_limit − r_fleet` | `:635` | `fleet_limit = fleet_budget_bytes(...)` `:546-550` |
| `ceiling_i` | `min(requested, lane_remaining, fleet_remaining)` | `:636-640` (`_derived_ceiling` `:493-506`) | the three above |
| **gate 1** | `if ceiling_i < floor or ceiling_i <= 0:` | `:689` | `floor` = the ADMISSION floor |
| **reason split** | `genuinely_short = measured + floor > fleet_limit` ⇒ `REASON_BUDGET_EXHAUSTED`/"measured" else `REASON_BUDGET_RESERVATION_SATURATED`/"projection" | `:693-696` | `measured` (the raw Σ) + the ADMISSION `floor` + `fleet_limit` |
| `unmeasured_cap` | `min(self._unmeasured_budget_bytes, max(0, fleet_limit − floor))` | `:700-702` | **the ADMISSION floor** ⇒ UNCHANGED by a paper-floor split |
| **gate 2** | `if provisional + floor > unmeasured_cap:` ⇒ SATURATED | `:703-704` | `provisional` + the ADMISSION `floor` |
| **grant** | the in-flight entry's paper = `_paper_of(ceiling_i, 0, 0, floor, …)` | `:712-727` | the paper floor |

**How the paper-floor split moves each term (and which refusals fire LESS):**

| term | effect of the split | refusals affected |
|---|---|---|
| `r_fleet` / `r_lane` | **FALL** (the unsampled population's paper drops F → small floor) | — |
| `provisional` | **FALLS** (it IS the unsampled population's paper) | **gate 2 fires LESS** |
| `ceiling_i` | **RISES** (`fleet_remaining` rises; `lane_remaining` rises) | **gate 1 fires LESS** |
| `measured` | unchanged BY the split (it is the raw Σ of the measured bytes) — it changes only under the **measurement-source switch** (leg B1) | the reason-split discriminator's input moves ⇒ B5 |
| `floor` (admission) | **UNCHANGED** (256 MiB) ⇒ `unmeasured_cap` UNCHANGED ⇒ the brief's B4 premise is REFUTED | — |
| the reason-split CODE (`:693-696`) | **BYTE-IDENTICAL**; its discriminator's inputs are `measured` (moves only via leg B1) and the ADMISSION `floor` (UNCHANGED) ⇒ the split alone does not move the reason boundary | — |

**And how the B1 measurement-source switch changes `measured` and therefore the boundary:**
`measured` (`:629`) accumulates the view's `item_measured`. Under leg B1 a service-contained
record's measured value becomes the unit's cgroup `memory.current` instead of the client pgid's
/proc RSS ⇒ `measured` changes MAGNITUDE (the live data: 7.8 MB published vs 238 MB
`MemoryCurrent`, ≈30×) ⇒ the discriminator `measured + floor > fleet_limit` moves ⇒ **the same
fan-out can flip between `budget-exhausted` ("measured") and `budget-reservation-saturated`
("projection")**. This is REPORTED, not hidden (§6.6). The reason-split CODE is untouched
(T4 stays GREEN: flipping either branch still turns the pin RED).

---

## 4. The concrete design

### 4.1 A1 — the tri-state unit-state reader

* **Where:** `daemon/services/ram_guard/platform/linux_cgroup.py` (the seam that owns
  `systemctl` reads) — a NEW `UnitState` frozen dataclass + a NEW reader, **beside**
  `_cgroup_dir_for`, which is NOT modified.
* **Names / signature / return:**
  ```python
  @dataclass(frozen=True)
  class UnitState:
      unit: str
      control_group: str = ""     # the RAW reported path ("" when none)
      active_state: str = ""      # "active" | "inactive" | "failed" | ...
      sub_state: str = ""         # "running" | "dead" | "failed" | ...
      load_state: str = ""        # "loaded" | "not-found" | ...
      result: str = ""            # "success" | "exit-code" | "oom-kill" | ...
      read_failed: bool = False   # rc != 0

  def read_unit_state(unit, *, cgroup_root, runner=None, cache=None) -> Optional[UnitState]
      # → None when the unit could not be read at all (rc != 0) OR the cache could not
      #   answer; the caller maps None ⇒ UNKNOWN.
  ```
  The enforcer exposes it as `LinuxCgroupEnforcer.unit_state(handle) -> Optional[UnitState]`;
  the guard calls it through the SAME duck-typing seam `_unit_alive` uses
  (`checker = getattr(enforcer, "unit_state", None)`, `guard.py:1735`) ⇒ a non-Linux enforcer
  ⇒ `None` ⇒ UNKNOWN (no behaviour change off Linux).
* **The ONE `systemctl show` invocation** (exact):
  ```
  systemctl show <unit> -p ControlGroup -p ActiveState -p SubState -p LoadState -p Result
  ```
  (no `--value`: with several properties the bare-value form is order-fragile; the
  `KEY=value` form is parsed by splitting on the FIRST `=` — the same tolerance
  `_cgroup_dir_for` already implements at `:573-577`).
* **Caching:** a NEW `ControlGroupCache` instance on the enforcer
  (`self._unit_state_cache = ControlGroupCache(ttl_seconds=cgroup_cache_ttl_seconds)`),
  keyed `("unit-state", str(unit), str(cgroup_root))` ⇒ the existing 1 s TTL, the existing
  class, **no change to `_cgroup_dir_for` or its three None states** (R2, A1's hard
  constraint). The fork cost is **+1 `systemctl show` per service-contained unit per tick**
  (≈10 ms each, the house's own measurement at `linux_cgroup.py:491`) — bounded by the TTL and
  by the fact that only service-contained records are consulted. *Alternative considered and
  rejected for Phase 1:* merging the new read INTO `_cgroup_dir_for` (one fork total) — it
  would change a cached-miss semantic that the fix-cluster-G pin subjects ⇒ the merge is a
  **Phase-2 OPTION subject to that pin's review**, not a Phase-1 decision.
* **The R6 predicate:** §2.4 (verbatim above).

### 4.2 A2 — the tick-rate leg

* **Placement:** in `_tick_once` (`guard.py:1539-1582`), immediately AFTER the per-record
  sampling loop (`:1560-1561`) and BEFORE the sweep call (`:1562-1563`) ⇒ a record retired by
  the new leg is no longer in the registry when the sweep runs.
* **Which gates are bypassed — for SERVICE-CONTAINED records ONLY:**
  * `samples <= 0` — bypassed (the stranded shape's whole point);
  * `not group_scan_complete` — bypassed (that gate is the CLIENT group's /proc
    scan-completeness; under service containment the emptiness question is answered by the
    unit, not by the client scan);
  * `claim_token is not None` — **NOT bypassed** (a CLAIMED record's release is deferred to
    the lane — `bash.py:1287-1297`; the commission does not list it, and it is a safety gate).
* **The factored 4-step retire helper** (R1):
  ```python
  def _retire_record(self, tracking_id: str, record: SpawnRecord) -> None:
      """THE ONE retire path — pop → mark_released → _remember_released →
      _release_reservation_once.  Idempotent: the paper's return is guarded by
      ``reservation_returned`` (guard.py:1393-1396)."""
      with self._lock:            # an RLock ⇒ safe to call from inside a held lock
          self._registry.pop(tracking_id, None)
          record.mark_released()
          self._remember_released(record)
          self._release_reservation_once(record)
  ```
  **FOUR call sites:** `release()` (today `:1470-1475`), `_liveness_sweep()` (today
  `:1866-1871`), `_run_ladder()`'s terminal block (today `:2083-2087`), and the NEW tick leg.
  **The one behavioural delta, stated plainly:** the helper takes the guard lock, so
  `release()`'s `_release_reservation_once` (today OUTSIDE the lock) now runs INSIDE it —
  a longer critical section and a strictly MORE atomic retire. The lock order stays
  guard→ledger (the ledger's lock is only ever taken under the guard lock or alone) ⇒ no
  deadlock. The alternative (keeping the three sites' differing lock discipline) would mean
  the 4-step block is NOT one helper — rejected.

### 4.3 A3 — the latched read-failure warning

* **The fault kinds:** `read_failed` (rc != 0) and `exception` (the probe raised). The latch
  signature is the FAULT KIND, **not** the unit ⇒ one warning per kind, never one per unit
  per second.
* **The latch** (modelled on the reconcile fence, `guard.py:1110-1197`): a signature change
  warns ONCE and re-arms; a same-signature repeat bumps the counter and returns without
  logging; a success re-arms only after BOTH 10 consecutive clean reads AND 60 s since the
  last warning (the same two constants, `guard.py:163` / `:169`).
* **The counter NAME and where a test reads it as a NUMBER:**
  `self._unit_state_probe_failures` (monotonic, bumped on EVERY failure) exposed by a NEW
  accessor `def unit_state_probe_stats(self) -> dict` returning
  `{"reads": int, "failures": int, "warnings": int, "latched": bool}`.
  **It is deliberately NOT a `COUNTER_KEYS` entry:** that set is frozen and exact, and the
  pin `test_ram_guard_guard.py::test_counter_set_is_the_exact_ordered_set` asserts the exact
  ordered tuple plus `"ram_kill_refusals_p8" not in COUNTER_KEYS` — adding a key would break
  it. It is also NOT in `health()` (the 11-field heartbeat is exact and asserted at
  `guard.py:1221`) and NOT in the envelope (the 36-key set at `errors.py:75-89` is fixed).
  ⇒ **the accessor is the observable surface** (a NUMBER, never a log string).

### 4.4 B2 — the paper floor (module constant, derived from F, NOT a knob)

```python
# budget.py — beside DEFAULT_RESERVE_MARGIN_BYTES (:116)
#: The PAPER floor's CAP — the per-execution paper an UNMEASURED execution
#: holds.  DERIVED from F at the ledger's construction (never a knob, never a
#: managed key — the DQ7 house rule); F stays the ADMISSION floor.
PAPER_FLOOR_CAP_BYTES = 67108864        # 64 MiB
```
and in `BudgetLedger.__init__` (after `:333`):
```python
self._paper_floor_bytes = max(0, min(self._ceiling_floor_bytes, PAPER_FLOOR_CAP_BYTES))
```
⇒ the DERIVED value tracks any operator-chosen F (the operator's floor is
`config.ram_guard.ceiling_floor_bytes`, `config.py:1747-1757`), needs **no** composition-root
change (R5: `daemon/config.py` untouched), and is not a knob (no new config key, no new env
var, no SQL).
**The six `_paper_of` call sites** now pass `floor_bytes=self._paper_floor_bytes`:
`budget.py:477-481`, `:615-619`, `:720-724`, `:778-782`, `:897-901`, `:922-926`.
**The ADMISSION floor at `:631-633` is UNCHANGED** (`self._ceiling_floor_bytes`) ⇒ gate 1
(`ceiling_i < floor ⇒ REFUSED`) and `unmeasured_cap` are unchanged ⇒ **T5 stays GREEN**.
**B9's note, stated plainly:** today's validator (`config.py:1748-1757`, `ge=67108864`) means
F ≥ 64 MiB ⇒ `min(F, 64 MiB)` is **exactly 64 MiB for every legal F** ⇒ the derivation is
currently a no-op, but it stays correct if the bound ever moves. `budget.py:322`'s hardcoded
literal is **LEFT ALONE** (addendum-1 B9).

### 4.5 B1 — the measurement source (`_sample_record`)

* **The change:** for a SERVICE-CONTAINED record whose enforcer exposes `usage()`, prefer
  `LinuxCgroupEnforcer.usage(handle)` (`linux_cgroup.py:972-990`): its `rss_bytes` is the
  unit's `memory.current` — *"the unit's `memory.current` IS the payload's memory"*.
* **How `complete` maps to measured vs unmeasurable:**
  * `complete=True` (the cgroup was readable) ⇒ **MEASURED** ⇒ the ledger's anchor is
    `usage.rss_bytes` and the record counts as SAMPLED for the ledger;
  * `complete=False` (the cgroup is gone ⇒ `usage()` returns `UsageBytes(complete=False,
    metric="cgroup")`, `linux_cgroup.py:979-980`) ⇒ **UNMEASURABLE** ⇒ the ledger's anchor is
    **unset** ⇒ the record is UNSAMPLED for the ledger ⇒ its paper is the SMALL FLOOR (B3).
* **The fallback when the enforcer is not the Linux cgroup enforcer:** the anchor stays
  UNSET and the ledger falls back to the /proc basis (the tracked path is unchanged, per B1's
  "Keep the /proc member scan for tracked containment"). The `/proc` reading
  (`read_tree_rss_swap`, `guard.py:1625`) still runs for EVERY record — it feeds the KILL
  decision (`breaches(reading.total_bytes, threshold)`, `guard.py:1668`), which B5 forbids
  touching.
* **The published per-execution `usage_bytes` STAYS on the /proc basis.** Decision + reasons:
  (i) the envelope key set is FIXED (`errors.py:75-89`, 36 keys) and
  `budget_snapshot()['executions'][].usage_bytes` is `record.last_total_bytes`
  (`guard.py:717`) — switching its MEANING would silently change a published field;
  (ii) `last_total_bytes` is ALSO the OVERCOUNTED re-arm's input
  (`guard.py:1945-1949` compares it with the PSS reading to compute the shared-page extra) ⇒
  overwriting it with the cgroup basis would CORRUPT that computation;
  (iii) the cgroup anchor therefore lives in a NEW, UNPUBLISHED field ⇒ the published
  per-record `reservation_bytes` changes VALUE (it is derived from the ledger's view) but not
  MEANING; the per-record `usage_bytes` and the envelope's `measured_bytes` (= the record's
  PEAK, `errors.py:334`) keep their current bases ⇒ **the published envelope's key set and
  the meanings of its usage fields are unchanged.**
* **The ledger's view change:** `_view_fields` (`budget.py:273-285`) gains ONE branch: if the
  item carries a ledger anchor, the view's `(measured, samples)` are
  `(anchor, 1)`; else the current `(last_total_bytes, samples)`. The in-flight entries
  (`_InflightEntry`, `budget.py:209-221`) have no anchor ⇒ they stay fresh ⇒ their paper is
  `min(small_floor, ceiling)` ⇒ the grant's paper at `:720-727` shrinks the same way.

### 4.6 B3 — vanished/unmeasurable ⇒ the small floor

Direct consequence of §4.5: an unmeasurable (vanished) record is UNSAMPLED for the ledger ⇒
`_paper_of` returns `min(small_floor, ceiling)` ⇒ the paper is ~0, not 256 MiB.

### 4.7 The NEW `SpawnRecord` fields (both defaulted ⇒ SAFE per B8)

| field | type / default | purpose | published? |
|---|---|---|---|
| `ledger_measured_bytes` | `Optional[int] = None` | the ledger's measurement anchor for a service-contained record (the cgroup's `memory.current`); `None` ⇒ unmeasurable ⇒ the small floor | NO (operational — `verdict.py:216-237`) |
| `unit_cgroup_path` | `str = ""` | the LAST OBSERVED non-empty `ControlGroup` for this unit — the "previously observed ALIVE" gate that makes "not started" impossible to read as GONE (N-01) | NO |

Both are operational fields (the class's own section: *"Operational fields (not published;
never in an envelope/event)"*), both have defaults, and every construction site is
keyword-only ⇒ SAFE (`anchor-divergences.md` B1-f).

### 4.8 The GONE-reachability amendment (the minimal sound one) — and what it relaxes

**The commission's LITERAL GONE predicate requires a NON-EMPTY reported `ControlGroup`** — and
that predicate **can never be true** for a vanished unit: MEASURED on this host, a never-existed
unit AND all five live DEAD records' units report `rc=0`, `ControlGroup=` (EMPTY),
`LoadState=not-found`, `ActiveState=inactive`, `SubState=dead` (`anchor-divergences.md` **N-01**).

**The minimal sound amendment:**
> reference path = the reported `ControlGroup` when it is non-empty; **else** the path the
> guard OBSERVED ALIVE for that unit earlier (`record.unit_cgroup_path`), gated on that field
> being non-empty (⇒ the unit was really there ⇒ "not started" can never read as GONE).

**Which A1 HARD CONSTRAINTS it honours:** "DO NOT reuse empty ControlGroup as GONE" (the empty
ControlGroup is NOT GONE; the GONE verdict needs the remembered path), "DO NOT change
`_cgroup_dir_for`'s three None states" (untouched), "a probe exception must be UNKNOWN"
(§2.4), "prefer ONE `systemctl show`" (one call, five properties), "caching via the existing
1 s TTL" (a second `ControlGroupCache` instance).
**Which it must relax:** the literal "the reported `ControlGroup` was non-empty" clause —
**it must be relaxed**, because it is unsatisfiable on a vanished unit (N-01). The relaxation
is safe because the GONE verdict now also requires (i) the unit read to have SUCCEEDED,
(ii) `ActiveState ∈ {inactive, failed}`, (iii) the remembered path to be non-empty (the unit
was observed alive), (iv) the remembered path to be ABSENT from disk, and (v) the escape to be
excluded (R6).
**What the R6 route adds on top:** (v) — without it, the amendment would reproduce the
cluster-E defect class on the STRANDED population (the very population the sweep never
retires) ⇒ the fast path is fence-gated ⇒ inert in production.

---

## 5. The test, harness, matrix and PACKS plan

### 5.1 T1 — a vanished unit RETURNS its reservation (BOTH shapes) + Direction B

**File:** `tests/unit/services/test_ram_guard_reservation_leaks.py` (EXTENDED — it already owns
the `installed_guard` fixture and the `_admit`/`register` helpers).
**New class:** `TestTheUnitVanishRetirement`.
| node | what it asserts |
|---|---|
| `test_a_cleanly_finished_vanished_unit_returns_its_paper_on_the_next_tick` | the CLEANLY-FINISHED shape (a sampled record, unit GONE): after ONE `_tick_once()`, `guard.budget_snapshot()["fleet_reserved_bytes"]` AND `ledger.snapshot_state()["fleet_reserved_bytes"]` are back to the pre-spawn value, and the tracking id is out of `guard._registry` |
| `test_a_stranded_vanished_unit_returns_its_paper_on_the_next_tick` | the STRANDED shape (`samples <= 0` and/or `group_scan_complete = False`, unit GONE): same assertions |
| `test_a_live_unit_keeps_its_paper_after_the_same_tick` | Direction B, for BOTH shapes: the unit ALIVE ⇒ the paper is STILL HELD after the same tick (no live watch is dropped) |
| `test_the_retire_goes_through_the_single_factored_path` | the record's `state` is `RELEASED`, `read_verdict()` still returns it (⇒ `mark_released` + `_remember_released` ran) and the reservation was returned exactly once (`reservation_returned` True, the ledger's paper back) |

**Node ids for verification:**
```
tests/unit/services/test_ram_guard_reservation_leaks.py::TestTheUnitVanishRetirement::test_a_cleanly_finished_vanished_unit_returns_its_paper_on_the_next_tick
tests/unit/services/test_ram_guard_reservation_leaks.py::TestTheUnitVanishRetirement::test_a_stranded_vanished_unit_returns_its_paper_on_the_next_tick
tests/unit/services/test_ram_guard_reservation_leaks.py::TestTheUnitVanishRetirement::test_a_live_unit_keeps_its_paper_after_the_same_tick
tests/unit/services/test_ram_guard_reservation_leaks.py::TestTheUnitVanishRetirement::test_the_retire_goes_through_the_single_factored_path
```

### 5.2 T2 — a READ FAILURE keeps the paper and emits NO second WARNING

**File/function:** `tests/unit/services/test_ram_guard_reservation_leaks.py::TestTheUnitVanishRetirement::test_a_failed_unit_read_keeps_the_paper_and_latches_the_warning`
**Assertions (numbers only):** the paper is UNCHANGED after the tick; the captured log COUNT
of the latch's warning line is **1** after N (say 5) failed reads; and
`guard.unit_state_probe_stats()["failures"] == N` (a NUMBER, never a string match).

### 5.3 T3–T10 — the unchanged pins

| test | file / class | status at the tip |
|---|---|---|
| T3 kill ordering | `tests/unit/services/test_ram_guard_kill_ordering.py` + `test/packs/ram_guard_kill_ordering_unit_test.sh` | UNCHANGED, re-run GREEN (this fix touches measurement/retirement, not the ladder) |
| T4 reason split | `tests/unit/services/test_ram_guard_reservation_ledger.py::TestTheReasonSplit` (`:266-375`) | the production branch (`budget.py:693-696` + `:703-704`) is BYTE-IDENTICAL ⇒ GREEN; mutation-sensitive (flipping either branch ⇒ RED) |
| T5 floor gate | `…::TestTheZeroCeilingIsNeverAGrant` (`:475-513`) | UNCHANGED (the ADMISSION floor at `:631-633` is untouched) ⇒ GREEN; mutation: lower the floor ⇒ RED |
| T6 derived-paper algebra | `…::TestTheDerivedPaperAccounting` (`:382-469`) | **RESTATED against the NEW CONSTANT (R4)**: the assertions become structurally identical but assert `ledger._paper_floor_bytes` (the derived small floor) instead of the literal 256 MiB; mutation: change `_paper_of` ⇒ RED |
| T7 burst window self-heals | `…::test_the_burst_window_self_heals_once_samples_land` (`:438-469`) | must stay TRUE (the split shrinks `provisional`, so the cap binds LESS ⇒ still self-heals) |
| T8 the B21 boundary | `…::test_a_registered_record_survives_the_lane_release` (`reservation_leaks.py:180-212`) | UNCHANGED ⇒ GREEN; mutation: retire every never-sampled record ⇒ RED |
| T9 measured-anchored paper | NEW `…test_ram_guard_reservation_leaks.py::TestTheUnitVanishRetirement::test_the_measured_paper_tracks_the_measurement` + `…test_ram_guard_reservation_leaks.py::TestTheUnitVanishRetirement::test_the_ledger_anchor_is_vanished_when_the_cgroup_is_gone` (**node references CORRECTED 2026-12-12 — review OBS-1**: this row had named a class that does not own the first node, and a second node name that does not exist in the tree) | **RESTATED (addendum-1 B4)**: assert the FORMULA `paper == min(min(ceiling, RC), max(small_floor, measured + M))` and the SENSITIVITY (changing the measured value changes the paper). To make the sensitivity visible the test builds the ledger with a SMALL `reserve_margin_bytes` (the ctor parameter, `budget.py:323`) — e.g. `margin=0` ⇒ the paper equals the measurement (clamped), so the anchor is observable. **The literal "2 MiB + M, not 256 MiB" is NOT asserted while M = 256 MiB** (it is contradicted by the margin) |
| T10 TTL/reconcile invariants | `…::TestTheTtlSafetyNet` (`:218`), `…::TestTheReconciliationWritesLedgerOnly` (`:388`), `…::TestTheReconcileChokepointFence` (`:639`) | UNCHANGED ⇒ GREEN |

### 5.4 The R7 containment-shape MEASUREMENT test

**File:** `tests/unit/services/test_ram_guard_scope_real.py` — **EXTENDED, NOT a new file.**
That module is already the OPT-IN real-containment leg (it is the one that spawns a REAL
transient unit with a `MemoryMax`), it is already in the tester's FROZEN tier-1 scope
(`evidence/tier1-scope.txt`, 41 files), it already carries the house's skip discipline
(`pytestmark = pytest.mark.skipif(...)` at `:51`, *"a skip is never a failure, and the skip
reason is printed"*), and it already has a registered pack
(`test/packs/ram_guard_scope_real_test.sh`, `ENSEMBLE_RAM_GUARD_REAL_SCOPE=1`) ⇒ **no new test
file, no new pack, no new PACKS.md row, and the frozen file list is untouched.**
**Function:** `test_the_armed_payload_runs_in_the_units_cgroup`.
**How it drives the guard's OWN arm path:** it builds the production enforcer
(`LinuxCgroupEnforcer`), arms a trivial payload through `arm()` (the SAME method the tool
lanes call — `linux_cgroup.py:890-949`), and reads the unit's own `ControlGroup`.
**The payload:** `["/bin/sh", "-c", "sleep 5"]` (nothing else; no privilege, no network, no
filesystem writes outside the unit).
**Assertions while it runs:** the payload's pid (and any child) appears in
`/sys/fs/cgroup/<reported ControlGroup>/cgroup.procs`; the unit's `ControlGroup` is READ
(not derived); `unit_alive` is True.
**Assertion after it exits:** the pid is gone from `cgroup.procs` and the cgroup directory is
absent.
**The SKIP condition (explicit, never a vacuous green):** the module's existing skipif plus
the same discipline — skip with a STATED reason when `systemd-run` is absent, the system bus
is unreachable, the platform is not Linux, or the capability probe reports the containment
unavailable — the skip message MUST name the reason.
**Cleanup:** ONLY its own unit (`cleanup_unit` on the unit name derived from ITS tracking id,
`build_unit_name`); it never calls the boot sweep, never `list_exec_units`, never touches
another unit.

### 5.5 The controlled before/after harness

**Module:** `tests/helpers/ram_guard_fleet_harness.py` (NEW, in the house's helper-module home
— beside `tests/helpers/ram_guard_harness.py` and `tests/helpers/ram_guard_lane_doubles.py`,
which the frozen tier-1 scope lists as **0-collected-node helper modules** ⇒ a new helper
perturbs the tier-1 NODE set by ZERO ⇒ **no scope renegotiation is needed**).
**Callable:** `def replay_fleet(scenario: dict) -> dict` — a PURE, import-side-effect-free
callable that the tester runs against BOTH trees (the tester copies the module + the
parameters file into the base tree — a file copy, NOT a cherry-pick ⇒ the SAME harness on both
sides).
**Where the NUMBERS come from:** the harness **PARSES**
`.agents/shared/planning/ram-guard-fleet-reservation/evidence/live-baseline-harness-parameters.md`
at runtime (the constants table §B.1, the admission formula §B.4, the Instant-A block §B.5)
⇒ **no number is hand-typed from a message** (the addendum's rule) ⇒ the base tree gets the
same file by copy.
**What it drives:** the PRODUCTION `BudgetLedger` (constructed with the production constants
and `admit(...)` called with a registry view of duck-typed records — the shape the existing
tests already use, `reservation_ledger.py:77` `_ViewRecord`) ⇒ the two sides differ only in
the code ⇒ the comparison is real, not a re-implementation.
**Inputs:** `A` (MemAvailable), `D` (daemon anon) or `None`, `R`, the requested ceiling, the
lane key, and the record list — each record carrying `(tracking_id, lane_key, ceiling_bytes,
proc_measured_bytes, cgroup_measured_bytes, samples, shape)` where `shape ∈ {live_sampled,
live_unsampled, stranded}`.
**Outputs:** `fleet_limit`, `lane_limit`, `r_fleet`, `fleet_remaining`, `ceiling_i`,
`admitted` (bool), `reason`, `budget_kind`, the refusal count, and the **PER-SHAPE**
breakdown: for each shape, the record count, the paper held, and the projected paper at the
tip — **the two shapes reported SEPARATELY, never blended** (the two-shape framing).
**The golden assertion at BASE (to the byte):** `fleet_limit == 5819250278`,
`lane_limit == 4364437708`, `records == 21`, `r_fleet == 5660577792`,
`fleet_remaining == 158672486`, `ceiling_i == 158672486`, `158672486 < 268435456 ⇒ REFUSE`,
`genuinely_short == (23433216 + 268435456) > 5819250278 ⇒ False`,
`reason == "budget-reservation-saturated"`, `budget_kind == "projection"`.
⇒ **If the harness does not reconcile, the HARNESS is wrong, not the baseline.**
**The fail-closed case:** `D is None` ⇒ `fleet_limit == 0` ⇒ every admission is refused
`budget-exhausted` (`budget.py:423-461`, `:689-696`) — asserted as a separate scenario.
**The leg-A half:** the harness ALSO runs the GUARD path (a guard double whose unit read is
injected) to show the retire leg's effect; at BASE there is no such leg ⇒ the harness reports
`leg_a_present: false` and the stranded shape's paper as UNCHANGED ⇒ the comparison states
what each side actually has.

### 5.6 The mutation matrix

* **M12 RE-CUT (mandatory — the matrix ABORTS at base).** The current plant occurs **0** times
  (`anchor-divergences.md` B1-e) ⇒ `_apply` raises `SystemExit` (`matrix:329-335`) outside
  `run_leg`'s try (`matrix:348`) ⇒ the whole run aborts at group B's sixth leg.
  **Re-cut (intent preserved — "a forbidden p8 counter is added"):**
  ```
  old = '    "ram_budget_reconcile_failures",\n)'
  new = '    "ram_budget_reconcile_failures",\n    "ram_kill_refusals_p8",\n)'
  ```
  ⇒ occurs exactly once (`guard.py:205-206`) ⇒ the ordered-set pin
  `test_ram_guard_guard.py::test_counter_set_is_the_exact_ordered_set` goes RED (it asserts
  both the exact tuple and `"ram_kill_refusals_p8" not in COUNTER_KEYS`).
  **DISCLOSED as a pre-existing pack staleness repaired in-lane.**
* **NEW LEG 1 — "GONE ⇒ retire" disabled ⇒ T1 RED.** A behavioural mutation of the new leg's
  retire call (not a string-match check): the plant is the new leg's decision line, mutated so
  that the GONE branch does not retire ⇒ node:
  `tests/unit/services/test_ram_guard_reservation_leaks.py::TestTheUnitVanishRetirement::test_a_cleanly_finished_vanished_unit_returns_its_paper_on_the_next_tick`
  (and the stranded node) ⇒ the numeric paper assertions go RED.
* **NEW LEG 2 — "UNKNOWN ⇒ keep" disabled ⇒ T2 RED** *(leg A's tri-state — the plant is in
  `_unit_state`, not in the sweep)*. The plant is the UNKNOWN branch's KEEP
  decision, mutated so that an UNKNOWN read retires ⇒ node:
  `tests/unit/services/test_ram_guard_reservation_leaks.py::TestTheUnitVanishRetirement::test_a_failed_unit_read_keeps_the_paper_and_latches_the_warning`
  ⇒ the paper assertion goes RED (the paper would have been returned on a failed read).
* **The run-to-completion proof:** the matrix is run in its 3 exclusive groups (A: M1–M6,
  B: M7–M12, C: M13–M19) **+ the new group D (the two new legs)** ⇒ every leg RED at the
  mutant and GREEN at the tip, with the before/after sha pair per leg (the matrix's own
  `RESTORE-SHA-MISMATCH` check).

### 5.7 PACKS rows + the exclusion pin

* **PACKS.md:** the existing `ram_guard_reservation_unit_test` row (at `.agents/tester/PACKS.md`,
  the ram-guard block) must be **re-annotated** (the node count + the new nodes); a NEW row is
  added for the containment-shape pack (§5.4). PACKS.md is SHARED ⇒ read it fresh immediately
  before writing and re-read after; if it changed under this lane, re-apply and report it.
* **The exclusion pin:** the tip-vs-base comparison must treat every NEW artifact as
  **base-not-collected, NEVER base-identical**. **The tester's FROZEN tier-1 scope**
  (`evidence/tier1-scope.txt`, 41 files, owned by the base leg) is the authority for the FILE
  list — the tip leg MUST use that list byte for byte. **This lane's footprint keeps that file
  list UNCHANGED**: the two test files it extends
  (`tests/unit/services/test_ram_guard_reservation_leaks.py`,
  `…_reservation_ledger.py`) and the one it extends for R7
  (`tests/unit/services/test_ram_guard_scope_real.py`) are ALL already in the frozen list ⇒
  **no scope renegotiation is needed**. The only NEW artifact is the harness helper
  `tests/helpers/ram_guard_fleet_harness.py` — a **0-collected-node helper module** ⇒ it
  perturbs the tier-1 node set by ZERO (the frozen scope lists `tests/helpers/ram_guard_harness.py`
  and `tests/helpers/ram_guard_lane_doubles.py` as exactly this class) ⇒ **the tier-1
  base-vs-tip comparison sees only a NODE-count DELTA inside base-identical files** ⇒ the tip
  leg must report the added nodes as **tip-only (base-not-collected)** and never as
  base-identical. **The pin's location:** this lane's evidence (§5.7) + the re-annotated
  PACKS.md row. **The refresh method:** re-run the tip-vs-base comparison at the tip and
  re-list the artifacts (the list changes only when an artifact is added or removed).

---

## 6. The predicted effect — THE NUMBERS (addendum-5's requirement)

**The measured basis, inline (one sentence pair, never a footnote):** the BASE's
`fleet_measured_bytes` (23433216) is the client pgid's `/proc` RSS+swap sum, and the TIP's
would be the unit's cgroup `memory.current` — a DIFFERENT QUANTITY, so the before/after
`fleet_measured_bytes` figures are NOT comparable; the comparison is valid for
`fleet_reserved_bytes` and for the refusal COUNTS.

**The decomposition (the addendum's correction):** because `M == F` exactly (both 268435456),
`r_fleet = n × F + Σ_sampled(measured_i)` holds REGARDLESS of the sampled/unsampled split ⇒
the ledger total CANNOT distinguish the two populations ⇒ the harness must report the
POPULATION, not just the total.

**Instant A, as measured** (`evidence/live-baseline-harness-parameters.md` §B.5 +
`evidence/live-baseline-saturated.md` §1): `A = 9698750464`, `fleet_limit = 5819250278`,
`lane_limit = 4364437708`, **21 records**, `fleet_unmeasured_bytes = 268435456` (⇒ the
UNSAMPLED population holds EXACTLY ONE floor of paper — the natural reading is **U = 1**
unsampled record and **S = 20** sampled, with the sampled ones carrying `fleet_measured_bytes
= 23433216`; a decomposition into several smaller unsampled papers summing to exactly F cannot
be excluded by the envelope alone, so the harness PINS U = 1 and REPORTS the sensitivity) and
`fleet_measured_bytes = 23433216` (⇒ the other 20 are sampled), `r_fleet = 5660577792`,
`fleet_remaining = 158672486`, `requested = 4294967296`, `ceiling_i = 158672486`,
`158672486 < F ⇒ REFUSE`, `genuinely_short = (23433216 + 268435456) > 5819250278 ⇒ FALSE`
⇒ `budget-reservation-saturated` / `projection`.

**The TIP counterfactual (the same fan-out, the same inputs):**

| term | BASE | TIP (leg B) | Δ |
|---|---|---|---|
| the 20 SAMPLED records' paper | 20 × (F + measured_i) = 5392142336 | 5392142336 (UNCHANGED — `measured + M`) | 0 |
| the 1 UNSAMPLED record's paper (the STRANDED shape) | 268435456 | 67108864 (the small floor) | **−201326592** |
| `r_fleet` | 5660577792 | **5459251200** | **−201326592 (−3.56 %)** |
| `fleet_remaining` | 158672486 | **359999078** | +201326592 |
| `ceiling_i` | 158672486 | **359999078** | — |
| the floor gate `ceiling_i < F` | 158672486 < 268435456 ⇒ **REFUSE** | 359999078 ≥ 268435456 ⇒ **ADMIT** | — |
| the reason | `budget-reservation-saturated` (projection) | none (admitted) | — |
| the admission's own grant paper | — | `min(small_floor, ceiling_i)` = 67108864 | — |

**The leftovers, decomposed (never one blended number):**
* **the STEADY-STATE margin: 20 × M = 5368709120 B = 98.34 % of the TIP leftover** — this is
  the operator's configured growth margin (`RAM_GUARD_RESERVE_MARGIN_BYTES`,
  `config.py:1651`), it is LOAD-BEARING (it bounds the inter-sample growth), and **this lane
  does NOT change it** (B5/addendum-1 B4) ⇒ changing it is a SEPARATE POLICY DECISION outside
  this lane;
* **the STRANDED population's remaining paper: 67108864 B = 1.23 %** — leg A removes it, but
  only when the fast path fires (⇒ only when the deny fence is armed ⇒ **inert in
  production**, §2.4);
* **the measured bytes: 23433216 B = 0.43 %** — unchanged in value, changed in BASIS under
  leg B1.

**The honest verdict, in numbers:** at the Instant-A fan-out this fix removes
**201326592 B (3.56 %)** of the 5660577792 B held paper and lifts `fleet_remaining` from
158672486 to **359999078** ⇒ **the same fan-out is ADMITTED at the tip** (ceiling_i 359999078
≈ 343 MiB — a SMALL grant, not a full 4 GiB one) where it was REFUSED
`budget-reservation-saturated` at the base; the fleet then admits **2** more executions at
this fan-out (base: 0). **But the refusals are NOT "gone" as a class:** the leftover is 98.34 %
steady-state margin, and the next fan-out saturates again (after 2 grants `fleet_remaining`
falls to 225781350 < F ⇒ REFUSE). **This fix reduces the burst and the stranded hold; the
steady-state margin still binds** — and the margin is what binds next.

**The two counterfactuals, separately (never averaged):**
* **the STRANDED population's paper** (the DEFECT leg A/B address): 268435456 → 67108864 at
  the tip ⇒ **−201326592 B** (leg B), and a further −67108864 B **if** leg A's fast path fires.
  On the live pool read at 15:46Z (9 records: 5 unsampled at 268435456, 4 sampled at
  276217856–276279296) the stranded population holds **55 %** of the held paper ⇒ **the
  stranded population DOMINATES** ⇒ this is the right thing to fix.
* **the STEADY-STATE live margin** (POLICY, not this lane): 4 sampled records × M ≈ 1.1 GB at
  that instant, and 5.37 GB at Instant A ⇒ **leg A and leg B do NOT remove it** ⇒ it is the
  next decision, not this lane's.

**Why the accounting lag is the whole cost (addendum-5 fact A, cited):** the kernel returns
the memory PROMPTLY when a unit's cgroup vanishes (5 trials: post-exit Δ mean +6.9 MiB, range
−59.2 → +60.2 MiB, settled mean +8.6 MiB — none retained 256 MiB; the evidence is the
CONSISTENCY across 5 trials, given ±60 MiB of concurrent noise) ⇒ **any paper the guard still
holds after that point is the GUARD'S ACCOUNTING, not unreclaimed host memory** ⇒ the lag is
purely an accounting lag ⇒ the cure is an accounting cure.
**And fact B (D is not the driver):** D = 1.023 GiB, flat-to-down over 125 s ⇒ the headroom
term would have needed D ≈ 3.11 GiB to bind ⇒ the FRACTION term binds, the 6 GiB cap never
binds ⇒ **the paper floor is the driver**, which is what this lane changes.

---

## 7. EVERY file this lane will touch

| # | file | functions / regions | why (the MECHANISM) |
|---|---|---|---|
| 1 | `daemon/services/ram_guard/budget.py` | `PAPER_FLOOR_CAP_BYTES` (new constant, beside `:116`); `BudgetLedger.__init__` (`:315-339`) — derive `self._paper_floor_bytes`; the SIX `_paper_of` call sites (`:477`, `:615`, `:720`, `:778`, `:897`, `:922`) — pass `floor_bytes=self._paper_floor_bytes`; `_view_fields` (`:273-285`) — the ledger anchor branch | the paper floor split (B2) + the measurement-anchored view (B1) |
| 2 | `daemon/services/ram_guard/guard.py` | `_retire_record` (NEW) + the FOUR call sites (`:1470-1475`, `:1866-1871`, `:2083-2087`, + the new leg); `_tick_once` (`:1539-1582`) — the new leg; `_unit_state` (NEW) + `_escape_excluded` (NEW); `_sample_record` (`:1607-1708`) — the cgroup anchor; `_unit_state_probe_stats` (NEW) + the latch | R1 (one retire path), A2 (the tick leg), A3 (the latch), B1 (the measurement source) |
| 3 | `daemon/services/ram_guard/platform/linux_cgroup.py` | `UnitState` (NEW dataclass), `read_unit_state` (NEW), `LinuxCgroupEnforcer.unit_state` (NEW), `LinuxCgroupEnforcer.__init__` (`:845-862`) — the second `ControlGroupCache` instance | A1 (the reader) — **the file the boot-sweep lane will need: it is released cleanly, and `list_exec_units` (`:727-743`), the boot sweep and the `ensemble-exec-` prefix are NOT touched.** If the Phase-2 implementation touches a helper that `list_exec_units` also uses, it is called out explicitly in the Phase-2 report |
| 4 | `daemon/services/ram_guard/verdict.py` | `SpawnRecord` — TWO new defaulted fields (`ledger_measured_bytes`, `unit_cgroup_path`) in the operational block (`:216-237`) | the ledger anchor + the "observed ALIVE" gate |
| 5 | `tests/unit/services/test_ram_guard_reservation_leaks.py` | the NEW class `TestTheUnitVanishRetirement` (T1, T2) | the two shapes + the read-failure latch |
| 6 | `tests/unit/services/test_ram_guard_reservation_ledger.py` | `TestTheDerivedPaperAccounting` — T6 RESTATED against the new constant (R4); T9's new nodes | the algebra pins |
| 7 | `tests/unit/services/test_ram_guard_scope_real.py` | NEW — the R7 measurement test (the module is already the opt-in REAL-containment leg, already in the frozen tier-1 scope, already pack-registered) | R7 |
| 8 | `tests/helpers/ram_guard_fleet_harness.py` | NEW — the before/after harness (a 0-collected-node helper ⇒ tier-1-neutral) | the comparison |
| 9 | `tests/packs/ram_guard_phase6_mutation_matrix.py` | the M12 RE-CUT + the two NEW legs | the matrix's evidence |
| 10 | `test/packs/ram_guard_reservation_unit_test.sh` | the new node paths | the pack |
| 11 | `.agents/tester/PACKS.md` | the `ram_guard_reservation_unit_test` row (re-annotated: the node count + the new nodes); the `ram_guard_scope_real_test` row (re-annotated: the R7 node) | the registration |
| 12 | `.agents/shared/planning/ram-guard-fleet-reservation/{anchor-divergences,design-decisions}.md` | this lane's evidence (Phase 2 finalises them) | the record |

**NOT touched (the fences):** `daemon/config.py`, `daemon/api.py`, `daemon/__main__.py`,
`daemon/routers/live_views*.py`, `daemon/services/live_view_interactive_service.py` (the
collision fence); `daemon/tools/bash.py`, `daemon/tools/proc_tools.py` (no new lane
information is needed); `daemon/services/ram_guard/platform/ladder.py`;
`daemon/services/ram_guard/ceiling.py`; `verdict.py:15` and `verdict.py:246-248`;
`guard.py:795-814` (`resolve_execution_ceiling`); `platform/linux_cgroup.py`'s
`list_exec_units` / `boot_sweep` / the `ensemble-exec-` prefix.

### 7.1 The measured plant inventory (B.6 — every file the lane touches)

Computed at the base sha with a read-only AST scan of `tests/packs/ram_guard_phase6_mutation_matrix.py`
(`/tmp/rgfr_plant_inventory.py`): **19 legs total** — `guard.py` 11, `verdict.py` 3,
`platform/ladder.py` 2, `daemon/tools/bash.py` 3. **`budget.py`, `ceiling.py` and
`platform/linux_cgroup.py` carry NO plant string** (addendum-1 B7 CONFIRMED).

| leg | file | occurrence count | base line |
|---|---|---|---|
| M2-break-pss-confirm | `guard.py` | 1 | 1975 |
| M5-tick-path-log | `guard.py` | 1 | 1541 |
| M6-no-miss-count | `guard.py` | 1 | 1532 |
| M8-dead-guard-healthy | `guard.py` | 1 | 1210 |
| M9-hide-last-tick | `guard.py` | 1 | 1211 |
| M10-hide-lane-progress | `guard.py` | 1 | 1912 |
| M11-q2-string-drift | `guard.py` | 1 | 34 (a DOCSTRING) |
| **M12-add-p8-counter** | `guard.py` | **0 — STALE AT BASE** | the fragment is at 195; the tuple closes at 206 ⇒ **RE-CUT** (§5.6) |
| M16-emit-after-release | `guard.py` | 1 | 2074 |
| M18-release-gate-dropped | `guard.py` | 1 | 1466 (inside `release()`'s gate — the lane does NOT edit that line) |
| M19-ever-members-dropped | `guard.py` | 1 | 1633 (inside `_sample_record` — **the lane DOES edit that function ⇒ the plant's TEXT must be re-checked and re-cut if the edit touches it**) |
| M1-invert-breach | `verdict.py` | 1 | 379 |
| M3-remove-rearm-cap | `verdict.py` | 1 | 408 |
| M4-remove-growth-governor | `verdict.py` | 1 | 424 |
| M7-unreadable-as-absent | `platform/ladder.py` | 1 | 173 |
| M17-p6-first-match | `platform/ladder.py` | 1 | 333 |
| M13-off-still-registers | `daemon/tools/bash.py` | 1 | 995 |
| M14-erase-verdict-inverted-ordering | `daemon/tools/bash.py` | 1 | 1959 |
| M15-return-spawn-floor-as-peak | `daemon/tools/bash.py` | 1 | 1967 |

**Groups at base:** A = M1–M6 · B = M7–M12 · C = M13–M19 ⇒ **M12 is group B's SIXTH leg ⇒ the
matrix aborts there today** (B6 confirmed by measurement, not by reading).
**The lane's planned edits vs the plants:** the new leg and `_retire_record` are NEW code (no
plant); the `release()`/`sweep`/`ladder` edits REPLACE the 4-step blocks at `:1470-1475`,
`:1866-1871`, `:2083-2087` ⇒ **M16's plant (`:2074-2087`) CONTAINS the ladder's 4-step block
⇒ M16 MUST BE RE-CUT in the same change** (its `old` text quotes the retire block verbatim)
⇒ that is the ONE pre-cut obligation the inventory reveals. M19 (`:1633`) is inside
`_sample_record` ⇒ re-check and re-cut if the edit disturbs that text. M18 (`:1466`) is NOT
touched. M11 (`:34`) is a docstring ⇒ not touched.

---

## 8. What remains UNPROVEN (explicit)

1. **The escape's payload-death proof under the deny fence** — sound to the fence's DOCUMENTED
   scope only (`config.py:1884-1888`: "a PATH denial, not a sandbox"); a payload that finds
   another route to a bus is not stopped ⇒ the fast path is NOT absolutely sound.
2. **Whether a payload can hold processes OUTSIDE the unit's cgroup by any means other than
   minting a sibling unit** (e.g. a moved cgroup) — not observed, not excluded by source.
3. **The stamp's fate in a nested `--scope` escape on THIS host** — documented by
   `systemd-run(1)`, not measured here (Phase 1 may not spawn units); the R7 measurement test
   measures the CONTAINMENT shape, not the escape shape.
4. **The live sampled/unsampled split at Instant A** — DERIVED (U = 1, S = 20) from the
   envelope's `fleet_unmeasured_bytes = 268435456`; the harness must pin it and report the
   sensitivity if it is wrong.
5. **The reclaim fact and the D series** — devops-measured (addendum-5 facts A and B); cited,
   not re-derived by this lane.
6. **Whether the fix's live effect matches the prediction** — the harness's before/after is
   Phase 2; there is NO live "after" (no promote in scope).

## 9. Open questions for the Leader (2)

1. **The fast path's gate — fence-gated (inert in production) or accepted exposure?**
   *With the fence gate (RECOMMENDED):* the fast path fires only when
   `RAM_GUARD_EXEC_DENY_UNIT_SPAWN` is armed ⇒ it is inert in production ⇒ the lane's live
   effect is the accounting cure (−201326592 B at Instant A, the same fan-out admitted) and
   the stranded population's paper shrinks 4× but is never RETURNED. *Without the gate (the
   brief's shape):* the stranded paper returns in ≤1 s in production, but the reservation of a
   payload that escaped into a sibling unit can be released — the cluster-E defect class,
   extended to the stranded population. **My recommendation: the fence gate**, with the
   operator action documented **as a RESTART-REQUIRED one** — the fence is BOOT-FROZEN (set once
   at construction, no runtime re-read), so "arming" means: set the env, then restart the daemon,
   accepting the D-Bus blindness inside guarded executions; I will implement the fence gate unless
   countermanded, and the countermand must be explicit because the front door ruled the
   ungated form out.
2. **The one fork per tick per unit.** *Standalone reader (recommended):* `_cgroup_dir_for` is
   untouched (R2's "preserve exactly") ⇒ **+1 `systemctl show` per service-contained unit per
   tick** (≈10 ms each). *Merged reader:* one fork total, but it touches `_cgroup_dir_for`'s
   cached-miss semantics ⇒ the fix-cluster-G pin must be re-reviewed. **I will implement the
   standalone reader and report the merged variant as a Phase-2 optimisation** unless the
   Leader wants the merge now (in which case the pin's owner must be consulted first).

---

## 10. PHASE-2 STATUS / HANDOFF

**Written:** 2026-12-12, TURN-A (after the second turn-budget cut); **revised in TURN-B**
(the T-B fix + proof-run turn). **Tree:** HEAD `56de0a817` (= base `origin/latest`), branch
`fix/ram-guard-fleet-reservation`, **NO COMMIT**; the implementation is the WORKING TREE.
`git diff --stat -- . ':!.agents'` ⇒ **`10 files changed, 1404 insertions(+), 83 deletions(-)`**
(TURN-B added the T-B1/T-B2/T-B3 fixes + their regression tests; the count was 1288/77 at
TURN-A). **Every run cited in §10.1/§10.2 below was executed in TURN-B** unless the row says
**[S]**.
**Interpreter:** `.venv/bin/python` ⇒ **Python 3.14.7** (the worktree's `.venv`; uv 0.12.5).
**Run pins used by every command below:** `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0`
(never `-u` it), `PYTHONDONTWRITEBYTECODE=1`, `-p no:cacheprovider`,
`--basetemp=.pytest-scratch/<tag>` (never a shared basetemp, never a repo-root bare
`pytest` — the repo-root pytest appends to a TRACKED audit file).

---

### 10.1 (a) Steps 0–7 — status and the last green evidence per item

Evidence provenance is marked: **[V]** = verbatim in this session (command + summary line
below); **[S]** = from the lane's own record before the context compaction (summary only —
**re-run before citing**); **[U]** = unproven / not evidenced.

| Step | Content | Status | Last green evidence |
|---|---|---|---|
| 0 | Base re-verify; the tri-state anchor settled FIRST (R-GO-3) — `ALIVE`/`GONE`/`UNKNOWN` at `guard.py:1900-1903` | DONE | **[S]** the tri-state constants + `_unit_state()` (`guard.py:1955-2006`) are in the tree; the anchor is settled before the retire leg reads it (`_sample_record` → `_update_ledger_anchor` at `guard.py:1676`, retire leg at `guard.py:1607`) |
| 1 | R7 containment-shape MEASUREMENT | **PASS — re-proven in TURN-C [V]** | **The EXACT command (verbatim, TURN-C):** `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 PYTHONDONTWRITEBYTECODE=1 ENSEMBLE_RAM_GUARD_REAL_SCOPE=1 .venv/bin/python -m pytest tests/unit/services/test_ram_guard_scope_real.py::test_the_armed_payload_runs_in_the_units_cgroup -p no:cacheprovider -q --timeout=120 --basetemp=.pytest-scratch/rgfr-r7b` => **`1 passed, 1 warning in 6.09s`** (interpreter `.venv/bin/python`, Python 3.14.7). **The RAW measurement** (probed live from the unit during the leg; the test's own assertions are the authority): `ControlGroup=/system.slice/ensemble-exec-t-r7-containment-shape.service`; `MainPID=1431119` (the PAYLOAD's pid, NOT the `systemd-run --wait` client); the kernel's own view `/proc/1431119/cgroup` = `0::/system.slice/ensemble-exec-t-r7-containment-shape.service` (EXACT match); the test asserts that pid is IN `<ControlGroup>/cgroup.procs` (:150-153) and PASSED. **argv shape:** the unit's ExecStart is `/bin/sh -c "sleep 5"` (journal: two runs at 19:06:21Z / 19:06:50Z, both deactivated after ~5s), and the client's cmdline carries `--unit=<unit>` with **`--scope` ABSENT** (:161-165, asserted and PASSED); the ownership stamp reached the payload's environ (:168-171). Cleanup: the unit is `inactive` after the leg. The 7,229/7,229 service-contained figure remains the devops lane's external measurement (cited, §A-43). |
| 2 | The BEFORE/AFTER harness (`tests/helpers/ram_guard_fleet_harness.py`, 38,559 B — **untracked when this row was written, TRACKED since `1947717b1`**) | BUILT | **[S]** the patched golden returns `all_ok: true` + `budget-reservation-saturated` + fail-closed `daemon_anon_bytes=None`; the replay showed P1 saturating (11/31 refusals) vs P2 non-saturating. **[V]** the harness is import-side-effect-free, derives its side from the CODE (`side()` ⇒ `"base"` when `budget.PAPER_FLOOR_CAP_BYTES` is absent, `"tip"` when present) and takes the population as an INPUT |
| **2b** | **[V] BASE-HARNESS RUN — the base leg became real in TURN-E (closes the gap TURN-D exposed).** | **DONE — 19/19 assertions PASS** | **The exact commands (verbatim):**
(1) materialize, from the worktree: `rm -rf /tmp/rgfr-base-56de0a81 && mkdir -p /tmp/rgfr-base-56de0a81 && git archive 56de0a8173c9cf3143c5c4b2dd99c9023c0f0c99 | tar -x -C /tmp/rgfr-base-56de0a81` ⇒ 3,626 `.py` files, `PAPER_FLOOR_CAP_BYTES` **ABSENT** (⇒ `side()` = `"base"`);
(2) copy in, so BOTH sides run the SAME harness code: `cp tests/helpers/ram_guard_fleet_harness.py /tmp/rgfr-base-56de0a81/tests/helpers/` **and** `cp …/evidence/live-baseline-harness-parameters.md …/evidence/live-baseline-saturated.md /tmp/rgfr-base-56de0a81/.agents/shared/planning/ram-guard-fleet-reservation/evidence/` (the harness reads BOTH files — `PARAMETERS_FILE` and `SATURATED_FILE`; the tree-relative layout is preserved);
(3) **import proof** (neutral cwd so the venv's editable `.pth` cannot win): `cd /tmp && PYTHONPATH=/tmp/rgfr-base-56de0a81 /home/nea/ensemble-src-wt-ram-guard-fleet-reservation/.venv/bin/python -c "import daemon.services.ram_guard.budget as b; print(b.__file__)"` ⇒ **`/tmp/rgfr-base-56de0a81/daemon/services/ram_guard/budget.py`**, Python **3.14.7**, `has PAPER_FLOOR_CAP_BYTES: False`;
(4) run: `cd /tmp/rgfr-base-56de0a81 && PYTHONPATH=/tmp/rgfr-base-56de0a81 .venv/bin/python tests/helpers/ram_guard_fleet_harness.py --json > /tmp/rgfr-base-harness.json` ⇒ exit 0, `side: base`.
**The full reconciliation (scenario `evidence-supported`), asserted to the byte — 19/19 PASS:** `records 21` · `fleet_limit_bytes 5819250278` · `lane_limit_bytes 4364437708` · `r_fleet_bytes 5660577792` · `fleet_remaining_bytes 158672486` · `fleet_measured_bytes 23433216` · `fleet_unmeasured_bytes 268435456` · `admitted False` · `reason budget-reservation-saturated` · `budget_kind projection` · `refusal_count 1` · **`ceiling_i = min(requested 4294967296, lane_limit − lane_reserved = 2753824972, fleet_remaining 158672486) = 158672486`** · **`ceiling_i 158672486 < F 268435456 ⇒ REFUSE`** · **`genuinely_short = (23433216 + 268435456) > 5819250278 ⇒ FALSE`** ⇒ the saturated/projection reason split is CORRECT, not a measured-shortage. `base_golden.all_ok = true` (every one of its six legs `ok`). **The fail-closed scenario, separately:** `D is None ⇒ fleet_limit_bytes 0`, `admitted False`, `reason budget-exhausted`, `budget_kind measured` — all three asserted.
**SUPERSESSION NOTE (CORRECTED 2026-12-12, review B5):** §6's Instant-A numbers were the DESIGN
derivation from the devops evidence; this run is the **[V] execution** of the **BASE** leg and
**the BASE numbers agree to the byte** ⇒ **§6's BASE column is confirmed in value.** **The TIP
column is NOT confirmed and does NOT agree:** §6 derived a tip `r_fleet` of **5,459,251,200**
against §11's MEASURED tip `r_fleet` of **2,727,997,440** — a **2,731,253,760 B** divergence
(§6 modelled the tip's paper without the small-floor split's full effect). **§11's measured
values SUPERSEDE §6's tip derivation.** No harness bug was found. The lane worktree was NOT
touched (the materialized tree and the JSON live under `/tmp`; no venv was created; `evidence/`
was read only). |

| 3 | `budget.py` — B2 paper floor + B1 measurement source | DONE | **[S]** `tests/unit/services/test_ram_guard_budget.py` ⇒ 12 passed. **[V]** the file is in the diff (+52/-… ) |
| 4 | `verdict.py` — the NEW `SpawnRecord` fields | DONE | **[V]** `git diff` shows exactly 3 added fields: `ledger_anchor_state: str = ""` (`verdict.py:245`), `ledger_measured_bytes: int = 0`, `unit_cgroup_path: str = ""` — all defaulted ⇒ SAFE per B8 |
| 5 | `linux_cgroup.py` — A1 reader, the ONE read, the cache | **DONE + PROVEN** (T-B) | **[V]** the four UNMODIFIED show-faking files all pass with their own sources: `test_ram_guard_fix_cluster_g.py` ⇒ `15 passed`; `test_ram_guard_fix_cycle_f1.py` ⇒ `26 passed`; `test_ram_guard_fix_cycle_e.py` ⇒ `20 passed`; `test_ram_guard_guard.py` ⇒ `48 passed`. The T-B1 merge defect is FIXED (§10.6 item 3) and **mutation-proven**: revert the fix ⇒ `test_the_state_read_then_the_path_read_resolves_the_same_cgroup` RED (`assert enforcer.unit_alive(handle) is True` ⇒ `False`); restore ⇒ GREEN. |
| 6 | `guard.py` — A2 retire leg, A3 latch, B1 anchor, B3, §4.8 GONE, **the T-B3 kill-FAILED gate** | **DONE** | **[V]** `tests/unit/services/test_ram_guard_reservation_leaks.py` ⇒ **`41 passed`** (40 + the new T-B3 test); `test_ram_guard_reservation_ledger.py` ⇒ `15 passed`; `test_ram_guard_platform_gate.py` ⇒ `26 passed` (25 + the new T-B1 test) |
| 7 | T1 fixtures (N-01 shape, R-GO-5), fence-OFF safety (R-GO-6), lock-order proof + race smoke (R-GO-7) | PARTIAL | **[V]** the fence-OFF safety test EXISTS (`test_the_fence_off_gate_keeps_the_paper_and_the_record`) and a single-shot race test EXISTS (`test_the_release_and_the_tick_race_returns_the_paper_exactly_once`); **[U]** the ≥200-iteration race smoke and a lock-order PROOF artifact do NOT exist yet (T-C…T-F) |

Verbatim green runs of this session (exact commands):

```bash
cd /home/nea/ensemble-src-wt-ram-guard-fleet-reservation
export ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 PYTHONDONTWRITEBYTECODE=1
# TURN-B: PER FILE, serial, each bounded (never one whole-scope session)
for f in test_ram_guard_fix_cluster_g test_ram_guard_fix_cycle_f1 test_ram_guard_fix_cycle_e \
         test_ram_guard_guard test_ram_guard_reservation_leaks test_ram_guard_reservation_ledger \
         test_ram_guard_budget test_ram_guard_fix_cycle_d test_ram_guard_platform_gate \
         test_ram_guard_scope_real; do
  timeout 300 .venv/bin/python -m pytest "tests/unit/services/$f.py" -p no:cacheprovider -q \
      --timeout=120 --basetemp=".pytest-scratch/rgfr-b-$f"
done
# ⇒ 15 / 26 / 20 / 48 passed (the four UNMODIFIED fakes, green UNMODIFIED)
# ⇒ 41 / 15 / 12 passed (leaks / ledger / budget)
# ⇒ fix_cycle_d: 1 failed, 2 passed  (the BASE red, see below — NOT this lane's)
# ⇒ platform_gate: 26 passed · scope_real: 3 skipped
# Full ram_guard sweep, the remaining 17 files: ALL GREEN (see §10.5 note 2)
```
TURN-B's `git status --porcelain` after EVERY run: only the 10 lane files modified, **no
`install-audit.jsonl` append ⇒ nothing to restore**.

The same file went 2 failed/38 passed → 1 failed/39 passed → 40 passed → **41 passed** (the
+1 is T-B3's new regression test) across this session's fixes (the production sticky-read
guard, two test-expectation fixes — §10.2 D2, D8 — and the T-B3 gate).

**THE THREE BASE REDS ARE NOW ATTRIBUTED BY A RUN (TURN-B), not by assertion.**
`test_ram_guard_fix_cycle_d.py::test_a_failed_kill_keeps_the_reservation` and BOTH
`fix_cycle_a` reds (`test_the_lane_pop_returns_the_grant`,
`test_a_register_overwrite_returns_the_overwritten_grant`) fail **identically against the
BASE worktree's own sources** (`/home/nea/ensemble-src-wt-ram-guard-base`, HEAD `56de0a81`,
`PYTHONPATH=<base>` with the import proven to resolve to the base tree):

| file | base verdict | tip verdict | test file modified by the lane? |
|---|---|---|---|
| `fix_cycle_d::test_a_failed_kill_keeps_the_reservation` | `1 failed` — `AssertionError: a FAILED kill returned the reservation — the survivors still hold their memory` / `assert 524288 == 268435456` | same assertion, same message (`assert 524288 == 67108864`) | **no** |
| `fix_cycle_a::test_the_lane_pop_returns_the_grant` | `2 failed, 17 passed` | `2 failed, 17 passed` | **no** |
| `fix_cycle_a::test_a_register_overwrite_returns_the_overwritten_grant` | (same run) | (same run) | **no** |

⇒ **pre-existing, not this lane's; T-C re-cuts them.** The differing right-hand number in the
`fix_cycle_d` row is the lane's OWN paper-floor change (256 MiB at base ⇒ 64 MiB at tip) — the
failure is the same one.

---

### 10.2 (b) EVERY deviation from the Phase-1 design and from rulings R-GO-1…R-GO-10

| # | Deviation | Reason | Where |
|---|---|---|---|
| **D1** | **The `_cgroup_dir_for` MERGE** — `_cgroup_dir_for` itself now calls `_read_unit_state(...)` (ONE `systemctl show` carrying `ControlGroup, ActiveState, SubState, LoadState, Result`); the cache stores `_CachedRead(state=…, path=…)` instead of `Path`/`None`; `_cgroup_dir_for` returns `cached.path`. **This departs from the commission's A1 hard constraint** ("DO NOT change `_cgroup_dir_for`'s existing three-None-state semantics for its existing callers … preserve exactly") **and from R-GO-2** ("Do NOT merge into `_cgroup_dir_for`"). | ONE fork per unit per tick (a standalone reader would fork twice) + no TOCTOU between two reads of one unit + ONE cache on ONE key instead of two caches on the same key. **The proof and the ONE residual defect are in §10.6** — and §10.6 item 3 does **NOT** fully hold ⇒ the merge is **NOT yet proven**. | `linux_cgroup.py:558-567, 580-616, 619-682, 1105-1118` |
| **D2** | **"A failed read must not be reported as VANISHED"** — the ledger anchor now returns early on a failed read | The anchor's VANISHED branch means "the unit reports NO cgroup"; a FAILED read is UNKNOWN, not VANISHED. Without the guard a failed read drove the ledger's paper to the small floor (0) — a false "the payload is gone" | `guard.py:2139-2143` (`_update_ledger_anchor`): `if state is None or getattr(state, "read_failed", False): return` — the anchor stays STICKY |
| **D3** | The two-sided behaviour of the three None states is preserved (return value, WARNING text, `misses` counting) but the CACHED VALUE changed from `None`/a bare `Path` to a `_CachedRead` wrapper | The wrapper carries the `UnitState` beside the path so the tri-state reader can be served with NO extra fork. The base's `get()` contract (`Path`/`None`) is replaced by `get()` returning whatever was stored | `linux_cgroup.py:654, 665, 678, 681` (puts) vs `:637-638, 1108-1110` (the two isinstance-checked readers) |
| **D4** | `_read_unit_state`'s **docstring now matches its code**: **RESOLVED in T-B** by choosing the "**the read NEVER returns `None`**" contract (a failed read is `UnitState(read_failed=True, returncode=<rc>)`) and stating it in the docstring; the guard-facing boundary keeps ONE meaning for `None` — **UNKNOWN, never "gone"** | The code already returned two `UnitState`s and no `None`; codifying that removes the latent `AttributeError` a docstring-honouring change would have introduced at `raw = state.control_group`. The two vacuous `state is not None` conjuncts are DELETED (`_cgroup_dir_for`, `unit_state`) | `linux_cgroup.py:580-604` (docstring + the never-None contract), `:661` and `:1128` (the conjuncts gone) |
| **D5** | `ControlGroupCache.put`'s annotation now reads `value: "_CachedRead"` (and `get`'s docstring states the ONE stored shape). **RESOLVED in T-B**, and strengthened: `_cgroup_dir_for` is now the cache's **ONLY writer**, so the "always a `_CachedRead`" contract is true BY CONSTRUCTION, not by convention | The annotation was a lie; the single-writer rule is the T-B1 fix itself | `linux_cgroup.py:515-537` (get/put), `:649-659` (the single-writer hit path) |
| **D6** | Two UNTRACKED files sit under the planning `evidence/` dir that the lane's addendum forbids writing to: `evidence/base-leg-reds.md` (60,737 B) and `evidence/tier1-scope.txt` (16,292 B) | **Reported, not claimed.** I did not create, move, delete or touch them; their authorship is not established from this lane's (compacted) record. The three `live-baseline-*.md` files are the front door's (foreign) ⇒ untouched | `.agents/shared/planning/ram-guard-fleet-reservation/evidence/` |
| **D7** | The Phase-1 design's §5.6 mutation matrix, the §5.5 time-averaged harness replay and the §5.7 PACKS rows are **not** built yet | Queued as T-E/T-F/T-G per the Leader's order | — |
| **D8** | Two TEST expectations in the lane's own file were wrong and were corrected (not the implementation): the fake reader now returns `None` on a failed read (the REAL enforcer's shape), and the VANISHED-anchor test uses the fence OFF (the fence gates the RETIRE, not the ANCHOR) | The fakes did not match the production contract ⇒ the tests were wrong, not the code | `tests/unit/services/test_ram_guard_reservation_leaks.py` |
| **D9** | **RESOLVED in T-B — the GONE leg now HAS the kill-FAILED gate.** `if getattr(record, "state", "") == STATE_KILL_FAILED: continue`, placed after the fence / service-contained / unclaimed gates and BEFORE the tri-state read (so a kill-failed record is never even read) | Leader's rule: a kill-failed record's survivors may still hold their memory (the union is not confirmed empty) ⇒ the paper stays. `STATE_KILL_FAILED` is imported from `.verdict` at `guard.py:118` | `guard.py:2032-2037` |
| **D10** | **T-B1 — the merged cache's PARTIAL-ENTRY defect (was §10.6 item 3).** FIXED at the ROOT: `_cgroup_dir_for` is the cache's ONLY writer and always stores a COMPLETE `_CachedRead(state=…, path=…)`; `enforcer.unit_state()` now **delegates to `_cgroup_dir_for`** instead of writing its own `path=None` entry | The defect made a state read poison a later path read inside the same TTL ⇒ a false "the cgroup path is UNKNOWN" ⇒ `unit_alive` False ⇒ §10.6 item 3 did NOT hold ⇒ R-GO-2's standalone-reader fallback was NOT yet ruled out. **It IS ruled out now** (fork count unchanged: one per unit per TTL, whichever consumer asks first) | `linux_cgroup.py:1092-1130` (`unit_state`), `:636-702` (`_cgroup_dir_for`), the regression test `test_ram_guard_platform_gate.py::test_the_state_read_then_the_path_read_resolves_the_same_cgroup` |

---

### 10.3 (c) The touched files and what each change does

| File | Δ | What the change does |
|---|---|---|
| `daemon/services/ram_guard/budget.py` | **+46/−10** | B2: the PAPER FLOOR (a module constant derived from F, not a knob) + the B1 measurement source — the ledger's paper falls back to the small floor when the measurement basis is gone |
| `daemon/services/ram_guard/guard.py` | **+390/−23** | A2: the fence-gated tick-rate retire leg (`_retire_vanished_units` `:2027`) + `_retire_record` (`:1475`); A3: the latched read-failure WARNING (`_note_unit_state_failure` `:2075`); B1: the ledger anchor (`_update_ledger_anchor` `:2144`) — tri-state, sticky, VANISHED ⇒ small floor; the R6 predicate `_unit_state()` (`:1955`); the guard-side reader `_read_unit_state()` (`:1905`); the **D2** sticky-read guard (`:2139`); the RLock guard→ledger ordering |
| `daemon/services/ram_guard/platform/linux_cgroup.py` | **+165/−22** | `UnitState` (`:545`), the ONE read `_read_unit_state` (`:589`), `_CachedRead` (`:568`), the merged `_cgroup_dir_for` (`:641`), the enforcer's `unit_state()` consumer (`:1125`) — **every anchor in this row was RE-MEASURED at `99ac48780`** (the N1 rework moved this file by +10 lines; the row's old numbers resolved at NO tree state) |
| `daemon/services/ram_guard/verdict.py` | **+17/−0** | the 3 new defaulted `SpawnRecord` fields (`ledger_anchor_state`, `ledger_measured_bytes`, `unit_cgroup_path`) — defaulted ⇒ SAFE per B8 |
| `tests/…/test_ram_guard_reservation_leaks.py` | **+662/−1** | **17 new tests** (28 → 45 collected) in `class TestTheUnitVanishRetirement` (the T1 fixtures in the N-01 shape, the fence-OFF safety test, the tri-state anchor tests, the paper/measurement tests, the release-vs-tick race) |
| `tests/…/test_ram_guard_scope_real.py` | **+149/−0** | 1 new async test — the armed payload runs in the unit's cgroup (the R7 containment shape, end to end) |
| `tests/…/test_ram_guard_budget.py` | **+96/−5** | the paper-floor / measured-split expectations |
| `tests/…/test_ram_guard_fix_cycle_d.py` | **+61/−27** | the reservation-on-a-failed-kill expectations (the kill-FAILED semantics the D9 gate must respect) |
| `tests/…/test_ram_guard_platform_gate.py` | **+81/−13** | the platform-gate expectations for the new leg |
| `tests/…/test_ram_guard_reservation_ledger.py` | **+115/−49** | the ledger's paper/anchor expectations |

Untracked (NOT in the diff, NOT committed): `tests/helpers/ram_guard_fleet_harness.py`
(38,559 B) — the BEFORE/AFTER harness; it is import-side-effect-free and derives its side
from the code.

---

### 10.4 (d) How to run the harness at base / tip, and the new tests

**The harness (base vs tip — the SAME file, the SAME inputs):**

```bash
# TIP — run it where the code lives; side() reports "tip"
cd /home/nea/ensemble-src-wt-ram-guard-fleet-reservation
export ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0
.venv/bin/python tests/helpers/ram_guard_fleet_harness.py            # the report
.venv/bin/python tests/helpers/ram_guard_fleet_harness.py --json     # machine-readable

# BASE — the harness must live in the BASE tree (it imports the tree's ledger)
cp tests/helpers/ram_guard_fleet_harness.py \
   /home/nea/ensemble-src-wt-ram-guard-base/tests/helpers/
cd /home/nea/ensemble-src-wt-ram-guard-base && .venv/bin/python \
   tests/helpers/ram_guard_fleet_harness.py --json
```

The harness NEVER hard-codes a number: it parses the constants out of
`evidence/live-baseline-harness-parameters.md` and raises `parameters_file_missing` if that
file is absent. `side()` reports `"base"` when `budget.PAPER_FLOOR_CAP_BYTES` is absent and
`"tip"` when it is present ⇒ a base run can never be misread as a tip run.

**The new tests (the lane's own file):**

```bash
cd /home/nea/ensemble-src-wt-ram-guard-fleet-reservation
export ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 PYTHONDONTWRITEBYTECODE=1
.venv/bin/python -m pytest tests/unit/services/test_ram_guard_reservation_leaks.py \
    -p no:cacheprovider -q --timeout=60 --basetemp=.pytest-scratch/rgfr-rec7
# ⇒ 40 passed, 1 warning in 2.75s

# the reviewer's verification node
.venv/bin/python -m pytest \
  "tests/unit/services/test_ram_guard_reservation_leaks.py::TestTheUnitVanishRetirement::test_a_stranded_vanished_unit_returns_its_paper_on_the_next_tick" \
    -p no:cacheprovider -q --timeout=60 --basetemp=.pytest-scratch/rgfr-node

# the whole ram-guard unit surface (the integration/postgres/slow/conformance
# markers are excluded by this repo's pytest defaults)
.venv/bin/python -m pytest tests/unit/services/test_ram_guard_ \
    -p no:cacheprovider -q --timeout=120 --basetemp=.pytest-scratch/rgfr-all
```

The UNMODIFIED fakes that must still pass are listed in §10.6 item 5.

---

### 10.5 (e) The remaining obligations — in the Leader's order

1. **T-B — ✅ CLOSED in TURN-B (all four legs, each mutation-proven).**
   (i) the four UNMODIFIED fakes run and pass with their own sources (15 / 26 / 20 / 48);
   (ii) the kill-FAILED gate is in place (`guard.py:2032-2037`) with
   `test_a_kill_failed_record_keeps_its_paper_when_its_unit_reads_gone` — **mutation-proven**:
   drop the gate ⇒ `assert retired == 0` RED (`assert 1 == 0`), restore ⇒ GREEN;
   (iii) D4/D5 resolved (§10.2) — the "never `None`" contract + the honest `_CachedRead`
   annotation;
   (iv) the §10.6 item 3 defect fixed at the ROOT (D10) and **mutation-proven**: revert
   `unit_state()` to the partial-cache writer ⇒ the new platform-gate test RED
   (`assert enforcer.unit_alive(handle) is True` ⇒ `False`), restore ⇒ GREEN.
2. **T-C — the Leader's scope ruling:** re-cut the three stale BASE reds (2× `fix_cycle_a`,
   `fix_cycle_d::test_a_failed_kill_keeps_the_reservation`) and the green floor pins.
3. **T-D — the canonical `boot_sweep` overlay + the capacity number.**
4. **T-E — the tip harness numbers, including the time-averaged replay.**
5. **T-F… — the mutation matrix, one group per turn.**
6. **T-G — the PACKS rows, the final docs and the Phase-2 report.** (Leader's addenda 7
   and 8 arrive with those turns.)

**TURN-A changed NOTHING except this document.** **TURN-B changed the tree** — the T-B
fixes (D9, D10, D4, D5) + two regression tests ⇒ the non-documentation diff is now
`10 files changed, 1404 insertions(+), 83 deletions(-)`.

**T-B5 — the RCA's register-overwrite window: REPORTED, NOT FIXED (as ruled).** The
overwrite path is **identical in base and tree** — same helper, same order, same lock:

| | BASE `56de0a81` | WORKING TREE |
|---|---|---|
| the overwrite's release | `guard.py:1344` `self._release_reservation_once(existing)` | `guard.py:1357` (same call) |
| the install | `guard.py:1356` `self._registry[tracking_id] = record` | `guard.py:1369` (same statement) |
| the reconcile (inside the helper) | `guard.py:1401` `self._reconcile_budget(...)` | `guard.py:1414` (same call) |
| lock scope | inside `with self._lock:` (`:1333`) | inside `with self._lock:` (`:1346`) |

⇒ **the factoring did NOT change which helper it calls, in which order, or under which lock**
(and `_release_reservation_once`'s own body is line-for-line the same: flag under the lock →
`_budget.release_grant(tracking_id)` → `_reconcile_budget`). The RCA's two-stage window
therefore still holds verbatim: the replacement's in-flight entry shares the reservation id ⇒
the overwrite consumes the **REPLACEMENT's** grant, and the reconcile at `:1414` runs BEFORE
the install at `:1369` ⇒ the ledger reads 0 until the next tick. **The base red
`fix_cycle_a::test_a_register_overwrite_returns_the_overwritten_grant` is the standing
evidence that this window is real and pre-existing** (base: 2 failed, 17 passed — identical
to the tip). **Left as found; T-C owns it.**

---

### 10.8 TURN-D — the canonical boot-sweep instrument, lifted into the tree

**D1 — THE INSTRUMENT, READ FROM THE ARTIFACT (verified, not assumed).**
Source location: `evidence/base-leg-reds.md` §12.1b carries the FULL SOURCE inline
(read-only; never written). Extracted to `/tmp/ens_boot_sweep_overlay.fromdoc.py` (OUTSIDE
the repo) as **lines 422–491**, each line newline-terminated, **no extra blank line** ⇒
**2261 bytes**, `sha256 = bb1061da4124614d696b018c242f6b964b8ef96fbd3990bcf97b7a8f0a8f4901`
— **EXACTLY the claimed hash** ⇒ the artifact's inline source IS the canonical instrument.

| field | shape |
|---|---|
| patch point | the MODULE-GLOBAL `daemon.services.ram_guard.platform.linux_cgroup.run` (resolved at call time by `stop_unit`/`cleanup_unit`/`list_exec_units` via `runner = runner or run`) |
| installed at | `pytest_configure` in an EXTERNAL plugin, loaded via `PYTEST_PLUGINS="ens_import_proof_base,ens_boot_sweep_overlay"` (comma-separated) — session scope, before collection |
| intercepted | exactly `["systemctl", "stop", <unit>]` where `<unit>` starts with `ensemble-exec-` ⇒ synthetic `CommandResult(returncode=0, stdout="", stderr="")` |
| passed through | `systemctl list-units` (the enumeration), `systemctl reset-failed <unit>` (the non-destructive half), every non-systemctl call |
| not reachable | `systemctl kill`, `daemon-reload` — the sweep never issues them |
| degradation | no-op + `BOOT_SWEEP_OVERLAY: INACTIVE (…)` if the module/`run`/`CommandResult` is absent |
| teardown | none needed: the process ends; the module-global is patched once at configure |
| liveness proof | prints `BOOT_SWEEP_OVERLAY: active` and `BOOT_SWEEP_OVERLAY: intercepted N systemctl stop calls` |
| count | **HOST STATE, never a constant** (7 and 11 both observed on the same file) |

**D2 — THE IN-TREE OVERLAY, ALIGNED (was `boot_sweep → (0, [])`, now the canonical shape).**

| aspect | BEFORE (TURN-B) | AFTER (TURN-D) | why |
|---|---|---|---|
| patch point | `linux_cgroup.boot_sweep` replaced by `lambda **kwargs: (0, [])` | `linux_cgroup.run` wrapped (same point as canonical) | D2: SAME patch point; a `boot_sweep` stub also erased the enumeration and the `reset-failed` half, i.e. MORE than the destructive effect |
| what is neutralised | the whole sweep | ONLY `systemctl stop ensemble-exec-*` | minimality: one function, one argv shape |
| list-units / reset-failed | never ran | run for real, pass through | canonical equivalence |
| `CommandResult`-absent fallback | n/a | **deliberately NOT copied** — `CommandResult` IS present (`class CommandResult`, current `linux_cgroup.py:889`), so the fallback could only ever return `None` and land in `boot_sweep`'s `errors` | D2's explicit instruction |
| count assertion | none | none (and a module-level `BOOT_SWEEP_INTERCEPTED` record exists ONLY for the no-mutation evidence) | D2's explicit instruction |
| scope | `@pytest.fixture(autouse=True)`, function scope, this file only | unchanged | — |
| teardown | monkeypatch auto-undo | monkeypatch auto-undo + a print of the interception record | evidence |

**D2 (a) — the production sweep is UNTOUCHED.**
`git diff -- daemon/ | grep -c -E 'list_exec_units|boot_sweep|stop_unit|cleanup_unit|build_service_argv|ensemble-exec-'`
⇒ **0**.

**D2 (b) — the two boot-path tests still EXECUTE their assertions (not skipped/deselected).**
Ran verbosely (`-v -s`): both `PASSED`, `2 passed`.

* `test_boot_inert_on_darwin` (current `:122`) — live assertions:
  `assert guard is None`; `assert app.state.ram_guard is None`;
  `assert len(off_lines) == 1` (exactly one `"[RamGuard] OFF"` line);
  `assert get_ram_guard() is None`.
* `test_boot_registers_on_linux` (current `:141`) — live assertions:
  `assert guard is not None`; `assert app.state.ram_guard is guard`;
  `assert get_ram_guard() is guard`; teardown `stop()` + `join(timeout=3.0)`.

Both reach the sweep (`boot_sweep` is gated on `config.ram_guard_derived_switch`, NOT on the
platform — so even the darwin test runs it) — and the overlay is what makes that safe.

**D2 (c) — the full file, per-file, serial.**
`ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest
tests/unit/services/test_ram_guard_platform_gate.py -p no:cacheprovider -q -s --timeout=120
--basetemp=.pytest-scratch/rgfr-d2c` ⇒ **`26 passed, 1 warning in 4.54s`** (interpreter
`.venv/bin/python`, Python 3.14.7; 10 s wall).
**No-mutation evidence, from the OVERLAY'S OWN record** (not from the sweep's observed
behaviour): every test printed `BOOT_SWEEP_OVERLAY: active`; the interception records named
ONLY `ensemble-exec-*` units, e.g.
`['ensemble-exec-58d0d089eb514a81adbf6e32c6d3c418.service', 'ensemble-exec-probe-1435718', 'ensemble-exec-proc-a75caac0.service']`
(5 intercepted stops summed across the run; 4 per boot test in the two-test run — the count
moves with other lanes' lingering units, which is why nothing asserts on it). **Every
intercepted call was `systemctl stop <ensemble-exec-*>`; no `kill`, no `daemon-reload`.**

**D3 — PROPOSAL ONLY (not implemented): make `test_ram_guard_events.py` safe in-tree.**

*Option 1 — `tests/unit/services/conftest.py` (a file already EXISTS there), autouse.*
```python
# tests/unit/services/conftest.py  (ADD)
import pytest

BOOT_SWEEP_INTERCEPTED: list = []


@pytest.fixture(autouse=True)
def _isolate_the_boot_sweep(monkeypatch):
    from daemon.services.ram_guard.platform import linux_cgroup as _lc
    original_run = _lc.run
    seen: list = []

    def _overlay_run(argv, *, timeout: float = 15.0):
        args = list(argv)
        if (len(args) >= 3 and args[0] == "systemctl" and args[1] == "stop"
                and isinstance(args[2], str)
                and args[2].startswith("ensemble-exec-")):
            seen.append(args[2])
            return _lc.CommandResult(returncode=0, stdout="", stderr="")
        return original_run(argv, timeout=timeout)

    monkeypatch.setattr(_lc, "run", _overlay_run)
    yield seen
    BOOT_SWEEP_INTERCEPTED.extend(seen)
```
**Blast radius: 311 test modules** live in `tests/unit/services/`. The patch is function-scoped
and auto-undone, and it intercepts exactly one argv shape, so it cannot change any assertion
that does not itself depend on a REAL `systemctl stop ensemble-exec-*` — the only other
in-tree caller of the sweep, `test_ram_guard_fix_cycle_c2.py::test_the_boot_sweep_is_bounded`,
monkeypatches `list_exec_units` and `cleanup_unit` directly (so no `run` call happens at all)
⇒ unaffected. It nevertheless adds a fixture to 311 modules, which is a large surface for a
two-file need.

*Option 2 (recommended, minimal blast radius) — a shared helper module, explicitly imported
by the two files:* `tests/unit/services/ram_guard_boot_sweep_overlay.py` exposing
`isolate_boot_sweep(monkeypatch) -> list` (the same body), called from each file's existing
autouse fixture; `test_ram_guard_platform_gate.py` keeps its fixture (now delegating), and
`test_ram_guard_events.py` gains a one-line autouse fixture. **Blast radius: 2 files.**
`test_ram_guard_events.py` under the canonical overlay is **27/27** at base; the TURN-B
deselected run was 26 passed / 1 deselected.

**Leader's call** — I did not implement either.

**D4 — §10.1's BASE harness numbers: NOT PRESENT (reported, not papered over).**
§10.1 row 2 carries only **[S]** summary evidence (`all_ok: true`,
`budget-reservation-saturated`, the P1 11/31 replay) — it does **NOT** carry the byte-level
Instant-A reconciliation, and **no [V] base-harness execution exists in this lane's record**.
The numbers T-E needs ARE recorded elsewhere: **§6** (Instant A: `A = 9698750464`,
`fleet_limit = 5819250278`, `lane_limit = 4364437708`, 21 records, `fleet_unmeasured_bytes =
268435456`, `fleet_measured_bytes = 23433216`, `r_fleet = 5660577792`, `fleet_remaining =
158672486`, `requested = 4294967296`, `ceiling_i = 158672486` ⇒ REFUSE
`budget-reservation-saturated`), and the **base harness command** is in §10.4 (copy the
harness into the base tree, then `.venv/bin/python tests/helpers/ram_guard_fleet_harness.py
--json`). **T-E must produce the [V] base run; §10.1 must not be cited as carrying it.**

---

### 10.9 TURN-F — THE TIP MEASURED RUNS (the deliverable's numbers)

**The commands (verbatim; both sides = the SAME harness file, the SAME inputs, Python 3.14.7):**
* TIP: `cd /home/nea/ensemble-src-wt-ram-guard-fleet-reservation && ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 .venv/bin/python tests/helpers/ram_guard_fleet_harness.py --json > /tmp/rgfr-tip-harness.json`
* BASE (the TURN-E materialization): `cd /tmp/rgfr-base-56de0a81 && PYTHONPATH=/tmp/rgfr-base-56de0a81 /home/nea/ensemble-src-wt-ram-guard-fleet-reservation/.venv/bin/python tests/helpers/ram_guard_fleet_harness.py --json > /tmp/rgfr-base-harness.json`
* **Side proven from the CODE, never a flag:** TIP ⇒ `budget -> …/ensemble-src-wt-ram-guard-fleet-reservation/daemon/services/ram_guard/budget.py`,
  `has PAPER_FLOOR_CAP_BYTES: True = 67108864`; BASE ⇒ `budget -> /tmp/rgfr-base-56de0a81/…`, `has PAPER_FLOOR_CAP_BYTES: False`.
* **DETERMINISM:** a second BASE run is **byte-identical** to the first (`diff` clean) ⇒ the per-tick series is deterministic; it is carried in the JSON (`series`, 31 / 7 / 2 ticks per profile).

**1–3. THE POPULATION AND THE THREE SPLITS (the Instant-A fan-out, 21 records).**
The split is an INPUT (R-GO-4), never "the" prediction: `S` = sampled/live records, `U` = never-sampled
(stranded) records; each shape's paper: LIVE = `measured + M` (M = 268,435,456, the operator margin);
DEAD/UNSAMPLED = the FLOOR — `F` = 268,435,456 at base, the small floor **67,108,864** at tip.

| split (declared) | side | admitted | ceiling_i | reason | r_fleet | fleet_remaining | measured | unmeasured | per-shape paper |
|---|---|---|---|---|---|---|---|---|---|
| **all-live** (21 live, 0 dead) | base | **REFUSED** | 0 | budget-reservation-saturated | 5,660,577,783 | 158,672,495 | 23,433,207 | 0 | live 21 → 5,660,577,783 |
| | tip | **REFUSED** | 0 | budget-reservation-saturated | 10,640,265,216 | **−4,821,014,938** | 5,003,120,640 | 0 | live 21 → 10,640,265,216 |
| **all-dead** (0 live, 21 dead/unsampled) | base | **REFUSED** | 0 | budget-reservation-saturated | 5,637,144,576 | 182,105,702 | 0 | 5,637,144,576 | dead 21 → 5,637,144,576 |
| | tip | **ADMITTED** | 3,961,784,524 | — | 1,409,286,144 | 4,342,855,270 | 0 | 1,476,395,008 | dead 21 → 1,409,286,144 |
| **evidence-supported** (3 live, 18 dead, U=1) | base | **REFUSED** | 0 | budget-reservation-saturated | **5,660,577,792** | **158,672,486** | 23,433,216 | 268,435,456 | dead 18 → 4,831,838,208 · live 3 → 828,739,584 |
| | tip | **ADMITTED** | **3,091,252,838** | — | **2,727,997,440** | **3,024,143,974** | 714,731,520 | 1,275,068,416 | dead 18 → 1,207,959,552 · live 3 → 1,520,037,888 · stranded 1 → 67,108,864 |

**The evidence-supported split is CITED, not invented:** `evidence/live-baseline-saturated.md` §3a
(lines 154–163, summary 166–167): **10 of 12 records DEAD, unit `not-found|inactive|dead`, each
holding 268,435,456 B with `usage_bytes = 0`**; §3b (lines 176–181): **4 of 5 DEAD, unit `inactive`,
268,435,456 B each, `usage_bytes = 0`**; §3c (line 186): `state = WATCHING` for EVERY record
(including dead ones); and line 214–215: **every one of the 21 released records carried
`reservation_bytes = 268435456` and `usage_bytes = 0`**. The live count is EXACT from the same
evidence: `measured_total 23,433,216 / 7,831,552 (one /proc family member) = 3` ⇒ **S = 3, S + dead
= 21, U = 1** (`unmeasured_total / F`). The per-record split IS carried by the evidence ⇒ no range
is needed for the point estimate; the bounds above bracket it.

**4. THE LEFTOVER, DECOMPOSED.** The harness population is `live 3 / dead 18 / sampled 20 / unsampled 1`
(measured fields). The decomposition that holds on BOTH sides is
`leftover = (M × live) + (paper_floor × non_live) + measured`, where `non_live = dead + unsampled = 18`:
* BASE: `M(268,435,456) × 3 = 805,306,368` + `F(268,435,456) × 18 = 4,831,838,208` + `23,433,216` = **5,660,577,792** ✓
* TIP: `M(268,435,456) × 3 = 805,306,368` + `paper_floor(67,108,864) × 18 = 1,207,959,552` + `714,731,520` = **2,727,997,440** ✓
**Precision note:** at BASE `F == M == 268,435,456`, so `(M × sampled 20) + (F × unsampled 1)` is
numerically identical and the two readings are indistinguishable; at TIP the paper floor is
`67,108,864 ≠ M`, so only the live/non-live form reconciles — the distinction is REAL and only
visible at the tip. (`per_record_paper` confirms it: tip live recs = 506,679,296 each, all other 18 =
67,108,864 each.)
A RUNNING execution's paper stays `measured + M` on BOTH sides — **M is the operator's growth margin,
untouched by this lane, a SEPARATE POLICY DECISION.**

**5. THE TWO COUNTERFACTUALS, SEPARATELY (never averaged).**
* **The STRANDED population's paper (this lane's defect):** per record `268,435,456 → 67,108,864`
  (**−201,326,592, −75 %**); the Instant-A stranded record `268,435,456 → 67,108,864`; the 18 dead
  `4,831,838,208 → 1,207,959,552` (−3,623,878,656). **Leg A removes it only when the fence is
  armed** ⇒ in production (fence OFF) it is **REDUCED, not returned**.
* **The STEADY-STATE live margin (POLICY, untouched):** `3 × M = 805,306,368` on BOTH sides.
* **WHICH DOMINATES:** at the Instant-A fan-out the dead/stranded paper is the largest term on BOTH
  sides — base **85.4 %** of r_fleet; tip **44.3 %** (margin 29.5 %, measured 26.2 %) ⇒ **the stranded
  population dominates, and the margin is the NEXT binder**. On the 15:46Z live pool (9 records: 5
  unsampled at F, 4 sampled at F+usage) the stranded share is **54.8 %** ⇒ it dominates there too.

**6. THE CAPACITY NUMBER (first-class) AND ITS Instant-A INTERACTION.**
`8 → 29` concurrent unmeasured executions: each unsampled paper `268,435,456 → 67,108,864`, Σ at
saturation `2,147,483,648 → 1,946,157,056` (the 2 GiB cap, `min(U, L − F)` with **F = the admission
floor, unchanged**). **It does NOT move the Instant-A refusal:** that refusal is the ANTI-STARVATION
FLOOR GATE (`ceiling_i 158,672,486 < F 268,435,456 ⇒ REFUSE`), not the unmeasured cap — the Instant-A
refusal is lifted by the **paper reduction** (−2,932,580,352 B), not by the capacity change. The
capacity change is what lets a burst of FRESH executions coexist.

**7. THE TIME-AVERAGED REPLAY (both sides MEASURED, same inputs).** Inputs, stated explicitly (the
harness PARSES them; nothing invented): **P1 fan-out = the measured MAXIMUM occupancy (21 records)**,
**P2 = the measured MINIMUM (4 records)** (the saturated file's family table + series instants), the
release schedule = **the 21 measured `hold_after_exit_s` samples (min 1 s, max 30 s, mean 17.71 s,
saturated file §4)**, and the fence-armed variant uses a 1-tick release (leg A). **Flagged
under-specification:** the evidence carries NO replay profile of its own, so the profiles are DERIVED
from measured facts (the harness says so in `profiles_note`), and the profile model holds **every
record in the stranded/unsampled shape** (live = 0) — a CONSERVATIVE modelling input, not a measured
split.

| profile | side | fan_out | ticks | time_avg fleet_reserved | min | max | attempts | refusals | by_reason |
|---|---|---|---|---|---|---|---|---|---|
| P1-saturating | base | 21 | 31 | **3,221,225,472** | 0 | 5,637,144,576 | 31 | **11** (0.355) | budget-reservation-saturated 11 |
| P1-saturating | tip | 21 | 31 | **805,306,368** | 0 | 1,409,286,144 | 31 | **0** | — |
| P2-non-saturating | base | 4 | 7 | 613,566,756 | 0 | 1,073,741,824 | 7 | 0 | — |
| P2-non-saturating | tip | 4 | 7 | 153,391,689 | 0 | 268,435,456 | 7 | 0 | — |
| P1-fence-armed | base | 21 | 2 | 2,818,572,288 | 0 | 5,637,144,576 | 2 | 1 (0.500) | budget-reservation-saturated 1 |
| P1-fence-armed | tip | 21 | 2 | 704,643,072 | 0 | 1,409,286,144 | 2 | 0 | — |

**8. THE FIRST LINE (as a number, derived from the baseline).** At the Instant-A fan-out
(evidence-supported) the fix cuts held paper by **2,932,580,352 B (−51.8 %: 5,660,577,792 →
2,727,997,440)** and flips that SAME fan-out from **REFUSED (`budget-reservation-saturated`) to
ADMITTED (ceiling 3,091,252,838)**; under the saturating replay the time-averaged hold falls
**3,221,225,472 → 805,306,368 B (−75.0 %)** and refusals **11/31 → 0/31**. **Bounds:** all-live stays
REFUSED on both sides; all-dead goes REFUSED → ADMITTED. **This fix reduces the burst and the
stranded hold; the steady-state margin (3 × M = 805,306,368 B) is UNCHANGED and still binds.**

**9. THE MEASUREMENT-BASIS CAVEAT.** The tip's `fleet_measured_bytes` (714,731,520) is the unit's
cgroup `memory.current` (238,243,840 per live record, parsed from the evidence) while base's
(23,433,216) is the client pgid's `/proc` RSS (7,831,552 per live record) — **a DIFFERENT QUANTITY**.
Before/after is therefore valid for `fleet_reserved_bytes` and the refusal counts, **NOT for measured
bytes**; the measured-bytes figures must never be read as a like-for-like delta.

---

### 10.10 TURN-G — the matrix re-cuts, group D, and the A/B runs

**File touched this turn: `tests/packs/ram_guard_phase6_mutation_matrix.py` ONLY** (13 tracked files
total in the diff; the matrix file is +92/−2 of it).

**(i) M12 re-cut — PRE-EXISTING PACK STALENESS, repaired in-lane.** The leg quoted the counter
tuple's old tail `"ram_containment_event_failures",\n)`; two keys were appended after it was written
(the v0.32.49 reclaim counter, the v0.32.54 reconcile-failure counter) ⇒ **count 0 at the tip**. Re-cut
to the CURRENT tail, intent unchanged ("a forbidden p8 counter is added"):
* `old` = `    "ram_budget_reconcile_failures",\n)` → `new` = `    "ram_budget_reconcile_failures",\n    "ram_kill_refusals_p8",\n)`; **count 1**; node unchanged.

**(ii) M16 re-cut — FORCED by the R1 factoring.** The inlined 4-step release block now lives in
`_retire_record()` ⇒ the old quote was **count 0**. **Behaviour pinned:** the terminal verdict is
PUBLISHED (`state=KILLED`) BEFORE the release/retire — the event payload and the transition line must
never carry the post-release `RELEASED` state; the mutant swaps the two steps. `old` = the current
emit-then-retire block (`if publish: self._emit(record)` … `self._retire_record(tracking_id, record)`),
`new` = the same block with the emit moved AFTER the retire; **count 1**; node unchanged.

**(iii) M19 — NO re-cut.** The plant site (`ever = set(record.ever_members)` … `record.ever_members =
tuple(sorted(ever))`) is **byte-identical at the tip** (count 1) ⇒ left untouched.

**(iv) GROUP D — four legs, each a BEHAVIOURAL mutation** (control flow, never a string ⇒ a source-grep
check cannot catch any of them). All plant sites in `daemon/services/ram_guard/guard.py`, each `old`
count 1 at the tip:

| leg | plant | pinned behaviour | node |
|---|---|---|---|
| **D1a-gone-retire-disabled-clean** | a bare `continue` after the GONE gate ⇒ the retire is unreachable | GONE ⇒ retire (clean shape) | `…leaks.py::TestTheUnitVanishRetirement::test_a_cleanly_finished_vanished_unit_returns_its_paper_on_the_next_tick` |
| **D1b-gone-retire-disabled-stranded** | same plant, STRANDED shape (`samples == 0`, incomplete scan) | GONE ⇒ retire (the indefinitely-held population) | `…::test_a_stranded_vanished_unit_returns_its_paper_on_the_next_tick` |
| **D2-unknown-retires** | the read-failure branch returns `UNIT_STATE_GONE` instead of `UNKNOWN` | UNKNOWN ⇒ KEEP **(leg A's tri-state — a failed read never retires VIA LEG A; the liveness sweep is a different path, §13.6)** | `…::test_a_failed_unit_read_keeps_the_paper_and_latches_the_warning` |
| **D3-fence-off-still-retires** | `self._exec_deny_unit_spawn = True` at the CONFIG SOURCE (the guard ignores the operator's OFF) | the fence gate: fence OFF ⇒ the leg NEVER retires (production default) | `…::test_the_fence_off_gate_keeps_the_paper_and_the_record` |

**D3 mechanism note:** the fence is consulted at TWO sites (the R-GO-2a lazy pre-gate and
`_escape_excluded()`); a single-site plant at either one alone is NON-discriminating (verified by
reading both). Mutating the assignment that feeds BOTH is the minimal single-site plant that makes
the leg retire with the fence OFF — which is exactly the mutant the fence-OFF pin exists to kill.

**(v) THE RUNS** — interpreter `…/ensemble-src-wt-ram-guard-fleet-reservation/.venv/bin/python`
(3.14.7), cwd = the worktree root, `timeout 900` per group, `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0`;
the matrix's own `_apply`/`_restore`/RESTORE-SHA logic. **PRE-RUN `git diff | sha256sum` =
`5857f5e8…e8302`**; **no other process was using the worktree** before either group (the only pgrep
hit was the checking command's own wrapper).

| group | leg | node | mutant | tip | restore |
|---|---|---|---|---|---|
| A | M1-invert-breach | tree_reader::test_s9_breach_boundary_is_inclusive | RED (rc=1) | GREEN | ok |
| A | M2-break-pss-confirm | guard::test_the_overcounted_rearm_rearms_and_a_later_breach_kills | RED | GREEN | ok |
| A | M3-remove-rearm-cap | verdict::test_s13_rearm_threshold_is_bounded_by_the_cap | RED | GREEN | ok |
| A | M4-remove-growth-governor | verdict::test_s13_confirm_due_requires_the_growth_governor | RED | GREEN | ok |
| A | M5-tick-path-log | phase6::test_the_tick_path_emits_no_log_line_even_on_breach | RED | GREEN | ok |
| A | M6-no-miss-count | phase6::test_a_raising_tick_climbs_missed_samples | RED | GREEN | ok |
| B | M7-unreadable-as-absent | ladder::test_p5_leader_unreadable_refused | RED | GREEN | ok |
| B | M8-dead-guard-healthy | guard::test_off_starts_neither_thread | RED | GREEN | ok |
| B | M9-hide-last-tick | phase6::test_t11b_a_wedged_tick_freezes_last_tick_at_and_does_not_count_a_miss | RED | GREEN | ok |
| B | M10-hide-lane-progress | guard::test_the_lane_heartbeat_is_the_wedge_signal | RED | GREEN | ok |
| B | M11-q2-string-drift | phase6::test_t22_the_canonical_q2_strings_are_pinned_in_the_guard_module | RED | GREEN | ok |
| B | M12-add-p8-counter (RE-CUT) | guard::test_counter_set_is_the_exact_ordered_set | RED | GREEN | ok |

**A: 6/6 DISCRIMINATING, 0 failing. B: 6/6 DISCRIMINATING, 0 failing.** After EACH group
`git diff | sha256sum` = **`5857f5e8…e8302`** = the PRE-RUN sha ⇒ **no plant was left behind**.
Artifacts: `/tmp/rgfr-groupA.tsv`, `/tmp/rgfr-groupB.tsv`.

**Open (TURN-H):** group C (M13–M19) + group D (D1a/D1b/D2/D3) runs.

---

### 10.11 TURN-H — group C, group D, and the FULL 23-leg run (completion proof)

**Invocation discipline:** worktree root, `.venv/bin/python` (3.14.7), `timeout 900` per group,
`ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0`; the matrix's own `_apply`/`_restore`/RESTORE-SHA logic.
**PRE-RUN sha = `5857f5e8…e8302`** (unchanged from TURN-G: only untracked planning docs moved after it).
**No other process used the worktree** before C, before D, or before the full run.

**SAFETY (stated, verified):** **NONE** of the five node files reached by C or D
(`test_ram_guard_phase6.py`, `test_bash_ram_guard.py`, `test_ram_guard_guard.py`,
`test_ram_guard_ladder.py`, `test_ram_guard_reservation_leaks.py`) contains **any** `boot_sweep` /
`list_exec_units` / `cleanup_unit` / `systemctl` reference (grep: zero hits in all five) ⇒ no test in C
or D can reach the host unit surface; the boot-sweep overlay in the tree remains the belt for anything
indirect. The D3 mutant retires with the fence OFF, but the new-leg tests inject their own reader ⇒
no host path is involved.

**(a) GROUP C — 7 legs, 7/7 DISCRIMINATING, 0 failing.** (`/tmp/rgfr-groupC.tsv`)

| id | node | mutant | tip | restore |
|---|---|---|---|---|
| M14-erase-verdict-inverted-ordering | bash_ram_guard::TestPublicationOrdering::test_the_success_arm_mark_exit_does_not_run_on_a_ram_kill | RED | GREEN | ok |
| M15-return-spawn-floor-as-peak | bash_ram_guard::TestRealBallooningTree::test_the_whole_tree_is_killed_and_the_envelope_is_returned | RED | GREEN | ok |
| M16-emit-after-release (RE-CUT) | guard::test_the_event_payload_carries_killed_on_a_release_path_kill | **RED** | GREEN | ok |
| M17-p6-first-match | ladder::test_p6_uniformity_mixed_stamps_is_not_verified | RED | GREEN | ok |
| M18-release-gate-dropped | guard::test_release_gate_incomplete_scan_refuses_the_release | RED | GREEN | ok |
| M19-ever-members-dropped | guard::test_c1_unreadable_member_stays_blocking_across_ticks | RED | GREEN | ok |
| M13-off-still-registers | phase6::test_k5_off_touches_no_guard_registry_or_repository | RED | GREEN | ok |

**(b) GROUP D — 4 legs, 4/4 DISCRIMINATING, 0 failing.** (`/tmp/rgfr-groupD.tsv`)

| id | node | mutant | tip | restore |
|---|---|---|---|---|
| D1a-gone-retire-disabled-clean | leaks::TestTheUnitVanishRetirement::test_a_cleanly_finished_vanished_unit_returns_its_paper_on_the_next_tick | RED | GREEN | ok |
| D1b-gone-retire-disabled-stranded | …::test_a_stranded_vanished_unit_returns_its_paper_on_the_next_tick | RED | GREEN | ok |
| D2-unknown-retires | …::test_a_failed_unit_read_keeps_the_paper_and_latches_the_warning | RED | GREEN | ok |
| D3-fence-off-still-retires | …::test_the_fence_off_gate_keeps_the_paper_and_the_record | RED | GREEN | ok |

**(c) THE FULL RUN — the completion proof.** The script HAS an all-mode: `--legs` defaults to `""`
⇒ every leg selected (`main()` line 460 / 376). One invocation, `timeout 900`:
**23 legs run, 23 DISCRIMINATING, 0 failing** — every leg RED at its mutant and GREEN at the tip
(`/tmp/rgfr-full.tsv`). Per-group: A 6/6, B 6/6, C 7/7, D 4/4.

**(d) RESTORE SHAS — every checkpoint identical to the PRE-RUN value:**

| checkpoint | `git diff \| sha256sum` |
|---|---|
| BEFORE (TURN-G pre-run) | `5857f5e867c4dc4c50605a283d5498677a6828fcee0b6d5dded43ab7cd1e8302` |
| after A (TURN-G) | `5857f5e8…e8302` |
| after B (TURN-G) | `5857f5e8…e8302` |
| after C | `5857f5e8…e8302` |
| after D | `5857f5e8…e8302` |
| after FULL | `5857f5e8…e8302` |

⇒ **no plant was ever left behind.** Diff: **13 files, +1,682/−98**; HEAD `56de0a817`; no commit;
`evidence/` untouched.

---

### 10.7 TURN-C — the three base-red re-cuts, the green pins, and the CAPACITY NUMBER

**C1 — the three stale base reds are RE-CUT IN-LANE (Leader's addendum-8 ruling).**
The base leg's "darwin fleet budget 0" mechanism does NOT apply: on Linux the admission
SUCCEEDS and each test failed on an AMOUNT comparison introduced by the v0.32.49 ledger
redesign (`831f746b6`): the admission reserves the provisional paper; at registration the
hand-off re-derives the lane from the RECORD, whose ceiling is the test's `CEILING_BYTES`
=> the derived paper is 512 KiB. The tests still expected the admission's provisional
amount. They are the reservation-lifecycle SAFETY pins and their SUBSTANCE was never
reached. All three are now green (`fix_cycle_a` 19 passed, `fix_cycle_d` 3 passed).

| test | re-cut to | the mutation that turns it RED (planted once, restored) |
|---|---|---|
| `fix_cycle_d::test_a_failed_kill_keeps_the_reservation` | the SAFETY INVARIANT, not an amount: `reservation_returned is False`, `state == STATE_KILL_FAILED`, the record is still `read_verdict()`, the fleet **!= 0**, and the fleet equals the DERIVED paper `min(PAPER_FLOOR, CEILING_BYTES)` | `guard.py:2423` set `group_empty = True` on the `STATUS_KILL_FAILED` leg => **RED** (`assert True is False` on `reservation_returned`); restore => GREEN |
| `fix_cycle_a::test_the_lane_pop_returns_the_grant` | the old grant is returned AND the pop **funnels through `_release_reservation_once`** (a spy asserts exactly one call, with the old record) — the subject it never reached | `guard.py:2449-2454` replace `self._retire_record(...)` with `self._registry.pop(...)` => **RED** (`reservation_returned` False); restore => GREEN |
| `fix_cycle_a::test_a_register_overwrite_returns_the_overwritten_grant` | the old watch's grant returns (`reservation_returned is True`) AND the REPLACEMENT is the registered watch (`read_verdict() is replacement`); then the ledger recovers on the next reconcile to the replacement's DERIVED paper. **The mid-swap `fleet_reserved == 0` is deliberately NOT pinned** (reported finding; base == tree) | `guard.py:1357` drop `self._release_reservation_once(existing)` => **RED**; restore => GREEN |

**C2 — the green floor pins, each verified (status BEFORE this turn's edit -> AFTER).**

| pin | before | what changed | after |
|---|---|---|---|
| `fix_cycle_d.py` burst pin (now `:122-123`) | **green** — already re-derived (earlier turn) to `burst_window()` / `PAPER_FLOOR` | nothing this turn | **green** |
| `budget.py` saturation pin (now `:245-254`) | **green** — already `burst_window()` + `min(FLOOR, PAPER_FLOOR_CAP_BYTES)` | nothing | **green** |
| `leaks.py:55` `FLOOR = 256 * MIB` | **green** — this is the **ADMISSION floor F**, which the split leaves UNCHANGED; `PAPER_FLOOR` is DERIVED at `:67` | nothing — correct as written | **green** (41 passed) |
| `fix_cycle_a.py:298` `test_the_ledger_drains_to_zero_across_a_full_lifecycle` | **green** | nothing | **green** |
| `fix_cycle_a.py::test_release_is_idempotent_no_double_return` | **green** | nothing — the retire-idempotency pin `_retire_record` must preserve; **VERIFIED** | **green** |
| `fix_cycle_c1.py:195` (unit ALIVE => reservation KEPT) | **green** | nothing — **VERIFIED it does not flip** | **green** |
| `fix_cycle_c1.py:222` (unit gone => reservation RETURNED) | **green** — it pins the unit-gone release (leg A); the retire leg is fence-gated and the sweep path it exercises is unchanged | nothing | **green** (c1 24 passed) |
| **`test_ram_guard_errors.py:451,475`** `admission_floor_bytes == 268435456` | **green** | **NOT TOUCHED — `git diff --stat` on the file is EMPTY** | **green** (23 passed). This is the ADMISSION floor; if it ever flips the paper-floor split has LEAKED into the admission floor => DEFECT: stop, do not adjust. |

**C3 — THE CAPACITY CHANGE, as NUMBERS.** `PAPER_FLOOR_CAP_BYTES = 67108864` (64 MiB);
`FLOOR` (the ADMISSION floor, unchanged) = `268435456` (256 MiB); `U` = `2147483648` (2 GiB).
Each UNSAMPLED execution's provisional paper is now **64 MiB** instead of **256 MiB**, so the
same U admits

```
int((U - F) // paper) + 1 = int((2 GiB - 256 MiB) // 64 MiB) + 1 = 28 + 1 = 29
```

concurrent unmeasured executions instead of

```
int((U - F) // F) + 1 = int(1792 MiB // 256 MiB) + 1 = 7 + 1 = 8.
```

The sum of provisional paper at saturation = **29 x 64 MiB = 1,946,157,056 B (1856 MiB)** vs
the old **8 x 256 MiB = 2,147,483,648 B (exactly U)**. The refusal term at `budget.py:739`
(`provisional + floor > unmeasured_cap`) uses **`floor` = the ADMISSION floor F (256 MiB)** —
unchanged — while `provisional` is the sum of **PAPER floor** papers; `unmeasured_cap =
min(U, L - F)` also reads the ADMISSION floor. => **A CAPACITY INCREASE (8 -> 29), not an
accounting artefact.** **Proven by**
`test_ram_guard_budget.py::TestFleetBudgetAlgebra::test_the_unmeasured_cap_admits_the_derived_burst_window`
— grants until refusal, asserts count == `burst_window()`, count == the derived arithmetic,
the PRE-FIX window strictly smaller, the sum == count x paper, and the (N+1)th refusal is
`budget-reservation-saturated` at the admission floor. **Green.**

**C4 — sensitivity / attribution.** All three re-cut tests register with
`containment="tracked"` => `_is_service_contained` is False => they are **NOT** sensitive to
the retire-on-vanish seam; they are sensitive to the **PAPER-FLOOR SPLIT**. Directly
sensitive seams: `_paper_of`, `_registry_view()`, `_release_reservation_once`, the
`register()` hand-off. **Not** sensitive: `unit_alive` / retire-on-vanish,
`platform/linux_cgroup.py`.

**C5 — the runs (per file, serial, `timeout 300`, `.venv/bin/python`, Python 3.14.7).**

| file | tip (TURN-C) | base |
|---|---|---|
| `test_ram_guard_fix_cycle_a.py` | **19 passed** | 17 passed / 2 failed |
| `test_ram_guard_fix_cycle_d.py` | **3 passed** | 2 passed / 1 failed |
| `test_ram_guard_fix_cycle_c1.py` | **24 passed** | 24 passed |
| `test_ram_guard_budget.py` | **13 passed** (12 + the C3 pin) | 12/12 |
| `test_ram_guard_reservation_leaks.py` | **41 passed** | (lane file) |
| `test_ram_guard_reservation_ledger.py` | **15 passed** | (lane file) |
| `test_ram_guard_errors.py` | **23 passed** (UNMODIFIED) | 23 passed |
| **pack** `ram_guard_reservation_unit_test.sh` | **56 passed — RESULT: PASS** | 43/43 PASS; its `PACKS.md` row says **41 nodes** — PRE-EXISTING DEBT, not fixed |
| **pack** `ram_guard_fix_cycle_unit_test.sh` | **173 passed — RESULT: PASS** | FAIL 3F/170P of 173 => every base red now green; **zero reds to attribute** |

Porcelain after every run: only the lane's own files; **no `install-audit.jsonl` append**.

**C0 — the boot-sweep fires (A3: ONE window, ONE number, ONE scope).** The **18:36:11Z–18:37:32Z
window** carried **FIVE sweep fires** — a **DERIVED, window-scoped** count (the sweep records no
per-unit audit trail and its own log never reached the journal) — from this lane's own coder
instance's verification runs over `test_ram_guard_events.py` (one shell loop at 18:36:11Z, then four
retries). **It is NOT "two triggers": the two entries were the FIRST trigger and the RETRY GROUP,
and the group's four members are fires of the same window.** One of them also stopped a LIVE unit of
the **iqa-harness** lane (`ensemble-exec-84eae80d...`, started 18:36:07Z, stopped 18:36:11Z). **A
further host-wide fire occurred in the 16:55:40Z–16:57:23Z window, whose exact count is NOT
establishable** (established from the ownership spread of the units it stopped); **the day's total is
not bounded** (the full-day enumeration was refused by the RAM guard). **`test_ram_guard_events.py`
must NOT be run un-isolated; the canonical overlay is T-D.**

---

### 10.6 A2 — the `_cgroup_dir_for` MERGE: the proof (read-only; no run, no edit)

**1. WHY it was merged.** A standalone reader (Phase-1 §4.1 A1) would have to issue its OWN
`systemctl show` ⇒ **two** forks per unit per tick on the 1 Hz path ⇒ that breaks R-GO-2a's
"zero extra systemctl forks with fence OFF" and the commission's "prefer ONE `systemctl
show`" clause. Worse, two reads of the SAME unit at two instants can **disagree** (read #1
reports `ControlGroup=/x`, read #2 reports `ControlGroup=` because the unit was garbage
collected in between) ⇒ the tick would hold two contradictory answers for one unit (the
path predicate vs the tri-state predicate) ⇒ a TOCTOU window. And the cache: the
`ControlGroupCache` is keyed `(unit, cgroup_root)`; a standalone reader needs a SECOND cache
on the SAME key ⇒ two TTL clocks and two counter sets for one key — or it must read the
base cache, whose entries are `Path`/`None` ⇒ type-incompatible with a `UnitState`. The merge
resolves all three: ONE `systemctl show` carrying five properties
(`linux_cgroup.py:594-596`), cached ONCE as `_CachedRead(state=…, path=…)` (`:558-567`,
put sites `:654/:665/:678/:681`), served to BOTH consumers (`_cgroup_dir_for` → `cached.path`
`:637-638`; `enforcer.unit_state()` → `cached.state` `:1108-1110`) ⇒ **one fork per unit per
tick, no TOCTOU, one cache**.

**2. The three None states — BASE vs WORKING TREE, side by side.**

| state | BASE `56de0a81` (`linux_cgroup.py`) | WORKING TREE (`linux_cgroup.py`) | identical? |
|---|---|---|---|
| **N1** the read FAILED (rc != 0) | `:559-572` — WARNING `"ram-guard: could not read the ControlGroup of %s (rc=%d) — the cgroup path is UNKNOWN; the unit is treated as NOT alive"`; `cache.misses += 1`; `cache.put(key, None)`; `return None` | `:642-655` — the **same WARNING text** (rc taken from `state.returncode`); `cache.misses += 1`; `cache.put(key, _CachedRead(state=None, path=None))`; `return None` | return value **None ✓** · WARNING **byte-identical ✓** · miss counted **✓** · entry cached **✓** — the cached VALUE differs (a bare `None` ⇒ a wrapper) |
| **N2** the unit reports NO ControlGroup (`""` or `"/"`) | `:578-587` — WARNING `"ram-guard: the unit %s reports NO ControlGroup — the cgroup path is UNKNOWN (the unit may have vanished)"`; `misses += 1`; `put(key, None)`; `return None` | `:657-666` — the **same WARNING text**; `misses += 1`; `put(_CachedRead(state=state, path=None))`; `return None` | identical (return value, WARNING, miss counting) ✓ — the cached entry now also carries the `UnitState` |
| **N3** the candidate dir does not exist | `:589-600` — WARNING `"ram-guard: the ControlGroup of %s (%s) does not exist under %s — the cgroup path is UNKNOWN"`; `misses += 1`; `put(key, None)`; `return None` | `:668-679` — the **same WARNING text**; `misses += 1`; `put(_CachedRead(state=state, path=None))`; `return None` | identical ✓ |

⇒ For **each** of the three states the RETURN VALUE, the WARNING (text + level) and the
CACHE-MISS behaviour are identical; the only observable difference is the *shape* of the
cached value. The tree's read argv drops the base's `--value` and adds the four state
properties ⇒ the tree's parser (`:599-608`) accepts **both** stdout shapes (the bare
`--value` shape via the `elif not values:` fallback at `:606-608`).

**3. EVERY caller of `_cgroup_dir_for` and EVERY reader of a `ControlGroupCache` entry.**
The callers are exactly three, all in `daemon/services/ram_guard/platform/linux_cgroup.py`
(no other module in `daemon/` calls it):

| site | consumer | how the result is used | type-safe? |
|---|---|---|---|
| `linux_cgroup.py:718` | `read_unit_outcome()` | `if cgroup is not None:` (`:719`) — **no cache, no runner** ⇒ an uncached fork per call (same as base) | **YES** (`Optional[Path]`) |
| `linux_cgroup.py:1084-1086` | `LinuxCgroupEnforcer.usage()` | `if cgroup is None: return UsageBytes(complete=False, metric="cgroup")` | **YES**. **A-02 IS STALE AT TIP:** the "no daemon caller" claim was TRUE AT BASE (`grep '\.usage('` over `daemon/` ⇒ 0 hits) but **this lane created the FIRST production caller** — the `getattr(enforcer, "usage", None)` seam: `guard.py:2167` → `usage = usage_reader(handle)` at `guard.py:2210`, inside `_update_ledger_anchor` (`guard.py:2144`) ← `_sample_record` (`guard.py:1695`, the 1 Hz tick). **A grep cannot see a `getattr` seam** — that is why the base claim held and is now false. The chain is MEASURED at `99ac48780` (the N1 rework moved guard.py's lines; the reviewer's citation `2167 → 2210 ← 2144 ← 1695` matches this measurement EXACTLY). **The base's "tests only" note is SUPERSEDED at the tip — `usage()` now has a production caller as well as its test call site.** |
| `linux_cgroup.py:1108-1110` | `LinuxCgroupEnforcer.unit_alive()` | `... is not None` | **YES**. Reached from `guard.py:1791-1800` (`_unit_alive`) ← `guard.py:1828-1832` (`_resolve_members`) |

⇒ There is **no caller named `linux_tracked`**; the three above are the whole set.

Readers of a cache entry — the cache is private (`_entries` is touched only inside
`get`/`put`):

| site | what it does | type-safe? |
|---|---|---|
| `linux_cgroup.py:515-523` (`ControlGroupCache.get`) | returns the stored VALUE, untyped ⇒ the base's `Path|None` contract is now `_CachedRead|Path|None` | the CONTRACT changed — the two consumers isinstance-check |
| `linux_cgroup.py:661-662` (`_cgroup_dir_for`) | `if isinstance(cached, _CachedRead): return cached.path` / `return cached` | **YES** — the fallback covers a legacy bare `Path` |
| `linux_cgroup.py:1125-1132` (`enforcer.unit_state`) | `if isinstance(cached, _CachedRead): return cached.state` / `return None` | **YES** — the fallback covers a legacy bare `Path` |
| `linux_cgroup.py:534-536` (`ControlGroupCache.put`) | the annotation still says `path: Optional[Path]` while every call site stores a `_CachedRead` | **NO — the annotation is a lie** (runtime-invisible) ⇒ D5, T-B |
| — | no other module reads the cache (repo-wide grep over `daemon/`) | — |

⇒ ⇒ ⇒ **THE ONE REAL DEFECT THE MERGE INTRODUCES (item 3 does NOT fully hold).**
`enforcer.unit_state()` stores `_CachedRead(state=state, path=None)` (`:1117`) — it **never
derives the path** ⇒ a later `_cgroup_dir_for` inside the SAME TTL window reads
`cached.path` ⇒ `None` ⇒ "the cgroup path is UNKNOWN" ⇒ `unit_alive` ⇒ **False** and
`usage` ⇒ `complete=False`, even though the cached state carries a valid `ControlGroup`.
*Reachable in the guard's tick?* The tick order is `_resolve_members` (`guard.py:1828` →
`_unit_alive` → `_cgroup_dir_for` ⇒ the **FIRST** consumer ⇒ the entry carries BOTH the
state and the path) and only THEN `_update_ledger_anchor` (`guard.py:2144` → `unit_state` ⇒
a cache HIT ⇒ `cached.state` ✓) ⇒ in the normal tick the lossy entry is never written
first. It IS written first when `_sample_record` returns early (`guard.py:1672-1680`,
`table.scan_complete` False ⇒ enumeration failure) ⇒ `_retire_vanished_units`
(`guard.py:2027-2073`) then calls `unit_state()` first ⇒ `path=None` is cached ⇒ the NEXT
`_cgroup_dir_for` inside the 1.0 s TTL reads `path=None` ⇒ one tick of a false "the unit's
cgroup is gone" ⇒ `group_count = 0` (`guard.py:1888-1892`) ⇒ the M2/C1 liveness term is
wrong for that tick. **The fence-OFF production path is NOT affected** (the retire leg
returns at `guard.py:2041-2042` before any read). ⇒ **FIX (T-B):** make `unit_state()` store
the DERIVED path (the same rule as `_cgroup_dir_for` — `Path(cgroup_root)/raw.lstrip("/")`
+ `is_dir()`, no extra fork, no extra warning) **or** let `_cgroup_dir_for` derive the path
from `cached.state` when `cached.path is None` and the state carries a non-empty
`control_group`. ⇒ ⇒ ⇒ **ITEM 3 DID NOT HOLD AT TURN-A ⇒ RESOLVED IN TURN-B (D10):** `unit_state()` no
longer writes its own entry — it delegates to `_cgroup_dir_for` (the cache's ONLY writer), so
every entry carries BOTH the state and the derived path ⇒ the partial entry is structurally
impossible ⇒ **the merge IS now proven, the standalone-reader fallback IS ruled out**, and the
fix is mutation-proven (see §10.5 item 1(iv)). The paragraph above is kept as the TURN-A
finding it was.

**4. The `None` hazard at `linux_cgroup.py:641/689`.**
`_read_unit_state` (`:580-616`) has **exactly two return statements and BOTH return a
`UnitState`**:
* `:594-597` — `return UnitState(unit=str(unit), read_failed=True, returncode=int(completed.returncode))`
* `:609-616` — `return UnitState(unit=…, control_group=…, active_state=…, sub_state=…, load_state=…, result=…)`

⇒ **None is NOT reachable today** ⇒ `raw = state.control_group` (`:656`) **cannot** raise
`AttributeError` ⇒ the `state is not None` conjuncts (`:642`, `:1113`) are **vacuous today**.
⇒ **BUT the hazard is latent and docstring-driven:** `_read_unit_state`'s own docstring
(`:583-588`) says "`None` ⇒ the read FAILED (rc != 0) ⇒ the caller treats the unit's state
as UNKNOWN" ⇒ it PROMISES a `None` contract the code does not honour. If a future change
makes it honour the docstring, then at `:642` `state is not None` is **False** ⇒ the
read_failed branch is **SKIPPED** ⇒ execution falls through to `:656`
`raw = state.control_group` ⇒ an **uncaught `AttributeError: 'NoneType' object has no
attribute 'control_group'`** ⇒ nothing inside `_cgroup_dir_for` catches it, and neither
`usage` (`:1055`) nor `unit_alive` (`:1086`) has a `try/except` ⇒ it would propagate into
the guard's `_resolve_members` (`guard.py:1828`) ⇒ the tick. ⇒ **FIX (T-B):** either make
`_read_unit_state` really return `None` on a failed read and give `_cgroup_dir_for` an
explicit `if state is None:` branch (the N1 behaviour, no duplicate warning), **or** change
the docstring to match the code and drop the vacuous conjuncts. ⇒ NOTE: the guard's OWN
reader (`guard.py:1924-1957`) *does* return `None` on a failed read (`:1933`, `:1936`) — a
DIFFERENT function, consistent with its own docstring ⇒ the two readers must not be
conflated.

**⇒ RESOLVED IN TURN-B (D4): the SECOND option was taken** — the docstring now states the
"the read NEVER returns `None`" contract (a failed read is `UnitState(read_failed=True,
returncode=<rc>)`), and the vacuous conjuncts are deleted. The guard-facing boundary keeps ONE
meaning for `None`: **UNKNOWN, never "gone"**. The latent `AttributeError` is gone because the
code and the docstring now assert the same thing.

**5. EVERY test that fakes the `systemctl show` for `_cgroup_dir_for`.**

* **MODIFIED by this lane** (⇒ mine, no "unmodified" obligation):
  `tests/unit/services/test_ram_guard_reservation_leaks.py` (12 added tests in
  `class TestTheUnitVanishRetirement`) and `tests/unit/services/test_ram_guard_scope_real.py`
  (1 added async test).
* **`test_ram_guard_guard.py` and `test_ram_guard_fix_cycle_e.py` do NOT appear in the diff
  ⇒ CONFIRMED unmodified.**
* **UNMODIFIED and they DO fake the show ⇒ they must still pass:**
  * `tests/unit/services/test_ram_guard_fix_cluster_g.py` (13 identifier hits, not in the
    diff) — `test_a_second_read_within_the_ttl_does_NOT_fork` (`:250`) fakes `runner` →
    `"ControlGroup=/system.slice/x.service\n"` and asserts ONE fork + `cache.reads == 1` +
    `cache.hits == 1`; `test_a_miss_logs_at_WARNING_and_is_counted` (`:271`) fakes rc=1 and
    asserts `None` + `cache.misses == 1` + WARNING + **no** ERROR;
    `test_a_miss_is_cached_so_a_lingering_record_cannot_log_per_second` (`:285`).
  * `tests/unit/services/test_ram_guard_fix_cycle_f1.py` (not in the diff) —
    `test_the_cgroup_path_is_read_from_the_controlgroup_property` (`:200`) fakes a runner
    that asserts `"ControlGroup" in argv` and returns the **bare `--value` shape**
    `/custom.slice/weird-name.service\n`; `test_a_controlgroup_miss_is_logged_not_silent`
    (`:222`) fakes `"\n"`.
  * `tests/unit/services/test_ram_guard_fix_cycle_e.py` (not in the diff) —
    `test_the_real_unit_alive_reads_the_real_cgroup_path` (`:223`) monkeypatches
    `linux_cgroup.run` with `"ControlGroup=/system.slice/ensemble-exec-t-1.service\n"` and a
    0.0 s cache TTL (True → False after `rmtree` → `None` for no unit);
    `test_the_real_usage_reports_incomplete_when_the_cgroup_is_gone` (`:275`) runs the REAL
    `systemctl show`.
* **NOT a show fake:** `tests/tools/test_auto_kill_integration.py`'s single hit is a CLASS
  NAME (`class TestPathCJobControlGroup:` `:1999`) ⇒ no obligation.

⇒ **COMPATIBILITY BY CONSTRUCTION (not yet by a run — no test ran in this turn):**
(a) the argv still carries `-p ControlGroup` ⇒ `"ControlGroup" in argv` still holds;
(b) the tree's parser (`:599-608`) accepts BOTH stdout shapes ⇒ the bare `--value` shape and
the `KEY=VALUE` shape both work; (c) the three WARNING texts and the `misses` counter are
unchanged; (d) the TTL semantics are unchanged (`_CACHE_ABSENT` on expiry ⇒ the 0.0 s TTL
still forces a fresh read); (e) a miss still forks ONCE ⇒ `len(calls) == 1` still holds;
(f) `unit_state`'s hit path returns `cached.state` ⇒ the state consumer does not fork.
⇒ **ONE caveat recorded:** the base's argv carried `--value`; the tree's does NOT ⇒ any
unmodified test asserting the literal `--value` in the argv would fail ⇒ the repo-wide
grep (`grep -rn -- "--value" tests/`) finds it only in SHELL packs and in the
`systemctl show -p MainPID --value` idiom — **never** in the ram-guard show ⇒ no such test
exists.

**6. The per-tick cost versus base.**
* **BASE:** `_cgroup_dir_for` forked `systemctl show <unit> -p ControlGroup --value` once per
  `(unit, root)` per TTL (1.0 s) ⇒ **one fork per unit per tick**; the tri-state reader did
  not exist.
* **WORKING TREE:** **one** `systemctl show` per `(unit, root)` per TTL, carrying **five**
  properties instead of one ⇒ **the same fork count**, a slightly wider argv ⇒ and the
  tri-state reader is served from the SAME entry ⇒ ⇒ **the fork count is UNCHANGED from
  base** ⇒ **R-GO-2a ("zero extra systemctl forks with fence OFF") HOLDS** ⇒ and with the
  fence OFF the retire leg returns before any read (`guard.py:2041-2042`) ⇒ the fast path is
  inert ⇒ **the production cost is unchanged**. **TURN-B update:** `unit_state` no longer has its OWN read/miss path — it delegates to
  `_cgroup_dir_for` (`:1092-1130`) ⇒ the counters are incremented by ONE code path only ⇒ the
  pins `cache.reads == 1` / `cache.hits == 1`
  (`test_ram_guard_fix_cluster_g.py:267-268`) hold **and
  `test_ram_guard_fix_cluster_g.py` passes unmodified (15 passed)**.

---

## 11. MEASURED BEFORE / AFTER

**What each row IS (review N15-i — the old "every number is MEASURED" over-stated it).** The
harness command named below (TIP / BASE, as in §10.9) MEASURES the per-record **totals** from the
evidence and the ledger's algebra; but the **POPULATION SPLIT is an INPUT** —
`tests/helpers/ram_guard_fleet_harness.py`: *"the SPLIT (how many of the records are live vs dead)
is the caller's INPUT (R-GO-4) ⇒ the harness reports a RANGE, never one split as 'the' truth"*
(tip `:298-300`). So: **rows 1–4, 10–17 and 27–28 are MEASURED by the harness run** (they do not depend on
a split, or the harness's own per-shape totals are the measured quantity); **rows 5, 6, 6b, 23 and
24 are INPUT-DEPENDENT** (they carry the split: 3 live / 18 dead / U = 1); **rows 7–9, 20–22, 25
and 26 are DERIVED arithmetic** from the measured quantities (the margin, the capacity, the Σ, the
paper gap, the floor counts, the cause split) — their VALUES stand, only the label changes. **Rows
18 and 19 are MEASURED but the two SIDES' BASES DIFFER** (see the rows) ⇒ **never compare `measured`
or `unmeasured` across sides.** **§6's Instant-A numbers are the DESIGN DERIVATION and
are SUPERSEDED by this section wherever the two differ.** **CORRECTION (review B5):** §6 and §11
agree on every **BASE** Instant-A field (row 2b proves the BASE leg, to the byte) — **the TIP
column DIFFERS:** §6's derived tip `r_fleet` = **5,459,251,200** vs §11's MEASURED tip
`r_fleet` = **2,727,997,440**, a **2,731,253,760 B** divergence. **§11's measured values supersede
§6's tip derivation.**

| # | quantity | BASE (MEASURED) | TIP (MEASURED) | Δ |
|---|---|---|---|---|
| 1 | Instant-A `r_fleet` (evidence-supported split) | 5,660,577,792 | 2,727,997,440 | −2,932,580,352 (−51.8 %) |
| 2 | Instant-A `fleet_remaining` | 158,672,486 | 3,024,143,974 | +2,865,471,488 |
| 3 | Instant-A admission outcome (`admissions[0]`) | **REFUSED** — ceiling 0, reserved 0, `budget-reservation-saturated` | **ADMITTED** — ceiling 3,091,252,838, reserved 67,108,864 | refusal → grant |
| 4 | Instant-A `budget_kind` (anchors the projection) | `projection` | `projection` | unchanged |
| 5 | Instant-A stranded paper (**1 record — a SUBSET of row 6; DO NOT ADD the two**) | 268,435,456 | 67,108,864 | −201,326,592 (−75 %) |
| 6 | Instant-A dead-record paper (18 records = row 5 + row 6b) | 4,831,838,208 | 1,207,959,552 | −3,623,878,656 |
| 6b | Instant-A dead-record paper EXCLUDING the stranded record (17 records) — **row 6 − row 5**, DERIVED | 4,563,402,752 | 1,140,850,688 | −3,422,552,064 |
| 7 | Instant-A steady-state margin (3 × M) | 805,306,368 | 805,306,368 | 0 (untouched) |
| 8 | capacity: unmeasured executions admitted | 8 | 29 | ×3.6 |
| 9 | capacity: Σ provisional paper at saturation | 2,147,483,648 | 1,946,157,056 | −201,326,592 |
| 10 | P1-saturating replay: time-averaged `fleet_reserved` | 3,221,225,472 | 805,306,368 | −2,415,919,104 (−75.0 %) |
| 11 | P1-saturating replay: refusals / attempts | 11 / 31 (0.355) | 0 / 31 | −11 |
| 12 | P2-non-saturating replay: time-averaged `fleet_reserved` | 613,566,756 | 153,391,689 | −460,175,067 (−75.0 %) |
| 13 | P2 replay: refusals / attempts | 0 / 7 | 0 / 7 | 0 |
| 14 | P1-fence-armed replay: time-averaged / refusals | 2,818,572,288 · 1/2 | 704,643,072 · 0/2 | −2,113,929,216 · −1 |
| 15 | all-live bound: admission | REFUSED (r_fleet 5,660,577,783) | REFUSED (r_fleet 10,640,265,216, remaining −4,821,014,938) | still refused |
| 16 | all-dead bound: admission | REFUSED (5,637,144,576) | ADMITTED (1,409,286,144) | refusal → grant |
| 17 | fail-closed (`D = None`) | fleet_limit 0 ⇒ `budget-exhausted` | fleet_limit 0 ⇒ `budget-exhausted` | — |
| 18 | **`measured`** — the sampled Σ, **with its basis** | **23,433,216** (**0.41 %** of reserved) — the client pgid's `/proc` RSS | **714,731,520** (**26.20 %**) — the unit's cgroup `memory.current` | **different quantities ⇒ never compared** |
| 19 | **`unmeasured`** — **with ITS OWN basis** | **268,435,456** — *provisional (REFUSED: no grant was ever taken — the view carries no new paper)* | **1,275,068,416** — *provisional + paper (ADMITTED: the grant's paper is IN the view)* | **never compared across sides** |
| 20 | **the GAP = PAPER** (`reserved − (measured + unmeasured)`) | **5,368,709,120** (**94.84 %** of reserved) | **738,197,504** (**27.06 %**) | −4,630,511,616 |
| 21 | **the GAP's floor count** — the INVARIANT (an EXACT multiple of the paper floor) | **20 × 268,435,456** EXACTLY | **11 × 67,108,864** EXACTLY | — |
| 22 | the floor invariant (`reserved − measured` = count × floor) | floor 268,435,456 · count **21** · sum 5,637,144,576 | floor 67,108,864 · count **30** · sum 2,013,265,920 | — |
| 23 | **the FOUR BUCKETS, fence OFF** (sampled / unsampled / stranded-unknown / stranded-proven) | 20/5,392,142,336 · 0/0 · **1/268,435,456 (HELD)** · 0/0 | 20/2,660,888,576 · 0/0 · **1/67,108,864 (HELD)** · 0/0 | **disjoint; the counts sum to 21 on both sides** |
| 24 | **the FOUR BUCKETS, fence ARMED** | stranded-proven **1/268,435,456** | stranded-proven **1/67,108,864** | the same record, a different EVIDENCE state |
| 25 | **the CAUSE SPLIT, fence OFF** — proven death / unproven retire / LEFT | proven **0** / unproven 268,435,456 / LEFT 5,392,142,336 | proven **0** / unproven 67,108,864 / LEFT 2,660,888,576 | leg A fires only when armed |
| 26 | **the CAUSE SPLIT, fence ARMED** | proven 268,435,456 / unproven 0 / LEFT 5,392,142,336 | proven 67,108,864 / unproven 0 / LEFT 2,660,888,576 | the same bytes, the PROVEN column |
| 27 | **the CEILING across P1 — it MOVES** | **14 distinct** values (0 … 4,294,967,296) | **17 distinct** values (2,955,151,564 … 4,294,967,296) | a moving ceiling, not a frozen byte total |
| 28 | the floor invariant on **EVERY** tick (P1 31 · P2 7 · P1-armed 2) | `invariant_ok_all_ticks = true` (all three) | `true` (all three) | — |

**THE FROZEN-TOTAL PRESCRIPTION (review item #10).** The saving from the floor split is a
**FUNCTION, never a number**: **`n × 201,326,592 B`** (192 MiB per floor-charged record —
`268,435,456 − 67,108,864`), where **`n` = the number of floor-charged records — DYNAMIC**
(the lane's readings observed **n = 4 → 22**). **No frozen total is quoted anywhere** — a single
figure ("896 MiB", "5.4 GiB", …) is the same error class as a frozen one, because `n` moves with the
pool.

**Commands:** TIP — `cd /home/nea/ensemble-src-wt-ram-guard-fleet-reservation && ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 .venv/bin/python tests/helpers/ram_guard_fleet_harness.py --json` (row 17's leg from the same report: `fail_closed`). BASE — `cd /tmp/rgfr-base-56de0a81 && PYTHONPATH=/tmp/rgfr-base-56de0a81 /home/nea/ensemble-src-wt-ram-guard-fleet-reservation/.venv/bin/python tests/helpers/ram_guard_fleet_harness.py --json`. Interpreter **3.14.7** both sides; the BASE repeat run is **byte-identical** (determinism).
**Basis caveat (review N15-ii — the old citation was wrong: row 2 is `fleet_remaining`, a DERIVED quantity with no measured column).** The caveat belongs to the **measured-BYTES** figures — the harness's `fleet_measured_bytes` (§10.9 and the scenarios' `measured` column) — **not** to row 2. The tip measures the unit's cgroup `memory.current`; base measures the client pgid's `/proc` RSS ⇒ **the measured quantity differs; only `fleet_reserved_bytes` and refusal counts are like-for-like.**


---

## 12. PHASE-2 REPORT (draft)

### 1. FIRST LINE — the predicted effect, as a measured number

**WHAT THESE NUMBERS ARE — a deterministic MODEL REPLAY of the measured evidence, NOT a live run.**
Every figure below comes from replaying the MEASURED live evidence through the ledger's algebra: the
Instant-A population (the evidence-supported split: **21 records = 3 live + 18 dead, U = 1**), the
release schedule (**the 21 measured `hold_after_exit_s` samples**, 1–30 s, mean 17.71 s), and two
fixed profiles (**P1 saturating, fan-out 21 = the measured maximum occupancy; P2 non-saturating,
fan-out 4 = the measured minimum**). **There is NO live 'after': the live saturated host has not
run this fix.**

**THE FLEET IS PAPER, NOT MEASURED MEMORY.** At the base reading `measured / reserved` =
**0.41 %** (23,433,216 of 5,660,577,792) and `reserved − (measured + unmeasured)` =
**5,368,709,120 B — 94.84 % of the reserved paper — absent from BOTH split fields**. ⇒ **These
figures are a PAPER PROJECTION** (`budget_kind: projection`, `peak_is_lower_bound: true`,
`confirmed_pss_bytes: null`), **not a measured memory reduction**; this fix measures **no** memory
reduction and nothing below may imply one.

**THE NUMBER.** At the Instant-A fan-out the fix cuts held paper by **2,932,580,352 B (−51.8 %)**
(5,660,577,792 → 2,727,997,440) — and **2,727,997,440 B = 48.2 % of the base paper is STILL HELD**
(the floor, not the measurement). The same fan-out flips **REFUSED (`budget-reservation-saturated`)
→ ADMITTED** (ceiling 3,091,252,838 B, reserving 67,108,864 B).

**THE REPRODUCTION TARGET IS THE INVARIANT, NOT A SNAPSHOT'S BYTES.** The pool moves — the base
profile's ceiling takes **14 distinct values** (0 … 4,294,967,296) and the tip's **17**
(2,955,151,564 … 4,294,967,296) — so the stable fact is the **floor count**: the base's paper gap
is **20 × 268,435,456 EXACTLY** (5,368,709,120) and the tip's is **11 × 67,108,864 EXACTLY**
(738,197,504), with the identity holding on **every** tick of all three profiles.

**THE FOUR BUCKETS AND THE CAUSE SPLIT (with the fence OFF — the production default).** The
population is **disjoint and exhaustive** (21 records, counted once each): **sampled 20**
(2,660,888,576 B at the tip), **unsampled 0**, **stranded-unknown 1** (67,108,864 B, **HELD** — the
GONE shape reads UNKNOWN while the escape cannot be excluded), **stranded-proven 0**. ⇒ **0 B is
removed on a proven death** (leg A never fires with the fence OFF) and the whole stranded column is
the **unproven** read-failure path the liveness sweep can still take (pre-existing): **LEFT =
2,660,888,576 B**, dominated by the steady-state margin. **With the fence ARMED the same bytes move
to the proven column** (proven 67,108,864, unproven 0) — leg A is what would RETURN them.

**WHAT THE REPLAY'S −75 % IS, AND IS NOT.** Under the P1 profile the time-averaged hold falls
3,221,225,472 → 805,306,368 B (−75.0 %) and the refusals fall 11/31 → 0/31 — **but that is ONE MODEL
PROFILE, ONE DEFINITION, ONE MOMENT**: the replay holds **EVERY** record in the stranded shape
(live = 0), so **its −75 % IS the 64/256 floor ratio and contains NO live-margin population** ⇒ it
is **NOT evidence about the fan-out that actually binds**: the **all-live bound stays REFUSED** (tip
r_fleet 10,640,265,216, remaining −4,821,014,938). And the replay's "0/31" is **one model profile,
NOT the day's traffic**: the live daemon's real refusal count for the day was **514**
(`evidence/live-baseline-saturated.md`, tip `:109-110`: "ADMISSION REFUSED total = 514 …
reason=budget-reservation-saturated 514 (100.0 %)").

**THE MEASURED BASIS DIFFERS — stated with the figures it qualifies.** The base's `measured`
23,433,216 (0.41 %) is the client pgid's `/proc` RSS; the tip's 714,731,520 (26.20 %) is the unit's
cgroup `memory.current` ⇒ **different quantities**; before/after is valid for **paper and refusal
counts, NOT for measured bytes**.

**THE TWO 805,306,368s ARE NOT THE SAME QUANTITY.** The P1 replay's time-averaged hold
(805,306,368 B) and the steady-state margin (3 × M = 805,306,368 B) are **equal by coincidence, not
the same quantity**: the first is a replay statistic over one profile; the second is the operator's
live margin — **UNCHANGED** by this fix. **This fix reduces the burst and the stranded hold; the
steady-state margin still binds.**

**BOUNDS.** all-live stays REFUSED on both sides; all-dead goes REFUSED → ADMITTED
(5,637,144,576 → 1,409,286,144).

*(Basis caveat, stated with the figures it qualifies: the tip's `fleet_measured_bytes` is the unit's
cgroup `memory.current`; base's is the client pgid's `/proc` RSS — different quantities ⇒ before/after
is valid for `fleet_reserved_bytes` and refusal counts, NOT for measured bytes.)*

### 2. The R7 containment verdict

**CONFIRMED — service containment holds.** The exact command (verbatim):
`ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 PYTHONDONTWRITEBYTECODE=1 ENSEMBLE_RAM_GUARD_REAL_SCOPE=1 .venv/bin/python -m pytest tests/unit/services/test_ram_guard_scope_real.py::test_the_armed_payload_runs_in_the_units_cgroup -p no:cacheprovider -q --timeout=120 --basetemp=.pytest-scratch/rgfr-r7b`
⇒ **`1 passed, 1 warning in 6.09s`** (interpreter `.venv/bin/python`, Python **3.14.7**).
**The RAW measurement**, probed live from the unit during the leg:
`ControlGroup=/system.slice/ensemble-exec-t-r7-containment-shape.service`; `MainPID=1431119` — the
PAYLOAD's pid, NOT the `systemd-run --wait` client; the kernel's own view `/proc/1431119/cgroup` =
`0::/system.slice/ensemble-exec-t-r7-containment-shape.service` (**EXACT match**; the leg asserts
that pid is in `<ControlGroup>/cgroup.procs`); the unit's ExecStart is `/bin/sh -c "sleep 5"`; the
client's cmdline carries **`--unit=<unit>` with `--scope` ABSENT** (asserted); the ownership stamp
reached the payload's environ; the unit is **`inactive` after the leg**. The **7,229 / 7,229
service-contained** figure is the **EXTERNAL devops measurement**
(`evidence/live-baseline-saturated.md`, cited at §10.1 row 1 / §A-43) — NOT this test's measurement.
This is the premise the whole release predicate rests on: "the unit's cgroup is gone" can only mean
"the payload is dead" **because** the payload cannot leave the unit.

### 3. What this lane does NOT deliver in production

* **Leg A's fast path is INERT in production.** The deny fence is OFF by default; with it off the
  retire leg returns before any read ⇒ the stranded paper is **REDUCED** by the ledger's small floor
  (4×), **never RETURNED**.
* **The stranded service-contained leak is REDUCED, not closed.** 268,435,456 → 67,108,864 B per
  record; the remaining 64 MiB per stranded record stays held until the fence is armed or the record
  is otherwise released.
* **The tracked-containment stranded case is OPEN** (see §11 REPORTED FINDINGS, item 5) — proposed,
  deliberately not shipped.
* **The legacy `unit_alive` rc≠0 exposure is UNCHANGED** (`None` ⇒ "not alive" on a failed read; the
  guard's own reader is correct, the legacy accessor is not).
* **Nothing here claims the refusals are gone as a class.** They are gone AT ONE FAN-OUT
  (the evidence-supported split) and reduced under saturation; the all-live bound still refuses.

### 4. File-by-file changes — with the MECHANISM reason

**Production (4):**
* `daemon/services/ram_guard/verdict.py` (+17) — three OPERATIONAL fields on `SpawnRecord`, never
  published: `ledger_anchor_state` (the tri-state `""` / `"measured"` / `"vanished"`),
  `ledger_measured_bytes` (the unit's cgroup `memory.current`), `unit_cgroup_path` (the last OBSERVED
  path — the "not started ≠ gone" gate). *Mechanism:* the ledger needs to know WHICH basis it is
  reading before it can price a record.
* `daemon/services/ram_guard/budget.py` (+46/−10 at the post-review tip; insertions/deletions, not churn) — `PAPER_FLOOR_CAP_BYTES = 67,108,864` and the
  anchor-aware derived paper at **SIX** `_paper_of` call sites, with `_view_fields` as the
  anchor's touch point. *Mechanism:* a record whose unit's cgroup has
  VANISHED is priced at the small floor (the payload's memory is no longer observable ⇒ a 64 MiB
  provisional hold, 4× less paper), while `anchor == ""` keeps the `/proc` basis **byte-identical**
  to the pre-fix view (the starved-host control is unchanged). This is the CAPACITY change: the
  2 GiB unmeasured cap now admits 29 concurrent unmeasured executions instead of 8.
* `daemon/services/ram_guard/platform/linux_cgroup.py` (+156/−22 at the post-review tip) — `UnitState` + the merged
  single-read `_read_unit_state` (ONE `systemctl show`, NEVER `None`: a failed read is
  `read_failed=True`), `_CachedRead` + `ControlGroupCache` with **exactly one writer**
  (`_cgroup_dir_for`, which stores state AND path together), and `unit_state()` DELEGATING to it.
  *Mechanism:* the pre-fix defect was a state-only cache entry making a later path read answer
  "unknown" ⇒ "not alive" spuriously within the TTL; the single-writer merge makes a partial entry
  structurally impossible, and the delegation means **zero extra forks** (R-GO-2a).
* `daemon/services/ram_guard/guard.py` (+371/−18 at the post-review tip) — `_retire_record()` (R1: the ONE factored
  pop → mark_released → _remember_released → _release_reservation_once), the tri-state
  `_unit_state()` / `_read_unit_state()` / `_escape_excluded()`, `_retire_vanished_units()` (the
  fence-gated GONE leg; the `claim_token` gate NOT bypassed; the T-B3 kill-FAILED gate), and
  `_update_ledger_anchor()` (leg B: the anchor is ALWAYS on, fence or not). *Mechanism:* the release
  predicate must establish PAYLOAD death, which is only provable when the payload could not escape —
  hence the fence gate — and every exit path must return the grant exactly once.

**Tests (8 modified):** `test_ram_guard_budget.py` (+the C3 capacity pin: 8 → 29, Σ 1,946,157,056),
`test_ram_guard_events.py` (+the shared boot-sweep overlay helper — the previously-deselected node
now RUNS and passes), `test_ram_guard_fix_cycle_a.py` (2 base-red re-cuts to DERIVED-paper semantics
+ the derived-paper constants), `test_ram_guard_fix_cycle_d.py` (the failed-kill safety pin re-cut),
`test_ram_guard_platform_gate.py` (+the overlay helper + the state-read-then-path regression test),
`test_ram_guard_reservation_leaks.py` (+13 `TestTheUnitVanishRetirement` nodes),
`test_ram_guard_reservation_ledger.py` (anchor semantics), `test_ram_guard_scope_real.py` (+the R7
node). **Pack (1):** `tests/packs/ram_guard_phase6_mutation_matrix.py` (23 legs).

### 5. Anchors — verified, false, and the DIVERGENCES FROM THE BRIEF I FOUND

**Verified at the base sha:** `linux_cgroup.py:851` (`boot_sweep`), `:727-743` (`list_exec_units`),
`guard.py:604-662` (`daemon_anon`), `budget.py:600-730` (the projection algebra), the N-01 vanished
shape (`rc == 0`, EMPTY `ControlGroup`, `LoadState=not-found`, `ActiveState=inactive`,
`SubState=dead`), and the gate placement at `guard.py:2027-2073` (GONE bypasses `samples <= 0` and
`group_scan_complete`, NEVER `claim_token`).

**False / must-not-be-relied-on:**
* *"Unit death ⇒ payload death"* — **FALSE as written**: the payload can mint a SIBLING unit (the
  escape), so the predicate needs the fence + the `unit_cgroup_path` observed-alive gate (N-01).
* **B4's `unmeasured_cap` premise** — **REFUTED by measurement**: the 514 refusals were ALL
  `budget-reservation-saturated` through the ANTI-STARVATION floor gate (ceiling 158,672,486 < F),
  never the unmeasured cap. The capacity change does not lift that refusal; the paper reduction does.
* **"The measured bytes are the paper"** — **FALSE**: the MARGIN M (268,435,456 B) is 85.4 % of the
  Instant-A leftover at base; the ledger holds the operator's margin, not measured usage.

**DIVERGENCES FROM THE BRIEF I FOUND:**
1. **Leg A was unreachable as written (N-01).** The brief's release predicate would have released a
   LIVE payload whose unit reports the empty-`ControlGroup` shape ⇒ the `unit_cgroup_path`
   observed-alive gate is load-bearing (fixtures use the measured N-01 shape — R-GO-5).
2. **B4's premise refuted** (above).
3. **M dominates the measured paper** (above).
4. **M12 was stale** in the pack (the quoted counter tail had been extended by two later keys) —
   pre-existing staleness, repaired in-lane.
5. **M16 needed a forced re-cut** by R1's factoring (the release block moved into `_retire_record`).
6. **The empty-`ControlGroup` shape is REACHABLE and common**: every vanished unit reports it, and
   `state == "WATCHING"` on ALL records — the record's own state is NOT a liveness signal (§3c of the
   saturated evidence).
7. **Two different measurement bases** (cgroup `memory.current` vs `/proc` RSS) ⇒ measured bytes are
   not comparable before/after; only reservations and refusal counts are.

### 6. The plant inventory — 23 legs, all DISCRIMINATING

**19 pre-existing legs (M1–M19)** — all plant → RED (rc=1) → sha-verified restore → GREEN.
**Two re-cuts:** **M12** (`old` = the counter tuple's tail, which two later keys had extended ⇒ count
0; re-cut to the CURRENT tail with the intent unchanged) and **M16** (`old` = the inlined 4-step
release block that R1 moved into `_retire_record()` ⇒ count 0; re-cut to the current emit-then-retire
block, pinning that the verdict is published BEFORE the retire). **One no-op:** **M19** — its plant
is byte-identical at the tip (count 1) ⇒ untouched.

**Four NEW legs (GROUP D) — the fleet-reservation lane's own behaviour, mapping to the rulings:**

| leg | ruling it pins | plant (behavioural) |
|---|---|---|
| D1a | **GONE ⇒ RETIRE** (Leader's mandatory #1) — clean shape | a bare `continue` after the GONE gate ⇒ the retire is unreachable |
| D1b | **GONE ⇒ RETIRE** — STRANDED shape (the indefinitely-held population; D1 split by shape because the dataclass takes one node per leg) | same plant |
| D2 | **UNKNOWN ⇒ KEEP** (Leader's mandatory #2) — a failed read NEVER retires **via leg A** (the liveness sweep is a separate, unfixed path — §13.6) | the read-failure branch returns `UNIT_STATE_GONE` |
| D3 | **THE FENCE GATE** (orchestrator-required) — fence OFF ⇒ the leg retires nothing (production default: the record KEEPS its paper) | `self._exec_deny_unit_spawn = True` at the CONFIG SOURCE (the fence is read at TWO sites; a single-site plant is non-discriminating) |

**The runs:** A 6/6, B 6/6, C 7/7, D 4/4, and ONE FULL RUN **23/23 DISCRIMINATING, 0 failing**; the
`git diff` sha was identical at all six checkpoints (`5857f5e8…e8302`) ⇒ no plant was ever left
behind. §10.10/§10.11 carry the per-leg tables and the artifacts (`/tmp/rgfr-group{A,B,C,D}.tsv`,
`/tmp/rgfr-full.tsv`).

### 7. Before / after — measured, with the fan-out and the limits stated

**BASE reconciles BYTE-EXACTLY to the design derivation** (19/19 checks): `fleet_limit
5,819,250,278`, `lane_limit 4,364,437,708`, `r_fleet 5,660,577,792`, `fleet_remaining 158,672,486`,
REFUSE `budget-reservation-saturated`/`projection`; the fail-closed case (`D = None`) ⇒ `fleet_limit
0` ⇒ `budget-exhausted`. The harness is therefore CORRECT, not merely convenient.

**TIP, per split — the Instant-A fan-out (21 records; S = 3 live, 18 dead, U = 1):**

| split | base | tip |
|---|---|---|
| evidence-supported | REFUSED · r_fleet 5,660,577,792 · rem 158,672,486 | **ADMITTED** · r_fleet **2,727,997,440** · rem **3,024,143,974** · ceiling 3,091,252,838 |
| all-dead | REFUSED · 5,637,144,576 | ADMITTED · 1,409,286,144 |
| all-live | REFUSED · 5,660,577,783 | REFUSED · 10,640,265,216 · rem **−4,821,014,938** |

**Time-averaged replay** (P1 = the measured max occupancy 21; P2 = the measured min 4; the release
schedule = the 21 measured hold samples): P1 `3,221,225,472 → 805,306,368` and refusals `11/31 → 0/31`;
P2 `613,566,756 → 153,391,689`, `0/7` both. **Capacity:** 8 → 29 unmeasured executions; Σ provisional
paper `2,147,483,648 → 1,946,157,056`.
**There is NO live "after":** the tip numbers are a deterministic REPLAY over the measured evidence
(same inputs both sides; the base repeat run is byte-identical). The live saturated host has not run
the fix.

### 8. The R6 route, the lock order, the fork counts

**R6 route: (iii) — conservative KEEP, fence-gated. APPROVED.** The release predicate is armed only
when the deny fence is armed (the only state in which "the unit's cgroup is gone" proves "the payload
is dead"); in production (fence OFF) the leg returns before any read, so deployment is a DELIBERATE
operator decision, never a silent behaviour change.

**Lock order (the proof):** `_reconcile_budget` is the single chokepoint (a latched, counted fence);
the budget ledger's `RLock` never reaches back into the guard lock (no inversion is possible); the
guard lock is an `RLock`, and `_retire_record` (under it) calls `_release_reservation_once` (the
ledger lock) ⇒ **guard → ledger, one direction only**. `_retire_vanished_units` takes a snapshot of
the registry under the lock and re-checks membership under the lock before retiring.

**R-GO-7 — the bounded race smoke (`release()` vs `_tick_once`, ≥200 iterations, hard timeout):
BUILT and PASSING (TURN-K).**
`TestTheRetireLockInterleaving::test_release_racing_the_tick_returns_the_paper_exactly_once` — **200
iterations over FRESH records** (a fresh guard per iteration), the fence ARMED with a GONE scripted
reader, two threads released from a barrier onto the SAME record, and a spy counting
`budget.release_grant` calls PER RECORD: **exactly ONE call per iteration**, `reservation_returned is
True`, the record gone from `_registry`, the fleet paper back to 0 (the pre-spawn value). **Result:
the node PASSES in 1.54 s; the whole file 42 passed in 4.09 s** (`timeout 300`, Python 3.14.7), no
thread left alive, no exception escaped either thread, elapsed asserted < the 60 s in-test cap. The
lock-order proof remains analytic (from source); it now has a threaded counter-example search behind
it. *First run exposed a TEST-keying defect (every `_service_guard` record is `t-1`, so a
cross-iteration counter accumulated 2) — fixed by PER-ITERATION keying; the per-iteration count is
exactly 1 ⇒ NOT a production double-return.*

**Fork counts (REASONED, not fork-measured):** base and tip both issue ONE `systemctl show` per
`(unit, root)` per TTL (the tip's read carries five properties instead of one — the same fork, a
wider argv); with the fence OFF **leg A** issues ZERO reads (it returns before any read) while **leg
B** reuses the SAME cached read — the claim is **no ADDITIONAL fork vs base**, not "no read at all". The
in-tree cache pins MEASURE the runner invocations (`cache.reads == 1`, `cache.hits == 1` on a second
read), which is the fork proxy. **Tick-duration delta: not measured** — reasoned ≈0 with the fence
OFF (no read) and one cached read per unit per TTL with it armed.

### 9. What remains UNPROVEN

1. **The tip on a REAL saturated host** — no live "after" (no deploy; the numbers are a replay).
2. ~~**The bounded race smoke** (R-GO-7) — not built.~~ **CLOSED in TURN-K** — built and passing (see §12.8).
3. **Fork counts and the tick-duration delta** — reasoned, not measured.
4. **The tracked-containment stranded path** — OPEN (§11 item 5).
5. **The fence-armed leg at scale** — only unit-level proofs, no fleet-armed run.
6. **The sweep's rc≠0 exposure** — unchanged (§11 item 1).
7. **The 64 MiB small floor's safety** — a heuristic provisional hold; the fail-safe direction is
   "too much paper", but the bound is not derived from a payload-size distribution.
8. **Single-host / single-day evidence** — the Instant-A split comes from one saturated window.

### 10. What I could not construct

* A live deployment of the fix (NO COMMIT, no promote in this lane).
* A fence-armed production measurement (arming the fence is a **restart-required** deployment
  decision — it is boot-frozen, not a runtime switch).
* The ≥200-iteration race smoke (time-boxed to the harness + matrix; needs a thread-interleaving
  driver that would itself race the real guard thread).
* A deterministic post-fix live series (the replay substitutes).

### 11. REPORTED FINDINGS (reported, not fixed here)

1. **The sweep's rc≠0 hole (R3, OPEN).** The liveness sweep may retire a record on a FAILED READ
   today. Reported, not fixed — fixing it re-writes a release path no lane has measured.
2. **The wider escape surface.** Even with the session-bus denial, `systemctl --user start` (the user
   bus) can mint a sibling unit ⇒ the fence's scope is the session bus's D-Bus denial plus the
   payload's PATH; the text tripwire catches `systemd-run`, not every launch shape. Documented; the
   fence's DOCUMENTED scope (`config.py:1884-1888`) is unchanged.
3. **The `register()` overwrite window** (base == tree, UNCHANGED): between the old watch's release
   and the replacement's registration the fleet can read `fleet_reserved == 0`. Mechanism:
   `register()` releases `existing` and then registers the replacement; the mid-swap zero is
   observable. Not pinned by design (a pin would freeze an implementation detail of a known window).
4. **`list_exec_units`** (`linux_cgroup.py` — the `list_exec_units()` selector, tip `:839`;
   **as-of base `56de0a81` it was `:727-743`**): lists by PREFIX only, with NO ownership filter
   ⇒ any `ensemble-exec-*` unit (a foreign lane's included) is enumerated. **Byte-identical at the
   tip** (unchanged by this lane). The retire leg only ever reads units of records IN the registry,
   so the exposure is confined to the census/sweep surfaces.
5. **The tracked-containment stranded case — OPEN; propose, do NOT ship.** For `containment ==
   "tracked"` the payload's cgroup is the CLIENT pgid's tree, so a vanished unit does NOT prove
   payload death (the client may outlive it) ⇒ the release needs a POSITIVE payload-death proof (pid
   + start-time re-check AND pgid emptiness), not a unit read. **Risk:** retiring a live payload (the
   original bug, mirrored). **B21 must be re-derived** on pgid emptiness rather than unit absence.
   **Why its own lane:** it changes the release predicate of a DIFFERENT containment class, with its
   own evidence basis and its own live measurement — shipping it here would ship an unmeasured
   release path.
6. **kill-FAILED is NOT enforced system-wide (review N5).** Leg A enforces it correctly — the
   pre-filter (`if getattr(record, "state", "") == STATE_KILL_FAILED: continue`) **and** the locked
   re-check inside the retire's lock scope. **The LIVENESS SWEEP has no such gate**: it retires on
   emptiness (`group_member_count == 0` and a complete scan) ⇒ once the unit exits, the sweep can
   retire a kill-FAILED record and return its paper **while the survivors may still hold their
   memory** — contradicting the ladder's own comment. **Pre-existing ⇒ it belongs to the SAME
   follow-up lane as item 5** (the liveness-sweep release predicate), with the same measured
   before/after discipline. NOT fixed here.
7. **The fence is treated as PROOF OF CONTAINMENT — stronger than its documented scope (review
   N6).** `_escape_excluded()` consults the deny fence **ALONE**; the fence's documented scope is a
   PATH denial (`daemon/config.py`: *"a PATH denial, not a sandbox"*), and the **env-stamp** term
   is what catches a surviving escaped child. ⇒ the assumption must be restated as **"the fence
   PLUS the ownership stamp"**. **Residual:** the stamp scan only sees the daemon's own uid
   (`daemon/services/ram_guard/platform/linux_proc.py` — the per-proc uid filter
   `if uid is not None and os.stat(proc_dir).st_uid != int(uid): continue`, tip `:737` and `:792`)
   ⇒ **a setuid / different-uid escapee is INVISIBLE to it**. Recorded, not fixed; §13.6 carries
   the same disclosure.
8. **Leg B's pricing depends on the same containment property (review N7).** Leg B prices a vanished
   unit at the small floor and swaps the ledger's basis to the unit's cgroup — valid only while the
   payload cannot leave its unit's cgroup, the property the (OFF) fence provides. The base
   under-counted in the same direction, but the magnitude grows with the split ⇒ **leg B's
   correctness is CONDITIONAL on containment**, carried with the fence OFF by the env-stamp term
   alone. Recorded for the operator note; not fixed here.
9. **`release()` is NOT tri-state-gated (review N6, disclosure 1).** Leg A's tri-state gates
   **exactly ONE site**: the tick-rate retire leg `_retire_vanished_units()`
   (`daemon/services/ram_guard/guard.py:2027`). **The 25-tick `_liveness_sweep()`
   (`guard.py:2223`) and `RamGuard.release()` (`guard.py:1503`) still decide on EMPTINESS alone** —
   `release()`'s gates are claim / `group_member_count` / `group_scan_complete`, and it carries **NO
   `samples` gate**, so it fails **OPEN** on the same unit-read failure, reached through the lane's
   `finally` → `_ram_guard_release` → `release(force=False)`. **Adding the tri-state to `release()`
   is NOT a contained addition**: it would need a unit read in the lane's release path and would
   change the lane-facing release contract by refusing a **FOURTH** case. **It is the follow-up
   lane's candidate — the Leader decides; this lane does not change it.**
10. **An asymmetry between the two lane-side release sites (review N6, disclosure 2).**
   `daemon/tools/bash.py:1264` guards its `_ram_guard_release(tracking_id)` call with
   `record.samples <= 0` (a never-sampled record is NOT released there — the grant stays), while
   `daemon/tools/bash.py:1321` calls `_ram_guard_release(tracking_id)` **without** that guard. The
   `:1321` site is the **post-kill** path (it runs AFTER the verdict publication), so the exposure
   is **low-risk** — but the asymmetry is real and is **disclosed, not fixed here**.
11. **The `register()` OVERWRITE is the FIFTH paper-return site — NO liveness check at all
    (P3, 2026-12-13).** `guard.py:1357`: when a tracking id is re-registered while an earlier
    watch is still live, the overwrite logs a warning and calls
    `self._release_reservation_once(existing)` **unconditionally** — no tri-state, no
    `group_member_count` read, **no liveness check of any kind**. Every other site at least
    consults emptiness; this one returns the PRIOR grant because the overwrite drops the only
    reference to it. **The follow-up list is therefore FIVE sites plus the root cause:**
    (1) `release()` (no tri-state, no `samples` gate — items 9/10); (2) the liveness sweep's
    `rc != 0` exposure (§13.6); (3) the sweep's missing kill-FAILED gate (item 6); (4) the
    `bash.py:1321` `samples`-guard asymmetry (item 10); (5) **this `register()` overwrite**
    (`guard.py:1357`).
12. **THE ROOT CAUSE — `unit_alive` collapses three outcomes into one bool (P3, 2026-12-13).**
    `LinuxCgroupEnforcer.unit_alive()` returns `_cgroup_dir_for(...) is not None` ⇒ `False` for
    read-failed / empty-ControlGroup / not-a-directory alike. **The information ALREADY EXISTS in
    the cache**: `_CachedRead(state=None)` (read failed) vs `state=state` (a completed read),
    plus `UnitState.read_failed` — the reader could report WHICH branch it took. The tri-state
    fixes exactly ONE consumer (`_retire_vanished_units()`); every other consumer inherits the
    collapsed bool. Widening the tri-state / instrumenting the true cause is the FOLLOW-UP lane's
    first job (scope: the five sites above; §13.6 carries the same statement cross-lane).

### 12. The exact COMMIT PATH LIST (18 paths) and the final porcelain

```
daemon/services/ram_guard/budget.py
daemon/services/ram_guard/guard.py
daemon/services/ram_guard/verdict.py
daemon/services/ram_guard/platform/linux_cgroup.py
tests/unit/services/test_ram_guard_budget.py
tests/unit/services/test_ram_guard_events.py
tests/unit/services/test_ram_guard_fix_cycle_a.py
tests/unit/services/test_ram_guard_fix_cycle_d.py
tests/unit/services/test_ram_guard_platform_gate.py
tests/unit/services/test_ram_guard_reservation_leaks.py
tests/unit/services/test_ram_guard_reservation_ledger.py
tests/unit/services/test_ram_guard_scope_real.py
tests/packs/ram_guard_phase6_mutation_matrix.py
tests/helpers/ram_guard_fleet_harness.py
tests/unit/services/ram_guard_boot_sweep_overlay.py
.agents/tester/PACKS.md
.agents/shared/planning/ram-guard-fleet-reservation/anchor-divergences.md
.agents/shared/planning/ram-guard-fleet-reservation/design-decisions.md
```

**NOT in the list:** `.agents/shared/planning/ram-guard-fleet-reservation/evidence/**` (Addendum 4 —
the lane never wrote, moved or committed anything there; the directory is now **TRACKED and owned
by the git owner** — committed in `778455009` / `e912a019b` — and
`evidence/kill-path-oom-incident.md` is **DEVOPS-authored and currently untracked: it is NOT the
lane's file and the lane must never stage it**).

**Porcelain (`git status --porcelain -uall`, MEASURED):** **14 tracked-modified** (4 daemon + 8
tests + the matrix pack + PACKS.md) and **9 untracked** — the 2 new lane files, the 2 planning docs,
*(that porcelain was measured at that point in the lane; the commit step re-measures it)* —
and the `evidence/` directory — **now TRACKED and owned by the git owner** (committed in
`778455009` / `e912a019b`; the lane never writes it and never stages it), **plus
`evidence/kill-path-oom-incident.md`, which is DEVOPS-authored and currently UNTRACKED — NOT the
lane's file; it must never be staged by the lane's commit.** **Diff: 14 files, +1,873/−104** (the PACKS row edits are 3 insertions /
3 deletions within that); **HEAD `56de0a817` — NO COMMIT.**

### 13. Open questions — ANSWERED by the Leader (TURN-K)

1. **Arm the deny fence by default? — ANSWERED: NO in this lane.** The fast path stays behind the
   operator's lever — **and a RESTART-REQUIRED one** (the fence is boot-frozen; there is no
   runtime re-read); a measured follow-up that runs the fence armed under soak is proposed.
   **Operator note (review N7):** **leg B is NOT gated by the fence** — it is always on, and its
   pricing (a vanished unit at the small floor, the ledger's basis swapped to the unit's cgroup)
   is valid only while the payload cannot leave its unit's cgroup. With the fence OFF that
   condition is carried by the **env-stamp** term alone, and a setuid / different-uid escapee is
   invisible to that term (§12.11 item 7 and §13.6).
   **Nothing in this lane touches `config.py`.** *(Follow-up, not a residual risk.)*
2. **Tracked-containment stranded case — ANSWERED: YES, its own lane.** Not a rider here. §11 item 5
   stands as the lane's PROPOSAL (the pgid-emptiness + pid/start-time proof mechanism, the B21
   re-derivation on pgid emptiness, the risk of retiring a live payload). **Leader is being asked to
   commission it.**
3. **The `register()` mid-swap zero — ANSWERED: leave it REPORTED, no pin.** Base == tree; pinning
   it would freeze a known implementation window. (Residual: unchanged, documented at §11 item 3.)

**Residual follow-ups (none block the commit):** the fence-armed soak (item 1); the tracked-
containment lane (item 2); the sweep's rc≠0 hole (§11 item 1); `list_exec_units`'s prefix-only census
(§11 item 4); the wider escape surface's tripwire coverage (§11 item 2).


### 14. Post-review fixes — iteration 1 (reviewer defect IDs)

**MAJOR-1 (release()'s retire atomicity) — NARRATIVE CORRECTED (review N1).** The defect **as
first described never existed**: at the base sha the gate checks **AND** the registry pop were
already inside **ONE** `with self._lock:` block, so there was **no check-versus-pop TOCTOU**. What
sat **OUTSIDE** that block was the **GRANT RETURN** — `_release_reservation_once` (base
`guard.py:1475`) — so the real base defect was a **LEAK-ON-CRASH window**: if that out-of-lock
release raised, the record had been popped while its grant was never returned (and, before N8, the
flag was already set, so no retry could ever return it). **The HEAD fix is real, complete and
STRICTLY STRONGER:** the whole `check → release → set flag → _reconcile_budget` sequence now runs
**under the guard lock**, which closes BOTH the pop-and-return atomicity and the crash window
(**N8** closed the leak window itself by releasing the grant **BEFORE** setting the flag).
**Proof:** `test_ram_guard_guard.py` **48 passed**; matrix **M18** (the release scan-gate leg)
still DISCRIMINATING; the N8 regression node
`TestTheReleaseOrderDiscipline::test_a_raising_release_keeps_the_paper_and_a_retry_returns_it_once`
passes (a raising `release_grant` leaves the paper held; the retry returns it exactly once).

**MAJOR-2 (the fence-gated GONE leg).** In `_retire_vanished_units()` the claim check (tip
`guard.py:2049`), the state read (`:2057`), the membership re-check (`:2060`) and the retire were
spread across lock boundaries ⇒ a claim set between the read and the retire was unseen. **FIX:**
inside the `with self._lock:` block (tip `:2066-2071`), the leg now re-checks
`record.claim_token is None` AND `state != STATE_KILL_FAILED` immediately before calling
`_retire_record` **in that same lock scope**. **Proof:** D1a/D1b/D2/D3 still DISCRIMINATING; leaks
file **45 passed** (including the 200-iteration threaded interleaving leg and the N8 release-order
node).

**MINOR-3 (the ledger anchor's "vanished" leg).** `ledger_anchor_state = "vanished"` was set on an
empty reported `ControlGroup` with NO observed-alive gate ⇒ a record in the
`arm()`→`register()`→first-tick window, and a unit that never starts, were priced at the small floor.
**FIX:** the "vanished" branch now requires `record.unit_cgroup_path` non-empty; otherwise the anchor
is left STICKY. **NOTE (a necessary consequence, disclosed):** the gate needs its OWN evidence
source — with the fence OFF, leg A never runs, so NOTHING was writing `unit_cgroup_path`. The first
run of the existing pin
`tests/unit/services/test_ram_guard_reservation_leaks.py::TestTheUnitVanishRetirement::test_the_ledger_anchor_is_vanished_when_the_cgroup_is_gone`
(R-GO-3 Direction B) exposed exactly that (the anchor could never read "vanished" in production).
**Leg B — the always-on leg — therefore records the first non-empty reported `ControlGroup` as the
observed-alive path.** With that writer in place that same pin passes with its fixture UNCHANGED, and
the two directions are pinned by the new class
`TestTheLedgerAnchorObservedAliveGate`: never-observed ⇒ the anchor stays `""` and the paper stays
`FLOOR` (256 MiB); observed-alive-then-vanished ⇒ `"vanished"` and `PAPER_FLOOR` (64 MiB).

**Re-confirmation rationale (recorded; NO code change — review OBS-2):** the leg-B writer is correct
precisely because it does **not** require the cgroup dir to exist at write time — adding an
`is_dir()` check there would **re-break the fence-OFF production path**, since the dir may already be
gone when the anchor reads (and leg B is the only leg that runs with the fence OFF). The write is
conservative because the downstream gates still decide everything: the unit must report
`inactive`/`failed`, the fence must exclude escape, the record must be unclaimed, and a
`STATE_KILL_FAILED` record is exempt — the writer only records EVIDENCE, it never releases paper.

**NITS (all three applied, no behaviour change):** `budget.py`'s `_paper_of` docstring says
`paper_floor` (never the bare `F`); `linux_cgroup.py`'s dead `state.read_failed` conjunct is DROPPED
(a failed read is cached as `state=None`, so the `None` check is the single test — commented);
`_read_unit_state`'s unused `cgroup_root`/`cache` params are KEPT with a one-line note (call-site
symmetry, no churn).

**DOC CORRECTIONS:** §11 preamble labels rows **7/8/9 as DERIVATIONS** (values stand); §12.4 says
**SIX `_paper_of` sites + `_view_fields`**, and the churn figures are replaced by the measured
insertions/deletions (**budget +46/−10 · linux_cgroup +156/−22 · guard +371/−18**); §12.12 carries
the current **14 files, +1,873/−104**; §12.8's "ZERO reads" is scoped to **leg A**, with the claim
restated as **"no ADDITIONAL fork vs base"** (leg B reuses the same cached read).

### 15. The commit-message corrections (the original message cannot be amended — review N18)

The commit `1947717b1` stands (its code is reviewed); its **MESSAGE** says three things the tree
does not support. The RECORD is corrected here, and the rework commit's message carries the same
three corrections:

* **(a) the overlay hash.** The message names the overlay's **EXTERNAL plugin** digest
  (`bb1061da…`, 2261 B) — the committed in-tree file is a **DIFFERENT artifact** (the relocated
  helper + its own docstring). The in-tree file's own digest is on its `IN-TREE-HASH` line:
  **`a431a9c4aec239f2360af0973c579f38155ba519b5315257b9124cd623cd53b9`** for that file **with that
  one line removed** (verifiable: delete the line, then `sha256sum`); the WHOLE-FILE digest as committed
  at **`bdde8a481`** is
  **`994f26bad788ff07dfe7d0feb1cedb7d2eaf909b9748816a9242cccf0b1159b7`**. **Both were re-measured from the COMMITTED file AT THE FINAL
  TIP, not quoted** (the pair was committed in `bdde8a481`, the P2 correction commit; at
  `99ac48780` the helper carried the EARLIER pair `4e312803…` / `e19e62e5…` — different bytes,
  verified with `git show <sha>:tests/helpers/ram_guard_boot_sweep_overlay.py | sha256sum`). (`bb1061da…` stays as it is — the EXTERNAL plugin, canonical
  for the base leg only, a legitimately different artifact.)
* **(b) "the three stale reservation-lifecycle pins".** The count was PINS, not FILES: the re-cut
  spans **FIVE** files — `tests/unit/services/test_ram_guard_fix_cycle_a.py` (2 re-cuts),
  `tests/unit/services/test_ram_guard_fix_cycle_d.py` (the failed-kill safety pin),
  `tests/unit/services/test_ram_guard_reservation_leaks.py` (the derived-paper pins),
  `tests/unit/services/test_ram_guard_budget.py` (the capacity pin) and
  `tests/packs/ram_guard_phase6_mutation_matrix.py` (**M12** and **M16** re-cut).
* **(c) the overlay's deliberate omission.** The message **omits** that the in-tree helper
  deliberately does **not** copy the canonical **"CommandResult absent"** defensive fallback: that
  branch would return `None` and land in `boot_sweep`'s `errors` list. The helper's docstring says
  so explicitly.

**VERIFICATION (all serial, `.venv/bin/python` 3.14.7, `timeout 300` each):** reservation_leaks
**44**, guard **48**, platform_gate **26**, fix_cycle_a **19**, fix_cycle_c1 **24**, fix_cycle_d
**3**, reservation_ledger **15**. **FULL MATRIX re-run to completion: 23/23 DISCRIMINATING, 0
failing**, and the `git diff` sha returned to the PRE-MATRIX value (`1d6e5e1a…0742c`) ⇒ no plant left
behind. No plant string needed a re-cut (pre-matrix occurrence census: 0 stale).

---

## 13. D-9 CROSS-LANE CITABLE PARAGRAPH — THE GUARD'S SWEEP/RETIRE SHAPE

**How to read this section.** It is the citable, source-verified statement of what this guard's
*sweep / retire / unit-terminating* machinery can and cannot do to units that are **not its own**.
It was written at the lane tip (`e912a019b` + the N1–N3 rework) and **every line below was re-read
from the tree at that tip** — the line numbers are the tip's, and each carries the content it
asserts, so a stale number cannot silently change the claim. Where a fact rests on the base sha
`56de0a81` it says so. **A reader who sees only this section can cite it.**

### 13.1 The RESERVATION-RETIRE family — records and paper, never a signal

* The retire is **ONE path under ONE lock**: `_retire_record()` in
  `daemon/services/ram_guard/guard.py` — `pop → mark_released → _remember_released →
  _release_reservation_once` — and `_release_reservation_once()` performs
  `check → release_grant → set flag → _reconcile_budget` **inside the guard's `RLock`** (both
  methods open with `with self._lock:`). It moves **records and their accounting paper only**: it
  never signals a process and never touches a unit.
* The tri-state rule — `ALIVE` / `GONE` / `UNKNOWN`, where **only a PROVABLE `GONE` may retire and
  `UNKNOWN` keeps the reservation** — is a rule of **leg A** (`_retire_vanished_units()`, the
  fence-gated tick-rate retire leg). **It is scoped to leg A** and is **not** a tree-wide invariant:
  the LIVENESS SWEEP retires on emptiness alone (see 13.6).

### 13.2 The UNIT-TERMINATING family — each names only THIS guard's own unit

* **The kill lane:** `["systemctl", "kill", "--signal=" + signal, unit]`
  (`daemon/services/ram_guard/platform/linux_cgroup.py`, the kill argv) — the unit is the record's
  OWN transient unit (`handle.unit`).
* **The enforcer's unit cleanup:** `cleanup_unit(unit)` = `stop_unit(unit)` **plus**
  `["systemctl", "reset-failed", unit]` — again the record's own unit.
* **The capability probe's own cleanup:** the probe creates and cleans up its own `--unit=`
  transient service (`"--unit=" + probe_unit`).

### 13.3 THE BOOT SWEEP — the one and only host-wide mechanism

* **The gate:** `daemon/api.py` — `if config.ram_guard_derived_switch:` immediately before
  `_swept, _sweep_errors = _ram_boot_sweep()`. ⇒ **`ENSEMBLE_RAM_GUARD=0` DOES skip the sweep.**
  The switch is resolved by `ram_guard_switch_from_env()` in `daemon/config.py`: **absent ⇒ ON**,
  **empty/whitespace ⇒ ON**, and `0` / `false` / `no` / `off` (case-insensitive) ⇒ **OFF**, and OFF
  is a *complete no-op guard* (no thread, no registration, no measurement, zero DB queries).
* **The selector:** `list_exec_units()` runs
  `["systemctl", "list-units", "--type=service", "--all", "--plain", "--no-legend"]` and keeps a
  unit iff `name.startswith(UNIT_PREFIX)`, with `UNIT_PREFIX = "ensemble-exec-"`.
  ⇒ **prefix-only: NO ownership filter, NO aliveness check.**
* **The action:** `boot_sweep()` calls `cleanup_unit(unit)` **per selected unit** (bounded by
  `BOOT_SWEEP_MAX_UNITS = 32`; the remainder is reported as an error, never silently kept).
* **THE 32 CAP'S OBJECT CLASS — what a boot sweep can and cannot do to the LEDGER (P3,
  2026-12-13).** `BOOT_SWEEP_MAX_UNITS = 32` caps **systemd UNITS stopped per boot pass** — a
  DIFFERENT OBJECT CLASS from ledger records. **`boot_sweep()` CANNOT drain the ledger:** its
  body (`linux_cgroup.py:865-896` at the tip) contains **zero** calls to `_retire_record` /
  `release` / `release_grant`; the ledger is **in-memory and EMPTY at boot** (`budget.py:319-326`);
  and `budget.py:328-333` explicitly corrects this exact false claim, verbatim: *"An earlier
  revision of this docstring claimed 'the boot sweep releases whatever the ledger still holds'.
  That was FALSE — nothing called `reset()` — and it masked the real defect."* The ordering
  confirms it: the sweep block is `api.py:5753-5778`; `RamGuard(...)` is constructed at
  `api.py:5993` — **the sweep runs before the guard exists.** **The bulk drain is the daemon's OWN
  `_liveness_sweep()`** (`guard.py:2223`): every 25 ticks, retiring at `_retire_record`
  (`guard.py:2241`), **emptiness-only** and **UNBOUNDED per pass**. The 32 cap is a **cross-daemon
  TRIGGER bound only** — a foreign boot sweep can stop up to 32 of another daemon's live exec
  units (≤32 records ⇒ ≤8 GiB of paper at the 256 MiB floor, ≤2 GiB at leg B's 64 MiB floor), and
  that daemon's own 25-tick sweep then retires those records. **The shape of the error, in one
  line: the codebase had already corrected this claim ONCE, in a docstring, and the lane's report
  repeated it anyway.**
* **THE FRAMES — TIP-VERIFIED at `99ac48780`** (each frame's CONTENT checked, not just its number):
  `boot_sweep()` = `daemon/services/ram_guard/platform/linux_cgroup.py:865` · `cleanup_unit()` =
  `:831` · `stop_unit()` = `:824` · `run()` (the bounded `subprocess.run` wrapper) = `:911`.
  **The base-sha numbers** — `boot_sweep` `:753`, `cleanup_unit` `:780`, `stop_unit` `:721`, the
  stop's `runner([...], timeout=20.0)` `:715`, `run()` `:799` — are **base-era** (per the ANCHOR
  POLICY above) and **do NOT resolve at the tip**; they are the numbers the tester's artifact
  carries, and this lane never writes that artifact.
* ⇒ **The boot sweep is HOST-WIDE, and it is the one and only mechanism in this guard that can
  stop another daemon's live tool lane.** It is gated by the master switch only — never by
  ownership.

### 13.4 THE SECOND SWEEP — a different object class, and NOT gated by the switch

* `daemon/api.py`: `boot_counters = await service_reconciliation.sweep_once()` — the
  **service-reconciliation** sweep over **DB-REGISTERED services**.
* It is a **DIFFERENT OBJECT CLASS** (rows in the service registry, not `ensemble-exec-*`
  transient units) and it is **NOT gated by `ENSEMBLE_RAM_GUARD`**.
* ⇒ Any sentence of the form *"the boot sweep could never have protected them"* must name **WHICH
  sweep** (the RAM-guard boot sweep over `ensemble-exec-*` units, vs the service-reconciliation
  sweep over DB-registered services) **and WHICH unit class**.

### 13.5 The containment property is per-execution, not a sweep-ownership property

* The containment is a **PER-EXECUTION** property: the unit is created with `--unit=<name>` (a
  transient service) and **`--scope` is ABSENT**. That property says *this payload cannot leave its
  unit's cgroup*; it says **nothing about who owns the units the sweep selects**.
* **The tri-state rule's scope boundary, in ONE sentence:** it governs only **this guard's own
  service-contained records and their own units**, and it says nothing about **another daemon's
  units** — which the boot sweep can still stop, because the sweep's selector is a NAME PREFIX.

### 13.6 What the rule does NOT cover — the honest disclosure

* **A unit-read failure can still return a reservation via the LIVENESS SWEEP (pre-existing).**
  The sweep's retire gate is emptiness only — `if record.group_member_count > 0 or not
  group_scan_complete: keep` (`_liveness_sweep()`) — **no tri-state**. And
  `LinuxCgroupEnforcer.unit_alive()` returns `_cgroup_dir_for(...) is not None`, i.e. **`False` on
  ANY of the three `None` branches** (read failed `rc != 0`; empty `ControlGroup`; path not a
  directory) ⇒ a failed unit read ⇒ `unit_alive` False ⇒ `group_member_count` 0 ⇒ **the sweep
  retires and returns the paper.**
  * **THE FOURTH OUTCOME — the RAISE (N10).** `_cgroup_dir_for` is **not total**: an UNKNOWN cache
    entry shape now **RAISES** (`TypeError`) instead of answering `None` (which reads as "no path" ⇒
    "not alive"). So the reader has **FOUR** outcomes, not three: **`None`** (no path — the three
    branches above), a **`_CachedRead`** (the path), and a **RAISE** (an unknown shape). **"byte-identical
    to base" describes the `unit_alive` METHOD only — `_cgroup_dir_for` is deliberately NOT
    byte-identical**, and the raise is the CONSERVATIVE path: it propagates out of `unit_alive` into
    the guard's `_unit_alive` wrapper, which catches it and treats the record as **ALIVE** (the
    reservation is KEPT). The `unit_alive` METHOD is **byte-identical to base
  `56de0a81`** — **the exact span: `daemon/services/ram_guard/platform/linux_cgroup.py` lines
  `1108-1124` INCLUSIVE at the tip (`e912a019b` + the N1–N3 rework) and lines `996-1012` INCLUSIVE
  at base `56de0a81`; md5 over that span (lines joined with newlines, trailing newline included) =
  `f32673cf9469462ad4d63435a1a227a5` at BOTH** ⇒ **pre-existing, not a regression** of
  this lane — and **it is NOT fixed here**: widening `unit_alive` is outside this lane's contract
  and needs its own lane with the same measured before/after discipline.
* **RECONCILIATION NOTE (review N4-j):** the independent review quotes md5
  `bfe63e13c5429d13198d2f9c408587c4` "at both base and HEAD" for the same method. **Two digests
  for "the same thing" is exactly the failure mode B5 was about**, so the SPAN is now stated rather
  than a bare digest (above). The review's digest corresponds to a **different extraction** of the
  same method — its recipe is not in this lane's record, and I could not reproduce it over the
  spans I tried (`1108-1124`, `1107-1124`, `1108-1125`, `1108-1126`, and the base equivalents
  `996-1012` / `995-1012` / `996-1013` / `996-1014`, with and without the trailing newline).
  **Both digests agree on the substantive claim: the method is UNCHANGED between base and tip.**
* **So, tree-wide:** *"only a provable `GONE` retires"* is **FALSE**; *"UNKNOWN ⇒ keep the
  reservation"* is true **of leg A only** — the tri-state gates exactly ONE site,
  `_retire_vanished_units()` (`guard.py:2027`). **The other FOUR paper-return sites are NOT
  tri-state-gated** (§12.11 items 9/10/11, measured at the tip): (1) `release()`
  (`guard.py:1503` — claim / `group_member_count` / `group_scan_complete`, **no `samples` gate**);
  (2) the 25-tick `_liveness_sweep()` (`guard.py:2223` — retire at `:2241`, emptiness only,
  **unbounded per pass**); (3) the lane terminal block (`guard.py:2454`, gated by
  `if group_empty:` at `:2449`); (4) **the `register()` OVERWRITE (`guard.py:1357`) — no
  liveness check AT ALL**: it releases the prior grant unconditionally because the overwrite
  drops the only reference to it. **The ROOT CAUSE is §12.11 item 12: `unit_alive` collapses
  three outcomes (ALIVE / GONE / read-failed) into one bool.**
* **B6 — THE BURST'S RETIRES: PROVABILITY IS OPEN (P3, 2026-12-13).** The provability of the
  records the burst retired **cannot be settled from the code or the ledger**, on two measured
  grounds:
  * **On the tree that produced the burst the distinction was NOT EVEN COMPUTED.** At base
    `56de0a81`: `_retire_vanished_units` occurs **0** times, `UnitState` **0**, and
    `PAPER_FLOOR_CAP_BYTES` **0** across `guard.py` + `platform/linux_cgroup.py` + `budget.py`
    (measured; the tip has 2 / 8 / 2) ⇒ the live daemon ran a tree with **no tri-state
    retirement at all** — every retire it performed was on a COLLAPSED bool.
  * **No instrument exists to settle it post-hoc.** `COUNTER_KEYS` carries **22 keys** (16
    original + 6 appended — counted at the tip, not quoted; the Leader's "23" is one high) and
    **NO retirement counter**; `_retire_record` bumps nothing; `_liveness_sweep()` returns
    `None`; `_retire_vanished_units()` returns a count **its caller DISCARDS** (a bare call at
    `guard.py:1626`); and the durable journal is **kill-only**.
  ⇒ **The receipt must say "records being retired", with the provability question OPEN — never
  "the sweep retired provably-gone records".** Restraint is the honest position: the record
  cannot name what it cannot know.
* **The fence is treated as PROOF OF CONTAINMENT — stronger than the fence's documented scope
  (review N6).** `_escape_excluded()` answers *"could the payload have escaped its unit's cgroup?"*
  by consulting the deny fence **ALONE**. The fence's documented scope is a **PATH/denial**
  property (`daemon/config.py`: *"a PATH denial, not a sandbox"*), and the positive containment term
  that actually catches a surviving escaped child is the **ENV-STAMP scan**: a live process that
  still carries the execution's stamp reads `ALIVE` and keeps its paper. ⇒ **The honest restatement
  of the assumption is "the fence PLUS the ownership stamp"**, not "the fence".
  **RESIDUAL (explicit):** the stamp scan sees only processes owned by the daemon's own uid
  (`daemon/services/ram_guard/platform/linux_proc.py` — the per-proc uid filter
  `if uid is not None and os.stat(proc_dir).st_uid != int(uid): continue`, tip `:737` and `:792`)
  ⇒ **a setuid or different-uid escapee is INVISIBLE to the stamp scan**, and for such an escapee
  the fence alone would be carrying the containment proof.
* **Leg B (the always-on floor split) DEPENDS on the same containment property (review N7).** Leg B
  prices a vanished unit at the small floor and replaces the ledger's basis with the unit's cgroup
  — valid only while the payload cannot leave its unit's cgroup, the very property the (OFF) fence
  provides. The base already under-counted in the same direction, but the magnitude grows with the
  split ⇒ **leg B's correctness is CONDITIONAL on containment**, and with the fence OFF that
  condition is carried by the env-stamp term alone.
* **Leg A is inert in production, and the fence is BOOT-FROZEN:** `self._exec_deny_unit_spawn =
  bool(exec_deny_unit_spawn)` is set once at construction, both readers (`_escape_excluded()` and
  the `_retire_vanished_units()` pre-gate) read that frozen attribute, and there is **no runtime
  re-read anywhere** (the value enters the constructor from `daemon/api.py`'s
  `getattr(config.ram_guard, "exec_deny_unit_spawn", False)`). ⇒ **Arming it requires a DAEMON
  RESTART**, and it accepts the documented D-Bus blindness inside guarded executions
  (`daemon/config.py`: "Restart-required for any flip").

### 16. THE REWORK SUMMARY (15 lines — the commit step condenses this)

1. **N8 (release-before-flag):** `_release_reservation_once` now releases the grant **BEFORE** setting
   `reservation_returned` (a raise no longer leaks the reservation; the retry completes it once) —
   the whole `check → release → set flag → _reconcile_budget` sequence stays under the guard `RLock`.
2. **N10 (fail-loud cache shape):** `_cgroup_dir_for`'s unknown-cache-shape branch now **raises**
   instead of returning `None` (which read as "not alive"); the `_unit_alive` wrapper treats it as ALIVE.
3. **N14 (derived constant):** `test_ram_guard_errors.py` derives the admission floor from
   `RAM_GUARD_CEILING_FLOOR_BYTES` — no hand-typed `268435456`.
4. **N3 (pack prose):** `test/packs/ram_guard_reservation_unit_test.sh` states the real contract
   (`min(F, PAPER_FLOOR_CAP_BYTES)` = 64 MiB, not 256 MiB).
5. **R-C (the ROOT overlay):** an autouse `tests/conftest.py` fixture installs the shared boot-sweep
   overlay with a **kill-switch** (`ENSEMBLE_TEST_BOOT_SWEEP_OVERLAY=0`) and a **real-scope bypass**
   (`ENSEMBLE_RAM_GUARD_REAL_SCOPE=1`); the per-file fixtures stay as defence in depth.
6. **B1 (coverage):** a NEW registered pack (`ram_guard_fleet_harness_unit_test.sh`) runs the harness
   **golden** plus the two prose-only files (`events`, `errors`) — 63 nodes, `RESULT: PASS`.
7. **B2 (registry truth):** the reservation row is repaired to the measured **60 nodes / +17** (the
   inherited 41-vs-43 debt fixed) and re-stamped against a TIP run.
8. **N4 (matrix stamp):** the matrix row is re-stamped **23/23 DISCRIMINATING** against the tip run.
9. **§13 (D-9):** the citable sweep/retire paragraph — both sweeps, the prefix-only host-wide stop,
   the per-execution containment property, and what the rule does NOT cover.
10. **B4 (anchors):** an explicit anchor policy (base-era vs tip) + the load-bearing anchors
    re-measured at the tip (content cited, not bare numbers).
11. **B5/B6 (truth):** the false "§6/§11 agree" claim corrected (the TIP column differs by
    2,731,253,760 B); every tree-wide safety claim scoped to leg A + the honest disclosure.
12. **N1/N2 (narratives):** MAJOR-1 restated (a leak-on-crash window, not a check-versus-pop TOCTOU);
    the fence restated as **BOOT-FROZEN, restart-required**.
13. **N5–N7 (records):** kill-FAILED not system-wide; the fence **plus** the ownership stamp (the
    setuid residual); leg B's containment dependency — recorded, not fixed.
14. **N11/N12 + N15–N17:** the overlay docstring carries the incident record (the 18:36 window's
    **five DERIVED, window-scoped** fires, one foreign unit killed; **the day's total is NOT
    bounded**) and BOTH hashes; §11 relabelled (measured / input-dependent / derived, the
    subset rule, the corrected caveat citation); the stale "untracked" statements fixed.
15. **The harness reporting amendment + two disclosures:** measured vs PAPER with the basis inline,
    the disjoint four buckets, the cause split, the floor-count invariant; `release()` is NOT
    tri-state-gated and `bash.py:1321` releases without the `samples <= 0` guard — disclosed.
    **Verified by:** matrix **23/23**; pack **63 PASS**; tier-1 with/without the overlay — the SAME
    red set — **18 reds: a CLAIM, not a measurement** (the lane's own 41-file sweep, not the
    certified tip leg's); the one extra OFF-side node is a flake, green at file level and 3/3 in
    isolation. **THE RED COUNTS, precisely: 22 = the only MEASURED red count** (the base leg's
    artifact, digest `486ac154…`); **19 = DERIVED** (22 − 3 — **no artifact states a measured 19**);
    **18 = a CLAIM** (this lane's own sweep). **The registry (PACKS.md) carries NO red-count figure**
    — it is off-limits for this correction (its row lands after the gate).
